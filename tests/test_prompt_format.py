"""P3（1.24.0）：Anima 專用的提示詞格式。

profile 的 prompt_format（auto／moss／anima；auto 跟著 kind）決定送出的提示詞：MOSS 收 JSON，
Anima 收「前綴標籤＋人數標籤、整格描述、每個角色一段 Left side of the image: 1girl, 外觀…」。
指紋記格式：Anima 已經畫的圖會變過期，MOSS 的不受影響。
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
from t2c import comfy, compile as t2c_compile, look, promptfmt, render, settings, stale  # noqa: E402
from t2c.compile import apply_format, compile_chapter, save_job  # noqa: E402
from t2c.project import Project  # noqa: E402

SAMPLE = ROOT / "examples" / "sample_comic"
client = TestClient(app_module.app, base_url="http://127.0.0.1")

ANIMA = {"kind": "anima"}
MOSS = {"kind": "moss"}
PROFILES = {
    "moss": {"kind": "moss", "models": {"unet": "m.safetensors"}, "presets": {"final": {"steps": 25}}, "default_preset": "final"},
    "anima": {"kind": "anima", "models": {"unet": "a.safetensors"}, "presets": {"final": {"steps": 12}}, "default_preset": "final"},
}


def cfg_with(default="anima", **extra):
    profiles = json.loads(json.dumps(PROFILES))
    for name, fields in extra.items():
        profiles[name].update(fields)
    return {"comfy": {"url": "http://127.0.0.1:1", "default_profile": default, "profiles": profiles}}


@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "comic"
    shutil.copytree(SAMPLE, root, ignore=shutil.ignore_patterns("renders", "pages", "out", "build"))
    return Project(root)


def jobs_of(project):
    return {j["id"]: j for j in compile_chapter(project, project.load_storyboard(1))}


def set_prompt(project, panel_id, edit):
    path = project.storyboard_path(1)
    board = json.loads(path.read_text(encoding="utf-8"))
    for page in board["pages"]:
        for panel in page["panels"]:
            if panel["id"] == panel_id:
                panel["prompt"] = edit
    path.write_text(json.dumps(board, ensure_ascii=False, indent=2), encoding="utf-8")


# ---- 格式的選擇 -------------------------------------------------------------------------

@pytest.mark.parametrize("profile, want", [
    (None, "moss"), ({}, "moss"), (MOSS, "moss"), (ANIMA, "anima"),
    ({"kind": "anima", "prompt_format": "moss"}, "moss"), ({"kind": "moss", "prompt_format": "anima"}, "anima"),
    ({"kind": "anima", "prompt_format": "auto"}, "anima"), ({"kind": "anima", "prompt_format": "bogus"}, "anima"),
])
def test_format_follows_kind_unless_overridden(profile, want):
    assert promptfmt.resolve(profile)[0] == want


def test_profile_carries_format_tags_and_default_negative():
    prof = comfy.resolve_profile(cfg_with())
    assert prof["format"] == "anima" and prof["prompt_format"] == "auto"
    assert prof["negative"] == promptfmt.ANIMA_NEGATIVE == "worst quality, low quality, score_1, score_2, score_3, artist name"
    own = comfy.resolve_profile(cfg_with(anima={"negative": "lowres", "anima_tags": "masterpiece, @foo"}))
    assert own["negative"] == "lowres" and own["anima_tags"] == "masterpiece, @foo"
    moss = comfy.resolve_profile(cfg_with(), name="moss")
    assert moss["format"] == "moss" and moss["negative"] == ""                 # MOSS 照舊不送負向
    forced = comfy.resolve_profile(cfg_with(anima={"prompt_format": "moss"}))
    assert forced["format"] == "moss" and forced["negative"] == ""
    with pytest.raises(comfy.ComfyError, match="prompt_format"):
        comfy.resolve_profile(cfg_with(anima={"prompt_format": "sdxl"}))


def test_settings_validation_blocks_bad_format():
    settings._validate_comfy(cfg_with(anima={"prompt_format": "anima", "anima_tags": "x"})["comfy"])
    with pytest.raises(ValueError, match="prompt_format"):
        settings._validate_comfy(cfg_with(anima={"prompt_format": "json"})["comfy"])
    with pytest.raises(ValueError, match="anima_tags"):
        settings._validate_comfy(cfg_with(anima={"anima_tags": ["masterpiece"]})["comfy"])


# ---- Anima 的內容 ----------------------------------------------------------------------

def test_anima_prompt_shape(proj):
    job = apply_format(jobs_of(proj)["p001_k5"], ANIMA)                  # 兩個人＋一個物件
    lines = job["prompt"].split("\n")
    assert lines[0] == "masterpiece, best quality, score_7, safe, monochrome, greyscale, manga, screentone, 1girl, 1boy."
    assert lines[1] == job["layout"]["summary"]["caption"]                 # 整格描述照原文
    assert lines[2].startswith("Right side of the image: 1boy, ") and lines[3].startswith("Left side of the image: 1girl, ")
    assert lines[4].startswith("Center of the image: A plastic lunch box")
    assert "{" not in job["prompt"] and job["format"] == "anima"
    assert job["auto_prompt"] == job["prompt"]


def test_anima_look_is_verbatim_from_the_bible(proj):
    jobs = jobs_of(proj)
    job = apply_format(jobs["p001_k1"], ANIMA)
    card = proj.characters["lin"]
    for part in look.caption_parts(card, "extreme_wide"):
        assert part["text"].rstrip(".") in job["prompt"]                    # 規則 3：外觀逐字貼上
    assert "Facial expression: Annoyed." in job["prompt"]


def test_no_people_means_no_humans(proj):
    job = apply_format(jobs_of(proj)["p001_k2"], ANIMA)
    assert job["prompt"].split("\n")[0].endswith(", no humans.")


@pytest.mark.parametrize("box, text", [
    ([0, 0, 0.3, 1], "Left side of the image"), ([0.7, 0, 1, 1], "Right side of the image"),
    ([0.3, 0, 0.7, 1], "Center of the image"), ([0.3, 0, 0.7, 0.3], "Top of the image"),
    ([0.3, 0.7, 0.7, 1], "Bottom of the image"), ([0, 0, 0.3, 0.3], "Top left of the image"),
    ([0.7, 0.7, 1, 1], "Bottom right of the image"),
])
def test_position_from_box(box, text):
    assert promptfmt.position(box) == text


def test_count_tags_group_by_gender():
    subjects = [{"kind": "character", "gender": g} for g in ("girl", "girl", "boy", "other")] + [{"kind": "object"}]
    assert promptfmt.count_tags(subjects) == ["2girls", "1boy", "1other"]


def test_custom_tags_and_artist(proj):
    job = apply_format(jobs_of(proj)["p001_k1"], dict(ANIMA, anima_tags="masterpiece, best quality, @wlop,"))
    assert job["prompt"].startswith("masterpiece, best quality, @wlop, 1girl.\n")


def test_edits_in_anima_format(proj):
    set_prompt(proj, "p001_k1", {"add": "dramatic rim light"})
    job = apply_format(jobs_of(proj)["p001_k1"], ANIMA)
    assert job["prompt"].endswith("\nDramatic rim light.") and job["prompt"].startswith(job["auto_prompt"])
    set_prompt(proj, "p001_k1", {"replace": "1girl, rooftop", "add": "ignored"})
    job = apply_format(jobs_of(proj)["p001_k1"], ANIMA)
    assert job["prompt"] == "1girl, rooftop"                                 # 整段取代照原文送


def test_switching_back_to_moss_restores_json(proj):
    set_prompt(proj, "p001_k1", {"add": "rain"})
    original = jobs_of(proj)["p001_k1"]
    snapshot = (original["prompt"], original["auto_prompt"], dict(original["fingerprint"]))
    job = apply_format(apply_format(dict(original, fingerprint=dict(original["fingerprint"])), ANIMA), MOSS)
    assert (job["prompt"], job["auto_prompt"], job["fingerprint"]) == snapshot
    assert json.loads(job["prompt"])["summary"]["caption"].endswith("Rain.")


def test_moss_is_unchanged_by_default(proj):
    job = jobs_of(proj)["p001_k1"]
    before = json.dumps(job, sort_keys=True, ensure_ascii=False)
    apply_format(job, None)
    apply_format(job, MOSS)
    assert json.dumps(job, sort_keys=True, ensure_ascii=False) == before


def test_saved_job_does_not_store_prompt_texts(proj):
    job = apply_format(jobs_of(proj)["p001_k1"], ANIMA)
    data = json.loads(save_job(proj.out_dir("build", "ch001"), job).read_text(encoding="utf-8"))
    assert not {"prompt", "auto_prompt", "moss_prompt"} & set(data)
    assert data["fingerprint"]["format"].startswith("anima|") and data["subjects"]


# ---- 指紋與過期 ---------------------------------------------------------------------------

def _draw_all(project, profile):
    """假裝整章用這個 profile 畫過了（寫下那時的指紋）。"""
    build = project.out_dir("build", "ch001")
    for job in t2c_compile.apply_formats(compile_chapter(project, project.load_storyboard(1)), profile):
        save_job(build, job)


def _legacy_fingerprints(project):
    """1.23.0 寫的指紋：沒有 format 鍵，prompt 是 MOSS JSON 的摘要。"""
    build = project.out_dir("build", "ch001")
    for path in build.glob("*.prompt.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        data["fingerprint"].pop("format", None)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_anima_renders_from_before_become_stale_moss_ones_do_not(proj):
    _draw_all(proj, None)
    _legacy_fingerprints(proj)
    assert stale.chapter(proj, 1, profile=MOSS) == []                       # MOSS：不受影響
    assert stale.chapter(proj, 1) == []
    rows = stale.chapter(proj, 1, profile=ANIMA)                            # Anima 以前收的是 JSON：全部過期
    assert len(rows) == len(compile_chapter(proj, proj.load_storyboard(1)))
    assert all([r["source"] for r in row["reasons"]] == ["format"] for row in rows)
    assert "Anima" in rows[0]["reasons"][0]["message"]


def test_anima_fingerprint_is_stable_and_tracks_tags(proj):
    _draw_all(proj, ANIMA)
    assert stale.chapter(proj, 1, profile=ANIMA) == []                      # 用 Anima 格式畫過：不過期
    rows = stale.chapter(proj, 1, profile=dict(ANIMA, anima_tags="masterpiece, @someone"))
    assert rows and rows[0]["reasons"][0]["message"] == "Anima 的前綴標籤改了"
    back = stale.chapter(proj, 1, profile=MOSS)
    assert back and "MOSS" in back[0]["reasons"][0]["message"]


def test_backfill_records_the_format(proj):
    renders = proj.out_dir("renders", "ch001")
    (renders / "p001_k1_s1.png").write_bytes(b"x")
    stale.backfill(proj, profile=ANIMA)
    data = json.loads((proj.out_dir("build", "ch001") / "p001_k1.prompt.json").read_text(encoding="utf-8"))
    assert data["fingerprint"]["format"].startswith("anima|")


def test_render_sends_anima_text(proj, monkeypatch):
    sent = []

    def fake_prepare(wf, positive, negative, seed, width, height, **kw):
        sent.append((positive, negative))
        return {}, "9"

    monkeypatch.setattr(comfy, "prepare", fake_prepare)
    monkeypatch.setattr(comfy, "run", lambda *a, **k: _png())
    monkeypatch.setattr(comfy, "load_workflow", lambda path: {})
    proj.config["negative"] = ""                                             # 專案沒寫負向＝用 profile 的
    jobs = render.chapter_jobs(proj, 1, panel="p001_k1")
    render.render_jobs(proj, 1, jobs, cfg_with())
    assert sent and all(p.startswith("masterpiece, best quality") and "{" not in p for p, _ in sent)
    assert all(n == promptfmt.ANIMA_NEGATIVE for _, n in sent)
    data = json.loads((proj.out_dir("build", "ch001") / "p001_k1.prompt.json").read_text(encoding="utf-8"))
    assert data["fingerprint"]["format"].startswith("anima|")
    sent.clear()
    render.render_jobs(proj, 1, render.chapter_jobs(proj, 1, panel="p001_k1"), cfg_with(default="moss"), force=True)
    assert sent and all(json.loads(p)["summary"] for p, _ in sent)          # MOSS 的 profile 照舊收 JSON


def _png():
    from io import BytesIO
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (8, 8)).save(buf, "PNG")
    return buf.getvalue()


# ---- API 與介面 --------------------------------------------------------------------------

def token():
    return re.search(r'name="fe-token" content="([^"]+)"', client.get("/").text).group(1)


def test_api_shows_the_converted_prompt(proj, monkeypatch):
    monkeypatch.setattr(settings, "load", lambda *a, **k: cfg_with())
    base = {"project": str(proj.root), "chapter": 1, "panel": "p001_k1"}
    info = client.get("/api/chapter/panel_prompt", params=base).json()
    assert info["format"] == "anima" and info["positive"].startswith("masterpiece") and info["positive"] == info["auto_positive"]
    moss = client.get("/api/chapter/panel_prompt", params=dict(base, profile="moss")).json()
    assert moss["format"] == "moss" and json.loads(moss["positive"])["summary"]
    saved = client.post("/api/chapter/panel_prompt", json=dict(base, edit={"add": "rain"}),
                        headers={"X-FE-Token": token()}).json()
    assert saved["positive"].endswith("\nRain.") and not saved["warnings"]
    replaced = client.post("/api/chapter/panel_prompt", json=dict(base, edit={"replace": "1girl, rooftop"}),
                           headers={"X-FE-Token": token()}).json()
    assert replaced["positive"] == "1girl, rooftop"
    assert not any("JSON" in w for w in replaced["warnings"])                  # Anima 不提醒「不是 JSON」


def test_panels_stale_uses_the_project_profile(proj, monkeypatch):
    _draw_all(proj, None)
    _legacy_fingerprints(proj)
    monkeypatch.setattr(settings, "load", lambda *a, **k: cfg_with(default="moss"))
    rows = client.get("/api/chapter/panels", params={"project": str(proj.root), "chapter": 1}).json()["panels"]
    assert not any(r["stale"] for r in rows)
    monkeypatch.setattr(settings, "load", lambda *a, **k: cfg_with(default="anima"))
    rows = client.get("/api/chapter/panels", params={"project": str(proj.root), "chapter": 1}).json()["panels"]
    assert all(r["stale"] for r in rows)
    listed = client.get("/api/bible/stale", params={"project": str(proj.root), "chapter": 1}).json()
    assert listed["total"] == len(rows)


def test_settings_payload_has_the_defaults():
    data = client.get("/api/settings").json()
    assert data["prompt_formats"] == {"choices": ["auto", "moss", "anima"], "anima_tags": promptfmt.ANIMA_TAGS,
                                      "anima_negative": promptfmt.ANIMA_NEGATIVE}


def test_ui_texts():
    panels = (ROOT / "web" / "static" / "panels.js").read_text(encoding="utf-8")
    assert "Anima 目前收到的也是" not in panels                               # 1.23.0 的提醒拿掉了
    assert "info.format" in panels and "Anima 的標籤＋句子" in panels
    settings_js = (ROOT / "web" / "static" / "settings.js").read_text(encoding="utf-8")
    for needle in ("提示詞格式：", "Anima 前綴標籤：", "prompt_formats", "anima_tags", "prompt_format"):
        assert needle in settings_js, needle
    assert "innerHTML" not in panels and "innerHTML" not in settings_js


def test_core_uses_only_the_standard_library():
    source = (ROOT / "t2c" / "promptfmt.py").read_text(encoding="utf-8")
    imports = re.findall(r"^\s*(?:from|import)\s+([\w.]+)", source, re.M)
    assert imports == []
