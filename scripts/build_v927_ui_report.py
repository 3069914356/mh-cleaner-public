from __future__ import annotations

from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path.home() / "Desktop"
OUTPUT = DESKTOP / "梦幻账号成长投资助手_V9.2.7界面与交互优化验收报告.docx"
SHOT_ROOT = ROOT / "artifacts" / "v927_ui_controls_20260820-022859" / "screenshots"

FONT = "Microsoft YaHei"
BLUE = "2E5E86"
DARK = "17324D"
LIGHT = "E8EEF5"
PALE = "F4F6F9"
GREEN = "1F6B45"
RED = "9B1C1C"
GRAY = "626C76"


def set_run_font(run, *, size: float = 10.5, bold: bool = False, color: str = "1F2933") -> None:
    run.font.name = FONT
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), FONT)
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), FONT)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), FONT)
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, *, top: int = 100, start: int = 120, bottom: int = 100, end: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths_dxa: list[int]) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths_dxa)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.first_child_found_in("w:tblInd")
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            cell.width = Inches(widths_dxa[idx] / 1440)
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.first_child_found_in("w:tcW")
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths_dxa[idx]))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def style_table(table, widths_dxa: list[int], *, first_col_center: bool = False) -> None:
    table.style = "Table Grid"
    set_table_geometry(table, widths_dxa)
    for idx, row in enumerate(table.rows):
        for col_idx, cell in enumerate(row.cells):
            if idx == 0:
                set_cell_shading(cell, LIGHT)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.05
                paragraph.alignment = (
                    WD_ALIGN_PARAGRAPH.CENTER if idx == 0 or (first_col_center and col_idx == 0)
                    else WD_ALIGN_PARAGRAPH.LEFT
                )
                for run in paragraph.runs:
                    set_run_font(run, size=9.2, bold=(idx == 0), color=DARK)
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    set_run_font(run, size={1: 16, 2: 13, 3: 11.5}[level], bold=True, color=BLUE if level < 3 else DARK)


def add_body(doc: Document, text: str, *, bold_prefix: str | None = None, color: str = "1F2933") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.1
    if bold_prefix and text.startswith(bold_prefix):
        r1 = p.add_run(bold_prefix)
        set_run_font(r1, bold=True, color=color)
        r2 = p.add_run(text[len(bold_prefix):])
        set_run_font(r2, color=color)
    else:
        set_run_font(p.add_run(text), color=color)


def add_status_callout(doc: Document) -> None:
    table = doc.add_table(rows=1, cols=1)
    cell = table.cell(0, 0)
    set_cell_shading(cell, "E9F5EE")
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run_font(p.add_run("最终结论：PASS  -  V9.2.7 已安装，可进入用户实际测试"), size=13, bold=True, color=GREEN)
    set_table_geometry(table, [9360])


def add_picture_page(
    doc: Document,
    title: str,
    path: Path,
    caption: str,
    *,
    width: float = 6.35,
    page_break: bool = True,
) -> None:
    if page_break:
        doc.add_page_break()
    add_heading(doc, title, 1)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=Inches(width))
    c = doc.add_paragraph()
    c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run_font(c.add_run(caption), size=9, color=GRAY)


def build() -> None:
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.72)
    section.bottom_margin = Inches(0.72)
    section.left_margin = Inches(1.0)
    section.right_margin = Inches(1.0)
    section.header_distance = Inches(0.35)
    section.footer_distance = Inches(0.35)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = FONT
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1
    for name, size, before, after in (
        ("Heading 1", 16, 16, 8),
        ("Heading 2", 13, 12, 6),
        ("Heading 3", 11.5, 8, 4),
    ):
        style = styles[name]
        style.font.name = FONT
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor.from_string(BLUE if name != "Heading 3" else DARK)
        style.font.bold = True
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run_font(header.add_run("梦幻账号成长投资助手 | V9.2.7 正式验收"), size=8.5, color=GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run_font(footer.add_run("内部交付证据  ·  2026-08-20"), size=8.5, color=GRAY)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(8)
    title.paragraph_format.space_after = Pt(4)
    set_run_font(title.add_run("梦幻账号成长投资助手"), size=23, bold=True, color=DARK)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_run_font(subtitle.add_run("V9.2.7 界面与交互优化验收报告"), size=16, bold=True, color=BLUE)

    metadata = doc.add_table(rows=4, cols=2)
    for row, values in enumerate((
        ("验收日期", "2026-08-20"),
        ("安装位置", r"D:\梦幻西游助手"),
        ("验收范围", "表格高度、滚轮、聊天问题定位、行高与列宽控制、安装版冷启动"),
        ("数据环境", "正式数据只读核对；界面测试使用隔离数据库"),
    )):
        metadata.cell(row, 0).text, metadata.cell(row, 1).text = values
    style_table(metadata, [2300, 7060], first_col_center=True)
    doc.add_paragraph()
    add_status_callout(doc)

    add_heading(doc, "1. 本轮修复结果", 1)
    add_body(doc, "本轮已将所有实际生成的表格统一检查，不再只修改截图中可见的几个模块。验收程序实际扫描 85 个表格控件，低于 8 行的数量为 0。")
    table = doc.add_table(rows=1, cols=3)
    table.rows[0].cells[0].text = "改进项"
    table.rows[0].cells[1].text = "最终行为"
    table.rows[0].cells[2].text = "验收结果"
    items = (
        ("最低可见行数", "AI助手摘要、AI状态、账号、活动、网址、候选知识等所有表格均不少于8行", "PASS"),
        ("鼠标滚轮", "鼠标停留在有右侧滚动条的表格或页面时，可直接上下滚动", "PASS"),
        ("聊天问题定位", "左侧用颜色标出用户问题；悬停显示完整问题；点击定位到对应问答", "PASS"),
        ("行高设置", "可直接输入24到120之间的行高数字并应用", "PASS"),
        ("列宽锁定", "锁定后不能拖动表头分隔线；解除锁定后恢复调整", "PASS"),
        ("按钮完整显示", "控制按钮分行布局，不再被窗口宽度截断", "PASS"),
        ("版本显示", "主窗口顶部和标题栏均显示 V9.2.7", "PASS"),
    )
    for values in items:
        cells = table.add_row().cells
        for idx, value in enumerate(values):
            cells[idx].text = value
            if idx == 2:
                for run in cells[idx].paragraphs[0].runs:
                    set_run_font(run, size=9.2, bold=True, color=GREEN)
    style_table(table, [2000, 5760, 1600], first_col_center=False)

    add_heading(doc, "2. 多角度交叉验证", 1)
    checks = doc.add_table(rows=1, cols=5)
    for idx, label in enumerate(("验证角度", "范围", "通过", "失败", "结论")):
        checks.rows[0].cells[idx].text = label
    for values in (
        ("全量自动化回归", "全部业务和UI测试", "612", "0", "PASS（另1项环境条件跳过）"),
        ("界面专项测试", "表格、滚轮、行高、列宽锁定、问题定位", "24", "0", "PASS"),
        ("浏览器与长截图", "WebView2、网页采集、区域长截图", "26", "0", "PASS"),
        ("真实控件扫描", "正式主界面实际生成表格", "85个", "0个低于8行", "PASS"),
        ("安装版冷启动", "D盘安装版连续启动", "2次", "0", "PASS"),
        ("数据库完整性", "安装隔离库及正式9库", "9/9", "0", "PASS"),
    ):
        cells = checks.add_row().cells
        for idx, value in enumerate(values):
            cells[idx].text = value
    style_table(checks, [1700, 3300, 1000, 1450, 1910], first_col_center=False)

    add_heading(doc, "3. 正式安装与一致性", 1)
    install = doc.add_table(rows=1, cols=2)
    install.rows[0].cells[0].text = "核对项目"
    install.rows[0].cells[1].text = "结果"
    for label, value in (
        ("安装目录", r"D:\梦幻西游助手"),
        ("桌面入口", r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk"),
        ("快捷方式目标", r"D:\梦幻西游助手\梦幻账号成长投资助手.exe"),
        ("安装显示版本", "梦幻账号成长投资助手 V9.2.7"),
        ("发布版与安装版哈希", "一致：6D1D9575FEF3DA3E2107AEE4602F5481546098EF00FAABC82C7512BB59033FA5"),
        ("安装包 SHA256", "C29C6801E038F55A3007642A67E9C32563F774A2B45F22B126182072D6580CD0"),
    ):
        cells = install.add_row().cells
        cells[0].text, cells[1].text = label, value
    style_table(install, [2450, 6910], first_col_center=False)

    add_heading(doc, "4. 正式数据安全核对", 1)
    add_body(doc, "正式数据库在开发前后均只读审计，9 个数据库的完整性检查全部为 ok，逻辑行数哈希及核心业务状态完全一致。")
    safety = doc.add_table(rows=1, cols=4)
    for idx, label in enumerate(("数据项", "开发前", "开发后", "结果")):
        safety.rows[0].cells[idx].text = label
    for values in (
        ("正式数据库", "9个", "9个", "一致"),
        ("账号", "7个", "7个", "一致"),
        ("账号快照", "94个", "94个", "一致"),
        ("资产ID", "50个", "50个", "一致"),
        ("资产状态", "43个使用中 / 7个已替换", "43个使用中 / 7个已替换", "一致"),
        ("投资记录", "8条", "8条", "一致"),
    ):
        cells = safety.add_row().cells
        for idx, value in enumerate(values):
            cells[idx].text = value
    style_table(safety, [2100, 2900, 2900, 1460], first_col_center=False)

    add_heading(doc, "5. 用户验收建议", 1)
    add_body(doc, "建议直接从桌面“梦幻账号成长投资助手”快捷方式启动，在 AI助手页查看两个8行模块；打开聊天窗口测试问题定位、鼠标滚轮、行高数字输入和列宽锁定。安装版已具备实际测试条件。")
    add_body(doc, "注意：本轮未执行关机，也没有保留任何自动关机任务。", bold_prefix="注意：", color=RED)

    add_picture_page(
        doc,
        "附图1  AI助手：最近对话摘要与AI状态",
        SHOT_ROOT / "01_AI助手_八行摘要与状态.png",
        "两个模块均配置为至少8行，并保留右侧纵向滚动。",
        width=5.75,
        page_break=False,
    )
    add_picture_page(
        doc,
        "附图2  AI聊天：用户问题定位与表格控制",
        SHOT_ROOT / "02_AI聊天_问题定位与完整表格按钮.png",
        "用户问题单独着色显示；点击可定位对应回答；行高可输入数字；锁定后列宽不可拖动。",
        width=6.15,
    )
    add_picture_page(
        doc,
        "附图3  网址页：八行候选表格与页面滚动",
        SHOT_ROOT / "03_网址页_八行候选与页面滚动.png",
        "候选知识表格不少于8行，操作按钮完整显示，页面右侧可纵向滚动。",
    )

    doc.core_properties.title = "梦幻账号成长投资助手_V9.2.7界面与交互优化验收报告"
    doc.core_properties.subject = "V9.2.7 正式安装、多行表格与交互验收"
    doc.core_properties.author = "Codex"
    doc.core_properties.comments = "基于隔离界面验收、全量回归、安装版冷启动及正式库只读审计生成。"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
