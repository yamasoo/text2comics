"""分鏡版型庫（1.19.0）：貼上／匯入 JSON → 檢查與預覽 → 存進專案版型檔 → 分鏡下拉找得到 → 刪除。

執行：python -m pytest tests/test_layouts.py
"""
import json
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402
from t2c import layout, workspace  # noqa: E402

client = TestClient(app_module.app, base_url="http://127.0.0.1")
SAMPLE = ROOT / "examples" / "sample_comic"

MY3 = {"name": "右大格配左二", "mood": "reveal", "panels": [[0.4, 0, 1, 1], [0, 0, 0.4, 0.5], [0, 0.5, 0.4, 1]]}
SLANT2 = {"name": "斜切兩格", "mood": "action",
          "panels": [[0, 0, 1, 0.55], [0, 0.45, 1, 1]],
          "shapes": [[[0, 0], [1, 0], [1, 0.45], [0, 0.55]], [[0, 0.55], [1, 0.45], [1, 1], [0, 1]]]}


def token():
    html = client.get("/").text
    return re.search(r'name="fe-token" content="([^"]+)"', html).group(1)


def post(path, body):
    return client.post(path, json=body, headers={"X-FE-Token": token()})


@pytest.fixture
def proj(tmp_path):
    return workspace.create_project(str(tmp_path / "comic"), "測試作品", sample=SAMPLE)


# ---- 核心：解析與檢查 ---------------------------------------------------------------

def test_parse_accepts_three_shapes_of_json():
    full, notes = layout.parse_templates_text(json.dumps({"page": {"width_px": 10}, "templates": {"my3": MY3}}))
    assert list(full) == ["my3"] and any("page" in n for n in notes)
    bare, _ = layout.parse_templates_text(json.dumps({"my3": MY3, "s2": SLANT2}))
    assert list(bare) == ["my3", "s2"]
    single, _ = layout.parse_templates_text(json.dumps(dict(MY3, key="one")))
    assert list(single) == ["one"] and "key" not in single["one"]


@pytest.mark.parametrize("text, message", [
    ("", "是空的"),
    ("{not json", "第 1 行"),
    ("[1, 2]", "最外層要是物件"),
    (json.dumps({"panels": [[0, 0, 1, 1]]}), "要加一個 key"),
    (json.dumps({"Bad Key": MY3}), "名稱只能用"),
    (json.dumps({"x": {"panels": [[0, 0, 1.5, 1]]}}), "第 1 格"),
    (json.dumps({"x": dict(SLANT2, shapes=[None])}), "shapes 要和 panels 一樣"),
])
def test_parse_rejects_bad_json_with_location(text, message):
    with pytest.raises(layout.LayoutError) as caught:
        layout.parse_templates_text(text)
    assert message in str(caught.value)


def test_coverage_warns_on_gaps_and_overlaps_but_builtins_are_clean():
    assert all(max(layout.coverage_issues(t)) <= layout.COVER_TOLERANCE for t in layout.load_pages()["templates"].values())
    gap = {"name": "缺一角", "panels": [[0, 0, 1, 0.5], [0, 0.5, 0.5, 1]]}
    assert any("沒有格子" in n for n in layout.template_warnings("gap", gap))
    over = {"name": "重疊", "panels": [[0, 0, 1, 0.6], [0, 0.4, 1, 1]]}
    assert any("重疊" in n for n in layout.template_warnings("over", over))
    assert layout.template_warnings("ok", MY3) == []


# ---- 存檔、下拉、刪除 ---------------------------------------------------------------

def test_save_creates_custom_file_and_storyboard_dropdown_sees_it(proj):
    root = str(proj.root)
    before = client.get("/api/layouts", params={"project": root}).json()
    assert before["layout"]["file"] == "" and all(t["source"] == "builtin" for t in before["templates"])
    assert len(before["templates"]) == len(layout.load_pages()["templates"])

    checked = post("/api/layouts/check", {"project": root, "text": json.dumps({"my3": MY3, "s2": SLANT2})}).json()
    assert [t["key"] for t in checked["templates"]] == ["my3", "s2"] and checked["templates"][1]["shapes"]
    assert not (proj.root / workspace.CUSTOM_LAYOUT_FILE).exists()          # 檢查不寫檔

    saved = post("/api/layouts/save", {"project": root, "text": json.dumps({"my3": MY3, "s2": SLANT2})}).json()
    assert saved["added"] == ["my3", "s2"] and saved["updated"] == []
    custom = proj.root / "layouts" / "custom.json"
    assert custom.is_file() and set(json.loads(custom.read_text(encoding="utf-8"))["templates"]) == {"my3", "s2"}
    assert "file: layouts/custom.json" in (proj.root / "project.yaml").read_text(encoding="utf-8")

    lib = saved["library"]
    mine = {t["key"]: t for t in lib["templates"] if t["source"] == "project"}
    assert set(mine) == {"my3", "s2"} and mine["s2"]["mood"] == "action"
    vocab = client.get("/api/chapter/storyboard", params={"project": root, "chapter": 1}).json()["vocab"]
    assert vocab["templates"]["my3"]["source"] == "project" and vocab["templates"]["my3"]["name"] == "右大格配左二"
    assert vocab["templates"]["5a"]["source"] == "builtin"                    # 內建的還在（merge）

    again = post("/api/layouts/save", {"project": root, "text": json.dumps({"my3": dict(MY3, name="改名")})}).json()
    assert again["added"] == [] and again["updated"] == ["my3"]
    assert json.loads(custom.read_text(encoding="utf-8"))["templates"]["s2"]["name"] == "斜切兩格"   # 沒提到的留著


def test_builtin_name_needs_explicit_overwrite(proj):
    root = str(proj.root)
    clash = json.dumps({"5a": MY3})
    refused = post("/api/layouts/save", {"project": root, "text": clash})
    assert refused.status_code == 400 and "內建模板同名" in refused.text
    assert not (proj.root / workspace.CUSTOM_LAYOUT_FILE).exists()
    ok = post("/api/layouts/save", {"project": root, "text": clash, "overwrite_builtin": True}).json()
    row = next(t for t in ok["library"]["templates"] if t["key"] == "5a")
    assert row["source"] == "project" and row["overrides_builtin"] and len(row["panels"]) == 3


def test_check_reports_pages_already_using_the_key(proj):
    root = str(proj.root)
    used_key = json.loads((proj.root / "storyboard" / "ch001.json").read_text(encoding="utf-8"))["pages"][0]["template"]
    checked = post("/api/layouts/check", {"project": root, "text": json.dumps({used_key: MY3})}).json()
    assert checked["conflicts"]["builtin"] == [used_key]
    assert any("已經用在 第 1 章第 1 頁" in n for n in checked["notes"])


def test_delete_refuses_templates_in_use_and_cleans_up_when_empty(proj):
    root = str(proj.root)
    post("/api/layouts/save", {"project": root, "text": json.dumps({"my3": MY3, "s2": SLANT2})})
    board_path = proj.root / "storyboard" / "ch001.json"
    board = json.loads(board_path.read_text(encoding="utf-8"))
    original = board["pages"][0]["template"]
    board["pages"][0]["template"] = "s2"
    board_path.write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    refused = post("/api/layouts/delete", {"project": root, "keys": ["s2"]})
    assert refused.status_code == 400 and "第 1 章第 1 頁" in refused.text
    assert post("/api/layouts/delete", {"project": root, "keys": ["5a"]}).status_code == 400   # 內建的不能刪

    board["pages"][0]["template"] = original
    board_path.write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    one = post("/api/layouts/delete", {"project": root, "keys": ["s2"]}).json()
    assert one["deleted"] == ["s2"] and not one["removed_file"]
    last = post("/api/layouts/delete", {"project": root, "keys": ["my3"]}).json()
    assert last["removed_file"] and not (proj.root / workspace.CUSTOM_LAYOUT_FILE).exists()
    assert "layout" not in (proj.root / "project.yaml").read_text(encoding="utf-8")
    assert all(t["source"] == "builtin" for t in last["library"]["templates"])


def test_bad_json_is_a_400_with_the_reason(proj):
    response = post("/api/layouts/check", {"project": str(proj.root), "text": "{oops"})
    assert response.status_code == 400 and "不是合法的 JSON" in response.text


def test_static_layouts_page_is_wired():
    """左欄「共用資源」有分鏡版型；頁面兩個分頁、匯入檔案、檢查／存檔／刪除走對的 API；不用 innerHTML。"""
    static = ROOT / "web" / "static"
    page = (static / "layouts.js").read_text(encoding="utf-8")
    app_js = (static / "app.js").read_text(encoding="utf-8")
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert '<script src="/static/layouts.js"></script>' in index
    assert '{ label: "分鏡版型", href: "#/layouts", page: "layouts" }' in app_js
    start = app_js.index("· 共用資源`")
    shared = app_js[start:app_js.index('group: "漫畫（Comic）"', start)]
    assert '"#/layouts"' in shared                                         # 放在共用資源那一組
    for literal in ("PAGES.layouts = async (ctx) => {", "現有版型", "自訂版型（JSON）", "匯入 JSON 檔…", "檢查並預覽",
                    "存進這個專案", "複製成新版型", "蓋掉同名的內建模板", '"/api/layouts/check"', '"/api/layouts/save"',
                    '"/api/layouts/delete"', '"/api/layouts"', "FileReader"):
        assert literal in page, literal
    assert "innerHTML" not in page and "polygon" in page                    # 斜格畫多邊形
    assert "shape ? svg(\"polygon\"" in (static / "storyboard.js").read_text(encoding="utf-8")


def test_custom_templates_reach_the_plan_prompt_with_mood_and_turn(proj):
    """R1：改編規劃的模板清單用 project.pages()，自訂版型（含 mood／turn、斜格）也會送給 LLM。"""
    from t2c import adapt, prompts
    from t2c.project import Project
    mine = dict(MY3, mood="climax", turn="before")
    workspace.save_custom_templates(proj, json.dumps({"my3": mine, "s2": SLANT2}))
    fresh = Project(proj.root)
    ad = adapt.Adapter(fresh, prov=object())
    assert "my3" in ad.pages_data["templates"]
    text = prompts.plan_messages(fresh, "原著。", ad.pages_data)[1]["content"]
    line = next(row for row in text.splitlines() if row.startswith("- 模板 my3"))
    assert "高潮爆發" in line and "翻頁前" in line
    slant = next(row for row in text.splitlines() if row.startswith("- 模板 s2"))
    assert "被切掉" in slant
