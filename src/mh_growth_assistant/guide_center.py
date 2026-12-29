from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


GUIDE_CATEGORIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "战斗攻略",
        (
            "抓鬼", "小鬼", "大鬼", "鬼王", "师门", "日常战斗", "副本", "乌鸡国", "水陆", "车迟",
            "金兜", "通天", "天罡", "地煞", "神器", "PK", "战斗", "活动战斗", "看戏", "剧情战斗",
        ),
    ),
    (
        "经济攻略",
        (
            "摆摊", "军火", "藏宝阁", "倒卖", "收货", "出货", "成交", "利润", "变现", "赚钱",
            "转金", "搬砖", "商人", "市场", "价格参考", "估值", "囤货", "金币", "银币", "收益",
        ),
    ),
    (
        "养成攻略",
        (
            "装备", "宝宝", "召唤兽", "修炼", "培养", "升级路线", "装备提升", "宝宝培养",
            "召唤兽培养", "修炼提升", "符石", "宝石", "灵饰", "养号",
        ),
    ),
    (
        "资源管理攻略",
        (
            "清体", "清活", "仓库", "库存", "体力", "活力", "资源管理", "材料管理", "效率管理",
            "牧场", "庭院", "烹饪", "炼药", "工坊", "清仓",
        ),
    ),
    (
        "资料查询攻略",
        (
            "资料", "规则", "数据", "公式", "大全", "图鉴", "查询", "技能说明", "属性表",
            "数据表", "对照表", "成长表", "技能列表", "必带技能", "出现地点", "出现情景",
        ),
    ),
)

GUIDE_UNDERSTANDING_VERSION = "GUIDE_UNDERSTANDING_V2_20260814_R2"

_TYPE_RULES: dict[str, tuple[str, ...]] = dict(GUIDE_CATEGORIES)
_TYPE_SPECIFIC_TERMS: dict[str, tuple[str, ...]] = {
    "战斗攻略": (
        "抓鬼", "鬼王", "副本", "天罡", "地煞", "神器", "PK", "看戏", "击杀", "怪物机制", "战斗流程", "通关",
    ),
    "经济攻略": (
        "军火", "摆摊", "藏宝阁", "倒卖", "利润", "收货", "出货", "成交价", "变现",
        "赚钱", "转金", "搬砖", "商人", "价格参考", "囤货", "收益预估",
    ),
    "养成攻略": ("养成", "提升路线", "装备提升", "宝宝培养", "修炼提升", "打宝石", "符石组合"),
    "资源管理攻略": (
        "清体", "清活", "仓库", "库存", "体力", "活力", "资源管理", "材料管理", "牧场", "庭院",
    ),
    "资料查询攻略": (
        "资料查询", "属性大全", "技能大全", "规则说明", "数据表", "对照表", "成长表",
        "技能列表", "必带技能", "出现地点", "出现情景", "公式", "图鉴", "词典",
    ),
}
_TITLE_DECISIVE_TERMS: dict[str, tuple[str, ...]] = {
    "战斗攻略": ("副本", "天罡", "地煞", "神器", "PK", "看戏", "抓鬼", "鬼王"),
    "经济攻略": ("军火", "摆摊", "藏宝阁", "倒卖", "转金", "搬砖", "商人", "价格参考"),
    "养成攻略": ("养成攻略", "培养攻略", "修炼路线", "装备提升", "宝宝培养"),
    "资源管理攻略": ("清体", "清活", "仓库管理", "资源管理", "牧场", "庭院"),
    "资料查询攻略": ("属性大全", "技能大全", "数据表", "对照表", "成长表", "技能列表", "图鉴"),
}


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _title_from_file(file_name: str) -> str:
    return Path(str(file_name or "")).stem.strip() or "未命名攻略"


def clean_display_title(title: str) -> str:
    """Remove import dates/sequence ids while preserving the original title."""

    value = str(title or "").strip()
    value = re.sub(r"\.(?:md|markdown|txt|doc|docx|pdf|xls|xlsx)$", "", value, flags=re.IGNORECASE).strip()
    if not value:
        return "未命名攻略"
    patterns = (
        # 2025-01-007工匠清体流程 / 2025_01_007_标题
        r"^(?:19|20)\d{2}[-_.年]\d{1,2}(?:[-_.月]\d{1,4})?(?:日)?[\s_\-.—·]*",
        r"^(?:19|20)\d{6}[\s_\-.—·]*",
        r"^(?:\[|【|\(|（)?(?:NO\.?|DOC[-_]?|第)?\d{1,4}(?:篇|号)?(?:\]|】|\)|）)?[\s_\-.、—·]+",
        r"^(?:序号|编号|文件)\s*[:：#-]?\s*\d{1,5}[\s_\-.、—·]*",
    )
    previous = None
    while value and value != previous:
        previous = value
        for pattern in patterns:
            value = re.sub(pattern, "", value, count=1, flags=re.IGNORECASE).strip()
    sequence = re.match(r"^(\d{3,4})(?=[\u4e00-\u9fffA-Za-z])", value)
    if sequence and int(sequence.group(1)) not in {109, 129, 159, 175}:
        value = value[sequence.end():].strip()
    value = re.sub(r"^(?:\[|【)(?:原始资料|资料|攻略)(?:\]|】)[\s_\-.—·]*", "", value).strip()
    value = re.sub(r"[\s_\-.—·]*(?:19|20)\d{2}[-_.年]\d{1,2}(?:[-_.月]\d{1,2})?(?:日)?$", "", value).strip()
    value = re.sub(r"^[\s_\-.、—·]+", "", value).strip()
    return value or Path(str(title or "")).stem.strip() or "未命名攻略"


def classify_guide_content(
    title: str, body: str = "", category: str = "", tags: str = "",
) -> dict[str, Any]:
    """Classify a guide with explicit evidence from title, body and metadata.

    The body has the highest aggregate weight, so a misleading legacy category
    or a generic title cannot silently decide the result.
    """

    title_text = str(title or "").casefold()
    body_text = str(body or "").casefold()
    metadata_text = f"{category or ''} {tags or ''}".casefold()
    scores: dict[str, float] = {label: 0.0 for label, _terms in GUIDE_CATEGORIES}
    evidence: dict[str, list[str]] = {label: [] for label, _terms in GUIDE_CATEGORIES}
    evidence_sources: dict[str, set[str]] = {label: set() for label, _terms in GUIDE_CATEGORIES}
    for label, terms in GUIDE_CATEGORIES:
        expanded = tuple(dict.fromkeys((*terms, *_TYPE_SPECIFIC_TERMS.get(label, ()))))
        for term in expanded:
            folded = term.casefold()
            title_hits = title_text.count(folded)
            body_hits = body_text.count(folded)
            metadata_hits = metadata_text.count(folded)
            if title_hits:
                scores[label] += 4.0 + min(2.0, title_hits - 1)
                evidence_sources[label].add("标题")
            if body_hits:
                scores[label] += min(12.0, body_hits * 2.5)
                evidence_sources[label].add("正文")
            if metadata_hits:
                scores[label] += min(4.0, metadata_hits * 1.5)
                evidence_sources[label].add("标签/旧分类")
            if title_hits or body_hits or metadata_hits:
                evidence[label].append(term)

    combined = f"{title_text} {body_text}"
    # Highly specific semantics break common collisions such as “军火+装备”
    # or “召唤兽属性大全+宝宝”.
    for label, terms in _TYPE_SPECIFIC_TERMS.items():
        specific_hits = sum(term.casefold() in combined for term in terms)
        title_specific_hits = sum(term.casefold() in title_text for term in terms)
        scores[label] += min(18.0, specific_hits * 5.0) + min(8.0, title_specific_hits * 4.0)
    for label, terms in _TITLE_DECISIVE_TERMS.items():
        if any(term.casefold() in title_text for term in terms):
            scores[label] += 26.0
    ordered = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    winner, top_score = ordered[0]
    runner_up = ordered[1][1] if len(ordered) > 1 else 0.0
    if top_score <= 0:
        winner = "资料查询攻略"
        confidence = 0.35
        evidence[winner] = ["未发现明确玩法词，按查询参考处理"]
        evidence_sources[winner].add("保守默认")
    else:
        margin = max(0.0, top_score - runner_up)
        confidence = min(0.99, 0.55 + min(0.30, margin / max(1.0, top_score) * 0.45) + min(0.14, top_score / 80.0))
    return {
        "engine_version": GUIDE_UNDERSTANDING_VERSION,
        "guide_type": winner,
        "display_title": clean_display_title(title),
        "classification_confidence": round(confidence, 3),
        "classification_scores": {key: round(value, 2) for key, value in scores.items()},
        "classification_evidence": evidence.get(winner, [])[:10],
        "classification_sources": sorted(evidence_sources.get(winner, set())),
        "classification_method": "标题+正文+标签理解",
    }


def _guide_category(title: str, category: str, tags: str, body: str = "") -> str:
    return str(classify_guide_content(title, body, category, tags)["guide_type"])


def _headings(text: str) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for line_number, raw in enumerate(str(text or "").splitlines(), 1):
        line = raw.strip()
        match = re.match(r"^(#{1,6})\s+(.+)$", line)
        if match:
            result.append({"level": len(match.group(1)), "title": match.group(2).strip(), "line": line_number})
        elif 2 <= len(line) <= 28 and re.match(r"^(?:[一二三四五六七八九十]+、|\d+[.、]|【.+】)", line):
            result.append({"level": 2, "title": line.strip("【】"), "line": line_number})
    return result[:80]


@dataclass(frozen=True, slots=True)
class GuideCard:
    document_key: str
    source_library: str
    document_id: str
    title: str
    display_title: str
    category: str
    guide_category: str
    tags: str
    summary: str
    source: str
    author: str
    published_at: str
    trust_level: str
    updated_at: str
    content_hash: str
    favorite: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "document_key": self.document_key,
            "source_library": self.source_library,
            "document_id": self.document_id,
            "title": self.title,
            "display_title": self.display_title,
            "category": self.category,
            "guide_category": self.guide_category,
            "tags": self.tags,
            "summary": self.summary,
            "source": self.source,
            "author": self.author,
            "published_at": self.published_at,
            "trust_level": self.trust_level,
            "updated_at": self.updated_at,
            "content_hash": self.content_hash,
            "favorite": self.favorite,
        }


class GuideCenterService:
    """Unified read-only guide catalogue and dynamic account-fit analysis.

    Guide bodies stay in the two existing repositories.  Only UI favourites
    and an in-memory, signature-bound analysis cache live here.
    """

    def __init__(
        self, account_repository, knowledge_repository, runtime_repository,
        game_rule_repository=None, analysis_repository=None,
    ):
        self.account_repository = account_repository
        self.knowledge_repository = knowledge_repository
        self.runtime_repository = runtime_repository
        self.game_rule_repository = game_rule_repository
        self.analysis_repository = analysis_repository
        self.decision_engine = None
        self._metadata_cache: tuple[str, list[dict[str, Any]]] | None = None
        self._fit_cache: dict[tuple[int, str, str], dict[str, Any]] = {}
        self._lock = threading.RLock()

    def attach_decision_engine(self, engine) -> None:
        self.decision_engine = engine

    def refresh_understandings(self) -> dict[str, Any]:
        if self.decision_engine is None:
            return {"total": 0, "analysed": 0, "cache_hits": 0, "type_counts": {}}
        result = self.decision_engine.refresh_all_understandings()
        self.invalidate()
        return result

    def _metadata_signature(self) -> str:
        values: list[str] = []
        for repository in (self.knowledge_repository, self.runtime_repository):
            path = Path(repository.database_path)
            try:
                stat = path.stat()
                values.append(f"{path}:{stat.st_mtime_ns}:{stat.st_size}")
            except OSError:
                values.append(str(path))
        return hashlib.sha256("|".join(values).encode("utf-8")).hexdigest()

    def list_guides(
        self, *, query: str = "", category: str = "", favorites_only: bool = False,
        limit: int = 2000,
    ) -> list[dict[str, Any]]:
        signature = self._metadata_signature()
        with self._lock:
            if self._metadata_cache is None or self._metadata_cache[0] != signature:
                cards: list[GuideCard] = []
                favorites = self.runtime_repository.list_guide_favorites()
                understanding_rows = self.runtime_repository.list_guide_understanding_metadata()
                understanding_by_key = {
                    str(item["document_key"]): item for item in understanding_rows
                }
                for row in self.knowledge_repository.list_guide_metadata(limit=5000):
                    title = _title_from_file(row.get("file_name") or "")
                    key = f"legacy:{row['document_id']}"
                    content_hash = str(row.get("content_hash") or "")
                    cached = understanding_by_key.get(key) or {}
                    cached_analysis = cached.get("analysis") or {}
                    cache_current = (
                        str(cached.get("content_hash") or "") == content_hash
                        and cached_analysis.get("engine_version") == GUIDE_UNDERSTANDING_VERSION
                    )
                    fallback = classify_guide_content(
                        title, str(row.get("content_summary") or ""),
                        str(row.get("category") or ""), str(row.get("tags") or ""),
                    )
                    guide_type = str(cached_analysis.get("guide_type") or fallback["guide_type"]) if cache_current else str(fallback["guide_type"])
                    display_title = str(cached_analysis.get("display_title") or clean_display_title(title)) if cache_current else clean_display_title(title)
                    cards.append(GuideCard(
                        document_key=key, source_library="本地攻略库",
                        document_id=str(row["document_id"]), title=title,
                        display_title=display_title, category=str(row.get("category") or ""),
                        guide_category=guide_type, tags=str(row.get("tags") or ""),
                        summary=str(row.get("content_summary") or ""),
                        source=str(row.get("source_info") or row.get("file_name") or ""), author="",
                        published_at=str(row.get("source_modified_time") or ""), trust_level="B",
                        updated_at=str(row.get("updated_at") or row.get("indexed_at") or ""),
                        content_hash=content_hash, favorite=key in favorites,
                    ))
                for row in self.runtime_repository.list_confirmed_guide_metadata(limit=2000):
                    title = str(row.get("title") or "未命名攻略")
                    key = f"runtime:{row['document_id']}"
                    content_hash = str(row.get("content_hash") or "")
                    cached = understanding_by_key.get(key) or {}
                    cached_analysis = cached.get("analysis") or {}
                    cache_current = (
                        str(cached.get("content_hash") or "") == content_hash
                        and cached_analysis.get("engine_version") == GUIDE_UNDERSTANDING_VERSION
                    )
                    fallback = classify_guide_content(
                        title, str(row.get("structured_summary") or ""),
                        str(row.get("category") or ""), str(row.get("tags") or ""),
                    )
                    guide_type = str(cached_analysis.get("guide_type") or fallback["guide_type"]) if cache_current else str(fallback["guide_type"])
                    display_title = str(cached_analysis.get("display_title") or clean_display_title(title)) if cache_current else clean_display_title(title)
                    cards.append(GuideCard(
                        document_key=key, source_library="网页主知识文档",
                        document_id=str(row["document_id"]), title=title,
                        display_title=display_title, category=str(row.get("category") or ""),
                        guide_category=guide_type, tags=str(row.get("tags") or ""),
                        summary=str(row.get("structured_summary") or ""),
                        source=str(row.get("source_url") or row.get("publisher_name") or ""),
                        author=str(row.get("author") or row.get("publisher_name") or ""),
                        published_at=str(row.get("published_at") or row.get("captured_at") or ""),
                        trust_level=str(row.get("source_trust_level") or "C"),
                        updated_at=str(row.get("reviewed_at") or row.get("created_at") or ""),
                        content_hash=content_hash, favorite=key in favorites,
                    ))
                # Same content may exist in local and web stores.  Keep the
                # highest-trust card but retain one user-facing document.
                deduped: dict[str, GuideCard] = {}
                trust_rank = {"S": 4, "A": 3, "B": 2, "C": 1}
                for card in cards:
                    fingerprint = card.content_hash or card.document_key
                    current = deduped.get(fingerprint)
                    if current is None or trust_rank.get(card.trust_level, 0) > trust_rank.get(current.trust_level, 0):
                        deduped[fingerprint] = card
                rows = [card.as_dict() for card in deduped.values()]
                rows.sort(key=lambda row: (not row["favorite"], row["guide_category"], row["display_title"].casefold()))
                self._metadata_cache = (signature, rows)
            rows = [dict(row) for row in self._metadata_cache[1]]
        folded = str(query or "").strip().casefold()
        if folded:
            rows = [row for row in rows if folded in " ".join(
                str(row.get(key) or "") for key in ("title", "display_title", "category", "guide_category", "tags", "summary")
            ).casefold()]
        if category:
            rows = [row for row in rows if row.get("guide_category") == category]
        if favorites_only:
            rows = [row for row in rows if row.get("favorite")]
        return rows[: max(1, int(limit))]

    def get_guide_detail(self, document_key: str) -> dict[str, Any]:
        library, _, document_id = str(document_key).partition(":")
        if library == "runtime":
            row = self.runtime_repository.get_knowledge_document(document_id)
            if row is None or row.get("review_status") != "CONFIRMED":
                raise ValueError("攻略主文档不存在或尚未审核")
            full_text = str(row.get("full_text") or "")
            title = str(row.get("title") or "未命名攻略")
            understanding = classify_guide_content(
                title, full_text, str(row.get("category") or ""), str(row.get("tags") or ""),
            )
            return {
                **row, "document_key": document_key, "source_library": "网页主知识文档",
                "document_title": title, "display_title": understanding["display_title"],
                "guide_type": understanding["guide_type"], "guide_understanding": understanding,
                "content": full_text, "headings": list(row.get("section_structure") or []) or _headings(full_text),
                "source": str(row.get("source_url") or row.get("publisher_name") or ""),
                "trust_level": str(row.get("source_trust_level") or "C"),
            }
        if library == "legacy":
            row = self.knowledge_repository.get_guide_document(document_id)
            if row is None:
                raise ValueError("攻略不存在或已失效")
            full_text = str(row.get("content") or "")
            title = _title_from_file(row.get("file_name") or "")
            understanding = classify_guide_content(
                title, full_text, str(row.get("category") or ""), str(row.get("tags") or ""),
            )
            return {
                **row, "document_key": document_key, "source_library": "本地攻略库",
                "document_title": title, "display_title": understanding["display_title"],
                "guide_type": understanding["guide_type"], "guide_understanding": understanding,
                "title": title,
                "content": full_text, "full_text": full_text, "headings": _headings(full_text),
                "source": str(row.get("source_info") or row.get("original_file_path") or row.get("file_path") or ""),
                "author": "", "published_at": str(row.get("source_modified_time") or ""),
                "trust_level": "B", "chunks": [], "tables": [], "image_refs": [],
            }
        raise ValueError("攻略文档标识不合法")

    def toggle_favorite(self, document_key: str) -> bool:
        favorites = self.runtime_repository.list_guide_favorites()
        value = str(document_key) not in favorites
        self.runtime_repository.set_guide_favorite(str(document_key), value)
        with self._lock:
            self._metadata_cache = None
        return value

    @staticmethod
    def _snapshot_metrics(snapshot: Mapping[str, Any]) -> dict[str, Any]:
        character = snapshot.get("character") or {}
        equipment = list(snapshot.get("equipment") or [])
        pets = list(snapshot.get("pets") or [])
        cultivation = snapshot.get("cultivation") or {}
        resources = snapshot.get("resources") or {}
        core_character = ("health", "magic", "damage", "spell_damage", "defense", "speed")
        core_cultivation = ("attack_cultivation", "spell_cultivation", "defense_cultivation", "spell_defense_cultivation")
        return {
            "snapshot_id": snapshot.get("snapshot_id"),
            "level": _number(character.get("level")),
            "character_known": sum(character.get(key) not in (None, "") for key in core_character),
            "equipment_count": len(equipment),
            "equipment_numeric": sum(
                any(_number(item.get(key)) is not None for key in ("damage_stat", "hit", "defense", "spirit", "speed"))
                for item in equipment
            ),
            "pet_count": len(pets),
            "pet_numeric": sum(
                _number(item.get("growth")) is not None or _number(item.get("attack_aptitude")) is not None
                for item in pets
            ),
            "cultivation_known": sum(cultivation.get(key) not in (None, "") for key in core_cultivation),
            "cultivation_values": [
                value for key in core_cultivation if (value := _number(cultivation.get(key))) is not None
            ],
            "resource_known": sum(value not in (None, "", [], {}) for value in resources.values()),
            "game_coin_wan": _number(
                resources.get("game_coin_wan")
                if resources.get("game_coin_wan") not in (None, "")
                else resources.get("game_coin")
            ),
            "reserve_coin_wan": _number(
                resources.get("reserve_coin_wan")
                if resources.get("reserve_coin_wan") not in (None, "")
                else resources.get("reserve_coin")
            ),
        }

    @staticmethod
    def _difficulty(detail: Mapping[str, Any]) -> str:
        text = f"{detail.get('document_title', '')} {detail.get('category', '')} {detail.get('tags', '')} {str(detail.get('content', ''))[:3000]}"
        if any(token in text for token in ("天罡", "地煞", "神器", "挑战", "六星", "五星")):
            return "挑战"
        if any(token in text for token in ("副本", "秘境", "通天", "金兜", "看戏")):
            return "进阶"
        return "日常"

    def _fit_signature(self, group_id: int, detail: Mapping[str, Any]) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
        accounts = self.account_repository.list_accounts(int(group_id))
        snapshots = [
            self.account_repository.get_latest_snapshot(int(account["account_id"])) or {}
            for account in accounts
        ]
        rule_stamp = ""
        if self.game_rule_repository is not None:
            try:
                path = Path(self.game_rule_repository.database_path)
                stat = path.stat()
                rule_stamp = f"{stat.st_mtime_ns}:{stat.st_size}"
            except OSError:
                pass
        price_stamp = ""
        if self.analysis_repository is not None:
            try:
                path = Path(self.analysis_repository.database_path)
                stat = path.stat()
                price_stamp = f"{stat.st_mtime_ns}:{stat.st_size}"
            except OSError:
                pass
        payload = {
            "group": int(group_id),
            "snapshots": [snapshot.get("snapshot_id") for snapshot in snapshots],
            "guide": detail.get("content_hash") or hashlib.sha256(str(detail.get("content") or "").encode("utf-8")).hexdigest(),
            "guide_version": detail.get("version_no") or detail.get("updated_at"),
            "rules": rule_stamp,
            "prices": price_stamp,
        }
        signature = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        return signature, accounts, snapshots

    def analyze_fit(self, group_id: int, document_key: str) -> dict[str, Any]:
        detail = self.get_guide_detail(document_key)
        signature, accounts, snapshots = self._fit_signature(int(group_id), detail)
        cache_key = (int(group_id), str(document_key), signature)
        with self._lock:
            cached = self._fit_cache.get(cache_key)
            if cached is not None:
                return {**cached, "cache_hit": True}

        understanding = detail.get("guide_understanding") or classify_guide_content(
            str(detail.get("document_title") or ""), str(detail.get("content") or ""),
            str(detail.get("category") or ""), str(detail.get("tags") or ""),
        )
        guide_type = str(understanding.get("guide_type") or "资料查询攻略")
        combat = [
            (account, snapshot) for account, snapshot in zip(accounts, snapshots)
            if str(account.get("account_type") or "参战账号") == "参战账号"
        ]
        auxiliary = [
            (account, snapshot) for account, snapshot in zip(accounts, snapshots)
            if str(account.get("account_type") or "参战账号") != "参战账号"
        ]
        metrics = [self._snapshot_metrics(snapshot) for _account, snapshot in combat]
        all_metrics = [self._snapshot_metrics(snapshot) for snapshot in snapshots]
        count_score = min(1.0, len(combat) / 5.0)
        character_score = sum(min(1.0, row["character_known"] / 6.0) for row in metrics) / max(1, len(metrics))
        equipment_score = sum(min(1.0, row["equipment_count"] / 6.0) for row in metrics) / max(1, len(metrics))
        pet_score = sum(min(1.0, row["pet_count"] / 1.0) for row in metrics) / max(1, len(metrics))
        cultivation_score = sum(min(1.0, row["cultivation_known"] / 4.0) for row in metrics) / max(1, len(metrics))
        resource_score = sum(min(1.0, row["resource_known"] / 3.0) for row in all_metrics) / max(1, len(all_metrics))
        data_score = round(100 * (
            count_score * .20 + character_score * .20 + equipment_score * .25 + pet_score * .15 + cultivation_score * .20
        ))
        difficulty = self._difficulty(detail)
        levels = [int(row["level"]) for row in metrics if row["level"] is not None]
        common_level = max(set(levels), key=levels.count) if levels else None
        if data_score < 45:
            stage = "基础阶段"
        elif data_score < 72:
            stage = "完善阶段"
        elif data_score < 90:
            stage = "进阶阶段"
        else:
            stage = "挑战阶段"
        stage_label = f"{common_level or '等级未记录'}{stage}"

        advantages: list[str] = []
        gaps: list[str] = []
        price_samples = 0
        if self.analysis_repository is not None:
            try:
                price_samples = len(self.analysis_repository.list_price_records(status="ACTIVE", limit=5000))
            except Exception:
                price_samples = 0

        if guide_type == "战斗攻略":
            evaluation_model = "战斗适配"
            applicable_scene = "副本、挑战、PK或战斗效率"
            difficulty_penalty = {"日常": 0, "进阶": 10, "挑战": 25}[difficulty]
            readiness = max(5, min(100, data_score - difficulty_penalty))
            if len(combat) >= 5:
                advantages.append("已识别5个参战账号，可进行五开整体判断")
            else:
                gaps.append(f"参战账号仅识别{len(combat)}/5个")
            if equipment_score >= .8:
                advantages.append("大部分参战账号已有完整装备槽位记录")
            else:
                gaps.append("部分参战账号装备槽位或装备数字仍缺失")
            if pet_score >= .8:
                advantages.append("大部分参战账号已有主宠记录")
            else:
                gaps.append("部分参战账号缺少可确认的主宠资料")
            if cultivation_score < .75:
                gaps.append("修炼字段不完整，战斗适配判断可信度受限")
            cultivation_values = [value for row in metrics for value in row["cultivation_values"]]
            if difficulty == "挑战" and cultivation_values and min(cultivation_values) < 10:
                gaps.append("已记录修炼中存在低于10级的项目，挑战稳定性风险较高")
            if character_score < .65:
                gaps.append("人物核心面板数字不完整，无法精确计算速度、生存与输出差距")
            reason = (
                f"基于{len(combat)}个参战账号最新确认快照，战斗资料覆盖{data_score}分；"
                f"正文被识别为{difficulty}玩法，已按装备、宝宝和修炼要求校正。"
            )
        elif guide_type == "经济攻略":
            evaluation_model = "经济适配"
            applicable_scene = "摆摊、军火、交易、倒卖与游戏币变现"
            auxiliary_score = 1.0 if auxiliary else 0.0
            price_score = min(1.0, price_samples / 20.0)
            readiness = round(100 * (auxiliary_score * .35 + resource_score * .30 + price_score * .35))
            if auxiliary:
                advantages.append(f"已识别{len(auxiliary)}个辅助/摆摊账号，可承接经营与库存流转")
            else:
                gaps.append("未识别辅助或摆摊账号，经济流程落地条件不足")
            if resource_score >= .6:
                advantages.append("已有可用于评估现金流和库存的资源记录")
            else:
                gaps.append("游戏币、仓库或可变现资源记录不完整")
            if price_samples:
                advantages.append(f"价格库已有{price_samples}条有效历史样本，可作为辅助证据")
            else:
                gaps.append("没有可确认价格样本，不能判断军火或倒卖利润")
            reason = (
                f"经济模型只检查摆摊号、资源与价格证据；辅助账号{len(auxiliary)}个、"
                f"资源覆盖{round(resource_score * 100)}分、有效价格样本{price_samples}条，未使用战斗力评分。"
            )
        elif guide_type == "养成攻略":
            evaluation_model = "成长匹配"
            applicable_scene = "装备、宝宝、修炼与账号阶段提升"
            readiness = round(100 * (data_score / 100 * .70 + resource_score * .30))
            if equipment_score < .8:
                gaps.append("装备槽位或数字仍有缺口，可优先核对攻略中的低成本补齐路线")
            if pet_score < .8:
                gaps.append("部分参战账号缺少已确认主宠，宝宝建议只能做方向参考")
            if cultivation_score < .75:
                gaps.append("修炼记录不完整，无法精确比较修炼与装备投入机会成本")
            if resource_score < .5:
                gaps.append("现金流和可投入资源记录不足，不能给出精确预算")
            advantages.append(f"当前账号资料覆盖{data_score}分，可按{stage_label}匹配成长方向")
            reason = (
                f"成长模型依据当前阶段、装备/宝宝/修炼完整度和游戏币资源进行匹配；"
                f"账号资料覆盖{data_score}分，资源覆盖{round(resource_score * 100)}分。"
            )
        elif guide_type == "资源管理攻略":
            evaluation_model = "资源适配"
            applicable_scene = "清体、清活、仓库、库存与效率管理"
            auxiliary_score = 1.0 if auxiliary else 0.0
            readiness = round(100 * (resource_score * .60 + auxiliary_score * .40))
            if auxiliary:
                advantages.append("5号等辅助/摆摊账号可用于仓库、库存和变现管理")
            else:
                gaps.append("未识别辅助账号，资源分工需要人工确认")
            if resource_score >= .6:
                advantages.append("资源字段较完整，可评估清体和仓库流程")
            else:
                gaps.append("体力、活力、仓库或游戏币字段缺失，效率收益无法量化")
            reason = (
                f"资源模型仅检查辅助账号和资源记录；辅助账号{len(auxiliary)}个，"
                f"资源覆盖{round(resource_score * 100)}分，不按战斗属性扣分。"
            )
        else:
            evaluation_model = "资料价值"
            applicable_scene = "规则、技能、公式、数据与资料查询"
            readiness = None
            trust = str(detail.get("trust_level") or "C")
            value_map = {"S": "高（官方来源）", "A": "较高（可信来源）", "B": "中（攻略参考）", "C": "需复核"}
            conclusion = f"资料价值：{value_map.get(trust, '需复核')}"
            reason = f"资料查询类不使用账号战斗评分；依据来源可信等级{trust}和正文完整性判断参考价值。"
            advantages.append("可用于查询和解释规则，不会因账号面板缺失被错误降分")
            if trust in {"B", "C"}:
                gaps.append("非官方资料应与已审核规则或其他来源交叉验证")

        if readiness is not None:
            if readiness >= 75:
                conclusion = "与你当前账号匹配度较高"
            elif readiness >= 55:
                conclusion = "具备一定参考价值，需先补齐关键条件"
            elif readiness >= 35:
                conclusion = "当前匹配度一般，建议作为备选思路"
            else:
                conclusion = "当前落地条件不足，先补资料或基础条件"
            stars = max(1, min(5, round(readiness / 20)))
            rating = "★" * stars + "☆" * (5 - stars)
            match_display = f"{readiness}分（{rating}）"
        else:
            stars = None
            rating = ""
            match_display = conclusion
        advice = gaps[:3] or ["结合当前事实低成本验证，不把攻略描述直接当作账号事实"]
        result = {
            "group_id": int(group_id), "document_key": str(document_key),
            "document_id": detail.get("document_id"),
            "title": detail.get("document_title"), "display_title": detail.get("display_title"),
            "guide_type": guide_type, "evaluation_model": evaluation_model,
            "applicable_scene": applicable_scene,
            "classification_confidence": understanding.get("classification_confidence"),
            "classification_evidence": understanding.get("classification_evidence") or [],
            "difficulty": difficulty if guide_type == "战斗攻略" else "不使用战斗难度",
            "stage": stage_label, "score": readiness, "stars": stars, "rating": rating,
            "match_display": match_display,
            "conclusion": conclusion, "reason": reason,
            "advantages": advantages or ["当前没有足够数字确认明显优势"],
            "gaps": gaps or ["未发现具备证据的明显硬性缺口"],
            "advice": advice,
            "source_snapshot_ids": [row.get("snapshot_id") for row in metrics if row.get("snapshot_id")],
            "source_signature": signature, "cache_hit": False,
        }
        with self._lock:
            self._fit_cache[cache_key] = result
            if len(self._fit_cache) > 200:
                for key in list(self._fit_cache)[:-100]:
                    self._fit_cache.pop(key, None)
        return dict(result)

    def top_growth_gaps(self, group_id: int, *, limit: int = 3) -> list[dict[str, Any]]:
        candidates = self.list_guides(limit=80)
        priority = [
            row for row in candidates
            if row.get("guide_category") == "养成攻略"
            and any(token in f"{row['title']} {row['tags']}" for token in ("109", "装备", "宝宝", "修炼", "符石"))
        ][:12]
        results: list[dict[str, Any]] = []
        for row in priority:
            fit = self.analyze_fit(int(group_id), str(row["document_key"]))
            for gap in fit.get("gaps") or []:
                results.append({"guide": row["title"], "document_id": row["document_id"], "gap": gap, "score": fit["score"]})
        unique: dict[str, dict[str, Any]] = {}
        for row in results:
            unique.setdefault(str(row["gap"]), row)
        return list(unique.values())[: max(1, int(limit))]

    def cached_growth_gaps(self, group_id: int, *, limit: int = 3) -> list[dict[str, Any]]:
        """Expose already analysed guide gaps without causing hidden full-text reads."""

        rows: list[dict[str, Any]] = []
        with self._lock:
            values = [value for key, value in self._fit_cache.items() if key[0] == int(group_id)]
        values.sort(key=lambda value: int(value.get("score") or 0))
        for value in values:
            for gap in value.get("gaps") or []:
                rows.append({
                    "guide": value.get("title"), "document_id": value.get("document_id"),
                    "gap": gap, "score": value.get("score"),
                })
        unique: dict[str, dict[str, Any]] = {}
        for row in rows:
            unique.setdefault(str(row["gap"]), row)
        return list(unique.values())[: max(1, int(limit))]

    def invalidate(self, group_id: int | None = None) -> None:
        with self._lock:
            self._metadata_cache = None
            if group_id is None:
                self._fit_cache.clear()
            else:
                self._fit_cache = {
                    key: value for key, value in self._fit_cache.items() if key[0] != int(group_id)
                }


def format_fit_analysis(payload: Mapping[str, Any]) -> str:
    score_line = (
        f"与你账号匹配度：{payload.get('match_display')}"
        if payload.get("score") is not None
        else f"资料价值：{payload.get('match_display')}"
    )
    return (
        f"攻略类型：{payload.get('guide_type')}\n"
        f"适用场景：{payload.get('applicable_scene')}\n"
        f"评价模型：{payload.get('evaluation_model')}\n"
        f"{score_line}\n"
        f"与你账号的关系：{payload.get('conclusion')}\n"
        f"原因：{payload.get('reason')}\n"
        "现有优势：\n- " + "\n- ".join(payload.get("advantages") or []) + "\n"
        "主要差距：\n- " + "\n- ".join(payload.get("gaps") or []) + "\n"
        "建议：\n- " + "\n- ".join(payload.get("advice") or [])
    )
