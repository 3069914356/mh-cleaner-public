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
OUTPUT = ROOT / "reports" / "梦幻账号成长投资助手_攻略理解2.0优化报告.docx"
QA = ROOT / ".qa" / "guide_understanding_v2_20260814"

NAVY = "17365D"
BLUE = "2F75B5"
LIGHT_BLUE = "D9EAF7"
LIGHT_GRAY = "EEF2F5"
GREEN = "1F6D42"
AMBER = "B36B00"
RED = "A61B1B"
WHITE = "FFFFFF"
TEXT = RGBColor(37, 50, 63)


def _shade(cell, color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), color)


def _set_cell_text(cell, text: str, *, bold: bool = False, color: str | None = None) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    run = paragraph.add_run(text)
    run.bold = bold
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(9)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def _add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    run._r.addnext(field)
    paragraph.add_run(" 页")


def _configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.top_margin = Inches(0.62)
    section.bottom_margin = Inches(0.62)
    section.left_margin = Inches(0.68)
    section.right_margin = Inches(0.68)
    section.header_distance = Inches(0.25)
    section.footer_distance = Inches(0.25)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(9.2)
    normal.font.color.rgb = TEXT
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.12

    for name, size, color in (("Title", 24, NAVY), ("Heading 1", 16, NAVY), ("Heading 2", 12, BLUE)):
        style = styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.space_before = Pt(8)
        style.paragraph_format.space_after = Pt(5)

    header = section.header
    table = header.add_table(rows=1, cols=2, width=Inches(7.1))
    table.columns[0].width = Inches(5.6)
    table.columns[1].width = Inches(1.5)
    _set_cell_text(table.cell(0, 0), "PRODUCT ENGINEERING  /  VALIDATION MEMO", bold=True, color=NAVY)
    _set_cell_text(table.cell(0, 1), "2026-08-14", bold=True, color=BLUE)
    table.cell(0, 1).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    footer = section.footer
    _add_page_number(footer.paragraphs[0])


def _kpi_table(doc: Document) -> None:
    table = doc.add_table(rows=2, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    headers = ("原始攻略元数据", "去重后当前攻略", "重分类失败", "完整回归")
    values = ("874条", "830篇", "0篇", "356 / 356")
    for index, text in enumerate(headers):
        _shade(table.cell(0, index), NAVY)
        _set_cell_text(table.cell(0, index), text, bold=True, color=WHITE)
        table.cell(0, index).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for index, text in enumerate(values):
        _shade(table.cell(1, index), LIGHT_BLUE if index != 2 else "DDEFE4")
        _set_cell_text(table.cell(1, index), text, bold=True, color=GREEN if index in {1, 2, 3} else NAVY)
        table.cell(1, index).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER


def _bullet(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph(style="List Bullet")
    paragraph.add_run(text)


def _numbered(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph(style="List Number")
    paragraph.add_run(text)


def _add_type_table(doc: Document) -> None:
    rows = (
        ("战斗攻略", "战斗适配", "等级、修炼、装备、宝宝、五开队伍", "352篇"),
        ("经济攻略", "经济适配", "5号摆摊号、资金、库存、价格样本", "141篇"),
        ("养成攻略", "成长匹配", "当前阶段、装备/宝宝/修炼、可投入资源", "183篇"),
        ("资源管理攻略", "资源适配", "清体、清活、仓库、库存、辅助账号", "54篇"),
        ("资料查询攻略", "资料价值（不打分）", "来源可信度、正文完整性、规则交叉验证", "100篇"),
    )
    table = doc.add_table(rows=1, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    for index, text in enumerate(("攻略类型", "评价模型", "主要依据", "正式分类")):
        _shade(table.cell(0, index), NAVY)
        _set_cell_text(table.cell(0, index), text, bold=True, color=WHITE)
    for row_index, values in enumerate(rows, 1):
        cells = table.add_row().cells
        for column, text in enumerate(values):
            if row_index % 2 == 0:
                _shade(cells[column], LIGHT_GRAY)
            _set_cell_text(cells[column], text, bold=column == 0)


def _add_title_examples(doc: Document) -> None:
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for index, text in enumerate(("数据库原始标题（保留）", "界面显示标题")):
        _shade(table.cell(0, index), NAVY)
        _set_cell_text(table.cell(0, index), text, bold=True, color=WHITE)
    examples = (
        ("000军火攻略大纲", "军火攻略大纲"),
        ("2025-01-007工匠清体流程", "工匠清体流程"),
        ("2025-07-全新天罡星攻略", "全新天罡星攻略"),
        ("015召唤兽成长表", "召唤兽成长表"),
        ("109五开修炼提升路线", "109五开修炼提升路线（109不是序号，不删除）"),
    )
    for row_index, values in enumerate(examples, 1):
        cells = table.add_row().cells
        for column, text in enumerate(values):
            if row_index % 2 == 0:
                _shade(cells[column], LIGHT_GRAY)
            _set_cell_text(cells[column], text)


def _caption(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(text)
    run.italic = True
    run.font.size = Pt(8.5)
    run.font.color.rgb = RGBColor.from_string("5B6570")


def build() -> Path:
    doc = Document()
    _configure_document(doc)

    title = doc.add_paragraph(style="Title")
    title.add_run("梦幻账号成长投资助手\n攻略理解 2.0 优化报告")
    subtitle = doc.add_paragraph()
    subtitle.add_run("正文理解分类 · 分类型账号适配 · 标题净化 · 全域滚轮 · 变更缓存").bold = True
    subtitle.runs[0].font.color.rgb = RGBColor.from_string(BLUE)
    doc.add_paragraph("版本：GUIDE_UNDERSTANDING_V2_20260814_R2  ｜  数据环境：正式数据（仅更新派生攻略理解缓存）")
    _kpi_table(doc)

    doc.add_heading("1. 执行结论", level=1)
    doc.add_paragraph(
        "攻略中心已从“标题关键词目录 + 统一战斗评分”升级为“标题、正文、标签共同理解 + 按攻略性质选择评价模型”。"
        "军火、摆摊、清体、资料表等内容不再被错误套用战斗准备度；资料查询类明确不显示数值适配分。"
    )
    _bullet(doc, "正式库874条原始攻略元数据经内容Hash去重后形成830篇当前攻略；830篇全部生成2.0理解缓存，失败0篇。")
    _bullet(doc, "正式分类结果：战斗352、经济141、养成183、资源管理54、资料查询100。")
    _bullet(doc, "10个真实人工标注样本复核10/10正确；该准确率仅代表验收样本，不宣称全量语义100%无误。")
    _bullet(doc, "完整自动化回归356/356通过；账号事实库、资产ID、快照、投资与价格业务数据未被本功能修改。")

    doc.add_heading("2. 原问题与修复路径", level=1)
    issues = (
        ("分类错误", "旧逻辑只检查标题、旧分类和标签；2.0读取正文并记录命中证据、来源位置与置信度。"),
        ("统一评分", "旧详情页一律按参战账号装备/宝宝/修炼扣分；2.0按五类攻略切换五套评价模型。"),
        ("标题噪声", "数据库继续保存原始标题，同时新增派生display_title，界面只显示清洗后的标题。"),
        ("滚轮失效", "旧列表仅画布响应滚轮；2.0将列表按钮、分类区、空白区、分析区和正文区全部绑定到当前主滚动容器。"),
        ("重复分析", "理解记录绑定content_hash和引擎版本；只重析新增或变化攻略，打开页面不再重复读取830篇正文。"),
    )
    for title_text, body in issues:
        paragraph = doc.add_paragraph()
        paragraph.add_run(f"{title_text}：").bold = True
        paragraph.add_run(body)

    doc.add_page_break()
    doc.add_heading("3. 分类与评分模型", level=1)
    _add_type_table(doc)
    doc.add_paragraph()
    doc.add_paragraph(
        "分类器对标题、正文、标签/旧分类分别计分，正文具有最高累计权重；“军火、转金、清体、成长表、看戏”等明确语义词用于解决“装备”"
        "等通用词造成的冲突。每条缓存同时保留分类分数、命中词、证据来源和置信度，便于后续审计。"
    )
    doc.add_heading("4. 真实案例验收", level=1)
    for text in (
        "《军火攻略大纲》→ 经济攻略 → 经济适配；读取摆摊号、资源和价格样本，不读取战斗力评分。",
        "《工匠清体流程》→ 资源管理攻略 → 资源适配；判断5号辅助/摆摊账号和仓库、体力、活力记录。",
        "《全新天罡星攻略》→ 战斗攻略 → 战斗适配；检查五个参战号的装备、宝宝、修炼与队伍条件。",
        "《召唤兽成长表》→ 资料查询攻略 → 资料价值；不显示“适配XX分”，只提示来源价值与复核要求。",
        "《盘丝洞全方位养成攻略》→ 养成攻略 → 成长匹配；结合当前阶段和可投入游戏币判断。",
    ):
        _numbered(doc, text)

    doc.add_heading("5. 标题清洗", level=1)
    _add_title_examples(doc)

    doc.add_page_break()
    doc.add_heading("6. 攻略目录界面", level=1)
    doc.add_paragraph(
        "目录仅显示display_title与2.0攻略类型；原始标题仍在知识库中用于追溯。分类入口固定为战斗、经济、养成、资源管理、资料查询，"
        "更新按钮只处理变化内容。"
    )
    doc.add_picture(str(QA / "guide_v2_catalog.png"), width=Inches(7.0))
    _caption(doc, "图1  攻略理解2.0目录：日期和序号已清洗，五类攻略一屏可见")

    doc.add_page_break()
    doc.add_heading("7. 分类型AI攻略分析", level=1)
    doc.add_paragraph(
        "详情页标题统一为“AI攻略分析”。经济攻略示例明确显示攻略类型、适用场景、评价模型、当前账号关系、依据、差距和建议，"
        "并说明未使用战斗力评分。"
    )
    doc.add_picture(str(QA / "guide_v2_economy_analysis.png"), width=Inches(7.0))
    _caption(doc, "图2  军火攻略使用经济适配模型，不再使用统一战斗评分")

    doc.add_page_break()
    doc.add_heading("8. 性能、缓存与回归结果", level=1)
    performance = doc.add_table(rows=1, cols=3)
    performance.style = "Table Grid"
    for index, text in enumerate(("验证项", "结果", "说明")):
        _shade(performance.cell(0, index), NAVY)
        _set_cell_text(performance.cell(0, index), text, bold=True, color=WHITE)
    rows = (
        ("首次全量理解", "35.353秒", "830篇正文在后台处理，主界面保持响应"),
        ("无变化二次刷新", "0.162秒", "830/830命中缓存，正文不重复读取"),
        ("真实标注分类", "10/10", "军火、副本/挑战、摆摊/转金、清体、资料表、养成"),
        ("专项自动化", "16/16", "分类、模型、标题、缓存、正文懒加载、滚轮"),
        ("完整回归", "356/356", "全项目功能无回归失败"),
        ("数据库完整性", "9/9 OK", "PRAGMA integrity_check全部正常"),
    )
    for row_index, values in enumerate(rows, 1):
        cells = performance.add_row().cells
        for column, text in enumerate(values):
            if row_index % 2 == 0:
                _shade(cells[column], LIGHT_GRAY)
            _set_cell_text(cells[column], text, bold=column == 1)

    doc.add_heading("9. 正式数据安全", level=1)
    _bullet(doc, "正式写入前已备份实时知识库，备份Hash与源文件一致。")
    _bullet(doc, "唯一主动写入范围：实时知识库中的guide_understandings与guide_knowledge_relations派生记录。")
    _bullet(doc, "攻略2.0代码没有调用账号事实写入接口；验收后资产仍为50个（43个CURRENT_USE、7个REPLACED），未因攻略重分类新增或替换资产。")
    _bullet(doc, "9个正式数据库完整性检查全部为OK。正式冷启动会触发既有同步和SQLite WAL检查点，因此不把容器文件Hash单独当作业务记录不变的证明。")

    doc.add_heading("10. 修改范围", level=1)
    for item in (
        "guide_center.py：正文分类、display_title、五类评价模型、缓存入口。",
        "guide_decision.py：理解引擎版本升级、分类证据持久化、全量/增量刷新。",
        "runtime_database.py：一次读取全部理解元数据，避免逐篇建立数据库连接。",
        "guide_center_ui.py：2.0目录、AI攻略分析、后台刷新与全区域滚轮。",
        "app.py：复用现有攻略决策引擎并接入价格证据。",
        "tests：新增正文分类、分类型评分、标题清洗、缓存和滚轮验证。",
    ):
        _bullet(doc, item)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
