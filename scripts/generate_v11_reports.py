from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path.home() / "Desktop"
REPORT_DIR = PROJECT_ROOT / "reports"
MIGRATION_AUDIT = REPORT_DIR / "v11_production_migration_audit_2026-08-11.json"
FINAL_AUDIT = REPORT_DIR / "v11_production_final_integrity_2026-08-11.json"

BLUE = "1F4E79"
DARK = "18324A"
MUTED = "5B6570"
LIGHT_BLUE = "E8EEF5"
LIGHT_GRAY = "F2F4F7"
GREEN = "1F6D42"
GOLD = "7A5A00"
RED = "9B1C1C"
WHITE = "FFFFFF"
FONT = "Microsoft YaHei"
PAGE_DXA = 9360
TABLE_INDENT_DXA = 120


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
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


def set_run_font(run, *, size=11, bold=False, color=DARK, italic=False) -> None:
    run.font.name = FONT
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), FONT)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), FONT)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), FONT)
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = RGBColor.from_string(color)


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def configure_table(table, widths_dxa: list[int]) -> None:
    if sum(widths_dxa) != PAGE_DXA:
        raise ValueError("表格列宽必须合计9360 DXA")
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(PAGE_DXA))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(TABLE_INDENT_DXA))
    tbl_ind.set(qn("w:type"), "dxa")
    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")
    grid = table._tbl.tblGrid
    for node in list(grid):
        grid.remove(node)
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        tr_pr = row._tr.get_or_add_trPr()
        if tr_pr.find(qn("w:cantSplit")) is None:
            cant_split = OxmlElement("w:cantSplit")
            cant_split.set(qn("w:val"), "true")
            tr_pr.append(cant_split)
        for index, cell in enumerate(row.cells):
            cell.width = Inches(widths_dxa[index] / 1440)
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths_dxa[index]))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def build_numbering(doc: Document) -> tuple[int, int]:
    numbering = doc.part.numbering_part.element
    existing_abs = [int(node.get(qn("w:abstractNumId"))) for node in numbering.findall(qn("w:abstractNum"))]
    existing_num = [int(node.get(qn("w:numId"))) for node in numbering.findall(qn("w:num"))]
    next_abs = max(existing_abs or [0]) + 1
    next_num = max(existing_num or [0]) + 1

    def add_definition(abstract_id: int, num_id: int, fmt: str, text: str) -> None:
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
        num_fmt = OxmlElement("w:numFmt")
        num_fmt.set(qn("w:val"), fmt)
        level.append(num_fmt)
        lvl_text = OxmlElement("w:lvlText")
        lvl_text.set(qn("w:val"), text)
        level.append(lvl_text)
        suff = OxmlElement("w:suff")
        suff.set(qn("w:val"), "tab")
        level.append(suff)
        p_pr = OxmlElement("w:pPr")
        tabs = OxmlElement("w:tabs")
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), "num")
        tab.set(qn("w:pos"), "540")
        tabs.append(tab)
        p_pr.append(tabs)
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), "540")
        ind.set(qn("w:hanging"), "270")
        p_pr.append(ind)
        spacing = OxmlElement("w:spacing")
        spacing.set(qn("w:after"), "80")
        spacing.set(qn("w:line"), "300")
        spacing.set(qn("w:lineRule"), "auto")
        p_pr.append(spacing)
        level.append(p_pr)
        abstract.append(level)
        numbering.append(abstract)
        num = OxmlElement("w:num")
        num.set(qn("w:numId"), str(num_id))
        abstract_id_node = OxmlElement("w:abstractNumId")
        abstract_id_node.set(qn("w:val"), str(abstract_id))
        num.append(abstract_id_node)
        numbering.append(num)

    add_definition(next_abs, next_num, "bullet", "•")
    add_definition(next_abs + 1, next_num + 1, "decimal", "%1.")
    return next_num, next_num + 1


def restart_numbering(doc: Document, template_num_id: int) -> int:
    """Create a fresh numbering instance so a separate list restarts at 1."""
    numbering = doc.part.numbering_part.element
    template = None
    for node in numbering.findall(qn("w:num")):
        if int(node.get(qn("w:numId"))) == int(template_num_id):
            template = node
            break
    if template is None:
        raise ValueError(f"找不到编号模板: {template_num_id}")
    abstract_node = template.find(qn("w:abstractNumId"))
    if abstract_node is None:
        raise ValueError(f"编号模板缺少abstractNumId: {template_num_id}")
    existing_ids = [int(node.get(qn("w:numId"))) for node in numbering.findall(qn("w:num"))]
    new_num_id = max(existing_ids or [0]) + 1
    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(new_num_id))
    abstract = OxmlElement("w:abstractNumId")
    abstract.set(qn("w:val"), abstract_node.get(qn("w:val")))
    num.append(abstract)
    level_override = OxmlElement("w:lvlOverride")
    level_override.set(qn("w:ilvl"), "0")
    start_override = OxmlElement("w:startOverride")
    start_override.set(qn("w:val"), "1")
    level_override.append(start_override)
    num.append(level_override)
    numbering.append(num)
    return new_num_id


def setup_document(short_title: str) -> tuple[Document, int, int]:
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
    normal.font.name = FONT
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(DARK)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25
    for name, size, color, before, after in (
        ("Title", 24, DARK, 0, 8),
        ("Subtitle", 12, MUTED, 0, 18),
        ("Heading 1", 16, BLUE, 18, 10),
        ("Heading 2", 13, BLUE, 14, 7),
        ("Heading 3", 12, DARK, 10, 5),
    ):
        style = styles[name]
        style.font.name = FONT
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor.from_string(color)
        style.font.bold = name != "Subtitle"
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run_font(header.add_run(short_title), size=9, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run_font(footer.add_run("第 "), size=9, color=MUTED)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    footer._p.append(fld)
    set_run_font(footer.add_run(" 页"), size=9, color=MUTED)
    bullet_num, decimal_num = build_numbering(doc)
    return doc, bullet_num, decimal_num


def add_numbered_paragraph(doc: Document, text: str, num_id: int, *, bold_prefix: str = "") -> None:
    p = doc.add_paragraph()
    p_pr = p._p.get_or_add_pPr()
    num_pr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    num_id_node = OxmlElement("w:numId")
    num_id_node.set(qn("w:val"), str(num_id))
    num_pr.append(ilvl)
    num_pr.append(num_id_node)
    p_pr.append(num_pr)
    if bold_prefix and text.startswith(bold_prefix):
        set_run_font(p.add_run(bold_prefix), bold=True)
        set_run_font(p.add_run(text[len(bold_prefix):]))
    else:
        set_run_font(p.add_run(text))


def add_callout(doc: Document, title: str, text: str, *, color=BLUE, fill=LIGHT_BLUE) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(10)
    p.paragraph_format.left_indent = Inches(0.12)
    p.paragraph_format.right_indent = Inches(0.12)
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    p_pr.append(shd)
    set_run_font(p.add_run(title + "  "), bold=True, color=color)
    set_run_font(p.add_run(text), color=DARK)


def add_title_block(doc: Document, title: str, subtitle: str, status: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    set_run_font(p.add_run("DEVELOPMENT & VERIFICATION REPORT"), size=9, bold=True, color=GOLD)
    title_p = doc.add_paragraph(style="Title")
    set_run_font(title_p.add_run(title), size=24, bold=True, color=DARK)
    subtitle_p = doc.add_paragraph(style="Subtitle")
    set_run_font(subtitle_p.add_run(subtitle), size=12, color=MUTED)
    meta = doc.add_table(rows=3, cols=2)
    meta.style = "Table Grid"
    rows = (("版本", "V1.1"), ("日期", "2026-08-11"), ("结论", status))
    for row, (label, value) in zip(meta.rows, rows):
        set_run_font(row.cells[0].paragraphs[0].add_run(label), bold=True, color=BLUE)
        set_run_font(row.cells[1].paragraphs[0].add_run(value), bold=value == status, color=GREEN if value == status else DARK)
    configure_table(meta, [1800, 7560])
    doc.add_paragraph()


def add_table(doc: Document, headers: list[str], rows: list[Sequence[str]], widths: list[int]):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    header = table.rows[0]
    set_repeat_table_header(header)
    for index, text in enumerate(headers):
        set_cell_shading(header.cells[index], LIGHT_BLUE)
        p = header.cells[index].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run_font(p.add_run(str(text)), size=9.5, bold=True, color=BLUE)
    for values in rows:
        cells = table.add_row().cells
        for index, value in enumerate(values):
            p = cells[index].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if index == 0 else WD_ALIGN_PARAGRAPH.LEFT
            set_run_font(p.add_run(str(value)), size=9.2, color=DARK)
    configure_table(table, widths)
    after = doc.add_paragraph()
    after.paragraph_format.space_before = Pt(4)
    after.paragraph_format.space_after = Pt(4)
    return table


def build_v11_report(migration: dict, final: dict) -> Path:
    doc, bullet, decimal = setup_document("梦幻账号成长投资助手 V1.1 开发测试报告")
    add_title_block(
        doc,
        "梦幻账号成长投资助手 V1.1 增强优化开发测试报告",
        "核心架构增强 · 网址资源库 · 资产智能分配 · AI知识管理中心",
        "开发完成，正式数据安全升级完成",
    )
    add_callout(
        doc,
        "最终结论",
        "本轮全部功能已经完成并通过222项完整回归。正式环境9个SQLite数据库完整性均为ok，40个既有asset_id前后完全一致；旧快照、投资、价格、资料血缘和历史记录未删除。",
        color=GREEN,
        fill="EAF4EE",
    )

    doc.add_heading("1. 本次完成范围", level=1)
    completed = (
        "游戏版本管理：分析绑定当时版本，后续版本不能覆盖旧分析。",
        "角色造型与团队定位：保存性别、种族、武器类型和团队职责，装备推荐先做合法性校验。",
        "首页投资看板：五开估值、价值变化、现金流、数据健康度和顾问建议，不恢复每日任务中心。",
        "复杂投资规划：按账号、资产、价格、公式和机会成本比较方案A/B/C。",
        "价格模型：增加时间权重，并区分挂牌、成交、快速出售；D级预算不参与购买结论。",
        "网址资源库：5个一级入口，4个预置网址，安全内置阅读、复制、收藏和AI阅读候选。",
        "替换后资产智能分配：复用V1.0 asset_id和生命周期，不创建重复资产系统。",
        "AI知识管理中心：自动分类、标签、摘要、去重、冲突检测、来源/时间/可信等级审计。",
        "用户决策记忆：已执行、暂缓、拒绝及原因只影响建议排序，不改账号事实。",
    )
    for item in completed:
        add_numbered_paragraph(doc, item, bullet)

    doc.add_heading("2. 用户可见结构", level=1)
    add_table(
        doc,
        ["一级入口", "用途", "保留能力"],
        [
            ("首页", "账号投资看板与全量分析更新", "估值、现金流、健康度、顾问建议"),
            ("AI助手", "主要交互入口", "文字、文件、图片、装备、价格、投资分析"),
            ("账号", "六账号单页全景档案", "人物、装备、宝宝、修炼、资源、投资、成长"),
            ("网址", "官方资源与网页知识中心", "安全阅读、AI摘要、候选审核"),
            ("设置", "模型和数据管理", "导入、知识、同步、备份、版本管理"),
        ],
        [1450, 3250, 4660],
    )

    doc.add_heading("3. 替换后资产智能分配", level=1)
    asset_flow_numbering = restart_numbering(doc, decimal)
    add_numbered_paragraph(doc, "触发：既有资产从ACTIVE变为REPLACED后生成分析，不改写asset_id。", asset_flow_numbering)
    add_numbered_paragraph(doc, "扫描：只扫描1、2、3、4、6号参战账号，5号辅助/摆摊账号默认排除。", asset_flow_numbering)
    add_numbered_paragraph(doc, "比较：角色合法性 → 团队职责 → 当前装备数字差值 → 公式/价格/ROI证据。", asset_flow_numbering)
    add_numbered_paragraph(doc, "结论：继续使用、转移、仓库备用、出售；没有数字或价格证据时明确标记资料不足。", asset_flow_numbering)
    add_numbered_paragraph(doc, "执行：只保存建议和用户选择，禁止自动装备、交易或出售。", asset_flow_numbering)

    doc.add_page_break()
    doc.add_heading("4. 网址与网页知识安全", level=1)
    add_table(
        doc,
        ["资源", "可信等级", "用途", "限制"],
        [
            ("梦幻西游电脑版官网", "S", "新闻、公告、活动", "用户主动打开"),
            ("电脑版游戏资料", "S", "角色、门派、技能、系统规则", "AI阅读先生成候选"),
            ("维护公告", "S", "版本、门派与技能变化", "人工审核后入库"),
            ("网易藏宝阁", "A", "交易参考", "禁止自动批量抓取"),
        ],
        [2400, 1000, 3000, 2960],
    )
    add_callout(
        doc,
        "内置浏览器边界",
        "采用安全正文阅读窗口，不执行网页脚本、不自动登录、不批量抓取。AI阅读结果只生成PENDING候选；人工确认前不会进入正式AI知识上下文。",
        color=GOLD,
        fill="FFF8E8",
    )

    doc.add_heading("5. AI知识管理中心", level=1)
    add_table(
        doc,
        ["识别结果", "目标位置", "自动处理", "事实保护"],
        [
            ("账号事实资料", "账号确认导入流程", "只诊断并分流", "知识中心不写账号事实"),
            ("攻略资料", "攻略候选", "分类、标签、摘要、去重", "确认后供AI检索"),
            ("游戏规则", "规则候选", "可信等级与冲突检查", "未审核不能作为正式规则"),
            ("玩家经验", "公共知识候选", "摘要与来源审计", "不覆盖规则或事实"),
            ("历史AI方案", "个人参考库", "reference_only=true", "不能覆盖当前账号"),
        ],
        [1750, 2100, 2800, 2710],
    )

    doc.add_heading("6. 测试结果", level=1)
    add_table(
        doc,
        ["测试层级", "数量/耗时", "结果", "重点覆盖"],
        [
            ("完整回归", "222项 / 55.521秒", "全部通过", "旧功能、V1.0架构、V1.1新增功能"),
            ("V1.1与知识中心定向", "28项 / 18.946秒", "全部通过", "版本、价格、资产、网址、知识分流"),
            ("知识中心UI", "1项 / 1.029秒", "通过", "页面可达、冲突区、无事实写入入口"),
            ("正式UI烟雾", "1280×900", "通过", "正式数据窗口创建、五入口可用"),
            ("数据库副本迁移", "9库", "通过", "完整性、计数、asset_id"),
        ],
        [1800, 1800, 1300, 4460],
    )

    doc.add_heading("7. 正式数据升级核验", level=1)
    before = migration["before"]
    after = migration["after"]
    db_rows = []
    labels = {
        "accounts": "账号库", "knowledge": "资料库", "analysis": "分析库",
        "batch": "导入库", "content": "资料分析库", "runtime": "实时知识库",
        "rules": "游戏规则库", "formula": "公式库", "level": "等级生态库",
    }
    for key, label in labels.items():
        before_total = sum(int(value) for value in before[key].values())
        after_total = sum(int(value) for value in after[key].values())
        db_rows.append((label, str(before_total), str(after_total), migration["integrity"][key]))
    add_table(doc, ["数据库", "升级前表记录合计", "升级后表记录合计", "完整性"], db_rows, [2000, 2400, 2400, 2560])
    add_callout(
        doc,
        "数据变化说明",
        "业务数据未批量改写。迁移仅新增4条官方网址资源和1条本地游戏版本基线；新增知识分析与冲突表当前为空。asset_id数量40→40，ID集合完全一致。",
        color=GREEN,
        fill="EAF4EE",
    )

    doc.add_heading("8. 正式环境当前状态", level=1)
    current = final["after"]
    add_table(
        doc,
        ["项目", "当前数量", "说明"],
        [
            ("账号档案", str(current["accounts"].get("accounts", 0)), "含正式库中已存在的全部账号记录"),
            ("账号快照", str(current["accounts"].get("account_snapshots", 0)), "历史保留，不覆盖"),
            ("稳定资产ID", str(final["asset_id_count_after"]), "迁移前后集合一致"),
            ("攻略索引", str(current["knowledge"].get("knowledge_documents", 0)), "当前正式索引"),
            ("个人资料", str(current["knowledge"].get("personal_documents", 0)), "历史AI方案保持参考属性"),
            ("价格记录", str(current["analysis"].get("price_records", 0)), "A/B/C/D等级继续保留"),
            ("网址资源", str(current["runtime"].get("website_resources", 0)), "S/A可信等级"),
        ],
        [1900, 1500, 5960],
    )

    doc.add_heading("9. 安全边界与未自动执行事项", level=1)
    for item in (
        "没有执行游戏客户端读取、自动游戏操作、自动装备、自动交易或自动出售。",
        "没有把网页候选、历史AI方案或预算价格写成账号事实。",
        "没有运行正式全量资料同步，也没有运行正式AI账号分析。",
        "没有显示或重新保存API Key；外部DeepSeek真实计费请求未作为本轮验收步骤。",
        "Windows可视化控制组件返回kernel assets路径错误；已用真实UI烟雾测试、进程响应和界面回归测试替代，问题未影响程序本身。",
    ):
        add_numbered_paragraph(doc, item, bullet)

    doc.add_heading("10. 使用建议", level=1)
    usage_numbering = restart_numbering(doc, decimal)
    for item in (
        "日常从AI助手输入装备、宝宝、价格或账号问题；系统会按当前账号和证据分析。",
        "更换装备或宝宝后，通过实时更新确认变化；旧资产会生成分配报告，但不会自动执行。",
        "新增攻略或规则资料时，从设置 → AI知识管理中心导入；先查看分类、重复和冲突，再审核候选。",
        "网址资料从“网址”页主动打开并AI阅读；只把确认过的候选加入正式知识上下文。",
    ):
        add_numbered_paragraph(doc, item, usage_numbering)

    path = DESKTOP / "梦幻账号成长投资助手_V1.1增强优化开发测试报告_2026-08-11.docx"
    doc.save(path)
    return path


def build_knowledge_report(final: dict) -> Path:
    doc, bullet, decimal = setup_document("AI知识管理中心报告")
    add_title_block(
        doc,
        "梦幻账号成长投资助手 AI知识管理中心报告",
        "自动分析、分流、去重、冲突检测与AI检索摘要",
        "模块完成，事实数据保持只读保护",
    )
    add_callout(
        doc,
        "核心原则",
        "知识库服务AI Agent，但不能代替账号事实确认。账号事实永远走账号导入/快照确认链路；攻略、规则和经验先生成候选；历史AI方案只进入reference_only参考库。",
        color=GREEN,
        fill="EAF4EE",
    )

    doc.add_heading("1. 自动处理链路", level=1)
    processing_numbering = restart_numbering(doc, decimal)
    for text in (
        "读取TXT、MD、DOC、DOCX、PDF、XLS、XLSX正文，不执行文档内部图片OCR。",
        "判断资料类型：账号事实、攻略、游戏规则、玩家经验或历史AI方案。",
        "自动生成攻略分类、关键词标签、可信等级和面向AI检索的结构化摘要。",
        "计算内容指纹；完全重复只保留一个候选，并累计多来源证据。",
        "检查相同主题的数字主张；不同数值进入待确认冲突，不自动覆盖。",
        "保存来源名称、路径、修改时间、内容Hash、创建时间和处理状态。",
    ):
        add_numbered_paragraph(doc, text, processing_numbering)

    doc.add_heading("2. 分流规则", level=1)
    add_table(
        doc,
        ["资料类型", "识别依据", "保存位置", "AI使用规则"],
        [
            ("账号事实", "角色、门派、人物数字、装备、宝宝、修炼", "账号导入待确认", "只读最新确认事实"),
            ("攻略", "玩法、装备、宝宝、修炼、赚钱、保值", "GUIDE候选", "确认后检索"),
            ("游戏规则", "限制、公式、维护调整、可用武器", "GAME_RULE候选", "审核后才能当规则"),
            ("玩家经验", "实测、心得、复盘", "PUBLIC候选", "低于官方规则优先级"),
            ("历史AI方案", "DeepSeek、分析方案、培养/投资建议", "个人参考库", "reference_only=true"),
        ],
        [1500, 3100, 2100, 2660],
    )

    doc.add_heading("3. 去重与冲突", level=1)
    add_table(
        doc,
        ["场景", "处理结果", "不会发生的行为"],
        [
            ("正文完全相同", "同一候选，duplicate_count增加，来源全部保留", "不会重复增加AI证据权重"),
            ("标题相近且数字相同", "视为同主题证据，等待人工审核", "不会自动判定为最新事实"),
            ("标题相近但数字不同", "生成PENDING数字冲突，显示双方与差异", "不会选择其中一个覆盖"),
            ("历史AI方案互相冲突", "多个reference_only版本并存", "不会影响当前账号事实"),
        ],
        [2050, 4010, 3300],
    )

    doc.add_heading("4. AI检索摘要", level=1)
    add_callout(
        doc,
        "摘要结构",
        "标题、分类、标签、可信等级、来源和正文核心摘要统一保存。AI查询时优先读取已确认、可信等级高且与问题相关的摘要，再按需读取正文，不再每次加载全部资料。",
    )
    for item in (
        "PENDING：只在管理中心可见，不进入正式AI上下文。",
        "CONFIRMED：允许AI检索，仍保留原始来源和审核记录。",
        "REJECTED/OBSOLETE：不参与回答，但保留审计历史。",
        "重复来源：只增加证据来源数量，不重复放大可信度。",
    ):
        add_numbered_paragraph(doc, item, bullet)

    doc.add_heading("5. 事实保护", level=1)
    for item in (
        "知识管理中心没有“写入账号事实”入口。",
        "识别为账号资料时状态为FACT_ROUTED，只提示进入账号确认导入流程。",
        "未经用户确认不能生成账号快照、装备事实、宝宝事实、修炼事实或投资记录。",
        "网页、玩家经验和历史AI方案永远不能覆盖当前确认账号。",
    ):
        add_numbered_paragraph(doc, item, bullet)

    doc.add_heading("6. 验证结果", level=1)
    add_table(
        doc,
        ["测试", "结果", "验证点"],
        [
            ("账号事实分流", "通过", "候选数量不增加，事实库不修改"),
            ("攻略自动分析", "通过", "分类、标签、摘要、可信等级完整"),
            ("完全重复", "通过", "候选保持1条，重复计数增加"),
            ("数字冲突", "通过", "PENDING冲突生成，原候选不覆盖"),
            ("历史AI方案", "通过", "个人参考库，reference_only=true"),
            ("界面可达性", "通过", "分析记录与冲突区可见，无事实写入按钮"),
            ("完整回归", "222项通过", "不破坏既有账号、知识、市场与AI能力"),
        ],
        [2200, 1500, 5660],
    )

    runtime = final["after"]["runtime"]
    doc.add_heading("7. 正式环境当前知识状态", level=1)
    add_table(
        doc,
        ["项目", "数量", "说明"],
        [
            ("已有知识候选", str(runtime.get("knowledge_candidates", 0)), "保留原有审核状态"),
            ("本地资料自动分析记录", str(runtime.get("knowledge_ingestion_analyses", 0)), "本轮未擅自导入用户新资料"),
            ("待确认知识冲突", str(runtime.get("knowledge_conflicts", 0)), "新增资料分析后才产生"),
            ("官方网址资源", str(runtime.get("website_resources", 0)), "S/A可信等级"),
        ],
        [2500, 1300, 5560],
    )
    add_callout(
        doc,
        "当前状态说明",
        "功能已经上线并通过测试，但没有自动扫描并批量写入新的正式知识记录。用户以后从设置 → AI知识管理中心选择资料后，系统才会生成新的分析记录与待审核候选。",
        color=GOLD,
        fill="FFF8E8",
    )

    doc.add_heading("8. 日常使用", level=1)
    usage_numbering = restart_numbering(doc, decimal)
    for item in (
        "打开设置 → AI知识管理中心。",
        "选择一个或多个新增资料，并按来源设置S/A/B/C可信等级。",
        "查看系统识别类型、目标分流、分类、标签、重复和冲突。",
        "账号事实转去账号资料导入确认；攻略/规则/经验审核后再供AI使用。",
        "历史AI方案可保留参考，但不能当作当前账号事实。",
    ):
        add_numbered_paragraph(doc, item, usage_numbering)

    path = DESKTOP / "梦幻账号成长投资助手_AI知识管理中心报告_2026-08-11.docx"
    doc.save(path)
    return path


def main() -> int:
    DESKTOP.mkdir(parents=True, exist_ok=True)
    migration = json.loads(MIGRATION_AUDIT.read_text(encoding="utf-8-sig"))
    final = json.loads(FINAL_AUDIT.read_text(encoding="utf-8-sig"))
    paths = (build_v11_report(migration, final), build_knowledge_report(final))
    for path in paths:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
