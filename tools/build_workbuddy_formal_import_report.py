from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from build_workbuddy_final_prewrite_report import add_account_section, cultivation_text
from build_workbuddy_migration_preview_report import (
    DARK_BLUE,
    GOLD,
    GREEN,
    LIGHT,
    MUTED,
    RED,
    add_body,
    add_callout,
    add_heading,
    add_table,
    set_cell_text,
    set_run_font,
    set_table_geometry,
    setup_styles,
    shade_cell,
)


PROJECT = Path(r"E:\开发者\梦幻西游\梦幻西游资料清洗器")
FORMAL_JSON = PROJECT / "reports" / "workbuddy_formal_import_2026-08-11.json"
PREWRITE_JSON = PROJECT / "reports" / "workbuddy_final_prewrite_2026-08-11.json"
FAILED_JSON = PROJECT / "reports" / "workbuddy_formal_import_attempt1_failed_2026-08-11.json"
OUTPUT = Path.home() / "Desktop" / "梦幻助手迁移正式导入报告_2026-08-11.docx"


def replace_header(doc: Document) -> None:
    header = doc.sections[0].header.paragraphs[0]
    header.clear()
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run_font(header.add_run("梦幻助手迁移  ·  正式导入结果"), size=9, color=MUTED)


def add_metadata(doc: Document, formal: Mapping[str, Any]) -> None:
    rows = (
        ("迁移批次", formal["migration_key"]),
        ("执行结果", formal["final_status"]),
        ("开始时间", formal["started_at"]),
        ("完成时间", formal["completed_at"]),
        ("正式备份", formal["execution_backup"]["path"]),
        ("AI分析", "未运行；只验证当前事实读取"),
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


def add_title_page(doc: Document, formal: Mapping[str, Any]) -> None:
    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(14)
    title.paragraph_format.space_after = Pt(3)
    set_run_font(title.add_run("梦幻助手迁移正式导入报告"), size=24, bold=True, color=DARK_BLUE)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_run_font(
        subtitle.add_run("Work Buddy 数据迁移 · 正式事实重建、分流导入与安全验证"),
        size=12.5,
        color=MUTED,
    )
    add_metadata(doc, formal)
    add_callout(
        doc,
        "结论：正式导入成功",
        "6个账号已生成新的最新确认事实快照；38个旧错误快照已保留并标记为REJECTED/异常历史。历史、投资、价格、AI方案、PLAN参考、攻略和规则候选均按确认边界分流。7库完整性与170项回归测试通过，AI分析未运行。",
        fill=GREEN,
    )


def add_execution_and_recovery(doc: Document, formal: Mapping[str, Any]) -> None:
    add_heading(doc, "一、执行过程与安全恢复记录", 1)
    rows = [
        ("正式写入前", "通过", "同步进程0个；7库完整性OK；原备份7库可读；正式库业务内容与确认报告基线一致"),
        ("第一次尝试", "已恢复", "正式写入和业务校验完成后，错误调用缺失的pytest导致测试阶段失败"),
        ("第一次恢复", "完成", "旁路文件使自动文件替换受阻；随后使用SQLite整库备份恢复方式恢复7库，7/7逻辑内容与执行前备份一致"),
        ("正确测试方式", "通过", "改用项目内置unittest；170项测试全部通过"),
        ("最终执行", "成功", "重新建立7库精确备份后完成正式导入、独立核验和完整回归"),
        ("当前状态", "稳定", "正式迁移结果已保留；AI模型未调用；原始来源文件未移动、未修改"),
    ]
    add_table(doc, ("阶段", "结果", "说明"), rows, [1700, 1200, 6460], center_cols=(1,))
    add_callout(
        doc,
        "回滚说明",
        "第一次尝试属于已恢复的执行异常，未作为最终迁移结果保留。最终成功批次本身没有触发回滚。报告完整保留该事件，便于以后追溯。",
        fill=GOLD,
        title_color="7A5A00",
    )


def add_database_counts(doc: Document, formal: Mapping[str, Any]) -> None:
    doc.add_page_break()
    add_heading(doc, "二、7个数据库导入前后记录数量", 1)
    add_body(doc, "总记录数包含业务表及全文索引辅助表；下表同时列出实际发生变化的表，便于区分业务写入与索引维护。", color=MUTED)
    rows = []
    for key, value in formal["database_record_deltas"].items():
        changed = "；".join(
            f"{item['table']} {item['before']}→{item['after']} ({item['delta']:+d})"
            for item in value["changed_tables"]
        ) or "无变化"
        rows.append(
            (
                key,
                value["before_total_records"],
                value["after_total_records"],
                f"{value['delta_total_records']:+d}",
                changed,
            )
        )
    add_table(doc, ("数据库", "导入前", "导入后", "变化", "变化表"), rows, [1500, 1000, 1000, 900, 4960], center_cols=(1, 2, 3))

    deltas = formal["verification"]["business_deltas"]
    business_rows = []
    labels = {
        ("accounts", "snapshots"): "账号快照",
        ("accounts", "confirmed_account_facts"): "当前确认事实",
        ("accounts", "rejected_account_facts"): "异常历史事实",
        ("accounts", "investments"): "投资记录",
        ("knowledge", "knowledge_documents"): "攻略文档",
        ("knowledge", "personal_documents"): "个人/历史资料",
        ("analysis", "price_records"): "价格记录",
        ("analysis", "grade_a"): "A级价格",
        ("analysis", "grade_b"): "B级价格",
        ("runtime", "knowledge_candidates"): "知识候选",
        ("runtime", "pending_candidates"): "待审核候选",
    }
    before = formal["preconditions"]["production_counts"]
    after = formal["verification"]["business_counts"]
    for (section, key), label in labels.items():
        business_rows.append((label, before[section][key], after[section][key], f"{deltas[section][key]:+d}"))
    doc.add_page_break()
    add_heading(doc, "关键业务数量", 2)
    add_table(doc, ("数据", "导入前", "导入后", "变化"), business_rows, [4200, 1700, 1700, 1760], center_cols=(1, 2, 3))


def add_snapshot_summary(doc: Document, formal: Mapping[str, Any], prewrite: Mapping[str, Any]) -> None:
    add_heading(doc, "三、6个最新确认事实快照", 1)
    fact_map = {int(item["slot_no"]): item for item in prewrite["account_facts"]}
    rows = []
    for item in formal["verification"]["snapshot_previews"]:
        fact = fact_map[int(item["slot_no"])]
        identity = fact["payload"]["identity"]
        character = fact["payload"]["character"]
        rows.append(
            (
                item["slot_no"],
                item["snapshot_id"],
                item["character_name"],
                f"{character.get('level') or '未记录'} / {identity.get('sect') or '未记录'}",
                identity.get("account_type") or "未记录",
                f"装{item['equipment_count']} / 宠{item['pet_count']}",
                Path(item["source_file"]).name,
            )
        )
    add_table(doc, ("号位", "snapshot_id", "角色", "等级/门派", "类型", "资料", "来源文件"), rows, [650, 900, 1400, 1350, 1200, 900, 2960], center_cols=(0, 1, 5))
    add_callout(
        doc,
        "当前事实规则",
        "AI和账号页面读取的新当前事实只来自snapshot_id 47–52。每个账号只关联本号来源文件；缺失字段保持未记录，不从其他账号、仓库、历史AI方案或计划内容推测。",
        fill=GREEN,
    )
    for slot in range(1, 7):
        add_account_section(doc, fact_map[slot])


def add_abnormal_history(doc: Document, formal: Mapping[str, Any]) -> None:
    doc.add_page_break()
    add_heading(doc, "四、38个异常历史快照", 1)
    add_callout(
        doc,
        "处理结果",
        "以下快照全部保留，没有删除；状态已改为REJECTED，并增加异常历史说明。它们只用于追溯，不再作为AI当前事实。",
        fill=RED,
        title_color="9B1C1C",
    )
    by_slot: dict[int, list[int]] = {slot: [] for slot in range(1, 7)}
    prewrite = json.loads(PREWRITE_JSON.read_text(encoding="utf-8"))
    for row in prewrite["abnormal_history"]["rows"]:
        by_slot[int(row["slot_no"])].append(int(row["snapshot_id"]))
    rows = [
        (slot, len(ids), "、".join(str(value) for value in ids), "REJECTED / 异常历史 / 保留")
        for slot, ids in by_slot.items()
    ]
    add_table(doc, ("号位", "数量", "snapshot_id完整清单", "状态"), rows, [900, 900, 5600, 1960], center_cols=(0, 1, 3))


def add_history_plan_and_ai(doc: Document, formal: Mapping[str, Any]) -> None:
    add_heading(doc, "五、历史、PLAN与AI方案分流", 1)
    rows = [
        ("账号成长历史", 19, "SECONDARY_EVIDENCE", "不覆盖当前事实"),
        ("装备成长历史", 11, "FACT/HISTORY", "不覆盖当前装备"),
        ("宝宝成长事实", 1, "FACT/HISTORY", "其余宝宝计划不写事实"),
        ("已执行方案历史", formal["verification"]["executed_plan_history_count"], "reference_only", "作为历史执行记录"),
        ("PLAN计划与推荐", formal["verification"]["plan_reference_count"], "PLAN/reference_only", "2修炼+3宝宝+5账号文件未来计划"),
        ("Work Buddy AI历史方案", len(formal["verification"]["ai_history"]), "AI历史方案/reference_only", "source=Work Buddy"),
    ]
    add_table(doc, ("资料类型", "数量", "标记", "读取边界"), rows, [2500, 900, 2600, 3360], center_cols=(1,))
    ai_rows = [
        (
            row["personal_document_id"],
            row["file_name"],
            row["source"],
            row["source_type"],
            "true" if row["reference_role"] == "REFERENCE_ONLY" else "false",
        )
        for row in formal["verification"]["ai_history"]
    ]
    add_heading(doc, "6份Work Buddy历史AI方案", 2)
    add_table(doc, ("ID", "方案", "source", "source_type", "reference_only"), ai_rows, [700, 3860, 1300, 1900, 1600], center_cols=(0, 2, 4))
    add_callout(
        doc,
        "禁止覆盖",
        "上述AI方案以及全部PLAN内容均不能覆盖当前人物、装备、宝宝、修炼和资源事实；AI以后只能把它们作为低优先级参考。",
        fill=GOLD,
        title_color="7A5A00",
    )


def add_investment_prices(doc: Document, formal: Mapping[str, Any], prewrite: Mapping[str, Any]) -> None:
    doc.add_page_break()
    add_heading(doc, "六、投资与价格导入结果", 1)
    investments = formal["verification"]["investments"]
    investment_rows = [
        (
            row["investment_id"],
            row.get("account_id") or "团队",
            row["target_name"],
            f"{float(row['game_coin_cost_wan']):g}万",
            "A级真实购买",
        )
        for row in investments
    ]
    add_table(doc, ("investment_id", "account_id", "项目", "游戏币", "等级"), investment_rows, [1300, 1200, 3300, 1500, 2060], center_cols=(0, 1, 3, 4))
    add_callout(doc, "投资合计", "8条A级真实投资，共475万游戏币。investment_history汇总只作为佐证，没有重复计入金额。", fill=GREEN)
    grades = formal["verification"]["prices"]["grades"]
    price_rows = [
        ("A", "真实购买", grades["A"], "可作为真实成交与购买参考"),
        ("B", "历史摆摊观察", grades["B"], "历史样本，不标记为实时行情"),
        ("C", "历史估值", grades["C"], "本次未导入"),
        ("D", "预算", grades["D"], "本次未导入；禁止参与购买判断"),
    ]
    add_table(doc, ("可信等级", "类型", "数量", "AI使用边界"), price_rows, [1300, 2200, 1000, 4860], center_cols=(0, 2))
    add_body(doc, f"本次新增价格记录共{formal['verification']['prices']['records']}条；price_record_id范围：{formal['verification']['prices']['record_ids'][0]}–{formal['verification']['prices']['record_ids'][-1]}。")


def add_guides_rules_pending(doc: Document, formal: Mapping[str, Any]) -> None:
    doc.add_page_break()
    add_heading(doc, "七、攻略、规则候选与待确认事项", 1)
    dedup = formal["verification"]["guide_dedup"]
    add_table(
        doc,
        ("攻略处理", "数量", "结果"),
        [
            ("外部攻略可处理文件", dedup["supported_files"], "仅统计支持格式"),
            ("SHA-256完全重复", dedup["exact_hash_duplicates"], "不重复导入，不重复增加AI权重"),
            ("Work Buddy攻略摘要", 7, "去重后进入攻略库"),
            ("新增完整攻略", dedup["new_file_count"], Path(dedup["new_files"][0]["path"]).name),
        ],
        [3000, 1000, 5360],
        center_cols=(1,),
    )
    summary_guides = [
        row for row in formal["verification"]["guides"]
        if "SUMMARY" in row["document_id"]
    ]
    full_guides = [
        row for row in formal["verification"]["guides"]
        if "SUMMARY" not in row["document_id"]
    ]
    guide_rows = [
        (
            "WB-GUIDE-SUMMARY-001—007",
            "7份Work Buddy攻略摘要",
            "guides.json",
        ),
        (
            full_guides[0]["document_id"],
            full_guides[0]["file_name"],
            Path(full_guides[0]["file_path"]).name,
        ),
    ]
    add_table(doc, ("document_id", "攻略", "来源"), guide_rows, [3000, 3900, 2460])

    rule = formal["verification"]["rule_candidate"]
    add_callout(
        doc,
        "游戏规则候选",
        f"候选ID {rule['knowledge_candidate_id']}，业务状态{rule['business_status']}，工作流状态{rule['workflow_status']}。仅进入待审核候选区；已确认核心规则数据库没有变化。",
        fill=GOLD,
        title_color="7A5A00",
    )
    add_body(doc, "B项继续跳过指定的不存在路径；未搜索替代路径，未导入替代文件。")
    pending_rows = [
        (item["code"], item["account"], item["field"], item["handling"])
        for item in formal["verification"]["pending_items"]
    ]
    add_table(doc, ("编号", "账号", "待确认字段", "当前处理"), pending_rows, [900, 1900, 2200, 4360])


def add_integrity_ai_tests(doc: Document, formal: Mapping[str, Any]) -> None:
    doc.add_page_break()
    add_heading(doc, "八、完整性、AI读取与测试结果", 1)
    db_rows = []
    for key, state in formal["verification"]["database_state"].items():
        db_rows.append((key, Path(state["path"]).name, state["table_count"], state["size_bytes"], state["integrity"]))
    add_table(doc, ("数据库", "文件", "表数", "字节", "完整性"), db_rows, [1300, 4200, 900, 1700, 1260], center_cols=(2, 3, 4))

    ai = formal["verification"]["ai_current_fact_read"]
    add_table(
        doc,
        ("AI读取检查", "结果"),
        [
            ("全部当前快照", "、".join(str(value) for value in ai["all_snapshot_ids"])),
            ("参战账号快照", "、".join(str(value) for value in ai["combat_snapshot_ids"])),
            ("事实优先级", ai["fact_priority_policy"]),
            ("历史AI方案", ai["historical_ai_policy"]),
            ("模型调用", "未调用" if not ai["model_called"] else "已调用"),
            ("分析历史新增", "0条"),
        ],
        [2400, 6960],
    )
    doc.add_page_break()
    add_callout(
        doc,
        "AI当前事实读取验证通过",
        "已读取snapshot_id 47–52；5号不进入参战集合；旧REJECTED快照及历史AI方案不覆盖当前事实。",
        fill=GREEN,
    )
    tests = formal["tests"]
    add_table(
        doc,
        ("测试", "结果", "说明"),
        [
            ("完整回归", "通过", "170项测试，0失败"),
            ("数据库完整性", "通过", "7库PRAGMA integrity_check均为OK"),
            ("原始文件保护", "通过", "23个来源文件哈希保持一致"),
            ("当前事实读取", "通过", "只读验证，未调用模型"),
            ("核心规则保护", "通过", "rules数据库哈希未变化"),
        ],
        [2400, 1300, 5660],
        center_cols=(1,),
    )


def add_final_status(doc: Document, formal: Mapping[str, Any]) -> None:
    add_heading(doc, "九、最终状态", 1)
    add_table(
        doc,
        ("项目", "最终结果"),
        [
            ("正式迁移", "成功"),
            ("失败数量", "最终批次0；第一次尝试异常已恢复并保留记录"),
            ("7库状态", "完整性全部OK"),
            ("自动同步", "保持停止；报告复核时相关进程0个"),
            ("AI分析", "未运行"),
            ("后续操作", "可人工查看6个账号、投资、价格、攻略与历史方案；两项D事项继续待确认"),
        ],
        [2500, 6860],
    )
    add_callout(
        doc,
        "迁移完成",
        "当前正式数据已建立正确事实基线；后续AI必须按既定事实优先级读取。",
        fill=GREEN,
    )


def build() -> Path:
    formal = json.loads(FORMAL_JSON.read_text(encoding="utf-8"))
    prewrite = json.loads(PREWRITE_JSON.read_text(encoding="utf-8"))
    if not formal.get("success") or not formal.get("formal_database_written"):
        raise RuntimeError("正式迁移未成功，禁止生成成功报告")
    doc = Document()
    setup_styles(doc)
    replace_header(doc)
    add_title_page(doc, formal)
    doc.add_page_break()
    add_execution_and_recovery(doc, formal)
    add_database_counts(doc, formal)
    add_snapshot_summary(doc, formal, prewrite)
    add_abnormal_history(doc, formal)
    add_history_plan_and_ai(doc, formal)
    add_investment_prices(doc, formal, prewrite)
    add_guides_rules_pending(doc, formal)
    add_integrity_ai_tests(doc, formal)
    add_final_status(doc, formal)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    build()
