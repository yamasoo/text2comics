"""V1g：服裝沒寫顏色或深淺時提醒（V1 第二輪回報「衣服顏色忽深忽淺」）。
執行：python -m pytest tests/test_v1g.py -q
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from t2c import bible_check as bc  # noqa: E402


def color_issues(outfits, look_en="A 30-year-old East Asian man with short black hair"):
    return [i for i in bc.check_outfits(outfits, look_en, "角色 x") if "顏色或深淺" in i.message]


@pytest.mark.parametrize("sentence", [
    "He wears a dark navy wool coat and gray trousers.",
    "He wears a light work jacket.",                          # 只有深淺也算（黑白畫風）
    "He wears an off-white shirt.",
    "He wears a khaki jumpsuit.",
])
def test_sentence_with_color_or_tone_passes(sentence):
    assert color_issues({"default": sentence}) == []


def test_sentence_without_any_color_warns():
    issues = color_issues({"default": "He wears an Alliance military uniform and leather boots."})
    assert len(issues) == 1 and issues[0].level == "warn" and "outfits.default" in issues[0].where
    assert "dark／light" in issues[0].message


def test_parts_list_each_item_without_color():
    outfits = {"default": {"top": ["a navy blazer", "a high collar with rank tabs"], "bottom": ["scuffed leather boots"], "set": []}}
    issues = color_issues(outfits)
    assert len(issues) == 1 and issues[0].level == "warn"
    assert "「a high collar with rank tabs」" in issues[0].message and "「scuffed leather boots」" in issues[0].message
    assert "navy blazer" not in issues[0].message
    outfits["default"]["top"][1] = "a black high collar with silver rank tabs"
    outfits["default"]["bottom"][0] = "dark brown leather boots"
    assert color_issues(outfits) == []


def test_color_warning_does_not_block_a_card():
    card = {"id": "x", "name": "某人", "look_en": "A 30-year-old East Asian man with short black hair and a lean build",
            "outfits": {"default": "He wears an Alliance military uniform."}}
    issues = bc.check_card(card, "character")
    assert [i for i in issues if "顏色或深淺" in i.message] and not [i for i in issues if i.level == "error"]


def test_words_inside_other_words_do_not_count():
    """「redress」「tank」之類不算顏色（\\b 邊界）。"""
    assert color_issues({"default": "He wears a tank top and redressed cargo shorts."})
