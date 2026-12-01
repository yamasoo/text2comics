"""驗證由 t2vn 回饋至 t2c 的功能：組版後處理（網點／色碼表）、PNG ZIP 輸出、非人形角色檢查、ComfyUI UI 檔與 API。"""
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import app as app_mod
from t2c import bible_check, compose, export, finish, workspace

DATA_DIR = Path(__file__).resolve().parent.parent / "t2c" / "data"


def _gradient_rgb(w=64, h=64):
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = (int(x * 255 / max(1, w - 1)), int(y * 255 / max(1, h - 1)), 128)
    return img


def test_palettes_and_comfy_ui_files_valid():
    pals = finish.load_palettes()
    assert "jp_bw_manga" in pals
    assert "duotone_crimson" in pals
    assert len(pals) >= 10
    for name in ("anima.ui.json", "moss_layout.ui.json"):
        doc = json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
        assert isinstance(doc.get("nodes"), list) and len(doc["nodes"]) > 0


def test_finish_screentone_styles_and_cuts():
    img = _gradient_rgb(48, 48)
    assert finish.apply_finish(img, {"mode": "off"}) is img
    for style in ("dots", "hatch", "bayer", "flat"):
        out = finish.apply_finish(img, {
            "mode": "screentone",
            "tone_style": style,
            "tone_cell": 4.5,
            "tone_angle": 45,
            "black_cut": 0.18,
            "white_cut": 0.86,
            "ink_color": "#141414",
            "paper_color": "#F7F1E3",
            "blend": 1.0,
        })
        assert out.size == img.size and out.mode == "RGB"
        if style != "flat":
            uniq = {c for _, c in out.getcolors(out.width * out.height)}
            assert uniq <= {(20, 20, 20), (247, 241, 227)}


def test_finish_palette_strict_colors_and_validation():
    img = _gradient_rgb(48, 48)
    allowed = ["#141414", "#B8292F", "#FAF6EE"]
    out = finish.apply_finish(img, {"mode": "palette", "colors": allowed, "dither": 0.04, "blend": 1.0})
    allowed_rgb = {finish.hex_to_rgb(c) for c in allowed}
    assert {c for _, c in out.getcolors(out.width * out.height)} <= allowed_rgb

    with pytest.raises(ValueError):
        finish.normalize_finish({"mode": "palette", "colors": ["#111111"]})
    with pytest.raises(ValueError):
        finish.parse_hex_color("not-a-color")


def test_workspace_set_finish_roundtrip_and_api(tmp_path):
    proj = workspace.create_project(tmp_path / "demo", title="測試漫畫")
    assert compose.auto_finish(proj)["mode"] == "off"

    client = TestClient(app_mod.app, base_url="http://127.0.0.1")
    headers = {"X-FE-Token": app_mod.fe.token}
    r = client.get("/api/finish/palettes", headers=headers)
    assert r.status_code == 200 and "jp_bw_manga" in r.json()["palettes"]

    r2 = client.post("/api/project/finish", headers=headers, json={
        "project": str(proj.root),
        "finish": {"mode": "screentone", "preset": "jp_bw_manga", "tone_style": "dots"},
    })
    assert r2.status_code == 200
    assert r2.json()["finish"]["mode"] == "screentone"
    reopened = workspace.open_project(proj.root)
    assert compose.auto_finish(reopened)["mode"] == "screentone"

    # 關閉時移除 project.yaml 裡的 finish 區塊
    r3 = client.post("/api/project/finish", headers=headers, json={"project": str(proj.root), "finish": {"mode": "off"}})
    assert r3.status_code == 200
    assert "finish:" not in (proj.root / "project.yaml").read_text(encoding="utf-8")


def test_export_zip_pure_pngs(tmp_path):
    p1 = tmp_path / "p001.png"
    p2 = tmp_path / "p002.png"
    _gradient_rgb(32, 32).save(p1)
    _gradient_rgb(32, 32).save(p2)
    out = export.build_zip([(1, p1), (2, p2)], tmp_path / "ch001.zip")
    assert out.is_file()
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
    assert names == ["p001.png", "p002.png"]
    assert "ComicInfo.xml" not in names


def test_nonhuman_character_passes_bible_check():
    card = {
        "id": "ignis",
        "name": "炎龍",
        "look_en": "1other, a massive crimson dragon with obsidian horns and glowing amber eyes",
        "outfits": {},
    }
    issues = bible_check.check_card(card, kind="character")
    errs = [i for i in issues if i.level == "error"]
    assert not errs, errs


def test_tagcomplete_suggest_en_zh_alias_and_artist(tmp_path):
    from t2c import tagcomplete

    en_csv = tmp_path / "danbooru.csv"
    en_csv.write_text(
        'long_hair,0,500000,"very_long_hair,flowing_hair"\n'
        'blue_eyes,0,300000,"azure_eyes"\n'
        'wlop,1,120000,""\n',
        encoding="utf-8",
    )
    zh_csv = tmp_path / "danbooru-0-zh.csv"
    zh_csv.write_text(
        "long_hair,0,長髮|長頭髮\n"
        "blue_eyes,0,藍眼|藍色眼睛\n",
        encoding="utf-8",
    )
    # 英文前綴
    r_en = tagcomplete.suggest_tags("long", str(en_csv), str(zh_csv))
    assert r_en["has_dict"] and r_en["items"][0]["tag"] == "long hair"
    assert r_en["items"][0]["zh"] == "長髮"
    # 中文反查
    r_zh = tagcomplete.suggest_tags("藍眼", str(en_csv), str(zh_csv))
    assert r_zh["items"] and r_zh["items"][0]["tag"] == "blue eyes"
    # 別名
    r_al = tagcomplete.suggest_tags("azure", str(en_csv), str(zh_csv))
    assert r_al["items"] and r_al["items"][0]["tag"] == "blue eyes"
    # 畫師 @
    r_ar = tagcomplete.suggest_tags("@wl", str(en_csv), str(zh_csv))
    assert r_ar["items"] and r_ar["items"][0]["insert"] == "@wlop"


def test_gemini_body_streaming_and_list_models(monkeypatch):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading
    from t2c import llm

    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            captured["get_path"] = self.path
            captured["get_key"] = self.headers.get("x-goog-api-key")
            payload = {
                "models": [
                    {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/embedding-001", "supportedGenerationMethods": ["embedContent"]},
                ]
            }
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            captured["post_path"] = self.path
            captured["post_key"] = self.headers.get("x-goog-api-key")
            captured["post_body"] = json.loads(self.rfile.read(length).decode("utf-8"))
            sse = (
                'data: {"candidates":[{"content":{"parts":[{"text":"思考中","thought":true}]}}]}\n\n'
                'data: {"candidates":[{"content":{"parts":[{"text":"{\\"ok\\": true}"}]},"finishReason":"STOP"}],'
                '"usageMetadata":{"promptTokenCount":10,"candidatesTokenCount":5,"totalTokenCount":15}}\n\n'
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(sse)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        monkeypatch.setenv("TEST_GEMINI_KEY", "fake-gemini-key")
        prov = {
            "id": "gemini",
            "type": "gemini",
            "name": "Google Gemini API",
            "base_url": f"http://127.0.0.1:{port}/v1beta",
            "model": "gemini-2.5-flash",
            "key_env": "TEST_GEMINI_KEY",
            "max_output": 4096,
            "temperature": 0.7,
            "json_mode": True,
            "safety_relax": True,
            "reasoning": {"adapter": "gemini_thinking", "storyboard": "low"},
        }
        models = llm.list_models(prov)
        assert models == ["gemini-2.5-flash"]
        assert captured["get_key"] == "fake-gemini-key"

        deltas, thoughts = [], []
        data, reply = llm.chat_json(
            prov,
            [{"role": "system", "content": "你是分鏡師"}, {"role": "user", "content": "請回 JSON"}],
            stage="storyboard",
            on_delta=deltas.append,
            on_thinking=thoughts.append,
        )
        assert data == {"ok": True}
        assert reply.finish == "stop"
        assert reply.usage == {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        assert "".join(thoughts) == "思考中"
        assert captured["post_key"] == "fake-gemini-key"
        assert captured["post_body"]["generationConfig"]["responseMimeType"] == "application/json"
        assert captured["post_body"]["generationConfig"]["thinkingConfig"]["thinkingBudget"] == 1024
        assert captured["post_body"]["systemInstruction"]["parts"][0]["text"] == "你是分鏡師"
        assert len(captured["post_body"]["safetySettings"]) == 5
    finally:
        srv.shutdown()
        srv.server_close()


def test_themes_and_tagcomplete_wired_in_static_ui():
    root = Path(__file__).resolve().parent.parent
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    assert "/static/themes.js" in html and "/static/tagcomplete.js" in html
    app_js = (root / "web" / "static" / "app.js").read_text(encoding="utf-8")
    assert "T2Themes.init()" in app_js and "T2Themes.button" in app_js
    assert (root / "web" / "static" / "themes.js").is_file()
    assert (root / "web" / "static" / "tagcomplete.js").is_file()


def test_crosshatch_and_dog_lineart_protection():
    # 白底（亮度 0.90 > white_cut=0.78）上畫一條細灰線（亮度 0.80），細墨線保護不該把它吃掉
    img = Image.new("RGB", (64, 64), (235, 235, 235))
    px = img.load()
    for x in range(10, 54):
        px[x, 32] = (175, 175, 175)
    out = finish.apply_finish(img, {
        "mode": "screentone",
        "tone_style": "crosshatch",
        "tone_cell": 5.0,
        "tone_angle": 35,
        "black_cut": 0.20,
        "white_cut": 0.78,
        "ink_color": "#141414",
        "paper_color": "#FFFFFF",
    })
    # 線條位置應明顯比背景暗，代表細線有被保留
    assert out.getpixel((32, 32))[0] < out.getpixel((32, 8))[0]
    assert "jp_crosshatch_ink" in finish.load_palettes()


def test_manga_effects_focus_and_speed_lines():
    from t2c import check, effects

    assert "effect" in check.PANEL_KEYS
    blank = Image.new("RGB", (200, 200), (255, 255, 255))
    assert effects.apply_effect(blank, None) is blank
    assert effects.apply_effect(blank, "none") is blank

    # 放射集中線：中心留白不蓋主體、四周有暗線，且同 seed 可重現
    f1 = effects.apply_effect(blank, {"kind": "focus", "center": [0.5, 0.5], "clear": 0.35}, seed="p001_k1")
    f2 = effects.apply_effect(blank, {"kind": "focus", "center": [0.5, 0.5], "clear": 0.35}, seed="p001_k1")
    assert f1.tobytes() == f2.tobytes()
    assert f1.getpixel((100, 100)) == (255, 255, 255)
    # 邊緣應出現暗線像素
    border_dark = sum(1 for x in range(200) if f1.getpixel((x, 2))[0] < 128)
    assert border_dark > 10

    # 平行速度線：中央留白、上下邊緣出現速度線
    sp = effects.apply_effect(blank, {"kind": "speed", "angle": 0, "clear": 0.4, "density": 1.2}, seed="p001_k2")
    assert sp.getpixel((100, 100)) == (255, 255, 255)
    edge_dark = sum(1 for x in range(200) if sp.getpixel((x, 5))[0] < 128 or sp.getpixel((x, 194))[0] < 128)
    assert edge_dark > 10

    with pytest.raises(ValueError):
        effects.normalize_effect("unknown_effect")


def test_manga_grammar_gutters_templates_bleed_flashback_and_pacing(tmp_path):
    from t2c import check, layout

    pages_data = layout.load_pages()
    gx, gy = layout.gutter_xy(pages_data["page"])
    assert gy > gx > 0  # 段間距 > 格間距
    for key in ("3b", "4b", "5b"):
        assert key in pages_data["templates"]

    # 分鏡節奏健檢
    monotone_board = {
        "pages": [
            {"page": 1, "template": "5a", "panels": [{"slot": i, "shot": "medium"} for i in range(1, 6)]},
            {"page": 2, "template": "5a", "panels": [{"slot": i, "shot": "medium"} for i in range(1, 6)]},
            {"page": 3, "template": "4a", "panels": [{"slot": i, "shot": "wide"} for i in range(1, 5)]},
        ]
    }
    warns = check.check_pacing(monotone_board, pages_data)
    msgs = [w.message for w in warns]
    assert all(w.level == "warn" for w in warns)
    assert any("連續" in m and "景別" in m for m in msgs)
    assert any("高密度版型" in m for m in msgs)
    assert any("缺少情緒起伏" in m for m in msgs)

    # 回憶黑底頁（bg: black）與無框出血格（border: false）
    proj = workspace.create_project(tmp_path / "m_demo", title="測試")
    rdir = compose.renders_dir(proj, 1)
    rdir.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (200, 200), (160, 160, 160)).save(rdir / "p001_k1_s1.png")
    Image.new("RGB", (200, 200), (180, 180, 180)).save(rdir / "p001_k2_s1.png")

    # 1) 回憶黑底頁：頁邊為黑、格框為白
    page_dark = {
        "page": 1, "template": "2h", "bg": "black",
        "panels": [{"slot": 1, "id": "p001_k1"}, {"slot": 2, "id": "p001_k2"}],
    }
    img_dark, _ = compose.compose_page(proj, 1, page_dark, pages_data, picks={})
    assert img_dark.getpixel((2, 2)) == (0, 0, 0)
    r1 = layout.panel_rect_px(pages_data["page"], pages_data["templates"]["2h"]["panels"][0])
    assert img_dark.getpixel((r1[0] + 1, (r1[1] + r1[3]) // 2)) == (255, 255, 255)

    # 2) 無框出血格：第 1 格貼齊頁頂左右出血至 (2, 2)，呈現圖色 (160, 160, 160)
    page_bleed = {
        "page": 1, "template": "2h",
        "panels": [{"slot": 1, "id": "p001_k1", "border": False}, {"slot": 2, "id": "p001_k2"}],
    }
    img_bleed, _ = compose.compose_page(proj, 1, page_bleed, pages_data, picks={})
    assert img_bleed.getpixel((2, 2)) == (160, 160, 160)
