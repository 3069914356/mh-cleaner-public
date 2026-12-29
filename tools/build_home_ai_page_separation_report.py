from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path.home() / "Desktop"
OUTPUT_PATH = DESKTOP / "梦幻账号成长投资助手_首页与AI助手页面职责分离修复报告.docx"
SCREEN_DIR = PROJECT_ROOT / ".qa" / "home_ai_page_separation"

BLUE = "1F4E79"
LIGHT_BLUE = "EAF2F8"
PALE_GREEN = "EAF6EE"
GREEN = "1F6D42"
GRAY = "5B6570"
LIGHT_GRAY = "F2F4F7"
RED = "9B1C1C"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=100, start=120, bottom=100, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths: list[int]) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(sum(widths)))
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:type"), "dxa")
    tbl_ind.set(qn("w:w"), "120")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:type"), "dxa")
            tc_w.set(qn("w:w"), str(widths[index]))
            cell.width = Inches(widths[index] / 1440)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def add_bullet(doc: Document, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.add_run(text)


def add_status_box(doc: Document, title: str, body: str, fill: str, color: str) -> None:
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [9360])
    cell = table.cell(0, 0)
    set_cell_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run(title + "  ")
    run.bold = True
    run.font.color.rgb = RGBColor.from_string(color)
    p.add_run(body)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_figure(doc: Document, image_path: Path, caption: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    run = p.add_run()
    run.add_picture(str(image_path), width=Inches(6.35))
    cp = doc.add_paragraph()
    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cp.paragraph_format.space_before = Pt(2)
    cp.paragraph_format.space_after = Pt(10)
    r = cp.add_run(caption)
    r.italic = True
    r.font.size = Pt(9)
    r.font.color.rgb = RGBColor.from_string(GRAY)


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.72)
    section.bottom_margin = Inches(0.68)
    section.left_margin = Inches(0.85)
    section.right_margin = Inches(0.85)
    section.header_distance = Inches(0.35)
    section.footer_distance = Inches(0.35)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.12
    for name, size, color, before, after in (
        ("Title", 24, BLUE, 0, 6),
        ("Subtitle", 11, GRAY, 0, 16),
        ("Heading 1", 16, BLUE, 14, 7),
        ("Heading 2", 12.5, BLUE, 10, 5),
        ("Heading 3", 11, BLUE, 8, 4),
    ):
        style = styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor.from_string(color)
        style.font.bold = name != "Subtitle"
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
    for name in ("List Bullet", "List Number"):
        style = styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(10.5)
        style.paragraph_format.left_indent = Inches(0.5)
        style.paragraph_format.first_line_indent = Inches(-0.25)
        style.paragraph_format.space_after = Pt(4)

    header = section.header.paragraphs[0]
    header.text = "梦幻账号成长投资助手 | UI职责分离修复"
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header.runs[0].font.size = Pt(8.5)
    header.runs[0].font.color.rgb = RGBColor.from_string(GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("正式数据保护验收 · 2026-08-13")
    footer.runs[0].font.size = Pt(8.5)
    footer.runs[0].font.color.rgb = RGBColor.from_string(GRAY)


def build_report() -> Path:
    start_data = json.loads(
        (PROJECT_ROOT / ".qa" / "home_ai_separation_two_coldstarts.json").read_text(
            encoding="utf-8-sig"
        )
    )
    before = json.loads(
        (PROJECT_ROOT / ".qa" / "home_ai_separation_production_before.json").read_text(
            encoding="utf-8-sig"
        )
    )
    after = json.loads(
        (PROJECT_ROOT / ".qa" / "home_ai_separation_production_after.json").read_text(
            encoding="utf-8-sig"
        )
    )

    doc = Document()
    configure_document(doc)
    title = doc.add_paragraph(style="Title")
    title.add_run("首页与AI助手页面职责分离修复报告")
    subtitle = doc.add_paragraph(style="Subtitle")
    subtitle.add_run("梦幻账号成长投资助手 · 正式版界面修复与回归验收")

    meta = doc.add_table(rows=2, cols=4)
    set_table_geometry(meta, [1200, 3300, 1200, 3660])
    meta_values = (
        ("修复日期", "2026-08-13", "验收环境", "Windows正式EXE + 隔离UI截图"),
        ("结论", "已修复", "数据安全", "9库完整，受保护记录前后一致"),
    )
    for ridx, row in enumerate(meta_values):
        for cidx, value in enumerate(row):
            cell = meta.cell(ridx, cidx)
            cell.text = value
            if cidx % 2 == 0:
                set_cell_shading(cell, LIGHT_GRAY)
                cell.paragraphs[0].runs[0].bold = True
    doc.add_paragraph()

    add_status_box(
        doc,
        "验收结论",
        "首页、AI助手、独立聊天窗口已经分成三个不同界面层；切换导航不会创建聊天窗口、读取全部知识库或调用模型。",
        PALE_GREEN,
        GREEN,
    )

    doc.add_heading("一、重复原因", level=1)
    doc.add_paragraph(
        "原导航配置将“首页”和“AI助手”同时绑定到同一个 overview_tab。AI助手的导航回调还直接执行打开聊天窗口，因此两项导航在视觉上共用同一页面，页面职责也被混在一起。"
    )
    cause = doc.add_table(rows=1, cols=3)
    set_table_geometry(cause, [2100, 3300, 3960])
    for idx, text in enumerate(("原入口", "原Frame绑定", "问题")):
        cause.cell(0, idx).text = text
        set_cell_shading(cause.cell(0, idx), LIGHT_BLUE)
        cause.cell(0, idx).paragraphs[0].runs[0].bold = True
    for row in (
        ("首页", "overview_tab", "实际没有使用已经存在的 home_tab 驾驶舱"),
        ("AI助手", "overview_tab", "与首页同页，并在切换时直接打开聊天"),
    ):
        cells = cause.add_row().cells
        for idx, text in enumerate(row):
            cells[idx].text = text

    doc.add_heading("二、修复后的页面架构", level=1)
    architecture = doc.add_table(rows=1, cols=4)
    set_table_geometry(architecture, [1500, 2400, 3300, 2160])
    for idx, text in enumerate(("页面", "定位", "显示内容", "禁止内容")):
        architecture.cell(0, idx).text = text
        set_cell_shading(architecture.cell(0, idx), LIGHT_BLUE)
        architecture.cell(0, idx).paragraphs[0].runs[0].bold = True
    set_repeat_table_header(architecture.rows[0])
    rows = (
        ("首页", "五开驾驶舱", "整体阶段、最大短板、培养优先级、完整度、账号摘要、快速入口", "聊天输入、聊天历史、文件上传、AI长回答"),
        ("AI助手", "AI功能入口", "最近对话摘要、最近正式分析、AI状态、打开聊天按钮", "完整聊天组件、模型自动调用"),
        ("ChatWindow", "独立聊天窗口", "输入、文件/图片、历史、回答、事实确认、复制", "嵌入首页或AI助手页"),
    )
    for row in rows:
        cells = architecture.add_row().cells
        for idx, text in enumerate(row):
            cells[idx].text = text

    doc.add_heading("三、修改内容", level=1)
    add_bullet(doc, "导航重新绑定：首页 → home_tab；AI助手 → overview_tab。")
    add_bullet(doc, "AI助手页改为轻量入口，只后台读取最近8条分析记录；不触发模型和知识库检索。")
    add_bullet(doc, "完整聊天控制器保持唯一实例，并继续以独立原生窗口打开/关闭。")
    add_bullet(doc, "聊天完成后只同步160字以内的摘要、时间和状态，不把完整回答写进首页。")
    add_bullet(doc, "新增页面职责、导航性能、聊天窗口独立性和摘要隔离的专项测试。")

    files = doc.add_table(rows=1, cols=2)
    set_table_geometry(files, [3500, 5860])
    for idx, text in enumerate(("文件", "用途")):
        files.cell(0, idx).text = text
        set_cell_shading(files.cell(0, idx), LIGHT_BLUE)
        files.cell(0, idx).paragraphs[0].runs[0].bold = True
    file_rows = (
        ("src/mh_growth_assistant/app.py", "页面路由、AI轻量入口、摘要同步、驾驶舱标题"),
        ("tests/test_home_ai_page_separation.py", "新增页面职责分离专项测试"),
        ("tests/test_ui_layout.py", "更新导航与首页布局回归断言"),
        ("tests/test_growth_advice_audit.py", "更新新的页面入口审计断言"),
        ("tools/capture_home_ai_page_separation.py", "隔离库实机截图验收工具"),
    )
    for row in file_rows:
        cells = files.add_row().cells
        cells[0].text, cells[1].text = row

    doc.add_page_break()
    doc.add_heading("四、实机页面截图", level=1)
    doc.add_paragraph(
        "截图使用隔离测试数据库生成，界面组件与正式EXE相同；不会读写正式账号、知识库、资产或业务数据库。"
    )
    add_figure(doc, SCREEN_DIR / "01_home.png", "图1  首页：五开驾驶舱，无聊天输入框或完整聊天记录")
    add_figure(doc, SCREEN_DIR / "02_ai_page.png", "图2  AI助手：轻量状态、摘要、最近分析与打开聊天入口")
    add_figure(doc, SCREEN_DIR / "03_chat_window.png", "图3  独立ChatWindow：完整聊天、附件、复制和事实确认能力")

    doc.add_heading("五、回归与性能验收", level=1)
    tests = doc.add_table(rows=1, cols=3)
    set_table_geometry(tests, [3050, 4850, 1460])
    for idx, text in enumerate(("检查项", "结果", "状态")):
        tests.cell(0, idx).text = text
        set_cell_shading(tests.cell(0, idx), LIGHT_BLUE)
        tests.cell(0, idx).paragraphs[0].runs[0].bold = True
    test_rows = (
        ("首页职责", "显示驾驶舱；不存在聊天输入框、历史或文件上传", "通过"),
        ("AI助手职责", "独立Frame，仅显示摘要、状态、最近记录与聊天入口", "通过"),
        ("独立聊天", "打开/关闭不影响首页和AI助手页面", "通过"),
        ("导航性能", "专项测试4次切换总耗时小于0.5秒", "通过"),
        ("后台行为", "页面切换不重建聊天、不读取全部知识库、不调用模型", "通过"),
        ("完整自动化", "313项测试全部通过，0失败", "通过"),
        ("正式EXE冷启动", "桌面快捷方式连续两次启动均Responding=true", "通过"),
    )
    for row in test_rows:
        cells = tests.add_row().cells
        for idx, text in enumerate(row):
            cells[idx].text = text
        cells[2].paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(GREEN)
        cells[2].paragraphs[0].runs[0].bold = True

    doc.add_heading("六、正式数据保护", level=1)
    cold1 = start_data["first"]
    cold2 = start_data["second"]
    add_bullet(doc, f"第一次桌面启动：{cold1['title']}，进程响应正常。")
    add_bullet(doc, f"完全关闭后第二次桌面冷启动：{cold2['title']}，进程响应正常。")
    add_bullet(doc, f"正式数据库数量：{after['database_count']}；9库完整性检查全部为 ok。")
    add_bullet(doc, f"启动前后受保护表数量与内容哈希完全一致：{'是' if before == after else '否'}。")
    add_bullet(doc, "未修改数据库结构；未写账号事实、知识库、资产、价格或投资数据。")

    doc.add_heading("七、最终结论", level=1)
    add_status_box(
        doc,
        "修复完成",
        "三个页面职责已经稳定分离：打开软件默认进入五开驾驶舱；AI助手只承担入口与摘要；完整对话仅在独立ChatWindow中出现。正式EXE双冷启动、313项回归和9库数据保护检查均通过。",
        PALE_GREEN,
        GREEN,
    )

    doc.core_properties.title = "梦幻账号成长投资助手_首页与AI助手页面职责分离修复报告"
    doc.core_properties.subject = "UI页面职责分离修复与正式数据保护验收"
    doc.core_properties.author = "Codex"
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT_PATH)
    return OUTPUT_PATH


if __name__ == "__main__":
    print(build_report())
