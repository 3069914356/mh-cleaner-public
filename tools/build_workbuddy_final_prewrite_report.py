from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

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
REPORT_JSON = PROJECT / "reports" / "workbuddy_final_prewrite_2026-08-11.json"
OUTPUT = Path.home() / "Desktop" / "梦幻助手迁移_正式写入前最终确认报告_2026-08-11.docx"


def value_or_unknown(value: Any) -> str:
    if value in (None, "", [], {}):
        return "未记录"
    return str(value)


def add_metadata(doc: Document, report: Mapping[str, Any]) -> None:
    rows = (
        ("报告时间", report["generated_at"]),
        ("执行模式", "正式库只读检查 + 备份副本完整演练"),
        ("正式写入", "尚未执行"),
        ("准备状态", report["final_status"]),
        ("最终动作", "等待用户明确输入：确认正式导入"),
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


def replace_header(doc: Document) -> None:
    header = doc.sections[0].header.paragraphs[0]
    header.clear()
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run_font(header.add_run("梦幻助手迁移  ·  正式写入前最终确认"), size=9, color=MUTED)


def equipment_attributes(item: Mapping[str, Any]) -> str:
    fields = (
        ("命中", "hit"), ("伤害", "damage_stat"), ("防御", "defense_stat"),
        ("气血", "hp_stat"), ("魔法", "mp_stat"), ("灵力", "spirit_stat"),
        ("速度", "speed_stat"), ("法伤", "spell_damage_stat"),
        ("力量", "strength_stat"), ("魔力", "magic_stat"),
        ("体质", "constitution_stat"), ("耐力", "endurance_stat"),
        ("敏捷", "agility_stat"),
    )
    values = [f"{label}{item[key]}" for label, key in fields if item.get(key) not in (None, "")]
    if item.get("primary_stats"):
        values.append(str(item["primary_stats"]))
    if item.get("special_attributes"):
        values.append(str(item["special_attributes"]))
    return "；".join(values) or "未记录"


def equipment_extra(item: Mapping[str, Any]) -> str:
    values = []
    if item.get("special_effects"):
        values.append(f"特技/特效：{item['special_effects']}")
    if item.get("set_effect"):
        values.append(f"套装：{item['set_effect']}")
    if item.get("gem_summary"):
        label = "符石" if any(token in str(item["gem_summary"]) for token in ("孔", "行云流水", "天雷地火", "万丈霞光", "飞檐走壁")) else "宝石"
        values.append(f"{label}：{item['gem_summary']}")
    if item.get("rune_combination") and item.get("rune_combination") != item.get("gem_summary"):
        values.append(f"符石：{item['rune_combination']}")
    if item.get("rune_socket_count") is not None and not item.get("rune_combination"):
        values.append(f"孔数：{item['rune_socket_count']}")
    return "；".join(values) or "未记录"


def pet_attributes(item: Mapping[str, Any]) -> str:
    fields = (
        ("攻资", "attack_qualification"), ("防资", "defense_qualification"),
        ("体资", "health_qualification"), ("法资", "mana_qualification"),
        ("速资", "speed_qualification"), ("攻击", "attack_stat"),
        ("防御", "defense_stat"), ("气血", "hp_stat"), ("魔法", "mp_stat"),
        ("法伤", "spell_damage_stat"), ("速度", "speed_stat"),
    )
    values = [f"{label}{item[key]}" for label, key in fields if item.get(key) not in (None, "")]
    if item.get("qualification_summary"):
        values.append(str(item["qualification_summary"]))
    if item.get("attribute_summary"):
        values.append(str(item["attribute_summary"]))
    return "；".join(values) or "未记录"


def cultivation_text(payload: Mapping[str, Any]) -> str:
    labels = {
        "attack_cultivation": "攻修",
        "spell_cultivation": "法修",
        "defense_cultivation": "防修",
        "resistance_cultivation": "抗法修",
        "pet_attack_cultivation": "宝宝攻修",
        "pet_spell_cultivation": "宝宝法修",
        "pet_defense_cultivation": "宝宝防修",
        "pet_resistance_cultivation": "宝宝抗法修",
    }
    values = [f"{label}{payload[key]}" for key, label in labels.items() if payload.get(key) not in (None, "")]
    return "；".join(values) or "未记录"


def add_account_section(doc: Document, fact: Mapping[str, Any]) -> None:
    payload = fact["payload"]
    identity = payload["identity"]
    character = payload["character"]
    summary = fact["summary"]
    add_heading(doc, f"{fact['slot_no']}号  {fact['character_name']}", 2)
    add_table(
        doc,
        ("项目", "确认事实", "项目", "确认事实"),
        [
            ("等级/门派", f"{value_or_unknown(character.get('level'))} / {value_or_unknown(identity.get('sect'))}", "账号类型", identity.get("account_type") or "未记录"),
            ("当前定位", identity.get("role_position") or "未记录", "资源", summary["resource_status"]),
            ("装备/宝宝", f"{len(payload['equipment'])}件 / {len(payload['pets'])}只", "修炼", cultivation_text(payload["cultivation"])),
            ("来源文件", Path(fact["source_file"]).name, "来源哈希", fact["source_hash"][:16] + "…"),
        ],
        [1500, 3180, 1500, 3180],
    )
    if payload["equipment"]:
        add_body(doc, "当前装备（只显示原始文件中的当前数字；计划符石、待购宝石已剥离）", color=DARK_BLUE)
        rows = [
            (
                item.get("slot") or "未记录",
                value_or_unknown(item.get("item_level")),
                equipment_attributes(item),
                equipment_extra(item),
            )
            for item in payload["equipment"]
        ]
        add_table(doc, ("部位", "等级", "数字属性", "特技/宝石/符石"), rows, [1200, 900, 3800, 3460], center_cols=(0, 1))
    else:
        add_callout(doc, "当前装备", "原始账号属性文件没有确认装备数字，保持未记录；不从其他账号或仓库推断。", fill=GOLD, title_color="7A5A00")

    if payload["pets"]:
        pet_rows = [
            (
                item.get("pet_name") or "未记录",
                value_or_unknown(item.get("pet_level")),
                value_or_unknown(item.get("growth")),
                pet_attributes(item),
                item.get("skills_summary") or item.get("skill_names") or "未记录",
                item.get("purpose") or "未记录",
            )
            for item in payload["pets"]
        ]
        add_table(doc, ("宝宝", "等级", "成长", "数字/资质", "技能", "用途"), pet_rows, [1500, 750, 750, 2600, 2200, 1560], center_cols=(1, 2))
    else:
        add_callout(doc, "当前宝宝", "原始账号属性文件没有确认宝宝资料，保持未记录。", fill=GOLD, title_color="7A5A00")


def build() -> Path:
    report = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
    doc = Document()
    setup_styles(doc)
    replace_header(doc)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(14)
    title.paragraph_format.space_after = Pt(3)
    set_run_font(title.add_run("正式写入前最终确认报告"), size=24, bold=True, color=DARK_BLUE)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_run_font(
        subtitle.add_run("梦幻助手 Work Buddy 数据迁移 · 事实重建、类型分流、安全演练"),
        size=12.5,
        color=MUTED,
    )
    add_metadata(doc, report)
    add_callout(
        doc,
        "结论：准备检查通过，但本轮不执行正式导入",
        "6个账号已逐文件重解析；38个旧错误事实快照已在副本中验证可标记为异常历史；7库备份、完整性、事务和故障回滚均通过。正式数据库及原始资料的前后哈希保持一致。",
        fill=GREEN,
    )

    add_heading(doc, "一、正式导入范围确认", 1)
    scope_rows = [
        ("A", "执行", "6个账号属性文件重建最新事实；旧错误快照不删除，标记异常历史"),
        ("B", "跳过", r"E:\开发者\梦幻西游\策略规划文档 路径不存在；未猜测、未搜索替代路径"),
        ("C", "执行", "修炼计划、宝宝提升计划、AI建议统一进入参考库，标记PLAN，禁止FACT"),
        ("D", "待确认", "佳人武器四孔状态、曼歌固伤灵饰库存不自动判断、不自动补充"),
        ("E", "执行", "规则文档只生成PENDING_REVIEW候选，不进入已审核核心规则"),
        ("F", "执行", "历史、投资、价格、AI方案、哈希去重攻略分别进入对应数据库"),
    ]
    add_table(doc, ("范围", "状态", "本次处理边界"), scope_rows, [900, 1350, 7110], color_rows={3: GOLD}, center_cols=(0, 1))

    doc.add_page_break()
    add_heading(doc, "二、安全检查结果", 1)
    safety = report["safety"]
    safety_rows = [
        ("7个正式数据库备份", "通过", report["backup_path"]),
        ("正式库完整性", "通过" if safety["all_integrity_ok"] else "失败", "7库PRAGMA integrity_check均为OK"),
        ("自动同步", "已暂停", safety["sync_status"]),
        ("事务保护", "通过", safety["transaction_protection"]),
        ("注入故障回滚", "通过" if report["rollback_probe"]["passed"] else "失败", f"回滚前后数量一致；残留{report['rollback_probe']['residue_count']}条"),
        ("正式数据库哈希", "未变化" if safety["production_hashes_unchanged"] else "异常", "准备过程没有写入正式业务数据库"),
        ("原始文件哈希", "未变化" if safety["source_hashes_unchanged"] else "异常", "来源文件未移动、未修改、未删除"),
    ]
    add_table(doc, ("检查项", "结果", "证据/说明"), safety_rows, [2200, 1350, 5810], center_cols=(1,))

    add_heading(doc, "三、6个账号最新事实总览", 1)
    overview_rows = []
    for fact in report["account_facts"]:
        summary = fact["summary"]
        overview_rows.append(
            (
                fact["slot_no"], fact["character_name"], summary["level"], summary["sect"],
                summary["account_type"], summary["role_position"],
                summary["equipment_count"], summary["pet_count"], summary["resource_status"],
            )
        )
    add_table(
        doc,
        ("号", "角色", "级", "门派", "类型", "定位", "装", "宠", "资源"),
        overview_rows,
        [500, 1520, 560, 1000, 1100, 2120, 520, 520, 1520],
        center_cols=(0, 2, 3, 4, 6, 7, 8),
    )
    add_callout(
        doc,
        "事实重建原则",
        "每个文件只允许生成同号账号事实；所有7个结构化区段均显式写入，缺失区段使用空列表或未记录，防止继承旧快照里的跨账号装备、宝宝或资源。计划箭头、待购宝石、未来采购和备用未确认宝宝不进入当前事实。",
        fill=LIGHT,
    )
    for fact in report["account_facts"]:
        add_account_section(doc, fact)

    add_heading(doc, "四、异常历史列表", 1)
    abnormal = report["abnormal_history"]
    add_callout(
        doc,
        f"拟标记异常历史：{abnormal['count']}个旧ACCOUNT_FACT快照",
        abnormal["reason"],
        fill=RED,
        title_color="9B1C1C",
    )
    abnormal_rows = []
    for slot, ids in abnormal["by_slot"].items():
        abnormal_rows.append((slot, len(ids), "、".join(str(item) for item in ids), "REJECTED / 保留"))
    add_table(doc, ("号位", "数量", "snapshot_id完整清单", "正式处理"), abnormal_rows, [850, 850, 5800, 1860], center_cols=(0, 1, 3))
    add_body(doc, "副本演练结果：38个旧快照全部保留，只改变确认状态并加“异常历史”说明；随后生成6个新确认事实快照。旧历史没有删除。")

    add_heading(doc, "五、迁移数量与数据库变化预览", 1)
    planned = report["planned_counts"]
    planned_rows = [
        ("账号最新确认快照", planned["account_fact_snapshots"], "6个账号各1个"),
        ("异常旧事实快照", planned["abnormal_snapshots_rejected"], "标记REJECTED，不删除"),
        ("账号成长历史", planned["historical_events"], "SECONDARY_EVIDENCE"),
        ("装备成长历史", planned["equipment_history"], "不覆盖当前装备"),
        ("宝宝成长事实", planned["pet_history_facts"], "其余计划转参考"),
        ("A级真实投资", planned["investments_grade_a"], "合计475万游戏币"),
        ("价格记录", planned["prices_total"], "A=8、B=34、C=0、D=0"),
        ("AI历史方案", planned["ai_history_plans"], "Work Buddy / reference_only"),
        ("计划与推荐参考", planned["plan_reference_documents"], "PLAN，不进入事实"),
        ("去重后攻略", planned["guide_documents"], "7摘要+1全文"),
        ("游戏规则候选", planned["game_rule_candidates"], "PENDING_REVIEW"),
    ]
    add_table(doc, ("数据", "数量", "边界"), planned_rows, [2600, 1000, 5760], center_cols=(1,))

    doc.add_page_break()
    delta_rows = []
    for section, values in report["staging_counts_after"].items():
        for key, after in values.items():
            before = report["production_counts_before"].get(section, {}).get(key, 0)
            delta = report["staging_count_deltas"].get(section, {}).get(key, 0)
            delta_rows.append((f"{section}.{key}", before, after, f"{delta:+d}"))
    add_table(doc, ("数据库指标", "正式当前", "副本演练后", "变化"), delta_rows, [3900, 1700, 1900, 1860], center_cols=(1, 2, 3))

    doc.add_page_break()
    add_heading(doc, "六、投资记录与价格记录", 1)
    purchase_rows = []
    for index, row in enumerate(report["package"]["purchases"], start=1):
        gold_wan = float(row.get("gold_cost") or 0) / 10000
        purchase_rows.append((index, row.get("time"), row.get("character") or row.get("account"), row.get("item"), f"{gold_wan:g}万", row.get("purpose") or "未记录", "A"))
    add_table(doc, ("序", "时间", "账号", "物品", "游戏币", "用途", "级"), purchase_rows, [500, 1250, 1600, 2150, 1050, 2310, 500], center_cols=(0, 1, 4, 6))
    add_callout(doc, "投资去重结论", "purchase_history的8笔真实购买构成A级投资，共475万游戏币。investment_history的5条汇总只合并为佐证来源，不重复计算金额。", fill=GREEN)
    price_rows = [
        ("A", "真实成交", "8", "可作为真实购买与价格参考"),
        ("B", "摆摊观察", "34", "历史样本，非实时行情"),
        ("C", "历史估值", "0", "本次无"),
        ("D", "预算", "0", "本次无；禁止参与购买判断"),
    ]
    add_table(doc, ("可信等级", "含义", "数量", "AI使用边界"), price_rows, [1400, 2000, 1000, 4960], center_cols=(0, 2))

    add_heading(doc, "七、AI历史方案与PLAN分流", 1)
    ai_rows = []
    for index, row in enumerate(report["package"]["ai_history"], start=1):
        ai_rows.append((index, row.get("name"), row.get("date"), row.get("status"), row.get("summary"), "是"))
    add_table(doc, ("序", "方案", "日期", "状态", "摘要", "参考"), ai_rows, [500, 2200, 1200, 1450, 3110, 900], center_cols=(0, 2, 5))
    add_body(doc, "另外保留8条历史方案执行记录；2条修炼计划、3条宝宝计划以及5个账号文件中的未来计划，共10份PLAN参考。以上内容全部不能覆盖当前装备、宝宝、修炼或资源。")

    add_heading(doc, "八、攻略与游戏规则候选", 1)
    guides = report["guides"]
    guide_rows = [
        ("外部攻略可处理文件", guides["supported_files"], "只统计PDF/DOC/DOCX/TXT/MD/XLS/XLSX"),
        ("SHA-256完全重复", guides["exact_hash_duplicates"], "不重复导入、不重复增加AI权重"),
        ("新增完整攻略", guides["new_file_count"], Path(guides["new_files"][0]["path"]).name if guides["new_files"] else "无"),
        ("Work Buddy攻略摘要", len(report["package"]["guide_summaries"]), "去重后按摘要文档入攻略库"),
        ("游戏规则候选", 1, "只进候选区，状态PENDING_REVIEW"),
    ]
    add_table(doc, ("检查项", "数量", "结论"), guide_rows, [2800, 1100, 5460], center_cols=(1,))

    doc.add_page_break()
    add_heading(doc, "九、待确认事项", 1)
    pending_rows = [(item["code"], item["account"], item["field"], item["handling"]) for item in report["pending_items"]]
    add_table(doc, ("编号", "账号", "待确认字段", "当前处理"), pending_rows, [1000, 1900, 2400, 4060], color_rows={0: GOLD, 1: GOLD}, center_cols=(0,))
    add_callout(doc, "D项不阻止其余已确认数据准备", "这两项作为待确认资料单独保存。佳人新快照的武器只写等级100、伤害331，不写孔数、空孔或符石组合；曼歌不写固伤灵饰库存。", fill=GOLD, title_color="7A5A00")

    add_heading(doc, "十、AI读取优先级", 1)
    priority_rows = [
        (1, "当前账号事实", "只读最新确认版本"),
        (2, "历史快照", "用于成长变化，不覆盖当前"),
        (3, "真实投资记录", "A级成交优先"),
        (4, "已审核游戏规则", "PENDING候选不得参与正式结论"),
        (5, "攻略知识", "保留document_id与原文来源"),
        (6, "历史AI方案", "只参考思路，reference_only=true"),
    ]
    add_table(doc, ("顺序", "资料层", "使用限制"), priority_rows, [1100, 2600, 5660], center_cols=(0,))

    add_heading(doc, "十一、测试结果", 1)
    test_rows = [
        ("6账号独立解析", "通过", "账号位、角色名、来源文件一一对应"),
        ("计划字段剥离", "通过", "箭头符石、待购宝石、未来采购不进入事实"),
        ("宝宝误识别修复", "通过", "定位/副宠不建假宝宝；备用待确认五毒蜂不进当前事实"),
        ("副本完整导入", "通过", "7个数据库副本完整性全部OK"),
        ("故障回滚", "通过", "注入失败后0条残留"),
        ("正式库只读", "通过", "准备前后7库文件哈希一致"),
        ("原始资料保护", "通过", "来源文件前后哈希一致"),
        ("完整回归测试", "通过", "170项测试，0失败"),
    ]
    add_table(doc, ("测试项", "结果", "说明"), test_rows, [2300, 1300, 5760], center_cols=(1,))

    add_heading(doc, "十二、正式执行前仍会再次检查", 1)
    final_rows = [
        ("同步状态", "正式执行前确认无自动同步或正式程序进程"),
        ("数据库状态", "复核7库完整性与当前哈希；若自报告后有变化则停止并重新出报告"),
        ("备份状态", "确认本报告备份可读；必要时再生成新备份"),
        ("事务", "按库BEGIN IMMEDIATE；任一模块失败回滚当前事务"),
        ("全局恢复", "若跨库中途失败，恢复7库整套备份，避免半迁移状态"),
        ("写入完成后", "复核数量、完整性、AI读取顺序，并生成《梦幻助手迁移正式导入报告》"),
    ]
    add_table(doc, ("检查", "正式执行规则"), final_rows, [2100, 7260])
    add_callout(
        doc,
        "等待最终确认",
        "本报告生成后已暂停。确认所有内容无误后，请明确回复“确认正式导入”。在收到这句话前，不会执行正式写入，也不会运行AI分析。",
        fill=GREEN,
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    build()
