from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3

from mh_growth_assistant.account_fact_completion import AccountFactCompletionService
from mh_growth_assistant.repository import GrowthRepository


ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def asset_rows(database: Path, group_id: int) -> list[dict[str, str]]:
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        return [
            dict(row)
            for row in connection.execute(
                "SELECT asset_id, state_fingerprint, status FROM asset_registry WHERE group_id=? ORDER BY asset_id",
                (int(group_id),),
            )
        ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "production")
    parser.add_argument("--group-id", type=int, default=2)
    args = parser.parse_args()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    database = args.data_dir / "梦幻账号成长投资助手.sqlite3"
    backup_dir = ROOT / "data" / "backups" / "production" / f"account-full-facts-v1-{stamp}"
    artifact_dir = ROOT / "artifacts" / f"account_full_facts_v1_{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    for path in args.data_dir.glob("*.sqlite3"):
        shutil.copy2(path, backup_dir / path.name)

    pre_database_hash = sha256(database)
    repository = GrowthRepository(database)
    service = AccountFactCompletionService(repository)
    preview = service.preview(source_dir=args.source_dir, group_id=args.group_id)
    pre_assets = asset_rows(database, args.group_id)
    pre_investments = repository.list_investments(args.group_id)
    pre_snapshots = sum(
        len(repository.list_snapshots(int(row["account_id"])))
        for row in repository.list_accounts(args.group_id)
    )
    try:
        result = service.apply(preview)
    except Exception:
        shutil.copy2(backup_dir / database.name, database)
        raise

    post_assets = asset_rows(database, args.group_id)
    post_investments = repository.list_investments(args.group_id)
    post_snapshots = sum(
        len(repository.list_snapshots(int(row["account_id"])))
        for row in repository.list_accounts(args.group_id)
    )
    with sqlite3.connect(database) as connection:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    safety = {
        "asset_count_before": len(pre_assets),
        "asset_count_after": len(post_assets),
        "asset_ids_unchanged": {
            row["asset_id"] for row in pre_assets
        } == {row["asset_id"] for row in post_assets},
        "investment_count_before": len(pre_investments),
        "investment_count_after": len(post_investments),
        "investments_unchanged": pre_investments == post_investments,
        "snapshot_count_before": pre_snapshots,
        "snapshot_count_after": post_snapshots,
        "expected_new_snapshots": len(preview.get("accounts") or []),
        "integrity": integrity,
    }
    output = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_dir": str(args.source_dir),
        "database": str(database),
        "pre_database_hash": pre_database_hash,
        "post_database_hash": sha256(database),
        "backup_dir": str(backup_dir),
        "preview": preview,
        "result": result,
        "safety": safety,
        "pass": (
            integrity == "ok"
            and safety["asset_ids_unchanged"]
            and safety["investments_unchanged"]
            and post_snapshots - pre_snapshots == safety["expected_new_snapshots"]
        ),
    }
    if not output["pass"]:
        shutil.copy2(backup_dir / database.name, database)
        output["rolled_back"] = True
        output["rollback_database_hash"] = sha256(database)
    else:
        output["rolled_back"] = False
    output_path = artifact_dir / "acceptance.json"
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    latest = ROOT / "artifacts" / "account_full_facts_v1_latest.json"
    latest.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "pass": output["pass"],
        "account_count": result["account_count"],
        "new_field_count": result["new_field_count"],
        "snapshot_delta": post_snapshots - pre_snapshots,
        "asset_ids_unchanged": safety["asset_ids_unchanged"],
        "investments_unchanged": safety["investments_unchanged"],
        "artifact": str(output_path),
    }, ensure_ascii=False, indent=2))
    return 0 if output["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
