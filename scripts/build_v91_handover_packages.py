from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
CODE_ROOT = ROOT / "backup" / "ai_handover" / f"{STAMP}-V9.1-ai-code-handover"
PRIVATE_ROOT = ROOT / "backup" / "private_recovery" / f"{STAMP}-V9.1-private-recovery"
PRODUCTION = ROOT / "data" / "production"
DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
)
FORBIDDEN_CODE_SUFFIXES = {".sqlite3", ".db", ".pem", ".key", ".pfx"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def copy_sqlite(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{source.resolve().as_posix()}?mode=ro", uri=True) as src:
        with sqlite3.connect(target) as dst:
            src.backup(dst)


def safe_copy_file(source: Path, target: Path, *, code_package: bool) -> None:
    if code_package and source.suffix.casefold() in FORBIDDEN_CODE_SUFFIXES:
        return
    if source.name.casefold() in {".env", "credentials.json", "secrets.json"}:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def copy_tree(source: Path, target: Path, *, code_package: bool) -> None:
    if not source.exists():
        return
    for path in source.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        blocked_parts = {"__pycache__", ".git", ".venv", "release", "data", "backup", "backups"}
        if code_package and any(part in blocked_parts for part in relative.parts):
            continue
        if path.suffix.casefold() in {".pyc", ".log", ".tmp"}:
            continue
        safe_copy_file(path, target / relative, code_package=code_package)


def write_manifest(root: Path, *, package_type: str) -> None:
    files: dict[str, dict[str, object]] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name in {"manifest.json", "sha256sum.txt"}:
            continue
        relative = path.relative_to(root).as_posix()
        files[relative] = {"sha256": sha256(path), "bytes": path.stat().st_size}
    manifest = {
        "package_type": package_type,
        "version": "V9.1",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "private_local_only": package_type == "PRIVATE_RECOVERY",
        "contains_plaintext_api_key": False,
        "files": files,
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = [f"{item['sha256']}  {name}" for name, item in files.items()]
    (root / "sha256sum.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def zip_package(root: Path) -> Path:
    # 目录名包含版本号中的点，Path.with_suffix()会误把“.1-...”当作扩展名截断。
    output = root.parent / f"{root.name}.zip"
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=7) as archive:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(root.parent))
    return output


def build_code_package() -> tuple[Path, Path]:
    CODE_ROOT.mkdir(parents=True, exist_ok=False)
    for folder in ("src", "tests", "scripts", "tools", "docs", "templates", "assets"):
        copy_tree(ROOT / folder, CODE_ROOT / folder, code_package=True)
    for name in (
        "AGENTS.md", "PROJECT_GOVERNANCE.md", "PROJECT_STATE.json", "PROJECT_MAP.md",
        "CHANGELOG.md", "BACKUP_GUIDE.md", "README.md", "pyproject.toml",
        "build_windows_release.ps1", "run_account_manager.py", "start_account_manager.cmd",
    ):
        safe_copy_file(ROOT / name, CODE_ROOT / name, code_package=True)
    safe_copy_file(
        ROOT / "installer" / "assistant_setup.iss",
        CODE_ROOT / "installer" / "assistant_setup.iss",
        code_package=True,
    )
    sample = {
        "sample_type": "SANITIZED_STRUCTURE_ONLY",
        "business_counts": {"accounts": 7, "snapshots": 94, "assets": 50, "investments": 8},
        "notice": "仅保留结构与数量示例；不包含用户账号、资产、聊天、密钥或正式数据库。",
    }
    sample_path = CODE_ROOT / "sample_data" / "sanitized_structure.json"
    sample_path.parent.mkdir(parents=True, exist_ok=True)
    sample_path.write_text(json.dumps(sample, ensure_ascii=False, indent=2), encoding="utf-8")
    (CODE_ROOT / "README.md").write_text(
        "# V9.1 AI代码接管包\n\n从 `docs/ai_handover/AI_HANDOVER_START_HERE.md` 开始。"
        "本包不含正式数据库、API Key、Cookie、浏览器状态或用户聊天。\n",
        encoding="utf-8",
    )
    write_manifest(CODE_ROOT, package_type="AI_CODE_HANDOVER")
    return CODE_ROOT, zip_package(CODE_ROOT)


def build_private_package() -> tuple[Path, Path]:
    PRIVATE_ROOT.mkdir(parents=True, exist_ok=False)
    # 私有恢复包仍保留可维护源码，但明确只供本机恢复，不可公开上传。
    for folder in ("src", "tests", "scripts", "tools", "docs", "templates", "assets", "installer"):
        copy_tree(ROOT / folder, PRIVATE_ROOT / "project" / folder, code_package=False)
    for name in (
        "AGENTS.md", "PROJECT_GOVERNANCE.md", "PROJECT_STATE.json", "PROJECT_MAP.md",
        "CHANGELOG.md", "BACKUP_GUIDE.md", "README.md", "pyproject.toml",
        "build_windows_release.ps1", "run_account_manager.py", "start_account_manager.cmd",
    ):
        safe_copy_file(ROOT / name, PRIVATE_ROOT / "project" / name, code_package=False)
    for filename in DATABASE_NAMES:
        source = PRODUCTION / filename
        if not source.is_file():
            raise FileNotFoundError(source)
        copy_sqlite(source, PRIVATE_ROOT / "data" / "production" / filename)
    for folder in (ROOT / "release" / "installer", ROOT / "release" / "梦幻账号成长投资助手"):
        copy_tree(folder, PRIVATE_ROOT / "release" / folder.name, code_package=False)
    desktop_reports = {
        *Path.home().joinpath("Desktop").glob("梦幻账号成长投资助手_V9.1*.docx"),
        *Path.home().joinpath("Desktop").glob("V9.1*.docx"),
    }
    for report in sorted(desktop_reports, key=lambda item: item.name.casefold()):
        safe_copy_file(report, PRIVATE_ROOT / "reports" / report.name, code_package=False)
    model_template = ROOT / "artifacts" / "v91" / "acceptance" / "model_configuration_template.json"
    if model_template.is_file():
        safe_copy_file(model_template, PRIVATE_ROOT / "config" / model_template.name, code_package=False)
    (PRIVATE_ROOT / "README.md").write_text(
        "# V9.1 本机私有恢复包\n\n仅供用户本人离线恢复；禁止上传网盘、代码托管、公共AI或第三方。"
        "正式恢复前先核对manifest与SHA-256，再恢复到隔离目录并取得用户明确确认。\n",
        encoding="utf-8",
    )
    write_manifest(PRIVATE_ROOT, package_type="PRIVATE_RECOVERY")
    return PRIVATE_ROOT, zip_package(PRIVATE_ROOT)


def main() -> int:
    code_root, code_zip = build_code_package()
    private_root, private_zip = build_private_package()
    result = {
        "code_root": str(code_root), "code_zip": str(code_zip),
        "code_sha256": sha256(code_zip),
        "private_root": str(private_root), "private_zip": str(private_zip),
        "private_sha256": sha256(private_zip),
    }
    output = ROOT / "artifacts" / "v91" / "handover_packages.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
