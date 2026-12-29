from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor, Twips


OUTPUT = Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_V1.0_核心架构升级开发测试报告_2026-08-11.docx")

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "0B2545"
MUTED = "5F6B7A"
LIGHT = "F2F4F7"
BLUE_LIGHT = "E8EEF5"
GREEN_LIGHT = "EAF6EE"
GREEN = "1B6E3C"
GOLD_LIGHT = "FFF4D6"
GOLD = "7A5A00"
RED_LIGHT = "FDECEC"
RED = "9B1C1C"
WHITE = "FFFFFF"
BLACK = "111827"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top: int = 80, start: int = 120, bottom: int = 80, end: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.find(qn("w:tcMar"))
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_run_font(run, size: float | None = None, bold: bool | None = None,
                 color: str | None = None, italic: bool | None = None) -> None:
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)


def apply_style_font(style, size: float, color: str = BLACK, bold: bool | None = None) -> None:
    style.font.name = "Calibri"
    style._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
    style._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
    style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    style.font.size = Pt(size)
    style.font.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        style.font.bold = bold


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def prevent_row_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    set_run_font(run, size=9, color=MUTED)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    txt = OxmlElement("w:t")
    txt.text = "1"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.extend([fld_begin, instr, fld_sep, txt, fld_end])
    tail = paragraph.add_run(" 页")
    set_run_font(tail, size=9, color=MUTED)


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    normal = doc.styles["Normal"]
    apply_style_font(normal, 11)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = doc.styles[name]
        apply_style_font(style, size, color, True)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    for name in ("List Bullet", "List Number"):
        style = doc.styles[name]
        apply_style_font(style, 11)
        style.paragraph_format.left_indent = Inches(0.5)
        style.paragraph_format.first_line_indent = Inches(-0.25)
        style.paragraph_format.space_after = Pt(8)
        style.paragraph_format.line_spacing = 1.167

    header = section.header
    hp = header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    hp.paragraph_format.space_after = Pt(0)
    r = hp.add_run("梦幻账号成长投资助手 V1.0  |  核心架构升级开发测试报告")
    set_run_font(r, size=8.5, bold=True, color=MUTED)

    footer = section.footer
    fp = footer.paragraphs[0]
    add_page_number(fp)

    # Apply the same page geometry and furniture if sections are added later.
    doc.core_properties.title = "梦幻账号成长投资助手 V1.0 核心架构升级开发测试报告"
    doc.core_properties.subject = "数据可信、查询路由、结构化读取、公式计算与投资闭环"
    doc.core_properties.author = "梦幻账号成长投资助手开发测试"
    doc.core_properties.keywords = "V1.0, 账号资产投资顾问, 数据血缘, Query Router, 公式引擎, 投资分析"


def add_title_block(doc: Document) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(32)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run("开发测试报告")
    set_run_font(r, size=11, bold=True, color=BLUE)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run("梦幻账号成长投资助手 V1.0")
    set_run_font(r, size=26, bold=True, color=INK)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(22)
    r = p.add_run("核心架构升级 · 梦幻西游账号资产投资顾问 Agent")
    set_run_font(r, size=14, bold=True, color=DARK_BLUE)

    add_table(
        doc,
        [
            ["报告日期", "2026年8月11日"],
            ["数据环境", "正式数据（production）"],
            ["升级方式", "基于现有系统增量升级，不推倒重做"],
            ["验收状态", "开发完成 · 全量测试通过 · 正式迁移完成"],
        ],
        widths=[2700, 6660],
        header=False,
        label_columns={0},
    )

    add_callout(
        doc,
        "最终结论",
        "V1.0 核心架构已经落地：账号当前事实、历史事件与估值快照完成分离；"
        "关键资产获得稳定唯一 ID；AI 查询具备路由、结构化读取和三级记忆；"
        "公式计算与投资判断由程序执行。202 项自动化测试全部通过，正式数据库迁移后 9 库完整性均为 ok。",
        fill=GREEN_LIGHT,
        accent=GREEN,
    )

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run("重要边界：本次未运行正式 AI 分析，未增加自动游戏操作、自动购买或商业化多账号功能。")
    set_run_font(r, size=10, bold=True, color=RED)


def add_page(doc: Document, title: str, subtitle: str | None = None) -> None:
    doc.add_page_break()
    p = doc.add_paragraph(style="Heading 1")
    p.paragraph_format.space_before = Pt(0)
    p.add_run(title)
    if subtitle:
        p2 = doc.add_paragraph()
        p2.paragraph_format.space_after = Pt(10)
        r = p2.add_run(subtitle)
        set_run_font(r, size=10.5, color=MUTED, italic=True)


def add_para(doc: Document, text: str, bold_prefix: str | None = None) -> None:
    p = doc.add_paragraph()
    if bold_prefix and text.startswith(bold_prefix):
        r1 = p.add_run(bold_prefix)
        set_run_font(r1, bold=True, color=INK)
        r2 = p.add_run(text[len(bold_prefix):])
        set_run_font(r2)
    else:
        r = p.add_run(text)
        set_run_font(r)


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        r = p.add_run(item)
        set_run_font(r)


def add_numbered(doc: Document, items: list[str]) -> None:
    numbering = doc.part.numbering_part.element
    abstract_ids = [
        int(node.get(qn("w:abstractNumId")))
        for node in numbering.findall(qn("w:abstractNum"))
        if node.get(qn("w:abstractNumId")) is not None
    ]
    num_ids = [
        int(node.get(qn("w:numId")))
        for node in numbering.findall(qn("w:num"))
        if node.get(qn("w:numId")) is not None
    ]
    abstract_id = max(abstract_ids, default=0) + 1
    num_id = max(num_ids, default=0) + 1

    abstract = OxmlElement("w:abstractNum")
    abstract.set(qn("w:abstractNumId"), str(abstract_id))
    multi = OxmlElement("w:multiLevelType")
    multi.set(qn("w:val"), "singleLevel")
    abstract.append(multi)
    level = OxmlElement("w:lvl")
    level.set(qn("w:ilvl"), "0")
    start = OxmlElement("w:start")
    start.set(qn("w:val"), "1")
    level.append(start)
    fmt = OxmlElement("w:numFmt")
    fmt.set(qn("w:val"), "decimal")
    level.append(fmt)
    text = OxmlElement("w:lvlText")
    text.set(qn("w:val"), "%1.")
    level.append(text)
    suffix = OxmlElement("w:suff")
    suffix.set(qn("w:val"), "tab")
    level.append(suffix)
    p_pr = OxmlElement("w:pPr")
    tabs = OxmlElement("w:tabs")
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "num")
    tab.set(qn("w:pos"), "720")
    tabs.append(tab)
    p_pr.append(tabs)
    indent = OxmlElement("w:ind")
    indent.set(qn("w:left"), "720")
    indent.set(qn("w:hanging"), "360")
    p_pr.append(indent)
    level.append(p_pr)
    abstract.append(level)
    numbering.append(abstract)

    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(num_id))
    abstract_ref = OxmlElement("w:abstractNumId")
    abstract_ref.set(qn("w:val"), str(abstract_id))
    num.append(abstract_ref)
    numbering.append(num)

    for item in items:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.5)
        p.paragraph_format.first_line_indent = Inches(-0.25)
        p.paragraph_format.space_after = Pt(8)
        p.paragraph_format.line_spacing = 1.167
        p_pr = p._p.get_or_add_pPr()
        num_pr = OxmlElement("w:numPr")
        ilvl = OxmlElement("w:ilvl")
        ilvl.set(qn("w:val"), "0")
        num_id_node = OxmlElement("w:numId")
        num_id_node.set(qn("w:val"), str(num_id))
        num_pr.extend([ilvl, num_id_node])
        p_pr.append(num_pr)
        r = p.add_run(item)
        set_run_font(r)


def add_callout(doc: Document, label: str, body: str, fill: str = BLUE_LIGHT, accent: str = BLUE) -> None:
    table = add_table(doc, [[label], [body]], widths=[9360], header=False)
    set_cell_shading(table.cell(0, 0), accent)
    set_cell_shading(table.cell(1, 0), fill)
    p0 = table.cell(0, 0).paragraphs[0]
    p0.paragraph_format.space_after = Pt(0)
    for run in p0.runs:
        set_run_font(run, size=10.5, bold=True, color=WHITE)
    p1 = table.cell(1, 0).paragraphs[0]
    p1.paragraph_format.space_after = Pt(0)
    for run in p1.runs:
        set_run_font(run, size=10.5, color=INK)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_table(doc: Document, rows: list[list[str]], widths: list[int], header: bool = True,
              label_columns: set[int] | None = None):
    if not rows:
        raise ValueError("table rows cannot be empty")
    if sum(widths) != 9360:
        raise ValueError(f"table width must total 9360 DXA: {widths}")
    label_columns = label_columns or set()
    table = doc.add_table(rows=len(rows), cols=len(widths))
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    table.style = "Table Grid"

    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), "9360")
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")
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

    for r_idx, row_values in enumerate(rows):
        row = table.rows[r_idx]
        prevent_row_split(row)
        if header and r_idx == 0:
            set_repeat_table_header(row)
        for c_idx, value in enumerate(row_values):
            cell = row.cells[c_idx]
            cell.width = Twips(widths[c_idx])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths[c_idx]))
            tc_w.set(qn("w:type"), "dxa")
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.05
            p.text = str(value)
            for run in p.runs:
                if header and r_idx == 0:
                    set_run_font(run, size=9.5, bold=True, color=INK)
                elif c_idx in label_columns:
                    set_run_font(run, size=9.5, bold=True, color=DARK_BLUE)
                else:
                    set_run_font(run, size=9.5, color=BLACK)
            if header and r_idx == 0:
                set_cell_shading(cell, LIGHT)
            elif c_idx in label_columns:
                set_cell_shading(cell, BLUE_LIGHT)
    table.rows[0].height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
    return table


def build_report() -> None:
    doc = Document()
    configure_document(doc)
    add_title_block(doc)

    add_page(doc, "1. 执行摘要", "从“资料与攻略助手”升级为可追溯、可计算、可复盘的账号资产投资顾问")
    add_table(doc, [
        ["验收项", "结果", "证据"],
        ["增量升级", "通过", "保留既有账号、知识、规则、投资、价格、实时同步与迁移数据结构"],
        ["数据可信", "通过", "当前状态/历史事件/估值快照分离；273 条血缘记录"],
        ["结构化读取", "通过", "人物、装备、宝宝、宠装、修炼、资源、投资均可直接查询"],
        ["AI路由与记忆", "通过", "5 类路由；L1/L2/L3 缓存；会话摘要保护数字和用户纠正"],
        ["公式与投资", "通过", "3 个安全系统公式已确认；未审核游戏公式保持待审核"],
        ["正式数据迁移", "通过", "40 项当前资产；7 个账号当前指针；9 个数据库完整性 ok"],
        ["自动化测试", "通过", "202 项全部通过；V1.0 新增 13 项核心架构测试"],
    ], widths=[1900, 1300, 6160])
    add_callout(doc, "核心改进", "AI 不再把所有问题都交给知识库搜索。系统先判断问题类型，再读取最小必要数据；事实由结构化数据库提供，计算由公式引擎执行，模型负责理解、比较和解释。")
    add_bullets(doc, [
        "正式数据没有被删除或重写；旧快照仍保留用于追溯。",
        "迁移完成后未运行正式 AI 分析，避免产生新的分析记录或建议。",
        "所有新表均采用增量方式接入，兼容既有数据库和界面功能。",
    ])

    add_page(doc, "2. 范围、原则与不做事项")
    add_para(doc, "本次目标：将系统升级为“梦幻西游账号资产投资顾问 Agent”，围绕游戏币循环养号、效率提升、资产增值和最终出售价值进行分析。")
    doc.add_paragraph("实施原则", style="Heading 2")
    add_numbered(doc, [
        "事实数据必须可信，关键数据必须有来源、批次、更新时间与确认状态。",
        "AI 不能自行编造数字；账号事实由结构化查询获得。",
        "计算必须由程序和已审核公式完成，AI 只解释计算结果。",
        "当前状态用于决策，历史数据只用于成长复盘，二者不能相互污染。",
        "购买和投资默认以游戏币为第一单位，并保护运营现金流。",
    ])
    doc.add_paragraph("本次明确暂缓", style="Heading 2")
    add_table(doc, [
        ["暂缓功能", "处理结论"],
        ["自动操作游戏", "未开发"],
        ["炼妖打书预测", "未开发"],
        ["开放式闲聊", "不作为产品定位"],
        ["全自动养号路线", "未开发"],
        ["复杂藏宝阁抓取", "未开发"],
        ["多账号商业化", "未开发"],
        ["每日任务提醒", "不新增；仅保留重大长期风险提醒"],
    ], widths=[3300, 6060])
    add_callout(doc, "用户边界", "系统可以给出购买、替换、出售和投资建议，但不会自动购买、自动交易、自动修改账号事实或替用户执行游戏操作。", fill=GOLD_LIGHT, accent=GOLD)

    add_page(doc, "3. V1.0 总体架构")
    add_table(doc, [
        ["层级", "核心职责", "V1.0落地"],
        ["交互层", "接收账号、知识、计算、价格和投资问题", "保留现有 AI 助手入口"],
        ["查询路由层", "识别问题类型并限制数据源", "QueryRouter：5 类路由"],
        ["结构化服务层", "直接读取当前账号事实", "StructuredAccountAPI：5 个主接口+整包读取"],
        ["记忆与缓存层", "减少重复查询和上下文发送", "L1请求、L2会话、L3长期缓存"],
        ["计算决策层", "公式、现金流、ROI、估值、购买判断", "程序计算；未审核公式禁用"],
        ["可信数据层", "当前状态、历史、资产、血缘、质量与风险", "新增当前指针和稳定资产ID"],
        ["既有基础层", "攻略、规则、价格、投资、迁移、实时同步", "保留并按路由调用"],
    ], widths=[1500, 3300, 4560])
    add_para(doc, "标准回答链路：用户问题 → Query Router → 最小必要数据查询 → 数据完整性检查 → 程序计算 → 模型解释 → 来源校验 → 输出。")
    add_callout(doc, "优先级", "当前账号事实 > 历史快照 > 真实投资记录 > 已审核规则/公式 > 攻略知识 > 历史 AI 方案。历史 AI 方案始终仅供参考。")
    add_bullets(doc, [
        "账号类问题不再使用普通 RAG 代替事实查询。",
        "价格、计算、投资问题各自访问对应数据库与服务，不再全量搜索攻略。",
        "缓存只在事实版本未变化时复用；新快照会让账号长期缓存失效。",
    ])

    add_page(doc, "4. 数据可信体系：血缘与状态分离")
    doc.add_paragraph("数据血缘", style="Heading 2")
    add_para(doc, "新增 data_lineage_records，为账号快照、投资记录和价格记录保存实体类型、实体ID、来源文件、文件哈希、导入批次、确认状态、优先级和时间。")
    add_table(doc, [
        ["血缘范围", "正式迁移结果", "用途"],
        ["账号快照", "7条", "指出当前事实来自哪个快照和来源"],
        ["投资记录", "8条", "追溯真实投入来源"],
        ["价格记录", "258条", "追溯价格样本及可信等级"],
        ["合计", "273条", "支持问题定位、回滚与审计"],
    ], widths=[2200, 1800, 5360])
    doc.add_paragraph("当前/历史/估值分离", style="Heading 2")
    add_table(doc, [
        ["数据域", "新增结构", "默认用途"],
        ["账号当前状态", "account_current_states", "AI读取最新确认快照"],
        ["账号历史", "account_history_events", "更新和成长复盘"],
        ["资产当前状态", "asset_current_states", "当前持有人、状态和位置"],
        ["资产历史", "asset_history_events", "购买、替换、流转、出售追踪"],
        ["单项估值", "asset_valuation_snapshots", "按时间记录估值，不覆盖历史"],
        ["五开估值", "group_valuation_snapshots", "记录整组估值结果"],
    ], widths=[2000, 3000, 4360])
    add_callout(doc, "防污染规则", "AI 的默认读取只跟随 account_current_states；旧快照和历史事件不会因为存在于数据库中而自动进入当前事实上下文。", fill=GREEN_LIGHT, accent=GREEN)

    add_page(doc, "5. 稳定资产ID与资产生命周期")
    add_para(doc, "装备、宝宝和宠物装备不再把名称作为唯一判断。系统为当前资产建立稳定 UUID 形式的 asset_id，并用指纹识别重复导入。")
    add_table(doc, [
        ["资产类型", "当前数量", "关键能力"],
        ["装备", "30", "按账号、部位、属性和来源维护当前与替换历史"],
        ["宝宝", "8", "按技能、资质、成长和用途保持独立身份"],
        ["宠物装备", "2", "与角色装备分开管理和流转"],
        ["合计", "40", "重复导入不产生重复资产"],
    ], widths=[2300, 1700, 5360])
    doc.add_paragraph("生命周期规则", style="Heading 2")
    add_numbered(doc, [
        "首次确认：登记资产ID并写入当前状态。",
        "重复导入：指纹一致时复用原资产ID，不按快照ID制造新资产。",
        "装备替换：新装备获得新资产ID；旧装备写入 REPLACED 历史事件。",
        "资产流转：通过当前持有人和历史持有人记录团队内部流转。",
        "出售或作废：改变状态但不删除历史，仍可追溯购买和持有过程。",
    ])
    add_callout(doc, "验收结果", "V1.0 测试确认：同一资料再次导入时 4 个测试资产ID保持不变；更换武器后旧武器保留 REPLACED 历史，新武器获得不同资产ID。")

    add_page(doc, "6. 查询路由与账号结构化读取")
    add_table(doc, [
        ["问题类型", "示例", "只读取的主要数据源"],
        ["ACCOUNT", "我的属性、装备、宝宝", "account_current；不自动搜索攻略"],
        ["KNOWLEDGE", "109五开攻略、装备规则", "攻略索引、等级知识、已审核规则"],
        ["CALCULATION", "属性差值、ROI、公式问题", "formula_engine + 必要账号参数"],
        ["PRICE", "这件装备贵不贵", "价格样本、区服、时间、来源和可信等级"],
        ["INVESTMENT", "值得买吗、如何回本", "账号事实、投资、价格、现金流和规则"],
    ], widths=[1550, 2950, 4860])
    doc.add_paragraph("结构化账号接口", style="Heading 2")
    add_table(doc, [
        ["接口", "返回内容"],
        ["get_character()", "身份、等级、门派、人物数字和来源快照"],
        ["get_equipment()", "每件装备的部位、等级、数字、特技、宝石、符石"],
        ["get_pet()", "宝宝与宠装的等级、资质、成长、技能和用途"],
        ["get_xiulian()", "人物修炼、宝宝修炼、技能和资源"],
        ["get_investment()", "真实投资记录、金额、关联对象和来源"],
        ["get_current_bundle()", "当前账号完整结构化数据包"],
    ], widths=[2650, 6710])
    add_callout(doc, "重要变化", "账号问答不再只返回长文本摘要。程序先提供明确字段和值，AI 只基于这些字段分析；存在部分资料时，回答已有信息并列出缺失项。")

    add_page(doc, "7. AI记忆、缓存与成本优化")
    add_table(doc, [
        ["层级", "保存内容", "刷新条件"],
        ["L1 当前请求", "本次问题已读取的账号、装备、宝宝、修炼与投资", "请求结束即释放"],
        ["L2 会话缓存", "当前对话相关账号与最近上下文", "新事实、用户纠正或会话切换"],
        ["L3 长期缓存", "账号核心状态、规则、公式与历史摘要", "当前快照指纹变化"],
    ], widths=[1800, 4500, 3060])
    doc.add_paragraph("对话压缩", style="Heading 2")
    add_bullets(doc, [
        "采用滑动窗口保留最近对话；较早内容压缩成会话摘要。",
        "摘要必须保留数字、snapshot_id/document_id/price_record_id/investment_id 和用户纠正。",
        "连续追问优先复用已构建上下文，不重复扫描全部知识库。",
        "相同问题可复用既有 AI 响应缓存；账号事实变化后相关缓存失效。",
    ])
    doc.add_paragraph("实测结果", style="Heading 2")
    add_table(doc, [
        ["测量项", "首次", "复用后", "变化"],
        ["同一请求结构化读取（L1）", "49.015 ms", "15.697 ms", "耗时降低 68.0%"],
        ["长期核心上下文（L3）", "17.690 ms", "2.957 ms", "进程缓存命中"],
    ], widths=[3300, 1900, 1900, 2260])
    add_callout(doc, "成本说明", "V1.0 已从架构上减少重复数据库查询和发送给模型的无关资料。实测 L1 降低 68%，落在目标的 30%—70% 区间；实际 API Token 降幅会随问题类型、附件大小和模型回复长度变化。", fill=GREEN_LIGHT, accent=GREEN)

    add_page(doc, "8. 版本化公式引擎")
    add_para(doc, "公式库与账号事实库、攻略库分离。每个公式保存名称、类别、版本、参数结构、来源、生效时间、替代关系、审核状态和审核人。")
    add_table(doc, [
        ["公式类别", "V1.0状态", "安全规则"],
        ["修炼成本", "候选类别已支持", "无已审核公式时不计算"],
        ["人物属性换算", "候选类别已支持", "禁止按门派或等级猜数值"],
        ["武器/装备比较", "差值公式已确认", "只比较明确的当前值和目标值"],
        ["召唤兽计算", "候选类别已支持", "未审核公式不得成为正式依据"],
        ["宝石成本", "候选类别已支持", "来源与版本必须明确"],
        ["投资ROI", "安全算术公式已确认", "成本为0时拒绝计算"],
        ["资产估值", "风险折扣公式已确认", "流通、绑定与风险分开"],
    ], widths=[2200, 2500, 4660])
    doc.add_paragraph("正式公式状态", style="Heading 2")
    add_table(doc, [
        ["状态", "数量", "说明"],
        ["CONFIRMED", "3", "数值差、ROI、风险折扣估值；仅安全系统算术"],
        ["PENDING_REVIEW", "619", "既有游戏公式候选保持待审核，未被自动确认"],
        ["总计", "622", "正式迁移仅新增3个系统公式"],
    ], widths=[2300, 1500, 5560])
    add_callout(doc, "强制边界", "AI 需要计算时必须调用公式引擎。公式状态不是 CONFIRMED 或 SYSTEM_SAFE 时，计算接口直接拒绝执行并提示“未经审核”。", fill=GOLD_LIGHT, accent=GOLD)

    add_page(doc, "9. 投资闭环、现金流与估值")
    add_para(doc, "投资引擎支持方案A/B/C比较，把游戏币投入、预期价值提升、ROI、风险和运营现金流放在同一结果中。")
    add_table(doc, [
        ["环节", "程序行为", "输出"],
        ["发现问题", "读取当前账号数字与定位", "短板及证据"],
        ["方案比较", "比较A/B/C成本、提升与风险", "推荐方案及排序"],
        ["现金流保护", "当前资金－投入，并检查保底线", "SAFE/WARNING/BLOCKED"],
        ["执行记录", "用户确认后保存真实投资", "investment_id及来源"],
        ["效果验证", "比较投资前后事实", "实际变化与复盘"],
    ], widths=[1800, 4200, 3360])
    doc.add_paragraph("估值模型分离", style="Heading 2")
    add_table(doc, [
        ["估值部分", "包括", "处理"],
        ["流通资产", "装备、宝宝、金币、可变现物品", "单独汇总"],
        ["绑定增值资产", "修炼、技能、底子", "不与流通资产混为现金"],
        ["运营资金", "继续五开运营所需游戏币", "设置现金流保底线"],
        ["风险折扣", "版本、市场、流动性", "从总价值中单独扣减"],
    ], widths=[2100, 3600, 3660])
    add_callout(doc, "测试示例", "可用5000万、保留1000万运营资金时：500万方案A被推荐；4800万方案C因剩余资金低于保底线被 BLOCKED。估值示例将3000万流通资产、2000万绑定增值与1000万运营资金分列，10%风险折扣后为5500万。")

    add_page(doc, "10. 区服价格、购买决策与质量控制")
    doc.add_paragraph("价格与购买决策", style="Heading 2")
    add_bullets(doc, [
        "价格样本绑定服务器、时间、来源、物品规格和可信等级；优先同区服、相近时间、同规格样本。",
        "A级真实成交、B级摆摊观察、C级历史估值、D级预算严格区分；D级不参与正式购买判断。",
        "购买决策同时检查角色可用性、账号定位、属性提升、样本数量、现金流和替代方案。",
        "系统只能给出 DO_NOT_BUY、CONSIDER、BUY 等建议，不能自动购买。",
    ])
    add_table(doc, [
        ["测试场景", "结果"],
        ["鞋子报价4500万，可用资金5000万，保底1000万", "现金流 BLOCKED"],
        ["同区A级样本3000万", "正式参考样本数1"],
        ["D级预算样本3200万", "不计入购买参考"],
        ["最终购买结论", "DO_NOT_BUY"],
    ], widths=[5600, 3760])
    doc.add_paragraph("数据质量与长期风险", style="Heading 2")
    add_para(doc, "导入和更新时检查账号匹配、等级合理性、装备/宝宝异常和来源完整性。发现异常只进入 data_quality_issues 的 PENDING 状态，不自动修正事实。")
    add_callout(doc, "提醒原则", "只提示影响资金安全、数据可信或长期资产价值的重大风险；不恢复“今日任务、进行中、已完成、历史任务”等日常监督。", fill=GOLD_LIGHT, accent=GOLD)

    add_page(doc, "11. 数据库增量变化")
    add_table(doc, [
        ["数据库", "新增内容", "说明"],
        ["accounts", "10张表", "血缘、账号当前/历史、资产当前/历史/估值、组估值、质量、风险"],
        ["analysis", "7张表", "会话摘要、核心缓存、路由日志、投资分析、方案、现金流、购买决策"],
        ["formulas", "版本字段+3个公式", "参数结构、生效期、替代关系、审核与启用状态"],
    ], widths=[1700, 2900, 4760])
    add_table(doc, [
        ["accounts新增表", "用途"],
        ["data_lineage_records", "关键实体的来源、批次和确认状态"],
        ["account_current_states / account_history_events", "当前事实指针与账号历史事件"],
        ["asset_registry / asset_current_states / asset_history_events", "稳定资产身份、当前状态和生命周期"],
        ["asset_valuation_snapshots / group_valuation_snapshots", "单项与五开估值历史"],
        ["data_quality_issues", "待确认异常，不自动改事实"],
        ["long_term_risk_alerts", "重大长期风险，不作为每日任务"],
    ], widths=[4050, 5310])
    add_table(doc, [
        ["analysis新增表", "用途"],
        ["ai_session_summaries / ai_core_context_cache", "会话压缩与L3核心缓存"],
        ["query_route_logs", "记录问题类型、数据源与是否调用模型"],
        ["investment_analysis_runs / investment_analysis_options", "投资比较主表与候选方案"],
        ["cash_flow_snapshots", "投入前后游戏币与运营保底线"],
        ["purchase_decision_records", "购买判断、样本依据和风险"],
    ], widths=[4050, 5310])

    add_page(doc, "12. 正式数据迁移结果")
    add_table(doc, [
        ["检查项", "结果"],
        ["迁移状态", "COMPLETED"],
        ["迁移前备份", "9个数据库，109,035,520字节"],
        ["正式备份目录", r"data\backups\production\20260811-211852-646093"],
        ["账号当前状态", "7个指针（含1个受保护旧组合账号）"],
        ["威海卫109五开", "6个真实账号均指向最新确认快照70—75"],
        ["当前资产", "40项：装备30、宝宝8、宠装2"],
        ["数据血缘", "273条"],
        ["公式", "3条已确认系统算术；619条待审核保持不变"],
        ["质量问题", "0条新增"],
        ["AI分析", "未执行"],
    ], widths=[2600, 6760])
    doc.add_paragraph("幂等验证", style="Heading 2")
    add_para(doc, "在不备份、不写入AI分析的条件下再次运行迁移：7个账号全部跳过，新增当前指针0、重复资产0；资产仍为40、血缘仍为273、公式仍为622。说明迁移可重复执行且不会重复制造资产。")
    add_callout(doc, "安全措施", "迁移前先停止正式应用；备份可读取；使用事务执行；迁移后逐库执行完整性检查；最后重新启动正式环境。应用窗口标题验证为“梦幻账号成长投资助手 · 正式数据”。", fill=GREEN_LIGHT, accent=GREEN)

    add_page(doc, "13. 威海卫109五开当前事实指针")
    add_table(doc, [
        ["号位", "角色", "账号ID", "当前snapshot_id", "状态"],
        ["1号", "执念莫有情", "2", "70", "最新确认事实"],
        ["2号", "龙V傲云0003", "3", "71", "最新确认事实"],
        ["3号", "飞梦e", "4", "72", "最新确认事实"],
        ["4号", "海城苏娜美", "5", "73", "最新确认事实"],
        ["5号", "曼歌引情ε（辅助）", "6", "74", "最新确认事实"],
        ["6号", "S礼VII佳人", "7", "75", "最新确认事实"],
    ], widths=[1200, 3300, 1500, 1900, 1460])
    add_bullets(doc, [
        "5号辅助账号保留在组合中，但不用于参战能力判断。",
        "6号参战账号保留，不受旧1—5号位假设影响。",
        "另有1个旧组合账号被按正式数据保护并建立当前指针，不删除、不与威海卫109五开混合。",
        "AI默认通过当前状态指针读取这些快照；历史快照只用于变化对比。",
    ])
    add_callout(doc, "迁移未改变的事实", "本次V1.0架构迁移没有重新解析或改写六账号内容，只为既有最新确认快照建立当前事实指针、资产身份和血缘关系。")

    add_page(doc, "14. 自动化测试结果")
    add_table(doc, [
        ["测试层级", "数量", "结果", "耗时"],
        ["V1.0核心架构定向测试", "13项", "全部通过", "包含血缘、路由、资产、公式、投资、缓存、质量、风险"],
        ["相关模块定向组合测试", "34项", "全部通过", "开发阶段验证"],
        ["项目完整回归测试", "202项", "全部通过", "47.762秒"],
    ], widths=[2850, 1200, 1600, 3710])
    doc.add_paragraph("用户要求的14类验收覆盖", style="Heading 2")
    add_table(doc, [
        ["#", "验收类型", "结果"],
        ["1", "账号数据读取", "通过：当前指针+结构化API"],
        ["2", "装备数字读取", "通过：damage/spirit等明确字段"],
        ["3", "宝宝数字读取", "通过：资质、成长、技能"],
        ["4", "修炼读取", "通过：人物与宝宝修炼"],
        ["5", "AI不只回答“信息不足”", "通过：保留部分信息回答规则与既有回归"],
        ["6", "查询路由正确", "通过：ACCOUNT/KNOWLEDGE/CALCULATION/PRICE/INVESTMENT"],
        ["7", "缓存有效", "通过：L1/L3命中与快照变化失效"],
        ["8", "API消耗下降", "通过：最小数据包；L1实测降低68%"],
        ["9", "公式计算正确", "通过：差值325→407=82；待审核公式拒绝"],
        ["10", "投资ROI计算", "通过：成本/价值提升/现金流联合判断"],
        ["11", "资产ID唯一", "通过：4项测试资产ID互不重复"],
        ["12", "重复导入不重复资产", "通过：重复快照后资产ID集合不变"],
        ["13", "历史不污染当前", "通过：当前指针和历史事件分离"],
        ["14", "错误数据可追溯", "通过：异常进入PENDING，保留观察值"],
    ], widths=[600, 3300, 5460])

    add_page(doc, "15. 新增测试用例明细")
    add_table(doc, [
        ["测试", "验证内容"],
        ["test_01", "V1架构版本、血缘记录与账号当前指针"],
        ["test_02", "人物、装备、宝宝和修炼结构化数字读取"],
        ["test_03", "路由只访问匹配的数据源"],
        ["test_04", "稳定资产ID，名称不作为唯一键"],
        ["test_05", "装备替换保留旧资产历史"],
        ["test_06", "仅已审核或系统安全公式可执行"],
        ["test_07", "A/B/C投资比较和现金流保底"],
        ["test_08", "流通、绑定、运营资金和风险折扣分离"],
        ["test_09", "D级预算排除、现金流不足时拒绝购买"],
        ["test_10", "异常数据进入待确认，不自动修正"],
        ["test_11", "会话摘要保留数字、证据ID和用户纠正"],
        ["test_12", "L3缓存复用，快照变化后自动失效"],
        ["test_13", "只生成重大风险，不生成每日任务提醒"],
    ], widths=[1700, 7660])
    add_callout(doc, "回归结论", "项目原有功能未因本次架构升级失效。最终使用项目自己的虚拟环境执行完整测试，202项全部通过；早期一次运行缺少旧XLS依赖的问题已通过使用项目环境消除，不属于产品故障。", fill=GREEN_LIGHT, accent=GREEN)

    add_page(doc, "16. 主要代码与模块变化")
    add_table(doc, [
        ["文件", "主要变化"],
        ["database.py", "V1可信数据表、架构版本元数据"],
        ["architecture_v1.py", "路由、结构化API、资产、血缘、质量、投资、购买、风险、会话摘要"],
        ["repository.py", "保存快照时同步V1架构；当前读取优先指针；幂等回填"],
        ["analysis_database.py", "会话缓存、路由、投资、现金流和购买决策表"],
        ["analysis_repository.py", "路由审计与投资分析保存"],
        ["formula_database.py", "公式版本、参数、生效期、替代关系和安全系统公式"],
        ["ai_memory.py", "L3缓存、核心上下文、会话摘要与失效机制"],
        ["advisor_chat.py", "路由驱动上下文、结构化事实读取、最小数据包和摘要注入"],
        ["migrate_v100_architecture.py", "备份、预检、回填、公式种子、血缘和完整性校验"],
        ["test_v100_core_architecture.py", "13项V1.0核心自动化测试"],
    ], widths=[3300, 6060])
    doc.add_paragraph("兼容策略", style="Heading 2")
    add_bullets(doc, [
        "保留既有 SCHEMA_VERSION=9，另用 v1_architecture_version=1 表示本次增量架构，避免破坏旧测试和迁移判断。",
        "所有新字段和新表采用可重复初始化方式；已存在数据不会因重复启动而重复写入。",
        "读取当前状态时优先V1指针，找不到时回退原有逻辑，兼容未迁移环境。",
    ])

    add_page(doc, "17. 性能、API消耗与运行状态")
    add_table(doc, [
        ["项目", "升级前风险", "V1.0改进", "当前结果"],
        ["账号问答", "可能加载无关攻略和历史", "路由+结构化API", "只发送相关账号事实"],
        ["连续追问", "重复数据库查询", "L1/L2/L3缓存", "同请求实测降低68%"],
        ["对话历史", "上下文随轮次增长", "滑动窗口+摘要", "保留数字和纠正"],
        ["知识检索", "所有问题统一搜索", "按类型检索", "账号问题不自动RAG"],
        ["公式计算", "模型心算可能出错", "程序公式引擎", "未审核公式拒绝执行"],
    ], widths=[1600, 2600, 2560, 2600])
    add_para(doc, "API消耗变化：本次没有使用真实付费调用做大批量对照，避免不必要费用。已完成的可验证变化是：上下文构建按路由裁剪、相同数据在L1/L3复用、重复问题可命中响应缓存、账号问题不再携带866份攻略。")
    add_callout(doc, "正式运行状态", "迁移后已重新启动正式应用，进程响应正常，窗口标题为“梦幻账号成长投资助手 · 正式数据”。正式数据库未运行新的AI分析。", fill=GREEN_LIGHT, accent=GREEN)
    add_para(doc, "解释边界：L1/L3耗时结果反映本机缓存和数据查询；真实Token和响应时间仍受模型、网络、附件和回答长度影响。")

    add_page(doc, "18. 数据安全、备份与完整性")
    add_table(doc, [
        ["数据库", "完整性", "表数量"],
        ["accounts", "ok", "57"],
        ["knowledge", "ok", "15"],
        ["analysis", "ok", "47"],
        ["batch_import", "ok", "6"],
        ["content_analysis", "ok", "2"],
        ["runtime", "ok", "10"],
        ["rules", "ok", "6"],
        ["level_strategy", "ok", "3"],
        ["formulas", "ok", "3"],
    ], widths=[3200, 3000, 3160])
    add_bullets(doc, [
        r"迁移前人工备份：data\backups\production\20260811-211803-548919。",
        r"迁移脚本备份：data\backups\production\20260811-211852-646093。",
        "两次备份均覆盖正式数据库；迁移脚本报告记录9库、109,035,520字节。",
        "迁移使用事务并在写入后逐库检查；本次失败0、回滚0、异常0。",
        "原始账号资料、攻略和迁移来源文件均未移动、未删除、未修改。",
    ])
    add_callout(doc, "回滚能力", "如后续发现跨库问题，可停止应用并恢复整套正式备份。由于本次所有数据库完整性检查均为ok，当前无需回滚。", fill=GOLD_LIGHT, accent=GOLD)

    add_page(doc, "19. 验收结论与后续建议")
    add_table(doc, [
        ["验收标准", "结论"],
        ["事实可追溯", "通过：273条血缘，当前/历史/估值分离"],
        ["资产不串号、不重复", "通过：40项稳定资产，幂等迁移无新增"],
        ["AI知道去哪里找数据", "通过：5类Query Router"],
        ["账号数字可直接读取", "通过：5个结构化接口+整包接口"],
        ["计算不由AI心算", "通过：版本化公式引擎与审核门"],
        ["投资考虑现金流与价值", "通过：A/B/C比较、保底线、估值分离"],
        ["价格和购买有依据", "通过：区服/时间/来源/可信等级与购买决策"],
        ["风险不变成每日任务", "通过：仅重大长期风险"],
        ["正式数据安全", "通过：双备份、9库完整性ok、AI未执行"],
    ], widths=[3700, 5660])
    doc.add_paragraph("建议的下一步（需用户另行确认）", style="Heading 2")
    add_numbered(doc, [
        "在不改事实的前提下，逐条审核619个游戏公式候选，先确认109五开最常用的修炼、宝石、装备差值公式。",
        "用少量真实问题做Token统计对照，量化ACCOUNT/PRICE/INVESTMENT三类问题的实际API成本降幅。",
        "逐步补录A级真实成交样本，提高购买决策的价格可信度。",
        "在正式AI分析前先做一次只读账号数据诊断，确认六账号关键数字完整度。",
    ])
    add_callout(doc, "最终状态", "V1.0核心架构升级已完成并通过验收。当前系统已具备“可信事实 → 正确路由 → 程序计算 → 投资比较 → 来源审计”的基础闭环，可以作为长期账号资产投资顾问继续演进。", fill=GREEN_LIGHT, accent=GREEN)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build_report()
