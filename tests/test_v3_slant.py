"""V3 斜格分鏡（決策 D19）：模板的 shapes（選填的凸多邊形）、組版用多邊形遮罩、嵌字限在多邊形裡、
提示詞與檢查知道哪個角被切掉、介面拿得到 shapes。直角模板的行為不變。

不需要 GPU；組版用範例專案的出圖。
執行：python -m pytest tests/test_v3_slant.py -q
"""
import copy
import json
import math
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from t2c import annotate, check, compose, layout, letter, prompts  # noqa: E402
from t2c.project import Project  # noqa: E402
from test_ui import client, sample_project, token  # noqa: E402

SLANTED = ("2d", "3d", "3s", "4d", "5d")                 # 1.17 起多了 3s（中央斜帶）
BASE = ("1", "2h", "3a", "4a", "5a", "6a")


def pages():
    return layout.load_pages()


# ---- 格式與驗證 -------------------------------------------------------------------

def test_builtin_slanted_templates_are_valid_and_marked_action():
    data = pages()
    for key in SLANTED:
        tpl = data["templates"][key]
        assert tpl["mood"] == "action" and len(tpl["shapes"]) == len(tpl["panels"])
        assert any(s is not None for s in layout.template_shapes(tpl))
    for key in BASE:                                   # 直角模板沒有 shapes；1.17 起每個模板都有 mood（節奏標籤），但不是 action
        assert "shapes" not in data["templates"][key] and data["templates"][key].get("mood") != "action"


@pytest.mark.parametrize("shape, box, message", [
    ([[0, 0], [1, 0], [1, 0.5]], [0, 0, 1, 0.6], "外接矩形"),
    ([[0, 0], [1, 0], [0.5, 0.2], [1, 1], [0, 1]], [0, 0, 1, 1], "凸多邊形"),
    ([[0, 0], [1, 0]], [0, 0, 1, 0], "3–8 個頂點"),
    ([[0, 0], [1.2, 0], [1, 1]], [0, 0, 1, 1], "0–1"),
    ([[0, 0], [0.5, 0.5], [1, 1]], [0, 0, 1, 1], "面積是 0"),
])
def test_bad_shapes_are_rejected_with_a_readable_message(shape, box, message):
    with pytest.raises(layout.LayoutError) as error:
        layout.check_shape(shape, box, "模板「x」第 1 格的 shape")
    assert message in str(error.value) and "第 1 格" in str(error.value)


def test_shapes_length_and_mood_type_are_checked():
    base = {"page": pages()["page"], "templates": {"x": {"name": "x", "panels": [[0, 0, 1, 1]], "shapes": []}}}
    with pytest.raises(layout.LayoutError, match="shapes 要和 panels 一樣有 1 項"):
        layout.validate_pages(base, "測試")
    base["templates"]["x"] = {"name": "x", "panels": [[0, 0, 1, 1]], "mood": 3}
    with pytest.raises(layout.LayoutError, match="mood 要是字串"):
        layout.validate_pages(base, "測試")


def test_cut_corners():
    tpl = pages()["templates"]["2d"]
    shapes = layout.template_shapes(tpl)
    assert layout.cut_corners(tpl["panels"][0], shapes[0]) == ["右下"]
    assert layout.cut_corners(tpl["panels"][1], shapes[1]) == ["左上"]
    assert layout.cut_corners([0, 0, 1, 1], None) == []


# ---- 幾何 -----------------------------------------------------------------------------

def test_rectangular_polygon_matches_panel_rect_px():
    page = pages()["page"]
    for box in ([0, 0, 1, 0.5], [0.5, 0.333, 1, 0.667], [0, 0.667, 0.5, 1]):
        x0, y0, x1, y1 = box
        _, rect = layout.panel_poly_px(page, box, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
        assert rect == layout.panel_rect_px(page, box)


def _line_distance(p, a, b):
    return abs((b[0] - a[0]) * (a[1] - p[1]) - (a[0] - p[0]) * (b[1] - a[1])) / math.hypot(b[0] - a[0], b[1] - a[1])


def test_slanted_gutter_has_the_same_width_as_straight_ones():
    page = pages()["page"]
    tpl = pages()["templates"]["2d"]
    shapes = layout.template_shapes(tpl)
    top, _ = layout.panel_poly_px(page, tpl["panels"][0], shapes[0])
    bottom, _ = layout.panel_poly_px(page, tpl["panels"][1], shapes[1])
    # 上格的斜邊是第 3→4 個頂點；下格的斜邊是第 1→2 個頂點。兩條平行。
    # 1.17 起格間距分 x／y（gutter_x_px＜gutter_y_px）：斜白邊依角度用 cos²／sin² 在兩者間插值，
    # 一定落在兩者之間（1.17–1.19 用 cos／sin 線性加權，2d 會比段間距還寬）。
    gx, gy = layout.gutter_xy(page)
    left, top_y, right, bottom_y = layout.inner_rect(page)
    dx, dy = (right - left), (0.55 - 0.39) * (bottom_y - top_y)
    expected = (dx * dx * gy + dy * dy * gx) / (dx * dx + dy * dy)
    distance = _line_distance(bottom[0], top[2], top[3])
    assert distance == pytest.approx(expected, abs=0.5)
    assert min(gx, gy) - 0.5 <= distance <= max(gx, gy) + 0.5
    # 貼著頁面內框的邊不扣白邊
    left, top_y, right, _ = layout.inner_rect(page)
    assert top[0] == pytest.approx((left, top_y)) and top[1] == pytest.approx((right, top_y))


# ---- 組版 -----------------------------------------------------------------------------

def slanted_project(tmp_path, template="5d"):
    proj = sample_project(tmp_path)
    path = proj.root / "storyboard" / "ch001.json"
    board = json.loads(path.read_text(encoding="utf-8"))
    board["pages"][0]["template"] = template
    path.write_text(json.dumps(board, ensure_ascii=False), encoding="utf-8")
    return Project(proj.root)


def test_rect_templates_take_the_old_path(tmp_path):
    """shapes 全是 null 的模板，組版結果和沒有 shapes 的同一個模板逐位元相同。"""
    proj = Project(sample_project(tmp_path).root)
    data = copy.deepcopy(proj.pages())
    page = compose.find_page(proj.load_storyboard(1), 1)
    picks = compose.load_picks(proj, 1)
    before, _ = compose.compose_page(proj, 1, page, data, picks)
    data["templates"]["5a"]["shapes"] = [None] * 5
    after, _ = compose.compose_page(proj, 1, page, data, picks)
    assert before.tobytes() == after.tobytes()
    infos, _ = compose.page_panels(proj, 1, page, data, picks)
    assert all(info["poly"] is None for info in infos)


def test_slanted_page_leaves_gutters_white_and_frames_the_slant(tmp_path):
    proj = slanted_project(tmp_path)
    data = proj.pages()
    page = compose.find_page(proj.load_storyboard(1), 1)
    canvas, warnings = compose.compose_page(proj, 1, page, data, compose.load_picks(proj, 1), gray=True)
    infos, _ = compose.page_panels(proj, 1, page, data, compose.load_picks(proj, 1))
    assert infos[0]["poly"] is None and all(info["poly"] for info in infos[1:])
    cfg = data["page"]
    left, top, right, bottom = layout.inner_rect(cfg)
    w, h = right - left, bottom - top
    # 中段的斜白邊（從模板讀，不寫死座標）：第 2 格的左斜邊＝第 3 格的右斜邊
    shape = data["templates"]["5d"]["shapes"][1]
    (ax, ay), (bx, by) = shape[0], shape[3]
    mx, my = left + (ax + bx) / 2 * w, top + (ay + by) / 2 * h
    assert canvas.getpixel((round(mx), round(my))) == 255
    # 斜邊兩側各推進「這條斜邊的半個白邊＋半條框線」是框線（黑）
    dx, dy = (bx - ax) * w, (by - ay) * h
    length = math.hypot(dx, dy)
    nx, ny = dy / length, -dx / length                 # 斜邊的法向量
    gx, gy = layout.gutter_xy(cfg)
    half = (dx * dx * gy / 2 + dy * dy * gx / 2) / (length * length)
    off = half + cfg["frame_px"] / 2
    for sign in (1, -1):
        assert canvas.getpixel((round(mx + sign * nx * off), round(my + sign * ny * off))) < 60


def test_lettering_keeps_bubbles_inside_the_polygon(tmp_path):
    proj = slanted_project(tmp_path)
    page = compose.find_page(proj.load_storyboard(1), 1)
    settings = letter.Settings.from_config({})
    plan = letter.plan_page(proj, 1, page, proj.pages(), compose.load_picks(proj, 1), {}, settings)
    shaped = [p for p in plan["panels"] if p.get("poly")]
    assert shaped and not [w for w in plan["warnings"] if "斜格" in w]
    for panel in shaped:
        poly = [tuple(p) for p in panel["poly"]]
        for b in panel["bubbles"]:
            ox, oy = letter.outer_axes(b["kind"], b["rx"], b["ry"])
            assert letter.outside_fraction(b["kind"], b["center"][0], b["center"][1], ox, oy, poly) == 0


def test_manual_position_in_the_cut_corner_is_warned_and_clipped(tmp_path):
    proj = slanted_project(tmp_path)
    page = compose.find_page(proj.load_storyboard(1), 1)
    board_panel = page["panels"][3]                    # 5d 第 4 格：左上角被切掉，範例這一格有一個對話框
    assert board_panel["bubbles"], "範例第 4 格要有對話框"
    letters = {board_panel["id"]: {"faces": None, "bubbles": [{"center": [0.03, 0.05]}], "sfx": []}}
    settings = letter.Settings.from_config({})
    canvas, _ = compose.compose_page(proj, 1, page, proj.pages(), compose.load_picks(proj, 1), gray=True)
    before = canvas.copy()
    plan = letter.plan_page(proj, 1, page, proj.pages(), compose.load_picks(proj, 1), letters, settings)
    assert [w for w in plan["warnings"] if "斜格被切掉的角" in w]
    panel = next(p for p in plan["panels"] if p["id"] == board_panel["id"])
    letter.draw_page(canvas, dict(plan, panels=[panel]), settings)      # 只畫這一格（斜格的外接矩形會蓋到隔壁格）
    # 多邊形以外（白邊、框線、隔壁格）一個像素都沒有被這一格的嵌字改到
    x0, y0, x1, y1 = (int(round(v)) for v in panel["rect"])
    poly = [tuple(p) for p in panel["poly"]]
    changed_outside = 0
    for y in range(y0, y1, 3):
        for x in range(x0, x1, 3):
            if not layout.point_in_polygon(x + 0.5, y + 0.5, poly) and min(
                    _line_distance((x, y), poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly))) > 2:
                changed_outside += canvas.getpixel((x, y)) != before.getpixel((x, y))
    assert changed_outside == 0


# ---- 提示詞、檢查、介面 ---------------------------------------------------------------

def test_prompts_describe_cut_corners_and_mood():
    data = pages()
    catalog = prompts.template_catalog(data)
    assert "模板 4d「錯位四格（中段斜・無十字）」（斜格・動作）" in catalog
    assert "右下角被切掉" in catalog
    assert "模板 5a「上二中一下二」（日常）共 5 格" in catalog    # 直角模板只標節奏，不標斜格
    shapes = prompts.panel_shapes(data, "3d")
    assert "左上、右下角被切掉" in shapes[2][1]
    assert "斜格・動作" in prompts.plan_rules("日式黑白頁漫")


def test_face_in_the_cut_corner_is_a_warning():
    data = pages()
    tpl = data["templates"]["2d"]
    shapes = layout.template_shapes(tpl)
    panel = {"slot": 2, "characters": [{"id": "lin", "box": [0.0, 0.0, 0.2, 0.6]}]}   # 第 2 格左上角被切掉
    issues = check.cut_corner_issues(panel, tpl["panels"][1], shapes[1], "第 1 頁第 2 格")
    assert len(issues) == 1 and issues[0].level == "warn" and "左上" in issues[0].message
    panel["characters"][0]["box"] = [0.4, 0.3, 0.7, 1.0]
    assert check.cut_corner_issues(panel, tpl["panels"][1], shapes[1], "第 1 頁第 2 格") == []


def test_template_choice_for_annotate_is_unchanged():
    data = pages()
    assert [annotate._template_for_count(n, data) for n in range(1, 7)] == list(BASE)


def test_storyboard_vocab_sends_shapes(tmp_path):
    proj = sample_project(tmp_path)
    vocab = client.get("/api/chapter/storyboard", params={"project": str(proj.root), "chapter": 1}).json()
    templates = (vocab.get("vocab") or vocab)["templates"]
    assert templates["2d"]["shapes"][0][0] == [0, 0] and templates["2d"]["mood"] == "action"
    assert templates["5a"]["shapes"] is None and templates["5a"]["mood"] == "quiet"   # 1.17 起每個模板都有 mood
    assert templates["1"]["turn"] == "after" and templates["5a"]["turn"] == ""


def test_storyboard_js_draws_polygons():
    js = (ROOT / "web" / "static" / "storyboard.js").read_text(encoding="utf-8")
    assert 'svg("polygon"' in js and "cutArea()" in js and "sb-cut" in js
    css = (ROOT / "web" / "static" / "app.css").read_text(encoding="utf-8")
    assert ".sb-cut" in css and ".sb-mini-cell polygon" in css


def test_straight_pages_never_touch_the_polygon_path(tmp_path, monkeypatch):
    """R1：直角模板逐位元不變的保護——直角頁組版完全不走斜格的多邊形路徑（改斜格幾何不會動到直角頁）。"""
    proj = slanted_project(tmp_path, template="5a")
    data = proj.pages()
    page = compose.find_page(proj.load_storyboard(1), 1)
    before, _ = compose.compose_page(proj, 1, page, data, compose.load_picks(proj, 1), gray=True)

    def boom(*args, **kwargs):
        raise AssertionError("直角頁不該呼叫 panel_poly_px")
    monkeypatch.setattr(layout, "panel_poly_px", boom)
    monkeypatch.setattr(layout, "inset_polygon", boom)
    after, _ = compose.compose_page(proj, 1, page, data, compose.load_picks(proj, 1), gray=True)
    assert before.tobytes() == after.tobytes()
