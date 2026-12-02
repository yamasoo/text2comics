#!/usr/bin/env python3
"""補記出圖指紋（微7-6）：舊專案已經畫好的圖沒有指紋檔，補一次「過期格」清單才會有效。

用法（在 text2comics 資料夾執行）：
    python tools/fingerprints.py examples/sample_comic                  # 全部章節，只補還缺的
    python tools/fingerprints.py examples/sample_comic --chapters 1,2   # 只處理這兩章
    python tools/fingerprints.py examples/sample_comic --force          # 已經有指紋的格也重寫
    python tools/fingerprints.py examples/sample_comic --dry-run        # 只印要做什麼，不寫檔

只補「renders/chNNN/ 已經有候選圖、但 build/chNNN/<格 id>.prompt.json 還缺」的格：有指紋檔之後，
卡片改了才會讓那一格出現在過期清單；補記不動出圖流程，也不碰 renders/ 的檔案內容。
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from t2c import comfy, settings, stale  # noqa: E402
from t2c.compile import CompileError  # noqa: E402
from t2c.project import Project, ProjectError  # noqa: E402


def parse_chapters(text):
    """--chapters 1,2 → [1, 2]；沒給＝None（全部章節）。"""
    if text is None or not str(text).strip():
        return None
    try:
        return [int(bit) for bit in str(text).replace("，", ",").split(",") if bit.strip()]
    except ValueError:
        raise ValueError("--chapters 只能是逗號分隔的章節編號，例如 --chapters 1,2")


def main(argv=None):
    ap = argparse.ArgumentParser(description="用目前的卡片補記出圖指紋（build/<章>/<格>.prompt.json）")
    ap.add_argument("project", help="漫畫專案資料夾（有 project.yaml）")
    ap.add_argument("--chapters", help="只處理這幾章，逗號分隔（例：1,2）；省略＝全部章節")
    ap.add_argument("--force", action="store_true", help="已經有指紋檔的格也重寫")
    ap.add_argument("--dry-run", action="store_true", help="只印要做什麼，不寫檔")
    ap.add_argument("--profile", help="出圖 profile（決定指紋的提示詞格式，MOSS／Anima）；省略用 project.yaml 的 comfy_profile，再沒有就 comfy.default_profile")
    ap.add_argument("--config", help="指定 config.json")
    args = ap.parse_args(argv)

    try:
        chapters = parse_chapters(args.chapters)
        project = Project(args.project)
        profile = None
        try:                                          # P3：讀不到設定就照 MOSS 記（和 1.23.0 以前一樣）
            cfg = settings.load(args.config, root=ROOT)
            profile = comfy.resolve_profile(cfg, name=args.profile, project_config=project.config)
        except (comfy.ComfyError, FileNotFoundError) as error:
            if args.profile:
                raise ValueError(str(error))
        summary = stale.backfill(project, chapters=chapters, force=args.force, dry_run=args.dry_run, profile=profile)
    except (ProjectError, CompileError, ValueError) as error:
        print("錯誤：%s" % error, file=sys.stderr)
        return 2

    verb = "可補" if args.dry_run else "補"
    done = 0
    for row in summary["chapters"]:
        if not row["added"]:
            continue
        done += 1
        print("ch%03d：%s %d 格（build/ch%03d/）" % (row["chapter"], verb, row["added"], row["chapter"]))
    print("%s記 %d 章 %d 格；略過 %d 格（已經有指紋或沒有候選圖）%s"
          % ("可補" if args.dry_run else "已補", done, summary["added"], summary["skipped"],
             "；--dry-run 沒有寫入任何檔案" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
