"""V6b 看圖校對＋候選排序：彩色檢查、看圖模型的請求與回答、分數、排序、準確度、API 與出圖頁。

不需要 GPU，也不需要真的看圖模型：用一個假的 OpenAI 相容伺服器（照 llama-server 的串流格式回答），
它會把收到的圖解出來，確認是 JPEG data URL，再依圖的內容回答。
執行：python -m pytest tests/test_qa_review.py -q
"""
import base64
import io
import json
import re
import shutil
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402
from t2c import compose, gpu, llm, qa, settings, vision, workspace  # noqa: E402
from t2c.project import Project  # noqa: E402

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
    """範例專案＋範例的出圖與選圖（每格 3 張候選，共 15 張）。"""
    root = workspace.create_project(str(tmp_path / "comic"), "", sample=SAMPLE).root
    for name in ("renders", "picks"):
        shutil.copytree(SAMPLE / name, root / name)
    for extra in (root / "renders" / "ch001").glob("*__*.png"):     # 你本機的範例可能多了別的 profile 出的圖
        extra.unlink()
    return Project(root)


def paint_red(path):
    """把一張候選圖的右下角塗紅（模擬彩色殘留），回傳路徑。"""
    with Image.open(path) as image:
        rgb = image.convert("RGB")
    w, h = rgb.size
    rgb.paste((220, 30, 30), (w // 2, h // 2, w, h))
    rgb.save(path)
    return path


class FakeVision:
    """假的看圖模型（OpenAI 相容、串流）：一律回答 1 個人；圖裡有大片紅色時回答「有字」。
    fail_names：這幾次請求回 500（依請求順序，從 1 起算）。"""

    def __init__(self, fail_calls=()):
        self.requests, self.fail_calls = [], set(fail_calls)
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
                fake.requests.append(body)
                if len(fake.requests) in fake.fail_calls:
                    data = b'{"error": {"message": "model crashed"}}'
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                url = body["messages"][-1]["content"][1]["image_url"]["url"]
                raw = base64.b64decode(url.split(",", 1)[1])
                with Image.open(io.BytesIO(raw)) as image:
                    fmt, size = image.format, image.size
                    red = vision.color_ratio(image.copy()) > 0.05
                answer = {"people": 1, "crowd": False, "duplicate": False, "text": red,
                          "text_where": "red sign bottom right" if red else "", "_fmt": fmt, "_size": list(size)}
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for chunk in ({"choices": [{"delta": {"content": json.dumps(answer)}, "finish_reason": None}]},
                              {"choices": [{"delta": {}, "finish_reason": "stop"}]}):
                    self.wfile.write(("data: %s\n\n" % json.dumps(chunk)).encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/v1" % self.server.server_address[1]

    def provider(self):
        return {"id": "vl", "name": "Qwen3-VL（假）", "type": "openai", "base_url": self.url, "model": "qwen3-vl-8b",
                "key_env": "", "json_mode": True, "reasoning": {"adapter": "qwen_template"}}

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake_vl():
    server = FakeVision()
    yield server
    server.close()


# ---- 彩色檢查 ------------------------------------------------------------------------

def test_color_ratio_separates_gray_sepia_and_color(tmp_path):
    gray = Image.new("RGB", (300, 300), (128, 128, 128))
    sepia = Image.new("RGB", (300, 300), (236, 224, 204))           # 米色紙張：彩度 32 以下
    assert vision.color_ratio(gray) == 0 and vision.color_ratio(sepia) == 0
    spot = gray.copy()
    spot.paste((200, 40, 40), (0, 0, 30, 30))                       # 1% 的紅
    assert 0.008 < vision.color_ratio(spot) < 0.012
    path = tmp_path / "c.png"
    Image.new("RGB", (64, 64), (30, 90, 220)).save(path)
    assert vision.color_ratio(path) == 1.0


def test_sample_renders_are_monochrome_and_expectations_follow_the_storyboard(proj):
    expect = vision.expectations(proj, 1)
    assert expect["p001_k2"]["people"] == 0 and expect["p001_k5"]["people"] == 2 and expect["p001_k1"]["people"] == 1
    assert all(e["mono"] and e["text"] is False for e in expect.values())
    for path in qa.chapter_images(proj, 1):
        assert vision.color_ratio(path) == 0, path.name


def test_mono_and_converted_come_from_style_and_finish(proj):
    proj.config["style_preset"] = proj.config.get("style_preset") or ""
    proj.config["style"] = "Full color anime illustration"
    proj.config["meta"] = ["anime"]
    assert vision.mono_expected(proj)["mono"] is False
    proj.config["style"] = "Monochrome manga"
    proj.config["output"] = {"gray": False}
    proj.config["finish"] = {"mode": "off"}
    assert vision.mono_expected(proj) == {"mono": True, "converted": False}
    proj.config["finish"] = {"mode": "screentone"}
    assert vision.mono_expected(proj)["converted"] is True


# ---- 分數與排序 ------------------------------------------------------------------------

def test_score_is_computed_from_what_was_seen_and_what_the_panel_wants():
    want = {"people": 1, "text": False, "mono": True, "converted": False, "color_threshold": 0.01}
    assert qa.review_score({"color": 0.0, "people": 1, "text": False}, want) == {"score": 100, "issues": [], "checked": ["vision", "color"]}
    row = qa.review_score({"color": 0.2, "people": 2, "text": True, "text_where": "sign", "duplicate": True}, want)
    assert row["score"] == 0                                                       # 100−35−30−15−25 不會變負數
    assert [i["code"] for i in row["issues"]] == ["people", "text", "duplicate", "color"]
    assert row["issues"][0]["text"] == "人數 2（分鏡 1）" and row["issues"][1]["text"] == "多出文字：sign"
    assert qa.review_score({"people": 3}, want)["score"] == 50                         # 差 2 個人以上扣 50
    assert qa.review_score({"people": 1, "text": True}, dict(want, text=True))["score"] == 100   # 分鏡要 MOSS 畫字
    soft = qa.review_score({"color": 0.3}, dict(want, converted=True))
    assert soft["score"] == 100 and soft["issues"][0]["code"] == "color_soft" and soft["checked"] == ["color"]
    assert qa.review_score({"color": 0.3}, dict(want, mono=False))["issues"] == []    # 彩色作品不檢查
    assert qa.review_score(None, want)["score"] is None


def test_rank_puts_unreviewed_last_and_keeps_order_for_ties():
    names = ["a", "b", "c", "d"]
    reviews = {"b": {"score": 65}, "c": {"score": 100}, "d": {"score": 65}}
    assert qa.rank(names, reviews) == ["c", "b", "d", "a"]
    assert qa.best(names, reviews) == "c" and qa.best(names, {}) is None


def test_review_has_its_own_fingerprint_so_faces_cannot_revive_it(proj):
    path = qa.chapter_images(proj, 1)[0]
    data = qa.load(proj, 1)
    qa.record_review(data, path, "p001_k1", {"color": 0.0, "people": 1, "text": False})
    assert qa.review_for(data, path)["people"] == 1
    time.sleep(1.1)
    path.write_bytes(path.read_bytes() + b"\0")                     # 同 seed 重畫：大小、時間都變了
    qa.record_faces(data, path, [])                                 # 偵測臉框會更新 faces 的指紋…
    assert qa.faces_for(data, path) == []
    assert qa.review_for(data, path) is None                        # …但校對紀錄仍然作廢
    assert qa.review_missing(data, path, need_vision=False)


# ---- 看圖模型 ------------------------------------------------------------------------

def test_request_is_openai_multimodal_with_a_small_jpeg(proj, fake_vl):
    path = qa.chapter_images(proj, 1)[0]
    answer = vision.ask(fake_vl.provider(), path, max_side=512)
    assert answer == {"people": 1, "crowd": False, "duplicate": False, "text": False, "text_where": ""}
    body = fake_vl.requests[0]
    user = body["messages"][-1]["content"]
    assert body["messages"][0]["role"] == "system" and user[0]["type"] == "text" and "people" in user[0]["text"]
    assert user[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert body["temperature"] == 0.0 and body["response_format"] == {"type": "json_object"}
    assert body["chat_template_kwargs"] == {"enable_thinking": False}             # Qwen3：校對不開思考
    with Image.open(path) as image:
        assert max(image.size) > 512
    raw = base64.b64decode(user[1]["image_url"]["url"].split(",", 1)[1])
    with Image.open(io.BytesIO(raw)) as small:
        assert small.format == "JPEG" and max(small.size) == 512


def test_answers_are_normalized_and_bad_ones_are_rejected():
    assert vision.normalize_answer({"people": "2 people", "text": "false", "crowd": "yes"})["people"] == 2
    got = vision.normalize_answer({"people": 2.0, "text": "true", "text_where": "  a\nsign  "})
    assert got["text"] is True and got["text_where"] == "a sign" and got["crowd"] is False
    for bad in ([], {"text": True}, {"people": True}):
        with pytest.raises(vision.VisionError):
            vision.normalize_answer(bad)


def test_provider_must_be_named_explicitly():
    cfg = {"providers": [{"id": "deepseek"}, {"id": "vl"}], "default_provider": "deepseek", "stage_providers": {"qa": ""}}
    prov, why = vision.provider(cfg)
    assert prov is None and "看圖校對" in why                     # 不退回 DeepSeek
    cfg["stage_providers"]["qa"] = "vl"
    assert vision.provider(cfg)[0]["id"] == "vl"
    cfg["stage_providers"]["qa"] = "nope"
    assert vision.provider(cfg)[0] is None and "nope" in vision.provider(cfg)[1]
    assert "qa" in settings.STAGES


def test_gemini_gets_inline_image_parts():
    content = [{"type": "text", "text": "how many?"}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}]
    body = llm._gemini_build_body({"type": "gemini"}, [{"role": "system", "content": "sys"}, {"role": "user", "content": content}], json_mode=True)
    assert body["systemInstruction"] == {"parts": [{"text": "sys"}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "how many?"},
                                                           {"inline_data": {"mime_type": "image/jpeg", "data": "QUJD"}}]}]
    with pytest.raises(llm.LLMError):
        llm._gemini_build_body({}, [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "http://x/a.png"}}]}])


def test_token_estimate_does_not_count_base64():
    big = "data:image/jpeg;base64," + "A" * 200000
    msgs = [{"role": "user", "content": [{"type": "text", "text": "hi"}, {"type": "image_url", "image_url": {"url": big}}]}]
    assert llm.estimate_messages(msgs) < llm.IMAGE_TOKENS + 50


# ---- 整章 ------------------------------------------------------------------------

def test_review_chapter_flags_wrong_counts_text_and_color(proj, fake_vl):
    red = paint_red(compose.renders_dir(proj, 1) / compose.candidates(proj, 1, "p001_k3")[1])
    result = vision.review_chapter(proj, 1, prov=fake_vl.provider())
    assert (result["done"], result["skipped"], result["failed"], result["vision"]) == (15, 0, 0, True)
    scores = vision.chapter_scores(proj, 1)
    # 假模型一律說 1 個人：p001_k2（0 人）、p001_k5（2 人）三張都不對；塗紅的那張多出字＋彩色殘留
    assert result["issues"] == 3 + 3 + 1
    assert all(r["issues"][0]["code"] == "people" for r in scores["p001_k2"].values())
    hit = scores["p001_k3"][red.name]
    # 範例專案的畫風預設會轉灰階輸出，所以彩色只提醒（color_soft）、不扣分
    assert [i["code"] for i in hit["issues"]] == ["text", "color_soft"] and hit["score"] == 70
    ranked = qa.rank(compose.candidates(proj, 1, "p001_k3"), scores["p001_k3"])
    assert ranked[-1] == red.name and scores["p001_k3"][ranked[0]]["score"] == 100
    data = json.loads(qa.qa_path(proj, 1).read_text(encoding="utf-8"))
    assert data["review_model"] == "qwen3-vl-8b" and data["images"][red.name]["review"]["panel"] == "p001_k3"
    again = vision.review_chapter(proj, 1, prov=fake_vl.provider())                 # 第二次全部略過
    assert (again["done"], again["skipped"]) == (0, 15) and len(fake_vl.requests) == 15


def test_color_only_then_vision_later_and_picks_only(proj, fake_vl):
    first = vision.review_chapter(proj, 1)                                          # 沒有看圖模型
    assert first["done"] == 15 and first["vision"] is False and not fake_vl.requests
    picks = vision.review_chapter(proj, 1, prov=fake_vl.provider(), picks_only=True)
    assert (picks["done"], picks["skipped"]) == (5, 0) and len(fake_vl.requests) == 5   # 只補看圖、只做選定的 5 張
    chosen = {e["image"] for e in compose.load_picks(proj, 1).values()}
    data = qa.load(proj, 1)
    asked = {name for name, e in data["images"].items() if "people" in e.get("review", {})}
    assert asked == chosen


def test_model_failure_keeps_going_and_retries_next_time(proj):
    server = FakeVision(fail_calls={2})
    try:
        result = vision.review_chapter(proj, 1, prov=server.provider(), picks_only=True)
        assert (result["done"], result["failed"]) == (4, 1) and "model crashed" in result["errors"][0]
        again = vision.review_chapter(proj, 1, prov=server.provider(), picks_only=True)
        assert (again["done"], again["failed"], again["skipped"]) == (1, 0, 4)
    finally:
        server.close()


def test_evaluate_counts_hits_and_false_alarms(tmp_path):
    pred = {"a": {"people"}, "b": set(), "c": {"text"}, "d": {"people", "color"}, "x": set()}
    labels = {"a": {"people"}, "b": {"people"}, "c": set(), "d": {"people"}, "y": {"text"}}
    out = vision.evaluate(pred, labels)
    assert (out["images"], out["unlabeled"], out["unreviewed"]) == (4, 1, 1)
    people = out["codes"]["people"]
    assert (people["hits"], people["positives"], people["recall"], people["missed"]) == (2, 3, 0.667, ["b"])
    assert out["codes"]["text"]["false"] == ["c"] and out["codes"]["text"]["false_rate"] == 0.25
    assert out["codes"]["any"]["false_rate"] == 1.0
    path = tmp_path / "labels.json"
    path.write_text(json.dumps({"images": {"a": ["people"], "b": []}}), encoding="utf-8")
    assert vision.load_labels(path) == {"a": {"people"}, "b": set()}
    path.write_text(json.dumps({"images": {"a": ["nose"]}}), encoding="utf-8")
    with pytest.raises(vision.VisionError):
        vision.load_labels(path)


def test_cli_color_only_template_and_eval(proj, tmp_path, capsys, monkeypatch):
    sys.path.insert(0, str(ROOT / "tools"))
    import qa_panels
    monkeypatch.setattr(settings, "load", lambda path=None, root=None: {"providers": [], "_path": "test"})
    assert qa_panels.main([str(proj.root), "1"]) == 0
    assert "彩色校對 15 張" in capsys.readouterr().out
    labels = tmp_path / "l.json"
    assert qa_panels.main([str(proj.root), "1", "--template", str(labels)]) == 0
    data = json.loads(labels.read_text(encoding="utf-8"))
    assert len(data["images"]) == 15 and all(v == [] for v in data["images"].values())
    data["images"][next(iter(data["images"]))] = ["people"]
    labels.write_text(json.dumps(data), encoding="utf-8")
    assert qa_panels.main([str(proj.root), "1", "--eval", str(labels)]) == 0
    out = capsys.readouterr().out
    assert "比對 15 張" in out and "漏掉" in out


# ---- API 與介面 ------------------------------------------------------------------------

@pytest.fixture
def cfg(monkeypatch, tmp_path):
    data = {"providers": [], "comfy": {"url": "http://127.0.0.1:9"}, "lettering": {}, "stage_providers": {},
            "qa": {"face_model": str(tmp_path / "no_model.onnx")}}
    monkeypatch.setattr(settings, "load", lambda path=None, root=None: dict(data, _path="test"))
    return data


def test_status_without_vision_model_and_color_only_task(proj, cfg):
    root = str(proj.root)
    info = client.get("/api/qa/status", params={"project": root, "chapter": 1}).json()["review"]
    assert info["vision"] is False and info["total"] == 15 and info["color_done"] == 0 and "看圖校對" in info["reason"]
    done = wait(post("/api/task/qa_review", {"project": root, "chapter": 1}).json()["id"])
    assert done["status"] == "done", done
    assert done["result"]["text"].startswith("彩色校對 15 張") and done["result"]["refresh"] == ["panels"]
    info = client.get("/api/qa/status", params={"project": root, "chapter": 1}).json()["review"]
    assert info["color_done"] == 15 and info["vision_done"] == 0


def test_task_with_local_vision_frees_comfy_and_panels_carry_scores(proj, cfg, fake_vl, monkeypatch):
    freed = []
    monkeypatch.setattr(gpu, "comfy_free", lambda url, timeout=5.0: freed.append(url) or True)
    cfg["providers"] = [fake_vl.provider()]
    cfg["stage_providers"] = {"qa": "vl"}
    root = str(proj.root)
    done = wait(post("/api/task/qa_review", {"project": root, "chapter": 1, "picks_only": True}).json()["id"])
    assert done["status"] == "done", done
    assert done["result"]["text"].startswith("看圖＋彩色校對 5 張") and freed == ["http://127.0.0.1:9"]
    info = client.get("/api/qa/status", params={"project": root, "chapter": 1}).json()["review"]
    assert info["vision"] and info["local"] and info["vision_done"] == 5 and info["model"] == "qwen3-vl-8b"
    panels = client.get("/api/chapter/panels", params={"project": root, "chapter": 1}).json()["panels"]
    by_id = {p["id"]: p for p in panels}
    chosen = by_id["p001_k2"]["pick"]["image"]
    cand = next(c for c in by_id["p001_k2"]["candidates"] if c["file"] == chosen)
    assert cand["qa"]["score"] == 65 and cand["qa"]["issues"][0]["text"] == "人數 1（分鏡 0）"
    others = [c for c in by_id["p001_k2"]["candidates"] if c["file"] != chosen]
    assert all(c["qa"] is None for c in others)                    # 沒校對過的候選：qa 是 null


def test_panels_page_and_settings_are_wired():
    js = (ROOT / "web" / "static" / "panels.js").read_text(encoding="utf-8")
    for needle in ("/api/qa/status", "/api/task/qa_review", "依校對分數排序", "只看有問題", "render.qasort", "color_only"):
        assert needle in js, needle
    sjs = (ROOT / "web" / "static" / "settings.js").read_text(encoding="utf-8")
    assert 'qa: "看圖校對"' in sjs and "只做彩色檢查" in sjs
    example = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
    assert "qa" in example["stage_providers"] and example["qa"]["color_threshold"] == vision.DEFAULT_COLOR_THRESHOLD
    assert example["qa"]["vision_max_side"] == vision.DEFAULT_MAX_SIDE
