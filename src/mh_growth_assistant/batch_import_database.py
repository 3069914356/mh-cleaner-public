from __future__ import annotations

import sqlite3
from pathlib import Path


BATCH_IMPORT_SCHEMA_VERSION = 3


class ManagedImportConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS import_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS import_batches (
    batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    group_label TEXT NOT NULL DEFAULT '',
    import_mode TEXT NOT NULL DEFAULT 'EXISTING_UPDATE' CHECK (
        import_mode IN ('FIRST_IMPORT', 'EXISTING_UPDATE')
    ),
    proposed_server_name TEXT NOT NULL DEFAULT '',
    proposed_account_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'PARSING' CHECK (
        status IN ('PARSING', 'PREVIEW_READY', 'CONFIRMED', 'PARTIAL', 'CANCELLED', 'FAILED')
    ),
    selected_file_count INTEGER NOT NULL DEFAULT 0,
    parsed_file_count INTEGER NOT NULL DEFAULT 0,
    failed_file_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    previewed_at TEXT,
    confirmed_at TEXT,
    confirmed_by TEXT NOT NULL DEFAULT '',
    confirmation_note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS import_files (
    import_file_id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES import_batches(batch_id),
    file_order INTEGER NOT NULL,
    file_name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    file_type TEXT NOT NULL,
    modified_time TEXT NOT NULL DEFAULT '',
    file_hash TEXT NOT NULL DEFAULT '',
    parse_status TEXT NOT NULL CHECK (
        parse_status IN ('SUCCESS', 'FAILED', 'PENDING_OCR')
    ),
    parsed_text TEXT NOT NULL DEFAULT '',
    parse_error TEXT NOT NULL DEFAULT '',
    UNIQUE(batch_id, file_path)
);

CREATE TABLE IF NOT EXISTS import_segments (
    import_segment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    import_file_id INTEGER NOT NULL REFERENCES import_files(import_file_id),
    segment_order INTEGER NOT NULL,
    segment_title TEXT NOT NULL DEFAULT '',
    detected_account_label TEXT NOT NULL DEFAULT '',
    matched_account_id INTEGER,
    matched_account_label TEXT NOT NULL DEFAULT '',
    match_method TEXT NOT NULL DEFAULT '',
    confidence_score REAL NOT NULL DEFAULT 0 CHECK (
        confidence_score >= 0 AND confidence_score <= 1
    ),
    confidence_label TEXT NOT NULL CHECK (
        confidence_label IN ('高', '中', '低')
    ),
    content_types_json TEXT NOT NULL DEFAULT '[]',
    parsed_payload_json TEXT NOT NULL DEFAULT '{}',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    raw_segment_text TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        decision IN ('PENDING', 'INCLUDE', 'SKIP')
    ),
    decision_note TEXT NOT NULL DEFAULT '',
    UNIQUE(import_file_id, segment_order)
);

CREATE TABLE IF NOT EXISTS import_confirmations (
    confirmation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES import_batches(batch_id),
    import_segment_id INTEGER NOT NULL REFERENCES import_segments(import_segment_id),
    account_id INTEGER,
    snapshot_id INTEGER,
    personal_document_id INTEGER,
    action TEXT NOT NULL CHECK (
        action IN ('SNAPSHOT_CREATED', 'REFERENCE_IMPORTED', 'SKIPPED', 'BLOCKED')
    ),
    confirmed_sections TEXT NOT NULL DEFAULT '',
    confirmation_note TEXT NOT NULL DEFAULT '',
    confirmed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(batch_id, import_segment_id)
);

CREATE TABLE IF NOT EXISTS import_conflicts (
    conflict_id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES import_batches(batch_id),
    account_id INTEGER NOT NULL,
    account_label TEXT NOT NULL DEFAULT '',
    section_name TEXT NOT NULL,
    entity_key TEXT NOT NULL DEFAULT '',
    field_name TEXT NOT NULL,
    source_a_segment_id INTEGER NOT NULL REFERENCES import_segments(import_segment_id),
    source_a_value_json TEXT NOT NULL,
    source_b_segment_id INTEGER NOT NULL REFERENCES import_segments(import_segment_id),
    source_b_value_json TEXT NOT NULL,
    resolution_status TEXT NOT NULL DEFAULT 'UNRESOLVED' CHECK (
        resolution_status IN ('UNRESOLVED', 'USE_LATEST', 'USE_SOURCE', 'MANUAL')
    ),
    selected_source_segment_id INTEGER,
    resolved_value_json TEXT NOT NULL DEFAULT '',
    resolution_note TEXT NOT NULL DEFAULT '',
    resolved_at TEXT,
    UNIQUE(batch_id, account_id, section_name, entity_key, field_name,
           source_a_segment_id, source_b_segment_id)
);

CREATE INDEX IF NOT EXISTS idx_import_batches_group
    ON import_batches(group_id, batch_id DESC);
CREATE INDEX IF NOT EXISTS idx_import_files_batch
    ON import_files(batch_id, file_order);
CREATE INDEX IF NOT EXISTS idx_import_segments_file
    ON import_segments(import_file_id, segment_order);
CREATE INDEX IF NOT EXISTS idx_import_segments_account
    ON import_segments(matched_account_id, decision);
CREATE INDEX IF NOT EXISTS idx_import_confirmations_batch
    ON import_confirmations(batch_id, confirmation_id);
CREATE INDEX IF NOT EXISTS idx_import_conflicts_batch
    ON import_conflicts(batch_id, resolution_status, conflict_id);

CREATE TRIGGER IF NOT EXISTS prevent_import_batch_delete
BEFORE DELETE ON import_batches
BEGIN
    SELECT RAISE(ABORT, '批量导入审计记录不可删除');
END;

CREATE TRIGGER IF NOT EXISTS prevent_import_file_delete
BEFORE DELETE ON import_files
BEGIN
    SELECT RAISE(ABORT, '批量导入文件记录不可删除');
END;

CREATE TRIGGER IF NOT EXISTS prevent_import_segment_delete
BEFORE DELETE ON import_segments
BEGIN
    SELECT RAISE(ABORT, '批量导入解析记录不可删除');
END;

CREATE TRIGGER IF NOT EXISTS prevent_import_confirmation_delete
BEFORE DELETE ON import_confirmations
BEGIN
    SELECT RAISE(ABORT, '批量导入确认记录不可删除');
END;

CREATE TRIGGER IF NOT EXISTS prevent_confirmed_conflict_delete
BEFORE DELETE ON import_conflicts
WHEN (SELECT status FROM import_batches WHERE batch_id = OLD.batch_id) != 'PREVIEW_READY'
BEGIN
    SELECT RAISE(ABORT, '已确认批次的冲突记录不可删除');
END;
"""


def connect_batch_import_database(database_path: Path) -> sqlite3.Connection:
    database_path = Path(database_path).resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(
        database_path, timeout=10, factory=ManagedImportConnection
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def initialize_batch_import_database(database_path: Path) -> Path:
    database_path = Path(database_path).resolve()
    with connect_batch_import_database(database_path) as connection:
        connection.executescript(SCHEMA_SQL)
        batch_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(import_batches)").fetchall()
        }
        if "import_mode" not in batch_columns:
            connection.execute(
                "ALTER TABLE import_batches ADD COLUMN import_mode TEXT NOT NULL DEFAULT 'EXISTING_UPDATE'"
            )
        if "proposed_server_name" not in batch_columns:
            connection.execute(
                "ALTER TABLE import_batches ADD COLUMN proposed_server_name TEXT NOT NULL DEFAULT ''"
            )
        if "proposed_account_count" not in batch_columns:
            connection.execute(
                "ALTER TABLE import_batches ADD COLUMN proposed_account_count INTEGER NOT NULL DEFAULT 0"
            )
        row = connection.execute(
            "SELECT value FROM import_meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is None:
            connection.execute(
                "INSERT INTO import_meta(key, value) VALUES('schema_version', ?)",
                (str(BATCH_IMPORT_SCHEMA_VERSION),),
            )
        elif int(row["value"]) > BATCH_IMPORT_SCHEMA_VERSION:
            raise RuntimeError(
                "批量导入数据库版本不兼容："
                f"当前={row['value']}，程序={BATCH_IMPORT_SCHEMA_VERSION}"
            )
        elif int(row["value"]) < BATCH_IMPORT_SCHEMA_VERSION:
            connection.execute(
                "UPDATE import_meta SET value = ? WHERE key = 'schema_version'",
                (str(BATCH_IMPORT_SCHEMA_VERSION),),
            )
    return database_path
