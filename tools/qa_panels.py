#!/usr/bin/env python3
"""看圖校對＋候選排序（V6b）：檢查出圖的人數、多出的字、彩色殘留，寫進 build/qa/chNNN.json；出圖頁依分數排序。

看圖模型：config.json 的 stage_providers.qa 指定一個支援看圖的 provider（例如 llama.cpp 跑 Qwen3-VL、Gemini）。
沒指定時只做彩色檢查（不需要模型）。本機模型和 ComfyUI 不要同時佔 GPU：出圖批次跑完再跑這支。

用法（在 text2comics 資料夾執行）：
    python tools/qa_panels.py <專案資料夾> 1                  # 第 1 章所有候選圖（校對過、圖沒換的略過）
    python tools/qa_panels.py <專案資料夾> 1 --picks          # 只校對每一格選定的圖
    python tools/qa_panels.py <專案資料夾> 1 --color-only     # 只做彩色檢查（不呼叫模型）
    python tools/qa_panels.py <專案資料夾> 1 --force          # 全部重做
    python tools/qa_panels.py <專案資料夾> 1 --template labels.json   # 產生人工標記檔（先填好預測，你再改）
    python tools/qa_panels.py <專案資料夾> 1 --eval labels.json       # 拿人工標記算抓到率與誤報率
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from t2c import llm, qa, settings, vision  # noqa: E402
from t2c.compose import ComposeError  # noqa: E402
from t2c.project import Project, ProjectError  # noqa: E402

CODE_TEXT = {"people": "人數", "text": "多出文字", "duplicate": "同一人兩次", "color": "彩色殘留", "any": "任何問題"}


def _pct(value):
    return "—" if value is None else "%.0f%%" % (value * 100)


def print_eval(result):
    print("比對 %d 張（有預測沒標記 %d 張、有標記沒校對 %d 張）" % (result["images"], result["unlabeled"], result["unreviewed"]))
    print("%-8s %10s %12s" % ("問題", "抓到率", "誤報率"))
    for code, row in result["codes"].items():
        print("%-8s %6s（%d/%d） %6s（%d/%d）" % (CODE_TEXT[code], _pct(row["recall"]), row["hits"], row["positives"],
                                              _pct(row["false_rate"]), row["false_alarms"], row["negatives"]))
    anyrow = result["codes"]["any"]
    if anyrow["missed"]:
        print("漏掉：" + "、".join(anyrow["missed"][:20]))
    if anyrow["false"]:
        print("誤報：" + "、".join(anyrow["false"][:20]))


def main(argv=None):
    ap = argparse.ArgumentParser(description="看圖校對＋候選排序（V6b）")
    ap.add_argument("project", help="漫畫專案資料夾（有 project.yaml）")
    ap.add_argument("chapter", type=int, help="章節編號")
    ap.add_argument("--picks", action="store_true", help="只校對選定的圖")
    ap.add_argument("--force", action="store_true", help="校對過的也重做")
    ap.add_argument("--color-only", action="store_true", help="只做彩色檢查，不呼叫看圖模型")
    ap.add_argument("--template", metavar="FILE", help="把目前的預測寫成人工標記檔（不跑校對）")
    ap.add_argument("--eval", metavar="FILE", help="拿人工標記檔算抓到率與誤報率（不跑校對）")
    ap.add_argument("--config", help="設定檔（預設 config.json）")
    args = ap.parse_args(argv)

    try:
        cfg = settings.load(args.config, root=ROOT)
        project = Project(args.project)
        if args.template:
            pred = vision.predicted(project, args.chapter, cfg)
            path = Path(args.template)
            path.write_text(json.dumps({"_說明": "每張圖填真正有的問題：people／text／duplicate／color；[] 是沒問題。"
                                                 "不確定的圖整行刪掉。",
                                        "images": {k: sorted(v) for k, v in sorted(pred.items())}},
                                       ensure_ascii=False, indent=1), encoding="utf-8")
            print("寫好 %d 張的標記範本 → %s（目前填的是校對的預測，請照實際改）" % (len(pred), path))
            return 0
        if args.eval:
            print_eval(vision.evaluate(vision.predicted(project, args.chapter, cfg), vision.load_labels(args.eval)))
            return 0
        prov, why = (None, "只做彩色檢查") if args.color_only else vision.provider(cfg)
        if prov is None:
            print("提醒：%s" % why, file=sys.stderr)
        result = vision.review_chapter(project, args.chapter, prov=prov, cfg=cfg, picks_only=args.picks, force=args.force,
                                       progress=lambda i, n, name: print("  [%d/%d] %s" % (i, n, name)))
    except (FileNotFoundError, ValueError, ProjectError, ComposeError, qa.QaError, vision.VisionError,
            llm.LLMError, OSError) as error:
        print("錯誤：%s" % error, file=sys.stderr)
        return 2
    for line in result["errors"]:
        print("看圖模型失敗：%s" % line, file=sys.stderr)
    print("%s校對 %d 張、略過 %d 張（校對過）、%d 張失敗；%d 張有問題 → %s"
          % ("看圖＋彩色" if result["vision"] else "彩色", result["done"], result["skipped"], result["failed"],
             result["issues"], result["path"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
