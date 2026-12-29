from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from .guide_center import (
    GUIDE_UNDERSTANDING_VERSION,
    classify_guide_content,
    clean_display_title,
)
from .official_entity_reference import search_official_entity


ENGINE_VERSION = GUIDE_UNDERSTANDING_VERSION
V4_ENGINE_VERSION = "MH_GUIDE_KNOWLEDGE_V4"
TRUST_WEIGHT = {"S": 4.0, "A": 3.0, "B": 2.0, "C": 1.0}
MAIN_LEVELS = (69, 109, 129, 159, 175)
DOMAIN_TERMS = (
    "五开", "装备", "武器", "宝宝", "召唤兽", "修炼", "符石", "宝石", "灵饰",
    "抓鬼", "副本", "天罡", "地煞", "神器", "活动", "效率", "收益", "升级",
    "速度", "输出", "生存", "治疗", "辅助", "投资", "游戏币", "现金流", "保值",
)
CONCEPTS = {
    "修炼": ("修炼", "攻修", "法修", "防修", "抗法"),
    "装备": ("装备", "武器", "衣服", "头盔", "项链", "腰带", "鞋子"),
    "召唤兽": ("宝宝", "召唤兽", "须弥", "攻宠", "法宠", "血宠"),
    "速度": ("速度", "敏捷", "抢速"),
    "符石宝石": ("符石", "宝石", "舍利子", "黑宝石", "太阳石"),
    "输出": ("输出", "伤害", "法伤", "固伤"),
    "生存": ("生存", "防御", "气血", "抗性"),
    "任务效率": ("效率", "抓鬼", "副本", "日常"),
    "挑战玩法": ("天罡", "地煞", "神器", "挑战"),
    "现金流": ("游戏币", "预算", "成本", "现金流", "投入", "变现"),
    "升级": ("升级", "升到", "飞升", "渡劫"),
}


class V4GuideKnowledgeIndex:
    """Read the delivered V4 guide library without copying it into facts.

    The final guide package is already normalized into 892 main documents and
    4,288 source-bound decision rules.  This adapter keeps one in-process index
    keyed by the source file mtimes and exposes only small rule packets to the
    advisor.  It never writes account, knowledge or asset databases.
    """

    def __init__(self, root: Path | str | None):
        self.root = Path(root).resolve() if root else None
        self._signature = ""
        self._rules: list[dict[str, Any]] = []
        self._manifest: dict[str, Any] = {}
        self._documents: list[dict[str, Any]] | None = None

    def _paths(self) -> tuple[Path, Path, Path] | None:
        if self.root is None:
            return None
        manifest = self.root / "assistant_import_manifest.json"
        rules = self.root / "03_AI决策规则层" / "AI决策规则.json"
        documents = self.root / "01_原始资料层" / "文档索引.jsonl"
        if not manifest.is_file() or not rules.is_file() or not documents.is_file():
            return None
        return manifest, rules, documents

    @property
    def available(self) -> bool:
        return self._paths() is not None

    def _load(self) -> tuple[list[dict[str, Any]], bool]:
        paths = self._paths()
        if paths is None:
            return [], False
        manifest_path, rules_path, documents_path = paths
        signature = hashlib.sha256(
            "|".join(
                f"{path.stat().st_size}:{path.stat().st_mtime_ns}"
                for path in paths
            ).encode("utf-8")
        ).hexdigest()
        cache_hit = bool(self._rules and signature == self._signature)
        if cache_hit:
            return self._rules, True
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        if str(manifest.get("schema") or "") != "mh_guide_knowledge_v4":
            return [], False
        payload = json.loads(rules_path.read_text(encoding="utf-8-sig"))
        if not isinstance(payload, list):
            return [], False
        self._manifest = dict(manifest)
        self._rules = [dict(row) for row in payload if isinstance(row, Mapping)]
        self._signature = signature
        self._documents = None
        return self._rules, False

    @staticmethod
    def _question_terms(question: str) -> list[str]:
        text = re.sub(r"\s+", "", str(question or ""))
        terms = [term for term in DOMAIN_TERMS if term in text]
        route_terms = (
            "五开", "修炼", "攻修", "法修", "装备", "宝宝", "召唤兽",
            "投资", "游戏币", "现金流", "任务", "活动", "副本", "抓鬼",
            "须弥真言", "高级必杀", "高级偷袭", "特效", "特技",
        )
        terms.extend(term for term in route_terms if term in text)
        terms.extend(re.findall(r"(?<!\d)(69|109|129|159|175)(?:级)?", text))
        return list(dict.fromkeys(terms))

    @staticmethod
    def _rule_text(rule: Mapping[str, Any]) -> str:
        return " ".join(
            str(rule.get(key) or "")
            for key in ("condition", "judgement", "advice", "category", "topic")
        )

    def select_rules(
        self,
        question: str,
        *,
        account_level: int | None,
        limit: int = 10,
    ) -> tuple[list[dict[str, Any]], bool]:
        rules, cache_hit = self._load()
        if not rules:
            return [], cache_hit
        terms = self._question_terms(question)
        text = str(question or "")
        scored: list[tuple[float, dict[str, Any]]] = []
        for rule in rules:
            levels = {str(value) for value in rule.get("applicable_levels") or []}
            if account_level and levels and str(account_level) not in levels:
                continue
            haystack = self._rule_text(rule)
            score = 0.0
            for term in terms:
                if term in str(rule.get("topic") or ""):
                    score += 9
                if term in str(rule.get("category") or ""):
                    score += 6
                if term in haystack:
                    score += 4
            if account_level and str(account_level) in levels:
                score += 10
            if "五开" in text and "五开" in haystack:
                score += 8
            if any(token in text for token in ("投资", "投入", "游戏币", "预算")):
                if any(token in haystack for token in ("成本", "游戏币", "预算", "投入", "现金流")):
                    score += 8
            if any(token in text for token in ("任务", "活动", "适合做")):
                if any(token in haystack for token in ("任务", "活动", "副本", "抓鬼", "日常")):
                    score += 8
            score += float(rule.get("confidence") or 0.0)
            if str(rule.get("priority") or "").lower() == "high":
                score += 1
            if score > 0:
                scored.append((score, rule))
        scored.sort(key=lambda item: (-item[0], str(item[1].get("rule_id") or "")))
        selected: list[dict[str, Any]] = []
        seen_topics: dict[str, int] = defaultdict(int)
        for _score, rule in scored:
            topic = str(rule.get("topic") or rule.get("category") or "综合")
            if seen_topics[topic] >= 3:
                continue
            selected.append(dict(rule))
            seen_topics[topic] += 1
            if len(selected) >= max(1, int(limit)):
                break
        return selected, cache_hit

    def _load_documents(self) -> list[dict[str, Any]]:
        if self._documents is not None:
            return self._documents
        paths = self._paths()
        if paths is None:
            self._documents = []
            return self._documents
        rows: list[dict[str, Any]] = []
        with paths[2].open("r", encoding="utf-8-sig") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, Mapping):
                    rows.append(dict(row))
        self._documents = rows
        return rows

    @staticmethod
    def _entity_aliases(entity: str) -> list[str]:
        value = str(entity or "").strip()
        aliases = [value]
        if value == "装备特效":
            # Some legacy guide titles use “装备特技列表” for a page that
            # contains both special skills and the complete special-effect
            # table.  Keep the broader word only as an alias; explanatory-text
            # filtering still prevents unrelated title-only matches.
            aliases = ["附加特效", "装备特效", "装备特技", "特效"]
        return list(dict.fromkeys(alias for alias in aliases if alias))

    def search_entity(self, entity: str, *, limit: int = 4) -> list[dict[str, Any]]:
        """Return source excerpts only when the entity has explanatory text."""

        official_rows = search_official_entity(entity, limit=limit)
        if not self.available or len(official_rows) >= max(1, int(limit)):
            return official_rows[: max(1, int(limit))]
        aliases = self._entity_aliases(entity)
        effect_query = any(token in str(entity) for token in ("技能", "特效", "特技", "真言", "必杀", "偷袭"))
        scored: list[tuple[float, dict[str, Any], str]] = []
        for row in self._load_documents():
            fields: list[str] = []
            for key in (
                "core_methods", "key_conditions", "evidence_snippets",
                "preserved_details", "data_points",
            ):
                value = row.get(key) or []
                fields.extend(str(item) for item in value if str(item).strip())
            title = str(row.get("display_title") or row.get("title") or "")
            title_match = any(alias in title for alias in aliases)
            if title_match and effect_query:
                source_text = str(row.get("text") or "")
                position = next(
                    (
                        source_text.find(alias) for alias in aliases
                        if source_text.find(alias) >= 0
                    ),
                    -1,
                )
                if position >= 0:
                    full_excerpt = source_text[position:position + 1400].strip()
                    if any(
                        token in full_excerpt
                        for token in (
                            "提高", "增加", "降低", "几率", "伤害", "效果",
                            "作用", "可以", "不会", "消耗", "回复", "限制",
                        )
                    ):
                        scored.append((30.0 + float(row.get("trust_score") or 0.0), row, full_excerpt))
            for snippet in fields:
                matched = next((alias for alias in aliases if alias in snippet), "")
                if not matched:
                    continue
                explanatory = any(
                    token in snippet
                    for token in (
                        "提高", "增加", "降低", "几率", "伤害", "效果", "作用",
                        "可以", "不会", "消耗", "回复", "限制", "装备等级",
                    )
                )
                if effect_query and not explanatory:
                    continue
                score = 10.0 if title_match else 0.0
                score += 6.0 if explanatory else 0.0
                score += 3.0 if "|" in snippet or "：" in snippet else 0.0
                score += float(row.get("trust_score") or 0.0)
                scored.append((score, row, snippet[:900]))
        scored.sort(key=lambda item: (-item[0], str(item[1].get("document_id") or "")))
        results: list[dict[str, Any]] = list(official_rows)
        seen: set[tuple[str, str]] = {
            (str(row.get("document_id") or ""), str(row.get("snippet") or ""))
            for row in results
        }
        for _score, row, snippet in scored:
            key = (str(row.get("document_id") or ""), snippet)
            if key in seen:
                continue
            seen.add(key)
            results.append(
                {
                    "document_id": row.get("document_id"),
                    "document_title": row.get("display_title") or row.get("title"),
                    "file_name": row.get("display_title") or row.get("title"),
                    "entity_excerpt": snippet,
                    "snippet": snippet,
                    "matched_entity": str(entity),
                    "source_position": "V4攻略原文保留段落",
                    "match_type": "V4实体优先索引",
                    "source_type": row.get("source_type") or "攻略资料",
                    "trust_level": row.get("trust_grade") or "C",
                    "source_info": "梦幻西游攻略专家知识体系融合V4",
                    "v4_knowledge": True,
                }
            )
            if len(results) >= max(1, int(limit)):
                break
        return results

    def metadata(self) -> dict[str, Any]:
        rules, cache_hit = self._load()
        return {
            "available": bool(rules),
            "schema": self._manifest.get("schema"),
            "generated_at": self._manifest.get("generated_at"),
            "rule_count": len(rules),
            "root": str(self.root or ""),
            "cache_hit": cache_hit,
        }


def _clean(value: Any, limit: int = 4000) -> str:
    return re.sub(r"[ \t]+", " ", str(value or "")).strip()[:limit]


def _sentences(text: str) -> list[str]:
    rows: list[str] = []
    for raw in re.split(r"[。！？!?；;\n]+", str(text or "")):
        value = _clean(re.sub(r"^#{1,6}\s*", "", raw), 1200).strip("-•*、 ")
        if 5 <= len(value) <= 1200 and value not in rows:
            rows.append(value)
    return rows


def _matching(sentences: Sequence[str], tokens: Sequence[str], limit: int = 8) -> list[str]:
    return [row for row in sentences if any(token in row for token in tokens)][:limit]


def _levels(text: str) -> list[int]:
    values = {int(value) for value in re.findall(r"(?<!\d)(69|109|129|159|175)(?:级)?", str(text or ""))}
    return sorted(values)


def _topic(text: str, fallback: str = "综合攻略") -> str:
    value = str(text or "")
    for name, tokens in (
        ("挑战玩法", ("天罡", "地煞", "神器", "挑战")),
        ("日常效率", ("抓鬼", "日常", "副本", "活动", "效率")),
        ("装备养成", ("装备", "武器", "符石", "宝石", "灵饰")),
        ("召唤兽养成", ("宝宝", "召唤兽", "须弥", "攻宠", "法宠")),
        ("修炼养成", ("修炼", "攻修", "法修", "防修")),
        ("五开路线", ("五开", "养号", "升级", "路线")),
    ):
        if any(token in value for token in tokens):
            return name
    return fallback or "综合攻略"


def _trust_time_weight(trust: str, published_at: str) -> float:
    weight = TRUST_WEIGHT.get(str(trust or "C").upper(), 1.0)
    match = re.search(r"(20\d{2})", str(published_at or ""))
    if match:
        age = max(0, datetime.now(timezone.utc).year - int(match.group(1)))
        if age >= 6:
            weight *= 0.55
        elif age >= 3:
            weight *= 0.75
        elif age >= 1:
            weight *= 0.9
    return round(weight, 3)


class GuideDecisionEngine:
    """Turn existing guides into compact, source-bound decision evidence.

    The engine never changes account facts or original guide bodies.  It stores
    only derived understanding, graph relations and topic summaries in the
    existing runtime knowledge database.  Final natural-language reasoning is
    still performed by the configured advisor model with these compact facts.
    """

    def __init__(
        self,
        guide_center,
        account_repository,
        runtime_repository,
        *,
        v4_root: Path | str | None = None,
    ):
        self.guide_center = guide_center
        self.account_repository = account_repository
        self.runtime_repository = runtime_repository
        self.v4_index = V4GuideKnowledgeIndex(v4_root)
        if hasattr(self.guide_center, "attach_decision_engine"):
            self.guide_center.attach_decision_engine(self)

    @staticmethod
    def _query_terms(question: str, account_levels: Sequence[int]) -> list[str]:
        terms = [term for term in DOMAIN_TERMS if term in str(question or "")]
        terms.extend(str(level) for level in account_levels if level in MAIN_LEVELS)
        for token in re.findall(r"[A-Za-z0-9]{2,}|[\u4e00-\u9fff]{2,6}", str(question or "")):
            if token not in {"我的", "当前", "应该", "如何", "什么", "分析", "情况"}:
                terms.append(token)
        return list(dict.fromkeys(terms))[:20]

    def _account_context(self, group_id: int) -> dict[str, Any]:
        accounts = list(self.account_repository.list_accounts(int(group_id)))
        combat, auxiliary, snapshot_ids, levels = [], [], [], []
        completeness_rows = []
        for account in accounts:
            snapshot = self.account_repository.get_latest_snapshot(int(account["account_id"])) or {}
            snapshot_id = snapshot.get("snapshot_id")
            if snapshot_id:
                snapshot_ids.append(int(snapshot_id))
            character = snapshot.get("character") or {}
            try:
                level = int(character.get("level"))
                levels.append(level)
            except (TypeError, ValueError):
                level = None
            row = {
                "account_id": int(account["account_id"]),
                "slot_no": account.get("slot_no"),
                "character_name": account.get("character_name"),
                "sect": account.get("sect"),
                "team_role": account.get("team_role") or account.get("positioning") or "",
                "account_type": account.get("account_type") or "参战账号",
                "snapshot_id": snapshot_id,
                "level": level,
                "equipment_count": len(snapshot.get("equipment") or []),
                "pet_count": len(snapshot.get("pets") or []),
                "cultivation_known": sum(
                    (snapshot.get("cultivation") or {}).get(key) not in (None, "")
                    for key in (
                        "attack_cultivation", "spell_cultivation",
                        "defense_cultivation", "spell_defense_cultivation",
                    )
                ),
            }
            is_auxiliary = "辅助" in str(row["account_type"]) or int(row.get("slot_no") or 0) == 5
            (auxiliary if is_auxiliary else combat).append(row)
            if not is_auxiliary:
                completeness_rows.append(row)
        level_counts = {value: levels.count(value) for value in set(levels)}
        common_level = max(level_counts, key=level_counts.get) if level_counts else None
        completeness = 0
        if completeness_rows:
            completeness = round(100 * sum(
                min(1.0, row["equipment_count"] / 6) * .45
                + min(1.0, row["pet_count"]) * .25
                + min(1.0, row["cultivation_known"] / 4) * .30
                for row in completeness_rows
            ) / len(completeness_rows))
        if completeness < 50:
            stage = f"{common_level or '等级未记录'}基础补全期"
        elif completeness < 80:
            stage = f"{common_level or '等级未记录'}稳定完善期"
        else:
            stage = f"{common_level or '等级未记录'}效率优化期"
        group = self.account_repository.get_group(int(group_id)) or {}
        return {
            "group_id": int(group_id), "group_name": group.get("group_name"),
            "strategic_goal": group.get("strategic_goal") or "SELL_GROWTH",
            "combat_accounts": combat, "auxiliary_accounts": auxiliary,
            "snapshot_ids": snapshot_ids, "levels": sorted(set(levels)),
            "common_level": common_level, "data_completeness": completeness,
            "stage": stage,
        }

    def _select_cards(
        self, question: str, account: Mapping[str, Any], *, limit: int = 10
    ) -> list[dict[str, Any]]:
        cards = self.guide_center.list_guides(limit=5000)
        terms = self._query_terms(question, account.get("levels") or [])
        account_level = account.get("common_level")
        scored: list[tuple[float, dict[str, Any]]] = []
        for card in cards:
            title = f"{card.get('display_title') or ''} {card.get('title') or ''}"
            tags = str(card.get("tags") or "")
            category = f"{card.get('category') or ''} {card.get('guide_category') or ''}"
            summary = str(card.get("summary") or "")
            score = 0.0
            for term in terms:
                if term in title:
                    score += 8
                if term in tags:
                    score += 5
                if term in category:
                    score += 3
                if term in summary:
                    score += 1.5
            card_levels = _levels(f"{title} {tags} {summary}")
            if account_level and account_level in card_levels:
                score += 8
            elif account_level and card_levels and account_level not in card_levels:
                # Explicitly different mature-level guides must not influence
                # the current ecology even when generic words such as "五开"
                # happen to match.
                continue
            if "五开" in question and "五开" in f"{title} {tags} {summary}":
                score += 6
            score += TRUST_WEIGHT.get(str(card.get("trust_level") or "C"), 1.0) * .25
            if score > 0:
                scored.append((score, card))
        scored.sort(key=lambda item: (-item[0], item[1].get("title", "")))
        return [dict(card) for _score, card in scored[: max(1, int(limit))]]

    def _understand(self, card: Mapping[str, Any], *, force: bool = False) -> dict[str, Any]:
        key = str(card["document_key"])
        content_hash = str(card.get("content_hash") or "")
        cached = self.runtime_repository.get_guide_understanding(key)
        if (
            not force
            and cached is not None
            and str(cached.get("content_hash") or "") == content_hash
            and (cached.get("analysis") or {}).get("engine_version") == ENGINE_VERSION
        ):
            return {**dict(cached["analysis"]), "cache_hit": True, "relations": cached.get("relations") or []}

        detail = self.guide_center.get_guide_detail(key)
        text = str(detail.get("content") or "")
        title = str(detail.get("document_title") or card.get("title") or "未命名攻略")
        guide_classification = classify_guide_content(
            title, text, str(detail.get("category") or card.get("category") or ""),
            str(detail.get("tags") or card.get("tags") or ""),
        )
        sentences = _sentences(text)
        recommendations = _matching(
            sentences, ("建议", "推荐", "优先", "应该", "应当", "可以", "适合", "提升", "补齐"), 10
        )
        conditions = _matching(sentences, ("如果", "条件", "前提", "需要", "达到", "之后", "以上"), 8)
        exceptions = _matching(sentences, ("不建议", "不适合", "避免", "禁止", "不要", "除非", "但是"), 8)
        reasons = _matching(sentences, ("因为", "原因", "因此", "从而", "有利于", "提高", "保证"), 8)
        costs = _matching(sentences, ("成本", "预算", "游戏币", "万", "储备金", "投入", "现金流"), 8)
        use_cases = _matching(sentences, ("适用", "日常", "抓鬼", "副本", "活动", "天罡", "地煞", "挑战"), 8)
        core = list(dict.fromkeys([*recommendations[:5], *reasons[:3], *sentences[:2]]))[:8]
        player_types = [
            value for value, tokens in (
                ("五开", ("五开",)), ("单开", ("单开",)),
                ("低投入玩家", ("低投入", "平民", "省钱")),
                ("高投入玩家", ("高投入", "老板", "竞速")),
            ) if any(token in f"{title} {text}" for token in tokens)
        ]
        topic = _topic(f"{title} {card.get('category') or ''} {card.get('tags') or ''} {text[:1500]}")
        concepts = [name for name, tokens in CONCEPTS.items() if any(token in f"{title} {text}" for token in tokens)]
        version_match = re.search(r"(20\d{2}(?:年|[-/.])?\d{0,2}[^\n]{0,12}(?:版本|维护|调整))", text)
        analysis = {
            "engine_version": ENGINE_VERSION,
            "document_key": key, "document_id": detail.get("document_id") or card.get("document_id"),
            "title": title, "display_title": clean_display_title(title), "topic": topic,
            "guide_type": guide_classification["guide_type"],
            "classification_confidence": guide_classification["classification_confidence"],
            "classification_scores": guide_classification["classification_scores"],
            "classification_evidence": guide_classification["classification_evidence"],
            "classification_sources": guide_classification["classification_sources"],
            "classification_method": guide_classification["classification_method"],
            "applicable_levels": _levels(f"{title} {card.get('tags') or ''} {text[:5000]}"),
            "player_types": player_types or ["玩家类型未明确"],
            "core_viewpoints": core,
            "recommendations": recommendations,
            "reasons": reasons, "conditions": conditions, "exceptions": exceptions,
            "cost_notes": costs, "use_cases": use_cases,
            "non_use_cases": exceptions,
            "concepts": concepts,
            "source_trust_level": str(detail.get("trust_level") or card.get("trust_level") or "C"),
            "published_at": str(detail.get("published_at") or card.get("published_at") or ""),
            "game_version": str(detail.get("game_version") or (version_match.group(1) if version_match else "")),
            "valid_until": str(detail.get("valid_until") or ""),
            "source": str(detail.get("source") or card.get("source") or ""),
            "retrieval_summary": "；".join(core[:3])[:900],
            "cache_hit": False,
        }
        relations = [
            {
                "source_node": topic, "relation_type": "涉及", "target_node": concept,
                "weight": _trust_time_weight(analysis["source_trust_level"], analysis["published_at"]),
                "evidence": next((row for row in core if any(token in row for token in CONCEPTS[concept])), ""),
            }
            for concept in concepts
        ]
        self.runtime_repository.upsert_guide_understanding(
            {
                "document_key": key, "document_id": analysis["document_id"], "title": title,
                "content_hash": content_hash or hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "topic": topic, "source_trust_level": analysis["source_trust_level"],
                "published_at": analysis["published_at"], "game_version": analysis["game_version"],
                "valid_until": analysis["valid_until"], "source": analysis["source"],
                "analysis": analysis,
            },
            relations,
        )
        return {**analysis, "relations": relations}

    def understand_card(self, card: Mapping[str, Any], *, force: bool = False) -> dict[str, Any]:
        """Public bounded entry used by the Guide Center background refresh."""

        return self._understand(card, force=force)

    def refresh_all_understandings(self, *, force: bool = False) -> dict[str, Any]:
        """Reclassify changed guides while leaving unchanged bodies unopened."""

        cards = self.guide_center.list_guides(limit=5000)
        cached_rows = {
            str(row["document_key"]): row
            for row in self.runtime_repository.list_guide_understanding_metadata()
        }
        analysed = cache_hits = failed = 0
        type_counts: dict[str, int] = defaultdict(int)
        errors: list[dict[str, str]] = []
        for card in cards:
            cached = cached_rows.get(str(card["document_key"])) or {}
            cached_analysis = cached.get("analysis") or {}
            is_current = (
                not force
                and str(cached.get("content_hash") or "") == str(card.get("content_hash") or "")
                and cached_analysis.get("engine_version") == ENGINE_VERSION
            )
            try:
                if is_current:
                    row = cached_analysis
                    cache_hits += 1
                else:
                    row = self._understand(card, force=force)
                    analysed += 1
                type_counts[str(row.get("guide_type") or "资料查询攻略")] += 1
            except Exception as exc:
                failed += 1
                errors.append({"document_key": str(card.get("document_key")), "error": str(exc)})
        return {
            "engine_version": ENGINE_VERSION,
            "total": len(cards), "analysed": analysed, "cache_hits": cache_hits,
            "failed": failed, "type_counts": dict(sorted(type_counts.items())),
            "errors": errors[:20],
        }

    @staticmethod
    def _source_signature(rows: Sequence[Mapping[str, Any]], cards: Sequence[Mapping[str, Any]]) -> str:
        card_hash = {str(card["document_key"]): str(card.get("content_hash") or "") for card in cards}
        payload = [
            (row.get("document_key"), card_hash.get(str(row.get("document_key")), ""), row.get("engine_version"))
            for row in rows
        ]
        return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    def _synthesize(self, question: str, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        concept_docs: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for row in rows:
            for concept in row.get("concepts") or []:
                concept_docs[str(concept)].append(row)
        consensus, disputes = [], []
        for concept, sources in sorted(concept_docs.items(), key=lambda item: (-len(item[1]), item[0])):
            unique_sources = {str(row.get("document_key")) for row in sources}
            positive = [
                sentence for row in sources for sentence in row.get("recommendations") or []
                if any(token in sentence for token in CONCEPTS.get(concept, (concept,)))
                and not any(token in sentence for token in ("不建议", "不要", "暂缓", "避免"))
            ]
            negative = [
                sentence for row in sources for sentence in [*(row.get("exceptions") or []), *(row.get("recommendations") or [])]
                if any(token in sentence for token in CONCEPTS.get(concept, (concept,)))
                and any(token in sentence for token in ("不建议", "不要", "暂缓", "避免", "不适合"))
            ]
            weight = round(sum(_trust_time_weight(
                str(row.get("source_trust_level") or "C"), str(row.get("published_at") or "")
            ) for row in sources), 2)
            if len(unique_sources) >= 2:
                consensus.append({
                    "concept": concept, "source_count": len(unique_sources), "weighted_support": weight,
                    "representative_view": (positive or [
                        sentence for row in sources for sentence in row.get("core_viewpoints") or []
                    ])[0][:500] if sources else "",
                })
            if positive and negative:
                disputes.append({
                    "concept": concept, "view_a": positive[0][:500], "view_b": negative[0][:500],
                    "source_count": len(unique_sources),
                })
        topic = _topic(question, rows[0].get("topic") if rows else "综合攻略")
        return {
            "engine_version": ENGINE_VERSION, "topic": topic,
            "guide_count": len(rows), "consensus": consensus[:8], "disputes": disputes[:6],
            "source_documents": [
                {
                    "document_key": row.get("document_key"), "document_id": row.get("document_id"),
                    "title": row.get("title"), "display_title": row.get("display_title"),
                    "guide_type": row.get("guide_type"), "topic": row.get("topic"),
                    "trust_level": row.get("source_trust_level"),
                    "published_at": row.get("published_at"), "game_version": row.get("game_version"),
                    "retrieval_summary": row.get("retrieval_summary"),
                }
                for row in rows
            ],
            "knowledge_relations": [relation for row in rows for relation in row.get("relations") or []][:40],
        }

    @staticmethod
    def _personalize(account: Mapping[str, Any], synthesis: Mapping[str, Any]) -> dict[str, Any]:
        gaps: list[str] = []
        combat = list(account.get("combat_accounts") or [])
        if len(combat) < 5:
            gaps.append(f"参战账号仅确认{len(combat)}/5个")
        if any(int(row.get("equipment_count") or 0) < 6 for row in combat):
            gaps.append("部分参战账号装备槽位记录不完整")
        if any(int(row.get("pet_count") or 0) < 1 for row in combat):
            gaps.append("部分参战账号缺少已确认主宠")
        if any(int(row.get("cultivation_known") or 0) < 4 for row in combat):
            gaps.append("部分参战账号修炼字段不完整")
        consensus = list(synthesis.get("consensus") or [])
        recommendations = [
            f"优先核对{row['concept']}：{row.get('representative_view') or '多篇攻略形成共同方向'}"
            for row in consensus[:3]
        ]
        if gaps:
            recommendations = [*gaps[:2], *recommendations][:4]
        return {
            "fact_layer": {
                "group_id": account.get("group_id"), "group_name": account.get("group_name"),
                "stage": account.get("stage"), "common_level": account.get("common_level"),
                "combat_account_count": len(combat), "auxiliary_account_count": len(account.get("auxiliary_accounts") or []),
                "snapshot_ids": account.get("snapshot_ids") or [],
                "data_completeness": account.get("data_completeness"),
            },
            "analysis_layer": {
                "confirmed_gaps": gaps or ["当前结构化资料未发现可确认的通用缺口"],
                "disputes_require_account_choice": list(synthesis.get("disputes") or []),
            },
            "recommendation_layer": recommendations or ["保持低成本验证，不把攻略文字直接当作账号事实"],
            "personal_growth_model": {
                "route": "低人民币投入、游戏币循环、先补底板再追求高难度",
                "strategic_goal": account.get("strategic_goal"),
                "policy": "攻略只提供规律；最终建议必须结合最新确认快照、现金流和用户选择动态重算。",
            },
        }

    def analyze_question(self, group_id: int, question: str, *, limit: int = 10) -> dict[str, Any]:
        account = self._account_context(int(group_id))
        v4_rules, v4_cache_hit = self.v4_index.select_rules(
            question,
            account_level=account.get("common_level"),
            limit=limit,
        )
        if v4_rules:
            source_documents: list[dict[str, Any]] = []
            consensus: list[dict[str, Any]] = []
            recommendations: list[str] = []
            seen_documents: set[str] = set()
            for rule in v4_rules:
                evidence = [dict(row) for row in rule.get("evidence") or []]
                document_ids = [
                    str(row.get("document_id") or "")
                    for row in evidence if row.get("document_id")
                ]
                for document_id in document_ids:
                    if document_id in seen_documents:
                        continue
                    seen_documents.add(document_id)
                    source_documents.append(
                        {
                            "document_id": document_id,
                            "title": f"V4规则来源：{rule.get('topic') or rule.get('category')}",
                            "display_title": f"V4规则来源：{rule.get('topic') or rule.get('category')}",
                            "topic": rule.get("topic"),
                            "trust_level": "B",
                            "published_at": "",
                            "rule_id": rule.get("rule_id"),
                        }
                    )
                advice = _clean(rule.get("advice"), 600)
                if advice and advice not in recommendations:
                    recommendations.append(advice)
                consensus.append(
                    {
                        "concept": rule.get("topic") or rule.get("category") or "综合建议",
                        "source_count": max(1, len(set(document_ids))),
                        "weighted_support": round(float(rule.get("confidence") or 0.0), 3),
                        "representative_view": advice or _clean(rule.get("judgement"), 600),
                        "rule_id": rule.get("rule_id"),
                        "condition": rule.get("condition"),
                        "judgement": rule.get("judgement"),
                    }
                )
            synthesis = {
                "engine_version": V4_ENGINE_VERSION,
                "topic": _topic(question, str(v4_rules[0].get("topic") or "综合攻略")),
                "guide_count": len(source_documents),
                "consensus": consensus[:8],
                "disputes": [],
                "source_documents": source_documents[:12],
                "knowledge_relations": [],
            }
            personalized = self._personalize(account, synthesis)
            personalized["recommendation_layer"] = recommendations[:4]
            signature = hashlib.sha256(
                json.dumps(
                    [rule.get("rule_id") for rule in v4_rules],
                    ensure_ascii=False,
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest()
            metadata = self.v4_index.metadata()
            return {
                **synthesis,
                **personalized,
                "question": str(question),
                "source_signature": signature,
                "cache_hit": v4_cache_hit,
                "decision_rules": v4_rules,
                "knowledge_layer": {
                    "guide_count": len(source_documents),
                    "decision_rule_count": len(v4_rules),
                    "selected_rule_ids": [rule.get("rule_id") for rule in v4_rules],
                    "consensus": consensus[:8],
                    "disputes": [],
                    "trust_policy": "V4规则必须保留DOC-V4证据，攻略不得覆盖账号事实。",
                    "v4": metadata,
                },
                "safety": "正式顾问已接入V4决策规则；未修改账号、装备、宝宝、资产、投资或价格事实。",
            }
        cards = self._select_cards(question, account, limit=limit)
        rows = [self._understand(card) for card in cards]
        signature = self._source_signature(rows, cards)
        topic_key = hashlib.sha256(
            json.dumps(
                {"terms": self._query_terms(question, account.get("levels") or []), "level": account.get("common_level")},
                ensure_ascii=False, sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        cached = self.runtime_repository.get_guide_topic_summary(topic_key)
        cache_hit = bool(cached and cached.get("source_signature") == signature)
        if cache_hit:
            synthesis = dict(cached["synthesis"])
        else:
            synthesis = self._synthesize(question, rows)
            self.runtime_repository.upsert_guide_topic_summary(topic_key, signature, len(rows), synthesis)
        personalized = self._personalize(account, synthesis)
        return {
            **synthesis, **personalized,
            "question": str(question), "source_signature": signature,
            "cache_hit": cache_hit,
            "knowledge_layer": {
                "guide_count": len(rows), "consensus": synthesis.get("consensus") or [],
                "disputes": synthesis.get("disputes") or [],
                "trust_policy": "S官方>A高质量>B玩家实测>C普通经验；旧资料按时间降低权重。",
            },
            "safety": "只生成攻略理解和个性化建议；未修改账号、装备、宝宝、资产、投资或价格事实。",
        }

    def search_knowledge_entity(self, entity: str, *, limit: int = 4) -> list[dict[str, Any]]:
        return self.v4_index.search_entity(entity, limit=limit)
