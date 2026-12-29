from __future__ import annotations

import re
import tkinter as tk
from tkinter import ttk
from typing import Any

from .ui_plain_language import is_urgent_text, user_friendly_text
from .ui_table_text import split_wrapped_row


_SECTION_RE = re.compile(r"^【\s*(.+?)\s*】$")
_NUMBERED_RE = re.compile(r"^(?:方案|第)?\s*(\d+)\s*[.、：:]\s*(.*)$")


def structured_text_rows(value: Any) -> list[tuple[str, str, str]]:
    """Convert a structured report into lossless table rows.

    The advisor formatters already use Chinese section headings, key/value
    lines and bullets.  This parser changes only presentation: every non-empty
    source line remains present in one table cell.
    """

    text = "" if value is None else str(value)
    rows: list[tuple[str, str, str]] = []
    section = "内容"
    bullet_no = 0
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        matched = _SECTION_RE.match(line)
        if matched:
            section = matched.group(1).strip() or "内容"
            bullet_no = 0
            continue
        if line.startswith("——") and line.endswith("——"):
            section = line.strip("— ") or "内容"
            bullet_no = 0
            continue
        numbered = _NUMBERED_RE.match(line)
        if numbered:
            rows.append((section, f"第{numbered.group(1)}项", numbered.group(2) or line))
            continue
        if line.startswith(("- ", "• ", "· ", "* ")):
            bullet_no += 1
            rows.append((section, f"条目{bullet_no}", line[2:].strip()))
            continue
        separator = "：" if "：" in line else (":" if ":" in line else "")
        if separator:
            key, content = line.split(separator, 1)
            if 0 < len(key.strip()) <= 24:
                rows.append((section, key.strip(), content.strip() or "—"))
                continue
        rows.append((section, "内容", line))
    if not rows:
        return [("内容", "状态", "暂无可显示内容")]
    expanded: list[tuple[str, str, str]] = []
    for row_section, item, content in rows:
        chunks = [content[index:index + 240] for index in range(0, len(content), 240)] or [""]
        for index, chunk in enumerate(chunks):
            expanded.append(
                (row_section, item if index == 0 else f"{item}（续{index}）", chunk)
            )
    return expanded


class StructuredTextTable(ttk.Frame):
    """Scrollable, multiline table for advisor reports and status summaries."""

    def __init__(self, parent, *, height: int = 16) -> None:
        super().__init__(parent)
        self._text_value = ""
        self._source_rows: list[tuple[str, str, str]] | None = None
        self._column_widths_locked = False
        self._manual_column_widths = False
        self._separator_drag_active = False
        self._render_after_id: str | None = None
        self._horizontal_after_id: str | None = None
        self._row_height = 29
        self._style_name = f"StructuredText{id(self)}.Treeview"
        self._style = ttk.Style(self)
        self._style.configure(self._style_name, rowheight=self._row_height)
        toolbar = ttk.Frame(self)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        toolbar.columnconfigure(0, weight=1)
        ttk.Label(
            toolbar,
            text="拖动表头分隔线可调列宽；内容超宽时底部自动显示横向滑条；锁定后不能拖动；表头固定在顶部",
            foreground="#5b6570",
        ).grid(row=0, column=0, sticky="w")
        actions = ttk.Frame(toolbar)
        actions.grid(row=1, column=0, sticky="ew", pady=(3, 0))
        actions.columnconfigure(0, weight=1)
        row_height_actions = ttk.Frame(actions)
        row_height_actions.grid(row=0, column=0, sticky="w")
        self.row_height_var = tk.StringVar(value=str(self._row_height))
        ttk.Label(row_height_actions, text="行高").pack(side="left")
        self.row_height_input = ttk.Spinbox(
            row_height_actions,
            from_=24,
            to=120,
            increment=1,
            width=5,
            textvariable=self.row_height_var,
        )
        self.row_height_input.pack(side="left", padx=(4, 4))
        ttk.Button(
            row_height_actions, text="应用行高", command=self.apply_row_height
        ).pack(
            side="left"
        )
        column_actions = ttk.Frame(actions)
        column_actions.grid(row=1, column=0, sticky="e", pady=(3, 0))
        ttk.Button(column_actions, text="自动列宽", command=self.auto_fit_columns).pack(
            side="left", padx=(0, 6)
        )
        self._lock_button = ttk.Button(
            column_actions, text="锁定列宽", command=self.toggle_column_lock
        )
        self._lock_button.pack(side="left")
        self.tree = ttk.Treeview(
            self,
            columns=("section", "item", "content"),
            show="headings",
            height=height,
            style=self._style_name,
        )
        for key, title, width, stretch in (
            ("section", "内容分类", 160, True),
            ("item", "项目", 170, True),
            ("content", "详细内容", 650, True),
        ):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, minwidth=80, stretch=stretch, anchor="nw")
        yscroll = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self._horizontal_scrollbar = ttk.Scrollbar(
            self,
            orient="horizontal",
            command=self.tree.xview,
        )
        self._horizontal_scrollbar_visible = False
        self.tree.tag_configure("urgent", foreground="#c62828")
        self.tree.configure(
            yscrollcommand=yscroll.set,
            xscrollcommand=self._sync_horizontal_scrollbar,
        )
        self.tree.grid(row=1, column=0, sticky="nsew")
        yscroll.grid(row=1, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.tree.bind("<Configure>", self._on_tree_configure, add="+")
        self.tree.bind("<Button-1>", self._on_separator_press, add="+")
        self.tree.bind("<B1-Motion>", self._prevent_locked_separator_drag, add="+")
        self.tree.bind("<ButtonRelease-1>", self._on_separator_release, add="+")
        self._schedule_horizontal_update()

    def destroy(self) -> None:
        """Cancel the responsive redraw before Tk removes its callback command."""

        if self._render_after_id:
            try:
                self.after_cancel(self._render_after_id)
            except tk.TclError:
                pass
            self._render_after_id = None
        if self._horizontal_after_id:
            try:
                self.after_cancel(self._horizontal_after_id)
            except tk.TclError:
                pass
            self._horizontal_after_id = None
        super().destroy()

    def _on_tree_configure(self, _event=None) -> None:
        if not self._column_widths_locked and not self._manual_column_widths:
            self.auto_fit_columns(render=False)
            if self._render_after_id:
                try:
                    self.after_cancel(self._render_after_id)
                except tk.TclError:
                    pass
            self._render_after_id = self.after(80, self._render_rows)
        self._schedule_horizontal_update()

    def _sync_horizontal_scrollbar(self, first: str, last: str) -> None:
        self._horizontal_scrollbar.set(first, last)
        self._update_horizontal_scrollbar(first, last)

    def _schedule_horizontal_update(self, delay_ms: int = 0) -> None:
        if self._horizontal_after_id:
            try:
                self.after_cancel(self._horizontal_after_id)
            except tk.TclError:
                pass
            self._horizontal_after_id = None

        token = ""

        def run() -> None:
            if self._horizontal_after_id == token:
                self._horizontal_after_id = None
            if self.winfo_exists() and self.tree.winfo_exists():
                self._update_horizontal_scrollbar()

        token = (
            self.after(max(1, int(delay_ms)), run)
            if delay_ms > 0
            else self.after_idle(run)
        )
        self._horizontal_after_id = token

    def _hide_horizontal_scrollbar(self) -> None:
        if self._horizontal_scrollbar_visible:
            self._horizontal_scrollbar.grid_remove()
        self._horizontal_scrollbar_visible = False

    def _update_horizontal_scrollbar(
        self,
        first: float | str | None = None,
        last: float | str | None = None,
    ) -> None:
        if not self.tree.winfo_exists() or not self._horizontal_scrollbar.winfo_exists():
            return
        try:
            if first is None or last is None:
                first, last = self.tree.xview()
            first_value = float(first)
            last_value = float(last)
        except (TypeError, ValueError, tk.TclError):
            return
        overflow = first_value > 0.0001 or last_value < 0.9999
        if overflow and not self._horizontal_scrollbar_visible:
            self._horizontal_scrollbar.grid(
                row=2,
                column=0,
                sticky="ew",
                pady=(2, 0),
            )
            self._horizontal_scrollbar_visible = True
        elif not overflow and self._horizontal_scrollbar_visible:
            self._hide_horizontal_scrollbar()

    def auto_fit_columns(self, *, render: bool = True) -> None:
        self._column_widths_locked = False
        self._manual_column_widths = False
        self._lock_button.configure(text="锁定列宽")
        available = max(540, int(self.tree.winfo_width() or self.winfo_width() or 980) - 6)
        section = max(120, int(available * 0.17))
        item = max(125, int(available * 0.18))
        content = max(280, available - section - item)
        self.tree.column("section", width=section, minwidth=105, stretch=True)
        self.tree.column("item", width=item, minwidth=110, stretch=True)
        self.tree.column("content", width=content, minwidth=240, stretch=True)
        self.tree.xview_moveto(0.0)
        self._hide_horizontal_scrollbar()
        self._schedule_horizontal_update(80)
        if render:
            self._render_rows()

    def toggle_column_lock(self) -> None:
        self._column_widths_locked = not self._column_widths_locked
        self._lock_button.configure(
            text="解除列宽锁定" if self._column_widths_locked else "锁定列宽"
        )
        for column in ("section", "item", "content"):
            self.tree.column(
                column,
                stretch=(
                    not self._column_widths_locked and not self._manual_column_widths
                ),
            )
        self._render_rows()
        self._schedule_horizontal_update()

    def apply_row_height(self) -> None:
        try:
            value = int(str(self.row_height_var.get()).strip())
        except (TypeError, ValueError):
            value = self._row_height
        self._row_height = max(24, min(120, value))
        self.row_height_var.set(str(self._row_height))
        self._style.configure(self._style_name, rowheight=self._row_height)
        self._render_rows()

    def adjust_row_lines(self, delta: int) -> None:
        """Backward-compatible helper used by older UI smoke tests."""

        self.row_height_var.set(str(self._row_height + 18 * int(delta)))
        self.apply_row_height()

    def _prevent_locked_separator_drag(self, event: tk.Event[Any]) -> str | None:
        if not self._column_widths_locked:
            return None
        try:
            if self.tree.identify_region(event.x, event.y) == "separator":
                return "break"
        except tk.TclError:
            return None
        return None

    def _on_separator_press(self, event: tk.Event[Any]) -> str | None:
        try:
            is_separator = self.tree.identify_region(event.x, event.y) == "separator"
        except tk.TclError:
            return None
        if not is_separator:
            return None
        if self._column_widths_locked:
            return "break"
        # Manual dragging switches off responsive fitting.  Only the explicit
        # "自动列宽" action turns automatic sizing on again.
        self._manual_column_widths = True
        self._separator_drag_active = True
        for column in ("section", "item", "content"):
            self.tree.column(column, stretch=False)
        return None

    def _on_separator_release(self, _event: tk.Event[Any]) -> None:
        if not self._separator_drag_active:
            return
        self._separator_drag_active = False
        self._render_rows()
        self._schedule_horizontal_update()

    def _column_char_widths(self) -> tuple[int, int, int]:
        return tuple(
            max(6, int(self.tree.column(column, "width")) // 11)
            for column in ("section", "item", "content")
        )

    def _render_rows(self) -> None:
        self._render_after_id = None
        if not self.tree.winfo_exists():
            return
        self.tree.delete(*self.tree.get_children())
        rows = self._source_rows if self._source_rows is not None else structured_text_rows(self._text_value)
        widths = self._column_char_widths()
        for section, item, content in rows:
            friendly = (
                user_friendly_text(section),
                user_friendly_text(item),
                user_friendly_text(content),
            )
            # Treeview on Windows only paints the first line in a cell.
            # Continuation rows are therefore intentionally one line each.
            chunks = split_wrapped_row(friendly, widths, max_lines=1)
            tags = ("urgent",) if is_urgent_text(" ".join(friendly)) else ()
            for index, values in enumerate(chunks):
                if index:
                    values = (
                        values[0] or friendly[0],
                        values[1] or friendly[1],
                        values[2],
                    )
                self.tree.insert("", "end", values=values, tags=tags)

    def set_text(self, value: Any) -> None:
        self._text_value = "" if value is None else str(value)
        self._source_rows = None
        self._render_rows()

    def set_rows(self, rows: list[tuple[Any, Any, Any]]) -> None:
        """Display already-structured rows without flattening or data loss."""

        self._source_rows = [
            (str(section or "内容"), str(item or "内容"), str(content or "—"))
            for section, item, content in rows
        ] or [("内容", "状态", "暂无可显示内容")]
        self._text_value = "\n".join(
            f"【{section}】\n{item}：{content}"
            for section, item, content in self._source_rows
        )
        self._render_rows()

    # Compatibility with the former read-only tk.Text targets used by tests
    # and by a few export helpers.
    def get(self, _start: str = "1.0", _end: str = "end") -> str:
        return self._text_value + ("\n" if self._text_value else "")

    def configure(self, cnf: Any = None, **kwargs: Any) -> Any:
        kwargs.pop("state", None)
        if cnf is None and not kwargs:
            return super().configure()
        return super().configure(cnf, **kwargs)

    config = configure

    def delete(self, _start: str = "1.0", _end: str = "end") -> None:
        self.set_text("")

    def insert(self, index: str, value: Any, *_tags: Any) -> None:
        incoming = "" if value is None else str(value)
        if str(index) in {"1.0", "0", "0.0"}:
            self.set_text(incoming)
        else:
            self.set_text(self._text_value + incoming)

    def yview(self, *args: Any) -> Any:
        return self.tree.yview(*args)
