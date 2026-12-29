from __future__ import annotations

import csv
import hashlib
import os
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Sequence


DEFAULT_SCAN_ROOT = Path(r"E:\开发者\梦幻西游")
DEFAULT_EXCLUDED_DIRECTORY_NAMES = frozenset({"梦幻西游资料清洗器", "清洗结果"})

CATEGORY_BY_EXTENSION = {
    ".pdf": "PDF",
    ".doc": "WORD",
    ".docx": "WORD",
    ".txt": "TEXT",
    ".md": "TEXT",
    ".xls": "EXCEL",
    ".xlsx": "EXCEL",
    ".png": "IMAGE",
    ".jpg": "IMAGE",
    ".jpeg": "IMAGE",
    ".webp": "IMAGE",
    ".bmp": "IMAGE",
    ".tif": "IMAGE",
    ".tiff": "IMAGE",
}

INDEX_FIELDS = (
    "file_id",
    "relative_path",
    "file_name",
    "extension",
    "category",
    "size_bytes",
    "modified_time",
    "status",
)


@dataclass(frozen=True, slots=True)
class FileRecord:
    file_id: str
    relative_path: str
    file_name: str
    extension: str
    category: str
    size_bytes: int | None
    modified_time: str
    status: str


def normalize_relative_path(relative_path: Path) -> str:
    """Return a Windows-independent relative path representation for IDs/indexes."""
    return relative_path.as_posix()


def generate_file_id(relative_path: Path) -> str:
    """Generate a stable ID from the case-insensitive normalized relative path."""
    normalized = normalize_relative_path(relative_path).casefold()
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16].upper()
    return f"DOC-{digest}"


def classify_file(path: Path) -> str:
    return CATEGORY_BY_EXTENSION.get(path.suffix.casefold(), "UNSUPPORTED")


def _is_same_or_child(path: Path, directory: Path) -> bool:
    try:
        path.relative_to(directory)
        return True
    except ValueError:
        return False


def _format_modified_time(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).astimezone().isoformat(timespec="seconds")


def scan_files(
    root: Path,
    *,
    excluded_directory_names: Iterable[str] = DEFAULT_EXCLUDED_DIRECTORY_NAMES,
    extra_excluded_directories: Iterable[Path] = (),
) -> list[FileRecord]:
    """Scan *root* without changing source files and return deterministic records."""
    root = root.resolve()
    if not root.exists():
        raise ValueError(f"扫描目录不存在：{root}")
    if not root.is_dir():
        raise ValueError(f"扫描路径不是目录：{root}")

    excluded_names = {name.casefold() for name in excluded_directory_names}
    excluded_paths = [path.resolve() for path in extra_excluded_directories]
    records: list[FileRecord] = []

    for current_dir, directory_names, file_names in os.walk(root, topdown=True):
        current_path = Path(current_dir).resolve()

        kept_directories: list[str] = []
        for name in directory_names:
            candidate = (current_path / name).resolve()
            excluded_by_name = name.casefold() in excluded_names
            excluded_by_path = any(_is_same_or_child(candidate, path) for path in excluded_paths)
            if not excluded_by_name and not excluded_by_path:
                kept_directories.append(name)
        directory_names[:] = sorted(kept_directories, key=str.casefold)

        for file_name in sorted(file_names, key=str.casefold):
            if file_name.startswith("~$"):
                continue

            file_path = current_path / file_name
            relative_path = file_path.relative_to(root)
            relative_text = normalize_relative_path(relative_path)

            try:
                stat = file_path.stat()
                size_bytes: int | None = stat.st_size
                modified_time = _format_modified_time(stat.st_mtime)
                status = "INDEXED"
            except OSError:
                size_bytes = None
                modified_time = ""
                status = "STAT_FAILED"

            records.append(
                FileRecord(
                    file_id=generate_file_id(relative_path),
                    relative_path=relative_text,
                    file_name=file_name,
                    extension=file_path.suffix.casefold(),
                    category=classify_file(file_path),
                    size_bytes=size_bytes,
                    modified_time=modified_time,
                    status=status,
                )
            )

    records.sort(key=lambda record: record.relative_path.casefold())
    ids = [record.file_id for record in records]
    if len(ids) != len(set(ids)):
        raise RuntimeError("检测到文件编号冲突，索引未写入")
    return records


def write_index_csv(records: Sequence[FileRecord], output_path: Path) -> None:
    """Write the index atomically as UTF-8 with BOM for Windows Excel."""
    output_path = output_path.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")

    try:
        with temporary_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=INDEX_FIELDS)
            writer.writeheader()
            for record in records:
                writer.writerow(asdict(record))
        os.replace(temporary_path, output_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()

