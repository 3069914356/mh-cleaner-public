from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.guide_fusion_v4 import GuideKnowledgeFusionV4


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="梦幻西游攻略专家知识体系融合V4")
    parser.add_argument("--doubao-analysis", type=Path, default=Path(r"E:\开发者\豆包攻略整理结果"))
    parser.add_argument("--marvis-analysis", type=Path, default=Path(r"E:\开发者\马维斯攻略整理结果"))
    parser.add_argument("--doubao-raw", type=Path, default=Path(r"E:\开发者\豆包攻略"))
    parser.add_argument("--marvis-raw", type=Path, default=Path(r"E:\开发者\马维斯攻略"))
    parser.add_argument("--output", type=Path, default=Path(r"E:\开发者\最终AI攻略知识库"))
    parser.add_argument("--ocr-mode", choices=("off", "missing", "images", "all"), default="missing")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    fusion = GuideKnowledgeFusionV4(
        doubao_analysis=args.doubao_analysis,
        marvis_analysis=args.marvis_analysis,
        doubao_raw=args.doubao_raw,
        marvis_raw=args.marvis_raw,
        output_root=args.output,
        ocr_mode=args.ocr_mode,
    )
    summary = fusion.build()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

