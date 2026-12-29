from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import shutil
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = ROOT / "src"
import sys

sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.data_environment import DATABASE_FILENAMES


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _backup_database(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)


def _sanitize_model_configuration(database: Path) -> dict[str, int]:
    with closing(sqlite3.connect(database)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA secure_delete=ON")
        names = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        before = {
            name: int(connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
            for name in (
                "provider_credentials", "model_profiles", "model_profile_versions",
                "ai_model_catalog", "ai_model_usage_records",
            )
            if name in names
        }
        connection.execute("PRAGMA foreign_keys=OFF")
        for trigger in ("ai_model_usage_no_update", "ai_model_usage_no_delete"):
            connection.execute(f'DROP TRIGGER IF EXISTS "{trigger}"')
        if "analysis_runs" in names:
            connection.execute(
                "UPDATE analysis_runs SET model_profile_id=NULL, model_version_id=NULL"
            )
        if "provider_credentials" in names:
            connection.execute(
                "UPDATE provider_credentials SET "
                "api_key_cipher=zeroblob(length(api_key_cipher)), api_key_hint=''"
            )
        if "model_profile_versions" in names:
            connection.execute(
                "UPDATE model_profile_versions SET "
                "api_key_cipher=zeroblob(length(api_key_cipher)), api_key_hint=''"
            )
        for table in (
            "ai_model_catalog", "ai_model_usage_records", "model_profile_versions",
            "model_profiles", "provider_credentials",
        ):
            if table in names:
                connection.execute(f'DELETE FROM "{table}"')
        if "ai_model_routing_settings" in names:
            connection.execute("DELETE FROM ai_model_routing_settings")
            connection.execute(
                "INSERT INTO ai_model_routing_settings("
                "setting_id, selection_mode, manual_model_profile_id, manual_model_id"
                ") VALUES (1, 'AUTO', NULL, '')"
            )
        connection.commit()
        connection.execute("VACUUM")
        connection.executescript(
            """
            CREATE TRIGGER IF NOT EXISTS ai_model_usage_no_update
            BEFORE UPDATE ON ai_model_usage_records BEGIN
                SELECT RAISE(ABORT, '模型使用记录不可覆盖');
            END;
            CREATE TRIGGER IF NOT EXISTS ai_model_usage_no_delete
            BEFORE DELETE ON ai_model_usage_records BEGIN
                SELECT RAISE(ABORT, '模型使用记录不可删除');
            END;
            """
        )
        connection.commit()
        after = {
            name: int(connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
            for name in before
        }
        if any(after.values()):
            raise RuntimeError(f"安装种子仍含模型配置：{after}")
        return {"before_total": sum(before.values()), "after_total": sum(after.values())}


def main() -> int:
    parser = argparse.ArgumentParser(description="生成不含API Key的安装数据种子")
    parser.add_argument("--source", type=Path, default=ROOT / "data" / "production")
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    source_root = args.source.resolve()
    destination_root = args.destination.resolve()
    destination_root.mkdir(parents=True, exist_ok=True)
    rows = []
    model_sanitization: dict[str, int] = {}
    for key, file_name in DATABASE_FILENAMES.items():
        source = source_root / file_name
        if not source.is_file():
            continue
        destination = destination_root / file_name
        if destination.exists():
            destination.unlink()
        _backup_database(source, destination)
        if key == "analysis":
            model_sanitization = _sanitize_model_configuration(destination)
        with closing(sqlite3.connect(f"file:{destination.as_posix()}?mode=ro", uri=True)) as connection:
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        if integrity.casefold() != "ok":
            raise RuntimeError(f"安装种子损坏：{file_name} / {integrity}")
        for suffix in ("-wal", "-shm"):
            Path(str(destination) + suffix).unlink(missing_ok=True)
        rows.append({
            "database_key": key,
            "file_name": file_name,
            "size_bytes": destination.stat().st_size,
            "sha256": _sha256(destination),
            "integrity": integrity,
        })
    reference_rows: list[dict[str, object]] = []
    source_references = source_root / "reference_libraries"
    destination_references = destination_root / "reference_libraries"
    if source_references.is_dir():
        if destination_references.exists():
            shutil.rmtree(destination_references)
        shutil.copytree(source_references, destination_references)
        for reference in sorted(path for path in destination_references.rglob("*") if path.is_file()):
            reference_rows.append(
                {
                    "relative_path": reference.relative_to(destination_root).as_posix(),
                    "size_bytes": reference.stat().st_size,
                    "sha256": _sha256(reference),
                }
            )
    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_root": str(source_root),
        "destination_root": str(destination_root),
        "database_count": len(rows),
        "first_install_has_bound_model": False,
        "model_sanitization": model_sanitization,
        "databases": rows,
        "reference_files": reference_rows,
    }
    (destination_root.parent / "seed_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
