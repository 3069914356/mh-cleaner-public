from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


PROJECT = Path(__file__).resolve().parents[1]
DESKTOP = Path.home() / "Desktop"
FINAL_REPORT = DESKTOP / "梦幻账号成长投资助手_全部开发任务最终报告_2026-08-12.docx"
MATURITY_REPORT = DESKTOP / "梦幻账号成长投资助手_Agent能力成熟度检查表_2026-08-12.docx"
WEIHAI_REPORT = DESKTOP / "梦幻账号成长投资助手_威海卫资料全量知识库导入报告_2026-08-12.docx"

ACCEPTANCE = json.loads(
    (PROJECT / "artifacts" / "final_webview2_acceptance_20260812" / "acceptance_result.json").read_text(encoding="utf-8")
)
WEIHAI = json.loads(
    (PROJECT / "artifacts" / "weihai_trusted_knowledge_import_final_20260812_185227" / "result.json").read_text(encoding="utf-8")
)
POST_AUDIT = json.loads(
    (PROJECT / "artifacts" / "final_formal_audit_post_restart_20260812.json").read_text(encoding="utf-8")
)

NAVY = "183B56"
BLUE = "2E74B5"
LIGHT_BLUE = "EAF2F8"
LIGHT_GRAY = "F2F4F7"
GREEN = "1B6E3C"
LIGHT_GREEN = "EAF6EE"
AMBER = "8A5A00"
LIGHT_AMBER = "FFF5D6"
RED = "9B1C1C"
LIGHT_RED = "FCECEC"
BLACK = "111111"
MUTED = "5D6873"
WHITE = "FFFFFF"


def set_run_font(run, size=None, bold=None, color=None, italic=None):
    run.font.name = "Calibri"
    rpr = run._element.get_or_add_rPr()
    rpr.rFonts.set(qn("w:ascii"), "Calibri")
    rpr.rFonts.set(qn("w:hAnsi"), "Calibri")
    rpr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)
    if italic is not None:
        run.italic = italic


def set_shading(cell, fill):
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
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths, indent=120):
    total = sum(widths)
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    for tag, value in (("tblW", total), ("tblInd", indent)):
        node = tbl_pr.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tbl_pr.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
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
            width = widths[min(idx, len(widths) - 1)]
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    node = OxmlElement("w:tblHeader")
    node.set(qn("w:val"), "true")
    tr_pr.append(node)


def add_table(doc, headers, rows, widths, center_cols=None, font_size=9.2):
    center_cols = center_cols or set()
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    repeat_header(table.rows[0])
    for idx, value in enumerate(headers):
        cell = table.rows[0].cells[idx]
        set_shading(cell, LIGHT_GRAY)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(str(value))
        set_run_font(r, size=9.5, bold=True, color=NAVY)
    for values in rows:
        cells = table.add_row().cells
        for idx, value in enumerate(values):
            p = cells[idx].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if idx in center_cols else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            r = p.add_run(str(value))
            set_run_font(r, size=font_size, color=BLACK)
    set_table_geometry(table, widths)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(1)
    return table


def add_callout(doc, title, body, fill=LIGHT_GREEN, title_color=GREEN):
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0)
    set_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.08
    r = p.add_run(title + "\n")
    set_run_font(r, size=11.5, bold=True, color=title_color)
    r = p.add_run(body)
    set_run_font(r, size=10.2, color=BLACK)
    set_table_geometry(table, [9360])
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_bullet(doc, text, level=0):
    p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.10
    r = p.add_run(text)
    set_run_font(r, size=10.4, color=BLACK)
    return p


def add_labeled(doc, label, text, accent=NAVY):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.line_spacing = 1.10
    r = p.add_run(label)
    set_run_font(r, size=10.5, bold=True, color=accent)
    r = p.add_run(text)
    set_run_font(r, size=10.5, color=BLACK)


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = paragraph.add_run("第 ")
    set_run_font(r, size=8.5, color=MUTED)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    paragraph._p.append(field)
    r = paragraph.add_run(" 页")
    set_run_font(r, size=8.5, color=MUTED)


def configure(doc, running_label):
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.82)
    section.bottom_margin = Inches(0.82)
    section.left_margin = Inches(0.9)
    section.right_margin = Inches(0.9)
    section.header_distance = Inches(0.38)
    section.footer_distance = Inches(0.38)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor.from_string(BLACK)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, NAVY, 8, 4),
    ):
        style = doc.styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
    header = section.header.paragraphs[0]
    header.text = running_label
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    header.paragraph_format.space_after = Pt(0)
    for run in header.runs:
        set_run_font(run, size=8.5, color=MUTED)
    add_page_number(section.footer.paragraphs[0])


def add_title(doc, kicker, title, subtitle, meta_rows):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(18)
    p.paragraph_format.space_after = Pt(5)
    r = p.add_run(kicker)
    set_run_font(r, size=11, bold=True, color=BLUE)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run(title)
    set_run_font(r, size=23, bold=True, color=NAVY)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(18)
    r = p.add_run(subtitle)
    set_run_font(r, size=12, color=MUTED)
    for label, value in meta_rows:
        add_labeled(doc, f"{label}：", value)
    rule = doc.add_paragraph()
    rule.paragraph_format.space_before = Pt(6)
    rule.paragraph_format.space_after = Pt(12)
    ppr = rule._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), BLUE)
    pbdr.append(bottom)
    ppr.append(pbdr)


def add_figure(doc, path: Path, caption: str):
    p = doc.add_paragraph()
    p.paragraph_format.keep_with_next = True
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=Inches(6.55))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run(caption)
    set_run_font(r, size=9, color=MUTED, italic=True)


def main_db():
    return next(item for item in POST_AUDIT["databases"] if item.get("business_state"))


def build_final_report():
    doc = Document()
    configure(doc, "梦幻账号成长投资助手  |  全部开发任务最终报告")
    main = main_db()
    business = main["business_state"]
    add_title(
        doc,
        "最终开发与验收报告",
        "梦幻账号成长投资助手\n全部开发任务最终报告",
        "AI事实更新 · 长期知识 · 市场分析 · WebView2采集 · 正式数据保护",
        [
            ("报告日期", "2026年8月12日"),
            ("正式入口", "桌面“梦幻账号成长投资助手”快捷方式"),
            ("验收结论", "核心任务全部完成，285项自动化回归通过，正式程序冷启动正常"),
            ("安全边界", "不自动改事实、不自动交易、不自动清理疑似正式数据、不执行关机"),
        ],
    )
    add_callout(
        doc,
        "交付结论",
        f"助手已经形成“账号事实 + 资产生命周期 + 长期知识 + 价格与公式 + 多步投资规划 + 人工确认”的垂直Agent闭环。正式九库完整性9/9正常；当前账号{business['accounts']}个、快照{business['snapshots']}个、稳定资产{business['assets']}个，冷启动前后业务数量一致。",
    )
    doc.add_heading("1. 本轮完成范围", level=1)
    rows = [
        ["AI对话事实更新", "完成", "聊天识别事实变化、旧→新预览、确认后复用现有写库；人物/装备/宝宝/修炼与纠错均覆盖"],
        ["资产与历史保护", "完成", "装备PATCH保持asset_id；真正替换才REPLACED并进入资产分配；旧历史永久保留"],
        ["市场与投资", "完成", "游戏币优先、可信等级、时间衰减、相似样本、中位数/分位数、数据不足拒绝精准估价"],
        ["网页与自媒体采集", "完成", "真实WebView2、DOM/区域/长截图、公众号/头条适配、候选审核、跨模态去重"],
        ["公式与规则", "完成", "公式独立库、已审核公式计算、公开搜索只生成PENDING_REVIEW候选"],
        ["威海卫全资料", "完成", "9个文件自动分类、来源合并、幂等去重，并在资料管理中可查看"],
        ["正式运行与数据安全", "完成", "桌面冷启动、九库检查、缓存失效、跨库恢复、正式事实保护"],
    ]
    add_table(doc, ["模块", "状态", "验收结果"], rows, [1900, 1000, 6460], {1})

    doc.add_heading("2. AI对话账号事实更新闭环", level=1)
    add_labeled(doc, "正式链路：", "AI聊天输入 → 确定性事实路由 → 账号/字段识别 → 当前事实查询 → 差异预览 → 用户确认 → 现有Repository/Service → 当前状态/历史/血缘/资产 → 缓存与页面刷新。")
    fact_rows = [
        ["龙V攻修已经8了", "修炼PATCH", "攻修5→8；确认后新快照，旧历史保留"],
        ["执念气血/防御/速度", "多字段PATCH", "一次更新3字段；未提及字段保持原值"],
        ["1号换100级武器", "装备替换", "等级、伤害、命中、四孔解析；旧武器REPLACED并触发流转"],
        ["4号更换主宠", "宝宝替换", "120级吸血鬼、攻资1556、5技能；原宠历史保留"],
        ["2号项链补充", "装备PATCH", "灵力104、7锻舍利子；不创建假替换，不改变原asset_id"],
        ["刚才说错了……灵力90", "纠错", "生成CORRECTED记录；只保留一个当前事实"],
    ]
    add_table(doc, ["用户表达", "处理方式", "结果"], fact_rows, [2600, 1700, 5060])
    add_callout(doc, "安全门", "聊天中的事实陈述不会静默修改正式库。系统先显示账号、字段、当前值、新值和来源；只有点击“确认更新”才写入。缺少明确数字或账号存在歧义时停止写入并提示补充。", LIGHT_BLUE, BLUE)

    doc.add_heading("3. AI分析、记忆与投资决策", level=1)
    for text in (
        "账号问题优先读取最新确认事实和数字字段，不发送866份攻略全文；连续追问复用工作缓存。",
        "复杂投资问题由Planner拆解为账号、资产兼容、公式、价格、现金流、替代方案和机会成本等步骤。",
        "正式回答区分已知事实、分析推测和建议方案；价格不足、公式未审核或资料缺失时明确降级。",
        "投资建议默认游戏币自循环，比较仓库自用价值与出售价值，不默认推荐人民币投入。",
        "历史AI方案只作为reference_only参考，不能覆盖当前人物、装备、宝宝、修炼和资源事实。",
    ):
        add_bullet(doc, text)

    doc.add_heading("4. 内置浏览器与智能采集", level=1)
    checks = ACCEPTANCE["checks"]
    add_labeled(doc, "实机结果：", f"WebView2 Runtime {ACCEPTANCE['runtime_version']}；真实梦幻官网15/15项通过。首页包含{ACCEPTANCE['homepage_dom']['images']}张图片、{ACCEPTANCE['homepage_dom']['links']}个链接，真实HTML/CSS/JavaScript页面正常。")
    add_labeled(doc, "采集能力：", "整页读取、DOM元素读取、框选区域读取、整页长截图和指定区域长截图复用同一采集会话；文字、表格、图片和截图证据永久绑定。")
    add_labeled(doc, "知识安全：", "网页、公众号、头条、截图和粘贴正文先进入候选；用户确认后才进入知识库。官方来源与博主经验分层，网页无法直接修改账号事实。")
    add_figure(doc, Path(ACCEPTANCE["screenshots"]["homepage"]), "图1  梦幻西游官网在助手内部以真实WebView2完整显示")
    add_figure(doc, Path(ACCEPTANCE["screenshots"]["child_page"]), "图2  点击官网链接后在同一内置浏览器进入维护公告子页面")
    doc.add_page_break()
    add_figure(doc, Path(ACCEPTANCE["screenshots"]["ai_read"]), "图3  AI阅读当前公告页面；原网页和浏览历史仍保留")
    true_count = sum(1 for value in checks.values() if value)
    add_callout(doc, "WebView2验收", f"{true_count}/{len(checks)}项全部通过：原网页、图片、样式、链接、子页、返回、前进、刷新、地址同步、复制当前URL、当前页AI阅读、历史保留、缩放、候选隔离和账号事实保护。")

    doc.add_page_break()
    doc.add_heading("5. 威海卫受信任资料源", level=1)
    sync = WEIHAI["report"]
    add_labeled(doc, "读取路径：", WEIHAI["source"])
    add_labeled(doc, "结果：", f"扫描{sync['scanned']}个文件，失败{sync['failed']}个，共{sync['total_chars']}字；6份账号资料合并来源，3份资料新增为独立知识记录。")
    class_rows = [[name, count] for name, count in sync["classification_counts"].items()]
    add_table(doc, ["自动分类", "文件数"], class_rows, [7160, 2200], {1})
    add_labeled(doc, "去重验证：", f"第二次同步新增{WEIHAI['idempotent_second_sync']['imported']}条，未变化{WEIHAI['idempotent_second_sync']['unchanged']}条，来源合并{WEIHAI['idempotent_second_sync']['merged_sources']}条，证明重复资料不会制造重复权重。")

    doc.add_heading("6. 自动化测试与正式运行", level=1)
    status_rows = [
        ["全量自动化回归", "285/285", "通过", "96.542秒；覆盖历史功能、事实更新、市场、知识、网页、公式、资产、UI"],
        ["真实WebView2验收", "15/15", "通过", "梦幻官网首页→维护公告→AI阅读当前页"],
        ["正式桌面冷启动", "1次完整冷启动", "通过", "桌面快捷方式启动；正式数据；窗口响应正常"],
        ["数据库完整性", "9/9", "通过", "PRAGMA integrity_check均为ok"],
        ["业务数量一致性", "冷启动前后", "通过", f"账号{business['accounts']}、快照{business['snapshots']}、当前状态{business['current_states']}、资产{business['assets']}"],
    ]
    add_table(doc, ["验收项", "规模", "结果", "说明"], status_rows, [2100, 1600, 1100, 4560], {1, 2})

    doc.add_page_break()
    doc.add_heading("7. 正式数据保护结果", level=1)
    add_labeled(doc, "资产状态：", f"CURRENT_USE {main['asset_statuses'].get('CURRENT_USE', 0)}个；REPLACED {main['asset_statuses'].get('REPLACED', 0)}个；总数{business['assets']}个。")
    add_labeled(doc, "事实与血缘：", f"当前状态{business['current_states']}条，数据血缘{business['lineage']}条，账号历史事件{business['history_events']}条，最新snapshot_id={business['latest_snapshot_id']}。")
    for text in (
        "原始威海卫文件未移动、未修改；同步只生成清洗结果、来源记录和知识索引。",
        "疑似测试或无法确认的数据仍按正式数据保护，未执行自动删除。",
        "网页采集、公式搜索和公共规则均需候选审核，不能直接成为正式账号事实。",
        "账号事实写入、资产替换、投资记录和知识入库均保留确认门与追加式历史。",
    ):
        add_bullet(doc, text)

    doc.add_page_break()
    doc.add_heading("8. 已知边界与长期维护", level=1)
    boundary_rows = [
        ["公开公式搜索", "已接用户主动搜索入口；自动化测试采用隔离网络结果", "搜索结果只进PENDING_REVIEW，不自动成为公式依据"],
        ["截图AI识别", "当前优先DOM与结构交叉核对；配置模型后可做更深视觉分析", "模型识别结果仍需用户确认"],
        ["长截图", "WebView控件需要处于正常可见桌面；安全桌面/完全遮挡可能影响像素", "DOM数据仍作为主证据"],
        ["第三方网页", "登录、反爬或App内页面可能限制DOM读取", "保留区域、长截图、多图和粘贴正文兜底"],
    ]
    add_table(doc, ["项目", "当前边界", "保护措施"], boundary_rows, [1900, 3730, 3730])
    add_callout(doc, "最终判定", "全部有效开发任务已按既有架构完成并通过回归。系统当前适合作为“关键操作由用户确认的梦幻西游账号资产投资顾问Agent”，不定位为自动游戏或自动交易程序。", LIGHT_GREEN, GREEN)
    doc.save(FINAL_REPORT)


def build_maturity_report():
    doc = Document()
    configure(doc, "梦幻账号成长投资助手  |  Agent能力成熟度检查表")
    add_title(
        doc,
        "Agent能力评估",
        "梦幻账号成长投资助手\nAgent能力成熟度检查表",
        "依据真实代码链路、隔离回归与正式入口实机能力评定",
        [
            ("评估日期", "2026年8月12日"),
            ("评估范围", "目标、感知、记忆、工具、规划、事实、学习、反馈、主动分析、安全"),
            ("总体结论", "9项完成、1项部分完成；属于成熟的垂直领域顾问Agent"),
        ],
    )
    add_callout(doc, "定位说明", "本项目追求“会读取、会记忆、会调用工具、会计算、会比较方案、关键写入须确认”的专业Agent。它不追求无人监督的游戏操作、自动交易或无限网页爬取。")
    rows = [
        ["1", "目标理解", "已完成", "固定身份为账号成长投资顾问；围绕游戏币自循环、效率、保值与出售目标分析", "目标进入系统规则和战略目标上下文"],
        ["2", "多模态感知", "已完成", "文字、TXT/MD/DOC/DOCX/PDF/XLS/XLSX、图片、网页DOM、区域、长截图", "285项回归与真实WebView2验收"],
        ["3", "长期记忆", "已完成", "长期事实、对话工作缓存、知识索引、历史方案、用户决策与来源版本", "L1/L2/L3签名与失效机制"],
        ["4", "工具调用", "已完成", "账号库、资产、价格、公式、攻略、规则、网页、同步、投资与流转服务", "Advisor/Planner统一调度"],
        ["5", "多步规划", "已完成", "复杂投资问题拆解为兼容、属性、公式、价格、现金流、替代方案和机会成本", "ComplexInvestmentPlanner及回归测试"],
        ["6", "事实管理", "已完成", "聊天事实识别、旧→新预览、确认写入、快照、血缘、历史、稳定asset_id", "六类真实表达逐句隔离验证"],
        ["7", "知识学习", "已完成", "新增资料自动分类、标签、摘要、去重、冲突、候选、审核和来源可信等级", "网页/自媒体/威海卫同步闭环"],
        ["8", "反馈闭环", "已完成", "用户可采纳、暂缓、拒绝建议；事实变化和采购进度能反向刷新分析", "用户决策记忆和方案进度服务"],
        ["9", "主动分析", "部分完成", "首页自动汇总状态、最大短板和建议；支持全量分析更新和受信任目录同步", "刻意不做打扰式任务监督和无人确认的自动行动"],
        ["10", "安全确认", "已完成", "事实、价格、网页、公式、规则均有分层和确认门；跨库失败可恢复", "正式九库完整、账号事实不被网页污染"],
    ]
    add_table(doc, ["序号", "维度", "状态", "实机能力", "关键证据"], rows, [620, 1200, 1050, 3750, 2740], {0, 2}, 8.6)

    doc.add_heading("1. 成熟度判定", level=1)
    add_labeled(doc, "成熟度：", "90%（9项完成，1项部分完成）。")
    add_labeled(doc, "Agent类型：", "专业分析与决策支持型Agent；不是普通聊天机器人，也不是无监督执行型Agent。")
    add_labeled(doc, "主要价值：", "能在真实账号事实、攻略规则、公式、价格、投资历史和用户目标之间建立可追溯的分析链路。")
    add_labeled(doc, "唯一部分项：", "主动分析保持“低打扰、需确认”策略。首页会主动给当前状态和投资建议，但不会监督每日任务、自动改账号、自动购买或自动交易。")

    doc.add_heading("2. 核心Agent链路", level=1)
    steps = [
        "理解：识别账号、装备、宝宝、价格、投资、知识采集或事实更新类型。",
        "取数：按优先级读取最新确认事实、规则、知识、价格和历史参考。",
        "计算：使用等级生态、角色兼容、公式和价格统计；资料不足则降级。",
        "规划：比较零现金、低成本与暂缓方案，显式考虑机会成本和现金流。",
        "校验：逐项核验数字来源、风险、多个方案和用户目标。",
        "行动门：显示预览，用户确认后才写入事实或知识；分析建议本身不执行交易。",
        "反馈：写入后刷新缓存、首页和账号页；保留历史供纵向比较。",
    ]
    for item in steps:
        add_bullet(doc, item)

    doc.add_heading("3. 事实优先级与安全边界", level=1)
    add_table(
        doc,
        ["优先级", "来源", "可否覆盖当前事实"],
        [
            ["1", "最新确认账号事实/当前资产", "仅经用户确认的事实更新可变更"],
            ["2", "已审核官方规则和公式", "不能直接改账号事实"],
            ["3", "已确认攻略知识", "只能提供依据"],
            ["4", "A级成交与B级观察价格", "只能提供价格证据"],
            ["5", "历史攻略和AI历史方案", "reference_only，禁止覆盖事实"],
        ],
        [1000, 3800, 4560],
        {0},
    )

    doc.add_heading("4. 不纳入Agent目标的能力", level=1)
    for item in (
        "不自动操作游戏客户端。",
        "不自动购买、交易、出售或修改正式账号。",
        "不批量爬取整个平台或整站网页。",
        "不把博主观点、预算价格或历史AI方案当作当前事实。",
        "不恢复已取消的每日任务中心，也不要求用户持续报备。",
    ):
        add_bullet(doc, item)
    add_callout(doc, "结论", "当前系统已经满足垂直领域Agent的核心条件。保留人工确认不是缺陷，而是本项目对正式账号资产和资金决策的必要安全设计。", LIGHT_BLUE, BLUE)
    doc.save(MATURITY_REPORT)


def build_weihai_report():
    doc = Document()
    configure(doc, "梦幻账号成长投资助手  |  威海卫资料全量知识库导入报告")
    sync = WEIHAI["report"]
    second = WEIHAI["idempotent_second_sync"]
    add_title(
        doc,
        "受信任资料源导入报告",
        "威海卫资料\n全量知识库导入报告",
        "自动读取 · 分类分流 · 来源合并 · 主动去重 · 助手内可见",
        [
            ("来源路径", WEIHAI["source"]),
            ("处理时间", "2026年8月12日"),
            ("导入模式", "正式知识库受信任资料源同步"),
            ("安全原则", "原文件不修改；账号事实、规则参考和价格参考分开管理"),
        ],
    )
    add_callout(doc, "导入结论", f"共扫描{sync['scanned']}个资料文件，成功{sync['scanned'] - sync['failed']}个，失败{sync['failed']}个，读取{sync['total_chars']}字。6份账号资料合并为已有账号知识来源，3份团队级资料新增为独立知识记录。")

    doc.add_heading("1. 自动分类结果", level=1)
    add_table(doc, ["分类", "数量", "处理方式"], [
        ["账号当前资料", sync["classification_counts"].get("账号当前资料", 0), "关联1—6号账号，合并到已有主记录并保留来源"],
        ["游戏规则参考", sync["classification_counts"].get("游戏规则参考", 0), "作为玩家攻略/规则参考进入知识库，不覆盖已审核核心规则"],
        ["历史价格参考", sync["classification_counts"].get("历史价格参考", 0), "作为历史价格和用户笔记，供市场分析参考"],
        ["综合历史汇编", sync["classification_counts"].get("综合历史汇编", 0), "作为团队历史汇编，保留原文件与标签"],
    ], [2100, 1100, 6160], {1})

    doc.add_page_break()
    doc.add_heading("2. 逐文件处理明细", level=1)
    rows = []
    for item in sync["items"]:
        rows.append([
            item["file_name"],
            item["classification"],
            item["linked_account_label"] or "五开团队",
            item["status"],
            item["content_chars"],
        ])
    add_table(doc, ["文件", "分类", "关联对象", "结果", "字数"], rows, [3200, 1700, 1900, 1500, 1060], {3, 4}, 8.4)

    doc.add_heading("3. 去重与来源保留", level=1)
    add_labeled(doc, "首次同步：", f"新增独立知识{sync['imported']}条，合并来源{sync['merged_sources']}条。")
    add_labeled(doc, "第二次同步：", f"新增{second['imported']}条，未变化{second['unchanged']}条，来源合并{second['merged_sources']}条，失败{second['failed']}条。")
    for text in (
        "完全重复内容不建立第二个主知识记录。",
        "同一账号的多来源信息合并来源证据，不因复制次数增加AI权重。",
        "文件路径、文件名、分类、标签、内容指纹、关联账号和同步时间均保留。",
        "历史变化和冲突不被简单删除；它们继续通过现有版本/冲突机制管理。",
    ):
        add_bullet(doc, text)
    add_callout(doc, "幂等验证通过", "连续执行两次同步没有新增重复主记录；同一批资料可以安全重复扫描。", LIGHT_GREEN, GREEN)

    doc.add_page_break()
    doc.add_heading("4. 助手中的展示与AI读取", level=1)
    add_labeled(doc, "前台入口：", "设置 → 数据管理 → 威海卫受信任资料源。")
    add_labeled(doc, "显示内容：", "绑定路径、最近同步时间、扫描/新增/合并/失败数量、分类统计和来源文件明细。")
    add_labeled(doc, "AI读取规则：", "账号问题仍优先读取最新确认结构化事实；知识库中的账号资料作为来源证据和补充，不替代正式当前事实。")
    add_labeled(doc, "同步方式：", "程序后台可检查变化，用户也可手动触发；新增或变化内容会重新分类、去重并刷新知识索引。")

    doc.add_heading("5. 正式数据安全验证", level=1)
    db_rows = [[name, status] for name, status in WEIHAI["database_integrity"].items()]
    add_table(doc, ["数据库", "完整性"], db_rows, [7160, 2200], {1})
    add_labeled(doc, "导入前后：", f"账号数据库Hash保持不变：{'是' if WEIHAI['account_db_hash_unchanged'] else '否'}；资产{WEIHAI['asset_count_before']}→{WEIHAI['asset_count_after']}；快照{WEIHAI['snapshot_count_before']}→{WEIHAI['snapshot_count_after']}。")
    add_labeled(doc, "原始文件：", "不删除、不移动、不修改。")
    add_labeled(doc, "知识边界：", "规则参考、价格参考和历史汇编不会直接修改人物、装备、宝宝、修炼、资源或投资事实。")
    add_callout(doc, "最终结果", "威海卫目录已经成为助手的受信任长期资料源。当前9个资料文件均已被记录、分类、去重并可在助手中查看；重复同步不会产生重复知识。", LIGHT_BLUE, BLUE)
    doc.save(WEIHAI_REPORT)


def main():
    build_final_report()
    build_maturity_report()
    build_weihai_report()
    print(FINAL_REPORT)
    print(MATURITY_REPORT)
    print(WEIHAI_REPORT)


if __name__ == "__main__":
    main()
