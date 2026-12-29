from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.batch_import import (  # noqa: E402
    BatchImportService,
    _merge_identity,
    _merge_items,
    _merge_mapping,
)
from mh_growth_assistant.knowledge_repository import KnowledgeRepository  # noqa: E402
from mh_growth_assistant.panorama import (  # noqa: E402
    format_equipment_numeric,
    format_pet_equipment_numeric,
    format_pet_numeric,
)
from mh_growth_assistant.repository import GrowthRepository  # noqa: E402


NUMERIC_FIELDS = {
    "character": (
        "level", "hp", "mp", "damage", "spell_damage", "defense", "spell_defense",
        "speed", "strength", "magic", "constitution", "endurance", "agility",
    ),
    "equipment": (
        "item_level", "hit", "damage_stat", "defense_stat", "hp_stat", "mp_stat",
        "spirit_stat", "speed_stat", "spell_damage_stat", "strength_stat", "magic_stat",
        "constitution_stat", "endurance_stat", "agility_stat", "gem_level",
        "rune_socket_count", "rune_level",
    ),
    "pets": (
        "pet_level", "growth", "attack_qualification", "defense_qualification",
        "health_qualification", "mana_qualification", "speed_qualification", "skill_count",
        "attack_stat", "defense_stat", "hp_stat", "mp_stat", "spell_damage_stat", "speed_stat",
    ),
    "pet_equipment": (
        "item_level", "damage_stat", "defense_stat", "hp_stat", "speed_stat",
    ),
    "cultivation": (
        "attack_cultivation", "spell_cultivation", "defense_cultivation",
        "resistance_cultivation", "pet_attack_cultivation", "pet_spell_cultivation",
        "pet_defense_cultivation", "pet_resistance_cultivation",
    ),
}


def _combine_segments(segments: list[dict[str, Any]]) -> dict[str, Any]:
    combined: dict[str, Any] = {}
    for row in segments:
        payload = row["parsed_payload"]
        for section in ("identity", "character", "cultivation", "resources"):
            incoming = payload.get(section) or {}
            if incoming:
                combined[section] = (
                    _merge_identity(combined.get(section), incoming)
                    if section == "identity"
                    else _merge_mapping(combined.get(section), incoming)
                )
        for section, keys in (
            ("equipment", ("slot",)),
            ("pets", ("pet_name",)),
            ("pet_equipment", ("equipment_type", "linked_pet_name")),
        ):
            incoming = payload.get(section) or []
            if incoming:
                combined[section] = _merge_items(combined.get(section, []), incoming, keys)
    return combined


def _numeric_count(section: str, value: Any) -> int:
    fields = NUMERIC_FIELDS[section]
    rows = value if isinstance(value, list) else [value or {}]
    return sum(row.get(field) not in (None, "") for row in rows for field in fields)


def run(sources: list[Path], output: Path) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    files = sorted({
        path.resolve()
        for source in sources
        for path in source.rglob("*")
        if path.is_file() and path.suffix.casefold() in {".txt", ".md", ".doc", ".docx", ".pdf", ".xls", ".xlsx"}
    })
    account_repository = GrowthRepository(output / "accounts_preview.sqlite3")
    knowledge_repository = KnowledgeRepository(output / "knowledge_preview.sqlite3")
    service = BatchImportService(
        output / "batch_preview.sqlite3",
        account_repository,
        knowledge_repository,
        content_analysis_database_path=output / "content_analysis_preview.sqlite3",
    )
    result = service.create_preview(files, import_mode="FIRST_IMPORT")
    preview = service.get_preview(result.batch_id)
    account_preview = service.get_account_preview(result.batch_id)
    price_preview = service.get_price_preview(result.batch_id)
    ai_history_preview = service.get_ai_history_preview(result.batch_id)

    segment_by_id = {
        int(row["import_segment_id"]): row for row in preview["segments"]
    }
    accounts: list[dict[str, Any]] = []
    for row in account_preview["accounts"]:
        if row.get("slot_no") not in {1, 2, 3, 4, 5, 6}:
            continue
        combined = _combine_segments(
            [segment_by_id[int(segment_id)] for segment_id in row["segment_ids"]]
        )
        equipment = combined.get("equipment") or []
        pets = combined.get("pets") or []
        pet_equipment = combined.get("pet_equipment") or []
        accounts.append(
            {
                "slot_no": row["slot_no"],
                "character_name": row["character_name"],
                "sect": row["sect"],
                "account_type": row["account_type"],
                "confidence": row["confidence_label"],
                "sources": row["source_positions"],
                "character": combined.get("character") or {},
                "cultivation": combined.get("cultivation") or {},
                "resources": combined.get("resources") or {},
                "equipment": [
                    {**item, "numeric_display": format_equipment_numeric(item)}
                    for item in equipment
                ],
                "pets": [
                    {**item, "numeric_display": format_pet_numeric(item)} for item in pets
                ],
                "pet_equipment": [
                    {**item, "numeric_display": format_pet_equipment_numeric(item)}
                    for item in pet_equipment
                ],
                "numeric_counts": {
                    "character": _numeric_count("character", combined.get("character") or {}),
                    "equipment": _numeric_count("equipment", equipment),
                    "pets": _numeric_count("pets", pets),
                    "pet_equipment": _numeric_count("pet_equipment", pet_equipment),
                    "cultivation": _numeric_count("cultivation", combined.get("cultivation") or {}),
                },
            }
        )
    accounts.sort(key=lambda item: item["slot_no"])

    price_rows = price_preview.get("records") or []
    report = {
        "mode": "READ_ONLY_PREVIEW",
        "formal_database_write": False,
        "source_roots": [str(source.resolve()) for source in sources],
        "source_files": [str(path.resolve()) for path in files],
        "batch_id": result.batch_id,
        "group_label": account_preview["batch"]["group_label"],
        "detected_account_count": len(accounts),
        "accounts": accounts,
        "price_preview": {
            "raw_count": price_preview.get("raw_count", 0),
            "unique_count": price_preview.get("unique_count", 0),
            "formal_write": price_preview.get("formal_write", False),
            "with_item_level": sum(row.get("item_level") is not None for row in price_rows),
            "with_cny_equivalent": sum(row.get("cny_equivalent") is not None for row in price_rows),
            "price_range_count": sum(
                row.get("game_coin_min_wan") != row.get("game_coin_max_wan")
                for row in price_rows
            ),
            "sample": price_rows[:20],
        },
        "historical_ai_plan_count": ai_history_preview.get("plan_count", 0),
        "conflicts": {
            "total": account_preview["unresolved_conflicts"],
            "blocking": account_preview["blocking_conflicts"],
            "categories": account_preview["conflict_category_counts"],
        },
        "numeric_totals": {
            section: sum(account["numeric_counts"][section] for account in accounts)
            for section in NUMERIC_FIELDS
        },
        "notes": [
            "本次仅创建独立预览数据库，未调用确认导入。",
            "未记录字段保持为空，界面显示为“未记录”。",
            "摘要文字继续保留；数字字段只来自原文显式数字。",
        ],
    }
    (output / "numeric_extraction_preview.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="账号原始资料数字化只读预览")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--extra-source", action="append", type=Path, default=[])
    args = parser.parse_args()
    report = run([args.source, *args.extra_source], args.output)
    print(json.dumps({
        "mode": report["mode"],
        "accounts": report["detected_account_count"],
        "numeric_totals": report["numeric_totals"],
        "price_unique": report["price_preview"]["unique_count"],
        "formal_database_write": report["formal_database_write"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
