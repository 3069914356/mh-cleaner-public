from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from mh_growth_assistant.batch_import import _parse_segment_payload, _split_document
from mh_growth_assistant.personal_loader import load_personal_document
from mh_growth_assistant.price_parser import normalize_identity


SUPPORTED_GUIDE_EXTENSIONS = {".pdf", ".doc", ".docx", ".txt", ".md", ".xls", ".xlsx"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        return [dict(row) for row in csv.DictReader(source)]


def _normalized_row(row: Mapping[str, Any]) -> dict[str, str]:
    return {str(key): str(value if value is not None else "") for key, value in row.items()}


def _same_rows(left: Iterable[Mapping[str, Any]], right: Iterable[Mapping[str, Any]]) -> bool:
    return [_normalized_row(row) for row in left] == [_normalized_row(row) for row in right]


def _read_only(path: Path) -> sqlite3.Connection:
    uri = path.resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _compact(value: Any) -> str:
    return re.sub(r"[\s·，,。；;：:（）()【】\[\]~≈]+", "", str(value or "")).casefold()


def _price_wan(value: Any) -> float | None:
    text = str(value or "").strip()
    match = re.search(r"(-?\d+(?:\.\d+)?)\s*(亿|万|[Ww])", text)
    if match:
        amount = float(match.group(1))
        return amount * 10000 if match.group(2) == "亿" else amount
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        amount = float(text)
        return amount / 10000 if amount >= 10000 else amount
    return None


def _account_group(account_db: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with _read_only(account_db) as connection:
        groups = [
            dict(row)
            for row in connection.execute(
                """
                SELECT g.*, COUNT(a.account_id) AS account_count
                FROM five_open_groups g
                LEFT JOIN accounts a ON a.group_id=g.group_id
                GROUP BY g.group_id
                ORDER BY CASE WHEN g.server_name LIKE '%威海卫%' THEN 0 ELSE 1 END,
                         account_count DESC, g.group_id DESC
                """
            )
        ]
        if not groups:
            raise RuntimeError("正式账号库中没有五开组合")
        group = next((item for item in groups if int(item["account_count"]) >= 6), groups[0])
        accounts = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM accounts WHERE group_id=? ORDER BY slot_no",
                (int(group["group_id"]),),
            )
        ]
    return group, accounts


def _latest_snapshot(connection: sqlite3.Connection, account_id: int) -> sqlite3.Row | None:
    return connection.execute(
        """
        WITH latest_fact AS (
            SELECT MAX(version_no) AS base_version
            FROM account_snapshots
            WHERE account_id=? AND confirmation_status='CONFIRMED'
              AND source_type='ACCOUNT_FACT'
        )
        SELECT s.*
        FROM account_snapshots s, latest_fact
        WHERE s.account_id=? AND s.confirmation_status='CONFIRMED'
          AND (
            latest_fact.base_version IS NULL OR (
              s.version_no >= latest_fact.base_version
              AND s.source_type IN ('ACCOUNT_FACT', 'REALTIME', 'MANUAL')
            )
          )
        ORDER BY s.version_no DESC, s.source_priority DESC
        LIMIT 1
        """,
        (account_id, account_id),
    ).fetchone()


def _snapshot_payload(connection: sqlite3.Connection, snapshot_id: int) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for section, table in (
        ("identity", "account_identity_records"),
        ("character", "character_attributes"),
        ("cultivation", "cultivation_records"),
        ("resources", "resource_records"),
    ):
        row = connection.execute(
            f'SELECT * FROM "{table}" WHERE snapshot_id=?', (snapshot_id,)
        ).fetchone()
        result[section] = {
            key: value for key, value in dict(row or {}).items() if key != "snapshot_id"
        }
    result["sources"] = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM snapshot_source_links WHERE snapshot_id=? ORDER BY source_link_id",
            (snapshot_id,),
        )
    ]
    return result


def _field_differences(
    current: Mapping[str, Any], incoming: Mapping[str, Any], *, include_removed: bool
) -> list[dict[str, Any]]:
    differences: list[dict[str, Any]] = []
    keys = set(incoming)
    if include_removed:
        keys.update(
            key
            for key, value in current.items()
            if value not in (None, "", "{}", "[]")
        )
    for key in sorted(keys):
        before = current.get(key)
        after = incoming.get(key)
        if str(before if before is not None else "") == str(after if after is not None else ""):
            continue
        if not include_removed and after in (None, ""):
            continue
        differences.append({"field": key, "current": before, "incoming": after})
    return differences


def _preview_account_facts(
    root: Path,
    account_db: Path,
    runtime_db: Path,
    group: Mapping[str, Any],
    accounts: list[dict[str, Any]],
) -> dict[str, Any]:
    files = sorted(path for path in root.rglob("*") if path.is_file() and path.suffix.casefold() == ".md")
    by_slot = {int(account["slot_no"]): account for account in accounts}
    rows: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    runtime_states: dict[str, dict[str, Any]] = {}
    if runtime_db.is_file():
        with _read_only(runtime_db) as runtime_connection:
            runtime_states = {
                str(Path(row["source_path"]).resolve()): dict(row)
                for row in runtime_connection.execute(
                    "SELECT source_path, state, last_error FROM sync_sources"
                )
            }
    with _read_only(account_db) as connection:
        for path in files:
            loaded = load_personal_document(path)
            segments = _split_document(path.name, loaded.content, accounts)
            if len(segments) != 1:
                conflicts.append(
                    {
                        "type": "ACCOUNT_SPLIT",
                        "source": str(path),
                        "message": f"单账号文件被拆成{len(segments)}段",
                    }
                )
                continue
            payload, content_types, warnings = _parse_segment_payload(
                path.name,
                segments[0][1],
                source_path=str(path),
                default_server=str(group.get("server_name") or ""),
            )
            identity = dict(payload.get("identity") or {})
            slot_match = re.search(r"号\s*([1-9])|([1-9])\s*号", path.stem)
            slot_no = int(identity.get("slot_no") or (slot_match.group(1) or slot_match.group(2) if slot_match else 0) or 0)
            account = by_slot.get(slot_no)
            if account is None:
                conflicts.append(
                    {"type": "ACCOUNT_MATCH", "source": str(path), "message": f"无法匹配{slot_no or '?'}号账号"}
                )
                continue
            latest = _latest_snapshot(connection, int(account["account_id"]))
            current_payload = _snapshot_payload(connection, int(latest["snapshot_id"])) if latest else {
                "identity": {}, "character": {}, "cultivation": {}, "resources": {}, "sources": []
            }
            sha256 = _sha256(path)
            latest_hashes = {str(item.get("source_file_hash") or "").upper() for item in current_payload["sources"]}
            source_names = [str(item.get("source_file_name") or "") for item in current_payload["sources"]]
            exact_current_source = sha256 in latest_hashes
            runtime_state = runtime_states.get(str(path.resolve()), {})
            identity_diff = _field_differences(current_payload["identity"], identity, include_removed=False)
            character_diff = _field_differences(
                current_payload["character"], dict(payload.get("character") or {}),
                include_removed=not exact_current_source,
            )
            conflict = bool(not exact_current_source and (identity_diff or character_diff))
            already_migrated = bool(
                exact_current_source
                and latest
                and str(latest["import_batch_key"] or "").startswith("MIGRATION:WORK_BUDDY:")
            )
            if conflict:
                status = "CONFLICT"
            elif already_migrated:
                status = "UNCHANGED"
            elif str(runtime_state.get("state") or "") == "ERROR":
                status = "REPAIR_REQUIRED"
            else:
                status = "REPARSE_REQUIRED"
            row = {
                "slot_no": slot_no,
                "account_id": int(account["account_id"]),
                "account_name": str(account.get("character_name") or ""),
                "recognized_name": str(identity.get("character_name") or ""),
                "source_file": str(path),
                "source_hash": sha256,
                "latest_snapshot_id": int(latest["snapshot_id"]) if latest else None,
                "latest_snapshot_version": int(latest["version_no"]) if latest else None,
                "latest_source_files": source_names,
                "status": status,
                "runtime_sync_state": str(runtime_state.get("state") or ""),
                "runtime_sync_error": str(runtime_state.get("last_error") or ""),
                "content_types": content_types,
                "warnings": warnings,
                "identity_differences": identity_diff,
                "character_differences": character_diff,
                "incoming_summary": {
                    "level": (payload.get("character") or {}).get("level"),
                    "sect": identity.get("sect"),
                    "equipment_count": len(payload.get("equipment") or []),
                    "pet_count": len(payload.get("pets") or []),
                    "has_cultivation": bool(payload.get("cultivation")),
                },
            }
            rows.append(row)
            if conflict:
                conflicts.append(
                    {
                        "type": "CURRENT_FACT",
                        "account_id": int(account["account_id"]),
                        "slot_no": slot_no,
                        "source": str(path),
                        "message": "当前最新快照来源与该账号事实文件不一致，写入前必须确认",
                        "latest_source_files": source_names,
                        "differences": identity_diff + character_diff,
                    }
                )
    return {
        "source_path": str(root),
        "file_count": len(files),
        "recognized_accounts": len(rows),
        "unchanged_accounts": sum(row["status"] == "UNCHANGED" for row in rows),
        "new_versions": sum(
            row["status"] in {"NEW_VERSION", "REPARSE_REQUIRED", "REPAIR_REQUIRED"}
            for row in rows
        ),
        "reparse_required": sum(row["status"] == "REPARSE_REQUIRED" for row in rows),
        "repair_required": sum(row["status"] == "REPAIR_REQUIRED" for row in rows),
        "conflict_accounts": sum(row["status"] == "CONFLICT" for row in rows),
        "accounts": rows,
        "conflicts": conflicts,
    }


def _account_history_is_plan(row: Mapping[str, Any]) -> bool:
    after = str(row.get("after") or "").strip()
    source = str(row.get("source") or "").strip()
    return after.startswith("计划:") or source.endswith("计划")


def _pet_change_is_fact(row: Mapping[str, Any]) -> bool:
    text = " ".join(str(row.get(key) or "") for key in ("change", "detail", "cost"))
    return not any(token in text for token in ("计划", "推荐", "待购", "最优"))


def _preview_package(root: Path, account_db: Path, analysis_db: Path) -> dict[str, Any]:
    index = _read_json(root / "migration_index.json")
    account_json = _read_json(root / "account_history" / "account_history.json")
    account_csv = _read_csv(root / "account_history" / "account_history.csv")
    investments_json = _read_json(root / "investment_history" / "investment_history.json")
    investments_csv = _read_csv(root / "investment_history" / "investment_history.csv")
    purchases = _read_csv(root / "purchase_history" / "purchase_history.csv")
    prices_json = _read_json(root / "market_history" / "price_records.json")
    prices_csv = _read_csv(root / "market_history" / "price_records.csv")
    equipment_changes = _read_csv(root / "equipment_changes" / "equipment_change_history.csv")
    pet_changes = _read_csv(root / "pet_changes" / "pet_change_history.csv")
    executed_json = _read_json(root / "executed_plan" / "executed_plan.json")
    executed_csv = _read_csv(root / "executed_plan" / "executed_plan.csv")
    ai_history = _read_json(root / "ai_history" / "ai_history.json")
    guide_summaries = _read_json(root / "guides" / "guides.json")

    confirmed_events = [row for row in account_json if not _account_history_is_plan(row)]
    planned_events = [row for row in account_json if _account_history_is_plan(row)]
    pet_facts = [row for row in pet_changes if _pet_change_is_fact(row)]
    pet_references = [row for row in pet_changes if not _pet_change_is_fact(row)]

    purchase_total = sum(_price_wan(row.get("price") or row.get("gold_cost")) or 0 for row in purchases)
    supporting_matches = 0
    for row in investments_json:
        price = _price_wan(row.get("price"))
        direct = any(
            str(candidate.get("time")) == str(row.get("time"))
            and _compact(candidate.get("account")) == _compact(row.get("account"))
            and _compact(candidate.get("item")) == _compact(row.get("item"))
            and (_price_wan(candidate.get("price")) == price)
            for candidate in purchases
        )
        aggregate = (
            str(row.get("item") or "").startswith("符石")
            and abs(sum(_price_wan(candidate.get("price")) or 0 for candidate in purchases if candidate.get("account") == "全队") - float(price or 0)) < 0.001
        )
        if direct or aggregate:
            supporting_matches += 1

    with _read_only(account_db) as connection:
        existing_investments = int(connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0])
    with _read_only(analysis_db) as connection:
        existing_prices = int(connection.execute("SELECT COUNT(*) FROM price_records").fetchone()[0])
        existing_workbuddy_prices = int(
            connection.execute("SELECT COUNT(*) FROM price_records WHERE source LIKE '%Work Buddy%'").fetchone()[0]
        )

    return {
        "source_path": str(root),
        "index": index,
        "parallel_format_checks": {
            "account_history_json_csv": _same_rows(account_json, account_csv),
            "investment_history_json_csv": _same_rows(investments_json, investments_csv),
            "price_records_json_csv": _same_rows(prices_json, prices_csv),
            "executed_plan_json_csv": _same_rows(executed_json, executed_csv),
        },
        "history": {
            "raw_account_history": len(account_json),
            "confirmed_historical_events": len(confirmed_events),
            "mislabelled_plan_events": len(planned_events),
            "equipment_change_records": len(equipment_changes),
            "pet_change_records": len(pet_changes),
            "pet_confirmed_facts": len(pet_facts),
            "pet_reference_or_pending": len(pet_references),
            "planned_event_details": planned_events,
            "pet_pending_details": pet_references,
        },
        "investments": {
            "purchase_rows": len(purchases),
            "investment_summary_rows": len(investments_json),
            "supporting_summary_matches": supporting_matches,
            "unique_a_grade_transactions": len(purchases),
            "a_grade_total_game_coin_wan": purchase_total,
            "existing_investment_records": existing_investments,
            "new_investment_records": len(purchases),
        },
        "prices": {
            "b_grade_market_samples": len(prices_json),
            "existing_price_records": existing_prices,
            "existing_workbuddy_records": existing_workbuddy_prices,
            "new_workbuddy_price_records": len(prices_json) if existing_workbuddy_prices == 0 else 0,
        },
        "ai_history": {
            "metadata_plans": len(ai_history),
            "executed_plan_records": len(executed_json),
            "reference_only": True,
            "source": "Work Buddy",
            "plans": ai_history,
        },
        "guide_summaries": {
            "count": len(guide_summaries),
            "items": guide_summaries,
        },
        "manual_review_count_from_package": int(index.get("stats", {}).get("needs_manual_review") or 0),
    }


def _preview_guides(incoming_root: Path, existing_root: Path, knowledge_db: Path) -> dict[str, Any]:
    incoming = sorted(
        path for path in incoming_root.rglob("*")
        if path.is_file() and path.suffix.casefold() in SUPPORTED_GUIDE_EXTENSIONS
    ) if incoming_root.is_dir() else []
    existing = sorted(
        path for path in existing_root.rglob("*")
        if path.is_file() and path.suffix.casefold() in SUPPORTED_GUIDE_EXTENSIONS
    ) if existing_root.is_dir() else []
    existing_hashes = Counter(_sha256(path) for path in existing)
    incoming_by_hash: dict[str, list[Path]] = {}
    for path in incoming:
        incoming_by_hash.setdefault(_sha256(path), []).append(path)
    duplicates = 0
    new_files: list[str] = []
    for digest, paths in incoming_by_hash.items():
        duplicate_count = min(existing_hashes.get(digest, 0), len(paths))
        duplicates += duplicate_count
        new_files.extend(str(path) for path in paths[duplicate_count:])
    with _read_only(knowledge_db) as connection:
        indexed = int(connection.execute("SELECT COUNT(*) FROM knowledge_documents WHERE is_active=1").fetchone()[0])
    return {
        "source_path": str(incoming_root),
        "supported_files": len(incoming),
        "existing_source_files": len(existing),
        "exact_duplicate_files": duplicates,
        "new_files": new_files,
        "new_file_count": len(new_files),
        "currently_indexed_documents": indexed,
        "ignored_extension_counts": dict(
            Counter(
                path.suffix.casefold() or "[无扩展名]"
                for path in incoming_root.rglob("*")
                if path.is_file() and path.suffix.casefold() not in SUPPORTED_GUIDE_EXTENSIONS
            )
        ) if incoming_root.is_dir() else {},
    }


def _preview_strategy(root: Path) -> dict[str, Any]:
    supported = {".txt", ".md", ".doc", ".docx", ".pdf", ".xls", ".xlsx"}
    files = sorted(path for path in root.rglob("*") if path.is_file() and path.suffix.casefold() in supported) if root.is_dir() else []
    return {"source_path": str(root), "exists": root.is_dir(), "supported_files": len(files), "files": [str(path) for path in files]}


def build_preview(args: argparse.Namespace) -> dict[str, Any]:
    package_root = Path(args.package_root).resolve()
    weihai_root = Path(args.weihai_root).resolve()
    strategy_root = Path(args.strategy_root).resolve()
    guide_root = Path(args.guide_root).resolve()
    project_root = Path(args.project_root).resolve()
    production = project_root / "data" / "production"
    account_db = production / "梦幻账号成长投资助手.sqlite3"
    analysis_db = production / "梦幻账号成长投资助手_分析库.sqlite3"
    knowledge_db = production / "梦幻账号成长投资助手_资料库.sqlite3"
    runtime_db = production / "梦幻账号成长投资助手_实时知识库.sqlite3"
    group, accounts = _account_group(account_db)

    account_facts = _preview_account_facts(
        weihai_root / "账号属性", account_db, runtime_db, group, accounts
    )
    package = _preview_package(package_root, account_db, analysis_db)
    guides = _preview_guides(
        guide_root, project_root.parent / "攻略资料", knowledge_db
    )
    strategy = _preview_strategy(strategy_root)
    rule_path = weihai_root / "参考数据" / "装备与召唤兽属性大全.md"
    rule_info = {
        "source_file": str(rule_path),
        "exists": rule_path.is_file(),
        "candidate_count": 1 if rule_path.is_file() else 0,
        "target": "game_rule_database",
        "status": "PENDING_REVIEW" if rule_path.is_file() else "MISSING",
        "safety_note": "文档含推测账号角色和区间估值；只生成候选，不覆盖已确认核心规则",
    }

    blockers: list[dict[str, Any]] = []
    blockers.extend(account_facts["conflicts"])
    if not strategy["exists"]:
        blockers.append(
            {
                "type": "MISSING_SOURCE",
                "source": str(strategy_root),
                "message": "策略规划文档目录不存在；该来源尚未进入预览",
            }
        )
    if package["history"]["mislabelled_plan_events"]:
        blockers.append(
            {
                "type": "FACT_PLAN_MIX",
                "message": "account_history中有2条计划被标为FACT；建议转入历史方案参考库",
                "details": package["history"]["planned_event_details"],
            }
        )
    if package["history"]["pet_reference_or_pending"]:
        blockers.append(
            {
                "type": "PET_PLAN_MIX",
                "message": "pet_changes中有计划/推荐内容，不能作为当前宝宝事实",
                "details": package["history"]["pet_pending_details"],
            }
        )
    if package["manual_review_count_from_package"]:
        blockers.append(
            {
                "type": "PACKAGE_MANUAL_REVIEW",
                "message": "迁移包声明有2项事实需要人工核对：佳人武器四孔状态、曼歌固伤灵饰库存",
            }
        )

    preview = {
        "report_type": "WORK_BUDDY_MIGRATION_PREVIEW",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "mode": "READ_ONLY_PREVIEW",
        "formal_database_written": False,
        "target_group": {
            "group_id": int(group["group_id"]),
            "group_name": str(group["group_name"]),
            "server_name": str(group["server_name"]),
            "account_count": len(accounts),
        },
        "account_facts": account_facts,
        "migration_package": package,
        "strategy_documents": strategy,
        "game_rules": rule_info,
        "guides": guides,
        "priority_order": [
            "当前账号事实", "历史快照", "真实投资记录", "游戏规则", "攻略", "历史AI方案"
        ],
        "blockers": blockers,
        "ready_for_formal_import": not blockers,
        "planned_writes_after_confirmation": {
            "account_fact_snapshots": account_facts["new_versions"] + account_facts["conflict_accounts"],
            "historical_events": package["history"]["confirmed_historical_events"],
            "equipment_history": package["history"]["equipment_change_records"],
            "pet_history_facts": package["history"]["pet_confirmed_facts"],
            "a_grade_investments": package["investments"]["new_investment_records"],
            "b_grade_price_samples": package["prices"]["new_workbuddy_price_records"],
            "ai_history_plans": package["ai_history"]["metadata_plans"] + strategy["supported_files"],
            "executed_plan_history": package["ai_history"]["executed_plan_records"],
            "guide_summary_entries": package["guide_summaries"]["count"],
            "new_full_guide_documents": guides["new_file_count"],
            "game_rule_candidates": rule_info["candidate_count"],
        },
    }
    return preview


def _markdown(preview: Mapping[str, Any]) -> str:
    facts = preview["account_facts"]
    package = preview["migration_package"]
    guides = preview["guides"]
    strategy = preview["strategy_documents"]
    lines = [
        "# 梦幻助手迁移数据·正式导入前预览",
        "",
        f"> 生成时间：{preview['generated_at']}",
        "> 模式：只读预览；未写正式数据库",
        "",
        "## 汇总",
        "",
        "| 项目 | 数量 | 处理结论 |",
        "|---|---:|---|",
        f"| 账号事实文件 | {facts['file_count']} | 识别{facts['recognized_accounts']}个账号；拟重建{facts['new_versions'] + facts['conflict_accounts']}个完整当前版本；{facts['conflict_accounts']}个待确认 |",
        f"| 历史事件 | {package['history']['confirmed_historical_events']} | 写入成长历史，不覆盖当前状态 |",
        f"| 装备变化 | {package['history']['equipment_change_records']} | 写入装备成长历史 |",
        f"| 宠物变化 | {package['history']['pet_change_records']} | {package['history']['pet_confirmed_facts']}条事实；其余仅作参考/待确认 |",
        f"| A级真实购买 | {package['investments']['unique_a_grade_transactions']} | 合计{package['investments']['a_grade_total_game_coin_wan']:g}万游戏币 |",
        f"| B级摆摊价格 | {package['prices']['b_grade_market_samples']} | 历史样本，非实时行情 |",
        f"| AI历史方案 | {package['ai_history']['metadata_plans']} | source=Work Buddy；reference_only=true |",
        f"| 策略规划文档 | {strategy['supported_files']} | {'目录存在' if strategy['exists'] else '目录缺失'} |",
        f"| 攻略合集 | {guides['supported_files']} | 精确重复{guides['exact_duplicate_files']}；新增{guides['new_file_count']} |",
        f"| 游戏规则候选 | {preview['game_rules']['candidate_count']} | 待审核，不覆盖核心规则 |",
        "",
        "## 账号事实识别",
        "",
        "| 号位 | 角色 | 文件 | 当前状态 | 最新快照 |",
        "|---:|---|---|---|---:|",
    ]
    for row in facts["accounts"]:
        lines.append(
            f"| {row['slot_no']} | {row['recognized_name'] or row['account_name']} | {Path(row['source_file']).name} | {row['status']} | {row['latest_snapshot_id'] or '-'} |"
        )
    lines.extend(["", "## 待确认与阻断项", ""])
    for index, blocker in enumerate(preview["blockers"], start=1):
        lines.append(f"{index}. **{blocker['type']}**：{blocker['message']}")
    lines.extend(
        [
            "",
            "## 正式写入条件",
            "",
            "- 确认1号账号使用 `号1-执念莫有情-109PT.md` 生成新的当前事实快照。",
            "- 提供策略规划文档目录，或明确同意本轮跳过该来源。",
            "- 同意把误标为FACT的计划记录转入历史AI方案参考库。",
            "- 确认迁移包声明的两项待核对事实如何处理。",
            "- 游戏规则文档只生成待审核候选，不自动覆盖已确认规则。",
            "",
            "## 数据优先级",
            "",
            " > ".join(preview["priority_order"]),
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成梦幻助手迁移数据只读预览")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--package-root", required=True)
    parser.add_argument("--weihai-root", required=True)
    parser.add_argument("--strategy-root", required=True)
    parser.add_argument("--guide-root", required=True)
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-md", required=True)
    args = parser.parse_args()
    preview = build_preview(args)
    output_json = Path(args.output_json).resolve()
    output_md = Path(args.output_md).resolve()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(preview, ensure_ascii=False, indent=2), encoding="utf-8")
    output_md.write_text(_markdown(preview), encoding="utf-8")
    print(json.dumps({
        "output_json": str(output_json),
        "output_md": str(output_md),
        "ready_for_formal_import": preview["ready_for_formal_import"],
        "blocker_count": len(preview["blockers"]),
        "planned_writes_after_confirmation": preview["planned_writes_after_confirmation"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
