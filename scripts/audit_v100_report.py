from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from docx import Document


DOCX = Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_V1.0_核心架构升级开发测试报告_2026-08-11.docx")
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{%s}" % NS["w"]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> None:
    require(DOCX.exists() and DOCX.stat().st_size > 0, "DOCX missing")
    doc = Document(DOCX)
    require(len(doc.sections) == 1, "unexpected section count")
    section = doc.sections[0]
    require(section.page_width.twips == 12240, f"page width {section.page_width.twips}")
    require(section.page_height.twips == 15840, f"page height {section.page_height.twips}")
    require(all(value.twips == 1440 for value in (
        section.top_margin, section.right_margin, section.bottom_margin, section.left_margin
    )), "margins are not 1 inch")
    require(abs(section.header_distance.twips - 708) <= 1, "header distance")
    require(abs(section.footer_distance.twips - 708) <= 1, "footer distance")

    with zipfile.ZipFile(DOCX) as archive:
        document_root = ET.fromstring(archive.read("word/document.xml"))
        styles_root = ET.fromstring(archive.read("word/styles.xml"))
        numbering_root = ET.fromstring(archive.read("word/numbering.xml"))

    text = "".join(node.text or "" for node in document_root.findall(".//w:t", NS))
    for expected in (
        "梦幻账号成长投资助手 V1.0", "202 项自动化测试", "273 条血缘",
        "19. 验收结论与后续建议", "未运行正式 AI 分析",
    ):
        require(expected in text, f"missing report content: {expected}")
    require("TODO" not in text and "PLACEHOLDER" not in text, "placeholder text remains")

    tables = document_root.findall(".//w:tbl", NS)
    require(len(tables) >= 25, f"table count too low: {len(tables)}")
    for index, table in enumerate(tables, 1):
        tbl_w = table.find("./w:tblPr/w:tblW", NS)
        tbl_ind = table.find("./w:tblPr/w:tblInd", NS)
        require(tbl_w is not None and tbl_w.get(W + "w") == "9360", f"table {index} width")
        require(tbl_w.get(W + "type") == "dxa", f"table {index} width type")
        require(tbl_ind is not None and tbl_ind.get(W + "w") == "120", f"table {index} indent")
        grid_widths = [int(node.get(W + "w")) for node in table.findall("./w:tblGrid/w:gridCol", NS)]
        require(sum(grid_widths) == 9360, f"table {index} grid sum {sum(grid_widths)}")
        for row in table.findall("./w:tr", NS):
            cell_widths = [int(node.get(W + "w")) for node in row.findall("./w:tc/w:tcPr/w:tcW", NS)]
            require(cell_widths == grid_widths, f"table {index} cell geometry mismatch")

    normal = styles_root.find(".//w:style[@w:styleId='Normal']", NS)
    require(normal is not None, "Normal style missing")
    normal_spacing = normal.find("./w:pPr/w:spacing", NS)
    require(normal_spacing is not None, "Normal spacing missing")
    require(normal_spacing.get(W + "after") == "120", "Normal after spacing")
    require(normal_spacing.get(W + "line") == "264", "Normal line spacing")

    custom_starts = [
        node.get(W + "val")
        for node in numbering_root.findall(".//w:abstractNum/w:lvl/w:start", NS)
    ]
    require(custom_starts.count("1") >= 4, "numbered list restart definitions missing")
    require(len(doc.paragraphs) >= 110, "report is unexpectedly short")

    print(f"AUDIT_OK tables={len(tables)} paragraphs={len(doc.paragraphs)} size={DOCX.stat().st_size}")


if __name__ == "__main__":
    main()
