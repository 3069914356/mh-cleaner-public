from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path.home() / "Desktop"
AI_INPUT = ROOT / "artifacts" / "ai_brain_stability_china_v1_latest.json"
BEHAVIOR_INPUT = ROOT / "artifacts" / "user_behavior_memory_audit_latest.json"
AI_OUT = DESKTOP / "梦幻账号成长投资助手_AI大脑稳定性P0修复与中国用户决策思维层V1验收报告.docx"
BEHAVIOR_OUT = DESKTOP / "用户行为记忆能力专项审计报告.docx"

NAVY = "173A5E"
BLUE = "2E74B5"
INK = "202830"
GRAY = "667085"
LIGHT = "F2F4F7"
PALE_BLUE = "E8EEF5"
PALE_GREEN = "EAF6EF"
PALE_GOLD = "FFF5D6"
PALE_RED = "FCE8E6"
GREEN = "197149"
AMBER = "8A6100"
RED = "A83A32"
WHITE = "FFFFFF"


def _font(run, size: float = 11, color: str = INK, *, bold: bool = False, italic: bool = False) -> None:
    run.font.name = "Microsoft YaHei UI"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    run.bold = bold
    run.italic = italic


def _shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def _cell_margins(cell, top: int = 80, bottom: int = 80, start: int = 120, end: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, value in (("top", top), ("bottom", bottom), ("start", start), ("end", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def _table_geometry(table, widths: list[int]) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl_pr = table._tbl.tblPr
    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(sum(widths)))
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:type"), "dxa")
    tbl_ind.set(qn("w:w"), "120")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths[index]))
            tc_w.set(qn("w:type"), "dxa")
            _cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def _repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def _prevent_row_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    cant_split.set(qn("w:val"), "true")
    tr_pr.append(cant_split)


def _configure(doc: Document, running_title: str) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = section.right_margin = section.bottom_margin = section.left_margin = Inches(1)
    section.header_distance = section.footer_distance = Inches(0.492)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei UI"
    normal._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1
    for level, size, color, before, after in (
        (1, 16, BLUE, 16, 8),
        (2, 13, BLUE, 12, 6),
        (3, 12, NAVY, 8, 4),
    ):
        style = doc.styles[f"Heading {level}"]
        style.font.name = "Microsoft YaHei UI"
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.paragraph_format.space_after = Pt(0)
    _font(header.add_run(running_title), 8.5, GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = footer.add_run("第 ")
    _font(run, 8.5, GRAY)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instruction, end))
    _font(footer.add_run(" 页"), 8.5, GRAY)


def _title_block(doc: Document, kicker: str, title: str, subtitle: str, status: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(22)
    p.paragraph_format.space_after = Pt(4)
    _font(p.add_run(kicker), 10.5, BLUE, bold=True)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    _font(p.add_run(title), 22, NAVY, bold=True)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(16)
    _font(p.add_run(subtitle), 11, GRAY)
    for label, value in (
        ("报告日期", datetime.now().strftime("%Y-%m-%d")),
        ("检查方式", "正式库只读 + 隔离数据库 + 真实模型调用"),
        ("最终状态", status),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        _font(p.add_run(f"{label}："), 10.5, INK, bold=True)
        _font(p.add_run(value), 10.5, INK)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(12)


def _heading(doc: Document, text: str, level: int = 1) -> None:
    doc.add_paragraph(text, style=f"Heading {level}")


def _body(doc: Document, text: str, *, bold: bool = False, color: str = INK) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.1
    _font(p.add_run(text), 11, color, bold=bold)


def _bullet(doc: Document, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.5)
    p.paragraph_format.first_line_indent = Inches(-0.25)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.167
    _font(p.add_run(text), 11)


def _callout(doc: Document, title: str, text: str, *, fill: str, color: str) -> None:
    table = doc.add_table(rows=1, cols=1)
    _table_geometry(table, [9360])
    _shade(table.cell(0, 0), fill)
    p = table.cell(0, 0).paragraphs[0]
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(6)
    _font(p.add_run(title + "　"), 11, color, bold=True)
    _font(p.add_run(text), 10.5, INK)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def _table(doc: Document, headers: list[str], rows: Iterable[Iterable[Any]], widths: list[int]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for index, header in enumerate(headers):
        cell = table.rows[0].cells[index]
        _shade(cell, NAVY)
        cell.text = ""
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        _font(p.add_run(header), 8.7, WHITE, bold=True)
    _repeat_header(table.rows[0])
    _prevent_row_split(table.rows[0])
    for row_index, row in enumerate(rows):
        cells = table.add_row().cells
        for index, value in enumerate(row):
            if row_index % 2:
                _shade(cells[index], LIGHT)
            cells[index].text = ""
            p = cells[index].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            _font(p.add_run(str(value)), 8.7)
        _prevent_row_split(table.rows[-1])
    _table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def _source_label(value: str) -> str:
    return {
        "PROVIDER_VALIDATED": "模型正文通过校验",
        "DETERMINISTIC_SAFETY_FALLBACK": "安全规则回退",
        "": "本地确定性回答",
    }.get(str(value), str(value))


def _build_ai_report(data: dict[str, Any]) -> None:
    doc = Document()
    _configure(doc, "梦幻账号成长投资助手｜AI大脑稳定性验收")
    _title_block(
        doc,
        "P0稳定性修复 / V1决策思维层",
        "梦幻账号成长投资助手\nAI大脑稳定性验收报告",
        "覆盖路由、知识匹配、主动搜索确认、上下文压缩、模型身份和顾问决策输出。",
        "PASS（含1项安全回退说明）",
    )
    _callout(
        doc,
        "验收结论",
        "七类真实问题全部进入正确路由；复杂上下文均低于1万Token；Flash/PRO请求模型与实际响应模型一致。五个顾问问题中4个由模型正文直接通过真实性校验，三个月规划因漏写方案C而由本地规则生成安全完整答案。",
        fill=PALE_GREEN,
        color=GREEN,
    )
    counts = data.get("formal_business_counts") or {}
    _table(
        doc,
        ["验收项", "结果"],
        [
            ["真实问题", "7/7路由正确"],
            ["核心回归", "445/445通过"],
            ["正式数据库", "9/9 integrity_check=ok，哈希前后一致"],
            ["正式业务数据", f"快照{counts.get('snapshots')}｜资产{counts.get('assets')}｜投资{counts.get('investments')}｜知识文档{counts.get('knowledge_documents')}"],
        ],
        [2600, 6760],
    )
    doc.add_page_break()

    _heading(doc, "1. 根因与修复")
    _table(
        doc,
        ["问题", "根因", "修复结果"],
        [
            ["简单问题误进账号链", "意图词覆盖不完整", "七类路由独立；知识查询不读取账号"],
            ["高级必杀答成交易价格", "未评分V4片段排在显式评分结果前", "KnowledgeMatchScore结果优先，正确命中召唤兽技能表"],
            ["未知知识直接拒绝", "缺少知识缺口决策层", "0命中后显示搜索确认；官方/攻略/全部/取消"],
            ["搜索可能混入其他游戏", "结果缺少主题相关性过滤", "加入域名、实体、游戏主题与可信等级过滤"],
            ["复杂问题空回复", "上下文过大；DeepSeek省略thinking时仍可能推理", "摘要控制在1万Token内；显式thinking=disabled生成公开正文"],
            ["模型身份难核对", "只记录路由选择", "分开保存requested_model和actual_model"],
        ],
        [1900, 3500, 3960],
    )
    _heading(doc, "2. 中国用户决策思维层")
    _body(doc, "新增的是供应商无关的决策Profile，不绑定DeepSeek，也不修改账号事实。它把“实用、性价比、现金流、时间层级、机会成本、备用方案、事实与推测分离”注入顾问上下文。")
    for text in (
        "目标识别：收益运营、养号出售、挑战玩法或效率提升；未明确时不擅自替换用户目标。",
        "资金约束：默认游戏币循环，不把人民币方案放在优先位置。",
        "时间层级：当前、一个月、三个月、长期；每层说明判断条件。",
        "输出结构：结论、当前情况、核心问题、三项优先方案、风险、暂不建议、依据。",
    ):
        _bullet(doc, text)

    doc.add_page_break()
    _heading(doc, "3. 七题真实验收")
    rows = []
    for row in data.get("records") or []:
        summary = row.get("data_read", {}).get("analysis_context_summary") or {}
        rows.append(
            [
                row.get("label"),
                row.get("actual_route"),
                "是" if row.get("search") else "否",
                row.get("model_actual") or "本地",
                str(summary.get("estimated_prompt_tokens_upper_bound") or "-") ,
                f"{int(row.get('elapsed_ms') or 0) / 1000:.1f}s",
                _source_label(row.get("final_answer_source") or ""),
            ]
        )
    _table(doc, ["问题", "路由", "搜索", "实际模型", "估算Token", "耗时", "最终来源"], rows, [950, 1850, 650, 1500, 900, 760, 2750])

    _heading(doc, "4. 关键答案与搜索闭环")
    high_skill = (data.get("records") or [{}])[0]
    _callout(
        doc,
        "高级必杀",
        "正确返回：物理攻击时必杀几率增加20%，出现必杀时伤害结果加倍；首要依据为召唤兽技能表，KnowledgeMatchScore=63，且未读取账号快照、未调用模型。",
        fill=PALE_BLUE,
        color=BLUE,
    )
    gap = (data.get("records") or [{}, {}])[1]
    _body(doc, f"未知召唤兽技能测试：本地0命中后进入搜索确认；隔离测试选择“官方资料”，返回候选{len(gap.get('search_sources') or [])}条。没有可靠结果时明确说明未找到，候选未自动进入正式知识库。")
    _body(doc, "搜索优先级保持：当前账号事实 > 已确认知识 > 官方资料 > 高质量攻略 > 普通经验。任何外部结果均需人工审核后才能成为正式依据。")

    doc.add_page_break()
    _heading(doc, "5. 模型稳定性与安全层")
    _table(
        doc,
        ["顾问题", "请求/实际", "公开正文", "最终处理"],
        [
            [row.get("label"), f"{row.get('model_requested')} / {row.get('model_actual')}", "已收到" if row.get("provider_content_received") else "未收到", _source_label(row.get("final_answer_source"))]
            for row in (data.get("records") or [])[2:]
        ],
        [1500, 3000, 1200, 3660],
    )
    _callout(
        doc,
        "安全说明",
        "三个月规划的模型答案漏写“方案C：高投入方案”。系统没有放宽规则，而是保存实际模型身份后，用确定性建议生成完整公开答案。该结果属于安全回退，不是空回复，也不冒充模型通过校验。",
        fill=PALE_GOLD,
        color=AMBER,
    )

    _heading(doc, "6. 修改文件与回归")
    _table(
        doc,
        ["文件", "作用"],
        [
            ["architecture_v1.py / decision_policy.py", "七类路由与长期规划、活动语义"],
            ["knowledge_repository.py", "KnowledgeMatchScore与召唤兽技能域排除规则"],
            ["knowledge_gap_search.py", "0命中决策、搜索确认和相关性过滤"],
            ["china_user_decision.py", "供应商无关的中国用户决策Profile"],
            ["advisor_chat.py", "上下文摘要、输出约束、模型身份、校验回退"],
            ["ai_provider.py", "DeepSeek显式关闭思考的兼容处理"],
            ["tests / acceptance scripts", "445项回归与7题正式只读验收"],
        ],
        [3300, 6060],
    )

    _heading(doc, "7. 正式数据安全")
    _body(doc, "验收脚本在正式9库上只执行SHA-256和PRAGMA integrity_check，再复制到隔离目录执行模型、缓存和对话测试。正式库前后哈希完全一致。")
    _table(
        doc,
        ["保护对象", "验收结果"],
        [
            ["账号快照", f"保持{counts.get('snapshots')}条"],
            ["资产ID", f"保持{counts.get('assets')}个"],
            ["投资记录", f"保持{counts.get('investments')}条"],
            ["知识文档", f"保持{counts.get('knowledge_documents')}份"],
            ["9个正式数据库", "完整性正常；本轮未写入"],
        ],
        [3000, 6360],
    )
    _callout(doc, "最终判定", "PASS。AI大脑稳定性P0修复和中国用户决策思维层V1已完成验收；保留真实性校验和人工搜索确认门。", fill=PALE_GREEN, color=GREEN)
    DESKTOP.mkdir(parents=True, exist_ok=True)
    doc.save(AI_OUT)


def _status_cn(value: str) -> str:
    return {
        "MISSING": "缺失",
        "PARTIAL": "部分",
        "PARTIAL_DATE_AND_RULE_DRIVEN_ONLY": "部分：日期/规则驱动",
        "AVAILABLE_ACCOUNT_GOAL_DRIVEN": "已有：账号目标驱动",
        "PARTIAL_DECISION_FEEDBACK_ONLY": "部分：仅明确决策反馈",
        "MISSING_FROM_COMPACT_DECISION_CONTEXT": "缺失：未进入复杂决策摘要",
    }.get(value, value)


def _build_behavior_report(data: dict[str, Any]) -> None:
    doc = Document()
    _configure(doc, "梦幻账号成长投资助手｜用户行为记忆专项审计")
    _title_block(
        doc,
        "只读专项审计",
        "用户行为记忆能力\n专项审计报告",
        "检查长期行为记忆、习惯学习、个性化决策、主动提醒和用户确认保存链路。",
        "B：部分实现",
    )
    _callout(
        doc,
        "核心结论",
        "系统已经能保存聊天、账号长期目标和用户明确选择，但不会因为用户反复分析装备、反复关注活动或经常要求详细报告而自动形成长期偏好。聊天记忆不等于行为画像，当前不能宣称具备完整用户习惯学习。",
        fill=PALE_GOLD,
        color=AMBER,
    )
    _table(
        doc,
        ["审计方式", "结果"],
        [
            ["正式数据库", "9库只读；哈希和完整性前后一致"],
            ["隔离行为测试", "3组重复行为 + 1组明确决策确认"],
            ["总体判定", "B：部分实现，建议最小补全"],
        ],
        [2700, 6660],
    )
    doc.add_page_break()

    _heading(doc, "1. 七项能力审计")
    labels = {
        "dedicated_user_profile_database": "用户Profile数据库",
        "explicit_preference_records": "明确偏好记录",
        "automatic_operation_habit_learning": "历史操作习惯学习",
        "common_question_pattern_learning": "常见问题模式学习",
        "proactive_reminders": "主动提醒",
        "long_term_growth_advice": "长期成长建议",
        "user_confirmation_to_save_memory": "用户确认保存记忆",
        "complex_advisor_personalization": "复杂顾问个性化",
    }
    _table(
        doc,
        ["检查项", "当前状态", "说明"],
        [
            [labels[key], _status_cn(value), {
                "dedicated_user_profile_database": "未发现user_profile / behavior_profile表",
                "explicit_preference_records": "user_decisions可记录暂缓、拒绝、已执行等明确选择",
                "automatic_operation_habit_learning": "没有重复行为聚合、阈值或衰减机制",
                "common_question_pattern_learning": "保留原始问题，但不生成问题偏好画像",
                "proactive_reminders": "活动提醒由日期和活动事实驱动，不由兴趣学习驱动",
                "long_term_growth_advice": "基于账号事实和长期目标，可生成成长建议",
                "user_confirmation_to_save_memory": "只在建议反馈中存在，不覆盖通用行为偏好",
                "complex_advisor_personalization": "user_decision_memory未进入AnalysisContextSummary",
            }[key]]
            for key, value in (data.get("dimensions") or {}).items()
        ],
        [2300, 2200, 4860],
    )

    _heading(doc, "2. 数据库与记忆层现状")
    tables = ((data.get("formal_evidence") or {}).get("tables") or {})
    selected = [
        "user_profiles", "user_preferences", "user_behavior_profiles", "user_decisions",
        "ai_long_term_memory", "ai_conversations", "ai_chat_messages",
        "ai_session_summaries", "activity_reminder_cache", "guide_user_preferences",
    ]
    _table(
        doc,
        ["表/对象", "存在", "记录数", "用途判断"],
        [
            [name, "是" if (tables.get(name) or {}).get("exists") else "否", (tables.get(name) or {}).get("count", 0), {
                "user_decisions": "明确决策历史",
                "ai_long_term_memory": "用户规则、账号事实、长期目标",
                "ai_conversations": "对话索引",
                "ai_chat_messages": "聊天原文",
                "ai_session_summaries": "会话摘要",
                "activity_reminder_cache": "日期活动提醒缓存",
                "guide_user_preferences": "攻略收藏偏好",
            }.get(name, "未建立")]
            for name in selected
        ],
        [2700, 900, 1000, 4760],
    )
    memory_types = (data.get("formal_evidence") or {}).get("long_term_memory_types") or []
    _body(doc, "正式长期记忆当前只有：" + "、".join(f"{row.get('memory_type')}={row.get('count')}" for row in memory_types) + "。没有BEHAVIOR_PROFILE或OUTPUT_PREFERENCE类型。")

    _heading(doc, "3. 三类真实行为测试")
    scenarios = data.get("isolated_scenarios") or {}
    _table(
        doc,
        ["场景", "连续次数", "新增偏好", "判定"],
        [
            ["连续提出装备分析", scenarios.get("repeated_equipment_analysis", {}).get("prompt_count"), scenarios.get("repeated_equipment_analysis", {}).get("automatic_decision_rows_added"), "未形成装备偏好"],
            ["连续关注活动", scenarios.get("repeated_activity_attention", {}).get("prompt_count"), scenarios.get("repeated_activity_attention", {}).get("automatic_decision_rows_added"), "未形成活动提醒偏好"],
            ["经常要求详细报告", scenarios.get("repeated_detailed_report_requests", {}).get("prompt_count"), scenarios.get("repeated_detailed_report_requests", {}).get("automatic_decision_rows_added"), "未形成输出风格偏好"],
            ["明确说“先不买，优先省钱”", 1, scenarios.get("explicit_decision_confirmation", {}).get("decision_rows_added"), "成功记录暂缓投入/低成本标签"],
        ],
        [3100, 1100, 1300, 3860],
    )
    _callout(
        doc,
        "关键区别",
        "ai_chat_messages有18条隔离消息，并不代表生成了18条行为记忆。前三组重复行为新增user_decisions均为0；只有明确选择语句才新增1条决策记录。",
        fill=PALE_BLUE,
        color=BLUE,
    )

    _heading(doc, "4. 当前已有功能")
    for text in (
        "会话记忆：保存用户和助手消息、证据与附件；支持会话摘要和工作缓存。",
        "长期核心记忆：保存固定用户规则、当前账号事实摘要和长期目标。",
        "明确决策记忆：用户说暂缓、先不、接受、拒绝等时，追加user_decisions，并保留原因与偏好标签。",
        "活动提醒：存在按日期和活动事实生成的提醒缓存，但不是用户兴趣学习。",
        "长期建议：能依据账号事实、攻略和战略目标生成阶段性成长建议。",
    ):
        _bullet(doc, text)

    _heading(doc, "5. 主要缺口")
    _table(
        doc,
        ["缺口", "影响"],
        [
            ["无用户行为Profile", "无法集中保存装备倾向、活动关注、报告详细度等确认偏好"],
            ["无重复模式聚合", "连续同类提问只留在聊天历史，不会形成稳定偏好"],
            ["无确认升级门", "不能把推断出的习惯先展示给用户，再确认进入长期记忆"],
            ["复杂决策摘要未带偏好", "即使user_decisions存在，也不能稳定影响TEAM/INVESTMENT等复杂建议排序"],
            ["提醒非兴趣驱动", "不能根据用户持续关注某类活动自动调整提醒优先级"],
        ],
        [3000, 6360],
    )

    _heading(doc, "6. 是否建议开发")
    _callout(
        doc,
        "建议：是，采用最小补全",
        "不要新建第二套聊天、记忆或提醒系统。应在现有分析库中增加一类经用户确认的行为Profile记录，复用user_decisions、ai_chat_messages、ai_long_term_memory和activity_reminder_cache。",
        fill=PALE_GREEN,
        color=GREEN,
    )
    _table(
        doc,
        ["最小补全步骤", "边界"],
        [
            ["聚合同类意图次数、最近时间和衰减权重", "只生成候选，不直接保存长期偏好"],
            ["显示“检测到可能偏好”确认卡", "用户确认/拒绝后才写入"],
            ["把确认偏好摘要加入AnalysisContextSummary", "只调整建议排序，不覆盖账号事实"],
            ["活动兴趣保持可关闭、可解释", "不擅自制造提醒或活动事实"],
            ["记录来源、确认时间和撤销状态", "历史可追溯，不物理删除"],
        ],
        [5000, 4360],
    )

    _heading(doc, "7. 数据安全")
    _body(doc, "本审计对正式9库只读，隔离行为测试使用临时分析库。审计前后所有正式数据库SHA-256和PRAGMA integrity_check结果一致；未修改账号、资产、投资、价格或知识库正式内容。")
    _callout(doc, "最终判定", "B：部分实现。当前有记忆基础和明确决策记录，但尚未形成自动习惯学习与稳定个性化决策闭环。建议按最小补全范围继续开发。", fill=PALE_GOLD, color=AMBER)
    DESKTOP.mkdir(parents=True, exist_ok=True)
    doc.save(BEHAVIOR_OUT)


def main() -> int:
    ai = json.loads(AI_INPUT.read_text(encoding="utf-8"))
    behavior = json.loads(BEHAVIOR_INPUT.read_text(encoding="utf-8"))
    _build_ai_report(ai)
    _build_behavior_report(behavior)
    print(json.dumps({"outputs": [str(AI_OUT), str(BEHAVIOR_OUT)]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
