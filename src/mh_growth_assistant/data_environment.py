from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .game_rule_database import GAME_RULE_DATABASE
from .runtime_database import RUNTIME_DATABASE


PRODUCTION = "production"
TEST = "test"
ENVIRONMENT_LABELS = {
    PRODUCTION: "正式数据",
    TEST: "测试沙盒",
}
CLEAR_TEST_CONFIRMATION = "清理测试数据"

DATABASE_FILENAMES = {
    "accounts": "梦幻账号成长投资助手.sqlite3",
    "knowledge": "梦幻账号成长投资助手_资料库.sqlite3",
    "analysis": "梦幻账号成长投资助手_分析库.sqlite3",
    "batch_import": "梦幻账号成长投资助手_导入库.sqlite3",
    "content_analysis": "梦幻账号成长投资助手_资料分析库.sqlite3",
    "runtime": RUNTIME_DATABASE,
    "rules": GAME_RULE_DATABASE,
    "level_strategy": "梦幻账号成长投资助手_等级生态库.sqlite3",
    "formulas": "梦幻账号成长投资助手_公式库.sqlite3",
}

DATASET_SPECS = (
    ("五开组合", "accounts", "five_open_groups", "created_at"),
    ("账号档案", "accounts", "accounts", "created_at"),
    ("账号快照", "accounts", "account_snapshots", "created_at"),
    ("投资记录", "accounts", "investment_records", "created_at"),
    ("账号价值", "accounts", "account_value_records", "created_at"),
    ("投资效果", "accounts", "investment_effect_records", "recorded_at"),
    ("实时更新", "accounts", "realtime_update_records", "confirmed_at"),
    ("攻略文档", "knowledge", "knowledge_documents", "updated_at"),
    ("个人资料", "knowledge", "personal_documents", "updated_at"),
    ("价格记录", "analysis", "price_records", "created_at"),
    ("市场观察", "analysis", "market_observations", "created_at"),
    ("AI分析", "analysis", "analysis_runs", "created_at"),
    ("活动推荐", "analysis", "activity_recommendation_runs", "created_at"),
    ("导入批次", "batch_import", "import_batches", "created_at"),
    ("导入文件", "batch_import", "import_files", "modified_time"),
    ("导入冲突", "batch_import", "import_conflicts", None),
    ("资料分析记录", "content_analysis", "content_analysis_records", "created_at"),
    ("实时同步记录", "runtime", "sync_runs", "started_at"),
    ("团队资产", "runtime", "team_assets", "created_at"),
    ("知识候选", "runtime", "knowledge_candidates", "created_at"),
    ("游戏角色规则", "rules", "character_rules", "created_at"),
    ("武器规则", "rules", "weapon_catalog", "created_at"),
    ("等级生态", "level_strategy", "level_ecosystems", "updated_at"),
    ("结构化攻略", "level_strategy", "structured_guide_knowledge", "updated_at"),
    ("公式候选", "formulas", "formulas", "created_at"),
    ("公式计算记录", "formulas", "formula_calculation_records", "created_at"),
)


class EnvironmentSafetyError(RuntimeError):
    """Raised when an environment operation could touch protected data."""


@dataclass(frozen=True)
class EnvironmentPaths:
    environment: str
    root: Path
    accounts: Path
    knowledge: Path
    analysis: Path
    batch_import: Path
    content_analysis: Path
    runtime: Path
    rules: Path
    level_strategy: Path
    formulas: Path

    def all_databases(self) -> tuple[Path, ...]:
        return (
            self.accounts, self.knowledge, self.analysis, self.batch_import,
            self.content_analysis, self.runtime, self.rules,
            self.level_strategy, self.formulas,
        )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


class DataEnvironmentManager:
    """Owns physical production/test separation without changing domain schemas."""

    def __init__(self, data_root: Path):
        self.data_root = Path(data_root).resolve()
        self.production_root = (self.data_root / PRODUCTION).resolve()
        self.test_root = (self.data_root / TEST).resolve()
        self.backup_root = (self.data_root / "backups").resolve()
        self.audit_database = (self.data_root / "data_environment_audit.sqlite3").resolve()

    def ensure_layout(self, *, migrate_legacy: bool = True) -> list[dict[str, str]]:
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.production_root.mkdir(parents=True, exist_ok=True)
        self.test_root.mkdir(parents=True, exist_ok=True)
        self.backup_root.mkdir(parents=True, exist_ok=True)
        self._initialize_audit_database()
        migrated: list[dict[str, str]] = []
        if not migrate_legacy:
            return migrated
        for key, file_name in DATABASE_FILENAMES.items():
            legacy = (self.data_root / file_name).resolve()
            destination = (self.production_root / file_name).resolve()
            if not legacy.is_file() or destination.exists():
                continue
            self._copy_sqlite_database(legacy, destination)
            item = {"database": key, "source": str(legacy), "destination": str(destination)}
            migrated.append(item)
            self._record_event(
                event_type="LEGACY_PROTECTED_COPY",
                environment=PRODUCTION,
                status="COMPLETED",
                summary=f"旧数据已按正式数据保护：{file_name}",
                details=item,
            )
        return migrated

    def paths_for(self, environment: str) -> EnvironmentPaths:
        environment = str(environment).strip().lower()
        if environment not in ENVIRONMENT_LABELS:
            raise EnvironmentSafetyError("数据环境只能是正式数据或测试沙盒")
        root = self.production_root if environment == PRODUCTION else self.test_root
        return EnvironmentPaths(
            environment=environment,
            root=root,
            accounts=root / DATABASE_FILENAMES["accounts"],
            knowledge=root / DATABASE_FILENAMES["knowledge"],
            analysis=root / DATABASE_FILENAMES["analysis"],
            batch_import=root / DATABASE_FILENAMES["batch_import"],
            content_analysis=root / DATABASE_FILENAMES["content_analysis"],
            runtime=root / DATABASE_FILENAMES["runtime"],
            rules=root / DATABASE_FILENAMES["rules"],
            level_strategy=root / DATABASE_FILENAMES["level_strategy"],
            formulas=root / DATABASE_FILENAMES["formulas"],
        )

    def list_data_rows(self, environment: str) -> list[dict[str, Any]]:
        paths = self.paths_for(environment)
        rows: list[dict[str, Any]] = []
        for data_type, database_key, table_name, time_field in DATASET_SPECS:
            database_path = getattr(paths, database_key)
            count = 0
            created_range = "无记录"
            if database_path.is_file():
                with self._readonly_connection(database_path) as connection:
                    if self._table_exists(connection, table_name):
                        count = int(
                            connection.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0]
                        )
                        if count and time_field and self._column_exists(
                            connection, table_name, time_field
                        ):
                            first, last = connection.execute(
                                f'SELECT MIN("{time_field}"), MAX("{time_field}") '
                                f'FROM "{table_name}"'
                            ).fetchone()
                            created_range = str(first or "")
                            if last and last != first:
                                created_range += f" ～ {last}"
            rows.append(
                {
                    "data_type": data_type,
                    "database_key": database_key,
                    "table_name": table_name,
                    "count": count,
                    "created_range": created_range,
                    "source_tag": f"{ENVIRONMENT_LABELS[environment]} / {database_key}",
                    "is_test": environment == TEST,
                }
            )
        return rows

    def status_check(self, environment: str) -> dict[str, Any]:
        paths = self.paths_for(environment)
        file_rows: list[dict[str, Any]] = []
        all_ok = True
        for key, file_name in DATABASE_FILENAMES.items():
            database_path = paths.root / file_name
            exists = database_path.is_file()
            integrity = "尚未创建"
            table_count = 0
            size_bytes = 0
            if exists:
                size_bytes = database_path.stat().st_size
                try:
                    with self._readonly_connection(database_path) as connection:
                        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
                        table_count = int(
                            connection.execute(
                                "SELECT COUNT(*) FROM sqlite_master "
                                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                            ).fetchone()[0]
                        )
                    all_ok = all_ok and integrity.lower() == "ok"
                except sqlite3.DatabaseError as exc:
                    integrity = f"损坏或无法读取：{exc}"
                    all_ok = False
            file_rows.append(
                {
                    "database_key": key,
                    "path": str(database_path),
                    "exists": exists,
                    "size_bytes": size_bytes,
                    "table_count": table_count,
                    "integrity": integrity,
                }
            )
        data_rows = self.list_data_rows(environment)
        return {
            "environment": environment,
            "environment_label": ENVIRONMENT_LABELS[environment],
            "root": str(paths.root),
            "files": file_rows,
            "data_rows": data_rows,
            "total_records": sum(int(row["count"]) for row in data_rows),
            "ok": all_ok,
            "checked_at": _utc_now(),
        }

    def backup_environment(self, environment: str, *, reason: str = "用户手动备份") -> dict[str, Any]:
        paths = self.paths_for(environment)
        destination = self.backup_root / environment / _timestamp()
        destination.mkdir(parents=True, exist_ok=False)
        copied = 0
        total_bytes = 0
        for source in paths.all_databases():
            if not source.is_file():
                continue
            target = destination / source.name
            self._copy_sqlite_database(source, target)
            copied += 1
            total_bytes += target.stat().st_size
        if copied == 0:
            destination.rmdir()
            raise EnvironmentSafetyError(f"{ENVIRONMENT_LABELS[environment]}还没有可备份的数据库")
        details = {
            "database_count": copied,
            "total_bytes": total_bytes,
            "reason": reason,
        }
        event_id = self._record_event(
            event_type="BACKUP",
            environment=environment,
            status="COMPLETED",
            summary=f"备份{ENVIRONMENT_LABELS[environment]}：{copied}个数据库",
            details=details,
            backup_path=str(destination),
        )
        return {
            "event_id": event_id,
            "environment": environment,
            "database_count": copied,
            "total_bytes": total_bytes,
            "backup_path": str(destination),
        }

    def preview_test_cleanup(self) -> dict[str, Any]:
        rows = self.list_data_rows(TEST)
        paths = self.paths_for(TEST)
        files = [path for path in paths.all_databases() if path.is_file()]
        total_bytes = sum(path.stat().st_size for path in files)
        preview = {
            "environment": TEST,
            "environment_label": ENVIRONMENT_LABELS[TEST],
            "database_count": len(files),
            "database_files": [str(path) for path in files],
            "total_records": sum(int(row["count"]) for row in rows),
            "total_bytes": total_bytes,
            "data_rows": rows,
        }
        preview["preview_token"] = self._test_state_token(files)
        return preview

    def scan_suspected_production_test_data(self) -> list[dict[str, Any]]:
        """Read-only heuristic report; never deletes or reclassifies production rows."""
        database_path = self.paths_for(PRODUCTION).accounts
        if not database_path.is_file():
            return []
        suspects: list[dict[str, Any]] = []
        with self._readonly_connection(database_path) as connection:
            if not self._table_exists(connection, "five_open_groups"):
                return []
            groups = connection.execute(
                "SELECT group_id, group_name, server_name, notes, created_at "
                "FROM five_open_groups ORDER BY group_id"
            ).fetchall()
            for group in groups:
                accounts = connection.execute(
                    "SELECT account_id, slot_no, character_name, role_position, notes, created_at "
                    "FROM accounts WHERE group_id = ? ORDER BY slot_no",
                    (int(group["group_id"]),),
                ).fetchall()
                reasons: list[str] = []
                group_text = " ".join(
                    str(group[key] or "") for key in ("group_name", "server_name", "notes")
                ).casefold()
                if "未命名" in group_text:
                    reasons.append("组合名称或服务器仍为未命名")
                if any(marker in group_text for marker in ("测试", "test", "sandbox", "示例")):
                    reasons.append("组合文字包含测试标记")
                unnamed_accounts = [
                    row for row in accounts if "未命名" in str(row["character_name"] or "")
                ]
                marked_accounts = [
                    row for row in accounts
                    if any(
                        marker in " ".join(
                            str(row[key] or "")
                            for key in ("character_name", "role_position", "notes")
                        ).casefold()
                        for marker in ("测试", "test", "sandbox", "示例")
                    )
                ]
                if unnamed_accounts:
                    reasons.append(f"{len(unnamed_accounts)}个账号仍为未命名角色")
                if marked_accounts:
                    reasons.append(f"{len(marked_accounts)}个账号包含测试标记")
                if not reasons:
                    continue
                suspects.append(
                    {
                        "group_id": int(group["group_id"]),
                        "group_name": str(group["group_name"] or ""),
                        "server_name": str(group["server_name"] or ""),
                        "account_count": len(accounts),
                        "account_names": [str(row["character_name"] or "") for row in accounts],
                        "created_at": str(group["created_at"] or ""),
                        "reasons": reasons,
                        "action": "仅报告；必须由用户二次确认后另行清理",
                    }
                )
        return suspects

    def clear_test_data(
        self,
        *,
        preview_token: str,
        confirmation_text: str,
        active_environment: str,
    ) -> dict[str, Any]:
        if active_environment != PRODUCTION:
            raise EnvironmentSafetyError("清理测试数据前必须先返回正式数据环境")
        if confirmation_text.strip() != CLEAR_TEST_CONFIRMATION:
            raise EnvironmentSafetyError(f"二次确认文字必须是“{CLEAR_TEST_CONFIRMATION}”")
        preview = self.preview_test_cleanup()
        if preview_token != preview["preview_token"]:
            raise EnvironmentSafetyError("测试数据在预览后发生变化，请重新查看清理数量")
        if not preview["database_files"]:
            raise EnvironmentSafetyError("测试沙盒当前没有可清理的数据")

        cleanup_backup = self.backup_root / "test-cleanup" / _timestamp()
        cleanup_backup.mkdir(parents=True, exist_ok=False)
        moved: list[str] = []
        allowed_names = set(DATABASE_FILENAMES.values())
        for raw_path in preview["database_files"]:
            source = Path(raw_path).resolve()
            if source.parent != self.test_root or source.name not in allowed_names:
                raise EnvironmentSafetyError("安全检查失败：清理目标不在测试沙盒白名单中")
            if self.production_root in source.parents:
                raise EnvironmentSafetyError("安全检查失败：禁止访问正式数据目录")
            destination = cleanup_backup / source.name
            source.replace(destination)
            moved.append(str(destination))
            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(source) + suffix)
                if sidecar.exists() and sidecar.parent.resolve() == self.test_root:
                    sidecar.replace(cleanup_backup / sidecar.name)

        details = {
            "database_count": len(moved),
            "total_records": preview["total_records"],
            "total_bytes": preview["total_bytes"],
            "moved_files": moved,
            "confirmation_text": confirmation_text.strip(),
        }
        event_id = self._record_event(
            event_type="TEST_CLEANUP",
            environment=TEST,
            status="COMPLETED",
            summary=(
                f"测试沙盒已清理：{preview['database_count']}个数据库，"
                f"{preview['total_records']}条分类记录"
            ),
            details=details,
            backup_path=str(cleanup_backup),
        )
        return {
            "event_id": event_id,
            "database_count": len(moved),
            "total_records": preview["total_records"],
            "backup_path": str(cleanup_backup),
        }

    def list_audit_events(self, *, limit: int = 50) -> list[dict[str, Any]]:
        self._initialize_audit_database()
        with closing(sqlite3.connect(self.audit_database)) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT * FROM environment_events "
                "ORDER BY event_id DESC LIMIT ?",
                (max(1, min(int(limit), 1000)),),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["details"] = json.loads(item.pop("details_json") or "{}")
            result.append(item)
        return result

    def _initialize_audit_database(self) -> None:
        self.data_root.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.audit_database)) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS environment_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    environment TEXT NOT NULL,
                    status TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    details_json TEXT NOT NULL DEFAULT '{}',
                    backup_path TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS prevent_environment_event_update
                BEFORE UPDATE ON environment_events
                BEGIN
                    SELECT RAISE(ABORT, '数据环境审计记录不可覆盖');
                END;
                CREATE TRIGGER IF NOT EXISTS prevent_environment_event_delete
                BEFORE DELETE ON environment_events
                BEGIN
                    SELECT RAISE(ABORT, '数据环境审计记录不可删除');
                END;
                """
            )
            connection.commit()

    def _record_event(
        self,
        *,
        event_type: str,
        environment: str,
        status: str,
        summary: str,
        details: dict[str, Any],
        backup_path: str = "",
    ) -> int:
        self._initialize_audit_database()
        with closing(sqlite3.connect(self.audit_database)) as connection:
            cursor = connection.execute(
                """
                INSERT INTO environment_events(
                    event_type, environment, status, summary, details_json,
                    backup_path, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_type,
                    environment,
                    status,
                    summary,
                    json.dumps(details, ensure_ascii=False, sort_keys=True),
                    backup_path or None,
                    _utc_now(),
                ),
            )
            connection.commit()
            return int(cursor.lastrowid)

    @staticmethod
    def _copy_sqlite_database(source: Path, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        source_connection = sqlite3.connect(source)
        destination_connection = sqlite3.connect(destination)
        try:
            source_connection.backup(destination_connection)
        finally:
            destination_connection.close()
            source_connection.close()

    @staticmethod
    @contextmanager
    def _readonly_connection(database_path: Path):
        connection = sqlite3.connect(
            f"file:{database_path.as_posix()}?mode=ro", uri=True
        )
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _table_exists(connection: sqlite3.Connection, table_name: str) -> bool:
        return connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        ).fetchone() is not None

    @staticmethod
    def _column_exists(
        connection: sqlite3.Connection, table_name: str, column_name: str
    ) -> bool:
        return any(
            row[1] == column_name
            for row in connection.execute(f'PRAGMA table_info("{table_name}")')
        )

    @staticmethod
    def _test_state_token(files: list[Path]) -> str:
        state = [
            (path.name, path.stat().st_size, path.stat().st_mtime_ns)
            for path in sorted(files, key=lambda item: item.name)
        ]
        return hashlib.sha256(
            json.dumps(state, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
