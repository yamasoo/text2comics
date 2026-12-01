"""微7-6：用目前的卡片補記出圖指紋（t2c/stale.backfill、tools/fingerprints.py）。

舊專案已經畫好的圖沒有 build/<章>/<格>.prompt.json，所以不會出現在「過期格」清單；補記之後清單才有效。
執行：PYTHONUTF8=1 python -m pytest tests/test_fingerprints.py -q
"""
import json
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from t2c import stale, workspace  # noqa: E402
from t2c.compile import compile_chapter  # noqa: E402
from t2c.project import Project  # noqa: E402

SAMPLE = ROOT / "examples" / "sample_comic"
CLI = ROOT / "tools" / "fingerprints.py"
# 範例第 1 章用到 lin 的三格（tests/test_stale_api.py 同一組）；k2 沒有角色、k3 只有 hao
WITH_IMAGES = ("p001_k1", "p001_k4", "p001_k5")
WITHOUT_IMAGES = ("p001_k2", "p001_k3")


# ---- 工具 -------------------------------------------------------------------------

def png_bytes(value=128, size=(8, 8)):
    buffer = BytesIO()
    Image.new("L", size, value).save(buffer, format="PNG")
    return buffer.getvalue()


def fingerprint_path(project, pid, chapter=1):
    return project.root / "build" / ("ch%03d" % chapter) / ("%s.prompt.json" % pid)


def snapshot(root):
    """目錄快照：相對路徑 → (大小, 內容)，用來證明 dry-run 一個位元組都沒寫。"""
    return {str(path.relative_to(root)): (path.stat().st_size, path.read_bytes())
            for path in sorted(root.rglob("*")) if path.is_file()}


def change_lin_outfit(project, was="plain white T-shirt", now="plain black T-shirt"):
    """改林曉雨的服裝（卡片改了 → 用到她的格過期；畫風、地點、分鏡都沒動）。"""
    path = project.root / "bible" / "characters" / "lin.md"
    text = path.read_text(encoding="utf-8")
    assert was in text
    path.write_text(text.replace(was, now), encoding="utf-8")


def run_cli(*args):
    env = dict(os.environ, PYTHONUTF8="1")
    return subprocess.run([sys.executable, str(CLI)] + [str(a) for a in args], cwd=str(ROOT),
                          capture_output=True, text=True, encoding="utf-8", env=env)


# ---- fixture ----------------------------------------------------------------------

@pytest.fixture
def comic(tmp_path):
    """範例專案的影本：沒有 build/（所以還沒有指紋），renders/ch001 只有 WITH_IMAGES 那幾格有候選圖。"""
    project = workspace.create_project(str(tmp_path / "comic"), "", sample=SAMPLE)
    assert isinstance(project, Project)
    assert not (project.root / "build").exists()
    folder = project.root / "renders" / "ch001"
    folder.mkdir(parents=True, exist_ok=True)
    for index, pid in enumerate(WITH_IMAGES):
        (folder / ("%s_s%d.png" % (pid, 1000 + index))).write_bytes(png_bytes(40 + index))
    return project


# ---- backfill ---------------------------------------------------------------------

def test_backfill_restores_fingerprints_like_a_render(comic):
    """沒有指紋檔的格：補回 build/ch001/<格>.prompt.json，內容跟出圖時 save_job 存的一樣。"""
    summary = stale.backfill(comic)
    assert summary == {"chapters": [{"chapter": 1, "added": 3, "skipped": 2, "dry_run": False}],
                       "added": 3, "skipped": 2}
    jobs = {job["id"]: job for job in compile_chapter(comic, comic.load_storyboard(1))}
    for pid in WITH_IMAGES:
        data = json.loads(fingerprint_path(comic, pid).read_text(encoding="utf-8"))
        assert data["id"] == pid and "prompt" not in data
        assert data["fingerprint"] == jobs[pid]["fingerprint"]
    for pid in WITHOUT_IMAGES:                       # 沒有候選圖的格不補
        assert not fingerprint_path(comic, pid).exists()


def test_stale_lists_backfilled_panels_only_after_card_change(comic):
    """補完之後：卡片沒改 → 不過期；改卡片 → 只列出有圖又有那個角色的格。"""
    stale.backfill(comic)
    assert stale.chapter(comic, 1) == []
    change_lin_outfit(comic)
    project = Project(comic.root)                     # 卡片改了：重新開專案才會讀到新卡片（Project 建立時載入）

    rows = {row["id"]: row for row in stale.chapter(project, 1)}
    assert sorted(rows) == sorted(WITH_IMAGES)        # k2 沒有角色、k3 只有 hao，不列
    first = rows["p001_k1"]
    assert first["files"] == ["p001_k1_s1000.png"]
    reason = first["reasons"][0]
    assert reason["source"] == "outfits.default" and reason["level"] == "ok"
    assert "lin" in reason["message"] and "服裝" in reason["message"]
    assert all("沒有候選圖" not in row["reasons"][0]["message"] for row in rows.values())


def test_backfill_keeps_existing_fingerprints_unless_forced(comic):
    """已經有指紋的格預設不動；--force 才重寫。"""
    stale.backfill(comic)
    path = fingerprint_path(comic, "p001_k1")
    broken = json.loads(path.read_text(encoding="utf-8"))
    broken["fingerprint"]["style"] = "壞掉的指紋"
    path.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")

    again = stale.backfill(comic)
    assert (again["added"], again["skipped"]) == (0, 5)
    assert again["chapters"][0]["added"] == 0
    assert json.loads(path.read_text(encoding="utf-8"))["fingerprint"]["style"] == "壞掉的指紋"

    forced = stale.backfill(comic, force=True)
    assert (forced["added"], forced["skipped"]) == (3, 2)
    jobs = {job["id"]: job for job in compile_chapter(comic, comic.load_storyboard(1))}
    assert json.loads(path.read_text(encoding="utf-8"))["fingerprint"] == jobs["p001_k1"]["fingerprint"]
    assert stale.chapter(comic, 1) == []              # 重寫後又對得上現在的卡片


def test_backfill_dry_run_writes_nothing(comic):
    """--dry-run：摘要照算（added 一樣），但目錄一個位元組都沒變、也不建 build/。"""
    before = snapshot(comic.root)
    summary = stale.backfill(comic, dry_run=True)
    assert summary == {"chapters": [{"chapter": 1, "added": 3, "skipped": 2, "dry_run": True}],
                       "added": 3, "skipped": 2}
    assert snapshot(comic.root) == before
    assert not (comic.root / "build").exists()
    assert stale.chapter(comic, 1) == []


# ---- CLI --------------------------------------------------------------------------

def test_cli_backfills_and_prints_counts(comic):
    """真的跑 tools/fingerprints.py：印出「補了幾章幾格、略過幾格」，檔案真的寫進去。"""
    done = run_cli(comic.root)
    assert done.returncode == 0, done.stderr
    assert "ch001：補 3 格" in done.stdout
    assert "已補記 1 章 3 格；略過 2 格（已經有指紋或沒有候選圖）" in done.stdout
    assert sorted(p.name for p in (comic.root / "build" / "ch001").glob("*.prompt.json")) == \
        sorted("%s.prompt.json" % pid for pid in WITH_IMAGES)

    quiet = run_cli(comic.root)                       # 第二次：全部已經有指紋
    assert quiet.returncode == 0 and "已補記 0 章 0 格；略過 5 格" in quiet.stdout


def test_cli_dry_run_and_force(comic):
    """--dry-run 只印不寫；--force 會重寫既有檔。"""
    dry = run_cli(comic.root, "--dry-run")
    assert dry.returncode == 0, dry.stderr
    assert "可補記 1 章 3 格；略過 2 格" in dry.stdout
    assert "--dry-run 沒有寫入任何檔案" in dry.stdout
    assert not (comic.root / "build").exists()

    stale.backfill(comic)
    path = fingerprint_path(comic, "p001_k4")
    path.write_text("{}", encoding="utf-8")
    kept = run_cli(comic.root)
    assert kept.returncode == 0 and path.read_text(encoding="utf-8") == "{}"
    forced = run_cli(comic.root, "--force", "--chapters", "1")
    assert forced.returncode == 0, forced.stderr
    assert "已補記 1 章 3 格；略過 2 格" in forced.stdout
    assert json.loads(path.read_text(encoding="utf-8"))["id"] == "p001_k4"


def test_cli_rejects_bad_input(comic):
    """參數／專案／章節有問題：印一句話到 stderr，結束碼 2。"""
    bad = run_cli(comic.root, "--chapters", "abc")
    assert bad.returncode == 2 and "--chapters" in bad.stderr
    missing = run_cli(comic.root / "nope")
    assert missing.returncode == 2 and "錯誤：" in missing.stderr
    absent = run_cli(comic.root, "--chapters", "2")
    assert absent.returncode == 2 and "分鏡" in absent.stderr
