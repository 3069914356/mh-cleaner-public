from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn


ROOT = Path(__file__).resolve().parents[1]
DOCS = [
    Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_V5.1思维规则融合与正式发布验收报告.docx"),
    Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_账号完整属性事实库导入验收报告.docx"),
]
OUTPUT = ROOT / "artifacts" / "v51_delivery_docx_audit.json"


def int_attr(element, name: str) -> int:
    value = element.get(qn(name))
    return int(value) if value is not None else 0


def audit(path: Path) -> dict:
    document = Document(path)
    section_checks = []
    for section in document.sections:
        section_checks.append(
            {
                "letter_size": (section.page_width.twips, section.page_height.twips) == (12240, 15840),
                "one_inch_margins": all(
                    value.twips == 1440
                    for value in (section.top_margin, section.bottom_margin, section.left_margin, section.right_margin)
                ),
                "header_footer_present": bool(section.header.paragraphs and section.footer.paragraphs),
            }
        )

    table_checks = []
    for index, table in enumerate(document.tables, start=1):
        grid = table._tbl.tblGrid
        grid_widths = [int_attr(col, "w:w") for col in grid.gridCol_lst]
        width_element = table._tbl.tblPr.find(qn("w:tblW"))
        indent_element = table._tbl.tblPr.find(qn("w:tblInd"))
        table_width = int_attr(width_element, "w:w") if width_element is not None else 0
        indent = int_attr(indent_element, "w:w") if indent_element is not None else 0
        header_repeat = bool(
            len(table.rows) == 1
            or (
                table.rows[0]._tr.trPr is not None
                and table.rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None
            )
        )
        row_widths_ok = True
        for row in table.rows:
            cell_widths = [int_attr(cell._tc.tcPr.tcW, "w:w") for cell in row.cells]
            if sum(cell_widths) != 9360:
                row_widths_ok = False
                break
        table_checks.append(
            {
                "index": index,
                "width": table_width,
                "indent": indent,
                "grid_sum": sum(grid_widths),
                "row_widths_ok": row_widths_ok,
                "header_repeat": header_repeat,
                "pass": table_width == 9360
                and indent == 120
                and sum(grid_widths) == 9360
                and row_widths_ok
                and header_repeat,
            }
        )

    heading_count = sum(1 for p in document.paragraphs if p.style.name.startswith("Heading"))
    report = {
        "path": str(path),
        "exists": path.exists(),
        "size": path.stat().st_size,
        "title": document.core_properties.title,
        "subject": document.core_properties.subject,
        "sections": section_checks,
        "heading_count": heading_count,
        "table_count": len(table_checks),
        "tables": table_checks,
    }
    report["pass"] = bool(
        report["title"]
        and report["subject"]
        and heading_count >= 5
        and all(all(item.values()) for item in section_checks)
        and all(item["pass"] for item in table_checks)
    )
    return report


def main() -> None:
    reports = [audit(path) for path in DOCS]
    payload = {"pass": all(item["pass"] for item in reports), "reports": reports}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"pass": payload["pass"], "output": str(OUTPUT)}, ensure_ascii=False))
    raise SystemExit(0 if payload["pass"] else 1)


if __name__ == "__main__":
    main()
