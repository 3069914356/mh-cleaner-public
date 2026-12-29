from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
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
SOURCE_DIRECTORIES = ("src", "tests", "scripts", "tools", "installer", "assets")
TOP_LEVEL_SUFFIXES = {".py", ".ps1", ".cmd", ".json", ".md", ".txt", ".toml"}
EXCLUDED_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sqlite_integrity(path: Path) -> str:
    with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)) as connection:
        connection.execute("PRAGMA query_only=ON")
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def validate_label(value: str) -> str:
    label = str(value or "").strip()
    if not label or any(char in label for char in '<>:"/\\|?*') or label in {".", ".."}:
        raise ValueError("备份标签不能为空，也不能包含路径或Windows保留字符")
    return label


def validate_database_backup(path: Path) -> Path:
    resolved = path.resolve()
    backup_root = (ROOT / "data" / "backups" / "production").resolve()
    production_root = (ROOT / "data" / "production").resolve()
    if resolved == production_root or production_root in resolved.parents:
        raise ValueError("项目版本快照必须读取已生成的备份，不能直接读取正式生产目录")
    if backup_root not in resolved.parents:
        raise ValueError("数据库来源必须位于 data/backups/production 下")
    missing = [name for name in DATABASE_NAMES if not (resolved / name).is_file()]
    if missing:
        raise ValueError("数据库备份不完整，缺少：" + "、".join(missing))
    return resolved


def source_files() -> list[Path]:
    files: list[Path] = []
    for directory in SOURCE_DIRECTORIES:
        root = ROOT / directory
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or any(part in EXCLUDED_PARTS for part in path.parts):
                continue
            files.append(path)
    for path in ROOT.iterdir():
        if path.is_file() and path.suffix.casefold() in TOP_LEVEL_SUFFIXES:
            files.append(path)
    return sorted(set(files), key=lambda item: item.relative_to(ROOT).as_posix().casefold())


def copy_with_record(source: Path, target: Path) -> dict[str, object]:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return {
        "source": str(source),
        "relative_path": target.name,
        "size_bytes": target.stat().st_size,
        "sha256": sha256(target),
    }


def create_backup(
    *, label: str, database_backup: Path, installer: Path, report: Path, timestamp: str | None = None
) -> Path:
    label = validate_label(label)
    database_backup = validate_database_backup(database_backup)
    installer = installer.resolve()
    report = report.resolve()
    if not installer.is_file():
        raise FileNotFoundError(f"安装包不存在：{installer}")
    if not report.is_file():
        raise FileNotFoundError(f"验收报告不存在：{report}")
    stamp = timestamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = (ROOT / "backup" / "project_versions" / f"{stamp}-{label}").resolve()
    if destination.exists():
        raise FileExistsError(f"项目版本快照已经存在：{destination}")
    destination.mkdir(parents=True)

    source_zip = destination / "source_bundle.zip"
    indexed_sources: list[dict[str, object]] = []
    with zipfile.ZipFile(source_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for source in source_files():
            relative = source.relative_to(ROOT).as_posix()
            archive.write(source, relative)
            indexed_sources.append(
                {"path": relative, "size_bytes": source.stat().st_size, "sha256": sha256(source)}
            )

    database_records = []
    database_destination = destination / "databases"
    for name in DATABASE_NAMES:
        source = database_backup / name
        target = database_destination / name
        record = copy_with_record(source, target)
        record["integrity"] = sqlite_integrity(target)
        database_records.append(record)

    installer_record = copy_with_record(installer, destination / "installer" / installer.name)
    report_record = copy_with_record(report, destination / "reports" / report.name)
    state_path = ROOT / "PROJECT_STATE.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
    manifest = {
        "schema": "mh_assistant_project_version_backup_v1",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "label": label,
        "project_root": str(ROOT),
        "project_state": state,
        "source_bundle": {
            "relative_path": source_zip.name,
            "file_count": len(indexed_sources),
            "size_bytes": source_zip.stat().st_size,
            "sha256": sha256(source_zip),
            "source_index": indexed_sources,
        },
        "database_source": str(database_backup),
        "databases": database_records,
        "installer": installer_record,
        "report": report_record,
        "restore_requires_user_confirmation": True,
    }
    (destination / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description="创建梦幻账号成长投资助手完整项目版本快照")
    parser.add_argument("--label", required=True)
    parser.add_argument("--database-backup", type=Path, required=True)
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--timestamp")
    args = parser.parse_args()
    destination = create_backup(
        label=args.label,
        database_backup=args.database_backup,
        installer=args.installer,
        report=args.report,
        timestamp=args.timestamp,
    )
    print(destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
