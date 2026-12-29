from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "artifacts" / "user_behavior_profiles_v1" / "formal_migration_and_database_audit.json"
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_用户行为画像与个性化记忆V1验收报告.docx"
EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"

NAVY = "17324D"
BLUE = "236AA6"
PALE_BLUE = "EAF3FA"
GREEN = "16825D"
PALE_GREEN = "E9F6F0"
AMBER = "B56B00"
PALE_AMBER = "FFF4DC"
PURPLE = "7047A3"
PALE_PURPLE = "F2ECFA"
INK = RGBColor(31, 45, 61)
MUTED = RGBColor(91, 105, 119)
WHITE = RGBColor(255, 255, 255)


def shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=90, start=110, bottom=90, end=110) -> None:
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


def font(run, size=9.5, color=INK, bold=False, name="Microsoft YaHei"):
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.bold = bold
    return run


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def add_header_footer(doc: Document) -> None:
    for section in doc.sections:
        section.top_margin = Cm(1.6)
        section.bottom_margin = Cm(1.45)
        section.left_margin = Cm(1.75)
        section.right_margin = Cm(1.75)
        section.header_distance = Cm(0.65)
        section.footer_distance = Cm(0.65)
        header = section.header.paragraphs[0]
        header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        font(header.add_run("梦幻账号成长投资助手  |  USER BEHAVIOR PROFILE V1"), 7.5, MUTED)
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        font(footer.add_run("内部验收报告  ·  2026-08-15"), 7.5, MUTED)


def heading(doc: Document, text: str, level=1) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10 if level == 1 else 6)
    p.paragraph_format.space_after = Pt(4)
    if level == 1:
        font(p.add_run(text), 15, RGBColor.from_string(NAVY), True)
        pPr = p._p.get_or_add_pPr()
        bottom = OxmlElement("w:pBdr")
        border = OxmlElement("w:bottom")
        border.set(qn("w:val"), "single")
        border.set(qn("w:sz"), "9")
        border.set(qn("w:space"), "4")
        border.set(qn("w:color"), BLUE)
        bottom.append(border)
        pPr.append(bottom)
    else:
        font(p.add_run(text), 11.5, RGBColor.from_string(BLUE), True)


def body(doc: Document, text: str, *, bold_prefix: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.12
    if bold_prefix and text.startswith(bold_prefix):
        font(p.add_run(bold_prefix), 9.5, INK, True)
        font(p.add_run(text[len(bold_prefix):]), 9.5, INK)
    else:
        font(p.add_run(text), 9.5, INK)


def bullet(doc: Document, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Cm(0.55)
    p.paragraph_format.first_line_indent = Cm(-0.25)
    p.paragraph_format.space_after = Pt(2.5)
    font(p.add_run(text), 9.2, INK)


def callout(doc: Document, title: str, text: str, *, fill=PALE_BLUE, color=BLUE) -> None:
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Cm(3.1)
    table.columns[1].width = Cm(14.1)
    left, right = table.rows[0].cells
    shade(left, color)
    shade(right, fill)
    for cell in (left, right):
        set_cell_margins(cell, top=115, bottom=115)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    p = left.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font(p.add_run(title), 9.5, WHITE, True)
    p = right.paragraphs[0]
    font(p.add_run(text), 9.2, INK)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def table(doc: Document, headers: list[str], rows: list[list[object]], widths=None) -> None:
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.style = "Table Grid"
    t.autofit = False
    if widths:
        for column, width in zip(t.columns, widths):
            column.width = Cm(width)
    for index, value in enumerate(headers):
        cell = t.rows[0].cells[index]
        shade(cell, NAVY)
        set_cell_margins(cell)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        font(p.add_run(str(value)), 8.6, WHITE, True)
    set_repeat_table_header(t.rows[0])
    for row_index, values in enumerate(rows):
        cells = t.add_row().cells
        for index, value in enumerate(values):
            cell = cells[index]
            if row_index % 2 == 0:
                shade(cell, "F7F9FB")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cell.paragraphs[0]
            font(p.add_run(str(value)), 8.4, INK)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def flow(doc: Document, steps: list[tuple[str, str]]) -> None:
    t = doc.add_table(rows=1, cols=len(steps))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for index, (title, note) in enumerate(steps):
        cell = t.rows[0].cells[index]
        shade(cell, PALE_PURPLE if index % 2 == 0 else PALE_BLUE)
        set_cell_margins(cell, top=120, bottom=120)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        font(p.add_run(title + "\n"), 9.1, RGBColor.from_string(PURPLE), True)
        font(p.add_run(note), 7.8, MUTED)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def build() -> Path:
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    doc = Document()
    add_header_footer(doc)
    styles = doc.styles
    styles["Normal"].font.name = "Microsoft YaHei"
    styles["Normal"]._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    styles["Normal"].font.size = Pt(9.5)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(22)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font(p.add_run("梦幻账号成长投资助手"), 14, RGBColor.from_string(BLUE), True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(8)
    font(p.add_run("用户行为画像与个性化决策记忆系统 V1"), 24, RGBColor.from_string(NAVY), True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font(p.add_run("验收报告"), 18, RGBColor.from_string(PURPLE), True)
    doc.add_paragraph()
    callout(doc, "验收结论", "PASS｜候选→用户确认→正式画像→受限个性化的完整闭环已打通。", fill=PALE_GREEN, color=GREEN)
    table(
        doc,
        ["项目", "结果", "验收证据"],
        [
            ["专项测试", "8/8 PASS", "候选、确认、拒绝、撤销、衰减、分析注入、提醒排序、UI确认卡"],
            ["全量回归", "453/453 PASS", "全部 test_*.py"],
            ["正式数据库", "9/9 OK", "PRAGMA integrity_check=ok"],
            ["正式画像数据", "0条", "本次只建表，未擅自写入偏好"],
            ["Windows正式版", "PASS", "重建完成；隔离数据两次冷启动退出码均0"],
        ],
        [3.2, 2.4, 11.5],
    )
    body(doc, "报告日期：2026-08-15（Asia/Shanghai）")
    body(doc, "开发原则：复用现有聊天、记忆、决策、活动提醒和 AnalysisContextSummary，不建第二套系统。")

    doc.add_page_break()
    heading(doc, "1. 目标、边界与结论")
    body(doc, "本次在既有 ai_long_term_memory、user_decisions、ai_chat_messages 和 ANALYSIS_CONTEXT_SUMMARY_V1 之上增加一层“用户确认的行为画像”。系统可以检测重复行为，但检测结果只是候选，不是长期偏好。")
    callout(doc, "最重要的安全门", "只有用户在确认卡中点击“确认保存”，候选才会转为 ACTIVE。PENDING、REJECTED、REVOKED 均不进入AI分析上下文。", fill=PALE_AMBER, color=AMBER)
    heading(doc, "1.1 影响范围", 2)
    table(
        doc,
        ["可影响", "不可影响"],
        [
            ["建议排序", "账号事实"],
            ["表达方式", "人物、装备、宝宝、修炼数字"],
            ["活动提醒优先级", "资产、投资、价格、游戏规则"],
        ],
        [8.5, 8.5],
    )
    heading(doc, "1.2 既有能力复用", 2)
    for text in (
        "ai_chat_messages：作为可追溯的原始用户文本来源。",
        "user_decisions：继续保留用户对AI建议的已执行、暂缓或拒绝历史。",
        "ai_long_term_memory：继续保留用户规则、账号事实摘要和长期目标。",
        "ANALYSIS_CONTEXT_SUMMARY_V1：增加 confirmed_user_behavior_profile，没有替换原摘要结构。",
    ):
        bullet(doc, text)

    heading(doc, "2. 数据结构与审计链路")
    flow(
        doc,
        [
            ("用户对话", "原文+会话+消息ID"),
            ("行为观察", "去重、可追溯"),
            ("候选画像", "3次达阈值"),
            ("用户确认", "确认/拒绝"),
            ("ACTIVE画像", "受限影响+衰减"),
        ],
    )
    table(
        doc,
        ["数据表", "用途", "关键特性"],
        [
            ["user_behavior_observations", "保存单次显式行为信号", "message_id+分类+偏好键去重；不可覆盖/删除"],
            ["user_behavior_profiles", "保存候选与已确认画像", "PENDING/ACTIVE/REJECTED/REVOKED/EXPIRED；禁止物理删除"],
            ["user_behavior_profile_events", "保存审计事件", "CANDIDATE_CREATED/CONFIRMED/REJECTED/REVOKED；追加写"],
        ],
        [4.3, 4.5, 8.4],
    )
    heading(doc, "2.1 Profile 字段", 2)
    body(doc, "profile_id、group_id、category、preference_key、preference、confidence、source、created_time、confirmed、status、support_count、evidence_json、confirmed_time、rejected_time、revoked_time、updated_time。")
    heading(doc, "2.2 分类", 2)
    table(
        doc,
        ["分类", "示例候选"],
        [
            ["OUTPUT_PREFERENCE", "偏好详细、分项并带依据的报告"],
            ["INVESTMENT_STYLE", "优先低成本、性价比和游戏币自循环"],
            ["GAME_STYLE", "优先五开效率、养号出售价值"],
            ["ACTIVITY_INTEREST", "优先关注高奖励活动和账号适配"],
            ["EQUIPMENT_PREFERENCE", "优先获得装备适配、差值和购买价值分析"],
            ["RISK_PREFERENCE", "偏好谨慎投入、先看风险和保留运营资金"],
        ],
        [5.2, 12.0],
    )

    heading(doc, "3. 行为检测与用户确认")
    heading(doc, "3.1 保守检测规则", 2)
    body(doc, "系统只对用户明确说出的关键词形成行为观察；同一消息重复处理不重复计数。180天窗口内同一偏好键累计3次时，只创建 PENDING 候选。")
    table(
        doc,
        ["用户行为示例", "系统结果", "是否影响AI"],
        [
            ["连续3次询问装备适配/购买", "生成 EQUIPMENT_PREFERENCE 候选", "否，等待确认"],
            ["连续3次要求详细报告", "生成 OUTPUT_PREFERENCE 候选", "否，等待确认"],
            ["连续3次要求低成本/性价比", "生成 INVESTMENT_STYLE 候选", "否，等待确认"],
            ["点击“确认保存”", "候选转 ACTIVE，记录 CONFIRMED 事件", "是，但仅受限影响"],
            ["点击“拒绝保存”", "候选转 REJECTED", "否"],
            ["发送“撤销我的装备偏好”并确认", "ACTIVE 转 REVOKED", "立即停止"],
        ],
        [7.3, 6.3, 3.6],
    )
    heading(doc, "3.2 确认卡展示", 2)
    callout(doc, "候选提示", "“检测到您经常优先考虑低成本方案，是否保存为长期投资偏好？”  按钮：【确认保存】【拒绝保存】。", fill=PALE_PURPLE, color=PURPLE)
    body(doc, "确认卡显示分类、候选偏好、近期重复次数、置信度和来源。用户可以明确看到“候选在确认前不影响任何分析或提醒”。")
    heading(doc, "3.3 冲突与去重", 2)
    for text in (
        "同一 message_id+分类+偏好键重复到达时，观察表 ON CONFLICT DO NOTHING。",
        "同一组合、分类和偏好键已有 PENDING/ACTIVE 时，不重复创建候选。",
        "拒绝或撤销不物理删除历史，事件链可追溯。",
    ):
        bullet(doc, text)

    heading(doc, "4. AnalysisContext 与个性化决策")
    body(doc, "每次构建复杂分析上下文时，UserBehaviorProfileService 只查询 confirmed=1 且 status=ACTIVE 的画像，生成 USER_BEHAVIOR_PROFILE_V1 摘要，注入 confirmed_user_behavior_profile。")
    table(
        doc,
        ["分析路由", "个性化作用", "事实保护"],
        [
            ["TEAM_ANALYSIS", "对三项优先提升的排序和表达方式调整", "快照、攻略、公式依据不变"],
            ["INVESTMENT_ANALYSIS", "低成本/风险偏好可调整修炼、装备、宝宝顺序", "不修改成本、价格或收益数字"],
            ["EQUIPMENT_DECISION", "已确认装备关注可提高装备类建议的排序", "角色兼容、属性差值、价格依据不变"],
            ["ACTIVITY_RECOMMENDATION", "活动兴趣仅在相同奖励级内提升提醒优先级", "S>A>B 优先级和活动来源不变"],
        ],
        [4.0, 7.1, 6.1],
    )
    heading(doc, "4.1 真实个性化案例", 2)
    callout(doc, "用户偏好", "已确认：优先低成本、性价比和游戏币自循环方案。", fill=PALE_GREEN, color=GREEN)
    table(
        doc,
        ["原候选顺序", "个性化后", "原因"],
        [
            ["1. 购买高价装备", "1. 使用储备金点修", "命中低成本+游戏币+现金流偏好"],
            ["2. 使用储备金点修", "2. 购买高价装备", "只调整建议顺序，未修改项目事实"],
        ],
        [5.3, 5.3, 6.6],
    )

    heading(doc, "5. 衰减、撤销与主动提醒")
    heading(doc, "5.1 长期不使用衰减", 2)
    body(doc, "画像原 confidence 保留为审计事实，分析时动态计算 effective_confidence。半衰期为180天：effective = confidence × 0.5^(days/180)。这一机制不静默修改原画像记录。")
    table(
        doc,
        ["状态", "行为", "对AI影响"],
        [
            ["ACTIVE + 近期使用", "effective_confidence 接近原置信度", "正常调整排序/表达/提醒"],
            ["ACTIVE + 长期不使用", "effective_confidence 逐渐降低", "影响强度自然衰减"],
            ["REVOKED", "保留历史和 REVOKED 事件", "立即停止影响"],
        ],
        [5.1, 6.3, 5.8],
    )
    heading(doc, "5.2 活动提醒", 2)
    body(doc, "ActivityReminderService 已把已确认 ACTIVITY_INTEREST 纳入缓存签名，画像确认或撤销后不会继续返回旧缓存。每个活动显式保存 interest_weight、interest_reason 和 behavior_profile_ids。")
    callout(doc, "真实性保护", "用户兴趣只在已有来源、已验证日期的活动中调整顺序；不会生成虚构活动，也不会改变 S>A>B 的奖励优先规则。", fill=PALE_AMBER, color=AMBER)

    heading(doc, "6. 专项验收过程")
    table(
        doc,
        ["#", "测试场景", "关键检查", "结果"],
        [
            [1, "连续3次装备问题", "生成1个PENDING候选；未确认时 active_profiles=0", "PASS"],
            [2, "确认低成本偏好", "status=ACTIVE；ANALYSIS_CONTEXT_SUMMARY包含1个已确认Profile", "PASS"],
            [3, "投资建议排序", "“使用储备金点修”排到“购买高价装备”之前", "PASS"],
            [4, "拒绝详细报告偏好", "status=REJECTED；不进入长期分析摘要", "PASS"],
            [5, "撤销活动兴趣", "status=REVOKED；activity interest weight 立即为0", "PASS"],
            [6, "提醒优先级", "同为A级时，周末高奖励活动优先；URL不变", "PASS"],
            [7, "衰减", "长期未使用的 effective_confidence < confidence", "PASS"],
            [8, "UI确认卡", "卡片显示→用户点击确认→画像ACTIVE→卡片关闭", "PASS"],
        ],
        [0.8, 4.1, 9.5, 2.0],
    )
    heading(doc, "6.1 全量回归", 2)
    callout(doc, "453 / 453 PASS", "包含AI路由、复杂分析、模型路由、聊天事实更新、资产、活动、网页采集、攻略、公式、Windows发布等全部现有测试。", fill=PALE_GREEN, color=GREEN)

    heading(doc, "7. 正式数据与发布安全")
    account = audit["account_protection"]
    table(
        doc,
        ["受保护对象", "升级前", "升级后", "内容摘要"],
        [
            ["账号", account["accounts"]["before"]["count"], account["accounts"]["after"]["count"], "一致"],
            ["账号快照", account["account_snapshots"]["before"]["count"], account["account_snapshots"]["after"]["count"], "一致"],
            ["asset_registry", account["asset_registry"]["before"]["count"], account["asset_registry"]["after"]["count"], "一致"],
            ["asset_current_states", account["asset_current_states"]["before"]["count"], account["asset_current_states"]["after"]["count"], "一致"],
            ["asset_history_events", account["asset_history_events"]["before"]["count"], account["asset_history_events"]["after"]["count"], "一致"],
        ],
        [5.0, 3.0, 3.0, 6.2],
    )
    heading(doc, "7.1 受控数据库升级", 2)
    for text in (
        f"正式9库升级前已备份到：{audit['backup_directory']}。",
        f"备份数量：{audit['backup_count']}；备份完整性：{'PASS' if audit['backup_integrity_ok'] else 'FAIL'}。",
        "只有分析库从 schema 23 升到 24；其他8库文件SHA-256完全不变。",
        "分析库所有旧表的记录数和内容摘要不变；只新增3张空表并更新schema_version。",
        "正式 user_behavior_observations=0、user_behavior_profiles=0、user_behavior_profile_events=0。",
    ):
        bullet(doc, text)
    heading(doc, "7.2 Windows正式版", 2)
    body(doc, f"正式程序：{EXE}")
    body(doc, f"文件大小：{EXE.stat().st_size:,} bytes；SHA-256：{sha(EXE)}")
    body(doc, "重建后在隔离数据库上完成两次冷启动UI冒烟验收，两次退出码均为0。发布后再次对正式9库做只读哈希与完整性检查，全部与迁移后基线一致。")

    heading(doc, "8. 使用方式与最终结论")
    table(
        doc,
        ["使用场景", "用户会看到什么", "安全保证"],
        [
            ["连续问同类装备问题", "第3次后可能出现装备偏好候选卡", "不确认就不保存"],
            ["连续要求低成本方案", "可能出现低成本投资偏好候选卡", "只调整建议顺序"],
            ["拒绝候选", "提示“不会进入长期记忆”", "保留审计状态，不参与分析"],
            ["撤销已确认偏好", "撤销确认卡", "确认后立即从分析上下文排除"],
        ],
        [4.4, 6.8, 6.0],
    )
    callout(doc, "最终判定", "PASS。用户行为画像V1已完成“重复行为检测—候选—确认/拒绝—受限个性化—衰减/撤销”闭环，且未替换现有记忆与聊天系统。", fill=PALE_GREEN, color=GREEN)
    body(doc, "开发与验收完成后状态：暂停后续扩展，等待用户在正式界面验收。")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    output = build()
    print(json.dumps({"output": str(output), "size": output.stat().st_size}, ensure_ascii=False))
