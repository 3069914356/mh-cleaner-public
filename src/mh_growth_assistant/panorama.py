from __future__ import annotations

from collections import Counter
from typing import Any

from .analysis_repository import AnalysisRepository
from .currency import cny_to_game_coin, format_dual_price
from .daily_decision import is_combat_account
from .knowledge_repository import KnowledgeRepository
from .repository import GrowthRepository, ValidationError


def _recorded(value: Any) -> str:
    return "未记录" if value in (None, "") else str(value)


def _numeric_parts(item: dict[str, Any], fields: tuple[tuple[str, str], ...]) -> list[str]:
    return [f"{label}{item[field]}" for field, label in fields if item.get(field) not in (None, "")]


def format_equipment_numeric(item: dict[str, Any]) -> str:
    parts = _numeric_parts(
        item,
        (
            ("hit", "命中"), ("damage_stat", "伤害"), ("defense_stat", "防御"),
            ("hp_stat", "气血"), ("mp_stat", "魔法"), ("spirit_stat", "灵力"),
            ("speed_stat", "速度"), ("spell_damage_stat", "法伤"),
            ("spell_defense_stat", "法防"), ("healing_stat", "治疗"),
            ("fixed_damage_stat", "固伤"), ("bonus_damage_stat", "附加伤害"),
            ("bonus_spell_damage_stat", "附加法伤"),
            ("bonus_fixed_damage_stat", "附加固伤"),
            ("dual_defense_stat", "双防"),
            ("strength_stat", "力量"), ("magic_stat", "魔力"),
            ("constitution_stat", "体质"), ("endurance_stat", "耐力"),
            ("agility_stat", "敏捷"),
        ),
    )
    gem = ""
    if item.get("gem_type") or item.get("gem_level") is not None:
        gem = (
            f"宝石类型{_recorded(item.get('gem_type'))}、"
            f"等级{_recorded(item.get('gem_level'))}"
        )
    rune = ""
    if any(item.get(field) not in (None, "") for field in ("rune_socket_count", "rune_combination", "rune_level")):
        rune = (
            f"符石孔数{_recorded(item.get('rune_socket_count'))}、"
            f"组合{_recorded(item.get('rune_combination'))}、"
            f"等级{_recorded(item.get('rune_level'))}"
        )
    star = ""
    if item.get("star_stone_level") is not None or item.get("star_stone_count") is not None:
        star = (
            f"星辉石等级{_recorded(item.get('star_stone_level'))}、"
            f"数量{_recorded(item.get('star_stone_count'))}"
        )
    return "、".join([*parts, *([gem] if gem else []), *([rune] if rune else []), *([star] if star else [])]) or "数字属性未记录"


def format_pet_numeric(item: dict[str, Any]) -> str:
    parts = _numeric_parts(
        item,
        (
            ("attack_qualification", "攻资"), ("defense_qualification", "防资"),
            ("health_qualification", "体资"), ("mana_qualification", "法资"),
            ("speed_qualification", "速资"), ("attack_stat", "攻击"),
            ("defense_stat", "防御"), ("hp_stat", "气血"), ("mp_stat", "魔法"),
            ("spell_damage_stat", "法伤"), ("speed_stat", "速度"),
            ("skill_count", "技能数"),
        ),
    )
    return "、".join(parts) or "数字属性未记录"


def format_pet_equipment_numeric(item: dict[str, Any]) -> str:
    parts = _numeric_parts(
        item,
        (
            ("damage_stat", "伤害"), ("defense_stat", "防御"),
            ("hp_stat", "气血"), ("speed_stat", "速度"),
            ("spirit_stat", "灵力"),
        ),
    )
    return "、".join(parts) or "数字属性未记录"


def _known_count(mapping: dict[str, Any], fields: tuple[str, ...]) -> int:
    return sum(mapping.get(field) not in (None, "") for field in fields)


CHARACTER_FIELDS = (
    "level", "hp", "mp", "damage", "spell_damage", "defense", "speed",
    "strength", "magic", "constitution", "endurance", "agility",
)
CULTIVATION_FIELDS = (
    "attack_cultivation", "spell_cultivation", "defense_cultivation",
    "resistance_cultivation", "pet_attack_cultivation", "pet_spell_cultivation",
    "pet_defense_cultivation", "pet_resistance_cultivation",
    "school_skill_summary", "auxiliary_skill_summary",
)
RESOURCE_FIELDS = (
    "game_coin_wan", "reserve_coin_wan", "available_cash_yuan", "inventory_summary",
)
PET_FIELDS = (
    "pet_type", "pet_level", "growth", "qualification_summary",
    "skills_summary", "attribute_summary", "purpose",
)
PET_EQUIPMENT_FIELDS = (
    "equipment_type", "item_name", "item_level", "primary_stats", "skills_summary",
    "gem_summary", "set_effect", "special_effects", "equipped_state",
)
EXPECTED_EQUIPMENT = (
    ("武器", {"武器"}),
    ("头盔/发钗", {"头盔", "发钗", "头盔/发钗"}),
    ("项链", {"项链"}),
    ("衣服", {"衣服", "女衣", "男衣"}),
    ("腰带", {"腰带"}),
    ("鞋子", {"鞋子"}),
    ("戒指", {"戒指"}),
    ("耳饰", {"耳饰"}),
    ("手镯", {"手镯"}),
    ("佩饰", {"佩饰", "配饰"}),
)


def _percent(known: float, total: float) -> int:
    if total <= 0:
        return 0
    return max(0, min(100, round(known * 100 / total)))


def _equipment_completeness(equipment: list[dict[str, Any]]) -> dict[str, Any]:
    slots = {str(item.get("slot") or "").strip() for item in equipment}
    present: list[str] = []
    missing: list[str] = []
    for label, aliases in EXPECTED_EQUIPMENT:
        (present if slots.intersection(aliases) else missing).append(label)
    return {
        "percent": _percent(len(present), len(EXPECTED_EQUIPMENT)),
        "known": len(present),
        "total": len(EXPECTED_EQUIPMENT),
        "missing": missing,
        "basis": f"已记录{len(present)}/{len(EXPECTED_EQUIPMENT)}个标准装备部位",
    }


def _list_field_completeness(
    rows: list[dict[str, Any]], fields: tuple[str, ...], *, empty_label: str
) -> dict[str, Any]:
    if not rows:
        return {
            "percent": 0,
            "known": 0,
            "total": len(fields),
            "missing": [empty_label],
            "basis": f"尚未记录{empty_label}",
        }
    known = sum(_known_count(row, fields) for row in rows)
    total = len(rows) * len(fields)
    missing_fields: list[str] = []
    for index, row in enumerate(rows, start=1):
        missing_count = len(fields) - _known_count(row, fields)
        if missing_count:
            missing_fields.append(f"第{index}项缺{missing_count}个字段")
    return {
        "percent": _percent(known, total),
        "known": known,
        "total": total,
        "missing": missing_fields,
        "basis": f"{len(rows)}项资料已记录{known}/{total}个关键字段",
    }


def _mapping_completeness(
    mapping: dict[str, Any], fields: tuple[str, ...], labels: dict[str, str]
) -> dict[str, Any]:
    known = _known_count(mapping, fields)
    missing = [labels.get(field, field) for field in fields if mapping.get(field) in (None, "")]
    return {
        "percent": _percent(known, len(fields)),
        "known": known,
        "total": len(fields),
        "missing": missing,
        "basis": f"已记录{known}/{len(fields)}个关键字段",
    }


def _snapshot_completeness(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    if snapshot is None:
        empty = {"percent": 0, "known": 0, "total": 1, "missing": ["缺确认快照"], "basis": "尚无确认快照"}
        return {
            "overall_percent": 0,
            "sections": {name: dict(empty) for name in ("人物", "装备", "宝宝", "宠装", "修炼", "资源")},
            "missing_summary": ["缺确认快照"],
        }
    character = snapshot.get("character") or {}
    cultivation = snapshot.get("cultivation") or {}
    resources = snapshot.get("resources") or {}
    character_labels = {
        "level": "等级", "hp": "气血", "mp": "魔法", "damage": "伤害",
        "spell_damage": "法伤", "defense": "防御", "speed": "速度",
        "strength": "力量", "magic": "魔力", "constitution": "体质",
        "endurance": "耐力", "agility": "敏捷",
    }
    cultivation_labels = {
        "attack_cultivation": "攻击修炼", "spell_cultivation": "法术修炼",
        "defense_cultivation": "防御修炼", "resistance_cultivation": "抗法修炼",
        "pet_attack_cultivation": "宝宝攻击修炼", "pet_spell_cultivation": "宝宝法术修炼",
        "pet_defense_cultivation": "宝宝防御修炼", "pet_resistance_cultivation": "宝宝抗法修炼",
        "school_skill_summary": "门派技能", "auxiliary_skill_summary": "辅助技能",
    }
    resource_labels = {
        "game_coin_wan": "游戏币", "reserve_coin_wan": "储备金",
        "available_cash_yuan": "可投入现金", "inventory_summary": "可投入资源",
    }
    sections = {
        "人物": _mapping_completeness(character, CHARACTER_FIELDS, character_labels),
        "装备": _equipment_completeness(snapshot.get("equipment") or []),
        "宝宝": _list_field_completeness(snapshot.get("pets") or [], PET_FIELDS, empty_label="宝宝资料"),
        "宠装": _list_field_completeness(
            snapshot.get("pet_equipment") or [], PET_EQUIPMENT_FIELDS, empty_label="宝宝装备"
        ),
        "修炼": _mapping_completeness(cultivation, CULTIVATION_FIELDS, cultivation_labels),
        "资源": _mapping_completeness(resources, RESOURCE_FIELDS, resource_labels),
    }
    overall = round(sum(section["percent"] for section in sections.values()) / len(sections))
    missing_summary: list[str] = []
    for name, section in sections.items():
        if section["percent"] < 100:
            detail = "、".join(section["missing"][:3]) or "资料不完整"
            missing_summary.append(f"{name}：{detail}")
    return {
        "overall_percent": overall,
        "sections": sections,
        "missing_summary": missing_summary,
    }


def _growth_changes(
    current: dict[str, Any] | None,
    previous: dict[str, Any] | None,
    value_records: list[dict[str, Any]],
) -> dict[str, Any]:
    result = {
        "has_previous": previous is not None,
        "attribute_changes": [],
        "equipment_changes": [],
        "pet_changes": [],
        "value_changes": [],
    }
    if current is None:
        return result
    if previous is not None:
        labels = {
            "hp": "气血", "mp": "魔法", "damage": "伤害", "spell_damage": "法伤",
            "defense": "防御", "speed": "速度", "strength": "力量", "magic": "魔力",
            "constitution": "体质", "endurance": "耐力", "agility": "敏捷",
        }
        current_character = current.get("character") or {}
        previous_character = previous.get("character") or {}
        for field, label in labels.items():
            before = previous_character.get(field)
            after = current_character.get(field)
            if before in (None, "") or after in (None, ""):
                continue
            try:
                delta = float(after) - float(before)
            except (TypeError, ValueError):
                continue
            if delta:
                delta_text = f"+{delta:g}" if delta > 0 else f"{delta:g}"
                result["attribute_changes"].append(f"{label}{delta_text}（{before}→{after}）")

        def by_key(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
            return {str(row.get(key) or "").strip(): row for row in rows if row.get(key)}

        old_equipment = by_key(previous.get("equipment") or [], "slot")
        new_equipment = by_key(current.get("equipment") or [], "slot")
        for slot in sorted(set(old_equipment) | set(new_equipment)):
            before = old_equipment.get(slot)
            after = new_equipment.get(slot)
            if before is None:
                result["equipment_changes"].append(f"新增{slot}：{after.get('item_name') or '未命名装备'}")
            elif after is None:
                result["equipment_changes"].append(f"移除{slot}：{before.get('item_name') or '未命名装备'}")
            elif any(
                before.get(field) != after.get(field)
                for field in ("item_name", "primary_stats", "special_effects", "set_effect", "gem_summary")
            ):
                result["equipment_changes"].append(
                    f"更换{slot}：{before.get('item_name') or '旧装备'}→{after.get('item_name') or '新装备'}"
                )

        old_pets = by_key(previous.get("pets") or [], "pet_name")
        new_pets = by_key(current.get("pets") or [], "pet_name")
        for name in sorted(set(old_pets) | set(new_pets)):
            before = old_pets.get(name)
            after = new_pets.get(name)
            if before is None:
                result["pet_changes"].append(f"新增宝宝：{name}")
            elif after is None:
                result["pet_changes"].append(f"移除宝宝：{name}")
            elif any(before.get(field) != after.get(field) for field in ("growth", "skills_summary", "purpose")):
                result["pet_changes"].append(f"宝宝资料变化：{name}")
    if len(value_records) >= 2:
        latest, earlier = value_records[0], value_records[1]
        delta = float(latest["total_value_yuan"]) - float(earlier["total_value_yuan"])
        delta_text = f"+{delta:g}" if delta > 0 else f"{delta:g}"
        result["value_changes"].append(
            f"最近人工估值{delta_text}元（{earlier['total_value_yuan']:g}→{latest['total_value_yuan']:g}）"
        )
    return result


class AccountPanoramaService:
    """Read-only assembly of one account's complete confirmed archive."""

    def __init__(
        self,
        account_repository: GrowthRepository,
        analysis_repository: AnalysisRepository,
        knowledge_repository: KnowledgeRepository | None = None,
        runtime_repository: Any | None = None,
    ):
        self.account_repository = account_repository
        self.analysis_repository = analysis_repository
        self.knowledge_repository = knowledge_repository
        self.runtime_repository = runtime_repository

    @staticmethod
    def _shared_asset_category(item: dict[str, Any]) -> str:
        text = " ".join(
            str(item.get(key) or "")
            for key in ("item_type", "standard_name", "attribute_spec")
        )
        if any(token in text for token in ("宝宝", "宠物", "胚子", "召唤兽")):
            return "宝宝"
        if any(token in text for token in ("法宝", "试剑石", "金甲", "葫芦")):
            return "法宝"
        if any(token in text for token in ("材料", "符石", "宝石", "强化石", "吸附石")):
            return "材料"
        if item.get("item_type") == "装备" or any(
            token in text for token in ("装备", "环装", "头盔", "项链", "腰带", "鞋", "武器", "衣服")
        ):
            return "装备"
        return "物品"

    def build_group_display(self, group_id: int) -> dict[str, Any]:
        """Assemble group roster and existing shared material for display only."""
        group = self.account_repository.get_group(int(group_id))
        if group is None:
            raise ValidationError("五开组合不存在")
        accounts = self.account_repository.list_accounts(int(group_id))
        roster: list[dict[str, Any]] = []
        for account in accounts:
            snapshot = self.account_repository.get_latest_snapshot(int(account["account_id"]))
            completeness = _snapshot_completeness(snapshot)
            roster.append(
                {
                    **account,
                    "snapshot": snapshot,
                    "completeness": completeness,
                }
            )

        price_records = self.analysis_repository.list_price_records(limit=5000)
        active_prices = [item for item in price_records if item.get("status") == "ACTIVE"]
        warehouse_records = [
            item for item in active_prices if "仓库清单" in str(item.get("source") or "")
        ]
        shared_assets: list[dict[str, Any]] = []
        for item in warehouse_records:
            shared_assets.append(
                {
                    **item,
                    "asset_category": self._shared_asset_category(item),
                }
            )

        personal_documents: list[dict[str, Any]] = []
        if self.knowledge_repository is not None:
            personal_documents = self.knowledge_repository.search_personal(
                "", linked_group_id=int(group_id), include_old_versions=True, limit=200
            )
        ai_history = [
            item
            for item in personal_documents
            if item.get("source_type") == "AI历史方案" or item.get("reference_only")
        ]
        display_server_name = str(group.get("server_name") or "").strip()
        if not display_server_name or "?" in display_server_name:
            source_candidates = [
                str(item.get("source") or item.get("file_path") or "")
                for item in personal_documents
            ] + [str(item.get("source") or "") for item in active_prices]
            for source in source_candidates:
                parts = [part for part in source.replace("/", "\\").split("\\") if part]
                if "梦幻西游" in parts:
                    index = parts.index("梦幻西游")
                    if index + 1 < len(parts) and parts[index + 1] not in (
                        "deepseek分析", "梦幻西游资料清洗器", "清洗结果", "攻略资料",
                    ):
                        display_server_name = parts[index + 1]
                        break
        levels = [
            int(((item.get("snapshot") or {}).get("character") or {}).get("level"))
            for item in roster
            if ((item.get("snapshot") or {}).get("character") or {}).get("level") not in (None, "")
            and is_combat_account(item)
        ]
        common_level = Counter(levels).most_common(1)[0][0] if levels else None
        display_group_name = str(group.get("group_name") or "").strip()
        if not display_group_name or "?" in display_group_name:
            display_group_name = (
                f"{display_server_name or '未命名'}{common_level or ''}五开"
            )
        return {
            "group": group,
            "display_group_name": display_group_name,
            "display_server_name": display_server_name or "未填写",
            "accounts": roster,
            "combat_accounts": [item for item in roster if is_combat_account(item)],
            "support_accounts": [item for item in roster if not is_combat_account(item)],
            "shared_assets": shared_assets,
            "price_record_count": len(price_records),
            "active_price_record_count": len(active_prices),
            "ai_history": ai_history,
            "personal_document_count": len(personal_documents),
        }

    def build(self, account_id: int, snapshot_id: int | None = None) -> dict[str, Any]:
        account = self.account_repository.get_account(int(account_id))
        if account is None:
            raise ValidationError("账号不存在")
        group = self.account_repository.get_group(int(account["group_id"]))
        if group is None:
            raise ValidationError("账号所属五开组合不存在")
        snapshot = (
            self.account_repository.get_snapshot(account_id, snapshot_id)
            if snapshot_id is not None
            else self.account_repository.get_latest_snapshot(account_id)
        )
        versions = self.account_repository.list_snapshots(account_id)
        investments = [
            item for item in self.account_repository.list_investments(int(account["group_id"]))
            if item.get("account_id") == int(account_id)
        ]
        value_records = self.account_repository.list_account_values(int(account_id))
        investment_effects = self.account_repository.list_investment_effects(int(account_id))
        completeness = _snapshot_completeness(snapshot)
        previous_snapshot = None
        if snapshot is not None:
            previous_version = next(
                (
                    item for item in versions
                    if int(item["version_no"]) < int(snapshot["version_no"])
                ),
                None,
            )
            if previous_version is not None:
                previous_snapshot = self.account_repository.get_snapshot(
                    int(account_id), int(previous_version["snapshot_id"])
                )
        growth_changes = _growth_changes(snapshot, previous_snapshot, value_records)

        group_accounts = self.account_repository.list_accounts(int(account["group_id"]))
        combat_accounts = [item for item in group_accounts if is_combat_account(item)] or group_accounts[:5]
        efficiency_known = 0
        efficiency_total = max(1, len(combat_accounts) * 4)
        efficiency_missing: list[str] = []
        for group_account in combat_accounts:
            slot = int(group_account["slot_no"])
            efficiency_known += 1
            group_snapshot = self.account_repository.get_latest_snapshot(
                int(group_account["account_id"])
            )
            if group_snapshot is None:
                efficiency_missing.append(f"{slot}号缺确认快照")
                continue
            efficiency_known += 1
            if (group_snapshot.get("character") or {}).get("speed") not in (None, ""):
                efficiency_known += 1
            else:
                efficiency_missing.append(f"{slot}号缺速度")
            if (group_snapshot.get("equipment") or []) and (group_snapshot.get("pets") or []):
                efficiency_known += 1
            else:
                efficiency_missing.append(f"{slot}号缺装备或宝宝资料")
        efficiency_percent = _percent(efficiency_known, efficiency_total)
        pet_score = round(
            completeness["sections"]["宝宝"]["percent"] * 0.75
            + completeness["sections"]["宠装"]["percent"] * 0.25
        )
        score_dimensions = {
            "装备完整度": {
                "score": completeness["sections"]["装备"]["percent"],
                "weight": 25,
                "basis": completeness["sections"]["装备"]["basis"],
            },
            "宝宝完整度": {
                "score": pet_score,
                "weight": 25,
                "basis": (
                    f"宝宝资料{completeness['sections']['宝宝']['percent']}%，"
                    f"宠装资料{completeness['sections']['宠装']['percent']}%"
                ),
            },
            "修炼完整度": {
                "score": completeness["sections"]["修炼"]["percent"],
                "weight": 20,
                "basis": completeness["sections"]["修炼"]["basis"],
            },
            "资源情况": {
                "score": completeness["sections"]["资源"]["percent"],
                "weight": 10,
                "basis": completeness["sections"]["资源"]["basis"],
            },
            "五开效率": {
                "score": efficiency_percent,
                "weight": 20,
                "basis": (
                    f"按{len(combat_accounts)}个参战账号的账号、快照、速度、装备宝宝覆盖率计分："
                    f"{efficiency_known}/{efficiency_total}项"
                ),
            },
        }
        health_score = round(
            sum(item["score"] * item["weight"] for item in score_dimensions.values())
            / 100
        )
        score_confidence = (
            "高" if completeness["overall_percent"] >= 85
            else ("中" if completeness["overall_percent"] >= 60 else "低")
        )

        ai_detail: dict[str, Any] | None = None
        for run in self.analysis_repository.list_analysis_runs(int(account["group_id"]), limit=100):
            if run["status"] == "COMPLETED":
                ai_detail = self.analysis_repository.get_analysis_run(int(run["analysis_run_id"]))
                break

        advantages: list[str] = []
        shortfalls: list[str] = []
        if snapshot is None:
            shortfalls.append("尚无用户确认的账号快照")
        else:
            character = snapshot.get("character") or {}
            advantages.append(f"已有确认快照V{snapshot['version_no']}，来源与历史可追溯")
            if character.get("level") is not None:
                advantages.append(f"人物等级已确认：{character['level']}")
            core_fields = ("hp", "mp", "damage", "spell_damage", "defense", "speed")
            known_core = _known_count(character, core_fields)
            if known_core:
                advantages.append(f"六项核心人物属性已记录{known_core}项")
            if known_core < len(core_fields):
                shortfalls.append(f"六项核心人物属性仍缺{len(core_fields) - known_core}项")
            equipment_count = len(snapshot.get("equipment") or [])
            pet_count = len(snapshot.get("pets") or [])
            if equipment_count:
                advantages.append(f"已记录{equipment_count}件人物装备")
            else:
                shortfalls.append("尚未记录人物装备")
            if pet_count:
                advantages.append(f"已记录{pet_count}只宠物")
            else:
                shortfalls.append("尚未记录宠物")
            cultivation = snapshot.get("cultivation") or {}
            known_cultivation = _known_count(
                cultivation,
                (
                    "attack_cultivation", "spell_cultivation",
                    "defense_cultivation", "resistance_cultivation",
                    "pet_attack_cultivation", "pet_spell_cultivation",
                    "pet_defense_cultivation", "pet_resistance_cultivation",
                ),
            )
            if known_cultivation:
                advantages.append(f"已记录{known_cultivation}项人物/宠物修炼")
            else:
                shortfalls.append("尚未记录人物或宠物修炼")

        recent_direction = "尚无正式AI分析"
        next_suggestion = "先补齐缺失档案，再运行正式AI分析"
        estimated_investment = "待询价"
        expected_improvement = "补齐资料后再判断"
        guide_basis: list[dict[str, Any]] = []
        ai_shortfalls: list[str] = []
        if ai_detail:
            ai_shortfalls = [str(item) for item in ai_detail.get("shortfalls", [])]
            final_output = ai_detail.get("final_output") or {}
            plans = final_output.get("plans") or []
            plan_a = next((plan for plan in plans if plan.get("plan_code") == "A"), None)
            if plan_a:
                recent_direction = str(plan_a.get("summary") or plan_a.get("title") or recent_direction)
                steps = plan_a.get("steps") or []
                if steps:
                    next_suggestion = str(steps[0].get("action") or next_suggestion)
                    estimated_investment = (
                        f"游戏币：{steps[0].get('game_coin_cost') or '待核算'}；"
                        f"人民币辅助：{steps[0].get('cash_cost') or '待换算'}；"
                        f"时间：{steps[0].get('time_cost') or '待核算'}"
                    )
                    expected_improvement = str(
                        steps[0].get("expected_improvement") or expected_improvement
                    )
                    registry = ai_detail.get("evidence_registry") or {}
                    for source_id in steps[0].get("source_ids") or []:
                        if str(source_id).startswith("document_id:") and source_id in registry:
                            guide_basis.append(dict(registry[source_id]))

        recommended_reading: list[dict[str, Any]] = []
        if self.knowledge_repository is not None:
            queries = (
                f"{(snapshot or {}).get('character', {}).get('level') or ''} {account.get('sect') or ''} 五开",
                "装备提升",
                "宝宝提升",
                "副本",
            )
            seen_documents: set[str] = set()
            for query in queries:
                try:
                    results = self.knowledge_repository.search_knowledge(query.strip(), limit=4)
                except ValidationError:
                    results = []
                for item in results:
                    if item["document_id"] in seen_documents:
                        continue
                    seen_documents.add(item["document_id"])
                    recommended_reading.append(item)
                    if len(recommended_reading) >= 10:
                        break
                if len(recommended_reading) >= 10:
                    break

        latest_value = value_records[0] if value_records else None
        current_value = (
            latest_value["total_value_yuan"]
            if latest_value is not None else account.get("current_estimated_value_yuan")
        )
        if snapshot is None:
            growth_stage = "资料待建立"
        elif ai_detail is None:
            growth_stage = "档案已建立，等待首次正式分析"
        elif investments:
            growth_stage = "持续投入与效果验证阶段"
        else:
            growth_stage = "方案评估阶段"
        current_goal = (
            ai_detail.get("user_goal") if ai_detail else (group.get("game_mode") or "尚未设置")
        )
        combined_shortfalls = list(dict.fromkeys(shortfalls + ai_shortfalls))
        assigned_team_assets: list[dict[str, Any]] = []
        if self.runtime_repository is not None:
            assigned_team_assets = [
                item
                for item in self.runtime_repository.list_team_assets(
                    int(account["group_id"]), limit=5000
                )
                if int(item.get("current_account_id") or 0) == int(account_id)
                and str(item.get("status") or "") == "CURRENT_USE"
            ]

        return {
            "group": group,
            "account": account,
            "snapshot": snapshot,
            "versions": versions,
            "investments": investments,
            "value_records": value_records,
            "investment_effects": investment_effects,
            "assigned_team_assets": assigned_team_assets,
            "completeness": completeness,
            "health_score": {
                "score": health_score,
                "confidence": score_confidence,
                "dimensions": score_dimensions,
                "basis_note": (
                    "资料驱动评分：只依据已确认字段覆盖率和五开资料准备度，"
                    "不代表战斗力、市场价格或投资收益。"
                ),
                "missing": list(dict.fromkeys(
                    completeness["missing_summary"] + efficiency_missing
                )),
            },
            "growth_changes": growth_changes,
            "current_status": {
                "current_value_yuan": current_value,
                "valuation_source": latest_value["valuation_source"] if latest_value else "账号档案人工估值",
                "valuation_time": latest_value["valuation_time"] if latest_value else "",
                "growth_stage": growth_stage,
                "current_goal": current_goal,
                "current_shortfalls": combined_shortfalls,
            },
            "growth_route": {
                "current_state": (
                    f"{character.get('level') or '等级未填'}级{account.get('sect') or '门派未填'}，"
                    f"快照V{snapshot['version_no']}" if snapshot else "尚无确认快照"
                ),
                "found_problem": combined_shortfalls[0] if combined_shortfalls else "未发现已证实短板",
                "suggested_improvement": next_suggestion,
                "estimated_investment": estimated_investment,
                "expected_improvement": expected_improvement,
                "guide_basis": guide_basis,
            },
            "recommended_reading": recommended_reading,
            "advantages": advantages,
            "shortfalls": shortfalls,
            "ai_summary": {
                "analysis_run_id": ai_detail.get("analysis_run_id") if ai_detail else None,
                "analysis_time": ai_detail.get("completed_at") if ai_detail else "",
                "uses_selected_snapshot": (
                    snapshot is not None
                    and ai_detail is not None
                    and int(snapshot["snapshot_id"]) in {
                        int(value) for value in ai_detail.get("account_snapshot_ids", [])
                    }
                ),
                "group_shortfalls": ai_shortfalls,
                "recent_direction": recent_direction,
                "next_suggestion": next_suggestion,
            },
            "exchange_rate": self.analysis_repository.get_exchange_rate(),
        }


def format_account_panorama(data: dict[str, Any]) -> str:
    account = data["account"]
    group = data["group"]
    snapshot = data["snapshot"]
    rate = data.get("exchange_rate")

    def dual_from_yuan(value: Any) -> str:
        if value is None or value == "":
            return "未填"
        return format_dual_price(
            cny_to_game_coin(value, rate), value, input_currency="CNY"
        )

    def investment_cost(item: dict[str, Any]) -> str:
        coin = float(item.get("game_coin_cost_wan") or 0)
        cash = float(item.get("cash_cost_yuan") or 0)
        if coin > 0:
            display = format_dual_price(coin, rate=rate)
            if cash > 0:
                display += f"；另有现金{cash:g}元"
            return display
        if cash > 0:
            return dual_from_yuan(cash)
        return "0万游戏币（≈0元）"
    lines = [
        "【基础信息】",
        f"账号编号：account_id:{account['account_id']}",
        f"角色名称：{account['character_name']}",
        f"服务器：{group['server_name'] or '未填写'}",
        f"门派：{account['sect'] or '未填写'}",
        f"五开位置：{account['slot_no']}号",
        f"当前定位：{account['role_position'] or '未填写'}",
        f"账号类型：{account.get('account_type') or '参战账号'}"
        + ("（按定位不参战）" if not is_combat_account(account) else ""),
        f"账号状态：{account['status']}",
    ]
    if snapshot is None:
        lines.extend(("", "当前没有用户确认快照。请先完成批量导入预览和确认。"))
        return "\n".join(lines)

    identity = snapshot.get("identity") or {}
    character = snapshot.get("character") or {}
    lines.extend(
        (
            f"快照：V{snapshot['version_no']} / snapshot_id:{snapshot['snapshot_id']}",
            f"快照时间：{snapshot['created_at']}",
            f"导入服务器：{identity.get('server_name') or group['server_name'] or '未填写'}",
            f"导入门派：{identity.get('sect') or account['sect'] or '未填写'}",
            f"角色造型：{identity.get('character_role') or '未记录'}",
            f"性别：{ {'MALE': '男', 'FEMALE': '女'}.get(str(identity.get('gender') or '').upper(), '未记录') }",
            f"种族：{identity.get('race') or '未记录'}",
            f"当前武器类型：{identity.get('weapon_type') or '未记录'}",
            f"团队职责：{identity.get('team_duty') or account.get('team_duty') or '未记录'}",
            "",
            "【账号成长评分】",
            f"综合评分：{data['health_score']['score']}分  依据可信度：{data['health_score']['confidence']}",
            data["health_score"]["basis_note"],
            *(
                f"{name}：{item['score']}分（权重{item['weight']}%）；{item['basis']}"
                for name, item in data["health_score"]["dimensions"].items()
            ),
            "",
            "【资料完整度】",
            f"总体：{data['completeness']['overall_percent']}%",
            *(
                f"{name}：{item['percent']}%；{item['basis']}"
                for name, item in data["completeness"]["sections"].items()
            ),
            "缺失项：" + ("；".join(data["completeness"]["missing_summary"]) or "无"),
            "",
            "【当前状态】",
            f"当前账号价值：{dual_from_yuan(data['current_status']['current_value_yuan'])}",
            f"估值来源：{data['current_status']['valuation_source']}  "
            f"时间：{data['current_status']['valuation_time'] or '未填写'}",
            f"当前成长阶段：{data['current_status']['growth_stage']}",
            f"当前目标：{data['current_status']['current_goal']}",
            "当前短板：" + ("；".join(data['current_status']['current_shortfalls']) or "未发现已证实短板"),
            "",
            "【成长路线】",
            f"当前状态：{data['growth_route']['current_state']}",
            "↓",
            f"发现问题：{data['growth_route']['found_problem']}",
            "↓",
            f"建议提升：{data['growth_route']['suggested_improvement']}",
            "↓",
            f"预计投入：{data['growth_route']['estimated_investment']}",
            "↓",
            f"预期提升：{data['growth_route']['expected_improvement']}",
            "",
            "【人物属性】",
            f"等级：{_recorded(character.get('level'))}",
            f"气血：{_recorded(character.get('hp'))}    魔法：{_recorded(character.get('mp'))}",
            f"伤害：{_recorded(character.get('damage'))}    法伤：{_recorded(character.get('spell_damage'))}",
            f"防御：{_recorded(character.get('defense'))}    法防：{_recorded(character.get('spell_defense'))}    "
            f"速度：{_recorded(character.get('speed'))}",
            "五维："
            f"力量{_recorded(character.get('strength'))} / 魔力{_recorded(character.get('magic'))} / "
            f"体质{_recorded(character.get('constitution'))} / 耐力{_recorded(character.get('endurance'))} / "
            f"敏捷{_recorded(character.get('agility'))}",
            f"其他属性：{character.get('other_attributes') or '未记录'}",
            f"结构化技能等级：{character.get('skill_levels_json') or '未记录'}",
        )
    )

    cultivation = snapshot.get("cultivation") or {}
    lines.extend(
        (
            f"技能：{cultivation.get('school_skill_summary') or '未填写'}；"
            f"辅助技能：{cultivation.get('auxiliary_skill_summary') or '未填写'}",
            "人物修炼："
            f"攻{_recorded(cultivation.get('attack_cultivation'))} / "
            f"法{_recorded(cultivation.get('spell_cultivation'))} / "
            f"防{_recorded(cultivation.get('defense_cultivation'))} / "
            f"抗{_recorded(cultivation.get('resistance_cultivation'))}",
            "宠物修炼："
            f"攻{_recorded(cultivation.get('pet_attack_cultivation'))} / "
            f"法{_recorded(cultivation.get('pet_spell_cultivation'))} / "
            f"防{_recorded(cultivation.get('pet_defense_cultivation'))} / "
            f"抗{_recorded(cultivation.get('pet_resistance_cultivation'))}",
            "",
            "【人物装备】",
        )
    )
    equipment = snapshot.get("equipment") or []
    if not equipment:
        lines.append("未记录")
    for index, item in enumerate(equipment, start=1):
        lines.append(
            f"{index}. {item['slot']}｜{item.get('item_name') or '未命名'}｜"
            f"等级{item.get('item_level') if item.get('item_level') is not None else '未填'}｜"
            f"属性：{item.get('primary_stats') or '未填'}｜特技：{item.get('special_effects') or '无'}｜"
            f"套装：{item.get('set_effect') or '无'}｜宝石：{item.get('gem_summary') or '未填'}｜"
            f"数字：{format_equipment_numeric(item)}｜"
            f"成本：{dual_from_yuan(item.get('acquisition_cost_yuan'))}"
        )

    lines.extend(("", "【宠物列表】"))
    pets = snapshot.get("pets") or []
    if not pets:
        lines.append("未记录")
    for index, item in enumerate(pets, start=1):
        lines.append(
            f"{index}. {item['pet_name']}｜{item.get('pet_type') or '未填'}｜"
            f"等级{item.get('pet_level') if item.get('pet_level') is not None else '未填'}｜"
            f"成长{item.get('growth') if item.get('growth') is not None else '未填'}｜"
            f"资质：{item.get('qualification_summary') or '未填'}｜技能：{item.get('skills_summary') or '未填'}｜"
            f"技能名称：{item.get('skill_names') or '未记录'}｜数字：{format_pet_numeric(item)}｜"
            f"属性：{item.get('attribute_summary') or '未填'}｜用途：{item.get('purpose') or '未填'}"
        )

    lines.extend(("", "【宠物装备】"))
    pet_equipment = snapshot.get("pet_equipment") or []
    if not pet_equipment:
        lines.append("未记录")
    for index, item in enumerate(pet_equipment, start=1):
        lines.append(
            f"{index}. {item.get('equipment_type')}｜{item.get('item_name') or '未命名'}｜"
            f"等级{item.get('item_level') if item.get('item_level') is not None else '未填'}｜"
            f"关联宠物：{item.get('linked_pet_name') or '未指定'}｜"
            f"属性：{item.get('primary_stats') or '未填'}｜数字：{format_pet_equipment_numeric(item)}｜"
            f"技能：{item.get('skills_summary') or '未填'}｜"
            f"成本：{dual_from_yuan(item.get('acquisition_cost_yuan'))}"
        )

    resources = snapshot.get("resources") or {}
    lines.extend(
        (
            "",
            "【修炼与资源】",
            f"游戏币：{resources.get('game_coin_wan', '未填')}万    "
            f"储备金：{resources.get('reserve_coin_wan', '未填')}万    "
            f"可投入现金折算：{dual_from_yuan(resources.get('available_cash_yuan'))}",
            f"可投入资源：{resources.get('inventory_summary') or '未填写'}",
            "",
            "【账号价值历史】",
        )
    )
    if not data["value_records"]:
        lines.append("尚无追加式账号价值记录")
    for item in data["value_records"]:
        lines.append(
            f"value_record_id:{item['value_record_id']}｜{item['valuation_time']}｜"
            f"总值{dual_from_yuan(item['total_value_yuan'])}｜装备{dual_from_yuan(item.get('equipment_value_yuan'))}｜"
            f"宝宝{dual_from_yuan(item.get('pet_value_yuan'))}｜"
            f"修炼{dual_from_yuan(item.get('cultivation_value_yuan'))}｜"
            f"人物{dual_from_yuan(item.get('character_value_yuan'))}｜"
            f"来源：{item['valuation_source']}"
        )
    lines.extend(
        (
            "",
            "【投资记录】",
        )
    )
    investments = data["investments"]
    if not investments:
        lines.append("未记录该账号的投资")
    for item in investments:
        lines.append(
            f"{item['investment_date']}｜{item['target_name']}｜投入{investment_cost(item)}｜状态{item['status']}"
        )
    lines.extend(("", "【投资效果追踪】"))
    if not data["investment_effects"]:
        lines.append("尚无投资后效果记录")
    for item in data["investment_effects"]:
        damage_change = (
            item["after_damage"] - item["before_damage"]
            if item.get("before_damage") is not None and item.get("after_damage") is not None
            else None
        )
        speed_change = (
            item["after_speed"] - item["before_speed"]
            if item.get("before_speed") is not None and item.get("after_speed") is not None
            else None
        )
        value_change = (
            item["after_account_value_yuan"] - item["before_account_value_yuan"]
            if item.get("before_account_value_yuan") is not None
            and item.get("after_account_value_yuan") is not None else None
        )
        lines.append(
            f"effect_record_id:{item['effect_record_id']}｜投资：{item['target_name']}｜"
            f"伤害变化：{damage_change if damage_change is not None else '未填'}｜"
            f"速度变化：{speed_change if speed_change is not None else '未填'}｜"
            f"效率：{item.get('before_efficiency') or '未填'} → {item.get('after_efficiency') or '未填'}｜"
            f"账号价值变化：{dual_from_yuan(value_change)}｜"
            f"用户评价：{item.get('user_review') or '未填写'}"
        )

    changes = data["growth_changes"]
    lines.extend(("", "【成长变化】"))
    if not changes["has_previous"]:
        lines.append("尚无更早快照，暂不能比较账号成长变化")
    for label, key in (
        ("属性变化", "attribute_changes"),
        ("装备变化", "equipment_changes"),
        ("宝宝变化", "pet_changes"),
        ("价值变化", "value_changes"),
    ):
        values = changes[key]
        lines.append(f"{label}：" + ("；".join(values) if values else "本次未记录变化"))

    ai = data["ai_summary"]
    lines.extend(
        (
            "",
            "【AI分析摘要】",
            "当前优势：" + ("；".join(data["advantages"]) or "尚无可归纳优势"),
            "当前短板：" + ("；".join(data["shortfalls"]) or "当前档案未发现明显缺项"),
            "最近全组分析短板：" + ("；".join(ai["group_shortfalls"]) or "无正式分析记录"),
            f"最近提升方向：{ai['recent_direction']}",
            f"下一步建议：{ai['next_suggestion']}",
            f"分析来源：{('analysis_run_id:' + str(ai['analysis_run_id'])) if ai['analysis_run_id'] else '无'}",
            f"是否使用当前所选快照：{'是' if ai['uses_selected_snapshot'] else '否'}",
            "",
            "【成长路线攻略依据】",
        )
    )
    if not data["growth_route"]["guide_basis"]:
        lines.append("当前路线尚无已绑定攻略，不能形成确定结论")
    for item in data["growth_route"]["guide_basis"]:
        lines.extend(
            (
                f"攻略名称：{item.get('file_name') or '未命名攻略'}",
                f"document_id：{item.get('document_id')}",
                f"原文位置：{item.get('source_position') or '未记录'}",
                f"原文片段：{item.get('snippet') or '未记录'}",
                f"分类：{item.get('category') or '未分类'}  标签：{item.get('tags') or '无'}",
                "",
            )
        )
    lines.extend(
        (
            "【推荐阅读】",
        )
    )
    if not data["recommended_reading"]:
        lines.append("未检索到可自动关联的攻略")
    for index, item in enumerate(data["recommended_reading"], start=1):
        lines.append(
            f"{index}. {item['file_name']}｜document_id:{item['document_id']}｜"
            f"{item['category']}｜{item['source_position']}｜{item['snippet']}"
        )
    lines.extend(
        (
            "",
            "【原始文件来源】",
        )
    )
    sources = snapshot.get("source_links") or []
    if not sources:
        lines.append("该快照为手工录入或旧版本，没有批量导入来源记录")
    for item in sources:
        lines.append(
            f"import_segment_id:{item.get('import_segment_id')}｜{item['source_file_name']}｜"
            f"{item['source_file_path']}｜{item.get('parsed_content_types') or ''}"
        )
    return "\n".join(lines)
