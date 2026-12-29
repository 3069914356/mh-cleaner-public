from __future__ import annotations

import sqlite3
from pathlib import Path

from .database import ManagedConnection


KNOWLEDGE_SCHEMA_VERSION = 3
KNOWLEDGE_SCHEMA_MIN_MIGRATABLE_VERSION = 1
KNOWLEDGE_SCHEMA_SUPPORTED_VERSIONS = (1, 2, 3)

KNOWLEDGE_SCHEMA_V3_REQUIRED_OBJECTS = (
    "model_design_documents",
    "model_design_document_categories",
    "model_design_rule_references",
    "model_design_fts",
    "model_design_index",
)

CATEGORY_NAMES = (
    "五开攻略",
    "副本任务",
    "日常活动",
    "装备提升",
    "宝宝提升",
    "修炼技能",
    "赚钱资源",
    "账号保值",
    "其他",
)

SOURCE_TYPES = (
    "游戏攻略",
    "玩家攻略",
    "AI历史方案",
    "用户笔记",
    "账号资料",
)

PERSONAL_CONTENT_TYPES = (
    "账号详情资料",
    "历史AI分析方案",
    "用户个人备注",
)


SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS knowledge_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_documents (
    knowledge_id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL UNIQUE,
    file_name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    original_file_path TEXT NOT NULL DEFAULT '',
    file_type TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL CHECK (category IN (
        '五开攻略', '副本任务', '日常活动', '装备提升', '宝宝提升',
        '修炼技能', '赚钱资源', '账号保值', '其他'
    )),
    tags TEXT NOT NULL DEFAULT '',
    content_summary TEXT NOT NULL DEFAULT '',
    source_info TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT '游戏攻略' CHECK (source_type IN (
        '游戏攻略', '玩家攻略', 'AI历史方案', '用户笔记', '账号资料'
    )),
    source_modified_time TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    content_chars INTEGER NOT NULL DEFAULT 0 CHECK (content_chars >= 0),
    content_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    indexed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
    document_id UNINDEXED,
    file_name,
    category,
    tags,
    content,
    tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS knowledge_documents_ai
AFTER INSERT ON knowledge_documents BEGIN
    INSERT INTO knowledge_fts(rowid, document_id, file_name, category, tags, content)
    VALUES (new.knowledge_id, new.document_id, new.file_name, new.category, new.tags, new.content);
END;

CREATE TRIGGER IF NOT EXISTS knowledge_documents_ad
AFTER DELETE ON knowledge_documents BEGIN
    DELETE FROM knowledge_fts WHERE rowid = old.knowledge_id;
END;

CREATE TRIGGER IF NOT EXISTS knowledge_documents_au
AFTER UPDATE ON knowledge_documents BEGIN
    DELETE FROM knowledge_fts WHERE rowid = old.knowledge_id;
    INSERT INTO knowledge_fts(rowid, document_id, file_name, category, tags, content)
    VALUES (new.knowledge_id, new.document_id, new.file_name, new.category, new.tags, new.content);
END;

CREATE TABLE IF NOT EXISTS personal_documents (
    personal_document_id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_key TEXT NOT NULL,
    version_no INTEGER NOT NULL CHECK (version_no >= 1),
    is_latest INTEGER NOT NULL DEFAULT 1 CHECK (is_latest IN (0, 1)),
    file_name TEXT NOT NULL,
    file_path TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    content_type TEXT NOT NULL CHECK (content_type IN (
        '账号详情资料', '历史AI分析方案', '用户个人备注'
    )),
    source_type TEXT NOT NULL CHECK (source_type IN (
        '游戏攻略', '玩家攻略', 'AI历史方案', '用户笔记', '账号资料'
    )),
    linked_group_id INTEGER,
    linked_account_id INTEGER,
    linked_account_label TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    content_summary TEXT NOT NULL DEFAULT '',
    source_file_type TEXT NOT NULL DEFAULT '',
    source_modified_time TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    content_chars INTEGER NOT NULL DEFAULT 0 CHECK (content_chars >= 0),
    content_hash TEXT NOT NULL,
    reference_role TEXT NOT NULL CHECK (reference_role IN (
        'SECONDARY_EVIDENCE', 'REFERENCE_ONLY'
    )),
    UNIQUE (document_key, version_no)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_personal_one_latest
    ON personal_documents(document_key) WHERE is_latest = 1;
CREATE INDEX IF NOT EXISTS idx_personal_account_latest
    ON personal_documents(linked_account_id, is_latest, imported_at DESC);
CREATE INDEX IF NOT EXISTS idx_personal_source_type
    ON personal_documents(source_type, is_latest, imported_at DESC);

CREATE TABLE IF NOT EXISTS personal_document_sources (
    personal_source_id INTEGER PRIMARY KEY AUTOINCREMENT,
    personal_document_id INTEGER NOT NULL
        REFERENCES personal_documents(personal_document_id) ON DELETE CASCADE,
    source_file_name TEXT NOT NULL DEFAULT '',
    source_file_path TEXT NOT NULL DEFAULT '',
    source_label TEXT NOT NULL DEFAULT '',
    source_file_type TEXT NOT NULL DEFAULT '',
    source_modified_time TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(personal_document_id, source_file_path, content_hash)
);
CREATE INDEX IF NOT EXISTS idx_personal_document_sources_document
    ON personal_document_sources(personal_document_id, recorded_at DESC);

CREATE VIRTUAL TABLE IF NOT EXISTS personal_fts USING fts5(
    document_key UNINDEXED,
    file_name,
    source_type,
    content_type,
    tags,
    content,
    tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS personal_documents_ai
AFTER INSERT ON personal_documents BEGIN
    INSERT INTO personal_fts(
        rowid, document_key, file_name, source_type, content_type, tags, content
    ) VALUES (
        new.personal_document_id, new.document_key, new.file_name,
        new.source_type, new.content_type, new.tags, new.content
    );
END;

CREATE TRIGGER IF NOT EXISTS personal_documents_ad
AFTER DELETE ON personal_documents BEGIN
    DELETE FROM personal_fts WHERE rowid = old.personal_document_id;
END;

CREATE TRIGGER IF NOT EXISTS personal_documents_au
AFTER UPDATE ON personal_documents BEGIN
    DELETE FROM personal_fts WHERE rowid = old.personal_document_id;
    INSERT INTO personal_fts(
        rowid, document_key, file_name, source_type, content_type, tags, content
    ) VALUES (
        new.personal_document_id, new.document_key, new.file_name,
        new.source_type, new.content_type, new.tags, new.content
    );
END;

CREATE INDEX IF NOT EXISTS idx_knowledge_category
    ON knowledge_documents(category, is_active, file_name);
CREATE INDEX IF NOT EXISTS idx_knowledge_source_type
    ON knowledge_documents(source_type, is_active, file_name);

CREATE TABLE IF NOT EXISTS model_design_documents (
    model_design_id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL UNIQUE,
    document_name TEXT NOT NULL,
    display_title TEXT NOT NULL,
    primary_category TEXT NOT NULL CHECK (primary_category IN (
        '账号价值模型', '召唤兽投资模型', '装备投资模型',
        '召唤兽技能价值模型', '五开效率模型', 'AI主动成长管理模型',
        '用户行为画像模型'
    )),
    version TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '马维斯分析模型文档',
    author_source TEXT NOT NULL DEFAULT '马维斯整理',
    source_type TEXT NOT NULL DEFAULT 'AI_MODEL_DESIGN'
        CHECK (source_type = 'AI_MODEL_DESIGN'),
    status TEXT NOT NULL DEFAULT 'approved_reference'
        CHECK (status IN ('approved_reference', 'superseded_reference')),
    created_time TEXT NOT NULL,
    related_module TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT '',
    original_file_path TEXT NOT NULL,
    archived_file_path TEXT NOT NULL,
    file_sha256 TEXT NOT NULL,
    content TEXT NOT NULL,
    content_chars INTEGER NOT NULL CHECK (content_chars >= 0),
    content_hash TEXT NOT NULL,
    structure_json TEXT NOT NULL DEFAULT '{}',
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(file_sha256, version)
);

CREATE TABLE IF NOT EXISTS model_design_document_categories (
    model_design_id INTEGER NOT NULL
        REFERENCES model_design_documents(model_design_id) ON DELETE RESTRICT,
    category TEXT NOT NULL CHECK (category IN (
        '账号价值模型', '召唤兽投资模型', '装备投资模型',
        '召唤兽技能价值模型', '五开效率模型', 'AI主动成长管理模型',
        '用户行为画像模型'
    )),
    PRIMARY KEY(model_design_id, category)
);

CREATE TABLE IF NOT EXISTS model_design_rule_references (
    model_rule_reference_id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_design_id INTEGER NOT NULL
        REFERENCES model_design_documents(model_design_id) ON DELETE RESTRICT,
    document_id TEXT NOT NULL,
    related_module TEXT NOT NULL,
    rule_type TEXT NOT NULL CHECK (rule_type IN (
        'DESIGN_GUIDANCE', 'WEIGHT_REFERENCE', 'THRESHOLD_REFERENCE',
        'PROCESS_RULE', 'DATA_REFERENCE'
    )),
    rule_key TEXT NOT NULL,
    rule_text TEXT NOT NULL,
    source_section TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'APPROVED_REFERENCE'
        CHECK (status = 'APPROVED_REFERENCE'),
    executable INTEGER NOT NULL DEFAULT 0 CHECK (executable = 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(model_design_id, rule_key, rule_text)
);

CREATE VIRTUAL TABLE IF NOT EXISTS model_design_fts USING fts5(
    document_id UNINDEXED,
    document_name,
    display_title,
    categories,
    related_module,
    content,
    tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS model_design_documents_ai
AFTER INSERT ON model_design_documents BEGIN
    INSERT INTO model_design_fts(
        rowid, document_id, document_name, display_title, categories,
        related_module, content
    ) VALUES (
        new.model_design_id, new.document_id, new.document_name, new.display_title,
        new.primary_category, new.related_module, new.content
    );
END;

CREATE TRIGGER IF NOT EXISTS model_design_document_categories_ai
AFTER INSERT ON model_design_document_categories BEGIN
    UPDATE model_design_fts
    SET categories=(
        SELECT group_concat(category, '、')
        FROM model_design_document_categories
        WHERE model_design_id=new.model_design_id
    )
    WHERE rowid=new.model_design_id;
END;

CREATE TRIGGER IF NOT EXISTS model_design_documents_no_update
BEFORE UPDATE ON model_design_documents BEGIN
    SELECT RAISE(ABORT, 'AI模型原始设计归档不可覆盖，请导入新版本');
END;

CREATE TRIGGER IF NOT EXISTS model_design_documents_no_delete
BEFORE DELETE ON model_design_documents BEGIN
    SELECT RAISE(ABORT, 'AI模型原始设计归档不可删除');
END;

CREATE TRIGGER IF NOT EXISTS model_design_rule_references_no_update
BEFORE UPDATE ON model_design_rule_references BEGIN
    SELECT RAISE(ABORT, 'AI模型规则引用不可覆盖，请新增版本');
END;

CREATE TRIGGER IF NOT EXISTS model_design_rule_references_no_delete
BEFORE DELETE ON model_design_rule_references BEGIN
    SELECT RAISE(ABORT, 'AI模型规则引用不可删除');
END;

CREATE VIEW IF NOT EXISTS model_design_index AS
SELECT
    d.document_id,
    d.document_name,
    group_concat(c.category, '、') AS category,
    d.version,
    d.source,
    d.created_time,
    d.related_module
FROM model_design_documents d
JOIN model_design_document_categories c
  ON c.model_design_id = d.model_design_id
GROUP BY
    d.model_design_id, d.document_id, d.document_name, d.version,
    d.source, d.created_time, d.related_module;

CREATE INDEX IF NOT EXISTS idx_model_design_category
    ON model_design_document_categories(category, model_design_id);
CREATE INDEX IF NOT EXISTS idx_model_design_rule_module
    ON model_design_rule_references(related_module, rule_type, model_design_id);
"""


def connect_knowledge_database(database_path: Path) -> sqlite3.Connection:
    database_path = Path(database_path).resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10, factory=ManagedConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def _verify_schema_v3_objects(connection: sqlite3.Connection) -> None:
    rows = connection.execute(
        "SELECT name FROM sqlite_master WHERE name IN ({})".format(
            ",".join("?" for _ in KNOWLEDGE_SCHEMA_V3_REQUIRED_OBJECTS)
        ),
        KNOWLEDGE_SCHEMA_V3_REQUIRED_OBJECTS,
    ).fetchall()
    existing = {str(row[0]) for row in rows}
    missing = [name for name in KNOWLEDGE_SCHEMA_V3_REQUIRED_OBJECTS if name not in existing]
    if missing:
        raise RuntimeError(
            "知识库schema 3结构不完整，缺少：" + "、".join(missing)
        )


def _migrate_knowledge_schema(connection: sqlite3.Connection, current: int) -> None:
    if current not in (1, 2):
        raise RuntimeError(
            "知识库数据库版本无法自动升级："
            f"当前 {current}，程序 {KNOWLEDGE_SCHEMA_VERSION}"
        )
    # SCHEMA_SQL is additive and has already created the version-3 model-design
    # archive, category, rule-reference, index and FTS objects.  Verify those
    # physical objects before advancing metadata; this is a real migration,
    # not a version-number-only bypass.
    _verify_schema_v3_objects(connection)
    connection.execute(
        "UPDATE knowledge_meta SET value=? WHERE key='schema_version'",
        (str(KNOWLEDGE_SCHEMA_VERSION),),
    )


def initialize_knowledge_database(database_path: Path) -> Path:
    database_path = Path(database_path).resolve()
    with connect_knowledge_database(database_path) as connection:
        connection.executescript(SCHEMA_SQL)
        row = connection.execute(
            "SELECT value FROM knowledge_meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is None:
            connection.execute(
                "INSERT INTO knowledge_meta(key, value) VALUES('schema_version', ?)",
                (str(KNOWLEDGE_SCHEMA_VERSION),),
            )
        elif int(row["value"]) < KNOWLEDGE_SCHEMA_VERSION:
            current = int(row["value"])
            _migrate_knowledge_schema(connection, current)
        elif int(row["value"]) > KNOWLEDGE_SCHEMA_VERSION:
            raise RuntimeError(
                "知识库数据库版本不兼容："
                f"当前 {row['value']}，程序 {KNOWLEDGE_SCHEMA_VERSION}"
            )
        _verify_schema_v3_objects(connection)
    return database_path
