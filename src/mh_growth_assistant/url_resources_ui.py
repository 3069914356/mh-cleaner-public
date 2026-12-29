from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Any, Callable

from .web_browser_ui import InternalWebBrowser


def candidate_visual_evidence_paths(row: dict[str, Any], images: list[dict[str, Any]]) -> list[str]:
    """Resolve both downloaded images and screenshot-only visual evidence."""

    result = [
        str(item.get("local_path") or "")
        for item in images
        if os.path.isfile(str(item.get("local_path") or ""))
    ]
    for path in (row.get("structured_payload") or {}).get("screenshot_refs") or []:
        value = str(path or "")
        if value and os.path.isfile(value) and value not in result:
            result.append(value)
    return result


class WebsiteResourceUI:
    def __init__(
        self,
        app,
        *,
        runtime_repository,
        learning_service,
        submit_background: Callable[..., None],
    ):
        self.app = app
        self.runtime_repository = runtime_repository
        self.learning_service = learning_service
        self.submit_background = submit_background
        self.frame = ttk.Frame(app.notebook, padding=12)
        app.notebook.add(self.frame, text="网址")
        self.search_var = tk.StringVar()
        self.category_var = tk.StringVar(value="全部")
        self.status_var = tk.StringVar(value="官方网址已初始化；网页内容审核前不会进入知识库。")
        self.candidate_search_var = tk.StringVar()
        self.candidate_status_var = tk.StringVar(value="待审核")
        self.candidate_page_var = tk.StringVar(value="第1页")
        self.candidate_page = 0
        self.candidate_page_size = 50
        self.resource_rows: dict[str, dict[str, Any]] = {}
        self.candidate_rows: dict[str, dict[str, Any]] = {}
        self._build()
        self.refresh()

    def _build(self) -> None:
        page_canvas = tk.Canvas(self.frame, highlightthickness=0)
        page_scroll = ttk.Scrollbar(
            self.frame, orient="vertical", command=page_canvas.yview
        )
        page_canvas.configure(yscrollcommand=page_scroll.set)
        page_canvas.pack(side="left", fill="both", expand=True)
        page_scroll.pack(side="right", fill="y")
        content = ttk.Frame(page_canvas)
        content_window = page_canvas.create_window((0, 0), window=content, anchor="nw")
        content.bind(
            "<Configure>",
            lambda _event: page_canvas.configure(scrollregion=page_canvas.bbox("all")),
            add="+",
        )
        page_canvas.bind(
            "<Configure>",
            lambda event: page_canvas.itemconfigure(content_window, width=event.width),
            add="+",
        )
        self.page_canvas = page_canvas
        self.app.bind_all("<MouseWheel>", self._on_page_mousewheel, add="+")
        ttk.Label(
            content,
            text="官方资源与网页知识中心",
            font=("Microsoft YaHei UI", 17, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            content,
            text="主动查看可信网址；AI阅读只生成待审核候选，不自动修改账号事实或正式知识。",
            foreground="#5b6570",
        ).pack(anchor="w", pady=(3, 10))

        toolbar = ttk.Frame(content)
        toolbar.pack(fill="x")
        ttk.Label(toolbar, text="搜索").pack(side="left")
        entry = ttk.Entry(toolbar, textvariable=self.search_var, width=34)
        entry.pack(side="left", padx=(5, 10))
        entry.bind("<Return>", lambda _event: self.refresh())
        ttk.Label(toolbar, text="分类").pack(side="left")
        self.category_combo = ttk.Combobox(
            toolbar, textvariable=self.category_var, state="readonly", width=16
        )
        self.category_combo.pack(side="left", padx=(5, 10))
        self.category_combo.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        ttk.Button(toolbar, text="搜索", command=self.refresh).pack(side="left")
        ttk.Button(toolbar, text="添加网址", command=self.add_website).pack(side="left", padx=(6, 0))
        ttk.Button(toolbar, text="刷新", command=self.refresh).pack(side="left", padx=(6, 0))

        resource_box = ttk.LabelFrame(content, text="网址资源库", padding=6)
        # Keep the candidate action toolbar visible at 1120x760.  The URL
        # list has its own right-side scrollbar, so it does not need to consume
        # half of the page height.
        resource_box.pack(fill="x", expand=False, pady=(10, 8))
        columns = ("name", "url", "category", "purpose", "trust", "updated", "status")
        # 保留候选审核工具栏的最低可见空间；网址较多时由列表自身滚动。
        self.resource_tree = ttk.Treeview(resource_box, columns=columns, show="headings", height=8)
        headings = {
            "name": "名称", "url": "网址", "category": "分类", "purpose": "用途",
            "trust": "可信等级", "updated": "更新时间", "status": "状态",
        }
        widths = {"name": 180, "url": 245, "category": 90, "purpose": 270, "trust": 70, "updated": 145, "status": 70}
        for column in columns:
            self.resource_tree.heading(column, text=headings[column])
            self.resource_tree.column(column, width=widths[column], minwidth=55)
        scrollbar = ttk.Scrollbar(resource_box, orient="vertical", command=self.resource_tree.yview)
        controls = self.app._install_table_controls(
            resource_box,
            self.resource_tree,
            layout_key="website_resources",
            weights=(0.16, 0.23, 0.09, 0.25, 0.07, 0.13, 0.07),
            minimums=(120, 180, 80, 150, 65, 110, 65),
        )
        controls.pack(fill="x", pady=(0, 3))
        self.resource_tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.resource_tree.pack(fill="both", expand=True)
        # 网址列就是可点击入口；点击其它列只选择，避免误开网页。
        self.resource_tree.bind(
            "<ButtonRelease-1>", self._open_clicked_url_column, add="+"
        )
        self.resource_tree.bind("<Motion>", self._set_resource_cursor)

        actions = ttk.Frame(content)
        actions.pack(fill="x", pady=(0, 8))
        ttk.Button(actions, text="复制网址", command=self.copy_selected).pack(side="left")
        ttk.Button(actions, text="原网页", command=self.open_selected).pack(side="left", padx=(6, 0))
        ttk.Button(actions, text="AI阅读", command=self.ai_read_selected).pack(side="left", padx=(6, 0))
        ttk.Button(actions, text="收藏/取消收藏", command=self.toggle_favorite).pack(side="left", padx=(6, 0))
        ttk.Label(actions, textvariable=self.status_var, foreground="#1f4e79").pack(
            side="left", padx=(14, 0), fill="x", expand=True
        )

        candidate_box = ttk.LabelFrame(content, text="网页知识候选（必须人工审核）", padding=6)
        candidate_box.pack(fill="both", expand=True)
        candidate_filter = ttk.Frame(candidate_box)
        candidate_filter.pack(fill="x", pady=(0, 5))
        ttk.Label(candidate_filter, text="搜索").pack(side="left")
        candidate_search = ttk.Entry(candidate_filter, textvariable=self.candidate_search_var, width=25)
        candidate_search.pack(side="left", padx=(5, 8))
        candidate_search.bind("<Return>", lambda _event: self._reset_candidate_page())
        ttk.Label(candidate_filter, text="状态").pack(side="left")
        status_values = ("待审核", "全部", "已确认", "已拒绝", "已删除", "已迁移", "合并预览")
        candidate_status = ttk.Combobox(
            candidate_filter, textvariable=self.candidate_status_var,
            values=status_values, state="readonly", width=10,
        )
        candidate_status.pack(side="left", padx=(5, 8))
        candidate_status.bind("<<ComboboxSelected>>", lambda _event: self._reset_candidate_page())
        ttk.Button(candidate_filter, text="搜索", command=self._reset_candidate_page).pack(side="left")
        ttk.Button(candidate_filter, text="全选本页", command=self.select_all_candidates).pack(side="left", padx=(6, 0))
        ttk.Button(candidate_filter, text="上一页", command=lambda: self._change_candidate_page(-1)).pack(side="right")
        ttk.Label(candidate_filter, textvariable=self.candidate_page_var).pack(side="right", padx=8)
        ttk.Button(candidate_filter, text="下一页", command=lambda: self._change_candidate_page(1)).pack(side="right")

        candidate_actions = ttk.Frame(candidate_box)
        candidate_actions.pack(fill="x", pady=(0, 5))
        candidate_primary_actions = ttk.Frame(candidate_actions)
        candidate_primary_actions.pack(fill="x")
        for text, command in (
            ("整篇审核通过", lambda: self.review_batch(True)),
            ("仅保存参考", self.keep_as_reference_batch),
            ("拒绝", lambda: self.review_batch(False)),
            ("删除", self.delete_selected_candidates),
            ("合并为主文档", self.merge_selected_candidates),
        ):
            ttk.Button(candidate_primary_actions, text=text, command=command).pack(
                side="left", padx=(0, 6)
            )
        candidate_detail_actions = ttk.Frame(candidate_actions)
        candidate_detail_actions.pack(fill="x", pady=(4, 0))
        for text, command in (
            ("查看详情", self.view_candidate_detail), ("编辑", self.edit_candidate),
            ("查看图片", self.view_candidate_image), ("打开来源网页", self.open_candidate_source),
        ):
            ttk.Button(candidate_detail_actions, text=text, command=command).pack(
                side="left", padx=(0, 6)
            )

        candidate_columns = ("id", "title", "category", "trust", "status", "duplicates")
        self.candidate_tree = ttk.Treeview(
            candidate_box, columns=candidate_columns, show="headings", height=8,
            selectmode="extended",
        )
        for column, title, width in (
            ("id", "编号", 60), ("title", "标题", 360), ("category", "分类", 120),
            ("trust", "来源等级", 80), ("status", "状态", 90), ("duplicates", "重复来源", 80),
        ):
            self.candidate_tree.heading(column, text=title)
            self.candidate_tree.column(column, width=width)
        candidate_scroll = ttk.Scrollbar(candidate_box, orient="vertical", command=self.candidate_tree.yview)
        candidate_controls = self.app._install_table_controls(
            candidate_box,
            self.candidate_tree,
            layout_key="website_knowledge_candidates",
            weights=(0.07, 0.43, 0.15, 0.11, 0.13, 0.11),
            minimums=(55, 210, 90, 75, 80, 75),
        )
        candidate_controls.pack(fill="x", pady=(0, 3))
        self.candidate_tree.configure(yscrollcommand=candidate_scroll.set)
        candidate_scroll.pack(side="right", fill="y")
        self.candidate_tree.pack(fill="both", expand=True)

    def _on_page_mousewheel(self, event: tk.Event[Any]) -> str | None:
        if not self.frame.winfo_ismapped():
            return None
        delta = int(getattr(event, "delta", 0) or 0)
        if not delta:
            return None
        if not self.app._vertical_widget_can_scroll(self.page_canvas, delta):
            return None
        self.page_canvas.yview_scroll(-3 if delta > 0 else 3, "units")
        return "break"

    def refresh(self) -> None:
        all_rows = self.runtime_repository.list_website_resources(limit=1000)
        categories = sorted({str(row.get("category") or "") for row in all_rows if row.get("category")})
        self.category_combo.configure(values=("全部", *categories))
        if self.category_var.get() not in ("全部", *categories):
            self.category_var.set("全部")
        rows = self.runtime_repository.list_website_resources(
            search=self.search_var.get(),
            category="" if self.category_var.get() == "全部" else self.category_var.get(),
            limit=500,
        )
        self.resource_tree.delete(*self.resource_tree.get_children())
        self.resource_rows.clear()
        for row in rows:
            before = set(self.resource_tree.get_children())
            item_id = self.app._insert_wrapped_tree_row(
                self.resource_tree,
                (
                    ("★ " if row.get("favorite") else "") + str(row.get("name") or ""),
                    row.get("url"), row.get("category"), row.get("purpose"),
                    row.get("trust_level"), row.get("updated_at"), row.get("status"),
                ),
                (16, 28, 9, 28, 7, 16, 7),
            )
            for inserted in set(self.resource_tree.get_children()) - before:
                self.resource_rows[inserted] = row
            self.resource_rows[item_id] = row
        self._refresh_candidates()

    def _refresh_candidates(self) -> None:
        self.candidate_tree.delete(*self.candidate_tree.get_children())
        self.candidate_rows.clear()
        status_map = {
            "待审核": ("PENDING", "MERGED_PREVIEW"), "全部": None,
            "已确认": ("CONFIRMED",), "已拒绝": ("REJECTED",),
            "已删除": ("DELETED",), "已迁移": ("MIGRATED",),
            "合并预览": ("MERGED_PREVIEW",),
        }
        statuses = status_map.get(self.candidate_status_var.get(), ("PENDING", "MERGED_PREVIEW"))
        total = self.runtime_repository.count_knowledge_candidates(
            statuses=statuses, search=self.candidate_search_var.get()
        )
        max_page = max(0, (total - 1) // self.candidate_page_size)
        self.candidate_page = min(self.candidate_page, max_page)
        rows = self.runtime_repository.list_knowledge_candidates(
            statuses=statuses, search=self.candidate_search_var.get(),
            limit=self.candidate_page_size, offset=self.candidate_page * self.candidate_page_size,
        )
        for row in rows:
            sources = row.get("sources") or []
            screenshot_refs = (row.get("structured_payload") or {}).get("screenshot_refs") or []
            if not sources and not screenshot_refs and row.get("status") not in {"MIGRATED", "MERGED_PREVIEW", "DELETED"}:
                continue
            item_id = self.candidate_tree.insert(
                "", "end",
                values=(
                    row.get("knowledge_candidate_id"), row.get("title"), row.get("category"),
                    row.get("source_trust_level"), row.get("status"), row.get("duplicate_count"),
                ),
            )
            self.candidate_rows[item_id] = row
        self.candidate_page_var.set(f"第{self.candidate_page + 1}/{max_page + 1}页 · 共{total}条")
        merge_groups = self.runtime_repository.preview_fragment_merges(limit=5000)
        if merge_groups:
            fragment_count = sum(int(row.get("fragment_count") or 0) for row in merge_groups)
            self.status_var.set(
                f"发现{len(merge_groups)}组可合并旧知识，共{fragment_count}条碎片；可选择同文章碎片合并。"
            )

    def _reset_candidate_page(self) -> None:
        self.candidate_page = 0
        self._refresh_candidates()

    def _change_candidate_page(self, delta: int) -> None:
        self.candidate_page = max(0, self.candidate_page + int(delta))
        self._refresh_candidates()

    def _selected_resource(self) -> dict[str, Any]:
        selection = self.resource_tree.selection()
        if not selection:
            raise ValueError("请先选择一个网址")
        return self.resource_rows[selection[0]]

    def _set_resource_cursor(self, event: tk.Event) -> None:
        region = self.resource_tree.identify_region(event.x, event.y)
        column = self.resource_tree.identify_column(event.x)
        row_id = self.resource_tree.identify_row(event.y)
        self.resource_tree.configure(
            cursor="hand2" if region == "cell" and column == "#2" and row_id else ""
        )

    def _open_clicked_url_column(self, event: tk.Event) -> None:
        if self.resource_tree.identify_region(event.x, event.y) != "cell":
            return
        if self.resource_tree.identify_column(event.x) != "#2":
            return
        row_id = self.resource_tree.identify_row(event.y)
        if not row_id or row_id not in self.resource_rows:
            return
        self.resource_tree.selection_set(row_id)
        self.resource_tree.focus(row_id)
        self.app.after_idle(self.open_selected)

    def copy_selected(self) -> None:
        try:
            row = self._selected_resource()
        except ValueError as exc:
            messagebox.showwarning("请选择网址", str(exc), parent=self.app)
            return
        self.app.clipboard_clear()
        self.app.clipboard_append(str(row["url"]))
        self.app.update_idletasks()
        self.status_var.set("已复制")

    def open_selected(self) -> None:
        try:
            row = self._selected_resource()
        except ValueError as exc:
            messagebox.showwarning("请选择网址", str(exc), parent=self.app)
            return
        self.open_url(
            str(row["url"]),
            trust_level=str(row.get("trust_level") or "C"),
            category=str(row.get("category") or ""),
            source_name=str(row.get("name") or ""),
        )

    def open_url(
        self,
        url: str,
        *,
        trust_level: str = "C",
        category: str = "用户分享",
        source_name: str = "用户分享链接",
        auto_capture_page: bool = False,
    ) -> None:
        InternalWebBrowser(
            self.app,
            initial_url=str(url),
            learning_service=self.learning_service,
            runtime_repository=self.runtime_repository,
            submit_background=self.submit_background,
            trust_level=str(trust_level or "C"),
            category=str(category or "用户分享"),
            source_name=str(source_name or "用户分享链接"),
            on_candidate_created=self._refresh_candidates,
            auto_capture_page=bool(auto_capture_page),
        )

    def ai_read_selected(self) -> None:
        try:
            row = self._selected_resource()
        except ValueError as exc:
            messagebox.showwarning("请选择网址", str(exc), parent=self.app)
            return
        self.status_var.set("正在后台读取网页并生成候选知识……")

        def done(result: dict[str, Any]) -> None:
            self.status_var.set(
                f"AI阅读完成：候选知识 #{result['knowledge_candidate_id']}，等待人工审核"
            )
            self._refresh_candidates()

        def failed(error: Exception) -> None:
            self.status_var.set(f"网页读取失败：{error}")
            messagebox.showerror("网页读取失败", str(error), parent=self.app)

        self.submit_background(
            lambda: self.learning_service.read_url(
                str(row["url"]), target_library="GUIDE",
                source_trust_level=str(row.get("trust_level") or "C"),
                category=str(row.get("category") or ""),
                origin_url=str(row["url"]),
            ),
            done,
            failed,
        )

    def toggle_favorite(self) -> None:
        try:
            row = self._selected_resource()
        except ValueError as exc:
            messagebox.showwarning("请选择网址", str(exc), parent=self.app)
            return
        self.runtime_repository.set_website_favorite(
            int(row["website_resource_id"]), not bool(row.get("favorite"))
        )
        self.refresh()

    def add_website(self) -> None:
        name = simpledialog.askstring("添加网址", "网址名称：", parent=self.app)
        if not name:
            return
        url = simpledialog.askstring("添加网址", "网址（HTTP/HTTPS）：", parent=self.app)
        if not url:
            return
        category = simpledialog.askstring("添加网址", "分类：", initialvalue="用户网址", parent=self.app) or "用户网址"
        purpose = simpledialog.askstring("添加网址", "用途：", parent=self.app) or ""
        trust = simpledialog.askstring(
            "添加网址", "可信等级（S/A/B/C）：", initialvalue="C", parent=self.app
        ) or "C"
        try:
            self.runtime_repository.add_website_resource(
                {"name": name, "url": url, "category": category, "purpose": purpose, "trust_level": trust}
            )
        except Exception as exc:
            messagebox.showerror("添加失败", str(exc), parent=self.app)
            return
        self.status_var.set("网址已添加；尚未读取网页内容")
        self.refresh()

    def review(self, approve: bool) -> None:
        try:
            row = self._selected_candidate()
        except ValueError as exc:
            messagebox.showwarning("请选择候选", str(exc), parent=self.app)
            return
        if row.get("status") not in {"PENDING", "PENDING_CONFLICT"}:
            messagebox.showinfo("无需重复审核", "该候选已经审核。", parent=self.app)
            return
        if not messagebox.askyesno(
            "确认审核",
            "加入正式知识上下文？" if approve else "确认拒绝这条网页知识候选？",
            parent=self.app,
        ):
            return
        result = self.learning_service.review(
            int(row["knowledge_candidate_id"]), approve=approve,
            note="用户在网址资源库人工审核",
        )
        self.status_var.set(f"候选 #{row['knowledge_candidate_id']} 已更新为 {result['status']}")
        self._refresh_candidates()

    def select_all_candidates(self) -> None:
        pending = [
            iid for iid, row in self.candidate_rows.items()
            if row.get("status") in {"PENDING", "PENDING_CONFLICT", "MERGED_PREVIEW"}
        ]
        self.candidate_tree.selection_set(pending)
        self.status_var.set(f"已选择{len(pending)}篇待审核主知识文档")

    def keep_as_reference(self) -> None:
        try:
            row = self._selected_candidate()
        except ValueError as exc:
            messagebox.showwarning("请选择候选", str(exc), parent=self.app)
            return
        if row.get("status") not in {"PENDING", "PENDING_CONFLICT"}:
            messagebox.showinfo("无需重复审核", "该文档已经审核。", parent=self.app)
            return
        if not messagebox.askyesno(
            "仅保存参考", "确认整篇保存为参考资料，不作为正式规则依据？", parent=self.app
        ):
            return
        self.runtime_repository.keep_knowledge_candidate_as_reference(
            int(row["knowledge_candidate_id"]), note="用户在网址资源库仅保存参考"
        )
        self.status_var.set(f"文档 #{row['knowledge_candidate_id']} 已整篇保存为参考")
        self._refresh_candidates()

    def keep_as_reference_batch(self) -> None:
        rows = [self.candidate_rows[iid] for iid in self.candidate_tree.selection() if iid in self.candidate_rows]
        rows = [row for row in rows if row.get("status") in {"PENDING", "MERGED_PREVIEW"}]
        if not rows:
            messagebox.showwarning("请选择文档", "请先选择待审核主知识文档。", parent=self.app)
            return
        if not messagebox.askyesno("仅保存参考", f"确认将选中的{len(rows)}篇文档仅保存为参考？", parent=self.app):
            return
        for row in rows:
            self.runtime_repository.keep_knowledge_candidate_as_reference(
                int(row["knowledge_candidate_id"]), note="用户批量仅保存参考"
            )
        self.status_var.set(f"已将{len(rows)}篇文档仅保存为参考")
        self._refresh_candidates()

    def review_batch(self, approve: bool) -> None:
        rows = [self.candidate_rows[iid] for iid in self.candidate_tree.selection() if iid in self.candidate_rows]
        rows = [row for row in rows if row.get("status") in {"PENDING", "PENDING_CONFLICT", "MERGED_PREVIEW"}]
        if not rows:
            messagebox.showwarning("请选择文档", "请先选择一篇或多篇待审核主知识文档。", parent=self.app)
            return
        action = "批量加入正式知识上下文" if approve else "批量拒绝"
        if not messagebox.askyesno("确认批量审核", f"确认{action}这{len(rows)}篇主知识文档？", parent=self.app):
            return
        ids = [int(row["knowledge_candidate_id"]) for row in rows]
        if approve:
            for value in ids:
                self.learning_service.review(value, approve=True, note="用户批量审核主知识文档")
        else:
            self.runtime_repository.review_knowledge_candidates(
                ids, decision="REJECT", note="用户批量拒绝主知识文档"
            )
        self.status_var.set(f"批量审核完成：{len(rows)}篇主知识文档")
        self._refresh_candidates()

    def delete_selected_candidates(self) -> None:
        rows = [self.candidate_rows[iid] for iid in self.candidate_tree.selection() if iid in self.candidate_rows]
        if not rows:
            messagebox.showwarning("请选择候选", "请先选择一条或多条候选知识。", parent=self.app)
            return
        if not messagebox.askyesno(
            "确认删除", f"确认删除选中的{len(rows)}条候选知识？\n这是软删除，会保留审计记录。",
            parent=self.app,
        ):
            return
        reason = simpledialog.askstring("删除原因", "请输入删除原因：", initialvalue="历史碎片或无效候选", parent=self.app)
        if reason is None:
            return
        try:
            result = self.runtime_repository.soft_delete_knowledge_candidates(
                [int(row["knowledge_candidate_id"]) for row in rows],
                reason=reason or "用户删除候选", operated_by="USER",
            )
        except Exception as exc:
            messagebox.showerror("删除失败", str(exc), parent=self.app)
            return
        self.status_var.set(f"已软删除{result['deleted']}条候选，原记录和审计均保留")
        self._refresh_candidates()

    def merge_selected_candidates(self) -> None:
        rows = [self.candidate_rows[iid] for iid in self.candidate_tree.selection() if iid in self.candidate_rows]
        if len(rows) < 2:
            messagebox.showwarning("请选择碎片", "请至少选择2条同一文章的历史碎片。", parent=self.app)
            return
        suggested_title = str(rows[0].get("title") or "合并网页知识文档")
        title = simpledialog.askstring("合并为主文档", "主知识文档标题：", initialvalue=suggested_title, parent=self.app)
        if not title:
            return
        if not messagebox.askyesno(
            "确认合并", f"将{len(rows)}条碎片整理为1篇主知识文档，并生成内部Chunk？",
            parent=self.app,
        ):
            return
        try:
            result = self.runtime_repository.merge_fragment_candidates(
                [int(row["knowledge_candidate_id"]) for row in rows], title=title, operated_by="USER"
            )
        except Exception as exc:
            messagebox.showerror("合并失败", str(exc), parent=self.app)
            return
        self.candidate_status_var.set("合并预览")
        self.candidate_page = 0
        self.status_var.set(
            f"已生成主文档 #{result['knowledge_candidate_id']}：{result['chunk_count']}个内部Chunk，等待一次整篇审核"
        )
        self._refresh_candidates()

    def view_candidate_detail(self) -> None:
        try:
            row = self._selected_candidate()
        except ValueError as exc:
            messagebox.showwarning("请选择候选", str(exc), parent=self.app)
            return
        document_id = str((row.get("structured_payload") or {}).get("document_id") or "")
        document = self.runtime_repository.get_knowledge_document(document_id) if document_id else None
        if document is None:
            messagebox.showinfo("知识详情", str(row.get("content") or row.get("summary") or "没有详情"), parent=self.app)
            return
        window = tk.Toplevel(self.app)
        window.title(f"知识文档详情 · {document.get('title')}")
        window.geometry("900x700")
        text = tk.Text(window, wrap="word", font=("Microsoft YaHei UI", 10))
        scroll = ttk.Scrollbar(window, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        lines = [
            f"标题：{document.get('title')}", f"document_id：{document_id}",
            f"来源：{document.get('source_url') or '未提供'}", f"作者：{document.get('author') or '未识别'}",
            f"内部检索片段：{len(document.get('chunks') or [])}",
            f"结构化子条目：{len(document.get('children') or [])}", "", "【章节】",
        ]
        lines.extend(f"- {row.get('title')}" for row in document.get("section_structure") or [])
        lines.extend(("", "【正文】", str(document.get("full_text") or "")))
        text.insert("1.0", "\n".join(lines))
        text.configure(state="disabled")

    def edit_candidate(self) -> None:
        try:
            row = self._selected_candidate()
        except ValueError as exc:
            messagebox.showwarning("请选择候选", str(exc), parent=self.app)
            return
        title = simpledialog.askstring(
            "编辑候选", "标题：", initialvalue=str(row.get("title") or ""), parent=self.app
        )
        if not title:
            return
        category = simpledialog.askstring(
            "编辑候选", "分类：", initialvalue=str(row.get("category") or ""), parent=self.app
        ) or ""
        summary = simpledialog.askstring(
            "编辑候选", "摘要：", initialvalue=str(row.get("summary") or ""), parent=self.app
        ) or ""
        try:
            self.runtime_repository.update_knowledge_candidate(
                int(row["knowledge_candidate_id"]), title=title, summary=summary, category=category
            )
        except Exception as exc:
            messagebox.showerror("编辑失败", str(exc), parent=self.app)
            return
        self.status_var.set("候选内容已修改，仍处于待审核状态")
        self._refresh_candidates()

    def _selected_candidate(self) -> dict[str, Any]:
        selection = self.candidate_tree.selection()
        if not selection:
            raise ValueError("请先选择一条网页知识候选")
        return self.candidate_rows[selection[0]]

    def view_candidate_image(self) -> None:
        try:
            row = self._selected_candidate()
        except ValueError as exc:
            messagebox.showwarning("请选择候选", str(exc), parent=self.app)
            return
        images = self.runtime_repository.list_candidate_capture_images(
            int(row["knowledge_candidate_id"])
        )
        # Canvas/OCR/long-screenshot captures may have no standalone image URL.
        # Their visual evidence is still bound to the candidate through
        # structured_payload.screenshot_refs, so expose it through the same
        # review button instead of reporting that the candidate has no image.
        existing_paths = candidate_visual_evidence_paths(row, images)
        if not existing_paths:
            messagebox.showinfo("没有绑定图片", "该候选没有可查看的本地采集图片。", parent=self.app)
            return
        os.startfile(existing_paths[0])
        self.status_var.set(f"已打开第1张图片；该知识共绑定{len(existing_paths)}张图片/截图证据")

    def open_candidate_source(self) -> None:
        try:
            row = self._selected_candidate()
        except ValueError as exc:
            messagebox.showwarning("请选择候选", str(exc), parent=self.app)
            return
        sources = row.get("sources") or []
        source_url = next(
            (str(source.get("source_url") or "") for source in sources if source.get("source_url")),
            "",
        )
        if not source_url:
            messagebox.showinfo("没有来源网址", "该候选没有可打开的来源URL。", parent=self.app)
            return
        InternalWebBrowser(
            self.app,
            initial_url=source_url,
            learning_service=self.learning_service,
            runtime_repository=self.runtime_repository,
            submit_background=self.submit_background,
            trust_level=str(row.get("source_trust_level") or "C"),
            category=str(row.get("category") or ""),
            source_name=str(row.get("source_name") or ""),
            on_candidate_created=self._refresh_candidates,
        )
