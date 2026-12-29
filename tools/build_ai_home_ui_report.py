from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_AI助手首页UI优化测试报告_2026-08-10.docx"
SCREENSHOT = ROOT / ".qa" / "ai_home_ui_1280x900_final_v2_20260810.png"

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "0B2545"
LIGHT_BLUE = "E8EEF5"
LIGHT_GRAY = "F2F4F7"
GREEN = "E8F5E9"
GREEN_TEXT = "1B5E20"
MUTED = "5B6570"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    margins = tc_pr.first_child_found_in("w:tcMar")
    if margins is None:
        margins = OxmlElement("w:tcMar")
        tc_pr.append(margins)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = margins.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            margins.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths: list[int]) -> None:
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    properties = table._tbl.tblPr
    for tag, value in (("tblW", sum(widths)), ("tblInd", 120)):
        node = properties.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            properties.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
    layout = properties.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        properties.append(layout)
    layout.set(qn("w:type"), "fixed")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        column = OxmlElement("w:gridCol")
        column.set(qn("w:w"), str(width))
        grid.append(column)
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
    first_row_properties = table.rows[0]._tr.get_or_add_trPr()
    table_header = first_row_properties.find(qn("w:tblHeader"))
    if table_header is None:
        table_header = OxmlElement("w:tblHeader")
        first_row_properties.append(table_header)
    table_header.set(qn("w:val"), "true")


def style_table(table) -> None:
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


def add_page_field(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = "PAGE"
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instruction, separate, text, end))
    paragraph.add_run(" 页")


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_paragraph(text, style=f"Heading {level}")
    paragraph.paragraph_format.keep_with_next = True


def add_label_paragraph(doc: Document, label: str, value: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(5)
    label_run = paragraph.add_run(f"{label}：")
    label_run.bold = True
    label_run.font.color.rgb = RGBColor.from_string(DARK_BLUE)
    paragraph.add_run(value)


def add_status_table(doc: Document, rows: tuple[tuple[str, str, str, str], ...]) -> None:
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    for cell, value in zip(table.rows[0].cells, ("编号", "验收项目", "结果", "验收证据")):
        cell.text = value
        set_cell_shading(cell, LIGHT_BLUE)
    for number, item, status, evidence in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, (number, item, status, evidence)):
            cell.text = value
        set_cell_shading(cells[2], GREEN)
    set_table_geometry(table, [700, 2450, 950, 5260])
    style_table(table)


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
    for run in header.runs:
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor.from_string(MUTED)
    add_page_field(section.footer.paragraphs[0])

    title = doc.add_paragraph()
    title.paragraph_format.space_after = Pt(4)
    title_run = title.add_run("AI助手首页UI优化测试报告")
    title_run.bold = True
    title_run.font.size = Pt(23)
    title_run.font.color.rgb = RGBColor(0, 0, 0)
    title_run._element.get_or_add_rPr().get_or_add_rFonts().set(
        qn("w:eastAsia"), "Microsoft YaHei"
    )
    subtitle = doc.add_paragraph("今日决策中心空间重排与1280×900第一屏验收")
    subtitle.paragraph_format.space_after = Pt(14)
    subtitle.runs[0].font.size = Pt(13)
    subtitle.runs[0].font.color.rgb = RGBColor.from_string(MUTED)

    metadata = doc.add_table(rows=4, cols=2)
    metadata.style = "Table Grid"
    for row, values in zip(
        metadata.rows,
        (
            ("项目", "梦幻账号成长投资助手"),
            ("完成日期", "2026年8月10日"),
            ("验收环境", "Windows本地测试沙盒，1280×900"),
            ("变更边界", "仅调整界面布局与显示密度；未修改数据库、AI业务逻辑和模型调用"),
        ),
    ):
        row.cells[0].text, row.cells[1].text = values
        set_cell_shading(row.cells[0], LIGHT_BLUE)
    set_table_geometry(metadata, [1800, 7560])
    style_table(metadata)

    callout = doc.add_table(rows=1, cols=1)
    callout.style = "Table Grid"
    callout.cell(0, 0).text = (
        "结论：AI助手首页布局优化已完成。1280×900第一屏可同时看到今日结论、最大短板、"
        "5项当前养成任务、6个账号入口和聊天输入框；全项目121项自动化测试全部通过。"
    )
    set_cell_shading(callout.cell(0, 0), GREEN)
    set_table_geometry(callout, [9360])
    style_table(callout)
    callout.cell(0, 0).paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(GREEN_TEXT)
    callout.cell(0, 0).paragraphs[0].runs[0].bold = True

    add_heading(doc, "1. 本次完成内容", 1)
    changes = doc.add_table(rows=1, cols=3)
    changes.style = "Table Grid"
    for cell, value in zip(changes.rows[0].cells, ("区域", "调整前", "调整后")):
        cell.text = value
        set_cell_shading(cell, LIGHT_BLUE)
    for values in (
        ("顾问提示", "标题和长说明占据较多高度", "保留标题；说明缩为一行，减少上下留白"),
        ("AI回复框", "配置高度10行，并可扩展占满剩余空间", "固定为3行，不再抢占决策区高度"),
        ("输入框", "配置高度3行", "调整为2行，发送与输入功能保持不变"),
        ("今日决策", "位于聊天区下方", "整体上移至第一屏顶部核心区域"),
        ("养成任务", "配置高度8行，只能看到部分任务", "提高为15行；5项任务以三行结构完整显示"),
        ("六账号入口", "位于聊天区下方", "与养成任务并列，保持3×2快速入口"),
        ("市场机会", "独占页面底部一行", "移入六账号卡片下方，入口继续保留"),
    ):
        cells = changes.add_row().cells
        for cell, value in zip(cells, values):
            cell.text = value
    set_table_geometry(changes, [1600, 3350, 4410])
    style_table(changes)

    add_heading(doc, "2. 空间优先级实现", 1)
    add_label_paragraph(doc, "第一优先", "当前养成任务。默认展示最多5项，每项含任务名称、当前状态、目标、预计成本和原因。")
    add_label_paragraph(doc, "第二优先", "今日结论、当前五开阶段、最大短板、当前建议和不建议事项。")
    add_label_paragraph(doc, "第三优先", "六账号快速入口，并保留辅助号标识与市场购买分析入口。")
    add_label_paragraph(doc, "第四优先", "AI聊天。回复区固定为紧凑高度，输入和发送事件保持原样。")
    add_label_paragraph(doc, "第五优先", "提示说明。仅保留“AI将读取账号、攻略、价格和历史方案进行分析。”一行。")

    add_heading(doc, "3. 1280×900实机视觉验收", 1)
    doc.add_paragraph(
        "程序以测试沙盒启动，并将窗口固定为1280×900。截图中无需滚动即可看到今日结论、"
        "最大短板、完整5项养成任务、六账号入口和聊天输入框；测试沙盒标识清晰可见。"
    )
    if SCREENSHOT.exists():
        picture = doc.add_picture(str(SCREENSHOT), width=Inches(6.35))
        picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
        picture._inline.docPr.set("title", "AI助手今日决策中心实机截图")
        picture._inline.docPr.set(
            "descr",
            "1280×900测试沙盒界面，显示今日结论、最大短板、5项养成任务、六账号入口和紧凑聊天区。",
        )
        caption = doc.add_paragraph("图1  AI助手今日决策中心，1280×900测试沙盒实机截图")
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption.paragraph_format.space_after = Pt(8)
        for run in caption.runs:
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor.from_string(MUTED)

    add_heading(doc, "4. 验收结果", 1)
    add_status_table(
        doc,
        (
            ("1", "1280×900打开AI助手", "通过", "窗口实际截图尺寸1280×900，默认进入AI助手"),
            ("2", "养成任务区域明显扩大", "通过", "任务框8行提升至15行，完整显示5项任务"),
            ("3", "AI说明区域明显缩小", "通过", "说明改为一行；回复框10行缩至3行，减少70%"),
            ("4", "核心信息无需滚动", "通过", "今日结论、最大短板和当前任务均在第一屏"),
            ("5", "输入框正常", "通过", "专项测试完成写入与读取；发送按钮事件未改"),
            ("6", "AI分析不受影响", "通过", "AI对话、真实性校验及全项目回归测试通过"),
        ),
    )

    add_heading(doc, "5. 自动化与回归测试", 1)
    add_label_paragraph(doc, "新增专项测试", "验证1280×900尺寸、布局顺序、核心控件可见、回复框和输入框高度、五项任务字段、六账号入口及输入框可写。")
    add_label_paragraph(doc, "全项目回归", "121项测试通过，耗时27.874秒；失败0项，错误0项。")
    add_label_paragraph(doc, "AI覆盖", "账号问答、价格问答、资料不足拒绝编造、证据校验、模型配置与三方案分析测试均通过。")
    add_label_paragraph(doc, "数据安全", "实机验收使用data/test测试沙盒；未修改正式数据库内容。")

    add_heading(doc, "6. 修改文件", 1)
    files = doc.add_table(rows=1, cols=2)
    files.style = "Table Grid"
    for cell, value in zip(files.rows[0].cells, ("文件", "修改用途")):
        cell.text = value
        set_cell_shading(cell, LIGHT_BLUE)
    for path, purpose in (
        ("src/mh_growth_assistant/app.py", "AI助手首页控件顺序、尺寸、任务排版与市场入口位置"),
        ("tests/test_ui_layout.py", "新增1280×900 AI首页专项UI测试"),
    ):
        cells = files.add_row().cells
        cells[0].text, cells[1].text = path, purpose
    set_table_geometry(files, [3900, 5460])
    style_table(files)

    add_heading(doc, "7. 最终结论", 1)
    paragraph = doc.add_paragraph()
    paragraph.add_run("结果：").bold = True
    paragraph.add_run(
        "AI助手首页已按“任务优先、结论其次、账号入口第三、聊天第四、说明最后”的顺序完成重排。"
        "本次没有增加业务功能，没有修改数据库，也没有改变AI读取、分析、校验或调用逻辑。"
    )

    doc.core_properties.title = "梦幻账号成长投资助手AI助手首页UI优化测试报告"
    doc.core_properties.subject = "今日决策中心1280×900界面验收"
    doc.core_properties.author = "Codex"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
