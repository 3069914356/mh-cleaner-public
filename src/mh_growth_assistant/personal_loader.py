from __future__ import annotations

import hashlib
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from mh_cleaner.doc_extractor import extract_doc_records
from mh_cleaner.docx_extractor import extract_docx_record
from mh_cleaner.excel_extractor import extract_excel_record
from mh_cleaner.pdf_extractor import extract_pdf_record
from mh_cleaner.scanner import FileRecord, classify_file
from mh_cleaner.text_extractor import extract_text_record

from .knowledge_parsing import extract_body_from_cleaned_text, normalize_content


SUPPORTED_PERSONAL_EXTENSIONS = frozenset(
    {".txt", ".md", ".json", ".doc", ".docx", ".pdf", ".xls", ".xlsx"}
)


class PersonalDocumentLoadError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class LoadedPersonalDocument:
    file_name: str
    file_path: str
    file_type: str
    modified_time: str
    content: str


def _record_for_path(path: Path) -> FileRecord:
    stat = path.stat()
    digest = hashlib.sha256(str(path).casefold().encode("utf-8")).hexdigest()[:16].upper()
    return FileRecord(
        file_id=f"PERSONAL-{digest}",
        relative_path=path.name,
        file_name=path.name,
        extension=path.suffix.casefold(),
        category=classify_file(path),
        size_bytes=stat.st_size,
        modified_time=datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(
            timespec="seconds"
        ),
        status="INDEXED",
    )


def load_personal_document(path: Path) -> LoadedPersonalDocument:
    path = Path(path).resolve()
    if not path.exists() or not path.is_file():
        raise PersonalDocumentLoadError(f"个人资料文件不存在：{path}")
    extension = path.suffix.casefold()
    if extension not in SUPPORTED_PERSONAL_EXTENSIONS:
        raise PersonalDocumentLoadError(
            "暂不支持该个人资料格式。支持：TXT、MD、JSON、DOC、DOCX、PDF、XLS、XLSX"
        )

    record = _record_for_path(path)
    if extension == ".json":
        try:
            content = normalize_content(path.read_text(encoding="utf-8-sig"))
        except UnicodeDecodeError as exc:
            raise PersonalDocumentLoadError(
                "JSON资料不是可读取的UTF-8文本，未导入个人资料库"
            ) from exc
        if not content:
            raise PersonalDocumentLoadError("JSON文件为空，没有可导入的文字内容")
        return LoadedPersonalDocument(
            file_name=path.name,
            file_path=str(path),
            file_type="JSON",
            modified_time=record.modified_time,
            content=content,
        )

    with tempfile.TemporaryDirectory(prefix="mh_personal_import_") as temporary:
        output_dir = Path(temporary)
        if extension in {".txt", ".md"}:
            result = extract_text_record(path.parent, record, output_dir)
        elif extension == ".docx":
            result = extract_docx_record(path.parent, record, output_dir)
        elif extension == ".doc":
            result = extract_doc_records(path.parent, [record], output_dir)[0]
        elif extension == ".pdf":
            result = extract_pdf_record(path.parent, record, output_dir)
        else:
            result = extract_excel_record(path.parent, record, output_dir)

        if result.status == "PENDING_OCR":
            raise PersonalDocumentLoadError(
                "该PDF没有可提取文字，当前阶段不执行OCR，未导入个人资料库"
            )
        if result.status == "FAILED":
            raise PersonalDocumentLoadError(f"个人资料解析失败：{result.error}")
        output_path = Path(result.output_path)
        if not output_path.exists():
            raise PersonalDocumentLoadError("个人资料解析后没有生成文字结果")
        cleaned_text = output_path.read_text(encoding="utf-8")
        content = normalize_content(extract_body_from_cleaned_text(cleaned_text))
        if not content:
            raise PersonalDocumentLoadError("文件解析正常，但没有可导入的文字内容")

    return LoadedPersonalDocument(
        file_name=path.name,
        file_path=str(path),
        file_type=extension.lstrip(".").upper(),
        modified_time=record.modified_time,
        content=content,
    )
