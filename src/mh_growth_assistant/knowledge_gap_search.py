from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import quote_plus, urlparse
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from .web_learning import _validate_public_url
from .architecture_v1 import QueryRouter
from .knowledge_repository import knowledge_query_entities


OFFICIAL_HOST_SUFFIXES = ("xyq.163.com", "nie.163.com")
LEARNING_CUES = ("搜索", "查找", "收集", "整理", "建立资料", "所有", "全部", "大全", "完整资料")
BROAD_CUES = ("所有", "全部", "大全", "完整", "全套", "资料库")
KNOWLEDGE_DOMAINS = (
    "装备", "角色", "人物", "门派", "召唤兽", "宝宝", "宠物装备", "召唤兽装备",
    "技能", "玩法", "攻略", "规则", "副本", "活动", "公式",
)


@dataclass(frozen=True)
class KnowledgeGapDecision:
    route: str
    mode: str
    query: str
    missing_topics: tuple[str, ...]
    local_result_count: int
    reason: str
    search_requires_confirmation: bool = True
    local_query_type: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "route": self.route,
            "mode": self.mode,
            "query": self.query,
            "missing_topics": list(self.missing_topics),
            "local_result_count": self.local_result_count,
            "reason": self.reason,
            "search_requires_confirmation": self.search_requires_confirmation,
            "local_query_type": self.local_query_type,
        }


class PublicKnowledgeSearchAdapter:
    """User-triggered RSS search.  Results are links, never trusted facts."""

    def __init__(
        self,
        fetcher: Callable[[str], bytes] | None = None,
        *,
        result_limit: int = 8,
    ):
        self.fetcher = fetcher or self._fetch
        self.result_limit = max(1, min(int(result_limit), 12))

    @staticmethod
    def _fetch(url: str) -> bytes:
        safe = _validate_public_url(url)
        request = Request(
            safe,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MHAccountAdvisor/1.2",
                "Accept": "application/rss+xml,application/xml,text/xml;q=0.9,*/*;q=0.5",
            },
        )
        with urlopen(request, timeout=18) as response:
            return response.read(2 * 1024 * 1024)

    @staticmethod
    def _is_official(url: str) -> bool:
        host = (urlparse(str(url)).hostname or "").casefold()
        return any(host == suffix or host.endswith("." + suffix) for suffix in OFFICIAL_HOST_SUFFIXES)

    @staticmethod
    def _quality_check(query: str, title: str, excerpt: str, url: str) -> tuple[bool, int, list[str], str]:
        combined = f"{title} {excerpt} {url}".casefold()
        other_games = (
            "大话西游", "逆水寒", "原神", "魔兽世界", "地下城与勇士", "dnf",
            "问道手游", "梦幻西游手游",
        )
        if any(token.casefold() in combined for token in other_games) and "梦幻西游电脑版" not in combined:
            return False, 0, [], "检测到其他游戏主题"
        terms = [
            token for token in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]+", str(query or ""))
            if token not in {"梦幻西游", "电脑版", "是什么", "效果", "查询", "搜索", "所有", "全部", "资料"}
        ]
        matched = list(dict.fromkeys(token for token in terms if token.casefold() in combined))
        score = min(100, 45 + len(matched) * 18 + (20 if "梦幻西游" in combined else 0))
        if not title.strip() or len(re.sub(r"<[^>]+>", "", excerpt).strip()) < 4:
            return False, score, matched, "标题或摘要不足，无法核验相关性"
        return True, score, matched, "通过梦幻西游主题、关键词和来源初筛"

    def search(self, query: str, *, scope: str = "ALL") -> list[dict[str, str]]:
        scope = str(scope or "ALL").upper()
        if scope not in {"OFFICIAL", "GUIDE", "ALL"}:
            raise ValueError("搜索范围不合法")
        clean = re.sub(r"\s+", " ", str(query or "")).strip()
        if not clean:
            return []
        if scope == "OFFICIAL":
            term = f"site:xyq.163.com 梦幻西游 {clean}"
        elif scope == "GUIDE":
            term = f"梦幻西游 {clean} 攻略 -site:xyq.163.com"
        else:
            term = f"梦幻西游 {clean}"
        search_url = "https://www.bing.com/search?format=rss&q=" + quote_plus(term)
        root = ElementTree.fromstring(self.fetcher(search_url))
        results: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in root.findall(".//item"):
            title = html.unescape(str(item.findtext("title") or "")).strip()
            url = html.unescape(str(item.findtext("link") or "")).strip()
            excerpt = html.unescape(str(item.findtext("description") or "")).strip()
            if not url or url in seen:
                continue
            try:
                safe_url = _validate_public_url(url)
            except Exception:
                continue
            official = self._is_official(safe_url)
            if scope == "OFFICIAL" and not official:
                continue
            if scope == "GUIDE" and official:
                continue
            accepted, relevance_score, matched_terms, filter_reason = self._quality_check(
                clean, title, excerpt, safe_url
            )
            if not accepted:
                continue
            seen.add(safe_url)
            results.append(
                {
                    "url": safe_url,
                    "title": title or "未命名搜索结果",
                    "excerpt": excerpt,
                    "source_type": "OFFICIAL" if official else "PLAYER_GUIDE",
                    "trust_level": "S" if official else "B",
                    "target_library": "GAME_RULE" if official else "GUIDE",
                    "source_domain": (urlparse(safe_url).hostname or "").casefold(),
                    "relevance_score": str(relevance_score),
                    "matched_terms": "、".join(matched_terms),
                    "filter_reason": filter_reason,
                }
            )
            if len(results) >= self.result_limit:
                break
        return results


class KnowledgeGapSearchService:
    """Decide whether a question should offer external learning.

    The service deliberately does not fetch or save anything during assessment.
    Search only happens after the UI confirmation gate.
    """

    def __init__(
        self,
        knowledge_repository,
        *,
        search_adapter=None,
        game_knowledge_catalog_service=None,
        equipment_knowledge_service=None,
    ):
        self.knowledge_repository = knowledge_repository
        self.search_adapter = search_adapter or PublicKnowledgeSearchAdapter()
        self.game_knowledge_catalog_service = game_knowledge_catalog_service
        self.equipment_knowledge_service = equipment_knowledge_service
        self.query_router = QueryRouter()

    @staticmethod
    def _topics(question: str) -> tuple[str, ...]:
        text = str(question or "")
        return tuple(dict.fromkeys(token for token in KNOWLEDGE_DOMAINS if token in text))

    def assess(self, question: str) -> dict[str, Any]:
        text = str(question or "").strip()
        topics = self._topics(text)
        # “所有角色带的装备” describes account scope, not an instruction to
        # search the public web.  Broad words only become learning intent when
        # paired with an actual search/build action or a knowledge-library noun.
        explicit_action = any(
            cue in text for cue in ("搜索", "查找", "收集", "整理", "建立资料")
        )
        explicit_library_build = (
            any(cue in text for cue in BROAD_CUES)
            and any(token in text for token in ("知识库", "资料库", "资料大全", "完整资料"))
        )
        explicit = explicit_action or explicit_library_build
        route_type = self.query_router.route(text).primary_type
        entity_query = route_type == "KNOWLEDGE_QUERY"
        if (not topics or not explicit) and not entity_query:
            return KnowledgeGapDecision(
                "ADVISOR", "QUERY", text, (), 0,
                "不是明确的外部资料查询或知识建设请求",
                False,
                route_type,
            ).as_dict()
        try:
            if entity_query and hasattr(self.knowledge_repository, "search_knowledge_query"):
                local = self.knowledge_repository.search_knowledge_query(text, limit=12)
            else:
                local = self.knowledge_repository.search_knowledge(text, limit=12)
        except Exception:
            local = []
        catalog_count = 0
        if entity_query and self.game_knowledge_catalog_service is not None:
            try:
                catalog_count = len(
                    self.game_knowledge_catalog_service.search(text, limit=12)
                )
            except Exception:
                catalog_count = 0
        equipment_count = 0
        if entity_query and self.equipment_knowledge_service is not None:
            try:
                equipment_answer = self.equipment_knowledge_service.answer_query(text)
                equipment_count = len((equipment_answer or {}).get("matches") or [])
            except Exception:
                equipment_count = 0
        local_count = len(local) + catalog_count + equipment_count
        broad = any(cue in text for cue in BROAD_CUES)
        exact_title = any(
            all(topic.casefold() in str(item.get("document_title") or item.get("file_name") or "").casefold() for topic in topics)
            for item in local
        )
        enough = (
            bool(local_count)
            if entity_query
            else bool(local) and (exact_title or len(local) >= 3) and not broad
        )
        mode = (
            "LEARNING"
            if explicit and any(cue in text for cue in ("搜索", "收集", "建立资料", "所有", "大全"))
            else "COMPLETION"
        )
        if enough:
            return KnowledgeGapDecision(
                "LOCAL_KNOWLEDGE", "QUERY", text, (), local_count,
                "本地已确认知识足以回答，禁止重复搜索",
                False,
                route_type,
            ).as_dict()
        missing = (
            tuple(knowledge_query_entities(text)[:1])
            if entity_query
            else topics or ("相关资料",)
        )
        return KnowledgeGapDecision(
            "KNOWLEDGE_GAP_SEARCH", mode, text, missing, local_count,
            "本地没有足够的已确认主知识文档；搜索前必须由用户选择来源范围",
            True,
            route_type,
        ).as_dict()

    def search(self, question: str, *, scope: str) -> list[dict[str, str]]:
        return self.search_adapter.search(question, scope=scope)
