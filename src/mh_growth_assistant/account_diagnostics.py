from __future__ import annotations

import json
from typing import Any, Mapping

from .combat_assets import ACCESSORY_SLOTS, BASE_EQUIPMENT_SLOTS, CombatAssetRepository, canonical_slot


PERSON_FIELDS = (
    "level", "hp", "mp", "damage", "spell_damage", "defense", "spell_defense",
    "speed", "strength", "magic", "constitution", "endurance", "agility",
)
EQUIPMENT_NUMERIC_FIELDS = (
    "item_level", "hit", "damage_stat", "defense_stat", "hp_stat", "mp_stat",
    "spirit_stat", "speed_stat", "spell_damage_stat", "gem_level", "rune_socket_count",
)
PET_NUMERIC_FIELDS = (
    "pet_level", "growth", "attack_qualification", "defense_qualification",
    "health_qualification", "mana_qualification", "speed_qualification", "skill_count",
)
PET_EQUIPMENT_NUMERIC_FIELDS = (
    "item_level", "damage_stat", "defense_stat", "hp_stat", "speed_stat",
)
CULTIVATION_FIELDS = (
    "attack_cultivation", "spell_cultivation", "defense_cultivation",
    "resistance_cultivation", "pet_attack_cultivation", "pet_spell_cultivation",
    "pet_defense_cultivation", "pet_resistance_cultivation",
)


def _present(value: Any) -> bool:
    return value not in (None, "", [], {})


def _check_fields(source: Mapping[str, Any], fields: tuple[str, ...]) -> tuple[list[str], list[str]]:
    success = [field for field in fields if _present(source.get(field))]
    missing = [field for field in fields if not _present(source.get(field))]
    return success, missing


def diagnose_account(account: Mapping[str, Any], snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    snapshot = dict(snapshot or {})
    character = dict(snapshot.get("character") or {})
    equipment = [dict(item) for item in snapshot.get("equipment") or []]
    pets = [dict(item) for item in snapshot.get("pets") or []]
    pet_equipment = [dict(item) for item in snapshot.get("pet_equipment") or []]
    cultivation = dict(snapshot.get("cultivation") or {})
    person_success, person_missing = _check_fields(character, PERSON_FIELDS)
    if _present(account.get("sect")):
        person_success.append("sect")
    else:
        person_missing.append("sect")
    skill_levels = character.get("skill_levels_json")
    if isinstance(skill_levels, str):
        try:
            skill_levels = json.loads(skill_levels)
        except (TypeError, ValueError):
            skill_levels = {}
    if not isinstance(skill_levels, Mapping):
        skill_levels = {}
    skill_levels = {
        str(key): value for key, value in skill_levels.items() if _present(value)
    }

    equipment_details = []
    equipment_known = 0
    equipment_expected = 0
    for item in equipment:
        known, missing = _check_fields(item, EQUIPMENT_NUMERIC_FIELDS)
        equipment_known += len(known)
        equipment_expected += len(EQUIPMENT_NUMERIC_FIELDS)
        equipment_details.append(
            {
                "slot": item.get("slot") or "未记录部位",
                "item_name": item.get("item_name") or "未记录名称",
                "known_fields": known,
                "missing_fields": missing,
            }
        )

    pet_details = []
    pet_known = 0
    pet_expected = 0
    for item in pets:
        known, missing = _check_fields(item, PET_NUMERIC_FIELDS)
        if _present(item.get("skill_names")) or _present(item.get("skills_summary")):
            known.append("skills")
        else:
            missing.append("skills")
        pet_known += len(known)
        pet_expected += len(PET_NUMERIC_FIELDS) + 1
        pet_details.append(
            {
                "pet_name": item.get("pet_name") or "未记录名称",
                "known_fields": known,
                "missing_fields": missing,
            }
        )

    pet_equipment_details = []
    pet_equipment_known = 0
    pet_equipment_expected = 0
    for item in pet_equipment:
        known, missing = _check_fields(item, PET_EQUIPMENT_NUMERIC_FIELDS)
        pet_equipment_known += len(known)
        pet_equipment_expected += len(PET_EQUIPMENT_NUMERIC_FIELDS)
        pet_equipment_details.append(
            {
                "equipment_type": item.get("equipment_type") or "未记录部位",
                "item_name": item.get("item_name") or "未记录名称",
                "known_fields": known,
                "missing_fields": missing,
            }
        )

    cultivation_success, cultivation_missing = _check_fields(cultivation, CULTIVATION_FIELDS)
    recorded_slots = {canonical_slot(item.get("slot")) for item in equipment}
    base_equipment_count = len(recorded_slots.intersection(BASE_EQUIPMENT_SLOTS))
    accessory_count = len(recorded_slots.intersection(ACCESSORY_SLOTS))
    known = (
        len(person_success) + int(bool(skill_levels)) + equipment_known + pet_known
        + pet_equipment_known + len(cultivation_success)
    )
    expected = (
        len(PERSON_FIELDS) + 1
        + (equipment_expected or len(EQUIPMENT_NUMERIC_FIELDS))
        + (pet_expected or len(PET_NUMERIC_FIELDS) + 1)
        + (pet_equipment_expected or len(PET_EQUIPMENT_NUMERIC_FIELDS))
        + 1
        + len(CULTIVATION_FIELDS)
    )
    return {
        "account_id": account.get("account_id"),
        "slot_no": account.get("slot_no"),
        "character_name": account.get("character_name"),
        "sect": account.get("sect"),
        "snapshot_id": snapshot.get("snapshot_id"),
        "read_status": "读取成功" if snapshot else "读取失败",
        "person": {"known_fields": person_success, "missing_fields": person_missing},
        "skills": {
            "known_fields": list(skill_levels.keys()),
            "missing_fields": [] if skill_levels else ["skill_levels_json"],
            "values": dict(skill_levels),
        },
        "equipment": {
            "count": len(equipment), "details": equipment_details,
            "missing_fields": [] if equipment else ["equipment_records"],
            "character_equipment": {"known": base_equipment_count, "expected": 6},
            "accessories": {"known": accessory_count, "expected": 4},
        },
        "pets": {
            "count": len(pets), "details": pet_details,
            "missing_fields": [] if pets else ["pet_records"],
        },
        "pet_equipment": {
            "count": len(pet_equipment), "details": pet_equipment_details,
            "missing_fields": [] if pet_equipment else ["pet_equipment_records"],
        },
        "cultivation": {"known_fields": cultivation_success, "missing_fields": cultivation_missing},
        "ai_readable_percent": round(known * 100 / expected, 1) if expected else 0.0,
    }


class AccountDataDiagnosticService:
    def __init__(self, repository):
        self.repository = repository
        self.combat_assets = CombatAssetRepository(repository.database_path)
        self.combat_assets.bootstrap_profiles()

    def diagnose_group(self, group_id: int) -> dict[str, Any]:
        accounts = self.repository.list_accounts(int(group_id))
        rows = []
        for account in accounts:
            row = diagnose_account(
                account, self.repository.get_latest_snapshot(int(account["account_id"]))
            )
            row["combat_asset_diagnostic"] = self.combat_assets.diagnose_account(
                int(account["account_id"])
            )
            rows.append(row)
        return {
            "group_id": int(group_id),
            "account_count": len(rows),
            "success_count": sum(item["read_status"] == "读取成功" for item in rows),
            "accounts": rows,
            "average_readable_percent": round(
                sum(float(item["ai_readable_percent"]) for item in rows) / len(rows), 1
            ) if rows else 0.0,
        }


def format_diagnostic_account(item: Mapping[str, Any]) -> str:
    person = item.get("person") or {}
    cultivation = item.get("cultivation") or {}
    equipment = item.get("equipment") or {}
    pets = item.get("pets") or {}
    return (
        f"{item.get('slot_no')}号 {item.get('character_name') or '未命名'}｜{item.get('read_status')}｜"
        f"snapshot_id:{item.get('snapshot_id') or '无'}｜AI可读取{item.get('ai_readable_percent', 0)}%\n"
        f"人物已读：{', '.join(person.get('known_fields') or []) or '无'}；"
        f"缺失：{', '.join(person.get('missing_fields') or []) or '无'}\n"
        f"人物装备：{(equipment.get('character_equipment') or {}).get('known', 0)}/6；"
        f"灵饰：{(equipment.get('accessories') or {}).get('known', 0)}/4；宝宝：{pets.get('count', 0)}只；"
        f"宠装：{(item.get('pet_equipment') or {}).get('count', 0)}件\n"
        f"修炼已读：{', '.join(cultivation.get('known_fields') or []) or '无'}；"
        f"缺失：{', '.join(cultivation.get('missing_fields') or []) or '无'}"
    )
