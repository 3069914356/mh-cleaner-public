from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


PROJECT = Path(r"E:\开发者\梦幻西游\梦幻西游资料清洗器")
PREVIEW_JSON = PROJECT / "reports" / "workbuddy_migration_preview_2026-08-11.json"
OUTPUT = Path.home() / "Desktop" / "梦幻助手迁移数据_正式导入前预览报告_2026-08-11.docx"
BACKUP = PROJECT / "data" / "backups" / "production" / "20260811-112131-955560"

# Preset: standard_business_brief. Header pattern: memo_masthead.
# Named font override: Microsoft YaHei UI for reliable Chinese rendering.
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
MUTED = "5B6570"
LIGHT = "F2F4F7"
GREEN = "EAF4EE"
GOLD = "FFF3CD"
RED = "FCE8E6"
WHITE = "FFFFFF"
TABLE_WIDTH = 9360
TABLE_INDENT = 120


def set_run_font(run, *, size=11, bold=False, color="000000", italic=False):
    name = "Microsoft YaHei UI"
    run.font.name = name
    r_fonts = run._element.get_or_add_rPr().rFonts
    for attr in ("eastAsia", "ascii", "hAnsi"):
        r_fonts.set(qn(f"w:{attr}"), name)
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = RGBColor.from_string(color)


def shade_cell(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120):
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


def set_table_geometry(table, widths):
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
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
    tbl_ind.set(qn("w:w"), str(TABLE_INDENT))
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
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths[idx]))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_cell_text(cell, text, *, bold=False, color="000000", size=9.2, align=None):
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.05
    if align is not None:
        p.alignment = align
    set_run_font(p.add_run(str(text)), size=size, bold=bold, color=color)


def repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    node = tr_pr.find(qn("w:tblHeader"))
    if node is None:
        node = OxmlElement("w:tblHeader")
        tr_pr.append(node)
    node.set(qn("w:val"), "true")


def prevent_row_split(row):
    tr_pr = row._tr.get_or_add_trPr()
    node = tr_pr.find(qn("w:cantSplit"))
    if node is None:
        node = OxmlElement("w:cantSplit")
        tr_pr.append(node)
    node.set(qn("w:val"), "true")


def add_table(doc, headers, rows, widths, *, color_rows=None, center_cols=()):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    set_table_geometry(table, widths)
    for idx, header in enumerate(headers):
        shade_cell(table.rows[0].cells[idx], LIGHT)
        set_cell_text(
            table.rows[0].cells[idx], header, bold=True, color=DARK_BLUE,
            align=WD_ALIGN_PARAGRAPH.CENTER,
        )
        table.rows[0].cells[idx].paragraphs[0].paragraph_format.keep_with_next = True
    repeat_header(table.rows[0])
    prevent_row_split(table.rows[0])
    for row_index, row in enumerate(rows):
        cells = table.add_row().cells
        fill = color_rows.get(row_index) if color_rows else None
        for idx, value in enumerate(row):
            if fill:
                shade_cell(cells[idx], fill)
            align = WD_ALIGN_PARAGRAPH.CENTER if idx in center_cols else WD_ALIGN_PARAGRAPH.LEFT
            set_cell_text(cells[idx], value, align=align)
        prevent_row_split(table.rows[-1])
    set_table_geometry(table, widths)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(0)
    return table


def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.add_run(text)
    return p


def add_body(doc, text, *, bold_prefix=None, color="000000", italic=False):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.10
    if bold_prefix and text.startswith(bold_prefix):
        set_run_font(p.add_run(bold_prefix), bold=True, color=color)
        set_run_font(p.add_run(text[len(bold_prefix):]), color=color, italic=italic)
    else:
        set_run_font(p.add_run(text), color=color, italic=italic)
    return p


def add_callout(doc, title, text, *, fill=GREEN, title_color=DARK_BLUE):
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    prevent_row_split(table.rows[0])
    set_table_geometry(table, [TABLE_WIDTH])
    cell = table.cell(0, 0)
    shade_cell(cell, fill)
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    set_run_font(p.add_run(title), size=11, bold=True, color=title_color)
    p2 = cell.add_paragraph()
    p2.paragraph_format.space_after = Pt(0)
    p2.paragraph_format.line_spacing = 1.10
    set_run_font(p2.add_run(text), size=10.2)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(0)


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run_font(paragraph.add_run("第 "), size=9, color=MUTED)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    paragraph._p.append(fld)
    set_run_font(paragraph.add_run(" 页"), size=9, color=MUTED)


def setup_styles(doc):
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
    normal.font.name = "Microsoft YaHei UI"
    normal._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    normal._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
    normal.font.size = Pt(11)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    heading_tokens = {
        "Heading 1": (16, BLUE, 16, 8),
        "Heading 2": (13, BLUE, 12, 6),
        "Heading 3": (12, DARK_BLUE, 8, 4),
    }
    for name, (size, color, before, after) in heading_tokens.items():
        style = doc.styles[name]
        style.font.name = "Microsoft YaHei UI"
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
        style._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run_font(header.add_run("梦幻助手迁移数据  ·  正式导入前预览"), size=9, color=MUTED)
    p_pr = header._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), "D7DBE2")
    p_bdr.append(bottom)
    p_pr.append(p_bdr)
    add_page_number(section.footer.paragraphs[0])


def add_metadata(doc):
    rows = (
        ("报告日期", "2026年8月11日"),
        ("运行模式", "只读预览（未写入正式数据库）"),
        ("目标系统", "梦幻账号成长投资助手 · 正式数据环境"),
        ("当前结论", "发现5类需要人工确认的事项，正式导入暂缓"),
    )
    table = doc.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    for label, value in rows:
        cells = table.add_row().cells
        shade_cell(cells[0], LIGHT)
        set_cell_text(cells[0], label, bold=True, color=DARK_BLUE)
        set_cell_text(cells[1], value)
    set_table_geometry(table, [1800, 7560])
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def build():
    with PREVIEW_JSON.open("r", encoding="utf-8") as fp:
        data = json.load(fp)

    doc = Document()
    setup_styles(doc)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(3)
    set_run_font(p.add_run("迁移预览与正式导入确认报告"), size=24, bold=True, color=DARK_BLUE)
    p2 = doc.add_paragraph()
    p2.paragraph_format.space_after = Pt(14)
    set_run_font(p2.add_run("梦幻助手迁移数据 · 类型分流、去重、冲突与数据保护检查"), size=12.5, color=MUTED)
    add_metadata(doc)

    add_callout(
        doc,
        "结论：当前不执行正式导入",
        "所有来源已经完成扫描、分类和只读预览。正式数据库没有新增迁移记录。由于1号当前事实来源错位、4号旧同步异常、策略文档目录缺失，以及计划内容与事实内容混标等问题，必须先由用户确认处理规则，再执行正式写入。",
        fill=RED,
        title_color="9B1C1C",
    )

    add_heading(doc, "一、已完成的保护措施", 1)
    protection_rows = [
        ("正式环境备份", str(BACKUP), "已完成"),
        ("备份范围", "7个正式数据库，共102,543,360字节", "已完成"),
        ("运行中程序", "发现旧版本仍在每30秒同步；已停止该程序，防止继续生成错误快照", "已完成"),
        ("正式迁移写入", "本次仅扫描和预览，不新增账号、投资、价格、攻略或AI方案记录", "未执行"),
        ("原始文件", "未移动、未修改、未删除任何迁移来源文件", "受保护"),
    ]
    add_table(doc, ("保护项", "结果", "状态"), protection_rows, [2000, 5760, 1600], center_cols=(2,))

    add_heading(doc, "二、来源扫描结果", 1)
    source_rows = [
        ("结构化迁移包", r"E:\开发者\梦幻西游\梦幻助手迁移包", "15个文件", "已解析"),
        ("威海卫真实账号资料", r"E:\开发者\梦幻西游\威海卫", "9个Markdown文件", "已解析"),
        ("策略规划文档", r"E:\开发者\梦幻西游\策略规划文档", "目录不存在", "阻塞"),
        ("外部攻略合集", r"E:\2026梦幻西游端游攻略", "1,989个文件；可处理861个", "已比对"),
    ]
    add_table(
        doc,
        ("来源", "路径", "发现内容", "状态"),
        source_rows,
        [1900, 3640, 2420, 1400],
        color_rows={2: RED},
        center_cols=(3,),
    )

    add_heading(doc, "三、类型分流方案", 1)
    routing_rows = [
        ("当前账号事实", "威海卫\\账号属性", "账号事实库 / 新确认版本", "最高；不与攻略混合"),
        ("账号历史事件", "account_history", "账号成长历史", "只保留确认发生的19条"),
        ("真实购买与投资", "purchase_history + investment_history", "投资数据库", "A级成交；合并来源并去重"),
        ("装备变化", "equipment_changes", "装备成长历史", "11条；不覆盖当前装备"),
        ("宝宝变化", "pet_changes", "宝宝成长历史 / 参考库", "1条事实，3条计划待分流"),
        ("历史AI方案", "ai_history + 策略规划文档", "个人资料库", "source=Work Buddy；reference_only=true"),
        ("游戏规则", "装备与召唤兽属性大全.md", "game_rule_database候选区", "待审核，不能直接覆盖规则"),
        ("攻略资料", "攻略资料 + 外部合集", "攻略知识库", "按文件哈希去重、分类、索引"),
        ("价格资料", "真实购买 / 摆摊 / 估值 / 预算", "价格库", "A/B/C/D分级；D级不参与购买判断"),
    ]
    add_table(doc, ("数据类型", "来源", "目标位置", "导入约束"), routing_rows, [1850, 2380, 2340, 2790])

    doc.add_page_break()
    add_heading(doc, "四、账号事实预览", 1)
    add_body(doc, "识别到6个账号事实文件。由于此前单账号Markdown被错误拆段，报告建议在确认后使用修复后的解析器为6个账号各生成一个新的最新事实版本；旧快照只保留为历史证据，不删除。")
    account_rows = [
        ("1", "执念莫有情", "109 普陀山", "6件 / 1只", "冲突", "最新快照误来自2号文件；必须重建"),
        ("2", "龙V傲云0003", "110 天宫", "6件 / 1只", "需重解析", "使用完整单账号文件生成新版本"),
        ("3", "飞梦e", "109 天宫", "6件 / 2只", "需重解析", "使用完整单账号文件生成新版本"),
        ("4", "海城苏娜美", "114 普陀山", "6件 / 2只", "需修复", "旧同步因敏捷负值校验反复失败"),
        ("5", "曼歌引情ε", "120 普陀山", "0件 / 0只", "需重解析", "辅助/摆摊号；保留非参战定位"),
        ("6", "S礼VII佳人", "109 普陀山", "6件 / 4只", "需重解析", "武器四孔状态仍待人工核对"),
    ]
    add_table(
        doc,
        ("号位", "角色", "等级/门派", "装备/宝宝", "状态", "处理说明"),
        account_rows,
        [650, 1680, 1420, 1250, 1200, 3160],
        color_rows={0: RED, 3: GOLD},
        center_cols=(0, 2, 3, 4),
    )

    add_callout(
        doc,
        "关键异常：1号当前事实被2号资料污染",
        "数据库中1号最新快照为snapshot_id=14，来源显示为“号2-龙V傲云0003-110TG.md”，并出现等级70、伤害17、速度40、敏捷29等明显不属于1号人物事实的字段。本次没有覆盖该快照；建议确认后用“号1-执念莫有情-109PT.md”生成新的最新版本，旧错快照保留并标记为异常历史。",
        fill=RED,
        title_color="9B1C1C",
    )
    add_callout(
        doc,
        "关键异常：4号旧同步反复失败",
        "4号旧同步记录出现“agility必须大于等于0”的数据库校验错误，并在程序运行期间多次生成部分历史。已停止旧程序并修复单文件拆分规则。建议确认后对4号完整原始文件重新解析，生成干净的新事实版本。",
        fill=GOLD,
        title_color="7A5A00",
    )

    add_heading(doc, "五、迁移包数据统计与去重结果", 1)
    stats_rows = [
        ("账号历史", "21条原始", "19条确认历史 + 2条计划", "2条计划转参考库"),
        ("装备变化", "11条", "11条历史", "不覆盖当前装备"),
        ("宝宝变化", "4条", "1条确认事实 + 3条计划/推荐", "3条待转参考库"),
        ("真实购买", "8条", "8条A级成交", "合计475万游戏币"),
        ("投资汇总", "5条", "全部可与购买记录对应", "只合并来源，不重复记账"),
        ("摆摊价格", "34条", "34条B级样本", "标记为历史观察，不是实时行情"),
        ("AI历史方案", "6份", "6份reference_only", "source=Work Buddy"),
        ("已执行计划历史", "8条", "8条参考历史", "不自动生成当前事实"),
        ("攻略摘要", "7条", "7条摘要候选", "与完整攻略分别去重"),
    ]
    add_table(doc, ("类别", "原始数量", "预览结果", "安全处理"), stats_rows, [1750, 1500, 2600, 3510])

    add_heading(doc, "六、价格等级处理", 1)
    price_rows = [
        ("A级", "真实成交", "purchase_history中的8条购买", "可用于投资记录与价格参考"),
        ("B级", "摆摊观察", "market_history中的34条样本", "可用于区间参考，必须显示样本数"),
        ("C级", "历史估值", "后续按来源识别", "可信度低于成交和观察"),
        ("D级", "预算/计划", "计划中的预计成本", "禁止参与真实购买判断"),
    ]
    add_table(doc, ("等级", "含义", "本次来源", "AI使用规则"), price_rows, [1050, 1700, 3020, 3590], center_cols=(0,))

    doc.add_page_break()
    add_heading(doc, "七、攻略合集比对结果", 1)
    guide_rows = [
        ("外部合集总文件", "1,989"),
        ("可处理文档", "861（PDF 311、DOCX 216、DOC 173、TXT 109、XLSX 51、XLS 1）"),
        ("与本地攻略资料完全重复", "860个，SHA-256完全一致；不会重复导入"),
        ("新增完整攻略", r"1个：关于开店赚钱广告经验.docx"),
        ("当前知识库索引", "866份文档"),
        ("忽略内容", "图片、视频、可执行文件、PPTX、RTF等不在本次攻略文档导入范围"),
    ]
    add_table(doc, ("检查项", "结果"), guide_rows, [2200, 7160])

    add_heading(doc, "八、游戏规则候选检查", 1)
    add_body(doc, "“装备与召唤兽属性大全.md”存在并可读取，但其中既有规则表，也包含不完整角色映射、账号角色推测和区间估值。为防止推测内容进入核心规则，本次只计划生成1条待审核候选，不直接覆盖已确认游戏规则。")
    rule_rows = [
        ("目标库", "game_rule_database（独立于账号事实与攻略库）"),
        ("候选状态", "PENDING_REVIEW / 待审核"),
        ("允许进入", "可验证的角色、性别、武器与装备限制规则"),
        ("禁止直接进入", "账号角色推测、价格估值、用户专属建议、无法核实的区间"),
    ]
    add_table(doc, ("项目", "规则"), rule_rows, [2200, 7160])

    add_heading(doc, "九、阻塞正式导入的5类事项", 1)
    blocker_rows = [
        ("1", "当前事实冲突", "1号最新快照来源错位", "确认用1号原始文件生成新版本"),
        ("2", "来源缺失", "策略规划文档目录不存在", "提供正确路径或同意本次跳过"),
        ("3", "事实/计划混标", "2条修炼计划被标为FACT", "改存历史AI/计划参考，不进事实历史"),
        ("4", "宝宝事实/计划混标", "3条推荐、选择或进阶计划", "改存参考库，仅1条确认事实进历史"),
        ("5", "人工核实", "佳人武器四孔、曼歌固伤灵饰库存", "暂记待确认，或由用户给出事实"),
    ]
    add_table(doc, ("序号", "类型", "发现的问题", "建议决定"), blocker_rows, [650, 1700, 3550, 3460], color_rows={0: RED}, center_cols=(0,))

    add_heading(doc, "十、确认后预计写入", 1)
    planned = data["planned_writes_after_confirmation"]
    planned_rows = [
        ("账号事实新版本", planned["account_fact_snapshots"], "6个账号，各生成1个新确认快照"),
        ("账号历史事件", planned["historical_events"], "19条确认发生的历史"),
        ("装备成长历史", planned["equipment_history"], "11条"),
        ("宝宝成长事实", planned["pet_history_facts"], "1条；其余3条进参考库"),
        ("A级投资记录", planned["a_grade_investments"], "8条，合计475万游戏币"),
        ("B级价格样本", planned["b_grade_price_samples"], "34条历史摆摊观察"),
        ("AI历史方案", planned["ai_history_plans"], "6份，reference_only=true"),
        ("已执行计划历史", planned["executed_plan_history"], "8条参考历史"),
        ("攻略摘要", planned["guide_summary_entries"], "7条候选，去重后入库"),
        ("新增完整攻略", planned["new_full_guide_documents"], "1份"),
        ("游戏规则候选", planned["game_rule_candidates"], "1条待审核候选"),
    ]
    add_table(doc, ("目标数据", "数量", "说明"), planned_rows, [2400, 1050, 5910], center_cols=(1,))

    add_heading(doc, "十一、AI读取优先级", 1)
    priority_rows = [
        ("1", "当前账号事实", "只读取最新确认版本"),
        ("2", "历史快照", "用于成长变化，不覆盖当前"),
        ("3", "真实投资记录", "A级成交优先"),
        ("4", "游戏规则", "只使用已审核规则"),
        ("5", "攻略知识", "保留document_id和原文位置"),
        ("6", "历史AI方案", "仅参考思路，禁止作为当前事实"),
    ]
    add_table(doc, ("优先级", "资料层", "使用边界"), priority_rows, [1200, 2600, 5560], center_cols=(0,))

    add_heading(doc, "十二、回归测试结果", 1)
    test_rows = [
        ("代码编译检查", "通过", "src与tools无语法错误"),
        ("拆分回归测试", "通过", "单账号Markdown不会再因其他账号来源文字被错误拆段"),
        ("实时同步专项测试", "通过", "文件更新与历史保护场景通过"),
        ("完整自动测试", "通过", "169项测试，35.512秒，0失败"),
        ("正式库写入检查", "通过", "预览阶段未新增迁移数据"),
    ]
    add_table(doc, ("测试项", "结果", "说明"), test_rows, [2300, 1300, 5760], center_cols=(1,))

    add_heading(doc, "十三、请确认的最终决定", 1)
    confirm_rows = [
        ("A", "同意使用6个账号属性文件重建6个最新确认快照；旧快照保留历史，1号错位快照标记异常"),
        ("B", "策略规划文档：提供正确路径，或确认本次跳过该来源"),
        ("C", "同意2条修炼计划与3条宝宝计划只进入参考库，不作为已发生事实"),
        ("D", "佳人武器四孔、曼歌固伤灵饰库存：暂记“待确认”，或提供真实状态"),
        ("E", "同意游戏规则文档只生成待审核候选，不直接修改核心规则"),
        ("F", "同意按预览数量正式导入历史、投资、价格、AI方案和去重后的攻略"),
    ]
    add_table(doc, ("确认项", "需要您的决定"), confirm_rows, [1050, 8310], center_cols=(0,))

    add_callout(
        doc,
        "下一步",
        "请在确认A-F后再执行正式迁移。正式写入前将再次核对备份、停止自动同步，并以事务方式分库写入；任何一个模块失败都会回滚该模块，不会让历史AI方案覆盖当前账号事实。",
        fill=GREEN,
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
