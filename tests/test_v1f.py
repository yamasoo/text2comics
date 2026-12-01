"""V1f 小修批次（V1 實機一章第一輪的發現，docs/qa/V1_實機一章.md 第 4.2、4.3 節）：
1. 分鏡規則 13＋檢查：scene／objects.caption 不寫要畫出來的字（生圖會照字面畫字而且常拼錯）。
2. 直排嵌字的標點正規化：半形 !?,;: 與 " → 直排用的全形與「」；只動畫出來的字，不改分鏡與原著。
3. 記錄產生它的 t2c 版本：build/version.txt 與每格 prompt.json 的 t2c_version。

模型與 ComfyUI 都用假的，不連外網、不需要 GPU。
執行：python -m pytest tests/test_v1f.py -q
"""
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from t2c import __version__, check, letter, prompts, stale  # noqa: E402
from t2c.compile import compile_chapter, save_job  # noqa: E402
from t2c.project import Project, record_version  # noqa: E402

SAMPLE = ROOT / "examples" / "sample_comic"


# ---- 1. 畫面裡不寫可讀的字 ---------------------------------------------------------

def readable(value, label="scene"):
    issues = []
    check._readable_text(value, label, "第 1 頁第 1 格", issues)
    return issues


def test_storyboard_rules_forbid_readable_text_on_screens():
    rules = prompts.STORYBOARD_RULES
    assert "13. **畫面裡不寫可讀的字**" in rules
    assert "the screen reads -0.4" in rules                 # 反例照實寫出來，模型才知道不能這樣寫
    assert "14. 只輸出 JSON" in rules                        # 原本的最後一條改編號，沒有被吃掉


@pytest.mark.parametrize("text, hit", [
    ("Extreme close-up of the secondary screen readout glowing red.", "readout"),     # V1 tests p003_k2
    ("Readout reading intake pressure minus 0.4.", "Readout"),
    ("Two reserve bars, one full and one stopped at sixty-three percent.", "percent"),  # V1 tests p003_k1
    ("A giant projection screen with a eugenics law title.", "title"),                 # V1 銀英 p008_k1
    ('A sign saying "EUGENICS LAW" hangs above the stage.', "saying"),     # 報最前面的那一處
    ('A banner with "NEW ORDER" printed on it.', '"NEW ORDER"'),
    ("The display reads 63% in large digits.", "reads"),
    ("A hand striking out three words on an official document.", "words"),            # V1 銀英 p007_k4
])
def test_readable_text_is_a_warning(text, hit):
    issues = readable(text)
    assert len(issues) == 1 and issues[0].level == "warn"
    assert "「%s」" % hit in issues[0].message and "規則 13" in issues[0].message


@pytest.mark.parametrize("text", [
    "A young woman holds out a folded umbrella under a shop awning.",
    "A screen showing a pressure gauge dropping into the red zone.",
    "A huge screen showing an official emblem and a double-helix diagram.",
    "Close-up of a hand pressing a large square button on the console.",
    "He is reading a book by the window.",                   # 「reading」本身不算
])
def test_plain_descriptions_do_not_warn(text):
    assert readable(text) == []


def test_check_panel_reports_caption_text_but_does_not_block():
    project = Project(SAMPLE)
    panel = {"slot": 1, "shot": "close", "angle": "eye", "scene": "A console in a dim cockpit.",
             "characters": [], "objects": [{"caption": "A screen that reads ENGINE FAILURE", "box": [0.1, 0.1, 0.9, 0.9]}]}
    issues = check.check_panel(project, 1, panel)
    texts = [i for i in issues if "規則 13" in i.message]
    assert len(texts) == 1 and texts[0].level == "warn" and "objects.caption" in texts[0].message
    assert not [i for i in issues if i.level == "error"]


def test_sample_storyboard_has_no_false_positive():
    storyboard = json.loads((SAMPLE / "storyboard" / "ch001.json").read_text(encoding="utf-8"))
    project = Project(SAMPLE)
    for page in storyboard["pages"]:
        for panel in page["panels"]:
            assert not [i for i in check.check_panel(project, page["page"], panel) if "規則 13" in i.message]


# ---- 2. 直排標點正規化 -------------------------------------------------------------

@pytest.mark.parametrize("raw, shown", [
    ('"前進!再前進!"', "「前進！再前進！」"),                          # 銀英 p002_k2
    ("這樣做不會\n太過份了嗎?\"", "這樣做不會\n太過份了嗎？」"),           # 銀英 p008_k1：只有關引號 → 」
    ('"……我的前面是\n聰明的敵人，', "「……我的前面是\n聰明的敵人，"),     # 引言被切成兩框：第一框只有開引號 → 「
    ("資源,\n漸漸消耗殆盡", "資源，\n漸漸消耗殆盡"),
    ("等等;還有:", "等等；還有："),
    ("嗎?!", "嗎？！"),
    ("“宇宙”的天則", "「宇宙」的天則"),
    ("!開頭", "！開頭"),
])
def test_vertical_punct(raw, shown):
    assert letter.vertical_punct(raw) == shown


@pytest.mark.parametrize("text", ["OK!", "3:15 出發", "Ver 1.2, final", "普通句子。", "「已經是全形」！"])
def test_vertical_punct_leaves_ascii_and_fullwidth_alone(text):
    assert letter.vertical_punct(text) == text


def test_tokenize_applies_only_when_vertical():
    vertical = letter.tokenize('"前進!!"', vertical=True)
    assert [u[1] for u in vertical] == ["「", "前", "進", "！！", "」"]
    assert vertical[3][0] == "t"                             # 兩個全形驚嘆號照舊縱中橫
    horizontal = "".join(u[1] for u in letter.tokenize('"前進!"', vertical=False))
    assert horizontal == '"前進!"'                            # 橫排不動


def test_lettering_keeps_storyboard_text_and_override_check(tmp_path):
    """只動畫出來的字：分鏡原文不變；letters 裡記的舊台詞（原文）比對時不會被當成「台詞改過了」。"""
    root = tmp_path / "comic"
    shutil.copytree(SAMPLE, root, ignore=shutil.ignore_patterns("pages", "build"))
    path = root / "storyboard" / "ch001.json"
    storyboard = json.loads(path.read_text(encoding="utf-8"))
    bubble = storyboard["pages"][0]["panels"][0]["bubbles"][0]
    bubble["text"] = '"等一下!"'
    path.write_text(json.dumps(storyboard, ensure_ascii=False), encoding="utf-8")
    letters_path = root / "letters" / "ch001.json"
    letters_path.parent.mkdir(exist_ok=True)
    letters_path.write_text(json.dumps({"version": 1, "chapter": 1, "panels": {
        "p001_k1": {"bubbles": [{"text": '"等一下!"', "center": [0.8, 0.2]}]}}}, ensure_ascii=False), encoding="utf-8")
    project = Project(root)
    from t2c import compose
    settings = letter.Settings.from_config({})
    page = compose.find_page(project.load_storyboard(1), 1)
    plan = letter.plan_page(project, 1, page, project.pages(), compose.load_picks(project, 1),
                            letter.load_letters(project, 1), settings)
    first = plan["panels"][0]["bubbles"][0]
    drawn = "".join(u[1] for line in first["lines"] for u in line)
    assert drawn == "「等一下！」"
    assert not [w for w in plan["warnings"] if "台詞改過了" in w]
    assert json.loads(path.read_text(encoding="utf-8"))["pages"][0]["panels"][0]["bubbles"][0]["text"] == '"等一下!"'


# ---- 3. 記錄產生它的 t2c 版本 ------------------------------------------------------

def test_record_version_appends_lines(tmp_path):
    project = Project.__new__(Project)
    project.root = tmp_path
    record_version(project, "plan ch001")
    record_version(project, "render ch001 3 張（profile moss）")
    lines = (tmp_path / "build" / "version.txt").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    stamp, version, action = lines[1].split("\t")
    assert version == "t2c %s" % __version__ and action == "render ch001 3 張（profile moss）" and "T" in stamp


def test_record_version_never_raises():
    record_version(object(), "沒有 root 的物件")              # 寫不進去就算了，不能讓工作失敗
    record_version(None, "None")


def test_save_job_records_version_and_stale_still_reads(tmp_path):
    project = Project(SAMPLE)
    job = compile_chapter(project, project.load_storyboard(1))[0]
    path = save_job(tmp_path, job)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["t2c_version"] == __version__ and "prompt" not in data
    assert data["fingerprint"] == job["fingerprint"]


def test_render_and_adapt_write_version_log(tmp_path, monkeypatch):
    from t2c import comfy, render, settings, workspace
    from test_ui import CFG
    monkeypatch.setattr(settings, "load", lambda path=None, root=None: dict(CFG, _path="test"))
    monkeypatch.setattr(comfy, "run", lambda base, wf, out, should_stop=None, timeout=1800: b"PNG-DATA")
    proj = workspace.create_project(str(tmp_path / "c"), "", sample=SAMPLE)
    (proj.root / "renders" / "ch001").mkdir(parents=True, exist_ok=True)
    jobs = render.chapter_jobs(proj, 1)
    written = render.render_jobs(proj, 1, jobs, CFG)
    lines = (proj.root / "build" / "version.txt").read_text(encoding="utf-8").splitlines()
    assert lines and lines[-1].split("\t")[1] == "t2c %s" % __version__
    assert lines[-1].split("\t")[2].startswith("render ch001 %d 張" % len(written))
    stored = stale.stored(proj, 1)
    assert stored and all(json.loads((proj.root / "build" / "ch001" / ("%s.prompt.json" % pid)).read_text(
        encoding="utf-8"))["t2c_version"] == __version__ for pid in stored)
    again = render.render_jobs(proj, 1, jobs, CFG)          # 全部略過：沒畫就不記
    assert again == [] and len((proj.root / "build" / "version.txt").read_text(encoding="utf-8").splitlines()) == len(lines)


def test_adapt_stages_write_version_log(tmp_path):
    import test_adapt
    root = tmp_path / "comic"
    root.mkdir()
    shutil.copy(SAMPLE / "project.yaml", root / "project.yaml")
    shutil.copytree(SAMPLE / "bible", root / "bible")
    shutil.copytree(SAMPLE / "source", root / "source")
    proj = Project(root)
    fake = test_adapt.ScriptedLLM(test_adapt.good_replies())
    test_adapt.make(proj, fake).run_all(1)
    actions = [line.split("\t")[2] for line in (root / "build" / "version.txt").read_text(encoding="utf-8").splitlines()]
    assert actions == ["plan ch001", "script ch001", "storyboard ch001"]
