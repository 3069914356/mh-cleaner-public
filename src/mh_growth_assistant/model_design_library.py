from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from .knowledge_database import connect_knowledge_database, initialize_knowledge_database
from .personal_loader import load_personal_document


MODEL_DESIGN_LIBRARY = "AI_MODEL_DESIGN_LIBRARY"
MODEL_DESIGN_CATEGORIES = (
    "账号价值模型",
    "召唤兽投资模型",
    "装备投资模型",
    "召唤兽技能价值模型",
    "五开效率模型",
    "AI主动成长管理模型",
    "用户行为画像模型",
)


@dataclass(frozen=True, slots=True)
class ModelDesignImportResult:
    scanned: int
    imported: int
    unchanged: int
    failed: int
    document_ids: tuple[str, ...]
    categories: dict[str, int]
    rule_reference_count: int
    files: tuple[dict[str, Any], ...]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _content_hash(content: str) -> str:
    return hashlib.sha256(str(content).encode("utf-8")).hexdigest()


def _clean_title(file_name: str) -> str:
    return Path(file_name).stem.replace("梦幻账号成长投资助手_", "").strip()


def _version(file_name: str, content: str, created: datetime) -> str:
    matches = re.findall(r"(?i)\bV\d+(?:\.\d+)?\b", f"{file_name}\n{content[:2000]}")
    if matches:
        return matches[-1].upper()
    return created.strftime("DATE-%Y%m%d")


def _category_mapping(file_name: str, content: str) -> tuple[list[str], list[str]]:
    name = str(file_name)
    if "五开效率与成长规划" in name:
        return ["五开效率模型"], ["FiveAccountEfficiencyModel", "DynamicGrowthRoutePlanner"]
    if "游戏知识库资料整理" in name:
        return (
            ["召唤兽技能价值模型", "召唤兽投资模型", "装备投资模型"],
            ["KnowledgeRepository", "PetInvestmentModel", "EquipmentInvestmentModel"],
        )
    if "召唤兽技能价值" in name:
        return (
            ["召唤兽技能价值模型", "召唤兽投资模型", "五开效率模型"],
            ["PetSkillValueModel", "PetInvestmentModel", "FiveAccountEfficiencyModel"],
        )
    if "AI主动成长管理" in name:
        return (
            ["AI主动成长管理模型", "五开效率模型", "账号价值模型"],
            ["DailyDecisionService", "DynamicGrowthRoutePlanner", "AccountValueModel"],
        )
    if "AI大脑稳定性" in name or "中国用户决策思维" in name:
        return (
            ["用户行为画像模型", "账号价值模型"],
            ["ChinaUserDecisionProfile", "QueryRouter", "AIModelRouter"],
        )
    if "AI分析模型设计" in name:
        return (
            ["账号价值模型", "召唤兽投资模型", "装备投资模型"],
            ["AccountValueModel", "PetInvestmentModel", "EquipmentInvestmentModel"],
        )
    # No guessed executable category: use keyword evidence only for unfamiliar files.
    categories: list[str] = []
    modules: list[str] = []
    keyword_map = (
        ("账号价值", "账号价值模型", "AccountValueModel"),
        ("召唤兽投资", "召唤兽投资模型", "PetInvestmentModel"),
        ("装备投资", "装备投资模型", "EquipmentInvestmentModel"),
        ("技能价值", "召唤兽技能价值模型", "PetSkillValueModel"),
        ("五开效率", "五开效率模型", "FiveAccountEfficiencyModel"),
        ("主动成长", "AI主动成长管理模型", "DailyDecisionService"),
        ("用户偏好", "用户行为画像模型", "UserBehaviorProfileService"),
    )
    for keyword, category, module in keyword_map:
        if keyword in content:
            categories.append(category)
            modules.append(module)
    return categories or ["AI主动成长管理模型"], modules or ["AIAdvisorContextService"]


def _extract_structure(content: str) -> dict[str, Any]:
    lines = [re.sub(r"\s+", " ", line).strip() for line in str(content).splitlines()]
    lines = [line for line in lines if line]
    headings: list[dict[str, Any]] = []
    tables: list[str] = []
    for index, line in enumerate(lines, 1):
        heading = re.match(r"^(\d+(?:\.\d+)*)[.、\s]+(.+)$", line)
        if heading and len(line) <= 160:
            headings.append(
                {"number": heading.group(1), "title": heading.group(2), "line": index}
            )
        if "表格" in line and len(line) <= 80:
            tables.append(line)
    return {
        "line_count": len(lines),
        "headings": headings[:500],
        "table_markers": tables[:500],
        "extraction_policy": "原始正文完整保存；结构索引用于定位，不覆盖原文",
    }


def _rule_type(text: str, *, data_document: bool) -> str:
    if data_document:
        return "DATA_REFERENCE"
    if "%" in text or "权重" in text or "加权" in text:
        return "WEIGHT_REFERENCE"
    if any(token in text for token in ("阈值", "范围", "分数", "等级", "上限", "下限", "~")):
        return "THRESHOLD_REFERENCE"
    if any(token in text for token in ("流程", "步骤", "必须", "禁止", "→", "优先")):
        return "PROCESS_RULE"
    return "DESIGN_GUIDANCE"


def _extract_rule_references(
    content: str,
    *,
    document_name: str,
    modules: Sequence[str],
    max_rules: int = 1200,
) -> list[dict[str, str]]:
    lines = [re.sub(r"\s+", " ", line).strip() for line in str(content).splitlines()]
    current_section = "文档正文"
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    data_document = "游戏知识库资料整理" in document_name
    for index, line in enumerate(lines, 1):
        if not line or len(line) < 6 or len(line) > 650:
            continue
        heading = re.match(r"^(\d+(?:\.\d+)*)[.、\s]+(.+)$", line)
        if heading and len(line) <= 180:
            current_section = line
        meaningful = bool(
            heading
            or "表格" in line
            or any(
                token in line
                for token in (
                    "模型", "公式", "权重", "评分", "价值", "优先", "风险",
                    "流程", "规则", "判断", "适合", "不推荐", "必须", "禁止",
                    "召唤兽", "装备", "五开", "修炼", "成长", "技能",
                )
            )
        )
        if not meaningful:
            continue
        normalized = line.casefold()
        if normalized in seen:
            continue
        seen.add(normalized)
        for module in modules:
            rows.append(
                {
                    "related_module": module,
                    "rule_type": _rule_type(line, data_document=data_document),
                    "rule_key": f"L{index:05d}-{hashlib.sha1((module + line).encode('utf-8')).hexdigest()[:10]}",
                    "rule_text": line,
                    "source_section": current_section,
                }
            )
            if len(rows) >= max_rules:
                return rows
    return rows


class AIModelDesignLibraryService:
    """Append-only archive and retrieval layer for approved design documents."""

    def __init__(self, database_path: Path, archive_root: Path) -> None:
        self.database_path = initialize_knowledge_database(Path(database_path))
        self.archive_root = Path(archive_root).resolve()

    def import_directory(self, source_root: Path) -> ModelDesignImportResult:
        source_root = Path(source_root).resolve()
        files = sorted(
            path for path in source_root.rglob("*")
            if path.is_file() and path.suffix.casefold() in {".docx", ".doc", ".pdf", ".md", ".txt"}
        )
        imported = unchanged = failed = rule_count = 0
        document_ids: list[str] = []
        file_results: list[dict[str, Any]] = []
        category_counts = {category: 0 for category in MODEL_DESIGN_CATEGORIES}
        for source in files:
            try:
                result = self.import_file(source)
            except Exception as exc:
                failed += 1
                file_results.append(
                    {"file": str(source), "status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
                )
                continue
            file_results.append(result)
            document_ids.append(str(result["document_id"]))
            if result["status"] == "IMPORTED":
                imported += 1
            else:
                unchanged += 1
            rule_count += int(result.get("rule_reference_count") or 0)
            for category in result.get("categories") or []:
                category_counts[str(category)] = category_counts.get(str(category), 0) + 1
        return ModelDesignImportResult(
            scanned=len(files),
            imported=imported,
            unchanged=unchanged,
            failed=failed,
            document_ids=tuple(document_ids),
            categories=category_counts,
            rule_reference_count=rule_count,
            files=tuple(file_results),
        )

    def import_file(self, source_path: Path) -> dict[str, Any]:
        source_path = Path(source_path).resolve()
        source_sha = _sha256(source_path)
        document_id = f"MODEL-DESIGN-{source_sha[:20].upper()}"
        with connect_knowledge_database(self.database_path) as connection:
            existing = connection.execute(
                "SELECT model_design_id, document_id FROM model_design_documents WHERE file_sha256=?",
                (source_sha,),
            ).fetchone()
            if existing is not None:
                categories = [
                    str(row[0])
                    for row in connection.execute(
                        "SELECT category FROM model_design_document_categories WHERE model_design_id=? ORDER BY category",
                        (int(existing["model_design_id"]),),
                    )
                ]
                rules = int(
                    connection.execute(
                        "SELECT COUNT(*) FROM model_design_rule_references WHERE model_design_id=?",
                        (int(existing["model_design_id"]),),
                    ).fetchone()[0]
                )
                return {
                    "file": str(source_path), "status": "UNCHANGED",
                    "document_id": existing["document_id"], "categories": categories,
                    "rule_reference_count": rules,
                }

        loaded = load_personal_document(source_path)
        categories, modules = _category_mapping(source_path.name, loaded.content)
        created = datetime.fromtimestamp(source_path.stat().st_mtime).astimezone()
        version = _version(source_path.name, loaded.content, created)
        archive_dir = self.archive_root / version / source_sha[:12].upper()
        archive_dir.mkdir(parents=True, exist_ok=True)
        archive_path = archive_dir / source_path.name
        if not archive_path.exists():
            shutil.copy2(source_path, archive_path)
        if _sha256(archive_path) != source_sha:
            raise RuntimeError("归档副本哈希与原文件不一致")
        structure = _extract_structure(loaded.content)
        rules = _extract_rule_references(
            loaded.content,
            document_name=source_path.name,
            modules=modules,
        )
        with connect_knowledge_database(self.database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """
                INSERT INTO model_design_documents(
                    document_id, document_name, display_title, primary_category,
                    version, source, author_source, source_type, status, created_time,
                    related_module, purpose, original_file_path, archived_file_path,
                    file_sha256, content, content_chars, content_hash, structure_json
                ) VALUES (?, ?, ?, ?, ?, '马维斯分析模型文档', '马维斯整理',
                          'AI_MODEL_DESIGN', 'approved_reference', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id, source_path.name, _clean_title(source_path.name),
                    categories[0], version, created.isoformat(timespec="seconds"),
                    ",".join(modules), "AI顾问V5分析规则来源与可追溯解释依据",
                    str(source_path), str(archive_path), source_sha, loaded.content,
                    len(loaded.content), _content_hash(loaded.content),
                    json.dumps(structure, ensure_ascii=False, sort_keys=True),
                ),
            )
            model_design_id = int(cursor.lastrowid)
            connection.executemany(
                "INSERT INTO model_design_document_categories(model_design_id, category) VALUES (?, ?)",
                [(model_design_id, category) for category in categories],
            )
            connection.executemany(
                """
                INSERT INTO model_design_rule_references(
                    model_design_id, document_id, related_module, rule_type,
                    rule_key, rule_text, source_section, status, executable
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'APPROVED_REFERENCE', 0)
                """,
                [
                    (
                        model_design_id, document_id, row["related_module"],
                        row["rule_type"], row["rule_key"], row["rule_text"],
                        row["source_section"],
                    )
                    for row in rules
                ],
            )
        return {
            "file": str(source_path), "status": "IMPORTED", "document_id": document_id,
            "categories": categories, "version": version,
            "related_modules": modules, "content_chars": len(loaded.content),
            "rule_reference_count": len(rules), "archived_file": str(archive_path),
            "sha256": source_sha,
        }

    def list_index(self) -> list[dict[str, Any]]:
        with connect_knowledge_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM model_design_index ORDER BY document_name COLLATE NOCASE"
            ).fetchall()
            return [dict(row) for row in rows]

    @staticmethod
    def _snippet(content: str, query: str, limit: int = 520) -> str:
        text = str(content or "")
        tokens = [token for token in re.split(r"\s+", str(query or "").strip()) if token]
        positions = [text.casefold().find(token.casefold()) for token in tokens]
        positions = [value for value in positions if value >= 0]
        start = max(0, (min(positions) if positions else 0) - 120)
        snippet = re.sub(r"\s+", " ", text[start:start + limit]).strip()
        return ("…" if start else "") + snippet + ("…" if start + limit < len(text) else "")

    def search(
        self, query: str, *, category: str | None = None, limit: int = 12
    ) -> list[dict[str, Any]]:
        query = str(query or "").strip()
        if not query:
            return []
        if category is not None and category not in MODEL_DESIGN_CATEGORIES:
            raise ValueError("AI模型设计分类不合法")
        # Chinese questions normally have no whitespace (for example
        # “装备为什么这样评分”).  Keeping the complete sentence as the only
        # token makes a valid design document impossible to retrieve.  Retain
        # the original phrase for exact hits, then add bounded domain terms;
        # this stays deterministic and avoids sending a broad fuzzy query to
        # the normal guide database.
        tokens = [token for token in re.split(r"[\s，。！？、]+", query) if token]
        domain_terms = (
            "账号价值", "账号估值", "五开效率", "成长规划", "召唤兽技能",
            "召唤兽", "宝宝", "须弥", "装备投资", "装备", "评分", "价值",
            "优先级", "主动成长", "健康检查", "短板", "用户行为", "用户画像",
            "投资", "风险", "收益",
        )
        tokens.extend(term for term in domain_terms if term in query)
        tokens = list(dict.fromkeys(tokens))
        with connect_knowledge_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT d.*, group_concat(c.category, '、') AS categories
                FROM model_design_documents d
                JOIN model_design_document_categories c
                  ON c.model_design_id=d.model_design_id
                WHERE d.status='approved_reference'
                GROUP BY d.model_design_id
                ORDER BY d.document_name COLLATE NOCASE
                """
            ).fetchall()
        ranked: list[tuple[int, Any]] = []
        preferred_categories: set[str] = set()
        if any(term in query for term in ("须弥", "召唤兽技能", "技能价值")):
            preferred_categories.update(("召唤兽技能价值模型", "召唤兽投资模型"))
        if any(term in query for term in ("宝宝", "召唤兽")):
            preferred_categories.add("召唤兽投资模型")
        if "装备" in query:
            preferred_categories.add("装备投资模型")
        if any(term in query for term in ("五开", "效率", "优先级")):
            preferred_categories.add("五开效率模型")
        if any(term in query for term in ("用户", "偏好", "画像")):
            preferred_categories.add("用户行为画像模型")
        for row in rows:
            haystack = " ".join(
                str(row[key] or "")
                for key in ("document_name", "display_title", "primary_category", "categories", "related_module", "content")
            ).casefold()
            if category and category not in str(row["categories"] or ""):
                continue
            matched = [token for token in tokens if token.casefold() in haystack]
            if not matched:
                continue
            title = f"{row['document_name']} {row['display_title']}".casefold()
            row_categories = str(row["categories"] or "")
            score = sum(max(10, len(token) * 4) for token in matched)
            score += sum(token.casefold() in title for token in matched) * 30
            if preferred_categories.intersection(row_categories.split("、")):
                score += 60
            ranked.append((score, row))
        ranked.sort(key=lambda item: (-item[0], str(item[1]["document_name"]).casefold()))
        return [
            {
                "library_type": MODEL_DESIGN_LIBRARY,
                "priority": 2,
                "document_id": row["document_id"],
                "document_title": row["display_title"],
                "file_name": row["document_name"],
                "file_path": row["archived_file_path"],
                "original_file_path": row["original_file_path"],
                "file_type": Path(str(row["document_name"])).suffix.lstrip(".").upper(),
                "category": row["categories"],
                "tags": row["categories"],
                "source_type": row["source_type"],
                "source_info": row["source"],
                "content_summary": self._snippet(row["content"], query, 260),
                "snippet": self._snippet(row["content"], query),
                "source_position": "AI模型原始设计归档",
                "match_position": "【模型设计文档匹配】原始归档",
                "match_type": "AI模型设计",
                "match_badge": "已批准参考",
                "matched_field": "MODEL_DESIGN",
                "search_priority": 2,
                "reference_only": True,
                "status": row["status"],
                "version": row["version"],
                "related_module": row["related_module"],
                "content_fingerprint": row["content_hash"],
            }
            for _score, row in ranked[: max(1, min(int(limit), 100))]
        ]

    def rules_for_modules(
        self,
        modules: Sequence[str],
        *,
        query: str = "",
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        module_tokens = [str(value) for value in modules if str(value).strip()]
        if not module_tokens:
            return []
        with connect_knowledge_database(self.database_path) as connection:
            clauses = " OR ".join("r.related_module=?" for _ in module_tokens)
            parameters: list[Any] = list(module_tokens)
            sql = f"""
                SELECT r.*, d.document_name, d.version, d.source
                FROM model_design_rule_references r
                JOIN model_design_documents d ON d.model_design_id=r.model_design_id
                WHERE r.status='APPROVED_REFERENCE' AND ({clauses})
            """
            if query:
                sql += " AND instr(r.rule_text, ?) > 0"
                parameters.append(str(query))
            sql += " ORDER BY r.model_rule_reference_id LIMIT ?"
            parameters.append(max(1, min(int(limit), 200)))
            rows = connection.execute(sql, parameters).fetchall()
            return [dict(row) for row in rows]

    def coverage(self) -> dict[str, Any]:
        index = self.list_index()
        counts = {category: 0 for category in MODEL_DESIGN_CATEGORIES}
        for row in index:
            for category in MODEL_DESIGN_CATEGORIES:
                if category in str(row.get("category") or ""):
                    counts[category] += 1
        with connect_knowledge_database(self.database_path) as connection:
            rule_count = int(
                connection.execute("SELECT COUNT(*) FROM model_design_rule_references").fetchone()[0]
            )
        return {
            "library_type": MODEL_DESIGN_LIBRARY,
            "document_count": len(index),
            "category_counts": counts,
            "covered_categories": sum(value > 0 for value in counts.values()),
            "rule_reference_count": rule_count,
            "documents": index,
        }
