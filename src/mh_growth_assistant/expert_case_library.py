from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from .personal_loader import load_personal_document


EXPERT_CASE_LIBRARY_NAME = "Expert_Case_Library"
EXPERT_CASE_LIBRARY_VERSION = 1
EXPERT_CASE_STATUS = "APPROVED_REFERENCE"
EXPERT_CASE_TAGS = (
    "五开分析",
    "装备优化",
    "资源调配",
    "低成本提升",
    "投资规划",
    "执行方案",
)
EXPERT_CASE_OUTPUT_STRUCTURE = (
    "结论",
    "当前情况",
    "问题分析",
    "优化方案",
    "执行顺序",
    "预算",
    "风险提醒",
    "需要确认",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _utc_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _compact_lines(content: str) -> list[str]:
    return [
        re.sub(r"\s+", " ", line).strip()
        for line in str(content or "").splitlines()
        if re.sub(r"\s+", " ", line).strip()
    ]


def _detect_sections(lines: list[str]) -> list[str]:
    sections: list[str] = []
    for line in lines:
        if len(line) > 90:
            continue
        if re.match(r"^第[一二三四五六七八九十\d]+部分[:：]", line):
            sections.append(line)
        elif re.match(r"^(严重错误|遗漏与不足|上号确认清单|验证为正确的结论)", line):
            sections.append(line)
    return list(dict.fromkeys(sections))


def _extract_methodology(content: str) -> dict[str, Any]:
    """Extract reusable method only; never persist source account configurations."""

    lines = _compact_lines(content)
    joined = "\n".join(lines)
    required_signals = (
        "旧文档错误与不足",
        "上号确认清单",
        "装备终极佩戴方案",
        "宝宝最终方案",
        "采购清单与预算",
        "执行顺序",
    )
    missing = [signal for signal in required_signals if signal not in joined]
    if missing:
        raise ValueError("专家案例缺少必要分析结构：" + "、".join(missing))
    return {
        "problem_discovery": [
            "把旧方案逐条与当前证据交叉验证，先找错误、冲突和遗漏，再讨论新增投入。",
            "检查装备特效、技能、角色职责和使用场景是否匹配，避免只看名称或单项属性。",
            "检查套装上限、开孔状态、灵饰部位、法宝佩戴和跨账号错配造成的资源浪费。",
            "复核收入、支出和遗漏项目的预算算术，识别超支与可延期项目。",
        ],
        "analysis_flow": [
            "汇总当前事实、截图记录、可信规则与待确认冲突。",
            "按角色定位逐号判断装备、宝宝、法宝和资源的实际作用。",
            "先比较内部调配和库存复用，再比较购买方案。",
            "按投入、收益、优先级和风险选择方案，并列出执行前确认项。",
        ],
        "role_analysis": [
            "先明确输出、辅助、队长、固伤、治疗等团队职责，再评价单号配置。",
            "区分日常、难度、保命和摆摊变现用途，不把一种配置强制套到所有账号。",
        ],
        "equipment_optimization": [
            "先做合法性、角色定位和当前用途检查，再比较属性提升。",
            "优先处理零成本跨号调配、已有开孔、符石组合上限、灵饰错配和法宝空缺。",
            "只有内部资源无法解决且收益明确时，才进入购买清单。",
        ],
        "pet_planning": [
            "按攻宠、法宠、清场、难度等用途核对成长、资质、技能和宠装。",
            "优先复用仓库宠装并分批培养，资料冲突时先确认，不按名称推断。",
        ],
        "budget_planning": [
            "把可出售资产、零成本调配、必买项和可延期项放在同一张预算表中。",
            "先核对预算算术并保留运营资金；收入未实现前不把挂牌价值当可用现金。",
        ],
        "execution_planning": [
            "第一阶段先做零成本调配与事实确认。",
            "第二阶段利用库存并处理可出售资产。",
            "第三阶段执行高收益、低风险的付费优化。",
            "低优先级项目由后续收入承担，每一步完成后重新核对当前事实。",
        ],
        "output_structure": list(EXPERT_CASE_OUTPUT_STRUCTURE),
        "extraction_evidence": {
            "section_titles": _detect_sections(lines),
            "table_count": sum(1 for line in lines if line.startswith("【表格 ")),
            "line_count": len(lines),
            "content_chars": len(content),
        },
        "safety_boundary": (
            "只复用分析方法、表达结构和执行模板；不得把案例账号数值、装备配置、"
            "宝宝配置或预算直接写入当前账号事实，也不得强制套用案例结论。"
        ),
    }


class ExpertCaseLibrary:
    """File-backed expert-method library independent from the nine formal DBs."""

    def __init__(self, library_path: Path, archive_root: Path | None = None) -> None:
        self.library_path = Path(library_path).resolve()
        self.archive_root = (
            Path(archive_root).resolve()
            if archive_root is not None
            else self.library_path.parent / "expert_case_archive"
        )

    def _read_payload(self) -> dict[str, Any]:
        if not self.library_path.is_file():
            return {
                "schema_version": EXPERT_CASE_LIBRARY_VERSION,
                "library_name": EXPERT_CASE_LIBRARY_NAME,
                "updated_at": None,
                "cases": [],
            }
        payload = json.loads(self.library_path.read_text(encoding="utf-8"))
        if int(payload.get("schema_version") or 0) != EXPERT_CASE_LIBRARY_VERSION:
            raise ValueError("专家案例库版本不兼容")
        if str(payload.get("library_name") or "") != EXPERT_CASE_LIBRARY_NAME:
            raise ValueError("专家案例库身份校验失败")
        return dict(payload)

    def _atomic_write(self, payload: Mapping[str, Any]) -> None:
        self.library_path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(
            prefix=self.library_path.name + ".", suffix=".tmp", dir=self.library_path.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(dict(payload), stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
            os.replace(temporary_name, self.library_path)
        finally:
            temporary = Path(temporary_name)
            if temporary.exists():
                temporary.unlink()

    def import_v7_case(self, source_path: Path) -> dict[str, Any]:
        source = Path(source_path).resolve()
        if not source.is_file():
            raise FileNotFoundError(f"专家案例原始文件不存在：{source}")
        source_hash = _sha256(source)
        loaded = load_personal_document(source)
        methodology = _extract_methodology(loaded.content)
        case_id = f"EXPERT-CASE-{source_hash[:20]}"
        archive_dir = self.archive_root / source_hash[:16]
        archive_dir.mkdir(parents=True, exist_ok=True)
        archive_path = archive_dir / source.name
        if not archive_path.exists():
            shutil.copy2(source, archive_path)
        if _sha256(archive_path) != source_hash:
            raise RuntimeError("专家案例归档副本哈希校验失败")

        case = {
            "case_id": case_id,
            "case_name": "梦幻西游109五开终极方案V7交叉验证案例",
            "source_file": str(source),
            "archived_file": str(archive_path),
            "source_file_sha256": source_hash,
            "source_modified_time": loaded.modified_time,
            "source_type": "EXPERT_CASE",
            "source_author": "用户确认的优秀人工方案案例",
            "status": EXPERT_CASE_STATUS,
            "applicable_scenarios": [
                "五开整体提升",
                "装备优化",
                "跨账号资源调配",
                "低成本投资排序",
                "分阶段执行方案",
            ],
            "tags": list(EXPERT_CASE_TAGS),
            "analysis_method": methodology,
            "solution_structure": list(EXPERT_CASE_OUTPUT_STRUCTURE),
            "created_time": _utc_now(),
        }
        payload = self._read_payload()
        cases = [
            dict(item)
            for item in payload.get("cases") or []
            if str(item.get("case_id") or "") != case_id
        ]
        cases.append(case)
        payload.update({"updated_at": _utc_now(), "cases": cases})
        self._atomic_write(payload)
        return dict(case)

    def list_cases(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._read_payload().get("cases") or []]

    def search(self, query: str, *, limit: int = 3) -> list[dict[str, Any]]:
        query_text = str(query or "").strip()
        if not query_text:
            return []
        keywords = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]+", query_text))
        synonyms = {
            "装备": {"装备优化", "资源调配"},
            "资源": {"资源调配", "低成本提升"},
            "投资": {"投资规划", "低成本提升"},
            "提升": {"五开分析", "执行方案"},
            "五开": {"五开分析"},
            "计划": {"执行方案", "投资规划"},
        }
        expanded = set(keywords)
        for token, values in synonyms.items():
            if token in query_text:
                expanded.update(values)
        ranked: list[tuple[int, dict[str, Any]]] = []
        for case in self.list_cases():
            haystack = " ".join(
                [
                    str(case.get("case_name") or ""),
                    *[str(value) for value in case.get("tags") or []],
                    *[str(value) for value in case.get("applicable_scenarios") or []],
                ]
            )
            score = sum(3 if token in haystack else 0 for token in expanded)
            if any(token in query_text for token in ("怎么", "如何", "方案", "顺序")):
                score += 2
            if score:
                ranked.append((score, case))
        ranked.sort(key=lambda item: (-item[0], str(item[1].get("case_id") or "")))
        return [dict(item) for _score, item in ranked[: max(1, int(limit))]]

    def method_reference(self, query: str) -> dict[str, Any] | None:
        rows = self.search(query, limit=1)
        if not rows:
            return None
        case = rows[0]
        method = dict(case.get("analysis_method") or {})
        return {
            "case_id": case.get("case_id"),
            "case_name": case.get("case_name"),
            "source_file_sha256": case.get("source_file_sha256"),
            "status": case.get("status"),
            "analysis_flow": list(method.get("analysis_flow") or []),
            "budget_planning": list(method.get("budget_planning") or []),
            "execution_planning": list(method.get("execution_planning") or []),
            "solution_structure": list(case.get("solution_structure") or []),
            "safety_boundary": method.get("safety_boundary"),
        }


__all__ = [
    "EXPERT_CASE_LIBRARY_NAME",
    "EXPERT_CASE_LIBRARY_VERSION",
    "EXPERT_CASE_OUTPUT_STRUCTURE",
    "ExpertCaseLibrary",
]
