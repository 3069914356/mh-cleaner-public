from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Mapping, Sequence

from .knowledge_parsing import build_tags, classify_document, make_summary, normalize_content
from .knowledge_repository import KnowledgeRepository
from .personal_loader import load_personal_document
from .runtime_database import RuntimeKnowledgeRepository


_AI_HISTORY_MARKERS = (
    "deepseek", "历史ai", "ai分析", "分析方案", "培养方案", "投资建议",
    "装备建议", "宝宝建议", "养号路线", "五开规划",
)
_ACCOUNT_FACT_MARKERS = (
    "角色名称", "人物属性", "当前装备", "人物修炼", "宝宝修炼", "账号编号",
    "五开号位", "气血", "伤害", "法伤", "防御", "速度",
)
_RULE_MARKERS = (
    "游戏规则", "装备限制", "角色限制", "计算公式", "公式", "可使用武器",
    "维护公告", "门派调整", "技能规则", "召唤兽规则",
)
_EXPERIENCE_MARKERS = ("实测", "经验", "心得", "复盘", "测试结论")


@dataclass(frozen=True, slots=True)
class KnowledgeAnalysisResult:
    analysis_id: int
    source_name: str
    detected_type: str
    destination: str
    category: str
    tags: str
    summary: str
    status: str
    candidate_id: int | None = None
    personal_document_id: int | None = None
    duplicate: bool = False
    conflict_count: int = 0


def _title_signature(value: str) -> str:
    value = re.sub(r"(?:20\d{2}[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?)", "", value)
    value = re.sub(r"(?:v|版本)\s*\d+(?:\.\d+)*", "", value, flags=re.IGNORECASE)
    return re.sub(r"[\W_]+", "", value, flags=re.UNICODE).casefold()


def _numeric_claims(content: str) -> dict[str, str]:
    claims: dict[str, str] = {}
    for match in re.finditer(
        r"(?P<key>[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9（）()·\-]{1,18})"
        r"\s*(?:为|达到|提升到|[:：=])\s*(?P<value>\d+(?:\.\d+)?)",
        content,
    ):
        key = re.sub(r"\s+", "", match.group("key"))[-20:]
        claims.setdefault(key, match.group("value"))
        if len(claims) >= 80:
            break
    return claims


class KnowledgeManagementService:
    """Analyze new material into fact, reference, or reviewable knowledge lanes.

    The service never writes account facts.  Account-looking material is only
    diagnosed and routed back to the confirmed account import workflow.
    """

    def __init__(
        self,
        runtime_repository: RuntimeKnowledgeRepository,
        knowledge_repository: KnowledgeRepository,
    ) -> None:
        self.runtime_repository = runtime_repository
        self.knowledge_repository = knowledge_repository

    @staticmethod
    def detect_route(source_name: str, content: str, source_path: str = "") -> tuple[str, str]:
        combined = f"{source_name}\n{source_path}\n{content[:50000]}".casefold()
        path_parts = {part.strip().casefold() for part in Path(source_path).parts} if source_path else set()
        ai_hits = sum(marker in combined for marker in _AI_HISTORY_MARKERS)
        fact_hits = sum(marker in combined for marker in _ACCOUNT_FACT_MARKERS)
        if "账号属性".casefold() in path_parts or fact_hits >= 4:
            return "账号事实资料", "ACCOUNT_FACT"
        if ai_hits >= 2 or any(marker in source_name.casefold() for marker in ("deepseek", "ai方案", "分析方案")):
            return "历史AI方案", "REFERENCE"
        if sum(marker in combined for marker in _RULE_MARKERS) >= 2:
            return "游戏规则", "GAME_RULE"
        if any(marker in combined for marker in _EXPERIENCE_MARKERS):
            return "玩家经验", "EXPERIENCE"
        return "攻略资料", "GUIDE"

    @staticmethod
    def retrieval_summary(
        *, title: str, category: str, tags: str, content: str, source: str, trust: str
    ) -> str:
        return (
            f"【标题】{title}\n【分类】{category}\n【标签】{tags or '无'}\n"
            f"【可信等级】{trust}\n【来源】{source or '本地导入'}\n"
            f"【AI检索摘要】{make_summary(content, 420)}"
        )

    def analyze_file(self, path: Path, *, trust_level: str = "C") -> KnowledgeAnalysisResult:
        loaded = load_personal_document(path)
        return self.analyze_text(
            title=loaded.file_name,
            content=loaded.content,
            source_path=loaded.file_path,
            source_modified_at=loaded.modified_time,
            file_type=loaded.file_type,
            trust_level=trust_level,
        )

    def analyze_text(
        self,
        *,
        title: str,
        content: str,
        source_path: str = "",
        source_modified_at: str = "",
        file_type: str = "TXT",
        trust_level: str = "C",
    ) -> KnowledgeAnalysisResult:
        title = str(title or "未命名资料").strip()
        content = normalize_content(content)
        trust = str(trust_level or "C").upper()
        if trust not in {"S", "A", "B", "C"}:
            raise ValueError("可信等级只支持S、A、B、C")
        if not content:
            raise ValueError("资料正文不能为空")
        detected_type, destination = self.detect_route(title, content, source_path)
        category = classify_document(title, content)
        tags = build_tags(title, content, category, file_type)
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        retrieval_summary = self.retrieval_summary(
            title=title, category=category, tags=tags, content=content,
            source=source_path, trust=trust,
        )
        base: dict[str, Any] = {
            "source_path": source_path,
            "source_name": title,
            "source_modified_at": source_modified_at,
            "source_trust_level": trust,
            "content_hash": content_hash,
            "detected_type": detected_type,
            "destination": destination,
            "category": category,
            "tags": tags,
            "ai_retrieval_summary": retrieval_summary,
        }

        if destination == "ACCOUNT_FACT":
            base["status"] = "FACT_ROUTED"
            analysis_id = self.runtime_repository.record_knowledge_ingestion(base)
            return KnowledgeAnalysisResult(
                analysis_id, title, detected_type, destination, category, tags,
                retrieval_summary, "FACT_ROUTED",
            )

        if destination == "REFERENCE":
            imported = self.knowledge_repository.import_personal_text(
                title=title,
                content=content,
                content_type="历史AI分析方案",
                source_type="AI历史方案",
                source=source_path or "AI知识管理中心",
                tags=tags,
            )
            base.update(
                status="REFERENCE_ROUTED",
                personal_document_id=imported.personal_document_id,
            )
            analysis_id = self.runtime_repository.record_knowledge_ingestion(base)
            return KnowledgeAnalysisResult(
                analysis_id, title, detected_type, destination, category, tags,
                retrieval_summary, "REFERENCE_ROUTED",
                personal_document_id=imported.personal_document_id,
            )

        target = "GAME_RULE" if destination == "GAME_RULE" else (
            "PUBLIC" if destination == "EXPERIENCE" else "GUIDE"
        )
        kind = "RULE" if target == "GAME_RULE" else (
            "PUBLIC" if target == "PUBLIC" else "GUIDE"
        )
        candidate = self.runtime_repository.add_knowledge_candidate(
            {
                "candidate_kind": kind,
                "target_library": target,
                "title": title,
                "content": content,
                "summary": make_summary(content, 260),
                "ai_retrieval_summary": retrieval_summary,
                "structured_payload": {
                    "detected_type": detected_type,
                    "destination": destination,
                    "tags": tags.split("、") if tags else [],
                    "reference_only": False,
                },
                "source_type": "本地资料自动分析",
                "category": category,
                "tags": tags,
                "source_trust_level": trust,
                "source_url": source_path,
                "source_name": title,
                "published_at": source_modified_at,
                "fetched_at": source_modified_at,
                "content_hash": content_hash,
            }
        )
        candidate_id = int(candidate["knowledge_candidate_id"])
        conflicts = self._detect_conflicts(
            candidate_id=candidate_id, title=title, category=category, content=content
        )
        status = "DUPLICATE" if candidate["duplicate"] else "CANDIDATE_CREATED"
        base.update(
            status=status,
            knowledge_candidate_id=candidate_id,
            duplicate_of_id=candidate_id if candidate["duplicate"] else None,
            conflict_count=len(conflicts),
        )
        analysis_id = self.runtime_repository.record_knowledge_ingestion(base)
        return KnowledgeAnalysisResult(
            analysis_id, title, detected_type, destination, category, tags,
            retrieval_summary, status, candidate_id=candidate_id,
            duplicate=bool(candidate["duplicate"]), conflict_count=len(conflicts),
        )

    def _detect_conflicts(
        self, *, candidate_id: int, title: str, category: str, content: str
    ) -> list[int]:
        signature = _title_signature(title)
        new_claims = _numeric_claims(content)
        conflict_ids: list[int] = []
        for row in self.runtime_repository.list_knowledge_candidates(limit=1000):
            other_id = int(row["knowledge_candidate_id"])
            if other_id == int(candidate_id):
                continue
            other_signature = _title_signature(str(row.get("title") or ""))
            similar_title = bool(
                signature and other_signature and (
                    signature == other_signature
                    or SequenceMatcher(None, signature, other_signature).ratio() >= 0.88
                )
            )
            if not similar_title or str(row.get("category") or "") != category:
                continue
            other_claims = _numeric_claims(str(row.get("content") or ""))
            differences = {
                key: {"incoming": value, "existing": other_claims[key]}
                for key, value in new_claims.items()
                if key in other_claims and other_claims[key] != value
            }
            if not differences:
                continue
            conflict_ids.append(
                self.runtime_repository.add_knowledge_conflict(
                    candidate_id,
                    other_id,
                    conflict_type="NUMERIC_CLAIM",
                    details={"title": title, "category": category, "differences": differences},
                )
            )
        return conflict_ids

    def management_report(self) -> dict[str, Any]:
        rows = self.runtime_repository.list_knowledge_ingestions(limit=100000)
        conflicts = self.runtime_repository.list_knowledge_conflicts(status="PENDING", limit=100000)
        by_destination: dict[str, int] = {}
        by_status: dict[str, int] = {}
        for row in rows:
            by_destination[str(row["destination"])] = by_destination.get(str(row["destination"]), 0) + 1
            by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + 1
        return {
            "total_analyses": len(rows),
            "by_destination": by_destination,
            "by_status": by_status,
            "pending_conflicts": len(conflicts),
            "facts_never_modified": True,
            "recent": rows[:50],
        }

