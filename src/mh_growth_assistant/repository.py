from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from .database import connect_database, initialize_database


CHARACTER_FIELDS = (
    "level",
    "hp",
    "mp",
    "damage",
    "spell_damage",
    "defense",
    "speed",
    "spell_defense",
    "fixed_damage",
    "healing",
    "strength",
    "magic",
    "constitution",
    "endurance",
    "agility",
    "skill_levels_json",
    "other_attributes",
)

IDENTITY_FIELDS = (
    "account_name",
    "character_name",
    "server_name",
    "sect",
    "slot_no",
    "role_position",
    "gender",
    "character_role",
    "race",
    "weapon_type",
    "team_duty",
    "account_type",
)

EQUIPMENT_FIELDS = (
    "slot",
    "item_name",
    "item_level",
    "primary_stats",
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
    "bonus_damage_stat",
    "bonus_spell_damage_stat",
    "bonus_fixed_damage_stat",
    "dual_defense_stat",
    "strength_stat",
    "magic_stat",
    "constitution_stat",
    "endurance_stat",
    "agility_stat",
    "special_attributes",
    "special_effects",
    "set_effect",
    "equipped_state",
    "star_stone_level",
    "star_stone_count",
    "gem_summary",
    "gem_level",
    "gem_type",
    "rune_socket_count",
    "rune_combination",
    "rune_level",
    "repair_summary",
    "acquisition_cost_yuan",
    "estimated_value_yuan",
    "notes",
    "sort_order",
)

PET_FIELDS = (
    "pet_name",
    "pet_type",
    "pet_level",
    "growth",
    "qualification_summary",
    "attack_qualification",
    "defense_qualification",
    "health_qualification",
    "mana_qualification",
    "speed_qualification",
    "skills_summary",
    "skill_count",
    "skill_names",
    "attribute_summary",
    "attack_stat",
    "defense_stat",
    "hp_stat",
    "mp_stat",
    "spell_damage_stat",
    "speed_stat",
    "purpose",
    "acquisition_cost_yuan",
    "estimated_value_yuan",
    "notes",
    "sort_order",
)

PET_EQUIPMENT_FIELDS = (
    "equipment_type",
    "item_name",
    "item_level",
    "linked_pet_name",
    "primary_stats",
    "damage_stat",
    "defense_stat",
    "hp_stat",
    "speed_stat",
    "spirit_stat",
    "other_numeric_attributes",
    "skills_summary",
    "gem_summary",
    "set_effect",
    "special_effects",
    "equipped_state",
    "acquisition_cost_yuan",
    "notes",
    "sort_order",
)

CULTIVATION_FIELDS = (
    "attack_cultivation",
    "spell_cultivation",
    "defense_cultivation",
    "resistance_cultivation",
    "pet_attack_cultivation",
    "pet_spell_cultivation",
    "pet_defense_cultivation",
    "pet_resistance_cultivation",
    "school_skill_summary",
    "auxiliary_skill_summary",
    "notes",
)

RESOURCE_FIELDS = (
    "available_cash_yuan",
    "game_coin_wan",
    "reserve_coin_wan",
    "experience_wan",
    "daily_minutes",
    "weekly_hours",
    "points_summary",
    "inventory_summary",
    "notes",
)

SECTION_FIELDS = {
    "identity": IDENTITY_FIELDS,
    "character": CHARACTER_FIELDS,
    "equipment": EQUIPMENT_FIELDS,
    "pets": PET_FIELDS,
    "pet_equipment": PET_EQUIPMENT_FIELDS,
    "cultivation": CULTIVATION_FIELDS,
    "resources": RESOURCE_FIELDS,
}

TEXT_FIELDS = frozenset(
    {
        "other_attributes",
        "skill_levels_json",
        "account_name",
        "character_name",
        "server_name",
        "sect",
        "role_position",
        "account_type",
        "gender",
        "character_role",
        "race",
        "weapon_type",
        "team_duty",
        "slot",
        "item_name",
        "primary_stats",
        "special_attributes",
        "special_effects",
        "set_effect",
        "equipped_state",
        "gem_summary",
        "gem_type",
        "rune_combination",
        "repair_summary",
        "pet_name",
        "pet_type",
        "equipment_type",
        "item_name",
        "linked_pet_name",
        "qualification_summary",
        "skills_summary",
        "skill_names",
        "attribute_summary",
        "other_numeric_attributes",
        "purpose",
        "school_skill_summary",
        "auxiliary_skill_summary",
        "points_summary",
        "inventory_summary",
        "notes",
    }
)

ACCOUNT_STATUSES = frozenset({"ACTIVE", "PAUSED", "FOR_SALE", "SOLD"})
ACCOUNT_TYPES = frozenset({"参战账号", "辅助账号", "仓库账号", "摆摊账号"})
STRATEGIC_GOALS = frozenset({"LONG_TERM_USE", "PROFIT_OPERATION", "SELL_GROWTH"})
SNAPSHOT_SOURCE_PRIORITIES = {
    "ACCOUNT_FACT": 100,
    # The dedicated account-attribute library is the only tier-100 source.
    # Realtime updates remain confirmed history until the next fact-library
    # version consolidates them.
    "REALTIME": 90,
    "MANUAL": 80,
    "IMPORT": 70,
    "LEGACY": 50,
}
SNAPSHOT_CONFIRMATION_STATUSES = frozenset({"PENDING", "CONFIRMED", "REJECTED"})
INVESTMENT_CATEGORIES = frozenset(
    {"CHARACTER", "EQUIPMENT", "PET", "CULTIVATION", "RESOURCE", "OTHER"}
)
INVESTMENT_STATUSES = frozenset({"PLANNED", "IN_PROGRESS", "COMPLETED", "CANCELLED"})


class ValidationError(ValueError):
    """User-correctable data-entry validation error."""


def _required_text(value: Any, field_label: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValidationError(f"{field_label}不能为空")
    return text


def _optional_text(value: Any) -> str:
    return str(value or "").strip()


def _ensure_nonnegative(value: Any, field_label: str) -> Any:
    if value is not None and value < 0:
        raise ValidationError(f"{field_label}不能小于0")
    return value


def _row_to_dict(row) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _select_fields(fields: Sequence[str]) -> str:
    return ", ".join(fields)


def _clean_mapping(payload: Mapping[str, Any], fields: Sequence[str]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for field in fields:
        value = payload.get(field)
        if value is None and field == "equipped_state":
            value = "CURRENT"
        if value is None and field in TEXT_FIELDS:
            value = ""
        if isinstance(value, str):
            value = value.strip()
        cleaned[field] = value
    return cleaned


class GrowthRepository:
    """Persistence API for the account-growth MVP.

    Account state is immutable. Saving one section clones the latest complete
    snapshot and replaces only that section, so previously recorded versions
    remain available for later investment comparisons.
    """

    def __init__(self, database_path: Path):
        self.database_path = initialize_database(database_path)

    def create_group(self, payload: Mapping[str, Any]) -> int:
        group_name = _required_text(payload.get("group_name"), "五开组合名称")
        daily_minutes = _ensure_nonnegative(payload.get("daily_minutes"), "每日时间")
        sale_months = _ensure_nonnegative(payload.get("sale_horizon_months"), "出售周期")
        cash_budget = _ensure_nonnegative(payload.get("cash_budget_yuan"), "现金预算")
        strategic_goal = str(payload.get("strategic_goal") or "SELL_GROWTH").upper()
        if strategic_goal not in STRATEGIC_GOALS:
            raise ValidationError("五开战略目标不合法")
        with connect_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO five_open_groups(
                    group_name, server_name, game_mode, daily_minutes,
                    sale_horizon_months, cash_budget_yuan, strategic_goal, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_name,
                    _optional_text(payload.get("server_name")),
                    _optional_text(payload.get("game_mode")),
                    daily_minutes,
                    sale_months,
                    cash_budget,
                    strategic_goal,
                    _optional_text(payload.get("notes")),
                ),
            )
            return int(cursor.lastrowid)

    def update_group(self, group_id: int, payload: Mapping[str, Any]) -> None:
        group_name = _required_text(payload.get("group_name"), "五开组合名称")
        daily_minutes = _ensure_nonnegative(payload.get("daily_minutes"), "每日时间")
        sale_months = _ensure_nonnegative(payload.get("sale_horizon_months"), "出售周期")
        cash_budget = _ensure_nonnegative(payload.get("cash_budget_yuan"), "现金预算")
        strategic_goal = str(payload.get("strategic_goal") or "SELL_GROWTH").upper()
        if strategic_goal not in STRATEGIC_GOALS:
            raise ValidationError("五开战略目标不合法")
        with connect_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE five_open_groups
                SET group_name = ?, server_name = ?, game_mode = ?, daily_minutes = ?,
                    sale_horizon_months = ?, cash_budget_yuan = ?, strategic_goal = ?, notes = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE group_id = ?
                """,
                (
                    group_name,
                    _optional_text(payload.get("server_name")),
                    _optional_text(payload.get("game_mode")),
                    daily_minutes,
                    sale_months,
                    cash_budget,
                    strategic_goal,
                    _optional_text(payload.get("notes")),
                    group_id,
                ),
            )
            if cursor.rowcount != 1:
                raise ValidationError("要更新的五开组合不存在")

    def get_group(self, group_id: int) -> dict[str, Any] | None:
        with connect_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM five_open_groups WHERE group_id = ?", (group_id,)
            ).fetchone()
            return _row_to_dict(row)

    def update_group_strategy(self, group_id: int, strategic_goal: str) -> None:
        goal = str(strategic_goal or "").strip().upper()
        if goal not in STRATEGIC_GOALS:
            raise ValidationError("五开战略目标不合法")
        with connect_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE five_open_groups
                SET strategic_goal = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE group_id = ?
                """,
                (goal, int(group_id)),
            )
            if cursor.rowcount != 1:
                raise ValidationError("五开组合不存在")

    def list_groups(self) -> list[dict[str, Any]]:
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT g.*,
                       (SELECT COUNT(*) FROM accounts a WHERE a.group_id = g.group_id)
                           AS account_count,
                       (SELECT COUNT(*) FROM accounts a
                        WHERE a.group_id = g.group_id
                          AND a.account_type = '参战账号') AS combat_account_count,
                       (SELECT COUNT(*) FROM accounts a
                        WHERE a.group_id = g.group_id
                          AND a.account_type != '参战账号') AS auxiliary_account_count
                FROM five_open_groups g
                ORDER BY g.group_id
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def upsert_account(self, group_id: int, slot_no: int, payload: Mapping[str, Any]) -> int:
        if int(slot_no) < 1:
            raise ValidationError("账号号位必须是大于0的整数")
        character_name = _required_text(payload.get("character_name"), "角色名称")
        account_type = str(payload.get("account_type") or "参战账号").strip()
        if account_type not in ACCOUNT_TYPES:
            raise ValidationError("账号类型不合法")
        status = str(payload.get("status") or "ACTIVE").strip().upper()
        if status not in ACCOUNT_STATUSES:
            raise ValidationError("账号状态不合法")
        estimated_value = _ensure_nonnegative(
            payload.get("current_estimated_value_yuan"), "当前估值"
        )
        with connect_database(self.database_path) as connection:
            group = connection.execute(
                "SELECT 1 FROM five_open_groups WHERE group_id = ?", (group_id,)
            ).fetchone()
            if group is None:
                raise ValidationError("请先创建或选择五开组合")
            row = connection.execute(
                """
                INSERT INTO accounts(
                    group_id, slot_no, character_name, sect, role_position, team_duty,
                    account_type, status, current_estimated_value_yuan, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(group_id, slot_no) DO UPDATE SET
                    character_name = excluded.character_name,
                    sect = excluded.sect,
                    role_position = excluded.role_position,
                    team_duty = excluded.team_duty,
                    account_type = excluded.account_type,
                    status = excluded.status,
                    current_estimated_value_yuan = excluded.current_estimated_value_yuan,
                    notes = excluded.notes,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                RETURNING account_id
                """,
                (
                    group_id,
                    int(slot_no),
                    character_name,
                    _optional_text(payload.get("sect")),
                    _optional_text(payload.get("role_position")),
                    _optional_text(payload.get("team_duty")),
                    account_type,
                    status,
                    estimated_value,
                    _optional_text(payload.get("notes")),
                ),
            ).fetchone()
            return int(row["account_id"])

    def get_account(self, account_id: int) -> dict[str, Any] | None:
        with connect_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM accounts WHERE account_id = ?", (account_id,)
            ).fetchone()
            return _row_to_dict(row)

    def list_accounts(self, group_id: int) -> list[dict[str, Any]]:
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT a.*,
                       COALESCE((
                           SELECT MAX(s.version_no)
                           FROM account_snapshots s
                           WHERE s.account_id = a.account_id
                       ), 0) AS latest_version
                FROM accounts a
                WHERE a.group_id = ?
                ORDER BY a.slot_no
                """,
                (group_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_latest_snapshot_headers(self, group_id: int) -> list[dict[str, Any]]:
        """Return current fact pointers in one cheap query without loading payload tables."""
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT a.account_id, a.slot_no, a.character_name, a.sect,
                       a.role_position, a.account_type, a.status,
                       (
                           SELECT COALESCE(
                               (SELECT cs.snapshot_id FROM account_current_states cs
                                WHERE cs.account_id=a.account_id),
                               (SELECT s.snapshot_id
                                FROM account_snapshots s
                                WHERE s.account_id = a.account_id
                             AND s.confirmation_status = 'CONFIRMED'
                             AND (
                                 NOT EXISTS (
                                     SELECT 1 FROM account_snapshots fact
                                     WHERE fact.account_id = a.account_id
                                       AND fact.confirmation_status = 'CONFIRMED'
                                       AND fact.source_type = 'ACCOUNT_FACT'
                                 )
                                 OR (
                                     s.version_no >= COALESCE((
                                         SELECT MAX(fact.version_no)
                                         FROM account_snapshots fact
                                         WHERE fact.account_id = a.account_id
                                           AND fact.confirmation_status = 'CONFIRMED'
                                           AND fact.source_type = 'ACCOUNT_FACT'
                                     ), 0)
                                     AND s.source_type IN ('ACCOUNT_FACT', 'REALTIME', 'MANUAL')
                                 )
                             )
                           ORDER BY s.version_no DESC, s.source_priority DESC
                           LIMIT 1)
                           )
                       ) AS snapshot_id
                FROM accounts a
                WHERE a.group_id = ?
                ORDER BY a.slot_no
                """,
                (int(group_id),),
            ).fetchall()
            return [dict(row) for row in rows]

    def _load_snapshot_payload(self, connection, snapshot_id: int | None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "identity": {},
            "character": {},
            "equipment": [],
            "pets": [],
            "pet_equipment": [],
            "cultivation": {},
            "resources": {},
        }
        if snapshot_id is None:
            return payload

        identity = connection.execute(
            f"SELECT {_select_fields(IDENTITY_FIELDS)} FROM account_identity_records "
            "WHERE snapshot_id = ?",
            (snapshot_id,),
        ).fetchone()
        if identity is not None:
            payload["identity"] = dict(identity)

        character = connection.execute(
            f"SELECT {_select_fields(CHARACTER_FIELDS)} FROM character_attributes "
            "WHERE snapshot_id = ?",
            (snapshot_id,),
        ).fetchone()
        if character is not None:
            payload["character"] = dict(character)

        equipment = connection.execute(
            f"SELECT {_select_fields(EQUIPMENT_FIELDS)} FROM equipment_summaries "
            "WHERE snapshot_id = ? ORDER BY sort_order, equipment_id",
            (snapshot_id,),
        ).fetchall()
        payload["equipment"] = [dict(row) for row in equipment]

        pets = connection.execute(
            f"SELECT {_select_fields(PET_FIELDS)} FROM pet_summaries "
            "WHERE snapshot_id = ? ORDER BY sort_order, pet_id",
            (snapshot_id,),
        ).fetchall()
        payload["pets"] = [dict(row) for row in pets]

        pet_equipment = connection.execute(
            f"SELECT {_select_fields(PET_EQUIPMENT_FIELDS)} "
            "FROM pet_equipment_summaries WHERE snapshot_id = ? "
            "ORDER BY sort_order, pet_equipment_id",
            (snapshot_id,),
        ).fetchall()
        payload["pet_equipment"] = [dict(row) for row in pet_equipment]

        cultivation = connection.execute(
            f"SELECT {_select_fields(CULTIVATION_FIELDS)} FROM cultivation_records "
            "WHERE snapshot_id = ?",
            (snapshot_id,),
        ).fetchone()
        if cultivation is not None:
            payload["cultivation"] = dict(cultivation)

        resources = connection.execute(
            f"SELECT {_select_fields(RESOURCE_FIELDS)} FROM resource_records "
            "WHERE snapshot_id = ?",
            (snapshot_id,),
        ).fetchone()
        if resources is not None:
            payload["resources"] = dict(resources)
        return payload

    def _validate_sections(self, sections: Mapping[str, Any]) -> dict[str, Any]:
        if not sections:
            raise ValidationError("没有需要保存的账号数据")
        unknown = set(sections) - set(SECTION_FIELDS)
        if unknown:
            raise ValidationError(f"未知的账号数据栏目：{', '.join(sorted(unknown))}")

        cleaned: dict[str, Any] = {}
        for section, value in sections.items():
            if section in {"identity", "character", "cultivation", "resources"}:
                if not isinstance(value, Mapping):
                    raise ValidationError(f"{section}数据格式不正确")
                cleaned[section] = _clean_mapping(value, SECTION_FIELDS[section])
            else:
                if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
                    raise ValidationError(f"{section}数据格式不正确")
                items = [_clean_mapping(item, SECTION_FIELDS[section]) for item in value]
                cleaned[section] = items

        identity = cleaned.get("identity")
        if identity is not None and identity.get("slot_no") is not None:
            if int(identity["slot_no"]) < 1:
                raise ValidationError("导入身份中的账号号位必须大于0")
        if identity is not None:
            account_type = str(identity.get("account_type") or "参战账号").strip()
            if account_type not in ACCOUNT_TYPES:
                raise ValidationError("导入身份中的账号类型不合法")
            identity["account_type"] = account_type

        equipment = cleaned.get("equipment")
        if equipment is not None:
            if len(equipment) > 20:
                raise ValidationError("单个账号最多保存20条装备摘要")
            slots: list[str] = []
            for index, item in enumerate(equipment):
                item["slot"] = _required_text(item.get("slot"), "装备部位")
                item["sort_order"] = index
                slots.append(item["slot"])
            if len(slots) != len(set(slots)):
                raise ValidationError("同一个装备部位不能重复")

        pets = cleaned.get("pets")
        if pets is not None:
            if len(pets) > 50:
                raise ValidationError("单个账号最多保存50条宝宝摘要")
            for index, item in enumerate(pets):
                item["pet_name"] = _required_text(item.get("pet_name"), "宝宝名称")
                item["sort_order"] = index

        pet_equipment = cleaned.get("pet_equipment")
        if pet_equipment is not None:
            if len(pet_equipment) > 100:
                raise ValidationError("单个账号最多保存100条宝宝装备摘要")
            for index, item in enumerate(pet_equipment):
                item["equipment_type"] = _required_text(
                    item.get("equipment_type"), "宝宝装备类型"
                )
                item["sort_order"] = index
        return cleaned

    def save_sections_snapshot(
        self,
        account_id: int,
        sections: Mapping[str, Any],
        *,
        snapshot_note: str = "",
        source_links: Sequence[Mapping[str, Any]] | None = None,
        source_type: str = "MANUAL",
        source_priority: int | None = None,
        confirmation_status: str = "CONFIRMED",
        fact_version_no: int | None = None,
        fact_version_label: str = "",
        import_batch_key: str = "",
        asset_patch_origin_keys: Sequence[str] = (),
        asset_event_type: str = "STATE_CONFIRMED",
        preserve_asset_lifecycle: bool = False,
    ) -> dict[str, Any]:
        cleaned_sections = self._validate_sections(sections)
        normalized_source_type = str(source_type or "MANUAL").strip().upper()
        if normalized_source_type not in SNAPSHOT_SOURCE_PRIORITIES:
            raise ValidationError("账号快照来源类型不合法")
        normalized_confirmation = str(confirmation_status or "CONFIRMED").strip().upper()
        if normalized_confirmation not in SNAPSHOT_CONFIRMATION_STATUSES:
            raise ValidationError("账号快照确认状态不合法")
        normalized_priority = (
            SNAPSHOT_SOURCE_PRIORITIES[normalized_source_type]
            if source_priority is None else int(source_priority)
        )
        if not 0 <= normalized_priority <= 100:
            raise ValidationError("账号快照来源优先级必须在0到100之间")
        if fact_version_no is not None and int(fact_version_no) < 1:
            raise ValidationError("账号属性版本号必须大于0")
        connection = connect_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            account = connection.execute(
                "SELECT account_id FROM accounts WHERE account_id = ?", (account_id,)
            ).fetchone()
            if account is None:
                raise ValidationError("请先选择一个账号档案")

            latest = connection.execute(
                """
                SELECT snapshot_id, version_no
                FROM account_snapshots
                WHERE account_id = ?
                ORDER BY version_no DESC
                LIMIT 1
                """,
                (account_id,),
            ).fetchone()
            latest_snapshot_id = int(latest["snapshot_id"]) if latest is not None else None
            new_version = int(latest["version_no"]) + 1 if latest is not None else 1
            complete_payload = self._load_snapshot_payload(connection, latest_snapshot_id)
            complete_payload.update(cleaned_sections)

            cursor = connection.execute(
                """
                INSERT INTO account_snapshots(
                    account_id, version_no, changed_sections, snapshot_note,
                    source_type, source_priority, confirmation_status,
                    fact_version_no, fact_version_label, import_batch_key, confirmed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    CASE WHEN ? = 'CONFIRMED'
                         THEN strftime('%Y-%m-%dT%H:%M:%fZ', 'now') END)
                """,
                (
                    account_id,
                    new_version,
                    ",".join(sorted(cleaned_sections)),
                    _optional_text(snapshot_note),
                    normalized_source_type,
                    normalized_priority,
                    normalized_confirmation,
                    int(fact_version_no) if fact_version_no is not None else None,
                    _optional_text(fact_version_label),
                    _optional_text(import_batch_key),
                    normalized_confirmation,
                ),
            )
            snapshot_id = int(cursor.lastrowid)

            identity = complete_payload["identity"]
            if identity:
                fields = _select_fields(IDENTITY_FIELDS)
                placeholders = ", ".join("?" for _ in IDENTITY_FIELDS)
                connection.execute(
                    f"INSERT INTO account_identity_records(snapshot_id, {fields}) "
                    f"VALUES (?, {placeholders})",
                    (
                        snapshot_id,
                        *(
                            (
                                "参战账号" if field == "account_type" else ""
                            ) if field != "slot_no" and identity.get(field) is None
                            else identity.get(field)
                            for field in IDENTITY_FIELDS
                        ),
                    ),
                )

            character = complete_payload["character"]
            if character:
                fields = _select_fields(CHARACTER_FIELDS)
                placeholders = ", ".join("?" for _ in CHARACTER_FIELDS)
                connection.execute(
                    f"INSERT INTO character_attributes(snapshot_id, {fields}) "
                    f"VALUES (?, {placeholders})",
                    (snapshot_id, *(character.get(field) for field in CHARACTER_FIELDS)),
                )

            for item in complete_payload["equipment"]:
                fields = _select_fields(EQUIPMENT_FIELDS)
                placeholders = ", ".join("?" for _ in EQUIPMENT_FIELDS)
                connection.execute(
                    f"INSERT INTO equipment_summaries(snapshot_id, {fields}) "
                    f"VALUES (?, {placeholders})",
                    (snapshot_id, *(item.get(field) for field in EQUIPMENT_FIELDS)),
                )

            for item in complete_payload["pets"]:
                fields = _select_fields(PET_FIELDS)
                placeholders = ", ".join("?" for _ in PET_FIELDS)
                connection.execute(
                    f"INSERT INTO pet_summaries(snapshot_id, {fields}) "
                    f"VALUES (?, {placeholders})",
                    (snapshot_id, *(item.get(field) for field in PET_FIELDS)),
                )

            for item in complete_payload["pet_equipment"]:
                fields = _select_fields(PET_EQUIPMENT_FIELDS)
                placeholders = ", ".join("?" for _ in PET_EQUIPMENT_FIELDS)
                connection.execute(
                    f"INSERT INTO pet_equipment_summaries(snapshot_id, {fields}) "
                    f"VALUES (?, {placeholders})",
                    (
                        snapshot_id,
                        *(item.get(field) for field in PET_EQUIPMENT_FIELDS),
                    ),
                )

            cultivation = complete_payload["cultivation"]
            if cultivation:
                fields = _select_fields(CULTIVATION_FIELDS)
                placeholders = ", ".join("?" for _ in CULTIVATION_FIELDS)
                connection.execute(
                    f"INSERT INTO cultivation_records(snapshot_id, {fields}) "
                    f"VALUES (?, {placeholders})",
                    (snapshot_id, *(cultivation.get(field) for field in CULTIVATION_FIELDS)),
                )

            resources = complete_payload["resources"]
            if resources:
                fields = _select_fields(RESOURCE_FIELDS)
                placeholders = ", ".join("?" for _ in RESOURCE_FIELDS)
                connection.execute(
                    f"INSERT INTO resource_records(snapshot_id, {fields}) "
                    f"VALUES (?, {placeholders})",
                    (snapshot_id, *(resources.get(field) for field in RESOURCE_FIELDS)),
                )

            for source in source_links or ():
                connection.execute(
                    """
                    INSERT INTO snapshot_source_links(
                        snapshot_id, import_batch_id, import_segment_id,
                        source_file_name, source_file_path, source_file_type,
                        source_file_hash, parsed_content_types
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        snapshot_id,
                        source.get("import_batch_id"),
                        source.get("import_segment_id"),
                        _required_text(source.get("source_file_name"), "来源文件名"),
                        _required_text(source.get("source_file_path"), "来源文件路径"),
                        _optional_text(source.get("source_file_type")),
                        _optional_text(source.get("source_file_hash")),
                        _optional_text(source.get("parsed_content_types")),
                    ),
                )

            connection.execute(
                """
                UPDATE accounts
                SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE account_id = ?
                """,
                (account_id,),
            )
            # V1.0 keeps the immutable snapshot payload, but exposes an
            # explicit current-state pointer and stable asset identities.  The
            # synchronization runs in the same transaction, so a partial
            # current/history update can never be committed.
            from .architecture_v1 import synchronize_snapshot_architecture

            v1_result = synchronize_snapshot_architecture(
                connection,
                account_id=int(account_id),
                snapshot_id=snapshot_id,
                source_type=normalized_source_type,
                source_priority=normalized_priority,
                confirmation_status=normalized_confirmation,
                changed_sections=sorted(cleaned_sections),
                import_batch_key=_optional_text(import_batch_key),
                source_links=list(source_links or ()),
                asset_patch_origin_keys=tuple(str(value) for value in asset_patch_origin_keys),
                asset_event_type=str(asset_event_type or "STATE_CONFIRMED"),
                preserve_asset_lifecycle=bool(preserve_asset_lifecycle),
            )
            connection.commit()
            return {
                "snapshot_id": snapshot_id,
                "account_id": account_id,
                "version_no": new_version,
                "changed_sections": sorted(cleaned_sections),
                "source_type": normalized_source_type,
                "source_priority": normalized_priority,
                "confirmation_status": normalized_confirmation,
                "fact_version_no": fact_version_no,
                "fact_version_label": _optional_text(fact_version_label),
                "v1_architecture": v1_result,
            }
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_latest_snapshot(self, account_id: int) -> dict[str, Any] | None:
        with connect_database(self.database_path) as connection:
            current_pointer = connection.execute(
                """
                SELECT s.snapshot_id, s.account_id, s.version_no, s.changed_sections,
                       s.snapshot_note, s.source_type, s.source_priority,
                       s.confirmation_status, s.fact_version_no, s.fact_version_label,
                       s.import_batch_key, s.confirmed_at, s.created_at
                FROM account_current_states c
                JOIN account_snapshots s ON s.snapshot_id=c.snapshot_id
                WHERE c.account_id=? AND c.confirmation_status='CONFIRMED'
                  AND s.confirmation_status='CONFIRMED'
                """,
                (int(account_id),),
            ).fetchone()
            latest = connection.execute(
                """
                WITH latest_fact AS (
                    SELECT MAX(version_no) AS base_version
                    FROM account_snapshots
                    WHERE account_id=? AND confirmation_status='CONFIRMED'
                      AND source_type='ACCOUNT_FACT'
                )
                SELECT snapshot_id, account_id, version_no, changed_sections,
                       snapshot_note, source_type, source_priority,
                       confirmation_status, fact_version_no, fact_version_label,
                       import_batch_key, confirmed_at, created_at
                FROM account_snapshots, latest_fact
                WHERE account_id=? AND confirmation_status='CONFIRMED'
                  AND (
                    latest_fact.base_version IS NULL
                    OR (
                        version_no >= latest_fact.base_version
                        AND source_type IN ('ACCOUNT_FACT', 'REALTIME', 'MANUAL')
                    )
                  )
                ORDER BY version_no DESC, source_priority DESC
                LIMIT 1
                """,
                (account_id, account_id),
            ).fetchone()
            if current_pointer is not None:
                latest = current_pointer
            if latest is None:
                return None
            result = dict(latest)
            result.update(self._load_snapshot_payload(connection, int(latest["snapshot_id"])))
            source_rows = connection.execute(
                """
                SELECT * FROM snapshot_source_links
                WHERE snapshot_id = ? ORDER BY source_link_id
                """,
                (int(latest["snapshot_id"]),),
            ).fetchall()
            result["source_links"] = [dict(row) for row in source_rows]
            return result

    def rebuild_v1_current_architecture(self, group_id: int | None = None) -> dict[str, int]:
        """Backfill V1 current pointers and asset IDs without changing snapshots.

        Existing current pointers are skipped, making the migration safe to
        rerun.  Snapshot payloads and source files remain untouched.
        """
        from .architecture_v1 import synchronize_snapshot_architecture

        with connect_database(self.database_path) as connection:
            if group_id is None:
                account_rows = connection.execute(
                    "SELECT account_id FROM accounts ORDER BY account_id"
                ).fetchall()
            else:
                account_rows = connection.execute(
                    "SELECT account_id FROM accounts WHERE group_id=? ORDER BY account_id",
                    (int(group_id),),
                ).fetchall()
        counters = {"accounts": len(account_rows), "backfilled": 0, "skipped": 0, "assets": 0}
        for account_row in account_rows:
            account_id = int(account_row["account_id"])
            with connect_database(self.database_path) as connection:
                exists = connection.execute(
                    "SELECT 1 FROM account_current_states WHERE account_id=?", (account_id,)
                ).fetchone()
            if exists:
                counters["skipped"] += 1
                continue
            snapshot = self.get_latest_snapshot(account_id)
            if not snapshot:
                counters["skipped"] += 1
                continue
            connection = connect_database(self.database_path)
            try:
                connection.execute("BEGIN IMMEDIATE")
                result = synchronize_snapshot_architecture(
                    connection,
                    account_id=account_id,
                    snapshot_id=int(snapshot["snapshot_id"]),
                    source_type=str(snapshot.get("source_type") or "LEGACY"),
                    source_priority=int(snapshot.get("source_priority") or 50),
                    confirmation_status=str(snapshot.get("confirmation_status") or "CONFIRMED"),
                    changed_sections=str(snapshot.get("changed_sections") or "").split(","),
                    import_batch_key=str(snapshot.get("import_batch_key") or ""),
                    source_links=[dict(item) for item in snapshot.get("source_links") or []],
                )
                connection.commit()
                counters["backfilled"] += 1
                counters["assets"] += len(result.get("asset_ids") or [])
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()
        return counters

    def add_snapshot_source_links(
        self, snapshot_id: int, source_links: Sequence[Mapping[str, Any]]
    ) -> int:
        """Attach additional provenance to an existing snapshot without changing it."""
        inserted = 0
        with connect_database(self.database_path) as connection:
            exists = connection.execute(
                "SELECT 1 FROM account_snapshots WHERE snapshot_id = ?",
                (int(snapshot_id),),
            ).fetchone()
            if exists is None:
                raise ValidationError("需要合并来源的账号快照不存在")
            for source in source_links:
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO snapshot_source_links(
                        snapshot_id, import_batch_id, import_segment_id,
                        source_file_name, source_file_path, source_file_type,
                        source_file_hash, parsed_content_types
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(snapshot_id), source.get("import_batch_id"),
                        source.get("import_segment_id"),
                        _required_text(source.get("source_file_name"), "来源文件名"),
                        _required_text(source.get("source_file_path"), "来源文件路径"),
                        _optional_text(source.get("source_file_type")),
                        _optional_text(source.get("source_file_hash")),
                        _optional_text(source.get("parsed_content_types")),
                    ),
                )
                inserted += max(0, int(cursor.rowcount))
        return inserted

    def get_snapshot(self, account_id: int, snapshot_id: int) -> dict[str, Any] | None:
        with connect_database(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT snapshot_id, account_id, version_no, changed_sections,
                       snapshot_note, source_type, source_priority,
                       confirmation_status, fact_version_no, fact_version_label,
                       import_batch_key, confirmed_at, created_at
                FROM account_snapshots
                WHERE account_id = ? AND snapshot_id = ?
                """,
                (int(account_id), int(snapshot_id)),
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result.update(self._load_snapshot_payload(connection, int(snapshot_id)))
            source_rows = connection.execute(
                """
                SELECT * FROM snapshot_source_links
                WHERE snapshot_id = ? ORDER BY source_link_id
                """,
                (int(snapshot_id),),
            ).fetchall()
            result["source_links"] = [dict(item) for item in source_rows]
            return result

    def list_snapshots(self, account_id: int) -> list[dict[str, Any]]:
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT snapshot_id, account_id, version_no, changed_sections,
                       snapshot_note, source_type, source_priority,
                       confirmation_status, fact_version_no, fact_version_label,
                       import_batch_key, confirmed_at, created_at
                FROM account_snapshots
                WHERE account_id = ?
                ORDER BY version_no DESC
                """,
                (account_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def next_account_fact_version_no(self, group_id: int) -> int:
        """Return the next group-wide version for the high-priority fact library."""
        with connect_database(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT max(s.fact_version_no) AS latest
                FROM account_snapshots s
                JOIN accounts a ON a.account_id = s.account_id
                WHERE a.group_id = ? AND s.source_type = 'ACCOUNT_FACT'
                  AND s.confirmation_status = 'CONFIRMED'
                """,
                (int(group_id),),
            ).fetchone()
        return int(row["latest"] or 0) + 1

    def list_account_fact_versions(self, group_id: int) -> list[dict[str, Any]]:
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT s.fact_version_no, s.fact_version_label, s.import_batch_key,
                       s.confirmation_status, min(s.confirmed_at) AS confirmed_at,
                       count(*) AS account_count,
                       group_concat(s.snapshot_id) AS snapshot_ids
                FROM account_snapshots s
                JOIN accounts a ON a.account_id = s.account_id
                WHERE a.group_id = ? AND s.source_type = 'ACCOUNT_FACT'
                GROUP BY s.fact_version_no, s.fact_version_label,
                         s.import_batch_key, s.confirmation_status
                ORDER BY s.fact_version_no DESC, min(s.version_no) DESC
                """,
                (int(group_id),),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["snapshot_ids"] = [
                int(value) for value in str(item.get("snapshot_ids") or "").split(",")
                if value
            ]
            result.append(item)
        return result

    def add_investment(self, payload: Mapping[str, Any]) -> int:
        group_id = int(payload.get("group_id") or 0)
        if group_id <= 0:
            raise ValidationError("请先选择五开组合")
        account_id = payload.get("account_id")
        if account_id in ("", None):
            account_id = None
        else:
            account_id = int(account_id)
        investment_date = _required_text(payload.get("investment_date"), "投资日期")
        try:
            date.fromisoformat(investment_date)
        except ValueError as exc:
            raise ValidationError("投资日期必须是YYYY-MM-DD格式") from exc
        category = str(payload.get("category") or "").strip().upper()
        if category not in INVESTMENT_CATEGORIES:
            raise ValidationError("投资分类不合法")
        status = str(payload.get("status") or "PLANNED").strip().upper()
        if status not in INVESTMENT_STATUSES:
            raise ValidationError("投资状态不合法")
        target_name = _required_text(payload.get("target_name"), "投资目标")
        cash_cost = _ensure_nonnegative(payload.get("cash_cost_yuan") or 0, "现金成本")
        game_coin_cost = _ensure_nonnegative(
            payload.get("game_coin_cost_wan") or 0, "游戏币成本"
        )
        expected_gain = _ensure_nonnegative(
            payload.get("expected_value_gain_yuan"), "预计增值"
        )
        actual_gain = _ensure_nonnegative(payload.get("actual_value_gain_yuan"), "实际增值")

        with connect_database(self.database_path) as connection:
            group = connection.execute(
                "SELECT 1 FROM five_open_groups WHERE group_id = ?", (group_id,)
            ).fetchone()
            if group is None:
                raise ValidationError("所选五开组合不存在")
            if account_id is not None:
                account = connection.execute(
                    "SELECT group_id FROM accounts WHERE account_id = ?", (account_id,)
                ).fetchone()
                if account is None or int(account["group_id"]) != group_id:
                    raise ValidationError("投资记录中的账号不属于所选五开组合")
            cursor = connection.execute(
                """
                INSERT INTO investment_records(
                    group_id, account_id, investment_date, category, target_name,
                    description, cash_cost_yuan, game_coin_cost_wan, resource_source,
                    expected_value_gain_yuan, actual_value_gain_yuan, status,
                    before_state, after_state, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id,
                    account_id,
                    investment_date,
                    category,
                    target_name,
                    _optional_text(payload.get("description")),
                    cash_cost,
                    game_coin_cost,
                    _optional_text(payload.get("resource_source")),
                    expected_gain,
                    actual_gain,
                    status,
                    _optional_text(payload.get("before_state")),
                    _optional_text(payload.get("after_state")),
                    _optional_text(payload.get("notes")),
                ),
            )
            return int(cursor.lastrowid)

    def list_investments(self, group_id: int) -> list[dict[str, Any]]:
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT i.*, a.slot_no, a.character_name
                FROM investment_records i
                LEFT JOIN accounts a ON a.account_id = i.account_id
                WHERE i.group_id = ?
                ORDER BY i.investment_date DESC, i.investment_id DESC
                """,
                (group_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def add_account_value(self, payload: Mapping[str, Any]) -> int:
        account_id = int(payload.get("account_id") or 0)
        if account_id <= 0 or self.get_account(account_id) is None:
            raise ValidationError("请先选择账号")
        total_value = payload.get("total_value_yuan")
        if total_value is None:
            raise ValidationError("当前估值不能为空")
        total_value = _ensure_nonnegative(float(total_value), "当前估值")
        valuation_source = _required_text(payload.get("valuation_source"), "估值来源")
        valuation_time = _required_text(payload.get("valuation_time"), "估值时间")
        component_fields = (
            "equipment_value_yuan", "pet_value_yuan",
            "cultivation_value_yuan", "character_value_yuan",
        )
        components = {
            field: (
                None if payload.get(field) in (None, "")
                else _ensure_nonnegative(float(payload[field]), field)
            )
            for field in component_fields
        }
        with connect_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO account_value_records(
                    account_id, total_value_yuan, valuation_source, valuation_time,
                    equipment_value_yuan, pet_value_yuan, cultivation_value_yuan,
                    character_value_yuan, user_notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    account_id, total_value, valuation_source, valuation_time,
                    components["equipment_value_yuan"], components["pet_value_yuan"],
                    components["cultivation_value_yuan"], components["character_value_yuan"],
                    _optional_text(payload.get("user_notes")),
                ),
            )
            return int(cursor.lastrowid)

    def list_account_values(self, account_id: int) -> list[dict[str, Any]]:
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM account_value_records
                WHERE account_id = ?
                ORDER BY valuation_time DESC, value_record_id DESC
                """,
                (int(account_id),),
            ).fetchall()
            return [dict(row) for row in rows]

    def add_investment_effect(self, payload: Mapping[str, Any]) -> int:
        investment_id = int(payload.get("investment_id") or 0)
        account_id = int(payload.get("account_id") or 0)
        if investment_id <= 0 or account_id <= 0:
            raise ValidationError("请选择一条已关联当前账号的投资记录")
        numeric_fields = (
            "before_damage", "after_damage", "before_speed", "after_speed",
            "before_account_value_yuan", "after_account_value_yuan",
        )
        numbers = {
            field: (
                None if payload.get(field) in (None, "")
                else _ensure_nonnegative(float(payload[field]), field)
            )
            for field in numeric_fields
        }
        with connect_database(self.database_path) as connection:
            investment = connection.execute(
                "SELECT account_id FROM investment_records WHERE investment_id = ?",
                (investment_id,),
            ).fetchone()
            if investment is None or investment["account_id"] != account_id:
                raise ValidationError("投资记录与当前账号不匹配")
            cursor = connection.execute(
                """
                INSERT INTO investment_effect_records(
                    investment_id, account_id, before_damage, after_damage,
                    before_speed, after_speed, before_efficiency, after_efficiency,
                    attribute_change, before_account_value_yuan,
                    after_account_value_yuan, user_review
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    investment_id, account_id, numbers["before_damage"],
                    numbers["after_damage"], numbers["before_speed"],
                    numbers["after_speed"], _optional_text(payload.get("before_efficiency")),
                    _optional_text(payload.get("after_efficiency")),
                    _optional_text(payload.get("attribute_change")),
                    numbers["before_account_value_yuan"],
                    numbers["after_account_value_yuan"],
                    _optional_text(payload.get("user_review")),
                ),
            )
            return int(cursor.lastrowid)

    def list_investment_effects(self, account_id: int) -> list[dict[str, Any]]:
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT e.*, i.investment_date, i.target_name, i.cash_cost_yuan,
                       i.game_coin_cost_wan, i.status AS investment_status
                FROM investment_effect_records e
                JOIN investment_records i ON i.investment_id = e.investment_id
                WHERE e.account_id = ?
                ORDER BY e.recorded_at DESC, e.effect_record_id DESC
                """,
                (int(account_id),),
            ).fetchall()
            return [dict(row) for row in rows]

    def add_realtime_update_record(self, payload: Mapping[str, Any]) -> int:
        """Append one user-confirmed realtime update audit record.

        The referenced snapshot and investment have already been persisted.  This
        table is append-only so the exact natural-language source and the preview
        seen by the user remain available for later review.
        """
        group_id = int(payload.get("group_id") or 0)
        account_id = int(payload.get("account_id") or 0)
        before_snapshot_id = payload.get("before_snapshot_id")
        after_snapshot_id = int(payload.get("after_snapshot_id") or 0)
        operation_type = str(payload.get("operation_type") or "").strip().upper()
        allowed_operations = {
            "ADD_EQUIPMENT", "REPLACE_EQUIPMENT", "ADD_PET",
            "REPLACE_PET", "SELL_ITEM", "MODIFY_ATTRIBUTE",
        }
        if operation_type not in allowed_operations:
            raise ValidationError("实时更新操作类型不合法")
        if group_id <= 0 or account_id <= 0 or after_snapshot_id <= 0:
            raise ValidationError("实时更新缺少账号或新快照信息")
        raw_text = _required_text(payload.get("raw_text"), "原始更新文字")
        source = _required_text(payload.get("source"), "更新来源")
        preview_json = json.dumps(
            payload.get("preview") or {}, ensure_ascii=False, sort_keys=True
        )
        changes_json = json.dumps(
            payload.get("confirmed_changes") or {}, ensure_ascii=False, sort_keys=True
        )
        with connect_database(self.database_path) as connection:
            account = connection.execute(
                "SELECT group_id FROM accounts WHERE account_id = ?", (account_id,)
            ).fetchone()
            snapshot = connection.execute(
                "SELECT account_id FROM account_snapshots WHERE snapshot_id = ?",
                (after_snapshot_id,),
            ).fetchone()
            if (
                account is None
                or int(account["group_id"]) != group_id
                or snapshot is None
                or int(snapshot["account_id"]) != account_id
            ):
                raise ValidationError("实时更新账号与快照不匹配")
            cursor = connection.execute(
                """
                INSERT INTO realtime_update_records(
                    group_id, account_id, operation_type, item_kind, raw_text,
                    before_snapshot_id, after_snapshot_id, preview_json,
                    confirmed_changes_json, source, user_confirmed,
                    investment_id, market_observation_id, price_record_id,
                    source_type, conversation_id, session_id, field_changes_json,
                    related_asset_ids_json, event_type, result_summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id,
                    account_id,
                    operation_type,
                    _optional_text(payload.get("item_kind")),
                    raw_text,
                    int(before_snapshot_id) if before_snapshot_id not in (None, "") else None,
                    after_snapshot_id,
                    preview_json,
                    changes_json,
                    source,
                    payload.get("investment_id"),
                    payload.get("market_observation_id"),
                    payload.get("price_record_id"),
                    _optional_text(payload.get("source_type") or "REALTIME"),
                    _optional_text(payload.get("conversation_id")),
                    _optional_text(payload.get("session_id")),
                    json.dumps(payload.get("field_changes") or [], ensure_ascii=False, sort_keys=True),
                    json.dumps(payload.get("related_asset_ids") or [], ensure_ascii=False, sort_keys=True),
                    _optional_text(payload.get("event_type") or "UPDATED"),
                    _optional_text(payload.get("result_summary")),
                ),
            )
            return int(cursor.lastrowid)

    def create_chat_fact_outbox(self, payload: Mapping[str, Any]) -> str:
        outbox_id = str(payload.get("outbox_id") or "").strip()
        if not outbox_id:
            raise ValidationError("事实更新outbox缺少ID")
        with connect_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO chat_fact_update_outbox(
                    outbox_id, group_id, account_id, conversation_id, session_id,
                    raw_text, preview_json, backup_manifest_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING')
                """,
                (
                    outbox_id,
                    int(payload["group_id"]),
                    int(payload["account_id"]),
                    _optional_text(payload.get("conversation_id")),
                    _optional_text(payload.get("session_id")),
                    _required_text(payload.get("raw_text"), "原始更新文字"),
                    json.dumps(payload.get("preview") or {}, ensure_ascii=False, sort_keys=True, default=str),
                    json.dumps(payload.get("backup_manifest") or {}, ensure_ascii=False, sort_keys=True),
                ),
            )
        return outbox_id

    def update_chat_fact_outbox(
        self, outbox_id: str, *, status: str | None = None,
        backup_manifest: Mapping[str, Any] | None = None,
        result: Mapping[str, Any] | None = None, error_text: str = "",
    ) -> None:
        allowed = {"PENDING", "COMMITTED", "ROLLED_BACK", "RECOVERY_REQUIRED"}
        if status is not None and status not in allowed:
            raise ValidationError("事实更新outbox状态不合法")
        assignments = ["updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"]
        values: list[Any] = []
        if status is not None:
            assignments.append("status = ?")
            values.append(status)
        if backup_manifest is not None:
            assignments.append("backup_manifest_json = ?")
            values.append(json.dumps(backup_manifest, ensure_ascii=False, sort_keys=True))
        if result is not None:
            assignments.append("result_json = ?")
            values.append(json.dumps(result, ensure_ascii=False, sort_keys=True, default=str))
        if error_text:
            assignments.append("error_text = ?")
            values.append(str(error_text))
        values.append(str(outbox_id))
        with connect_database(self.database_path) as connection:
            cursor = connection.execute(
                f"UPDATE chat_fact_update_outbox SET {', '.join(assignments)} WHERE outbox_id = ?",
                values,
            )
            if cursor.rowcount != 1:
                raise ValidationError("事实更新outbox不存在")

    def list_pending_chat_fact_outbox(self) -> list[dict[str, Any]]:
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM chat_fact_update_outbox WHERE status IN ('PENDING', 'RECOVERY_REQUIRED') ORDER BY created_at"
            ).fetchall()
        return [dict(row) for row in rows]

    def create_live_sync_outbox(self, payload: Mapping[str, Any]) -> str:
        outbox_id = str(payload.get("outbox_id") or "").strip()
        if not outbox_id:
            raise ValidationError("全量同步outbox缺少ID")
        with connect_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO live_sync_outbox(
                    outbox_id, group_id, trigger_type, root_path,
                    backup_manifest_json, status
                ) VALUES (?, ?, ?, ?, ?, 'PENDING')
                """,
                (
                    outbox_id,
                    int(payload["group_id"]),
                    _required_text(payload.get("trigger_type"), "同步触发类型"),
                    _required_text(payload.get("root_path"), "同步资料路径"),
                    json.dumps(
                        payload.get("backup_manifest") or {},
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                ),
            )
        return outbox_id

    def update_live_sync_outbox(
        self,
        outbox_id: str,
        *,
        status: str | None = None,
        backup_manifest: Mapping[str, Any] | None = None,
        result: Mapping[str, Any] | None = None,
        error_text: str = "",
    ) -> None:
        allowed = {"PENDING", "COMMITTED", "ROLLED_BACK", "RECOVERY_REQUIRED"}
        if status is not None and status not in allowed:
            raise ValidationError("全量同步outbox状态不合法")
        assignments = ["updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"]
        values: list[Any] = []
        if status is not None:
            assignments.append("status = ?")
            values.append(status)
        if backup_manifest is not None:
            assignments.append("backup_manifest_json = ?")
            values.append(json.dumps(backup_manifest, ensure_ascii=False, sort_keys=True))
        if result is not None:
            assignments.append("result_json = ?")
            values.append(json.dumps(result, ensure_ascii=False, sort_keys=True, default=str))
        if error_text:
            assignments.append("error_text = ?")
            values.append(str(error_text))
        values.append(str(outbox_id))
        with connect_database(self.database_path) as connection:
            cursor = connection.execute(
                f"UPDATE live_sync_outbox SET {', '.join(assignments)} WHERE outbox_id = ?",
                values,
            )
            if cursor.rowcount != 1:
                raise ValidationError("全量同步outbox不存在")

    def list_pending_live_sync_outbox(self) -> list[dict[str, Any]]:
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM live_sync_outbox "
                "WHERE status IN ('PENDING', 'RECOVERY_REQUIRED') ORDER BY created_at"
            ).fetchall()
        return [dict(row) for row in rows]

    def list_realtime_updates(
        self, *, account_id: int | None = None, group_id: int | None = None, limit: int = 500
    ) -> list[dict[str, Any]]:
        conditions = ["1 = 1"]
        parameters: list[Any] = []
        if account_id is not None:
            conditions.append("u.account_id = ?")
            parameters.append(int(account_id))
        if group_id is not None:
            conditions.append("u.group_id = ?")
            parameters.append(int(group_id))
        parameters.append(max(1, min(int(limit), 5000)))
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                f"""
                SELECT u.*, a.slot_no, a.character_name, a.sect
                FROM realtime_update_records u
                JOIN accounts a ON a.account_id = u.account_id
                WHERE {' AND '.join(conditions)}
                ORDER BY u.confirmed_at DESC, u.realtime_update_id DESC
                LIMIT ?
                """,
                parameters,
            ).fetchall()
        return [dict(row) for row in rows]

    def database_counts(self) -> dict[str, int]:
        tables = (
            "five_open_groups",
            "accounts",
            "account_snapshots",
            "account_identity_records",
            "equipment_summaries",
            "pet_summaries",
            "pet_equipment_summaries",
            "snapshot_source_links",
            "investment_records",
            "account_value_records",
            "investment_effect_records",
            "realtime_update_records",
        )
        with connect_database(self.database_path) as connection:
            return {
                table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in tables
            }
