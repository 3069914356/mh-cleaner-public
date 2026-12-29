from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .repository import ValidationError


REDACTED = "***已脱敏***"
SECRET_KEY_PATTERN = re.compile(
    r"(?i)(api[_ -]?key|authorization|bearer|token|secret|password|passwd|credential)"
)
SECRET_VALUE_PATTERNS = (
    re.compile(r"(?i)\b(sk-[A-Za-z0-9_-]{6,})\b"),
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]{6,}"),
    re.compile(r"(?i)((?:api[_ -]?key|token|secret|password)\s*[:=]\s*)[^\s,;]+"),
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def redact(value: Any, *, parent_key: str = "") -> Any:
    if SECRET_KEY_PATTERN.search(str(parent_key)):
        safe_key = str(parent_key).casefold()
        if safe_key in {"api_key_hint", "credential_status"}:
            return str(value)
        if safe_key in {
            "contains_api_key", "contains_plaintext_api_key",
            "credentials_required_after_import", "requires_api_key",
        }:
            return value
        return REDACTED
    if isinstance(value, Mapping):
        return {str(key): redact(item, parent_key=str(key)) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item, parent_key=parent_key) for item in value]
    if isinstance(value, bytes):
        return REDACTED
    text = str(value) if isinstance(value, str) else value
    if isinstance(text, str):
        for pattern in SECRET_VALUE_PATTERNS:
            if pattern.pattern.startswith("(?i)(Bearer"):
                text = pattern.sub(r"\1" + REDACTED, text)
            elif "api[_ -]?key|token" in pattern.pattern:
                text = pattern.sub(r"\1" + REDACTED, text)
            else:
                text = pattern.sub(REDACTED, text)
    return text


class EnvironmentCheckService:
    """Read-only environment inventory.  It diagnoses but never repairs."""

    def __init__(self, project_root: Path, database_paths: Sequence[Path] = ()) -> None:
        self.project_root = Path(project_root).resolve()
        self.database_paths = tuple(Path(item).resolve() for item in database_paths)

    @staticmethod
    def _version(command: Sequence[str]) -> str:
        try:
            result = subprocess.run(
                list(command), capture_output=True, text=True, timeout=8, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return " ".join((result.stdout or result.stderr).split())[:500]
        except (OSError, subprocess.SubprocessError) as exc:
            return f"不可用：{exc}"

    @staticmethod
    def _webview2_version() -> str:
        if os.name != "nt":
            return "非Windows环境"
        try:
            import winreg
            keys = (
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F1E7E1A6-3B29-4258-AF50-C991FBE1A4B7}"),
                (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\EdgeUpdate\Clients\{F1E7E1A6-3B29-4258-AF50-C991FBE1A4B7}"),
            )
            for hive, key_name in keys:
                try:
                    with winreg.OpenKey(hive, key_name) as key:
                        return str(winreg.QueryValueEx(key, "pv")[0])
                except OSError:
                    continue
        except ImportError:
            pass
        # 部分独立版/企业版Runtime没有上述EdgeUpdate注册项，但会安装到
        # EdgeWebView\Application。只读检查目录名可以避免误报“未检测到”。
        candidates = []
        for environment_name in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            root = os.environ.get(environment_name)
            if root:
                candidates.append(Path(root) / "Microsoft" / "EdgeWebView" / "Application")
        versions: list[str] = []
        for application_root in candidates:
            if not application_root.is_dir():
                continue
            for item in application_root.iterdir():
                if item.is_dir() and re.fullmatch(r"\d+(?:\.\d+){2,3}", item.name):
                    versions.append(item.name)
        if versions:
            return max(versions, key=lambda value: tuple(int(part) for part in value.split(".")))
        return "未检测到"

    @staticmethod
    def _database_check(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {"path": str(path), "exists": False, "integrity": "缺失"}
        uri = f"file:{path.as_posix()}?mode=ro&immutable=1"
        try:
            connection = sqlite3.connect(uri, uri=True)
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
            table_count = int(
                connection.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            )
            connection.close()
            return {
                "path": str(path), "exists": True, "integrity": integrity,
                "table_count": table_count, "size_bytes": path.stat().st_size,
            }
        except sqlite3.Error as exc:
            return {"path": str(path), "exists": True, "integrity": f"失败：{exc}"}

    def run(self) -> dict[str, Any]:
        checks = {
            "generated_at": _utc_now(),
            "read_only": True,
            "operating_system": platform.platform(),
            "python": {"version": sys.version.split()[0], "bits": platform.architecture()[0], "executable": sys.executable},
            "node": self._version([shutil.which("node") or "node", "--version"]),
            "git": self._version([shutil.which("git") or "git", "--version"]),
            "dotnet": self._version([shutil.which("dotnet") or "dotnet", "--info"]),
            "webview2_runtime": self._webview2_version(),
            "project_root": str(self.project_root),
            "project_exists": self.project_root.exists(),
            "project_readable": os.access(self.project_root, os.R_OK),
            "project_writable_permission": os.access(self.project_root, os.W_OK),
            "databases": [self._database_check(path) for path in self.database_paths],
            "policy": "只检查，不自动安装、修复、迁移或写入正式数据库",
        }
        checks["passed"] = (
            checks["project_exists"] and checks["project_readable"]
            and all(item.get("integrity") == "ok" for item in checks["databases"])
        )
        return checks


class ModelConfigurationTemplateService:
    TEMPLATE_VERSION = "MODEL_CONFIGURATION_TEMPLATE_V1"

    def __init__(self, analysis_repository) -> None:
        self.repository = analysis_repository

    def build(self) -> dict[str, Any]:
        profiles = []
        for item in self.repository.list_model_profiles():
            profiles.append(
                {
                    key: item.get(key) for key in (
                        "profile_name", "provider_key", "provider_name", "provider_kind",
                        "auth_scheme", "api_base_url", "model_id", "model_name",
                        "model_release", "temperature", "max_output_tokens", "timeout_seconds",
                        "retry_count", "reasoning_effort", "thinking_mode", "compatibility_mode",
                        "extra_parameters", "is_default",
                    )
                }
            )
        return {
            "template_version": self.TEMPLATE_VERSION,
            "exported_at": _utc_now(),
            "contains_api_key": False,
            "profiles": profiles,
            "routing": self.repository.get_model_routing_settings(),
            "credentials_required_after_import": sorted(
                {str(item.get("provider_key")) for item in profiles if item.get("provider_key")}
            ),
        }

    def export(self, path: Path) -> Path:
        path = Path(path).resolve()
        payload = redact(self.build())
        serialized = json.dumps(payload, ensure_ascii=False, indent=2)
        if re.search(r"(?i)\bsk-[A-Za-z0-9_-]{6,}\b", serialized):
            raise ValidationError("模型模板脱敏检查失败")
        path.write_text(serialized, encoding="utf-8")
        return path

    @staticmethod
    def preview_import(path: Path) -> dict[str, Any]:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if payload.get("template_version") != ModelConfigurationTemplateService.TEMPLATE_VERSION:
            raise ValidationError("模型配置模板版本不兼容")
        if payload.get("contains_api_key") is not False or redact(payload) != payload:
            raise ValidationError("模板不能包含API Key")
        profiles = list(payload.get("profiles") or [])
        errors: list[str] = []
        for index, profile in enumerate(profiles, start=1):
            for key in ("profile_name", "provider_key", "provider_name", "api_base_url", "model_name"):
                if not str(profile.get(key) or "").strip():
                    errors.append(f"第{index}个模型缺少{key}")
        return {
            "template": payload, "profile_count": len(profiles), "errors": errors,
            "requires_api_key": True, "requires_confirmation": True, "saved": False,
        }

    def confirm_import(self, preview: Mapping[str, Any], api_keys: Mapping[str, str]) -> dict[str, Any]:
        if preview.get("errors"):
            raise ValidationError("模型配置模板存在错误，不能导入")
        saved = []
        for profile in list(preview.get("template", {}).get("profiles") or []):
            provider_key = str(profile.get("provider_key") or "")
            api_key = str(api_keys.get(provider_key) or "")
            saved.append(self.repository.save_model_profile(profile, api_key=api_key))
        return {"saved": True, "saved_count": len(saved), "profiles": saved}


class DiagnosticPackageService:
    LEVELS = {"BASIC", "STANDARD", "PRIVATE_LOCAL"}

    def __init__(
        self, project_root: Path, environment_service: EnvironmentCheckService,
        analysis_repository=None, backup_locations: Sequence[Path] = (),
    ) -> None:
        self.project_root = Path(project_root).resolve()
        self.environment_service = environment_service
        self.analysis_repository = analysis_repository
        self.backup_locations = tuple(Path(path).resolve() for path in backup_locations)

    @staticmethod
    def _cancelled(cancel_check: Callable[[], bool] | None) -> None:
        if cancel_check and cancel_check():
            raise InterruptedError("用户已取消诊断包生成")

    @staticmethod
    def _emit(progress: Callable[[int, str], None] | None, value: int, text: str) -> None:
        if progress:
            progress(value, text)

    def _recent_logs(self, limit: int = 8) -> list[dict[str, Any]]:
        candidates: list[Path] = []
        for folder_name in ("logs", "artifacts"):
            folder = self.project_root / folder_name
            if folder.exists():
                candidates.extend(folder.rglob("*.log"))
                candidates.extend(folder.rglob("*.txt"))
        candidates = sorted(
            (path for path in candidates if path.is_file()),
            key=lambda path: path.stat().st_mtime, reverse=True,
        )[:limit]
        result = []
        for path in candidates:
            try:
                text = path.read_text(encoding="utf-8", errors="replace")[-12000:]
            except OSError as exc:
                text = f"无法读取：{exc}"
            result.append({"path": str(path), "tail": redact(text)})
        return result

    def generate(
        self, output_path: Path, *, level: str = "STANDARD",
        progress: Callable[[int, str], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
        private_summary: Mapping[str, Any] | None = None,
    ) -> Path:
        normalized = str(level).upper()
        if normalized not in self.LEVELS:
            raise ValidationError("诊断包级别不合法")
        output_path = Path(output_path).resolve()
        self._cancelled(cancel_check)
        self._emit(progress, 10, "正在检查运行环境")
        environment = self.environment_service.run()
        self._cancelled(cancel_check)
        self._emit(progress, 35, "正在汇总模型和数据库状态")
        model_summary: list[dict[str, Any]] = []
        model_usage: list[dict[str, Any]] = []
        database_counts: dict[str, int] = {}
        if self.analysis_repository is not None:
            model_summary = self.analysis_repository.list_model_profiles()
            model_usage = self.analysis_repository.list_model_usage(limit=20)
            database_counts = self.analysis_repository.database_counts()
        payload: dict[str, Any] = {
            "package_version": "V9.1_DIAGNOSTIC_PACKAGE_V1",
            "level": normalized,
            "generated_at": _utc_now(),
            "environment": environment,
            "model_summary": model_summary,
            "recent_model_usage": model_usage,
            "analysis_database_counts": database_counts,
            "backup_locations": [str(path) for path in self.backup_locations if path.exists()],
            "recent_logs": self._recent_logs(3 if normalized == "BASIC" else 8),
            "reproduction_template": {
                "problem": "", "steps": [], "expected": "", "actual": "",
                "occurred_at": "", "screenshot_names": [],
            },
            "contains_database_files": False,
            "contains_plaintext_api_key": False,
        }
        if normalized == "BASIC":
            payload.pop("recent_model_usage", None)
            payload.pop("analysis_database_counts", None)
        if normalized == "PRIVATE_LOCAL":
            payload["private_summary"] = dict(private_summary or {})
        payload = redact(payload)
        self._cancelled(cancel_check)
        self._emit(progress, 65, "正在执行脱敏检查")
        serialized = json.dumps(payload, ensure_ascii=False, indent=2)
        # A second text pass catches secrets embedded inside a log line after
        # the surrounding JSON has been serialized.  The following idempotency
        # check is the release gate: no still-redactable token may remain.
        serialized = str(redact(serialized))
        if redact(serialized) != serialized:
            raise ValidationError("诊断包脱敏失败，已停止生成")
        self._cancelled(cancel_check)
        self._emit(progress, 85, "正在生成诊断压缩包")
        with tempfile.TemporaryDirectory(prefix="mh-v91-diag-") as temp_name:
            root = Path(temp_name)
            report_path = root / "diagnostic_report.json"
            report_path.write_text(serialized, encoding="utf-8")
            readme = (
                "梦幻账号成长投资助手 V9.1 维护诊断包\n"
                f"级别：{normalized}\n"
                "本包已脱敏，不含API Key明文，不含正式数据库副本。\n"
            )
            (root / "README.txt").write_text(readme, encoding="utf-8")
            manifest = {
                "files": {
                    "diagnostic_report.json": hashlib.sha256(report_path.read_bytes()).hexdigest(),
                    "README.txt": hashlib.sha256((root / "README.txt").read_bytes()).hexdigest(),
                }
            }
            (root / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for file_path in sorted(root.iterdir()):
                    archive.write(file_path, file_path.name)
        self._emit(progress, 100, "诊断包生成完成")
        return output_path
