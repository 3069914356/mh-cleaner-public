from __future__ import annotations

import csv
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence

from pypdf import PdfReader

from .scanner import FileRecord


PDF_CLASS_TEXT = "有文字PDF"
PDF_CLASS_MIXED = "混合PDF"
PDF_CLASS_NO_TEXT = "无文字PDF"

REPORT_FIELDS = (
    "file_id",
    "relative_path",
    "source_extension",
    "output_path",
    "pdf_class",
    "page_count",
    "text_page_count",
    "no_text_page_count",
    "text_page_numbers",
    "no_text_page_numbers",
    "ignored_image_objects",
    "content_chars",
    "status",
    "error",
)

PENDING_OCR_FIELDS = (
    "file_id",
    "relative_path",
    "source_extension",
    "page_count",
    "no_text_page_numbers",
    "reason",
    "status",
)


@dataclass(frozen=True, slots=True)
class PdfExtractionResult:
    file_id: str
    relative_path: str
    source_extension: str
    output_path: str
    pdf_class: str
    page_count: int
    text_page_count: int
    no_text_page_count: int
    text_page_numbers: str
    no_text_page_numbers: str
    ignored_image_objects: int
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


def _normalize_page_text(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def _has_meaningful_text(text: str) -> bool:
    # 一个可见的中英文或数字字符即可证明该页存在可提取文字层。
    return re.search(r"[\u3400-\u9fffA-Za-z0-9]", text) is not None


def _page_image_count(page: object) -> int:
    try:
        return len(page.images)  # type: ignore[attr-defined]
    except Exception:
        # 图片统计只是审计信息，不应影响正文提取与分类。
        return 0


def _classify_pdf(page_has_text: Sequence[bool]) -> str:
    text_pages = sum(page_has_text)
    if page_has_text and text_pages == len(page_has_text):
        return PDF_CLASS_TEXT
    if text_pages:
        return PDF_CLASS_MIXED
    return PDF_CLASS_NO_TEXT


def _page_list(numbers: Sequence[int]) -> str:
    return "|".join(str(number) for number in numbers)


def _build_source_header(root: Path, record: FileRecord, result: PdfExtractionResult) -> str:
    absolute_source_path = _safe_source_path(root, record.relative_path)
    return (
        "【来源信息】\n"
        f"document_id：{record.file_id}\n"
        f"原始文件路径：{absolute_source_path}\n"
        "文件类型：PDF\n"
        f"修改时间：{record.modified_time}\n"
        f"来源信息：本地资料目录；相对路径={record.relative_path}\n"
        f"PDF分类：{result.pdf_class}\n"
        f"总页数：{result.page_count}\n"
        f"有文字页数：{result.text_page_count}\n"
        f"无文字页数：{result.no_text_page_count}\n"
        f"有文字页码：{result.text_page_numbers or '无'}\n"
        f"无文字页码：{result.no_text_page_numbers or '无'}\n"
        f"已忽略图片对象数：{result.ignored_image_objects}\n"
        "【页面文字】\n"
    )


def _render_pages(page_texts: Sequence[str], page_has_text: Sequence[bool]) -> str:
    blocks: list[str] = []
    for page_number, (text, has_text) in enumerate(zip(page_texts, page_has_text), start=1):
        if has_text:
            blocks.append(f"【第 {page_number} 页｜有文字】\n{text}")
        else:
            blocks.append(
                f"【第 {page_number} 页｜无可提取文字】\n"
                "[本页无可提取文字，未执行OCR]"
            )
    return "\n\n".join(blocks)


def extract_pdf_record(root: Path, record: FileRecord, output_dir: Path) -> PdfExtractionResult:
    output_path = output_dir.resolve() / f"{record.file_id}.txt"
    source_path = _safe_source_path(root, record.relative_path)

    if record.extension.casefold() != ".pdf":
        return PdfExtractionResult(
            record.file_id, record.relative_path, record.extension, output_path.as_posix(),
            "", 0, 0, 0, "", "", 0, 0, "FAILED", "不是 PDF 文件",
        )

    try:
        reader = PdfReader(source_path, strict=False)
        if reader.is_encrypted:
            reader.decrypt("")

        page_texts: list[str] = []
        page_has_text: list[bool] = []
        ignored_image_objects = 0
        for page in reader.pages:
            text = _normalize_page_text(page.extract_text() or "")
            page_texts.append(text)
            page_has_text.append(_has_meaningful_text(text))
            ignored_image_objects += _page_image_count(page)

        text_page_numbers = [
            number for number, has_text in enumerate(page_has_text, start=1) if has_text
        ]
        no_text_page_numbers = [
            number for number, has_text in enumerate(page_has_text, start=1) if not has_text
        ]
        pdf_class = _classify_pdf(page_has_text)
        status = "PENDING_OCR" if pdf_class == PDF_CLASS_NO_TEXT else "SUCCESS"
        result = PdfExtractionResult(
            record.file_id,
            record.relative_path,
            record.extension,
            output_path.as_posix(),
            pdf_class,
            len(page_texts),
            len(text_page_numbers),
            len(no_text_page_numbers),
            _page_list(text_page_numbers),
            _page_list(no_text_page_numbers),
            ignored_image_objects,
            sum(len(text) for text in page_texts),
            status,
            "",
        )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
        try:
            rendered = _build_source_header(root, record, result) + _render_pages(page_texts, page_has_text)
            temporary_path.write_text(rendered + "\n", encoding="utf-8", newline="\n")
            os.replace(temporary_path, output_path)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()
        return result
    except Exception as exc:
        return PdfExtractionResult(
            record.file_id, record.relative_path, record.extension, output_path.as_posix(),
            "", 0, 0, 0, "", "", 0, 0, "FAILED", f"{type(exc).__name__}: {exc}",
        )


def extract_pdf_records(
    root: Path,
    records: Sequence[FileRecord],
    output_dir: Path,
) -> list[PdfExtractionResult]:
    return [extract_pdf_record(root, record, output_dir) for record in records]


def _write_csv(rows: Sequence[dict[str, object]], fields: Sequence[str], path: Path) -> None:
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    try:
        with temporary_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def write_pdf_report(results: Sequence[PdfExtractionResult], report_path: Path) -> None:
    _write_csv([asdict(result) for result in results], REPORT_FIELDS, report_path)


def write_pending_ocr(results: Sequence[PdfExtractionResult], pending_path: Path) -> None:
    rows = [
        {
            "file_id": result.file_id,
            "relative_path": result.relative_path,
            "source_extension": result.source_extension,
            "page_count": result.page_count,
            "no_text_page_numbers": result.no_text_page_numbers,
            "reason": "整份PDF无可提取文字；本阶段未执行OCR",
            "status": "PENDING_OCR",
        }
        for result in results
        if result.pdf_class == PDF_CLASS_NO_TEXT and result.status == "PENDING_OCR"
    ]
    _write_csv(rows, PENDING_OCR_FIELDS, pending_path)
