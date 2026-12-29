from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from build_ai_home_ui_report import (
    BLUE,
    DARK_BLUE,
    GREEN,
    GREEN_TEXT,
    LIGHT_BLUE,
    MUTED,
    add_heading,
    add_label_paragraph,
    add_page_field,
    set_cell_shading,
    set_table_geometry,
    style_table,
)


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_账号投资面板全部展开UI测试报告_2026-08-10.docx"
TOP_SCREEN = ROOT / ".qa" / "account_panel_all_expanded_1280x900_priority.png"
BOTTOM_SCREEN = ROOT / ".qa" / "account_panel_all_expanded_1280x900_bottom.png"


def add_screenshot(doc: Document, path: Path, caption_text: str, title: str, description: str) -> None:
    if not path.exists():
        return
    picture = doc.add_picture(str(path), width=Inches(6.35))
    picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
    picture._inline.docPr.set("title", title)
    picture._inline.docPr.set("descr", description)
    caption = doc.add_paragraph(caption_text)
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_after = Pt(8)
    for run in caption.runs:
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor.from_string(MUTED)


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

    normal = doc.styles["Normal"]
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
        style = doc.styles[name]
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
    title_run = title.add_run("账号投资面板全部展开UI测试报告")
    title_run.bold = True
    title_run.font.size = Pt(23)
    title_run._element.get_or_add_rPr().get_or_add_rFonts().set(
        qn("w:eastAsia"), "Microsoft YaHei"
    )
    subtitle = doc.add_paragraph("取消折叠卡片，改为单页完整档案与统一滚动体验")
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
            ("验收环境", "Windows测试沙盒，1280×900，六账号模拟档案"),
            ("变更边界", "仅修改UI布局与展示；数据库、数据读取逻辑和AI逻辑保持不变"),
        ),
    ):
        row.cells[0].text, row.cells[1].text = values
        set_cell_shading(row.cells[0], LIGHT_BLUE)
    set_table_geometry(metadata, [1800, 7560])
    style_table(metadata)

    result = doc.add_table(rows=1, cols=1)
    result.style = "Table Grid"
    result.cell(0, 0).text = (
        "结论：账号投资面板已取消全部折叠操作。12个档案模块默认直接显示，"
        "第一屏优先呈现完整度、AI判断、人物核心属性、装备摘要和宝宝摘要；121项回归测试全部通过。"
    )
    set_cell_shading(result.cell(0, 0), GREEN)
    set_table_geometry(result, [9360])
    style_table(result)
    result.cell(0, 0).paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(GREEN_TEXT)
    result.cell(0, 0).paragraphs[0].runs[0].bold = True

    add_heading(doc, "1. 完成的界面调整", 1)
    changes = doc.add_table(rows=1, cols=2)
    changes.style = "Table Grid"
    for cell, value in zip(changes.rows[0].cells, ("调整项", "完成结果")):
        cell.text = value
        set_cell_shading(cell, LIGHT_BLUE)
    for label, detail in (
        ("折叠控件", "移除所有模块的展开/收起按钮；旧内部调用也不能再隐藏模块。"),
        ("完整资料入口", "移除“查看完整资料”按钮，因为账号资料打开后已默认完整显示。"),
        ("模块分区", "基础资料、人物属性、装备、宝宝、宠装、修炼、资源、投资、成长、AI、仓库、导入状态共12区。"),
        ("第一屏顺序", "账号核心卡片、资料完整度、AI当前判断、人物核心属性、当前装备摘要、宝宝摘要优先。"),
        ("六账号入口", "六账号3×2卡片继续保留并下移；顶部账号下拉框和卡片切换均正常。"),
        ("页面滚动", "全页面继续只使用一个Canvas和一个垂直滚动条，任意内容区域滚轮均可滚动。"),
    ):
        cells = changes.add_row().cells
        cells[0].text, cells[1].text = label, detail
    set_table_geometry(changes, [2100, 7260])
    style_table(changes)

    add_heading(doc, "2. 默认展开的12个资料模块", 1)
    modules = doc.add_table(rows=1, cols=3)
    modules.style = "Table Grid"
    for cell, value in zip(modules.rows[0].cells, ("序号", "模块", "默认状态")):
        cell.text = value
        set_cell_shading(cell, LIGHT_BLUE)
    names = (
        "基础资料", "人物属性", "当前装备", "宝宝资料", "宠物装备", "修炼",
        "游戏资源", "投资记录", "成长历史", "AI详细分析", "团队仓库资产", "已导入资料状态",
    )
    for index, name in enumerate(names, start=1):
        cells = modules.add_row().cells
        cells[0].text, cells[1].text, cells[2].text = str(index), name, "直接显示，无需点击"
    set_table_geometry(modules, [900, 3360, 5100])
    style_table(modules)

    add_heading(doc, "3. 第一屏视觉验收", 1)
    doc.add_paragraph(
        "1280×900测试窗口打开后，当前账号身份、最大问题、下一步、五项资料完整度、"
        "AI当前判断以及人物、装备、宝宝三项速览均在第一屏显示。六账号卡片保留在速览区下方。"
    )
    add_screenshot(
        doc,
        TOP_SCREEN,
        "图1  账号投资面板第一屏，核心判断与人物/装备/宝宝速览",
        "账号投资面板第一屏",
        "1280×900测试沙盒界面，显示账号核心卡片、资料完整度、AI判断、人物核心属性、装备摘要和宝宝摘要。",
    )

    add_heading(doc, "4. 长页面与底部模块验收", 1)
    doc.add_paragraph(
        "统一滚动到页面底部后，修炼、游戏资源、投资记录、成长历史、AI详细分析、"
        "团队仓库资产和已导入资料状态均保持展开，无第二个内容滚动条。"
    )
    add_screenshot(
        doc,
        BOTTOM_SCREEN,
        "图2  单一滚动区底部，后续资料模块全部直接显示",
        "账号投资面板底部模块",
        "统一滚动区域底部，显示修炼、资源、投资、成长历史、AI详细分析、团队资产和导入状态。",
    )

    add_heading(doc, "5. 验收结果", 1)
    checks = doc.add_table(rows=1, cols=4)
    checks.style = "Table Grid"
    for cell, value in zip(checks.rows[0].cells, ("编号", "验收项目", "结果", "证据")):
        cell.text = value
        set_cell_shading(cell, LIGHT_BLUE)
    for values in (
        ("1", "所有模块默认显示", "通过", "12个模块body均处于pack与mapped状态"),
        ("2", "无需点击折叠按钮", "通过", "折叠按钮集合为空；旧调用不能隐藏模块"),
        ("3", "六账号切换", "通过", "六张卡片均存在，程序化切换6号后资料刷新正常"),
        ("4", "页面滚动", "通过", "单Canvas滚轮位置由顶部成功向下变化"),
        ("5", "1280×900显示", "通过", "第一屏优先内容完整，长页面底部显示正常"),
        ("6", "AI分析不受影响", "通过", "AI证据校验与全项目回归测试全部通过"),
    ):
        cells = checks.add_row().cells
        for cell, value in zip(cells, values):
            cell.text = value
        set_cell_shading(cells[2], GREEN)
    set_table_geometry(checks, [700, 2450, 950, 5260])
    style_table(checks)

    add_heading(doc, "6. 测试统计与数据安全", 1)
    add_label_paragraph(doc, "专项UI测试", "账号面板全部展开、模块顺序、六账号切换、1280×900和滚轮验证均通过。")
    add_label_paragraph(doc, "全项目回归", "121项测试通过，耗时27.573秒；失败0项、错误0项。")
    add_label_paragraph(doc, "正式数据", "未打开或修改data/production正式数据库；视觉验收仅使用data/test测试沙盒。")
    add_label_paragraph(doc, "测试数据", "测试沙盒新增“UI全展开验收五开”及6个模拟账号，用于可视化核对，不属于真实账号。")

    add_heading(doc, "7. 修改文件", 1)
    files = doc.add_table(rows=1, cols=2)
    files.style = "Table Grid"
    for cell, value in zip(files.rows[0].cells, ("文件", "修改内容")):
        cell.text = value
        set_cell_shading(cell, LIGHT_BLUE)
    for path, purpose in (
        ("src/mh_growth_assistant/app.py", "取消折叠、重排第一屏、增加三项速览显示并保留单页滚动"),
        ("tests/test_ui_layout.py", "更新账号投资面板全部展开与六账号切换专项测试"),
    ):
        cells = files.add_row().cells
        cells[0].text, cells[1].text = path, purpose
    set_table_geometry(files, [3900, 5460])
    style_table(files)

    add_heading(doc, "8. 最终结论", 1)
    paragraph = doc.add_paragraph()
    paragraph.add_run("结果：").bold = True
    paragraph.add_run(
        "用户进入账号页面后，不需要再点击任何展开按钮即可查看完整档案。"
        "页面仍通过清晰模块标题分区，并以唯一滚动区自然浏览全部资料；数据库、数据读取与AI分析逻辑未改变。"
    )

    doc.core_properties.title = "梦幻账号成长投资助手账号投资面板全部展开UI测试报告"
    doc.core_properties.subject = "账号全景档案默认展开与统一滚动验收"
    doc.core_properties.author = "Codex"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
