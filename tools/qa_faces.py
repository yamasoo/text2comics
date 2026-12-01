#!/usr/bin/env python3
"""動漫臉框偵測（V6a，選用）：偵測出圖的臉，寫進 build/qa/chNNN.json；嵌字會優先避開偵測到的臉。

需要：pip install onnxruntime numpy
用法（在 text2comics 資料夾執行）：
    python tools/qa_faces.py --download                         # 第一次：下載模型（也可以在設定頁的「模型」分頁下載；中斷了會續傳）
    python tools/qa_faces.py examples/sample_comic 1            # 第 1 章的所有候選圖（偵測過、圖沒換的略過）
    python tools/qa_faces.py examples/sample_comic 1 --picks    # 只做選定的圖（快）
    python tools/qa_faces.py examples/sample_comic 1 --force    # 全部重做
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from t2c import modelhub, qa, settings  # noqa: E402
from t2c.compose import ComposeError  # noqa: E402
from t2c.project import Project, ProjectError  # noqa: E402
from t2c_extra import face_detect  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description="偵測出圖裡的動漫臉框（選用：onnxruntime＋numpy）")
    ap.add_argument("project", nargs="?", help="漫畫專案資料夾（有 project.yaml）")
    ap.add_argument("chapter", nargs="?", type=int, help="章節編號")
    ap.add_argument("--picks", action="store_true", help="只偵測選定的圖")
    ap.add_argument("--force", action="store_true", help="偵測過的也重做")
    ap.add_argument("--download", action="store_true", help="下載模型（已存在就略過）")
    ap.add_argument("--config", help="設定檔（預設 config.json）")
    args = ap.parse_args(argv)

    try:
        cfg = settings.load(args.config, root=ROOT)
    except (FileNotFoundError, ValueError) as error:   # 設定檔壞掉時仍可用預設值下載
        print("提醒：讀不了設定檔（%s），用預設值" % error, file=sys.stderr)
        cfg = {}
    opts = face_detect.settings_of(cfg, ROOT)

    if args.download:
        path = opts["model"]
        if path.is_file():
            print("模型已經在 %s" % path)
        else:
            # F7：走 t2c/modelhub（先寫 .part，中斷了再跑一次會續傳）
            info = modelhub.by_variant(opts["variant"])
            url = info["files"][0]["url"] if info else face_detect.MODEL_URL % opts["variant"]
            min_bytes = info["files"][0].get("min_bytes", 0) if info else 0
            shown = [-1]

            def progress(done, total):
                step = int(done * 10 / total) if total else -1
                if step != shown[0]:
                    shown[0] = step
                    print("  %.1f／%.1f MB" % (done / 1048576.0, total / 1048576.0) if total else "  %.1f MB" % (done / 1048576.0))

            try:
                modelhub.download_file(url, path, min_bytes=min_bytes, on_progress=progress)
            except modelhub.ModelHubError as error:
                print("錯誤：%s" % error, file=sys.stderr)
                return 2
            print("已下載 %s" % path)
        if not args.project:
            return 0
    if not args.project or not args.chapter:
        ap.print_usage(sys.stderr)
        print("錯誤：要給專案資料夾與章節編號", file=sys.stderr)
        return 2
    try:
        detector = face_detect.FaceDetector(opts["model"], opts["threshold"], opts["iou"])
        project = Project(args.project)
        result = qa.detect_chapter(
            project, args.chapter, detector, picks_only=args.picks, force=args.force,
            progress=lambda i, n, name: print("  [%d/%d] %s" % (i, n, name)))
    except (face_detect.FaceDetectError, ProjectError, ComposeError, qa.QaError, OSError) as error:
        print("錯誤：%s" % error, file=sys.stderr)
        return 2
    print("偵測 %d 張、略過 %d 張（偵測過）；共找到 %d 個臉框 → %s"
          % (result["done"], result["skipped"], result["faces"], result["path"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
