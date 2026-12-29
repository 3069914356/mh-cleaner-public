from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_V0.8.1_Markdown与全资料智能去重开发测试报告.docx"
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
MUTED = "5B6570"
LIGHT_GRAY = "F2F4F7"
CALLOUT = "F4F6F9"
GOLD = "7A5A00"
RED = "9B1C1C"
TABLE_DXA = 9360


def set_run_font(run, *, size=11, bold=None, color="000000", name="Calibri", italic=None):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def add_field(paragraph, instruction: str):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instr, separate, text, end))
    set_run_font(run, size=9, color=MUTED)


def paragraph_bottom_border(paragraph, color=BLUE, size="12"):
    p_pr = paragraph._p.get_or_add_pPr()
    borders = p_pr.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        p_pr.append(borders)
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), size)
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), color)
    borders.append(bottom)


def set_cell_fill(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.find(qn("w:tcMar"))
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


def set_table_geometry(table, widths):
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths)))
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
            width = widths[index]
            cell.width = Inches(width / 1440)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)


def set_row_cant_split(row):
    tr_pr = row._tr.get_or_add_trPr()
    node = tr_pr.find(qn("w:cantSplit"))
    if node is None:
        node = OxmlElement("w:cantSplit")
        tr_pr.append(node)


def set_repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    node = tr_pr.find(qn("w:tblHeader"))
    if node is None:
        node = OxmlElement("w:tblHeader")
        tr_pr.append(node)
    node.set(qn("w:val"), "true")


def style_table(table, widths, header=True):
    table.style = "Table Grid"
    set_table_geometry(table, widths)
    for row in table.rows:
        set_row_cant_split(row)
    if header:
        set_repeat_header(table.rows[0])
    for row_index, row in enumerate(table.rows):
        for cell in row.cells:
            if header and row_index == 0:
                set_cell_fill(cell, LIGHT_GRAY)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(3)
                paragraph.paragraph_format.line_spacing = 1.0
                for run in paragraph.runs:
                    set_run_font(run, size=9.5, bold=(header and row_index == 0))


def add_table(doc, headers, rows, widths):
    table = doc.add_table(rows=1, cols=len(headers))
    for index, header in enumerate(headers):
        table.rows[0].cells[index].text = str(header)
    for values in rows:
        cells = table.add_row().cells
        for index, value in enumerate(values):
            cells[index].text = str(value)
    style_table(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_heading(doc, text, level=1):
    paragraph = doc.add_paragraph(text, style=f"Heading {level}")
    return paragraph


def add_body(doc, text, *, bold_prefix=""):
    paragraph = doc.add_paragraph()
    if bold_prefix and text.startswith(bold_prefix):
        set_run_font(paragraph.add_run(bold_prefix), bold=True)
        set_run_font(paragraph.add_run(text[len(bold_prefix):]))
    else:
        set_run_font(paragraph.add_run(text))
    return paragraph


def add_bullet(doc, text):
    paragraph = doc.add_paragraph(style="List Bullet")
    set_run_font(paragraph.add_run(text))
    return paragraph


def add_callout(doc, title, body, color=BLUE):
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [TABLE_DXA])
    set_row_cant_split(table.rows[0])
    cell = table.cell(0, 0)
    set_cell_fill(cell, CALLOUT)
    p = cell.paragraphs[0]
    set_run_font(p.add_run(title + "\n"), size=11, bold=True, color=color)
    set_run_font(p.add_run(body), size=10.5)
    p.paragraph_format.space_after = Pt(0)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def configure_document(doc):
    section = doc.sections[0]
    section.start_type = WD_SECTION_START.NEW_PAGE
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(11)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    specs = {
        "Heading 1": (16, BLUE, 16, 8),
        "Heading 2": (13, BLUE, 12, 6),
        "Heading 3": (12, DARK_BLUE, 8, 4),
    }
    for name, (size, color, before, after) in specs.items():
        style = doc.styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    bullet = doc.styles["List Bullet"]
    bullet.font.name = "Calibri"
    bullet._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    bullet.font.size = Pt(11)
    bullet.paragraph_format.left_indent = Inches(0.5)
    bullet.paragraph_format.first_line_indent = Inches(-0.25)
    bullet.paragraph_format.space_after = Pt(8)
    bullet.paragraph_format.line_spacing = 1.167

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run_font(header.add_run("梦幻账号成长投资助手｜V0.8.1 开发测试报告"), size=9, color=MUTED)
    paragraph_bottom_border(header, color="D7DBE2", size="4")

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run_font(footer.add_run("第 "), size=9, color=MUTED)
    add_field(footer, "PAGE")
    set_run_font(footer.add_run(" 页 / 共 "), size=9, color=MUTED)
    add_field(footer, "NUMPAGES")
    set_run_font(footer.add_run(" 页"), size=9, color=MUTED)


def build_report():
    doc = Document()
    configure_document(doc)

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(14)
    title = doc.add_paragraph()
    title.paragraph_format.space_after = Pt(4)
    set_run_font(title.add_run("开发与测试报告"), size=24, bold=True, color="000000")
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_run_font(
        subtitle.add_run("Markdown 完整支持与全资料智能去重 / 版本分析"),
        size=14,
        color="373737",
    )
    metadata = (
        ("项目：", "梦幻账号成长投资助手"),
        ("版本：", "V0.8.1"),
        ("完成日期：", "2026年8月9日"),
        ("数据环境：", "正式数据与测试沙盒均完成验证"),
        ("验收状态：", "通过；94项自动测试全部成功"),
    )
    for label, value in metadata:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        set_run_font(p.add_run(label), bold=True)
        set_run_font(p.add_run(value))
    rule = doc.add_paragraph()
    rule.paragraph_format.space_after = Pt(12)
    paragraph_bottom_border(rule, color=BLUE, size="12")

    add_callout(
        doc,
        "验收结论",
        "本次功能已经完成并投入正式索引环境。Markdown可从全部资料入口读取；账号、装备、宝宝、宠装、修炼、投资和攻略均可做内容指纹分析。完全重复只合并来源，真实变化保留版本，冲突必须人工确认。AI检索对重复内容只保留一个主证据，不会因复制文件而重复加权。",
    )

    add_heading(doc, "1. 本次完成范围", 1)
    for text in (
        "账号资料批量导入、个人资料库、攻略知识库和AI证据读取均完整支持MD文件。",
        "新增独立资料分析库，覆盖攻略、账号基础资料、人物属性、装备、宝宝、宠物装备、修炼资源、投资记录和历史AI方案。",
        "批量导入页面增加智能检查报告，显示重复、合并、历史版本和冲突数量。",
        "重复账号资料不会再次生成相同快照；来源仍追加保存。真实变化继续生成新快照和时间线。",
        "正式866份攻略已完成指纹补建；原文件未修改，正式数据库已提前备份。",
    ):
        add_bullet(doc, text)

    add_heading(doc, "2. Markdown 完整支持", 1)
    add_heading(doc, "2.1 支持入口", 2)
    add_table(
        doc,
        ("入口", "支持内容", "结果"),
        (
            ("账号智能导入", "账号详情、五开方案、人物/装备/宝宝/修炼表格", "进入账号识别预览，确认后生成快照"),
            ("个人资料库", "账号资料、AI历史方案、用户笔记", "保留标题结构、来源、版本和source_type"),
            ("攻略知识库", "文件名、Markdown标题、正文、标签、分类", "标题优先排序，保留document_id与原文行号"),
            ("AI分析", "MD与TXT/DOC/DOCX/PDF同级读取", "保留文档ID、标题、来源和原文位置"),
        ),
        (1900, 3700, 3760),
    )
    add_heading(doc, "2.2 解析规则", 2)
    for text in (
        "识别H1至H6标题以及Setext标题，并保存标题层级与原文行号。",
        "列表保留层级和项目文字；Markdown表格转换为可识别的字段—值关系。",
        "代码块只保存为文字，并增加代码块边界标记；任何内容都不会执行。",
        "链接只保存可见文字，不保存为自动访问任务，也不打开外部网址。",
        "MD历史AI方案按文件名和内容信号自动标记为“AI历史方案 / 仅供参考”。",
    ):
        add_bullet(doc, text)

    add_heading(doc, "3. 全资料智能去重与版本分析", 1)
    add_body(doc, "新增第五个独立数据库：data/production/梦幻账号成长投资助手_资料分析库.sqlite3。该库只保存分析指纹和来源审计，不改变账号库、资料库、分析库和导入库的核心结构。")
    add_table(
        doc,
        ("状态", "识别条件", "系统处理"),
        (
            ("duplicate", "语义内容与原始内容完全一致", "保留一个主记录，追加来源；不重复生成业务数据"),
            ("merged", "同一事实从多个来源出现，或字段互补且不冲突", "合并来源和互补字段，不增加AI事实权重"),
            ("version", "同一对象发生真实变化，且存在快照或明确时间顺序", "保留旧版和新版，形成账号成长时间线"),
            ("conflict", "同一对象的同一字段不一致且无法可靠判断先后", "进入人工冲突确认，禁止自动覆盖"),
        ),
        (1450, 3400, 4510),
    )
    add_heading(doc, "3.1 资料分析记录", 2)
    add_body(doc, "每条记录保存来源文件、来源引用、对象类型、对象键、规范化内容、原始指纹、内容指纹、相似度、来源时间、snapshot_id、主记录、确认状态和当前状态。资料分析记录设置为不可删除，便于后续审计。")
    add_heading(doc, "3.2 账号资料特殊处理", 2)
    for text in (
        "完全相同的账号文档再次确认时，不创建重复快照；原文件来源链接追加到现有快照。",
        "装备更换、宝宝技能变化、属性和修炼变化会在有时间或snapshot_id依据时识别为历史版本。",
        "同一批资料内出现宝宝技能、装备属性等相互矛盾内容时，仍沿用现有冲突页面，由用户选择最新、指定来源或手工值。",
        "AI分析可读取最近10个完整历史快照用于成长变化参考，但当前事实始终来自最新确认快照。",
    ):
        add_bullet(doc, text)

    add_heading(doc, "4. 导入页面与智能检查报告", 1)
    add_body(doc, "批量智能导入仍保持“选择文件 → 解析与预览 → 账号确认 → 冲突确认 → 生成快照”的安全流程。在第二步增加智能检查报告：")
    add_table(
        doc,
        ("显示项", "用户看到的含义", "是否阻止生成快照"),
        (
            ("重复内容", "完全相同，只增加来源", "否"),
            ("合并", "同一事实多来源或字段互补", "否"),
            ("历史版本", "有时间/快照依据的真实变化", "否；确认后生成新快照"),
            ("冲突", "无法判断哪个值正确", "是；必须人工确认"),
        ),
        (1700, 4300, 3360),
    )
    add_callout(
        doc,
        "安全边界",
        "导入前不写正式账号数据；用户逐个确认后才保存。系统不删除原文件、不修改原文件、不自动覆盖真实账号、不把历史AI方案当作当前事实。",
        color=GOLD,
    )

    add_heading(doc, "5. AI读取与防重复规则", 1)
    for text in (
        "第一优先级仍为当前真实账号数据库，且只使用最新确认快照作为当前事实。",
        "个人资料库按内容指纹折叠，相同内容只进入模型上下文一次。",
        "攻略搜索结果按正文内容指纹折叠；多个复制来源显示duplicate_source_count，但只按一个主证据计算。",
        "历史账号快照进入独立时间线，仅用于分析成长变化；不会覆盖当前事实。",
        "重复投资记录在AI读取时合并为一个证据，同时保留全部investment_id作为来源列表。",
        "Markdown攻略引用继续显示攻略标题、document_id、命中位置、原文片段、分类、标签和重复来源数量。",
    ):
        add_bullet(doc, text)

    add_heading(doc, "6. 正式资料同步结果", 1)
    add_table(
        doc,
        ("指标", "结果", "说明"),
        (
            ("正式数据备份", "4个原有数据库 / 77,410,304字节", "上线前完成可恢复备份"),
            ("备份位置", "data/backups/production/20260809-210223-891245", "未覆盖历史备份"),
            ("攻略扫描", "866份", "全部为已存在资料"),
            ("同步成功", "866份", "新增0、更新0、未变化866"),
            ("同步失败", "0份", "无异常文件，无失活文档"),
            ("正文主记录", "822组", "按正文内容形成唯一主证据"),
            ("重复攻略来源", "44份", "重复来源不增加AI权重"),
            ("资料分析审计记录", "1,732条", "包含兼容迁移记录和正文规范指纹记录"),
        ),
        (2100, 3500, 3760),
    )
    add_heading(doc, "6.1 866份攻略分类", 2)
    add_table(
        doc,
        ("分类", "数量", "分类", "数量"),
        (
            ("五开攻略", 49, "副本任务", 111),
            ("日常活动", 96, "装备提升", 162),
            ("宝宝提升", 158, "修炼技能", 64),
            ("赚钱资源", 103, "账号保值", 4),
            ("其他", 119, "合计", 866),
        ),
        (2400, 1000, 2400, 3560),
    )

    add_heading(doc, "7. 测试与验证结果", 1)
    add_table(
        doc,
        ("测试层级", "结果", "验证内容"),
        (
            ("Markdown专项", "7/7通过", "标题、列表、表格、代码块、链接、账号导入、AI历史方案、MD攻略检索"),
            ("去重版本专项", "全部通过", "完全重复账号、装备版本、宝宝冲突、重复攻略、投资重复"),
            ("全量自动测试", "94/94通过", "既有账号、导入、市场、AI、沙盒、全景页面与新功能回归"),
            ("测试沙盒启动", "通过", "五库独立创建；界面显示“测试沙盒”"),
            ("测试窗口", "通过", "1280×900真实窗口启动并正常关闭"),
            ("正式窗口", "通过", "标题为“梦幻账号成长投资助手 · 正式数据”"),
            ("数据库完整性", "5/5为ok", "账号库、资料库、分析库、导入库、资料分析库"),
            ("正式攻略同步", "866/866通过", "0失败，0失活，原始文件未修改"),
        ),
        (1900, 1600, 5860),
    )
    add_heading(doc, "7.1 性能问题与修复", 2)
    add_body(doc, "首次补建指纹时发现长攻略逐字符相似度比较耗时过高。已将兼容对象直接判定为100%兼容，对不兼容长文本只比较首尾摘要窗口，并增加来源指纹索引。修复后正式866份攻略同步在约17秒内完成。")

    add_heading(doc, "8. 数据保护与未扩大范围", 1)
    add_table(
        doc,
        ("项目", "状态"),
        (
            ("原始攻略/账号文档", "未修改、未删除、未移动"),
            ("正式账号历史", "旧快照保留；冲突不自动覆盖"),
            ("正式数据备份", "同步前已完成"),
            ("OCR截图识别", "未开发"),
            ("自动读取游戏客户端", "未开发"),
            ("自动估价/藏宝阁抓取/自动交易", "未开发"),
            ("向量数据库", "未加入；当前仍为可追溯全文检索"),
        ),
        (4300, 5060),
    )

    add_heading(doc, "9. 主要改动位置", 1)
    add_table(
        doc,
        ("文件/模块", "作用"),
        (
            ("src/mh_cleaner/markdown_parser.py", "Markdown结构解析与安全文字转换"),
            ("src/mh_growth_assistant/content_analysis.py", "独立指纹、去重、版本、冲突分析库"),
            ("src/mh_growth_assistant/batch_import.py", "MD字段识别、智能报告、重复快照保护"),
            ("src/mh_growth_assistant/knowledge_repository.py", "MD索引、标题搜索、正文去重和个人资料合并"),
            ("src/mh_growth_assistant/ai_analysis.py", "AI证据折叠、投资去重、账号历史时间线"),
            ("src/mh_growth_assistant/app.py", "导入报告展示、第五数据库备份与状态检查"),
            ("tests/test_markdown_and_content_analysis.py", "7项专项验收用例"),
        ),
        (4100, 5260),
    )

    add_heading(doc, "10. 最终结论", 1)
    add_callout(
        doc,
        "可以进入日常使用",
        "V0.8.1已达到本次验收目标：Markdown资料可以完整进入账号、个人和攻略流程；多来源资料具备可追溯的去重、合并、版本与冲突判断；AI读取不会因复制文件重复加权。已有功能无回归，正式数据已备份，866份攻略已同步，五个数据库完整性均为ok。",
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build_report()
