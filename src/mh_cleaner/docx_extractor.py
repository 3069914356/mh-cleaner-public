from __future__ import annotations

import csv
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterator, Sequence

from docx import Document
from docx.document import Document as DocumentObject
from docx.oxml.ns import qn
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

from .scanner import FileRecord


REPORT_FIELDS = (
    "file_id",
    "relative_path",
    "source_extension",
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
class DocxExtractionResult:
    file_id: str
    relative_path: str
    source_extension: str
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


def _iter_body_blocks(document: DocumentObject) -> Iterator[Paragraph | Table]:
    body = document.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def _normalize_paragraph(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def _cell_text(cell: _Cell) -> str:
    paragraphs = [_normalize_paragraph(paragraph.text) for paragraph in cell.paragraphs]
    paragraphs = [text for text in paragraphs if text]
    return " / ".join(paragraphs)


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


def _build_source_header(root: Path, record: FileRecord, result: DocxExtractionResult) -> str:
    absolute_source_path = _safe_source_path(root, record.relative_path)
    return (
        "【来源信息】\n"
        f"document_id：{record.file_id}\n"
        f"原始文件路径：{absolute_source_path}\n"
        "文件类型：DOCX\n"
        f"修改时间：{record.modified_time}\n"
        f"来源信息：本地资料目录；相对路径={record.relative_path}\n"
        f"正文段落数：{result.paragraph_count}\n"
        f"表格数：{result.table_count}\n"
        f"表格行数：{result.table_row_count}\n"
        f"表格单元格数：{result.table_cell_count}\n"
        f"已忽略图片关系数：{result.ignored_image_objects}\n"
        f"已忽略图形对象数：{result.ignored_graphic_objects}\n"
        "【正文与表格】\n"
    )


def _safe_source_path(root: Path, relative_path: str) -> Path:
    root = root.resolve()
    source = (root / Path(relative_path)).resolve()
    try:
        source.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"来源路径超出扫描目录：{relative_path}") from exc
    return source


def extract_docx_record(root: Path, record: FileRecord, output_dir: Path) -> DocxExtractionResult:
    output_path = output_dir.resolve() / f"{record.file_id}.txt"
    source_path = _safe_source_path(root, record.relative_path)

    if record.extension.casefold() != ".docx":
        return DocxExtractionResult(
            record.file_id, record.relative_path, record.extension, output_path.as_posix(),
            0, 0, 0, 0, 0, 0, 0, "FAILED", "不是 DOCX 文件",
        )

    try:
        document = Document(source_path)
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
        status = "SUCCESS" if content else "EMPTY"
        result = DocxExtractionResult(
            record.file_id,
            record.relative_path,
            record.extension,
            output_path.as_posix(),
            paragraph_count,
            table_count,
            table_row_count,
            table_cell_count,
            image_objects,
            drawing_objects,
            len(content),
            status,
            "",
        )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
        try:
            rendered = _build_source_header(root, record, result) + content + ("\n" if content else "")
            temporary_path.write_text(rendered, encoding="utf-8", newline="\n")
            os.replace(temporary_path, output_path)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()
        return result
    except (OSError, ValueError, KeyError) as exc:
        return DocxExtractionResult(
            record.file_id, record.relative_path, record.extension, output_path.as_posix(),
            0, 0, 0, 0, 0, 0, 0, "FAILED", str(exc),
        )


def extract_docx_records(
    root: Path,
    records: Sequence[FileRecord],
    output_dir: Path,
) -> list[DocxExtractionResult]:
    return [extract_docx_record(root, record, output_dir) for record in records]


def write_docx_report(results: Sequence[DocxExtractionResult], report_path: Path) -> None:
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
