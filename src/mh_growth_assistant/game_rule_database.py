from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Mapping


GAME_RULE_SCHEMA_VERSION = 4
GAME_RULE_DATABASE = "梦幻账号成长投资助手_游戏规则库.sqlite3"
OFFICIAL_WEAPON_SOURCE = "https://xyq.163.com/introduce/dj004.html"
OFFICIAL_WEAPON_SOURCE_TITLE = "《梦幻西游》电脑版官方网站·武器"
OFFICIAL_2026_ROLE_SOURCE = "https://xyq.163.com/2026/zlpqz/"


SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS game_rule_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS character_rules (
    character_rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    role_name TEXT NOT NULL UNIQUE,
    race TEXT NOT NULL DEFAULT '',
    gender TEXT NOT NULL DEFAULT 'UNKNOWN' CHECK (gender IN ('MALE', 'FEMALE', 'UNKNOWN')),
    rule_status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        rule_status IN ('PENDING', 'CONFIRMED', 'OBSOLETE')
    ),
    source_url TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL DEFAULT '',
    version_no INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS weapon_type_rules (
    weapon_type_rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    weapon_type TEXT NOT NULL UNIQUE,
    allowed_roles_json TEXT NOT NULL DEFAULT '[]',
    rule_status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        rule_status IN ('PENDING', 'CONFIRMED', 'OBSOLETE')
    ),
    source_url TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL DEFAULT '',
    version_no INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS weapon_catalog (
    weapon_rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    weapon_name TEXT NOT NULL,
    weapon_type TEXT NOT NULL REFERENCES weapon_type_rules(weapon_type),
    min_level INTEGER NOT NULL,
    max_level INTEGER NOT NULL,
    enhanced INTEGER NOT NULL DEFAULT 0 CHECK (enhanced IN (0, 1)),
    rule_status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        rule_status IN ('PENDING', 'CONFIRMED', 'OBSOLETE')
    ),
    source_url TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL DEFAULT '',
    version_no INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(weapon_name, weapon_type, min_level, max_level)
);

CREATE TABLE IF NOT EXISTS equipment_restrictions (
    equipment_rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    equipment_category TEXT NOT NULL UNIQUE,
    gender_rule TEXT NOT NULL DEFAULT 'ANY' CHECK (gender_rule IN ('MALE', 'FEMALE', 'ANY')),
    rule_text TEXT NOT NULL,
    rule_status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        rule_status IN ('PENDING', 'CONFIRMED', 'OBSOLETE')
    ),
    source_url TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL DEFAULT '',
    version_no INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS character_equipment_rule (
    character_equipment_rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    role_name TEXT NOT NULL UNIQUE,
    gender TEXT NOT NULL DEFAULT 'UNKNOWN' CHECK (gender IN ('MALE', 'FEMALE', 'UNKNOWN')),
    race TEXT NOT NULL DEFAULT '',
    allowed_weapon_types_json TEXT NOT NULL DEFAULT '[]',
    equipment_restrictions_json TEXT NOT NULL DEFAULT '{}',
    rule_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        rule_status IN ('PENDING', 'CONFIRMED', 'OBSOLETE')
    ),
    source_url TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS game_versions (
    game_version_id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_code TEXT NOT NULL UNIQUE,
    version_name TEXT NOT NULL,
    released_at TEXT NOT NULL DEFAULT '',
    impact_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('CURRENT', 'HISTORICAL', 'PENDING')
    ),
    source TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_game_versions_current
    ON game_versions(status) WHERE status='CURRENT';

CREATE TABLE IF NOT EXISTS game_version_rule_changes (
    game_version_rule_change_id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_version_id INTEGER NOT NULL REFERENCES game_versions(game_version_id),
    rule_domain TEXT NOT NULL CHECK (
        rule_domain IN ('SECT', 'EQUIPMENT', 'PET', 'SKILL', 'FORMULA')
    ),
    rule_key TEXT NOT NULL DEFAULT '',
    change_type TEXT NOT NULL DEFAULT 'UPDATED' CHECK (
        change_type IN ('ADDED', 'UPDATED', 'REMOVED', 'UNCHANGED')
    ),
    summary TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_game_version_rule_changes_version
    ON game_version_rule_changes(game_version_id, rule_domain);

CREATE TABLE IF NOT EXISTS game_rule_audit (
    game_rule_audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    rule_kind TEXT NOT NULL,
    rule_key TEXT NOT NULL,
    old_value_json TEXT NOT NULL DEFAULT '{}',
    new_value_json TEXT NOT NULL DEFAULT '{}',
    source TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- User-reviewed equipment baselines are formal rules, but remain isolated
-- from account/current-asset tables.  One import batch owns many equipment
-- names, and every numeric range is stored as a separate attributable row.
CREATE TABLE IF NOT EXISTS equipment_knowledge_imports (
    equipment_import_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file TEXT NOT NULL,
    source_sha256 TEXT NOT NULL UNIQUE,
    source_title TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        review_status IN ('CONFIRMED', 'OBSOLETE')
    ),
    level_min INTEGER NOT NULL,
    level_max INTEGER NOT NULL,
    item_count INTEGER NOT NULL DEFAULT 0,
    attribute_count INTEGER NOT NULL DEFAULT 0,
    rule_count INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS equipment_knowledge_items (
    equipment_knowledge_id INTEGER PRIMARY KEY AUTOINCREMENT,
    equipment_import_id INTEGER NOT NULL REFERENCES equipment_knowledge_imports(equipment_import_id),
    item_name TEXT NOT NULL,
    equipment_level INTEGER NOT NULL,
    item_kind TEXT NOT NULL CHECK (item_kind IN ('EQUIPMENT', 'SPIRIT_ACCESSORY')),
    equipment_type TEXT NOT NULL,
    equipment_part TEXT NOT NULL,
    weapon_type TEXT NOT NULL DEFAULT '',
    gender_rule TEXT NOT NULL DEFAULT 'ANY' CHECK (gender_rule IN ('MALE', 'FEMALE', 'ANY')),
    growth_rule TEXT NOT NULL DEFAULT '',
    additional_attribute_rule TEXT NOT NULL DEFAULT '',
    special_notes TEXT NOT NULL DEFAULT '',
    rule_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        rule_status IN ('CONFIRMED', 'OBSOLETE')
    ),
    source_position TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(equipment_import_id, item_name, equipment_level, equipment_type, weapon_type)
);

CREATE INDEX IF NOT EXISTS idx_equipment_knowledge_name
    ON equipment_knowledge_items(item_name, equipment_level);
CREATE INDEX IF NOT EXISTS idx_equipment_knowledge_level_part
    ON equipment_knowledge_items(equipment_level, equipment_part, equipment_type);

CREATE TABLE IF NOT EXISTS equipment_knowledge_attributes (
    equipment_attribute_id INTEGER PRIMARY KEY AUTOINCREMENT,
    equipment_knowledge_id INTEGER NOT NULL REFERENCES equipment_knowledge_items(equipment_knowledge_id),
    production_method TEXT NOT NULL CHECK (
        production_method IN ('NORMAL', 'ENHANCED', 'TREASURE_MAP')
    ),
    attribute_name TEXT NOT NULL,
    minimum_value REAL NOT NULL,
    maximum_value REAL NOT NULL,
    unit TEXT NOT NULL DEFAULT '点',
    is_primary INTEGER NOT NULL DEFAULT 1 CHECK (is_primary IN (0, 1)),
    source_text TEXT NOT NULL DEFAULT '',
    UNIQUE(equipment_knowledge_id, production_method, attribute_name)
);

CREATE INDEX IF NOT EXISTS idx_equipment_attribute_lookup
    ON equipment_knowledge_attributes(attribute_name, minimum_value, maximum_value);

CREATE TABLE IF NOT EXISTS equipment_knowledge_rules (
    equipment_rule_knowledge_id INTEGER PRIMARY KEY AUTOINCREMENT,
    equipment_import_id INTEGER NOT NULL REFERENCES equipment_knowledge_imports(equipment_import_id),
    rule_key TEXT NOT NULL,
    rule_category TEXT NOT NULL,
    rule_text TEXT NOT NULL,
    rule_status TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK (
        rule_status IN ('CONFIRMED', 'OBSOLETE')
    ),
    source_position TEXT NOT NULL DEFAULT '',
    UNIQUE(equipment_import_id, rule_key)
);

-- Unified, source-bound game knowledge catalogue.  This is intentionally kept
-- in the rule database (rather than creating a tenth database) and is never
-- allowed to write account/current-asset facts.  A source row owns the exact
-- archived page/document, while entity rows expose small searchable facts.
CREATE TABLE IF NOT EXISTS game_knowledge_sources (
    source_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key TEXT NOT NULL UNIQUE,
    source_url TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL,
    source_type TEXT NOT NULL,
    trust_level TEXT NOT NULL DEFAULT 'C' CHECK (trust_level IN ('S', 'A', 'B', 'C')),
    game_version TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    content_sha256 TEXT NOT NULL,
    raw_content TEXT NOT NULL DEFAULT '',
    clean_text TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    review_status TEXT NOT NULL DEFAULT 'PENDING_REVIEW' CHECK (
        review_status IN ('PENDING_REVIEW', 'CONFIRMED', 'OBSOLETE')
    ),
    version_no INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS game_knowledge_source_versions (
    source_version_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES game_knowledge_sources(source_id),
    version_no INTEGER NOT NULL,
    content_sha256 TEXT NOT NULL,
    raw_content TEXT NOT NULL DEFAULT '',
    clean_text TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(source_id, version_no)
);

CREATE TRIGGER IF NOT EXISTS game_knowledge_source_versions_no_update
BEFORE UPDATE ON game_knowledge_source_versions BEGIN
    SELECT RAISE(ABORT, '游戏知识来源历史禁止修改');
END;

CREATE TRIGGER IF NOT EXISTS game_knowledge_source_versions_no_delete
BEFORE DELETE ON game_knowledge_source_versions BEGIN
    SELECT RAISE(ABORT, '游戏知识来源历史禁止删除');
END;

CREATE TABLE IF NOT EXISTS game_knowledge_entities (
    entity_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES game_knowledge_sources(source_id),
    entity_type TEXT NOT NULL,
    entity_name TEXT NOT NULL,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    category TEXT NOT NULL DEFAULT '',
    level_min INTEGER,
    level_max INTEGER,
    attributes_json TEXT NOT NULL DEFAULT '{}',
    effect_text TEXT NOT NULL DEFAULT '',
    usage_text TEXT NOT NULL DEFAULT '',
    restrictions_json TEXT NOT NULL DEFAULT '{}',
    source_position TEXT NOT NULL DEFAULT '',
    rule_status TEXT NOT NULL DEFAULT 'PENDING_REVIEW' CHECK (
        rule_status IN ('PENDING_REVIEW', 'CONFIRMED', 'OBSOLETE')
    ),
    game_version TEXT NOT NULL DEFAULT '',
    version_no INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(source_id, entity_type, entity_name, source_position)
);

CREATE INDEX IF NOT EXISTS idx_game_knowledge_entities_lookup
    ON game_knowledge_entities(entity_type, entity_name, rule_status);
CREATE INDEX IF NOT EXISTS idx_game_knowledge_entities_category
    ON game_knowledge_entities(category, rule_status);

CREATE TABLE IF NOT EXISTS game_knowledge_relations (
    relation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES game_knowledge_sources(source_id),
    source_entity_id INTEGER REFERENCES game_knowledge_entities(entity_id),
    relation_type TEXT NOT NULL,
    target_entity_type TEXT NOT NULL DEFAULT '',
    target_entity_name TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    rule_status TEXT NOT NULL DEFAULT 'PENDING_REVIEW' CHECK (
        rule_status IN ('PENDING_REVIEW', 'CONFIRMED', 'OBSOLETE')
    ),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(source_id, source_entity_id, relation_type, target_entity_type, target_entity_name)
);

CREATE TABLE IF NOT EXISTS knowledge_domain_coverage (
    domain_key TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    expected_scope TEXT NOT NULL DEFAULT '',
    source_policy TEXT NOT NULL DEFAULT '',
    current_count INTEGER NOT NULL DEFAULT 0,
    confirmed_count INTEGER NOT NULL DEFAULT 0,
    coverage_status TEXT NOT NULL DEFAULT 'EMPTY' CHECK (
        coverage_status IN ('EMPTY', 'PARTIAL', 'BASELINE', 'COMPLETE')
    ),
    missing_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    audited_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS game_knowledge_import_batches (
    import_batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_key TEXT NOT NULL UNIQUE,
    source_count INTEGER NOT NULL DEFAULT 0,
    entity_count INTEGER NOT NULL DEFAULT 0,
    relation_count INTEGER NOT NULL DEFAULT 0,
    import_status TEXT NOT NULL DEFAULT 'COMPLETED' CHECK (
        import_status IN ('RUNNING', 'COMPLETED', 'FAILED')
    ),
    summary_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    completed_at TEXT NOT NULL DEFAULT ''
);
"""


CHARACTER_SEEDS = (
    ("剑侠客", "人族", "MALE"), ("逍遥生", "人族", "MALE"),
    ("偃无师", "人族", "MALE"), ("飞燕女", "人族", "FEMALE"),
    ("英女侠", "人族", "FEMALE"), ("巫蛮儿", "人族", "FEMALE"),
    ("神天兵", "仙族", "MALE"), ("龙太子", "仙族", "MALE"),
    ("羽灵神", "仙族", "MALE"), ("舞天姬", "仙族", "FEMALE"),
    ("玄彩娥", "仙族", "FEMALE"), ("桃夭夭", "仙族", "FEMALE"),
    ("巨魔王", "魔族", "MALE"), ("虎头怪", "魔族", "MALE"),
    ("杀破狼", "魔族", "MALE"), ("狐美人", "魔族", "FEMALE"),
    ("骨精灵", "魔族", "FEMALE"), ("鬼潇潇", "魔族", "FEMALE"),
    ("孙小圣", "仙族", "MALE"),
)


WEAPON_SEEDS: dict[str, dict[str, Any]] = {
    "枪": {
        "roles": ["神天兵", "龙太子"],
        "items": [("玄铁矛", 60, 60, 0), ("金蛇信", 70, 70, 0), ("丈八点钢矛", 80, 80, 0),
                  ("暗夜", 90, 150, 0), ("梨花", 90, 150, 0), ("霹雳", 90, 150, 0),
                  ("刑天之逆", 120, 150, 1), ("五虎断魂", 120, 150, 1), ("飞龙在天", 120, 150, 1)],
    },
    "斧钺": {
        "roles": ["巨魔王", "虎头怪"],
        "items": [("乌金鬼头镰", 60, 60, 0), ("狂魔镰", 70, 70, 0), ("恶龙之齿", 80, 80, 0),
                  ("破魄", 90, 150, 0), ("肃魂", 90, 150, 0), ("无敌", 90, 150, 0),
                  ("五丁开山", 120, 150, 1), ("元神禁锢", 120, 150, 1), ("护法灭魔", 120, 150, 1)],
    },
    "剑": {
        "roles": ["逍遥生", "剑侠客", "偃无师"],
        "items": [("游龙剑", 60, 60, 0), ("北斗七星剑", 70, 70, 0), ("碧玉剑", 80, 80, 0),
                  ("鱼肠", 90, 150, 0), ("倚天", 90, 150, 0), ("湛卢", 90, 150, 0),
                  ("魏武青虹", 120, 150, 1), ("灵犀神剑", 120, 150, 1), ("四法青云", 120, 150, 1)],
    },
    "双短剑": {
        "roles": ["英女侠", "飞燕女"],
        "items": [("赤焰双剑", 60, 60, 0), ("墨玉双剑", 70, 70, 0), ("梅花双剑", 80, 80, 0),
                  ("阴阳", 90, 150, 0), ("月光", 90, 150, 0), ("灵蛇", 90, 150, 0),
                  ("金龙双剪", 120, 150, 1), ("连理双树", 120, 150, 1), ("祖龙对剑", 120, 150, 1)],
    },
    "飘带": {
        "roles": ["舞天姬", "玄彩娥", "桃夭夭"],
        "items": [("七彩罗刹", 60, 60, 0), ("缚神绫", 70, 70, 0), ("九天仙绫", 80, 80, 0),
                  ("彩虹", 90, 150, 0), ("流云", 90, 150, 0), ("碧波", 90, 150, 0),
                  ("秋水落霞", 120, 150, 1), ("晃金仙绳", 120, 150, 1), ("此最相思", 120, 150, 1)],
    },
    "爪": {
        "roles": ["狐美人", "骨精灵", "鬼潇潇"],
        "items": [("青刚刺", 60, 60, 0), ("华光刺", 70, 70, 0), ("龙鳞刺", 80, 80, 0),
                  ("撕天", 90, 150, 0), ("毒牙", 90, 150, 0), ("胭脂", 90, 150, 0),
                  ("九阴勾魂", 120, 150, 1), ("雪蚕之刺", 120, 150, 1), ("贵霜之牙", 120, 150, 1)],
    },
    "扇": {
        "roles": ["逍遥生", "龙太子"],
        "items": [("神火扇", 60, 60, 0), ("阴风扇", 70, 70, 0), ("风云雷电", 80, 80, 0),
                  ("太极", 90, 150, 0), ("玉龙", 90, 150, 0), ("秋风", 90, 150, 0),
                  ("画龙点睛", 120, 150, 1), ("秋水人家", 120, 150, 1), ("逍遥江湖", 120, 150, 1)],
    },
    "魔棒": {
        "roles": ["玄彩娥", "骨精灵"],
        "items": [("满天星", 60, 60, 0), ("水晶棒", 70, 70, 0), ("日月光华", 80, 80, 0),
                  ("沧海", 90, 150, 0), ("红莲", 90, 150, 0), ("盘龙", 90, 150, 0),
                  ("降魔玉杵", 120, 150, 1), ("青藤玉树", 120, 150, 1), ("墨玉骷髅", 120, 150, 1)],
    },
    "锤": {
        "roles": ["神天兵", "虎头怪"],
        "items": [("震天锤", 60, 60, 0), ("巨灵神锤", 70, 70, 0), ("天崩地裂", 80, 80, 0),
                  ("八卦", 90, 150, 0), ("鬼牙", 90, 150, 0), ("雷神", 90, 150, 0),
                  ("混元金锤", 120, 140, 1), ("九瓣莲花", 120, 140, 1), ("鬼王蚀日", 120, 140, 1)],
    },
    "鞭": {
        "roles": ["英女侠", "狐美人"],
        "items": [("青藤柳叶鞭", 60, 60, 0), ("雷鸣嗜血鞭", 70, 70, 0), ("混元金钩", 80, 80, 0),
                  ("龙筋", 90, 150, 0), ("百花", 90, 150, 0), ("吹雪", 90, 150, 0),
                  ("游龙惊鸿", 120, 150, 1), ("仙人指路", 120, 150, 1), ("血之刺藤", 120, 150, 1)],
    },
    "环圈": {
        "roles": ["飞燕女", "舞天姬"],
        "items": [("蛇形月", 60, 60, 0), ("子母双月", 70, 70, 0), ("斜月狼牙", 80, 80, 0),
                  ("如意", 90, 150, 0), ("乾坤", 90, 150, 0), ("月光", 90, 150, 0),
                  ("别情离恨", 120, 150, 1), ("金玉双环", 120, 150, 1), ("九天金线", 120, 150, 1)],
    },
    "刀": {
        "roles": ["剑侠客", "巨魔王"],
        "items": [("狼牙刀", 60, 60, 0), ("龙鳞宝刀", 70, 70, 0), ("黑炎魔刀", 80, 80, 0),
                  ("冷月", 90, 150, 0), ("屠龙", 90, 150, 0), ("血刃", 90, 150, 0),
                  ("偃月青龙", 120, 150, 1), ("晓风残月", 120, 150, 1), ("斩妖泣血", 120, 150, 1)],
    },
    "法杖": {
        "roles": ["巫蛮儿", "羽灵神", "孙小圣"],
        "items": [("腾云杖", 60, 60, 0), ("引魂杖", 70, 70, 0), ("碧玺杖", 80, 80, 0),
                  ("业焰", 90, 150, 0), ("玉辉", 90, 150, 0), ("鹿鸣", 90, 150, 0),
                  ("庄周梦蝶", 120, 140, 1), ("凤翼流珠", 120, 140, 1), ("雪蟒霜寒", 120, 140, 1)],
    },
    "棍": {
        "roles": ["孙小圣"],
        "items": [],
    },
}


EQUIPMENT_RESTRICTIONS = (
    ("男衣", "MALE", "男性角色衣服；女性角色禁止使用"),
    ("铠甲", "MALE", "男性角色衣服；女性角色禁止使用"),
    ("女衣", "FEMALE", "女性角色衣服；男性角色禁止使用"),
    ("头盔", "MALE", "男性角色头部装备；女性角色禁止使用"),
    ("发钗", "FEMALE", "女性角色头部装备；男性角色禁止使用"),
    ("项链", "ANY", "男女角色通用"), ("腰带", "ANY", "男女角色通用"),
    ("鞋子", "ANY", "男女角色通用"), ("灵饰", "ANY", "男女角色通用"),
)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


@contextmanager
def connect_game_rule_database(database_path: Path):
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


def _seed_rules(connection: sqlite3.Connection) -> None:
    for role_name, race, gender in CHARACTER_SEEDS:
        role_source = OFFICIAL_2026_ROLE_SOURCE if role_name == "孙小圣" else OFFICIAL_WEAPON_SOURCE
        connection.execute(
            """
            INSERT OR IGNORE INTO character_rules(
                role_name, race, gender, rule_status, source_url, source_title
            ) VALUES(?, ?, ?, 'CONFIRMED', ?, ?)
            """,
            (role_name, race, gender, role_source, OFFICIAL_WEAPON_SOURCE_TITLE),
        )
    for weapon_type, rule in WEAPON_SEEDS.items():
        connection.execute(
            """
            INSERT INTO weapon_type_rules(
                weapon_type, allowed_roles_json, rule_status, source_url, source_title
            ) VALUES(?, ?, 'CONFIRMED', ?, ?)
            ON CONFLICT(weapon_type) DO UPDATE SET
                allowed_roles_json=excluded.allowed_roles_json,
                rule_status='CONFIRMED',
                source_url=excluded.source_url,
                source_title=excluded.source_title,
                updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE weapon_type_rules.allowed_roles_json<>excluded.allowed_roles_json
               OR weapon_type_rules.rule_status<>'CONFIRMED'
               OR weapon_type_rules.source_url<>excluded.source_url
               OR weapon_type_rules.source_title<>excluded.source_title
            """,
            (weapon_type, _json(rule["roles"]), OFFICIAL_WEAPON_SOURCE, OFFICIAL_WEAPON_SOURCE_TITLE),
        )
        for weapon_name, min_level, max_level, enhanced in rule["items"]:
            connection.execute(
                """
                INSERT OR IGNORE INTO weapon_catalog(
                    weapon_name, weapon_type, min_level, max_level, enhanced,
                    rule_status, source_url, source_title
                ) VALUES(?, ?, ?, ?, ?, 'CONFIRMED', ?, ?)
                """,
                (
                    weapon_name, weapon_type, min_level, max_level, enhanced,
                    OFFICIAL_WEAPON_SOURCE, OFFICIAL_WEAPON_SOURCE_TITLE,
                ),
            )
    for category, gender_rule, rule_text in EQUIPMENT_RESTRICTIONS:
        connection.execute(
            """
            INSERT OR IGNORE INTO equipment_restrictions(
                equipment_category, gender_rule, rule_text, rule_status,
                source_url, source_title
            ) VALUES(?, ?, ?, 'CONFIRMED', ?, ?)
            """,
            (category, gender_rule, rule_text, OFFICIAL_WEAPON_SOURCE, OFFICIAL_WEAPON_SOURCE_TITLE),
        )
    for role_name, race, gender in CHARACTER_SEEDS:
        role_source = OFFICIAL_2026_ROLE_SOURCE if role_name == "孙小圣" else OFFICIAL_WEAPON_SOURCE
        allowed_weapons = [
            weapon_type
            for weapon_type, rule in WEAPON_SEEDS.items()
            if role_name in rule["roles"]
        ]
        equipment_limits = {
            "allowed": [
                category
                for category, gender_rule, _text in EQUIPMENT_RESTRICTIONS
                if gender_rule == "ANY" or gender_rule == gender
            ],
            "blocked": [
                category
                for category, gender_rule, _text in EQUIPMENT_RESTRICTIONS
                if gender_rule != "ANY" and gender_rule != gender
            ],
        }
        connection.execute(
            """
            INSERT INTO character_equipment_rule(
                role_name, gender, race, allowed_weapon_types_json,
                equipment_restrictions_json, rule_status, source_url, source_title
            ) VALUES(?, ?, ?, ?, ?, 'CONFIRMED', ?, ?)
            ON CONFLICT(role_name) DO UPDATE SET
                gender=excluded.gender,
                race=excluded.race,
                allowed_weapon_types_json=excluded.allowed_weapon_types_json,
                equipment_restrictions_json=excluded.equipment_restrictions_json,
                source_url=excluded.source_url,
                source_title=excluded.source_title,
                updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE character_equipment_rule.gender<>excluded.gender
               OR character_equipment_rule.race<>excluded.race
               OR character_equipment_rule.allowed_weapon_types_json<>excluded.allowed_weapon_types_json
               OR character_equipment_rule.equipment_restrictions_json<>excluded.equipment_restrictions_json
               OR character_equipment_rule.source_url<>excluded.source_url
               OR character_equipment_rule.source_title<>excluded.source_title
            """,
            (
                role_name, gender, race, _json(allowed_weapons), _json(equipment_limits),
                role_source, OFFICIAL_WEAPON_SOURCE_TITLE,
            ),
        )


def initialize_game_rule_database(database_path: Path) -> Path:
    path = Path(database_path).resolve()
    with connect_game_rule_database(path) as connection:
        connection.executescript(SCHEMA_SQL)
        row = connection.execute(
            "SELECT value FROM game_rule_meta WHERE key='schema_version'"
        ).fetchone()
        if row is None:
            connection.execute(
                "INSERT INTO game_rule_meta(key, value) VALUES('schema_version', ?)",
                (str(GAME_RULE_SCHEMA_VERSION),),
            )
        elif int(row["value"]) > GAME_RULE_SCHEMA_VERSION:
            raise RuntimeError(
                f"游戏规则库版本不兼容：当前={row['value']}，程序={GAME_RULE_SCHEMA_VERSION}"
            )
        elif int(row["value"]) < GAME_RULE_SCHEMA_VERSION:
            connection.execute(
                "UPDATE game_rule_meta SET value=? WHERE key='schema_version'",
                (str(GAME_RULE_SCHEMA_VERSION),),
            )
        current = connection.execute(
            "SELECT game_version_id FROM game_versions WHERE status='CURRENT' LIMIT 1"
        ).fetchone()
        if current is None:
            connection.execute(
                """
                INSERT INTO game_versions(
                    version_code, version_name, released_at, impact_json, status, source
                ) VALUES(?, ?, ?, ?, 'CURRENT', ?)
                """,
                (
                    "LOCAL-2026.08.11",
                    "本地已确认规则基线",
                    "2026-08-11",
                    _json(
                        {
                            "SECT": "未记录变更",
                            "EQUIPMENT": "角色与装备兼容规则基线",
                            "PET": "未记录变更",
                            "SKILL": "未记录变更",
                            "FORMULA": "仅使用已审核公式",
                        }
                    ),
                    "本地确认规则；不冒充官方版本号",
                ),
            )
        _seed_rules(connection)
        connection.commit()
    return path


class GameRuleRepository:
    def __init__(self, database_path: Path):
        self.database_path = initialize_game_rule_database(database_path)

    @staticmethod
    def normalize_weapon_type(value: Any) -> str:
        text = str(value or "").strip()
        aliases = {
            "枪矛": "枪", "枪": "枪", "斧": "斧钺", "斧钺": "斧钺",
            "爪刺": "爪", "爪": "爪", "圈": "环圈", "环": "环圈", "环圈": "环圈",
            "棒": "魔棒", "魔法棒": "魔棒", "魔棒": "魔棒", "双剑": "双短剑",
        }
        return aliases.get(text, text)

    def current_game_version(self) -> dict[str, Any]:
        with connect_game_rule_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM game_versions WHERE status='CURRENT' "
                "ORDER BY game_version_id DESC LIMIT 1"
            ).fetchone()
            if row is None:
                raise RuntimeError("尚未设置当前游戏规则版本")
            result = dict(row)
            result["impact"] = json.loads(result.pop("impact_json") or "{}")
            result["rule_changes"] = [
                dict(item)
                for item in connection.execute(
                    "SELECT * FROM game_version_rule_changes WHERE game_version_id=? "
                    "ORDER BY game_version_rule_change_id",
                    (int(result["game_version_id"]),),
                ).fetchall()
            ]
            return result

    def list_game_versions(self, limit: int = 200) -> list[dict[str, Any]]:
        with connect_game_rule_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM game_versions
                ORDER BY CASE status WHEN 'CURRENT' THEN 0 WHEN 'PENDING' THEN 1 ELSE 2 END,
                         released_at DESC, game_version_id DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["impact"] = json.loads(item.pop("impact_json") or "{}")
                result.append(item)
            return result

    def add_game_version(
        self, payload: Mapping[str, Any], *, make_current: bool = False
    ) -> int:
        version_code = str(payload.get("version_code") or "").strip()
        version_name = str(payload.get("version_name") or "").strip()
        if not version_code or not version_name:
            raise ValueError("游戏版本号和版本名称不能为空")
        status = "CURRENT" if make_current else "PENDING"
        with connect_game_rule_database(self.database_path) as connection:
            if make_current:
                connection.execute(
                    "UPDATE game_versions SET status='HISTORICAL', "
                    "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                    "WHERE status='CURRENT'"
                )
            cursor = connection.execute(
                """
                INSERT INTO game_versions(
                    version_code, version_name, released_at, impact_json, status, source
                ) VALUES(?, ?, ?, ?, ?, ?)
                """,
                (
                    version_code,
                    version_name,
                    str(payload.get("released_at") or ""),
                    _json(dict(payload.get("impact") or {})),
                    status,
                    str(payload.get("source") or ""),
                ),
            )
            return int(cursor.lastrowid)

    def activate_game_version(self, game_version_id: int) -> None:
        with connect_game_rule_database(self.database_path) as connection:
            target = connection.execute(
                "SELECT 1 FROM game_versions WHERE game_version_id=?",
                (int(game_version_id),),
            ).fetchone()
            if target is None:
                raise ValueError("游戏版本不存在")
            connection.execute(
                "UPDATE game_versions SET status='HISTORICAL', "
                "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                "WHERE status='CURRENT'"
            )
            connection.execute(
                "UPDATE game_versions SET status='CURRENT', "
                "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                "WHERE game_version_id=?",
                (int(game_version_id),),
            )

    def add_game_version_rule_change(
        self, game_version_id: int, payload: Mapping[str, Any]
    ) -> int:
        domain = str(payload.get("rule_domain") or "").upper()
        if domain not in {"SECT", "EQUIPMENT", "PET", "SKILL", "FORMULA"}:
            raise ValueError("版本影响类型不合法")
        summary = str(payload.get("summary") or "").strip()
        if not summary:
            raise ValueError("版本规则变化摘要不能为空")
        with connect_game_rule_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO game_version_rule_changes(
                    game_version_id, rule_domain, rule_key, change_type, summary, source
                ) VALUES(?, ?, ?, ?, ?, ?)
                """,
                (
                    int(game_version_id),
                    domain,
                    str(payload.get("rule_key") or ""),
                    str(payload.get("change_type") or "UPDATED").upper(),
                    summary,
                    str(payload.get("source") or ""),
                ),
            )
            return int(cursor.lastrowid)

    def weapon_rule(self, *, weapon_name: str = "", weapon_type: str = "") -> dict[str, Any] | None:
        normalized_type = self.normalize_weapon_type(weapon_type)
        with connect_game_rule_database(self.database_path) as connection:
            catalog = None
            if weapon_name:
                catalog = connection.execute(
                    """
                    SELECT * FROM weapon_catalog
                    WHERE weapon_name=? AND rule_status='CONFIRMED'
                    ORDER BY version_no DESC LIMIT 1
                    """,
                    (str(weapon_name).strip(),),
                ).fetchone()
                if catalog is not None:
                    normalized_type = str(catalog["weapon_type"])
            if not normalized_type:
                return None
            type_row = connection.execute(
                """
                SELECT * FROM weapon_type_rules
                WHERE weapon_type=? AND rule_status='CONFIRMED'
                ORDER BY version_no DESC LIMIT 1
                """,
                (normalized_type,),
            ).fetchone()
            if type_row is None:
                return None
            result = dict(type_row)
            result["allowed_roles"] = json.loads(result.pop("allowed_roles_json"))
            if catalog is not None:
                result["catalog"] = dict(catalog)
            return result

    def list_character_equipment_rules(self) -> list[dict[str, Any]]:
        with connect_game_rule_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM character_equipment_rule "
                "WHERE rule_status='CONFIRMED' ORDER BY race, gender, role_name"
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["allowed_weapon_types"] = json.loads(item.pop("allowed_weapon_types_json"))
            item["equipment_restrictions"] = json.loads(item.pop("equipment_restrictions_json"))
            result.append(item)
        return result

    def character_equipment_profile(self, role_name: str) -> dict[str, Any] | None:
        role = str(role_name or "").strip()
        if not role:
            return None
        with connect_game_rule_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM character_equipment_rule "
                "WHERE role_name=? AND rule_status='CONFIRMED'",
                (role,),
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["allowed_weapon_types"] = json.loads(result.pop("allowed_weapon_types_json"))
        result["equipment_restrictions"] = json.loads(result.pop("equipment_restrictions_json"))
        return result

    @staticmethod
    def _equipment_category(item: Mapping[str, Any]) -> str:
        explicit = str(item.get("equipment_category") or item.get("slot") or "").strip()
        name = str(item.get("item_name") or "")
        combined = f"{explicit}{name}"
        for category in ("女衣", "铠甲", "男衣", "头盔", "发钗", "项链", "腰带", "鞋子", "灵饰"):
            if category in combined:
                return category
        return explicit

    def check_equipment_compatibility(
        self, character: Mapping[str, Any], item: Mapping[str, Any]
    ) -> dict[str, Any]:
        evidence: list[dict[str, Any]] = []
        blockers: list[str] = []
        missing: list[str] = []
        slot = str(item.get("slot") or item.get("equipment_category") or "")
        weapon_type = self.normalize_weapon_type(item.get("weapon_type"))
        is_weapon = "武器" in slot or bool(weapon_type) or bool(item.get("weapon_name"))
        if is_weapon:
            rule = self.weapon_rule(
                weapon_name=str(item.get("weapon_name") or item.get("item_name") or ""),
                weapon_type=weapon_type,
            )
            if rule is None:
                missing.append("已确认武器类型或武器名称规则")
            else:
                evidence.append(
                    {
                        "rule_id": f"weapon_type_rule_id:{rule['weapon_type_rule_id']}",
                        "weapon_type": rule["weapon_type"],
                        "source_url": rule["source_url"],
                        "source_title": rule["source_title"],
                    }
                )
                role = str(character.get("character_role") or "").strip()
                if not role:
                    missing.append("角色造型")
                elif role not in rule["allowed_roles"]:
                    blockers.append(
                        f"角色造型“{role}”不能使用{rule['weapon_type']}；允许角色："
                        + "、".join(rule["allowed_roles"])
                    )

        category = self._equipment_category(item)
        if category:
            with connect_game_rule_database(self.database_path) as connection:
                row = connection.execute(
                    """
                    SELECT * FROM equipment_restrictions
                    WHERE equipment_category=? AND rule_status='CONFIRMED'
                    ORDER BY version_no DESC LIMIT 1
                    """,
                    (category,),
                ).fetchone()
            if row is not None:
                rule = dict(row)
                evidence.append(
                    {
                        "rule_id": f"equipment_rule_id:{rule['equipment_rule_id']}",
                        "equipment_category": category,
                        "source_url": rule["source_url"],
                        "source_title": rule["source_title"],
                    }
                )
                expected = str(rule["gender_rule"])
                gender = str(character.get("gender") or "UNKNOWN").upper()
                if expected != "ANY" and gender == "UNKNOWN":
                    missing.append("角色性别")
                elif expected != "ANY" and gender != expected:
                    blockers.append(rule["rule_text"])

        if blockers:
            status = "BLOCKED"
            conclusion = "规则不允许使用，禁止推荐"
        elif missing:
            status = "UNKNOWN"
            conclusion = "当前资料不足，无法确定。"
        else:
            status = "ALLOWED"
            conclusion = "已通过当前已确认游戏规则检查"
        return {
            "status": status,
            "conclusion": conclusion,
            "blockers": blockers,
            "missing": list(dict.fromkeys(missing)),
            "evidence": evidence,
            "priority_policy": "游戏规则 > 当前账号事实 > 数字属性 > 攻略 > 历史AI方案 > 模型推理",
        }

    def apply_confirmed_candidate(self, payload: Mapping[str, Any], *, source: str) -> dict[str, Any]:
        """Apply only a human-confirmed, explicitly structured rule candidate."""
        rule_type = str(payload.get("rule_type") or "")
        if rule_type != "equipment_restriction":
            raise ValueError("当前候选没有可安全写入的结构化核心规则；仅保留为已确认公共知识")
        category = str(payload.get("equipment_category") or "").strip()
        gender_rule = str(payload.get("gender_rule") or "ANY").upper()
        rule_text = str(payload.get("rule_text") or "").strip()
        if not category or gender_rule not in {"MALE", "FEMALE", "ANY"} or not rule_text:
            raise ValueError("结构化规则字段不完整")
        with connect_game_rule_database(self.database_path) as connection:
            old = connection.execute(
                "SELECT * FROM equipment_restrictions WHERE equipment_category=?", (category,)
            ).fetchone()
            connection.execute(
                """
                INSERT INTO equipment_restrictions(
                    equipment_category, gender_rule, rule_text, rule_status,
                    source_url, source_title, version_no
                ) VALUES(?, ?, ?, 'CONFIRMED', ?, ?, 1)
                ON CONFLICT(equipment_category) DO UPDATE SET
                    gender_rule=excluded.gender_rule, rule_text=excluded.rule_text,
                    rule_status='CONFIRMED', source_url=excluded.source_url,
                    source_title=excluded.source_title, version_no=version_no+1,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    category, gender_rule, rule_text, str(payload.get("source_url") or ""),
                    str(payload.get("source_title") or source),
                ),
            )
            connection.execute(
                """
                INSERT INTO game_rule_audit(
                    action, rule_kind, rule_key, old_value_json, new_value_json, source
                ) VALUES('CONFIRMED_CANDIDATE_APPLIED', 'equipment_restriction', ?, ?, ?, ?)
                """,
                (category, _json(dict(old) if old else {}), _json(dict(payload)), source),
            )
            connection.commit()
        return {"rule_type": rule_type, "equipment_category": category, "status": "CONFIRMED"}

    def counts(self) -> dict[str, int]:
        tables = (
            "character_rules", "weapon_type_rules", "weapon_catalog",
            "equipment_restrictions", "character_equipment_rule", "game_versions",
            "game_version_rule_changes", "game_knowledge_sources",
            "game_knowledge_entities", "game_knowledge_relations",
            "knowledge_domain_coverage",
        )
        with connect_game_rule_database(self.database_path) as connection:
            return {
                table: int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
                for table in tables
            }

    def ai_context(self) -> dict[str, Any]:
        counts = self.counts()
        return {
            "database": "game_rule_database",
            "confirmed_counts": counts,
            "priority": "游戏规则优先于账号事实、数字属性、攻略、历史AI方案和模型推理",
            "safety": "规则缺失或角色造型/性别缺失时返回当前资料不足，禁止猜测适配",
            "official_source": OFFICIAL_WEAPON_SOURCE,
            "game_version": self.current_game_version(),
        }

    def relevant_rules(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        text = str(query or "")
        results: list[dict[str, Any]] = []
        with connect_game_rule_database(self.database_path) as connection:
            for row in connection.execute(
                "SELECT * FROM weapon_catalog WHERE rule_status='CONFIRMED' ORDER BY weapon_rule_id"
            ):
                if row["weapon_name"] in text:
                    type_row = connection.execute(
                        "SELECT * FROM weapon_type_rules WHERE weapon_type=? AND rule_status='CONFIRMED'",
                        (row["weapon_type"],),
                    ).fetchone()
                    results.append(
                        {
                            "rule_id": f"weapon_rule_id:{row['weapon_rule_id']}",
                            "rule_type": "weapon_catalog",
                            "weapon_name": row["weapon_name"],
                            "weapon_type": row["weapon_type"],
                            "level_range": [row["min_level"], row["max_level"]],
                            "allowed_roles": json.loads(type_row["allowed_roles_json"]) if type_row else [],
                            "source_url": row["source_url"],
                        }
                    )
            for row in connection.execute(
                "SELECT * FROM weapon_type_rules WHERE rule_status='CONFIRMED' ORDER BY weapon_type_rule_id"
            ):
                if row["weapon_type"] in text and not any(
                    item.get("weapon_type") == row["weapon_type"] for item in results
                ):
                    results.append(
                        {
                            "rule_id": f"weapon_type_rule_id:{row['weapon_type_rule_id']}",
                            "rule_type": "weapon_type",
                            "weapon_type": row["weapon_type"],
                            "allowed_roles": json.loads(row["allowed_roles_json"]),
                            "source_url": row["source_url"],
                        }
                    )
            for row in connection.execute(
                "SELECT * FROM equipment_restrictions WHERE rule_status='CONFIRMED' ORDER BY equipment_rule_id"
            ):
                if row["equipment_category"] in text:
                    results.append(
                        {
                            "rule_id": f"equipment_rule_id:{row['equipment_rule_id']}",
                            "rule_type": "equipment_restriction",
                            "equipment_category": row["equipment_category"],
                            "gender_rule": row["gender_rule"],
                            "rule_text": row["rule_text"],
                            "source_url": row["source_url"],
                        }
                    )
        return results[: int(limit)]
