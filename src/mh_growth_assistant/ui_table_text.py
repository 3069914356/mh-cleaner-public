from __future__ import annotations

import re
import textwrap
from collections.abc import Iterable, Sequence
from typing import Any

from .ui_plain_language import user_friendly_text


def wrap_table_cell(value: Any, width_chars: int) -> str:
    """Wrap a table cell without dropping any user-visible content.

    Tk's Treeview does not wrap cell values by itself.  The UI supplies a
    character budget derived from each column width; this helper inserts real
    line breaks while retaining the complete value.
    """

    text = user_friendly_text(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    width = max(4, int(width_chars or 4))
    wrapped: list[str] = []
    for original_line in text.split("\n") or [""]:
        normalized = re.sub(r"[\t\f\v ]+", " ", original_line).strip()
        if not normalized:
            wrapped.append("")
            continue
        wrapped.extend(
            textwrap.wrap(
                normalized,
                width=width,
                break_long_words=True,
                break_on_hyphens=False,
                replace_whitespace=False,
                drop_whitespace=True,
            )
            or [""]
        )
    return "\n".join(wrapped)


def wrap_table_values(
    values: Sequence[Any] | Iterable[Any],
    width_chars: Sequence[int] | Iterable[int],
) -> tuple[tuple[str, ...], int]:
    """Return wrapped values plus the number of visible lines required."""

    raw_values = tuple(values)
    widths = tuple(int(value) for value in width_chars)
    wrapped_values: list[str] = []
    required_lines = 1
    for index, value in enumerate(raw_values):
        width = widths[index] if index < len(widths) else (widths[-1] if widths else 18)
        wrapped = wrap_table_cell(value, width)
        wrapped_values.append(wrapped)
        required_lines = max(required_lines, wrapped.count("\n") + 1)
    return tuple(wrapped_values), required_lines


def split_wrapped_row(
    values: Sequence[Any] | Iterable[Any],
    width_chars: Sequence[int] | Iterable[int],
    *,
    max_lines: int = 2,
) -> list[tuple[str, ...]]:
    """Split one logical row into compact multiline Treeview rows.

    ``ttk.Treeview`` has one row height for the entire widget.  Letting one
    long cell increase that global height creates huge blank areas in every
    short row.  This helper wraps every cell and then emits continuation rows,
    so a compact fixed two-line height can still display the complete value.
    """

    raw_values = tuple(values)
    widths = tuple(int(value) for value in width_chars)
    line_groups: list[list[str]] = []
    total_lines = 1
    for index, value in enumerate(raw_values):
        width = widths[index] if index < len(widths) else (widths[-1] if widths else 18)
        wrapped = wrap_table_cell(value, width)
        lines = wrapped.split("\n") or [""]
        line_groups.append(lines)
        total_lines = max(total_lines, len(lines))
    segment_size = max(1, int(max_lines))
    result: list[tuple[str, ...]] = []
    for start in range(0, total_lines, segment_size):
        segment: list[str] = []
        for lines in line_groups:
            part = lines[start:start + segment_size]
            segment.append("\n".join(part) if part else "")
        result.append(tuple(segment))
    return result or [tuple("" for _ in raw_values)]
