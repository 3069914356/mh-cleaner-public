from __future__ import annotations

import os
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from .data_environment import DATABASE_FILENAMES


APP_DIR_NAME = "梦幻账号成长投资助手"


def is_frozen_app() -> bool:
    return bool(getattr(sys, "frozen", False))


def executable_root() -> Path:
    if is_frozen_app():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def user_app_root() -> Path:
    configured = str(os.environ.get("MH_ASSISTANT_DATA_ROOT") or "").strip()
    if configured:
        configured_path = Path(configured).expanduser().resolve()
        # The override is the data root itself.  Keep sibling runtime folders
        # beside it so isolated installer tests never touch a real profile.
        return configured_path.parent if configured_path.name.casefold() == "data" else configured_path
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return (local / APP_DIR_NAME).resolve()


def runtime_data_root(project_root: Path) -> Path:
    configured = str(os.environ.get("MH_ASSISTANT_DATA_ROOT") or "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    if is_frozen_app():
        return user_app_root() / "data"
    return Path(project_root).resolve() / "data"


def bundled_seed_root() -> Path:
    return executable_root() / "seed_data" / "production"


def default_import_root(project_root: Path) -> Path:
    configured = str(os.environ.get("MH_ASSISTANT_WATCH_ROOT") or "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    if not is_frozen_app():
        return Path(project_root).resolve().parent / "威海卫"
    return Path.home() / "Documents" / APP_DIR_NAME / "导入资料"


def default_knowledge_text_root(project_root: Path) -> Path:
    if not is_frozen_app():
        return Path(project_root).resolve().parent / "清洗结果" / "knowledge" / "text"
    return user_app_root() / "knowledge" / "text"


def ensure_installed_layout(data_root: Path) -> dict[str, object]:
    """Create writable user folders and seed only missing databases.

    Program upgrades can replace the bundled ``seed_data`` directory, but the
    user's current database files are never overwritten.  SQLite's online
    backup API is used so copied databases are transactionally consistent.
    """

    root = user_app_root() if is_frozen_app() else Path(data_root).resolve().parent
    for directory in (
        Path(data_root),
        Path(data_root) / "production",
        Path(data_root) / "test",
        Path(data_root) / "backups",
        root / "config",
        root / "cache",
        root / "logs",
        root / "knowledge" / "text",
    ):
        directory.mkdir(parents=True, exist_ok=True)

    seeded: list[str] = []
    skipped: list[str] = []
    seed_root = bundled_seed_root()
    production_root = Path(data_root) / "production"
    if is_frozen_app() and seed_root.is_dir():
        for file_name in DATABASE_FILENAMES.values():
            source = seed_root / file_name
            destination = production_root / file_name
            if destination.exists():
                skipped.append(file_name)
                continue
            if not source.is_file():
                continue
            try:
                with closing(sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)) as src:
                    with closing(sqlite3.connect(destination)) as dst:
                        src.backup(dst)
            except sqlite3.DatabaseError:
                destination.unlink(missing_ok=True)
                shutil.copy2(source, destination)
            seeded.append(file_name)
        reference_seed = seed_root / "reference_libraries"
        if reference_seed.is_dir():
            for source in sorted(path for path in reference_seed.rglob("*") if path.is_file()):
                relative = source.relative_to(seed_root)
                destination = production_root / relative
                item_name = relative.as_posix()
                if destination.exists():
                    skipped.append(item_name)
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
                seeded.append(item_name)
    return {
        "data_root": str(Path(data_root).resolve()),
        "seed_root": str(seed_root),
        "seeded": seeded,
        "preserved": skipped,
    }
