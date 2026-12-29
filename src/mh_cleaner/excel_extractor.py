from __future__ import annotations

import csv
import json
import math
import os
import warnings
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, time
from pathlib import Path
from typing import Sequence
from xml.etree import ElementTree
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from .scanner import FileRecord


REPORT_FIELDS = (
    "file_id",
    "relative_path",
    "source_extension",
    "output_path",
    "sheet_count",
    "non_empty_sheet_count",
    "sheet_names",
    "data_row_count",
    "cell_count",
    "formula_cell_count",
    "merged_range_count",
    "ignored_image_objects",
    "ignored_chart_objects",
    "ignored_shape_objects",
    "ignored_embedded_objects",
    "object_scan_status",
    "content_chars",
    "status",
    "error",
)


@dataclass(frozen=True, slots=True)
class CellText:
    row: int
    column: int
    coordinate: str
    kind: str
    text: str


@dataclass(frozen=True, slots=True)
class SheetText:
    name: str
    cells: tuple[CellText, ...]
    merged_ranges: tuple[str, ...]
    data_row_count: int
    used_range: str


@dataclass(frozen=True, slots=True)
class ExcelExtractionResult:
    file_id: str
    relative_path: str
    source_extension: str
    output_path: str
    sheet_count: int
    non_empty_sheet_count: int
    sheet_names: str
    data_row_count: int
    cell_count: int
    formula_cell_count: int
    merged_range_count: int
    ignored_image_objects: int
    ignored_chart_objects: int
    ignored_shape_objects: int
    ignored_embedded_objects: int
    object_scan_status: str
    content_chars: int
    status: str
    error: str


@dataclass(frozen=True, slots=True)
class WorkbookText:
    sheets: tuple[SheetText, ...]
    formula_cell_count: int
    ignored_image_objects: int
    ignored_chart_objects: int
    ignored_shape_objects: int
    ignored_embedded_objects: int
    object_scan_status: str


def _safe_source_path(root: Path, relative_path: str) -> Path:
    root = root.resolve()
    source = (root / Path(relative_path)).resolve()
    try:
        source.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"来源路径超出扫描目录：{relative_path}") from exc
    return source


def _escape_text(value: str) -> str:
    return (
        value.replace("\x00", "")
        .replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


def _format_value(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
    return _escape_text(str(value))


def _cell_kind(value: object, data_type: str | None = None) -> str:
    if data_type == "f":
        return "公式"
    if data_type == "e":
        return "错误"
    if isinstance(value, bool):
        return "布尔"
    if isinstance(value, (datetime, date, time)):
        return "日期时间"
    if isinstance(value, (int, float)):
        return "数字"
    return "文本"


def _used_range(cells: Sequence[CellText]) -> str:
    if not cells:
        return "无"
    min_row = min(cell.row for cell in cells)
    max_row = max(cell.row for cell in cells)
    min_column = min(cell.column for cell in cells)
    max_column = max(cell.column for cell in cells)
    return (
        f"{get_column_letter(min_column)}{min_row}:"
        f"{get_column_letter(max_column)}{max_row}"
    )


def _xlsx_drawing_counts(path: Path) -> tuple[int, int, str]:
    shape_count = 0
    embedded_count = 0
    notes: list[str] = []
    try:
        with ZipFile(path) as archive:
            names = archive.namelist()
            embedded_count = sum(
                name.startswith("xl/embeddings/") and not name.endswith("/")
                for name in names
            )
            for name in names:
                if not name.startswith("xl/drawings/"):
                    continue
                if name.endswith(".xml") or name.endswith(".vml"):
                    try:
                        root = ElementTree.fromstring(archive.read(name))
                    except ElementTree.ParseError:
                        notes.append(f"无法解析绘图关系：{name}")
                        continue
                    for element in root.iter():
                        local_name = element.tag.rsplit("}", 1)[-1]
                        if local_name in {"sp", "cxnSp", "grpSp", "shape"}:
                            shape_count += 1
    except (OSError, KeyError):
        return 0, 0, "XLSX对象关系未能完整检查；仍只读取单元格"
    status = "XLSX对象关系已检查；对象均未导出"
    if notes:
        status += "；" + "；".join(notes)
    return shape_count, embedded_count, status


def _extract_xlsx(path: Path) -> WorkbookText:
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")
        workbook = load_workbook(path, read_only=False, data_only=False, keep_links=False)
    sheets: list[SheetText] = []
    formula_cell_count = 0
    image_count = 0
    chart_count = 0
    try:
        for worksheet in workbook.worksheets:
            cells: list[CellText] = []
            # 只遍历文件中实际存储的单元格，避免格式残留导致 16,384 列空循环。
            for cell in sorted(
                worksheet._cells.values(),  # noqa: SLF001 - 性能敏感的只读提取
                key=lambda item: (item.row, item.column),
            ):
                if cell.value is None:
                    continue
                kind = _cell_kind(cell.value, cell.data_type)
                if kind == "公式":
                    formula_cell_count += 1
                cells.append(
                    CellText(
                        row=cell.row,
                        column=cell.column,
                        coordinate=cell.coordinate,
                        kind=kind,
                        text=_format_value(cell.value),
                    )
                )
            data_rows = len({cell.row for cell in cells})
            merged_ranges = tuple(str(cell_range) for cell_range in worksheet.merged_cells.ranges)
            sheets.append(
                SheetText(
                    name=worksheet.title,
                    cells=tuple(cells),
                    merged_ranges=merged_ranges,
                    data_row_count=data_rows,
                    used_range=_used_range(cells),
                )
            )
            image_count += len(getattr(worksheet, "_images", []))
            chart_count += len(getattr(worksheet, "_charts", []))
    finally:
        workbook.close()

    shape_count, embedded_count, object_status = _xlsx_drawing_counts(path)
    return WorkbookText(
        sheets=tuple(sheets),
        formula_cell_count=formula_cell_count,
        ignored_image_objects=image_count,
        ignored_chart_objects=chart_count,
        ignored_shape_objects=shape_count,
        ignored_embedded_objects=embedded_count,
        object_scan_status=object_status,
    )


def _xls_cell_value(book: object, cell: object) -> tuple[str, str] | None:
    import xlrd

    if cell.ctype in {xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK}:
        return None
    if cell.ctype == xlrd.XL_CELL_DATE:
        value = xlrd.xldate_as_datetime(cell.value, book.datemode)
        return "日期时间", _format_value(value)
    if cell.ctype == xlrd.XL_CELL_BOOLEAN:
        return "布尔", "TRUE" if cell.value else "FALSE"
    if cell.ctype == xlrd.XL_CELL_ERROR:
        return "错误", xlrd.error_text_from_code.get(cell.value, f"错误代码 {cell.value}")
    if cell.ctype == xlrd.XL_CELL_NUMBER:
        return "数字", _format_value(cell.value)
    return "文本", _format_value(cell.value)


def _xls_merged_range(merged: tuple[int, int, int, int]) -> str:
    row_low, row_high, column_low, column_high = merged
    return (
        f"{get_column_letter(column_low + 1)}{row_low + 1}:"
        f"{get_column_letter(column_high)}{row_high}"
    )


def _extract_xls(path: Path) -> WorkbookText:
    try:
        import xlrd
    except ImportError as exc:
        raise RuntimeError("缺少旧版 XLS 解析依赖 xlrd，请使用项目 .venv 运行") from exc

    workbook = xlrd.open_workbook(
        filename=str(path),
        on_demand=True,
        formatting_info=True,
    )
    sheets: list[SheetText] = []
    try:
        for worksheet in workbook.sheets():
            cells: list[CellText] = []
            for row_index in range(worksheet.nrows):
                for column_index in range(worksheet.ncols):
                    parsed = _xls_cell_value(workbook, worksheet.cell(row_index, column_index))
                    if parsed is None:
                        continue
                    kind, text = parsed
                    row_number = row_index + 1
                    column_number = column_index + 1
                    cells.append(
                        CellText(
                            row=row_number,
                            column=column_number,
                            coordinate=f"{get_column_letter(column_number)}{row_number}",
                            kind=kind,
                            text=text,
                        )
                    )
            merged_ranges = tuple(_xls_merged_range(item) for item in worksheet.merged_cells)
            sheets.append(
                SheetText(
                    name=worksheet.name,
                    cells=tuple(cells),
                    merged_ranges=merged_ranges,
                    data_row_count=len({cell.row for cell in cells}),
                    used_range=_used_range(cells),
                )
            )
    finally:
        workbook.release_resources()

    return WorkbookText(
        sheets=tuple(sheets),
        formula_cell_count=0,
        ignored_image_objects=0,
        ignored_chart_objects=0,
        ignored_shape_objects=0,
        ignored_embedded_objects=0,
        object_scan_status="XLS仅解析单元格；图片、图表、形状和嵌入对象均未读取或导出",
    )


def _render_sheet(sheet: SheetText, sheet_number: int) -> str:
    lines = [
        f"【工作表 {sheet_number}：{sheet.name}】",
        f"有效范围：{sheet.used_range}",
        f"有数据行数：{sheet.data_row_count}",
        f"有效单元格数：{len(sheet.cells)}",
        f"合并区域数：{len(sheet.merged_ranges)}",
    ]
    if sheet.merged_ranges:
        lines.append("【合并区域】")
        lines.extend(sheet.merged_ranges)
    lines.append("【单元格文字】")
    if not sheet.cells:
        lines.append("[空工作表]")
        return "\n".join(lines)

    rows: dict[int, list[CellText]] = defaultdict(list)
    for cell in sheet.cells:
        rows[cell.row].append(cell)
    for row_number in sorted(rows):
        lines.append(f"【第 {row_number} 行】")
        for cell in sorted(rows[row_number], key=lambda item: item.column):
            lines.append(
                f"{cell.coordinate}（第 {cell.column} 列｜{cell.kind}）：{cell.text}"
            )
    return "\n".join(lines)


def _build_source_header(root: Path, record: FileRecord, workbook: WorkbookText) -> str:
    absolute_source_path = _safe_source_path(root, record.relative_path)
    cell_count = sum(len(sheet.cells) for sheet in workbook.sheets)
    data_rows = sum(sheet.data_row_count for sheet in workbook.sheets)
    merged_ranges = sum(len(sheet.merged_ranges) for sheet in workbook.sheets)
    return (
        "【来源信息】\n"
        f"document_id：{record.file_id}\n"
        f"原始文件路径：{absolute_source_path}\n"
        f"文件类型：{record.extension.lstrip('.').upper()}\n"
        f"修改时间：{record.modified_time}\n"
        f"来源信息：本地资料目录；相对路径={record.relative_path}\n"
        "【工作簿信息】\n"
        f"工作表数：{len(workbook.sheets)}\n"
        f"工作表名称：{json.dumps([sheet.name for sheet in workbook.sheets], ensure_ascii=False)}\n"
        f"有数据行数：{data_rows}\n"
        f"有效单元格数：{cell_count}\n"
        f"公式单元格数：{workbook.formula_cell_count}\n"
        f"合并区域数：{merged_ranges}\n"
        f"已忽略图片对象数：{workbook.ignored_image_objects}\n"
        f"已忽略图表对象数：{workbook.ignored_chart_objects}\n"
        f"已忽略形状对象数：{workbook.ignored_shape_objects}\n"
        f"已忽略嵌入对象数：{workbook.ignored_embedded_objects}\n"
        f"对象处理说明：{workbook.object_scan_status}\n"
        "【工作表内容】\n"
    )


def extract_excel_record(root: Path, record: FileRecord, output_dir: Path) -> ExcelExtractionResult:
    output_path = output_dir.resolve() / f"{record.file_id}.txt"
    source_path = _safe_source_path(root, record.relative_path)
    extension = record.extension.casefold()
    if extension not in {".xlsx", ".xls"}:
        return ExcelExtractionResult(
            record.file_id, record.relative_path, record.extension, output_path.as_posix(),
            0, 0, "[]", 0, 0, 0, 0, 0, 0, 0, 0, "", 0, "FAILED",
            "不是 XLSX/XLS 文件",
        )

    try:
        workbook = _extract_xlsx(source_path) if extension == ".xlsx" else _extract_xls(source_path)
        cell_count = sum(len(sheet.cells) for sheet in workbook.sheets)
        content_chars = sum(len(cell.text) for sheet in workbook.sheets for cell in sheet.cells)
        result = ExcelExtractionResult(
            file_id=record.file_id,
            relative_path=record.relative_path,
            source_extension=record.extension,
            output_path=output_path.as_posix(),
            sheet_count=len(workbook.sheets),
            non_empty_sheet_count=sum(bool(sheet.cells) for sheet in workbook.sheets),
            sheet_names=json.dumps([sheet.name for sheet in workbook.sheets], ensure_ascii=False),
            data_row_count=sum(sheet.data_row_count for sheet in workbook.sheets),
            cell_count=cell_count,
            formula_cell_count=workbook.formula_cell_count,
            merged_range_count=sum(len(sheet.merged_ranges) for sheet in workbook.sheets),
            ignored_image_objects=workbook.ignored_image_objects,
            ignored_chart_objects=workbook.ignored_chart_objects,
            ignored_shape_objects=workbook.ignored_shape_objects,
            ignored_embedded_objects=workbook.ignored_embedded_objects,
            object_scan_status=workbook.object_scan_status,
            content_chars=content_chars,
            status="SUCCESS" if cell_count else "EMPTY",
            error="",
        )
        body = "\n\n".join(
            _render_sheet(sheet, sheet_number)
            for sheet_number, sheet in enumerate(workbook.sheets, start=1)
        )
        rendered = _build_source_header(root, record, workbook) + body + "\n"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
        try:
            temporary_path.write_text(rendered, encoding="utf-8", newline="\n")
            os.replace(temporary_path, output_path)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()
        return result
    except Exception as exc:
        return ExcelExtractionResult(
            record.file_id, record.relative_path, record.extension, output_path.as_posix(),
            0, 0, "[]", 0, 0, 0, 0, 0, 0, 0, 0, "", 0, "FAILED",
            f"{type(exc).__name__}: {exc}",
        )


def extract_excel_records(
    root: Path,
    records: Sequence[FileRecord],
    output_dir: Path,
) -> list[ExcelExtractionResult]:
    return [extract_excel_record(root, record, output_dir) for record in records]


def write_excel_report(results: Sequence[ExcelExtractionResult], report_path: Path) -> None:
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
