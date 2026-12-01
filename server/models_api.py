"""設定頁的「模型」分頁（F7）：推薦模型清單、背景下載（斷點續傳）、刪除、模型資料夾與自訂模型掃描。

下載走自己的任務佇列（common.model_runner，端點 /api/model_jobs/…），不會卡住出圖與 LLM 的佇列，
出圖跑到一半也能下載。核心在 t2c/modelhub.py（只用標準函式庫）；「臉框偵測用哪一個檔」在 config.json 的 qa 區塊。
"""
import time
from pathlib import Path

from fastapi import APIRouter, Body

from fekit import ApiError, JobError, JobStopped

from t2c import modelhub, settings

from . import settings_api
from .common import ROOT, model_runner

router = APIRouter()

JOB_KIND = "model_download:"


def _face(cfg):
    """臉框偵測現在用哪個檔、onnxruntime 有沒有裝。"""
    from t2c_extra import face_detect
    opts = face_detect.settings_of(cfg, ROOT)
    return {"model": str(opts["model"]), "exists": opts["model"].is_file(), "source": opts["source"],
            "variant": opts["variant"], "threshold": opts["threshold"],
            "available": face_detect.available(), "hint": "" if face_detect.available() else face_detect.missing_hint()}


def _downloads():
    """還沒結束的下載任務：{model_id: 任務摘要}。"""
    out = {}
    for job in model_runner.jobs():
        info = job.summary()
        kind = str(info.get("kind") or "")
        if kind.startswith(JOB_KIND) and info.get("status") in ("queued", "running"):
            out[kind[len(JOB_KIND):]] = info
    return out


def _payload(cfg):
    face = _face(cfg)
    data = modelhub.status(cfg, ROOT, active={"face": face["model"]})
    block = cfg.get("models") if isinstance(cfg.get("models"), dict) else {}
    data.update({"face": face, "downloads": _downloads(), "kinds": modelhub.KIND_LABELS,
                 "settings": {"dir": str(block.get("dir") or ""), "extra_dirs": list(block.get("extra_dirs") or [])},
                 "default_dir": str(Path(ROOT) / modelhub.DEFAULT_DIR), "config_path": str(settings_api.settings_path())})
    return data


@router.get("/api/models")
def models_read():
    return _payload(settings_api._cfg())


def _download_task(job, model_id, mdir):
    info = modelhub.find(model_id)
    job.say("下載到 %s" % mdir)

    last = [0.0]

    def progress(index, count, name, done, total):
        now = time.monotonic()
        if now - last[0] < 0.25 and done != total:     # 大檔一秒會回呼上百次，面板不需要那麼密
            return
        last[0] = now
        prefix = "[%d/%d] " % (index + 1, count) if count > 1 else ""
        size = "%.1f／%.1f MB" % (done / 1048576.0, total / 1048576.0) if total else "%.1f MB" % (done / 1048576.0)
        job.set(note="%s%s：%s" % (prefix, name, size), progress=(done, total) if total else None)

    try:
        result = modelhub.download_model(model_id, mdir, on_progress=progress, should_stop=lambda: job.stopping)
    except modelhub.DownloadStopped as error:
        raise JobStopped(str(error))
    except modelhub.ModelHubError as error:
        raise JobError(str(error))
    skipped = all(item.get("skipped") for item in result["files"].values())
    resumed = any(item.get("resumed_from") for item in result["files"].values())
    text = "%s：%s" % (info["name"], "已經下載過" if skipped else ("下載完成（接著上次的進度）" if resumed else "下載完成"))
    job.say(text)
    return {"text": text, "refresh": ["models"], "model_id": model_id, "files": result["files"]}


@router.post("/api/models/download")
def models_download(body: dict = Body(...)):
    model_id = str(body.get("model_id") or "").strip()
    try:
        info = modelhub.find(model_id)
    except modelhub.ModelHubError as error:
        raise ApiError(404, str(error), "no_model")
    if model_id in _downloads():
        raise ApiError(409, "「%s」已經在下載了" % info["name"], "busy")
    mdir = modelhub.models_dir(settings_api._cfg(), ROOT)
    try:
        mdir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise ApiError(400, "建立不了模型資料夾 %s：%s" % (mdir, error), "bad_dir")
    job = model_runner.start(_download_task, model_id, str(mdir), kind=JOB_KIND + model_id, title="下載模型：" + info["name"])
    return job.summary()


@router.post("/api/models/delete")
def models_delete(body: dict = Body(...)):
    model_id = str(body.get("model_id") or "").strip()
    try:
        info = modelhub.find(model_id)
    except modelhub.ModelHubError as error:
        raise ApiError(404, str(error), "no_model")
    if model_id in _downloads():
        raise ApiError(409, "「%s」還在下載，先按停止再刪" % info["name"], "busy")
    cfg = settings_api._cfg()
    try:
        removed = modelhub.delete_model(model_id, modelhub.models_dir(cfg, ROOT))
    except OSError as error:
        raise ApiError(400, "刪不掉：%s" % error, "delete_failed")
    data = _payload(cfg)
    data["removed"] = removed
    return data


@router.post("/api/models/use")
def models_use(body: dict = Body(...)):
    """臉框偵測改用某個模型：推薦模型（model_id）或自訂的 .onnx（path）。寫進 config.json 的 qa 區塊。"""
    model_id = str(body.get("model_id") or "").strip()
    path = str(body.get("path") or "").strip()
    if model_id:
        try:
            info = modelhub.find(model_id)
        except modelhub.ModelHubError as error:
            raise ApiError(404, str(error), "no_model")
        if info["kind"] != "face":
            raise ApiError(400, "「%s」不是臉框偵測模型" % info["name"], "bad_kind")
        # face_model 留空＝用模型資料夾裡這個 variant 的位置；換模型資料夾也不用再改
        patch = {"face_model": "", "face_variant": info["variant"], "face_threshold": info["threshold"]}
        label = info["name"]
    elif path:
        target = Path(path)
        if target.suffix.lower() != ".onnx":
            raise ApiError(400, "臉框偵測只能用 .onnx 模型：%s" % path, "bad_model")
        if not target.is_file():
            raise ApiError(400, "找不到檔案：%s" % path, "no_file")
        patch = {"face_model": str(target)}
        label = target.name
    else:
        raise ApiError(400, "要給 model_id 或 path", "bad_request")
    try:
        cfg = settings.save({"qa": patch}, path=settings_api.settings_path())
    except (ValueError, OSError) as error:
        raise ApiError(400, "寫不進設定檔：%s" % error, "write_failed")
    data = _payload(cfg)
    data["message"] = "臉框偵測改用：%s" % label
    return data
