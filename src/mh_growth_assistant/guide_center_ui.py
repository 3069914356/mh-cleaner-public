from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
from typing import Any, Callable

from .guide_center import GUIDE_CATEGORIES, format_fit_analysis


class GuideCenterUI:
    """Metadata-first guide home and lazy, read-only detail view."""

    def __init__(
        self, app, *, service, submit_background: Callable[..., None],
        current_group: Callable[[], int | None], continue_ai: Callable[[dict[str, Any]], None],
    ):
        self.app = app
        self.service = service
        self.submit_background = submit_background
        self.current_group = current_group
        self.continue_ai = continue_ai
        self.frame = ttk.Frame(app.notebook, padding=12)
        app.notebook.add(self.frame, text="攻略")
        self.search_var = tk.StringVar()
        self.category_var = tk.StringVar(value="")
        self.favorites_only_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="攻略列表只读取标题和摘要，正文将在点击后加载。")
        self.detail_title_var = tk.StringVar()
        self.detail_meta_var = tk.StringVar()
        self.fit_var = tk.StringVar(value="选择攻略后，将根据最新账号事实动态分析适配度。")
        self.current_detail: dict[str, Any] | None = None
        self.current_card: dict[str, Any] | None = None
        self._generation = 0
        self._analysis_refresh_running = False
        self._build()
        self.app.after(120, self._start_understanding_refresh)

    def _build(self) -> None:
        self.home = ttk.Frame(self.frame)
        self.detail = ttk.Frame(self.frame)
        for view in (self.home, self.detail):
            view.grid(row=0, column=0, sticky="nsew")
        self.frame.rowconfigure(0, weight=1)
        self.frame.columnconfigure(0, weight=1)
        self._build_home()
        self._build_detail()
        self.show_home(refresh=False)

    def _build_home(self) -> None:
        ttk.Label(self.home, text="智能攻略中心 · 攻略理解2.0", font=("Microsoft YaHei UI", 17, "bold")).pack(anchor="w")
        ttk.Label(
            self.home,
            text="系统读取标题、正文与标签理解攻略类型，再按战斗、经济、养成、资源或资料价值分别分析。",
            foreground="#5b6570",
        ).pack(anchor="w", pady=(3, 8))
        toolbar = ttk.Frame(self.home)
        toolbar.pack(fill="x")
        ttk.Label(toolbar, text="搜索").pack(side="left")
        entry = ttk.Entry(toolbar, textvariable=self.search_var, width=34)
        entry.pack(side="left", padx=(5, 6))
        entry.bind("<Return>", lambda _event: self.refresh())
        ttk.Button(toolbar, text="搜索攻略", command=self.refresh).pack(side="left")
        ttk.Button(toolbar, text="更新攻略理解", command=self._start_understanding_refresh).pack(side="left", padx=(6, 0))
        ttk.Button(
            toolbar,
            text="查看同步攻略资料",
            command=lambda: self.app._open_knowledge_module("GUIDE", self.search_var.get()),
        ).pack(side="left", padx=(6, 0))
        ttk.Checkbutton(
            toolbar, text="我的常用攻略", variable=self.favorites_only_var,
            command=self.refresh,
        ).pack(side="left", padx=(12, 0))
        ttk.Button(toolbar, text="全部分类", command=lambda: self._select_category("")).pack(side="left", padx=(12, 0))
        ttk.Label(toolbar, textvariable=self.status_var, foreground="#1f4e79").pack(
            side="right", padx=(12, 0)
        )

        category_box = ttk.LabelFrame(self.home, text="攻略分类", padding=7)
        category_box.pack(fill="x", pady=(9, 7))
        for index, (label, _keywords) in enumerate(GUIDE_CATEGORIES):
            button = ttk.Button(category_box, text=label, command=lambda name=label: self._select_category(name))
            button.grid(row=0, column=index, sticky="ew", padx=3)
            category_box.columnconfigure(index, weight=1)
        ttk.Button(category_box, text="其他攻略", command=lambda: self._select_category("其他攻略")).grid(
            row=0, column=len(GUIDE_CATEGORIES), sticky="ew", padx=3
        )
        category_box.columnconfigure(len(GUIDE_CATEGORIES), weight=1)

        result_box = ttk.LabelFrame(self.home, text="攻略目录", padding=6)
        result_box.pack(fill="both", expand=True)
        columns = ("title", "category", "type", "trust", "tags", "favorite")
        self.catalog_tree = ttk.Treeview(
            result_box, columns=columns, show="headings", height=20, selectmode="browse",
        )
        for key, title, width, stretch in (
            ("title", "攻略标题", 420, True), ("category", "分类", 125, False),
            ("type", "攻略类型", 120, False), ("trust", "来源等级", 80, False),
            ("tags", "标签", 260, True), ("favorite", "收藏", 60, False),
        ):
            self.catalog_tree.heading(key, text=title)
            self.catalog_tree.column(key, width=width, minwidth=60, stretch=stretch, anchor="w")
        yscroll = ttk.Scrollbar(result_box, orient="vertical", command=self.catalog_tree.yview)
        controls = self.app._install_table_controls(
            result_box,
            self.catalog_tree,
            layout_key="guide_catalog",
            weights=(0.36, 0.12, 0.12, 0.08, 0.26, 0.06),
            minimums=(220, 90, 90, 70, 150, 55),
        )
        controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.catalog_tree.configure(yscrollcommand=yscroll.set)
        self.catalog_tree.grid(row=1, column=0, sticky="nsew")
        yscroll.grid(row=1, column=1, sticky="ns")
        result_box.columnconfigure(0, weight=1)
        result_box.rowconfigure(1, weight=1)
        self.guide_rows: dict[str, dict[str, Any]] = {}
        self.catalog_tree.bind("<Double-1>", self._open_selected_guide)
        self.catalog_tree.bind("<Return>", self._open_selected_guide)
        # Compatibility name used by older UI checks; it now points at the
        # table rather than a frame full of buttons.
        self.card_frame = self.catalog_tree
        self.canvas = self.catalog_tree
        self._bind_wheel_tree(self.home, self._scroll_catalog)

    def _build_detail(self) -> None:
        header = ttk.Frame(self.detail)
        header.pack(fill="x")
        ttk.Button(header, text="← 返回攻略目录", command=self.show_home).pack(side="left")
        ttk.Button(header, text="收藏/取消收藏", command=self.toggle_current_favorite).pack(side="right")
        ttk.Button(header, text="继续问AI", command=self.ask_current_guide).pack(side="right", padx=(0, 6))
        title_label = ttk.Label(self.detail, textvariable=self.detail_title_var, font=("Microsoft YaHei UI", 17, "bold"))
        title_label.pack(
            anchor="w", pady=(10, 2)
        )
        meta_label = ttk.Label(self.detail, textvariable=self.detail_meta_var, foreground="#5b6570", wraplength=1040)
        meta_label.pack(
            anchor="w", fill="x"
        )
        fit_box = ttk.LabelFrame(self.detail, text="AI攻略分析（按攻略类型与最新确认事实动态计算）", padding=8)
        fit_box.pack(fill="x", pady=(8, 8))
        fit_label = ttk.Label(fit_box, textvariable=self.fit_var, justify="left", wraplength=1040)
        fit_label.pack(anchor="w", fill="x")
        self.detail_text = scrolledtext.ScrolledText(
            self.detail, wrap="word", font=("Microsoft YaHei UI", 10), relief="solid", borderwidth=1,
        )
        self.detail_text.pack(fill="both", expand=True)
        self.detail_text.configure(state="disabled")
        for widget in (self.detail, header, title_label, meta_label, fit_box, fit_label):
            widget.bind("<MouseWheel>", self._scroll_detail, add="+")

    def _scroll_catalog(self, event) -> str:
        if getattr(event, "delta", 0):
            self.catalog_tree.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _scroll_detail(self, event) -> str:
        if getattr(event, "delta", 0):
            self.detail_text.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _bind_wheel_tree(self, widget, callback) -> None:
        widget.bind("<MouseWheel>", callback, add="+")
        for child in widget.winfo_children():
            self._bind_wheel_tree(child, callback)

    def _start_understanding_refresh(self) -> None:
        if self._analysis_refresh_running:
            return
        self._analysis_refresh_running = True
        self.status_var.set("正在后台检查攻略正文与分类缓存……")

        def done(summary: dict[str, Any]) -> None:
            self._analysis_refresh_running = False
            total = int(summary.get("total") or 0)
            analysed = int(summary.get("analysed") or 0)
            failed = int(summary.get("failed") or 0)
            self.refresh()
            self.status_var.set(
                f"攻略理解已更新：共{total}篇，本次重析{analysed}篇，失败{failed}篇"
            )

        def failed(error: Exception) -> None:
            self._analysis_refresh_running = False
            self.status_var.set(f"攻略理解更新失败：{error}")

        self.submit_background(
            self.service.refresh_understandings,
            on_success=done,
            on_error=failed,
        )

    def _select_category(self, category: str) -> None:
        self.category_var.set(category)
        self.refresh()

    def refresh(self) -> None:
        rows = self.service.list_guides(
            query=self.search_var.get(), category=self.category_var.get(),
            favorites_only=self.favorites_only_var.get(), limit=1200,
        )
        for item_id in self.catalog_tree.get_children():
            self.catalog_tree.delete(item_id)
        self.guide_rows.clear()
        if not rows:
            self.catalog_tree.insert("", "end", values=("没有匹配攻略", "—", "—", "—", "—", "—"))
        for index, row in enumerate(rows):
            item_id = f"guide:{index}"
            before = set(self.catalog_tree.get_children())
            inserted = self.app._insert_wrapped_tree_row(
                self.catalog_tree,
                (
                    row.get("display_title") or row.get("title") or "未命名攻略",
                    row.get("guide_category") or "未分类",
                    row.get("guide_type") or row.get("content_type") or "资料",
                    row.get("trust_level") or "C",
                    row.get("tags") or "未标注",
                    "★" if row.get("favorite") else "",
                ),
                (34, 12, 12, 8, 24, 6),
                iid=item_id,
            )
            for child in set(self.catalog_tree.get_children()) - before:
                self.guide_rows[child] = dict(row)
            self.guide_rows[inserted] = dict(row)
        label = self.category_var.get() or "全部分类"
        self.status_var.set(f"{label}：{len(rows)}篇（正文未加载）")

    def _open_selected_guide(self, _event=None) -> None:
        selection = self.catalog_tree.selection()
        if not selection:
            return
        row = self.guide_rows.get(selection[0])
        if row:
            self.open_guide(row)

    def show_home(self, *, refresh: bool = True) -> None:
        self.home.tkraise()
        if refresh:
            self.refresh()

    def open_guide(self, card: dict[str, Any]) -> None:
        self.current_card = dict(card)
        self.current_detail = None
        self._generation += 1
        generation = self._generation
        self.detail_title_var.set(str(card.get("display_title") or card.get("title") or "攻略详情"))
        self.detail_meta_var.set(
            f"document_id：{card.get('document_id')}｜攻略类型：{card.get('guide_category')}｜"
            f"标签：{card.get('tags') or '未标注'}｜来源可信等级：{card.get('trust_level')}"
        )
        self.fit_var.set("正在读取当前账号最新事实并分析适配度……")
        self._set_detail_text("正在按需加载攻略正文……")
        self.detail.tkraise()

        def work() -> tuple[dict[str, Any], dict[str, Any] | None]:
            detail = self.service.get_guide_detail(str(card["document_key"]))
            group_id = self.current_group()
            fit = self.service.analyze_fit(int(group_id), str(card["document_key"])) if group_id else None
            return detail, fit

        def done(value: tuple[dict[str, Any], dict[str, Any] | None]) -> None:
            if generation != self._generation:
                return
            detail, fit = value
            self.current_detail = detail
            self._render_detail(detail)
            self.fit_var.set(format_fit_analysis(fit) if fit else "尚未选择五开组合，无法分析账号适配度。")

        self.submit_background(work, on_success=done, on_error=self._detail_error)

    def _detail_error(self, error: Exception) -> None:
        self.fit_var.set(f"适配分析失败：{error}")
        self._set_detail_text(f"攻略加载失败：{error}")

    def _set_detail_text(self, text: str) -> None:
        self.detail_text.configure(state="normal")
        self.detail_text.delete("1.0", "end")
        self.detail_text.insert("1.0", text)
        self.detail_text.configure(state="disabled")

    def _render_detail(self, detail: dict[str, Any]) -> None:
        headings = list(detail.get("headings") or [])
        toc = []
        for item in headings:
            title = item.get("title") if isinstance(item, dict) else str(item)
            level = int(item.get("level") or 2) if isinstance(item, dict) else 2
            toc.append("  " * max(0, level - 1) + f"• {title}")
        tables = list(detail.get("tables") or [])
        table_text = []
        for table in tables:
            table_text.append(f"\n【表格】{table.get('title') or '未命名表格'}")
            for row in table.get("rows") or []:
                if isinstance(row, (list, tuple)):
                    table_text.append(" | ".join(str(value) for value in row))
                else:
                    table_text.append(str(row))
        image_refs = list(detail.get("image_refs") or [])
        content = (
            f"# {detail.get('display_title') or detail.get('document_title') or detail.get('title')}\n\n"
            f"来源：{detail.get('source') or '本地导入资料'}\n"
            f"作者：{detail.get('author') or '未记录'}\n"
            f"发布时间：{detail.get('published_at') or '未记录'}\n"
            f"可信等级：{detail.get('trust_level') or 'B'}\n\n"
            + ("目录\n" + "\n".join(toc) + "\n\n" if toc else "")
            + "完整攻略正文\n"
            + str(detail.get("content") or detail.get("full_text") or "未记录正文")
            + "\n" + "\n".join(table_text)
            + ("\n\n图片资料\n" + "\n".join(f"• {item}" for item in image_refs) if image_refs else "")
        )
        self._set_detail_text(content)

    def toggle_current_favorite(self) -> None:
        if not self.current_card:
            return
        value = self.service.toggle_favorite(str(self.current_card["document_key"]))
        self.current_card["favorite"] = value
        self.status_var.set("已加入我的常用攻略" if value else "已取消收藏")

    def ask_current_guide(self) -> None:
        if not self.current_card:
            messagebox.showwarning("攻略", "请先打开一篇攻略", parent=self.app)
            return
        self.continue_ai(dict(self.current_card))
