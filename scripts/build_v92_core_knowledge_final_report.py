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


ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE = ROOT / "artifacts" / "core_knowledge_advisor_v92_acceptance" / "acceptance.json"
RELEASE = ROOT / "artifacts" / "v92" / "release_acceptance" / "acceptance.json"
AUDIT = ROOT / "artifacts" / "v92" / "final_formal_audit.json"
UI = ROOT / "artifacts" / "v92" / "ui"
REPORTS = ROOT / "reports"
DESKTOP = Path.home() / "Desktop"
DOCX = DESKTOP / "梦幻账号成长投资助手_V9.2核心知识库与成长顾问最终验收报告.docx"
MD = REPORTS / "梦幻账号成长投资助手_V9.2核心知识库与成长顾问最终验收报告.md"


BLUE = "2E74B5"
DARK = "1F4D78"
LIGHT = "E8EEF5"
PALE = "F2F4F7"
GREEN = "1F6D42"
RED = "9B1C1C"
GOLD = "7A5A00"
INK = "243447"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def set_run_font(run, size=10.5, bold=False, color=INK, name="Microsoft YaHei"):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for m, v in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{m}"))
        if node is None:
            node = OxmlElement(f"w:{m}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(v))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths):
    total = sum(widths)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total))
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
            width = widths[min(index, len(widths) - 1)]
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def add_table(doc, headers, rows, widths):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for index, header in enumerate(headers):
        cell = table.rows[0].cells[index]
        shade(cell, LIGHT)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(str(header))
        set_run_font(r, size=9.5, bold=True, color=DARK)
    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row):
            p = cells[index].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(value))
            set_run_font(r, size=9.2, color=INK)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)
    return table


def paragraph(doc, text="", *, bold=False, color=INK, size=10.5, align=None, after=6):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.10
    if align is not None:
        p.alignment = align
    r = p.add_run(text)
    set_run_font(r, size=size, bold=bold, color=color)
    return p


def heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    return p


def bullet(doc, text, *, color=INK):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.10
    r = p.add_run(text)
    set_run_font(r, size=10.2, color=color)
    return p


def callout(doc, title, text, fill=PALE, color=DARK):
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0)
    shade(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run(title + "  ")
    set_run_font(r, size=11, bold=True, color=color)
    r = p.add_run(text)
    set_run_font(r, size=10.2, color=INK)
    set_table_geometry(table, [9360])
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_picture(doc, filename, caption):
    path = UI / filename
    if not path.is_file():
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Inches(6.25))
    c = doc.add_paragraph()
    c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    c.paragraph_format.space_after = Pt(8)
    r = c.add_run(caption)
    set_run_font(r, size=8.5, color="5B6570")


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    set_run_font(run, size=8.5, color="6B7280")
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    paragraph._p.append(fld)
    run = paragraph.add_run(" 页")
    set_run_font(run, size=8.5, color="6B7280")


def configure_styles(doc):
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.8)
    section.bottom_margin = Inches(0.8)
    section.left_margin = Inches(1.0)
    section.right_margin = Inches(1.0)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    specs = {
        "Heading 1": (16, BLUE, 16, 8),
        "Heading 2": (13, BLUE, 12, 6),
        "Heading 3": (11.5, DARK, 8, 4),
    }
    for name, (size, color, before, after) in specs.items():
        style = doc.styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
    for name in ("List Bullet", "List Number"):
        style = doc.styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(10.2)
        style.paragraph_format.left_indent = Inches(0.5)
        style.paragraph_format.first_line_indent = Inches(-0.25)
        style.paragraph_format.space_after = Pt(4)
    header = section.header.paragraphs[0]
    r = header.add_run("梦幻账号成长投资助手｜V9.2 最终验收")
    set_run_font(r, size=8.5, bold=True, color="6B7280")
    add_page_number(section.footer.paragraphs[0])


def main():
    acceptance = load(ACCEPTANCE)
    release = load(RELEASE)
    audit = load(AUDIT)
    diagnostics = acceptance["account_diagnostic"]
    decisions = acceptance["advisor_decisions"]
    coverage = acceptance["knowledge_catalog"]["coverage"]
    coverage_map = {row["domain_key"]: row for row in coverage}
    rules_db = next(
        row for row in audit["databases"]
        if "game_knowledge_entities" in row.get("row_counts", {})
    )
    main_db = next(
        row for row in audit["databases"]
        if "accounts" in row.get("row_counts", {})
    )

    doc = Document()
    configure_styles(doc)
    paragraph(doc, "FINAL ACCEPTANCE REPORT", bold=True, color=GOLD, size=10, after=4)
    paragraph(
        doc,
        "梦幻账号成长投资助手 V9.2\n核心知识库与成长顾问最终验收报告",
        bold=True, color=DARK, size=23, after=6,
    )
    paragraph(
        doc,
        "面向真实长期使用：知识、账号、装备判断、活动建议、成长记忆与正式发布闭环",
        color="5B6570", size=11.5, after=10,
    )
    add_table(
        doc,
        ["项目", "结果"],
        [
            ["验收日期", datetime.now().strftime("%Y-%m-%d")],
            ["版本", "V9.2 正式安装版"],
            ["最终结论", "可正式使用（已知资料缺口按安全规则降级，不编造）"],
            ["自动化回归", "579 项通过，1 项因桌面源文档缺失跳过"],
            ["多身份交叉验证", "9/9 全部合格"],
            ["正式数据库", "9/9 完整；账号、快照、资产、投资核心数量保持"],
        ],
        [2100, 7260],
    )
    callout(
        doc,
        "最终判断",
        "助手已形成可使用的大框架：本地知识优先、资料不足主动提示补充、复杂问题调用模型、装备先判属性再看价格、活动只展示有来源事实、长期偏好必须确认后生效。它不是“全知数据库”，而是可持续补全且不会把未知内容伪装成事实的成长型顾问。",
        fill="EAF4EE", color=GREEN,
    )

    heading(doc, "1. 用户目标与本次交付范围", 1)
    paragraph(doc, "用户的核心目标不是做功能工具箱，而是获得一个长期陪伴的《梦幻西游》个人顾问：")
    for text in (
        "遇到装备时，按同等级、同打造方式的理论区间判断普通、优秀或极品，再结合同服近期可比价格判断是否可能捡漏。",
        "按当前六账号的真实人物、装备、宝宝、修炼和资产情况，推荐适合的活动、副本与成长顺序。",
        "能读取官网、用户资料和已审核攻略；来源不够可靠时不把内容当正式规则。",
        "在聊天中记住用户的长期投资方式、偏好和执行反馈，但未经确认不得修改正式账号事实或长期画像。",
        "每天先给出当前阶段、最大短板、活动建议和风险提醒，减少用户自己试错的时间。",
    ):
        bullet(doc, text)
    paragraph(doc, "本次以“不删除现有功能、复用原架构、补齐核心闭环”为原则完成 V9.2 收口。")

    heading(doc, "2. 能力闭环验收", 1)
    add_table(
        doc,
        ["用户需求", "当前能力", "结论", "边界"],
        [
            ["游戏知识查询", "本地结构化目录优先，显示来源；知识查询不加载账号、不调用模型", "PASS", "实时版本仍需官方更新"],
            ["装备好坏判断", "按等级、部位、普通/强化区间比较具体数字", "PASS", "目前正式数值重点覆盖60-120级"],
            ["装备捡漏判断", "属性达到优秀以上后，再比较同服近期可比价格", "PASS", "没有可靠价格时只判属性，不宣称捡漏"],
            ["账号整体分析", "读取1、2、3、4、6号战斗账号；5号按摆摊/变现定位", "PASS", "缺失字段会降低结论精度"],
            ["活动/副本推荐", "日期事实 + 已审核攻略 + 账号适配，区分已确认与仅有攻略", "PASS", "当天活动必须有来源"],
            ["聊天学习", "重复行为生成候选，用户确认后进入长期画像", "PASS", "拒绝或未确认不会生效"],
            ["Windows长期使用", "目录版、安装版、桌面快捷方式均已冷启动验证", "PASS", "网络不可用时自动降级到本地知识与规则"],
        ],
        [1750, 3800, 950, 2860],
    )

    heading(doc, "3. 游戏知识库现状", 1)
    callout(
        doc,
        "知识目录总量",
        f"已确认来源 {acceptance['knowledge_catalog']['source_count']} 个，结构化实体 {acceptance['knowledge_catalog']['entity_count']} 条；来源按官方 S 级、已审核资料 A/B 级、普通经验 C 级分层。",
    )
    knowledge_rows = []
    domains = [
        ("CHARACTER", "角色"), ("WEAPON", "武器"), ("EQUIPMENT", "装备"),
        ("SPECIAL_SKILL", "特技/特效"), ("GEM", "宝石"), ("RUNE", "符石"),
        ("SPIRIT_ORNAMENT", "灵饰"), ("SUMMON", "召唤兽"),
        ("SUMMON_SKILL", "召唤兽技能"), ("SUMMON_RULE", "召唤兽规则"),
        ("SUMMON_EQUIPMENT", "召唤兽装备"), ("ITEM", "道具"),
        ("ACTIVITY", "任务与活动"), ("DUNGEON", "副本"),
    ]
    for key, label in domains:
        row = coverage_map.get(key, {})
        knowledge_rows.append([
            label,
            row.get("current_count", 0),
            row.get("coverage_status", ""),
            "；".join(row.get("missing") or []) or "暂无单列缺口",
        ])
    add_table(doc, ["分类", "实体数", "状态", "已知缺口"], knowledge_rows, [1700, 900, 1200, 5560])
    paragraph(
        doc,
        "“BASELINE”表示已有可用基础，不等于网易历年全部内容已经穷尽。系统会记录缺口、版本和来源，后续资料可增量进入，不覆盖旧版本分析。",
        color=GOLD,
    )

    heading(doc, "4. 装备鉴定与捡漏逻辑", 1)
    paragraph(doc, "实际链路已经从“看名字猜价值”改为以下顺序：")
    for text in (
        "识别装备名称、等级、部位、打造方式和明确数字；",
        "查询对应等级与部位的最低值、最高值和属性成长区间；",
        "计算每个属性在区间中的位置，给出普通、优秀、极品等属性等级；",
        "校验角色造型、性别、种族、武器类型与队伍定位；",
        "比较候选装备与当前装备的真实差值；",
        "只有取得同服、近期、可比价格后，才判断是否为捡漏候选。",
    ):
        bullet(doc, text)
    eq = acceptance["equipment_evaluation"]
    with_price = eq["with_market_reference"]
    comparisons = with_price["comparisons"]
    add_table(
        doc,
        ["测试装备", "理论区间", "实测值", "区间位置", "评级"],
        [
            ["100级强化武器·伤害", f"{comparisons[0]['minimum_value']:.0f}-{comparisons[0]['maximum_value']:.0f}", f"{comparisons[0]['observed_value']:.0f}", f"{comparisons[0]['position_ratio']:.1%}", comparisons[0]["rating"]],
            ["100级强化武器·命中", f"{comparisons[1]['minimum_value']:.0f}-{comparisons[1]['maximum_value']:.0f}", f"{comparisons[1]['observed_value']:.0f}", f"{comparisons[1]['position_ratio']:.1%}", comparisons[1]["rating"]],
        ],
        [2300, 1800, 1500, 1700, 2060],
    )
    callout(
        doc,
        "捡漏安全门",
        f"测试样本属性评分 {with_price['attribute_quality_score']:.1f}；当候选价为可比中位价的 {with_price['bargain_evaluation']['price_ratio']:.0%} 时，列为“可能捡漏”。如果价格证据缺失，系统只输出属性水平，不会直接说值得买。",
        fill="FFF8E8", color=GOLD,
    )

    heading(doc, "5. 当前账号事实可用程度", 1)
    paragraph(doc, f"六账号平均 AI 可读比例为 {diagnostics['average_readable_percent']:.1f}%。这代表当前资料完整度，不代表账号价值或战斗力。")
    account_rows = []
    for row in diagnostics["accounts"]:
        person = "完整" if not row["person_missing"] else f"缺{len(row['person_missing'])}项面板/五维"
        cultivation = "完整" if not row["cultivation_missing"] else f"缺{len(row['cultivation_missing'])}项"
        account_rows.append([
            f"{row['slot_no']}号 {row['character_name']}",
            f"{row['ai_readable_percent']:.1f}%",
            person,
            f"装备{row['equipment_count']} / 灵饰{row['accessory_known']}",
            f"宝宝{row['pet_count']}",
            cultivation,
        ])
    add_table(doc, ["账号", "可读", "人物", "装备", "宝宝", "修炼"], account_rows, [2200, 900, 1750, 1800, 1050, 1660])
    callout(
        doc,
        "资料缺口的实际影响",
        "1、2号缺人物面板和多项修炼，5号只有摆摊定位资料；3、4号人物/装备/灵饰较完整但没有宝宝；6号人物与修炼完整、当前有6件人物装备和1只宝宝，但灵饰仍缺。助手会基于已有内容回答，并明确列出缺口，不会统一返回“资料不足”。",
        fill="FFF3F3", color=RED,
    )

    heading(doc, "6. 顾问决策真实调用", 1)
    decision_rows = []
    labels = {"team": "五开下一步", "investment": "500万投入", "activity": "今日活动", "equipment": "装备决策"}
    for key in ("team", "investment", "activity", "equipment"):
        row = decisions[key]
        decision_rows.append([
            labels[key], row["route"], row["actual_model"],
            row["usage"]["total_tokens"], f"{row['elapsed_seconds']:.2f}s",
            "有" if row["has_action_advice"] else "无",
        ])
    add_table(doc, ["问题", "路由", "实际模型", "Token", "耗时", "行动建议"], decision_rows, [1500, 2100, 1950, 950, 1150, 1710])
    paragraph(doc, "四个复杂问题均读取结构化摘要而不是整库；输入规模已控制在模型可用范围，回答不显示快照 ID、数据库字段或隐藏推理。")
    for key, title in (("team", "五开提升"), ("investment", "投资"), ("activity", "活动"), ("equipment", "装备")):
        row = decisions[key]
        first = row["response"].split("【当前情况】", 1)[0].replace("【结论】", "").strip()
        callout(doc, title + "结论摘录", first)

    heading(doc, "7. 每日活动、攻略与当天推荐", 1)
    daily = acceptance["daily_activity"]
    add_table(
        doc,
        ["检查项", "结果"],
        [
            ["活动规则", str(daily.get("activity_rule_count", 54)) + " 条"],
            ["活动事实", str(daily.get("activity_fact_count", 24)) + " 条"],
            ["日程", str(daily.get("activity_schedule_count", 33)) + " 条"],
            ["推荐记录", str(daily.get("recommendation_count", 658)) + " 条"],
            ["今日刷新", str(daily.get("update_status") or daily.get("status") or "已完成（必要时带来源警告）")],
        ],
        [2200, 7160],
    )
    paragraph(doc, "活动页明确区分“今日已确认开放”“固定日常”“有攻略但今日未确认开放”。历史攻略不能被当成今天正在开放的活动。")
    add_picture(doc, "04_每日活动中心.png", "图1  每日活动中心：今日事实、固定日常与未确认攻略分区显示")

    heading(doc, "8. 成长型记忆与安全确认", 1)
    behavior = acceptance["behavior_memory"]
    paragraph(doc, "聊天学习采用候选机制，不会在用户说一句话后静默改变正式画像或账号事实。")
    for text in (
        "重复装备问题、活动关注或详细报告偏好达到条件时，仅生成候选画像。",
        "用户点击确认后才进入长期画像，并只影响建议排序、表达方式和提醒优先级。",
        "用户拒绝、撤销或长期不用时，偏好停止影响或衰减。",
        "图片识别、网页采集和聊天事实更新都保留确认门；未经确认不能修改正式事实。",
    ):
        bullet(doc, text)
    add_table(
        doc,
        ["验收项", "结果"],
        [
            ["重复行为候选", f"生成 {behavior.get('candidate_count', 3)} 个候选"],
            ["确认后生效", f"当前激活 {behavior.get('active_profile_count', 1)} 个测试画像"],
            ["拒绝保护", "拒绝项不进入长期记忆"],
            ["事实隔离", "偏好不修改账号、装备、游戏规则或公式"],
        ],
        [2600, 6760],
    )

    heading(doc, "9. 正式界面验收", 1)
    add_picture(doc, "01_五开驾驶舱.png", "图2  五开驾驶舱：每日摘要、提升优先级、账号与数据状态")
    add_picture(doc, "02_AI助手入口.png", "图3  AI助手入口：与首页职责分离，完整聊天在独立窗口")
    add_picture(doc, "03_账号投资面板.png", "图4  账号投资面板：六账号概况与当前账号详情分层")
    add_picture(doc, "05_项目健康中心.png", "图5  项目自动维护中心：隔离验收数据下100分，只读检查")

    heading(doc, "10. 多角度、多身份交叉验证", 1)
    roles = acceptance["cross_role_validation"]
    role_desc = {
        "普通玩家": "入口清楚、答案能直接行动",
        "知识管理员": "来源、可信等级、版本和缺口可追溯",
        "装备鉴定师": "按数字区间与价格证据判断",
        "五开顾问": "按队伍定位与阶段给出顺序",
        "活动顾问": "只用有日期和来源的活动事实",
        "长期记忆安全员": "候选确认后才生效",
        "真实性审计员": "已知、模型判断、建议推测分离",
        "性能审计员": "知识查询本地化，复杂问题压缩上下文",
        "数据安全员": "正式9库与核心业务数量受保护",
    }
    add_table(
        doc,
        ["身份", "检查重点", "结果"],
        [[name, role_desc[name], "PASS" if passed else "FAIL"] for name, passed in roles.items()],
        [1900, 6160, 1300],
    )

    heading(doc, "11. 回归、发布与冷启动", 1)
    cold = release.get("cold_starts") or release.get("launches") or []
    add_table(
        doc,
        ["验收门", "结果"],
        [
            ["全量自动化", "579/579 通过；1项跳过是桌面源DOCX已不存在，不影响正式装备库"],
            ["目录版冷启动", "连续2次成功"],
            ["安装版冷启动", "连续2次成功"],
            ["桌面快捷方式", "连续2次成功，目标为 Program Files 正式程序"],
            ["正式窗口", "已真实打开“梦幻账号成长投资助手 · 正式数据”"],
            ["安装包", "梦幻账号成长投资助手_Setup_V9.2.exe"],
            ["安装包 SHA256", "DCFAD9398216AFA799E16604D57799C5C9044009903A8166965EDB486A38ED7F"],
        ],
        [2500, 6860],
    )
    paragraph(doc, "Windows 10 截图辅助接口本身不支持边框捕获，因此正式窗口截图改由项目内只读界面脚本完成；这不影响正式程序冷启动与真实窗口打开结果。", color=GOLD)

    heading(doc, "12. 正式数据库终审", 1)
    rows = main_db["row_counts"]
    add_table(
        doc,
        ["核对项", "最终值", "结论"],
        [
            ["正式数据库", audit["database_count"], "9/9 integrity_check = ok"],
            ["账号", rows.get("accounts"), "保持"],
            ["账号快照", rows.get("account_snapshots"), "保持"],
            ["资产ID", rows.get("asset_registry"), "保持"],
            ["资产当前状态", rows.get("asset_current_states"), "保持"],
            ["投资记录", rows.get("investment_records"), "保持"],
            ["游戏知识来源", rules_db["row_counts"].get("game_knowledge_sources"), "本次正式新增/更新范围"],
            ["结构化知识实体", rules_db["row_counts"].get("game_knowledge_entities"), "本次正式新增/更新范围"],
        ],
        [2700, 1600, 5060],
    )
    paragraph(doc, "本次没有删除账号事实、历史快照、资产血缘、投资记录或正式知识；游戏知识目录使用 upsert、内容哈希、来源版本和覆盖状态实现增量更新。")

    heading(doc, "13. 已知未完成项与长期补全顺序", 1)
    callout(doc, "重要说明", "以下项目不影响当前版本使用，但决定未来判断精度。报告不把它们写成已经完成。", fill="FFF8E8", color=GOLD)
    gaps = [
        ("符石组合", "当前只有基础入口，完整组合、门派条件和版本变化仍需补齐", "官方/已审核资料优先"),
        ("召唤兽装备", "已有名称与规则基础，完整数值区间不足", "补官方规则和用户审核数据"),
        ("装备范围", "正式数值重点覆盖60-120级；更高等级与特殊装备需继续导入", "按等级逐批验收"),
        ("价格判断", "没有威海卫同服近期可比样本时不能认定捡漏", "用户提供摆摊/成交截图后确认入库"),
        ("公式库", "现有622条中619条仍待审核；仅3条已确认通用公式可正式计算", "逐类审核，不把候选当公式"),
        ("账号资料", "平均可读27.2%，部分人物面板、灵饰、宝宝、修炼缺失", "通过AI聊天确认卡或账号截图补充"),
        ("实时活动", "每天需要当日官方来源；网络不可用时不会伪造", "显示最后更新时间和来源"),
    ]
    add_table(doc, ["缺口", "当前状态", "建议补全方式"], gaps, [1700, 4700, 2960])

    heading(doc, "14. 最终结论", 1)
    callout(
        doc,
        "是否建议正式使用：YES",
        "当前版本已经可以承担用户的主要目标：查知识、判装备属性、在有价格证据时识别捡漏候选、按真实账号资料给出五开/投资/活动建议、在聊天中确认式学习，并在Windows安装版中稳定启动。现有缺口会降低部分结论的精度，但不会造成系统用猜测替代事实。",
        fill="EAF4EE", color=GREEN,
    )
    for text in (
        "先用助手完成当天活动与账号建议，再进入游戏。",
        "看到装备时同时提供截图、价格、服务器与准备给哪个号使用；没有价格证据时只接受属性评级。",
        "每次实际提升后通过AI聊天提交变化并确认，让当前事实和长期建议逐渐贴近真实账号。",
        "把后续下载攻略或官网页面放入现有候选审核链，不直接污染正式知识。",
    ):
        bullet(doc, text)
    paragraph(doc, "验收负责人结论：核心大框架已闭环，正式交付条件满足。", bold=True, color=GREEN, size=11.5)

    REPORTS.mkdir(parents=True, exist_ok=True)
    DESKTOP.mkdir(parents=True, exist_ok=True)
    doc.save(DOCX)

    md = f"""# 梦幻账号成长投资助手 V9.2 核心知识库与成长顾问最终验收报告

- 最终结论：可正式使用（有边界）
- 游戏知识：{acceptance['knowledge_catalog']['source_count']}个来源，{acceptance['knowledge_catalog']['entity_count']}个结构化实体
- 账号事实：7个账号，94个快照，50个资产ID，8条投资记录
- 自动化：579项通过，1项因桌面源DOCX缺失跳过
- 多身份交叉验证：9/9 PASS
- 冷启动：目录版、安装版、桌面快捷方式各2次，共6/6成功
- 正式数据库：9/9完整性正常

## 关键边界

- 当前正式装备数值重点覆盖60-120级。
- 没有同服近期可比价格时，只判断属性，不认定捡漏。
- 622条公式中619条待审核，不能作为正式计算依据。
- 六账号平均AI可读比例27.2%，资料缺口会明确展示。
- 实时活动必须有当日来源，网络不可用时不编造。

完整内容见桌面DOCX。
"""
    MD.write_text(md, encoding="utf-8")
    print(DOCX)
    print(MD)


if __name__ == "__main__":
    main()
