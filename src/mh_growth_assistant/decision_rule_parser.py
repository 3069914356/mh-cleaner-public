from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable


RULE_MARKERS = {
    "FACT_TRUTH": ("实在优先", "说实话", "不编造", "待校准", "报实数"),
    "WHOLE_ACCOUNT": ("整体思维", "全局整体观", "账号整体", "队伍的全局"),
    "COST_BENEFIT": ("性价比", "投入产出", "时间成本", "花小钱办大事"),
    "LONG_TERM": ("长期主义", "长期收益", "细水长流", "长期价值", "保值"),
    "RISK_FIRST": ("风险前置", "稳健防坑", "先提示风险", "后患"),
    "PRUDENT_RESERVE": ("不鼓励梭哈", "不孤注一掷", "留有余地", "预留预算"),
    "PRACTICAL_VALUE": ("实用主义", "实用理性", "扎实耐用", "省心不省心"),
}


@dataclass(frozen=True)
class ParsedDecisionSource:
    path: str
    file_name: str
    sha256: str
    paragraphs: tuple[str, ...]
    source_author: str


class DecisionRuleDocumentParser:
    """Read-only parser for user-provided practical decision references."""

    SUPPORTED_SUFFIXES = {".docx", ".txt", ".md"}

    @staticmethod
    def _author(path: Path) -> str:
        if "马维斯" in path.name:
            return "马维斯总结"
        if "豆包" in path.name:
            return "豆包总结"
        return "用户整理"

    @staticmethod
    def _read_paragraphs(path: Path) -> list[str]:
        if path.suffix.lower() == ".docx":
            from docx import Document

            document = Document(str(path))
            rows = [paragraph.text.strip() for paragraph in document.paragraphs]
            for table in document.tables:
                rows.extend(
                    "｜".join(cell.text.strip() for cell in row.cells)
                    for row in table.rows
                )
            return [row for row in rows if row]
        return [
            row.strip()
            for row in path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            if row.strip()
        ]

    def parse_directory(self, root: Path | str) -> dict[str, Any]:
        source_root = Path(root)
        files = sorted(
            path
            for path in source_root.rglob("*")
            if path.is_file() and path.suffix.lower() in self.SUPPORTED_SUFFIXES
        )
        documents: list[ParsedDecisionSource] = []
        for path in files:
            documents.append(
                ParsedDecisionSource(
                    path=str(path),
                    file_name=path.name,
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    paragraphs=tuple(self._read_paragraphs(path)),
                    source_author=self._author(path),
                )
            )

        discovered: dict[str, list[dict[str, str]]] = {key: [] for key in RULE_MARKERS}
        for document in documents:
            for paragraph in document.paragraphs:
                for rule_id, markers in RULE_MARKERS.items():
                    if any(marker in paragraph for marker in markers):
                        discovered[rule_id].append(
                            {
                                "file_name": document.file_name,
                                "source_author": document.source_author,
                                "text": paragraph,
                            }
                        )

        return {
            "source_root": str(source_root),
            "document_count": len(documents),
            "documents": [
                {
                    "path": row.path,
                    "file_name": row.file_name,
                    "sha256": row.sha256,
                    "paragraph_count": len(row.paragraphs),
                    "source_author": row.source_author,
                }
                for row in documents
            ],
            "discovered_rules": discovered,
            "covered_rule_ids": [key for key, rows in discovered.items() if rows],
        }

    @staticmethod
    def audit_compiled_profile(
        parsed: dict[str, Any],
        compiled_profile: dict[str, Any],
    ) -> dict[str, Any]:
        parsed_hashes = {
            str(row.get("file_name")): str(row.get("sha256"))
            for row in parsed.get("documents") or []
        }
        configured_hashes = {
            str(row.get("file_name")): str(row.get("sha256"))
            for row in compiled_profile.get("sources") or []
        }
        configured_rules = {
            str(row.get("rule_id"))
            for row in compiled_profile.get("core_principles") or []
        }
        discovered_rules = set(parsed.get("covered_rule_ids") or [])
        return {
            "source_hashes_match": parsed_hashes == configured_hashes,
            "configured_rule_count": len(configured_rules),
            "all_configured_rules_have_source_evidence": configured_rules.issubset(
                discovered_rules
            ),
            "missing_source_evidence": sorted(configured_rules - discovered_rules),
            "regional_persona_enabled": bool(
                (compiled_profile.get("scope") or {}).get("regional_persona_enabled")
            ),
            "pass": (
                parsed_hashes == configured_hashes
                and len(configured_rules) == 7
                and configured_rules.issubset(discovered_rules)
                and not bool(
                    (compiled_profile.get("scope") or {}).get("regional_persona_enabled")
                )
            ),
        }

    @staticmethod
    def load_profile(path: Path | str) -> dict[str, Any]:
        return json.loads(Path(path).read_text(encoding="utf-8"))
