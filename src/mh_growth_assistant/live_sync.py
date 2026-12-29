from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from .analysis_repository import AnalysisRepository
from .batch_import import (
    CONTENT_PRICE_HISTORY,
    _extract_price_observations,
    _match_account,
    _parse_segment_payload,
    _split_document,
)
from .personal_loader import SUPPORTED_PERSONAL_EXTENSIONS, load_personal_document
from .repository import GrowthRepository
from .runtime_database import RuntimeKnowledgeRepository


@dataclass(slots=True)
class LiveSyncReport:
    sync_run_id: int
    status: str
    root_path: str
    scanned_files: int = 0
    changed_files: int = 0
    unchanged_files: int = 0
    duplicate_files: int = 0
    snapshots_created: int = 0
    price_records_created: int = 0
    conflicts_found: int = 0
    team_assets_updated: int = 0
    missing_sources: int = 0
    changed_paths: tuple[str, ...] = ()
    snapshot_ids: tuple[int, ...] = ()
    price_record_ids: tuple[int, ...] = ()
    errors: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _source_kind(path: Path) -> str:
    joined = "/".join(path.parts)
    if "账号属性" in path.parts:
        return "ACCOUNT_FACT"
    if "物价" in path.parts or re.search(r"物价|价格|价目", path.stem):
        return "PRICE"
    if re.search(r"仓库|资产", path.stem):
        return "WAREHOUSE"
    if re.search(r"汇编|总览|全量", path.stem):
        return "SUPPORTING"
    if any(token in joined for token in ("装备", "宝宝", "宠物", "修炼", "资源")):
        return "ACCOUNT_SUPPORT"
    return "SUPPORTING"


def _merge_singleton_sections(
    latest: Mapping[str, Any] | None, payload: Mapping[str, Any]
) -> dict[str, Any]:
    latest = latest or {}
    merged: dict[str, Any] = {}
    for section, value in payload.items():
        if section not in {"identity", "character", "cultivation", "resources", "equipment", "pets", "pet_equipment"}:
            continue
        if section in {"identity", "character", "cultivation", "resources"}:
            current = dict(latest.get(section) or {})
            current.update(value or {})
            merged[section] = current
        else:
            merged[section] = list(value or [])
    return merged


def _merge_support_sections(
    latest: Mapping[str, Any] | None, payload: Mapping[str, Any]
) -> dict[str, Any]:
    """Upsert partial support documents without deleting current assets."""
    latest = latest or {}
    merged = _merge_singleton_sections(latest, payload)
    identity_keys = {
        "equipment": ("slot", "item_name"),
        "pets": ("pet_name",),
        "pet_equipment": ("linked_pet_name", "equipment_type", "item_name"),
    }
    for section, keys in identity_keys.items():
        if section not in payload:
            continue
        rows = [dict(item) for item in latest.get(section) or []]
        index = {
            tuple(str(item.get(key) or "") for key in keys): position
            for position, item in enumerate(rows)
        }
        for incoming in payload.get(section) or []:
            item = dict(incoming)
            key = tuple(str(item.get(name) or "") for name in keys)
            if key in index:
                rows[index[key]] = {**rows[index[key]], **item}
            else:
                index[key] = len(rows)
                rows.append(item)
        merged[section] = rows
    return merged


def _sections_changed(latest: Mapping[str, Any] | None, sections: Mapping[str, Any]) -> bool:
    latest = latest or {}
    return any(_canonical(latest.get(key) or ([] if isinstance(value, list) else {})) != _canonical(value)
               for key, value in sections.items())


def _section_diff(latest: Mapping[str, Any] | None, sections: Mapping[str, Any]) -> dict[str, Any]:
    latest = latest or {}
    added: list[str] = []
    modified: list[str] = []
    removed: list[str] = []
    for section, incoming in sections.items():
        current = latest.get(section) or ([] if isinstance(incoming, list) else {})
        if _canonical(current) == _canonical(incoming):
            continue
        if isinstance(incoming, Mapping) and isinstance(current, Mapping):
            keys = set(current) | set(incoming)
            for key in sorted(keys):
                old_value = current.get(key)
                new_value = incoming.get(key)
                field_path = f"{section}.{key}"
                if old_value in (None, "", [], {}) and new_value not in (None, "", [], {}):
                    added.append(field_path)
                elif new_value in (None, "", [], {}) and old_value not in (None, "", [], {}):
                    removed.append(field_path)
                elif _canonical(old_value) != _canonical(new_value):
                    modified.append(field_path)
        else:
            old_count = len(current) if isinstance(current, list) else int(bool(current))
            new_count = len(incoming) if isinstance(incoming, list) else int(bool(incoming))
            if new_count > old_count:
                added.append(f"{section}[+{new_count - old_count}]")
            elif new_count < old_count:
                removed.append(f"{section}[-{old_count - new_count}]")
            if old_count and new_count:
                modified.append(section)
    return {"added": added, "modified": modified, "removed": removed}


def _markdown_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _price_wan(value: str) -> float | None:
    match = re.search(r"(\d+(?:\.\d+)?)\s*(亿|万|[Ww])", str(value or ""))
    if not match:
        return None
    amount = float(match.group(1))
    return amount * 10000 if match.group(2) == "亿" else amount


def _extract_warehouse_assets(path: Path, text: str) -> list[dict[str, Any]]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    heading_stack: dict[int, str] = {}
    assets: list[dict[str, Any]] = []
    index = 0
    while index < len(lines):
        heading = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$", lines[index])
        if heading:
            level = len(heading.group(1))
            heading_stack = {key: value for key, value in heading_stack.items() if key < level}
            heading_stack[level] = heading.group(2).strip()
            index += 1
            continue
        context = " / ".join(heading_stack[key] for key in sorted(heading_stack))
        if "仓库" not in context and "资产" not in context:
            index += 1
            continue
        if "|" not in lines[index] or index + 1 >= len(lines):
            index += 1
            continue
        if not re.fullmatch(r"\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*", lines[index + 1]):
            index += 1
            continue
        headers = _markdown_cells(lines[index])
        index += 2
        while index < len(lines) and "|" in lines[index]:
            cells = _markdown_cells(lines[index])
            if len(cells) < len(headers):
                cells.extend([""] * (len(headers) - len(cells)))
            row = dict(zip(headers, cells))
            name = next(
                (row.get(key, "") for key in ("物品", "装备", "名称", "宝宝", "法宝", "材料", "类型") if row.get(key)),
                "",
            )
            if name and name not in {"—", "-", "待查"}:
                level = None
                level_text = str(row.get("等级") or row.get("级别") or "")
                level_match = re.search(r"\d{1,3}", level_text)
                if level_match:
                    level = int(level_match.group())
                value_wan = next(
                    (_price_wan(value) for key, value in row.items() if "价" in key or "估值" in key),
                    None,
                )
                assets.append(
                    {
                        "asset_type": next(
                            (token for token in ("装备", "宝宝", "宠物装备", "法宝", "材料", "物品") if token in context),
                            "物品",
                        ),
                        "item_name": name,
                        "slot": str(row.get("部位") or row.get("装备") or ""),
                        "item_level": level,
                        "attributes": {key: value for key, value in row.items() if value not in {"", "—", "-"}},
                        "estimated_sale_value_wan": value_wan,
                        "source_key": hashlib.sha256(
                            f"{path.resolve()}|{context}|{name}|{index}".encode("utf-8")
                        ).hexdigest(),
                        "notes": f"实时同步来源：{path}；位置：{context}；原文第{index + 1}行",
                    }
                )
            index += 1
    return assets


class LiveKnowledgeSyncService:
    """Change detector and copy-on-write current-fact synchronizer."""

    def __init__(
        self,
        root_path: Path,
        account_repository: GrowthRepository,
        analysis_repository: AnalysisRepository,
        runtime_repository: RuntimeKnowledgeRepository,
    ):
        self.root_path = Path(root_path).resolve()
        self.account_repository = account_repository
        self.analysis_repository = analysis_repository
        self.runtime_repository = runtime_repository

    def supported_files(self) -> list[Path]:
        if not self.root_path.is_dir():
            return []
        return sorted(
            path.resolve() for path in self.root_path.rglob("*")
            if path.is_file() and path.suffix.casefold() in SUPPORTED_PERSONAL_EXTENSIONS
        )

    def detect_changes(self) -> dict[str, Any]:
        files = self.supported_files()
        changed: list[str] = []
        for path in files:
            source = self.runtime_repository.get_source(path)
            stat = path.stat()
            if source is None or int(source["size_bytes"]) != stat.st_size or int(source["modified_ns"]) != stat.st_mtime_ns:
                changed.append(str(path))
                continue
            if source.get("state") != "ACTIVE":
                changed.append(str(path))
        known = {str(Path(item["source_path"]).resolve()): item for item in self.runtime_repository.list_sources(self.root_path)}
        current = {str(path) for path in files}
        missing = [path for path in known if path not in current]
        return {
            "root_path": str(self.root_path),
            "available": self.root_path.is_dir(),
            "scanned_files": len(files),
            "changed_paths": changed,
            "missing_paths": missing,
            "needs_sync": bool(changed or missing),
        }

    def preview_full_refresh(self, group_id: int) -> dict[str, Any]:
        """Re-parse every bound source without mutating any formal database."""
        group = self.account_repository.get_group(int(group_id))
        if group is None:
            raise ValueError("五开组合不存在")
        accounts = self.account_repository.list_accounts(int(group_id))
        files = self.supported_files()
        known_sources = self.runtime_repository.list_sources(self.root_path)
        current_paths = {str(path) for path in files}
        removed_paths = [
            str(item["source_path"])
            for item in known_sources
            if str(Path(item["source_path"]).resolve()) not in current_paths
        ]
        existing_prices = self.analysis_repository.list_price_records(limit=10000)
        price_signatures = {
            (
                str(row.get("standard_name") or "").strip(),
                str(row.get("attribute_spec") or "").strip(),
                round(float(row.get("game_coin_amount_wan") or 0), 4),
                str(row.get("observed_date") or ""),
            )
            for row in existing_prices
        }
        existing_assets = {
            str(item.get("source_key") or "")
            for item in self.runtime_repository.list_team_assets(int(group_id), limit=10000)
            if item.get("source_key")
        }
        account_changes: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []
        new_prices = 0
        new_assets = 0
        parsed_assets = 0
        parse_errors: list[str] = []
        for path in files:
            try:
                loaded = load_personal_document(path)
                observations = _extract_price_observations(path.name, loaded.content, str(path))
                for item in observations:
                    amount = float(item.get("game_coin_wan") or 0)
                    if amount <= 0:
                        continue
                    signature = (
                        str(item.get("item_name") or "").strip(),
                        str(item.get("attributes") or "").strip(),
                        round(amount, 4),
                        str(item.get("observed_at") or ""),
                    )
                    if signature not in price_signatures:
                        new_prices += 1
                        price_signatures.add(signature)
                for asset in _extract_warehouse_assets(path, loaded.content):
                    parsed_assets += 1
                    if str(asset.get("source_key") or "") not in existing_assets:
                        new_assets += 1
                kind = _source_kind(path)
                if kind not in {"ACCOUNT_FACT", "ACCOUNT_SUPPORT"}:
                    continue
                for location, segment_text in _split_document(path.name, loaded.content, accounts):
                    payload, content_types, warnings = _parse_segment_payload(
                        path.name, segment_text, source_path=str(path),
                        default_server=str(group.get("server_name") or ""),
                    )
                    if content_types == [CONTENT_PRICE_HISTORY]:
                        continue
                    account_id, name, reason, confidence, match_warnings = _match_account(
                        payload, segment_text, path.name, accounts
                    )
                    if account_id is None or confidence < 0.85:
                        conflicts.append(
                            {
                                "source": str(path), "location": location,
                                "reason": reason, "confidence": confidence,
                                "warnings": [*warnings, *match_warnings],
                            }
                        )
                        continue
                    latest = self.account_repository.get_latest_snapshot(int(account_id))
                    sections = (
                        _merge_singleton_sections(latest, payload)
                        if kind == "ACCOUNT_FACT"
                        else _merge_support_sections(latest, payload)
                    )
                    diff = _section_diff(latest, sections)
                    if any(diff.values()):
                        account_changes.append(
                            {
                                "account_id": int(account_id), "character_name": name,
                                "source": str(path), "location": location,
                                "confidence": confidence, **diff,
                            }
                        )
            except Exception as exc:
                parse_errors.append(f"{path.name}: {type(exc).__name__}: {exc}")
        major_paths = {
            field
            for item in account_changes
            for field in [*item["modified"], *item["removed"]]
            if field.startswith(("identity.", "character.level", "equipment", "pets", "cultivation"))
        }
        return {
            "root_path": str(self.root_path),
            "scanned_files": len(files),
            "read_only": True,
            "new_import_batch": True,
            "account_changes": account_changes,
            "added_count": sum(len(item["added"]) for item in account_changes) + new_prices + new_assets,
            "modified_count": sum(len(item["modified"]) for item in account_changes),
            "removed_count": sum(len(item["removed"]) for item in account_changes) + len(removed_paths),
            "new_price_count": new_prices,
            "parsed_asset_count": parsed_assets,
            "new_asset_count": new_assets,
            "removed_source_paths": removed_paths,
            "conflicts": conflicts,
            "parse_errors": parse_errors,
            "major_changes": sorted(major_paths),
            "requires_confirmation": bool(account_changes or removed_paths or conflicts or parse_errors),
            "safety": "只读预览；未确认前不写数据库，旧快照、asset_id、来源血缘和历史记录均保留。",
        }

    def _add_prices(
        self, path: Path, text: str, observations: Sequence[Mapping[str, Any]]
    ) -> list[int]:
        created: list[int] = []
        existing = self.analysis_repository.list_price_records(limit=10000)
        signatures = {
            (
                str(row.get("standard_name") or "").strip(),
                str(row.get("attribute_spec") or "").strip(),
                round(float(row.get("game_coin_amount_wan") or 0), 4),
                str(row.get("observed_date") or ""),
            )
            for row in existing
        }
        for item in observations:
            game_coin_wan = float(item.get("game_coin_wan") or 0)
            if game_coin_wan <= 0:
                continue
            source_kind = str(item.get("source_kind") or "历史价格")
            grade = "B" if source_kind == "摆摊记录" else ("D" if source_kind == "预算记录" else "C")
            signature = (
                str(item["item_name"]).strip(), str(item.get("attributes") or "").strip(),
                round(game_coin_wan, 4), str(item.get("observed_at") or ""),
            )
            if signature in signatures:
                continue
            record_id = self.analysis_repository.add_price_record(
                {
                    "item_type": source_kind,
                    "standard_name": item["item_name"],
                    "attribute_spec": item.get("attributes") or "",
                    "item_level": item.get("item_level"),
                    "server_name": "威海卫",
                    "price_amount": game_coin_wan,
                    "currency": "GAME_COIN_WAN",
                    "quantity": 1,
                    "price_unit": "条",
                    "observed_date": item.get("observed_at") or datetime.fromtimestamp(path.stat().st_mtime).date().isoformat(),
                    "source": f"实时文件同步｜{source_kind}｜{path}",
                    "credibility_grade": grade,
                    "user_note": f"{item.get('source_position') or ''}；非实时行情",
                    "raw_text": f"{item['item_name']} {item.get('price_text') or ''}",
                }
            )
            created.append(int(record_id))
            signatures.add(signature)
        return created

    @staticmethod
    def _backup_database(source_path: Path, target_path: Path) -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(str(source_path))
        target = sqlite3.connect(str(target_path))
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()

    @staticmethod
    def _restore_database(backup_path: Path, target_path: Path) -> None:
        source = sqlite3.connect(str(backup_path))
        target = sqlite3.connect(str(target_path))
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()

    def _atomic_database_paths(self) -> dict[str, Path]:
        return {
            "accounts": Path(self.account_repository.database_path).resolve(),
            "analysis": Path(self.analysis_repository.database_path).resolve(),
            "runtime": Path(self.runtime_repository.database_path).resolve(),
        }

    def recover_pending_atomic_syncs(self) -> list[dict[str, Any]]:
        """Restore interrupted full refreshes before any new formal sync."""
        recovered: list[dict[str, Any]] = []
        for row in self.account_repository.list_pending_live_sync_outbox():
            try:
                manifest = json.loads(row.get("backup_manifest_json") or "{}")
            except json.JSONDecodeError:
                manifest = {}
            errors: list[str] = []
            restored = 0
            for paths in reversed(list(manifest.values())):
                backup = Path(str(paths.get("backup") or ""))
                database = Path(str(paths.get("database") or ""))
                if not backup.is_file() or not str(database):
                    continue
                try:
                    self._restore_database(backup, database)
                    restored += 1
                except Exception as exc:  # pragma: no cover - disk/runtime failure
                    errors.append(str(exc))
            status = "ROLLED_BACK" if not errors else "RECOVERY_REQUIRED"
            try:
                self.account_repository.update_live_sync_outbox(
                    str(row["outbox_id"]),
                    status=status,
                    error_text=(
                        "启动时恢复中断的全量同步"
                        if not errors
                        else "；".join(errors)
                    ),
                )
            except Exception as exc:  # pragma: no cover - unrecoverable storage failure
                errors.append(str(exc))
                status = "RECOVERY_REQUIRED"
            recovered.append(
                {
                    "outbox_id": row["outbox_id"],
                    "status": status,
                    "restored_databases": restored,
                    "errors": errors,
                }
            )
        return recovered

    def sync(
        self,
        group_id: int,
        *,
        trigger_type: str = "MANUAL",
        force_reparse: bool = False,
        failure_injector=None,
    ) -> LiveSyncReport:
        """Synchronize sources, with an all-database safety boundary for full refresh."""
        if trigger_type != "FULL_ANALYSIS_REFRESH":
            return self._sync_internal(
                group_id,
                trigger_type=trigger_type,
                force_reparse=force_reparse,
                failure_injector=failure_injector,
            )

        outbox_id = uuid.uuid4().hex
        main_path = Path(self.account_repository.database_path).resolve()
        backup_root = main_path.parent / "recovery" / "live_sync" / outbox_id
        manifest = {
            name: {
                "database": str(path),
                "backup": str(backup_root / f"{name}.sqlite3"),
            }
            for name, path in self._atomic_database_paths().items()
        }
        self.account_repository.create_live_sync_outbox(
            {
                "outbox_id": outbox_id,
                "group_id": int(group_id),
                "trigger_type": trigger_type,
                "root_path": str(self.root_path),
                "backup_manifest": manifest,
            }
        )
        report: LiveSyncReport | None = None
        try:
            for name, paths in manifest.items():
                self._backup_database(Path(paths["database"]), Path(paths["backup"]))
                if failure_injector:
                    failure_injector(f"backup:{name}")
            self.account_repository.update_live_sync_outbox(
                outbox_id, backup_manifest=manifest
            )
            report = self._sync_internal(
                group_id,
                trigger_type=trigger_type,
                force_reparse=force_reparse,
                failure_injector=failure_injector,
            )
            if report.status != "COMPLETED":
                raise RuntimeError("；".join(report.errors) or "全量同步未完成")
            self.account_repository.update_live_sync_outbox(
                outbox_id, status="COMMITTED", result=report.as_dict()
            )
            return report
        except Exception as exc:
            restore_errors: list[str] = []
            for paths in reversed(list(manifest.values())):
                backup = Path(paths["backup"])
                database = Path(paths["database"])
                if not backup.is_file():
                    continue
                try:
                    self._restore_database(backup, database)
                except Exception as restore_exc:  # pragma: no cover - disk failure
                    restore_errors.append(str(restore_exc))
            status = "ROLLED_BACK" if not restore_errors else "RECOVERY_REQUIRED"
            try:
                self.account_repository.update_live_sync_outbox(
                    outbox_id,
                    status=status,
                    result=(report.as_dict() if report is not None else {}),
                    error_text=(
                        str(exc)
                        if not restore_errors
                        else f"{exc}；恢复失败：{'；'.join(restore_errors)}"
                    ),
                )
            except Exception:
                pass
            errors = list(report.errors if report is not None else ())
            errors.append(
                "全量同步失败，三库已恢复到执行前状态。"
                if not restore_errors
                else "全量同步失败且自动恢复未完全成功，请停止写入并检查恢复记录。"
            )
            return LiveSyncReport(
                sync_run_id=(report.sync_run_id if report is not None else 0),
                status="FAILED",
                root_path=str(self.root_path),
                scanned_files=(report.scanned_files if report is not None else 0),
                changed_files=(report.changed_files if report is not None else 0),
                unchanged_files=(report.unchanged_files if report is not None else 0),
                duplicate_files=(report.duplicate_files if report is not None else 0),
                errors=tuple(errors),
            )

    def _sync_internal(
        self,
        group_id: int,
        *,
        trigger_type: str = "MANUAL",
        force_reparse: bool = False,
        failure_injector=None,
    ) -> LiveSyncReport:
        run_id = self.runtime_repository.begin_sync(self.root_path, trigger_type)
        counters: dict[str, Any] = {
            "scanned_files": 0, "changed_files": 0, "unchanged_files": 0,
            "duplicate_files": 0, "snapshots_created": 0,
            "price_records_created": 0, "conflicts_found": 0,
        }
        changed_paths: list[str] = []
        snapshot_ids: list[int] = []
        price_ids: list[int] = []
        errors: list[str] = []
        team_assets_updated = 0
        missing_sources = 0
        if not self.root_path.is_dir():
            errors.append(f"监控路径不存在：{self.root_path}")
            report = LiveSyncReport(run_id, "FAILED", str(self.root_path), errors=tuple(errors))
            self.runtime_repository.complete_sync(run_id, "FAILED", report.as_dict())
            return report
        try:
            group = self.account_repository.get_group(int(group_id))
            if group is None:
                raise ValueError("五开组合不存在")
            accounts = self.account_repository.list_accounts(int(group_id))
            files = self.supported_files()
            counters["scanned_files"] = len(files)
            seen_paths = {str(path) for path in files}
            known_sources = self.runtime_repository.list_sources(self.root_path)
            active_hashes = {
                str(item.get("current_sha256") or ""): str(item.get("source_path") or "")
                for item in known_sources if item.get("current_sha256")
            }
            for source in known_sources:
                if str(Path(source["source_path"]).resolve()) not in seen_paths:
                    self.runtime_repository.mark_source_missing(int(source["sync_source_id"]))
                    missing_sources += 1

            fact_version_no: int | None = None
            for path in files:
                stat = path.stat()
                old = self.runtime_repository.get_source(path)
                if not force_reparse and old is not None and int(old["size_bytes"]) == stat.st_size and int(old["modified_ns"]) == stat.st_mtime_ns and old.get("state") == "ACTIVE":
                    counters["unchanged_files"] += 1
                    continue
                sha256 = _file_hash(path)
                kind = _source_kind(path)
                source_id = self.runtime_repository.upsert_source(
                    path, root_path=self.root_path, source_kind=kind, sha256=sha256,
                    size_bytes=stat.st_size, modified_ns=stat.st_mtime_ns,
                )
                if (
                    not force_reparse
                    and old is not None
                    and old.get("state") == "ACTIVE"
                    and str(old.get("current_sha256") or "") == sha256
                ):
                    counters["unchanged_files"] += 1
                    continue
                duplicate_of = active_hashes.get(sha256)
                if duplicate_of and str(Path(duplicate_of).resolve()) != str(path):
                    counters["duplicate_files"] += 1
                    self.runtime_repository.add_sync_version(
                        source_id, run_id, sha256=sha256,
                        source_modified_time=datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds"),
                        payload={"duplicate_of": duplicate_of}, version_status="DUPLICATE",
                    )
                    continue
                counters["changed_files"] += 1
                changed_paths.append(str(path))
                active_hashes[sha256] = str(path)
                try:
                    file_conflicts_before = int(counters["conflicts_found"])
                    loaded = load_personal_document(path)
                    payload_log: dict[str, Any] = {"source_kind": kind, "segments": []}
                    file_snapshot_ids: list[int] = []
                    file_price_ids: list[int] = []

                    observations = _extract_price_observations(path.name, loaded.content, str(path))
                    if observations:
                        file_price_ids = self._add_prices(path, loaded.content, observations)
                        price_ids.extend(file_price_ids)
                        counters["price_records_created"] += len(file_price_ids)
                        payload_log["price_observations"] = list(observations)

                    for asset in _extract_warehouse_assets(path, loaded.content):
                        asset_id = self.runtime_repository.upsert_source_asset(
                            {
                                **asset, "group_id": int(group_id), "status": "IDLE",
                                "source": "实时资料同步",
                            }
                        )
                        if asset_id:
                            team_assets_updated += 1

                    if kind in {"ACCOUNT_FACT", "ACCOUNT_SUPPORT"}:
                        segments = _split_document(path.name, loaded.content, accounts)
                        for location, segment_text in segments:
                            payload, content_types, warnings = _parse_segment_payload(
                                path.name, segment_text, source_path=str(path),
                                default_server=str(group.get("server_name") or ""),
                            )
                            payload_log["segments"].append(
                                {"location": location, "content_types": content_types, "warnings": warnings, "payload": payload}
                            )
                            if content_types == [CONTENT_PRICE_HISTORY]:
                                continue
                            account_id, _name, match_reason, confidence, match_warnings = _match_account(
                                payload, segment_text, path.name, accounts
                            )
                            if account_id is None or confidence < 0.85:
                                self.runtime_repository.add_conflict(
                                    sync_run_id=run_id, sync_source_id=source_id,
                                    conflict_type="ACCOUNT_MATCH", field_path=location,
                                    incoming_value={"payload": payload, "reason": match_reason, "warnings": match_warnings},
                                )
                                counters["conflicts_found"] += 1
                                continue
                            latest = self.account_repository.get_latest_snapshot(int(account_id))
                            sections = (
                                _merge_singleton_sections(latest, payload)
                                if kind == "ACCOUNT_FACT"
                                else _merge_support_sections(latest, payload)
                            )
                            if not sections or not _sections_changed(latest, sections):
                                continue
                            if fact_version_no is None:
                                fact_version_no = self.account_repository.next_account_fact_version_no(int(group_id))
                            result = self.account_repository.save_sections_snapshot(
                                int(account_id), sections,
                                snapshot_note=f"实时知识同步：{path.name}（自动检测后确认来源）",
                                source_links=(
                                    {
                                        "source_file_name": path.name,
                                        "source_file_path": str(path),
                                        "source_file_type": path.suffix.lstrip(".").upper(),
                                        "source_file_hash": sha256,
                                        "parsed_content_types": ",".join(content_types),
                                    },
                                ),
                                source_type="ACCOUNT_FACT" if kind == "ACCOUNT_FACT" else "IMPORT",
                                source_priority=100 if kind == "ACCOUNT_FACT" else 70,
                                confirmation_status="CONFIRMED", fact_version_no=fact_version_no,
                                fact_version_label=f"账号属性V{fact_version_no}",
                                import_batch_key=f"LIVE_SYNC:{run_id}",
                            )
                            file_snapshot_ids.append(int(result["snapshot_id"]))
                            snapshot_ids.append(int(result["snapshot_id"]))
                            counters["snapshots_created"] += 1

                    file_conflicts = int(counters["conflicts_found"]) - file_conflicts_before
                    version_status = "CONFLICT" if file_conflicts and not file_snapshot_ids and kind == "ACCOUNT_FACT" else "CURRENT"
                    self.runtime_repository.add_sync_version(
                        source_id, run_id, sha256=sha256,
                        source_modified_time=loaded.modified_time, payload=payload_log,
                        version_status=version_status, snapshot_ids=file_snapshot_ids,
                        price_record_ids=file_price_ids,
                    )
                except Exception as exc:
                    message = f"{path.name}: {type(exc).__name__}: {exc}"
                    errors.append(message)
                    self.runtime_repository.upsert_source(
                        path, root_path=self.root_path, source_kind=kind, sha256=sha256,
                        size_bytes=stat.st_size, modified_ns=stat.st_mtime_ns,
                        state="ERROR", error=message,
                    )
                    self.runtime_repository.add_sync_version(
                        source_id, run_id, sha256=sha256,
                        source_modified_time=datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds"),
                        payload={"error": message}, version_status="FAILED",
                    )
                if failure_injector:
                    failure_injector(f"after_file:{path.name}")
            status = "FAILED" if errors else "COMPLETED"
        except Exception as exc:
            status = "FAILED"
            errors.append(f"{type(exc).__name__}: {exc}")

        report = LiveSyncReport(
            sync_run_id=run_id, status=status, root_path=str(self.root_path),
            scanned_files=int(counters["scanned_files"]), changed_files=int(counters["changed_files"]),
            unchanged_files=int(counters["unchanged_files"]), duplicate_files=int(counters["duplicate_files"]),
            snapshots_created=int(counters["snapshots_created"]),
            price_records_created=int(counters["price_records_created"]),
            conflicts_found=int(counters["conflicts_found"]), team_assets_updated=team_assets_updated,
            missing_sources=missing_sources, changed_paths=tuple(changed_paths),
            snapshot_ids=tuple(snapshot_ids), price_record_ids=tuple(price_ids), errors=tuple(errors),
        )
        self.runtime_repository.complete_sync(run_id, status, report.as_dict())
        return report

    def ensure_current(self, group_id: int) -> LiveSyncReport:
        """Always check source timestamps/hashes before an AI answer."""
        return self.sync(int(group_id), trigger_type="AI_PRE_ANSWER")
