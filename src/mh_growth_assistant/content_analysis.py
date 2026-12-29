from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Mapping, Sequence


CONTENT_ANALYSIS_DATABASE = "梦幻账号成长投资助手_资料分析库.sqlite3"
VALID_STATUSES = {"duplicate", "merged", "version", "conflict"}


class ManagedContentConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def _connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path, factory=ManagedContentConnection)
    connection.row_factory = sqlite3.Row
    return connection


SCHEMA = r"""
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS content_analysis_records (
    analysis_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_reference TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL,
    object_type TEXT NOT NULL,
    object_key TEXT NOT NULL,
    source_reference TEXT NOT NULL DEFAULT '',
    source_file_name TEXT NOT NULL DEFAULT '',
    source_file_path TEXT NOT NULL DEFAULT '',
    source_time TEXT NOT NULL DEFAULT '',
    snapshot_id INTEGER,
    raw_fingerprint TEXT NOT NULL,
    content_fingerprint TEXT NOT NULL,
    normalized_payload_json TEXT NOT NULL,
    similarity REAL NOT NULL DEFAULT 0 CHECK (similarity >= 0 AND similarity <= 1),
    status TEXT NOT NULL CHECK (status IN ('duplicate', 'merged', 'version', 'conflict')),
    master_record_id INTEGER REFERENCES content_analysis_records(analysis_record_id),
    is_confirmed INTEGER NOT NULL DEFAULT 0 CHECK (is_confirmed IN (0, 1)),
    is_current INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_content_analysis_object
ON content_analysis_records(scope, object_type, object_key, analysis_record_id);
CREATE INDEX IF NOT EXISTS idx_content_analysis_fingerprint
ON content_analysis_records(content_fingerprint, analysis_record_id);
CREATE INDEX IF NOT EXISTS idx_content_analysis_batch
ON content_analysis_records(batch_reference, status);
CREATE INDEX IF NOT EXISTS idx_content_analysis_source
ON content_analysis_records(scope, source_reference, content_fingerprint);

CREATE TRIGGER IF NOT EXISTS prevent_content_analysis_delete
BEFORE DELETE ON content_analysis_records
BEGIN
    SELECT RAISE(ABORT, '资料分析历史不可删除');
END;
"""


def _canonical(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _canonical(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
            if item not in (None, "", [], {})
        }
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        normalized = [_canonical(item) for item in value]
        if all(isinstance(item, Mapping) for item in normalized):
            return sorted(normalized, key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True))
        return normalized
    if isinstance(value, str):
        return " ".join(value.replace("\r", "\n").split()).casefold()
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(_canonical(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def content_fingerprint(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def raw_fingerprint(value: Any) -> str:
    if isinstance(value, bytes):
        material = value
    elif isinstance(value, str):
        material = value.encode("utf-8")
    else:
        material = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _compatible(left: Any, right: Any) -> bool:
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        shared = set(left) & set(right)
        return all(_compatible(left[key], right[key]) for key in shared)
    if isinstance(left, list) and isinstance(right, list):
        return left == right
    return left == right


def initialize_content_analysis_database(path: Path) -> Path:
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _connect(path) as connection:
        connection.executescript(SCHEMA)
        connection.execute(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('schema_version', '1')"
        )
    return path


@dataclass(frozen=True, slots=True)
class AnalysisDecision:
    analysis_record_id: int
    status: str
    master_record_id: int | None
    similarity: float
    source_count: int


class ContentAnalysisRepository:
    """Append-only provenance analysis; never mutates source or domain data."""

    def __init__(self, database_path: Path):
        self.database_path = initialize_content_analysis_database(database_path)

    def analyze(
        self,
        *,
        scope: str,
        object_type: str,
        object_key: str,
        payload: Any,
        raw_content: Any = "",
        source_reference: str = "",
        source_file_name: str = "",
        source_file_path: str = "",
        source_time: str = "",
        snapshot_id: int | None = None,
        batch_reference: str = "",
        is_confirmed: bool = False,
    ) -> AnalysisDecision:
        scope = str(scope or "资料").strip()
        object_type = str(object_type or "unknown").strip()
        object_key = str(object_key or content_fingerprint(payload)).strip()
        normalized_json = canonical_json(payload)
        semantic_hash = hashlib.sha256(normalized_json.encode("utf-8")).hexdigest()
        raw_hash = raw_fingerprint(raw_content if raw_content not in (None, "") else payload)

        with _connect(self.database_path) as connection:
            exact = connection.execute(
                """
                SELECT * FROM content_analysis_records
                WHERE content_fingerprint = ?
                  AND scope = ?
                ORDER BY analysis_record_id LIMIT 1
                """,
                (semantic_hash, scope),
            ).fetchone()
            comparable = connection.execute(
                """
                SELECT * FROM content_analysis_records
                WHERE scope = ? AND object_type = ? AND object_key = ?
                ORDER BY analysis_record_id DESC LIMIT 1
                """,
                (scope, object_type, object_key),
            ).fetchone()

            master_id: int | None = None
            similarity = 1.0 if exact is not None else 0.0
            if exact is not None:
                master_id = int(exact["master_record_id"] or exact["analysis_record_id"])
                status = "duplicate" if exact["raw_fingerprint"] == raw_hash else "merged"
            elif comparable is None:
                status = "merged"
            else:
                master_id = int(comparable["master_record_id"] or comparable["analysis_record_id"])
                previous_payload = json.loads(str(comparable["normalized_payload_json"]))
                incoming_payload = json.loads(normalized_json)
                compatible = _compatible(previous_payload, incoming_payload)
                if compatible:
                    similarity = 1.0
                else:
                    previous_text = str(comparable["normalized_payload_json"])
                    left = (
                        previous_text
                        if len(previous_text) <= 20000
                        else previous_text[:10000] + previous_text[-10000:]
                    )
                    right = (
                        normalized_json
                        if len(normalized_json) <= 20000
                        else normalized_json[:10000] + normalized_json[-10000:]
                    )
                    similarity = SequenceMatcher(None, left, right).ratio()
                has_chronology = bool(
                    snapshot_id is not None
                    or (comparable["snapshot_id"] is not None and bool(source_time))
                    or (
                        (is_confirmed or bool(comparable["is_confirmed"]))
                        and source_time and comparable["source_time"]
                        and source_time != comparable["source_time"]
                    )
                )
                status = "merged" if compatible else ("version" if has_chronology else "conflict")

            if status in {"version", "merged"} and is_confirmed:
                connection.execute(
                    """
                    UPDATE content_analysis_records SET is_current = 0
                    WHERE scope = ? AND object_type = ? AND object_key = ?
                    """,
                    (scope, object_type, object_key),
                )
            cursor = connection.execute(
                """
                INSERT INTO content_analysis_records(
                    batch_reference, scope, object_type, object_key,
                    source_reference, source_file_name, source_file_path, source_time,
                    snapshot_id, raw_fingerprint, content_fingerprint,
                    normalized_payload_json, similarity, status, master_record_id,
                    is_confirmed, is_current
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_reference, scope, object_type, object_key,
                    source_reference, source_file_name, source_file_path, source_time,
                    snapshot_id, raw_hash, semantic_hash, normalized_json, similarity,
                    status, master_id, int(is_confirmed),
                    int(is_confirmed and status in {"version", "merged"}),
                ),
            )
            record_id = int(cursor.lastrowid)
            if master_id is None:
                master_id = record_id
                connection.execute(
                    "UPDATE content_analysis_records SET master_record_id = ? WHERE analysis_record_id = ?",
                    (master_id, record_id),
                )
            source_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM content_analysis_records WHERE master_record_id = ?",
                    (master_id,),
                ).fetchone()[0]
            )
        return AnalysisDecision(record_id, status, master_id, similarity, source_count)

    def has_source(
        self, *, scope: str, source_reference: str, payload: Any | None = None
    ) -> bool:
        sql = (
            "SELECT 1 FROM content_analysis_records "
            "WHERE scope = ? AND source_reference = ?"
        )
        parameters: list[Any] = [str(scope), str(source_reference)]
        if payload is not None:
            sql += " AND content_fingerprint = ?"
            parameters.append(content_fingerprint(payload))
        sql += " LIMIT 1"
        with _connect(self.database_path) as connection:
            return connection.execute(sql, parameters).fetchone() is not None

    def report(self, batch_reference: str) -> dict[str, Any]:
        with _connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT status, COUNT(*) AS amount
                FROM content_analysis_records
                WHERE batch_reference = ?
                  AND NOT (status = 'merged' AND master_record_id = analysis_record_id)
                GROUP BY status
                """,
                (str(batch_reference),),
            ).fetchall()
            details = connection.execute(
                """
                SELECT * FROM content_analysis_records
                WHERE batch_reference = ? ORDER BY analysis_record_id
                """,
                (str(batch_reference),),
            ).fetchall()
        counts = {status: 0 for status in VALID_STATUSES}
        counts.update({str(row["status"]): int(row["amount"]) for row in rows})
        return {
            "batch_reference": str(batch_reference),
            "counts": counts,
            "total": sum(counts.values()),
            "waiting_confirmation": counts["conflict"],
            "records": [dict(row) for row in details],
        }

    def source_summary(self, content_hash: str) -> dict[str, Any]:
        with _connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT source_reference, source_file_name, source_file_path, status
                FROM content_analysis_records WHERE content_fingerprint = ?
                ORDER BY analysis_record_id
                """,
                (str(content_hash),),
            ).fetchall()
        return {
            "source_count": len(rows),
            "sources": [dict(row) for row in rows],
        }

    def counts(self) -> dict[str, int]:
        with _connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT status, COUNT(*) FROM content_analysis_records
                WHERE NOT (status = 'merged' AND master_record_id = analysis_record_id)
                GROUP BY status
                """
            ).fetchall()
        result = {status: 0 for status in VALID_STATUSES}
        result.update({str(status): int(amount) for status, amount in rows})
        return result
