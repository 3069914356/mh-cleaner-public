from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA_VERSION = 13
V1_ARCHITECTURE_SCHEMA_VERSION = 1


class ManagedConnection(sqlite3.Connection):
    """SQLite connection that also closes when leaving a ``with`` block."""

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()

SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS five_open_groups (
    group_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_name TEXT NOT NULL,
    server_name TEXT NOT NULL DEFAULT '',
    game_mode TEXT NOT NULL DEFAULT '',
    daily_minutes INTEGER CHECK (daily_minutes IS NULL OR daily_minutes >= 0),
    sale_horizon_months INTEGER CHECK (sale_horizon_months IS NULL OR sale_horizon_months >= 0),
    cash_budget_yuan REAL CHECK (cash_budget_yuan IS NULL OR cash_budget_yuan >= 0),
    strategic_goal TEXT NOT NULL DEFAULT 'SELL_GROWTH' CHECK (
        strategic_goal IN ('LONG_TERM_USE', 'PROFIT_OPERATION', 'SELL_GROWTH')
    ),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS accounts (
    account_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
    slot_no INTEGER NOT NULL CHECK (slot_no >= 1),
    character_name TEXT NOT NULL,
    sect TEXT NOT NULL DEFAULT '',
    role_position TEXT NOT NULL DEFAULT '',
    team_duty TEXT NOT NULL DEFAULT '',
    account_type TEXT NOT NULL DEFAULT '参战账号' CHECK (
        account_type IN ('参战账号', '辅助账号', '仓库账号', '摆摊账号')
    ),
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'PAUSED', 'FOR_SALE', 'SOLD')),
    current_estimated_value_yuan REAL CHECK (
        current_estimated_value_yuan IS NULL OR current_estimated_value_yuan >= 0
    ),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (group_id, slot_no)
);

CREATE TABLE IF NOT EXISTS account_snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    version_no INTEGER NOT NULL CHECK (version_no >= 1),
    changed_sections TEXT NOT NULL,
    snapshot_note TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'LEGACY' CHECK (
        source_type IN ('ACCOUNT_FACT', 'REALTIME', 'MANUAL', 'IMPORT', 'LEGACY')
    ),
    source_priority INTEGER NOT NULL DEFAULT 50 CHECK (source_priority BETWEEN 0 AND 100),
    confirmation_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        confirmation_status IN ('PENDING', 'CONFIRMED', 'REJECTED')
    ),
    fact_version_no INTEGER CHECK (fact_version_no IS NULL OR fact_version_no >= 1),
    fact_version_label TEXT NOT NULL DEFAULT '',
    import_batch_key TEXT NOT NULL DEFAULT '',
    confirmed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (account_id, version_no)
);

CREATE TABLE IF NOT EXISTS account_identity_records (
    snapshot_id INTEGER PRIMARY KEY REFERENCES account_snapshots(snapshot_id) ON DELETE CASCADE,
    account_name TEXT NOT NULL DEFAULT '',
    character_name TEXT NOT NULL DEFAULT '',
    server_name TEXT NOT NULL DEFAULT '',
    sect TEXT NOT NULL DEFAULT '',
    slot_no INTEGER CHECK (slot_no IS NULL OR slot_no >= 1),
    role_position TEXT NOT NULL DEFAULT '',
    gender TEXT NOT NULL DEFAULT '',
    character_role TEXT NOT NULL DEFAULT '',
    race TEXT NOT NULL DEFAULT '',
    weapon_type TEXT NOT NULL DEFAULT '',
    team_duty TEXT NOT NULL DEFAULT '',
    account_type TEXT NOT NULL DEFAULT '参战账号' CHECK (
        account_type IN ('参战账号', '辅助账号', '仓库账号', '摆摊账号')
    )
);

CREATE TABLE IF NOT EXISTS character_attributes (
    snapshot_id INTEGER PRIMARY KEY REFERENCES account_snapshots(snapshot_id) ON DELETE CASCADE,
    level INTEGER CHECK (level IS NULL OR level >= 0),
    hp INTEGER CHECK (hp IS NULL OR hp >= 0),
    mp INTEGER CHECK (mp IS NULL OR mp >= 0),
    damage INTEGER CHECK (damage IS NULL OR damage >= 0),
    spell_damage INTEGER CHECK (spell_damage IS NULL OR spell_damage >= 0),
    defense INTEGER CHECK (defense IS NULL OR defense >= 0),
    speed INTEGER CHECK (speed IS NULL OR speed >= 0),
    spell_defense INTEGER CHECK (spell_defense IS NULL OR spell_defense >= 0),
    fixed_damage INTEGER CHECK (fixed_damage IS NULL OR fixed_damage >= 0),
    healing INTEGER CHECK (healing IS NULL OR healing >= 0),
    strength INTEGER CHECK (strength IS NULL OR strength >= 0),
    magic INTEGER CHECK (magic IS NULL OR magic >= 0),
    constitution INTEGER CHECK (constitution IS NULL OR constitution >= 0),
    endurance INTEGER CHECK (endurance IS NULL OR endurance >= 0),
    agility INTEGER CHECK (agility IS NULL OR agility >= 0),
    skill_levels_json TEXT NOT NULL DEFAULT '{}',
    other_attributes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS equipment_summaries (
    equipment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES account_snapshots(snapshot_id) ON DELETE CASCADE,
    slot TEXT NOT NULL,
    item_name TEXT NOT NULL DEFAULT '',
    item_level INTEGER CHECK (item_level IS NULL OR item_level >= 0),
    primary_stats TEXT NOT NULL DEFAULT '',
    hit INTEGER,
    damage_stat INTEGER,
    defense_stat INTEGER,
    hp_stat INTEGER,
    mp_stat INTEGER,
    spirit_stat INTEGER,
    speed_stat INTEGER,
    spell_damage_stat INTEGER,
    spell_defense_stat INTEGER,
    healing_stat INTEGER,
    fixed_damage_stat INTEGER,
    bonus_damage_stat INTEGER,
    bonus_spell_damage_stat INTEGER,
    bonus_fixed_damage_stat INTEGER,
    dual_defense_stat INTEGER,
    strength_stat INTEGER,
    magic_stat INTEGER,
    constitution_stat INTEGER,
    endurance_stat INTEGER,
    agility_stat INTEGER,
    special_attributes TEXT NOT NULL DEFAULT '',
    special_effects TEXT NOT NULL DEFAULT '',
    set_effect TEXT NOT NULL DEFAULT '',
    equipped_state TEXT NOT NULL DEFAULT 'CURRENT' CHECK (
        equipped_state IN ('CURRENT', 'BACKUP', 'STORAGE', 'PLAN', 'SELL')
    ),
    star_stone_level INTEGER CHECK (star_stone_level IS NULL OR star_stone_level >= 0),
    star_stone_count INTEGER CHECK (star_stone_count IS NULL OR star_stone_count >= 0),
    gem_summary TEXT NOT NULL DEFAULT '',
    gem_level INTEGER CHECK (gem_level IS NULL OR gem_level >= 0),
    gem_type TEXT NOT NULL DEFAULT '',
    rune_socket_count INTEGER CHECK (rune_socket_count IS NULL OR rune_socket_count >= 0),
    rune_combination TEXT NOT NULL DEFAULT '',
    rune_level INTEGER CHECK (rune_level IS NULL OR rune_level >= 0),
    repair_summary TEXT NOT NULL DEFAULT '',
    acquisition_cost_yuan REAL CHECK (
        acquisition_cost_yuan IS NULL OR acquisition_cost_yuan >= 0
    ),
    estimated_value_yuan REAL CHECK (
        estimated_value_yuan IS NULL OR estimated_value_yuan >= 0
    ),
    notes TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    UNIQUE (snapshot_id, slot)
);

CREATE TABLE IF NOT EXISTS pet_summaries (
    pet_id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES account_snapshots(snapshot_id) ON DELETE CASCADE,
    pet_name TEXT NOT NULL,
    pet_type TEXT NOT NULL DEFAULT '',
    pet_level INTEGER CHECK (pet_level IS NULL OR pet_level >= 0),
    growth REAL CHECK (growth IS NULL OR growth >= 0),
    qualification_summary TEXT NOT NULL DEFAULT '',
    attack_qualification INTEGER,
    defense_qualification INTEGER,
    health_qualification INTEGER,
    mana_qualification INTEGER,
    speed_qualification INTEGER,
    skills_summary TEXT NOT NULL DEFAULT '',
    skill_count INTEGER CHECK (skill_count IS NULL OR skill_count >= 0),
    skill_names TEXT NOT NULL DEFAULT '',
    attribute_summary TEXT NOT NULL DEFAULT '',
    attack_stat INTEGER,
    defense_stat INTEGER,
    hp_stat INTEGER,
    mp_stat INTEGER,
    spell_damage_stat INTEGER,
    speed_stat INTEGER,
    purpose TEXT NOT NULL DEFAULT '',
    acquisition_cost_yuan REAL CHECK (
        acquisition_cost_yuan IS NULL OR acquisition_cost_yuan >= 0
    ),
    estimated_value_yuan REAL CHECK (
        estimated_value_yuan IS NULL OR estimated_value_yuan >= 0
    ),
    notes TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pet_equipment_summaries (
    pet_equipment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES account_snapshots(snapshot_id) ON DELETE CASCADE,
    equipment_type TEXT NOT NULL,
    item_name TEXT NOT NULL DEFAULT '',
    item_level INTEGER CHECK (item_level IS NULL OR item_level >= 0),
    linked_pet_name TEXT NOT NULL DEFAULT '',
    primary_stats TEXT NOT NULL DEFAULT '',
    damage_stat INTEGER,
    defense_stat INTEGER,
    hp_stat INTEGER,
    speed_stat INTEGER,
    spirit_stat INTEGER,
    other_numeric_attributes TEXT NOT NULL DEFAULT '',
    skills_summary TEXT NOT NULL DEFAULT '',
    gem_summary TEXT NOT NULL DEFAULT '',
    set_effect TEXT NOT NULL DEFAULT '',
    special_effects TEXT NOT NULL DEFAULT '',
    equipped_state TEXT NOT NULL DEFAULT 'CURRENT' CHECK (
        equipped_state IN ('CURRENT', 'BACKUP', 'STORAGE', 'PLAN', 'SELL')
    ),
    acquisition_cost_yuan REAL CHECK (
        acquisition_cost_yuan IS NULL OR acquisition_cost_yuan >= 0
    ),
    notes TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS snapshot_source_links (
    source_link_id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES account_snapshots(snapshot_id) ON DELETE CASCADE,
    import_batch_id INTEGER,
    import_segment_id INTEGER,
    source_file_name TEXT NOT NULL,
    source_file_path TEXT NOT NULL,
    source_file_type TEXT NOT NULL DEFAULT '',
    source_file_hash TEXT NOT NULL DEFAULT '',
    parsed_content_types TEXT NOT NULL DEFAULT '',
    confirmed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(snapshot_id, import_segment_id)
);

CREATE TABLE IF NOT EXISTS cultivation_records (
    snapshot_id INTEGER PRIMARY KEY REFERENCES account_snapshots(snapshot_id) ON DELETE CASCADE,
    attack_cultivation INTEGER CHECK (attack_cultivation IS NULL OR attack_cultivation >= 0),
    spell_cultivation INTEGER CHECK (spell_cultivation IS NULL OR spell_cultivation >= 0),
    defense_cultivation INTEGER CHECK (defense_cultivation IS NULL OR defense_cultivation >= 0),
    resistance_cultivation INTEGER CHECK (resistance_cultivation IS NULL OR resistance_cultivation >= 0),
    pet_attack_cultivation INTEGER CHECK (
        pet_attack_cultivation IS NULL OR pet_attack_cultivation >= 0
    ),
    pet_spell_cultivation INTEGER CHECK (
        pet_spell_cultivation IS NULL OR pet_spell_cultivation >= 0
    ),
    pet_defense_cultivation INTEGER CHECK (
        pet_defense_cultivation IS NULL OR pet_defense_cultivation >= 0
    ),
    pet_resistance_cultivation INTEGER CHECK (
        pet_resistance_cultivation IS NULL OR pet_resistance_cultivation >= 0
    ),
    school_skill_summary TEXT NOT NULL DEFAULT '',
    auxiliary_skill_summary TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS resource_records (
    snapshot_id INTEGER PRIMARY KEY REFERENCES account_snapshots(snapshot_id) ON DELETE CASCADE,
    available_cash_yuan REAL CHECK (available_cash_yuan IS NULL OR available_cash_yuan >= 0),
    game_coin_wan REAL CHECK (game_coin_wan IS NULL OR game_coin_wan >= 0),
    reserve_coin_wan REAL CHECK (reserve_coin_wan IS NULL OR reserve_coin_wan >= 0),
    experience_wan REAL CHECK (experience_wan IS NULL OR experience_wan >= 0),
    daily_minutes INTEGER CHECK (daily_minutes IS NULL OR daily_minutes >= 0),
    weekly_hours REAL CHECK (weekly_hours IS NULL OR weekly_hours >= 0),
    points_summary TEXT NOT NULL DEFAULT '',
    inventory_summary TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS investment_records (
    investment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
    account_id INTEGER REFERENCES accounts(account_id) ON DELETE SET NULL,
    investment_date TEXT NOT NULL,
    category TEXT NOT NULL CHECK (
        category IN ('CHARACTER', 'EQUIPMENT', 'PET', 'CULTIVATION', 'RESOURCE', 'OTHER')
    ),
    target_name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    cash_cost_yuan REAL NOT NULL DEFAULT 0 CHECK (cash_cost_yuan >= 0),
    game_coin_cost_wan REAL NOT NULL DEFAULT 0 CHECK (game_coin_cost_wan >= 0),
    resource_source TEXT NOT NULL DEFAULT '',
    expected_value_gain_yuan REAL CHECK (
        expected_value_gain_yuan IS NULL OR expected_value_gain_yuan >= 0
    ),
    actual_value_gain_yuan REAL CHECK (
        actual_value_gain_yuan IS NULL OR actual_value_gain_yuan >= 0
    ),
    status TEXT NOT NULL DEFAULT 'PLANNED' CHECK (
        status IN ('PLANNED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED')
    ),
    before_state TEXT NOT NULL DEFAULT '',
    after_state TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS account_value_records (
    value_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    total_value_yuan REAL NOT NULL CHECK (total_value_yuan >= 0),
    valuation_source TEXT NOT NULL,
    valuation_time TEXT NOT NULL,
    equipment_value_yuan REAL CHECK (equipment_value_yuan IS NULL OR equipment_value_yuan >= 0),
    pet_value_yuan REAL CHECK (pet_value_yuan IS NULL OR pet_value_yuan >= 0),
    cultivation_value_yuan REAL CHECK (cultivation_value_yuan IS NULL OR cultivation_value_yuan >= 0),
    character_value_yuan REAL CHECK (character_value_yuan IS NULL OR character_value_yuan >= 0),
    user_notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS investment_effect_records (
    effect_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    investment_id INTEGER NOT NULL REFERENCES investment_records(investment_id) ON DELETE CASCADE,
    account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    before_damage REAL CHECK (before_damage IS NULL OR before_damage >= 0),
    after_damage REAL CHECK (after_damage IS NULL OR after_damage >= 0),
    before_speed REAL CHECK (before_speed IS NULL OR before_speed >= 0),
    after_speed REAL CHECK (after_speed IS NULL OR after_speed >= 0),
    before_efficiency TEXT NOT NULL DEFAULT '',
    after_efficiency TEXT NOT NULL DEFAULT '',
    attribute_change TEXT NOT NULL DEFAULT '',
    before_account_value_yuan REAL CHECK (
        before_account_value_yuan IS NULL OR before_account_value_yuan >= 0
    ),
    after_account_value_yuan REAL CHECK (
        after_account_value_yuan IS NULL OR after_account_value_yuan >= 0
    ),
    user_review TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS realtime_update_records (
    realtime_update_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
    account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    operation_type TEXT NOT NULL CHECK (
        operation_type IN (
            'ADD_EQUIPMENT', 'REPLACE_EQUIPMENT', 'ADD_PET',
            'REPLACE_PET', 'SELL_ITEM', 'MODIFY_ATTRIBUTE'
        )
    ),
    item_kind TEXT NOT NULL DEFAULT '',
    raw_text TEXT NOT NULL,
    before_snapshot_id INTEGER REFERENCES account_snapshots(snapshot_id),
    after_snapshot_id INTEGER NOT NULL REFERENCES account_snapshots(snapshot_id),
    preview_json TEXT NOT NULL,
    confirmed_changes_json TEXT NOT NULL,
    source TEXT NOT NULL,
    user_confirmed INTEGER NOT NULL DEFAULT 1 CHECK (user_confirmed = 1),
    confirmed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    investment_id INTEGER REFERENCES investment_records(investment_id),
    market_observation_id INTEGER,
    price_record_id INTEGER,
    source_type TEXT NOT NULL DEFAULT 'REALTIME',
    conversation_id TEXT NOT NULL DEFAULT '',
    session_id TEXT NOT NULL DEFAULT '',
    field_changes_json TEXT NOT NULL DEFAULT '[]',
    related_asset_ids_json TEXT NOT NULL DEFAULT '[]',
    event_type TEXT NOT NULL DEFAULT 'UPDATED',
    result_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS chat_fact_update_outbox (
    outbox_id TEXT PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
    account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL DEFAULT '',
    session_id TEXT NOT NULL DEFAULT '',
    raw_text TEXT NOT NULL,
    preview_json TEXT NOT NULL DEFAULT '{}',
    backup_manifest_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'COMMITTED', 'ROLLED_BACK', 'RECOVERY_REQUIRED')
    ),
    error_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS live_sync_outbox (
    outbox_id TEXT PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
    trigger_type TEXT NOT NULL,
    root_path TEXT NOT NULL,
    backup_manifest_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'COMMITTED', 'ROLLED_BACK', 'RECOVERY_REQUIRED')
    ),
    error_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- V1.0 core architecture: generic provenance, stable asset identities and
-- explicit current/history/valuation boundaries.  Existing snapshot tables
-- remain immutable and continue to be the detailed fact payload store.
CREATE TABLE IF NOT EXISTS data_lineage_records (
    lineage_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    source_file_name TEXT NOT NULL DEFAULT '',
    source_file_path TEXT NOT NULL DEFAULT '',
    source_file_hash TEXT NOT NULL DEFAULT '',
    import_batch_key TEXT NOT NULL DEFAULT '',
    import_batch_id INTEGER,
    modification_record TEXT NOT NULL DEFAULT '',
    confirmation_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        confirmation_status IN ('PENDING', 'CONFIRMED', 'REJECTED')
    ),
    confirmed_by TEXT NOT NULL DEFAULT '',
    confirmed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(entity_type, entity_id, source_file_path, source_file_hash, import_batch_key)
);

CREATE INDEX IF NOT EXISTS idx_data_lineage_entity
    ON data_lineage_records(entity_type, entity_id, created_at DESC);

CREATE TABLE IF NOT EXISTS account_current_states (
    account_id INTEGER PRIMARY KEY REFERENCES accounts(account_id) ON DELETE CASCADE,
    snapshot_id INTEGER NOT NULL UNIQUE REFERENCES account_snapshots(snapshot_id),
    source_priority INTEGER NOT NULL DEFAULT 50,
    confirmation_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        confirmation_status = 'CONFIRMED'
    ),
    confirmed_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS account_history_events (
    account_history_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    snapshot_id INTEGER REFERENCES account_snapshots(snapshot_id),
    event_type TEXT NOT NULL,
    changed_sections TEXT NOT NULL DEFAULT '',
    before_snapshot_id INTEGER REFERENCES account_snapshots(snapshot_id),
    source TEXT NOT NULL DEFAULT '',
    lineage_id INTEGER REFERENCES data_lineage_records(lineage_id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_account_history_events_account
    ON account_history_events(account_id, created_at DESC, account_history_event_id DESC);

CREATE TABLE IF NOT EXISTS asset_registry (
    asset_id TEXT PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
    asset_type TEXT NOT NULL CHECK (
        asset_type IN ('EQUIPMENT', 'PET', 'PET_EQUIPMENT', 'ITEM', 'OTHER')
    ),
    canonical_name TEXT NOT NULL DEFAULT '',
    origin_key TEXT NOT NULL,
    state_fingerprint TEXT NOT NULL,
    first_account_id INTEGER REFERENCES accounts(account_id) ON DELETE SET NULL,
    current_account_id INTEGER REFERENCES accounts(account_id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'CURRENT_USE' CHECK (
        status IN ('CURRENT_USE', 'IDLE', 'FOR_SALE', 'SOLD', 'REPLACED', 'ARCHIVED')
    ),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(group_id, asset_type, origin_key, state_fingerprint)
);

CREATE INDEX IF NOT EXISTS idx_asset_registry_owner
    ON asset_registry(group_id, current_account_id, asset_type, status);

CREATE TABLE IF NOT EXISTS asset_current_states (
    asset_id TEXT PRIMARY KEY REFERENCES asset_registry(asset_id) ON DELETE CASCADE,
    snapshot_id INTEGER REFERENCES account_snapshots(snapshot_id),
    source_record_type TEXT NOT NULL DEFAULT '',
    source_record_id INTEGER,
    slot_or_usage TEXT NOT NULL DEFAULT '',
    state_json TEXT NOT NULL DEFAULT '{}',
    state_fingerprint TEXT NOT NULL,
    confirmation_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        confirmation_status = 'CONFIRMED'
    ),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS asset_history_events (
    asset_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id TEXT NOT NULL REFERENCES asset_registry(asset_id) ON DELETE CASCADE,
    event_type TEXT NOT NULL CHECK (
        event_type IN ('CREATED', 'PURCHASED', 'EQUIPPED', 'REPLACED', 'TRANSFERRED',
                       'LISTED_FOR_SALE', 'SOLD', 'STATE_CONFIRMED', 'CORRECTED')
    ),
    from_account_id INTEGER REFERENCES accounts(account_id) ON DELETE SET NULL,
    to_account_id INTEGER REFERENCES accounts(account_id) ON DELETE SET NULL,
    before_state_json TEXT NOT NULL DEFAULT '{}',
    after_state_json TEXT NOT NULL DEFAULT '{}',
    snapshot_id INTEGER REFERENCES account_snapshots(snapshot_id),
    investment_id INTEGER REFERENCES investment_records(investment_id),
    source TEXT NOT NULL DEFAULT '',
    lineage_id INTEGER REFERENCES data_lineage_records(lineage_id),
    user_confirmed INTEGER NOT NULL DEFAULT 1 CHECK (user_confirmed IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS combat_asset_profiles (
    asset_id TEXT PRIMARY KEY REFERENCES asset_registry(asset_id) ON DELETE CASCADE,
    group_id INTEGER NOT NULL REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
    account_id INTEGER REFERENCES accounts(account_id) ON DELETE SET NULL,
    asset_category TEXT NOT NULL CHECK (
        asset_category IN ('CHARACTER_EQUIPMENT', 'ACCESSORY', 'PET', 'PET_EQUIPMENT', 'ITEM', 'OTHER')
    ),
    slot_code TEXT NOT NULL DEFAULT '',
    linked_pet_name TEXT NOT NULL DEFAULT '',
    combat_status TEXT NOT NULL DEFAULT 'CURRENT' CHECK (
        combat_status IN ('CURRENT', 'BACKUP', 'STORAGE', 'PLAN', 'SELL')
    ),
    source TEXT NOT NULL DEFAULT '',
    estimated_value_wan REAL CHECK (estimated_value_wan IS NULL OR estimated_value_wan >= 0),
    indexed_attributes_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_combat_asset_profiles_lookup
    ON combat_asset_profiles(group_id, asset_category, combat_status, account_id, slot_code);
CREATE INDEX IF NOT EXISTS idx_combat_asset_profiles_pet
    ON combat_asset_profiles(group_id, linked_pet_name, combat_status);

CREATE TABLE IF NOT EXISTS combat_asset_profile_history (
    profile_event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id TEXT NOT NULL REFERENCES asset_registry(asset_id) ON DELETE CASCADE,
    from_status TEXT NOT NULL DEFAULT '',
    to_status TEXT NOT NULL,
    from_account_id INTEGER REFERENCES accounts(account_id) ON DELETE SET NULL,
    to_account_id INTEGER REFERENCES accounts(account_id) ON DELETE SET NULL,
    reason TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    user_confirmed INTEGER NOT NULL DEFAULT 1 CHECK (user_confirmed IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_combat_asset_profile_history_asset
    ON combat_asset_profile_history(asset_id, created_at DESC, profile_event_id DESC);

CREATE TABLE IF NOT EXISTS equipment_loadout_plans (
    loadout_plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
    account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    plan_code TEXT NOT NULL CHECK (plan_code IN ('DAILY', 'HARD', 'INVEST')),
    plan_name TEXT NOT NULL,
    purpose TEXT NOT NULL DEFAULT '',
    linked_pet_name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'DRAFT', 'ARCHIVED')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(account_id, plan_code)
);

CREATE INDEX IF NOT EXISTS idx_equipment_loadout_plans_group
    ON equipment_loadout_plans(group_id, account_id, status);

CREATE TABLE IF NOT EXISTS equipment_loadout_items (
    loadout_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    loadout_plan_id INTEGER NOT NULL REFERENCES equipment_loadout_plans(loadout_plan_id) ON DELETE CASCADE,
    slot_code TEXT NOT NULL,
    asset_id TEXT REFERENCES asset_registry(asset_id) ON DELETE SET NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(loadout_plan_id, slot_code)
);

CREATE INDEX IF NOT EXISTS idx_equipment_loadout_items_asset
    ON equipment_loadout_items(asset_id, loadout_plan_id);

CREATE TABLE IF NOT EXISTS loadout_pet_equipment_items (
    loadout_pet_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    loadout_plan_id INTEGER NOT NULL REFERENCES equipment_loadout_plans(loadout_plan_id) ON DELETE CASCADE,
    linked_pet_name TEXT NOT NULL,
    pet_equipment_slot INTEGER NOT NULL CHECK (pet_equipment_slot BETWEEN 1 AND 3),
    asset_id TEXT REFERENCES asset_registry(asset_id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(loadout_plan_id, linked_pet_name, pet_equipment_slot)
);

CREATE INDEX IF NOT EXISTS idx_loadout_pet_equipment_asset
    ON loadout_pet_equipment_items(asset_id, loadout_plan_id);

CREATE INDEX IF NOT EXISTS idx_asset_history_asset
    ON asset_history_events(asset_id, created_at DESC, asset_event_id DESC);

CREATE TABLE IF NOT EXISTS asset_valuation_snapshots (
    asset_valuation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id TEXT NOT NULL REFERENCES asset_registry(asset_id) ON DELETE CASCADE,
    valuation_time TEXT NOT NULL,
    liquid_value_game_coin_wan REAL CHECK (liquid_value_game_coin_wan IS NULL OR liquid_value_game_coin_wan >= 0),
    bound_value_game_coin_wan REAL CHECK (bound_value_game_coin_wan IS NULL OR bound_value_game_coin_wan >= 0),
    risk_discount_rate REAL NOT NULL DEFAULT 0 CHECK (risk_discount_rate BETWEEN 0 AND 1),
    adjusted_value_game_coin_wan REAL CHECK (adjusted_value_game_coin_wan IS NULL OR adjusted_value_game_coin_wan >= 0),
    source TEXT NOT NULL,
    price_record_ids_json TEXT NOT NULL DEFAULT '[]',
    user_confirmed INTEGER NOT NULL DEFAULT 1 CHECK (user_confirmed IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS group_valuation_snapshots (
    group_valuation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
    valuation_time TEXT NOT NULL,
    liquid_assets_game_coin_wan REAL NOT NULL DEFAULT 0 CHECK (liquid_assets_game_coin_wan >= 0),
    bound_assets_game_coin_wan REAL NOT NULL DEFAULT 0 CHECK (bound_assets_game_coin_wan >= 0),
    operating_cash_game_coin_wan REAL NOT NULL DEFAULT 0 CHECK (operating_cash_game_coin_wan >= 0),
    risk_discount_game_coin_wan REAL NOT NULL DEFAULT 0 CHECK (risk_discount_game_coin_wan >= 0),
    adjusted_total_game_coin_wan REAL NOT NULL DEFAULT 0 CHECK (adjusted_total_game_coin_wan >= 0),
    source TEXT NOT NULL,
    user_confirmed INTEGER NOT NULL DEFAULT 1 CHECK (user_confirmed IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS data_quality_issues (
    quality_issue_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    issue_code TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('INFO', 'WARNING', 'CRITICAL')),
    field_name TEXT NOT NULL DEFAULT '',
    observed_value TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'CONFIRMED_VALID', 'CORRECTED', 'IGNORED')
    ),
    detected_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    resolved_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_data_quality_pending
    ON data_quality_issues(status, severity, detected_at DESC);

CREATE TABLE IF NOT EXISTS long_term_risk_alerts (
    risk_alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
    account_id INTEGER REFERENCES accounts(account_id) ON DELETE CASCADE,
    risk_type TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('WARNING', 'CRITICAL')),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'ACKNOWLEDGED', 'RESOLVED')),
    detected_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    resolved_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_accounts_group ON accounts(group_id, slot_no);
CREATE INDEX IF NOT EXISTS idx_snapshots_account ON account_snapshots(account_id, version_no DESC);
CREATE INDEX IF NOT EXISTS idx_snapshots_current_fact
    ON account_snapshots(account_id, confirmation_status, source_priority DESC, version_no DESC);
CREATE INDEX IF NOT EXISTS idx_snapshots_fact_version
    ON account_snapshots(fact_version_no, fact_version_label, import_batch_key);
CREATE INDEX IF NOT EXISTS idx_equipment_snapshot ON equipment_summaries(snapshot_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_pets_snapshot ON pet_summaries(snapshot_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_pet_equipment_snapshot
    ON pet_equipment_summaries(snapshot_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_snapshot_sources_snapshot
    ON snapshot_source_links(snapshot_id, source_link_id);
CREATE INDEX IF NOT EXISTS idx_investments_group_date
    ON investment_records(group_id, investment_date DESC, investment_id DESC);
CREATE INDEX IF NOT EXISTS idx_account_values_account_time
    ON account_value_records(account_id, valuation_time DESC, value_record_id DESC);
CREATE INDEX IF NOT EXISTS idx_investment_effects_investment
    ON investment_effect_records(investment_id, effect_record_id DESC);
CREATE INDEX IF NOT EXISTS idx_realtime_updates_account_time
    ON realtime_update_records(account_id, confirmed_at DESC, realtime_update_id DESC);
CREATE INDEX IF NOT EXISTS idx_chat_fact_outbox_status
    ON chat_fact_update_outbox(status, created_at);
CREATE INDEX IF NOT EXISTS idx_live_sync_outbox_status
    ON live_sync_outbox(status, created_at);

CREATE TRIGGER IF NOT EXISTS prevent_account_value_update
BEFORE UPDATE ON account_value_records
BEGIN
    SELECT RAISE(ABORT, '账号价值历史不可覆盖，请新增记录');
END;

CREATE TRIGGER IF NOT EXISTS prevent_account_value_delete
BEFORE DELETE ON account_value_records
BEGIN
    SELECT RAISE(ABORT, '账号价值历史不可删除');
END;

CREATE TRIGGER IF NOT EXISTS prevent_investment_effect_update
BEFORE UPDATE ON investment_effect_records
BEGIN
    SELECT RAISE(ABORT, '投资效果历史不可覆盖，请新增记录');
END;

CREATE TRIGGER IF NOT EXISTS prevent_investment_effect_delete
BEFORE DELETE ON investment_effect_records
BEGIN
    SELECT RAISE(ABORT, '投资效果历史不可删除');
END;

CREATE TRIGGER IF NOT EXISTS prevent_realtime_update_update
BEFORE UPDATE ON realtime_update_records
BEGIN
    SELECT RAISE(ABORT, '实时更新历史不可覆盖，请新增记录');
END;

CREATE TRIGGER IF NOT EXISTS prevent_realtime_update_delete
BEFORE DELETE ON realtime_update_records
BEGIN
    SELECT RAISE(ABORT, '实时更新历史不可删除');
END;
"""


def connect_database(database_path: Path) -> sqlite3.Connection:
    """Open the local MVP database with safe SQLite defaults enabled."""
    database_path = Path(database_path).resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10, factory=ManagedConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def _prepare_legacy_snapshot_columns(connection: sqlite3.Connection) -> None:
    """Add V8 columns needed by indexes before the full DDL is evaluated.

    SQLite evaluates ``CREATE INDEX`` statements in ``SCHEMA_SQL`` immediately.
    An existing V7 database already has ``account_snapshots`` but not the V8
    source columns, so the indexes must not be created until those additive
    columns exist.  New databases skip this compatibility step.
    """
    table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'account_snapshots'"
    ).fetchone()
    if table is None:
        return
    columns = {
        row["name"]
        for row in connection.execute("PRAGMA table_info(account_snapshots)").fetchall()
    }
    additions = (
        (
            "source_type",
            "TEXT NOT NULL DEFAULT 'LEGACY' CHECK (source_type IN ("
            "'ACCOUNT_FACT', 'REALTIME', 'MANUAL', 'IMPORT', 'LEGACY'))",
        ),
        (
            "source_priority",
            "INTEGER NOT NULL DEFAULT 50 CHECK (source_priority BETWEEN 0 AND 100)",
        ),
        (
            "confirmation_status",
            "TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (confirmation_status IN ("
            "'PENDING', 'CONFIRMED', 'REJECTED'))",
        ),
        (
            "fact_version_no",
            "INTEGER CHECK (fact_version_no IS NULL OR fact_version_no >= 1)",
        ),
        ("fact_version_label", "TEXT NOT NULL DEFAULT ''"),
        ("import_batch_key", "TEXT NOT NULL DEFAULT ''"),
        ("confirmed_at", "TEXT"),
    )
    for column_name, definition in additions:
        if column_name not in columns:
            connection.execute(
                f"ALTER TABLE account_snapshots ADD COLUMN {column_name} {definition}"
            )


def initialize_database(database_path: Path) -> Path:
    """Create or safely migrate the account-growth schema.

    Version 8 adds strategic goals and explicit snapshot source/version
    metadata.  The migration is additive: existing snapshots, source links and
    historical payloads remain unchanged and are marked as confirmed legacy
    data.
    """
    database_path = Path(database_path).resolve()
    with connect_database(database_path) as connection:
        _prepare_legacy_snapshot_columns(connection)
        connection.executescript(SCHEMA_SQL)
        connection.execute(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES('v1_architecture_version', ?)",
            (str(V1_ARCHITECTURE_SCHEMA_VERSION),),
        )
        row = connection.execute(
            "SELECT value FROM schema_meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is None:
            connection.execute(
                "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
        else:
            existing_version = int(row["value"])
            if existing_version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"数据库版本不兼容：当前={existing_version}，程序={SCHEMA_VERSION}"
                )
            if existing_version < 3:
                columns = {
                    item["name"]
                    for item in connection.execute(
                        "PRAGMA table_info(pet_equipment_summaries)"
                    ).fetchall()
                }
                additions = (
                    ("item_name", "TEXT NOT NULL DEFAULT ''"),
                    ("item_level", "INTEGER CHECK (item_level IS NULL OR item_level >= 0)"),
                    (
                        "acquisition_cost_yuan",
                        "REAL CHECK (acquisition_cost_yuan IS NULL OR acquisition_cost_yuan >= 0)",
                    ),
                )
                for column_name, definition in additions:
                    if column_name not in columns:
                        connection.execute(
                            f"ALTER TABLE pet_equipment_summaries "
                            f"ADD COLUMN {column_name} {definition}"
                        )
            if existing_version < 6:
                connection.commit()
                connection.execute("PRAGMA foreign_keys = OFF")
                connection.executescript(
                    """
                    BEGIN IMMEDIATE;
                    CREATE TABLE accounts_v6 (
                        account_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        group_id INTEGER NOT NULL
                            REFERENCES five_open_groups(group_id) ON DELETE CASCADE,
                        slot_no INTEGER NOT NULL CHECK (slot_no >= 1),
                        character_name TEXT NOT NULL,
                        sect TEXT NOT NULL DEFAULT '',
                        role_position TEXT NOT NULL DEFAULT '',
                        account_type TEXT NOT NULL DEFAULT '参战账号' CHECK (
                            account_type IN (
                                '参战账号', '辅助账号', '仓库账号', '摆摊账号'
                            )
                        ),
                        status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (
                            status IN ('ACTIVE', 'PAUSED', 'FOR_SALE', 'SOLD')
                        ),
                        current_estimated_value_yuan REAL CHECK (
                            current_estimated_value_yuan IS NULL
                            OR current_estimated_value_yuan >= 0
                        ),
                        notes TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        ),
                        updated_at TEXT NOT NULL DEFAULT (
                            strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        ),
                        UNIQUE (group_id, slot_no)
                    );
                    INSERT INTO accounts_v6(
                        account_id, group_id, slot_no, character_name, sect,
                        role_position, account_type, status,
                        current_estimated_value_yuan, notes, created_at, updated_at
                    )
                    SELECT account_id, group_id, slot_no, character_name, sect,
                           role_position, '参战账号', status,
                           current_estimated_value_yuan, notes, created_at, updated_at
                    FROM accounts;

                    CREATE TABLE account_identity_records_v6 (
                        snapshot_id INTEGER PRIMARY KEY
                            REFERENCES account_snapshots(snapshot_id) ON DELETE CASCADE,
                        account_name TEXT NOT NULL DEFAULT '',
                        character_name TEXT NOT NULL DEFAULT '',
                        server_name TEXT NOT NULL DEFAULT '',
                        sect TEXT NOT NULL DEFAULT '',
                        slot_no INTEGER CHECK (slot_no IS NULL OR slot_no >= 1),
                        role_position TEXT NOT NULL DEFAULT '',
                        account_type TEXT NOT NULL DEFAULT '参战账号' CHECK (
                            account_type IN (
                                '参战账号', '辅助账号', '仓库账号', '摆摊账号'
                            )
                        )
                    );
                    INSERT INTO account_identity_records_v6(
                        snapshot_id, account_name, character_name, server_name,
                        sect, slot_no, role_position, account_type
                    )
                    SELECT snapshot_id, account_name, character_name, server_name,
                           sect, slot_no, role_position, '参战账号'
                    FROM account_identity_records;

                    DROP TABLE account_identity_records;
                    ALTER TABLE account_identity_records_v6
                        RENAME TO account_identity_records;
                    DROP TABLE accounts;
                    ALTER TABLE accounts_v6 RENAME TO accounts;
                    CREATE INDEX IF NOT EXISTS idx_accounts_group
                        ON accounts(group_id, slot_no);
                    COMMIT;
                    """
                )
                connection.execute("PRAGMA foreign_keys = ON")
                violations = connection.execute("PRAGMA foreign_key_check").fetchall()
                if violations:
                    raise RuntimeError("账号结构升级后外键检查失败，已停止使用数据库")
            if existing_version < 7:
                additions: dict[str, tuple[tuple[str, str], ...]] = {
                    "character_attributes": (
                        ("skill_levels_json", "TEXT NOT NULL DEFAULT '{}'"),
                    ),
                    "equipment_summaries": (
                        ("hit", "INTEGER"),
                        ("damage_stat", "INTEGER"),
                        ("defense_stat", "INTEGER"),
                        ("hp_stat", "INTEGER"),
                        ("mp_stat", "INTEGER"),
                        ("spirit_stat", "INTEGER"),
                        ("speed_stat", "INTEGER"),
                        ("spell_damage_stat", "INTEGER"),
                        ("strength_stat", "INTEGER"),
                        ("magic_stat", "INTEGER"),
                        ("constitution_stat", "INTEGER"),
                        ("endurance_stat", "INTEGER"),
                        ("agility_stat", "INTEGER"),
                        ("special_attributes", "TEXT NOT NULL DEFAULT ''"),
                        ("gem_level", "INTEGER"),
                        ("gem_type", "TEXT NOT NULL DEFAULT ''"),
                        ("rune_socket_count", "INTEGER"),
                        ("rune_combination", "TEXT NOT NULL DEFAULT ''"),
                        ("rune_level", "INTEGER"),
                    ),
                    "pet_summaries": (
                        ("attack_qualification", "INTEGER"),
                        ("defense_qualification", "INTEGER"),
                        ("health_qualification", "INTEGER"),
                        ("mana_qualification", "INTEGER"),
                        ("speed_qualification", "INTEGER"),
                        ("skill_count", "INTEGER"),
                        ("skill_names", "TEXT NOT NULL DEFAULT ''"),
                        ("attack_stat", "INTEGER"),
                        ("defense_stat", "INTEGER"),
                        ("hp_stat", "INTEGER"),
                        ("mp_stat", "INTEGER"),
                        ("spell_damage_stat", "INTEGER"),
                        ("speed_stat", "INTEGER"),
                    ),
                    "pet_equipment_summaries": (
                        ("damage_stat", "INTEGER"),
                        ("defense_stat", "INTEGER"),
                        ("hp_stat", "INTEGER"),
                        ("speed_stat", "INTEGER"),
                        ("other_numeric_attributes", "TEXT NOT NULL DEFAULT ''"),
                    ),
                }
                for table_name, table_additions in additions.items():
                    existing_columns = {
                        row["name"]
                        for row in connection.execute(
                            f"PRAGMA table_info({table_name})"
                        ).fetchall()
                    }
                    for column_name, definition in table_additions:
                        if column_name not in existing_columns:
                            connection.execute(
                                f"ALTER TABLE {table_name} "
                                f"ADD COLUMN {column_name} {definition}"
                            )
            if existing_version < 8:
                group_columns = {
                    row["name"]
                    for row in connection.execute(
                        "PRAGMA table_info(five_open_groups)"
                    ).fetchall()
                }
                if "strategic_goal" not in group_columns:
                    connection.execute(
                        "ALTER TABLE five_open_groups ADD COLUMN strategic_goal "
                        "TEXT NOT NULL DEFAULT 'SELL_GROWTH' CHECK ("
                        "strategic_goal IN ('LONG_TERM_USE', 'PROFIT_OPERATION', 'SELL_GROWTH'))"
                    )

                snapshot_columns = {
                    row["name"]
                    for row in connection.execute(
                        "PRAGMA table_info(account_snapshots)"
                    ).fetchall()
                }
                snapshot_additions = (
                    (
                        "source_type",
                        "TEXT NOT NULL DEFAULT 'LEGACY' CHECK (source_type IN ("
                        "'ACCOUNT_FACT', 'REALTIME', 'MANUAL', 'IMPORT', 'LEGACY'))",
                    ),
                    (
                        "source_priority",
                        "INTEGER NOT NULL DEFAULT 50 CHECK (source_priority BETWEEN 0 AND 100)",
                    ),
                    (
                        "confirmation_status",
                        "TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (confirmation_status IN ("
                        "'PENDING', 'CONFIRMED', 'REJECTED'))",
                    ),
                    (
                        "fact_version_no",
                        "INTEGER CHECK (fact_version_no IS NULL OR fact_version_no >= 1)",
                    ),
                    ("fact_version_label", "TEXT NOT NULL DEFAULT ''"),
                    ("import_batch_key", "TEXT NOT NULL DEFAULT ''"),
                    ("confirmed_at", "TEXT"),
                )
                for column_name, definition in snapshot_additions:
                    if column_name not in snapshot_columns:
                        connection.execute(
                            f"ALTER TABLE account_snapshots ADD COLUMN "
                            f"{column_name} {definition}"
                        )
                connection.execute(
                    "UPDATE account_snapshots SET confirmed_at = created_at "
                    "WHERE confirmation_status = 'CONFIRMED' AND confirmed_at IS NULL"
                )
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS idx_snapshots_current_fact ON "
                    "account_snapshots(account_id, confirmation_status, "
                    "source_priority DESC, version_no DESC)"
                )
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS idx_snapshots_fact_version ON "
                    "account_snapshots(fact_version_no, fact_version_label, import_batch_key)"
                )
            if existing_version < 9:
                identity_columns = {
                    row["name"]
                    for row in connection.execute(
                        "PRAGMA table_info(account_identity_records)"
                    ).fetchall()
                }
                for column_name in ("gender", "character_role"):
                    if column_name not in identity_columns:
                        connection.execute(
                            f"ALTER TABLE account_identity_records ADD COLUMN "
                            f"{column_name} TEXT NOT NULL DEFAULT ''"
                        )
            if existing_version < 10:
                identity_columns = {
                    row["name"]
                    for row in connection.execute(
                        "PRAGMA table_info(account_identity_records)"
                    ).fetchall()
                }
                if "race" not in identity_columns:
                    connection.execute(
                        "ALTER TABLE account_identity_records ADD COLUMN "
                        "race TEXT NOT NULL DEFAULT ''"
                    )
            if existing_version < 11:
                account_columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(accounts)").fetchall()
                }
                if "team_duty" not in account_columns:
                    connection.execute(
                        "ALTER TABLE accounts ADD COLUMN team_duty TEXT NOT NULL DEFAULT ''"
                    )
                identity_columns = {
                    row["name"]
                    for row in connection.execute(
                        "PRAGMA table_info(account_identity_records)"
                    ).fetchall()
                }
                for column_name in ("weapon_type", "team_duty"):
                    if column_name not in identity_columns:
                        connection.execute(
                            f"ALTER TABLE account_identity_records ADD COLUMN "
                            f"{column_name} TEXT NOT NULL DEFAULT ''"
                        )
            if existing_version < 12:
                realtime_columns = {
                    row["name"]
                    for row in connection.execute(
                        "PRAGMA table_info(realtime_update_records)"
                    ).fetchall()
                }
                additions = (
                    ("source_type", "TEXT NOT NULL DEFAULT 'REALTIME'"),
                    ("conversation_id", "TEXT NOT NULL DEFAULT ''"),
                    ("session_id", "TEXT NOT NULL DEFAULT ''"),
                    ("field_changes_json", "TEXT NOT NULL DEFAULT '[]'"),
                    ("related_asset_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
                    ("event_type", "TEXT NOT NULL DEFAULT 'UPDATED'"),
                )
                for column_name, definition in additions:
                    if column_name not in realtime_columns:
                        connection.execute(
                            f"ALTER TABLE realtime_update_records ADD COLUMN "
                            f"{column_name} {definition}"
                        )
            if existing_version < 13:
                additive_columns: dict[str, tuple[tuple[str, str], ...]] = {
                    "equipment_summaries": (
                        ("spell_defense_stat", "INTEGER"),
                        ("healing_stat", "INTEGER"),
                        ("fixed_damage_stat", "INTEGER"),
                        ("bonus_damage_stat", "INTEGER"),
                        ("bonus_spell_damage_stat", "INTEGER"),
                        ("bonus_fixed_damage_stat", "INTEGER"),
                        ("dual_defense_stat", "INTEGER"),
                        (
                            "equipped_state",
                            "TEXT NOT NULL DEFAULT 'CURRENT' CHECK (equipped_state IN ("
                            "'CURRENT', 'BACKUP', 'STORAGE', 'PLAN', 'SELL'))",
                        ),
                        ("star_stone_level", "INTEGER"),
                        ("star_stone_count", "INTEGER"),
                    ),
                    "pet_equipment_summaries": (
                        ("spirit_stat", "INTEGER"),
                        ("gem_summary", "TEXT NOT NULL DEFAULT ''"),
                        ("set_effect", "TEXT NOT NULL DEFAULT ''"),
                        ("special_effects", "TEXT NOT NULL DEFAULT ''"),
                        (
                            "equipped_state",
                            "TEXT NOT NULL DEFAULT 'CURRENT' CHECK (equipped_state IN ("
                            "'CURRENT', 'BACKUP', 'STORAGE', 'PLAN', 'SELL'))",
                        ),
                    ),
                }
                for table_name, table_additions in additive_columns.items():
                    existing_columns = {
                        item["name"]
                        for item in connection.execute(
                            f"PRAGMA table_info({table_name})"
                        ).fetchall()
                    }
                    for column_name, definition in table_additions:
                        if column_name not in existing_columns:
                            connection.execute(
                                f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"
                            )
            if existing_version < SCHEMA_VERSION:
                connection.execute(
                    "UPDATE schema_meta SET value = ? WHERE key = 'schema_version'",
                    (str(SCHEMA_VERSION),),
                )
    return database_path
