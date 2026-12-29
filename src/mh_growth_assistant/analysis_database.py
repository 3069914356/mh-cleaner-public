from __future__ import annotations

import sqlite3
from pathlib import Path

from .database import ManagedConnection


ANALYSIS_SCHEMA_VERSION = 29


SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS analysis_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS currency_exchange_rates (
    exchange_rate_id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_coin_wan_amount REAL NOT NULL CHECK (game_coin_wan_amount > 0),
    cny_amount REAL NOT NULL CHECK (cny_amount > 0),
    cny_per_game_coin_wan REAL NOT NULL CHECK (cny_per_game_coin_wan > 0),
    source TEXT NOT NULL,
    effective_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_currency_rates_effective
    ON currency_exchange_rates(effective_at DESC, exchange_rate_id DESC);

CREATE TRIGGER IF NOT EXISTS currency_exchange_rates_no_update
BEFORE UPDATE ON currency_exchange_rates BEGIN
    SELECT RAISE(ABORT, '游戏币兑换比例历史不可覆盖，请新增记录');
END;

CREATE TRIGGER IF NOT EXISTS currency_exchange_rates_no_delete
BEFORE DELETE ON currency_exchange_rates BEGIN
    SELECT RAISE(ABORT, '游戏币兑换比例历史不可删除');
END;

CREATE TABLE IF NOT EXISTS price_records (
    price_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_type TEXT NOT NULL,
    standard_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    item_level INTEGER CHECK (item_level IS NULL OR item_level >= 0),
    attribute_spec TEXT NOT NULL DEFAULT '',
    normalized_spec TEXT NOT NULL DEFAULT '',
    server_name TEXT NOT NULL,
    price_amount REAL NOT NULL CHECK (price_amount >= 0),
    currency TEXT NOT NULL CHECK (currency IN ('CNY', 'GAME_COIN_WAN')),
    primary_currency TEXT NOT NULL DEFAULT 'GAME_COIN_WAN' CHECK (
        primary_currency = 'GAME_COIN_WAN'
    ),
    secondary_currency TEXT NOT NULL DEFAULT 'CNY' CHECK (secondary_currency = 'CNY'),
    game_coin_amount_wan REAL CHECK (
        game_coin_amount_wan IS NULL OR game_coin_amount_wan >= 0
    ),
    cny_equivalent REAL CHECK (cny_equivalent IS NULL OR cny_equivalent >= 0),
    input_currency TEXT NOT NULL DEFAULT 'GAME_COIN_WAN' CHECK (
        input_currency IN ('CNY', 'GAME_COIN_WAN')
    ),
    exchange_rate_id INTEGER REFERENCES currency_exchange_rates(exchange_rate_id),
    quantity REAL NOT NULL DEFAULT 1 CHECK (quantity > 0),
    price_unit TEXT NOT NULL DEFAULT '件',
    observed_date TEXT NOT NULL,
    source TEXT NOT NULL,
    user_note TEXT NOT NULL DEFAULT '',
    raw_text TEXT NOT NULL DEFAULT '',
    history_category TEXT NOT NULL DEFAULT '',
    is_realtime INTEGER NOT NULL DEFAULT 0 CHECK (is_realtime IN (0, 1)),
    credibility_grade TEXT NOT NULL DEFAULT 'C' CHECK (
        credibility_grade IN ('A', 'B', 'C', 'D')
    ),
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'VOID')),
    void_reason TEXT NOT NULL DEFAULT '',
    voided_at TEXT,
    corrects_record_id INTEGER REFERENCES price_records(price_record_id),
    superseded_by_record_id INTEGER REFERENCES price_records(price_record_id),
    confirmed_by_user INTEGER NOT NULL DEFAULT 1 CHECK (confirmed_by_user = 1),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_price_identity
    ON price_records(normalized_name, normalized_spec, server_name, currency, price_unit,
                     status, observed_date DESC);
CREATE INDEX IF NOT EXISTS idx_price_filters
    ON price_records(observed_date DESC, server_name, item_type, status);
CREATE INDEX IF NOT EXISTS idx_price_correction
    ON price_records(corrects_record_id, superseded_by_record_id);

CREATE TRIGGER IF NOT EXISTS price_records_no_delete
BEFORE DELETE ON price_records BEGIN
    SELECT RAISE(ABORT, '价格历史不可删除，只能标记作废或新增修正记录');
END;

CREATE TABLE IF NOT EXISTS market_observations (
    market_observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_kind TEXT NOT NULL CHECK (item_kind IN ('EQUIPMENT', 'PET')),
    item_type TEXT NOT NULL,
    standard_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    attribute_spec TEXT NOT NULL DEFAULT '',
    normalized_spec TEXT NOT NULL DEFAULT '',
    item_level INTEGER CHECK (item_level IS NULL OR item_level >= 0),
    sect_requirement TEXT NOT NULL DEFAULT '',
    primary_attributes TEXT NOT NULL DEFAULT '',
    special_effects TEXT NOT NULL DEFAULT '',
    set_effect TEXT NOT NULL DEFAULT '',
    gem_summary TEXT NOT NULL DEFAULT '',
    growth REAL CHECK (growth IS NULL OR growth >= 0),
    qualification_summary TEXT NOT NULL DEFAULT '',
    skill_count INTEGER CHECK (skill_count IS NULL OR skill_count >= 0),
    skill_combo TEXT NOT NULL DEFAULT '',
    pet_equipment TEXT NOT NULL DEFAULT '',
    game_coin_price_wan REAL NOT NULL CHECK (game_coin_price_wan > 0),
    cny_equivalent REAL NOT NULL CHECK (cny_equivalent > 0),
    input_currency TEXT NOT NULL CHECK (input_currency IN ('CNY', 'GAME_COIN_WAN')),
    exchange_rate_id INTEGER NOT NULL REFERENCES currency_exchange_rates(exchange_rate_id),
    server_name TEXT NOT NULL DEFAULT '',
    observed_at TEXT NOT NULL,
    source TEXT NOT NULL,
    credibility_grade TEXT NOT NULL DEFAULT 'B' CHECK (
        credibility_grade IN ('A', 'B', 'C', 'D')
    ),
    user_note TEXT NOT NULL DEFAULT '',
    raw_text TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_market_observation_search
    ON market_observations(item_kind, normalized_name, item_level, observed_at DESC);

CREATE TRIGGER IF NOT EXISTS market_observations_no_update
BEFORE UPDATE ON market_observations BEGIN
    SELECT RAISE(ABORT, '市场观察历史不可覆盖，请新增记录');
END;

CREATE TRIGGER IF NOT EXISTS market_observations_no_delete
BEFORE DELETE ON market_observations BEGIN
    SELECT RAISE(ABORT, '市场观察历史不可删除');
END;

CREATE TABLE IF NOT EXISTS personal_market_samples (
    market_sample_id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_kind TEXT NOT NULL CHECK (
        item_kind IN ('EQUIPMENT', 'PET', 'RUNE', 'GEM', 'MAGIC_ITEM', 'OTHER_ITEM')
    ),
    item_type TEXT NOT NULL,
    standard_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    feature_json TEXT NOT NULL DEFAULT '{}',
    market_item_fingerprint TEXT NOT NULL,
    layered_match_key TEXT NOT NULL,
    game_coin_price_wan REAL NOT NULL CHECK (game_coin_price_wan > 0),
    cny_equivalent REAL NOT NULL CHECK (cny_equivalent > 0),
    input_currency TEXT NOT NULL CHECK (input_currency IN ('CNY', 'GAME_COIN_WAN')),
    exchange_rate_id INTEGER NOT NULL REFERENCES currency_exchange_rates(exchange_rate_id),
    server_name TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (
        source_type IN (
            'STALL_OBSERVATION', 'USER_PURCHASE', 'USER_SALE',
            'CANGBAOGE_REFERENCE', 'OFFICIAL', 'OTHER_REFERENCE'
        )
    ),
    price_type TEXT NOT NULL CHECK (
        price_type IN ('ASKING_PRICE', 'TRANSACTION_PRICE', 'REFERENCE_PRICE')
    ),
    credibility_grade TEXT NOT NULL CHECK (credibility_grade IN ('A', 'B', 'C', 'D')),
    observed_at TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    user_note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (
        status IN ('ACTIVE', 'CORRECTION', 'VOID')
    ),
    corrects_sample_id INTEGER REFERENCES personal_market_samples(market_sample_id),
    duplicate_of_sample_id INTEGER REFERENCES personal_market_samples(market_sample_id),
    linked_asset_id INTEGER,
    account_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_personal_market_lookup
    ON personal_market_samples(
        server_name, item_kind, layered_match_key, observed_at DESC, market_sample_id DESC
    );
CREATE INDEX IF NOT EXISTS idx_personal_market_fingerprint
    ON personal_market_samples(market_item_fingerprint, game_coin_price_wan, observed_at DESC);

CREATE TRIGGER IF NOT EXISTS personal_market_samples_no_update
BEFORE UPDATE ON personal_market_samples BEGIN
    SELECT RAISE(ABORT, '个人行情历史不可覆盖，请新增纠错或作废记录');
END;

CREATE TRIGGER IF NOT EXISTS personal_market_samples_no_delete
BEFORE DELETE ON personal_market_samples BEGIN
    SELECT RAISE(ABORT, '个人行情历史不可删除');
END;

CREATE TABLE IF NOT EXISTS personal_market_analysis_records (
    market_decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_sample_id INTEGER NOT NULL REFERENCES personal_market_samples(market_sample_id),
    group_id INTEGER,
    judgement TEXT NOT NULL,
    confidence TEXT NOT NULL,
    similarity_tier TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TRIGGER IF NOT EXISTS personal_market_analysis_no_update
BEFORE UPDATE ON personal_market_analysis_records BEGIN
    SELECT RAISE(ABORT, '行情分析历史不可覆盖');
END;

CREATE TRIGGER IF NOT EXISTS personal_market_analysis_no_delete
BEFORE DELETE ON personal_market_analysis_records BEGIN
    SELECT RAISE(ABORT, '行情分析历史不可删除');
END;

CREATE TABLE IF NOT EXISTS personal_market_trade_cycles (
    trade_cycle_id INTEGER PRIMARY KEY AUTOINCREMENT,
    purchase_sample_id INTEGER NOT NULL REFERENCES personal_market_samples(market_sample_id),
    sale_sample_id INTEGER NOT NULL UNIQUE REFERENCES personal_market_samples(market_sample_id),
    gross_profit_wan REAL NOT NULL,
    other_cost_wan REAL NOT NULL DEFAULT 0,
    net_profit_wan REAL NOT NULL,
    profit_rate REAL,
    item_fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS market_purchase_analyses (
    market_analysis_id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_observation_id INTEGER NOT NULL
        REFERENCES market_observations(market_observation_id),
    group_id INTEGER NOT NULL,
    recommended_account_id INTEGER,
    fit_score INTEGER CHECK (fit_score IS NULL OR fit_score BETWEEN 0 AND 100),
    price_judgement TEXT NOT NULL,
    sample_observation_ids_json TEXT NOT NULL DEFAULT '[]',
    sample_price_record_ids_json TEXT NOT NULL DEFAULT '[]',
    guide_document_ids_json TEXT NOT NULL DEFAULT '[]',
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_market_analysis_history
    ON market_purchase_analyses(group_id, created_at DESC, market_analysis_id DESC);

CREATE TRIGGER IF NOT EXISTS market_purchase_analyses_no_update
BEFORE UPDATE ON market_purchase_analyses BEGIN
    SELECT RAISE(ABORT, '购买分析历史不可覆盖，请重新分析');
END;

CREATE TRIGGER IF NOT EXISTS market_purchase_analyses_no_delete
BEFORE DELETE ON market_purchase_analyses BEGIN
    SELECT RAISE(ABORT, '购买分析历史不可删除');
END;

CREATE TABLE IF NOT EXISTS price_reference_snapshots (
    reference_snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    anchor_price_record_id INTEGER NOT NULL REFERENCES price_records(price_record_id),
    normalized_name TEXT NOT NULL,
    normalized_spec TEXT NOT NULL,
    server_name TEXT NOT NULL,
    currency TEXT NOT NULL,
    price_unit TEXT NOT NULL,
    date_from TEXT,
    date_to TEXT,
    sample_count INTEGER NOT NULL CHECK (sample_count >= 1),
    usable_sample_count INTEGER NOT NULL CHECK (usable_sample_count >= 1),
    excluded_record_ids_json TEXT NOT NULL DEFAULT '[]',
    sample_record_ids_json TEXT NOT NULL,
    observation_price REAL,
    median_price REAL,
    range_low REAL,
    range_high REAL,
    confidence TEXT NOT NULL,
    calculation_method TEXT NOT NULL,
    selected_grade TEXT NOT NULL DEFAULT '',
    grade_distribution_json TEXT NOT NULL DEFAULT '{}',
    budget_excluded_count INTEGER NOT NULL DEFAULT 0 CHECK (budget_excluded_count >= 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS activity_rules (
    activity_rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_code TEXT NOT NULL UNIQUE,
    activity_name TEXT NOT NULL,
    activity_type TEXT NOT NULL CHECK (
        activity_type IN ('DAILY', 'NORMAL_DUNGEON', 'HERO_DUNGEON', 'WEEKEND')
    ),
    level_requirement TEXT NOT NULL,
    team_requirement TEXT NOT NULL,
    sect_requirement TEXT NOT NULL,
    cultivation_requirement TEXT NOT NULL,
    pet_requirement TEXT NOT NULL,
    equipment_requirement TEXT NOT NULL,
    time_requirement TEXT NOT NULL,
    risk_level TEXT NOT NULL CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH')),
    min_level INTEGER NOT NULL DEFAULT 0,
    min_team_size INTEGER NOT NULL DEFAULT 5,
    min_core_cultivation INTEGER NOT NULL DEFAULT 0,
    min_equipment_count INTEGER NOT NULL DEFAULT 0,
    min_pet_count INTEGER NOT NULL DEFAULT 0,
    estimated_minutes INTEGER NOT NULL DEFAULT 0,
    source_query TEXT NOT NULL,
    source_document_id TEXT NOT NULL DEFAULT '',
    source_file_name TEXT NOT NULL DEFAULT '',
    source_position TEXT NOT NULL DEFAULT '',
    source_snippet TEXT NOT NULL DEFAULT '',
    source_synced_at TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_activity_type
    ON activity_rules(activity_type, is_active, activity_name);

CREATE TABLE IF NOT EXISTS activity_recommendation_runs (
    recommendation_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    user_goal TEXT NOT NULL,
    snapshot_ids_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('COMPLETED', 'BLOCKED')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS activity_recommendation_results (
    recommendation_result_id INTEGER PRIMARY KEY AUTOINCREMENT,
    recommendation_run_id INTEGER NOT NULL
        REFERENCES activity_recommendation_runs(recommendation_run_id) ON DELETE CASCADE,
    activity_rule_id INTEGER NOT NULL REFERENCES activity_rules(activity_rule_id),
    recommendation_status TEXT NOT NULL CHECK (
        recommendation_status IN ('RECOMMENDED', 'CONDITIONAL', 'NOT_RECOMMENDED')
    ),
    score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
    reason TEXT NOT NULL,
    strengths_json TEXT NOT NULL,
    shortfalls_json TEXT NOT NULL,
    preparation_cost TEXT NOT NULL,
    source_document_id TEXT NOT NULL,
    source_position TEXT NOT NULL,
    UNIQUE (recommendation_run_id, activity_rule_id)
);

CREATE TABLE IF NOT EXISTS activity_facts (
    activity_fact_id INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id TEXT NOT NULL UNIQUE,
    activity_code TEXT NOT NULL,
    activity_name TEXT NOT NULL,
    activity_type TEXT NOT NULL CHECK (
        activity_type IN ('SPECIAL', 'DAILY_ROUTINE', 'DUNGEON', 'CHALLENGE')
    ),
    schedule_kind TEXT NOT NULL CHECK (
        schedule_kind IN ('DATE_RANGE', 'RECURRING_DAILY', 'WEEKDAY', 'REFERENCE_ONLY')
    ),
    start_date TEXT,
    end_date TEXT,
    weekdays_json TEXT NOT NULL DEFAULT '[]',
    time_windows_json TEXT NOT NULL DEFAULT '[]',
    is_limited_event INTEGER NOT NULL DEFAULT 0 CHECK (is_limited_event IN (0, 1)),
    description TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL CHECK (
        source_type IN (
            'OFFICIAL_ANNOUNCEMENT', 'OFFICIAL_ACTIVITY_PAGE',
            'APPROVED_ACTIVITY_RULE', 'USER_CONFIRMED'
        )
    ),
    source_url TEXT NOT NULL,
    source_title TEXT NOT NULL,
    source_published_at TEXT NOT NULL DEFAULT '',
    source_trust_level TEXT NOT NULL CHECK (source_trust_level IN ('S', 'A', 'B', 'C')),
    source_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'EXPIRED')
    ),
    guide_activity_code TEXT NOT NULL DEFAULT '',
    confirmed_by TEXT NOT NULL DEFAULT '',
    confirmed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_activity_facts_day
    ON activity_facts(status, schedule_kind, start_date, end_date, activity_name);
CREATE INDEX IF NOT EXISTS idx_activity_facts_code
    ON activity_facts(activity_code, status);

CREATE TABLE IF NOT EXISTS activity_guide_links (
    activity_guide_link_id INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id TEXT NOT NULL REFERENCES activity_facts(activity_id) ON DELETE CASCADE,
    activity_code TEXT NOT NULL,
    guide_document_id TEXT NOT NULL,
    link_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        link_status IN ('PENDING', 'CONFIRMED', 'REJECTED')
    ),
    match_method TEXT NOT NULL DEFAULT 'EXACT_ACTIVITY_CODE' CHECK (
        match_method = 'EXACT_ACTIVITY_CODE'
    ),
    source_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(activity_id, guide_document_id)
);

CREATE INDEX IF NOT EXISTS idx_activity_guide_links_lookup
    ON activity_guide_links(activity_id, link_status, activity_code);

CREATE TABLE IF NOT EXISTS activity_daily_cache (
    activity_cache_id INTEGER PRIMARY KEY AUTOINCREMENT,
    cache_date TEXT NOT NULL UNIQUE,
    fact_signature TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    refreshed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS activity_fact_audit (
    activity_fact_audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('CREATED', 'UPDATED', 'STATUS_CHANGED')),
    before_json TEXT NOT NULL DEFAULT '{}',
    after_json TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS activity_schedule_rules (
    activity_schedule_rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    schedule_rule_key TEXT NOT NULL UNIQUE,
    activity_code TEXT NOT NULL,
    activity_name TEXT NOT NULL,
    activity_type TEXT NOT NULL CHECK (
        activity_type IN ('WEEKLY', 'MONTHLY_SUNDAY', 'DAILY_RESIDENT')
    ),
    weekdays_json TEXT NOT NULL DEFAULT '[]',
    time_windows_json TEXT NOT NULL DEFAULT '[]',
    month_rule TEXT NOT NULL DEFAULT 'ANY',
    week_of_month_json TEXT NOT NULL DEFAULT '[]',
    guild_battle_condition TEXT NOT NULL DEFAULT 'ANY' CHECK (
        guild_battle_condition IN ('ANY', 'GUILD_WEEK', 'NON_GUILD_WEEK')
    ),
    all_day INTEGER NOT NULL DEFAULT 0 CHECK (all_day IN (0, 1)),
    reward_level TEXT NOT NULL DEFAULT 'B' CHECK (reward_level IN ('S', 'A', 'B')),
    reward_summary TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL,
    source_url TEXT NOT NULL,
    source_title TEXT NOT NULL,
    source_trust_level TEXT NOT NULL CHECK (source_trust_level IN ('S', 'A', 'B', 'C')),
    guide_document_id TEXT NOT NULL DEFAULT '',
    source_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'EXPIRED')
    ),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_activity_schedule_day
    ON activity_schedule_rules(status, activity_type, activity_code);

CREATE TABLE IF NOT EXISTS activity_search_sources (
    source_id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL UNIQUE,
    source_type TEXT NOT NULL CHECK (
        source_type IN ('OFFICIAL_ANNOUNCEMENT', 'OFFICIAL_FORUM')
    ),
    trust_level TEXT NOT NULL CHECK (trust_level IN ('S', 'A')),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    last_checked_at TEXT,
    last_status TEXT NOT NULL DEFAULT 'NEVER',
    last_http_status INTEGER,
    last_error TEXT NOT NULL DEFAULT '',
    last_content_hash TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS activity_update_runs (
    activity_update_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    update_date TEXT NOT NULL UNIQUE,
    trigger_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('RUNNING', 'COMPLETED', 'COMPLETED_WITH_WARNINGS', 'FAILED')
    ),
    source_count INTEGER NOT NULL DEFAULT 0,
    source_success_count INTEGER NOT NULL DEFAULT 0,
    discovered_count INTEGER NOT NULL DEFAULT 0,
    verified_count INTEGER NOT NULL DEFAULT 0,
    rule_fact_count INTEGER NOT NULL DEFAULT 0,
    today_fact_count INTEGER NOT NULL DEFAULT 0,
    tomorrow_fact_count INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL DEFAULT '{}',
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS activity_reminder_cache (
    reminder_cache_id INTEGER PRIMARY KEY AUTOINCREMENT,
    reminder_date TEXT NOT NULL,
    group_id INTEGER NOT NULL,
    fact_signature TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    refreshed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(reminder_date, group_id)
);

CREATE TABLE IF NOT EXISTS provider_credentials (
    credential_id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider_key TEXT NOT NULL,
    provider_name TEXT NOT NULL,
    provider_kind TEXT NOT NULL DEFAULT 'OPENAI_COMPATIBLE',
    auth_scheme TEXT NOT NULL DEFAULT 'BEARER',
    api_base_url TEXT NOT NULL,
    api_key_cipher BLOB NOT NULL,
    api_key_hint TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (provider_key, api_base_url)
);

CREATE INDEX IF NOT EXISTS idx_provider_credentials_active
    ON provider_credentials(is_active, provider_key, api_base_url);

CREATE TABLE IF NOT EXISTS model_profiles (
    model_profile_id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_name TEXT NOT NULL UNIQUE,
    provider_key TEXT NOT NULL DEFAULT '',
    model_id TEXT NOT NULL DEFAULT '',
    credential_id INTEGER REFERENCES provider_credentials(credential_id),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    current_version_id INTEGER,
    connection_status TEXT NOT NULL DEFAULT 'UNTESTED' CHECK (
        connection_status IN ('UNTESTED', 'CONNECTED', 'FAILED')
    ),
    last_connection_test_at TEXT,
    last_connection_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_one_default_model
    ON model_profiles(is_default) WHERE is_default = 1;

CREATE TABLE IF NOT EXISTS model_profile_versions (
    model_version_id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_profile_id INTEGER NOT NULL REFERENCES model_profiles(model_profile_id),
    version_no INTEGER NOT NULL CHECK (version_no >= 1),
    provider_name TEXT NOT NULL,
    provider_kind TEXT NOT NULL DEFAULT 'OPENAI_COMPATIBLE',
    auth_scheme TEXT NOT NULL DEFAULT 'BEARER',
    api_base_url TEXT NOT NULL,
    model_name TEXT NOT NULL,
    model_release TEXT NOT NULL DEFAULT '',
    api_style TEXT NOT NULL DEFAULT 'CHAT_COMPLETIONS' CHECK (
        api_style IN ('CHAT_COMPLETIONS')
    ),
    compatibility_mode TEXT NOT NULL DEFAULT 'AUTO' CHECK (
        compatibility_mode IN ('AUTO', 'OPENAI_STANDARD', 'DEEPSEEK_COMPATIBLE')
    ),
    temperature REAL NOT NULL DEFAULT 0.2 CHECK (temperature BETWEEN 0 AND 2),
    max_output_tokens INTEGER NOT NULL DEFAULT 4000 CHECK (max_output_tokens > 0),
    timeout_seconds INTEGER NOT NULL DEFAULT 90 CHECK (timeout_seconds BETWEEN 1 AND 600),
    retry_count INTEGER NOT NULL DEFAULT 1 CHECK (retry_count BETWEEN 0 AND 5),
    reasoning_effort TEXT NOT NULL DEFAULT '',
    thinking_mode TEXT NOT NULL DEFAULT 'disabled' CHECK (
        thinking_mode IN ('enabled', 'disabled')
    ),
    extra_parameters_json TEXT NOT NULL DEFAULT '{}',
    api_key_cipher BLOB NOT NULL,
    api_key_hint TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (model_profile_id, version_no)
);

CREATE INDEX IF NOT EXISTS idx_model_versions
    ON model_profile_versions(model_profile_id, version_no DESC);

CREATE TABLE IF NOT EXISTS ai_model_catalog (
    model_catalog_id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_profile_id INTEGER NOT NULL
        REFERENCES model_profiles(model_profile_id) ON DELETE CASCADE,
    model_id TEXT NOT NULL,
    model_name TEXT NOT NULL,
    model_type TEXT NOT NULL DEFAULT 'CHAT' CHECK (
        model_type IN ('CHAT', 'FAST', 'REASONING')
    ),
    capability_tags_json TEXT NOT NULL DEFAULT '["chat"]',
    capability_source TEXT NOT NULL DEFAULT 'API_INFERRED',
    owned_by TEXT NOT NULL DEFAULT '',
    provider_created_at TEXT,
    is_available INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0, 1)),
    first_seen_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_seen_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (model_profile_id, model_id)
);

CREATE INDEX IF NOT EXISTS idx_ai_model_catalog_available
    ON ai_model_catalog(model_profile_id, is_available, model_type, model_id);

CREATE TABLE IF NOT EXISTS ai_model_routing_settings (
    setting_id INTEGER PRIMARY KEY CHECK (setting_id = 1),
    selection_mode TEXT NOT NULL DEFAULT 'AUTO' CHECK (
        selection_mode IN ('AUTO', 'MANUAL')
    ),
    manual_model_profile_id INTEGER
        REFERENCES model_profiles(model_profile_id) ON DELETE SET NULL,
    manual_model_id TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS ai_model_usage_records (
    model_usage_id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL DEFAULT '',
    group_id INTEGER,
    task_type TEXT NOT NULL,
    complexity TEXT NOT NULL CHECK (complexity IN ('SIMPLE', 'MEDIUM', 'COMPLEX')),
    model_profile_id INTEGER,
    model_id TEXT NOT NULL,
    requested_provider TEXT NOT NULL DEFAULT '',
    actual_provider TEXT NOT NULL DEFAULT '',
    requested_model_id TEXT NOT NULL DEFAULT '',
    actual_model_id TEXT NOT NULL DEFAULT '',
    selection_mode TEXT NOT NULL,
    selection_reason TEXT NOT NULL DEFAULT '',
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    cache_hit INTEGER NOT NULL DEFAULT 0 CHECK (cache_hit IN (0, 1)),
    success INTEGER NOT NULL DEFAULT 1 CHECK (success IN (0, 1)),
    error_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_ai_model_usage_time
    ON ai_model_usage_records(created_at DESC, model_usage_id DESC);

CREATE TRIGGER IF NOT EXISTS ai_model_usage_no_update
BEFORE UPDATE ON ai_model_usage_records BEGIN
    SELECT RAISE(ABORT, '模型使用记录不可覆盖');
END;

CREATE TRIGGER IF NOT EXISTS ai_model_usage_no_delete
BEFORE DELETE ON ai_model_usage_records BEGIN
    SELECT RAISE(ABORT, '模型使用记录不可删除');
END;

CREATE TABLE IF NOT EXISTS analysis_runs (
    analysis_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    user_goal TEXT NOT NULL,
    model_profile_id INTEGER REFERENCES model_profiles(model_profile_id),
    model_version_id INTEGER REFERENCES model_profile_versions(model_version_id),
    status TEXT NOT NULL CHECK (
        status IN ('PREPARING', 'BLOCKED', 'MODEL_FAILED', 'VALIDATION_FAILED', 'COMPLETED')
    ),
    prompt_rule_version TEXT NOT NULL,
    model_parameters_json TEXT NOT NULL,
    account_snapshot_ids_json TEXT NOT NULL DEFAULT '[]',
    personal_document_ids_json TEXT NOT NULL DEFAULT '[]',
    guide_document_ids_json TEXT NOT NULL DEFAULT '[]',
    price_record_ids_json TEXT NOT NULL DEFAULT '[]',
    investment_ids_json TEXT NOT NULL DEFAULT '[]',
    account_value_record_ids_json TEXT NOT NULL DEFAULT '[]',
    completeness_json TEXT NOT NULL DEFAULT '{}',
    shortfalls_json TEXT NOT NULL DEFAULT '[]',
    evidence_registry_json TEXT NOT NULL DEFAULT '{}',
    raw_model_output TEXT NOT NULL DEFAULT '',
    validation_json TEXT NOT NULL DEFAULT '{}',
    final_output_json TEXT NOT NULL DEFAULT '',
    user_adoption TEXT NOT NULL DEFAULT 'UNDECIDED' CHECK (
        user_adoption IN ('UNDECIDED', 'ADOPTED_A', 'ADOPTED_B', 'ADOPTED_C', 'REJECTED')
    ),
    adopted_at TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_analysis_history
    ON analysis_runs(group_id, created_at DESC, analysis_run_id DESC);

CREATE TRIGGER IF NOT EXISTS completed_analysis_content_immutable
BEFORE UPDATE OF
    group_id, user_goal, model_profile_id, model_version_id, prompt_rule_version,
    model_parameters_json, account_snapshot_ids_json, personal_document_ids_json,
    guide_document_ids_json, price_record_ids_json, investment_ids_json,
    account_value_record_ids_json,
    completeness_json, shortfalls_json, evidence_registry_json, raw_model_output,
    validation_json, final_output_json
ON analysis_runs
WHEN old.status <> 'PREPARING' BEGIN
    SELECT RAISE(ABORT, '已完成的分析内容不可覆盖');
END;

CREATE TABLE IF NOT EXISTS analysis_plans (
    analysis_plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_run_id INTEGER NOT NULL REFERENCES analysis_runs(analysis_run_id) ON DELETE CASCADE,
    plan_code TEXT NOT NULL CHECK (plan_code IN ('A', 'B', 'C')),
    plan_title TEXT NOT NULL,
    plan_summary TEXT NOT NULL,
    confidence TEXT NOT NULL,
    risk_summary TEXT NOT NULL,
    content_json TEXT NOT NULL,
    UNIQUE (analysis_run_id, plan_code)
);

CREATE TABLE IF NOT EXISTS analysis_steps (
    analysis_step_id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_plan_id INTEGER NOT NULL REFERENCES analysis_plans(analysis_plan_id) ON DELETE CASCADE,
    step_order INTEGER NOT NULL CHECK (step_order >= 1),
    action_text TEXT NOT NULL,
    reason TEXT NOT NULL,
    cash_cost TEXT NOT NULL,
    game_coin_cost TEXT NOT NULL,
    time_cost TEXT NOT NULL,
    expected_improvement TEXT NOT NULL,
    risk TEXT NOT NULL,
    confidence TEXT NOT NULL,
    source_ids_json TEXT NOT NULL,
    UNIQUE (analysis_plan_id, step_order)
);

CREATE TABLE IF NOT EXISTS analysis_evidence (
    analysis_evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_run_id INTEGER NOT NULL REFERENCES analysis_runs(analysis_run_id) ON DELETE CASCADE,
    evidence_type TEXT NOT NULL CHECK (
        evidence_type IN (
            'SNAPSHOT', 'PRICE', 'GUIDE', 'INVESTMENT', 'PERSONAL', 'VALUE',
            'RULE', 'PUBLIC', 'SYNC'
        )
    ),
    evidence_external_id TEXT NOT NULL,
    source_position TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    UNIQUE (analysis_run_id, evidence_type, evidence_external_id)
);

CREATE TABLE IF NOT EXISTS growth_tasks (
    growth_task_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    account_id INTEGER,
    task_name TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (
        source_type IN ('AI_SUGGESTION', 'USER_CREATED')
    ),
    related_type TEXT NOT NULL DEFAULT 'OTHER' CHECK (
        related_type IN (
            'ACCOUNT', 'EQUIPMENT', 'PET', 'PET_EQUIPMENT',
            'CULTIVATION', 'RESOURCE', 'OTHER'
        )
    ),
    related_ref TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'YELLOW' CHECK (
        priority IN ('RED', 'YELLOW', 'GREEN')
    ),
    priority_score REAL NOT NULL DEFAULT 50 CHECK (
        priority_score BETWEEN 0 AND 100
    ),
    benefit_score REAL NOT NULL DEFAULT 50 CHECK (benefit_score BETWEEN 0 AND 100),
    cost_score REAL NOT NULL DEFAULT 50 CHECK (cost_score BETWEEN 0 AND 100),
    risk_score REAL NOT NULL DEFAULT 50 CHECK (risk_score BETWEEN 0 AND 100),
    value_impact_score REAL NOT NULL DEFAULT 50 CHECK (
        value_impact_score BETWEEN 0 AND 100
    ),
    scoring_basis_json TEXT NOT NULL DEFAULT '{}',
    current_state TEXT NOT NULL DEFAULT '',
    target_text TEXT NOT NULL,
    estimated_cost_text TEXT NOT NULL DEFAULT '',
    estimated_game_coin_wan REAL CHECK (
        estimated_game_coin_wan IS NULL OR estimated_game_coin_wan >= 0
    ),
    actual_cost_text TEXT NOT NULL DEFAULT '',
    actual_game_coin_wan REAL CHECK (
        actual_game_coin_wan IS NULL OR actual_game_coin_wan >= 0
    ),
    reason TEXT NOT NULL,
    expected_effect TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'NOT_STARTED' CHECK (
        status IN ('NOT_STARTED', 'IN_PROGRESS', 'COMPLETED', 'PAUSED', 'CANCELLED')
    ),
    source_evidence_json TEXT NOT NULL DEFAULT '[]',
    source_analysis_run_id INTEGER REFERENCES analysis_runs(analysis_run_id),
    baseline_snapshot_id INTEGER,
    completion_snapshot_id INTEGER,
    completion_note TEXT NOT NULL DEFAULT '',
    dedup_key TEXT NOT NULL,
    completed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_growth_tasks_group_status
    ON growth_tasks(group_id, status, priority_score DESC, created_at DESC, growth_task_id DESC);
CREATE INDEX IF NOT EXISTS idx_growth_tasks_account
    ON growth_tasks(account_id, created_at DESC, growth_task_id DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_growth_tasks_open_dedup
    ON growth_tasks(group_id, ifnull(account_id, 0), dedup_key)
    WHERE status IN ('NOT_STARTED', 'IN_PROGRESS', 'PAUSED');

CREATE TRIGGER IF NOT EXISTS growth_tasks_no_delete
BEFORE DELETE ON growth_tasks BEGIN
    SELECT RAISE(ABORT, '养成任务历史不可删除，请将任务标记为取消');
END;

CREATE TABLE IF NOT EXISTS growth_task_events (
    task_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    growth_task_id INTEGER NOT NULL REFERENCES growth_tasks(growth_task_id),
    event_type TEXT NOT NULL,
    old_status TEXT,
    new_status TEXT,
    note TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_growth_task_events
    ON growth_task_events(growth_task_id, created_at, task_event_id);

CREATE TRIGGER IF NOT EXISTS growth_task_events_no_update
BEFORE UPDATE ON growth_task_events BEGIN
    SELECT RAISE(ABORT, '养成任务事件历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS growth_task_events_no_delete
BEFORE DELETE ON growth_task_events BEGIN
    SELECT RAISE(ABORT, '养成任务事件历史不可删除');
END;

CREATE TABLE IF NOT EXISTS growth_task_reviews (
    task_review_id INTEGER PRIMARY KEY AUTOINCREMENT,
    growth_task_id INTEGER NOT NULL REFERENCES growth_tasks(growth_task_id),
    before_snapshot_id INTEGER,
    after_snapshot_id INTEGER,
    expected_effect TEXT NOT NULL DEFAULT '',
    actual_effect TEXT NOT NULL,
    result_status TEXT NOT NULL CHECK (
        result_status IN ('ACHIEVED', 'PARTIAL', 'NOT_VERIFIED', 'NOT_ACHIEVED')
    ),
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_growth_task_reviews
    ON growth_task_reviews(growth_task_id, created_at DESC, task_review_id DESC);

CREATE TRIGGER IF NOT EXISTS growth_task_reviews_no_update
BEFORE UPDATE ON growth_task_reviews BEGIN
    SELECT RAISE(ABORT, '任务复盘历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS growth_task_reviews_no_delete
BEFORE DELETE ON growth_task_reviews BEGIN
    SELECT RAISE(ABORT, '任务复盘历史不可删除');
END;

-- V1.2 improvement schemes are advisory plans, not daily tasks and not
-- account facts.  They keep purchasing progress independently from the
-- immutable account/asset history.
CREATE TABLE IF NOT EXISTS improvement_schemes (
    improvement_scheme_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    account_id INTEGER,
    scheme_name TEXT NOT NULL,
    target_text TEXT NOT NULL,
    scheme_type TEXT NOT NULL DEFAULT 'OTHER' CHECK (
        scheme_type IN ('EQUIPMENT', 'PET', 'CULTIVATION', 'RUNE', 'RESOURCE', 'OTHER')
    ),
    budget_game_coin_wan REAL CHECK (
        budget_game_coin_wan IS NULL OR budget_game_coin_wan >= 0
    ),
    budget_note TEXT NOT NULL DEFAULT '',
    expected_benefit TEXT NOT NULL DEFAULT '',
    advisor_reason TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'USER' CHECK (
        source_type IN ('USER', 'AI_ADVICE')
    ),
    source_evidence_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (
        status IN ('DRAFT', 'ACTIVE', 'COMPLETED', 'PAUSED', 'CANCELLED')
    ),
    completed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_improvement_schemes_group_status
    ON improvement_schemes(group_id, status, updated_at DESC, improvement_scheme_id DESC);

CREATE TRIGGER IF NOT EXISTS improvement_schemes_no_delete
BEFORE DELETE ON improvement_schemes BEGIN
    SELECT RAISE(ABORT, '提升方案历史不可删除，请标记为取消');
END;

CREATE TABLE IF NOT EXISTS improvement_procurement_items (
    procurement_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    improvement_scheme_id INTEGER NOT NULL
        REFERENCES improvement_schemes(improvement_scheme_id),
    account_id INTEGER,
    item_type TEXT NOT NULL DEFAULT 'OTHER' CHECK (
        item_type IN ('EQUIPMENT', 'PET', 'RUNE', 'GEM', 'MATERIAL', 'OTHER')
    ),
    item_name TEXT NOT NULL,
    target_spec TEXT NOT NULL DEFAULT '',
    required_quantity REAL NOT NULL DEFAULT 1 CHECK (required_quantity > 0),
    purchased_quantity REAL NOT NULL DEFAULT 0 CHECK (purchased_quantity >= 0),
    quantity_unit TEXT NOT NULL DEFAULT '个',
    estimated_unit_cost_game_coin_wan REAL CHECK (
        estimated_unit_cost_game_coin_wan IS NULL OR estimated_unit_cost_game_coin_wan >= 0
    ),
    actual_cost_game_coin_wan REAL NOT NULL DEFAULT 0 CHECK (
        actual_cost_game_coin_wan >= 0
    ),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'PARTIAL', 'COMPLETED', 'CANCELLED')
    ),
    source TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (improvement_scheme_id, item_name, target_spec)
);

CREATE INDEX IF NOT EXISTS idx_improvement_procurement_scheme
    ON improvement_procurement_items(improvement_scheme_id, status, procurement_item_id);

CREATE TRIGGER IF NOT EXISTS improvement_procurement_no_delete
BEFORE DELETE ON improvement_procurement_items BEGIN
    SELECT RAISE(ABORT, '采购进度不可删除，请标记为取消');
END;

CREATE TABLE IF NOT EXISTS improvement_scheme_events (
    improvement_scheme_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    improvement_scheme_id INTEGER NOT NULL
        REFERENCES improvement_schemes(improvement_scheme_id),
    procurement_item_id INTEGER REFERENCES improvement_procurement_items(procurement_item_id),
    event_type TEXT NOT NULL,
    old_value TEXT NOT NULL DEFAULT '',
    new_value TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_improvement_scheme_events
    ON improvement_scheme_events(improvement_scheme_id, created_at, improvement_scheme_event_id);

CREATE TRIGGER IF NOT EXISTS improvement_scheme_events_no_update
BEFORE UPDATE ON improvement_scheme_events BEGIN
    SELECT RAISE(ABORT, '提升方案事件历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS improvement_scheme_events_no_delete
BEFORE DELETE ON improvement_scheme_events BEGIN
    SELECT RAISE(ABORT, '提升方案事件历史不可删除');
END;

CREATE TABLE IF NOT EXISTS user_decisions (
    user_decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    account_id INTEGER,
    recommendation TEXT NOT NULL,
    user_choice TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    preference_tags_json TEXT NOT NULL DEFAULT '[]',
    source_analysis_run_id INTEGER REFERENCES analysis_runs(analysis_run_id),
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_user_decisions_group
    ON user_decisions(group_id, created_at DESC, user_decision_id DESC);

CREATE TRIGGER IF NOT EXISTS user_decisions_no_update
BEFORE UPDATE ON user_decisions BEGIN
    SELECT RAISE(ABORT, '用户决策历史不可覆盖，请新增记录');
END;
CREATE TRIGGER IF NOT EXISTS user_decisions_no_delete
BEFORE DELETE ON user_decisions BEGIN
    SELECT RAISE(ABORT, '用户决策历史不可删除');
END;

CREATE TABLE IF NOT EXISTS user_behavior_observations (
    observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    conversation_id TEXT NOT NULL DEFAULT '',
    message_id INTEGER,
    category TEXT NOT NULL CHECK (category IN (
        'OUTPUT_PREFERENCE', 'INVESTMENT_STYLE', 'GAME_STYLE',
        'ACTIVITY_INTEREST', 'EQUIPMENT_PREFERENCE', 'RISK_PREFERENCE'
    )),
    preference_key TEXT NOT NULL,
    source_text TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    created_time TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (group_id, message_id, category, preference_key)
);

CREATE INDEX IF NOT EXISTS idx_user_behavior_observations_signal
    ON user_behavior_observations(
        group_id, category, preference_key, created_time DESC, observation_id DESC
    );

CREATE TRIGGER IF NOT EXISTS user_behavior_observations_no_update
BEFORE UPDATE ON user_behavior_observations BEGIN
    SELECT RAISE(ABORT, '用户行为观察记录不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS user_behavior_observations_no_delete
BEFORE DELETE ON user_behavior_observations BEGIN
    SELECT RAISE(ABORT, '用户行为观察记录不可删除');
END;

CREATE TABLE IF NOT EXISTS user_behavior_profiles (
    profile_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    category TEXT NOT NULL CHECK (category IN (
        'OUTPUT_PREFERENCE', 'INVESTMENT_STYLE', 'GAME_STYLE',
        'ACTIVITY_INTEREST', 'EQUIPMENT_PREFERENCE', 'RISK_PREFERENCE'
    )),
    preference_key TEXT NOT NULL,
    preference TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    source TEXT NOT NULL,
    created_time TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    confirmed INTEGER NOT NULL DEFAULT 0 CHECK (confirmed IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'ACTIVE', 'REJECTED', 'REVOKED', 'EXPIRED')
    ),
    support_count INTEGER NOT NULL DEFAULT 0 CHECK (support_count >= 0),
    evidence_json TEXT NOT NULL DEFAULT '[]',
    confirmed_time TEXT,
    rejected_time TEXT,
    revoked_time TEXT,
    updated_time TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_user_behavior_profiles_group
    ON user_behavior_profiles(group_id, status, category, updated_time DESC, profile_id DESC);

CREATE TRIGGER IF NOT EXISTS user_behavior_profiles_no_delete
BEFORE DELETE ON user_behavior_profiles BEGIN
    SELECT RAISE(ABORT, '用户行为画像不可物理删除');
END;

CREATE TABLE IF NOT EXISTS user_behavior_profile_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES user_behavior_profiles(profile_id),
    event_type TEXT NOT NULL CHECK (
        event_type IN ('CANDIDATE_CREATED', 'CONFIRMED', 'REJECTED', 'REVOKED')
    ),
    note TEXT NOT NULL DEFAULT '',
    created_time TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_user_behavior_profile_events
    ON user_behavior_profile_events(profile_id, created_time, event_id);

CREATE TRIGGER IF NOT EXISTS user_behavior_profile_events_no_update
BEFORE UPDATE ON user_behavior_profile_events BEGIN
    SELECT RAISE(ABORT, '用户行为画像审计事件不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS user_behavior_profile_events_no_delete
BEFORE DELETE ON user_behavior_profile_events BEGIN
    SELECT RAISE(ABORT, '用户行为画像审计事件不可删除');
END;

CREATE TABLE IF NOT EXISTS ai_long_term_memory (
    memory_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    memory_key TEXT NOT NULL,
    memory_type TEXT NOT NULL CHECK (
        memory_type IN ('USER_RULES', 'ACCOUNT_FACTS', 'LONG_TERM_GOAL')
    ),
    content_json TEXT NOT NULL,
    source_signature TEXT NOT NULL,
    version_no INTEGER NOT NULL DEFAULT 1 CHECK (version_no >= 1),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (group_id, memory_key)
);

CREATE INDEX IF NOT EXISTS idx_ai_long_term_memory_group
    ON ai_long_term_memory(group_id, memory_type, updated_at DESC);

CREATE TABLE IF NOT EXISTS ai_conversations (
    conversation_id TEXT PRIMARY KEY,
    group_id INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT 'AI顾问对话',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_ai_conversations_group
    ON ai_conversations(group_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS ai_chat_messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES ai_conversations(conversation_id),
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    question_type TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    attachments_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_ai_chat_messages_conversation
    ON ai_chat_messages(conversation_id, message_id);

CREATE TABLE IF NOT EXISTS ai_chat_images (
    image_id TEXT PRIMARY KEY,
    message_id INTEGER NOT NULL REFERENCES ai_chat_messages(message_id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL REFERENCES ai_conversations(conversation_id),
    source_type TEXT NOT NULL DEFAULT 'USER_CHAT_IMAGE',
    original_file_name TEXT NOT NULL,
    local_path TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    mime_type TEXT NOT NULL DEFAULT 'image/png',
    width INTEGER CHECK (width IS NULL OR width > 0),
    height INTEGER CHECK (height IS NULL OR height > 0),
    recognition_status TEXT NOT NULL DEFAULT '',
    confidence REAL,
    ocr_text TEXT NOT NULL DEFAULT '',
    structured_json TEXT NOT NULL DEFAULT '{}',
    linkage_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_ai_chat_images_message
    ON ai_chat_images(message_id, image_id);

CREATE INDEX IF NOT EXISTS idx_ai_chat_images_conversation
    ON ai_chat_images(conversation_id, created_at DESC);

CREATE TABLE IF NOT EXISTS ai_upgrade_analyses (
    ai_upgrade_analysis_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    source_signature TEXT NOT NULL,
    snapshot_ids_json TEXT NOT NULL DEFAULT '[]',
    stage TEXT NOT NULL DEFAULT '',
    priorities_json TEXT NOT NULL DEFAULT '[]',
    report_text TEXT NOT NULL,
    analysis_debug_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'COMPLETED' CHECK (status IN ('COMPLETED', 'FAILED')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_ai_upgrade_analyses_group
    ON ai_upgrade_analyses(group_id, ai_upgrade_analysis_id DESC);

CREATE TABLE IF NOT EXISTS ai_working_memory (
    conversation_id TEXT PRIMARY KEY REFERENCES ai_conversations(conversation_id),
    group_id INTEGER NOT NULL,
    focus_account_ids_json TEXT NOT NULL DEFAULT '[]',
    context_json TEXT NOT NULL DEFAULT '{}',
    source_signature TEXT NOT NULL DEFAULT '',
    expires_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS ai_response_cache (
    cache_key TEXT PRIMARY KEY,
    group_id INTEGER NOT NULL,
    question_type TEXT NOT NULL,
    normalized_question TEXT NOT NULL,
    source_signature TEXT NOT NULL,
    response_text TEXT NOT NULL,
    context_summary_json TEXT NOT NULL DEFAULT '{}',
    prompt_chars INTEGER NOT NULL DEFAULT 0,
    completion_chars INTEGER NOT NULL DEFAULT 0,
    hit_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_used_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    expires_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_response_cache_group
    ON ai_response_cache(group_id, last_used_at DESC);

CREATE TABLE IF NOT EXISTS ai_context_metrics (
    context_metric_id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL DEFAULT '',
    group_id INTEGER NOT NULL,
    question_type TEXT NOT NULL,
    cache_hit INTEGER NOT NULL DEFAULT 0 CHECK (cache_hit IN (0, 1)),
    long_term_memory_hit INTEGER NOT NULL DEFAULT 0 CHECK (long_term_memory_hit IN (0, 1)),
    working_memory_hit INTEGER NOT NULL DEFAULT 0 CHECK (working_memory_hit IN (0, 1)),
    knowledge_search_count INTEGER NOT NULL DEFAULT 0,
    database_query_count INTEGER NOT NULL DEFAULT 0,
    raw_context_chars INTEGER NOT NULL DEFAULT 0,
    prompt_chars INTEGER NOT NULL DEFAULT 0,
    completion_chars INTEGER NOT NULL DEFAULT 0,
    elapsed_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS ai_session_summaries (
    conversation_id TEXT PRIMARY KEY REFERENCES ai_conversations(conversation_id),
    summary_json TEXT NOT NULL DEFAULT '{}',
    covered_through_message_id INTEGER NOT NULL DEFAULT 0,
    source_signature TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS ai_core_context_cache (
    group_id INTEGER PRIMARY KEY,
    source_signature TEXT NOT NULL,
    core_context_json TEXT NOT NULL,
    load_count INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    refreshed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_ai_context_metrics_group
    ON ai_context_metrics(group_id, created_at DESC);

CREATE TABLE IF NOT EXISTS query_route_logs (
    query_route_id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL DEFAULT '',
    group_id INTEGER NOT NULL,
    question_hash TEXT NOT NULL,
    primary_type TEXT NOT NULL CHECK (
        primary_type IN ('ACCOUNT', 'KNOWLEDGE', 'CALCULATION', 'PRICE', 'INVESTMENT')
    ),
    required_sources_json TEXT NOT NULL DEFAULT '[]',
    optional_sources_json TEXT NOT NULL DEFAULT '[]',
    used_sources_json TEXT NOT NULL DEFAULT '[]',
    model_called INTEGER NOT NULL DEFAULT 0 CHECK (model_called IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_query_route_group_time
    ON query_route_logs(group_id, created_at DESC, query_route_id DESC);

CREATE TABLE IF NOT EXISTS investment_analysis_runs (
    investment_analysis_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    account_id INTEGER,
    question TEXT NOT NULL DEFAULT '',
    strategic_goal TEXT NOT NULL DEFAULT 'SELL_GROWTH',
    available_game_coin_wan REAL,
    reserve_floor_game_coin_wan REAL NOT NULL DEFAULT 0,
    recommended_option_id TEXT,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    formula_ids_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL CHECK (status IN ('COMPLETE', 'INSUFFICIENT_DATA', 'BLOCKED')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS investment_analysis_options (
    investment_option_id INTEGER PRIMARY KEY AUTOINCREMENT,
    investment_analysis_id INTEGER NOT NULL
        REFERENCES investment_analysis_runs(investment_analysis_id) ON DELETE CASCADE,
    option_code TEXT NOT NULL,
    option_name TEXT NOT NULL,
    funding_source TEXT NOT NULL DEFAULT '',
    game_coin_cost_wan REAL,
    cash_cost_yuan REAL NOT NULL DEFAULT 0,
    expected_improvement TEXT NOT NULL DEFAULT '',
    expected_value_gain_game_coin_wan REAL,
    roi_value REAL,
    cash_flow_status TEXT NOT NULL DEFAULT 'INSUFFICIENT_DATA',
    operating_capital_impact TEXT NOT NULL DEFAULT '',
    risk_text TEXT NOT NULL DEFAULT '',
    alternative_text TEXT NOT NULL DEFAULT '',
    rank_no INTEGER,
    details_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(investment_analysis_id, option_code)
);

CREATE TABLE IF NOT EXISTS cash_flow_snapshots (
    cash_flow_snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    snapshot_time TEXT NOT NULL,
    available_game_coin_wan REAL,
    reserve_coin_wan REAL,
    warehouse_liquid_value_wan REAL,
    planned_outflow_game_coin_wan REAL NOT NULL DEFAULT 0,
    operating_floor_game_coin_wan REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('SAFE', 'WARNING', 'INSUFFICIENT_DATA')),
    source TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS purchase_decision_records (
    purchase_decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    account_id INTEGER,
    asset_id TEXT NOT NULL DEFAULT '',
    item_type TEXT NOT NULL,
    item_name TEXT NOT NULL,
    game_coin_price_wan REAL,
    suitability_status TEXT NOT NULL CHECK (
        suitability_status IN ('SUITABLE', 'CONDITIONAL', 'UNSUITABLE', 'INSUFFICIENT_DATA')
    ),
    price_status TEXT NOT NULL CHECK (
        price_status IN ('LOW', 'NORMAL', 'HIGH', 'OBSERVATION_ONLY', 'INSUFFICIENT_DATA')
    ),
    cash_flow_status TEXT NOT NULL CHECK (
        cash_flow_status IN ('PASS', 'BLOCKED', 'INSUFFICIENT_DATA')
    ),
    decision TEXT NOT NULL CHECK (
        decision IN ('RECOMMEND', 'CONDITIONAL', 'DO_NOT_BUY', 'INSUFFICIENT_DATA')
    ),
    sample_ids_json TEXT NOT NULL DEFAULT '[]',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS analysis_game_versions (
    analysis_game_version_id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_run_id INTEGER NOT NULL UNIQUE
        REFERENCES analysis_runs(analysis_run_id) ON DELETE CASCADE,
    game_version_id INTEGER NOT NULL,
    version_code TEXT NOT NULL,
    version_name TEXT NOT NULL DEFAULT '',
    impact_json TEXT NOT NULL DEFAULT '{}',
    bound_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS complex_planning_runs (
    complex_planning_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    question TEXT NOT NULL,
    route_type TEXT NOT NULL DEFAULT 'INVESTMENT',
    game_version_code TEXT NOT NULL DEFAULT '',
    tool_plan_json TEXT NOT NULL DEFAULT '[]',
    option_comparison_json TEXT NOT NULL DEFAULT '[]',
    result_status TEXT NOT NULL CHECK (
        result_status IN ('READY', 'INSUFFICIENT_DATA', 'BLOCKED')
    ),
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_complex_planning_group_time
    ON complex_planning_runs(group_id, created_at DESC, complex_planning_run_id DESC);

CREATE TRIGGER IF NOT EXISTS complex_planning_runs_no_update
BEFORE UPDATE ON complex_planning_runs BEGIN
    SELECT RAISE(ABORT, '复杂规划历史不可覆盖');
END;

CREATE TRIGGER IF NOT EXISTS complex_planning_runs_no_delete
BEFORE DELETE ON complex_planning_runs BEGIN
    SELECT RAISE(ABORT, '复杂规划历史不可删除');
END;

CREATE TABLE IF NOT EXISTS daily_boss_briefings (
    briefing_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    report_date TEXT NOT NULL,
    source_signature TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    generation_reason TEXT NOT NULL DEFAULT 'DAILY_STARTUP',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, report_date, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_daily_boss_briefings_group_date
    ON daily_boss_briefings(group_id, report_date DESC, briefing_id DESC);

CREATE TRIGGER IF NOT EXISTS daily_boss_briefings_no_update
BEFORE UPDATE ON daily_boss_briefings BEGIN
    SELECT RAISE(ABORT, '每日老板汇报历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS daily_boss_briefings_no_delete
BEFORE DELETE ON daily_boss_briefings BEGIN
    SELECT RAISE(ABORT, '每日老板汇报历史不可删除');
END;

CREATE TABLE IF NOT EXISTS growth_period_reports (
    growth_report_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    period_type TEXT NOT NULL CHECK (period_type IN ('WEEK', 'MONTH')),
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    source_signature TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, period_type, period_start, period_end, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_growth_period_reports_group
    ON growth_period_reports(group_id, period_type, period_end DESC, growth_report_id DESC);

CREATE TRIGGER IF NOT EXISTS growth_period_reports_no_update
BEFORE UPDATE ON growth_period_reports BEGIN
    SELECT RAISE(ABORT, '成长周报月报不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS growth_period_reports_no_delete
BEFORE DELETE ON growth_period_reports BEGIN
    SELECT RAISE(ABORT, '成长周报月报不可删除');
END;

CREATE TABLE IF NOT EXISTS ai_answer_feedback (
    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    conversation_id TEXT NOT NULL DEFAULT '',
    message_id INTEGER,
    feedback_type TEXT NOT NULL CHECK (
        feedback_type IN ('CORRECT', 'INACCURATE', 'REANALYZE')
    ),
    question TEXT NOT NULL DEFAULT '',
    answer_excerpt TEXT NOT NULL DEFAULT '',
    correction_text TEXT NOT NULL DEFAULT '',
    error_category TEXT NOT NULL DEFAULT '',
    source_signature TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'RECORDED' CHECK (
        status IN ('RECORDED', 'CANDIDATE_CREATED', 'RESOLVED')
    ),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_ai_answer_feedback_group
    ON ai_answer_feedback(group_id, created_at DESC, feedback_id DESC);

CREATE TRIGGER IF NOT EXISTS ai_answer_feedback_no_update
BEFORE UPDATE ON ai_answer_feedback BEGIN
    SELECT RAISE(ABORT, 'AI回答反馈历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS ai_answer_feedback_no_delete
BEFORE DELETE ON ai_answer_feedback BEGIN
    SELECT RAISE(ABORT, 'AI回答反馈历史不可删除');
END;

CREATE TABLE IF NOT EXISTS personal_experience_entries (
    experience_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    feedback_id INTEGER REFERENCES ai_answer_feedback(feedback_id),
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'USER_CORRECTION',
    confidence REAL NOT NULL DEFAULT 0.5 CHECK (confidence BETWEEN 0 AND 1),
    source TEXT NOT NULL DEFAULT 'AI_FEEDBACK',
    source_signature TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'REVOKED')
    ),
    confirmed_at TEXT,
    rejected_at TEXT,
    revoked_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_personal_experience_entries_group
    ON personal_experience_entries(group_id, status, updated_at DESC, experience_id DESC);

CREATE TRIGGER IF NOT EXISTS personal_experience_entries_no_delete
BEFORE DELETE ON personal_experience_entries BEGIN
    SELECT RAISE(ABORT, '个人经验不可物理删除');
END;

CREATE TABLE IF NOT EXISTS model_failover_events (
    failover_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL DEFAULT '',
    group_id INTEGER,
    task_type TEXT NOT NULL DEFAULT '',
    requested_model_id TEXT NOT NULL,
    failed_model_id TEXT NOT NULL,
    fallback_model_id TEXT NOT NULL DEFAULT '',
    failure_reason TEXT NOT NULL,
    fallback_success INTEGER NOT NULL DEFAULT 0 CHECK (fallback_success IN (0, 1)),
    actual_model_id TEXT NOT NULL DEFAULT '',
    latency_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_model_failover_events_time
    ON model_failover_events(created_at DESC, failover_event_id DESC);

CREATE TRIGGER IF NOT EXISTS model_failover_events_no_update
BEFORE UPDATE ON model_failover_events BEGIN
    SELECT RAISE(ABORT, '模型容灾记录不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS model_failover_events_no_delete
BEFORE DELETE ON model_failover_events BEGIN
    SELECT RAISE(ABORT, '模型容灾记录不可删除');
END;

CREATE TABLE IF NOT EXISTS ai_error_cases (
    error_case_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    conversation_id TEXT NOT NULL DEFAULT '',
    question TEXT NOT NULL DEFAULT '',
    original_answer TEXT NOT NULL DEFAULT '',
    user_correction TEXT NOT NULL,
    final_result TEXT NOT NULL DEFAULT '',
    error_category TEXT NOT NULL DEFAULT 'USER_CORRECTION',
    source_signature TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'REVOKED')
    ),
    confirmed_at TEXT,
    rejected_at TEXT,
    revoked_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_ai_error_cases_group_status
    ON ai_error_cases(group_id, status, updated_at DESC, error_case_id DESC);

CREATE TRIGGER IF NOT EXISTS ai_error_cases_no_delete
BEFORE DELETE ON ai_error_cases BEGIN
    SELECT RAISE(ABORT, 'AI错误案例不可物理删除');
END;

-- V8.0 long-term operating intelligence.  These tables live only in the
-- analysis database and never become account facts.
CREATE TABLE IF NOT EXISTS long_term_memory_registry (
    memory_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    memory_category TEXT NOT NULL CHECK (
        memory_category IN (
            'FIXED_PREFERENCE', 'HISTORICAL_DECISION',
            'AI_CORRECTION', 'LONG_TERM_GOAL'
        )
    ),
    title TEXT NOT NULL,
    content_json TEXT NOT NULL DEFAULT '{}',
    source_type TEXT NOT NULL,
    source_ref_id TEXT NOT NULL DEFAULT '',
    source_signature TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0 CHECK (confidence BETWEEN 0 AND 1),
    status TEXT NOT NULL DEFAULT 'CANDIDATE' CHECK (
        status IN ('CANDIDATE', 'CONFIRMED', 'ABANDONED')
    ),
    confirmed_at TEXT,
    abandoned_at TEXT,
    deleted_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, memory_category, source_type, source_ref_id, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_long_term_memory_registry_group
    ON long_term_memory_registry(group_id, status, memory_category, updated_at DESC);

CREATE TRIGGER IF NOT EXISTS long_term_memory_registry_no_delete
BEFORE DELETE ON long_term_memory_registry BEGIN
    SELECT RAISE(ABORT, '长期记忆不可物理删除');
END;

CREATE TABLE IF NOT EXISTS long_term_memory_events (
    memory_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    memory_id INTEGER NOT NULL REFERENCES long_term_memory_registry(memory_id),
    event_type TEXT NOT NULL CHECK (
        event_type IN ('CANDIDATE_CREATED', 'CONFIRMED', 'REVOKED', 'DELETED')
    ),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_long_term_memory_events_memory
    ON long_term_memory_events(memory_id, created_at, memory_event_id);

CREATE TRIGGER IF NOT EXISTS long_term_memory_events_no_update
BEFORE UPDATE ON long_term_memory_events BEGIN
    SELECT RAISE(ABORT, '长期记忆审计事件不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS long_term_memory_events_no_delete
BEFORE DELETE ON long_term_memory_events BEGIN
    SELECT RAISE(ABORT, '长期记忆审计事件不可删除');
END;

CREATE TABLE IF NOT EXISTS operating_predictions (
    prediction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    prediction_type TEXT NOT NULL CHECK (
        prediction_type IN ('GROWTH', 'INVESTMENT', 'EFFICIENCY')
    ),
    horizon_months INTEGER NOT NULL CHECK (horizon_months IN (1, 3, 6)),
    source_signature TEXT NOT NULL,
    facts_json TEXT NOT NULL DEFAULT '{}',
    calculations_json TEXT NOT NULL DEFAULT '{}',
    predictions_json TEXT NOT NULL DEFAULT '{}',
    assumptions_json TEXT NOT NULL DEFAULT '[]',
    risks_json TEXT NOT NULL DEFAULT '[]',
    confidence REAL NOT NULL DEFAULT 0.5 CHECK (confidence BETWEEN 0 AND 1),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, prediction_type, horizon_months, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_operating_predictions_group
    ON operating_predictions(group_id, prediction_type, created_at DESC, prediction_id DESC);

CREATE TRIGGER IF NOT EXISTS operating_predictions_no_update
BEFORE UPDATE ON operating_predictions BEGIN
    SELECT RAISE(ABORT, '经营预测历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS operating_predictions_no_delete
BEFORE DELETE ON operating_predictions BEGIN
    SELECT RAISE(ABORT, '经营预测历史不可删除');
END;

CREATE TABLE IF NOT EXISTS five_open_operating_metrics (
    operating_metric_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    metric_date TEXT NOT NULL,
    revision_no INTEGER NOT NULL DEFAULT 1 CHECK (revision_no >= 1),
    daily_income_game_coin_wan REAL,
    input_cost_game_coin_wan REAL,
    activity_income_game_coin_wan REAL,
    item_income_game_coin_wan REAL,
    resource_consumption_game_coin_wan REAL,
    card_time_cost_game_coin_wan REAL,
    resource_consumption_json TEXT NOT NULL DEFAULT '{}',
    source_evidence_json TEXT NOT NULL DEFAULT '[]',
    time_minutes INTEGER,
    efficiency_score REAL CHECK (efficiency_score IS NULL OR efficiency_score BETWEEN 0 AND 100),
    source TEXT NOT NULL DEFAULT 'USER_CONFIRMED',
    data_source_detail TEXT NOT NULL DEFAULT '',
    activity_name TEXT NOT NULL DEFAULT '',
    data_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        data_status IN ('PENDING', 'CONFIRMED', 'VOID')
    ),
    dedupe_key TEXT NOT NULL DEFAULT '',
    supersedes_metric_id INTEGER REFERENCES five_open_operating_metrics(operating_metric_id),
    void_reason TEXT NOT NULL DEFAULT '',
    voided_at TEXT,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, metric_date, revision_no)
);

CREATE INDEX IF NOT EXISTS idx_five_open_operating_metrics_group
    ON five_open_operating_metrics(group_id, metric_date DESC, revision_no DESC);

CREATE TRIGGER IF NOT EXISTS five_open_operating_metrics_no_update
BEFORE UPDATE ON five_open_operating_metrics BEGIN
    SELECT RAISE(ABORT, '经营指标历史不可覆盖，请新增修订');
END;
CREATE TRIGGER IF NOT EXISTS five_open_operating_metrics_no_delete
BEFORE DELETE ON five_open_operating_metrics BEGIN
    SELECT RAISE(ABORT, '经营指标历史不可删除');
END;

CREATE TABLE IF NOT EXISTS operating_metric_events (
    operating_metric_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    operating_metric_id INTEGER NOT NULL
        REFERENCES five_open_operating_metrics(operating_metric_id),
    group_id INTEGER NOT NULL,
    event_type TEXT NOT NULL CHECK (
        event_type IN ('CREATED', 'IMPORTED', 'REVISED', 'VOIDED', 'DUPLICATE_SKIPPED')
    ),
    before_json TEXT NOT NULL DEFAULT '{}',
    after_json TEXT NOT NULL DEFAULT '{}',
    source TEXT NOT NULL DEFAULT 'USER_CONFIRMED',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_operating_metric_events_record
    ON operating_metric_events(operating_metric_id, created_at, operating_metric_event_id);

CREATE TRIGGER IF NOT EXISTS operating_metric_events_no_update
BEFORE UPDATE ON operating_metric_events BEGIN
    SELECT RAISE(ABORT, '经营数据历史事件不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS operating_metric_events_no_delete
BEFORE DELETE ON operating_metric_events BEGIN
    SELECT RAISE(ABORT, '经营数据历史事件不可删除');
END;

CREATE TABLE IF NOT EXISTS advisor_review_records (
    advisor_review_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    period_type TEXT NOT NULL CHECK (period_type IN ('DAY', 'WEEK', 'MONTH')),
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    source_signature TEXT NOT NULL,
    past_advice_json TEXT NOT NULL DEFAULT '[]',
    actual_execution_json TEXT NOT NULL DEFAULT '[]',
    result_json TEXT NOT NULL DEFAULT '{}',
    evaluation TEXT NOT NULL DEFAULT '待确认',
    next_adjustment_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, period_type, period_start, period_end, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_advisor_review_records_group
    ON advisor_review_records(group_id, period_type, period_end DESC, advisor_review_id DESC);

CREATE TRIGGER IF NOT EXISTS advisor_review_records_no_update
BEFORE UPDATE ON advisor_review_records BEGIN
    SELECT RAISE(ABORT, '顾问复盘历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS advisor_review_records_no_delete
BEFORE DELETE ON advisor_review_records BEGIN
    SELECT RAISE(ABORT, '顾问复盘历史不可删除');
END;

CREATE TABLE IF NOT EXISTS advisor_collaboration_runs (
    collaboration_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    question TEXT NOT NULL,
    route_type TEXT NOT NULL DEFAULT 'TEAM_ANALYSIS',
    source_signature TEXT NOT NULL,
    specialist_outputs_json TEXT NOT NULL DEFAULT '{}',
    cross_check_json TEXT NOT NULL DEFAULT '{}',
    chief_summary_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, question, route_type, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_advisor_collaboration_runs_group
    ON advisor_collaboration_runs(group_id, created_at DESC, collaboration_run_id DESC);

CREATE TRIGGER IF NOT EXISTS advisor_collaboration_runs_no_update
BEFORE UPDATE ON advisor_collaboration_runs BEGIN
    SELECT RAISE(ABORT, '顾问协作历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS advisor_collaboration_runs_no_delete
BEFORE DELETE ON advisor_collaboration_runs BEGIN
    SELECT RAISE(ABORT, '顾问协作历史不可删除');
END;

CREATE TABLE IF NOT EXISTS advisor_decision_outcomes (
    decision_outcome_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    recommendation_source TEXT NOT NULL,
    recommendation_ref_id TEXT NOT NULL DEFAULT '',
    recommendation TEXT NOT NULL,
    user_choice TEXT NOT NULL DEFAULT '',
    final_result TEXT NOT NULL DEFAULT '',
    quality_rating TEXT NOT NULL DEFAULT 'UNRATED' CHECK (
        quality_rating IN ('UNRATED', 'CORRECT', 'GENERAL', 'ERROR')
    ),
    confirmed INTEGER NOT NULL DEFAULT 0 CHECK (confirmed IN (0, 1)),
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    confirmed_at TEXT,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_advisor_decision_outcomes_group
    ON advisor_decision_outcomes(group_id, confirmed, quality_rating, updated_at DESC);

CREATE TRIGGER IF NOT EXISTS advisor_decision_outcomes_no_delete
BEFORE DELETE ON advisor_decision_outcomes BEGIN
    SELECT RAISE(ABORT, '决策质量记录不可物理删除');
END;

CREATE TABLE IF NOT EXISTS operations_risk_alerts (
    risk_alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    risk_type TEXT NOT NULL CHECK (
        risk_type IN ('UPGRADE', 'CASH', 'WASTE', 'STAGNATION')
    ),
    severity TEXT NOT NULL CHECK (severity IN ('S', 'A', 'B')),
    title TEXT NOT NULL,
    reason TEXT NOT NULL,
    advice TEXT NOT NULL,
    source_signature TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (
        status IN ('ACTIVE', 'ACKNOWLEDGED', 'RESOLVED', 'ABANDONED')
    ),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, risk_type, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_operations_risk_alerts_group
    ON operations_risk_alerts(group_id, status, severity, updated_at DESC);

CREATE TRIGGER IF NOT EXISTS operations_risk_alerts_no_delete
BEFORE DELETE ON operations_risk_alerts BEGIN
    SELECT RAISE(ABORT, '经营风险记录不可物理删除');
END;

-- V9.0 intelligent operating decision hub.  V9 extends the V8 records instead
-- of duplicating account facts, long-term memory, reviews or model routing.
CREATE TABLE IF NOT EXISTS strategic_goal_plans (
    strategic_plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    memory_id INTEGER REFERENCES long_term_memory_registry(memory_id),
    goal_title TEXT NOT NULL,
    goal_content TEXT NOT NULL,
    source_signature TEXT NOT NULL,
    stages_json TEXT NOT NULL DEFAULT '[]',
    recommended_route TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'DRAFT' CHECK (
        status IN ('DRAFT', 'ACTIVE', 'REVIEWED', 'ABANDONED')
    ),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, memory_id, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_strategic_goal_plans_group
    ON strategic_goal_plans(group_id, status, updated_at DESC, strategic_plan_id DESC);

CREATE TRIGGER IF NOT EXISTS strategic_goal_plans_no_delete
BEFORE DELETE ON strategic_goal_plans BEGIN
    SELECT RAISE(ABORT, '战略目标计划不可物理删除');
END;

CREATE TABLE IF NOT EXISTS strategy_comparison_runs (
    strategy_comparison_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    question TEXT NOT NULL,
    source_signature TEXT NOT NULL,
    facts_json TEXT NOT NULL DEFAULT '{}',
    route_options_json TEXT NOT NULL DEFAULT '[]',
    recommendation_json TEXT NOT NULL DEFAULT '{}',
    limitations_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, question, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_strategy_comparison_runs_group
    ON strategy_comparison_runs(group_id, created_at DESC, strategy_comparison_id DESC);

CREATE TRIGGER IF NOT EXISTS strategy_comparison_runs_no_update
BEFORE UPDATE ON strategy_comparison_runs BEGIN
    SELECT RAISE(ABORT, '战略路线比较历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS strategy_comparison_runs_no_delete
BEFORE DELETE ON strategy_comparison_runs BEGIN
    SELECT RAISE(ABORT, '战略路线比较历史不可删除');
END;

CREATE TABLE IF NOT EXISTS decision_simulation_runs (
    decision_simulation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    scenario_type TEXT NOT NULL CHECK (
        scenario_type IN ('EQUIPMENT', 'PET', 'CULTIVATION', 'LEVEL')
    ),
    question TEXT NOT NULL DEFAULT '',
    source_signature TEXT NOT NULL,
    facts_json TEXT NOT NULL DEFAULT '{}',
    calculations_json TEXT NOT NULL DEFAULT '{}',
    predictions_json TEXT NOT NULL DEFAULT '{}',
    risks_json TEXT NOT NULL DEFAULT '[]',
    recommendation_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, scenario_type, question, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_decision_simulation_runs_group
    ON decision_simulation_runs(group_id, scenario_type, created_at DESC, decision_simulation_id DESC);

CREATE TRIGGER IF NOT EXISTS decision_simulation_runs_no_update
BEFORE UPDATE ON decision_simulation_runs BEGIN
    SELECT RAISE(ABORT, '决策模拟历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS decision_simulation_runs_no_delete
BEFORE DELETE ON decision_simulation_runs BEGIN
    SELECT RAISE(ABORT, '决策模拟历史不可删除');
END;

CREATE TABLE IF NOT EXISTS decision_validation_events (
    decision_validation_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    decision_outcome_id INTEGER NOT NULL REFERENCES advisor_decision_outcomes(decision_outcome_id),
    group_id INTEGER NOT NULL,
    event_type TEXT NOT NULL CHECK (
        event_type IN (
            'RECOMMENDATION_CREATED', 'EXECUTION_RECORDED',
            'RESULT_CONFIRMED', 'EVALUATED', 'ERROR_CANDIDATE_CREATED'
        )
    ),
    event_payload_json TEXT NOT NULL DEFAULT '{}',
    source TEXT NOT NULL DEFAULT 'USER_CONFIRMED',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_decision_validation_events_outcome
    ON decision_validation_events(decision_outcome_id, created_at, decision_validation_event_id);

CREATE TRIGGER IF NOT EXISTS decision_validation_events_no_update
BEFORE UPDATE ON decision_validation_events BEGIN
    SELECT RAISE(ABORT, '决策验证事件不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS decision_validation_events_no_delete
BEFORE DELETE ON decision_validation_events BEGIN
    SELECT RAISE(ABORT, '决策验证事件不可删除');
END;

CREATE TABLE IF NOT EXISTS proactive_issue_findings (
    proactive_issue_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    issue_type TEXT NOT NULL CHECK (
        issue_type IN ('STAGNATION', 'WASTE', 'INVESTMENT_RISK', 'DATA_GAP', 'OMISSION')
    ),
    severity TEXT NOT NULL CHECK (severity IN ('S', 'A', 'B')),
    title TEXT NOT NULL,
    cause TEXT NOT NULL,
    advice TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    source_signature TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (
        status IN ('ACTIVE', 'ACKNOWLEDGED', 'RESOLVED', 'ABANDONED')
    ),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, issue_type, title, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_proactive_issue_findings_group
    ON proactive_issue_findings(group_id, status, severity, updated_at DESC);

CREATE TRIGGER IF NOT EXISTS proactive_issue_findings_no_delete
BEFORE DELETE ON proactive_issue_findings BEGIN
    SELECT RAISE(ABORT, '主动问题发现记录不可物理删除');
END;

CREATE TABLE IF NOT EXISTS project_health_snapshots (
    project_health_snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    environment TEXT NOT NULL,
    source_signature TEXT NOT NULL,
    health_score REAL NOT NULL CHECK (health_score BETWEEN 0 AND 100),
    health_grade TEXT NOT NULL,
    checks_json TEXT NOT NULL DEFAULT '{}',
    recommendations_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(environment, source_signature)
);

CREATE INDEX IF NOT EXISTS idx_project_health_snapshots_time
    ON project_health_snapshots(environment, created_at DESC, project_health_snapshot_id DESC);

CREATE TRIGGER IF NOT EXISTS project_health_snapshots_no_update
BEFORE UPDATE ON project_health_snapshots BEGIN
    SELECT RAISE(ABORT, '项目健康历史不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS project_health_snapshots_no_delete
BEFORE DELETE ON project_health_snapshots BEGIN
    SELECT RAISE(ABORT, '项目健康历史不可删除');
END;

-- V9.1 evidence index.  It references existing rules, formulas, prices and
-- knowledge documents; it never copies account facts or replaces their stores.
CREATE TABLE IF NOT EXISTS evidence_records (
    evidence_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    evidence_key TEXT NOT NULL,
    version_no INTEGER NOT NULL DEFAULT 1 CHECK (version_no >= 1),
    name TEXT NOT NULL,
    evidence_type TEXT NOT NULL CHECK (
        evidence_type IN (
            'ACCOUNT_FACT', 'EQUIPMENT', 'PET', 'ACCESSORY', 'OPERATIONS',
            'PRICE', 'GAME_RULE', 'FORMULA', 'USER_EXPERIENCE', 'AI_PREDICTION'
        )
    ),
    status TEXT NOT NULL CHECK (
        status IN ('OFFICIAL', 'AUDITED', 'REFERENCE', 'CANDIDATE', 'CONFLICTED', 'EXPIRED')
    ),
    source_file TEXT NOT NULL DEFAULT '',
    source_path TEXT NOT NULL DEFAULT '',
    source_position TEXT NOT NULL DEFAULT '',
    source_date TEXT NOT NULL DEFAULT '',
    game_version TEXT NOT NULL DEFAULT '',
    applicable_level TEXT NOT NULL DEFAULT '',
    applicable_server TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    input_fields_json TEXT NOT NULL DEFAULT '[]',
    output_fields_json TEXT NOT NULL DEFAULT '[]',
    conflict_status TEXT NOT NULL DEFAULT 'CLEAR' CHECK (
        conflict_status IN ('CLEAR', 'CONFLICTED', 'RESOLVED')
    ),
    last_reviewed_at TEXT,
    expires_at TEXT,
    reviewer TEXT NOT NULL DEFAULT '',
    related_models_json TEXT NOT NULL DEFAULT '[]',
    related_questions_json TEXT NOT NULL DEFAULT '[]',
    related_tests_json TEXT NOT NULL DEFAULT '[]',
    confidence_score REAL NOT NULL DEFAULT 0 CHECK (confidence_score BETWEEN 0 AND 1),
    content_hash TEXT NOT NULL,
    supersedes_record_id INTEGER REFERENCES evidence_records(evidence_record_id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(evidence_key, version_no),
    UNIQUE(evidence_key, content_hash)
);

CREATE INDEX IF NOT EXISTS idx_evidence_records_lookup
    ON evidence_records(evidence_type, status, evidence_key, version_no DESC);

CREATE TRIGGER IF NOT EXISTS evidence_records_no_update
BEFORE UPDATE ON evidence_records BEGIN
    SELECT RAISE(ABORT, '证据历史不可覆盖，请新增版本');
END;
CREATE TRIGGER IF NOT EXISTS evidence_records_no_delete
BEFORE DELETE ON evidence_records BEGIN
    SELECT RAISE(ABORT, '证据历史不可删除');
END;

CREATE TABLE IF NOT EXISTS evidence_record_events (
    evidence_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    evidence_record_id INTEGER NOT NULL REFERENCES evidence_records(evidence_record_id),
    event_type TEXT NOT NULL CHECK (
        event_type IN ('CREATED', 'REVIEWED', 'CONFLICTED', 'EXPIRED', 'SUPERSEDED')
    ),
    event_payload_json TEXT NOT NULL DEFAULT '{}',
    source TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_evidence_record_events_record
    ON evidence_record_events(evidence_record_id, created_at, evidence_event_id);

CREATE TRIGGER IF NOT EXISTS evidence_record_events_no_update
BEFORE UPDATE ON evidence_record_events BEGIN
    SELECT RAISE(ABORT, '证据事件不可覆盖');
END;
CREATE TRIGGER IF NOT EXISTS evidence_record_events_no_delete
BEFORE DELETE ON evidence_record_events BEGIN
    SELECT RAISE(ABORT, '证据事件不可删除');
END;
"""


def connect_analysis_database(database_path: Path) -> sqlite3.Connection:
    database_path = Path(database_path).resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10, factory=ManagedConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def initialize_analysis_database(database_path: Path) -> Path:
    database_path = Path(database_path).resolve()
    with connect_analysis_database(database_path) as connection:
        # Reject a database created by a newer program before any schema DDL is
        # executed.  This prevents a failed downgrade launch from partially
        # mutating the database merely by opening it.
        meta_exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='analysis_meta'"
        ).fetchone()
        if meta_exists:
            preflight = connection.execute(
                "SELECT value FROM analysis_meta WHERE key='schema_version'"
            ).fetchone()
            if preflight is not None and int(preflight["value"]) > ANALYSIS_SCHEMA_VERSION:
                raise RuntimeError(
                    "分析库数据库版本不兼容："
                    f"当前 {preflight['value']}，程序 {ANALYSIS_SCHEMA_VERSION}"
                )
        connection.executescript(SCHEMA_SQL)
        connection.execute(
            """
            INSERT INTO currency_exchange_rates(
                game_coin_wan_amount, cny_amount, cny_per_game_coin_wan,
                source, effective_at
            )
            SELECT 100, 7, 0.07, '系统默认（3000万游戏币=210元人民币）',
                   strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE NOT EXISTS (SELECT 1 FROM currency_exchange_rates)
            """
        )
        connection.execute(
            """
            INSERT INTO ai_model_routing_settings(setting_id, selection_mode)
            VALUES (1, 'AUTO')
            ON CONFLICT(setting_id) DO NOTHING
            """
        )
        row = connection.execute(
            "SELECT value FROM analysis_meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is None:
            connection.execute(
                "INSERT INTO analysis_meta(key, value) VALUES('schema_version', ?)",
                (str(ANALYSIS_SCHEMA_VERSION),),
            )
        elif int(row["value"]) > ANALYSIS_SCHEMA_VERSION:
            raise RuntimeError(
                "分析库数据库版本不兼容："
                f"当前 {row['value']}，程序 {ANALYSIS_SCHEMA_VERSION}"
            )
        elif int(row["value"]) < ANALYSIS_SCHEMA_VERSION:
            existing_version = int(row["value"])
            if existing_version < 2:
                columns = {
                    item["name"]
                    for item in connection.execute("PRAGMA table_info(analysis_runs)").fetchall()
                }
                if "account_value_record_ids_json" not in columns:
                    connection.execute(
                        "ALTER TABLE analysis_runs ADD COLUMN "
                        "account_value_record_ids_json TEXT NOT NULL DEFAULT '[]'"
                    )
                table_sql = connection.execute(
                    "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'analysis_evidence'"
                ).fetchone()["sql"]
                if "'VALUE'" not in table_sql:
                    connection.executescript(
                        """
                        CREATE TABLE analysis_evidence_v2 (
                            analysis_evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
                            analysis_run_id INTEGER NOT NULL
                                REFERENCES analysis_runs(analysis_run_id) ON DELETE CASCADE,
                            evidence_type TEXT NOT NULL CHECK (
                                evidence_type IN (
                                    'SNAPSHOT', 'PRICE', 'GUIDE', 'INVESTMENT',
                                    'PERSONAL', 'VALUE'
                                )
                            ),
                            evidence_external_id TEXT NOT NULL,
                            source_position TEXT NOT NULL DEFAULT '',
                            summary TEXT NOT NULL DEFAULT '',
                            UNIQUE (analysis_run_id, evidence_type, evidence_external_id)
                        );
                        INSERT INTO analysis_evidence_v2
                        SELECT * FROM analysis_evidence;
                        DROP TABLE analysis_evidence;
                        ALTER TABLE analysis_evidence_v2 RENAME TO analysis_evidence;
                        """
                    )
                connection.execute("DROP TRIGGER IF EXISTS completed_analysis_content_immutable")
                connection.executescript(
                    """
                    CREATE TRIGGER completed_analysis_content_immutable
                    BEFORE UPDATE OF
                        group_id, user_goal, model_profile_id, model_version_id,
                        prompt_rule_version, model_parameters_json,
                        account_snapshot_ids_json, personal_document_ids_json,
                        guide_document_ids_json, price_record_ids_json,
                        investment_ids_json, account_value_record_ids_json,
                        completeness_json, shortfalls_json, evidence_registry_json,
                        raw_model_output, validation_json, final_output_json
                    ON analysis_runs
                    WHEN old.status <> 'PREPARING' BEGIN
                        SELECT RAISE(ABORT, '已完成的分析内容不可覆盖');
                    END;
                    """
                )
            if existing_version < 3:
                price_columns = {
                    item["name"]
                    for item in connection.execute("PRAGMA table_info(price_records)").fetchall()
                }
                additions = (
                    ("primary_currency", "TEXT NOT NULL DEFAULT 'GAME_COIN_WAN'"),
                    ("secondary_currency", "TEXT NOT NULL DEFAULT 'CNY'"),
                    ("game_coin_amount_wan", "REAL"),
                    ("cny_equivalent", "REAL"),
                    ("input_currency", "TEXT NOT NULL DEFAULT 'GAME_COIN_WAN'"),
                    ("exchange_rate_id", "INTEGER REFERENCES currency_exchange_rates(exchange_rate_id)"),
                )
                for column_name, definition in additions:
                    if column_name not in price_columns:
                        connection.execute(
                            f"ALTER TABLE price_records ADD COLUMN {column_name} {definition}"
                        )
                default_rate = connection.execute(
                    "SELECT * FROM currency_exchange_rates "
                    "ORDER BY effective_at DESC, exchange_rate_id DESC LIMIT 1"
                ).fetchone()
                connection.execute(
                    """
                    UPDATE price_records
                    SET primary_currency = 'GAME_COIN_WAN',
                        secondary_currency = 'CNY',
                        input_currency = currency,
                        game_coin_amount_wan = CASE
                            WHEN currency = 'GAME_COIN_WAN' THEN price_amount
                            ELSE price_amount / ?
                        END,
                        cny_equivalent = CASE
                            WHEN currency = 'CNY' THEN price_amount
                            ELSE price_amount * ?
                        END,
                        exchange_rate_id = ?
                    WHERE game_coin_amount_wan IS NULL
                       OR cny_equivalent IS NULL
                       OR exchange_rate_id IS NULL
                    """,
                    (
                        default_rate["cny_per_game_coin_wan"],
                        default_rate["cny_per_game_coin_wan"],
                        default_rate["exchange_rate_id"],
                    ),
                )
                connection.execute(
                    """
                    UPDATE price_records
                    SET price_amount = game_coin_amount_wan,
                        currency = 'GAME_COIN_WAN'
                    """
                )
            if existing_version < 5:
                # The default exchange-rate insert above may have opened a
                # transaction.  SQLite ignores PRAGMA foreign_keys changes
                # inside a transaction, so close it before rebuilding the
                # self-referencing immutable price history table.
                connection.commit()
                connection.execute("PRAGMA foreign_keys = OFF")
                connection.executescript(
                    """
                    BEGIN IMMEDIATE;
                    DROP TRIGGER IF EXISTS price_records_no_delete;
                    CREATE TABLE price_records_v5 (
                        price_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        item_type TEXT NOT NULL,
                        standard_name TEXT NOT NULL,
                        normalized_name TEXT NOT NULL,
                        attribute_spec TEXT NOT NULL DEFAULT '',
                        normalized_spec TEXT NOT NULL DEFAULT '',
                        server_name TEXT NOT NULL,
                        price_amount REAL NOT NULL CHECK (price_amount >= 0),
                        currency TEXT NOT NULL CHECK (
                            currency IN ('CNY', 'GAME_COIN_WAN')
                        ),
                        primary_currency TEXT NOT NULL DEFAULT 'GAME_COIN_WAN'
                            CHECK (primary_currency = 'GAME_COIN_WAN'),
                        secondary_currency TEXT NOT NULL DEFAULT 'CNY'
                            CHECK (secondary_currency = 'CNY'),
                        game_coin_amount_wan REAL CHECK (
                            game_coin_amount_wan IS NULL OR game_coin_amount_wan >= 0
                        ),
                        cny_equivalent REAL CHECK (
                            cny_equivalent IS NULL OR cny_equivalent >= 0
                        ),
                        input_currency TEXT NOT NULL DEFAULT 'GAME_COIN_WAN' CHECK (
                            input_currency IN ('CNY', 'GAME_COIN_WAN')
                        ),
                        exchange_rate_id INTEGER
                            REFERENCES currency_exchange_rates(exchange_rate_id),
                        quantity REAL NOT NULL DEFAULT 1 CHECK (quantity > 0),
                        price_unit TEXT NOT NULL DEFAULT '件',
                        observed_date TEXT NOT NULL,
                        source TEXT NOT NULL,
                        user_note TEXT NOT NULL DEFAULT '',
                        raw_text TEXT NOT NULL DEFAULT '',
                        history_category TEXT NOT NULL DEFAULT '',
                        is_realtime INTEGER NOT NULL DEFAULT 0
                            CHECK (is_realtime IN (0, 1)),
                        status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (
                            status IN ('ACTIVE', 'VOID')
                        ),
                        void_reason TEXT NOT NULL DEFAULT '',
                        voided_at TEXT,
                        corrects_record_id INTEGER
                            REFERENCES price_records_v5(price_record_id),
                        superseded_by_record_id INTEGER
                            REFERENCES price_records_v5(price_record_id),
                        confirmed_by_user INTEGER NOT NULL DEFAULT 1
                            CHECK (confirmed_by_user = 1),
                        created_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        )
                    );
                    INSERT INTO price_records_v5(
                        price_record_id, item_type, standard_name, normalized_name,
                        attribute_spec, normalized_spec, server_name, price_amount,
                        currency, primary_currency, secondary_currency,
                        game_coin_amount_wan, cny_equivalent, input_currency,
                        exchange_rate_id, quantity, price_unit, observed_date,
                        source, user_note, raw_text, history_category, is_realtime,
                        status, void_reason, voided_at, corrects_record_id,
                        superseded_by_record_id, confirmed_by_user, created_at
                    )
                    SELECT price_record_id, item_type, standard_name, normalized_name,
                           attribute_spec, normalized_spec, server_name, price_amount,
                           currency, primary_currency, secondary_currency,
                           game_coin_amount_wan, cny_equivalent, input_currency,
                           exchange_rate_id, quantity, price_unit, observed_date,
                           source, user_note, raw_text, '', 0,
                           status, void_reason, voided_at, corrects_record_id,
                           superseded_by_record_id, confirmed_by_user, created_at
                    FROM price_records;
                    DROP TABLE price_records;
                    ALTER TABLE price_records_v5 RENAME TO price_records;
                    CREATE INDEX idx_price_identity
                        ON price_records(
                            normalized_name, normalized_spec, server_name, currency,
                            price_unit, status, observed_date DESC
                        );
                    CREATE INDEX idx_price_filters
                        ON price_records(
                            observed_date DESC, server_name, item_type, status
                        );
                    CREATE INDEX idx_price_correction
                        ON price_records(corrects_record_id, superseded_by_record_id);
                    CREATE TRIGGER price_records_no_delete
                    BEFORE DELETE ON price_records BEGIN
                        SELECT RAISE(
                            ABORT,
                            '价格历史不可删除，只能标记作废或新增修正记录'
                        );
                    END;
                    COMMIT;
                    """
                )
                connection.execute("PRAGMA foreign_keys = ON")
                violations = connection.execute("PRAGMA foreign_key_check").fetchall()
                if violations:
                    raise RuntimeError("价格记录结构升级后外键检查失败，已停止使用数据库")
            if existing_version < 6:
                profile_columns = {
                    item["name"]
                    for item in connection.execute("PRAGMA table_info(model_profiles)").fetchall()
                }
                profile_additions = (
                    (
                        "connection_status",
                        "TEXT NOT NULL DEFAULT 'UNTESTED' CHECK "
                        "(connection_status IN ('UNTESTED', 'CONNECTED', 'FAILED'))",
                    ),
                    ("last_connection_test_at", "TEXT"),
                    ("last_connection_error", "TEXT NOT NULL DEFAULT ''"),
                )
                for column_name, definition in profile_additions:
                    if column_name not in profile_columns:
                        connection.execute(
                            f"ALTER TABLE model_profiles ADD COLUMN {column_name} {definition}"
                        )
                version_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(model_profile_versions)"
                    ).fetchall()
                }
                version_additions = (
                    ("reasoning_effort", "TEXT NOT NULL DEFAULT ''"),
                    (
                        "thinking_mode",
                        "TEXT NOT NULL DEFAULT 'disabled' CHECK "
                        "(thinking_mode IN ('enabled', 'disabled'))",
                    ),
                )
                for column_name, definition in version_additions:
                    if column_name not in version_columns:
                        connection.execute(
                            "ALTER TABLE model_profile_versions "
                            f"ADD COLUMN {column_name} {definition}"
                        )
            if existing_version < 8:
                price_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(price_records)"
                    ).fetchall()
                }
                if "item_level" not in price_columns:
                    connection.execute(
                        "ALTER TABLE price_records ADD COLUMN item_level INTEGER"
                    )
            if existing_version < 9:
                price_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(price_records)"
                    ).fetchall()
                }
                if "credibility_grade" not in price_columns:
                    connection.execute(
                        "ALTER TABLE price_records ADD COLUMN credibility_grade "
                        "TEXT NOT NULL DEFAULT 'C' CHECK "
                        "(credibility_grade IN ('A', 'B', 'C', 'D'))"
                    )
                connection.execute(
                    """
                    UPDATE price_records
                    SET credibility_grade = CASE
                        WHEN source LIKE '%成交%' OR history_category LIKE '%成交%' THEN 'A'
                        WHEN source LIKE '%摆摊%' OR history_category LIKE '%摆摊%'
                          OR source LIKE '%观察%' OR history_category LIKE '%观察%' THEN 'B'
                        WHEN source LIKE '%预算%' OR history_category LIKE '%预算%' THEN 'D'
                        ELSE 'C'
                    END
                    """
                )
                market_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(market_observations)"
                    ).fetchall()
                }
                if "credibility_grade" not in market_columns:
                    connection.execute(
                        "ALTER TABLE market_observations ADD COLUMN credibility_grade "
                        "TEXT NOT NULL DEFAULT 'B' CHECK "
                        "(credibility_grade IN ('A', 'B', 'C', 'D'))"
                    )
                reference_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(price_reference_snapshots)"
                    ).fetchall()
                }
                for column_name, definition in (
                    ("selected_grade", "TEXT NOT NULL DEFAULT ''"),
                    ("grade_distribution_json", "TEXT NOT NULL DEFAULT '{}'"),
                    ("budget_excluded_count", "INTEGER NOT NULL DEFAULT 0"),
                ):
                    if column_name not in reference_columns:
                        connection.execute(
                            f"ALTER TABLE price_reference_snapshots ADD COLUMN "
                            f"{column_name} {definition}"
                        )
                task_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(growth_tasks)"
                    ).fetchall()
                }
                for column_name, definition in (
                    ("priority_score", "REAL NOT NULL DEFAULT 50"),
                    ("benefit_score", "REAL NOT NULL DEFAULT 50"),
                    ("cost_score", "REAL NOT NULL DEFAULT 50"),
                    ("risk_score", "REAL NOT NULL DEFAULT 50"),
                    ("value_impact_score", "REAL NOT NULL DEFAULT 50"),
                    ("scoring_basis_json", "TEXT NOT NULL DEFAULT '{}'"),
                ):
                    if column_name not in task_columns:
                        connection.execute(
                            f"ALTER TABLE growth_tasks ADD COLUMN {column_name} {definition}"
                        )
                connection.execute("DROP INDEX IF EXISTS idx_growth_tasks_group_status")
                connection.execute(
                    "CREATE INDEX idx_growth_tasks_group_status ON growth_tasks("
                    "group_id, status, priority_score DESC, created_at DESC, "
                    "growth_task_id DESC)"
                )
            if existing_version < 10:
                connection.executescript(
                    """
                    CREATE TABLE analysis_evidence_v10 (
                        analysis_evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        analysis_run_id INTEGER NOT NULL REFERENCES analysis_runs(analysis_run_id) ON DELETE CASCADE,
                        evidence_type TEXT NOT NULL CHECK (
                            evidence_type IN (
                                'SNAPSHOT', 'PRICE', 'GUIDE', 'INVESTMENT', 'PERSONAL',
                                'VALUE', 'RULE', 'PUBLIC', 'SYNC'
                            )
                        ),
                        evidence_external_id TEXT NOT NULL,
                        source_position TEXT NOT NULL DEFAULT '',
                        summary TEXT NOT NULL DEFAULT '',
                        UNIQUE (analysis_run_id, evidence_type, evidence_external_id)
                    );
                    INSERT INTO analysis_evidence_v10(
                        analysis_evidence_id, analysis_run_id, evidence_type,
                        evidence_external_id, source_position, summary
                    )
                    SELECT analysis_evidence_id, analysis_run_id, evidence_type,
                           evidence_external_id, source_position, summary
                    FROM analysis_evidence;
                    DROP TABLE analysis_evidence;
                    ALTER TABLE analysis_evidence_v10 RENAME TO analysis_evidence;
                    """
                )
            if existing_version < 11:
                version_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(model_profile_versions)"
                    ).fetchall()
                }
                if "compatibility_mode" not in version_columns:
                    connection.execute(
                        "ALTER TABLE model_profile_versions ADD COLUMN "
                        "compatibility_mode TEXT NOT NULL DEFAULT 'AUTO' CHECK ("
                        "compatibility_mode IN ("
                        "'AUTO', 'OPENAI_STANDARD', 'DEEPSEEK_COMPATIBLE'))"
                    )
            if existing_version < 19:
                profile_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(model_profiles)"
                    ).fetchall()
                }
                for column_name, definition in (
                    ("provider_key", "TEXT NOT NULL DEFAULT ''"),
                    ("model_id", "TEXT NOT NULL DEFAULT ''"),
                    (
                        "credential_id",
                        "INTEGER REFERENCES provider_credentials(credential_id)",
                    ),
                ):
                    if column_name not in profile_columns:
                        connection.execute(
                            f"ALTER TABLE model_profiles ADD COLUMN "
                            f"{column_name} {definition}"
                        )

                # Existing installations stored one encrypted key per model
                # version.  Promote the current version to a provider-level
                # credential without ever decrypting or logging that key.
                current_rows = connection.execute(
                    """
                    SELECT p.model_profile_id, v.provider_name, v.api_base_url,
                           v.model_name, v.api_key_cipher, v.api_key_hint
                    FROM model_profiles p
                    JOIN model_profile_versions v
                      ON v.model_version_id = p.current_version_id
                    ORDER BY p.is_default DESC, p.model_profile_id
                    """
                ).fetchall()
                identity_owner: dict[tuple[str, str], int] = {}
                for current in current_rows:
                    provider_key = "".join(
                        character for character in
                        str(current["provider_name"] or "").casefold()
                        if character.isalnum()
                    ) or "provider"
                    base_url = str(current["api_base_url"] or "").rstrip("/")
                    model_id = str(current["model_name"] or "").strip()
                    connection.execute(
                        """
                        INSERT INTO provider_credentials(
                            provider_key, provider_name, api_base_url,
                            api_key_cipher, api_key_hint
                        ) VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(provider_key, api_base_url) DO UPDATE SET
                            provider_name=excluded.provider_name,
                            api_key_cipher=CASE
                                WHEN length(provider_credentials.api_key_cipher)=0
                                THEN excluded.api_key_cipher
                                ELSE provider_credentials.api_key_cipher
                            END,
                            api_key_hint=CASE
                                WHEN provider_credentials.api_key_hint=''
                                THEN excluded.api_key_hint
                                ELSE provider_credentials.api_key_hint
                            END,
                            is_active=1,
                            updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        """,
                        (
                            provider_key,
                            str(current["provider_name"] or ""),
                            base_url,
                            bytes(current["api_key_cipher"]),
                            str(current["api_key_hint"] or ""),
                        ),
                    )
                    credential = connection.execute(
                        "SELECT credential_id FROM provider_credentials "
                        "WHERE provider_key=? AND api_base_url=?",
                        (provider_key, base_url),
                    ).fetchone()
                    identity = (provider_key, model_id)
                    is_duplicate = identity in identity_owner
                    if not is_duplicate:
                        identity_owner[identity] = int(current["model_profile_id"])
                    connection.execute(
                        """
                        UPDATE model_profiles
                        SET provider_key=?, model_id=?, credential_id=?,
                            is_active=CASE WHEN ? THEN 0 ELSE is_active END,
                            is_default=CASE WHEN ? THEN 0 ELSE is_default END
                        WHERE model_profile_id=?
                        """,
                        (
                            provider_key,
                            model_id,
                            int(credential["credential_id"]),
                            int(is_duplicate),
                            int(is_duplicate),
                            int(current["model_profile_id"]),
                        ),
                    )
                connection.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_model_provider_identity "
                    "ON model_profiles(provider_key, model_id) "
                    "WHERE provider_key <> '' AND model_id <> '' AND is_active = 1"
                )
            if existing_version < 20:
                usage_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(ai_model_usage_records)"
                    ).fetchall()
                }
                if "requested_model_id" not in usage_columns:
                    connection.execute(
                        "ALTER TABLE ai_model_usage_records ADD COLUMN "
                        "requested_model_id TEXT NOT NULL DEFAULT ''"
                    )
                if "actual_model_id" not in usage_columns:
                    connection.execute(
                        "ALTER TABLE ai_model_usage_records ADD COLUMN "
                        "actual_model_id TEXT NOT NULL DEFAULT ''"
                    )
                # Usage rows are append-only audit records.  Existing rows keep
                # the legacy ``model_id`` value and blank V4.6 columns; readers
                # already fall back to ``model_id`` for those rows.
            if existing_version < 21:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS activity_facts (
                        activity_fact_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        activity_id TEXT NOT NULL UNIQUE,
                        activity_code TEXT NOT NULL,
                        activity_name TEXT NOT NULL,
                        activity_type TEXT NOT NULL CHECK (
                            activity_type IN ('SPECIAL', 'DAILY_ROUTINE', 'DUNGEON', 'CHALLENGE')
                        ),
                        schedule_kind TEXT NOT NULL CHECK (
                            schedule_kind IN (
                                'DATE_RANGE', 'RECURRING_DAILY', 'WEEKDAY', 'REFERENCE_ONLY'
                            )
                        ),
                        start_date TEXT,
                        end_date TEXT,
                        weekdays_json TEXT NOT NULL DEFAULT '[]',
                        time_windows_json TEXT NOT NULL DEFAULT '[]',
                        is_limited_event INTEGER NOT NULL DEFAULT 0 CHECK (
                            is_limited_event IN (0, 1)
                        ),
                        description TEXT NOT NULL DEFAULT '',
                        source_type TEXT NOT NULL CHECK (
                            source_type IN (
                                'OFFICIAL_ANNOUNCEMENT', 'OFFICIAL_ACTIVITY_PAGE',
                                'APPROVED_ACTIVITY_RULE', 'USER_CONFIRMED'
                            )
                        ),
                        source_url TEXT NOT NULL,
                        source_title TEXT NOT NULL,
                        source_published_at TEXT NOT NULL DEFAULT '',
                        source_trust_level TEXT NOT NULL CHECK (
                            source_trust_level IN ('S', 'A', 'B', 'C')
                        ),
                        source_hash TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
                            status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'EXPIRED')
                        ),
                        guide_activity_code TEXT NOT NULL DEFAULT '',
                        confirmed_by TEXT NOT NULL DEFAULT '',
                        confirmed_at TEXT,
                        created_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        ),
                        updated_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        )
                    );
                    CREATE INDEX IF NOT EXISTS idx_activity_facts_day
                        ON activity_facts(
                            status, schedule_kind, start_date, end_date, activity_name
                        );
                    CREATE INDEX IF NOT EXISTS idx_activity_facts_code
                        ON activity_facts(activity_code, status);
                    CREATE TABLE IF NOT EXISTS activity_guide_links (
                        activity_guide_link_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        activity_id TEXT NOT NULL REFERENCES activity_facts(activity_id)
                            ON DELETE CASCADE,
                        activity_code TEXT NOT NULL,
                        guide_document_id TEXT NOT NULL,
                        link_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
                            link_status IN ('PENDING', 'CONFIRMED', 'REJECTED')
                        ),
                        match_method TEXT NOT NULL DEFAULT 'EXACT_ACTIVITY_CODE' CHECK (
                            match_method = 'EXACT_ACTIVITY_CODE'
                        ),
                        source_note TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        ),
                        updated_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        ),
                        UNIQUE(activity_id, guide_document_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_activity_guide_links_lookup
                        ON activity_guide_links(activity_id, link_status, activity_code);
                    CREATE TABLE IF NOT EXISTS activity_daily_cache (
                        activity_cache_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        cache_date TEXT NOT NULL UNIQUE,
                        fact_signature TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        refreshed_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        )
                    );
                    CREATE TABLE IF NOT EXISTS activity_fact_audit (
                        activity_fact_audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        activity_id TEXT NOT NULL,
                        action TEXT NOT NULL CHECK (
                            action IN ('CREATED', 'UPDATED', 'STATUS_CHANGED')
                        ),
                        before_json TEXT NOT NULL DEFAULT '{}',
                        after_json TEXT NOT NULL,
                        source TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        )
                    );
                    """
                )
            if existing_version < 23:
                credential_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(provider_credentials)"
                    ).fetchall()
                }
                for column_name, definition in (
                    ("provider_kind", "TEXT NOT NULL DEFAULT 'OPENAI_COMPATIBLE'"),
                    ("auth_scheme", "TEXT NOT NULL DEFAULT 'BEARER'"),
                ):
                    if column_name not in credential_columns:
                        connection.execute(
                            f"ALTER TABLE provider_credentials ADD COLUMN "
                            f"{column_name} {definition}"
                        )
                version_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(model_profile_versions)"
                    ).fetchall()
                }
                for column_name, definition in (
                    ("provider_kind", "TEXT NOT NULL DEFAULT 'OPENAI_COMPATIBLE'"),
                    ("auth_scheme", "TEXT NOT NULL DEFAULT 'BEARER'"),
                ):
                    if column_name not in version_columns:
                        connection.execute(
                            f"ALTER TABLE model_profile_versions ADD COLUMN "
                            f"{column_name} {definition}"
                        )
                usage_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(ai_model_usage_records)"
                    ).fetchall()
                }
                for column_name in ("requested_provider", "actual_provider"):
                    if column_name not in usage_columns:
                        connection.execute(
                            f"ALTER TABLE ai_model_usage_records ADD COLUMN "
                            f"{column_name} TEXT NOT NULL DEFAULT ''"
                        )
            if existing_version < 28:
                metric_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(five_open_operating_metrics)"
                    ).fetchall()
                }
                for column_name, definition in (
                    ("resource_consumption_game_coin_wan", "REAL"),
                    ("resource_consumption_json", "TEXT NOT NULL DEFAULT '{}'"),
                    ("source_evidence_json", "TEXT NOT NULL DEFAULT '[]'"),
                ):
                    if column_name not in metric_columns:
                        connection.execute(
                            f"ALTER TABLE five_open_operating_metrics ADD COLUMN "
                            f"{column_name} {definition}"
                        )
            if existing_version < 29:
                metric_columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(five_open_operating_metrics)"
                    ).fetchall()
                }
                for column_name, definition in (
                    ("item_income_game_coin_wan", "REAL"),
                    ("card_time_cost_game_coin_wan", "REAL"),
                    ("data_source_detail", "TEXT NOT NULL DEFAULT ''"),
                    ("activity_name", "TEXT NOT NULL DEFAULT ''"),
                    (
                        "data_status",
                        "TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK "
                        "(data_status IN ('PENDING','CONFIRMED','VOID'))",
                    ),
                    ("dedupe_key", "TEXT NOT NULL DEFAULT ''"),
                    (
                        "supersedes_metric_id",
                        "INTEGER REFERENCES five_open_operating_metrics(operating_metric_id)",
                    ),
                    ("void_reason", "TEXT NOT NULL DEFAULT ''"),
                    ("voided_at", "TEXT"),
                    (
                        "updated_at",
                        "TEXT NOT NULL DEFAULT ''",
                    ),
                ):
                    if column_name not in metric_columns:
                        connection.execute(
                            f"ALTER TABLE five_open_operating_metrics ADD COLUMN "
                            f"{column_name} {definition}"
                        )
                connection.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_five_open_operating_metrics_dedupe "
                    "ON five_open_operating_metrics(group_id,dedupe_key) "
                    "WHERE dedupe_key<>'' AND data_status<>'VOID'"
                )
            if existing_version < 22:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS activity_schedule_rules (
                        activity_schedule_rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        schedule_rule_key TEXT NOT NULL UNIQUE,
                        activity_code TEXT NOT NULL,
                        activity_name TEXT NOT NULL,
                        activity_type TEXT NOT NULL CHECK (
                            activity_type IN ('WEEKLY', 'MONTHLY_SUNDAY', 'DAILY_RESIDENT')
                        ),
                        weekdays_json TEXT NOT NULL DEFAULT '[]',
                        time_windows_json TEXT NOT NULL DEFAULT '[]',
                        month_rule TEXT NOT NULL DEFAULT 'ANY',
                        week_of_month_json TEXT NOT NULL DEFAULT '[]',
                        guild_battle_condition TEXT NOT NULL DEFAULT 'ANY' CHECK (
                            guild_battle_condition IN (
                                'ANY', 'GUILD_WEEK', 'NON_GUILD_WEEK'
                            )
                        ),
                        all_day INTEGER NOT NULL DEFAULT 0 CHECK (all_day IN (0, 1)),
                        reward_level TEXT NOT NULL DEFAULT 'B' CHECK (
                            reward_level IN ('S', 'A', 'B')
                        ),
                        reward_summary TEXT NOT NULL DEFAULT '',
                        source_type TEXT NOT NULL,
                        source_url TEXT NOT NULL,
                        source_title TEXT NOT NULL,
                        source_trust_level TEXT NOT NULL CHECK (
                            source_trust_level IN ('S', 'A', 'B', 'C')
                        ),
                        guide_document_id TEXT NOT NULL DEFAULT '',
                        source_hash TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
                            status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'EXPIRED')
                        ),
                        created_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        ),
                        updated_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        )
                    );
                    CREATE INDEX IF NOT EXISTS idx_activity_schedule_day
                        ON activity_schedule_rules(status, activity_type, activity_code);
                    CREATE TABLE IF NOT EXISTS activity_search_sources (
                        source_id TEXT PRIMARY KEY,
                        source_name TEXT NOT NULL,
                        source_url TEXT NOT NULL UNIQUE,
                        source_type TEXT NOT NULL CHECK (
                            source_type IN ('OFFICIAL_ANNOUNCEMENT', 'OFFICIAL_FORUM')
                        ),
                        trust_level TEXT NOT NULL CHECK (trust_level IN ('S', 'A')),
                        enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
                        last_checked_at TEXT,
                        last_status TEXT NOT NULL DEFAULT 'NEVER',
                        last_http_status INTEGER,
                        last_error TEXT NOT NULL DEFAULT '',
                        last_content_hash TEXT NOT NULL DEFAULT '',
                        updated_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        )
                    );
                    CREATE TABLE IF NOT EXISTS activity_update_runs (
                        activity_update_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        update_date TEXT NOT NULL UNIQUE,
                        trigger_type TEXT NOT NULL,
                        status TEXT NOT NULL CHECK (
                            status IN (
                                'RUNNING', 'COMPLETED',
                                'COMPLETED_WITH_WARNINGS', 'FAILED'
                            )
                        ),
                        source_count INTEGER NOT NULL DEFAULT 0,
                        source_success_count INTEGER NOT NULL DEFAULT 0,
                        discovered_count INTEGER NOT NULL DEFAULT 0,
                        verified_count INTEGER NOT NULL DEFAULT 0,
                        rule_fact_count INTEGER NOT NULL DEFAULT 0,
                        today_fact_count INTEGER NOT NULL DEFAULT 0,
                        tomorrow_fact_count INTEGER NOT NULL DEFAULT 0,
                        details_json TEXT NOT NULL DEFAULT '{}',
                        started_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        ),
                        finished_at TEXT
                    );
                    CREATE TABLE IF NOT EXISTS activity_reminder_cache (
                        reminder_cache_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        reminder_date TEXT NOT NULL,
                        group_id INTEGER NOT NULL,
                        fact_signature TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        refreshed_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        ),
                        UNIQUE(reminder_date, group_id)
                    );
                    """
                )
            connection.execute(
                "UPDATE analysis_meta SET value = ? WHERE key = 'schema_version'",
                (str(ANALYSIS_SCHEMA_VERSION),),
            )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_model_provider_identity "
            "ON model_profiles(provider_key, model_id) "
            "WHERE provider_key <> '' AND model_id <> '' AND is_active = 1"
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_five_open_operating_metrics_dedupe "
            "ON five_open_operating_metrics(group_id,dedupe_key) "
            "WHERE dedupe_key<>'' AND data_status<>'VOID'"
        )
    return database_path
