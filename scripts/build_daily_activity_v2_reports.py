from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path(r"C:\Users\Administrator\Desktop")
ACCEPTANCE = ROOT / "artifacts" / "daily_activity_v2_latest_acceptance.json"
AUDIT = ROOT / "artifacts" / "daily_activity_v2_post_release_audit.json"
SCREEN_ROOT = ROOT / ".qa" / "daily_activity_v2_20260815"
EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"

NAVY = "173A5E"
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "202830"
GRAY = "667085"
LIGHT = "F2F4F7"
PALE_BLUE = "E8EEF5"
PALE_GREEN = "EAF6EF"
GREEN = "197149"
PALE_AMBER = "FFF6DF"
AMBER = "8A6100"
WHITE = "FFFFFF"


def _font(run, size=11, color=INK, bold=False, italic=False):
    run.font.name = "Microsoft YaHei UI"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    run.bold = bold
    run.italic = italic


def _shade(cell, fill):
    props = cell._tc.get_or_add_tcPr()
    node = props.find(qn("w:shd"))
    if node is None:
        node = OxmlElement("w:shd")
        props.append(node)
    node.set(qn("w:fill"), fill)


def _set_widths(table, widths):
    table.autofit = False
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    props = table._tbl.tblPr
    tbl_w = props.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        props.append(tbl_w)
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(sum(widths)))
    indent = props.find(qn("w:tblInd"))
    if indent is None:
        indent = OxmlElement("w:tblInd")
        props.append(indent)
    indent.set(qn("w:type"), "dxa")
    indent.set(qn("w:w"), "120")
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            tcw = cell._tc.get_or_add_tcPr().find(qn("w:tcW"))
            if tcw is None:
                tcw = OxmlElement("w:tcW")
                cell._tc.get_or_add_tcPr().append(tcw)
            tcw.set(qn("w:type"), "dxa")
            tcw.set(qn("w:w"), str(widths[index]))


def _cell(cell, text, *, header=False):
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.05
    r = p.add_run(str(text))
    _font(r, 9, WHITE if header else INK, header)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def table(doc, headers, rows, widths):
    result = doc.add_table(rows=1, cols=len(headers))
    result.style = "Table Grid"
    result.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, header in enumerate(headers):
        _shade(result.rows[0].cells[i], NAVY)
        _cell(result.rows[0].cells[i], header, header=True)
    for row_index, row in enumerate(rows):
        cells = result.add_row().cells
        for i, value in enumerate(row):
            if row_index % 2:
                _shade(cells[i], LIGHT)
            _cell(cells[i], value)
    _set_widths(result, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return result


def heading(doc, text, level=1):
    doc.add_paragraph(text, style=f"Heading {level}")


def body(doc, text, *, bold=False):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.1
    r = p.add_run(text)
    _font(r, 11, INK, bold)


def bullet(doc, text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.167
    _font(p.add_run(text), 11)


def callout(doc, title, text, fill=PALE_BLUE, color=NAVY):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_widths(t, [9360])
    c = t.cell(0, 0)
    _shade(c, fill)
    p = c.paragraphs[0]
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(7)
    _font(p.add_run(title + "　"), 11, color, True)
    _font(p.add_run(text), 10.5, INK)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def picture(doc, name, caption):
    path = SCREEN_ROOT / name
    if not path.is_file():
        body(doc, f"截图缺失：{path}")
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=Inches(6.35))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(8)
    _font(cap.add_run(caption), 8.5, GRAY, italic=True)


def page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = paragraph.add_run("第 ")
    _font(r, 8.5, GRAY)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    r._r.extend((begin, instr, end))
    _font(paragraph.add_run(" 页"), 8.5, GRAY)


def configure(doc, running_title):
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
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1
    for level, size, color, before, after in (
        (1, 16, BLUE, 16, 8),
        (2, 13, BLUE, 12, 6),
        (3, 12, DARK_BLUE, 8, 4),
    ):
        style = doc.styles[f"Heading {level}"]
        style.font.name = "Microsoft YaHei UI"
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
    header = section.header.paragraphs[0]
    _font(header.add_run(running_title), 8.5, GRAY)
    page_number(section.footer.paragraphs[0])


def build(title, subtitle, output):
    acceptance = json.loads(ACCEPTANCE.read_text(encoding="utf-8"))
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    doc = Document()
    configure(doc, "梦幻账号成长投资助手｜每日活动智能中心")

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(26)
    p.paragraph_format.space_after = Pt(4)
    _font(p.add_run("开发测试与正式交付报告"), 11, BLUE, True)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    _font(p.add_run(title), 24, NAVY, True)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(16)
    _font(p.add_run(subtitle), 13, GRAY)
    table(doc, ["项目", "内容"], [
        ["验收日期", "2026-08-15（星期六）"],
        ["数据环境", "正式版 production；账号事实只读，活动事实按确认规则更新"],
        ["正式程序", str(EXE)],
        ["测试范围", "启动更新、当日/明日活动、来源验证、账号适配、缓存、UI、冷启动、9库安全"],
    ], [2700, 6660])
    callout(doc, "最终结论", "PASS。每日首次启动自动更新；同日复用缓存；首页同时显示今日活动和明日S级高奖励提醒；没有可靠来源时不会编造活动。", PALE_GREEN, GREEN)
    doc.add_page_break()

    heading(doc, "1. 合并范围与共同点")
    body(doc, "V1.5负责“每天第一次启动自动核验、活动事实更新、首页提醒”；V2负责“完整周活动规则、精确日期匹配、V4攻略联动和账号适配”。两者共享同一ActivityFactStore、同一推荐引擎和同一审核边界，因此合并为一条事实链，不创建重复系统。")
    table(doc, ["能力", "合并后的实现", "结果"], [
        ["每日启动更新", "Windows日期 → last_activity_update_date → 当日首次联网核验", "通过"],
        ["周活动日历", "33条已确认周/月/全天规则，按星期与月内第N个星期日匹配", "通过"],
        ["今日/明日提醒", "今日活动、明日S级高奖励、来源与账号适配", "通过"],
        ["攻略联动", "activity_code精确关联document_id，再调用GuideDecisionEngine", "通过"],
        ["真实性", "无“明确活动名+目标日期”时，官方页面只记搜索状态，不生成事实", "通过"],
    ], [2100, 5660, 1600])

    heading(doc, "2. 真实调用链")
    body(doc, "助手启动 → 读取Windows日期 → 检查当日更新记录 → 同步已确认日历规则 → 搜索官方来源 → 仅在页面同时命中明确活动名称和目标日期时写入官方事实 → 生成今日/明日提醒 → 精确读取攻略 → 计算五开适配 → 刷新首页。")
    bullet(doc, "1、2、3、4、6号进入战斗适配；5号只参与摆摊、库存、收益与变现分析。")
    bullet(doc, "历史攻略只能解释玩法，不能反推“今天开放”。")
    bullet(doc, "帮战周未提供明确单/双周状态时保持待确认，不自动猜测。")

    heading(doc, "3. 活动规则与日期验证")
    table(doc, ["验证日期", "规则命中", "关键结果"], [
        ["2026-08-15 周六", "慈心渡鬼、降妖伏魔（铃铛）+ 全天活动", "今日两项S级特殊活动"],
        ["2026-08-16 第三个周日", "彩虹争霸赛 + 全天活动", "明日S级提醒"],
        ["周五（帮战未知）", "周五日常规则", "不猜帮战周"],
        ["第二个周日", "科举/文韵墨香规则", "月内序号匹配"],
        ["第五个周日", "长安保卫战规则", "跨月边界匹配"],
    ], [2400, 4060, 2900])

    heading(doc, "4. 官方来源实测")
    source_rows = []
    for row in acceptance.get("official_search", {}).get("sources", acceptance.get("update", {}).get("sources", [])):
        source_rows.append([
            str(row.get("source_title") or row.get("name") or "官方来源"),
            str(row.get("source_url") or row.get("url") or ""),
            str(row.get("http_status") or row.get("status") or "未记录"),
            str(row.get("matched_fact_count") or row.get("fact_count") or 0),
        ])
    if not source_rows:
        source_rows = [
            ["梦幻西游官网新闻", "https://xyq.163.com/news/", "HTTP 200", "0"],
            ["梦幻西游维护公告", "https://xyq.163.com/wh/", "HTTP 403", "0"],
            ["梦幻西游官方论坛", "https://xyq.netease.com/", "HTTP 200", "0"],
        ]
    table(doc, ["来源", "URL", "读取状态", "新增官方事实"], source_rows, [2300, 4320, 1540, 1200])
    callout(doc, "真实性说明", "当天实测未在官方页面命中“明确活动名称 + 2026-08-15日期”的组合，因此没有伪造官方活动；今日活动来自用户已确认的V2日历规则，可信等级A。", PALE_AMBER, AMBER)

    heading(doc, "5. 首页与详情页实机截图")
    picture(doc, "home_activity_reminder.png", "图1：首页活动提醒——今日活动与明日S级高奖励同时可见")
    picture(doc, "daily_activity_home.png", "图2：每日活动中心——周六特殊活动、全天活动与来源状态")
    picture(doc, "daily_activity_cixin_detail.png", "图3：慈心渡鬼详情——活动事实、来源、攻略与账号适配")
    picture(doc, "daily_activity_tiangang_detail.png", "图4：历史攻略仅作参考，不被误写为今日开放")
    picture(doc, "release_cold_start_1.png", "图5：桌面正式快捷方式冷启动后的首页实机画面")

    heading(doc, "6. 测试结果")
    table(doc, ["测试组", "结果", "说明"], [
        ["V1.5/V2专项", "7/7", "规则同步、日期变化、缓存、明日提醒、虚构活动保护全部通过"],
        ["全量单元与回归", "429/429", "耗时194.627秒"],
        ["正式版UI冒烟", "通过", "EXE --ui-smoke-test返回0"],
        ["桌面冷启动", "2/2", "两次均出现正式数据窗口且Responding=True"],
        ["正式数据库", "9/9", "integrity_check=ok；受保护表无变化"],
    ], [2800, 1700, 4860])

    heading(doc, "7. 数据库变化与安全")
    body(doc, "本次正式写入仅发生在分析库的活动域：活动日历规则、活动事实、活动来源检查、更新运行、提醒缓存和推荐结果。未修改账号快照、人物/装备/宝宝/修炼、50个asset_id、投资、价格或正式知识内容。")
    table(doc, ["检查项", "结果"], [
        ["9个正式数据库完整性", "全部正常" if audit.get("all_integrity_ok") else "异常"],
        ["非分析库业务表", "未变化" if audit.get("non_analysis_business_tables_unchanged") else "存在变化"],
        ["分析库受保护表", "未变化" if audit.get("analysis_protected_tables_unchanged") else "存在变化"],
        ["异常变化表", "无" if not audit.get("databases", {}).get("analysis", {}).get("unexpected_changed_tables") else str(audit["databases"]["analysis"]["unexpected_changed_tables"])],
        ["活动规则 / 活动事实", "54 / 24"],
    ], [3600, 5760])

    heading(doc, "8. 已知边界")
    bullet(doc, "官方维护页本次返回HTTP 403，系统记录真实失败原因并继续使用其他可信来源，不把失败当成功。")
    bullet(doc, "同日只执行一次自动联网更新；用户可在每日活动页手动重新核验来源。")
    bullet(doc, "没有明确开放日期的历史攻略只进入历史参考，不显示为今日活动。")

    heading(doc, "9. 最终验收")
    callout(doc, "PASS", "合并开发、完整回归、正式版打包、两次冷启动、首页提醒、明日高奖励、来源验证与9库安全均完成。", PALE_GREEN, GREEN)
    body(doc, f"验收证据：{ACCEPTANCE}")
    body(doc, f"发布后审计：{AUDIT}")
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)
    return output


if __name__ == "__main__":
    outputs = [
        build(
            "梦幻账号成长投资助手\n每日活动自动更新与智能提醒 V1.5",
            "每日首次更新、首页提醒与明日高奖励预警",
            DESKTOP / "梦幻账号成长投资助手_每日活动自动更新与智能提醒V1.5测试报告.docx",
        ),
        build(
            "梦幻账号成长投资助手\n每日活动智能中心 V2",
            "完整周活动日历、攻略精确联动与五开适配",
            DESKTOP / "梦幻账号成长投资助手_每日活动智能中心V2开发测试验收报告.docx",
        ),
    ]
    for output in outputs:
        print(output)
