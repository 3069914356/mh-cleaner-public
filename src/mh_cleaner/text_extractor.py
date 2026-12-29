from __future__ import annotations

import csv
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence

from charset_normalizer import from_bytes

from .markdown_parser import parse_markdown
from .scanner import FileRecord


SUPPORTED_TEXT_EXTENSIONS = frozenset({".txt", ".md"})
REPORT_FIELDS = (
    "file_id",
    "relative_path",
    "source_extension",
    "source_encoding",
    "output_path",
    "content_chars",
    "status",
    "error",
)


@dataclass(frozen=True, slots=True)
class TextExtractionResult:
    file_id: str
    relative_path: str
    source_extension: str
    source_encoding: str
    output_path: str
    content_chars: int
    status: str
    error: str


def _decode_text(data: bytes) -> tuple[str, str]:
    if not data:
        return "", "empty"

    bom_candidates = (
        (b"\xef\xbb\xbf", "utf-8-sig"),
        (b"\xff\xfe\x00\x00", "utf-32"),
        (b"\x00\x00\xfe\xff", "utf-32"),
        (b"\xff\xfe", "utf-16"),
        (b"\xfe\xff", "utf-16"),
    )
    for bom, encoding in bom_candidates:
        if data.startswith(bom):
            return data.decode(encoding), encoding

    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass

    # Short Chinese GBK/GB18030 files are sometimes misidentified as Korean
    # encodings by statistical detectors. This corpus is Chinese-first, so a
    # strict GB18030 decode is the preferred legacy Windows fallback.
    try:
        return data.decode("gb18030"), "gb18030"
    except UnicodeDecodeError:
        pass

    match = from_bytes(data).best()
    if match is None or match.encoding is None:
        raise UnicodeError("无法可靠识别文本编码")
    return str(match), match.encoding.lower()


def _normalize_text(text: str) -> str:
    text = text.lstrip("\ufeff").replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def _build_output(root: Path, record: FileRecord, encoding: str, content: str) -> str:
    absolute_source_path = _safe_source_path(root, record.relative_path)
    header = (
        "【来源信息】\n"
        f"document_id：{record.file_id}\n"
        f"原始文件路径：{absolute_source_path}\n"
        f"文件类型：{record.extension.lstrip('.').upper()}\n"
        f"修改时间：{record.modified_time}\n"
        f"来源信息：本地资料目录；相对路径={record.relative_path}\n"
        f"原始编码：{encoding}\n"
        "【正文】\n"
    )
    return header + content + ("\n" if content else "")


def _safe_source_path(root: Path, relative_path: str) -> Path:
    root = root.resolve()
    source = (root / Path(relative_path)).resolve()
    try:
        source.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"来源路径超出扫描目录：{relative_path}") from exc
    return source


def extract_text_record(root: Path, record: FileRecord, output_dir: Path) -> TextExtractionResult:
    output_path = output_dir.resolve() / f"{record.file_id}.txt"
    source_path = _safe_source_path(root, record.relative_path)

    if record.extension.casefold() not in SUPPORTED_TEXT_EXTENSIONS:
        return TextExtractionResult(
            record.file_id,
            record.relative_path,
            record.extension,
            "",
            output_path.as_posix(),
            0,
            "FAILED",
            "不是 TXT/Markdown 文件",
        )

    try:
        raw = source_path.read_bytes()
        decoded, encoding = _decode_text(raw)
        content = (
            parse_markdown(decoded).content
            if record.extension.casefold() == ".md"
            else _normalize_text(decoded)
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
        try:
            temporary_path.write_text(_build_output(root, record, encoding, content), encoding="utf-8", newline="\n")
            os.replace(temporary_path, output_path)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()
        return TextExtractionResult(
            record.file_id,
            record.relative_path,
            record.extension,
            encoding,
            output_path.as_posix(),
            len(content),
            "EMPTY" if not content else "SUCCESS",
            "",
        )
    except (OSError, UnicodeError, ValueError) as exc:
        return TextExtractionResult(
            record.file_id,
            record.relative_path,
            record.extension,
            "",
            output_path.as_posix(),
            0,
            "FAILED",
            str(exc),
        )


def extract_text_records(
    root: Path,
    records: Sequence[FileRecord],
    output_dir: Path,
) -> list[TextExtractionResult]:
    return [extract_text_record(root, record, output_dir) for record in records]


def write_extraction_report(results: Sequence[TextExtractionResult], report_path: Path) -> None:
    report_path = report_path.resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = report_path.with_suffix(report_path.suffix + ".tmp")
    try:
        with temporary_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=REPORT_FIELDS)
            writer.writeheader()
            for result in results:
                writer.writerow(asdict(result))
        os.replace(temporary_path, report_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
