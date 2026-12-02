"""R2（1.22.1）：右翻的書左頁是奇數頁、右頁是偶數頁。改編規劃的提示詞、模板說明、版型庫標籤、雙頁攤開預覽要一致。

1.17.0–1.22.0 的提示詞寫成「偶數頁是左頁（翻頁前）」，和頁面分頁的雙頁攤開（第 1 頁單頁、之後右偶左奇）相反。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from t2c import prompts  # noqa: E402


def test_plan_rules_put_the_turn_on_odd_left_pages():
    rules = prompts.plan_rules("日式黑白頁漫")
    assert "**奇數頁（左頁）是翻頁前**" in rules
    assert "偶數頁（右頁）" in rules
    assert "偶數頁是左頁" not in rules and "奇數頁（右頁）" not in rules


def test_template_notes_and_layout_labels_agree():
    note = json.loads((ROOT / "t2c" / "data" / "pages.json").read_text(encoding="utf-8"))["_說明"]
    assert "before＝適合奇數頁" in note and "after＝適合偶數頁" in note
    js = (ROOT / "web" / "static" / "layouts.js").read_text(encoding="utf-8")
    assert re.search(r'before: "翻頁前（奇數頁', js) and re.search(r'after: "翻頁後（偶數頁', js)


def test_spread_preview_is_right_even_left_odd():
    """雙頁攤開：第 1 頁單頁起手，之後每一組右頁是偶數頁、左頁是奇數頁並標「翻頁前」。"""
    js = (ROOT / "web" / "static" / "pages.js").read_text(encoding="utf-8")
    assert "右=偶數頁, 左=奇數頁" in js
    assert "const rightPage = data.pages[i];" in js and "const leftPage = data.pages[i + 1]" in js   # i=1 → 第 2 頁在右
    assert "（翻頁前）" in js
