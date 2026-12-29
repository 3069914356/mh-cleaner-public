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


ROOT = Path(__file__).resolve().parents[1]
AUDIT = json.loads((ROOT / "reports/账号培养建议专项审计_正式只读结果.json").read_text(encoding="utf-8"))
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_账号培养建议功能专项自查与条件补全报告.docx"

NAVY = "17365D"
BLUE = "2E74B5"
PALE_BLUE = "E8EEF5"
PALE_GREEN = "EAF4EA"
PALE_GOLD = "FFF4CE"
PALE_RED = "FDECEC"
GRAY = "5B6570"
WHITE = "FFFFFF"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_width(cell, dxa: int) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(dxa))
    tc_w.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths: list[int]) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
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
            set_cell_width(cell, widths[index])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            tc_pr = cell._tc.get_or_add_tcPr()
            mar = tc_pr.find(qn("w:tcMar"))
            if mar is None:
                mar = OxmlElement("w:tcMar")
                tc_pr.append(mar)
            for edge, value in (("top", 80), ("bottom", 80), ("start", 120), ("end", 120)):
                elem = mar.find(qn(f"w:{edge}"))
                if elem is None:
                    elem = OxmlElement(f"w:{edge}")
                    mar.append(elem)
                elem.set(qn("w:w"), str(value))
                elem.set(qn("w:type"), "dxa")


def mark_header_row(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    marker = tr_pr.find(qn("w:tblHeader"))
    if marker is None:
        marker = OxmlElement("w:tblHeader")
        tr_pr.append(marker)
    marker.set(qn("w:val"), "true")


def style_run(run, size=11, bold=False, color=None, italic=False) -> None:
    run.font.name = "Microsoft YaHei UI"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def add_para(doc, text="", *, bold=False, color=None, size=10.5, after=6, align=None, style=None):
    p = doc.add_paragraph(style=style)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.1
    if align is not None:
        p.alignment = align
    style_run(p.add_run(text), size=size, bold=bold, color=color)
    return p


def add_bullet(doc, text: str, level=0) -> None:
    p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.1
    style_run(p.add_run(text), size=10.5)


def add_callout(doc, title: str, body: str, fill=PALE_BLUE, color=NAVY) -> None:
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [9360])
    cell = table.cell(0, 0)
    mark_header_row(table.rows[0])
    set_cell_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    style_run(p.add_run(title + "\n"), size=11, bold=True, color=color)
    style_run(p.add_run(body), size=10.5, color="222222")
    add_para(doc, "", after=2)


def add_status_table(doc, rows: list[tuple[str, str, str]]) -> None:
    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    headers = ("能力", "审计状态", "结论")
    mark_header_row(table.rows[0])
    for index, value in enumerate(headers):
        set_cell_shading(table.rows[0].cells[index], PALE_BLUE)
        p = table.rows[0].cells[index].paragraphs[0]
        style_run(p.add_run(value), size=10, bold=True, color=NAVY)
    for name, status, result in rows:
        cells = table.add_row().cells
        for index, value in enumerate((name, status, result)):
            p = cells[index].paragraphs[0]
            style_run(p.add_run(value), size=9.5, bold=(index == 1), color=("1F6D42" if status == "COMPLETE" else "9A6700" if status == "PARTIAL" else None))
    set_table_geometry(table, [2200, 1300, 5860])


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.8)
    section.bottom_margin = Inches(0.8)
    section.left_margin = Inches(0.85)
    section.right_margin = Inches(0.85)
    section.header_distance = Inches(0.35)
    section.footer_distance = Inches(0.35)
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei UI"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1
    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 14, 7),
        ("Heading 2", 13, BLUE, 10, 5),
        ("Heading 3", 11.5, NAVY, 7, 4),
    ):
        style = doc.styles[name]
        style.font.name = "Microsoft YaHei UI"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor.from_string(color)
        style.font.bold = True
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    style_run(header.add_run("梦幻账号成长投资助手｜专项审计报告"), size=8.5, color=GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    style_run(footer.add_run("账号培养建议功能专项自查与条件补全｜2026-08-13"), size=8, color=GRAY)


def h(doc, level: int, text: str) -> None:
    doc.add_heading(text, level=level)


def build() -> Path:
    doc = Document()
    configure_document(doc)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(6)
    style_run(p.add_run("专项审计报告"), size=10, bold=True, color=BLUE)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    style_run(p.add_run("梦幻账号成长投资助手"), size=24, bold=True, color=NAVY)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(15)
    style_run(p.add_run("账号培养建议功能专项自查与条件补全"), size=16, bold=True, color=BLUE)
    add_para(doc, "审计日期：2026-08-13｜数据环境：正式数据只读一致副本｜结论状态：PARTIAL → 条件补全后 COMPLETE", color=GRAY, size=9.5, after=14)
    add_callout(
        doc,
        "结论先行",
        "当前正式版原本已经具备团队分析路由、当前事实读取、109等级生态、攻略检索、Planner与安全校验，"
        "不是功能缺失；但团队培养建议和逐号培养建议没有形成稳定、可见、可刷新的专用卡片，旧修炼提示也过于粗糙。"
        "本次未新建数据库或第二套分析系统，只在现有 DailyDecisionService 与现有页面完成连接、细化和刷新补全。",
        fill=PALE_GREEN,
        color="1F6D42",
    )

    h(doc, 1, "1. 审计范围与方法")
    add_para(doc, "本轮实际检查当前代码、9个正式数据库、首页、账号页、AI助手路由、结构化账号API、等级生态库、知识检索、Planner、缓存失效路径和自动化测试。")
    for text in (
        "正式账号事实只读：先对正式9库执行完整性和哈希记录，再使用SQLite一致副本运行建议分析。",
        "隔离测试：覆盖1至6号、5号辅助排除、装备7部位、宝宝、人物修炼、宝宝修炼、资料缺失和7个指定问题路由。",
        "界面检查：验证首页只显示团队摘要，账号页显示逐号详细建议，AI助手继续承担动态解释和机会成本比较。",
        "回归测试：完整运行304项测试；未新增任务中心、打卡、已完成/进行中等每日任务功能。",
    ):
        add_bullet(doc, text)

    h(doc, 1, "2. 审计状态总表")
    add_status_table(doc, [
        ("五开整体分析入口", "COMPLETE", "TEAM_ANALYSIS会读取1、2、3、4、6号当前事实并排除5号战斗分析。"),
        ("109等级生态与攻略", "COMPLETE", "93条已确认109结构化攻略可检索；明确禁止把109自动推为110/120。"),
        ("Planner与500万机会成本", "COMPLETE", "限定游戏币预算的问题路由到INVESTMENT并强制多方案比较。"),
        ("首页团队培养建议", "PARTIAL→COMPLETE", "新增五开整体培养建议卡、重新分析、逐号详情和查看依据。"),
        ("账号页逐号培养建议", "PARTIAL→COMPLETE", "新增本号培养建议卡，覆盖装备、宝宝、修炼、缺失、预算与可信等级。"),
        ("装备建议细度", "PARTIAL→COMPLETE", "统一覆盖武器、头盔/发钗、项链、衣服、腰带、鞋子、灵饰；无数字不猜区间。"),
        ("宝宝与宝宝修炼", "PARTIAL→COMPLETE", "有多少显示多少；缺成长、资质、技能或宠装时仅限制相关结论。"),
        ("更新后的缓存刷新", "PARTIAL→COMPLETE", "AI对话确认和独立实时更新均清理AI三级缓存、UI缓存并刷新首页/账号页。"),
        ("重复实现检查", "COMPLETE", "没有新建第二套Service或业务表；复用现有V1分析链路。"),
    ])

    h(doc, 1, "3. 现有能力与代码落点")
    for title, body in (
        ("问题路由", "architecture_v1.py 的 QueryRouter：五开、整体情况、当前阶段、最大短板、逐个账号、继续停109/考虑129等进入 TEAM_ANALYSIS；500万游戏币优先级问题进入 INVESTMENT + Planner。"),
        ("结构化当前事实", "advisor_chat.py 的 AdvisorChatService 在ACCOUNT、TEAM_ANALYSIS、INVESTMENT前调用 StructuredAccountAPI.get_team_bundle()，读取当前账号、人物、装备、宝宝、修炼、资源和快照。"),
        ("等级生态", "level_strategy.py 的 LevelStrategyRepository：只读取同成熟等级和CONFIRMED攻略；无同等级依据时限制培养路线。"),
        ("团队/逐号建议", "daily_decision.py 的 DailyDecisionService：本次在原服务内增加 team_growth_advice 与 account_growth_advice，没有新增数据库。"),
        ("首页与账号页", "app.py：首页增加“五开整体培养建议”；账号全景页增加“本号培养建议”，并提供继续问AI和查看依据。"),
        ("刷新", "advisor_chat.py、app.py、realtime_update_ui.py：确认事实后失效L1/L2/L3缓存、首页缓存、账号全景缓存，并触发重新读取。"),
    ):
        h(doc, 2, title)
        add_para(doc, body)

    h(doc, 1, "4. 首页、账号页与AI助手的正确分工")
    h(doc, 2, "首页：五开整体培养建议")
    add_para(doc, "首页只保留团队级摘要，不堆叠每件装备和每只宝宝的全部数字。")
    for text in (
        "当前整体阶段与109目标生态；",
        "是否继续停109，以及为什么当前不具备转129依据；",
        "当前最大短板、全队最高优先3项提升方向；",
        "游戏币现金流、数据健康度、最近分析时间和是否需要重新分析；",
        "重新分析、查看逐号详情、查看依据。",
    ):
        add_bullet(doc, text)
    h(doc, 2, "账号页：本号培养建议")
    for text in (
        "当前定位、培养阶段、优势、具体短板；",
        "7个装备部位的当前数字、宝石、符石、开孔、特技、套装、问题和属性方向；",
        "当前宝宝、用途、成长/资质/技能/宠装与缺失字段；",
        "人物和宝宝修炼的当前值、阶段目标、优先级与成本边界；",
        "游戏币预算、资金来源、替代方案、可信等级、更新时间和依据。",
    ):
        add_bullet(doc, text)
    h(doc, 2, "AI助手：动态解释与比较")
    add_para(doc, "AI助手继续负责“为什么先提升这个”“目标装备应找什么数字”“500万点修/换装备/买宝宝怎么比较”等动态问题。建议卡是长期可见的状态与方向，不是任务中心。")
    add_callout(doc, "明确不放首页", "每件装备全部字段、每只宝宝全部资质、几十条采购明细、今日任务、进行中、已完成、历史任务、打卡报备。", fill=PALE_GOLD, color="7A5A00")

    h(doc, 1, "5. 正式威海卫数据的实际结果")
    team = AUDIT["team"]
    add_callout(doc, "团队结论", AUDIT["team_display"], fill=PALE_BLUE, color=NAVY)
    add_para(doc, "关键事实：参战账号为1、2、3、4、6号；5号是辅助/摆摊账号。当前确认等级中2号为110级、4号为114级，因此系统写为“109目标生态中的过渡等级”，而不是把110或120推荐成培养路线。")
    table = doc.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    for i, value in enumerate(("号位", "角色", "定位", "阶段", "当前优先", "可信等级")):
        set_cell_shading(table.rows[0].cells[i], PALE_BLUE)
        style_run(table.rows[0].cells[i].paragraphs[0].add_run(value), size=9, bold=True, color=NAVY)
    mark_header_row(table.rows[0])
    for slot in ("1", "2", "3", "4", "5", "6"):
        item = AUDIT["accounts"][slot]
        position = next((line.split("：",1)[1] for line in item["display"].splitlines() if line.startswith("当前定位：")), "未记录")
        values = (slot, item["character_name"], position, item["stage"], item["priority"], item["confidence"])
        cells = table.add_row().cells
        for index, value in enumerate(values):
            style_run(cells[index].paragraphs[0].add_run(str(value)), size=8.5)
        if item["auxiliary"]:
            for cell in cells:
                set_cell_shading(cell, PALE_GOLD)
    set_table_geometry(table, [600, 1450, 1550, 1550, 3310, 900])

    h(doc, 1, "6. 逐号培养建议要点")
    for slot in ("1", "2", "3", "4", "5", "6"):
        item = AUDIT["accounts"][slot]
        h(doc, 2, f"{slot}号 {item['character_name']}")
        lines = item["display"].splitlines()
        for prefix in ("当前定位：", "当前培养阶段：", "当前优势：", "当前最大短板：", "建议优先级：", "游戏币预算与资金来源：", "可信等级："):
            match = next((line for line in lines if line.startswith(prefix)), None)
            if match:
                add_bullet(doc, match)
        if item["auxiliary"]:
            add_para(doc, "只分析摆摊、库存、历史价格、出货和资产变现；不生成战斗装备、宝宝或修炼要求。", color="7A5A00", bold=True)
        else:
            add_para(doc, "账号页将显示7个装备部位、宝宝、人物/宝宝修炼和具体缺失字段。目标数字或价格不足时显示“待确认/不猜区间”，不会把资料缺失说成必须购买。", color=GRAY, size=9.5)

    h(doc, 1, "7. 7个专项问题验收")
    route_rows = AUDIT["questions"]
    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    for i, value in enumerate(("测试问题", "路由", "验收结论")):
        set_cell_shading(table.rows[0].cells[i], PALE_BLUE)
        style_run(table.rows[0].cells[i].paragraphs[0].add_run(value), size=9.5, bold=True, color=NAVY)
    mark_header_row(table.rows[0])
    conclusions = (
        "读取五个参战账号，输出阶段、最大短板和团队方向。",
        "逐号给出7部位属性方向；无数字不猜目标区间。",
        "逐号给出攻/法/血耐用途方向；缺成长资质技能时列缺失。",
        "显示当前修炼与阶段线；例如2号攻修5→8。",
        "继续109；当前没有支持转129的完整条件，不推荐110/120路线。",
        "进入投资Planner，比较点修/装备/宝宝和现金流机会成本。",
        "已有多少回答多少，缺失字段单列，不整份拒绝。",
    )
    for item, conclusion in zip(route_rows, conclusions):
        cells = table.add_row().cells
        values = (item["question"], item["primary_type"] + (" + Planner" if item.get("planner_required") else ""), conclusion)
        for i, value in enumerate(values):
            style_run(cells[i].paragraphs[0].add_run(value), size=8.5)
    set_table_geometry(table, [3850, 1600, 3910])

    h(doc, 1, "8. 资料不足、攻略范围与可信等级")
    for title, body in (
        ("已有信息", "保留并显示当前已确认装备数字、宝宝数字、修炼值、角色定位和来源快照。"),
        ("可以确定的建议", "只对有事实和已审核攻略支持的部分给方向；如当前修炼5可给阶段核对线8。"),
        ("尚缺资料", "按账号、部位、字段列出，例如气血、防御、速度、宠装、宝宝成长或宝宝修炼。"),
        ("暂不能确定", "目标价格、目标属性区间、实际收益、回本周期等缺依据内容仅标待确认。"),
        ("攻略适用范围", "攻略标准只作为109任务生态的内部核对线，不写成所有账号必须达到的绝对命令。"),
        ("可信等级", "A级=事实+已审核规则/公式+足够价格；B级=事实+已审核攻略但价格/数字不足；C级=方向性攻略；待确认=关键数据不足或冲突。"),
    ):
        h(doc, 2, title)
        add_para(doc, body)

    h(doc, 1, "9. 本次最小补开发清单")
    for text in (
        "扩充现有TEAM_ANALYSIS触发词，并把限定游戏币预算的优先级问题送入现有Planner。",
        "在现有DailyDecisionService中增加团队摘要和逐号建议，不新建业务表或第二个分析服务。",
        "装备建议补到7个部位；显示当前数字、宝石、符石、开孔、特技/套装、属性方向和暂缓/继续使用。",
        "修炼目标改为分段核对线：低于8先到8，8至9先到10，10至12每次只推进1级并复评。",
        "首页增加“五开整体培养建议”卡；账号页增加“本号培养建议”卡与查看依据。",
        "独立实时更新确认后补齐AI三级缓存、首页缓存和账号页缓存失效与刷新。",
        "没有新增今日任务、进行中、已完成、历史任务或打卡报备。",
    ):
        add_bullet(doc, text)

    h(doc, 1, "10. 测试、数据安全与异常")
    add_status_table(doc, [
        ("专项自动化测试", "COMPLETE", "5/5通过：团队卡、逐号卡、5号排除、阶段修炼、7问题路由。"),
        ("相关回归", "COMPLETE", "30/30通过：Advisor、V0.8.3/V0.8.4、UI第一屏。"),
        ("完整回归", "COMPLETE", "304/304通过，用时约95秒。"),
        ("正式数据库", "COMPLETE", "9/9 PRAGMA integrity_check=ok；分析前后文件哈希与内容哈希均一致。"),
        ("正式事实写入", "COMPLETE", "0条；未修改人物、装备、宝宝、修炼、投资、价格、asset_id或快照。"),
    ])
    add_callout(doc, "异常与处理", "完整回归第一次暴露旧测试桩兼容和账号第一屏高度问题；已经分别通过可选等级生态仓库和卡片下移解决。SQLite文件级元数据变化风险则通过只读一致副本审计彻底隔离。", fill=PALE_GOLD, color="7A5A00")

    h(doc, 1, "11. 下一步真实界面验收方法")
    steps = (
        "从桌面正式入口启动助手，确认顶部为“正式数据”。",
        "打开首页，查看“五开整体培养建议”：阶段、继续109、最大短板、三项方向、现金流、健康度和分析时间必须可见。",
        "点击“查看逐号详情”，切换1、2、3、4、5、6号；每个账号应看到“本号培养建议”。",
        "确认5号只显示摆摊、库存、价格和变现，不出现战斗培养要求。",
        "点击2号，确认人物攻修显示当前5、阶段目标8；检查装备7部位和缺失字段。",
        "点击“继续问AI”，依次输入7个专项问题，回答应引用snapshot_id与document_id；无依据数字不得出现。",
        "通过AI对话或实时更新确认一个隔离测试字段后，返回首页和账号页，确认建议重新读取最新事实。正式验收前先备份。",
    )
    for index, text in enumerate(steps, 1):
        p = doc.add_paragraph(style="List Number")
        p.paragraph_format.space_after = Pt(5)
        style_run(p.add_run(text), size=10.5)

    h(doc, 1, "12. 最终判定")
    add_callout(
        doc,
        "最终状态：COMPLETE（在原V1架构内条件补全）",
        "系统现在能以最新确认账号事实、已审核109攻略、角色定位、装备、宝宝、修炼与零人民币游戏币循环原则，"
        "生成团队摘要和逐号培养建议。它不会把5号当战斗号，不会推荐110/120路线，不会因部分缺失整份拒绝，"
        "也不会恢复任务中心。本阶段按用户要求到此暂停。",
        fill=PALE_GREEN,
        color="1F6D42",
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
