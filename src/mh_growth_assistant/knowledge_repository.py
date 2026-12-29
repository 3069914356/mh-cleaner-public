from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from mh_cleaner.markdown_parser import (
    extract_stored_markdown_headings,
    looks_like_markdown_ai_history,
    markdown_heading_match,
    markdown_primary_title,
)

from .knowledge_database import (
    CATEGORY_NAMES,
    PERSONAL_CONTENT_TYPES,
    SOURCE_TYPES,
    connect_knowledge_database,
    initialize_knowledge_database,
)
from .knowledge_parsing import (
    CATEGORY_KEYWORDS,
    TAG_KEYWORDS,
    build_snippet,
    describe_source_position,
    make_summary,
    normalize_content,
    parse_cleaned_document,
)
from .knowledge_modules import (
    CURRENT_REFERENCE,
    HISTORICAL_ARCHIVE,
    MODULE_KEYS,
    module_tag,
    parse_knowledge_status,
    parse_module_tags,
    status_tag,
)
from .personal_loader import (
    LoadedPersonalDocument,
    PersonalDocumentLoadError,
    load_personal_document,
)
from .repository import GrowthRepository, ValidationError
from .model_design_library import AIModelDesignLibraryService
from .content_analysis import (
    CONTENT_ANALYSIS_DATABASE,
    ContentAnalysisRepository,
    content_fingerprint as analysis_fingerprint,
)


@dataclass(frozen=True, slots=True)
class KnowledgeSyncReport:
    scanned: int
    added: int
    updated: int
    unchanged: int
    inactive: int
    failed: int
    failed_files: tuple[str, ...]
    category_counts: dict[str, int]


@dataclass(frozen=True, slots=True)
class PersonalImportResult:
    personal_document_id: int
    document_key: str
    version_no: int
    status: str
    file_name: str
    content_chars: int


def _required_text(value: Any, label: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValidationError(f"{label}不能为空")
    return text


def _fts_expression(query: str) -> str | None:
    tokens = [token for token in re.split(r"\s+", query.strip()) if token]
    if not tokens or any(len(token) < 3 for token in tokens):
        return None
    escaped = [f'"{token.replace(chr(34), chr(34) * 2)}"' for token in tokens]
    return " AND ".join(escaped)


def _like_conditions(columns: tuple[str, ...], tokens: list[str]) -> tuple[str, list[str]]:
    clauses: list[str] = []
    parameters: list[str] = []
    for token in tokens:
        clauses.append("(" + " OR ".join(f"instr({column}, ?) > 0" for column in columns) + ")")
        parameters.extend([token] * len(columns))
    return " AND ".join(clauses), parameters


_SEARCH_VOCABULARY = tuple(
    sorted(
        {
            *CATEGORY_NAMES,
            *TAG_KEYWORDS,
            *(keyword for values in CATEGORY_KEYWORDS.values() for keyword in values),
        },
        key=len,
        reverse=True,
    )
)


def _search_tokens(query: str) -> list[str]:
    raw = [token for token in re.split(r"\s+", query.strip()) if token]
    if len(raw) != 1:
        return raw
    compact = raw[0]
    candidates: list[tuple[int, str]] = []
    for match in re.finditer(r"\d{2,3}|[A-Za-z]+", compact):
        candidates.append((match.start(), match.group(0)))
    folded = compact.casefold()
    for keyword in _SEARCH_VOCABULARY:
        position = folded.find(keyword.casefold())
        if position >= 0:
            candidates.append((position, keyword))
    ordered: list[str] = []
    for _position, token in sorted(candidates, key=lambda item: (item[0], -len(item[1]))):
        if token not in ordered:
            ordered.append(token)
    return ordered if len(ordered) >= 2 else raw


_KNOWLEDGE_QUERY_PREFIXES = (
    "梦幻西游电脑版", "梦幻西游", "请问一下", "请问", "帮我查一下", "查询一下",
    "查一下", "介绍一下", "召唤兽技能", "召唤兽", "人物角色", "人物技能",
    "门派技能", "装备规则", "特技", "特效", "人物",
)
_KNOWLEDGE_QUERY_SUFFIXES = tuple(
    sorted(
        (
            "技能效果是什么", "技能有什么效果", "有什么效果", "效果是什么",
            "都有哪些效果", "有哪些效果", "包括哪些", "包括什么", "有哪些",
            "有什么作用", "作用是什么", "是什么意思", "是干什么的", "资料查询",
            "规则是什么", "玩法说明", "介绍一下", "技能效果", "的效果", "的作用",
            "是什么", "技能", "效果", "作用", "介绍", "规则",
        ),
        key=len,
        reverse=True,
    )
)


def knowledge_query_entities(query: str) -> list[str]:
    """Extract a Chinese game entity without turning the whole sentence into AND tokens."""

    compact = re.sub(r"[\s\u3000]+", "", str(query or ""))
    compact = compact.strip("，。！？?!.；;：:\"'“”‘’`()（）[]【】<>")
    changed = True
    while changed and compact:
        changed = False
        for prefix in _KNOWLEDGE_QUERY_PREFIXES:
            if compact.startswith(prefix) and len(compact) > len(prefix):
                remainder = compact[len(prefix):].lstrip("的，。！？?!.；;：:")
                if remainder in _KNOWLEDGE_QUERY_SUFFIXES:
                    continue
                compact = remainder
                changed = True
                break
    changed = True
    while changed and compact:
        changed = False
        for suffix in _KNOWLEDGE_QUERY_SUFFIXES:
            if compact.endswith(suffix) and len(compact) > len(suffix):
                compact = compact[:-len(suffix)]
                changed = True
                break
    compact = compact.strip("的，。！？?!.；;：:")
    entities: list[str] = []
    if len(compact) >= 2:
        entities.append(compact)
    original = str(query or "")
    if any(token in original for token in ("召唤兽", "宝宝", "高级必杀", "高级偷袭", "须弥真言")):
        entities.append("召唤兽技能")
    elif any(token in original for token in ("人物技能", "门派技能", "门派介绍")):
        entities.append("人物技能")
    elif any(token in original for token in ("装备", "特技", "特效")):
        entities.append("装备规则")
    if not entities:
        entities = _search_tokens(str(query or ""))
    return list(dict.fromkeys(item for item in entities if len(str(item)) >= 2))


def _entity_excerpt(content: str, entity: str, *, radius: int = 220) -> tuple[str, int]:
    text = str(content or "")
    folded_entity = str(entity or "").casefold()
    candidates: list[tuple[int, int, str]] = []
    cursor = 0
    for line in text.splitlines(keepends=True):
        visible = line.strip()
        local = visible.casefold().find(folded_entity)
        if local >= 0:
            score = min(len(visible), 120)
            if any(token in visible for token in ("提高", "增加", "降低", "不会", "伤害", "几率", "效果", "作用", "可以", "能够")):
                score += 120
            if re.search(r"\d", visible):
                score += 40
            if any(token in visible for token in ("：", ":", "|")):
                score += 20
            if len(visible) <= len(entity) + 8:
                score -= 100
            candidates.append((score, cursor + line.find(visible) + local, visible))
        cursor += len(line)
    if candidates:
        _score, position, line = max(candidates, key=lambda item: (item[0], -item[1]))
        if len(line) <= radius * 2:
            return line, position
    else:
        position = text.casefold().find(folded_entity)
    if position < 0:
        return build_snippet(text, entity)
    line_start = text.rfind("\n", 0, position) + 1
    line_end = text.find("\n", position)
    if line_end < 0:
        line_end = len(text)
    line = text[line_start:line_end].strip()
    if 0 < len(line) <= radius * 2:
        return line, position
    start = max(0, position - radius)
    end = min(len(text), position + len(entity) + radius)
    return text[start:end].strip(), position


def _entity_search_aliases(entity: str) -> tuple[str, ...]:
    value = str(entity or "").strip()
    if value == "装备特效":
        return ("装备特效", "附加特效")
    return (value,) if value else ()


def _entity_excerpt_is_explanatory(query: str, excerpt: str) -> bool:
    """Reject name-only hits for definition/effect questions."""

    text = str(excerpt or "").strip()
    if not text:
        return False
    asks_effect = any(
        token in str(query or "")
        for token in ("效果", "作用", "是什么", "什么意思", "介绍", "规则", "特效", "特技")
    )
    if not asks_effect:
        return True
    return any(
        token in text
        for token in (
            "提高", "增加", "降低", "几率", "伤害", "效果", "作用", "可以",
            "不会", "消耗", "回复", "限制", "装备等级", "佩带", "使用",
        )
    )


def _source_trust_rank(row: Any) -> int:
    source_text = " ".join(
        str(row[key] or "") for key in ("source_type", "source_info", "file_path")
    ).casefold()
    if any(token in source_text for token in ("官方", "xyq.163.com", "网易")):
        return 0
    source_type = str(row["source_type"] or "")
    return {
        "游戏攻略": 1,
        "玩家攻略": 2,
        "用户笔记": 3,
        "账号资料": 4,
        "AI历史方案": 5,
    }.get(source_type, 4)


@dataclass(frozen=True)
class KnowledgeMatchScore:
    """Explainable score for one confirmed-knowledge result.

    A high score requires the queried entity plus evidence that the document is
    about the same knowledge domain.  This prevents an incidental body mention
    from outranking a summon-skill table or an official rule document.
    """

    total: int
    title: int
    entity: int
    category: int
    body: int
    source: int
    excluded: bool
    exclusion_reason: str
    domain: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _knowledge_query_domain(query: str, primary: str) -> str:
    text = f"{query} {primary}"
    if any(token in text for token in ("召唤兽", "宝宝", "高级必杀", "高级偷袭", "须弥真言")):
        return "SUMMON_SKILL"
    if any(token in text for token in ("装备", "特技", "特效", "武器", "防具")):
        return "EQUIPMENT_RULE"
    if any(token in text for token in ("门派", "人物技能", "角色技能")):
        return "CHARACTER_SKILL"
    return "GENERAL_RULE"


def _domain_match_details(domain: str, fields: Mapping[str, str]) -> tuple[int, bool, str]:
    title_scope = " ".join(
        str(fields.get(name) or "") for name in ("title", "tags", "category")
    )
    if domain == "SUMMON_SKILL":
        positives = ("召唤兽技能", "宝宝技能", "技能表", "技能资料", "技能规则", "官方调整")
        negatives = ("宝石", "交易", "摆摊", "军火", "变身卡", "藏宝阁")
        positive = any(token in title_scope for token in positives)
        negative = next((token for token in negatives if token in title_scope), "")
        if negative and not positive:
            return 0, True, f"文档主题属于“{negative}”，不是召唤兽技能资料"
        return (15 if positive else 0), False, ""
    if domain == "EQUIPMENT_RULE":
        positive = any(token in title_scope for token in ("装备", "武器", "防具", "特技", "特效", "规则"))
        return (15 if positive else 0), False, ""
    if domain == "CHARACTER_SKILL":
        positive = any(token in title_scope for token in ("门派", "人物技能", "角色技能", "技能规则"))
        return (15 if positive else 0), False, ""
    return 8, False, ""


def knowledge_match_score(
    row: Any,
    *,
    query: str,
    primary: str,
    entities: list[str],
    excerpt: str,
) -> KnowledgeMatchScore:
    title = _document_title(row["file_name"])
    fields = {
        "title": title,
        "tags": str(row["tags"] or ""),
        "body": str(row["content"] or ""),
        "category": str(row["category"] or ""),
    }
    aliases = _entity_search_aliases(primary)
    title_points = 30 if any(alias.casefold() in title.casefold() for alias in aliases) else 0
    if title.strip().casefold() == primary.strip().casefold():
        title_points += 10
    entity_hits = sum(
        1
        for entity in entities
        if any(entity.casefold() in value.casefold() for value in fields.values())
    )
    entity_points = min(30, 20 + max(0, entity_hits - 1) * 5)
    body_points = 15 if _entity_excerpt_is_explanatory(query, excerpt) else 0
    domain = _knowledge_query_domain(query, primary)
    category_points, excluded, exclusion_reason = _domain_match_details(domain, fields)
    source_rank = _source_trust_rank(row)
    source_points = {0: 10, 1: 8, 2: 6, 3: 4, 4: 2, 5: 0}.get(source_rank, 0)
    total = title_points + entity_points + category_points + body_points + source_points
    return KnowledgeMatchScore(
        total=max(0, min(100, total)),
        title=title_points,
        entity=entity_points,
        category=category_points,
        body=body_points,
        source=source_points,
        excluded=excluded,
        exclusion_reason=exclusion_reason,
        domain=domain,
    )


def _document_title(file_name: str) -> str:
    return Path(str(file_name or "")).stem.strip()


def _all_tokens_match(value: Any, query: str, tokens: list[str]) -> bool:
    folded = str(value or "").casefold()
    phrase = query.casefold()
    return bool(phrase and phrase in folded) or bool(tokens) and all(
        token.casefold() in folded for token in tokens
    )


def _knowledge_match(row: Any, query: str) -> dict[str, Any]:
    tokens = _search_tokens(query)
    title = _document_title(row["file_name"])
    markdown_exact = markdown_match = False
    markdown_hits = 0
    markdown_heading = None
    if str(row["file_type"] or "").upper() == "MD":
        markdown_exact, markdown_match, markdown_hits, markdown_heading = markdown_heading_match(
            row["content"], query, tokens
        )
    exact_title = title.casefold() == query.strip().casefold() or markdown_exact
    title_match = _all_tokens_match(title, query, tokens) or markdown_match
    tag_match = _all_tokens_match(row["tags"], query, tokens)
    body_match = _all_tokens_match(row["content"], query, tokens)
    category_match = _all_tokens_match(row["category"], query, tokens)
    if exact_title:
        priority, match_type, matched_field = 1, "标题完全匹配", "TITLE_EXACT"
    elif title_match:
        priority, match_type, matched_field = 2, "标题匹配", "TITLE_PARTIAL"
    elif tag_match:
        priority, match_type, matched_field = 3, "标签匹配", "TAGS"
    elif body_match:
        priority, match_type, matched_field = 4, "正文匹配", "CONTENT"
    elif category_match:
        priority, match_type, matched_field = 5, "分类匹配", "CATEGORY"
    else:
        priority, match_type, matched_field = 6, "多字段组合匹配", "MIXED"
    title_hits = sum(token.casefold() in title.casefold() for token in tokens) + markdown_hits
    return {
        "search_priority": priority,
        "match_type": match_type,
        "matched_field": matched_field,
        "title_hits": title_hits,
        "body_match": body_match,
        "markdown_heading": markdown_heading,
    }


def _personal_reference_role(content_type: str, source_type: str) -> str:
    if content_type == "历史AI分析方案" or source_type in {
        "AI历史方案",
        "玩家攻略",
        "游戏攻略",
    }:
        return "REFERENCE_ONLY"
    return "SECONDARY_EVIDENCE"


class KnowledgeRepository:
    """Index, provenance search and versioned personal-library persistence.

    The repository intentionally exposes retrieval data only. It does not call
    an AI model, make decisions, estimate account values or access the game.
    """

    def __init__(
        self,
        database_path: Path,
        *,
        content_analysis_database_path: Path | None = None,
    ):
        self.database_path = initialize_knowledge_database(database_path)
        self.content_analysis_repository = ContentAnalysisRepository(
            content_analysis_database_path
            or self.database_path.parent / CONTENT_ANALYSIS_DATABASE
        )
        self.model_design_library = AIModelDesignLibraryService(
            self.database_path,
            self.database_path.parent / "model_design_archive",
        )

    def sync_knowledge_directory(self, directory: Path) -> KnowledgeSyncReport:
        directory = Path(directory).resolve()
        if not directory.exists() or not directory.is_dir():
            raise ValidationError(f"攻略TXT目录不存在：{directory}")
        files = sorted(
            (
                path for path in directory.rglob("*")
                if path.is_file() and path.suffix.casefold() in {".txt", ".md"}
            ),
            key=lambda item: str(item).casefold(),
        )
        added = updated = unchanged = failed = 0
        failed_files: list[str] = []

        connection = connect_knowledge_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("UPDATE knowledge_documents SET is_active = 0")
            for path in files:
                try:
                    document = parse_cleaned_document(path)
                    existing = connection.execute(
                        """
                        SELECT knowledge_id, content_hash, category, tags, file_name,
                               file_path, original_file_path, source_modified_time
                        FROM knowledge_documents WHERE document_id = ?
                        """,
                        (document.document_id,),
                    ).fetchone()
                    payload = (
                        document.file_name,
                        document.file_path,
                        document.original_file_path,
                        document.file_type,
                        document.category,
                        document.tags,
                        document.content_summary,
                        document.source_info,
                        document.source_modified_time,
                        document.content,
                        len(document.content),
                        document.content_hash,
                    )
                    if existing is None:
                        connection.execute(
                            """
                            INSERT INTO knowledge_documents(
                                document_id, file_name, file_path, original_file_path,
                                file_type, category, tags, content_summary, source_info,
                                source_modified_time, content, content_chars, content_hash,
                                is_active
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                            """,
                            (document.document_id, *payload),
                        )
                        added += 1
                        changed_for_analysis = True
                    else:
                        fingerprint = (
                            existing["content_hash"],
                            existing["category"],
                            existing["tags"],
                            existing["file_name"],
                            existing["file_path"],
                            existing["original_file_path"],
                            existing["source_modified_time"],
                        )
                        incoming = (
                            document.content_hash,
                            document.category,
                            document.tags,
                            document.file_name,
                            document.file_path,
                            document.original_file_path,
                            document.source_modified_time,
                        )
                        if fingerprint == incoming:
                            connection.execute(
                                "UPDATE knowledge_documents SET is_active = 1 WHERE knowledge_id = ?",
                                (existing["knowledge_id"],),
                            )
                            unchanged += 1
                            changed_for_analysis = False
                        else:
                            connection.execute(
                                """
                                UPDATE knowledge_documents SET
                                    file_name = ?, file_path = ?, original_file_path = ?,
                                    file_type = ?, category = ?, tags = ?, content_summary = ?,
                                    source_info = ?, source_modified_time = ?, content = ?,
                                    content_chars = ?, content_hash = ?, is_active = 1,
                                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                                WHERE knowledge_id = ?
                                """,
                                (*payload, existing["knowledge_id"]),
                            )
                            updated += 1
                            changed_for_analysis = True
                    # Copying the same guide under a different file name must not
                    # create extra AI weight, so the semantic fingerprint is based
                    # on the guide body rather than its file/title metadata.
                    analysis_payload = {"content": document.content}
                    if changed_for_analysis or not self.content_analysis_repository.has_source(
                        scope="攻略知识库",
                        source_reference=document.document_id,
                        payload=analysis_payload,
                    ):
                        self.content_analysis_repository.analyze(
                            scope="攻略知识库",
                            object_type="攻略文档",
                            object_key=document.document_id,
                            payload=analysis_payload,
                            raw_content=document.content,
                            source_reference=document.document_id,
                            source_file_name=document.file_name,
                            source_file_path=document.file_path,
                            source_time=document.source_modified_time,
                            batch_reference=f"knowledge-sync:{directory}",
                            is_confirmed=True,
                        )
                except Exception as exc:
                    failed += 1
                    failed_files.append(f"{path.name}: {type(exc).__name__}: {exc}")

            inactive = int(
                connection.execute(
                    "SELECT COUNT(*) FROM knowledge_documents WHERE is_active = 0"
                ).fetchone()[0]
            )
            rows = connection.execute(
                """
                SELECT category, COUNT(*) AS amount
                FROM knowledge_documents WHERE is_active = 1
                GROUP BY category
                """
            ).fetchall()
            category_counts = {category: 0 for category in CATEGORY_NAMES}
            category_counts.update({row["category"]: int(row["amount"]) for row in rows})
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

        return KnowledgeSyncReport(
            scanned=len(files),
            added=added,
            updated=updated,
            unchanged=unchanged,
            inactive=inactive,
            failed=failed,
            failed_files=tuple(failed_files),
            category_counts=category_counts,
        )

    @staticmethod
    def _knowledge_result(
        row: Any, query: str, match: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        match = dict(match or _knowledge_match(row, query))
        snippet_query = " ".join(_search_tokens(query))
        snippet, position = build_snippet(row["content"], snippet_query)
        source_position = describe_source_position(row["content"], position)
        if match["matched_field"].startswith("TITLE"):
            heading = match.get("markdown_heading")
            if heading is not None:
                match_position = f"【标题匹配】Markdown H{heading.level}标题"
                source_position = f"Markdown H{heading.level}标题；原文第{heading.line_number}行"
            else:
                match_position = "【标题匹配】文档标题"
                if position < 0:
                    source_position = "文档标题；正文仅显示摘要"
        elif match["matched_field"] == "TAGS":
            match_position = "【标签匹配】标签"
        elif match["matched_field"] == "CONTENT":
            match_position = f"【正文匹配】{source_position}"
        elif match["matched_field"] == "CATEGORY":
            match_position = "【分类匹配】分类"
        else:
            match_position = f"【多字段组合匹配】{source_position}"
        page_match = re.search(r"原文第(\d+)页", source_position)
        sheet_match = re.search(r"工作表(\d+)", source_position)
        line_match = re.search(r"(?:正文|原文)第(\d+)行", source_position)
        return {
            "library_type": "游戏攻略知识库",
            "priority": 3,
            "document_id": row["document_id"],
            "document_title": (
                markdown_primary_title(row["content"])
                if str(row["file_type"] or "").upper() == "MD"
                else _document_title(row["file_name"])
            ) or _document_title(row["file_name"]),
            "file_name": row["file_name"],
            "file_path": row["file_path"],
            "original_file_path": row["original_file_path"],
            "file_type": row["file_type"],
            "category": row["category"],
            "tags": row["tags"],
            "source_type": row["source_type"],
            "source_info": row["source_info"],
            "content_summary": row["content_summary"],
            "snippet": snippet,
            "source_position": source_position,
            "match_position": match_position,
            "match_type": match["match_type"],
            "match_badge": (
                "标题匹配" if match["matched_field"].startswith("TITLE")
                else match["match_type"]
            ),
            "matched_field": match["matched_field"],
            "search_priority": match["search_priority"],
            "page_no": int(page_match.group(1)) if page_match else None,
            "worksheet_no": int(sheet_match.group(1)) if sheet_match else None,
            "line_no": int(line_match.group(1)) if line_match else None,
            "reference_only": True,
            "markdown_headings": [
                {
                    "level": item.level,
                    "title": item.title,
                    "line_number": item.line_number,
                }
                for item in (
                    extract_stored_markdown_headings(row["content"])
                    if str(row["file_type"] or "").upper() == "MD"
                    else ()
                )
            ],
            "content_fingerprint": analysis_fingerprint(row["content"]),
        }

    @staticmethod
    def _collapse_retrieval_duplicates(
        results: list[dict[str, Any]], limit: int
    ) -> list[dict[str, Any]]:
        canonical: dict[str, dict[str, Any]] = {}
        for result in results:
            fingerprint = str(result.get("content_fingerprint") or "")
            main = canonical.get(fingerprint)
            source = {
                "document_id": result.get("document_id"),
                "file_name": result.get("file_name"),
                "file_path": result.get("file_path"),
            }
            if main is None:
                result["duplicate_sources"] = [source]
                result["duplicate_source_count"] = int(
                    result.get("recorded_source_count") or 1
                )
                canonical[fingerprint] = result
            else:
                main["duplicate_sources"].append(source)
                main["duplicate_source_count"] = int(
                    main.get("duplicate_source_count") or 1
                ) + int(result.get("recorded_source_count") or 1)
        return list(canonical.values())[:limit]

    def search_knowledge(
        self,
        query: str,
        *,
        category: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        query = _required_text(query, "搜索关键词")
        if category and category not in CATEGORY_NAMES:
            raise ValidationError("攻略分类不合法")
        limit = max(1, min(int(limit), 200))
        tokens = _search_tokens(query)
        with connect_knowledge_database(self.database_path) as connection:
            condition, parameters = _like_conditions(
                ("d.file_name", "d.category", "d.tags", "d.content"), tokens
            )
            sql = f"""
                SELECT d.* FROM knowledge_documents d
                WHERE d.is_active = 1 AND {condition}
            """
            if category:
                sql += " AND d.category = ?"
                parameters.append(category)
            sql += " ORDER BY d.file_name LIMIT 2000"
            rows = connection.execute(sql, parameters).fetchall()
        ranked = [(row, _knowledge_match(row, query)) for row in rows]
        ranked.sort(
            key=lambda item: (
                item[1]["search_priority"],
                -item[1]["title_hits"],
                str(item[0]["file_name"]).casefold(),
            )
        )
        results = [
            self._knowledge_result(row, query, match)
            for row, match in ranked
        ]
        model_results = self.model_design_library.search(query, limit=min(limit, 8))
        return self._collapse_retrieval_duplicates([*model_results, *results], limit)

    def search_knowledge_query(
        self,
        query: str,
        *,
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        """Search a definition/effect question by its primary entity.

        Unlike the legacy multi-keyword search, this path never requires every
        Chinese fragment to occur in one document and never fills an empty
        result set with unrelated guides.
        """

        query = _required_text(query, "搜索关键词")
        entities = knowledge_query_entities(query)
        if not entities:
            return []
        primary = entities[0]
        limit = max(1, min(int(limit), 50))
        columns = ("d.file_name", "d.category", "d.tags", "d.content")
        clauses: list[str] = []
        parameters: list[str] = []
        search_entities = list(
            dict.fromkeys(
                [
                    alias
                    for entity in entities
                    for alias in _entity_search_aliases(entity)
                ]
            )
        )
        for entity in search_entities:
            clauses.append("(" + " OR ".join(f"instr({column}, ?) > 0" for column in columns) + ")")
            parameters.extend([entity] * len(columns))
        with connect_knowledge_database(self.database_path) as connection:
            rows = connection.execute(
                f"""
                SELECT d.* FROM knowledge_documents d
                WHERE d.is_active = 1 AND ({' OR '.join(clauses)})
                ORDER BY d.file_name COLLATE NOCASE
                LIMIT 2000
                """,
                parameters,
            ).fetchall()

        ranked: list[
            tuple[
                tuple[Any, ...], Any, dict[str, Any], str, int, KnowledgeMatchScore
            ]
        ] = []
        folded_primary = primary.casefold()
        primary_aliases = _entity_search_aliases(primary)
        for row in rows:
            title = _document_title(row["file_name"])
            fields = {
                "title": title,
                "tags": str(row["tags"] or ""),
                "body": str(row["content"] or ""),
                "category": str(row["category"] or ""),
            }
            primary_fields = [
                name for name, value in fields.items()
                if any(alias.casefold() in value.casefold() for alias in primary_aliases)
            ]
            # A secondary category term alone is not enough.  This is the
            # important guard that prevents a zero-result query from returning
            # arbitrary guides.
            if not primary_fields:
                continue
            exact_title = title.strip().casefold() == folded_primary
            if exact_title:
                priority, match_type, matched_field = 1, "标题完全匹配", "TITLE_EXACT"
            elif "title" in primary_fields or "tags" in primary_fields:
                priority, match_type, matched_field = 2, "实体匹配", (
                    "TITLE_PARTIAL" if "title" in primary_fields else "TAGS"
                )
            elif "body" in primary_fields:
                priority, match_type, matched_field = 3, "正文实体匹配", "CONTENT"
            else:
                priority, match_type, matched_field = 4, "分类实体匹配", "CATEGORY"
            entity_hits = sum(
                1
                for entity in entities
                if any(entity.casefold() in value.casefold() for value in fields.values())
            )
            source_rank = _source_trust_rank(row)
            excerpt_candidates = [
                (*_entity_excerpt(row["content"], alias), alias)
                for alias in primary_aliases
                if alias and alias.casefold() in str(row["content"] or "").casefold()
            ]
            if excerpt_candidates:
                excerpt, position, _matched_alias = max(
                    excerpt_candidates,
                    key=lambda item: (
                        int(_entity_excerpt_is_explanatory(query, item[0])),
                        -int(item[1]),
                    ),
                )
            else:
                excerpt, position = _entity_excerpt(row["content"], primary)
            score = knowledge_match_score(
                row,
                query=query,
                primary=primary,
                entities=entities,
                excerpt=excerpt,
            )
            if score.excluded or score.total < 55:
                continue
            match = {
                "search_priority": priority,
                "match_type": match_type,
                "matched_field": matched_field,
                "title_hits": sum(entity.casefold() in title.casefold() for entity in entities),
                "body_match": "body" in primary_fields,
                "markdown_heading": None,
            }
            ranked.append(
                (
                    (-score.total, priority, -entity_hits, source_rank, title.casefold()),
                    row,
                    match,
                    excerpt,
                    position,
                    score,
                )
            )
        ranked.sort(key=lambda item: item[0])

        results: list[dict[str, Any]] = []
        for (_sort_key, row, match, excerpt, position, score) in ranked:
            result = self._knowledge_result(row, primary, match)
            if not _entity_excerpt_is_explanatory(query, excerpt):
                continue
            source_position = describe_source_position(row["content"], position)
            result.update(
                {
                    "snippet": excerpt,
                    "entity_excerpt": excerpt,
                    "source_position": source_position,
                    "match_position": f"【{match['match_type']}】{source_position}",
                    "matched_entity": primary,
                    "query_entities": list(entities),
                    "entity_match_count": -int(_sort_key[2]),
                    "source_trust_rank": int(_sort_key[3]),
                    "knowledge_match_score": score.total,
                    "knowledge_match_breakdown": score.as_dict(),
                    "knowledge_domain": score.domain,
                }
            )
            results.append(result)
        model_results = self.model_design_library.search(query, limit=min(2, limit))
        if model_results:
            for item in model_results:
                item.update(
                    {
                        "entity_excerpt": item.get("snippet"),
                        "matched_entity": primary,
                        "query_entities": list(entities),
                        "entity_match_count": 1,
                        "source_trust_rank": 3,
                        "knowledge_match_score": 72,
                        "knowledge_domain": "MODEL_DESIGN_REFERENCE",
                    }
                )
        regular_limit = max(0, limit - len(model_results))
        return self._collapse_retrieval_duplicates(
            [*results[:regular_limit], *model_results], limit
        )

    def search_model_designs(
        self, query: str, *, category: str | None = None, limit: int = 12
    ) -> list[dict[str, Any]]:
        return self.model_design_library.search(query, category=category, limit=limit)

    def model_design_rules(
        self, modules: Sequence[str], *, query: str = "", limit: int = 40
    ) -> list[dict[str, Any]]:
        return self.model_design_library.rules_for_modules(
            modules, query=query, limit=limit
        )

    def list_guide_metadata(self, *, limit: int = 5000) -> list[dict[str, Any]]:
        """List active guide cards without reading the large content column."""

        with connect_knowledge_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT document_id, file_name, file_path, original_file_path,
                       file_type, category, tags, content_summary, source_info,
                       source_type, source_modified_time, content_chars,
                       content_hash, indexed_at, updated_at
                FROM knowledge_documents
                WHERE is_active=1 AND source_type IN ('游戏攻略', '玩家攻略')
                ORDER BY file_name COLLATE NOCASE
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_guide_document(self, document_id: str) -> dict[str, Any] | None:
        """Load one full active guide lazily for the detail page."""

        with connect_knowledge_database(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT * FROM knowledge_documents
                WHERE document_id=? AND is_active=1
                  AND source_type IN ('游戏攻略', '玩家攻略')
                """,
                (str(document_id),),
            ).fetchone()
            return dict(row) if row is not None else None

    def _document_key(
        self,
        *,
        identity: str,
        content_type: str,
        source_type: str,
        linked_group_id: int | None,
        linked_account_id: int | None,
    ) -> str:
        material = "|".join(
            (
                identity.casefold(),
                content_type,
                source_type,
                str(linked_group_id or ""),
                str(linked_account_id or ""),
            )
        )
        digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:20].upper()
        return f"PERSONAL-{digest}"

    def _import_personal_content(
        self,
        *,
        identity: str,
        file_name: str,
        file_path: str,
        file_type: str,
        modified_time: str,
        content: str,
        content_type: str,
        source_type: str,
        source: str,
        linked_group_id: int | None,
        linked_account_id: int | None,
        linked_account_label: str,
        tags: str,
    ) -> PersonalImportResult:
        if content_type not in PERSONAL_CONTENT_TYPES:
            raise ValidationError("个人资料内容类型不合法")
        if source_type not in SOURCE_TYPES:
            raise ValidationError("个人资料来源类型不合法")
        content = normalize_content(content)
        if not content:
            raise ValidationError("个人资料没有可保存的文字内容")
        file_name = _required_text(file_name, "文件名称")
        source = _required_text(source, "资料来源")
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        document_key = self._document_key(
            identity=identity,
            content_type=content_type,
            source_type=source_type,
            linked_group_id=linked_group_id,
            linked_account_id=linked_account_id,
        )
        reference_role = _personal_reference_role(content_type, source_type)

        analysis_payload = {"content_type": content_type, "content": content}
        if not self.content_analysis_repository.has_source(
            scope="个人资料库", source_reference=source, payload=analysis_payload
        ):
            self.content_analysis_repository.analyze(
                scope="个人资料库",
                object_type=content_type,
                object_key=document_key,
                payload=analysis_payload,
                raw_content=content,
                source_reference=source,
                source_file_name=file_name,
                source_file_path=file_path,
                source_time=modified_time,
                batch_reference=f"personal-import:{document_key}",
                is_confirmed=True,
            )

        connection = connect_knowledge_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            latest = connection.execute(
                """
                SELECT personal_document_id, version_no, content_hash, tags
                FROM personal_documents
                WHERE document_key = ? AND is_latest = 1
                """,
                (document_key,),
            ).fetchone()
            if latest is not None and latest["content_hash"] == content_hash:
                merged_tags = "、".join(dict.fromkeys(filter(None, (
                    *str(latest["tags"] or "").split("、"), *str(tags or "").split("、")
                ))))
                if merged_tags != str(latest["tags"] or ""):
                    connection.execute(
                        "UPDATE personal_documents SET tags=? WHERE personal_document_id=?",
                        (merged_tags, int(latest["personal_document_id"])),
                    )
                self._record_personal_source(
                    connection, int(latest["personal_document_id"]), file_name=file_name,
                    file_path=file_path, source=source, file_type=file_type,
                    modified_time=modified_time, content_hash=content_hash,
                )
                connection.commit()
                return PersonalImportResult(
                    personal_document_id=int(latest["personal_document_id"]),
                    document_key=document_key,
                    version_no=int(latest["version_no"]),
                    status="UNCHANGED",
                    file_name=file_name,
                    content_chars=len(content),
                )

            same_information = connection.execute(
                """
                SELECT personal_document_id, document_key, version_no, tags
                FROM personal_documents
                WHERE is_latest = 1 AND content_hash = ? AND content_type = ?
                  AND source_type = ?
                  AND COALESCE(linked_group_id, 0) = COALESCE(?, 0)
                  AND COALESCE(linked_account_id, 0) = COALESCE(?, 0)
                  AND document_key != ?
                ORDER BY personal_document_id LIMIT 1
                """,
                (
                    content_hash, content_type, source_type,
                    linked_group_id, linked_account_id, document_key,
                ),
            ).fetchone()
            if same_information is not None:
                merged_tags = "、".join(dict.fromkeys(filter(None, (
                    *str(same_information["tags"] or "").split("、"),
                    *str(tags or "").split("、")
                ))))
                if merged_tags != str(same_information["tags"] or ""):
                    connection.execute(
                        "UPDATE personal_documents SET tags=? WHERE personal_document_id=?",
                        (merged_tags, int(same_information["personal_document_id"])),
                    )
                self._record_personal_source(
                    connection, int(same_information["personal_document_id"]),
                    file_name=file_name, file_path=file_path, source=source,
                    file_type=file_type, modified_time=modified_time,
                    content_hash=content_hash,
                )
                connection.commit()
                return PersonalImportResult(
                    personal_document_id=int(same_information["personal_document_id"]),
                    document_key=str(same_information["document_key"]),
                    version_no=int(same_information["version_no"]),
                    status="MERGED_SOURCE",
                    file_name=file_name,
                    content_chars=len(content),
                )

            version_no = int(latest["version_no"]) + 1 if latest is not None else 1
            if latest is not None:
                connection.execute(
                    "UPDATE personal_documents SET is_latest = 0 WHERE document_key = ?",
                    (document_key,),
                )
            cursor = connection.execute(
                """
                INSERT INTO personal_documents(
                    document_key, version_no, is_latest, file_name, file_path, source,
                    content_type, source_type, linked_group_id, linked_account_id,
                    linked_account_label, tags, content_summary, source_file_type,
                    source_modified_time, content, content_chars, content_hash,
                    reference_role
                ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_key,
                    version_no,
                    file_name,
                    file_path,
                    source,
                    content_type,
                    source_type,
                    linked_group_id,
                    linked_account_id,
                    linked_account_label.strip(),
                    tags.strip(),
                    make_summary(content),
                    file_type,
                    modified_time,
                    content,
                    len(content),
                    content_hash,
                    reference_role,
                ),
            )
            self._record_personal_source(
                connection, int(cursor.lastrowid), file_name=file_name,
                file_path=file_path, source=source, file_type=file_type,
                modified_time=modified_time, content_hash=content_hash,
            )
            connection.commit()
            return PersonalImportResult(
                personal_document_id=int(cursor.lastrowid),
                document_key=document_key,
                version_no=version_no,
                status="IMPORTED",
                file_name=file_name,
                content_chars=len(content),
            )
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _record_personal_source(
        connection,
        personal_document_id: int,
        *,
        file_name: str,
        file_path: str,
        source: str,
        file_type: str,
        modified_time: str,
        content_hash: str,
    ) -> None:
        locator = str(file_path or source or "").strip()
        connection.execute(
            """
            INSERT OR IGNORE INTO personal_document_sources(
                personal_document_id, source_file_name, source_file_path,
                source_label, source_file_type, source_modified_time, content_hash
            ) VALUES(?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(personal_document_id), str(file_name or ""), locator,
                str(source or ""), str(file_type or ""), str(modified_time or ""),
                str(content_hash or ""),
            ),
        )

    def import_personal_file(
        self,
        path: Path,
        *,
        content_type: str,
        source_type: str,
        source: str,
        linked_group_id: int | None = None,
        linked_account_id: int | None = None,
        linked_account_label: str = "",
        tags: str = "",
    ) -> PersonalImportResult:
        try:
            loaded: LoadedPersonalDocument = load_personal_document(path)
        except PersonalDocumentLoadError as exc:
            raise ValidationError(str(exc)) from exc
        if loaded.file_type == "MD" and looks_like_markdown_ai_history(
            loaded.file_name, loaded.content
        ):
            content_type = "历史AI分析方案"
            source_type = "AI历史方案"
        return self._import_personal_content(
            identity=loaded.file_path,
            file_name=loaded.file_name,
            file_path=loaded.file_path,
            file_type=loaded.file_type,
            modified_time=loaded.modified_time,
            content=loaded.content,
            content_type=content_type,
            source_type=source_type,
            source=source or loaded.file_path,
            linked_group_id=linked_group_id,
            linked_account_id=linked_account_id,
            linked_account_label=linked_account_label,
            tags=tags,
        )

    def import_personal_text(
        self,
        *,
        title: str,
        content: str,
        content_type: str,
        source_type: str,
        source: str,
        linked_group_id: int | None = None,
        linked_account_id: int | None = None,
        linked_account_label: str = "",
        tags: str = "",
    ) -> PersonalImportResult:
        title = _required_text(title, "资料标题")
        return self._import_personal_content(
            identity=f"manual://{title}",
            file_name=title,
            file_path="",
            file_type="MANUAL_TEXT",
            modified_time="",
            content=content,
            content_type=content_type,
            source_type=source_type,
            source=source,
            linked_group_id=linked_group_id,
            linked_account_id=linked_account_id,
            linked_account_label=linked_account_label,
            tags=tags,
        )

    @staticmethod
    def _personal_result(row: Any, query: str) -> dict[str, Any]:
        snippet, position = build_snippet(row["content"], query)
        is_markdown = str(row["source_file_type"] or "").upper() == "MD"
        headings = extract_stored_markdown_headings(row["content"]) if is_markdown else ()
        modules = parse_module_tags(row["tags"])
        knowledge_status = parse_knowledge_status(row["tags"])
        return {
            "library_type": "个人资料库",
            "priority": 4 if knowledge_status == HISTORICAL_ARCHIVE else 2,
            "document_id": row["document_key"],
            "personal_document_id": int(row["personal_document_id"]),
            "version_no": int(row["version_no"]),
            "is_latest": bool(row["is_latest"]),
            "file_name": row["file_name"],
            "file_path": row["file_path"],
            "file_type": row["source_file_type"],
            "content_type": row["content_type"],
            "source_type": row["source_type"],
            "source": row["source"],
            "tags": row["tags"],
            "module_keys": list(modules),
            "knowledge_status": knowledge_status,
            "linked_group_id": row["linked_group_id"],
            "linked_account_id": row["linked_account_id"],
            "linked_account_label": row["linked_account_label"],
            "imported_at": row["imported_at"],
            "content_summary": row["content_summary"],
            "snippet": snippet,
            "source_position": describe_source_position(row["content"], position),
            "reference_only": row["reference_role"] == "REFERENCE_ONLY",
            "document_title": (
                markdown_primary_title(row["content"]) if is_markdown else _document_title(row["file_name"])
            ) or _document_title(row["file_name"]),
            "markdown_headings": [
                {"level": item.level, "title": item.title, "line_number": item.line_number}
                for item in headings
            ],
            "content_fingerprint": analysis_fingerprint(row["content"]),
        }

    def personal_module_counts(
        self,
        *,
        linked_group_id: int | None = None,
        include_historical: bool = True,
    ) -> dict[str, int]:
        """Count current personal-document projections without duplicating rows."""

        with connect_knowledge_database(self.database_path) as connection:
            conditions = ["is_latest = 1"]
            parameters: list[Any] = []
            if linked_group_id is not None:
                conditions.append("(linked_group_id IS NULL OR linked_group_id = ?)")
                parameters.append(int(linked_group_id))
            if not include_historical:
                conditions.append("tags NOT LIKE ?")
                parameters.append(f"%{status_tag(HISTORICAL_ARCHIVE)}%")
            rows = connection.execute(
                "SELECT tags FROM personal_documents WHERE " + " AND ".join(conditions),
                parameters,
            ).fetchall()
        counts = {key: 0 for key in MODULE_KEYS}
        for row in rows:
            for key in parse_module_tags(row["tags"]):
                counts[key] = counts.get(key, 0) + 1
        return counts

    def list_personal_by_module(
        self,
        module_key: str,
        query: str = "",
        *,
        linked_group_id: int | None = None,
        linked_account_id: int | None = None,
        include_historical: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Read a module view from the existing versioned personal library."""

        key = str(module_key or "").strip().upper()
        if key not in MODULE_KEYS:
            raise ValidationError(f"未知知识模块：{module_key}")
        query = str(query or "").strip()
        limit = max(1, min(int(limit), 300))
        expression = _fts_expression(query) if query else None
        conditions = ["p.is_latest = 1", "p.tags LIKE ?"]
        parameters: list[Any] = [f"%{module_tag(key)}%"]
        if not include_historical and key != "HISTORICAL_ARCHIVE":
            conditions.append("p.tags NOT LIKE ?")
            parameters.append(f"%{status_tag(HISTORICAL_ARCHIVE)}%")
        if linked_group_id is not None:
            conditions.append("(p.linked_group_id IS NULL OR p.linked_group_id = ?)")
            parameters.append(int(linked_group_id))
        if linked_account_id is not None:
            conditions.append("(p.linked_account_id IS NULL OR p.linked_account_id = ?)")
            parameters.append(int(linked_account_id))
        with connect_knowledge_database(self.database_path) as connection:
            if expression:
                sql = """
                    SELECT p.*, bm25(personal_fts, 0, 8, 2, 3, 2, 1) AS search_rank
                    FROM personal_fts
                    JOIN personal_documents p
                      ON p.personal_document_id = personal_fts.rowid
                    WHERE personal_fts MATCH ? AND
                """ + " AND ".join(conditions)
                query_parameters = [expression, *parameters, limit]
                sql += " ORDER BY search_rank, p.imported_at DESC LIMIT ?"
            else:
                sql = (
                    "SELECT p.* FROM personal_documents p WHERE "
                    + " AND ".join(conditions)
                    + " ORDER BY p.imported_at DESC, p.personal_document_id DESC LIMIT ?"
                )
                query_parameters = [*parameters, limit]
            rows = connection.execute(sql, query_parameters).fetchall()
            results: list[dict[str, Any]] = []
            for row in rows:
                result = self._personal_result(row, query)
                sources = connection.execute(
                    """
                    SELECT source_file_name, source_file_path, source_label,
                           source_file_type, source_modified_time
                    FROM personal_document_sources
                    WHERE personal_document_id=?
                    ORDER BY recorded_at, personal_source_id
                    """,
                    (int(row["personal_document_id"]),),
                ).fetchall()
                result["recorded_sources"] = [dict(item) for item in sources]
                result["recorded_source_count"] = max(1, len(sources))
                results.append(result)
        return self._collapse_retrieval_duplicates(results, limit)

    def search_personal(
        self,
        query: str = "",
        *,
        include_old_versions: bool = False,
        linked_group_id: int | None = None,
        linked_account_id: int | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        query = str(query or "").strip()
        limit = max(1, min(int(limit), 200))
        expression = _fts_expression(query) if query else None
        with connect_knowledge_database(self.database_path) as connection:
            conditions: list[str] = []
            parameters: list[Any] = []
            if not include_old_versions:
                conditions.append("p.is_latest = 1")
            if linked_group_id is not None:
                conditions.append("(p.linked_group_id IS NULL OR p.linked_group_id = ?)")
                parameters.append(linked_group_id)
            if linked_account_id is not None:
                conditions.append("(p.linked_account_id IS NULL OR p.linked_account_id = ?)")
                parameters.append(linked_account_id)

            if expression:
                sql = """
                    SELECT p.*, bm25(personal_fts, 0, 8, 2, 3, 2, 1) AS search_rank
                    FROM personal_fts
                    JOIN personal_documents p
                      ON p.personal_document_id = personal_fts.rowid
                    WHERE personal_fts MATCH ?
                """
                parameters.insert(0, expression)
                if conditions:
                    sql += " AND " + " AND ".join(conditions)
                sql += " ORDER BY search_rank, p.imported_at DESC LIMIT ?"
            else:
                sql = "SELECT p.* FROM personal_documents p WHERE 1 = 1"
                if query:
                    tokens = [token for token in re.split(r"\s+", query) if token]
                    like_sql, like_params = _like_conditions(
                        (
                            "p.file_name", "p.source_type", "p.content_type",
                            "p.tags", "p.content",
                        ),
                        tokens,
                    )
                    sql += " AND " + like_sql
                    parameters = like_params + parameters
                if conditions:
                    sql += " AND " + " AND ".join(conditions)
                sql += " ORDER BY p.imported_at DESC, p.version_no DESC LIMIT ?"
            parameters.append(limit)
            rows = connection.execute(sql, parameters).fetchall()
            results = []
            for row in rows:
                result = self._personal_result(row, query)
                sources = connection.execute(
                    """
                    SELECT source_file_name, source_file_path, source_label,
                           source_file_type, source_modified_time
                    FROM personal_document_sources
                    WHERE personal_document_id=?
                    ORDER BY recorded_at, personal_source_id
                    """,
                    (int(row["personal_document_id"]),),
                ).fetchall()
                result["recorded_sources"] = [dict(item) for item in sources]
                result["recorded_source_count"] = max(1, len(sources))
                results.append(result)
            return self._collapse_retrieval_duplicates(results, limit)

    def search_all(
        self,
        query: str,
        *,
        linked_group_id: int | None = None,
        linked_account_id: int | None = None,
        limit_each: int = 30,
    ) -> list[dict[str, Any]]:
        query = _required_text(query, "搜索关键词")
        personal = self.search_personal(
            query,
            linked_group_id=linked_group_id,
            linked_account_id=linked_account_id,
            include_old_versions=False,
            limit=limit_each,
        )
        guides = self.search_knowledge(query, limit=limit_each)
        return personal + guides

    def build_future_ai_context(
        self,
        query: str,
        *,
        account_repository: GrowthRepository | None = None,
        account_id: int | None = None,
        limit_each: int = 10,
    ) -> dict[str, Any]:
        """Return a model-ready evidence bundle without invoking any model."""
        current_account: dict[str, Any] | None = None
        linked_group_id: int | None = None
        if account_repository is not None and account_id is not None:
            account = account_repository.get_account(account_id)
            if account is not None:
                linked_group_id = int(account["group_id"])
                current_account = {
                    "account": account,
                    "latest_snapshot": account_repository.get_latest_snapshot(account_id),
                }
        return {
            "priority_policy": (
                "1. 当前真实账号数据库",
                "2. 个人资料库中的账号详情和历史方案",
                "3. 游戏攻略知识库",
            ),
            "current_account_database": current_account,
            "personal_library": self.search_personal(
                query,
                linked_group_id=linked_group_id,
                linked_account_id=account_id,
                include_old_versions=False,
                limit=limit_each,
            ),
            "game_guide_knowledge": self.search_knowledge(query, limit=limit_each),
            "policy_note": "历史AI方案仅供参考，不能直接作为当前账号事实。",
        }

    def knowledge_counts(self) -> dict[str, Any]:
        with connect_knowledge_database(self.database_path) as connection:
            active = int(
                connection.execute(
                    "SELECT COUNT(*) FROM knowledge_documents WHERE is_active = 1"
                ).fetchone()[0]
            )
            personal_versions = int(
                connection.execute("SELECT COUNT(*) FROM personal_documents").fetchone()[0]
            )
            personal_current = int(
                connection.execute(
                    "SELECT COUNT(*) FROM personal_documents WHERE is_latest = 1"
                ).fetchone()[0]
            )
            rows = connection.execute(
                """
                SELECT category, COUNT(*) AS amount
                FROM knowledge_documents WHERE is_active = 1 GROUP BY category
                """
            ).fetchall()
            categories = {category: 0 for category in CATEGORY_NAMES}
            categories.update({row["category"]: int(row["amount"]) for row in rows})
            return {
                "knowledge_active": active,
                "personal_current": personal_current,
                "personal_versions": personal_versions,
                "categories": categories,
            }

    def export_sync_report(self, report: KnowledgeSyncReport) -> dict[str, Any]:
        return asdict(report)
