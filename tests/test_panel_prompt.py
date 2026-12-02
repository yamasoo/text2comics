"""1.23.0：出圖分頁看得到、改得了這一格送給 ComfyUI 的提示詞（分鏡格子的 prompt 欄位）。

追加（add／negative_add）接在自動產生的後面；整段取代（replace／negative_replace）原樣送出。改了會列成過期格。
"""
import json
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402
from t2c import adapt, comfy, compile as t2c_compile, render, settings, stale  # noqa: E402
from t2c.compile import CompileError, compile_chapter, save_job  # noqa: E402
from t2c.project import Project  # noqa: E402

SAMPLE = ROOT / "examples" / "sample_comic"
client = TestClient(app_module.app, base_url="http://127.0.0.1")


@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "comic"
    shutil.copytree(SAMPLE, root, ignore=shutil.ignore_patterns("renders", "pages", "out", "build"))
    return Project(root)


def set_prompt(project, panel_id, edit):
    path = project.storyboard_path(1)
    board = json.loads(path.read_text(encoding="utf-8"))
    for page in board["pages"]:
        for panel in page["panels"]:
            if panel["id"] == panel_id:
                if edit is None:
                    panel.pop("prompt", None)
                else:
                    panel["prompt"] = edit
    path.write_text(json.dumps(board, ensure_ascii=False, indent=2), encoding="utf-8")


def job_of(project, panel_id="p001_k1"):
    return next(j for j in compile_chapter(project, project.load_storyboard(1)) if j["id"] == panel_id)


# ---- 核心 ------------------------------------------------------------------------------

def test_add_appends_to_the_panel_caption_and_keeps_json(proj):
    before = job_of(proj)
    assert before["prompt"] == before["auto_prompt"] and before["prompt_edit"] == {}
    set_prompt(proj, "p001_k1", {"add": "dramatic rim light", "negative_add": "extra fingers"})
    job = job_of(proj)
    doc = json.loads(job["prompt"])
    assert doc["summary"]["caption"].endswith("Dramatic rim light.")
    assert doc["items"] == json.loads(job["auto_prompt"])["items"]          # 角色框不動
    assert job["auto_prompt"] == before["auto_prompt"]                      # 自動產生的那份不受影響
    assert t2c_compile.final_negative(job).endswith(", extra fingers")
    assert t2c_compile.final_negative(job_of(proj, "p001_k2")) == job["negative"]   # 別格不受影響


def test_replace_is_sent_verbatim(proj):
    set_prompt(proj, "p001_k1", {"replace": "  1girl, rooftop, night  ", "negative_replace": "lowres", "add": "ignored"})
    job = job_of(proj)
    assert job["prompt"] == "1girl, rooftop, night"                         # 取代優先於追加，前後空白去掉
    assert t2c_compile.final_negative(job, {"negative": "profile neg"}) == "lowres"


def test_negative_falls_back_to_the_profile(proj):
    job = dict(job_of(proj), negative="")
    assert t2c_compile.final_negative(job, {"negative": "bad hands"}) == "bad hands"
    job["prompt_edit"] = {"negative_add": "blurry"}
    assert t2c_compile.final_negative(job, {"negative": "bad hands,"}) == "bad hands, blurry"
    assert t2c_compile.final_negative(job, {}) == "blurry"


@pytest.mark.parametrize("bad, message", [
    ("text", "prompt 要是物件"),
    ({"extra": "x"}, "prompt 只能有"),
    ({"add": 3}, "prompt.add 要是文字"),
])
def test_bad_prompt_field_is_a_compile_error(proj, bad, message):
    set_prompt(proj, "p001_k1", bad)
    with pytest.raises(CompileError, match=message):
        job_of(proj)


def test_empty_edits_are_ignored(proj):
    set_prompt(proj, "p001_k1", {"add": "  ", "replace": None})
    job = job_of(proj)
    assert job["prompt_edit"] == {} and job["prompt"] == job["auto_prompt"]
    assert job["fingerprint"]["prompt_edit"] == "" and job["fingerprint"]["negative"] == ""


def test_editing_the_prompt_marks_the_panel_stale(proj):
    jobs = compile_chapter(proj, proj.load_storyboard(1))
    build = proj.out_dir("build", "ch001")
    for job in jobs:
        save_job(build, job)                                               # 假裝整章都畫過了
    saved = json.loads((build / "p001_k1.prompt.json").read_text(encoding="utf-8"))
    assert "auto_prompt" not in saved and "prompt" not in saved
    assert stale.chapter(proj, 1) == []
    set_prompt(proj, "p001_k1", {"negative_add": "extra fingers"})
    rows = stale.chapter(proj, 1)
    assert [r["id"] for r in rows] == ["p001_k1"]
    assert [r["source"] for r in rows[0]["reasons"]] == ["negative"]
    set_prompt(proj, "p001_k1", {"add": "rain"})
    sources = [r["source"] for r in stale.chapter(proj, 1)[0]["reasons"]]
    assert sources == ["prompt_edit"]


def test_old_fingerprints_without_the_new_keys_are_not_stale():
    old = {"style": "a", "location": "", "characters": {}, "prompt": "p"}
    new = dict(old, prompt_edit="", negative="")
    assert stale.compare(old, new) == []


def test_render_sends_the_edited_prompts(proj, monkeypatch):
    set_prompt(proj, "p001_k1", {"add": "rain", "negative_add": "extra fingers"})
    sent = []

    def fake_prepare(wf, positive, negative, seed, width, height, **kw):
        sent.append((positive, negative))
        return {}, "9"

    monkeypatch.setattr(comfy, "prepare", fake_prepare)
    monkeypatch.setattr(comfy, "run", lambda *a, **k: _png())
    monkeypatch.setattr(comfy, "load_workflow", lambda path: {})
    cfg = {"comfy": {"url": "http://127.0.0.1:1", "presets": {"final": {}}, "default_preset": "final"}}
    jobs = render.chapter_jobs(proj, 1, panel="p001_k1")
    render.render_jobs(proj, 1, jobs, cfg)
    assert sent and all(json.loads(p)["summary"]["caption"].endswith("Rain.") for p, _ in sent)
    assert all(n.endswith(", extra fingers") for _, n in sent)


def _png():
    from io import BytesIO
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (8, 8)).save(buf, "PNG")
    return buf.getvalue()


def test_llm_storyboards_cannot_set_prompt():
    """改編流程只收 9 個欄位：模型寫的 prompt 會被丟掉並提醒（人才能改提示詞）。"""
    assert "prompt" not in adapt.PANEL_FIELDS


# ---- API ------------------------------------------------------------------------------

def token():
    return re.search(r'name="fe-token" content="([^"]+)"', client.get("/").text).group(1)


def post(path, body):
    return client.post(path, json=body, headers={"X-FE-Token": token()})


# 這組 API 測試看的是 MOSS 的 JSON：固定成 MOSS 的設定，不要吃到使用者 config.json 的 default_profile（P4 修：
# 使用者的預設是 anima 時，P3 之後 API 回的是 Anima 的標籤＋句子，json.loads 會失敗）。
MOSS_CFG = {"comfy": {"url": "http://127.0.0.1:1", "default_profile": "moss",
                      "profiles": {"moss": {"kind": "moss", "models": {"unet": "m.safetensors"},
                                            "presets": {"final": {"steps": 25}}, "default_preset": "final"}}}}


@pytest.fixture
def moss_cfg(monkeypatch):
    monkeypatch.setattr(settings, "load", lambda path=None, root=None: dict(MOSS_CFG, _path="test"))
    return MOSS_CFG


def test_api_reads_and_saves_panel_prompts(proj, moss_cfg):
    base = {"project": str(proj.root), "chapter": 1, "panel": "p001_k1"}
    info = client.get("/api/chapter/panel_prompt", params=base).json()
    assert info["positive"] == info["auto_positive"] and info["edit"] == {"add": "", "negative_add": "", "replace": "", "negative_replace": ""}
    assert info["seeds"] and info["width"] > 0 and info["kind"] == "moss"

    saved = post("/api/chapter/panel_prompt", dict(base, edit={"add": "rain", "negative_add": "blurry"})).json()
    assert json.loads(saved["positive"])["summary"]["caption"].endswith("Rain.")
    assert saved["negative"].endswith(", blurry") and saved["auto_negative"] == info["auto_negative"]
    board = json.loads(proj.storyboard_path(1).read_text(encoding="utf-8"))
    assert board["pages"][0]["panels"][0]["prompt"] == {"add": "rain", "negative_add": "blurry"}
    rows = client.get("/api/chapter/panels", params={"project": str(proj.root), "chapter": 1}).json()["panels"]
    assert {r["id"]: r["prompt_edit"] for r in rows}["p001_k1"] == ["add", "negative_add"]

    replaced = post("/api/chapter/panel_prompt", dict(base, edit={"replace": "not json"})).json()
    assert replaced["positive"] == "not json"
    assert any("不會跟著視覺聖經" in w for w in replaced["warnings"])

    cleared = post("/api/chapter/panel_prompt", dict(base, edit={"add": "", "replace": ""})).json()
    assert cleared["positive"] == cleared["auto_positive"]
    board = json.loads(proj.storyboard_path(1).read_text(encoding="utf-8"))
    assert "prompt" not in board["pages"][0]["panels"][0]                  # 全部清空就拿掉欄位


def test_api_rejects_bad_requests(proj):
    base = {"project": str(proj.root), "chapter": 1}
    assert post("/api/chapter/panel_prompt", dict(base, panel="p001_k1", edit={"bogus": "x"})).status_code == 400
    assert post("/api/chapter/panel_prompt", dict(base, panel="p001_k1", edit="x")).status_code == 400
    assert post("/api/chapter/panel_prompt", dict(base, panel="p099_k9", edit={})).status_code == 404
    assert client.get("/api/chapter/panel_prompt", params=base).status_code == 400


def test_render_tab_has_the_prompt_editor():
    js = (ROOT / "web" / "static" / "panels.js").read_text(encoding="utf-8")
    for needle in ("/api/chapter/panel_prompt", "實際送出：正向（唯讀）", "追加：正向", "追加：負向", "整段取代（進階）",
                   "存這一格的提示詞", "還原成自動產生的", "已手動修改", "複製自動產生的"):
        assert needle in js, needle
    assert "innerHTML" not in js
