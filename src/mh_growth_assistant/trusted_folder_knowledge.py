from __future__ import annotations

"""Idempotent ingestion of the user's trusted local material folder.

The folder is a knowledge source, not a shortcut around the confirmed account
fact workflow.  Every supported file is retained in the existing personal
knowledge library; account-looking files are linked to the matching account but
never update a snapshot from this service.
"""

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .knowledge_parsing import build_tags, classify_document
from .knowledge_modules import (
    CURRENT_REFERENCE,
    classify_knowledge_modules,
    classify_knowledge_status,
    module_label,
    module_tags,
)
from .knowledge_repository import KnowledgeRepository
from .personal_loader import SUPPORTED_PERSONAL_EXTENSIONS, load_personal_document
from .repository import GrowthRepository


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass(frozen=True, slots=True)
class TrustedFolderItem:
    path: str
    file_name: str
    classification: str
    content_type: str
    source_type: str
    module_keys: tuple[str, ...]
    knowledge_status: str
    linked_group_id: int | None
    linked_account_id: int | None
    linked_account_label: str
    status: str
    content_chars: int
    error: str = ""


@dataclass(frozen=True, slots=True)
class TrustedFolderSyncReport:
    root: str
    started_at: str
    completed_at: str
    scanned: int
    imported: int
    unchanged: int
    merged_sources: int
    failed: int
    total_chars: int
    classification_counts: dict[str, int]
    module_counts: dict[str, int]
    knowledge_status_counts: dict[str, int]
    items: tuple[TrustedFolderItem, ...]

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["items"] = [asdict(item) for item in self.items]
        return payload


class TrustedFolderKnowledgeService:
    def __init__(
        self,
        folder: Path,
        account_repository: GrowthRepository,
        knowledge_repository: KnowledgeRepository,
        *,
        report_dir: Path | None = None,
    ) -> None:
        self.folder = Path(folder).resolve()
        self.accounts = account_repository
        self.knowledge = knowledge_repository
        self.report_dir = Path(
            report_dir or knowledge_repository.database_path.parent / "import_reports"
        ).resolve()

    @staticmethod
    def classify(path: Path, content: str) -> tuple[str, str, str]:
        parts = {part.casefold() for part in path.parts}
        combined = f"{path.name}\n{content[:50000]}".casefold()
        if "历史快照_20260816_资料清洗器导出" in path.parts:
            return "历史归档资料", "历史AI分析方案", "AI历史方案"
        if "账号属性" in parts:
            return "账号当前资料", "账号详情资料", "账号资料"
        if "资料库索引" in parts or "readme" in path.name.casefold():
            return "资料索引与导入说明", "用户个人备注", "用户笔记"
        if "游戏知识库机制" in parts:
            return "游戏知识与机制", "用户个人备注", "玩家攻略"
        if "分析总结" in parts:
            return "攻略分析与经营参考", "用户个人备注", "玩家攻略"
        if "执行清单" in parts:
            return "账号资料完整度参考", "用户个人备注", "用户笔记"
        if "原始资料" in parts:
            return "原始价格与资产参考", "用户个人备注", "用户笔记"
        if "全量数据汇编" in path.stem or "综合汇编" in path.stem:
            return "综合历史汇编", "用户个人备注", "玩家攻略"
        if "物价" in parts or any(token in combined for token in ("物价数据库", "摆摊价", "价格表")):
            return "历史价格参考", "用户个人备注", "用户笔记"
        if "参考数据" in parts or any(
            token in combined for token in ("装备限制", "武器对照", "召唤兽属性大全")
        ):
            return "游戏规则参考", "用户个人备注", "玩家攻略"
        if any(token in combined for token in ("全量数据汇编", "培养方案", "投资建议", "计划")):
            return "综合历史汇编", "用户个人备注", "玩家攻略"
        return "用户资料", "用户个人备注", "用户笔记"

    def _target_group(self) -> dict[str, Any] | None:
        groups = self.accounts.list_groups()
        exact = [row for row in groups if "威海卫109五开" in str(row.get("group_name") or "")]
        candidates = exact or [
            row for row in groups if "威海卫" in str(row.get("server_name") or "")
        ]
        return max(candidates, key=lambda row: int(row.get("account_count") or 0), default=None)

    def _match_account(
        self, path: Path, content: str, group: dict[str, Any] | None
    ) -> tuple[int | None, int | None, str]:
        if group is None:
            return None, None, ""
        group_id = int(group["group_id"])
        accounts = self.accounts.list_accounts(group_id)
        stem = path.stem.casefold()
        for account in accounts:
            name = str(account.get("character_name") or "").strip()
            if name and name.casefold() in stem:
                slot = int(account.get("slot_no") or 0)
                return group_id, int(account["account_id"]), f"{slot}号 {name}"
        slot_match = re.search(r"(?:^|[-_·])号?([1-6])(?:号|[-_·])", path.stem)
        if slot_match:
            slot = int(slot_match.group(1))
            account = next((row for row in accounts if int(row.get("slot_no") or 0) == slot), None)
            if account is not None:
                return group_id, int(account["account_id"]), f"{slot}号 {account['character_name']}"
        material = content[:1200].casefold()
        for account in accounts:
            name = str(account.get("character_name") or "").strip()
            slot = int(account.get("slot_no") or 0)
            if name and name.casefold() in material:
                return group_id, int(account["account_id"]), f"{slot}号 {name}"
        return group_id, None, str(group.get("group_name") or "威海卫五开")

    def scan(self) -> list[Path]:
        if not self.folder.is_dir():
            raise ValueError(f"受信任资料目录不存在：{self.folder}")
        return sorted(
            (
                path for path in self.folder.rglob("*")
                if path.is_file() and path.suffix.casefold() in SUPPORTED_PERSONAL_EXTENSIONS
            ),
            key=lambda value: (
                0 if "账号属性" in value.parts else
                1 if "参考数据" in value.parts else
                2 if "物价" in value.parts else 3,
                str(value).casefold(),
            ),
        )

    def sync(self) -> TrustedFolderSyncReport:
        started_at = _now()
        files = self.scan()
        group = self._target_group()
        counters: Counter[str] = Counter()
        module_counters: Counter[str] = Counter()
        knowledge_status_counters: Counter[str] = Counter()
        status_counts: Counter[str] = Counter()
        items: list[TrustedFolderItem] = []
        total_chars = 0
        for path in files:
            try:
                loaded = load_personal_document(path)
                classification, content_type, source_type = self.classify(path, loaded.content)
                module_keys = classify_knowledge_modules(path, loaded.content)
                knowledge_status = classify_knowledge_status(path, loaded.content)
                if classification == "账号当前资料":
                    group_id, account_id, account_label = self._match_account(path, loaded.content, group)
                elif group is not None:
                    group_id, account_id, account_label = (
                        int(group["group_id"]), None, str(group.get("group_name") or "威海卫五开")
                    )
                else:
                    group_id, account_id, account_label = None, None, ""
                category = classify_document(loaded.file_name, loaded.content)
                generated_tags = build_tags(loaded.file_name, loaded.content, category, loaded.file_type)
                tags = "、".join(dict.fromkeys(filter(None, (
                    "威海卫真实资料", "其他AI知识库同步", classification, category,
                    *module_tags(path, loaded.content), *generated_tags.split("、")
                ))))
                result = self.knowledge.import_personal_file(
                    path,
                    content_type=content_type,
                    source_type=source_type,
                    source=f"其他AI知识库同步：{self.folder}",
                    linked_group_id=group_id,
                    linked_account_id=account_id,
                    linked_account_label=account_label,
                    tags=tags,
                )
                counters[classification] += 1
                knowledge_status_counters[knowledge_status] += 1
                for module_key in module_keys:
                    module_counters[module_key] += 1
                status_counts[result.status] += 1
                total_chars += int(result.content_chars)
                items.append(TrustedFolderItem(
                    str(path), path.name, classification, content_type, source_type,
                    module_keys, knowledge_status,
                    group_id, account_id, account_label, result.status,
                    int(result.content_chars),
                ))
            except Exception as exc:
                status_counts["FAILED"] += 1
                items.append(TrustedFolderItem(
                    str(path), path.name, "无法分类", "", "", (), CURRENT_REFERENCE,
                    None, None, "",
                    "FAILED", 0, f"{type(exc).__name__}: {exc}",
                ))
        report = TrustedFolderSyncReport(
            root=str(self.folder), started_at=started_at, completed_at=_now(),
            scanned=len(files), imported=status_counts["IMPORTED"],
            unchanged=status_counts["UNCHANGED"],
            merged_sources=status_counts["MERGED_SOURCE"],
            failed=status_counts["FAILED"], total_chars=total_chars,
            classification_counts=dict(counters),
            module_counts={module_label(key): value for key, value in module_counters.items()},
            knowledge_status_counts=dict(knowledge_status_counters), items=tuple(items),
        )
        self.report_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        (self.report_dir / f"威海卫资料知识同步_{stamp}.json").write_text(
            json.dumps(report.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return report
