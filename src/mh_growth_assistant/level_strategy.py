from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .database import ManagedConnection
from .knowledge_database import connect_knowledge_database


LEVEL_STRATEGY_DATABASE = "梦幻账号成长投资助手_等级生态库.sqlite3"
MAINSTREAM_LEVELS = (69, 109, 129, 159, 175)
LEVEL_STRATEGY_SCHEMA_VERSION = 1


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS level_strategy_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS level_ecosystems (
    level INTEGER PRIMARY KEY,
    stage_name TEXT NOT NULL,
    ecosystem_status TEXT NOT NULL,
    applicable_gameplay_json TEXT NOT NULL DEFAULT '[]',
    equipment_system_json TEXT NOT NULL DEFAULT '[]',
    pet_system_json TEXT NOT NULL DEFAULT '[]',
    cultivation_standard_json TEXT NOT NULL DEFAULT '{}',
    income_model_json TEXT NOT NULL DEFAULT '{}',
    upgrade_advice_json TEXT NOT NULL DEFAULT '[]',
    source_policy TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS structured_guide_knowledge (
    guide_knowledge_id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL,
    title TEXT NOT NULL,
    applicable_level INTEGER NOT NULL DEFAULT 0,
    applicable_sects_json TEXT NOT NULL DEFAULT '[]',
    applicable_gameplay_json TEXT NOT NULL DEFAULT '[]',
    core_rules_json TEXT NOT NULL DEFAULT '[]',
    recommended_routes_json TEXT NOT NULL DEFAULT '[]',
    prohibited_items_json TEXT NOT NULL DEFAULT '[]',
    source_excerpt TEXT NOT NULL DEFAULT '',
    source_position TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    extraction_method TEXT NOT NULL DEFAULT 'DETERMINISTIC',
    review_status TEXT NOT NULL DEFAULT 'CONFIRMED',
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE(document_id, applicable_level)
);

CREATE INDEX IF NOT EXISTS idx_structured_guide_level
    ON structured_guide_knowledge(applicable_level, review_status, category);
CREATE INDEX IF NOT EXISTS idx_structured_guide_document
    ON structured_guide_knowledge(document_id, review_status);
"""


SECTS = (
    "大唐官府", "方寸山", "化生寺", "女儿村", "神木林", "天机城", "普陀山",
    "龙宫", "五庄观", "凌波城", "花果山", "魔王寨", "阴曹地府", "狮驼岭",
    "盘丝洞", "无底洞", "女魃墓", "东海渊", "九黎城",
)
GAMEPLAY_TERMS = (
    "五开", "日常", "副本", "侠士", "周末活动", "抓鬼", "封妖", "师门",
    "神器", "地煞", "天罡", "任务", "赚钱", "摆摊", "养号", "出售",
)
RULE_MARKERS = ("必须", "需要", "要求", "适合", "优先", "至少", "建议")
PROHIBITED_MARKERS = ("禁止", "不要", "不建议", "不能", "避免", "不适合")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _loads(value: str, default: Any) -> Any:
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def connect_level_strategy_database(database_path: Path) -> sqlite3.Connection:
    path = Path(database_path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10, factory=ManagedConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=5000")
    connection.execute("PRAGMA journal_mode=WAL")
    return connection


def initialize_level_strategy_database(database_path: Path) -> Path:
    path = Path(database_path).resolve()
    with connect_level_strategy_database(path) as connection:
        connection.executescript(SCHEMA_SQL)
        connection.execute(
            "INSERT OR REPLACE INTO level_strategy_meta(key, value) VALUES ('schema_version', ?)",
            (str(LEVEL_STRATEGY_SCHEMA_VERSION),),
        )
        for level in MAINSTREAM_LEVELS:
            connection.execute(
                """
                INSERT INTO level_ecosystems(
                    level, stage_name, ecosystem_status, source_policy
                ) VALUES (?, ?, 'MAINSTREAM', ?)
                ON CONFLICT(level) DO NOTHING
                """,
                (
                    level,
                    f"{level}级成熟生态",
                    "具体玩法、装备、宝宝、修炼、收益与升级建议只从已导入攻略提取，禁止按等级数字自行推导",
                ),
            )
    return path


def _sentences(content: str) -> list[str]:
    normalized = re.sub(r"\s+", " ", str(content or "")).strip()
    return [item.strip() for item in re.split(r"(?<=[。！？；])|\n+", normalized) if item.strip()]


def _bounded(items: Iterable[str], limit: int = 8) -> list[str]:
    result: list[str] = []
    for item in items:
        value = str(item).strip()
        if not value or value in result:
            continue
        result.append(value[:260])
        if len(result) >= limit:
            break
    return result


def _extract_document_rows(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    title = str(row.get("file_name") or "")
    content = str(row.get("content") or "")
    searchable = f"{title}\n{row.get('tags') or ''}\n{row.get('category') or ''}\n{content}"
    levels = [level for level in MAINSTREAM_LEVELS if re.search(rf"(?<!\d){level}(?:级)?(?!\d)", searchable)]
    if not levels:
        levels = [0]
    sects = [sect for sect in SECTS if sect in searchable]
    gameplay = [term for term in GAMEPLAY_TERMS if term in searchable]
    sentences = _sentences(content)
    rules = _bounded(item for item in sentences if any(marker in item for marker in RULE_MARKERS))
    routes = _bounded(
        item for item in sentences
        if any(marker in item for marker in ("路线", "提升", "培养", "配置", "选择", "升级"))
    )
    prohibited = _bounded(
        item for item in sentences if any(marker in item for marker in PROHIBITED_MARKERS)
    )
    excerpt = "\n".join((rules + routes + prohibited)[:8]) or content[:1200]
    result = []
    for level in levels:
        result.append(
            {
                "document_id": str(row.get("document_id") or ""),
                "title": title,
                "applicable_level": level,
                "applicable_sects": sects,
                "applicable_gameplay": gameplay,
                "core_rules": rules,
                "recommended_routes": routes,
                "prohibited_items": prohibited,
                "source_excerpt": excerpt[:2200],
                "source_position": "原文正文（确定性关键词提取）",
                "category": str(row.get("category") or ""),
                "tags": str(row.get("tags") or ""),
                "content_hash": str(row.get("content_hash") or hashlib.sha256(content.encode("utf-8")).hexdigest()),
            }
        )
    return result


class LevelStrategyRepository:
    def __init__(self, database_path: Path, knowledge_database_path: Path):
        self.database_path = initialize_level_strategy_database(database_path)
        self.knowledge_database_path = Path(knowledge_database_path).resolve()

    def _knowledge_signature(self) -> str:
        with connect_knowledge_database(self.knowledge_database_path) as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS amount, COALESCE(MAX(updated_at), '') AS newest "
                "FROM knowledge_documents WHERE is_active=1"
            ).fetchone()
        return hashlib.sha256(f"{row['amount']}|{row['newest']}".encode("utf-8")).hexdigest()

    def synchronize(self, *, force: bool = False) -> dict[str, int | bool]:
        signature = self._knowledge_signature()
        with connect_level_strategy_database(self.database_path) as connection:
            existing = connection.execute(
                "SELECT value FROM level_strategy_meta WHERE key='knowledge_signature'"
            ).fetchone()
        if not force and existing and str(existing["value"]) == signature:
            return {"changed": False, "documents": 0, "structured_rows": 0}

        with connect_knowledge_database(self.knowledge_database_path) as connection:
            documents = [
                dict(row) for row in connection.execute(
                    "SELECT document_id, file_name, category, tags, content, content_hash "
                    "FROM knowledge_documents WHERE is_active=1 ORDER BY knowledge_id"
                ).fetchall()
            ]
        structured = [item for row in documents for item in _extract_document_rows(row)]
        with connect_level_strategy_database(self.database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM structured_guide_knowledge")
            for item in structured:
                connection.execute(
                    """
                    INSERT INTO structured_guide_knowledge(
                        document_id, title, applicable_level, applicable_sects_json,
                        applicable_gameplay_json, core_rules_json, recommended_routes_json,
                        prohibited_items_json, source_excerpt, source_position, category,
                        tags, content_hash
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["document_id"], item["title"], item["applicable_level"],
                        _json(item["applicable_sects"]), _json(item["applicable_gameplay"]),
                        _json(item["core_rules"]), _json(item["recommended_routes"]),
                        _json(item["prohibited_items"]), item["source_excerpt"],
                        item["source_position"], item["category"], item["tags"],
                        item["content_hash"],
                    ),
                )
            connection.execute(
                "INSERT OR REPLACE INTO level_strategy_meta(key, value) VALUES ('knowledge_signature', ?)",
                (signature,),
            )
        return {"changed": True, "documents": len(documents), "structured_rows": len(structured)}

    @staticmethod
    def classify_level(level: Any) -> dict[str, Any]:
        try:
            numeric = int(level)
        except (TypeError, ValueError):
            numeric = 0
        return {
            "level": numeric or None,
            "is_mainstream": numeric in MAINSTREAM_LEVELS,
            "ecosystem": f"{numeric}级成熟生态" if numeric in MAINSTREAM_LEVELS else "非主流或未记录等级",
            "warning": "" if numeric in MAINSTREAM_LEVELS else "不是当前已确认的69/109/129/159/175成熟生态，禁止按相邻等级自动推导路线。",
        }

    @staticmethod
    def _keywords(question: str) -> list[str]:
        terms = re.findall(r"[\u4e00-\u9fffA-Za-z0-9]+", str(question or ""))
        return [term.casefold() for term in terms if len(term) >= 2][:12]

    def relevant_guides(self, level: int, question: str, limit: int = 5) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 20))
        keywords = self._keywords(question)
        with connect_level_strategy_database(self.database_path) as connection:
            rows = [
                dict(row) for row in connection.execute(
                    "SELECT * FROM structured_guide_knowledge "
                    "WHERE review_status='CONFIRMED' AND applicable_level=? "
                    "ORDER BY CASE WHEN category='五开攻略' THEN 0 ELSE 1 END, guide_knowledge_id",
                    (int(level),),
                ).fetchall()
            ]
        def score(row: Mapping[str, Any]) -> tuple[int, int]:
            text = " ".join(
                str(row.get(key) or "")
                for key in ("title", "category", "tags", "source_excerpt")
            ).casefold()
            hits = sum(term in text for term in keywords)
            title_hits = sum(term in str(row.get("title") or "").casefold() for term in keywords)
            return (-title_hits, -hits)
        rows.sort(key=score)
        result = []
        for row in rows[:limit]:
            result.append(
                {
                    "document_id": row["document_id"],
                    "title": row["title"],
                    "applicable_level": row["applicable_level"],
                    "applicable_sects": _loads(row["applicable_sects_json"], []),
                    "applicable_gameplay": _loads(row["applicable_gameplay_json"], []),
                    "core_rules": _loads(row["core_rules_json"], []),
                    "recommended_routes": _loads(row["recommended_routes_json"], []),
                    "prohibited_items": _loads(row["prohibited_items_json"], []),
                    "source_excerpt": row["source_excerpt"],
                    "source_position": row["source_position"],
                    "category": row["category"],
                    "tags": row["tags"],
                }
            )
        return result

    def context_for_accounts(
        self,
        accounts: Sequence[Mapping[str, Any]],
        question: str,
        *,
        limit_per_level: int = 5,
    ) -> dict[str, Any]:
        levels = sorted(
            {
                int((account.get("character") or {}).get("level"))
                for account in accounts
                if (account.get("character") or {}).get("level") not in (None, "")
            }
        )
        classifications = [self.classify_level(level) for level in levels]
        guides: list[dict[str, Any]] = []
        for item in classifications:
            if item["is_mainstream"]:
                guides.extend(
                    self.relevant_guides(int(item["level"]), question, limit=limit_per_level)
                )
        unique = {str(item["document_id"]): item for item in guides}
        return {
            "levels": classifications,
            "structured_guides": list(unique.values()),
            "policy": "先识别成熟等级生态，再读取同等级攻略；无同等级攻略时拒绝给培养、装备、宝宝、修炼或升级路线。",
            "forbidden_inference": "禁止把109自动推导为110或120；禁止按相邻数字臆测升级路线。",
        }
