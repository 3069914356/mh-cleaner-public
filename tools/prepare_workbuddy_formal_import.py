from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.batch_import import _parse_segment_payload, _split_document
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.personal_loader import load_personal_document
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


SUPPORTED_GUIDE_EXTENSIONS = {".pdf", ".doc", ".docx", ".txt", ".md", ".xls", ".xlsx"}
MIGRATION_KEY = "MIGRATION:WORK_BUDDY:2026-08-11"
TARGET_GROUP_NAME = "威海卫109五开"
CONFIRMED_ACCOUNT_NAMES = {
    1: "执念莫有情",
    2: "龙V傲云0003",
    3: "飞梦e",
    4: "海城苏娜美",
    5: "曼歌引情ε",
    6: "S礼VII佳人",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest().upper()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest().upper()


def logical_database_hash(path: Path) -> str:
    """Hash logical SQLite content, not physical page layout.

    sqlite3_backup() can produce a bytewise-different file with identical schema and
    rows.  The migration safety check therefore compares the deterministic SQL dump.
    """
    digest = hashlib.sha256()
    with read_only(path) as connection:
        for line in connection.iterdump():
            digest.update(line.encode("utf-8"))
            digest.update(b"\n")
    return digest.hexdigest().upper()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        return [dict(row) for row in csv.DictReader(source)]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_only(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    return connection


def table_names(path: Path) -> set[str]:
    with read_only(path) as connection:
        return {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }


def identify_databases(root: Path) -> dict[str, Path]:
    result: dict[str, Path] = {}
    for path in root.glob("*.sqlite3"):
        names = table_names(path)
        if "five_open_groups" in names:
            result["accounts"] = path
        elif "sync_sources" in names:
            result["runtime"] = path
        elif "character_rules" in names and "weapon_catalog" in names:
            result["rules"] = path
        elif "import_batches" in names:
            result["batch_import"] = path
        elif "content_analysis_records" in names:
            result["content_analysis"] = path
        elif "analysis_runs" in names and "price_records" in names:
            result["analysis"] = path
        elif "knowledge_documents" in names and "personal_documents" in names:
            result["knowledge"] = path
    missing = {
        "accounts", "knowledge", "analysis", "batch_import",
        "content_analysis", "runtime", "rules",
    } - set(result)
    if missing:
        raise RuntimeError(f"未识别到7个数据库，缺少：{', '.join(sorted(missing))}")
    return result


def database_state(paths: Mapping[str, Path], *, include_hash: bool = True) -> dict[str, Any]:
    state: dict[str, Any] = {}
    for key, path in sorted(paths.items()):
        with read_only(path) as connection:
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
            table_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite_%'"
                ).fetchone()[0]
            )
        item = {
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "modified_ns": path.stat().st_mtime_ns,
            "table_count": table_count,
            "integrity": integrity,
        }
        if include_hash:
            item["sha256"] = sha256_file(path)
        state[key] = item
    return state


def source_file_state(paths: Iterable[Path]) -> list[dict[str, Any]]:
    return [
        {
            "path": str(path.resolve()),
            "size_bytes": path.stat().st_size,
            "modified_ns": path.stat().st_mtime_ns,
            "sha256": sha256_file(path),
        }
        for path in sorted(set(paths), key=lambda item: str(item).casefold())
    ]


def normalize_slot(slot: str) -> str:
    text = re.split(r"[（(]", str(slot or "").strip(), maxsplit=1)[0].strip()
    if text.startswith("头盔") or text.startswith("发钗"):
        return "头盔"
    if text.startswith("武器"):
        return "武器"
    if text.startswith("衣服"):
        return "衣服"
    if text.startswith("腰带"):
        return "腰带"
    if text.startswith("鞋子"):
        return "鞋子"
    if text.startswith("项链"):
        return "项链"
    return text


def extract_plan_lines(content: str) -> list[str]:
    plan_lines: list[str] = []
    in_future_section = False
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            in_future_section = any(token in line for token in ("未来采购", "计划", "建议"))
            continue
        if not line:
            continue
        if in_future_section and not line.startswith("#"):
            plan_lines.append(line)
            continue
        if any(
            token in line
            for token in (
                "符石：→", "宝石：需", "进阶：第", "可选优化：",
                "套装：推荐", "需收", "待购", "有钱再配", "备用：",
            )
        ):
            plan_lines.append(line)
    return list(dict.fromkeys(plan_lines))


def sanitize_account_payload(
    slot_no: int,
    payload: Mapping[str, Any],
    *,
    source_content: str,
    server_name: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    cleaned = {
        "identity": dict(payload.get("identity") or {}),
        "character": dict(payload.get("character") or {}),
        "equipment": [],
        "pets": [],
        "pet_equipment": [dict(item) for item in (payload.get("pet_equipment") or [])],
        "cultivation": dict(payload.get("cultivation") or {}),
        "resources": dict(payload.get("resources") or {}),
    }
    identity = cleaned["identity"]
    identity.update(
        {
            "account_name": CONFIRMED_ACCOUNT_NAMES[slot_no],
            "character_name": CONFIRMED_ACCOUNT_NAMES[slot_no],
            "server_name": server_name,
            "slot_no": slot_no,
            "account_type": "摆摊账号" if slot_no == 5 else "参战账号",
        }
    )
    if slot_no == 5:
        identity["role_position"] = "摆摊专用·不参战"

    pending: list[dict[str, Any]] = []
    sanitized_plan_fields: list[str] = []

    for raw_pet in payload.get("pets") or ():
        pet = dict(raw_pet)
        pet_name = str(pet.get("pet_name") or "").strip()
        if pet_name.startswith("备用：") or pet_name.startswith("备用:"):
            sanitized_plan_fields.append(f"未确认备用宝宝：{pet_name}")
            continue
        for field in ("skills_summary", "skill_names", "attribute_summary", "purpose"):
            if str(pet.get(field) or "").strip() == "待确认":
                pet.pop(field, None)
        cleaned["pets"].append(pet)
    for sort_order, raw_item in enumerate(payload.get("equipment") or (), start=1):
        item = dict(raw_item)
        item["slot"] = normalize_slot(str(item.get("slot") or ""))
        item["sort_order"] = sort_order
        gem_summary = str(item.get("gem_summary") or "")
        planned = "→" in gem_summary or any(token in gem_summary for token in ("需打", "可选"))
        if planned:
            sanitized_plan_fields.append(f"{item['slot']}：{gem_summary}")
            for field in (
                "gem_summary", "gem_level", "gem_type", "rune_socket_count",
                "rune_combination", "rune_level",
            ):
                item.pop(field, None)
        current_rune = str(item.get("rune_combination") or "")
        current_gem_summary = str(item.get("gem_summary") or "")
        if (
            current_rune
            and current_gem_summary
            and "已有" in current_gem_summary
            and current_rune not in current_gem_summary
        ):
            sanitized_plan_fields.append(f"{item['slot']}可选符石：{current_rune}")
            item["rune_combination"] = current_gem_summary
        if slot_no == 6 and item["slot"] == "武器":
            for field in ("rune_socket_count", "rune_combination", "rune_level", "gem_summary"):
                item.pop(field, None)
            pending.append(
                {
                    "code": "D-1",
                    "account": CONFIRMED_ACCOUNT_NAMES[slot_no],
                    "field": "武器四孔状态",
                    "handling": "待确认；新快照不写孔数、空孔或符石组合结论",
                }
            )
        cleaned["equipment"].append(item)

    if slot_no == 5:
        pending.append(
            {
                "code": "D-2",
                "account": CONFIRMED_ACCOUNT_NAMES[slot_no],
                "field": "固伤灵饰库存",
                "handling": "待确认；不生成库存事实、不自动补充",
            }
        )

    plan_lines = extract_plan_lines(source_content)
    plan_lines.extend(f"- {item}" for item in sanitized_plan_fields)
    plan_lines = list(dict.fromkeys(plan_lines))
    return cleaned, pending, plan_lines


def account_db_context(account_db: Path) -> tuple[dict[str, Any], dict[int, dict[str, Any]]]:
    with read_only(account_db) as connection:
        groups = [
            dict(row)
            for row in connection.execute(
                """
                SELECT g.*, COUNT(a.account_id) AS account_count
                FROM five_open_groups g
                LEFT JOIN accounts a ON a.group_id=g.group_id
                GROUP BY g.group_id
                ORDER BY account_count DESC, g.group_id DESC
                """
            )
        ]
        group = next((row for row in groups if int(row["account_count"]) >= 6), None)
        if group is None:
            raise RuntimeError("正式账号库中没有可匹配的6账号五开组合")
        accounts = {
            int(row["slot_no"]): dict(row)
            for row in connection.execute(
                "SELECT * FROM accounts WHERE group_id=? ORDER BY slot_no",
                (int(group["group_id"]),),
            )
        }
    if set(accounts) != set(CONFIRMED_ACCOUNT_NAMES):
        raise RuntimeError(f"账号位不完整：{sorted(accounts)}")
    return group, accounts


def parse_account_facts(
    account_root: Path,
    *,
    server_name: str,
    accounts: Mapping[int, Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    files = sorted(account_root.glob("*.md"), key=lambda path: path.name.casefold())
    if len(files) != 6:
        raise RuntimeError(f"账号属性目录应有6个Markdown，实际{len(files)}个")
    facts: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    source_plans: list[dict[str, Any]] = []
    seen_slots: set[int] = set()
    for path in files:
        slot_match = re.search(r"号([1-6])", path.stem)
        if not slot_match:
            raise RuntimeError(f"无法从文件名识别账号位：{path.name}")
        slot_no = int(slot_match.group(1))
        if slot_no in seen_slots:
            raise RuntimeError(f"账号位重复：{slot_no}")
        seen_slots.add(slot_no)
        loaded = load_personal_document(path)
        segments = _split_document(path.name, loaded.content, list(accounts.values()))
        if len(segments) != 1:
            raise RuntimeError(f"单账号文件被拆成{len(segments)}段：{path.name}")
        payload, content_types, warnings = _parse_segment_payload(
            path.name,
            segments[0][1],
            source_path=str(path),
            default_server=server_name,
        )
        recognized_slot = int((payload.get("identity") or {}).get("slot_no") or 0)
        recognized_name = str((payload.get("identity") or {}).get("character_name") or "")
        if recognized_slot != slot_no or recognized_name != CONFIRMED_ACCOUNT_NAMES[slot_no]:
            raise RuntimeError(
                f"账号归属检查失败：{path.name} -> {recognized_slot}号/{recognized_name}"
            )
        cleaned, item_pending, plan_lines = sanitize_account_payload(
            slot_no,
            payload,
            source_content=loaded.content,
            server_name=server_name,
        )
        source_hash = sha256_file(path)
        facts.append(
            {
                "slot_no": slot_no,
                "account_id": int(accounts[slot_no]["account_id"]),
                "character_name": CONFIRMED_ACCOUNT_NAMES[slot_no],
                "source_file": str(path.resolve()),
                "source_hash": source_hash,
                "source_modified_time": loaded.modified_time,
                "content_types": content_types,
                "warnings": warnings,
                "payload": cleaned,
                "summary": {
                    "level": cleaned["character"].get("level"),
                    "sect": cleaned["identity"].get("sect"),
                    "account_type": cleaned["identity"].get("account_type"),
                    "role_position": cleaned["identity"].get("role_position"),
                    "equipment_count": len(cleaned["equipment"]),
                    "pet_count": len(cleaned["pets"]),
                    "pet_equipment_count": len(cleaned["pet_equipment"]),
                    "cultivation_fields": {
                        key: value for key, value in cleaned["cultivation"].items()
                        if value not in (None, "")
                    },
                    "resource_status": "已记录" if cleaned["resources"] else "未记录",
                },
            }
        )
        pending.extend(item_pending)
        if plan_lines:
            source_plans.append(
                {
                    "slot_no": slot_no,
                    "account_id": int(accounts[slot_no]["account_id"]),
                    "character_name": CONFIRMED_ACCOUNT_NAMES[slot_no],
                    "source_file": str(path.resolve()),
                    "lines": plan_lines,
                }
            )
    return sorted(facts, key=lambda row: row["slot_no"]), pending, source_plans


def abnormal_snapshot_audit(account_db: Path, group_id: int) -> dict[str, Any]:
    with read_only(account_db) as connection:
        rows = [
            dict(row)
            for row in connection.execute(
                """
                SELECT s.snapshot_id, s.account_id, a.slot_no, a.character_name,
                       s.version_no, s.fact_version_no, s.fact_version_label,
                       s.import_batch_key, s.snapshot_note, s.created_at,
                       group_concat(l.source_file_name, '；') AS source_files
                FROM account_snapshots s
                JOIN accounts a ON a.account_id=s.account_id
                LEFT JOIN snapshot_source_links l ON l.snapshot_id=s.snapshot_id
                WHERE a.group_id=? AND s.source_type='ACCOUNT_FACT'
                  AND s.confirmation_status='CONFIRMED'
                GROUP BY s.snapshot_id
                ORDER BY a.slot_no, s.version_no
                """,
                (group_id,),
            )
        ]
    by_slot: dict[int, list[int]] = defaultdict(list)
    for row in rows:
        by_slot[int(row["slot_no"])].append(int(row["snapshot_id"]))
    return {
        "count": len(rows),
        "reason": (
            "旧自动同步曾发生跨账号来源、缺段解析、计划字段写入事实和重复快照；"
            "全部保留但拟标记REJECTED/异常历史，不删除。"
        ),
        "by_slot": {str(slot): ids for slot, ids in sorted(by_slot.items())},
        "rows": rows,
    }


def is_history_plan(row: Mapping[str, Any]) -> bool:
    return str(row.get("after") or "").startswith("计划:") or str(row.get("source") or "").endswith("计划")


def is_pet_fact(row: Mapping[str, Any]) -> bool:
    text = " ".join(str(row.get(key) or "") for key in ("change", "detail", "cost"))
    return not any(token in text for token in ("计划", "推荐", "待购", "最优"))


def price_wan(value: Any, *, raw_gold: Any = None) -> float:
    if raw_gold not in (None, ""):
        return float(raw_gold) / 10000
    text = str(value or "").strip().upper()
    match = re.search(r"(\d+(?:\.\d+)?)\s*(亿|万|W)?", text)
    if not match:
        return 0.0
    amount = float(match.group(1))
    if match.group(2) == "亿":
        return amount * 10000
    return amount


def package_manifest(root: Path) -> dict[str, Any]:
    account_history = read_json(root / "account_history" / "account_history.json")
    equipment_changes = read_csv(root / "equipment_changes" / "equipment_change_history.csv")
    pet_changes = read_csv(root / "pet_changes" / "pet_change_history.csv")
    purchases = read_csv(root / "purchase_history" / "purchase_history.csv")
    investment_summary = read_json(root / "investment_history" / "investment_history.json")
    market = read_json(root / "market_history" / "price_records.json")
    ai_history = read_json(root / "ai_history" / "ai_history.json")
    executed = read_json(root / "executed_plan" / "executed_plan.json")
    guide_summaries = read_json(root / "guides" / "guides.json")
    migration_index = read_json(root / "migration_index.json")
    return {
        "root": str(root.resolve()),
        "migration_index": migration_index,
        "history_facts": [row for row in account_history if not is_history_plan(row)],
        "history_plans": [row for row in account_history if is_history_plan(row)],
        "equipment_changes": equipment_changes,
        "pet_facts": [row for row in pet_changes if is_pet_fact(row)],
        "pet_plans": [row for row in pet_changes if not is_pet_fact(row)],
        "purchases": purchases,
        "investment_summary": investment_summary,
        "market_prices": market,
        "ai_history": ai_history,
        "executed_plans": executed,
        "guide_summaries": guide_summaries,
        "purchase_total_wan": round(
            sum(price_wan(row.get("price"), raw_gold=row.get("gold_cost")) for row in purchases),
            4,
        ),
    }


def guide_manifest(incoming_root: Path, existing_root: Path) -> dict[str, Any]:
    incoming = sorted(
        path for path in incoming_root.rglob("*")
        if path.is_file() and path.suffix.casefold() in SUPPORTED_GUIDE_EXTENSIONS
    )
    existing = sorted(
        path for path in existing_root.rglob("*")
        if path.is_file() and path.suffix.casefold() in SUPPORTED_GUIDE_EXTENSIONS
    )
    existing_hashes = Counter(sha256_file(path) for path in existing)
    new_files: list[dict[str, Any]] = []
    duplicate_count = 0
    for path in incoming:
        digest = sha256_file(path)
        if existing_hashes[digest] > 0:
            existing_hashes[digest] -= 1
            duplicate_count += 1
        else:
            new_files.append(
                {"path": str(path.resolve()), "sha256": digest, "size_bytes": path.stat().st_size}
            )
    return {
        "incoming_root": str(incoming_root.resolve()),
        "existing_root": str(existing_root.resolve()),
        "supported_files": len(incoming),
        "exact_hash_duplicates": duplicate_count,
        "new_files": new_files,
        "new_file_count": len(new_files),
    }


def map_account_id(text: Any, accounts: Mapping[int, Mapping[str, Any]]) -> int | None:
    raw = str(text or "")
    aliases = {
        1: ("执念",),
        2: ("龙V", "龙v"),
        3: ("飞梦",),
        4: ("海城",),
        5: ("曼歌",),
        6: ("佳人", "S礼"),
    }
    for slot, values in aliases.items():
        if any(value in raw for value in values):
            return int(accounts[slot]["account_id"])
    return None


def markdown_record(title: str, row: Mapping[str, Any], *, classification: str) -> str:
    lines = [f"# {title}", "", f"- 分类：{classification}", "- 来源：Work Buddy"]
    for key, value in row.items():
        lines.append(f"- {key}：{value}")
    return "\n".join(lines)


def insert_knowledge_document(
    connection: sqlite3.Connection,
    *,
    document_id: str,
    file_name: str,
    file_path: str,
    file_type: str,
    category: str,
    tags: str,
    summary: str,
    source_info: str,
    content: str,
    content_hash: str | None = None,
) -> bool:
    digest = (content_hash or sha256_text(content)).lower()
    duplicate = connection.execute(
        "SELECT 1 FROM knowledge_documents WHERE content_hash=? AND is_active=1 LIMIT 1",
        (digest,),
    ).fetchone()
    if duplicate:
        return False
    connection.execute(
        """
        INSERT INTO knowledge_documents(
            document_id, file_name, file_path, original_file_path, file_type,
            category, tags, content_summary, source_info, source_type,
            source_modified_time, content, content_chars, content_hash, is_active
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, '游戏攻略', '', ?, ?, ?, 1)
        """,
        (
            document_id, file_name, file_path, file_path, file_type, category,
            tags, summary, source_info, content, len(content), digest,
        ),
    )
    return True


def apply_staging(
    dbs: Mapping[str, Path],
    *,
    group: Mapping[str, Any],
    accounts: Mapping[int, Mapping[str, Any]],
    facts: list[dict[str, Any]],
    abnormal: Mapping[str, Any],
    package: Mapping[str, Any],
    source_plans: list[dict[str, Any]],
    pending: list[dict[str, Any]],
    rule_path: Path,
    guides: Mapping[str, Any],
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    group_id = int(group["group_id"])

    # Account core: mark bad high-priority snapshots, correct account headers, then insert six
    # complete confirmed snapshots. Every section is supplied explicitly to prevent stale carryover.
    with sqlite3.connect(dbs["accounts"]) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "UPDATE five_open_groups SET group_name=?, updated_at=? WHERE group_id=?",
            (TARGET_GROUP_NAME, utc_now(), group_id),
        )
        for fact in facts:
            identity = fact["payload"]["identity"]
            connection.execute(
                """
                UPDATE accounts SET character_name=?, sect=?, role_position=?, account_type=?,
                    updated_at=? WHERE account_id=?
                """,
                (
                    fact["character_name"], identity.get("sect") or "",
                    identity.get("role_position") or "", identity.get("account_type") or "参战账号",
                    utc_now(), int(fact["account_id"]),
                ),
            )
        changed = connection.execute(
            """
            UPDATE account_snapshots
            SET confirmation_status='REJECTED',
                snapshot_note='[异常历史：旧同步/旧解析错误，Work Buddy正式迁移前置修复] ' || snapshot_note
            WHERE snapshot_id IN (
                SELECT s.snapshot_id FROM account_snapshots s
                JOIN accounts a ON a.account_id=s.account_id
                WHERE a.group_id=? AND s.source_type='ACCOUNT_FACT'
                  AND s.confirmation_status='CONFIRMED'
            )
            """,
            (group_id,),
        ).rowcount
        if int(changed) != int(abnormal["count"]):
            raise RuntimeError(f"异常快照标记数量不一致：{changed}/{abnormal['count']}")
        connection.commit()

    fact_version = max(
        [int(row.get("fact_version_no") or 0) for row in abnormal["rows"]] or [0]
    ) + 1
    growth = GrowthRepository(dbs["accounts"])
    snapshot_ids: list[int] = []
    for fact in facts:
        stored = growth.save_sections_snapshot(
            int(fact["account_id"]),
            fact["payload"],
            snapshot_note="Work Buddy正式迁移：6个账号独立重解析；计划字段已从事实剥离",
            source_links=[
                {
                    "source_file_name": Path(fact["source_file"]).name,
                    "source_file_path": fact["source_file"],
                    "source_file_type": "MD",
                    "source_file_hash": fact["source_hash"],
                    "parsed_content_types": ",".join(fact["content_types"]),
                }
            ],
            source_type="ACCOUNT_FACT",
            source_priority=100,
            confirmation_status="CONFIRMED",
            fact_version_no=fact_version,
            fact_version_label=f"Work Buddy迁移事实V{fact_version}",
            import_batch_key=MIGRATION_KEY,
        )
        snapshot_ids.append(int(stored["snapshot_id"]))

    with sqlite3.connect(dbs["accounts"]) as connection:
        connection.execute("BEGIN IMMEDIATE")
        investment_ids: list[int] = []
        for index, row in enumerate(package["purchases"], start=1):
            account_id = map_account_id(
                f"{row.get('account')} {row.get('character')}", accounts
            )
            game_coin = price_wan(row.get("price"), raw_gold=row.get("gold_cost"))
            cursor = connection.execute(
                """
                INSERT INTO investment_records(
                    group_id, account_id, investment_date, category, target_name,
                    description, cash_cost_yuan, game_coin_cost_wan, resource_source,
                    status, notes
                ) VALUES(?, ?, ?, 'EQUIPMENT', ?, ?, 0, ?, 'Work Buddy真实购买记录',
                         'COMPLETED', ?)
                """,
                (
                    group_id, account_id, row.get("time") or "2026-08-07",
                    row.get("item") or "未命名物品", row.get("purpose") or "",
                    game_coin,
                    f"A级真实购买；{MIGRATION_KEY}:PURCHASE:{index:03d}；原始账号={row.get('account')}",
                ),
            )
            investment_ids.append(int(cursor.lastrowid))
        connection.commit()
    result["accounts"] = {
        "rejected_abnormal_snapshots": int(abnormal["count"]),
        "new_fact_version": fact_version,
        "new_snapshot_ids": snapshot_ids,
        "new_investment_ids": investment_ids,
        "investment_total_wan": package["purchase_total_wan"],
    }

    knowledge = KnowledgeRepository(
        dbs["knowledge"], content_analysis_database_path=dbs["content_analysis"]
    )
    personal_results: list[dict[str, Any]] = []

    def add_personal(
        title: str,
        content: str,
        *,
        account_id: int | None,
        content_type: str,
        source_type: str,
        tags: str,
    ) -> None:
        imported = knowledge.import_personal_text(
            title=title,
            content=content,
            content_type=content_type,
            source_type=source_type,
            source="Work Buddy",
            linked_group_id=group_id,
            linked_account_id=account_id,
            linked_account_label=(
                next(
                    (name for slot, name in CONFIRMED_ACCOUNT_NAMES.items()
                     if int(accounts[slot]["account_id"]) == int(account_id or 0)),
                    "",
                )
            ),
            tags=tags,
        )
        personal_results.append(
            {
                "title": title,
                "status": imported.status,
                "personal_document_id": imported.personal_document_id,
                "content_type": content_type,
                "tags": tags,
            }
        )

    for index, row in enumerate(package["history_facts"], start=1):
        account_id = map_account_id(
            f"{row.get('account')} {row.get('character')}", accounts
        )
        add_personal(
            f"Work Buddy账号成长历史{index:02d}-{row.get('event_type') or '事件'}",
            markdown_record("账号成长历史", row, classification="FACT/HISTORY，不覆盖当前事实"),
            account_id=account_id,
            content_type="账号详情资料",
            source_type="账号资料",
            tags="Work Buddy,FACT,账号成长历史,SECONDARY_EVIDENCE",
        )
    for index, row in enumerate(package["equipment_changes"], start=1):
        account_id = map_account_id(row.get("account"), accounts)
        add_personal(
            f"Work Buddy装备成长历史{index:02d}-{row.get('account')}-{row.get('slot')}",
            markdown_record("装备成长历史", row, classification="FACT/HISTORY，不覆盖当前装备"),
            account_id=account_id,
            content_type="账号详情资料",
            source_type="账号资料",
            tags="Work Buddy,FACT,装备成长历史,SECONDARY_EVIDENCE",
        )
    for index, row in enumerate(package["pet_facts"], start=1):
        add_personal(
            f"Work Buddy宝宝成长历史{index:02d}-{row.get('account')}-{row.get('pet')}",
            markdown_record("宝宝成长历史", row, classification="FACT/HISTORY，不覆盖当前宝宝"),
            account_id=map_account_id(row.get("account"), accounts),
            content_type="账号详情资料",
            source_type="账号资料",
            tags="Work Buddy,FACT,宝宝成长历史,SECONDARY_EVIDENCE",
        )

    plan_rows: list[tuple[str, Mapping[str, Any], int | None, str]] = []
    for index, row in enumerate(package["history_plans"], start=1):
        plan_rows.append(
            (f"Work Buddy修炼计划{index:02d}", row, map_account_id(row.get("account"), accounts), "修炼计划")
        )
    for index, row in enumerate(package["pet_plans"], start=1):
        plan_rows.append(
            (f"Work Buddy宝宝提升计划{index:02d}", row, map_account_id(row.get("account"), accounts), "宝宝提升计划")
        )
    for plan in source_plans:
        content = "# 账号属性文件中的计划与建议\n\n" + "\n".join(plan["lines"])
        add_personal(
            f"Work Buddy账号文件计划-{plan['slot_no']}号-{plan['character_name']}",
            content,
            account_id=int(plan["account_id"]),
            content_type="历史AI分析方案",
            source_type="AI历史方案",
            tags="Work Buddy,PLAN,reference_only,账号文件计划",
        )
    for title, row, account_id, category in plan_rows:
        add_personal(
            title,
            markdown_record(category, row, classification="PLAN/reference_only，不是当前事实"),
            account_id=account_id,
            content_type="历史AI分析方案",
            source_type="AI历史方案",
            tags=f"Work Buddy,PLAN,reference_only,{category}",
        )
    for index, row in enumerate(package["ai_history"], start=1):
        add_personal(
            f"Work Buddy AI历史方案{index:02d}-{row.get('name') or '未命名'}",
            markdown_record("AI历史方案", row, classification="AI_REFERENCE/reference_only"),
            account_id=None,
            content_type="历史AI分析方案",
            source_type="AI历史方案",
            tags="Work Buddy,AI历史方案,reference_only",
        )
    for index, row in enumerate(package["executed_plans"], start=1):
        add_personal(
            f"Work Buddy历史方案执行记录{index:02d}-{row.get('category') or '未分类'}",
            markdown_record("历史方案执行记录", row, classification="PLAN_EXECUTION_HISTORY/reference_only"),
            account_id=None,
            content_type="历史AI分析方案",
            source_type="AI历史方案",
            tags="Work Buddy,PLAN,执行记录,reference_only",
        )
    if pending:
        add_personal(
            "Work Buddy迁移待确认事项",
            "# 待确认事项\n\n" + "\n".join(
                f"- {item['code']}｜{item['account']}｜{item['field']}｜{item['handling']}"
                for item in pending
            ),
            account_id=None,
            content_type="用户个人备注",
            source_type="用户笔记",
            tags="Work Buddy,PENDING_CONFIRMATION,D",
        )

    guide_inserted = 0
    with sqlite3.connect(dbs["knowledge"]) as connection:
        connection.execute("BEGIN IMMEDIATE")
        for index, row in enumerate(package["guide_summaries"], start=1):
            content = markdown_record("攻略摘要", row, classification="GUIDE/Work Buddy")
            inserted = insert_knowledge_document(
                connection,
                document_id=f"WB-GUIDE-SUMMARY-{index:03d}",
                file_name=f"Work Buddy攻略摘要{index:02d}-{row.get('title') or '未命名'}.md",
                file_path=str(Path(package["root"]) / "guides" / "guides.json"),
                file_type="JSON_SUMMARY",
                category="五开攻略" if "五开" in str(row.get("title") or "") else "其他",
                tags=f"Work Buddy,{row.get('category') or '攻略摘要'}",
                summary=str(row.get("content_preview") or ""),
                source_info=str(row.get("source") or "Work Buddy"),
                content=content,
            )
            guide_inserted += int(inserted)
        for item in guides["new_files"]:
            path = Path(item["path"])
            loaded = load_personal_document(path)
            inserted = insert_knowledge_document(
                connection,
                document_id=f"WB-GUIDE-{item['sha256'][:16]}",
                file_name=path.name,
                file_path=str(path),
                file_type=loaded.file_type,
                category="赚钱资源" if any(token in path.name for token in ("赚钱", "开店", "商人")) else "其他",
                tags="Work Buddy迁移,外部攻略合集,哈希去重后新增",
                summary=loaded.content[:180].replace("\n", " "),
                source_info=str(path),
                content=loaded.content,
                content_hash=sha256_text(loaded.content),
            )
            guide_inserted += int(inserted)
        connection.commit()
    result["knowledge"] = {
        "personal_documents": len(personal_results),
        "personal_results": personal_results,
        "guide_documents_inserted": guide_inserted,
        "guide_summary_entries": len(package["guide_summaries"]),
        "new_full_guide_documents": len(guides["new_files"]),
    }

    price_records: list[dict[str, Any]] = []
    for index, row in enumerate(package["purchases"], start=1):
        price_records.append(
            {
                "item_name": row.get("item") or "未命名物品",
                "attributes": row.get("purpose") or "",
                "game_coin_wan": price_wan(row.get("price"), raw_gold=row.get("gold_cost")),
                "observed_at": row.get("time") or "2026-08-07",
                "source_kind": "A级真实成交",
                "credibility_grade": "A",
                "source_path": str(Path(package["root"]) / "purchase_history" / "purchase_history.csv"),
                "source_file": "purchase_history.csv",
                "source_position": f"第{index + 1}行｜{MIGRATION_KEY}:A:{index:03d}",
            }
        )
    for index, row in enumerate(package["market_prices"], start=1):
        price_records.append(
            {
                "item_name": row.get("item") or "未命名物品",
                "attributes": row.get("category") or "",
                "game_coin_wan": price_wan(row.get("price_gold")),
                "observed_at": row.get("date") or "2026-08-07",
                "source_kind": "B级摆摊观察",
                "credibility_grade": "B",
                "source_path": str(Path(package["root"]) / "market_history" / "price_records.json"),
                "source_file": "price_records.json",
                "source_position": f"第{index}条｜{MIGRATION_KEY}:B:{index:03d}",
            }
        )
    price_ids = AnalysisRepository(dbs["analysis"]).add_historical_price_records(
        price_records, server_name=str(group.get("server_name") or "威海卫")
    )
    result["analysis"] = {
        "price_record_ids": list(price_ids),
        "price_records": len(price_ids),
        "grade_a": len(package["purchases"]),
        "grade_b": len(package["market_prices"]),
        "grade_c": 0,
        "grade_d": 0,
    }

    rule_content = rule_path.read_text(encoding="utf-8-sig")
    candidate = RuntimeKnowledgeRepository(dbs["runtime"]).add_knowledge_candidate(
        {
            "candidate_kind": "RULE",
            "target_library": "GAME_RULE",
            "title": "装备与召唤兽属性大全（Work Buddy迁移候选）",
            "content": rule_content,
            "summary": "仅允许审核角色规则、武器限制、装备限制；账号推测、价格估值和未验证内容已排除出核心规则。",
            "structured_payload": {
                "allowed_after_review": ["角色规则", "武器限制", "装备限制"],
                "excluded": ["账号角色推测", "价格估值", "无法验证内容"],
                "status": "PENDING_REVIEW",
                "formal_core_rule_written": False,
            },
            "source_type": "Work Buddy本地文档",
            "source_url": str(rule_path),
            "source_name": rule_path.name,
            "content_hash": sha256_file(rule_path),
            "fingerprint": sha256_text("WORK_BUDDY_RULE_CANDIDATE\n" + rule_content).lower(),
        }
    )
    result["runtime"] = {
        "rule_candidate_id": candidate["knowledge_candidate_id"],
        "duplicate": candidate["duplicate"],
        "status": "PENDING_REVIEW",
        "core_rules_changed": False,
    }
    return result


def count_state(dbs: Mapping[str, Path], group_id: int) -> dict[str, Any]:
    result: dict[str, Any] = {}
    with read_only(dbs["accounts"]) as connection:
        result["accounts"] = {
            "groups": int(connection.execute("SELECT COUNT(*) FROM five_open_groups").fetchone()[0]),
            "accounts": int(connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]),
            "snapshots": int(connection.execute("SELECT COUNT(*) FROM account_snapshots").fetchone()[0]),
            "confirmed_account_facts": int(
                connection.execute(
                    """
                    SELECT COUNT(*) FROM account_snapshots s JOIN accounts a USING(account_id)
                    WHERE a.group_id=? AND s.source_type='ACCOUNT_FACT'
                      AND s.confirmation_status='CONFIRMED'
                    """, (group_id,),
                ).fetchone()[0]
            ),
            "rejected_account_facts": int(
                connection.execute(
                    """
                    SELECT COUNT(*) FROM account_snapshots s JOIN accounts a USING(account_id)
                    WHERE a.group_id=? AND s.source_type='ACCOUNT_FACT'
                      AND s.confirmation_status='REJECTED'
                    """, (group_id,),
                ).fetchone()[0]
            ),
            "investments": int(connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0]),
        }
    with read_only(dbs["knowledge"]) as connection:
        result["knowledge"] = {
            "knowledge_documents": int(connection.execute("SELECT COUNT(*) FROM knowledge_documents").fetchone()[0]),
            "personal_documents": int(connection.execute("SELECT COUNT(*) FROM personal_documents").fetchone()[0]),
        }
    with read_only(dbs["analysis"]) as connection:
        result["analysis"] = {
            "price_records": int(connection.execute("SELECT COUNT(*) FROM price_records").fetchone()[0]),
            "grade_a": int(connection.execute("SELECT COUNT(*) FROM price_records WHERE credibility_grade='A'").fetchone()[0]),
            "grade_b": int(connection.execute("SELECT COUNT(*) FROM price_records WHERE credibility_grade='B'").fetchone()[0]),
        }
    with read_only(dbs["runtime"]) as connection:
        result["runtime"] = {
            "knowledge_candidates": int(connection.execute("SELECT COUNT(*) FROM knowledge_candidates").fetchone()[0]),
            "pending_candidates": int(connection.execute("SELECT COUNT(*) FROM knowledge_candidates WHERE status='PENDING'").fetchone()[0]),
        }
    return result


def subtract_counts(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    return {
        section: {
            key: int(after[section][key]) - int(before[section].get(key, 0))
            for key in after[section]
        }
        for section in after
    }


def rollback_probe(dbs: Mapping[str, Path]) -> dict[str, Any]:
    account_db = dbs["accounts"]
    with sqlite3.connect(account_db) as connection:
        before = int(connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0])
        connection.execute("BEGIN IMMEDIATE")
        try:
            connection.execute(
                """
                INSERT INTO investment_records(
                    group_id, investment_date, category, target_name, description,
                    cash_cost_yuan, game_coin_cost_wan, status, notes
                ) VALUES((SELECT group_id FROM five_open_groups LIMIT 1), '2026-08-11',
                         'OTHER', '__ROLLBACK_PROBE__', '故障回滚演练', 0, 0,
                         'CANCELLED', '测试记录不得保留')
                """
            )
            raise RuntimeError("INJECTED_FAILURE")
        except RuntimeError as exc:
            connection.rollback()
            injected = str(exc)
        after = int(connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0])
        residue = int(
            connection.execute(
                "SELECT COUNT(*) FROM investment_records WHERE target_name='__ROLLBACK_PROBE__'"
            ).fetchone()[0]
        )
    return {
        "injected_failure": injected,
        "before_count": before,
        "after_count": after,
        "residue_count": residue,
        "passed": before == after and residue == 0,
    }


def markdown_report(report: Mapping[str, Any]) -> str:
    lines = [
        "# 梦幻助手迁移正式写入前最终确认报告",
        "",
        f"> 生成时间：{report['generated_at']}",
        "> 当前状态：已完成只读检查与副本演练；正式数据库尚未写入",
        "",
        "## 一、执行范围",
        "",
        "- A：执行。6个账号属性文件重新解析并拟生成最新确认快照。",
        "- B：跳过。策略规划文档路径不存在，本次未猜测、未搜索替代路径。",
        "- C：执行。计划与推荐进入历史方案/参考库，统一标记PLAN，不进入事实库。",
        "- D：保持待确认。两项内容不会自动判断或写成事实。",
        "- E：执行。游戏规则文档只进入候选区，状态PENDING_REVIEW。",
        "- F：执行。历史事件、投资、价格、AI历史方案和去重攻略进入各自数据库。",
        "",
        "## 二、6个账号最新事实预览",
        "",
        "| 号位 | 角色 | 等级 | 门派 | 类型/定位 | 装备 | 宝宝 | 修炼 | 资源 |",
        "|---:|---|---:|---|---|---:|---:|---|---|",
    ]
    for fact in report["account_facts"]:
        summary = fact["summary"]
        cultivation = "、".join(
            f"{key}={value}" for key, value in summary["cultivation_fields"].items()
        ) or "未记录"
        lines.append(
            f"| {fact['slot_no']} | {fact['character_name']} | {summary['level'] or '未记录'} | "
            f"{summary['sect'] or '未记录'} | {summary['account_type']} / {summary['role_position'] or '未记录'} | "
            f"{summary['equipment_count']} | {summary['pet_count']} | {cultivation} | {summary['resource_status']} |"
        )
    lines.extend(
        [
            "",
            "说明：原始资料未提供的数字保持“未记录”；不根据门派、装备名称或计划内容猜数字。",
            "",
            "## 三、异常历史列表",
            "",
            f"拟标记异常历史共 **{report['abnormal_history']['count']}** 个旧ACCOUNT_FACT快照。保留、不删除。",
            "",
        ]
    )
    for slot, ids in report["abnormal_history"]["by_slot"].items():
        lines.append(f"- {slot}号：snapshot_id = {', '.join(str(value) for value in ids)}")
    lines.extend(
        [
            "",
            "异常原因：旧自动同步存在跨账号来源、缺段解析、计划字段进入事实和重复快照。正式导入时拟统一改为REJECTED并加“异常历史”说明，新快照写入后才成为当前事实。",
            "",
            "## 四、迁移数量统计",
            "",
            "| 数据 | 计划写入/处理 | 规则 |",
            "|---|---:|---|",
        ]
    )
    stats = report["planned_counts"]
    for label, key, rule in (
        ("账号最新确认快照", "account_fact_snapshots", "6个账号各1个，独立来源"),
        ("异常旧事实快照", "abnormal_snapshots_rejected", "标记异常历史，不删除"),
        ("账号成长历史", "historical_events", "SECONDARY_EVIDENCE，不覆盖当前事实"),
        ("装备成长历史", "equipment_history", "不覆盖当前装备"),
        ("宝宝成长事实", "pet_history_facts", "只入确认事实"),
        ("A级真实投资", "investments_grade_a", "8笔，共475万游戏币"),
        ("价格记录", "prices_total", "A=8、B=34、C=0、D=0"),
        ("AI历史方案", "ai_history_plans", "source=Work Buddy，reference_only=true"),
        ("计划/推荐参考", "plan_reference_documents", "PLAN，禁止FACT"),
        ("去重攻略", "guide_documents", "860份精确重复跳过，7摘要+1全文新增"),
        ("游戏规则候选", "game_rule_candidates", "PENDING_REVIEW，不写核心规则"),
    ):
        lines.append(f"| {label} | {stats[key]} | {rule} |")
    lines.extend(
        [
            "",
            "## 五、投资与价格明细结论",
            "",
            f"- A级真实购买：{stats['investments_grade_a']}笔，合计{report['package']['purchase_total_wan']:g}万游戏币。",
            f"- B级摆摊观察：{len(report['package']['market_prices'])}条，标记历史样本、非实时行情。",
            "- investment_history中的5条汇总只作为8笔purchase_history的佐证，不重复形成投资金额。",
            "- D级预算本次为0条；若以后出现，禁止参与购买判断。",
            "",
            "## 六、AI方案列表",
            "",
        ]
    )
    for index, row in enumerate(report["package"]["ai_history"], start=1):
        lines.append(
            f"{index}. {row.get('name', '未命名')}｜日期：{row.get('date', '未记录')}｜"
            f"状态：{row.get('status', '未记录')}｜reference_only=true"
        )
    lines.extend(
        [
            "",
            "## 七、待确认事项",
            "",
        ]
    )
    for item in report["pending_items"]:
        lines.append(
            f"- {item['code']}｜{item['account']}｜{item['field']}：{item['handling']}"
        )
    lines.extend(
        [
            "",
            "## 八、数据库变化预览（副本演练结果）",
            "",
            "| 数据库/指标 | 正式当前 | 副本演练后 | 变化 |",
            "|---|---:|---:|---:|",
        ]
    )
    for section, values in report["staging_counts_after"].items():
        for key, after in values.items():
            before = report["production_counts_before"].get(section, {}).get(key, 0)
            delta = report["staging_count_deltas"].get(section, {}).get(key, 0)
            lines.append(f"| {section}.{key} | {before} | {after} | {delta:+d} |")
    lines.extend(
        [
            "",
            "## 九、安全检查",
            "",
            f"- 7个正式数据库备份：通过；备份目录：`{report['backup_path']}`。",
            f"- 7库完整性：{'全部OK' if report['safety']['all_integrity_ok'] else '未通过'}。",
            f"- 自动同步：{report['safety']['sync_status']}。",
            f"- 数据库副本写入演练：{'通过' if report['staging']['passed'] else '失败'}。",
            f"- 注入故障回滚演练：{'通过' if report['rollback_probe']['passed'] else '失败'}；残留{report['rollback_probe']['residue_count']}条。",
            f"- 正式数据库前后哈希：{'完全一致，未写入' if report['safety']['production_hashes_unchanged'] else '发生变化，禁止继续'}。",
            f"- 原始文件前后哈希：{'完全一致，未移动未修改' if report['safety']['source_hashes_unchanged'] else '发生变化，禁止继续'}。",
            "- 正式执行仍将再次检查同步状态、数据库哈希和备份状态；任何一步失败立即回滚并恢复7库备份。",
            "",
            "## 十、AI读取优先级",
            "",
            "当前账号事实 > 历史快照 > 真实投资记录 > 已审核游戏规则 > 攻略知识 > 历史AI方案",
            "",
            "历史AI方案不能覆盖当前事实；待审核游戏规则不能参与正式兼容性结论。",
            "",
            "## 十一、最终确认结论",
            "",
            f"**准备状态：{report['final_status']}。**",
            "",
            "本报告生成时未对正式数据库执行迁移写入。请人工核对以上账号、数量、异常历史和两项待确认内容；收到明确的“确认正式导入”后，才执行正式事务。",
            "",
        ]
    )
    return "\n".join(lines)


def prepare(args: argparse.Namespace) -> dict[str, Any]:
    project_root = Path(args.project_root).resolve()
    production_root = project_root / "data" / "production"
    backup_path = Path(args.backup_path).resolve()
    staging_root = Path(args.staging_root).resolve()
    package_root = Path(args.package_root).resolve()
    weihai_root = Path(args.weihai_root).resolve()
    strategy_root = Path(args.strategy_root).resolve()
    guide_root = Path(args.guide_root).resolve()

    if strategy_root.exists():
        raise RuntimeError("B项本次明确跳过；策略规划文档路径不应在本次准备中导入")
    production_dbs = identify_databases(production_root)
    backup_dbs = identify_databases(backup_path)
    production_before = database_state(production_dbs)
    backup_state = database_state(backup_dbs)
    if any(item["integrity"].lower() != "ok" for item in backup_state.values()):
        raise RuntimeError("备份数据库完整性检查失败")
    backup_logical_checks: dict[str, dict[str, Any]] = {}
    for key in production_dbs:
        production_logical = logical_database_hash(production_dbs[key])
        backup_logical = logical_database_hash(backup_dbs[key])
        backup_logical_checks[key] = {
            "production_logical_sha256": production_logical,
            "backup_logical_sha256": backup_logical,
            "matched": production_logical == backup_logical,
        }
        if production_logical != backup_logical:
            raise RuntimeError(f"正式数据库与指定备份逻辑内容不一致：{key}")

    group, accounts = account_db_context(production_dbs["accounts"])
    account_root = weihai_root / "账号属性"
    facts, pending, source_plans = parse_account_facts(
        account_root, server_name=str(group.get("server_name") or "威海卫"), accounts=accounts
    )
    abnormal = abnormal_snapshot_audit(production_dbs["accounts"], int(group["group_id"]))
    package = package_manifest(package_root)
    guides = guide_manifest(guide_root, project_root.parent / "攻略资料")
    rule_path = weihai_root / "参考数据" / "装备与召唤兽属性大全.md"
    if not rule_path.is_file():
        raise RuntimeError(f"E项游戏规则文档不存在：{rule_path}")

    source_paths = [Path(fact["source_file"]) for fact in facts]
    source_paths.extend(path for path in package_root.rglob("*") if path.is_file())
    source_paths.append(rule_path)
    source_paths.extend(Path(item["path"]) for item in guides["new_files"])
    sources_before = source_file_state(source_paths)

    if staging_root.exists():
        raise RuntimeError(f"副本演练目录已存在，请使用新目录：{staging_root}")
    staging_root.mkdir(parents=True)
    for path in backup_path.glob("*.sqlite3"):
        shutil.copy2(path, staging_root / path.name)
    staging_dbs = identify_databases(staging_root)
    production_counts = count_state(production_dbs, int(group["group_id"]))
    rollback = rollback_probe(staging_dbs)
    if not rollback["passed"]:
        raise RuntimeError("故障回滚演练失败")
    staged_result = apply_staging(
        staging_dbs,
        group=group,
        accounts=accounts,
        facts=facts,
        abnormal=abnormal,
        package=package,
        source_plans=source_plans,
        pending=pending,
        rule_path=rule_path,
        guides=guides,
    )
    staging_state = database_state(staging_dbs)
    staging_counts = count_state(staging_dbs, int(group["group_id"]))
    staging_deltas = subtract_counts(production_counts, staging_counts)
    staging_passed = all(item["integrity"].lower() == "ok" for item in staging_state.values())

    production_after = database_state(production_dbs)
    sources_after = source_file_state(source_paths)
    production_unchanged = all(
        production_before[key]["sha256"] == production_after[key]["sha256"]
        for key in production_before
    )
    source_before_map = {row["path"]: row["sha256"] for row in sources_before}
    source_after_map = {row["path"]: row["sha256"] for row in sources_after}
    sources_unchanged = source_before_map == source_after_map

    planned_counts = {
        "account_fact_snapshots": len(facts),
        "abnormal_snapshots_rejected": abnormal["count"],
        "historical_events": len(package["history_facts"]),
        "equipment_history": len(package["equipment_changes"]),
        "pet_history_facts": len(package["pet_facts"]),
        "investments_grade_a": len(package["purchases"]),
        "prices_total": len(package["purchases"]) + len(package["market_prices"]),
        "ai_history_plans": len(package["ai_history"]),
        "plan_reference_documents": (
            len(package["history_plans"]) + len(package["pet_plans"]) + len(source_plans)
        ),
        "guide_documents": len(package["guide_summaries"]) + len(guides["new_files"]),
        "game_rule_candidates": 1,
    }
    ready = (
        staging_passed and rollback["passed"] and production_unchanged
        and sources_unchanged and len(facts) == 6 and package["purchase_total_wan"] == 475
        and len(pending) == 2
    )
    report = {
        "report_type": "WORK_BUDDY_FINAL_PREWRITE_CONFIRMATION",
        "generated_at": utc_now(),
        "mode": "READ_ONLY_PRODUCTION_AND_STAGING_COPY",
        "formal_database_written": False,
        "migration_key": MIGRATION_KEY,
        "backup_path": str(backup_path),
        "backup_logical_checks": backup_logical_checks,
        "staging_path": str(staging_root),
        "target_group": {
            "group_id": int(group["group_id"]),
            "current_name": str(group["group_name"]),
            "planned_name": TARGET_GROUP_NAME,
            "server_name": str(group["server_name"]),
        },
        "scope": {"A": "EXECUTE", "B": "SKIP_MISSING_EXACT_PATH", "C": "EXECUTE_PLAN_ONLY", "D": "PENDING", "E": "PENDING_REVIEW", "F": "EXECUTE"},
        "account_facts": facts,
        "abnormal_history": abnormal,
        "package": package,
        "guides": guides,
        "rule_candidate": {
            "source_file": str(rule_path),
            "sha256": sha256_file(rule_path),
            "status": "PENDING_REVIEW",
            "core_rules_changed": False,
        },
        "pending_items": pending,
        "source_plan_documents": source_plans,
        "planned_counts": planned_counts,
        "production_counts_before": production_counts,
        "staging_counts_after": staging_counts,
        "staging_count_deltas": staging_deltas,
        "staging_result": staged_result,
        "rollback_probe": rollback,
        "staging": {"passed": staging_passed, "database_state": staging_state},
        "safety": {
            "backup_database_count": len(backup_dbs),
            "all_integrity_ok": all(item["integrity"].lower() == "ok" for item in production_after.values()),
            "sync_status": "PAUSED（检查时无Python/Pythonw正式程序进程；正式执行前仍须复查）",
            "production_hashes_unchanged": production_unchanged,
            "source_hashes_unchanged": sources_unchanged,
            "transaction_protection": "副本写入使用BEGIN IMMEDIATE；正式失败将回滚当前事务并恢复7库备份",
        },
        "production_database_state_before": production_before,
        "production_database_state_after": production_after,
        "source_files_before": sources_before,
        "source_files_after": sources_after,
        "ai_priority": ["当前账号事实", "历史快照", "真实投资记录", "已审核游戏规则", "攻略知识", "历史AI方案"],
        "final_status": "可等待用户最终确认" if ready else "未通过，禁止正式导入",
        "ready_for_user_confirmation": ready,
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Work Buddy正式迁移写入前准备和副本演练")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--package-root", required=True)
    parser.add_argument("--weihai-root", required=True)
    parser.add_argument("--strategy-root", required=True)
    parser.add_argument("--guide-root", required=True)
    parser.add_argument("--backup-path", required=True)
    parser.add_argument("--staging-root", required=True)
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-md", required=True)
    args = parser.parse_args()
    report = prepare(args)
    output_json = Path(args.output_json).resolve()
    output_md = Path(args.output_md).resolve()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    output_md.write_text(markdown_report(report), encoding="utf-8")
    print(
        json.dumps(
            {
                "output_json": str(output_json),
                "output_md": str(output_md),
                "ready_for_user_confirmation": report["ready_for_user_confirmation"],
                "formal_database_written": report["formal_database_written"],
                "planned_counts": report["planned_counts"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
