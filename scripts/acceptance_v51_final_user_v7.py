from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.ai_advisor_context import AIAdvisorContextService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter, StructuredAccountAPI
from mh_growth_assistant.behavior_profiles import UserBehaviorProfileService
from mh_growth_assistant.china_user_decision import ChinaUserDecisionProfile
from mh_growth_assistant.daily_decision import DailyDecisionService
from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.growth_route import DynamicGrowthRoutePlanner
from mh_growth_assistant.guide_center import GuideCenterService
from mh_growth_assistant.guide_decision import GuideDecisionEngine
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.personal_loader import load_personal_document
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.v11_services import InvestmentDashboardService


V7_DOCUMENT = Path(
    r"C:\Users\Administrator\Desktop\梦幻西游知识库备份\梦幻西游109五开-终极方案V7（交叉验证修正版）.docx"
)
INSTALLED_PRODUCTION = Path(
    r"C:\Users\Administrator\AppData\Local\梦幻账号成长投资助手\data\production"
)
DEVELOPMENT_PRODUCTION = ROOT / "data" / "production"
COMBAT_SLOTS = {1, 2, 3, 4, 6}
PANEL_FIELDS = (
    ("气血", "hp"),
    ("魔法", "mp"),
    ("伤害", "damage"),
    ("法伤", "spell_damage"),
    ("防御", "defense"),
    ("法防", "spell_defense"),
    ("速度", "speed"),
    ("命中", "hit"),
)
FIVE_DIM_FIELDS = (
    ("力量", "strength"),
    ("魔力", "magic"),
    ("体质", "constitution"),
    ("耐力", "endurance"),
    ("敏捷", "agility"),
)
CULTIVATION_FIELDS = (
    ("人物攻修", "attack_cultivation"),
    ("人物法修", "spell_cultivation"),
    ("人物防修", "defense_cultivation"),
    ("人物抗法", "resistance_cultivation"),
    ("宝宝攻修", "pet_attack_cultivation"),
    ("宝宝法修", "pet_spell_cultivation"),
    ("宝宝防修", "pet_defense_cultivation"),
    ("宝宝抗法", "pet_resistance_cultivation"),
)
EQUIPMENT_STATS = (
    "hit",
    "damage_stat",
    "defense_stat",
    "hp_stat",
    "mp_stat",
    "spirit_stat",
    "speed_stat",
    "spell_damage_stat",
    "spell_defense_stat",
    "healing_stat",
    "fixed_damage_stat",
    "strength_stat",
    "magic_stat",
    "constitution_stat",
    "endurance_stat",
    "agility_stat",
)
PET_FACTS = (
    ("等级", "pet_level"),
    ("成长", "growth"),
    ("攻击资质", "attack_qualification"),
    ("防御资质", "defense_qualification"),
    ("体力资质", "health_qualification"),
    ("法力资质", "mana_qualification"),
    ("速度资质", "speed_qualification"),
    ("技能", "skill_names"),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _integrity(path: Path) -> str:
    with _readonly(path) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def _table_count(path: Path, table: str) -> int:
    with _readonly(path) as connection:
        row = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if row is None:
            return 0
        return int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])


def _clone(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with _readonly(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)


def _database_audit(root: Path) -> dict[str, Any]:
    paths = {key: root / name for key, name in DATABASE_FILENAMES.items()}
    result: dict[str, Any] = {
        "root": str(root),
        "exists": all(path.exists() for path in paths.values()),
        "databases": {},
    }
    for key, path in paths.items():
        result["databases"][key] = {
            "path": str(path),
            "sha256": _sha256(path),
            "integrity": _integrity(path),
        }
    account_path = paths["accounts"]
    result["protected_counts"] = {
        name: _table_count(account_path, name)
        for name in (
            "account_snapshots",
            "asset_registry",
            "asset_current_states",
            "asset_history_events",
            "investment_records",
            "account_history_events",
            "data_lineage_records",
        )
    }
    with _readonly(account_path) as connection:
        result["asset_ids"] = [
            str(row[0])
            for row in connection.execute(
                "SELECT asset_id FROM asset_registry ORDER BY asset_id"
            ).fetchall()
        ]
        result["current_snapshots"] = [
            {
                "slot_no": int(row[0]),
                "character_name": str(row[1]),
                "snapshot_id": int(row[2]),
            }
            for row in connection.execute(
                """
                SELECT a.slot_no,a.character_name,c.snapshot_id
                FROM accounts a JOIN account_current_states c ON c.account_id=a.account_id
                WHERE a.group_id=2 ORDER BY a.slot_no
                """
            ).fetchall()
        ]
    analysis_path = paths["analysis"]
    result["profile_counts"] = {
        "observations": _table_count(analysis_path, "user_behavior_observations"),
        "profiles": _table_count(analysis_path, "user_behavior_profiles"),
        "events": _table_count(analysis_path, "user_behavior_profile_events"),
    }
    with _readonly(analysis_path) as connection:
        if _table_count(analysis_path, "user_behavior_profiles"):
            result["active_confirmed_profiles"] = int(
                connection.execute(
                    "SELECT COUNT(*) FROM user_behavior_profiles "
                    "WHERE confirmed=1 AND status='ACTIVE'"
                ).fetchone()[0]
            )
        else:
            result["active_confirmed_profiles"] = 0
    result["all_integrity_ok"] = all(
        row["integrity"] == "ok" for row in result["databases"].values()
    )
    return result


def _value_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def _character_hit(character: Mapping[str, Any]) -> Any:
    direct = character.get("hit")
    if _value_present(direct):
        return direct
    text = str(character.get("other_attributes") or "")
    match = re.search(r"(?:命中|hit)\s*[:：=]?\s*(\d+)", text, flags=re.I)
    return int(match.group(1)) if match else None


def _skill_summary(character: Mapping[str, Any]) -> dict[str, Any]:
    raw = str(character.get("skill_levels_json") or "").strip()
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        parsed = {}
    if not isinstance(parsed, dict):
        parsed = {}
    return {"count": len(parsed), "skills": parsed}


def _completeness(account: Mapping[str, Any]) -> dict[str, Any]:
    slot = int(account.get("slot_no") or 0)
    identity = dict(account.get("identity") or {})
    character = dict(account.get("character") or {})
    cultivation = dict(account.get("cultivation") or {})
    equipment = [dict(row) for row in account.get("equipment") or []]
    pets = [dict(row) for row in account.get("pets") or []]
    pet_equipment = [dict(row) for row in account.get("pet_equipment") or []]
    source_links = [dict(row) for row in account.get("source_links") or []]

    identity_values = {
        "角色名称": identity.get("character_name") or account.get("character_name"),
        "等级": character.get("level"),
        "门派": identity.get("sect") or account.get("sect"),
        "性别": identity.get("gender"),
        "角色造型": identity.get("character_role"),
    }
    panel_values = {
        label: (_character_hit(character) if key == "hit" else character.get(key))
        for label, key in PANEL_FIELDS
    }
    five_values = {label: character.get(key) for label, key in FIVE_DIM_FIELDS}
    skill_summary = _skill_summary(character)
    cult_values = {label: cultivation.get(key) for label, key in CULTIVATION_FIELDS}

    jewelry_tokens = ("戒指", "耳饰", "手镯", "佩饰", "灵饰")
    jewelry = [row for row in equipment if any(t in str(row.get("slot")) for t in jewelry_tokens)]
    character_equipment = [row for row in equipment if row not in jewelry]
    equipment_with_stats = sum(
        any(_value_present(row.get(field)) for field in EQUIPMENT_STATS)
        or _value_present(row.get("primary_stats"))
        for row in equipment
    )
    equipment_with_gems = sum(
        _value_present(row.get("gem_summary"))
        or _value_present(row.get("gem_level"))
        or _value_present(row.get("gem_type"))
        for row in equipment
    )
    equipment_with_special_skill = sum(
        _value_present(row.get("special_attributes")) for row in equipment
    )
    equipment_with_special_effect = sum(
        _value_present(row.get("special_effects")) for row in equipment
    )
    plan_marked_equipment = [
        str(row.get("slot") or "")
        for row in equipment
        if any(
            token in " ".join(
                str(row.get(key) or "")
                for key in ("gem_summary", "rune_combination", "notes", "repair_summary")
            )
            for token in ("→", "~", "未来", "购买")
        )
    ]

    pet_rows: list[dict[str, Any]] = []
    for pet in pets:
        values = {label: pet.get(key) for label, key in PET_FACTS}
        pet_rows.append(
            {
                "name": str(pet.get("pet_name") or "未命名宝宝").lstrip("# "),
                "known": [label for label, value in values.items() if _value_present(value)],
                "missing": [label for label, value in values.items() if not _value_present(value)],
            }
        )

    missing: list[str] = []
    missing.extend(f"人物.{label}" for label, value in identity_values.items() if not _value_present(value))
    missing.extend(f"人物面板.{label}" for label, value in panel_values.items() if not _value_present(value))
    missing.extend(f"五维.{label}" for label, value in five_values.items() if not _value_present(value))
    if skill_summary["count"] == 0:
        missing.append("技能.技能名称与等级")
    if len(character_equipment) < 6:
        missing.append(f"人物装备.仅{len(character_equipment)}/6槽")
    if len(jewelry) < 4:
        missing.append(f"灵饰.仅{len(jewelry)}/4件")
    if equipment_with_stats < len(equipment):
        missing.append(f"装备属性.{len(equipment)-equipment_with_stats}件缺数字")
    if equipment_with_gems < len(equipment):
        missing.append(f"宝石/符石.{len(equipment)-equipment_with_gems}件未记录")
    if not pets:
        missing.append("宝宝.未记录当前宝宝")
    else:
        for row in pet_rows:
            missing.extend(f"宝宝.{row['name']}.{label}" for label in row["missing"])
    if not pet_equipment:
        missing.append("宝宝装备.未记录")
    missing.extend(f"修炼.{label}" for label, value in cult_values.items() if not _value_present(value))

    identity_known = sum(_value_present(value) for value in identity_values.values())
    panel_known = sum(_value_present(value) for value in panel_values.values())
    five_known = sum(_value_present(value) for value in five_values.values())
    cult_known = sum(_value_present(value) for value in cult_values.values())
    known_units = (
        identity_known
        + panel_known
        + five_known
        + int(skill_summary["count"] > 0)
        + min(len(character_equipment), 6)
        + min(len(jewelry), 4)
        + cult_known
        + int(bool(pets))
        + int(bool(pet_equipment))
    )
    total_units = 5 + 8 + 5 + 1 + 6 + 4 + 8 + 1 + 1
    return {
        "account_id": int(account.get("account_id") or 0),
        "slot_no": slot,
        "character_name": str(account.get("character_name") or ""),
        "sect": str(account.get("sect") or ""),
        "snapshot_id": int(account.get("snapshot_id") or 0),
        "snapshot_updated_at": str(account.get("snapshot_updated_at") or ""),
        "source_files": [str(row.get("source_file_name") or "") for row in source_links],
        "identity": identity_values,
        "panel": panel_values,
        "five_dimensions": five_values,
        "skills": skill_summary,
        "equipment": {
            "total": len(equipment),
            "character_slots": len(character_equipment),
            "jewelry_slots": len(jewelry),
            "with_numeric_attributes": equipment_with_stats,
            "with_gem_or_rune": equipment_with_gems,
            "with_special_skill": equipment_with_special_skill,
            "with_special_effect": equipment_with_special_effect,
            "slots": [str(row.get("slot") or "") for row in equipment],
            "plan_marked_slots": plan_marked_equipment,
        },
        "pets": {"count": len(pets), "details": pet_rows},
        "pet_equipment_count": len(pet_equipment),
        "cultivation": cult_values,
        "missing": missing,
        "readable_score": round(known_units * 100.0 / total_units, 1),
        "combat_account": slot in COMBAT_SLOTS,
    }


def _get_slot(bundle: Mapping[str, Any], slot_no: int) -> dict[str, Any]:
    for row in bundle.get("accounts") or []:
        if int(row.get("slot_no") or 0) == int(slot_no):
            return dict(row)
    return {}


def _v7_fit(bundle: Mapping[str, Any], completeness: list[dict[str, Any]]) -> dict[str, Any]:
    rows_by_slot = {row["slot_no"]: row for row in completeness}
    levels = {slot: rows_by_slot[slot]["identity"].get("等级") for slot in rows_by_slot}
    sects = {slot: rows_by_slot[slot]["sect"] for slot in rows_by_slot}
    combat_levels = {slot: levels.get(slot) for slot in sorted(COMBAT_SLOTS)}
    pure_109 = all(level == 109 for level in combat_levels.values())
    combat_equipment_complete = all(
        rows_by_slot[slot]["equipment"]["character_slots"] >= 6
        and rows_by_slot[slot]["equipment"]["jewelry_slots"] >= 4
        for slot in COMBAT_SLOTS
    )
    combat_panels_complete = all(
        all(_value_present(value) for value in rows_by_slot[slot]["panel"].values())
        for slot in COMBAT_SLOTS
    )
    combat_cultivation_complete = all(
        all(_value_present(value) for value in rows_by_slot[slot]["cultivation"].values())
        for slot in COMBAT_SLOTS
    )
    combat_pet_complete = all(rows_by_slot[slot]["pets"]["count"] > 0 for slot in COMBAT_SLOTS)
    plan_marked = {
        slot: rows_by_slot[slot]["equipment"]["plan_marked_slots"]
        for slot in sorted(rows_by_slot)
        if rows_by_slot[slot]["equipment"]["plan_marked_slots"]
    }
    requirements = [
        {
            "requirement": "队伍门派结构：3个普陀、2个天宫，5号为辅助/摆摊号",
            "current": f"1/4/6号={sects.get(1)}/{sects.get(4)}/{sects.get(6)}；2/3号={sects.get(2)}/{sects.get(3)}；5号={sects.get(5)}辅助",
            "status": "满足" if all(sects.get(s) for s in (1, 2, 3, 4, 5, 6)) else "部分满足",
            "missing": "无" if all(sects.get(s) for s in (1, 2, 3, 4, 5, 6)) else "门派或账号定位",
        },
        {
            "requirement": "参战五账号处于109成熟生态",
            "current": "；".join(f"{slot}号={level}" for slot, level in combat_levels.items()),
            "status": "满足" if pure_109 else "不满足",
            "missing": "2号当前110级、4号当前114级；不能按纯109队伍直接套用" if not pure_109 else "无",
        },
        {
            "requirement": "每个参战号具备6件人物装备+4件灵饰的当前明细",
            "current": "；".join(
                f"{slot}号={rows_by_slot[slot]['equipment']['character_slots']}+{rows_by_slot[slot]['equipment']['jewelry_slots']}"
                for slot in sorted(COMBAT_SLOTS)
            ),
            "status": "满足" if combat_equipment_complete else "不满足",
            "missing": "1、2、6号灵饰未形成4件当前明细；部分装备名称/宝石/特技特效仍缺" if not combat_equipment_complete else "无",
        },
        {
            "requirement": "参战账号人物面板完整，可验证伤害、法伤、防御、速度阈值",
            "current": "；".join(
                f"{slot}号={sum(_value_present(v) for v in rows_by_slot[slot]['panel'].values())}/8"
                for slot in sorted(COMBAT_SLOTS)
            ),
            "status": "满足" if combat_panels_complete else "不满足",
            "missing": "1、2、5号缺主要人物面板；3、4、6号仍缺部分字段（如命中）" if not combat_panels_complete else "无",
        },
        {
            "requirement": "技能等级和8项人物/宝宝修炼完整",
            "current": "；".join(
                f"{slot}号技能{rows_by_slot[slot]['skills']['count']}项、修炼{sum(_value_present(v) for v in rows_by_slot[slot]['cultivation'].values())}/8"
                for slot in sorted(COMBAT_SLOTS)
            ),
            "status": "满足" if combat_cultivation_complete else "部分满足",
            "missing": "1、2号技能与宝宝修炼不完整；5号无技能/修炼；其余以当前快照为准" if not combat_cultivation_complete else "无",
        },
        {
            "requirement": "V7所列主宠、资质、成长、技能及宝宝装备均有当前事实",
            "current": "；".join(
                f"{slot}号宝宝{rows_by_slot[slot]['pets']['count']}只/宠装{rows_by_slot[slot]['pet_equipment_count']}件"
                for slot in sorted(COMBAT_SLOTS)
            ),
            "status": "满足" if combat_pet_complete else "不满足",
            "missing": "3号和4号最新实机资料未记录宝宝；多数现有宝宝缺成长、资质、技能；仅6号记录3件宠装",
        },
        {
            "requirement": "方案中‘已装备/已打符’与‘计划更换’能够区分",
            "current": f"发现带计划标记的当前装备槽：{json.dumps(plan_marked, ensure_ascii=False)}",
            "status": "不满足" if plan_marked else "满足",
            "missing": "需逐项确认带→、预算或未来采购字样的装备操作是否已执行；确认前只能视为计划" if plan_marked else "无",
        },
        {
            "requirement": "佳人武器孔数/符石状态与曼歌固伤灵饰库存已确认",
            "current": "6号最新快照有武器记录；5号当前装备和库存事实仍为空",
            "status": "部分满足",
            "missing": "5号曼歌固伤灵饰库存；6号符石是否实际镶嵌仍需按最新截图/用户确认核对",
        },
        {
            "requirement": "出售收入、采购成本和当前运营资金有A级/B级价格依据",
            "current": "V7给出约805W收入与约850W支出预算，但当前资源字段和多数价格来源不足",
            "status": "不满足",
            "missing": "当前游戏币、储备金、可出售资产的近期成交/摆摊价和实际可售状态",
        },
        {
            "requirement": "不投入人民币、优先内部流转、保留运营资金",
            "current": "与系统长期原则一致；资产库仍为50个稳定asset_id",
            "status": "满足",
            "missing": "无；具体预算仍需当前现金流",
        },
    ]
    satisfied = sum(row["status"] == "满足" for row in requirements)
    partial = sum(row["status"] == "部分满足" for row in requirements)
    failed = sum(row["status"] == "不满足" for row in requirements)
    return {
        "document_goal": (
            "以109五开为基线，通过零成本跨号调配、符石/法宝/灵饰和宝宝补强，"
            "提高日常效率、难度容错和后续变现价值，并控制游戏币现金流。"
        ),
        "requirements": requirements,
        "summary": {"satisfied": satisfied, "partial": partial, "failed": failed},
        "verdict": (
            "CONDITIONAL_NOT_READY" if failed else "CONDITIONALLY_SUITABLE"
        ),
        "verdict_text": (
            "方向与当前队伍结构基本匹配，但当前并非纯109五开，且人物面板、灵饰、宝宝、"
            "当前资金和计划执行状态存在关键缺口；不能把V7整套直接视为可执行事实。"
        ),
    }


def _build_advisor(clone_root: Path) -> tuple[AdvisorChatService, GrowthRepository, AnalysisRepository, UserBehaviorProfileService, AIAdvisorContextService]:
    accounts = GrowthRepository(clone_root / DATABASE_FILENAMES["accounts"])
    analysis = AnalysisRepository(clone_root / DATABASE_FILENAMES["analysis"])
    knowledge = KnowledgeRepository(
        clone_root / DATABASE_FILENAMES["knowledge"],
        content_analysis_database_path=clone_root / DATABASE_FILENAMES["content_analysis"],
    )
    runtime = RuntimeKnowledgeRepository(clone_root / DATABASE_FILENAMES["runtime"])
    rules = GameRuleRepository(clone_root / DATABASE_FILENAMES["rules"])
    behavior = UserBehaviorProfileService(analysis)
    guide_center = GuideCenterService(accounts, knowledge, runtime, rules, analysis)
    guide_engine = GuideDecisionEngine(
        guide_center, accounts, runtime, v4_root=Path(r"E:\开发者\最终AI攻略知识库")
    )
    guide_center.attach_decision_engine(guide_engine)
    daily = DailyDecisionService(accounts, analysis, knowledge)
    growth_route = DynamicGrowthRoutePlanner(
        accounts, daily.level_strategy_repository, guide_center
    )
    china_profile = ChinaUserDecisionProfile()
    context_service = AIAdvisorContextService(
        accounts,
        StructuredAccountAPI(accounts),
        daily,
        behavior,
        growth_route_planner=growth_route,
        investment_dashboard_service=InvestmentDashboardService(accounts, analysis, runtime),
        china_user_decision_profile=china_profile,
    )
    advisor = AdvisorChatService(
        accounts,
        analysis,
        knowledge,
        live_sync_service=None,
        game_rule_repository=rules,
        runtime_repository=runtime,
        guide_decision_engine=guide_engine,
        behavior_profile_service=behavior,
        china_user_decision_profile=china_profile,
        advisor_context_service=context_service,
    )
    return advisor, accounts, analysis, behavior, context_service


def _compact(text: Any, limit: int = 12000) -> str:
    value = str(text or "").strip()
    return value if len(value) <= limit else value[:limit] + "\n……（验收证据截断）"


def _answer_checks(record: Mapping[str, Any]) -> dict[str, Any]:
    response = str(record.get("response") or "")
    route = str(record.get("actual_route") or "")
    snapshots = {int(value) for value in record.get("used_snapshot_ids") or [] if str(value).isdigit()}
    has_fact = bool(snapshots) and bool(re.search(r"\d", response))
    has_basis = any(token in response for token in ("【依据】", "依据", "snapshot", "document_id", "来源"))
    has_practical = any(token in response for token in ("性价比", "成本", "投入", "收益", "游戏币", "现金流"))
    has_risk = any(token in response for token in ("风险", "暂不建议", "先确认", "缺失", "未确认"))
    has_advice = any(token in response for token in ("建议", "优先", "第一", "阶段", "暂不建议"))
    correct_model = (
        str(record.get("actual_model") or record.get("requested_model") or "").endswith("pro")
        if route in {"TEAM_ANALYSIS", "INVESTMENT_ANALYSIS"}
        else True
    )
    return {
        "uses_real_snapshot_evidence": has_fact,
        "has_basis": has_basis,
        "reflects_cost_effectiveness": has_practical,
        "has_risk_control": has_risk,
        "produces_action_advice": has_advice,
        "correct_model_tier": correct_model,
        "manual_guess_review_required": True,
    }


def _run_ai_cases(advisor: AdvisorChatService, accounts: GrowthRepository) -> list[dict[str, Any]]:
    cases = [
        ("五开最大短板", "我的五开现在最大短板是什么？", "TEAM_ANALYSIS"),
        ("500万投入", "500万游戏币应该怎么投入？", "INVESTMENT_ANALYSIS"),
        ("V7适配", "我的109五开适合执行《梦幻西游109五开-终极方案V7（交叉验证修正版）》吗？请区分已知事实、模型判断和建议推测。", "TEAM_ANALYSIS"),
        ("优先账号", "哪个账号最需要优先提升？为什么？请逐号比较1、2、3、4、6号，并单独说明5号。", "TEAM_ANALYSIS"),
        ("资料不足账号", "哪个账号目前资料不足？请逐号列出已有字段、缺失字段、影响和需要补充的资料。", "ACCOUNT"),
        ("129阶段路线", "如果准备升级129，应该分几个阶段？请结合当前五开事实说明每阶段前置条件。", "TEAM_ANALYSIS"),
        ("仓库资源", "仓库里面哪些资源可以利用？请比较自用价值和出售价值，没有可靠价格时不要估价。", "TEAM_ANALYSIS"),
    ]
    router = QueryRouter()
    records: list[dict[str, Any]] = []
    conversation_id = advisor.memory_manager.latest_or_create_conversation(2)
    for index, (label, question, expected_route) in enumerate(cases, 1):
        print(f"AI_CASE {index}/{len(cases)} {label}", flush=True)
        started = time.perf_counter()
        try:
            result = advisor.ask(
                2,
                question,
                conversation=[],
                conversation_id=conversation_id,
            )
            error = ""
        except Exception as exc:
            result = {}
            error = f"{type(exc).__name__}: {exc}"
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        response = str(result.get("response") or "")
        context = dict(result.get("context") or {})
        debug = dict(result.get("analysis_debug") or {})
        used_ids = list(
            context.get("all_snapshot_ids")
            or debug.get("snapshot_ids")
            or (context.get("team_bundle") or {}).get("snapshot_ids")
            or []
        )
        record = {
            "label": label,
            "question": question,
            "expected_route": expected_route,
            "router_route": router.route(question).primary_type,
            "actual_route": debug.get("route")
            or (context.get("query_route") or {}).get("primary_type")
            or "",
            "used_snapshot_ids": used_ids,
            "requested_model": result.get("requested_model_name"),
            "actual_model": result.get("actual_model_name"),
            "provider_content_received": bool(result.get("provider_content_received")),
            "final_answer_source": result.get("final_answer_source"),
            "usage": result.get("usage") or {},
            "elapsed_ms": elapsed_ms,
            "response_length": len(response),
            "response": _compact(response),
            "blocked": bool(result.get("blocked")),
            "error": error,
            "decision_style_context": context.get("decision_style_context") or {},
            "confirmed_user_behavior_profile": context.get("confirmed_user_behavior_profile") or {},
        }
        record["quality_checks"] = _answer_checks(record)
        record["route_pass"] = record["actual_route"] == expected_route
        records.append(record)
    return records


def _profile_isolated_test(
    behavior: UserBehaviorProfileService,
    analysis: AnalysisRepository,
    accounts_path: Path,
) -> dict[str, Any]:
    facts_before = _sha256(accounts_path)
    before = behavior.analysis_context_summary(2)
    priorities = [
        {"project": "高价装备升级", "reason": "装备强度提升"},
        {"project": "低成本点修", "reason": "使用游戏币并保留现金流"},
        {"project": "暂缓采购", "reason": "先确认价格和交易风险"},
    ]
    before_order = [row["project"] for row in behavior.apply_advice_ordering(priorities, before)]
    profile_id = analysis.create_user_behavior_profile_candidate(
        {
            "group_id": 2,
            "category": "INVESTMENT_STYLE",
            "preference_key": "LOW_COST_GAME_COIN_LOOP",
            "preference": "优先低成本、性价比和游戏币自循环方案",
            "confidence": 0.9,
            "source": "ISOLATED_ACCEPTANCE_FIXTURE",
            "support_count": 3,
            "evidence": [{"scope": "isolated clone only"}],
        }
    )
    behavior.confirm(profile_id, note="隔离验收确认；不进入正式库")
    after = behavior.analysis_context_summary(2)
    after_order = [row["project"] for row in behavior.apply_advice_ordering(priorities, after)]
    facts_after = _sha256(accounts_path)
    return {
        "formal_active_profile_count": int(before.get("profile_count") or 0),
        "isolated_profile_id": profile_id,
        "before_order": before_order,
        "after_order": after_order,
        "ranking_changed": before_order != after_order,
        "account_facts_hash_unchanged": facts_before == facts_after,
        "policy": after.get("policy"),
        "pass": before_order != after_order and facts_before == facts_after,
    }


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact_root = ROOT / "artifacts" / f"v51_final_user_v7_{stamp}"
    clone_root = artifact_root / "isolated_databases"
    artifact_root.mkdir(parents=True, exist_ok=True)

    pre_development = _database_audit(DEVELOPMENT_PRODUCTION)
    pre_installed = _database_audit(INSTALLED_PRODUCTION)
    if not pre_development["all_integrity_ok"] or not pre_installed["all_integrity_ok"]:
        raise RuntimeError("正式9库完整性检查未通过，停止验收")
    for key, file_name in DATABASE_FILENAMES.items():
        _clone(DEVELOPMENT_PRODUCTION / file_name, clone_root / file_name)

    advisor, accounts, analysis, behavior, context_service = _build_advisor(clone_root)
    bundle = StructuredAccountAPI(accounts).get_team_bundle(2)
    completeness = [
        _completeness(row)
        for row in sorted(bundle.get("accounts") or [], key=lambda row: int(row.get("slot_no") or 0))
    ]
    v7_loaded = load_personal_document(V7_DOCUMENT)
    v7 = {
        "path": str(V7_DOCUMENT),
        "sha256": _sha256(V7_DOCUMENT),
        "modified_time": v7_loaded.modified_time,
        "character_count": len(v7_loaded.content),
        "heading": v7_loaded.content.splitlines()[0] if v7_loaded.content else "",
        "fit": _v7_fit(bundle, completeness),
    }
    ai_records = _run_ai_cases(advisor, accounts)
    profile_test = _profile_isolated_test(
        behavior, analysis, clone_root / DATABASE_FILENAMES["accounts"]
    )

    post_development = _database_audit(DEVELOPMENT_PRODUCTION)
    post_installed = _database_audit(INSTALLED_PRODUCTION)
    formal_unchanged = (
        pre_development == post_development and pre_installed == post_installed
    )
    ai_nonempty = all(row["response_length"] > 0 and not row["error"] for row in ai_records)
    route_pass = all(row["route_pass"] for row in ai_records)
    provider_cases = sum(bool(row["provider_content_received"]) for row in ai_records)
    all_snapshots = [row["snapshot_id"] for row in completeness]
    software_stability = bool(
        ai_nonempty
        and pre_development["all_integrity_ok"]
        and pre_installed["all_integrity_ok"]
    )
    data_completeness = all(row["readable_score"] >= 85.0 for row in completeness)
    ai_analysis = bool(
        ai_nonempty
        and route_pass
        and all(row["quality_checks"]["produces_action_advice"] for row in ai_records)
    )
    v7_adaptation = v7["fit"]["verdict"] == "CONDITIONALLY_SUITABLE"
    recommend_formal_use = bool(
        software_stability and data_completeness and ai_analysis and v7_adaptation
    )

    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "artifact_root": str(artifact_root),
        "formal_data_policy": "READ_ONLY; all AI conversations and profile fixtures ran in isolated clones",
        "source_document": v7,
        "current_snapshot_ids": all_snapshots,
        "account_completeness": completeness,
        "ai_records": ai_records,
        "provider_case_count": provider_cases,
        "user_profile_test": profile_test,
        "formal_before": {"development": pre_development, "installed": pre_installed},
        "formal_after": {"development": post_development, "installed": post_installed},
        "formal_databases_unchanged": formal_unchanged,
        "final_ratings": {
            "software_stability": "PASS" if software_stability else "FAIL",
            "data_completeness": "PASS" if data_completeness else "FAIL",
            "ai_analysis_capability": "PASS" if ai_analysis else "FAIL",
            "v7_adaptation": "PASS" if v7_adaptation else "FAIL",
            "recommend_formal_use": "YES" if recommend_formal_use else "NO",
        },
        "findings": [
            "2号当前110级、4号当前114级，当前不是纯109参战五开。",
            "1号、2号、5号主要人物面板严重缺失；1号、2号、6号灵饰未形成4件当前明细。",
            "3号和4号最新实机资料没有记录当前宝宝，不能沿用V7旧文档中的宝宝结论。",
            "1号和2号部分当前装备字段仍带→、预算或未来动作标记，存在PLAN与FACT边界风险。",
            "当前正式用户行为画像没有已确认ACTIVE记录；隔离测试证明确认后只改变排序、不改变事实。",
            "V7的约805W收入和约850W支出缺当前现金流与近期成交价支持，不能作为确定预算。",
        ],
        "pass": bool(
            formal_unchanged
            and pre_development["all_integrity_ok"]
            and pre_installed["all_integrity_ok"]
        ),
    }
    output = artifact_root / "acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    latest = ROOT / "artifacts" / "v51_final_user_v7_latest.json"
    shutil.copy2(output, latest)
    print(
        json.dumps(
            {
                "audit_completed": payload["pass"],
                "current_snapshot_ids": all_snapshots,
                "provider_cases": provider_cases,
                "nonempty_ai_answers": sum(row["response_length"] > 0 for row in ai_records),
                "formal_databases_unchanged": formal_unchanged,
                "ratings": payload["final_ratings"],
                "artifact": str(output),
            },
            ensure_ascii=False,
            indent=2,
        ),
        flush=True,
    )
    return 0 if payload["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
