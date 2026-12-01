"""微7-5：POST /api/task/render 收 candidates（每格張數），出圖頁的張數欄位靠 /api/chapter/panels 的 candidates。

模型與 ComfyUI 都用假的（monkeypatch comfy.run），不連外網、不需要 GPU。
執行：python -m pytest tests/test_render_candidates.py -q
"""
import re
import sys
import time
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as app_module  # noqa: E402
from t2c import comfy, settings, workspace  # noqa: E402

client = TestClient(app_module.app, base_url="http://127.0.0.1")
SAMPLE = ROOT / "examples" / "sample_comic"

CFG = {
    "providers": [{"id": "fake", "type": "openai", "name": "假模型", "base_url": "https://example.invalid", "model": "m",
                   "key_env": "", "context_tokens": 200000, "max_output": 8000}],
    "default_provider": "fake",
    "comfy": {"url": "http://127.0.0.1:1", "workflow": "workflows/moss_layout.api.json",
              "models": {"unet": "u.safetensors", "clip": "c.safetensors", "vae": "v.safetensors"},
              "default_preset": "final", "presets": {"final": {"steps": 25}, "draft": {"steps": 4}}},
    "lettering": {},
}


# ---- 工具 -------------------------------------------------------------------------

def token():
    html = client.get("/").text
    return re.search(r'name="fe-token" content="([^"]+)"', html).group(1)


def post(path, body):
    return client.post(path, json=body, headers={"X-FE-Token": token()})


def png_bytes(value=128, size=(1000, 800)):
    buffer = BytesIO()
    Image.new("L", size, value).save(buffer, format="PNG")
    return buffer.getvalue()


def wait(job_id, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        data = client.get("/api/jobs/%s" % job_id).json()
        if data.get("status") in ("done", "error", "stopped"):
            return data
        time.sleep(0.05)
    raise AssertionError("任務沒有結束：%s" % job_id)


def render(root, **extra):
    return wait(post("/api/task/render", dict(project=root, chapter=1, **extra)).json()["id"])


def panel_rows(root):
    return {row["id"]: row for row in client.get("/api/chapter/panels", params={"project": root, "chapter": 1}).json()["panels"]}


def candidate_counts(root):
    return {pid: len(row["candidates"]) for pid, row in panel_rows(root).items()}


def change_lin_outfit(proj, was="plain white T-shirt", now="plain black T-shirt"):
    """改林曉雨的服裝（卡片改了 → 用到她的格過期）。"""
    path = proj.root / "bible" / "characters" / "lin.md"
    text = path.read_text(encoding="utf-8")
    assert was in text
    path.write_text(text.replace(was, now), encoding="utf-8")


# ---- fixture ----------------------------------------------------------------------

@pytest.fixture
def cfg(monkeypatch):
    monkeypatch.setattr(settings, "load", lambda path=None, root=None: dict(CFG, _path="test"))
    return CFG


@pytest.fixture
def fake_comfy(monkeypatch):
    calls = []

    def run(base, wf, out_id, should_stop=lambda: False, timeout=1800):
        calls.append(wf)
        return png_bytes(40 + len(calls) * 7 % 200)

    monkeypatch.setattr(comfy, "run", run)
    return calls


@pytest.fixture
def comic(tmp_path):
    return workspace.create_project(str(tmp_path / "comic"), "", sample=SAMPLE)


# ---- POST /api/task/render 的 candidates -------------------------------------------

def test_render_candidates_one_per_panel(comic, cfg, fake_comfy):
    """candidates: 1 → 每格只畫 1 張（範例專案 5 格：5 張，不是 15 張）。"""
    root = str(comic.root)
    done = render(root, candidates=1)
    assert done["status"] == "done", done
    assert done["result"]["text"] == "新出 5 張，略過 0 張（已存在）"
    assert len(fake_comfy) == 5
    assert candidate_counts(root) == {pid: 1 for pid in candidate_counts(root)}


def test_render_without_candidates_keeps_project_value(comic, cfg, fake_comfy):
    """沒帶 candidates → 照 project.yaml 的 candidates: 3，行為完全沒變。"""
    root = str(comic.root)
    done = render(root)
    assert done["status"] == "done", done
    assert done["result"]["text"] == "新出 15 張，略過 0 張（已存在）"
    assert len(fake_comfy) == 15
    assert set(candidate_counts(root).values()) == {3}


def test_render_candidates_range_is_1_12(tmp_path, cfg, fake_comfy):
    """1.18 起和 t2vn 同一個規則：1–12 的整數；超出範圍或不是整數回 400，不偷偷夾住。12 → 12 張／格。"""
    big = workspace.create_project(str(tmp_path / "big"), "", sample=SAMPLE)
    done = render(str(big.root), candidates=12)
    assert done["status"] == "done", done
    assert done["result"]["text"] == "新出 60 張，略過 0 張（已存在）"     # 5 格 × 12 張
    assert set(candidate_counts(str(big.root)).values()) == {12}

    for bad_value in (0, 13, 99, "-2", "abc", 1.5, True):
        bad = post("/api/task/render", {"project": str(big.root), "chapter": 1, "candidates": bad_value})
        assert bad.status_code == 400, bad_value
        assert bad.json()["code"] == "bad_candidates" and "1 到 12" in bad.json()["error"]


def test_render_stale_only_uses_candidates(comic, cfg, fake_comfy):
    """只重畫過期格那條路徑也吃 candidates：先 3 張，改卡片後帶 candidates: 1 → 每格只重畫 1 張。"""
    root = str(comic.root)
    assert render(root)["status"] == "done"
    assert len(fake_comfy) == 15
    change_lin_outfit(comic)

    done = render(root, stale=True, candidates=1)
    assert done["status"] == "done", done
    assert done["result"]["text"] == "重畫 3 格（3 張，舊候選備份在 build/render/backup/ch001/）"
    assert len(fake_comfy) == 18                                          # 15 + 3 格 × 1 張
    assert {item["key"] for item in done["items"]} == {"p001_k1", "p001_k4", "p001_k5"}
    backup = comic.root / "build" / "render" / "backup" / "ch001"
    assert len(sorted(backup.glob("*.png"))) == 3                         # 舊圖只備份被覆蓋的那 3 張
    assert set(candidate_counts(root).values()) == {3}                    # 其他候選還在


# ---- GET /api/chapter/panels 的 candidates -----------------------------------------

def test_panels_api_returns_candidates(comic, cfg, fake_comfy):
    """出圖頁的張數欄位提示：回 project.yaml 的 candidates；沒有這個鍵就回 1。"""
    root = str(comic.root)
    assert client.get("/api/chapter/panels", params={"project": root, "chapter": 1}).json()["candidates"] == 3

    path = comic.root / "project.yaml"
    text = path.read_text(encoding="utf-8")
    assert "candidates: 3" in text
    path.write_text("\n".join(line for line in text.splitlines() if not line.startswith("candidates:")) + "\n",
                    encoding="utf-8")
    assert client.get("/api/chapter/panels", params={"project": root, "chapter": 1}).json()["candidates"] == 1
