"""自動校對的結果檔（V6）：build/qa/chNNN.json。

這個模組只管「讀寫結果、查某張圖的結果」，只用標準函式庫。真正跑偵測的程式（ONNX 臉框偵測、
視覺模型校對）是選用依賴，放在 `t2c_extra/`，不在核心裡；沒裝的時候這裡讀不到結果，一切照舊。

檔案格式（座標一律是比例 [x0, y0, x1, y1]，相對於那一張生成的圖）：

    {"version": 1, "chapter": 1,
     "faces_model": "face_detect_v1.4_s",
     "images": {"p001_k1_s123.png": {"bytes": 123456, "mtime": 1700000000,
                                      "faces": [{"box": [0.4, 0.1, 0.6, 0.35], "score": 0.91}]}}}

圖檔的大小或修改時間和紀錄對不上（重畫過、被換掉）就當作沒有結果，不會拿舊的臉框去用。
"""
import json
import os
from pathlib import Path

from . import compose

QA_VERSION = 1


class QaError(Exception):
    pass


def chapter_name(chapter):
    return "ch%03d" % int(chapter)


def qa_path(project, chapter):
    return Path(project.root) / "build" / "qa" / ("%s.json" % chapter_name(chapter))


def load(project, chapter):
    """讀 build/qa/chNNN.json；沒有檔案回傳空的結構。格式壞掉丟 QaError（訊息寫出檔名）。"""
    path = qa_path(project, chapter)
    empty = {"version": QA_VERSION, "chapter": int(chapter), "images": {}}
    if not path.is_file():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise QaError("%s 不是合法的 JSON：%s" % (path, error))
    if not isinstance(data, dict) or not isinstance(data.get("images", {}), dict):
        raise QaError("%s 要是 {\"version\": 1, \"images\": {檔名: {...}}}" % path)
    if data.get("version", QA_VERSION) != QA_VERSION:
        raise QaError("%s：不認得的格式版本 %r（目前是 %d）" % (path, data.get("version"), QA_VERSION))
    data.setdefault("images", {})
    return data


def save(project, chapter, data):
    path = qa_path(project, chapter)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dict(data, version=QA_VERSION, chapter=int(chapter))
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return path


def stamp(image_path):
    """圖檔的指紋（大小＋修改秒數），用來判斷紀錄還算不算數。"""
    st = Path(image_path).stat()
    return {"bytes": st.st_size, "mtime": int(st.st_mtime)}


def _fresh(entry, image_path):
    if not isinstance(entry, dict):
        return False
    try:
        now = stamp(image_path)
    except OSError:
        return False
    return entry.get("bytes") == now["bytes"] and entry.get("mtime") == now["mtime"]


def _check_box(box, where):
    if not (isinstance(box, (list, tuple)) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)):
        raise QaError("%s 要是 [x0, y0, x1, y1]" % where)
    x0, y0, x1, y1 = [min(max(float(v), 0.0), 1.0) for v in box]
    if x1 <= x0 or y1 <= y0:
        raise QaError("%s 的寬或高是 0：%r" % (where, box))
    return [x0, y0, x1, y1]


def record_faces(data, image_path, faces, model=""):
    """把一張圖的偵測結果寫進 data（還沒存檔）。faces＝[{"box": 比例框, "score": 分數}]。"""
    name = Path(image_path).name
    rows = []
    for i, face in enumerate(faces or []):
        box = _check_box(face.get("box"), "%s 第 %d 個臉框" % (name, i + 1))
        rows.append({"box": [round(v, 4) for v in box], "score": round(float(face.get("score", 0.0)), 3)})
    rows.sort(key=lambda row: (row["box"][1], -row["box"][0]))
    entry = dict(data["images"].get(name) or {})
    entry.update(stamp(image_path))
    entry["faces"] = rows
    data["images"][name] = entry
    if model:
        data["faces_model"] = model
    return entry


def faces_for(data, image_path):
    """某張圖偵測到的臉框（比例框清單）；沒偵測過或圖已經換掉回傳 None（[] 表示偵測過、沒有臉）。"""
    if not data or image_path is None:
        return None
    entry = (data.get("images") or {}).get(Path(image_path).name)
    if not entry or "faces" not in entry or not _fresh(entry, image_path):
        return None
    out = []
    for face in entry["faces"]:
        try:
            out.append(_check_box(face.get("box") if isinstance(face, dict) else face, "臉框"))
        except QaError:
            continue
    return out


def missing_faces(data, image_paths, force=False):
    """還沒偵測（或圖換過）的圖；force 時全部。"""
    if force:
        return list(image_paths)
    return [p for p in image_paths if faces_for(data, p) is None]


def chapter_images(project, chapter, picks_only=False):
    """這一章要偵測的圖：renders/chNNN/ 的候選圖（不含子資料夾的備份）；picks_only 只取選定的圖。"""
    folder = compose.renders_dir(project, chapter)
    if not folder.is_dir():
        return []
    if picks_only:
        names = [pick["image"] for pick in compose.load_picks(project, chapter).values()]
        return [folder / name for name in names if (folder / name).is_file()]
    return sorted(p for p in folder.glob("*.png") if p.is_file())


def detect_chapter(project, chapter, detector, picks_only=False, force=False, checkpoint=None, progress=None):
    """偵測一章的圖並寫進 build/qa/chNNN.json。detector 要有 detect(路徑) → [{"box", "score"}] 與 name（t2c_extra.face_detect.FaceDetector）。
    已偵測過、圖沒換的略過（force 全部重做）。
    回傳 {"done", "skipped", "faces", "path"}。checkpoint()：每張之前呼叫（停止任務用）；progress(i, total, name)。"""
    data = load(project, chapter)
    images = chapter_images(project, chapter, picks_only)
    todo = missing_faces(data, images, force=force)
    found = 0
    for index, path in enumerate(todo, 1):
        if checkpoint:
            checkpoint()
        if progress:
            progress(index, len(todo), path.name)
        faces = detector.detect(path)
        record_faces(data, path, faces, model=detector.name)
        found += len(faces)
        if index % 20 == 0:                       # 中途停掉也保留已經做完的
            save(project, chapter, data)
    saved = save(project, chapter, data) if todo or not qa_path(project, chapter).is_file() else qa_path(project, chapter)
    return {"done": len(todo), "skipped": len(images) - len(todo), "faces": found, "path": saved}
