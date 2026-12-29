from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Mapping

from .account_diagnostics import diagnose_account
from .batch_import import _parse_character, _parse_cultivation, _parse_identity


def _present(value: Any) -> bool:
    return value not in (None, "", [], {})


def _merge_missing(
    current: Mapping[str, Any],
    incoming: Mapping[str, Any],
    *,
    section: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    merged = copy.deepcopy(dict(current or {}))
    additions: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for field, value in incoming.items():
        if not _present(value):
            continue
        before = merged.get(field)
        if not _present(before):
            merged[field] = value
            additions.append(
                {"section": section, "field": field, "before": before, "after": value}
            )
        elif str(before) != str(value):
            conflicts.append(
                {
                    "section": section,
                    "field": field,
                    "current": before,
                    "incoming": value,
                    "action": "KEEP_CURRENT",
                }
            )
    return merged, additions, conflicts


class AccountFactCompletionService:
    """Fill only absent account facts and preserve every prior snapshot."""

    def __init__(self, repository) -> None:
        self.repository = repository

    def _current_asset_origin_keys(self, account_id: int) -> list[str]:
        with sqlite3.connect(self.repository.database_path) as connection:
            return [
                str(row[0])
                for row in connection.execute(
                    """
                    SELECT origin_key FROM asset_registry
                    WHERE current_account_id=? AND status='CURRENT_USE'
                    ORDER BY origin_key
                    """,
                    (int(account_id),),
                )
            ]

    @staticmethod
    def _source_payload(path: Path) -> dict[str, Any]:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        identity = _parse_identity(text)
        if not identity.get("gender"):
            gender = re.search(r"性别\s*[:：]\s*(男|女)", text)
            if gender:
                identity["gender"] = "MALE" if gender.group(1) == "男" else "FEMALE"
        character = _parse_character(text)
        base_block = text.split("## 装备", 1)[0]
        for field, label in (
            ("strength", "力量"), ("magic", "魔力"), ("constitution", "体质"),
            ("endurance", "耐力"), ("agility", "敏捷"),
        ):
            if not _present(character.get(field)):
                exact = re.search(
                    rf"{label}(?:仅|为)?\s*[:：]?\s*(-?\d+)", base_block
                )
                if exact:
                    character[field] = int(exact.group(1))
        return {
            "path": str(path),
            "file_name": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "identity": identity,
            "character": character,
            "cultivation": _parse_cultivation(text),
        }

    def preview(self, *, source_dir: Path | str, group_id: int) -> dict[str, Any]:
        source_root = Path(source_dir)
        accounts = {
            int(row["slot_no"]): dict(row)
            for row in self.repository.list_accounts(int(group_id))
        }
        rows: list[dict[str, Any]] = []
        unmatched: list[str] = []
        for path in sorted(source_root.glob("*.md")):
            incoming = self._source_payload(path)
            slot = int((incoming.get("identity") or {}).get("slot_no") or 0)
            account = accounts.get(slot)
            if account is None:
                unmatched.append(path.name)
                continue
            current = self.repository.get_latest_snapshot(int(account["account_id"])) or {}
            identity, identity_additions, identity_conflicts = _merge_missing(
                current.get("identity") or {}, incoming.get("identity") or {}, section="identity"
            )
            character, character_additions, character_conflicts = _merge_missing(
                current.get("character") or {}, incoming.get("character") or {}, section="character"
            )
            cultivation, cultivation_additions, cultivation_conflicts = _merge_missing(
                current.get("cultivation") or {}, incoming.get("cultivation") or {}, section="cultivation"
            )
            additions = identity_additions + character_additions + cultivation_additions
            conflicts = identity_conflicts + character_conflicts + cultivation_conflicts
            sections: dict[str, Any] = {"identity": identity}
            if character_additions:
                sections["character"] = character
            if cultivation_additions:
                sections["cultivation"] = cultivation
            rows.append(
                {
                    "slot_no": slot,
                    "account_id": int(account["account_id"]),
                    "character_name": account.get("character_name"),
                    "before_snapshot_id": current.get("snapshot_id"),
                    "source": incoming,
                    "sections": sections,
                    "additions": additions,
                    "conflicts": conflicts,
                    "existing_equipment_count": len(current.get("equipment") or []),
                    "existing_pet_count": len(current.get("pets") or []),
                    "existing_pet_equipment_count": len(current.get("pet_equipment") or []),
                }
            )
        return {
            "group_id": int(group_id),
            "source_dir": str(source_root),
            "source_file_count": len(rows) + len(unmatched),
            "matched_account_count": len(rows),
            "unmatched_files": unmatched,
            "new_field_count": sum(len(row["additions"]) for row in rows),
            "conflict_count": sum(len(row["conflicts"]) for row in rows),
            "accounts": rows,
            "policy": "只填充当前为空的确认字段；冲突保留当前值；旧快照、资产和投资不覆盖",
        }

    def apply(self, preview: Mapping[str, Any]) -> dict[str, Any]:
        batch_key = "ACCOUNT_FULL_FACTS_V1-" + hashlib.sha256(
            json.dumps(
                [
                    (row.get("account_id"), (row.get("source") or {}).get("sha256"))
                    for row in preview.get("accounts") or []
                ],
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()[:16]
        fact_version = self.repository.next_account_fact_version_no(int(preview["group_id"]))
        imported: list[dict[str, Any]] = []
        for row in preview.get("accounts") or []:
            source = dict(row.get("source") or {})
            result = self.repository.save_sections_snapshot(
                int(row["account_id"]),
                dict(row.get("sections") or {}),
                snapshot_note=(
                    "账号完整属性事实库V1："
                    + (
                        f"新增{len(row.get('additions') or [])}个确认字段"
                        if row.get("additions")
                        else "来源复核，无新增字段，保留当前事实"
                    )
                ),
                source_links=[
                    {
                        "source_file_name": source.get("file_name"),
                        "source_file_path": source.get("path"),
                        "source_file_type": "MD",
                        "source_file_hash": source.get("sha256"),
                        "parsed_content_types": "identity,character,cultivation",
                    }
                ],
                source_type="ACCOUNT_FACT",
                source_priority=100,
                confirmation_status="CONFIRMED",
                fact_version_no=fact_version,
                fact_version_label="账号完整属性事实库V1",
                import_batch_key=batch_key,
                asset_patch_origin_keys=self._current_asset_origin_keys(
                    int(row["account_id"])
                ),
                asset_event_type="STATE_CONFIRMED",
            )
            latest = self.repository.get_latest_snapshot(int(row["account_id"])) or {}
            account = self.repository.get_account(int(row["account_id"])) or {}
            imported.append(
                {
                    "slot_no": row.get("slot_no"),
                    "account_id": row.get("account_id"),
                    "character_name": row.get("character_name"),
                    "before_snapshot_id": row.get("before_snapshot_id"),
                    "after_snapshot_id": result.get("snapshot_id"),
                    "additions": list(row.get("additions") or []),
                    "conflicts_kept": list(row.get("conflicts") or []),
                    "source_file": source.get("file_name"),
                    "source_hash": source.get("sha256"),
                    "diagnostic": diagnose_account(account, latest),
                }
            )
        return {
            "group_id": int(preview["group_id"]),
            "batch_key": batch_key,
            "fact_version_no": fact_version,
            "fact_version_label": "账号完整属性事实库V1",
            "account_count": len(imported),
            "new_field_count": sum(len(row["additions"]) for row in imported),
            "accounts": imported,
        }
