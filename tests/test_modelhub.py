"""F7 模型設定與下載：t2c/modelhub.py（斷點續傳、刪除、掃描）、/api/models 與設定頁的模型分頁。

下載都對本機的假伺服器（http.server），不連外網。執行：python -m pytest tests/test_modelhub.py
"""
import copy
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402
from server import models_api, settings_api, tasks  # noqa: E402
from t2c import modelhub, settings  # noqa: E402
from t2c_extra import face_detect  # noqa: E402

client = TestClient(app_module.app, base_url="http://127.0.0.1")
PAYLOAD = bytes(range(256)) * 4096            # 1 MiB，每個位置的內容都不一樣，接錯位置一定比對得出來


# ---- 假伺服器 ------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    payload = PAYLOAD
    honor_range = True
    cut_after = None          # 這一次只送這麼多就斷線（之後恢復正常）
    delay = 0.0               # 每 64 KB 停一下（讓測試來得及按停止）
    status_override = None
    hits = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        cls = type(self)
        rng = self.headers.get("Range")
        cls.hits.append((self.path, rng))
        if cls.status_override:
            self.send_response(cls.status_override)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data, start = cls.payload, 0
        total = len(data)
        if rng and cls.honor_range:
            start = int(re.match(r"bytes=(\d+)-", rng).group(1))
            if start >= total:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % total)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, total - 1, total))
        else:
            self.send_response(200)
        body = data[start:]
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        limit = cls.cut_after
        cls.cut_after = None
        sent = 0
        for i in range(0, len(body), 65536):
            piece = body[i:i + 65536]
            if limit is not None and sent + len(piece) > limit:
                self.wfile.write(piece[:limit - sent])
                self.wfile.flush()
                self.close_connection = True
                return
            self.wfile.write(piece)
            sent += len(piece)
            if cls.delay:
                time.sleep(cls.delay)


@pytest.fixture
def server():
    class H(Handler):
        hits = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    H.url = "http://127.0.0.1:%d/model.onnx" % httpd.server_address[1]
    yield H
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch):
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")


# ---- 下載與續傳 ----------------------------------------------------------------------

def test_interrupted_download_resumes_from_the_part_file(server, tmp_path):
    dst = tmp_path / "m" / "model.onnx"
    server.cut_after = 300_000
    with pytest.raises(modelhub.ModelHubError, match="再按一次下載會接著抓"):
        modelhub.download_file(server.url, dst)
    part = dst.with_name("model.onnx.part")
    assert not dst.exists() and part.is_file() and 0 < part.stat().st_size <= 300_000
    kept = part.stat().st_size

    seen = []
    result = modelhub.download_file(server.url, dst, min_bytes=1000, on_progress=lambda d, t: seen.append((d, t)))
    assert dst.read_bytes() == PAYLOAD and not part.exists()
    assert result["resumed_from"] == kept and result["size_bytes"] == len(PAYLOAD)
    assert server.hits[-1][1] == "bytes=%d-" % kept                      # 第二次真的送了 Range
    assert seen[0] == (kept, len(PAYLOAD)) and seen[-1] == (len(PAYLOAD), len(PAYLOAD))


def test_server_without_range_support_restarts_from_zero(server, tmp_path):
    dst = tmp_path / "model.onnx"
    dst.with_name("model.onnx.part").write_bytes(b"garbage" * 1000)
    server.honor_range = False
    result = modelhub.download_file(server.url, dst)
    assert dst.read_bytes() == PAYLOAD and result["resumed_from"] == 0


def test_complete_part_file_is_finalised_on_416(server, tmp_path):
    dst = tmp_path / "model.onnx"
    dst.with_name("model.onnx.part").write_bytes(PAYLOAD)               # 上次抓完、還沒換名就被關掉
    result = modelhub.download_file(server.url, dst)
    assert dst.read_bytes() == PAYLOAD and result["resumed_from"] == len(PAYLOAD)
    assert len(server.hits) == 1


def test_too_small_file_is_rejected_and_part_removed(server, tmp_path):
    dst = tmp_path / "model.onnx"
    with pytest.raises(modelhub.ModelHubError, match="檔案大小不對"):
        modelhub.download_file(server.url, dst, min_bytes=len(PAYLOAD) + 1)
    assert not dst.exists() and not dst.with_name("model.onnx.part").exists()


def test_http_error_is_reported(server, tmp_path):
    server.status_override = 404
    with pytest.raises(modelhub.ModelHubError, match="HTTP 404"):
        modelhub.download_file(server.url, tmp_path / "x.onnx")


def test_stop_keeps_the_part_file_for_later(server, tmp_path):
    dst = tmp_path / "model.onnx"
    state = {"n": 0}

    def stop():
        state["n"] += 1
        return state["n"] > 2

    with pytest.raises(modelhub.DownloadStopped, match="保留"):
        modelhub.download_file(server.url, dst, should_stop=stop)
    part = dst.with_name("model.onnx.part")
    assert part.is_file() and part.stat().st_size == 2 * modelhub.CHUNK
    modelhub.download_file(server.url, dst)
    assert dst.read_bytes() == PAYLOAD


# ---- 推薦清單、狀態、刪除、掃描 -------------------------------------------------------

@pytest.fixture
def catalog(monkeypatch, server):
    """推薦清單的網址換成假伺服器；min_bytes 配合 1 MiB 的假模型。"""
    items = copy.deepcopy(modelhub.CATALOG)
    for item in items:
        for f in item["files"]:
            f["url"] = server.url
            f["min_bytes"] = 1000
    monkeypatch.setattr(modelhub, "CATALOG", items)
    return items


def test_download_model_status_and_delete(catalog, tmp_path):
    root = tmp_path / "tool"
    cfg = {"models": {"dir": str(tmp_path / "shared")}}
    mdir = modelhub.models_dir(cfg, root)
    assert mdir == tmp_path / "shared"
    face_path = face_detect.settings_of(cfg, root)["model"]
    item = modelhub.status(cfg, root, active={"face": face_path})["recommended"][0]
    assert item["id"] == "anime_face_v1_4_s" and not item["exists"] and not item["active"]

    modelhub.download_model("anime_face_v1_4_s", mdir)
    assert (mdir / "anime_face" / "model.onnx").read_bytes() == PAYLOAD
    again = modelhub.download_model("anime_face_v1_4_s", mdir)
    assert again["files"]["onnx"]["skipped"] is True                    # 已經有了就略過

    data = modelhub.status(cfg, root, active={"face": face_path})
    first, second = data["recommended"]
    assert first["exists"] and first["active"] and first["size_mb"] == 1.0
    assert not second["exists"] and not second["active"]

    (mdir / "anime_face" / "face_detect_v1.4_n").mkdir(parents=True)
    (mdir / "anime_face" / "face_detect_v1.4_n" / "model.onnx.part").write_bytes(b"x" * 2048)
    second = modelhub.status(cfg, root)["recommended"][1]
    assert second["partial"] and not second["exists"]
    assert modelhub.delete_model("anime_face_v1_4_n", mdir) == 1
    assert not (mdir / "anime_face" / "face_detect_v1.4_n").exists()     # 空掉的子資料夾一起刪
    assert modelhub.delete_model("anime_face_v1_4_s", mdir) == 1
    assert mdir.is_dir() and not (mdir / "anime_face").exists()           # 模型資料夾本身留著

    with pytest.raises(modelhub.ModelHubError, match="沒有這個模型"):
        modelhub.delete_model("nope", mdir)


def test_scan_lists_custom_models_in_extra_dirs(tmp_path):
    root = tmp_path / "tool"
    mdir = root / "models"
    (mdir / "anime_face").mkdir(parents=True)
    (mdir / "anime_face" / "model.onnx").write_bytes(b"1")              # 推薦清單的檔：不列在自訂
    (mdir / "my_face.onnx").write_bytes(b"12")
    (mdir / "notes.txt").write_text("x")
    other = tmp_path / "novel-studio" / "models"
    (other / "wd14" / "tagger").mkdir(parents=True)
    (other / "Qwen.gguf").write_bytes(b"123")
    (other / "half.gguf.part").write_bytes(b"1")
    (other / "wd14" / "tagger" / "model.onnx").write_bytes(b"1")
    (other / "a" / "b" / "c" / "d").mkdir(parents=True)
    (other / "a" / "b" / "c" / "d" / "deep.onnx").write_bytes(b"1")    # 第四層：不找

    cfg = {"models": {"extra_dirs": [str(other), "", str(other), "models"]}}
    assert modelhub.extra_dirs(cfg, root) == [other]                    # 空白、重複、和模型資料夾相同的拿掉
    data = modelhub.status(cfg, root)
    names = {(Path(f["dir"]).name, f["rel"].replace("\\", "/"), f["partial"]) for f in data["custom"]}
    assert names == {("models", "my_face.onnx", False), ("models", "Qwen.gguf", False),
                     ("models", "half.gguf.part", True), ("models", "wd14/tagger/model.onnx", False)}
    assert data["extra_dirs"] == [{"path": str(other), "exists": True}]
    assert modelhub.scan([other], limit=2)[1] is True                   # 截斷


def test_face_detect_rules_match_the_catalog(tmp_path):
    """face_detect 不 import t2c（t2vn 單獨複製它），規則另寫一份：要和推薦清單一致。"""
    for item in modelhub.CATALOG:
        if item["kind"] != "face":
            continue
        assert face_detect.relpath(item["variant"]) == item["files"][0]["relpath"]
        assert face_detect.THRESHOLDS[item["variant"]] == item["threshold"]
        assert item["files"][0]["url"] == face_detect.MODEL_URL % item["variant"]
    for cfg in ({}, {"models": {"dir": "m2"}}, {"models": {"dir": str(tmp_path / "abs")}}, {"models": "bad"}):
        assert face_detect.models_dir(cfg, tmp_path) == modelhub.models_dir(cfg, tmp_path)
    src = (ROOT / "t2c_extra" / "face_detect.py").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(from|import)\s+t2c\b", src, re.M)


def test_face_settings_follow_the_models_dir(tmp_path):
    opts = face_detect.settings_of({"models": {"dir": str(tmp_path / "shared")}, "qa": {"face_variant": "face_detect_v1.4_n"}}, tmp_path)
    assert opts["model"] == tmp_path / "shared" / "anime_face" / "face_detect_v1.4_n" / "model.onnx"
    assert opts["threshold"] == 0.278 and opts["source"] == "catalog"
    legacy = face_detect.settings_of({"models": {"dir": "elsewhere"}, "qa": {"face_model": "models/anime_face/model.onnx"}}, tmp_path)
    assert legacy["model"] == tmp_path / "models" / "anime_face" / "model.onnx" and legacy["source"] == "custom"


def test_settings_accepts_and_checks_the_models_block(tmp_path):
    assert "models" in settings.WRITABLE
    path = tmp_path / "config.json"
    saved = settings.save({"models": {"dir": "D:/m", "extra_dirs": ["E:/x"]}}, path=path)
    assert saved["models"] == {"dir": "D:/m", "extra_dirs": ["E:/x"]}
    for bad in ({"models": "x"}, {"models": {"dir": 3}}, {"models": {"extra_dirs": "E:/x"}}, {"models": {"extra_dirs": [1]}}):
        with pytest.raises(ValueError, match="models"):
            settings.save(bad, path=path)


# ---- API ------------------------------------------------------------------------------

def token():
    html = client.get("/").text
    return re.search(r'name="fe-token" content="([^"]+)"', html).group(1)


def post(path, body):
    return client.post(path, json=body, headers={"X-FE-Token": token()})


def wait_model_job(job_id, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        job = client.get("/api/model_jobs/%s" % job_id).json()
        if job["status"] in ("done", "error", "stopped"):
            return job
        time.sleep(0.05)
    raise AssertionError("下載任務沒有結束")


@pytest.fixture
def config(monkeypatch, tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"providers": [], "comfy": {}, "lettering": {},
                                "models": {"dir": str(tmp_path / "models")}, "qa": {"color_threshold": 0.02}}), encoding="utf-8")
    monkeypatch.setattr(settings_api, "settings_path", lambda: path)
    real = settings.load
    monkeypatch.setattr(settings, "load", lambda path_=None, root=None, **k: real(path=path))
    return path


def test_api_download_use_and_delete(config, catalog, tmp_path):
    data = client.get("/api/models").json()
    assert data["models_dir"] == str(tmp_path / "models") and [r["id"] for r in data["recommended"]] == ["anime_face_v1_4_s", "anime_face_v1_4_n"]
    assert data["face"]["source"] == "catalog" and not data["face"]["exists"]

    job = post("/api/models/download", {"model_id": "anime_face_v1_4_n"}).json()
    assert job["kind"] == "model_download:anime_face_v1_4_n"
    done = wait_model_job(job["id"])
    assert done["status"] == "done", done
    assert done["result"]["text"].endswith("下載完成") and done["result"]["refresh"] == ["models"]
    target = tmp_path / "models" / "anime_face" / "face_detect_v1.4_n" / "model.onnx"
    assert target.read_bytes() == PAYLOAD
    assert all(j["kind"] != job["kind"] for j in client.get("/api/jobs").json()["jobs"])   # 不在出圖的佇列

    used = post("/api/models/use", {"model_id": "anime_face_v1_4_n"}).json()
    qa = json.loads(config.read_text(encoding="utf-8"))["qa"]
    assert qa == {"color_threshold": 0.02, "face_model": "", "face_variant": "face_detect_v1.4_n", "face_threshold": 0.278}
    assert used["face"]["model"] == str(target) and used["face"]["exists"]
    assert [r["active"] for r in used["recommended"]] == [False, True]
    opts, why = tasks._face_tools(json.loads(config.read_text(encoding="utf-8")))
    if face_detect.available():
        assert opts["model"] == target and why == ""                     # 嵌字分頁的偵測用的就是這個檔

    custom = tmp_path / "models" / "mine.onnx"
    custom.write_bytes(b"x")
    used = post("/api/models/use", {"path": str(custom)}).json()
    assert used["face"]["source"] == "custom" and json.loads(config.read_text(encoding="utf-8"))["qa"]["face_model"] == str(custom)
    assert post("/api/models/use", {"path": str(tmp_path / "x.gguf")}).status_code == 400
    assert post("/api/models/use", {"path": str(tmp_path / "missing.onnx")}).status_code == 400

    removed = post("/api/models/delete", {"model_id": "anime_face_v1_4_n"}).json()
    assert removed["removed"] == 1 and not target.exists()
    assert post("/api/models/delete", {"model_id": "nope"}).status_code == 404
    assert post("/api/models/download", {"model_id": "nope"}).status_code == 404


def test_api_stop_then_resume(config, catalog, server, tmp_path):
    server.delay = 0.05
    job = post("/api/models/download", {"model_id": "anime_face_v1_4_s"}).json()
    assert post("/api/models/download", {"model_id": "anime_face_v1_4_s"}).status_code == 409   # 同一個不重複下載
    assert post("/api/models/delete", {"model_id": "anime_face_v1_4_s"}).status_code == 409     # 下載中不刪
    end = time.time() + 10
    while time.time() < end:
        part = tmp_path / "models" / "anime_face" / "model.onnx.part"
        if part.is_file() and part.stat().st_size > 0:
            break
        time.sleep(0.02)
    assert post("/api/model_jobs/%s/stop" % job["id"], {}).status_code == 200
    stopped = wait_model_job(job["id"])
    assert stopped["status"] == "stopped"
    item = client.get("/api/models").json()["recommended"][0]
    assert item["partial"] and not item["exists"] and client.get("/api/models").json()["downloads"] == {}

    server.delay = 0
    done = wait_model_job(post("/api/models/download", {"model_id": "anime_face_v1_4_s"}).json()["id"])
    assert done["status"] == "done" and "接著上次的進度" in done["result"]["text"]
    assert (tmp_path / "models" / "anime_face" / "model.onnx").read_bytes() == PAYLOAD
    assert any(rng for _, rng in server.hits)                           # 第二次帶了 Range


def test_api_reports_download_errors(config, catalog, server):
    server.status_override = 500
    done = wait_model_job(post("/api/models/download", {"model_id": "anime_face_v1_4_s"}).json()["id"])
    assert done["status"] == "error" and "HTTP 500" in done["error"]


def test_missing_face_model_points_to_the_models_tab(tmp_path):
    opts, why = tasks._face_tools({"models": {"dir": str(tmp_path)}})
    if face_detect.available():
        assert opts is None and "設定 → 模型" in why and str(tmp_path) in why


def test_settings_page_has_the_models_tab():
    js = (ROOT / "web" / "static" / "settings.js").read_text(encoding="utf-8")
    for needle in ('["models", "模型"]', "/api/models", "/api/models/download", "/api/models/delete",
                   "/api/models/use", "/api/model_jobs", "FE.jobs.watch", "設為臉框模型", "續傳", "t2c-dlbar"):
        assert needle in js, needle
    assert ".t2c-dlbar" in (ROOT / "web" / "static" / "app.css").read_text(encoding="utf-8")
    example = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
    assert example["models"]["dir"] == "" and example["models"]["extra_dirs"] == []
    assert any(getattr(r, "path", "").startswith("/api/model_jobs") for r in app_module.app.routes)
