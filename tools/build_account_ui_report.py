from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path.home() / "Desktop"
OUTPUT = DESKTOP / "梦幻账号成长投资助手_账号页面UI优化开发测试报告_2026-08-10.docx"
SCREEN_MAIN = ROOT / ".qa" / "account_ui_1280x900_final.png"
SCREEN_DETAIL = ROOT / ".qa" / "account_ui_expanded_scrolled.png"

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "0B2545"
LIGHT_BLUE = "E8EEF5"
LIGHT_GRAY = "F2F4F7"
GREEN = "E8F5E9"
GREEN_TEXT = "1B5E20"
RED = "9B1C1C"
MUTED = "5B6570"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths: list[int]) -> None:
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    for tag, value in (("tblW", sum(widths)), ("tblInd", 120)):
        node = tbl_pr.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tbl_pr.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            width = widths[index]
            cell.width = Inches(width / 1440)
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def add_page_field(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instr, separate, text, end))
    paragraph.add_run(" 页")


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_paragraph(text, style=f"Heading {level}")
    paragraph.paragraph_format.keep_with_next = True


def add_label_paragraph(doc: Document, label: str, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(5)
    label_run = paragraph.add_run(label + "：")
    label_run.bold = True
    label_run.font.color.rgb = RGBColor.from_string(DARK_BLUE)
    paragraph.add_run(text)


def style_table_text(table) -> None:
    for row_index, row in enumerate(table.rows):
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.1
                for run in paragraph.runs:
                    run.font.size = Pt(9.5)
                    run.font.name = "Calibri"
                    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
                    if row_index == 0:
                        run.bold = True
                        run.font.color.rgb = RGBColor.from_string(INK)


def build() -> Path:
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25
    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 18, 10),
        ("Heading 2", 13, BLUE, 14, 7),
        ("Heading 3", 12, DARK_BLUE, 10, 5),
    ):
        style = styles[name]
        style.font.name = "Calibri"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.text = "梦幻账号成长投资助手｜UI开发测试报告"
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for run in header.runs:
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor.from_string(MUTED)
    add_page_field(section.footer.paragraphs[0])

    title = doc.add_paragraph()
    title.paragraph_format.space_after = Pt(4)
    run = title.add_run("账号页面UI布局优化开发测试报告")
    run.bold = True
    run.font.size = Pt(23)
    run.font.color.rgb = RGBColor(0, 0, 0)
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    subtitle = doc.add_paragraph("从资料展示页升级为简洁卡片式账号投资面板")
    subtitle.paragraph_format.space_after = Pt(14)
    subtitle.runs[0].font.size = Pt(13)
    subtitle.runs[0].font.color.rgb = RGBColor.from_string(MUTED)

    metadata = doc.add_table(rows=4, cols=2)
    metadata.style = "Table Grid"
    rows = (
        ("项目", "梦幻账号成长投资助手"),
        ("测试日期", "2026年8月10日"),
        ("测试环境", "Windows本地测试沙盒，1280×900"),
        ("变更边界", "仅界面布局和交互；未修改数据库结构、业务逻辑或AI分析逻辑"),
    )
    for row, values in zip(metadata.rows, rows):
        row.cells[0].text, row.cells[1].text = values
        set_cell_shading(row.cells[0], LIGHT_BLUE)
    set_table_geometry(metadata, [1800, 7560])
    style_table_text(metadata)

    callout = doc.add_table(rows=1, cols=1)
    callout.style = "Table Grid"
    callout.cell(0, 0).text = (
        "结论：账号页面卡片化改造已完成。六账号、辅助号与6号参战号均可见，"
        "详细资料折叠和全区域滚轮正常；全项目120项自动化测试全部通过。"
    )
    set_cell_shading(callout.cell(0, 0), GREEN)
    set_table_geometry(callout, [9360])
    style_table_text(callout)
    callout.cell(0, 0).paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(GREEN_TEXT)
    callout.cell(0, 0).paragraphs[0].runs[0].bold = True

    add_heading(doc, "1. 开发范围与边界", 1)
    add_label_paragraph(doc, "本次目标", "让用户打开账号页面后，5秒内知道账号身份、定位、最大问题和下一步动作。")
    add_label_paragraph(doc, "保持不变", "数据库结构、已有数据读取逻辑、账号快照逻辑、AI分析逻辑、市场与导入能力。")
    add_label_paragraph(doc, "测试数据", "实机视觉验收仅使用data/test测试沙盒；未打开或修改正式账号数据库。")

    add_heading(doc, "2. 完成的界面改造", 1)
    changes = (
        ("五开账号概览", "六个账号采用3×2紧凑卡片，保留账号编号、角色名、等级、门派、类型、定位、短板与状态。"),
        ("账号核心卡片", "集中显示账号评分、最大问题、下一步、目标、价值与快照版本；编辑入口位于右上角。"),
        ("资料完整度", "人物、装备、宝宝、修炼、资源五项独立显示；高、中、低分别使用绿色、黄色、红色。"),
        ("AI当前判断", "压缩为阶段、优势、最大短板和建议；详细内容通过折叠区查看。"),
        ("详细资料", "人物、装备、宝宝、宠装、修炼、资源、投资、成长历史等默认收起，按需展开。"),
        ("团队仓库", "共享资产卡片上移，第一屏即可查看数量与历史估值，并可进入仓库详情。"),
        ("滚动体验", "账号页面只保留一个主要滚动区，鼠标位于账号卡、核心卡或正文区域时均可滚动。"),
    )
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.rows[0].cells[0].text = "区域"
    table.rows[0].cells[1].text = "改造结果"
    for cell in table.rows[0].cells:
        set_cell_shading(cell, LIGHT_BLUE)
    for label, detail in changes:
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = detail
    set_table_geometry(table, [2100, 7260])
    style_table_text(table)

    add_heading(doc, "3. 第一屏视觉验收", 1)
    doc.add_paragraph(
        "在1280×900窗口中，六账号、团队仓库、当前账号核心判断和五项资料完整度均完整显示。"
        "账号评分依据已移入折叠详情，避免占用第一屏高度。"
    )
    if SCREEN_MAIN.exists():
        picture = doc.add_picture(str(SCREEN_MAIN), width=Inches(6.35))
        picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption = doc.add_paragraph("图1  1280×900账号投资面板第一屏")
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption.paragraph_format.space_after = Pt(8)
        for run in caption.runs:
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor.from_string(MUTED)

    add_heading(doc, "4. 详细资料与滚轮验收", 1)
    doc.add_paragraph(
        "点击“查看完整资料”后，评分依据、基础资料、人物属性、当前装备、宝宝、宠装、修炼、"
        "资源、投资、成长历史、AI详细分析和团队仓库详情均可展开。实机滚轮已从页面上部滚动至成长历史区域。"
    )
    if SCREEN_DETAIL.exists():
        picture = doc.add_picture(str(SCREEN_DETAIL), width=Inches(6.35))
        picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption = doc.add_paragraph("图2  详细资料展开并滚轮下移后的页面")
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption.paragraph_format.space_after = Pt(8)
        for run in caption.runs:
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor.from_string(MUTED)

    add_heading(doc, "5. 验收结果", 1)
    acceptance = (
        ("1", "六账号全部显示", "通过", "3×2卡片共6张"),
        ("2", "5号辅助账号正常显示", "通过", "显示辅助账号，不参与战斗结论"),
        ("3", "6号参战账号正常显示", "通过", "显示参战账号与当前定位"),
        ("4", "详细资料展开正常", "通过", "12个折叠区域可独立或全部展开"),
        ("5", "全内容区滚轮正常", "通过", "实机与自动化测试均通过"),
        ("6", "1280×900显示完整", "通过", "第一屏核心区域无截断"),
        ("7", "不修改数据库", "通过", "本次代码未改数据库结构；视觉验收仅用测试沙盒"),
        ("8", "不影响AI分析", "通过", "AI与全项目回归测试通过"),
    )
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    for cell, text in zip(table.rows[0].cells, ("编号", "验收项", "结果", "证据")):
        cell.text = text
        set_cell_shading(cell, LIGHT_BLUE)
    for number, item, status, evidence in acceptance:
        cells = table.add_row().cells
        for cell, value in zip(cells, (number, item, status, evidence)):
            cell.text = value
        set_cell_shading(cells[2], GREEN)
    set_table_geometry(table, [700, 2500, 1000, 5160])
    style_table_text(table)

    add_heading(doc, "6. 自动化测试统计", 1)
    add_label_paragraph(doc, "专项UI测试", "13项通过，包括新增的六账号3×2布局、折叠、滚轮和1280×900验证。")
    add_label_paragraph(doc, "全项目回归", "120项通过，耗时约25.45秒，失败0项、错误0项。")
    add_label_paragraph(doc, "覆盖范围", "AI对话、批量导入、资料去重、价格、市场分析、实时更新、快照、全景档案、文档解析和数据环境隔离。")

    add_heading(doc, "7. 修改文件", 1)
    files = doc.add_table(rows=1, cols=2)
    files.style = "Table Grid"
    files.rows[0].cells[0].text = "文件"
    files.rows[0].cells[1].text = "用途"
    for cell in files.rows[0].cells:
        set_cell_shading(cell, LIGHT_BLUE)
    for path, purpose in (
        ("src/mh_growth_assistant/app.py", "账号投资面板布局、卡片、折叠、滚轮及摘要展示"),
        ("tests/test_ui_layout.py", "新增账号卡片式UI专项验收测试"),
    ):
        cells = files.add_row().cells
        cells[0].text, cells[1].text = path, purpose
    set_table_geometry(files, [3900, 5460])
    style_table_text(files)

    add_heading(doc, "8. 最终结论", 1)
    paragraph = doc.add_paragraph()
    paragraph.add_run("结果：").bold = True
    paragraph.add_run(
        "账号页面已从密集资料展示页变为简洁卡片式账号投资面板。用户可先做快速判断，"
        "再按需展开原有完整资料；正式数据、数据库结构和AI分析逻辑均未因本次UI改造发生改变。"
    )

    doc.core_properties.title = "梦幻账号成长投资助手账号页面UI布局优化开发测试报告"
    doc.core_properties.subject = "账号卡片式投资面板UI验收"
    doc.core_properties.author = "Codex"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
