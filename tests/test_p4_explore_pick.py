"""P4（決策 D30，取代 D2 的「不進 picks」）：沒有卡片的角色也能選圖。

- 探索用的格可以選圖、進頁面；選圖紀錄記下當時沒有卡片的角色（picks 的 explore）。
- 之後補上卡片（或標成臨時角色、從這一格拿掉），這一格自動列成過期，理由「角色○○補上卡片了」。
- 輸出頁面、下載時提醒「有 N 格用的是沒有卡片的角色」，不阻擋。
執行：python -m pytest tests/test_p4_explore_pick.py -q
"""
import json
import shutil
import sys
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402
from t2c import compose, export, settings, stale, workspace  # noqa: E402
from t2c.compile import compile_chapter, save_job  # noqa: E402

SAMPLE = ROOT / "examples" / "sample_comic"
client = TestClient(app_module.app, base_url="http://127.0.0.1")
PANEL = "p001_k3"                     # 範例裡只有 hao 的那一格；加一個還沒有卡片的 nobody
MOSS_CFG = {"comfy": {"url": "http://127.0.0.1:1", "default_profile": "moss",
                      "profiles": {"moss": {"kind": "moss", "models": {"unet": "m.safetensors"},
                                            "presets": {"final": {"steps": 25}}, "default_preset": "final"}}}}


def png_bytes(size=(64, 64)):
    buffer = BytesIO()
    Image.new("L", size, 128).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "comic"
    shutil.copytree(SAMPLE, root, ignore=shutil.ignore_patterns("renders", "pages", "out", "build", "picks"))
    path = root / "storyboard" / "ch001.json"
    board = json.loads(path.read_text(encoding="utf-8"))
    panel = next(p for pg in board["pages"] for p in pg["panels"] if p["id"] == PANEL)
    panel["characters"].append({"id": "nobody", "box": [0.55, 0.1, 0.95, 0.95]})
    path.write_text(json.dumps(board, ensure_ascii=False, indent=2), encoding="utf-8")
    renders = root / "renders" / "ch001"
    renders.mkdir(parents=True)
    for name in ("%s_s1.png" % PANEL, "%s_s2.png" % PANEL):
        (renders / name).write_bytes(png_bytes())
    return workspace.open_project(str(root))


def reopen(project):
    return workspace.open_project(str(project.root))


def jobs_of(project):
    return {j["id"]: j for j in compile_chapter(project, project.load_storyboard(1))}


def record_render(project, panel_id=PANEL):
    """假裝這一格剛出過圖：照現在的分鏡與卡片寫指紋檔（render_jobs 會做的事）。"""
    save_job(project.out_dir("build", "ch001"), jobs_of(project)[panel_id])


def add_card(project, cid="nobody"):
    text = (project.root / "bible" / "characters" / "hao.md").read_text(encoding="utf-8")
    text = text.replace("id: hao", "id: %s" % cid).replace("name: 周子浩", "name: 無名").replace("aliases: [阿浩]", "aliases: []")
    (project.root / "bible" / "characters" / ("%s.md" % cid)).write_text(text, encoding="utf-8")
    return reopen(project)


def stale_row(project, panel_id=PANEL):
    return next((row for row in stale.chapter(project, 1) if row["id"] == panel_id), None)


# ---- 核心：compile、picks 的格式 ----------------------------------------------------------

def test_compile_records_how_each_character_resolved(proj):
    job = jobs_of(proj)[PANEL]
    assert job["explore"] == ["nobody"]
    assert job["cast"] == {"hao": "hao", "nobody": None}


def test_pick_entry_keeps_a_valid_explore_list():
    entry = compose.check_pick("p001_k1", {"image": "a.png", "explore": ["zed", "amy", "amy"]})
    assert entry["explore"] == ["amy", "zed"]
    assert "explore" not in compose.check_pick("p001_k1", {"image": "a.png", "explore": []})   # 沒有缺卡就不寫
    assert "explore" not in compose.check_pick("p001_k1", {"image": "a.png"})                 # 舊的 picks 照舊
    with pytest.raises(compose.ComposeError, match="explore"):
        compose.check_pick("p001_k1", {"image": "a.png", "explore": "nobody"})


def test_explore_panel_can_be_picked_and_records_missing_cards(proj):
    entry = workspace.set_pick(proj, 1, PANEL, image="%s_s1.png" % PANEL)
    assert entry["explore"] == ["nobody"]
    saved = compose.load_picks(proj, 1)[PANEL]
    assert saved["image"] == "%s_s1.png" % PANEL and saved["explore"] == ["nobody"]
    moved = workspace.set_pick(proj, 1, PANEL, focus=[0.3, 0.6], zoom=1.5)         # 只調裁切：紀錄不動
    assert moved["explore"] == ["nobody"] and moved["zoom"] == 1.5


def test_pick_on_a_normal_panel_has_no_explore(proj):
    renders = proj.root / "renders" / "ch001"
    (renders / "p001_k1_s9.png").write_bytes(png_bytes())
    entry = workspace.set_pick(proj, 1, "p001_k1", image="p001_k1_s9.png")
    assert "explore" not in entry


def test_picking_an_old_image_drawn_before_the_card_counts_as_explore(proj):
    """圖是缺卡時畫的（指紋檔記著），後來補了卡片但還沒重畫：選那張舊圖一樣記成探索用。"""
    record_render(proj)
    proj = add_card(proj)
    entry = workspace.set_pick(proj, 1, PANEL, image="%s_s2.png" % PANEL)
    assert entry["explore"] == ["nobody"]


# ---- 過期清單 --------------------------------------------------------------------------

def test_explore_panel_is_not_stale_while_nothing_changed(proj):
    record_render(proj)
    workspace.set_pick(proj, 1, PANEL, image="%s_s1.png" % PANEL)
    assert stale_row(reopen(proj)) is None


def test_adding_the_card_makes_the_panel_stale(proj):
    record_render(proj)
    workspace.set_pick(proj, 1, PANEL, image="%s_s1.png" % PANEL)
    row = stale_row(add_card(proj))
    assert row is not None
    messages = [r["message"] for r in row["reasons"]]
    assert messages[0] == "角色「nobody」補上卡片了（當初是探索用，外觀是猜的）"
    assert not any("新增到" in m for m in messages)                    # 不要重複講成「新增角色」
    assert not any(r["source"] == "prompt" for r in row["reasons"])   # 提示詞當然變了，不另列
    assert row["files"] == ["%s_s1.png" % PANEL, "%s_s2.png" % PANEL]


def test_pick_record_alone_is_enough_to_go_stale(proj):
    """沒有指紋檔（例如 build/ 被清掉）：選圖紀錄的 explore 一樣讓這一格在補卡後過期。"""
    workspace.set_pick(proj, 1, PANEL, image="%s_s1.png" % PANEL)
    assert not (proj.root / "build" / "ch001" / ("%s.prompt.json" % PANEL)).exists()
    row = stale_row(add_card(proj))
    assert [r["source"] for r in row["reasons"]] == ["explore"]


def test_extra_flag_and_removal_also_count(proj):
    record_render(proj)
    workspace.mark_extra(proj, 1, "nobody")
    row = stale_row(reopen(proj))
    assert "標成臨時角色了" in row["reasons"][0]["message"]

    workspace.set_pick(proj, 1, PANEL, image="%s_s1.png" % PANEL)
    board = json.loads(proj.storyboard_path(1).read_text(encoding="utf-8"))
    panel = next(p for pg in board["pages"] for p in pg["panels"] if p["id"] == PANEL)
    panel["characters"] = [c for c in panel["characters"] if c["id"] != "nobody"]
    proj.storyboard_path(1).write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    row = stale_row(reopen(proj))
    assert "不在這一格了" in row["reasons"][0]["message"]


def test_explore_panel_still_goes_stale_for_other_changes(proj):
    """以前探索用的格完全不比對；現在其他角色、畫風改了一樣要列出來。"""
    record_render(proj)
    proj.config["style_preset"] = "color"
    row = next(r for r in stale.chapter(proj, 1) if r["id"] == PANEL)
    assert any(r["source"] == "style" for r in row["reasons"])


def test_card_that_disappears_is_named_as_such(proj):
    record_render(proj)
    board = json.loads(proj.storyboard_path(1).read_text(encoding="utf-8"))
    panel = next(p for pg in board["pages"] for p in pg["panels"] if p["id"] == PANEL)
    panel["characters"] = [c for c in panel["characters"] if c["id"] != "nobody"]
    proj.storyboard_path(1).write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    record_render(reopen(proj))                                      # 這次 hao 有卡
    (proj.root / "bible" / "characters" / "hao.md").unlink()         # 卡片被刪
    row = stale_row(reopen(proj))
    assert any("角色「hao」的卡片不見了" in r["message"] for r in row["reasons"])


def test_rerender_over_the_picked_image_clears_the_record(proj):
    """補卡後只重畫過期格（同 seed 覆蓋）：選中的那張是新畫的，選圖紀錄與過期一起消失。"""
    record_render(proj)
    workspace.set_pick(proj, 1, PANEL, image="%s_s1.png" % PANEL)
    proj = add_card(proj)
    job = jobs_of(proj)[PANEL]
    record_render(proj)                                              # render_jobs 覆蓋前寫的新指紋
    assert workspace.refresh_pick_explore(proj, 1, [job], ["%s_s2.png" % PANEL]) == 0   # 蓋掉的不是選中的那張
    assert stale_row(proj) is not None                               # 選中的那張還是缺卡時畫的
    assert workspace.refresh_pick_explore(proj, 1, [job], ["%s_s1.png" % PANEL]) == 1
    assert "explore" not in compose.load_picks(proj, 1)[PANEL]
    assert stale_row(proj) is None


def test_backfill_now_covers_explore_panels(proj):
    result = stale.backfill(proj, [1])
    assert result["added"] == 1                                      # 只有 PANEL 有候選圖
    data = json.loads((proj.root / "build" / "ch001" / ("%s.prompt.json" % PANEL)).read_text(encoding="utf-8"))
    assert data["explore"] == ["nobody"]
    assert stale_row(add_card(proj)) is not None


# ---- 輸出時的提醒 ----------------------------------------------------------------------

def test_explore_panels_and_warning(proj):
    rows = stale.explore_panels(proj, 1)
    assert rows == [{"id": PANEL, "page": 1, "slot": 3, "explore": ["nobody"], "picked": False}]
    workspace.set_pick(proj, 1, PANEL, image="%s_s1.png" % PANEL)
    assert stale.explore_panels(proj, 1)[0]["picked"] is True
    text = stale.explore_warning(stale.explore_panels(proj, 1))
    assert text.startswith("有 1 格用的是沒有卡片的角色（nobody；第 1 頁第 3 格）")
    assert stale.explore_warning([]) == ""
    assert stale.explore_panels(add_card(proj), 1) == []


def test_export_warns_but_does_not_block(proj):
    pages = proj.root / "pages" / "ch001"
    pages.mkdir(parents=True)
    (pages / "p001.png").write_bytes(png_bytes((200, 300)))
    found, warnings = export.chapter_pages(proj, 1)
    assert [n for n, _ in found] == [1]
    assert any(w.startswith("有 1 格用的是沒有卡片的角色") for w in warnings)
    assert export.explore_note(proj, 1, [2]) == ""                         # 那一格在第 1 頁：只看別頁就不提醒
    path, _ = export.export_chapter(proj, 1, "cbz")
    assert path.is_file()


def test_pages_task_composes_explore_panel_with_a_warning(proj):
    workspace.set_pick(proj, 1, PANEL, image="%s_s1.png" % PANEL)
    written, warnings = compose.compose_chapter(proj, 1, proj.load_storyboard(1), only_page=1)
    assert written                                                        # 照樣組版
    assert export.explore_note(proj, 1, [1]).startswith("有 1 格")


# ---- API 與介面 ------------------------------------------------------------------------

def token():
    import re
    return re.search(r'name="fe-token" content="([^"]+)"', client.get("/").text).group(1)


def test_api_pick_stale_and_pages(proj, monkeypatch):
    monkeypatch.setattr(settings, "load", lambda path=None, root=None: dict(MOSS_CFG, _path="test"))
    root = str(proj.root)
    record_render(proj)
    res = client.post("/api/chapter/pick", json={"project": root, "chapter": 1, "panel": PANEL, "image": "%s_s1.png" % PANEL},
                      headers={"X-FE-Token": token()})
    assert res.status_code == 200, res.text
    assert res.json()["pick"]["explore"] == ["nobody"]

    rows = {r["id"]: r for r in client.get("/api/chapter/panels", params={"project": root, "chapter": 1}).json()["panels"]}
    assert rows[PANEL]["explore"] == ["nobody"] and rows[PANEL]["pick"]["explore"] == ["nobody"]
    assert rows[PANEL]["stale"] is False and rows[PANEL]["stale_reasons"] == []

    pages = client.get("/api/chapter/pages", params={"project": root, "chapter": 1}).json()["pages"]
    assert pages[0]["explore"] == [{"id": PANEL, "slot": 3, "explore": ["nobody"], "picked": True}]

    add_card(proj)
    rows = {r["id"]: r for r in client.get("/api/chapter/panels", params={"project": root, "chapter": 1}).json()["panels"]}
    assert rows[PANEL]["explore"] == [] and rows[PANEL]["stale"] is True
    assert rows[PANEL]["stale_reasons"][0].startswith("角色「nobody」補上卡片了")
    pages = client.get("/api/chapter/pages", params={"project": root, "chapter": 1}).json()["pages"]
    assert pages[0]["explore"] == []


def test_render_tab_no_longer_locks_explore_panels():
    js = (ROOT / "web" / "static" / "panels.js").read_text(encoding="utf-8")
    assert "locked" not in js and "選圖先停用" not in js and "不進 picks" not in js
    for needle in ("可以先選圖、進頁面", "stale_reasons", "探索用：還沒有"):
        assert needle in js, needle
    pages = (ROOT / "web" / "static" / "pages.js").read_text(encoding="utf-8")
    assert "探索用：第" in pages and "用的是沒有卡片的角色" in pages
    assert "innerHTML" not in js + pages
