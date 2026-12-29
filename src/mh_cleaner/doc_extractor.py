from __future__ import annotations

import csv
import os
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterator, Sequence

from docx import Document
from docx.document import Document as DocumentObject
from docx.oxml.ns import qn
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

from .scanner import FileRecord


SUPPORTED_DOC_EXTENSIONS = frozenset({".doc"})
LIBREOFFICE_ENVIRONMENT_VARIABLE = "MH_CLEANER_LIBREOFFICE"
REPORT_FIELDS = (
    "file_id",
    "relative_path",
    "source_extension",
    "libreoffice_version",
    "output_path",
    "paragraph_count",
    "table_count",
    "table_row_count",
    "table_cell_count",
    "ignored_image_objects",
    "ignored_graphic_objects",
    "content_chars",
    "status",
    "error",
)


@dataclass(frozen=True, slots=True)
class DocExtractionResult:
    file_id: str
    relative_path: str
    source_extension: str
    libreoffice_version: str
    output_path: str
    paragraph_count: int
    table_count: int
    table_row_count: int
    table_cell_count: int
    ignored_image_objects: int
    ignored_graphic_objects: int
    content_chars: int
    status: str
    error: str


def _safe_source_path(root: Path, relative_path: str) -> Path:
    root = root.resolve()
    source = (root / Path(relative_path)).resolve()
    try:
        source.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"来源路径超出扫描目录：{relative_path}") from exc
    return source


def _iter_body_blocks(document: DocumentObject) -> Iterator[Paragraph | Table]:
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def _normalize_paragraph(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def _cell_text(cell: _Cell) -> str:
    paragraphs = [_normalize_paragraph(paragraph.text) for paragraph in cell.paragraphs]
    return " / ".join(text for text in paragraphs if text)


def _table_text(table: Table, table_number: int) -> tuple[str, int, int]:
    lines = [f"【表格 {table_number}】"]
    row_count = 0
    cell_count = 0
    for row_number, row in enumerate(table.rows, start=1):
        cells = [_cell_text(cell) for cell in row.cells]
        lines.append(f"第{row_number}行：" + " | ".join(cells))
        row_count += 1
        cell_count += len(cells)
    return "\n".join(lines), row_count, cell_count


def find_libreoffice(explicit_path: Path | None = None) -> Path:
    candidates: list[Path] = []
    if explicit_path is not None:
        candidates.append(explicit_path)

    configured = os.environ.get(LIBREOFFICE_ENVIRONMENT_VARIABLE)
    if configured:
        candidates.append(Path(configured))

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        local_program = Path(local_app_data) / "Programs" / "LibreOfficeHeadless" / "program"
        candidates.extend((local_program / "soffice.com", local_program / "soffice.exe"))

    for environment_name in ("ProgramFiles", "ProgramFiles(x86)"):
        program_files = os.environ.get(environment_name)
        if program_files:
            program = Path(program_files) / "LibreOffice" / "program"
            candidates.extend((program / "soffice.com", program / "soffice.exe"))

    for command_name in ("soffice.com", "soffice.exe", "soffice"):
        command = shutil.which(command_name)
        if command:
            candidates.append(Path(command))

    for candidate in candidates:
        resolved = candidate.expanduser().resolve()
        if resolved.is_file():
            return resolved
    raise ValueError(
        "未找到 LibreOffice 无界面转换程序；可通过 --libreoffice 或 "
        f"{LIBREOFFICE_ENVIRONMENT_VARIABLE} 指定 soffice.com/soffice.exe"
    )


def _subprocess_creation_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _libreoffice_version(libreoffice_path: Path) -> str:
    completed = subprocess.run(
        [str(libreoffice_path), "--headless", "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
        creationflags=_subprocess_creation_flags(),
    )
    version = (completed.stdout or completed.stderr).strip()
    return version or libreoffice_path.name


def _convert_doc_to_docx(
    libreoffice_path: Path,
    source_path: Path,
    converted_dir: Path,
    profile_dir: Path,
    timeout_seconds: int,
) -> Path:
    converted_dir.mkdir(parents=True, exist_ok=True)
    profile_dir.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            str(libreoffice_path),
            "--headless",
            "--nologo",
            "--nodefault",
            "--nolockcheck",
            "--norestore",
            f"-env:UserInstallation={profile_dir.resolve().as_uri()}",
            "--convert-to",
            "docx:Office Open XML Text",
            "--outdir",
            str(converted_dir),
            str(source_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
        check=False,
        creationflags=_subprocess_creation_flags(),
    )
    converted_path = converted_dir / f"{source_path.stem}.docx"
    if completed.returncode != 0 or not converted_path.exists():
        detail = (completed.stderr or completed.stdout).strip()
        raise RuntimeError(
            f"LibreOffice 转换失败（退出码 {completed.returncode}）"
            + (f"：{detail}" if detail else "")
        )
    return converted_path


def _build_source_header(
    root: Path,
    record: FileRecord,
    result: DocExtractionResult,
) -> str:
    absolute_source_path = _safe_source_path(root, record.relative_path)
    return (
        "【来源信息】\n"
        f"document_id：{record.file_id}\n"
        f"原始文件路径：{absolute_source_path}\n"
        "文件类型：DOC\n"
        f"修改时间：{record.modified_time}\n"
        f"来源信息：本地资料目录；相对路径={record.relative_path}\n"
        f"文件名：{record.file_name}\n"
        f"转换工具：{result.libreoffice_version}\n"
        f"正文段落数：{result.paragraph_count}\n"
        f"表格数：{result.table_count}\n"
        f"表格行数：{result.table_row_count}\n"
        f"表格单元格数：{result.table_cell_count}\n"
        f"已忽略图片对象数：{result.ignored_image_objects}\n"
        f"已忽略图形对象数：{result.ignored_graphic_objects}\n"
        "【正文】\n"
    )


def _failed_result(
    record: FileRecord,
    output_path: Path,
    libreoffice_version: str,
    error: str,
) -> DocExtractionResult:
    return DocExtractionResult(
        record.file_id,
        record.relative_path,
        record.extension,
        libreoffice_version,
        output_path.as_posix(),
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        "FAILED",
        error,
    )


def _write_output(
    root: Path,
    record: FileRecord,
    result: DocExtractionResult,
    content: str,
    output_path: Path,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
    try:
        rendered = _build_source_header(root, record, result) + content + ("\n" if content else "")
        temporary_path.write_text(rendered, encoding="utf-8", newline="\n")
        os.replace(temporary_path, output_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _extract_converted_docx(
    root: Path,
    record: FileRecord,
    converted_path: Path,
    output_path: Path,
    libreoffice_version: str,
) -> DocExtractionResult:
    document = Document(converted_path)
    image_objects = sum(
        relationship.reltype.endswith("/image")
        for relationship in document.part.rels.values()
    )
    drawing_objects = len(document.element.body.xpath(".//w:drawing"))
    drawing_objects += len(document.element.body.xpath(".//w:pict"))

    blocks: list[str] = []
    paragraph_count = 0
    table_count = 0
    table_row_count = 0
    table_cell_count = 0
    for block in _iter_body_blocks(document):
        if isinstance(block, Paragraph):
            text = _normalize_paragraph(block.text)
            if text:
                blocks.append(text)
                paragraph_count += 1
        else:
            table_count += 1
            text, rows, cells = _table_text(block, table_count)
            blocks.append(text)
            table_row_count += rows
            table_cell_count += cells

    content = "\n\n".join(blocks).strip()
    result = DocExtractionResult(
        record.file_id,
        record.relative_path,
        record.extension,
        libreoffice_version,
        output_path.as_posix(),
        paragraph_count,
        table_count,
        table_row_count,
        table_cell_count,
        image_objects,
        drawing_objects,
        len(content),
        "SUCCESS" if content else "EMPTY",
        "",
    )
    _write_output(root, record, result, content, output_path)
    return result


def _extract_doc_record(
    root: Path,
    record: FileRecord,
    output_dir: Path,
    libreoffice_path: Path,
    libreoffice_version: str,
    working_dir: Path,
    timeout_seconds: int,
) -> DocExtractionResult:
    output_path = output_dir.resolve() / f"{record.file_id}.txt"
    if record.extension.casefold() not in SUPPORTED_DOC_EXTENSIONS:
        return _failed_result(record, output_path, libreoffice_version, "不是 DOC 文件")

    input_dir = working_dir / record.file_id / "input"
    converted_dir = working_dir / record.file_id / "converted"
    profile_dir = working_dir / "libreoffice-profile"
    input_dir.mkdir(parents=True, exist_ok=True)
    copied_source = input_dir / f"{record.file_id}.doc"
    try:
        shutil.copy2(_safe_source_path(root, record.relative_path), copied_source)
        converted_path = _convert_doc_to_docx(
            libreoffice_path,
            copied_source,
            converted_dir,
            profile_dir,
            timeout_seconds,
        )
        return _extract_converted_docx(
            root,
            record,
            converted_path,
            output_path,
            libreoffice_version,
        )
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as exc:
        return _failed_result(record, output_path, libreoffice_version, str(exc))


def extract_doc_records(
    root: Path,
    records: Sequence[FileRecord],
    output_dir: Path,
    *,
    libreoffice_path: Path | None = None,
    timeout_seconds: int = 120,
) -> list[DocExtractionResult]:
    if not records:
        return []
    resolved_libreoffice = find_libreoffice(libreoffice_path)
    version = _libreoffice_version(resolved_libreoffice)
    with tempfile.TemporaryDirectory(prefix="mh_doc_extract_") as temp_dir:
        working_dir = Path(temp_dir)
        return [
            _extract_doc_record(
                root,
                record,
                output_dir,
                resolved_libreoffice,
                version,
                working_dir,
                timeout_seconds,
            )
            for record in records
        ]


def write_doc_report(results: Sequence[DocExtractionResult], report_path: Path) -> None:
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
