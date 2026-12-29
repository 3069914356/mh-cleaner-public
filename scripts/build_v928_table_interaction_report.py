from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE = ROOT / "artifacts" / "v928_final_acceptance.json"
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_V9.2.8表格滚轮与列宽交互优化验收报告.docx"

FONT_LATIN = "Calibri"
FONT_EAST_ASIA = "Microsoft YaHei"
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "1F2933"
GRAY = "626C76"
LIGHT = "F2F4F7"
PALE_BLUE = "E8EEF5"
PALE_GREEN = "E9F5EE"
GREEN = "1F6B45"
RED = "9B1C1C"


def set_font(run, *, size: float = 11, bold: bool = False, color: str = INK) -> None:
    run.font.name = FONT_LATIN
    rpr = run._element.get_or_add_rPr()
    rpr.rFonts.set(qn("w:ascii"), FONT_LATIN)
    rpr.rFonts.set(qn("w:hAnsi"), FONT_LATIN)
    rpr.rFonts.set(qn("w:eastAsia"), FONT_EAST_ASIA)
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


def set_cell_margins(cell, *, top: int = 80, bottom: int = 80, start: int = 120, end: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", top), ("bottom", bottom), ("start", start), ("end", end)):
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths: list[int]) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths)))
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
    for width in widths:
        node = OxmlElement("w:gridCol")
        node.set(qn("w:w"), str(width))
        grid.append(node)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            width = widths[index]
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.first_child_found_in("w:tcW")
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def style_table(table, widths: list[int], *, header_fill: str = LIGHT) -> None:
    table.style = "Table Grid"
    set_table_geometry(table, widths)
    for row_index, row in enumerate(table.rows):
        if row_index == 0:
            tr_pr = row._tr.get_or_add_trPr()
            header = OxmlElement("w:tblHeader")
            header.set(qn("w:val"), "true")
            tr_pr.append(header)
        for column_index, cell in enumerate(row.cells):
            if row_index == 0:
                set_cell_shading(cell, header_fill)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.1
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if row_index == 0 else WD_ALIGN_PARAGRAPH.LEFT
                for run in paragraph.runs:
                    set_font(run, size=9.5, bold=(row_index == 0), color=DARK_BLUE if row_index == 0 else INK)


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_paragraph(style=f"Heading {level}")
    paragraph.paragraph_format.keep_with_next = True
    set_font(
        paragraph.add_run(text),
        size={1: 16, 2: 13, 3: 12}[level],
        bold=True,
        color=BLUE if level < 3 else DARK_BLUE,
    )


def add_body(doc: Document, text: str, *, color: str = INK, bold_prefix: str | None = None) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.line_spacing = 1.1
    if bold_prefix and text.startswith(bold_prefix):
        set_font(paragraph.add_run(bold_prefix), bold=True, color=color)
        set_font(paragraph.add_run(text[len(bold_prefix):]), color=color)
    else:
        set_font(paragraph.add_run(text), color=color)


def add_key_value_table(doc: Document, rows: list[tuple[str, str]]) -> None:
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "核对项目"
    table.rows[0].cells[1].text = "结果"
    for label, value in rows:
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = value
    style_table(table, [2500, 6860])


def build() -> None:
    acceptance = json.loads(ACCEPTANCE.read_text(encoding="utf-8"))
    document = Document()
    section = document.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1.0)
    section.bottom_margin = Inches(1.0)
    section.left_margin = Inches(1.0)
    section.right_margin = Inches(1.0)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    normal = document.styles["Normal"]
    normal.font.name = FONT_LATIN
    normal._element.rPr.rFonts.set(qn("w:ascii"), FONT_LATIN)
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), FONT_LATIN)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_EAST_ASIA)
    normal.font.size = Pt(11)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1
    for name, size, before, after, color in (
        ("Heading 1", 16, 16, 8, BLUE),
        ("Heading 2", 13, 12, 6, BLUE),
        ("Heading 3", 12, 8, 4, DARK_BLUE),
    ):
        style = document.styles[name]
        style.font.name = FONT_LATIN
        style._element.rPr.rFonts.set(qn("w:ascii"), FONT_LATIN)
        style._element.rPr.rFonts.set(qn("w:hAnsi"), FONT_LATIN)
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_EAST_ASIA)
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_font(header.add_run("梦幻账号成长投资助手 | V9.2.8 正式验收"), size=8.5, color=GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(footer.add_run("表格滚轮与列宽交互优化 | 2026-08-20"), size=8.5, color=GRAY)

    title = document.add_paragraph()
    title.paragraph_format.space_after = Pt(4)
    set_font(title.add_run("梦幻账号成长投资助手"), size=23, bold=True, color=DARK_BLUE)
    subtitle = document.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_font(subtitle.add_run("V9.2.8 表格滚轮与列宽交互优化验收报告"), size=16, bold=True, color=BLUE)

    metadata = document.add_table(rows=4, cols=2)
    for row, values in enumerate((
        ("验收日期", str(date(2026, 8, 20))),
        ("安装位置", r"D:\梦幻西游助手"),
        ("修复范围", "全软件表格、嵌套滚动、手动列宽、列宽锁定与宽度保存"),
        ("数据保护", "正式9库只读审计；界面交互使用隔离数据"),
    )):
        metadata.cell(row, 0).text = values[0]
        metadata.cell(row, 1).text = values[1]
    style_table(metadata, [2500, 6860], header_fill=PALE_BLUE)

    document.add_paragraph()
    callout = document.add_table(rows=1, cols=1)
    set_cell_shading(callout.cell(0, 0), PALE_GREEN)
    p = callout.cell(0, 0).paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(p.add_run("最终结论：PASS - 两个交互问题已全局修复，V9.2.8 已安装并通过交叉验证"), size=12.5, bold=True, color=GREEN)
    set_table_geometry(callout, [9360])

    add_heading(document, "1. 用户反馈与根本原因", 1)
    add_body(document, "问题一是内外两层都有纵向滚动条时，鼠标停在内层表格，内层到达底部后仍会吞掉滚轮事件，外层页面无法继续向下移动。")
    add_body(document, "问题二是拖动表头分隔线后，窗口刷新或尺寸变化会再次执行自动列宽计算，覆盖用户刚刚调整的宽度，因此出现松开鼠标后列宽自动回位。")
    cause_table = document.add_table(rows=1, cols=3)
    for index, label in enumerate(("问题", "原始原因", "修复原则")):
        cause_table.rows[0].cells[index].text = label
    for values in (
        ("内层到底后外层不动", "内层控件无条件拦截鼠标滚轮", "内层能动时消费事件；到边界后把事件交给外层"),
        ("列宽拖动后回弹", "自动列宽在刷新或缩放时覆盖手动宽度", "用户拖动即进入手动模式并持久保存；自动列宽只能显式恢复"),
    ):
        cells = cause_table.add_row().cells
        for index, value in enumerate(values):
            cells[index].text = value
    style_table(cause_table, [2150, 3500, 3710])

    add_heading(document, "2. 修复后的实际交互", 1)
    interaction = document.add_table(rows=1, cols=4)
    for index, label in enumerate(("场景", "鼠标操作", "软件行为", "结果")):
        interaction.rows[0].cells[index].text = label
    for values in (
        ("内层表格未到底", "在表格内向下滚动", "只滚动当前表格，外层页面保持不动", "符合预期"),
        ("内层表格已到底", "继续向下滚动", "滚轮自动交给外层页面，页面继续向下", "符合预期"),
        ("内层表格已到顶", "继续向上滚动", "滚轮自动交给外层页面，页面继续向上", "符合预期"),
        ("手动调整列宽", "拖动表头分隔线后松开", "宽度保留并保存，刷新与缩放不回弹", "符合预期"),
        ("锁定列宽", "点击锁定后再拖动", "分隔线不能再改变宽度", "符合预期"),
        ("恢复自动列宽", "点击自动列宽", "清除手动宽度并重新按内容计算", "符合预期"),
    ):
        cells = interaction.add_row().cells
        for index, value in enumerate(values):
            cells[index].text = value
    style_table(interaction, [1900, 2200, 3770, 1490])

    add_heading(document, "3. 全软件表格检查", 1)
    add_body(document, "本轮不是只修复截图中的账号装备表，而是扫描所有运行时表格及其列宽控制方式，确认没有第二套会在窗口变化时强制覆盖用户宽度的控制器。")
    runtime = acceptance["interaction_acceptance"]["runtime_table_audit"]
    audit_table = document.add_table(rows=1, cols=3)
    for index, label in enumerate(("表格类型", "数量", "检查结论")):
        audit_table.rows[0].cells[index].text = label
    for values in (
        ("统一受控表格", str(runtime["unified_controlled_tables"]), "支持手动列宽、锁定、自动列宽与保存"),
        ("AI结构化回答表格", str(runtime["structured_answer_tables"]), "使用相同防回弹规则"),
        ("固定布局普通表格", str(runtime["plain_fixed_layout_tables"]), "没有窗口变化时覆盖列宽的回调"),
        ("基础表格总数", str(runtime["base_treeviews"]), "全部纳入检查"),
        ("危险的重复列宽控制器", str(runtime["unsafe_configure_width_controller"]), "0，未发现"),
    ):
        cells = audit_table.add_row().cells
        for index, value in enumerate(values):
            cells[index].text = value
    style_table(audit_table, [2800, 1400, 5160])

    add_heading(document, "4. 真实交互与自动化测试", 1)
    add_body(document, "真实拖动样本中，第一列由196像素拖到285像素；松开鼠标并触发窗口尺寸变化后仍保持285像素，手动宽度状态和保存记录均存在。锁定后再次拖动，宽度不再变化。")
    tests = document.add_table(rows=1, cols=4)
    for index, label in enumerate(("测试层级", "通过", "失败", "覆盖范围")):
        tests.rows[0].cells[index].text = label
    for values in (
        ("真实滚轮与列宽专项", "6", "0", "边界接力、真实滚轮事件、拖动、持久化、锁定"),
        ("界面/每日活动/网址回归", "52", "0", "页面滚动、表格、活动和网址联动"),
        ("项目治理与UI复核", "33", "0", "版本、报告规则、表格控制器和交互复核"),
        ("全量回归", "617", "0", "全部现有业务；另1项环境条件跳过"),
    ):
        cells = tests.add_row().cells
        for index, value in enumerate(values):
            cells[index].text = value
    style_table(tests, [2550, 1100, 1100, 4610])

    add_heading(document, "5. 正式发布与冷启动", 1)
    add_key_value_table(document, [
        ("正式安装包", str(acceptance["installer"])),
        ("安装目录", str(acceptance["installed_application"])),
        ("桌面快捷方式", str(acceptance["desktop_shortcut"])),
        ("窗口标题", acceptance["installed_visible_window"]["title"]),
        ("两次冷启动", "10.857秒、10.766秒；退出码均为0"),
        ("程序文件一致性", "发布版与D盘安装版 SHA-256 完全一致"),
        ("安装包 SHA-256", acceptance["installer_sha256"]),
    ])

    add_heading(document, "6. 正式数据安全检查", 1)
    add_body(document, "修复前后均对正式9个数据库执行完整性检查和逻辑行数哈希比对。9/9均为ok，所有数据库逻辑哈希零差异。")
    safety = document.add_table(rows=1, cols=4)
    for index, label in enumerate(("正式数据项", "修复前", "修复后", "结论")):
        safety.rows[0].cells[index].text = label
    for values in (
        ("数据库", "9个", "9个", "一致"),
        ("账号", "7个", "7个", "一致"),
        ("账号快照", "94个", "94个", "一致"),
        ("资产ID", "50个", "50个", "一致"),
        ("资产状态", "43个使用中 / 7个已替换", "43个使用中 / 7个已替换", "一致"),
        ("投资记录", "8条", "8条", "一致"),
    ):
        cells = safety.add_row().cells
        for index, value in enumerate(values):
            cells[index].text = value
    style_table(safety, [2200, 2700, 2700, 1760])

    add_heading(document, "7. 用户实际验收方法", 1)
    add_body(document, "从桌面“梦幻账号成长投资助手”启动V9.2.8，进入账号页。鼠标停在内层表格并持续向下滚动：表格先滚动，到底后外层页面应自动继续向下。")
    add_body(document, "拖动任意受控表格的表头分隔线，松开鼠标后再滚动或缩放窗口，列宽应保持不变。点击“锁定列宽”后应无法继续拖动；点击“自动列宽”才会重新计算。")
    add_body(document, "本轮未执行关机，也没有保留自动关机任务。", color=RED, bold_prefix="本轮未执行关机")

    add_heading(document, "8. 修改文件与职责", 1)
    changed = document.add_table(rows=1, cols=2)
    changed.rows[0].cells[0].text = "文件"
    changed.rows[0].cells[1].text = "本轮职责"
    for name, responsibility in (
        ("app.py", "统一表格滚轮边界判断、外层页面接力、手动列宽保存和锁定行为"),
        ("structured_text_table.py", "AI结构化回答表格采用同一套列宽防回弹规则"),
        ("daily_activity_ui.py", "每日活动页内外滚动条实现边界接力"),
        ("url_resources_ui.py", "网址页滚轮接力；保留网址点击打开内置浏览器"),
        ("tests/test_ui_layout.py", "增加真实鼠标滚轮、真实拖动、持久化、锁定和全表格控制器审计"),
        ("PROJECT_STATE.json", "记录V9.2.8发布、测试、安装、哈希和数据库保护证据"),
    ):
        cells = changed.add_row().cells
        cells[0].text = name
        cells[1].text = responsibility
    style_table(changed, [2850, 6510])

    add_heading(document, "9. 最终验收结论", 1)
    add_body(document, "嵌套滚动已经实现“内层先滚、边界后外层接力”；手动列宽已经实现“松手不回弹、刷新不覆盖、重启可恢复、锁定后不可拖动”。所有现有业务回归为617项通过、0项失败。")
    final_callout = document.add_table(rows=1, cols=1)
    set_cell_shading(final_callout.cell(0, 0), PALE_GREEN)
    final_paragraph = final_callout.cell(0, 0).paragraphs[0]
    final_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(final_paragraph.add_run("交付状态：合格，可以从D盘安装版或桌面快捷方式开始实际测试"), size=12, bold=True, color=GREEN)
    set_table_geometry(final_callout, [9360])

    document.core_properties.title = "梦幻账号成长投资助手_V9.2.8表格滚轮与列宽交互优化验收报告"
    document.core_properties.subject = "全软件表格滚轮接力、列宽防回弹、安装版与正式数据保护验收"
    document.core_properties.author = "Codex"
    document.core_properties.comments = "基于真实Tk控件测试、全量回归、两次安装版冷启动和正式9库只读审计。"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    document.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
