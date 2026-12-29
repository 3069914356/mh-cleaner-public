from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_V0.8.2_AI对话核心交互开发测试报告_20260810.docx"

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "20262E"
MUTED = "5B6570"
LIGHT_GRAY = "F2F4F7"
LIGHT_BLUE = "EAF2F8"
GREEN = "1F6D42"
GOLD = "9A6700"
RED = "9B1C1C"
DXA_WIDTH = 9360


def set_run_font(run, *, size=11, color=INK, bold=False, italic=False):
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:ascii"), "Calibri")
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:hAnsi"), "Calibri")
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    run.bold = bold
    run.italic = italic


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, bottom=80, start=120, end=120):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for side, value in (("top", top), ("bottom", bottom), ("start", start), ("end", end)):
        node = tc_mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths):
    assert sum(widths) == DXA_WIDTH
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(DXA_WIDTH))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")

    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            cell.width = Inches(widths[index] / 1440)
            tc_w = cell._tc.get_or_add_tcPr().find(qn("w:tcW"))
            tc_w.set(qn("w:w"), str(widths[index]))
            tc_w.set(qn("w:type"), "dxa")
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            set_cell_margins(cell)


def set_repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def add_table(doc, headers, rows, widths):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for index, value in enumerate(headers):
        cell = table.rows[0].cells[index]
        cell.text = ""
        set_cell_shading(cell, LIGHT_GRAY)
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        set_run_font(p.add_run(value), size=9.5, color=DARK_BLUE, bold=True)
    set_repeat_header(table.rows[0])
    for row_values in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row_values):
            p = cells[index].paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.08
            set_run_font(p.add_run(str(value)), size=9.25, color=INK)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    p.add_run(text)
    return p


def add_body(doc, text, *, bold_label=None):
    p = doc.add_paragraph()
    if bold_label and text.startswith(bold_label):
        set_run_font(p.add_run(bold_label), bold=True)
        set_run_font(p.add_run(text[len(bold_label):]))
    else:
        set_run_font(p.add_run(text))
    return p


def add_status_paragraph(doc, label, text, color):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.16)
    p.paragraph_format.keep_together = True
    set_run_font(p.add_run(f"{label}："), color=color, bold=True)
    set_run_font(p.add_run(text))
    return p


def add_callout(doc, title, text, fill=LIGHT_BLUE):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.16)
    p.paragraph_format.right_indent = Inches(0.16)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(10)
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    p_pr.append(shd)
    set_run_font(p.add_run(f"{title}\n"), size=11, color=DARK_BLUE, bold=True)
    set_run_font(p.add_run(text), size=10.5, color=INK)


def add_numbering_definition(doc):
    numbering = doc.part.numbering_part.element
    abstract_id = 700
    num_id = 700
    abstract = OxmlElement("w:abstractNum")
    abstract.set(qn("w:abstractNumId"), str(abstract_id))
    multi = OxmlElement("w:multiLevelType")
    multi.set(qn("w:val"), "singleLevel")
    abstract.append(multi)
    lvl = OxmlElement("w:lvl")
    lvl.set(qn("w:ilvl"), "0")
    start = OxmlElement("w:start")
    start.set(qn("w:val"), "1")
    lvl.append(start)
    num_fmt = OxmlElement("w:numFmt")
    num_fmt.set(qn("w:val"), "decimal")
    lvl.append(num_fmt)
    lvl_text = OxmlElement("w:lvlText")
    lvl_text.set(qn("w:val"), "%1.")
    lvl.append(lvl_text)
    p_pr = OxmlElement("w:pPr")
    tabs = OxmlElement("w:tabs")
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "num")
    tab.set(qn("w:pos"), "720")
    tabs.append(tab)
    p_pr.append(tabs)
    ind = OxmlElement("w:ind")
    ind.set(qn("w:left"), "720")
    ind.set(qn("w:hanging"), "360")
    p_pr.append(ind)
    spacing = OxmlElement("w:spacing")
    spacing.set(qn("w:after"), "160")
    spacing.set(qn("w:line"), "280")
    spacing.set(qn("w:lineRule"), "auto")
    p_pr.append(spacing)
    lvl.append(p_pr)
    abstract.append(lvl)
    numbering.append(abstract)
    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(num_id))
    abstract_num_id = OxmlElement("w:abstractNumId")
    abstract_num_id.set(qn("w:val"), str(abstract_id))
    num.append(abstract_num_id)
    numbering.append(num)
    return num_id


def add_numbered_step(doc, num_id, title, text):
    p = doc.add_paragraph()
    num_pr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    num = OxmlElement("w:numId")
    num.set(qn("w:val"), str(num_id))
    num_pr.append(ilvl)
    num_pr.append(num)
    p._p.get_or_add_pPr().append(num_pr)
    set_run_font(p.add_run(f"{title}："), bold=True, color=DARK_BLUE)
    set_run_font(p.add_run(text))


def add_page_number(paragraph):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instr, separate, end))
    set_run_font(run, size=9, color=MUTED)


def build():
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
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)

    doc.settings.odd_and_even_pages_header_footer = True
    for footer_part in (section.footer, section.even_page_footer):
        footer = footer_part.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        set_run_font(footer.add_run("V0.8.2  ·  "), size=9, color=MUTED)
        add_page_number(footer)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(12)
    title.paragraph_format.space_after = Pt(4)
    set_run_font(title.add_run("AI对话核心交互开发测试报告"), size=23, color=INK, bold=True)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(16)
    set_run_font(
        subtitle.add_run("梦幻账号成长投资助手 V0.8.2 · 证据驱动对话与五开养成任务"),
        size=13,
        color=MUTED,
    )

    add_table(
        doc,
        ("项目", "内容"),
        (
            ("报告日期", "2026年8月10日"),
            ("测试环境", "Windows本地 · 正式数据环境（只读验证）"),
            ("项目目录", r"E:\开发者\梦幻西游\梦幻西游资料清洗器"),
            ("验收范围", "AI对话入口、真实性规则、五开任务、辅助号隔离、界面与全量回归"),
        ),
        (1800, 7560),
    )

    add_callout(
        doc,
        "验收结论：通过",
        "AI助手现已成为默认首页和主要交互入口。系统能先读取本地证据再回答；资料不足、价格样本不足或引用不合格时会拒绝形成正式结论。全项目113项自动化测试全部通过，真实窗口启动检查通过。",
    )

    add_heading(doc, "1. 本次完成内容")
    add_status_paragraph(doc, "入口调整", "取消独立首页入口，保留AI助手、账号、市场、资料、设置五个一级入口；软件启动后直接进入AI助手。", GREEN)
    add_status_paragraph(doc, "顾问定位", "系统身份固定为“梦幻账号成长投资顾问”，主要处理账号、装备、宝宝、价格、培养和任务问题。", GREEN)
    add_status_paragraph(doc, "知识读取", "对话上下文整合当前账号快照、攻略知识库、个人资料、投资记录、历史分析及用户价格样本。", GREEN)
    add_status_paragraph(doc, "真实性校验", "回答必须包含结论、依据、分析、风险、建议；账号判断必须引用快照，价格判断必须引用相似价格样本。", GREEN)
    add_status_paragraph(doc, "辅助号隔离", "5号摆摊辅助号只允许仓库、摆摊、历史价格和物品变现分析，不进入装备、宝宝、修炼和战斗任务。", GREEN)
    add_status_paragraph(doc, "今日养成任务", "首页最多显示5项，按红色影响效率、黄色建议优化、绿色暂不处理排序，并保留“查看依据”入口。", GREEN)

    add_heading(doc, "2. AI回答工作流")
    num_id = add_numbering_definition(doc)
    add_numbered_step(doc, num_id, "识别问题", "判断为账号、装备、宝宝、价格、培养或任务问题。")
    add_numbered_step(doc, num_id, "读取事实", "读取当前五开与最新确认快照；辅助号只读取允许范围内的资源信息。")
    add_numbered_step(doc, num_id, "检索资料", "同时检索攻略标题、正文、标签、分类，以及个人资料；历史AI方案强制标记为仅供参考。")
    add_numbered_step(doc, num_id, "检查充分性", "价格问题至少需要2条明确匹配的同类样本；没有模型配置、账号快照或足够样本时停止。")
    add_numbered_step(doc, num_id, "生成与校验", "模型回答必须具备五段结构和合法来源编号；错误引用、缺少快照或缺少价格证据时拦截。")

    add_heading(doc, "3. 真实威海卫数据启动验证")
    add_table(
        doc,
        ("检查项", "实际结果"),
        (
            ("默认页面", "AI助手 · 今日决策中心"),
            ("默认五开", "自动选择资料最完整的6账号组合（group_id 2）"),
            ("参战/辅助", "5个参战账号 + 1个辅助账号；5号识别为辅助"),
            ("账号快捷入口", "1、2、3、4、5号辅助、6号全部可见"),
            ("当前养成任务", "2号攻修5→10、3号攻修7→10、6号法修6→10、1号法修9→10、4号补充主宠资料"),
            ("布局", "1280×900下聊天区、输入框、任务区、六账号入口全部可见"),
            ("攻略知识库", "866份有效攻略"),
            ("个人资料库", "9份当前资料"),
            ("价格样本", "正式分析库当前为0条；价格问题会按规则拒绝精准估价"),
            ("默认模型", "正式分析库当前未配置默认模型；界面会提示先到设置配置"),
        ),
        (2200, 7160),
    )

    add_callout(
        doc,
        "数据现状提醒",
        "正式数据库当前没有价格记录，也没有默认模型配置；个人资料库当前未发现标记为“AI历史方案 / reference_only”的DeepSeek方案。这些属于正式数据准备状态，不是本次界面或对话代码故障。本次未擅自修改正式数据库。",
        fill="FFF5E6",
    )

    add_heading(doc, "4. 测试结果")
    add_table(
        doc,
        ("测试范围", "验证重点", "结果", "说明"),
        (
            ("问题分类", "账号/装备/宝宝/价格/培养/任务", "通过", "关键词分类按预期工作"),
            ("账号问题", "读取当前快照和历史参考", "通过", "历史AI方案不会当作当前事实"),
            ("装备购买", "账号适配必须有快照", "通过", "缺少快照时不生成正式判断"),
            ("价格问题", "2条相似样本门槛", "通过", "两条无关女衣价格不能支持鞋子估价"),
            ("培养路线", "引用账号事实并说明风险", "通过", "无来源回答被自动拦截"),
            ("辅助号", "5号不参与战斗分析", "通过", "旧字段写参战但定位写不参战时仍正确隔离"),
            ("界面启动", "默认AI助手、六账号和控件可见", "通过", "正式环境UI_OK 1280×900"),
            ("专项测试", "对话、任务、界面", "通过", "23项专项测试全部通过"),
            ("全量回归", "全部已有模块", "通过", "113项测试，29.314秒，0失败"),
        ),
        (1500, 2450, 1050, 4360),
    )

    add_heading(doc, "5. 真实性规则验证")
    add_status_paragraph(doc, "资料不足", "固定返回“当前资料不足，无法确定。”，并说明需要补充的账号资料、模型配置或价格样本。", GREEN)
    add_status_paragraph(doc, "价格样本", "只统计问题中明确对应的物品；0条不判断，1条只能观察，至少2条才可形成参考区间。", GREEN)
    add_status_paragraph(doc, "来源编号", "模型输出中的snapshot_id、document_id、price_record_id、market_observation_id、investment_id必须来自本次上下文。", GREEN)
    add_status_paragraph(doc, "错误引用", "引用不存在编号、缺少账号快照或缺少价格依据时，本次回答不会作为正式建议显示。", GREEN)
    add_status_paragraph(doc, "历史方案", "DeepSeek等历史AI方案只能作为参考，不能覆盖人物、装备、宝宝或修炼事实。", GREEN)

    add_heading(doc, "6. 用户下一步")
    add_body(doc, "第一步：在“设置 → 模型配置”中保存一个OpenAI兼容模型并设为默认模型，然后使用“连接测试”。")
    add_body(doc, "第二步：如需价格判断，先在市场页录入至少2条同服务器、同类且属性可比较的历史样本。")
    add_body(doc, "第三步：确认DeepSeek方案已按“AI历史方案 / 仅供参考”导入；若没有，重新从资料页导入并确认分类。")
    add_body(doc, "第四步：返回AI助手，可直接点击“分析我的五开”“查看当前短板”“分析装备价格”“制定提升方案”“推荐任务”。")

    add_heading(doc, "7. 变更边界")
    add_body(doc, "本次没有修改数据库结构，没有写入或删除正式账号、快照、价格、投资及AI历史记录；没有运行正式AI分析，没有OCR、藏宝阁抓取、游戏客户端读取或自动交易。")

    core = doc.core_properties
    core.title = "梦幻账号成长投资助手 V0.8.2 AI对话核心交互开发测试报告"
    core.subject = "证据驱动AI对话、五开养成任务与全量回归测试"
    core.author = "Codex"
    core.keywords = "梦幻西游, AI助手, 五开, 投资, 测试报告"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
