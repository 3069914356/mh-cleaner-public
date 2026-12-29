from __future__ import annotations

import json
import zipfile
from pathlib import Path

from docx import Document


REPORT = Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_每日活动智能攻略与实时活动事实系统V1开发测试报告.docx")
OUTPUT = Path(__file__).resolve().parents[1] / "artifacts" / "daily_activity_v1_docx_structural_qa.json"


def main() -> int:
    with zipfile.ZipFile(REPORT) as archive:
        bad_member = archive.testzip()
        members = archive.namelist()
        media = [name for name in members if name.startswith("word/media/")]
    document = Document(REPORT)
    text_parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            text_parts.extend(cell.text for cell in row.cells)
    text = "\n".join(text_parts)
    required = (
        "每日活动智能攻略与实时活动事实系统 V1",
        "2026-08-15",
        "钟馗捉鬼",
        "乌鸡国副本",
        "天罡地煞",
        "422/422",
        "50个asset_id保持不变",
        "未找到对应活动",
    )
    result = {
        "path": str(REPORT),
        "exists": REPORT.is_file(),
        "size_bytes": REPORT.stat().st_size,
        "zip_integrity": bad_member is None,
        "paragraph_count": len(document.paragraphs),
        "table_count": len(document.tables),
        "inline_shape_count": len(document.inline_shapes),
        "media_count": len(media),
        "section_count": len(document.sections),
        "required_text": {value: value in text for value in required},
        "core_title": document.core_properties.title,
    }
    result["passed"] = all(
        (
            result["exists"],
            result["zip_integrity"],
            result["size_bytes"] > 100_000,
            result["table_count"] >= 6,
            result["inline_shape_count"] == 3,
            result["media_count"] == 3,
            all(result["required_text"].values()),
        )
    )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
