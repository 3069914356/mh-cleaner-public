from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, Mapping, Sequence

from .database import connect_database, initialize_database


BASE_EQUIPMENT_SLOTS = ("武器", "头盔/发钗", "项链", "衣服", "腰带", "鞋子")
ACCESSORY_SLOTS = ("戒指", "耳饰", "佩饰", "手镯")
ALL_CHARACTER_SLOTS = BASE_EQUIPMENT_SLOTS + ACCESSORY_SLOTS
LOADOUT_CODES = ("DAILY", "HARD", "INVEST")
COMBAT_STATUSES = ("CURRENT", "BACKUP", "STORAGE", "PLAN", "SELL")
COMBAT_CATEGORIES = (
    "CHARACTER_EQUIPMENT", "ACCESSORY", "PET", "PET_EQUIPMENT", "ITEM", "OTHER",
)

_SLOT_ALIASES = {
    "头盔": "头盔/发钗", "发钗": "头盔/发钗", "头盔/发钗": "头盔/发钗",
    "女衣": "衣服", "男衣": "衣服", "铠甲": "衣服", "衣服": "衣服",
    "配饰": "佩饰", "佩饰": "佩饰",
}

_NUMERIC_FIELDS = (
    "hit", "damage_stat", "defense_stat", "hp_stat", "mp_stat", "spirit_stat",
    "speed_stat", "spell_damage_stat", "spell_defense_stat", "healing_stat",
    "fixed_damage_stat", "bonus_damage_stat", "bonus_spell_damage_stat",
    "bonus_fixed_damage_stat", "dual_defense_stat",
)


def canonical_slot(value: Any) -> str:
    text = str(value or "").strip()
    return _SLOT_ALIASES.get(text, text)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _loads(value: Any, default: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value or ""))
    except (TypeError, ValueError):
        return default


def _fingerprint(value: Any) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _category(asset_type: str, state: Mapping[str, Any]) -> str:
    if asset_type == "PET_EQUIPMENT":
        return "PET_EQUIPMENT"
    if asset_type == "PET":
        return "PET"
    if asset_type == "EQUIPMENT":
        return "ACCESSORY" if canonical_slot(state.get("slot")) in ACCESSORY_SLOTS else "CHARACTER_EQUIPMENT"
    if asset_type == "ITEM":
        return "ITEM"
    return "OTHER"


def _registry_status(status: str) -> str:
    return {
        "CURRENT": "CURRENT_USE",
        "BACKUP": "IDLE",
        "STORAGE": "IDLE",
        "PLAN": "IDLE",
        "SELL": "FOR_SALE",
    }[status]


class CombatAssetRepository:
    """Incremental combat-asset extension over the existing asset lifecycle.

    The source of truth remains ``asset_registry``/``asset_current_states``.
    This repository adds indexed combat semantics and loadout plans without
    changing an existing asset id or turning backup inventory into account facts.
    """

    def __init__(self, database_path) -> None:
        self.database_path = initialize_database(database_path)

    def bootstrap_profiles(self, group_id: int | None = None) -> int:
        where = ""
        params: list[Any] = []
        if group_id is not None:
            where = " WHERE r.group_id=?"
            params.append(int(group_id))
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT r.*, s.slot_or_usage, s.state_json
                FROM asset_registry r
                LEFT JOIN asset_current_states s ON s.asset_id=r.asset_id
                """ + where,
                params,
            ).fetchall()
            created = 0
            for row in rows:
                state = _loads(row["state_json"], {})
                status = {
                    "CURRENT_USE": "CURRENT", "FOR_SALE": "SELL",
                    "IDLE": "STORAGE", "REPLACED": "STORAGE",
                    "SOLD": "SELL", "ARCHIVED": "STORAGE",
                }.get(str(row["status"]), "STORAGE")
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO combat_asset_profiles(
                        asset_id, group_id, account_id, asset_category, slot_code,
                        linked_pet_name, combat_status, source, indexed_attributes_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'V1资产生命周期兼容接入', ?)
                    """,
                    (
                        str(row["asset_id"]), int(row["group_id"]), row["current_account_id"],
                        _category(str(row["asset_type"]), state),
                        canonical_slot(state.get("slot") or row["slot_or_usage"]),
                        str(state.get("linked_pet_name") or ""), status, _json(state),
                    ),
                )
                created += int(cursor.rowcount or 0)
            return created

    def register_inventory_asset(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        group_id = int(payload["group_id"])
        category = str(payload.get("asset_category") or "OTHER").upper()
        if category not in COMBAT_CATEGORIES:
            raise ValueError("战斗资产分类不合法")
        status = str(payload.get("combat_status") or "STORAGE").upper()
        if status not in COMBAT_STATUSES:
            raise ValueError("战斗资产状态不合法")
        state = dict(payload.get("attributes") or {})
        slot = canonical_slot(payload.get("slot_code") or state.get("slot"))
        if slot:
            state["slot"] = slot
        linked_pet = str(payload.get("linked_pet_name") or state.get("linked_pet_name") or "").strip()
        if linked_pet:
            state["linked_pet_name"] = linked_pet
        state.setdefault("item_name", str(payload.get("item_name") or "").strip())
        asset_type = {
            "CHARACTER_EQUIPMENT": "EQUIPMENT", "ACCESSORY": "EQUIPMENT",
            "PET": "PET", "PET_EQUIPMENT": "PET_EQUIPMENT", "ITEM": "ITEM",
            "OTHER": "OTHER",
        }[category]
        state_hash = _fingerprint(state)
        origin_key = str(payload.get("origin_key") or "").strip()
        if not origin_key:
            source_key = str(payload.get("source") or "用户库存").strip()
            origin_key = f"inventory:{group_id}:{category}:{slot}:{source_key}:{state_hash[:16]}"
        account_id = payload.get("account_id") if status == "CURRENT" else None
        with connect_database(self.database_path) as connection:
            existing = connection.execute(
                """SELECT asset_id FROM asset_registry
                   WHERE group_id=? AND asset_type=? AND origin_key=? AND state_fingerprint=?""",
                (group_id, asset_type, origin_key, state_hash),
            ).fetchone()
            created = existing is None
            asset_id = str(existing["asset_id"]) if existing else uuid.uuid4().hex
            if created:
                connection.execute(
                    """
                    INSERT INTO asset_registry(
                        asset_id, group_id, asset_type, canonical_name, origin_key,
                        state_fingerprint, first_account_id, current_account_id, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        asset_id, group_id, asset_type,
                        str(state.get("item_name") or state.get("pet_name") or "未命名资产"),
                        origin_key, state_hash, account_id, account_id, _registry_status(status),
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO asset_current_states(
                        asset_id, source_record_type, slot_or_usage, state_json,
                        state_fingerprint, confirmation_status
                    ) VALUES (?, 'COMBAT_ASSET_PROFILE', ?, ?, ?, 'CONFIRMED')
                    """,
                    (asset_id, slot, _json(state), state_hash),
                )
                connection.execute(
                    """
                    INSERT INTO asset_history_events(
                        asset_id, event_type, to_account_id, after_state_json,
                        source, user_confirmed
                    ) VALUES (?, 'CREATED', ?, ?, ?, 1)
                    """,
                    (asset_id, account_id, _json(state), str(payload.get("source") or "战斗资产2.0")),
                )
            connection.execute(
                """
                INSERT INTO combat_asset_profiles(
                    asset_id, group_id, account_id, asset_category, slot_code,
                    linked_pet_name, combat_status, source, estimated_value_wan,
                    indexed_attributes_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(asset_id) DO UPDATE SET
                    account_id=excluded.account_id, asset_category=excluded.asset_category,
                    slot_code=excluded.slot_code, linked_pet_name=excluded.linked_pet_name,
                    combat_status=excluded.combat_status, source=excluded.source,
                    estimated_value_wan=excluded.estimated_value_wan,
                    indexed_attributes_json=excluded.indexed_attributes_json,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    asset_id, group_id, account_id, category, slot, linked_pet, status,
                    str(payload.get("source") or "战斗资产2.0"), payload.get("estimated_value_wan"),
                    _json(state),
                ),
            )
        return {"asset_id": asset_id, "created": created, "combat_status": status, "state": state}

    def set_status(
        self, asset_id: str, status: str, *, account_id: int | None = None,
        reason: str = "", source: str = "用户确认",
    ) -> dict[str, Any]:
        status = str(status).upper()
        if status not in COMBAT_STATUSES:
            raise ValueError("战斗资产状态不合法")
        if status == "CURRENT" and account_id is None:
            raise ValueError("当前佩戴状态必须关联账号")
        with connect_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM combat_asset_profiles WHERE asset_id=?", (str(asset_id),)
            ).fetchone()
            if row is None:
                raise ValueError("战斗资产不存在")
            old_status = str(row["combat_status"])
            old_account = row["account_id"]
            new_account = int(account_id) if status == "CURRENT" and account_id is not None else None
            connection.execute(
                """
                UPDATE combat_asset_profiles SET combat_status=?, account_id=?,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE asset_id=?
                """,
                (status, new_account, str(asset_id)),
            )
            connection.execute(
                """UPDATE asset_registry SET status=?, current_account_id=?,
                   updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE asset_id=?""",
                (_registry_status(status), new_account, str(asset_id)),
            )
            connection.execute(
                """
                INSERT INTO combat_asset_profile_history(
                    asset_id, from_status, to_status, from_account_id, to_account_id,
                    reason, source, user_confirmed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (str(asset_id), old_status, status, old_account, new_account, reason, source),
            )
        return {"asset_id": str(asset_id), "from_status": old_status, "to_status": status}

    def save_loadout(self, payload: Mapping[str, Any]) -> int:
        account_id = int(payload["account_id"])
        group_id = int(payload["group_id"])
        code = str(payload.get("plan_code") or "").upper()
        if code not in LOADOUT_CODES:
            raise ValueError("装备方案只能是日常、高难或备用投资")
        items = [dict(item) for item in payload.get("items") or []]
        pet_items = [dict(item) for item in payload.get("pet_equipment") or []]
        if len(items) > len(ALL_CHARACTER_SLOTS):
            raise ValueError("每套方案最多包含10件人物装备")
        slots = [canonical_slot(item.get("slot_code")) for item in items]
        if any(slot not in ALL_CHARACTER_SLOTS for slot in slots):
            raise ValueError("装备方案包含未知槽位")
        if len(slots) != len(set(slots)):
            raise ValueError("同一方案不能重复使用同一人物装备槽")
        pet_slot_keys = [
            (str(item.get("linked_pet_name") or ""), int(item.get("pet_equipment_slot") or 0))
            for item in pet_items
        ]
        if any(not name or slot not in (1, 2, 3) for name, slot in pet_slot_keys):
            raise ValueError("宝宝装备必须关联宝宝并使用1到3号槽")
        if len(pet_slot_keys) != len(set(pet_slot_keys)):
            raise ValueError("同一宝宝装备槽不能重复")
        with connect_database(self.database_path) as connection:
            account = connection.execute(
                "SELECT group_id FROM accounts WHERE account_id=?", (account_id,)
            ).fetchone()
            if account is None or int(account["group_id"]) != group_id:
                raise ValueError("装备方案账号不属于当前五开")
            connection.execute(
                """
                INSERT INTO equipment_loadout_plans(
                    group_id, account_id, plan_code, plan_name, purpose,
                    linked_pet_name, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(account_id, plan_code) DO UPDATE SET
                    plan_name=excluded.plan_name, purpose=excluded.purpose,
                    linked_pet_name=excluded.linked_pet_name, status=excluded.status,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    group_id, account_id, code,
                    str(payload.get("plan_name") or {"DAILY": "日常任务套", "HARD": "高难任务套", "INVEST": "备用投资套"}[code]),
                    str(payload.get("purpose") or ""), str(payload.get("linked_pet_name") or ""),
                    str(payload.get("status") or "ACTIVE").upper(),
                ),
            )
            plan_id = int(connection.execute(
                "SELECT loadout_plan_id FROM equipment_loadout_plans WHERE account_id=? AND plan_code=?",
                (account_id, code),
            ).fetchone()[0])
            connection.execute("DELETE FROM equipment_loadout_items WHERE loadout_plan_id=?", (plan_id,))
            connection.execute("DELETE FROM loadout_pet_equipment_items WHERE loadout_plan_id=?", (plan_id,))
            for item, slot in zip(items, slots):
                self._validate_plan_asset(connection, group_id, item.get("asset_id"))
                connection.execute(
                    "INSERT INTO equipment_loadout_items(loadout_plan_id, slot_code, asset_id, notes) VALUES (?, ?, ?, ?)",
                    (plan_id, slot, item.get("asset_id"), str(item.get("notes") or "")),
                )
            for item, (pet_name, pet_slot) in zip(pet_items, pet_slot_keys):
                self._validate_plan_asset(connection, group_id, item.get("asset_id"))
                connection.execute(
                    """INSERT INTO loadout_pet_equipment_items(
                       loadout_plan_id, linked_pet_name, pet_equipment_slot, asset_id
                       ) VALUES (?, ?, ?, ?)""",
                    (plan_id, pet_name, pet_slot, item.get("asset_id")),
                )
            return plan_id

    @staticmethod
    def _validate_plan_asset(connection, group_id: int, asset_id: Any) -> None:
        if asset_id in (None, ""):
            return
        row = connection.execute(
            "SELECT group_id FROM asset_registry WHERE asset_id=?", (str(asset_id),)
        ).fetchone()
        if row is None or int(row["group_id"]) != int(group_id):
            raise ValueError("方案引用了其他五开或不存在的资产")

    def list_loadouts(self, account_id: int) -> list[dict[str, Any]]:
        with connect_database(self.database_path) as connection:
            plans = connection.execute(
                "SELECT * FROM equipment_loadout_plans WHERE account_id=? ORDER BY CASE plan_code WHEN 'DAILY' THEN 1 WHEN 'HARD' THEN 2 ELSE 3 END",
                (int(account_id),),
            ).fetchall()
            result: list[dict[str, Any]] = []
            for plan in plans:
                row = dict(plan)
                row["items"] = [dict(item) for item in connection.execute(
                    """
                    SELECT i.*, r.canonical_name, p.combat_status, s.state_json
                    FROM equipment_loadout_items i
                    LEFT JOIN asset_registry r ON r.asset_id=i.asset_id
                    LEFT JOIN combat_asset_profiles p ON p.asset_id=i.asset_id
                    LEFT JOIN asset_current_states s ON s.asset_id=i.asset_id
                    WHERE i.loadout_plan_id=? ORDER BY i.loadout_item_id
                    """,
                    (int(plan["loadout_plan_id"]),),
                ).fetchall()]
                for item in row["items"]:
                    item["state"] = _loads(item.pop("state_json", ""), {})
                row["pet_equipment"] = [dict(item) for item in connection.execute(
                    """
                    SELECT i.*, r.canonical_name, p.combat_status, s.state_json
                    FROM loadout_pet_equipment_items i
                    LEFT JOIN asset_registry r ON r.asset_id=i.asset_id
                    LEFT JOIN combat_asset_profiles p ON p.asset_id=i.asset_id
                    LEFT JOIN asset_current_states s ON s.asset_id=i.asset_id
                    WHERE i.loadout_plan_id=? ORDER BY i.linked_pet_name, i.pet_equipment_slot
                    """,
                    (int(plan["loadout_plan_id"]),),
                ).fetchall()]
                for item in row["pet_equipment"]:
                    item["state"] = _loads(item.pop("state_json", ""), {})
                row["equipment_complete"] = len({canonical_slot(item["slot_code"]) for item in row["items"] if item.get("asset_id")})
                row["equipment_expected"] = len(ALL_CHARACTER_SLOTS)
                row["completion_percent"] = round(row["equipment_complete"] / len(ALL_CHARACTER_SLOTS) * 100)
                result.append(row)
            return result

    def list_assets(
        self, *, group_id: int, account_id: int | None = None,
        categories: Sequence[str] = (), statuses: Sequence[str] = (),
        slot_code: str = "", linked_pet_name: str = "", limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses = ["p.group_id=?"]
        params: list[Any] = [int(group_id)]
        if account_id is not None:
            clauses.append("p.account_id=?")
            params.append(int(account_id))
        if categories:
            values = [str(value).upper() for value in categories]
            clauses.append("p.asset_category IN (" + ",".join("?" for _ in values) + ")")
            params.extend(values)
        if statuses:
            values = [str(value).upper() for value in statuses]
            clauses.append("p.combat_status IN (" + ",".join("?" for _ in values) + ")")
            params.extend(values)
        if slot_code:
            clauses.append("p.slot_code=?")
            params.append(canonical_slot(slot_code))
        if linked_pet_name:
            clauses.append("p.linked_pet_name=?")
            params.append(str(linked_pet_name))
        params.append(max(1, min(int(limit), 1000)))
        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT p.*, r.asset_type, r.canonical_name, r.origin_key,
                       r.status AS lifecycle_status, s.snapshot_id, s.state_json
                FROM combat_asset_profiles p
                JOIN asset_registry r ON r.asset_id=p.asset_id
                LEFT JOIN asset_current_states s ON s.asset_id=p.asset_id
                WHERE """ + " AND ".join(clauses) + " ORDER BY p.combat_status, p.asset_category, p.slot_code LIMIT ?",
                params,
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["state"] = _loads(item.pop("state_json", ""), {})
            item["indexed_attributes"] = _loads(item.pop("indexed_attributes_json", ""), {})
            result.append(item)
        return result

    def relevant_assets(
        self, *, group_id: int, question: str, account_id: int | None = None,
        limit: int = 80,
    ) -> dict[str, Any]:
        text = str(question or "")
        categories: tuple[str, ...]
        if any(token in text for token in ("宝宝装备", "宠物装备", "召唤兽装备", "宝宝", "召唤兽")):
            categories = ("PET", "PET_EQUIPMENT")
        elif any(token in text for token in ("灵饰", "戒指", "耳饰", "佩饰", "配饰", "手镯")):
            categories = ("ACCESSORY",)
        elif any(token in text for token in ("装备", "武器", "头盔", "项链", "衣服", "腰带", "鞋子")):
            categories = ("CHARACTER_EQUIPMENT", "ACCESSORY")
        else:
            categories = ("CHARACTER_EQUIPMENT", "ACCESSORY", "PET", "PET_EQUIPMENT")
        include_inventory = any(token in text for token in ("仓库", "备用", "分配", "购买", "买", "捡漏", "投资"))
        statuses = COMBAT_STATUSES if include_inventory else ("CURRENT",)
        rows = self.list_assets(
            group_id=int(group_id), account_id=account_id, categories=categories,
            statuses=statuses, limit=limit,
        )
        return {
            "categories": list(categories), "statuses": list(statuses),
            "items": rows, "count": len(rows), "selective": True, "limit": int(limit),
        }

    def diagnose_account(self, account_id: int) -> dict[str, Any]:
        with connect_database(self.database_path) as connection:
            account = connection.execute(
                "SELECT group_id, slot_no, character_name FROM accounts WHERE account_id=?",
                (int(account_id),),
            ).fetchone()
            if account is None:
                raise ValueError("账号不存在")
            current = connection.execute(
                "SELECT snapshot_id FROM account_current_states WHERE account_id=?",
                (int(account_id),),
            ).fetchone()
            snapshot_id = int(current["snapshot_id"]) if current else None
            equipment = [] if snapshot_id is None else [dict(row) for row in connection.execute(
                "SELECT slot FROM equipment_summaries WHERE snapshot_id=?", (snapshot_id,)
            ).fetchall()]
            pets = [] if snapshot_id is None else [dict(row) for row in connection.execute(
                "SELECT pet_name FROM pet_summaries WHERE snapshot_id=?", (snapshot_id,)
            ).fetchall()]
            pet_equipment = [] if snapshot_id is None else [dict(row) for row in connection.execute(
                "SELECT linked_pet_name, equipment_type FROM pet_equipment_summaries WHERE snapshot_id=?",
                (snapshot_id,),
            ).fetchall()]
        slots = {canonical_slot(item.get("slot")) for item in equipment}
        base_count = len(slots.intersection(BASE_EQUIPMENT_SLOTS))
        accessory_count = len(slots.intersection(ACCESSORY_SLOTS))
        profiles = self.list_assets(group_id=int(account["group_id"]), limit=1000)
        warehouse_count = sum(item["combat_status"] == "STORAGE" for item in profiles)
        backup_count = sum(item["combat_status"] == "BACKUP" for item in profiles)
        plans = self.list_loadouts(int(account_id))
        return {
            "account_id": int(account_id), "slot_no": int(account["slot_no"]),
            "character_name": str(account["character_name"]), "snapshot_id": snapshot_id,
            "character_equipment": {"known": base_count, "expected": len(BASE_EQUIPMENT_SLOTS)},
            "accessories": {"known": accessory_count, "expected": len(ACCESSORY_SLOTS)},
            "pets": {"count": len(pets)},
            "pet_equipment": {
                "known": len(pet_equipment), "expected": len(pets) * 3,
                "by_pet": {
                    pet["pet_name"]: sum(item.get("linked_pet_name") == pet["pet_name"] for item in pet_equipment)
                    for pet in pets
                },
            },
            "warehouse_assets": warehouse_count, "backup_assets": backup_count,
            "loadouts": {
                "known": len(plans), "expected": len(LOADOUT_CODES),
                "items": [
                    {"plan_code": item["plan_code"], "completion_percent": item["completion_percent"]}
                    for item in plans
                ],
            },
        }

    def recommend_allocation(self, asset_id: str, account_repository, game_rule_repository=None) -> dict[str, Any]:
        with connect_database(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT p.*, r.asset_type, r.canonical_name, s.state_json
                FROM combat_asset_profiles p JOIN asset_registry r ON r.asset_id=p.asset_id
                JOIN asset_current_states s ON s.asset_id=p.asset_id WHERE p.asset_id=?
                """,
                (str(asset_id),),
            ).fetchone()
        if row is None:
            raise ValueError("战斗资产不存在")
        state = _loads(row["state_json"], {})
        category = str(row["asset_category"])
        candidates: list[dict[str, Any]] = []
        for account in account_repository.list_accounts(int(row["group_id"])):
            slot_no = int(account.get("slot_no") or 0)
            if slot_no not in {1, 2, 3, 4, 6} or "参战" not in str(account.get("account_type") or "参战账号"):
                continue
            snapshot = account_repository.get_latest_snapshot(int(account["account_id"])) or {}
            if category in {"CHARACTER_EQUIPMENT", "ACCESSORY"}:
                identity = {**dict(snapshot.get("identity") or {}), **dict(snapshot.get("character") or {})}
                compatibility = (
                    game_rule_repository.check_equipment_compatibility(identity, state)
                    if game_rule_repository is not None
                    else {"status": "UNKNOWN", "missing": ["未接入角色装备规则"]}
                )
                if str(compatibility.get("status")) == "BLOCKED":
                    candidates.append({"account_id": account["account_id"], "slot_no": slot_no, "eligible": False, "reason": "角色装备规则不允许"})
                    continue
                current = next((item for item in snapshot.get("equipment") or [] if canonical_slot(item.get("slot")) == canonical_slot(state.get("slot"))), {})
                deltas = self._numeric_deltas(state, current)
                candidates.append({
                    "account_id": account["account_id"], "slot_no": slot_no,
                    "character_name": account.get("character_name"), "eligible": bool(deltas),
                    "current_asset": current, "deltas": deltas,
                    "score": sum(value > 0 for value in deltas.values()) * 10 + sum(max(value, 0) for value in deltas.values()) / 100,
                    "compatibility": compatibility,
                })
            elif category == "PET_EQUIPMENT":
                for pet in snapshot.get("pets") or []:
                    pet_name = str(pet.get("pet_name") or "")
                    current = next((item for item in snapshot.get("pet_equipment") or [] if str(item.get("linked_pet_name") or "") == pet_name and str(item.get("equipment_type") or "") == str(state.get("equipment_type") or "")), {})
                    deltas = self._numeric_deltas(state, current)
                    candidates.append({
                        "account_id": account["account_id"], "slot_no": slot_no,
                        "character_name": account.get("character_name"), "pet_name": pet_name,
                        "eligible": bool(deltas), "current_asset": current, "deltas": deltas,
                        "score": sum(value > 0 for value in deltas.values()) * 10 + sum(max(value, 0) for value in deltas.values()) / 100,
                    })
        ranked = sorted((item for item in candidates if item.get("eligible")), key=lambda item: float(item.get("score") or 0), reverse=True)
        recommended = ranked[0] if ranked else None
        return {
            "asset_id": str(asset_id), "asset_category": category,
            "recommendation": "TRANSFER" if recommended else "SELL",
            "recommended": recommended, "candidates": candidates,
            "old_asset_handling": (
                "新资产经用户确认装备后，目标账号原同槽资产进入REPLACED并继续执行既有资产流转分析"
                if recommended else "当前参战账号无可确认正向提升，建议进入出售评估"
            ),
            "automatic_action": False,
        }

    @staticmethod
    def _numeric_deltas(candidate: Mapping[str, Any], current: Mapping[str, Any]) -> dict[str, float]:
        return {
            field: float(candidate[field]) - float(current[field])
            for field in _NUMERIC_FIELDS
            if candidate.get(field) not in (None, "") and current.get(field) not in (None, "")
        }

