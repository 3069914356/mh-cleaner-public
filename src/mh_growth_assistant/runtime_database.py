from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Mapping, Sequence

from .asset_classification import LIQUIDITY_CLASSES, classify_asset_liquidity


RUNTIME_SCHEMA_VERSION = 11
RUNTIME_DATABASE = "梦幻账号成长投资助手_实时知识库.sqlite3"


SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS runtime_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_runs (
    sync_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    root_path TEXT NOT NULL,
    trigger_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('RUNNING', 'COMPLETED', 'FAILED')),
    scanned_files INTEGER NOT NULL DEFAULT 0,
    changed_files INTEGER NOT NULL DEFAULT 0,
    unchanged_files INTEGER NOT NULL DEFAULT 0,
    duplicate_files INTEGER NOT NULL DEFAULT 0,
    snapshots_created INTEGER NOT NULL DEFAULT 0,
    price_records_created INTEGER NOT NULL DEFAULT 0,
    conflicts_found INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL DEFAULT '{}',
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS sync_sources (
    sync_source_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_path TEXT NOT NULL UNIQUE,
    relative_path TEXT NOT NULL DEFAULT '',
    source_kind TEXT NOT NULL,
    file_type TEXT NOT NULL DEFAULT '',
    current_sha256 TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    modified_ns INTEGER NOT NULL DEFAULT 0,
    current_version_no INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE', 'MISSING', 'ERROR')),
    last_error TEXT NOT NULL DEFAULT '',
    first_seen_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_seen_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_synced_at TEXT
);

CREATE TABLE IF NOT EXISTS sync_versions (
    sync_version_id INTEGER PRIMARY KEY AUTOINCREMENT,
    sync_source_id INTEGER NOT NULL REFERENCES sync_sources(sync_source_id) ON DELETE CASCADE,
    sync_run_id INTEGER REFERENCES sync_runs(sync_run_id) ON DELETE SET NULL,
    version_no INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    source_modified_time TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    version_status TEXT NOT NULL CHECK (
        version_status IN ('CURRENT', 'HISTORICAL', 'DUPLICATE', 'CONFLICT', 'FAILED')
    ),
    snapshot_ids_json TEXT NOT NULL DEFAULT '[]',
    price_record_ids_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(sync_source_id, version_no)
);

CREATE INDEX IF NOT EXISTS idx_sync_versions_current
    ON sync_versions(sync_source_id, version_status, version_no DESC);

CREATE TABLE IF NOT EXISTS sync_conflicts (
    sync_conflict_id INTEGER PRIMARY KEY AUTOINCREMENT,
    sync_run_id INTEGER REFERENCES sync_runs(sync_run_id) ON DELETE SET NULL,
    sync_source_id INTEGER REFERENCES sync_sources(sync_source_id) ON DELETE SET NULL,
    account_id INTEGER,
    conflict_type TEXT NOT NULL,
    field_path TEXT NOT NULL DEFAULT '',
    current_value_json TEXT NOT NULL DEFAULT 'null',
    incoming_value_json TEXT NOT NULL DEFAULT 'null',
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'RESOLVED_CURRENT', 'RESOLVED_INCOMING', 'RESOLVED_MANUAL')
    ),
    resolution_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS team_assets (
    team_asset_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    asset_type TEXT NOT NULL,
    item_name TEXT NOT NULL,
    slot TEXT NOT NULL DEFAULT '',
    item_level INTEGER,
    attributes_json TEXT NOT NULL DEFAULT '{}',
    source_account_id INTEGER,
    source_snapshot_id INTEGER,
    current_account_id INTEGER,
    recommended_account_id INTEGER,
    status TEXT NOT NULL CHECK (
        status IN ('CURRENT_USE', 'IDLE', 'RECOMMENDED', 'SELL', 'SOLD')
    ),
    game_coin_cost_wan REAL,
    estimated_sale_value_wan REAL,
    liquidity_class TEXT NOT NULL DEFAULT 'RESERVE' CHECK (
        liquidity_class IN ('LIQUID', 'RESERVE', 'CONSUMABLE')
    ),
    rule_status TEXT NOT NULL DEFAULT 'UNKNOWN',
    rule_evidence_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    source_key TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_team_assets_group_status
    ON team_assets(group_id, status, asset_type);
CREATE UNIQUE INDEX IF NOT EXISTS idx_team_assets_source_key
    ON team_assets(source_key) WHERE source_key <> '';

CREATE TABLE IF NOT EXISTS asset_events (
    asset_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_asset_id INTEGER NOT NULL REFERENCES team_assets(team_asset_id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    from_status TEXT NOT NULL DEFAULT '',
    to_status TEXT NOT NULL DEFAULT '',
    from_account_id INTEGER,
    to_account_id INTEGER,
    snapshot_id INTEGER,
    source TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS web_sources (
    web_source_id INTEGER PRIMARY KEY AUTOINCREMENT,
    requested_url TEXT NOT NULL,
    final_url TEXT NOT NULL,
    origin_url TEXT NOT NULL DEFAULT '',
    parent_url TEXT NOT NULL DEFAULT '',
    site_name TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    content_hash TEXT NOT NULL,
    content_text TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    http_status INTEGER,
    status TEXT NOT NULL DEFAULT 'FETCHED' CHECK (status IN ('FETCHED', 'FAILED')),
    error_text TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_web_sources_url
    ON web_sources(requested_url, fetched_at DESC);

CREATE TABLE IF NOT EXISTS knowledge_candidates (
    knowledge_candidate_id INTEGER PRIMARY KEY AUTOINCREMENT,
    candidate_kind TEXT NOT NULL CHECK (candidate_kind IN ('RULE', 'GUIDE', 'PUBLIC')),
    target_library TEXT NOT NULL CHECK (target_library IN ('GAME_RULE', 'GUIDE', 'PUBLIC')),
    fingerprint TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    structured_payload_json TEXT NOT NULL DEFAULT '{}',
    source_type TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    ai_retrieval_summary TEXT NOT NULL DEFAULT '',
    source_trust_level TEXT NOT NULL DEFAULT 'C' CHECK (
        source_trust_level IN ('S', 'A', 'B', 'C')
    ),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'OBSOLETE')
    ),
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    conflict_count INTEGER NOT NULL DEFAULT 0,
    review_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    reviewed_at TEXT
);

-- Extended candidate lifecycle is kept outside the legacy CHECK constraint so
-- old databases remain compatible and no candidate row needs to be rebuilt.
CREATE TABLE IF NOT EXISTS knowledge_candidate_management (
    knowledge_candidate_id INTEGER PRIMARY KEY
        REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE CASCADE,
    management_state TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (
        management_state IN ('ACTIVE', 'DELETED', 'MIGRATED', 'MERGED_PREVIEW')
    ),
    deleted_at TEXT,
    delete_reason TEXT NOT NULL DEFAULT '',
    operated_by TEXT NOT NULL DEFAULT '',
    merged_into_candidate_id INTEGER
        REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS knowledge_candidate_management_events (
    management_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    knowledge_candidate_id INTEGER NOT NULL
        REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    from_state TEXT NOT NULL DEFAULT '',
    to_state TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    operated_by TEXT NOT NULL DEFAULT '',
    related_candidate_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS knowledge_ingestion_analyses (
    knowledge_analysis_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_path TEXT NOT NULL DEFAULT '',
    source_name TEXT NOT NULL DEFAULT '',
    source_modified_at TEXT NOT NULL DEFAULT '',
    source_trust_level TEXT NOT NULL DEFAULT 'C' CHECK (
        source_trust_level IN ('S', 'A', 'B', 'C')
    ),
    content_hash TEXT NOT NULL,
    detected_type TEXT NOT NULL,
    destination TEXT NOT NULL CHECK (
        destination IN ('ACCOUNT_FACT', 'GUIDE', 'GAME_RULE', 'EXPERIENCE', 'REFERENCE')
    ),
    category TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    ai_retrieval_summary TEXT NOT NULL DEFAULT '',
    knowledge_candidate_id INTEGER REFERENCES knowledge_candidates(knowledge_candidate_id),
    personal_document_id INTEGER,
    duplicate_of_id INTEGER REFERENCES knowledge_candidates(knowledge_candidate_id),
    conflict_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (
        status IN ('FACT_ROUTED', 'REFERENCE_ROUTED', 'CANDIDATE_CREATED', 'DUPLICATE', 'FAILED')
    ),
    error_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_knowledge_ingestion_created
    ON knowledge_ingestion_analyses(created_at DESC, destination, status);

CREATE TABLE IF NOT EXISTS knowledge_conflicts (
    knowledge_conflict_id INTEGER PRIMARY KEY AUTOINCREMENT,
    knowledge_candidate_id INTEGER NOT NULL
        REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE CASCADE,
    conflicting_candidate_id INTEGER NOT NULL
        REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE CASCADE,
    conflict_type TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'RESOLVED_KEEP_EXISTING', 'RESOLVED_KEEP_CANDIDATE', 'RESOLVED_MANUAL')
    ),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    resolved_at TEXT,
    UNIQUE(knowledge_candidate_id, conflicting_candidate_id, conflict_type)
);

CREATE TABLE IF NOT EXISTS knowledge_candidate_sources (
    candidate_source_id INTEGER PRIMARY KEY AUTOINCREMENT,
    knowledge_candidate_id INTEGER NOT NULL
        REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE CASCADE,
    web_source_id INTEGER REFERENCES web_sources(web_source_id) ON DELETE SET NULL,
    source_url TEXT NOT NULL DEFAULT '',
    source_name TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL DEFAULT '',
    UNIQUE(knowledge_candidate_id, source_url, content_hash)
);

CREATE TABLE IF NOT EXISTS website_resources (
    website_resource_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL,
    purpose TEXT NOT NULL DEFAULT '',
    trust_level TEXT NOT NULL CHECK (trust_level IN ('S', 'A', 'B', 'C')),
    status TEXT NOT NULL DEFAULT 'NORMAL' CHECK (
        status IN ('NORMAL', 'DISABLED', 'UNREACHABLE')
    ),
    favorite INTEGER NOT NULL DEFAULT 0 CHECK (favorite IN (0, 1)),
    user_added INTEGER NOT NULL DEFAULT 0 CHECK (user_added IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_website_resources_category
    ON website_resources(category, trust_level, name);

CREATE TABLE IF NOT EXISTS asset_allocation_decisions (
    asset_allocation_decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id TEXT NOT NULL,
    group_id INTEGER NOT NULL,
    source_account_id INTEGER,
    recommended_account_id INTEGER,
    recommendation TEXT NOT NULL CHECK (
        recommendation IN ('KEEP', 'TRANSFER', 'WAREHOUSE', 'SELL', 'INSUFFICIENT_DATA')
    ),
    candidate_comparisons_json TEXT NOT NULL DEFAULT '[]',
    price_evidence_json TEXT NOT NULL DEFAULT '[]',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    report_text TEXT NOT NULL DEFAULT '',
    user_choice TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        user_choice IN ('PENDING', 'ACCEPTED', 'REJECTED', 'SELL', 'WAREHOUSE')
    ),
    user_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    decided_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_asset_allocation_asset
    ON asset_allocation_decisions(asset_id, created_at DESC);

CREATE VIEW IF NOT EXISTS web_knowledge_candidates AS
SELECT
    k.knowledge_candidate_id AS web_knowledge_candidate_id,
    k.title,
    COALESCE(s.source_url, '') AS source_url,
    k.source_trust_level,
    COALESCE(s.published_at, '') AS published_at,
    COALESCE(s.fetched_at, k.created_at) AS fetched_at,
    k.category,
    k.summary,
    k.status,
    k.duplicate_count,
    k.review_note
FROM knowledge_candidates k
LEFT JOIN knowledge_candidate_sources s
    ON s.candidate_source_id = (
        SELECT MIN(s2.candidate_source_id)
        FROM knowledge_candidate_sources s2
        WHERE s2.knowledge_candidate_id = k.knowledge_candidate_id
    )
WHERE k.source_type = '网页读取';

CREATE TABLE IF NOT EXISTS web_capture_sessions (
    capture_id TEXT PRIMARY KEY,
    current_url TEXT NOT NULL,
    page_title TEXT NOT NULL DEFAULT '',
    source_name TEXT NOT NULL DEFAULT '',
    source_domain TEXT NOT NULL DEFAULT '',
    source_level TEXT NOT NULL DEFAULT 'C' CHECK (source_level IN ('S', 'A', 'B', 'C')),
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    captured_at TEXT NOT NULL DEFAULT '',
    completed_at TEXT NOT NULL DEFAULT '',
    capture_method TEXT NOT NULL,
    content_scope TEXT NOT NULL DEFAULT 'FULL',
    selected_region_json TEXT NOT NULL DEFAULT '{}',
    dom_node_json TEXT NOT NULL DEFAULT '{}',
    image_count INTEGER NOT NULL DEFAULT 0,
    text_count INTEGER NOT NULL DEFAULT 0,
    table_count INTEGER NOT NULL DEFAULT 0,
    screenshot_count INTEGER NOT NULL DEFAULT 0,
    final_status TEXT NOT NULL DEFAULT 'CREATED',
    error_text TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_web_capture_sessions_url
    ON web_capture_sessions(current_url, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_web_capture_sessions_status
    ON web_capture_sessions(final_status, started_at DESC);

CREATE TABLE IF NOT EXISTS web_capture_artifacts (
    capture_artifact_id INTEGER PRIMARY KEY AUTOINCREMENT,
    capture_id TEXT NOT NULL REFERENCES web_capture_sessions(capture_id) ON DELETE CASCADE,
    artifact_type TEXT NOT NULL,
    local_path TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL DEFAULT '',
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    sequence_no INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(capture_id, artifact_type, sequence_no, content_hash)
);

CREATE TABLE IF NOT EXISTS web_capture_images (
    image_id TEXT PRIMARY KEY,
    capture_id TEXT NOT NULL REFERENCES web_capture_sessions(capture_id) ON DELETE CASCADE,
    original_url TEXT NOT NULL DEFAULT '',
    local_path TEXT NOT NULL DEFAULT '',
    image_hash TEXT NOT NULL,
    knowledge_candidate_id INTEGER REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE SET NULL,
    caption TEXT NOT NULL DEFAULT '',
    context_text TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'TEMPORARY',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(capture_id, image_hash, original_url)
);

CREATE INDEX IF NOT EXISTS idx_web_capture_images_capture
    ON web_capture_images(capture_id, knowledge_candidate_id);

CREATE TABLE IF NOT EXISTS web_capture_items (
    capture_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    capture_id TEXT NOT NULL REFERENCES web_capture_sessions(capture_id) ON DELETE CASCADE,
    item_index INTEGER NOT NULL,
    title TEXT NOT NULL,
    knowledge_type TEXT NOT NULL DEFAULT 'GUIDE',
    category TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    original_text TEXT NOT NULL,
    structured_summary TEXT NOT NULL DEFAULT '',
    structured_payload_json TEXT NOT NULL DEFAULT '{}',
    content_hash TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'TEMPORARY',
    knowledge_candidate_id INTEGER REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE SET NULL,
    duplicate_of_candidate_id INTEGER REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE SET NULL,
    supersedes_candidate_id INTEGER REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(capture_id, item_index)
);

CREATE INDEX IF NOT EXISTS idx_web_capture_items_hash
    ON web_capture_items(content_hash, review_status);

-- A user reviews one complete document.  Sections/chunks/child entries are
-- internal retrieval structures and inherit the parent review decision.
CREATE TABLE IF NOT EXISTS knowledge_documents (
    document_id TEXT PRIMARY KEY,
    knowledge_candidate_id INTEGER UNIQUE
        REFERENCES knowledge_candidates(knowledge_candidate_id) ON DELETE SET NULL,
    capture_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    source_platform TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    publisher_name TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL DEFAULT '',
    captured_at TEXT NOT NULL DEFAULT '',
    source_trust_level TEXT NOT NULL DEFAULT 'C' CHECK (
        source_trust_level IN ('S', 'A', 'B', 'C')
    ),
    category TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    full_text TEXT NOT NULL,
    structured_summary TEXT NOT NULL DEFAULT '',
    core_conclusions_json TEXT NOT NULL DEFAULT '[]',
    section_structure_json TEXT NOT NULL DEFAULT '[]',
    image_refs_json TEXT NOT NULL DEFAULT '[]',
    table_refs_json TEXT NOT NULL DEFAULT '[]',
    content_hash TEXT NOT NULL,
    game_version TEXT NOT NULL DEFAULT '',
    review_status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        review_status IN ('PENDING', 'CONFIRMED', 'REFERENCE_ONLY', 'REJECTED', 'OBSOLETE')
    ),
    version_no INTEGER NOT NULL DEFAULT 1,
    version_status TEXT NOT NULL DEFAULT 'CURRENT' CHECK (
        version_status IN ('CURRENT', 'OBSOLETE')
    ),
    supersedes_document_id TEXT REFERENCES knowledge_documents(document_id),
    granularity TEXT NOT NULL DEFAULT 'WHOLE_DOCUMENT',
    split_mode TEXT NOT NULL DEFAULT 'WHOLE',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    reviewed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_knowledge_documents_review
    ON knowledge_documents(review_status, source_trust_level, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_knowledge_documents_source
    ON knowledge_documents(source_url, content_hash, version_no DESC);

-- UI-only preferences for the unified guide centre.  This table does not
-- duplicate guide bodies and never participates in account facts.
CREATE TABLE IF NOT EXISTS guide_user_preferences (
    document_key TEXT PRIMARY KEY,
    favorite INTEGER NOT NULL DEFAULT 0 CHECK (favorite IN (0, 1)),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS guide_understandings (
    document_key TEXT PRIMARY KEY,
    document_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    topic TEXT NOT NULL DEFAULT '',
    source_trust_level TEXT NOT NULL DEFAULT 'C' CHECK (
        source_trust_level IN ('S', 'A', 'B', 'C')
    ),
    published_at TEXT NOT NULL DEFAULT '',
    game_version TEXT NOT NULL DEFAULT '',
    valid_until TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    analysis_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_guide_understandings_topic
    ON guide_understandings(topic, source_trust_level, updated_at DESC);

CREATE TABLE IF NOT EXISTS guide_knowledge_relations (
    relation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_key TEXT NOT NULL REFERENCES guide_understandings(document_key) ON DELETE CASCADE,
    source_node TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    target_node TEXT NOT NULL,
    weight REAL NOT NULL DEFAULT 1,
    evidence TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(document_key, source_node, relation_type, target_node)
);

CREATE TABLE IF NOT EXISTS guide_topic_summaries (
    topic_key TEXT PRIMARY KEY,
    source_signature TEXT NOT NULL,
    source_count INTEGER NOT NULL DEFAULT 0,
    synthesis_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS knowledge_document_chunks (
    chunk_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES knowledge_documents(document_id) ON DELETE CASCADE,
    section_id TEXT NOT NULL DEFAULT '',
    chunk_index INTEGER NOT NULL,
    heading TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    previous_chunk_id TEXT NOT NULL DEFAULT '',
    next_chunk_id TEXT NOT NULL DEFAULT '',
    estimated_chars INTEGER NOT NULL DEFAULT 0,
    parent_document_status TEXT NOT NULL DEFAULT 'PENDING',
    UNIQUE(document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_document
    ON knowledge_document_chunks(document_id, chunk_index);

CREATE TABLE IF NOT EXISTS knowledge_document_children (
    child_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES knowledge_documents(document_id) ON DELETE CASCADE,
    section_id TEXT NOT NULL DEFAULT '',
    child_index INTEGER NOT NULL,
    child_type TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    structured_payload_json TEXT NOT NULL DEFAULT '{}',
    image_refs_json TEXT NOT NULL DEFAULT '[]',
    parent_document_status TEXT NOT NULL DEFAULT 'PENDING',
    UNIQUE(document_id, child_index, child_type)
);

CREATE TABLE IF NOT EXISTS knowledge_document_images (
    document_id TEXT NOT NULL REFERENCES knowledge_documents(document_id) ON DELETE CASCADE,
    image_id TEXT NOT NULL REFERENCES web_capture_images(image_id) ON DELETE CASCADE,
    section_id TEXT NOT NULL DEFAULT '',
    child_id TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(document_id, image_id)
);

CREATE TABLE IF NOT EXISTS knowledge_document_tables (
    table_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES knowledge_documents(document_id) ON DELETE CASCADE,
    section_id TEXT NOT NULL DEFAULT '',
    table_index INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    rows_json TEXT NOT NULL DEFAULT '[]',
    parent_document_status TEXT NOT NULL DEFAULT 'PENDING',
    UNIQUE(document_id, table_index)
);

CREATE TABLE IF NOT EXISTS knowledge_fragment_merge_previews (
    merge_preview_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_key TEXT NOT NULL UNIQUE,
    source_url TEXT NOT NULL DEFAULT '',
    page_title TEXT NOT NULL DEFAULT '',
    capture_id TEXT NOT NULL DEFAULT '',
    fragment_candidate_ids_json TEXT NOT NULL DEFAULT '[]',
    fragment_count INTEGER NOT NULL DEFAULT 0,
    combined_content_hash TEXT NOT NULL DEFAULT '',
    preview_status TEXT NOT NULL DEFAULT 'PREVIEW_ONLY',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS knowledge_review_batches (
    review_batch_id TEXT PRIMARY KEY,
    batch_title TEXT NOT NULL DEFAULT '',
    candidate_ids_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'PENDING',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    reviewed_at TEXT
);

CREATE TABLE IF NOT EXISTS web_capture_templates (
    capture_template_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    source_domain TEXT NOT NULL DEFAULT '',
    dom_selector TEXT NOT NULL DEFAULT '',
    field_mapping_json TEXT NOT NULL DEFAULT '{}',
    image_rules_json TEXT NOT NULL DEFAULT '{}',
    text_rules_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS content_creator_sources (
    content_creator_id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_name TEXT NOT NULL,
    platform TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (
        source_type IN ('OFFICIAL', 'CREATOR_EXPERIENCE', 'COMMUNITY', 'GENERAL_WEB')
    ),
    trust_level TEXT NOT NULL DEFAULT 'C' CHECK (trust_level IN ('S', 'A', 'B', 'C')),
    user_recognition TEXT NOT NULL DEFAULT 'UNSET' CHECK (
        user_recognition IN ('UNSET', 'TRUSTED', 'NEUTRAL', 'DISTRUSTED')
    ),
    article_count INTEGER NOT NULL DEFAULT 0,
    source_domain TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(creator_name, platform)
);
"""


OFFICIAL_WEBSITE_SEEDS = (
    {
        "name": "梦幻西游电脑版官网", "url": "https://xyq.163.com/",
        "category": "官方网站", "purpose": "新闻、公告、活动与官方信息", "trust_level": "S",
    },
    {
        "name": "梦幻西游电脑版游戏资料", "url": "https://xyq.163.com/introduce/",
        "category": "官方资料", "purpose": "角色、门派、技能与系统规则", "trust_level": "S",
    },
    {
        "name": "梦幻西游电脑版维护公告", "url": "https://xyq.163.com/wh/",
        "category": "版本更新", "purpose": "维护公告、门派调整、技能变化与系统调整", "trust_level": "S",
    },
    {
        "name": "网易藏宝阁", "url": "https://xyq.cbg.163.com/",
        "category": "交易参考", "purpose": "用户主动查看装备、宝宝与账号价格；禁止自动批量抓取", "trust_level": "A",
    },
)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _merge_candidate_evidence(
    current: Mapping[str, Any], incoming: Mapping[str, Any]
) -> dict[str, Any]:
    """Merge only provenance/evidence fields when a duplicate source arrives."""

    merged = dict(current or {})
    for key in ("image_refs", "screenshot_refs", "evidence"):
        values = [*(merged.get(key) or []), *((incoming or {}).get(key) or [])]
        merged[key] = list(dict.fromkeys(str(value) for value in values if value))
    alternate = list(merged.get("alternate_sources") or [])
    source = {
        "source_url": str((incoming or {}).get("source_url") or ""),
        "source_name": str((incoming or {}).get("source_name") or ""),
        "capture_id": str((incoming or {}).get("capture_id") or ""),
        "capture_method": str((incoming or {}).get("capture_method") or ""),
    }
    if any(source.values()) and source not in alternate:
        alternate.append(source)
    merged["alternate_sources"] = alternate
    return merged


def _dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def normalized_fingerprint(title: str, content: str) -> str:
    normalized = re.sub(r"\s+", "", f"{title}\n{content}").casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


@contextmanager
def connect_runtime_database(database_path: Path):
    path = Path(database_path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_runtime_database(database_path: Path) -> Path:
    path = Path(database_path).resolve()
    with connect_runtime_database(path) as connection:
        connection.executescript(SCHEMA_SQL)
        row = connection.execute(
            "SELECT value FROM runtime_meta WHERE key='schema_version'"
        ).fetchone()
        if row is None:
            connection.execute(
                "INSERT INTO runtime_meta(key, value) VALUES('schema_version', ?)",
                (str(RUNTIME_SCHEMA_VERSION),),
            )
        elif int(row["value"]) > RUNTIME_SCHEMA_VERSION:
            raise RuntimeError(
                f"实时知识库版本不兼容：当前={row['value']}，程序={RUNTIME_SCHEMA_VERSION}"
            )
        else:
            version = int(row["value"])
            if version < 2:
                columns = {
                    str(item["name"])
                    for item in connection.execute("PRAGMA table_info(team_assets)").fetchall()
                }
                if "liquidity_class" not in columns:
                    connection.execute(
                        "ALTER TABLE team_assets ADD COLUMN liquidity_class "
                        "TEXT NOT NULL DEFAULT 'RESERVE'"
                    )
            if version < 3:
                candidate_columns = {
                    str(item["name"])
                    for item in connection.execute("PRAGMA table_info(knowledge_candidates)").fetchall()
                }
                if "category" not in candidate_columns:
                    connection.execute(
                        "ALTER TABLE knowledge_candidates ADD COLUMN category TEXT NOT NULL DEFAULT ''"
                    )
                if "source_trust_level" not in candidate_columns:
                    connection.execute(
                        "ALTER TABLE knowledge_candidates ADD COLUMN source_trust_level "
                        "TEXT NOT NULL DEFAULT 'C'"
                    )
            if version < 5:
                candidate_columns = {
                    str(item["name"])
                    for item in connection.execute("PRAGMA table_info(knowledge_candidates)").fetchall()
                }
                additions = {
                    "tags": "TEXT NOT NULL DEFAULT ''",
                    "ai_retrieval_summary": "TEXT NOT NULL DEFAULT ''",
                    "conflict_count": "INTEGER NOT NULL DEFAULT 0",
                }
                for column, definition in additions.items():
                    if column not in candidate_columns:
                        connection.execute(
                            f"ALTER TABLE knowledge_candidates ADD COLUMN {column} {definition}"
                        )
            if version < 6:
                web_source_columns = {
                    str(item["name"])
                    for item in connection.execute("PRAGMA table_info(web_sources)").fetchall()
                }
                for column in ("origin_url", "parent_url"):
                    if column not in web_source_columns:
                        connection.execute(
                            f"ALTER TABLE web_sources ADD COLUMN {column} TEXT NOT NULL DEFAULT ''"
                        )
            # Version 4 adds only a new decision layer table. SCHEMA_SQL below
            # creates it without changing asset IDs or lifecycle tables.
            connection.execute(
                "UPDATE runtime_meta SET value=? WHERE key='schema_version'",
                (str(RUNTIME_SCHEMA_VERSION),),
            )
        connection.executescript(SCHEMA_SQL)
        for seed in OFFICIAL_WEBSITE_SEEDS:
            connection.execute(
                """
                INSERT INTO website_resources(name, url, category, purpose, trust_level, status, user_added)
                VALUES(?, ?, ?, ?, ?, 'NORMAL', 0)
                ON CONFLICT(url) DO UPDATE SET
                    name=excluded.name, category=excluded.category,
                    purpose=excluded.purpose, trust_level=excluded.trust_level,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (seed["name"], seed["url"], seed["category"], seed["purpose"], seed["trust_level"]),
            )
        connection.commit()
    return path


class RuntimeKnowledgeRepository:
    """V0.8.5 runtime state, asset flow and reviewed public knowledge."""

    def __init__(self, database_path: Path):
        self.database_path = initialize_runtime_database(database_path)

    def begin_sync(self, root_path: Path, trigger_type: str) -> int:
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                "INSERT INTO sync_runs(root_path, trigger_type, status) VALUES(?, ?, 'RUNNING')",
                (str(Path(root_path).resolve()), str(trigger_type or "MANUAL")),
            )
            return int(cursor.lastrowid)

    def complete_sync(self, sync_run_id: int, status: str, counters: Mapping[str, Any]) -> None:
        if status not in {"COMPLETED", "FAILED"}:
            raise ValueError("同步状态不合法")
        fields = (
            "scanned_files", "changed_files", "unchanged_files", "duplicate_files",
            "snapshots_created", "price_records_created", "conflicts_found",
        )
        values = [int(counters.get(field) or 0) for field in fields]
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                f"""
                UPDATE sync_runs
                SET status=?, {', '.join(f'{field}=?' for field in fields)},
                    details_json=?, finished_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE sync_run_id=?
                """,
                (status, *values, _json(dict(counters)), int(sync_run_id)),
            )

    def get_source(self, source_path: Path | str) -> dict[str, Any] | None:
        with connect_runtime_database(self.database_path) as connection:
            return _dict(
                connection.execute(
                    "SELECT * FROM sync_sources WHERE source_path=?",
                    (str(Path(source_path).resolve()),),
                ).fetchone()
            )

    def list_sources(self, root_path: Path | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM sync_sources"
        params: list[Any] = []
        if root_path is not None:
            query += " WHERE source_path LIKE ?"
            params.append(str(Path(root_path).resolve()) + "%")
        query += " ORDER BY source_path"
        with connect_runtime_database(self.database_path) as connection:
            return [dict(row) for row in connection.execute(query, params)]

    def mark_source_missing(self, sync_source_id: int) -> None:
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                UPDATE sync_sources
                SET state='MISSING', last_error='来源文件已不存在',
                    last_seen_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE sync_source_id=?
                """,
                (int(sync_source_id),),
            )

    def upsert_source(
        self,
        source_path: Path,
        *,
        root_path: Path,
        source_kind: str,
        sha256: str,
        size_bytes: int,
        modified_ns: int,
        state: str = "ACTIVE",
        error: str = "",
    ) -> int:
        source_path = Path(source_path).resolve()
        try:
            relative_path = str(source_path.relative_to(Path(root_path).resolve()))
        except ValueError:
            relative_path = source_path.name
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO sync_sources(
                    source_path, relative_path, source_kind, file_type, current_sha256,
                    size_bytes, modified_ns, state, last_error
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_path) DO UPDATE SET
                    relative_path=excluded.relative_path,
                    source_kind=excluded.source_kind,
                    file_type=excluded.file_type,
                    current_sha256=excluded.current_sha256,
                    size_bytes=excluded.size_bytes,
                    modified_ns=excluded.modified_ns,
                    state=excluded.state,
                    last_error=excluded.last_error,
                    last_seen_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    str(source_path), relative_path, source_kind, source_path.suffix.lower(),
                    sha256, int(size_bytes), int(modified_ns), state, str(error or ""),
                ),
            )
            row = connection.execute(
                "SELECT sync_source_id FROM sync_sources WHERE source_path=?",
                (str(source_path),),
            ).fetchone()
            return int(row["sync_source_id"])

    def add_sync_version(
        self,
        sync_source_id: int,
        sync_run_id: int,
        *,
        sha256: str,
        source_modified_time: str,
        payload: Mapping[str, Any],
        version_status: str,
        snapshot_ids: Sequence[int] = (),
        price_record_ids: Sequence[int] = (),
    ) -> int:
        with connect_runtime_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT current_version_no FROM sync_sources WHERE sync_source_id=?",
                (int(sync_source_id),),
            ).fetchone()
            if row is None:
                raise ValueError("同步来源不存在")
            version_no = int(row["current_version_no"]) + 1
            if version_status == "CURRENT":
                connection.execute(
                    "UPDATE sync_versions SET version_status='HISTORICAL' "
                    "WHERE sync_source_id=? AND version_status='CURRENT'",
                    (int(sync_source_id),),
                )
            cursor = connection.execute(
                """
                INSERT INTO sync_versions(
                    sync_source_id, sync_run_id, version_no, sha256,
                    source_modified_time, payload_json, version_status,
                    snapshot_ids_json, price_record_ids_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(sync_source_id), int(sync_run_id), version_no, sha256,
                    source_modified_time, _json(dict(payload)), version_status,
                    _json(list(snapshot_ids)), _json(list(price_record_ids)),
                ),
            )
            connection.execute(
                """
                UPDATE sync_sources
                SET current_version_no=?, last_synced_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE sync_source_id=?
                """,
                (version_no, int(sync_source_id)),
            )
            return int(cursor.lastrowid)

    def add_conflict(
        self,
        *,
        sync_run_id: int,
        sync_source_id: int,
        conflict_type: str,
        account_id: int | None = None,
        field_path: str = "",
        current_value: Any = None,
        incoming_value: Any = None,
    ) -> int:
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO sync_conflicts(
                    sync_run_id, sync_source_id, account_id, conflict_type, field_path,
                    current_value_json, incoming_value_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(sync_run_id), int(sync_source_id), account_id, conflict_type,
                    field_path, _json(current_value), _json(incoming_value),
                ),
            )
            return int(cursor.lastrowid)

    def list_sync_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with connect_runtime_database(self.database_path) as connection:
            return [
                dict(row) for row in connection.execute(
                    "SELECT * FROM sync_runs ORDER BY sync_run_id DESC LIMIT ?", (int(limit),)
                )
            ]

    def list_sync_conflicts(self, status: str = "PENDING") -> list[dict[str, Any]]:
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM sync_conflicts WHERE status=? ORDER BY sync_conflict_id DESC",
                (status,),
            ).fetchall()
            return [dict(row) for row in rows]

    def add_team_asset(self, payload: Mapping[str, Any]) -> int:
        status = str(payload.get("status") or "IDLE")
        if status not in {"CURRENT_USE", "IDLE", "RECOMMENDED", "SELL", "SOLD"}:
            raise ValueError("团队资产状态不合法")
        liquidity_class = str(
            payload.get("liquidity_class")
            or classify_asset_liquidity(payload.get("asset_type"), payload.get("item_name"))
        ).upper()
        if liquidity_class not in LIQUIDITY_CLASSES:
            raise ValueError("团队资产流动性分类不合法")
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO team_assets(
                    group_id, asset_type, item_name, slot, item_level, attributes_json,
                    source_account_id, source_snapshot_id, current_account_id,
                    recommended_account_id, status, game_coin_cost_wan,
                    estimated_sale_value_wan, liquidity_class,
                    rule_status, rule_evidence_json, notes,
                    source_key
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(payload["group_id"]), str(payload["asset_type"]),
                    str(payload.get("item_name") or "未命名资产"), str(payload.get("slot") or ""),
                    payload.get("item_level"), _json(payload.get("attributes") or {}),
                    payload.get("source_account_id"), payload.get("source_snapshot_id"),
                    payload.get("current_account_id"), payload.get("recommended_account_id"),
                    status, payload.get("game_coin_cost_wan"),
                    payload.get("estimated_sale_value_wan"),
                    liquidity_class,
                    str(payload.get("rule_status") or "UNKNOWN"),
                    _json(payload.get("rule_evidence") or []), str(payload.get("notes") or ""),
                    str(payload.get("source_key") or ""),
                ),
            )
            asset_id = int(cursor.lastrowid)
            connection.execute(
                """
                INSERT INTO asset_events(
                    team_asset_id, event_type, to_status, to_account_id, snapshot_id,
                    source, details_json
                ) VALUES(?, 'CREATED', ?, ?, ?, ?, ?)
                """,
                (
                    asset_id, status, payload.get("current_account_id"),
                    payload.get("source_snapshot_id"), str(payload.get("source") or "系统"),
                    _json(payload.get("event_details") or {}),
                ),
            )
            return asset_id

    def upsert_source_asset(self, payload: Mapping[str, Any]) -> int:
        source_key = str(payload.get("source_key") or "").strip()
        if not source_key:
            return self.add_team_asset(payload)
        with connect_runtime_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT team_asset_id FROM team_assets WHERE source_key=?", (source_key,)
            ).fetchone()
        if row is None:
            return self.add_team_asset(payload)
        asset_id = int(row["team_asset_id"])
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                UPDATE team_assets
                SET item_name=?, slot=?, item_level=?, attributes_json=?,
                    estimated_sale_value_wan=?, liquidity_class=?, notes=?,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE team_asset_id=?
                """,
                (
                    str(payload.get("item_name") or "未命名资产"), str(payload.get("slot") or ""),
                    payload.get("item_level"), _json(payload.get("attributes") or {}),
                    payload.get("estimated_sale_value_wan"),
                    str(
                        payload.get("liquidity_class")
                        or classify_asset_liquidity(payload.get("asset_type"), payload.get("item_name"))
                    ).upper(),
                    str(payload.get("notes") or ""),
                    asset_id,
                ),
            )
        return asset_id

    def transition_asset(
        self,
        team_asset_id: int,
        *,
        status: str,
        source: str,
        current_account_id: int | None = None,
        recommended_account_id: int | None = None,
        snapshot_id: int | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        if status not in {"CURRENT_USE", "IDLE", "RECOMMENDED", "SELL", "SOLD"}:
            raise ValueError("团队资产状态不合法")
        with connect_runtime_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT status, current_account_id FROM team_assets WHERE team_asset_id=?",
                (int(team_asset_id),),
            ).fetchone()
            if row is None:
                raise ValueError("团队资产不存在")
            connection.execute(
                """
                UPDATE team_assets
                SET status=?, current_account_id=?, recommended_account_id=?,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE team_asset_id=?
                """,
                (status, current_account_id, recommended_account_id, int(team_asset_id)),
            )
            connection.execute(
                """
                INSERT INTO asset_events(
                    team_asset_id, event_type, from_status, to_status,
                    from_account_id, to_account_id, snapshot_id, source, details_json
                ) VALUES(?, 'TRANSITION', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(team_asset_id), row["status"], status, row["current_account_id"],
                    current_account_id, snapshot_id, source, _json(details or {}),
                ),
            )

    def update_asset_recommendation(
        self,
        team_asset_id: int,
        *,
        recommended_account_id: int | None,
        rule_status: str,
        rule_evidence: Sequence[Mapping[str, Any]],
        notes: str,
    ) -> None:
        with connect_runtime_database(self.database_path) as connection:
            current = connection.execute(
                "SELECT status, current_account_id FROM team_assets WHERE team_asset_id=?",
                (int(team_asset_id),),
            ).fetchone()
            if current is None:
                raise ValueError("团队资产不存在")
            connection.execute(
                """
                UPDATE team_assets
                SET recommended_account_id=?, rule_status=?, rule_evidence_json=?, notes=?,
                    status=CASE WHEN ? IS NULL THEN status ELSE 'RECOMMENDED' END,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE team_asset_id=?
                """,
                (
                    recommended_account_id, rule_status, _json(list(rule_evidence)), notes,
                    recommended_account_id, int(team_asset_id),
                ),
            )
            if recommended_account_id is not None and current["status"] != "RECOMMENDED":
                connection.execute(
                    """
                    INSERT INTO asset_events(
                        team_asset_id, event_type, from_status, to_status,
                        from_account_id, to_account_id, source, details_json
                    ) VALUES(?, 'RECOMMENDATION', ?, 'RECOMMENDED', ?, ?, ?, ?)
                    """,
                    (
                        int(team_asset_id), current["status"], current["current_account_id"],
                        recommended_account_id, "规则与数字适配分析",
                        _json({"rule_status": rule_status, "notes": notes}),
                    ),
                )

    def get_team_asset(self, team_asset_id: int) -> dict[str, Any] | None:
        with connect_runtime_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM team_assets WHERE team_asset_id=?", (int(team_asset_id),)
            ).fetchone()
            result = _dict(row)
            if result:
                result["attributes"] = json.loads(result.pop("attributes_json"))
                result["rule_evidence"] = json.loads(result.pop("rule_evidence_json"))
            return result

    def list_team_assets(
        self, group_id: int, *, status: str | None = None, limit: int = 500
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM team_assets WHERE group_id=?"
        params: list[Any] = [int(group_id)]
        if status:
            query += " AND status=?"
            params.append(status)
        query += " ORDER BY updated_at DESC, team_asset_id DESC LIMIT ?"
        params.append(int(limit))
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(query, params).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["attributes"] = json.loads(item.pop("attributes_json"))
                item["rule_evidence"] = json.loads(item.pop("rule_evidence_json"))
                result.append(item)
            return result

    def save_web_source(self, payload: Mapping[str, Any]) -> int:
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO web_sources(
                    requested_url, final_url, origin_url, parent_url,
                    site_name, title, published_at, fetched_at,
                    content_hash, content_text, summary, http_status, status, error_text
                ) VALUES(?, ?, ?, ?, ?, ?, ?,
                         COALESCE(NULLIF(?, ''), strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                         ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(payload["requested_url"]), str(payload.get("final_url") or payload["requested_url"]),
                    str(payload.get("origin_url") or payload["requested_url"]),
                    str(payload.get("parent_url") or ""),
                    str(payload.get("site_name") or ""), str(payload.get("title") or ""),
                    str(payload.get("published_at") or ""), str(payload.get("fetched_at") or ""),
                    str(payload.get("content_hash") or ""), str(payload.get("content_text") or ""),
                    str(payload.get("summary") or ""), payload.get("http_status"),
                    str(payload.get("status") or "FETCHED"), str(payload.get("error_text") or ""),
                ),
            )
            return int(cursor.lastrowid)

    def add_knowledge_candidate(
        self,
        payload: Mapping[str, Any],
        *,
        web_source_id: int | None = None,
    ) -> dict[str, Any]:
        target = str(payload.get("target_library") or "PUBLIC").upper()
        kind = str(payload.get("candidate_kind") or "PUBLIC").upper()
        if target not in {"GAME_RULE", "GUIDE", "PUBLIC"}:
            raise ValueError("网页知识不能进入账号事实、装备事实或投资记录")
        if kind not in {"RULE", "GUIDE", "PUBLIC"}:
            raise ValueError("知识候选类型不合法")
        title = str(payload.get("title") or "未命名网页知识").strip()
        content = str(payload.get("content") or "").strip()
        trust_level = str(payload.get("source_trust_level") or "C").upper()
        if trust_level not in {"S", "A", "B", "C"}:
            raise ValueError("网页来源可信等级不合法")
        if not content:
            raise ValueError("知识候选正文不能为空")
        fingerprint = str(payload.get("fingerprint") or normalized_fingerprint(title, content))
        with connect_runtime_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM knowledge_candidates WHERE fingerprint=?", (fingerprint,)
            ).fetchone()
            duplicate = row is not None
            if row is None:
                cursor = connection.execute(
                    """
                    INSERT INTO knowledge_candidates(
                        candidate_kind, target_library, fingerprint, title, content, summary,
                        structured_payload_json, source_type, category, tags,
                        ai_retrieval_summary, source_trust_level
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        kind, target, fingerprint, title, content,
                        str(payload.get("summary") or ""),
                        _json(payload.get("structured_payload") or {}),
                        str(payload.get("source_type") or "网页读取"),
                        str(payload.get("category") or ""),
                        str(payload.get("tags") or ""),
                        str(payload.get("ai_retrieval_summary") or payload.get("summary") or ""),
                        trust_level,
                    ),
                )
                candidate_id = int(cursor.lastrowid)
            else:
                candidate_id = int(row["knowledge_candidate_id"])
                trust_rank = {"S": 4, "A": 3, "B": 2, "C": 1}
                best_trust = (
                    trust_level
                    if trust_rank[trust_level] > trust_rank.get(str(row["source_trust_level"] or "C"), 1)
                    else str(row["source_trust_level"] or "C")
                )
                connection.execute(
                    "UPDATE knowledge_candidates SET duplicate_count=duplicate_count+1, "
                    "source_trust_level=?, structured_payload_json=? "
                    "WHERE knowledge_candidate_id=?",
                    (
                        best_trust,
                        _json(_merge_candidate_evidence(
                            json.loads(row["structured_payload_json"] or "{}"),
                            payload.get("structured_payload") or {},
                        )),
                        candidate_id,
                    ),
                )
            connection.execute(
                """
                INSERT OR IGNORE INTO knowledge_candidate_sources(
                    knowledge_candidate_id, web_source_id, source_url, source_name,
                    published_at, fetched_at, content_hash
                ) VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    candidate_id, web_source_id, str(payload.get("source_url") or ""),
                    str(payload.get("source_name") or ""), str(payload.get("published_at") or ""),
                    str(payload.get("fetched_at") or ""), str(payload.get("content_hash") or ""),
                ),
            )
            return {"knowledge_candidate_id": candidate_id, "duplicate": duplicate}

    def record_knowledge_ingestion(self, payload: Mapping[str, Any]) -> int:
        trust = str(payload.get("source_trust_level") or "C").upper()
        if trust not in {"S", "A", "B", "C"}:
            raise ValueError("知识来源可信等级不合法")
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO knowledge_ingestion_analyses(
                    source_path, source_name, source_modified_at, source_trust_level,
                    content_hash, detected_type, destination, category, tags,
                    ai_retrieval_summary, knowledge_candidate_id, personal_document_id,
                    duplicate_of_id, conflict_count, status, error_text
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(payload.get("source_path") or ""),
                    str(payload.get("source_name") or ""),
                    str(payload.get("source_modified_at") or ""), trust,
                    str(payload.get("content_hash") or ""),
                    str(payload.get("detected_type") or ""),
                    str(payload.get("destination") or ""),
                    str(payload.get("category") or ""),
                    str(payload.get("tags") or ""),
                    str(payload.get("ai_retrieval_summary") or ""),
                    payload.get("knowledge_candidate_id"), payload.get("personal_document_id"),
                    payload.get("duplicate_of_id"), int(payload.get("conflict_count") or 0),
                    str(payload.get("status") or "FAILED"),
                    str(payload.get("error_text") or ""),
                ),
            )
            return int(cursor.lastrowid)

    def add_knowledge_conflict(
        self,
        candidate_id: int,
        conflicting_candidate_id: int,
        *,
        conflict_type: str,
        details: Mapping[str, Any],
    ) -> int:
        left, right = sorted((int(candidate_id), int(conflicting_candidate_id)))
        if left == right:
            raise ValueError("知识不能与自身形成冲突")
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO knowledge_conflicts(
                    knowledge_candidate_id, conflicting_candidate_id, conflict_type, details_json
                ) VALUES(?, ?, ?, ?)
                """,
                (left, right, str(conflict_type), _json(dict(details))),
            )
            row = connection.execute(
                """
                SELECT knowledge_conflict_id FROM knowledge_conflicts
                WHERE knowledge_candidate_id=? AND conflicting_candidate_id=? AND conflict_type=?
                """,
                (left, right, str(conflict_type)),
            ).fetchone()
            connection.execute(
                "UPDATE knowledge_candidates SET conflict_count=(SELECT COUNT(*) FROM knowledge_conflicts "
                "WHERE status='PENDING' AND (knowledge_candidate_id=? OR conflicting_candidate_id=?)) "
                "WHERE knowledge_candidate_id IN (?, ?)",
                (left, left, left, right),
            )
            connection.execute(
                "UPDATE knowledge_candidates SET conflict_count=(SELECT COUNT(*) FROM knowledge_conflicts "
                "WHERE status='PENDING' AND (knowledge_candidate_id=? OR conflicting_candidate_id=?)) "
                "WHERE knowledge_candidate_id=?",
                (right, right, right),
            )
            return int(row["knowledge_conflict_id"])

    def list_knowledge_ingestions(self, limit: int = 300) -> list[dict[str, Any]]:
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM knowledge_ingestion_analyses "
                "ORDER BY knowledge_analysis_id DESC LIMIT ?", (max(1, int(limit)),)
            ).fetchall()
            return [dict(row) for row in rows]

    def list_knowledge_conflicts(self, status: str = "PENDING", limit: int = 300) -> list[dict[str, Any]]:
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT c.*, left_k.title AS candidate_title,
                       right_k.title AS conflicting_title
                FROM knowledge_conflicts c
                JOIN knowledge_candidates left_k
                  ON left_k.knowledge_candidate_id=c.knowledge_candidate_id
                JOIN knowledge_candidates right_k
                  ON right_k.knowledge_candidate_id=c.conflicting_candidate_id
                WHERE c.status=?
                ORDER BY c.knowledge_conflict_id DESC LIMIT ?
                """,
                (str(status), max(1, int(limit))),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["details"] = json.loads(item.pop("details_json") or "{}")
                result.append(item)
            return result

    def update_knowledge_candidate(
        self, candidate_id: int, *, title: str, summary: str, category: str
    ) -> None:
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE knowledge_candidates
                SET title=?, summary=?, category=?
                WHERE knowledge_candidate_id=? AND status='PENDING'
                """,
                (str(title).strip(), str(summary).strip(), str(category).strip(), int(candidate_id)),
            )
            if cursor.rowcount != 1:
                raise ValueError("只有待审核知识候选可以编辑")
            connection.execute(
                """
                UPDATE knowledge_documents
                SET title=?, structured_summary=?, category=?
                WHERE knowledge_candidate_id=? AND review_status='PENDING'
                """,
                (str(title).strip(), str(summary).strip(), str(category).strip(), int(candidate_id)),
            )

    def add_website_resource(self, payload: Mapping[str, Any]) -> int:
        trust_level = str(payload.get("trust_level") or "C").upper()
        if trust_level not in {"S", "A", "B", "C"}:
            raise ValueError("网址可信等级不合法")
        url = str(payload.get("url") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            raise ValueError("网址只支持HTTP或HTTPS")
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO website_resources(
                    name, url, category, purpose, trust_level, status, favorite, user_added
                ) VALUES(?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(url) DO UPDATE SET
                    name=excluded.name, category=excluded.category, purpose=excluded.purpose,
                    trust_level=excluded.trust_level, status=excluded.status,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                RETURNING website_resource_id
                """,
                (
                    str(payload.get("name") or url).strip(), url,
                    str(payload.get("category") or "用户网址").strip(),
                    str(payload.get("purpose") or "").strip(), trust_level,
                    str(payload.get("status") or "NORMAL").upper(),
                    1 if payload.get("favorite") else 0,
                ),
            ).fetchone()
            return int(cursor["website_resource_id"])

    def list_website_resources(
        self, *, search: str = "", category: str = "", limit: int = 500
    ) -> list[dict[str, Any]]:
        conditions = ["1=1"]
        params: list[Any] = []
        if search:
            conditions.append("(name LIKE ? OR url LIKE ? OR category LIKE ? OR purpose LIKE ?)")
            token = f"%{str(search).strip()}%"
            params.extend((token, token, token, token))
        if category:
            conditions.append("category=?")
            params.append(str(category))
        params.append(max(1, int(limit)))
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM website_resources
                WHERE {' AND '.join(conditions)}
                ORDER BY favorite DESC,
                         CASE trust_level WHEN 'S' THEN 1 WHEN 'A' THEN 2
                              WHEN 'B' THEN 3 ELSE 4 END,
                         name
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [dict(row) for row in rows]

    def set_website_favorite(self, website_resource_id: int, favorite: bool) -> None:
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE website_resources
                SET favorite=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE website_resource_id=?
                """,
                (1 if favorite else 0, int(website_resource_id)),
            )
            if cursor.rowcount != 1:
                raise ValueError("网址记录不存在")

    def add_asset_allocation_decision(self, payload: Mapping[str, Any]) -> int:
        recommendation = str(payload.get("recommendation") or "INSUFFICIENT_DATA").upper()
        if recommendation not in {"KEEP", "TRANSFER", "WAREHOUSE", "SELL", "INSUFFICIENT_DATA"}:
            raise ValueError("资产分配建议不合法")
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO asset_allocation_decisions(
                    asset_id, group_id, source_account_id, recommended_account_id,
                    recommendation, candidate_comparisons_json, price_evidence_json,
                    evidence_json, report_text
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(payload["asset_id"]), int(payload["group_id"]),
                    payload.get("source_account_id"), payload.get("recommended_account_id"),
                    recommendation, _json(list(payload.get("candidate_comparisons") or [])),
                    _json(list(payload.get("price_evidence") or [])),
                    _json(list(payload.get("evidence") or [])),
                    str(payload.get("report_text") or ""),
                ),
            )
            return int(cursor.lastrowid)

    def record_asset_allocation_choice(
        self, decision_id: int, *, choice: str, reason: str = ""
    ) -> None:
        choice = str(choice or "").upper()
        if choice not in {"ACCEPTED", "REJECTED", "SELL", "WAREHOUSE"}:
            raise ValueError("用户资产流转选择不合法")
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE asset_allocation_decisions
                SET user_choice=?, user_reason=?,
                    decided_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE asset_allocation_decision_id=? AND user_choice='PENDING'
                """,
                (choice, str(reason or ""), int(decision_id)),
            )
            if cursor.rowcount != 1:
                raise ValueError("资产流转建议不存在或已经处理")

    def list_asset_allocation_decisions(
        self, group_id: int, *, asset_id: str = "", limit: int = 200
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM asset_allocation_decisions WHERE group_id=?"
        params: list[Any] = [int(group_id)]
        if asset_id:
            query += " AND asset_id=?"
            params.append(str(asset_id))
        query += " ORDER BY asset_allocation_decision_id DESC LIMIT ?"
        params.append(max(1, int(limit)))
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(query, params).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["candidate_comparisons"] = json.loads(
                    item.pop("candidate_comparisons_json") or "[]"
                )
                item["price_evidence"] = json.loads(item.pop("price_evidence_json") or "[]")
                item["evidence"] = json.loads(item.pop("evidence_json") or "[]")
                result.append(item)
            return result

    def review_knowledge_candidate(
        self, candidate_id: int, *, decision: str, note: str = ""
    ) -> dict[str, Any]:
        status = {"CONFIRM": "CONFIRMED", "REJECT": "REJECTED", "OBSOLETE": "OBSOLETE"}.get(
            str(decision).upper()
        )
        if status is None:
            raise ValueError("审核决定不合法")
        with connect_runtime_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM knowledge_candidates WHERE knowledge_candidate_id=?",
                (int(candidate_id),),
            ).fetchone()
            if row is None:
                raise ValueError("知识候选不存在")
            connection.execute(
                """
                UPDATE knowledge_candidates
                SET status=?, review_note=?, reviewed_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE knowledge_candidate_id=?
                """,
                (status, str(note or ""), int(candidate_id)),
            )
            management = connection.execute(
                "SELECT management_state FROM knowledge_candidate_management WHERE knowledge_candidate_id=?",
                (int(candidate_id),),
            ).fetchone()
            if management is not None and str(management["management_state"]) == "MERGED_PREVIEW":
                connection.execute(
                    "UPDATE knowledge_candidate_management SET management_state='ACTIVE', "
                    "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE knowledge_candidate_id=?",
                    (int(candidate_id),),
                )
                connection.execute(
                    "INSERT INTO knowledge_candidate_management_events(knowledge_candidate_id, event_type, from_state, to_state, reason, operated_by) "
                    "VALUES(?, 'REVIEWED', 'MERGED_PREVIEW', 'ACTIVE', ?, 'USER')",
                    (int(candidate_id), str(note or "人工审核")),
                )
            result = dict(row)
            result["status"] = status
            result["structured_payload"] = json.loads(result.pop("structured_payload_json"))
            document_row = connection.execute(
                "SELECT document_id, supersedes_document_id FROM knowledge_documents "
                "WHERE knowledge_candidate_id=?",
                (int(candidate_id),),
            ).fetchone()
            if document_row is not None:
                document_status = status
                connection.execute(
                    "UPDATE knowledge_documents SET review_status=?, reviewed_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                    "WHERE document_id=?",
                    (document_status, str(document_row["document_id"])),
                )
                for table in ("knowledge_document_chunks", "knowledge_document_children", "knowledge_document_tables"):
                    connection.execute(
                        f"UPDATE {table} SET parent_document_status=? WHERE document_id=?",
                        (document_status, str(document_row["document_id"])),
                    )
                if status == "CONFIRMED" and document_row["supersedes_document_id"]:
                    connection.execute(
                        "UPDATE knowledge_documents SET review_status='OBSOLETE', version_status='OBSOLETE' "
                        "WHERE document_id=?",
                        (str(document_row["supersedes_document_id"]),),
                    )
                result["document_id"] = str(document_row["document_id"])
            capture_rows = connection.execute(
                "SELECT * FROM web_capture_items WHERE knowledge_candidate_id=?",
                (int(candidate_id),),
            ).fetchall()
            affected_capture_ids: set[str] = set()
            for capture_row in capture_rows:
                affected_capture_ids.add(str(capture_row["capture_id"]))
                capture_status = status
                connection.execute(
                    "UPDATE web_capture_items SET review_status=?, "
                    "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                    "WHERE capture_item_id=?",
                    (capture_status, int(capture_row["capture_item_id"])),
                )
                supersedes = capture_row["supersedes_candidate_id"]
                if status == "CONFIRMED" and supersedes:
                    connection.execute(
                        "UPDATE knowledge_candidates SET status='OBSOLETE', "
                        "review_note=CASE WHEN review_note='' THEN ? ELSE review_note || ? END, "
                        "reviewed_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                        "WHERE knowledge_candidate_id=? AND status='CONFIRMED'",
                        (
                            f"已由知识候选 #{candidate_id} 更新替代",
                            f"；已由知识候选 #{candidate_id} 更新替代",
                            int(supersedes),
                        ),
                    )
                    connection.execute(
                        "UPDATE web_capture_items SET review_status='SUPERSEDED', "
                        "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                        "WHERE knowledge_candidate_id=?",
                        (int(supersedes),),
                    )
            for capture_id in affected_capture_ids:
                states = {
                    str(state["review_status"])
                    for state in connection.execute(
                        "SELECT review_status FROM web_capture_items WHERE capture_id=?",
                        (capture_id,),
                    ).fetchall()
                }
                if states and states <= {"CONFIRMED", "SUPERSEDED"}:
                    session_status = "CONFIRMED"
                elif states and states <= {"REJECTED"}:
                    session_status = "REJECTED"
                else:
                    session_status = "REVIEW_PARTIAL"
                connection.execute(
                    "UPDATE web_capture_sessions SET final_status=?, "
                    "completed_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE capture_id=?",
                    (session_status, capture_id),
                )
            return result

    def review_knowledge_candidates(
        self, candidate_ids: Sequence[int], *, decision: str, note: str = ""
    ) -> dict[str, Any]:
        """Review several parent documents with one explicit user action."""

        ids = list(dict.fromkeys(int(value) for value in candidate_ids))
        if not ids:
            raise ValueError("没有选择待审核主知识文档")
        results = [
            self.review_knowledge_candidate(value, decision=decision, note=note)
            for value in ids
        ]
        batch_id = "KBATCH-" + hashlib.sha256(
            ("|".join(map(str, ids)) + str(decision)).encode("utf-8")
        ).hexdigest()[:20].upper()
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO knowledge_review_batches(
                    review_batch_id, batch_title, candidate_ids_json, status, reviewed_at
                ) VALUES(?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                """,
                (batch_id, f"批量审核{len(ids)}篇主知识文档", _json(ids), str(decision).upper()),
            )
        return {"review_batch_id": batch_id, "count": len(results), "results": results}

    def keep_knowledge_candidate_as_reference(
        self, candidate_id: int, *, note: str = ""
    ) -> dict[str, Any]:
        """Keep one reviewed document as reference-only evidence.

        The legacy candidate table has no REFERENCE_ONLY enum.  It therefore
        records the human review as CONFIRMED while the parent document and all
        retrieval children carry the stricter REFERENCE_ONLY status.  Advisor
        retrieval only searches CONFIRMED documents, so reference material can
        be inspected without silently becoming a formal rule.
        """

        result = self.review_knowledge_candidate(
            int(candidate_id), decision="CONFIRM", note=note or "用户仅保存为参考"
        )
        with connect_runtime_database(self.database_path) as connection:
            document_row = connection.execute(
                "SELECT document_id FROM knowledge_documents WHERE knowledge_candidate_id=?",
                (int(candidate_id),),
            ).fetchone()
            if document_row is not None:
                document_id = str(document_row["document_id"])
                connection.execute(
                    "UPDATE knowledge_documents SET review_status='REFERENCE_ONLY' WHERE document_id=?",
                    (document_id,),
                )
                for table in (
                    "knowledge_document_chunks",
                    "knowledge_document_children",
                    "knowledge_document_tables",
                ):
                    connection.execute(
                        f"UPDATE {table} SET parent_document_status='REFERENCE_ONLY' WHERE document_id=?",
                        (document_id,),
                    )
                result["document_id"] = document_id
            result["document_status"] = "REFERENCE_ONLY"
        return result

    def list_knowledge_candidates(
        self, *, status: str | None = None, statuses: Sequence[str] | None = None,
        search: str = "", limit: int = 200, offset: int = 0,
    ) -> list[dict[str, Any]]:
        query = (
            "SELECT k.*, COALESCE(m.management_state, 'ACTIVE') AS management_state, "
            "m.deleted_at, COALESCE(m.delete_reason, '') AS delete_reason, "
            "COALESCE(m.operated_by, '') AS operated_by, m.merged_into_candidate_id "
            "FROM knowledge_candidates k LEFT JOIN knowledge_candidate_management m "
            "ON m.knowledge_candidate_id=k.knowledge_candidate_id"
        )
        params: list[Any] = []
        clauses: list[str] = []
        if status:
            clauses.append("k.status=?")
            params.append(status)
        if statuses:
            normalized = [str(value).upper() for value in statuses]
            effective = (
                "CASE WHEN COALESCE(m.management_state, 'ACTIVE')='ACTIVE' "
                "THEN k.status ELSE m.management_state END"
            )
            clauses.append(f"{effective} IN ({','.join('?' for _ in normalized)})")
            params.extend(normalized)
        if str(search or "").strip():
            clauses.append("(instr(k.title, ?) > 0 OR instr(k.summary, ?) > 0 OR instr(k.category, ?) > 0 OR instr(k.tags, ?) > 0)")
            params.extend([str(search).strip()] * 4)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += (
            " ORDER BY CASE source_trust_level WHEN 'S' THEN 1 WHEN 'A' THEN 2 "
            "WHEN 'B' THEN 3 ELSE 4 END, k.knowledge_candidate_id DESC LIMIT ? OFFSET ?"
        )
        params.extend([max(1, int(limit)), max(0, int(offset))])
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(query, params).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["base_status"] = item["status"]
                if item.get("management_state") != "ACTIVE":
                    item["status"] = item["management_state"]
                item["structured_payload"] = json.loads(item.pop("structured_payload_json"))
                item["sources"] = [
                    dict(source) for source in connection.execute(
                        "SELECT * FROM knowledge_candidate_sources WHERE knowledge_candidate_id=?",
                        (int(item["knowledge_candidate_id"]),),
                    )
                ]
                result.append(item)
            return result

    def count_knowledge_candidates(
        self, *, statuses: Sequence[str] | None = None, search: str = ""
    ) -> int:
        query = (
            "SELECT COUNT(*) FROM knowledge_candidates k LEFT JOIN knowledge_candidate_management m "
            "ON m.knowledge_candidate_id=k.knowledge_candidate_id"
        )
        clauses: list[str] = []
        params: list[Any] = []
        if statuses:
            normalized = [str(value).upper() for value in statuses]
            effective = "CASE WHEN COALESCE(m.management_state, 'ACTIVE')='ACTIVE' THEN k.status ELSE m.management_state END"
            clauses.append(f"{effective} IN ({','.join('?' for _ in normalized)})")
            params.extend(normalized)
        if str(search or "").strip():
            clauses.append("(instr(k.title, ?) > 0 OR instr(k.summary, ?) > 0 OR instr(k.category, ?) > 0 OR instr(k.tags, ?) > 0)")
            params.extend([str(search).strip()] * 4)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        with connect_runtime_database(self.database_path) as connection:
            return int(connection.execute(query, params).fetchone()[0])

    def soft_delete_knowledge_candidates(
        self, candidate_ids: Sequence[int], *, reason: str, operated_by: str = "USER"
    ) -> dict[str, Any]:
        ids = list(dict.fromkeys(int(value) for value in candidate_ids))
        if not ids:
            raise ValueError("没有选择候选知识")
        reason_text = str(reason or "用户删除候选").strip()
        changed = 0
        with connect_runtime_database(self.database_path) as connection:
            for candidate_id in ids:
                row = connection.execute(
                    "SELECT status FROM knowledge_candidates WHERE knowledge_candidate_id=?",
                    (candidate_id,),
                ).fetchone()
                if row is None:
                    continue
                if str(row["status"]) == "CONFIRMED":
                    raise ValueError(f"候选 #{candidate_id} 已审核通过，不能从候选页删除")
                current = connection.execute(
                    "SELECT management_state FROM knowledge_candidate_management WHERE knowledge_candidate_id=?",
                    (candidate_id,),
                ).fetchone()
                from_state = str(current["management_state"]) if current else "ACTIVE"
                connection.execute(
                    """
                    INSERT INTO knowledge_candidate_management(
                        knowledge_candidate_id, management_state, deleted_at,
                        delete_reason, operated_by
                    ) VALUES(?, 'DELETED', strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), ?, ?)
                    ON CONFLICT(knowledge_candidate_id) DO UPDATE SET
                        management_state='DELETED',
                        deleted_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                        delete_reason=excluded.delete_reason,
                        operated_by=excluded.operated_by,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    """,
                    (candidate_id, reason_text, str(operated_by or "USER")),
                )
                connection.execute(
                    "INSERT INTO knowledge_candidate_management_events(knowledge_candidate_id, event_type, from_state, to_state, reason, operated_by) "
                    "VALUES(?, 'SOFT_DELETE', ?, 'DELETED', ?, ?)",
                    (candidate_id, from_state, reason_text, str(operated_by or "USER")),
                )
                connection.execute(
                    "UPDATE knowledge_documents SET review_status='REJECTED', reviewed_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                    "WHERE knowledge_candidate_id=? AND review_status='PENDING'",
                    (candidate_id,),
                )
                changed += 1
        return {"requested": len(ids), "deleted": changed, "status": "DELETED"}

    def merge_fragment_candidates(
        self, candidate_ids: Sequence[int], *, title: str = "", operated_by: str = "USER"
    ) -> dict[str, Any]:
        ids = list(dict.fromkeys(int(value) for value in candidate_ids))
        if len(ids) < 2:
            raise ValueError("至少选择2条同一文章的碎片")
        with connect_runtime_database(self.database_path) as connection:
            placeholders = ",".join("?" for _ in ids)
            rows = connection.execute(
                f"SELECT * FROM knowledge_candidates WHERE knowledge_candidate_id IN ({placeholders}) ORDER BY knowledge_candidate_id",
                ids,
            ).fetchall()
            if len(rows) != len(ids):
                raise ValueError("部分候选碎片不存在")
            decoded = []
            identity_values: set[str] = set()
            for row in rows:
                item = dict(row)
                payload = json.loads(item.pop("structured_payload_json") or "{}")
                source = connection.execute(
                    "SELECT source_url FROM knowledge_candidate_sources WHERE knowledge_candidate_id=? AND source_url<>'' ORDER BY candidate_source_id LIMIT 1",
                    (int(item["knowledge_candidate_id"]),),
                ).fetchone()
                identity = str(payload.get("capture_id") or (source["source_url"] if source else "") or payload.get("page_title") or "")
                if identity:
                    identity_values.add(identity.casefold())
                item["structured_payload"] = payload
                item["source_url"] = str(source["source_url"]) if source else ""
                decoded.append(item)
            if len(identity_values) > 1:
                raise ValueError("所选碎片不属于同一来源、URL或采集批次")
        merged_title = str(title or decoded[0].get("title") or "合并网页知识文档").strip()
        sections = [str(row.get("content") or "").strip() for row in decoded if str(row.get("content") or "").strip()]
        full_text = "\n\n".join(sections)
        if not full_text:
            raise ValueError("所选碎片没有可合并正文")
        document_id = "WEB-MERGED-" + hashlib.sha256(
            ("|".join(map(str, ids)) + full_text).encode("utf-8")
        ).hexdigest()[:20].upper()
        source_url = next((row["source_url"] for row in decoded if row["source_url"]), "")
        capture_id = next((str(row["structured_payload"].get("capture_id") or "") for row in decoded if row["structured_payload"].get("capture_id")), "")
        payload = {
            "candidate_kind": "GUIDE", "target_library": "GUIDE", "title": merged_title,
            "content": full_text, "summary": f"由{len(decoded)}条同源历史碎片智能整理为一篇主知识文档。",
            "source_type": "历史网页碎片合并", "category": str(decoded[0].get("category") or ""),
            "tags": str(decoded[0].get("tags") or ""),
            "source_trust_level": max((str(row.get("source_trust_level") or "C") for row in decoded), key=lambda x: {"S":4,"A":3,"B":2,"C":1}.get(x,0)),
            "source_url": source_url,
            "structured_payload": {
                "document_id": document_id, "capture_id": capture_id,
                "merged_from_candidate_ids": ids, "review_unit": "WHOLE_DOCUMENT",
            },
            "fingerprint": normalized_fingerprint(merged_title, full_text),
        }
        created = self.add_knowledge_candidate(payload)
        merged_id = int(created["knowledge_candidate_id"])
        chunks = []
        for index, content in enumerate(sections):
            chunks.append({
                "chunk_id": f"{document_id}-CHUNK-{index + 1:03d}", "section_id": f"section-{index + 1}",
                "chunk_index": index, "heading": f"原始片段{index + 1}", "content": content,
                "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "estimated_chars": len(content),
            })
        for index, chunk in enumerate(chunks):
            chunk["previous_chunk_id"] = chunks[index - 1]["chunk_id"] if index else ""
            chunk["next_chunk_id"] = chunks[index + 1]["chunk_id"] if index + 1 < len(chunks) else ""
        self.save_knowledge_document({
            "document_id": document_id, "knowledge_candidate_id": merged_id,
            "capture_id": capture_id, "title": merged_title, "source_url": source_url,
            "source_trust_level": payload["source_trust_level"], "category": payload["category"],
            "tags": payload["tags"], "full_text": full_text, "structured_summary": payload["summary"],
            "content_hash": hashlib.sha256(full_text.encode("utf-8")).hexdigest(),
            "review_status": "PENDING", "granularity": "WHOLE_DOCUMENT", "split_mode": "INTERNAL_CHUNKS",
            "section_structure": [{"section_id": f"section-{i+1}", "title": f"原始片段{i+1}"} for i in range(len(chunks))],
            "chunks": chunks,
        })
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                "INSERT INTO knowledge_candidate_management(knowledge_candidate_id, management_state, operated_by) VALUES(?, 'MERGED_PREVIEW', ?) "
                "ON CONFLICT(knowledge_candidate_id) DO UPDATE SET management_state='MERGED_PREVIEW', operated_by=excluded.operated_by, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
                (merged_id, str(operated_by or "USER")),
            )
            connection.execute(
                "INSERT INTO knowledge_candidate_management_events(knowledge_candidate_id, event_type, from_state, to_state, reason, operated_by) "
                "VALUES(?, 'MERGE_PREVIEW_CREATED', 'ACTIVE', 'MERGED_PREVIEW', ?, ?)",
                (merged_id, f"合并{len(ids)}条历史碎片", str(operated_by or "USER")),
            )
            for candidate_id in ids:
                connection.execute(
                    "INSERT INTO knowledge_candidate_management(knowledge_candidate_id, management_state, merged_into_candidate_id, operated_by) VALUES(?, 'MIGRATED', ?, ?) "
                    "ON CONFLICT(knowledge_candidate_id) DO UPDATE SET management_state='MIGRATED', merged_into_candidate_id=excluded.merged_into_candidate_id, operated_by=excluded.operated_by, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
                    (candidate_id, merged_id, str(operated_by or "USER")),
                )
                connection.execute(
                    "INSERT INTO knowledge_candidate_management_events(knowledge_candidate_id, event_type, from_state, to_state, reason, operated_by, related_candidate_id) "
                    "VALUES(?, 'MIGRATED_TO_DOCUMENT', 'ACTIVE', 'MIGRATED', ?, ?, ?)",
                    (candidate_id, f"已合并为主文档 #{merged_id}", str(operated_by or "USER"), merged_id),
                )
        return {
            "knowledge_candidate_id": merged_id, "document_id": document_id,
            "fragment_count": len(ids), "chunk_count": len(chunks), "status": "MERGED_PREVIEW",
        }

    def approved_knowledge_context(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.list_knowledge_candidates(status="CONFIRMED", limit=limit)
        for row in rows:
            document_id = str((row.get("structured_payload") or {}).get("document_id") or "")
            if not document_id:
                continue
            document = self.get_knowledge_document(document_id)
            if document is None:
                continue
            row["document_id"] = document_id
            row["document_chunk_count"] = len(document.get("chunks") or [])
            row["document_child_count"] = len(document.get("children") or [])
            row["document_summary"] = document.get("structured_summary") or row.get("summary")
            row["review_unit"] = "WHOLE_DOCUMENT"
        return rows

    def upsert_web_capture_session(self, payload: Mapping[str, Any]) -> str:
        capture_id = str(payload.get("capture_id") or "").strip()
        if not capture_id:
            raise ValueError("网页采集会话缺少capture_id")
        level = str(payload.get("source_level") or "C").upper()
        if level not in {"S", "A", "B", "C"}:
            raise ValueError("网页采集来源等级不合法")
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO web_capture_sessions(
                    capture_id, current_url, page_title, source_name, source_domain,
                    source_level, started_at, captured_at, completed_at, capture_method,
                    content_scope, selected_region_json, dom_node_json,
                    image_count, text_count, table_count, screenshot_count,
                    final_status, error_text, metadata_json
                ) VALUES(?, ?, ?, ?, ?, ?,
                    COALESCE(NULLIF(?, ''), strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(capture_id) DO UPDATE SET
                    current_url=excluded.current_url,
                    page_title=CASE WHEN excluded.page_title='' THEN web_capture_sessions.page_title ELSE excluded.page_title END,
                    source_name=CASE WHEN excluded.source_name='' THEN web_capture_sessions.source_name ELSE excluded.source_name END,
                    source_domain=CASE WHEN excluded.source_domain='' THEN web_capture_sessions.source_domain ELSE excluded.source_domain END,
                    source_level=excluded.source_level,
                    captured_at=CASE WHEN excluded.captured_at='' THEN web_capture_sessions.captured_at ELSE excluded.captured_at END,
                    completed_at=CASE WHEN excluded.completed_at='' THEN web_capture_sessions.completed_at ELSE excluded.completed_at END,
                    capture_method=CASE
                        WHEN instr(web_capture_sessions.capture_method, excluded.capture_method)>0
                        THEN web_capture_sessions.capture_method
                        ELSE web_capture_sessions.capture_method || '+' || excluded.capture_method END,
                    content_scope=excluded.content_scope,
                    selected_region_json=CASE WHEN excluded.selected_region_json='{}' THEN web_capture_sessions.selected_region_json ELSE excluded.selected_region_json END,
                    dom_node_json=CASE WHEN excluded.dom_node_json='{}' THEN web_capture_sessions.dom_node_json ELSE excluded.dom_node_json END,
                    image_count=MAX(web_capture_sessions.image_count, excluded.image_count),
                    text_count=MAX(web_capture_sessions.text_count, excluded.text_count),
                    table_count=MAX(web_capture_sessions.table_count, excluded.table_count),
                    screenshot_count=MAX(web_capture_sessions.screenshot_count, excluded.screenshot_count),
                    final_status=excluded.final_status,
                    error_text=excluded.error_text,
                    metadata_json=excluded.metadata_json
                """,
                (
                    capture_id,
                    str(payload.get("current_url") or ""),
                    str(payload.get("page_title") or ""),
                    str(payload.get("source_name") or ""),
                    str(payload.get("source_domain") or ""),
                    level,
                    str(payload.get("started_at") or ""),
                    str(payload.get("captured_at") or ""),
                    str(payload.get("completed_at") or ""),
                    str(payload.get("capture_method") or "PAGE_READ"),
                    str(payload.get("content_scope") or "FULL"),
                    _json(payload.get("selected_region") or {}),
                    _json(payload.get("dom_node") or {}),
                    int(payload.get("image_count") or 0),
                    int(payload.get("text_count") or 0),
                    int(payload.get("table_count") or 0),
                    int(payload.get("screenshot_count") or 0),
                    str(payload.get("final_status") or "CREATED"),
                    str(payload.get("error_text") or ""),
                    _json(payload.get("metadata") or {}),
                ),
            )
        return capture_id

    @staticmethod
    def _decode_capture_session(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        item = dict(row)
        item["selected_region"] = json.loads(item.pop("selected_region_json") or "{}")
        item["dom_node"] = json.loads(item.pop("dom_node_json") or "{}")
        item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
        return item

    def get_web_capture_session(self, capture_id: str) -> dict[str, Any] | None:
        with connect_runtime_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM web_capture_sessions WHERE capture_id=?", (str(capture_id),)
            ).fetchone()
            item = self._decode_capture_session(row)
            if item is None:
                return None
            item["items"] = self.list_web_capture_items(str(capture_id), connection=connection)
            item["images"] = self.list_web_capture_images(str(capture_id), connection=connection)
            item["artifacts"] = self.list_web_capture_artifacts(str(capture_id), connection=connection)
            return item

    def list_web_capture_sessions(self, limit: int = 100) -> list[dict[str, Any]]:
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM web_capture_sessions ORDER BY started_at DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
            return [self._decode_capture_session(row) for row in rows if row is not None]

    def save_web_capture_artifact(self, payload: Mapping[str, Any]) -> int:
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO web_capture_artifacts(
                    capture_id, artifact_type, local_path, content_hash, width, height,
                    sequence_no, metadata_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(payload["capture_id"]), str(payload.get("artifact_type") or "DOM"),
                    str(payload.get("local_path") or ""), str(payload.get("content_hash") or ""),
                    int(payload.get("width") or 0), int(payload.get("height") or 0),
                    int(payload.get("sequence_no") or 0), _json(payload.get("metadata") or {}),
                ),
            )
            row = connection.execute(
                "SELECT capture_artifact_id FROM web_capture_artifacts "
                "WHERE capture_id=? AND artifact_type=? AND sequence_no=? AND content_hash=?",
                (
                    str(payload["capture_id"]), str(payload.get("artifact_type") or "DOM"),
                    int(payload.get("sequence_no") or 0), str(payload.get("content_hash") or ""),
                ),
            ).fetchone()
            return int(row["capture_artifact_id"])

    def list_web_capture_artifacts(
        self, capture_id: str, *, connection: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        def load(conn: sqlite3.Connection) -> list[dict[str, Any]]:
            rows = conn.execute(
                "SELECT * FROM web_capture_artifacts WHERE capture_id=? ORDER BY sequence_no, capture_artifact_id",
                (str(capture_id),),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
                result.append(item)
            return result
        if connection is not None:
            return load(connection)
        with connect_runtime_database(self.database_path) as conn:
            return load(conn)

    def save_web_capture_image(self, payload: Mapping[str, Any]) -> str:
        image_id = str(payload.get("image_id") or "").strip()
        if not image_id:
            raise ValueError("采集图片缺少image_id")
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO web_capture_images(
                    image_id, capture_id, original_url, local_path, image_hash,
                    knowledge_candidate_id, caption, context_text, source_url, status
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(capture_id, image_hash, original_url) DO UPDATE SET
                    caption=CASE WHEN excluded.caption='' THEN web_capture_images.caption ELSE excluded.caption END,
                    context_text=CASE WHEN excluded.context_text='' THEN web_capture_images.context_text ELSE excluded.context_text END,
                    local_path=CASE WHEN excluded.local_path='' THEN web_capture_images.local_path ELSE excluded.local_path END
                """,
                (
                    image_id, str(payload["capture_id"]), str(payload.get("original_url") or ""),
                    str(payload.get("local_path") or ""), str(payload.get("image_hash") or ""),
                    payload.get("knowledge_candidate_id"), str(payload.get("caption") or ""),
                    str(payload.get("context_text") or ""), str(payload.get("source_url") or ""),
                    str(payload.get("status") or "TEMPORARY"),
                ),
            )
        return image_id

    def bind_capture_images_to_candidate(
        self, capture_id: str, candidate_id: int, *, image_ids: Sequence[str] | None = None
    ) -> int:
        with connect_runtime_database(self.database_path) as connection:
            if image_ids:
                placeholders = ",".join("?" for _ in image_ids)
                cursor = connection.execute(
                    f"UPDATE web_capture_images SET knowledge_candidate_id=?, status='LINKED' "
                    f"WHERE capture_id=? AND image_id IN ({placeholders})",
                    (int(candidate_id), str(capture_id), *[str(value) for value in image_ids]),
                )
            else:
                cursor = connection.execute(
                    "UPDATE web_capture_images SET knowledge_candidate_id=?, status='LINKED' "
                    "WHERE capture_id=? AND knowledge_candidate_id IS NULL",
                    (int(candidate_id), str(capture_id)),
                )
            return int(cursor.rowcount)

    def list_web_capture_images(
        self, capture_id: str, *, connection: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        def load(conn: sqlite3.Connection) -> list[dict[str, Any]]:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM web_capture_images WHERE capture_id=? ORDER BY created_at, image_id",
                (str(capture_id),),
            ).fetchall()]
        if connection is not None:
            return load(connection)
        with connect_runtime_database(self.database_path) as conn:
            return load(conn)

    def list_candidate_capture_images(self, candidate_id: int) -> list[dict[str, Any]]:
        """Return capture images explicitly bound to one review candidate."""
        with connect_runtime_database(self.database_path) as connection:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM web_capture_images "
                    "WHERE knowledge_candidate_id=? ORDER BY created_at, image_id",
                    (int(candidate_id),),
                ).fetchall()
            ]

    def save_web_capture_item(self, payload: Mapping[str, Any]) -> int:
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO web_capture_items(
                    capture_id, item_index, title, knowledge_type, category, tags,
                    original_text, structured_summary, structured_payload_json,
                    content_hash, review_status, knowledge_candidate_id,
                    duplicate_of_candidate_id, supersedes_candidate_id
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(capture_id, item_index) DO UPDATE SET
                    title=excluded.title, knowledge_type=excluded.knowledge_type,
                    category=excluded.category, tags=excluded.tags,
                    original_text=excluded.original_text,
                    structured_summary=excluded.structured_summary,
                    structured_payload_json=excluded.structured_payload_json,
                    content_hash=excluded.content_hash, review_status=excluded.review_status,
                    knowledge_candidate_id=excluded.knowledge_candidate_id,
                    duplicate_of_candidate_id=excluded.duplicate_of_candidate_id,
                    supersedes_candidate_id=excluded.supersedes_candidate_id,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    str(payload["capture_id"]), int(payload.get("item_index") or 0),
                    str(payload.get("title") or "未命名网页知识"),
                    str(payload.get("knowledge_type") or "GUIDE"),
                    str(payload.get("category") or ""), str(payload.get("tags") or ""),
                    str(payload.get("original_text") or ""),
                    str(payload.get("structured_summary") or ""),
                    _json(payload.get("structured_payload") or {}),
                    str(payload.get("content_hash") or ""),
                    str(payload.get("review_status") or "TEMPORARY"),
                    payload.get("knowledge_candidate_id"), payload.get("duplicate_of_candidate_id"),
                    payload.get("supersedes_candidate_id"),
                ),
            )
            row = connection.execute(
                "SELECT capture_item_id FROM web_capture_items WHERE capture_id=? AND item_index=?",
                (str(payload["capture_id"]), int(payload.get("item_index") or 0)),
            ).fetchone()
            return int(row["capture_item_id"])

    def replace_temporary_capture_items(
        self, capture_id: str, items: Sequence[Mapping[str, Any]]
    ) -> None:
        """Replace preview-only rows before the user submits them for review."""

        with connect_runtime_database(self.database_path) as connection:
            submitted = connection.execute(
                "SELECT COUNT(*) FROM web_capture_items WHERE capture_id=? AND knowledge_candidate_id IS NOT NULL",
                (str(capture_id),),
            ).fetchone()[0]
            if submitted:
                raise ValueError("已经提交审核的采集结果不能重新拆分")
            connection.execute("DELETE FROM web_capture_items WHERE capture_id=?", (str(capture_id),))
            connection.execute(
                "DELETE FROM knowledge_documents WHERE capture_id=? AND knowledge_candidate_id IS NULL",
                (str(capture_id),),
            )
        for item in items:
            self.save_web_capture_item(item)

    def list_web_capture_items(
        self, capture_id: str, *, connection: sqlite3.Connection | None = None
    ) -> list[dict[str, Any]]:
        def load(conn: sqlite3.Connection) -> list[dict[str, Any]]:
            rows = conn.execute(
                "SELECT * FROM web_capture_items WHERE capture_id=? ORDER BY item_index, capture_item_id",
                (str(capture_id),),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["structured_payload"] = json.loads(item.pop("structured_payload_json") or "{}")
                result.append(item)
            return result
        if connection is not None:
            return load(connection)
        with connect_runtime_database(self.database_path) as conn:
            return load(conn)

    def save_knowledge_document(self, payload: Mapping[str, Any]) -> str:
        """Persist one reviewable document and rebuild only its internal index.

        This does not approve the document.  Chunks, children, images and tables
        are retrieval details which always inherit the parent review status.
        """

        document_id = str(payload.get("document_id") or "").strip()
        if not document_id:
            raise ValueError("主知识文档缺少document_id")
        status = str(payload.get("review_status") or "PENDING").upper()
        if status not in {"PENDING", "CONFIRMED", "REFERENCE_ONLY", "REJECTED", "OBSOLETE"}:
            raise ValueError("主知识文档审核状态不合法")
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO knowledge_documents(
                    document_id, knowledge_candidate_id, capture_id, title, subtitle,
                    source_platform, author, publisher_name, source_url, published_at,
                    captured_at, source_trust_level, category, tags, full_text,
                    structured_summary, core_conclusions_json, section_structure_json,
                    image_refs_json, table_refs_json, content_hash, game_version,
                    review_status, version_no, version_status, supersedes_document_id,
                    granularity, split_mode
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id) DO UPDATE SET
                    knowledge_candidate_id=COALESCE(excluded.knowledge_candidate_id, knowledge_documents.knowledge_candidate_id),
                    title=excluded.title, subtitle=excluded.subtitle,
                    source_platform=excluded.source_platform, author=excluded.author,
                    publisher_name=excluded.publisher_name, source_url=excluded.source_url,
                    published_at=excluded.published_at, captured_at=excluded.captured_at,
                    source_trust_level=excluded.source_trust_level, category=excluded.category,
                    tags=excluded.tags, full_text=excluded.full_text,
                    structured_summary=excluded.structured_summary,
                    core_conclusions_json=excluded.core_conclusions_json,
                    section_structure_json=excluded.section_structure_json,
                    image_refs_json=excluded.image_refs_json,
                    table_refs_json=excluded.table_refs_json, content_hash=excluded.content_hash,
                    game_version=excluded.game_version, review_status=excluded.review_status,
                    version_no=excluded.version_no, version_status=excluded.version_status,
                    supersedes_document_id=excluded.supersedes_document_id,
                    granularity=excluded.granularity, split_mode=excluded.split_mode
                """,
                (
                    document_id, payload.get("knowledge_candidate_id"),
                    str(payload.get("capture_id") or ""), str(payload.get("title") or "未命名知识文档"),
                    str(payload.get("subtitle") or ""), str(payload.get("source_platform") or ""),
                    str(payload.get("author") or ""), str(payload.get("publisher_name") or ""),
                    str(payload.get("source_url") or ""), str(payload.get("published_at") or ""),
                    str(payload.get("captured_at") or ""), str(payload.get("source_trust_level") or "C"),
                    str(payload.get("category") or ""), str(payload.get("tags") or ""),
                    str(payload.get("full_text") or ""), str(payload.get("structured_summary") or ""),
                    _json(list(payload.get("core_conclusions") or [])),
                    _json(list(payload.get("section_structure") or [])),
                    _json(list(payload.get("image_refs") or [])),
                    _json(list(payload.get("table_refs") or [])),
                    str(payload.get("content_hash") or ""), str(payload.get("game_version") or ""),
                    status, int(payload.get("version_no") or 1),
                    str(payload.get("version_status") or "CURRENT"),
                    payload.get("supersedes_document_id"),
                    str(payload.get("granularity") or "WHOLE_DOCUMENT"),
                    str(payload.get("split_mode") or "WHOLE"),
                ),
            )
            connection.execute("DELETE FROM knowledge_document_chunks WHERE document_id=?", (document_id,))
            connection.execute("DELETE FROM knowledge_document_children WHERE document_id=?", (document_id,))
            connection.execute("DELETE FROM knowledge_document_tables WHERE document_id=?", (document_id,))
            connection.execute("DELETE FROM knowledge_document_images WHERE document_id=?", (document_id,))
            chunks = [dict(row) for row in payload.get("chunks") or []]
            for index, row in enumerate(chunks):
                connection.execute(
                    """
                    INSERT INTO knowledge_document_chunks(
                        chunk_id, document_id, section_id, chunk_index, heading, content,
                        content_hash, previous_chunk_id, next_chunk_id, estimated_chars,
                        parent_document_status
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(row["chunk_id"]), document_id, str(row.get("section_id") or ""),
                        int(row.get("chunk_index", index)), str(row.get("heading") or ""),
                        str(row.get("content") or ""), str(row.get("content_hash") or ""),
                        str(row.get("previous_chunk_id") or ""), str(row.get("next_chunk_id") or ""),
                        int(row.get("estimated_chars") or len(str(row.get("content") or ""))), status,
                    ),
                )
            for index, row in enumerate(payload.get("children") or []):
                connection.execute(
                    """
                    INSERT INTO knowledge_document_children(
                        child_id, document_id, section_id, child_index, child_type,
                        title, content, structured_payload_json, image_refs_json,
                        parent_document_status
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(row["child_id"]), document_id, str(row.get("section_id") or ""),
                        int(row.get("child_index", index)), str(row.get("child_type") or "ENTRY"),
                        str(row.get("title") or ""), str(row.get("content") or ""),
                        _json(row.get("structured_payload") or {}),
                        _json(list(row.get("image_refs") or [])), status,
                    ),
                )
            for index, row in enumerate(payload.get("tables") or []):
                connection.execute(
                    """
                    INSERT INTO knowledge_document_tables(
                        table_id, document_id, section_id, table_index, title, rows_json,
                        parent_document_status
                    ) VALUES(?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(row["table_id"]), document_id, str(row.get("section_id") or ""),
                        int(row.get("table_index", index)), str(row.get("title") or ""),
                        _json(list(row.get("rows") or [])), status,
                    ),
                )
            for row in payload.get("image_links") or []:
                connection.execute(
                    """
                    INSERT OR REPLACE INTO knowledge_document_images(
                        document_id, image_id, section_id, child_id
                    ) VALUES(?, ?, ?, ?)
                    """,
                    (document_id, str(row["image_id"]), str(row.get("section_id") or ""), str(row.get("child_id") or "")),
                )
        return document_id

    def bind_knowledge_document_candidate(
        self, document_id: str, candidate_id: int, *, supersedes_document_id: str = ""
    ) -> None:
        with connect_runtime_database(self.database_path) as connection:
            existing = connection.execute(
                "SELECT document_id FROM knowledge_documents WHERE knowledge_candidate_id=?",
                (int(candidate_id),),
            ).fetchone()
            if existing is not None and str(existing["document_id"]) != str(document_id):
                # Cross-modal duplicate evidence (URL + screenshots) reuses the
                # already reviewed parent document.  Keep the new capture as
                # evidence and discard only its unreviewed temporary parent.
                connection.execute(
                    "DELETE FROM knowledge_documents WHERE document_id=? AND knowledge_candidate_id IS NULL",
                    (str(document_id),),
                )
                return
            version_no = 1
            if supersedes_document_id:
                previous = connection.execute(
                    "SELECT version_no FROM knowledge_documents WHERE document_id=?",
                    (str(supersedes_document_id),),
                ).fetchone()
                if previous is not None:
                    version_no = int(previous["version_no"] or 1) + 1
            connection.execute(
                "UPDATE knowledge_documents SET knowledge_candidate_id=?, "
                "supersedes_document_id=NULLIF(?, ''), version_no=? WHERE document_id=?",
                (int(candidate_id), str(supersedes_document_id), version_no, str(document_id)),
            )

    def get_knowledge_document(self, document_id: str) -> dict[str, Any] | None:
        with connect_runtime_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM knowledge_documents WHERE document_id=?", (str(document_id),)
            ).fetchone()
            if row is None:
                return None
            item = dict(row)
            for source, target in (
                ("core_conclusions_json", "core_conclusions"),
                ("section_structure_json", "section_structure"),
                ("image_refs_json", "image_refs"),
                ("table_refs_json", "table_refs"),
            ):
                item[target] = json.loads(item.pop(source) or "[]")
            item["chunks"] = [dict(value) for value in connection.execute(
                "SELECT * FROM knowledge_document_chunks WHERE document_id=? ORDER BY chunk_index",
                (str(document_id),),
            )]
            item["children"] = []
            for value in connection.execute(
                "SELECT * FROM knowledge_document_children WHERE document_id=? ORDER BY child_index",
                (str(document_id),),
            ):
                child = dict(value)
                child["structured_payload"] = json.loads(child.pop("structured_payload_json") or "{}")
                child["image_refs"] = json.loads(child.pop("image_refs_json") or "[]")
                item["children"].append(child)
            item["tables"] = []
            for value in connection.execute(
                "SELECT * FROM knowledge_document_tables WHERE document_id=? ORDER BY table_index",
                (str(document_id),),
            ):
                table = dict(value)
                table["rows"] = json.loads(table.pop("rows_json") or "[]")
                item["tables"].append(table)
            return item

    def list_knowledge_documents(
        self, *, review_status: str | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM knowledge_documents"
        params: list[Any] = []
        if review_status:
            query += " WHERE review_status=?"
            params.append(str(review_status))
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(max(1, int(limit)))
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(query, params).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["chunk_count"] = int(connection.execute(
                    "SELECT COUNT(*) FROM knowledge_document_chunks WHERE document_id=?",
                    (item["document_id"],),
                ).fetchone()[0])
                item["child_count"] = int(connection.execute(
                    "SELECT COUNT(*) FROM knowledge_document_children WHERE document_id=?",
                    (item["document_id"],),
                ).fetchone()[0])
                result.append(item)
            return result

    def list_confirmed_guide_metadata(self, *, limit: int = 2000) -> list[dict[str, Any]]:
        """Return confirmed document cards without loading full_text or chunks."""

        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT document_id, title, subtitle, source_platform, author,
                       publisher_name, source_url, published_at, captured_at,
                       source_trust_level, category, tags, structured_summary,
                       content_hash, game_version, review_status, version_no,
                       version_status, created_at, reviewed_at,
                       (SELECT COUNT(*) FROM knowledge_document_chunks c
                        WHERE c.document_id=d.document_id) AS chunk_count,
                       (SELECT COUNT(*) FROM knowledge_document_images i
                        WHERE i.document_id=d.document_id) AS image_count,
                       (SELECT COUNT(*) FROM knowledge_document_tables t
                        WHERE t.document_id=d.document_id) AS table_count
                FROM knowledge_documents d
                WHERE review_status='CONFIRMED' AND version_status='CURRENT'
                ORDER BY reviewed_at DESC, created_at DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_guide_favorites(self) -> set[str]:
        with connect_runtime_database(self.database_path) as connection:
            return {
                str(row["document_key"])
                for row in connection.execute(
                    "SELECT document_key FROM guide_user_preferences WHERE favorite=1"
                )
            }

    def set_guide_favorite(self, document_key: str, favorite: bool) -> None:
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO guide_user_preferences(document_key, favorite)
                VALUES(?, ?)
                ON CONFLICT(document_key) DO UPDATE SET
                    favorite=excluded.favorite,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (str(document_key), 1 if favorite else 0),
            )

    def get_guide_understanding(self, document_key: str) -> dict[str, Any] | None:
        with connect_runtime_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM guide_understandings WHERE document_key=?",
                (str(document_key),),
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["analysis"] = json.loads(result.pop("analysis_json") or "{}")
            result["relations"] = [
                dict(item) for item in connection.execute(
                    """
                    SELECT source_node, relation_type, target_node, weight, evidence
                    FROM guide_knowledge_relations
                    WHERE document_key=? ORDER BY weight DESC, relation_id
                    """,
                    (str(document_key),),
                ).fetchall()
            ]
            return result

    def list_guide_understanding_metadata(self) -> list[dict[str, Any]]:
        """Return the compact derived guide index in one database read."""

        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT document_key, content_hash, topic, analysis_json, updated_at
                FROM guide_understandings
                ORDER BY document_key
                """
            ).fetchall()
            result: list[dict[str, Any]] = []
            for row in rows:
                item = dict(row)
                try:
                    item["analysis"] = json.loads(item.pop("analysis_json") or "{}")
                except (TypeError, ValueError, json.JSONDecodeError):
                    item["analysis"] = {}
                result.append(item)
            return result

    def upsert_guide_understanding(
        self, payload: Mapping[str, Any], relations: Sequence[Mapping[str, Any]] = ()
    ) -> None:
        document_key = str(payload.get("document_key") or "").strip()
        if not document_key:
            raise ValueError("攻略理解记录缺少document_key")
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO guide_understandings(
                    document_key, document_id, title, content_hash, topic,
                    source_trust_level, published_at, game_version, valid_until,
                    source, analysis_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_key) DO UPDATE SET
                    document_id=excluded.document_id,
                    title=excluded.title,
                    content_hash=excluded.content_hash,
                    topic=excluded.topic,
                    source_trust_level=excluded.source_trust_level,
                    published_at=excluded.published_at,
                    game_version=excluded.game_version,
                    valid_until=excluded.valid_until,
                    source=excluded.source,
                    analysis_json=excluded.analysis_json,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    document_key, str(payload.get("document_id") or ""),
                    str(payload.get("title") or "未命名攻略"),
                    str(payload.get("content_hash") or ""), str(payload.get("topic") or ""),
                    str(payload.get("source_trust_level") or "C"),
                    str(payload.get("published_at") or ""), str(payload.get("game_version") or ""),
                    str(payload.get("valid_until") or ""), str(payload.get("source") or ""),
                    json.dumps(dict(payload.get("analysis") or {}), ensure_ascii=False),
                ),
            )
            connection.execute(
                "DELETE FROM guide_knowledge_relations WHERE document_key=?",
                (document_key,),
            )
            for relation in relations:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO guide_knowledge_relations(
                        document_key, source_node, relation_type, target_node, weight, evidence
                    ) VALUES(?, ?, ?, ?, ?, ?)
                    """,
                    (
                        document_key, str(relation.get("source_node") or ""),
                        str(relation.get("relation_type") or "关联"),
                        str(relation.get("target_node") or ""),
                        float(relation.get("weight") or 1), str(relation.get("evidence") or ""),
                    ),
                )

    def get_guide_topic_summary(self, topic_key: str) -> dict[str, Any] | None:
        with connect_runtime_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM guide_topic_summaries WHERE topic_key=?", (str(topic_key),)
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["synthesis"] = json.loads(result.pop("synthesis_json") or "{}")
            return result

    def upsert_guide_topic_summary(
        self, topic_key: str, source_signature: str, source_count: int,
        synthesis: Mapping[str, Any],
    ) -> None:
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO guide_topic_summaries(
                    topic_key, source_signature, source_count, synthesis_json
                ) VALUES(?, ?, ?, ?)
                ON CONFLICT(topic_key) DO UPDATE SET
                    source_signature=excluded.source_signature,
                    source_count=excluded.source_count,
                    synthesis_json=excluded.synthesis_json,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    str(topic_key), str(source_signature), max(0, int(source_count)),
                    json.dumps(dict(synthesis), ensure_ascii=False),
                ),
            )

    def guide_understanding_counts(self) -> dict[str, int]:
        with connect_runtime_database(self.database_path) as connection:
            return {
                "understandings": int(connection.execute(
                    "SELECT COUNT(*) FROM guide_understandings"
                ).fetchone()[0]),
                "relations": int(connection.execute(
                    "SELECT COUNT(*) FROM guide_knowledge_relations"
                ).fetchone()[0]),
                "topic_summaries": int(connection.execute(
                    "SELECT COUNT(*) FROM guide_topic_summaries"
                ).fetchone()[0]),
            }

    def search_knowledge_documents(self, query: str, *, limit: int = 12) -> list[dict[str, Any]]:
        """Search confirmed chunks, then include adjacent context and parent lineage."""

        query_text = str(query or "").strip()
        tokens = [value for value in re.split(r"\s+", query_text) if value]
        if len(tokens) == 1 and len(tokens[0]) > 8:
            domain_terms = (
                "五开", "装备", "宝宝", "召唤兽", "修炼", "符石", "宝石", "武器",
                "价格", "副本", "活动", "门派", "技能", "投资", "攻略", "维护",
            )
            extracted = [term for term in domain_terms if term in query_text]
            if extracted:
                tokens = extracted
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT c.*, d.title AS document_title, d.source_url, d.author,
                       d.source_platform, d.source_trust_level, d.published_at,
                       d.category, d.tags, d.structured_summary
                FROM knowledge_document_chunks c
                JOIN knowledge_documents d ON d.document_id=c.document_id
                WHERE d.review_status='CONFIRMED' AND d.version_status='CURRENT'
                ORDER BY CASE d.source_trust_level WHEN 'S' THEN 1 WHEN 'A' THEN 2 WHEN 'B' THEN 3 ELSE 4 END,
                         d.created_at DESC, c.chunk_index
                """
            ).fetchall()
            ranked = []
            for row in rows:
                item = dict(row)
                haystack = "\n".join((item["document_title"], item["heading"], item["content"], item["tags"]))
                hits = sum(1 for token in tokens if token.casefold() in haystack.casefold())
                if tokens and not hits:
                    continue
                item["match_score"] = hits
                ranked.append(item)
            ranked.sort(key=lambda item: (-item["match_score"], int(item["chunk_index"])))
            result = []
            for item in ranked[: max(1, int(limit))]:
                neighbors = connection.execute(
                    "SELECT chunk_id, chunk_index, heading, content FROM knowledge_document_chunks "
                    "WHERE document_id=? AND chunk_index BETWEEN ? AND ? ORDER BY chunk_index",
                    (item["document_id"], max(0, int(item["chunk_index"]) - 1), int(item["chunk_index"]) + 1),
                ).fetchall()
                item["context_chunks"] = [dict(value) for value in neighbors]
                result.append(item)
            return result

    def preview_fragment_merges(self, *, limit: int = 5000) -> list[dict[str, Any]]:
        """Build a read-only proposal for old sentence-level candidates."""

        rows = [
            row for row in self.list_knowledge_candidates(limit=limit)
            if row.get("status") == "PENDING"
        ]
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            payload = row.get("structured_payload") or {}
            source_url = next(
                (str(source.get("source_url") or "") for source in row.get("sources") or [] if source.get("source_url")),
                "",
            )
            capture_id = str(payload.get("capture_id") or "")
            page_title = str(payload.get("page_title") or row.get("title") or "")
            if not source_url and not capture_id:
                continue
            key = "|".join((source_url.casefold(), capture_id, page_title.casefold()))
            groups.setdefault(key, []).append(row)
        previews = []
        for key, fragments in groups.items():
            if len(fragments) < 2:
                continue
            combined = "\n\n".join(str(row.get("content") or "") for row in fragments)
            previews.append({
                "group_key": hashlib.sha256(key.encode("utf-8")).hexdigest(),
                "source_url": next((str(source.get("source_url") or "") for source in fragments[0].get("sources") or []), ""),
                "page_title": str((fragments[0].get("structured_payload") or {}).get("page_title") or fragments[0].get("title") or ""),
                "capture_id": str((fragments[0].get("structured_payload") or {}).get("capture_id") or ""),
                "fragment_candidate_ids": [int(row["knowledge_candidate_id"]) for row in fragments],
                "fragment_count": len(fragments),
                "combined_content_hash": hashlib.sha256(combined.encode("utf-8")).hexdigest(),
                "preview_status": "PREVIEW_ONLY",
            })
        return previews

    def save_web_capture_template(self, payload: Mapping[str, Any]) -> int:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise ValueError("采集模板名称不能为空")
        with connect_runtime_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO web_capture_templates(
                    name, source_domain, dom_selector, field_mapping_json,
                    image_rules_json, text_rules_json
                ) VALUES(?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    source_domain=excluded.source_domain, dom_selector=excluded.dom_selector,
                    field_mapping_json=excluded.field_mapping_json,
                    image_rules_json=excluded.image_rules_json,
                    text_rules_json=excluded.text_rules_json,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                RETURNING capture_template_id
                """,
                (
                    name, str(payload.get("source_domain") or ""), str(payload.get("dom_selector") or ""),
                    _json(payload.get("field_mapping") or {}), _json(payload.get("image_rules") or {}),
                    _json(payload.get("text_rules") or {}),
                ),
            )
            return int(cursor.fetchone()["capture_template_id"])

    def list_web_capture_templates(self, source_domain: str = "") -> list[dict[str, Any]]:
        query = "SELECT * FROM web_capture_templates"
        params: list[Any] = []
        if source_domain:
            query += " WHERE source_domain IN ('', ?)"
            params.append(str(source_domain))
        query += " ORDER BY name"
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(query, params).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                for key in ("field_mapping", "image_rules", "text_rules"):
                    item[key] = json.loads(item.pop(f"{key}_json") or "{}")
                result.append(item)
            return result

    def upsert_content_creator_source(self, payload: Mapping[str, Any]) -> int:
        creator_name = str(payload.get("creator_name") or "未署名作者").strip()
        platform = str(payload.get("platform") or "GENERAL_WEB").strip().upper()
        source_type = str(payload.get("source_type") or "GENERAL_WEB").strip().upper()
        trust_level = str(payload.get("trust_level") or "C").strip().upper()
        if source_type not in {"OFFICIAL", "CREATOR_EXPERIENCE", "COMMUNITY", "GENERAL_WEB"}:
            raise ValueError("内容来源类型不合法")
        if trust_level not in {"S", "A", "B", "C"}:
            raise ValueError("作者来源可信等级不合法")
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO content_creator_sources(
                    creator_name,platform,source_type,trust_level,source_domain,
                    notes,article_count
                ) VALUES(?,?,?,?,?,?,1)
                ON CONFLICT(creator_name,platform) DO UPDATE SET
                    source_type=excluded.source_type,
                    trust_level=CASE
                        WHEN content_creator_sources.user_recognition='TRUSTED'
                        THEN content_creator_sources.trust_level
                        ELSE excluded.trust_level END,
                    source_domain=CASE WHEN excluded.source_domain=''
                        THEN content_creator_sources.source_domain ELSE excluded.source_domain END,
                    notes=CASE WHEN excluded.notes=''
                        THEN content_creator_sources.notes ELSE excluded.notes END,
                    article_count=content_creator_sources.article_count+1,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    creator_name, platform, source_type, trust_level,
                    str(payload.get("source_domain") or ""),
                    str(payload.get("notes") or ""),
                ),
            )
            row = connection.execute(
                "SELECT content_creator_id FROM content_creator_sources "
                "WHERE creator_name=? AND platform=?",
                (creator_name, platform),
            ).fetchone()
            return int(row["content_creator_id"])

    def list_content_creator_sources(self, limit: int = 500) -> list[dict[str, Any]]:
        with connect_runtime_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM content_creator_sources "
                "ORDER BY updated_at DESC, content_creator_id DESC LIMIT ?",
                (max(1, min(int(limit), 5000)),),
            ).fetchall()
            return [dict(row) for row in rows]

    def set_content_creator_recognition(
        self, content_creator_id: int, recognition: str, *, note: str = ""
    ) -> None:
        value = str(recognition or "").upper()
        if value not in {"UNSET", "TRUSTED", "NEUTRAL", "DISTRUSTED"}:
            raise ValueError("作者认可状态不合法")
        with connect_runtime_database(self.database_path) as connection:
            connection.execute(
                "UPDATE content_creator_sources SET user_recognition=?, notes=?, "
                "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                "WHERE content_creator_id=?",
                (value, str(note or ""), int(content_creator_id)),
            )

    def counts(self) -> dict[str, int]:
        tables = (
            "sync_runs", "sync_sources", "sync_versions", "sync_conflicts", "team_assets",
            "asset_events", "web_sources", "knowledge_candidates",
            "website_resources",
            "asset_allocation_decisions",
            "knowledge_ingestion_analyses", "knowledge_conflicts",
            "web_capture_sessions", "web_capture_artifacts", "web_capture_images",
            "web_capture_items", "web_capture_templates",
        )
        with connect_runtime_database(self.database_path) as connection:
            return {
                table: int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
                for table in tables
            }
