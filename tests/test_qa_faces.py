"""V6a 臉框自動偵測（選用）：結果檔 build/qa/chNNN.json、YOLO 輸出解碼、整章偵測、嵌字優先用偵測到的臉框、API。

不需要 GPU，也不需要下載模型：偵測器用假的 session；numpy／onnxruntime／onnx 沒裝的測試會略過。
執行：python -m pytest tests/test_qa_faces.py -q
"""
import io
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402
from t2c import compose, letter, qa, settings, workspace  # noqa: E402
from t2c.project import Project  # noqa: E402
from t2c_extra import face_detect  # noqa: E402

client = TestClient(app_module.app, base_url="http://127.0.0.1")
SAMPLE = ROOT / "examples" / "sample_comic"


def token():
    return re.search(r'name="fe-token" content="([^"]+)"', client.get("/").text).group(1)


def post(path, body):
    return client.post(path, json=body, headers={"X-FE-Token": token()})


def wait(job_id, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        data = client.get("/api/jobs/%s" % job_id).json()
        if data.get("status") in ("done", "error", "stopped"):
            return data
        time.sleep(0.05)
    raise AssertionError("任務沒有結束")


@pytest.fixture
def proj(tmp_path):
    """範例專案＋範例的出圖與選圖（新建專案不會複製這兩個資料夾）。"""
    root = workspace.create_project(str(tmp_path / "comic"), "", sample=SAMPLE).root
    for name in ("renders", "picks"):
        shutil.copytree(SAMPLE / name, root / name)
    return Project(root)


def pick_path(project, pid):
    picks = compose.load_picks(project, 1)
    return compose.renders_dir(project, 1) / picks[pid]["image"]


class FakeDetector:
    """每張圖都回同一組臉框；記錄被叫了幾次。"""
    name = "fake_face"

    def __init__(self, faces=None):
        self.faces = faces if faces is not None else [{"box": [0.4, 0.1, 0.6, 0.3], "score": 0.9}]
        self.calls = []

    def detect(self, path):
        self.calls.append(Path(path).name)
        return self.faces


# ---- 結果檔 -----------------------------------------------------------------------

def test_record_and_lookup_are_tied_to_the_image_file(proj):
    image = pick_path(proj, "p001_k3")
    data = qa.load(proj, 1)
    assert data["images"] == {} and qa.faces_for(data, image) is None
    qa.record_faces(data, image, [{"box": [0.3, 0.05, 0.5, 0.25], "score": 0.88}], model="m")
    qa.save(proj, 1, data)
    again = qa.load(proj, 1)
    assert again["faces_model"] == "m" and qa.faces_for(again, image) == [[0.3, 0.05, 0.5, 0.25]]
    qa.record_faces(again, image, [])
    assert qa.faces_for(again, image) == []                    # 偵測過、沒有臉 ≠ 沒偵測過
    st = image.stat()
    os.utime(image, (st.st_atime, st.st_mtime + 10))           # 圖換過（重畫）→ 舊結果不算數
    assert qa.faces_for(again, image) is None
    assert qa.missing_faces(again, [image]) == [image]


def test_bad_files_and_boxes_are_reported_with_names(proj):
    path = qa.qa_path(proj, 1)
    path.parent.mkdir(parents=True)
    path.write_text("{oops", encoding="utf-8")
    with pytest.raises(qa.QaError, match="ch001.json"):
        qa.load(proj, 1)
    path.write_text(json.dumps({"version": 9, "images": {}}), encoding="utf-8")
    with pytest.raises(qa.QaError, match="格式版本"):
        qa.load(proj, 1)
    with pytest.raises(qa.QaError, match="第 1 個臉框"):
        qa.record_faces({"images": {}}, pick_path(proj, "p001_k3"), [{"box": [0.5, 0.5, 0.5, 0.6]}])


def test_detect_chapter_skips_done_images_and_force_redoes(proj):
    det = FakeDetector()
    first = qa.detect_chapter(proj, 1, det, picks_only=True)
    assert first["done"] == 5 and first["skipped"] == 0 and first["faces"] == 5
    assert qa.qa_path(proj, 1).is_file()
    second = qa.detect_chapter(proj, 1, det, picks_only=True)
    assert second["done"] == 0 and second["skipped"] == 5 and len(det.calls) == 5
    total = len(qa.chapter_images(proj, 1))                                # 範例的候選張數（本機可能多放了別的出圖）
    assert total >= 5
    everything = qa.detect_chapter(proj, 1, det)
    assert everything["done"] == total - 5 and everything["skipped"] == 5   # 選定的 5 張已做
    forced = qa.detect_chapter(proj, 1, det, picks_only=True, force=True)
    assert forced["done"] == 5 and len(det.calls) == total + 5


# ---- 嵌字：優先順序 手動 ＞ 偵測 ＞ 推估 -------------------------------------------

def plan_panel(project, pid, letters=None):
    page = compose.find_page(project.load_storyboard(1), 1)
    plan = letter.plan_page(project, 1, page, project.pages(), compose.load_picks(project, 1), letters or {},
                            letter.Settings.from_config({}))
    return next(p for p in plan["panels"] if p["id"] == pid)


def test_lettering_prefers_detected_faces_over_estimates(proj):
    before = plan_panel(proj, "p001_k4")
    assert before["faces_source"] == "estimate" and len(before["faces"]) == 1

    data = qa.load(proj, 1)
    qa.record_faces(data, pick_path(proj, "p001_k4"), [{"box": [0.42, 0.2, 0.58, 0.38], "score": 0.9}])
    qa.save(proj, 1, data)
    after = plan_panel(proj, "p001_k4")
    assert after["faces_source"] == "detected" and after["faces_auto"] is True
    rect, window = after["rect"], after["window"]
    mapped = letter.map_box([0.42, 0.2, 0.58, 0.38], window)
    expected = [rect[0] + mapped[0] * (rect[2] - rect[0]), rect[1] + mapped[1] * (rect[3] - rect[1]),
                rect[0] + mapped[2] * (rect[2] - rect[0]), rect[1] + mapped[3] * (rect[3] - rect[1])]
    assert after["faces"][0] == pytest.approx(expected, abs=0.6)
    assert after["faces"][0] != pytest.approx(before["faces"][0], abs=5)

    manual = {"p001_k4": {"faces": [[0.1, 0.1, 0.2, 0.2]], "bubbles": [], "sfx": []}}
    assert plan_panel(proj, "p001_k4", manual)["faces_source"] == "manual"   # 手動標的永遠優先


def test_detected_but_empty_means_no_faces_to_avoid(proj):
    """偵測過、圖裡沒有臉（背影）→ 不避開任何臉，但說話者的尾巴照推估的位置指。"""
    data = qa.load(proj, 1)
    qa.record_faces(data, pick_path(proj, "p001_k4"), [])
    qa.save(proj, 1, data)
    panel = plan_panel(proj, "p001_k4")
    assert panel["faces_source"] == "detected" and panel["faces"] == []
    assert all(b["tail"] for b in panel["bubbles"] if b.get("speaker"))


def test_broken_qa_file_does_not_block_lettering(proj):
    path = qa.qa_path(proj, 1)
    path.parent.mkdir(parents=True)
    path.write_text("not json", encoding="utf-8")
    assert plan_panel(proj, "p001_k4")["faces_source"] == "estimate"


# ---- YOLO 輸出解碼與偵測器（要 numpy） ----------------------------------------------

def test_decode_handles_both_layouts_threshold_and_nms():
    np = pytest.importorskip("numpy")
    rows = np.array([
        [320, 160, 64, 64, 0.95],      # 臉 A
        [322, 162, 60, 60, 0.80],      # 和 A 幾乎重疊 → NMS 拿掉
        [100, 400, 40, 50, 0.50],      # 臉 B
        [500, 500, 30, 30, 0.10],      # 分數太低
    ], dtype=np.float32)
    scale, width, height = 0.5, 1280, 1280               # 原圖 1280 → 640
    for output in (rows.T[None], rows[None]):            # (1, 5, N) 與 (1, N, 5)
        faces = face_detect.decode(output, scale, width, height, threshold=0.3, iou=0.7)
        assert [round(f["score"], 2) for f in faces] == [0.95, 0.5]
        assert faces[0]["box"] == pytest.approx([288 / 640, 128 / 640, 352 / 640, 192 / 640], abs=1e-4)
    assert face_detect.decode(np.zeros((1, 5, 0), dtype=np.float32), 1, 10, 10) == []
    with pytest.raises(face_detect.FaceDetectError, match="形狀"):
        face_detect.decode(np.zeros((1, 7, 3)), 1, 10, 10)


def test_detector_letterboxes_and_maps_back_to_the_original_image():
    np = pytest.importorskip("numpy")

    class Input:
        name, shape = "images", [1, 3, 640, 640]

    class Session:
        def get_inputs(self):
            return [Input()]

        def run(self, names, feeds):
            tensor = feeds["images"]
            assert tensor.shape == (1, 3, 640, 640) and tensor.dtype == np.float32 and tensor.max() <= 1.0
            assert abs(float(tensor[0, 0, 639, 639]) - 114 / 255) < 1e-3     # 右下是補的灰
            # 原圖 1000×500 → 縮成 640×320，臉在原圖 (500, 250) 附近、寬 100
            return [np.array([[[320], [160], [64], [64], [0.9]]], dtype=np.float32)]

    det = face_detect.FaceDetector(session=Session(), name="fake")
    faces = det.detect(Image.new("RGB", (1000, 500), (200, 200, 200)))
    assert len(faces) == 1 and faces[0]["box"] == pytest.approx([0.45, 0.4, 0.55, 0.6], abs=1e-3)


def test_real_onnx_model_round_trip(tmp_path):
    """onnx＋onnxruntime 都有時：做一個只輸出固定張量的小模型，走真的 InferenceSession。"""
    np = pytest.importorskip("numpy")
    onnx = pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    from onnx import TensorProto, helper

    boxes = np.array([[[320], [160], [64], [64], [0.9]]], dtype=np.float32)
    const = helper.make_node("Constant", [], ["c"], value=helper.make_tensor("v", TensorProto.FLOAT, boxes.shape, boxes.flatten()))
    shape = helper.make_node("Shape", ["images"], ["s"])                         # 用到輸入，模型才合法
    cast = helper.make_node("Cast", ["s"], ["sf"], to=TensorProto.FLOAT)
    rmin = helper.make_node("ReduceMin", ["sf"], ["m"], keepdims=0)
    zero = helper.make_node("Mul", ["m"], ["z"])
    zero.input.append("zf")
    zf = helper.make_tensor("zf", TensorProto.FLOAT, [], [0.0])
    add = helper.make_node("Add", ["c", "z"], ["output0"])
    graph = helper.make_graph([const, shape, cast, rmin, zero, add], "fake_yolo",
                              [helper.make_tensor_value_info("images", TensorProto.FLOAT, [1, 3, 640, 640])],
                              [helper.make_tensor_value_info("output0", TensorProto.FLOAT, [1, 5, 1])], [zf])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    path = tmp_path / "face_detect_test" / "model.onnx"
    path.parent.mkdir()
    onnx.save(model, str(path))
    det = face_detect.FaceDetector(path, threshold=0.3)
    assert det.size == 640 and det.name == "face_detect_test"
    faces = det.detect(Image.new("RGB", (1000, 500)))
    assert len(faces) == 1 and faces[0]["box"] == pytest.approx([0.45, 0.4, 0.55, 0.6], abs=1e-3)


def test_missing_model_or_packages_give_one_readable_message(tmp_path, monkeypatch):
    monkeypatch.setattr(face_detect, "available", lambda: False)
    with pytest.raises(face_detect.FaceDetectError, match="pip install onnxruntime numpy"):
        face_detect.FaceDetector(tmp_path / "none.onnx")
    monkeypatch.setattr(face_detect, "available", lambda: True)
    with pytest.raises(face_detect.FaceDetectError, match="找不到臉框偵測模型"):
        face_detect.FaceDetector(tmp_path / "none.onnx")


def test_download_writes_atomically_and_skips_existing(tmp_path):
    calls = []

    def opener(url):
        calls.append(url)
        return io.BytesIO(b"onnx-bytes")

    dest = tmp_path / "models" / "anime_face" / "model.onnx"
    path, fetched = face_detect.download("face_detect_v1.4_s", dest, opener=opener)
    assert fetched and path.read_bytes() == b"onnx-bytes"
    assert calls == ["https://huggingface.co/deepghs/anime_face_detection/resolve/main/face_detect_v1.4_s/model.onnx"]
    assert face_detect.download("x", dest, opener=opener) == (dest, False) and len(calls) == 1


def test_settings_resolve_relative_model_path(tmp_path):
    opts = face_detect.settings_of({"qa": {"face_model": "m/x.onnx", "face_threshold": 0.4}}, tmp_path)
    assert opts["model"] == tmp_path / "m" / "x.onnx" and opts["threshold"] == 0.4
    assert face_detect.settings_of({}, tmp_path)["model"] == tmp_path / face_detect.DEFAULT_MODEL


# ---- API 與介面 ----------------------------------------------------------------------

@pytest.fixture
def cfg(monkeypatch, tmp_path):
    data = {"providers": [], "comfy": {}, "lettering": {}, "qa": {"face_model": str(tmp_path / "no_model.onnx")}}
    monkeypatch.setattr(settings, "load", lambda path=None, root=None: dict(data, _path="test"))
    return data


def test_status_and_task_explain_why_detection_is_off(proj, cfg):
    root = str(proj.root)
    info = client.get("/api/qa/status", params={"project": root, "chapter": 1}).json()["faces"]
    assert info["ready"] is False and info["total"] == len(qa.chapter_images(proj, 1)) and info["done"] == 0 and info["reason"]
    done = wait(post("/api/task/qa_faces", {"project": root, "chapter": 1}).json()["id"])
    assert done["status"] == "error" and (info["reason"] in done["error"])


def test_task_runs_with_a_detector_and_status_counts(proj, cfg, monkeypatch):
    from server import tasks
    monkeypatch.setattr(tasks, "_face_tools", lambda c: ({"model": Path("x"), "threshold": 0.3, "iou": 0.7}, ""))
    monkeypatch.setattr(face_detect, "FaceDetector", lambda *a, **k: FakeDetector())
    root = str(proj.root)
    done = wait(post("/api/task/qa_faces", {"project": root, "chapter": 1, "picks_only": True}).json()["id"])
    assert done["status"] == "done", done
    assert done["result"]["text"].startswith("偵測 5 張、略過 0 張") and "letter" in done["result"]["refresh"]
    info = client.get("/api/qa/status", params={"project": root, "chapter": 1}).json()["faces"]
    assert info["ready"] is True and info["done"] == 5 and info["model"] == "fake_face"


def test_letter_page_and_config_are_wired():
    js = (ROOT / "web" / "static" / "letter.js").read_text(encoding="utf-8")
    assert "/api/qa/status" in js and "/api/task/qa_faces" in js and "lt-face-det" in js
    css = (ROOT / "web" / "static" / "app.css").read_text(encoding="utf-8")
    assert ".lt-face-det" in css
    example = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
    assert example["qa"]["face_model"] == ""                                   # F7：留空＝模型資料夾裡 face_variant 的位置
    assert face_detect.settings_of(example, ROOT)["model"] == ROOT / face_detect.DEFAULT_MODEL
    assert "qa" in settings.WRITABLE
    assert "models/" in (ROOT / ".gitignore").read_text(encoding="utf-8")
    core = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "t2c").glob("*.py"))
    assert "onnxruntime" not in core.replace("onnxruntime numpy", "")      # 選用依賴不進核心
