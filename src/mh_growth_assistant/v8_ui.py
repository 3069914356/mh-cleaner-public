from __future__ import annotations

import re
import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Callable

from .v8_advisor import (
    format_memory_center,
    format_review_center,
    format_v8_operating_summary,
)
from .structured_text_table import StructuredTextTable


class V8AdvisorUI:
    """Three lightweight V8 views backed by the existing advisor services."""

    def __init__(
        self,
        root,
        *,
        orchestrator,
        memory_service,
        operations_service,
        operations_management_service=None,
        review_service,
        current_group: Callable[[], int | None],
        submit_background,
    ) -> None:
        self.root = root
        self.orchestrator = orchestrator
        self.memory_service = memory_service
        self.operations_service = operations_service
        self.operations_management_service = operations_management_service
        self.review_service = review_service
        self.current_group = current_group
        self.submit_background = submit_background
        self._busy: set[str] = set()
        self._memory_rows: dict[str, dict[str, Any]] = {}
        self.operations_frame = self._build_operations_page()
        self.memory_frame = self._build_memory_page()
        self.review_frame = self._build_review_page()

    @staticmethod
    def _readable_text(parent) -> tk.Text:
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, pady=(10, 0))
        text = tk.Text(
            frame,
            wrap="word",
            relief="solid",
            borderwidth=1,
            padx=12,
            pady=10,
            font=("Microsoft YaHei UI", 10),
        )
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scrollbar.set)
        text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        text.configure(state="disabled")
        return text

    @staticmethod
    def _set_text(widget: tk.Text | StructuredTextTable, value: str) -> None:
        if isinstance(widget, StructuredTextTable):
            widget.set_text(value)
            return
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")

    def _group(self) -> int | None:
        group_id = self.current_group()
        return int(group_id) if group_id is not None else None

    def _build_operations_page(self) -> ttk.Frame:
        frame = ttk.Frame(self.root.notebook, padding=16)
        self.root.notebook.add(frame, text="AI经营中心")
        heading = ttk.Frame(frame)
        heading.pack(fill="x")
        ttk.Label(
            heading,
            text="AI经营中心",
            font=("Microsoft YaHei UI", 17, "bold"),
        ).pack(side="left")
        ttk.Button(
            heading, text="重新分析", command=lambda: self.refresh_operations(force=True)
        ).pack(side="right", padx=(8, 0))
        ttk.Button(
            heading,
            text="经营与物价资料",
            command=lambda: self.root._open_knowledge_module("MARKET"),
        ).pack(side="right", padx=(8, 0))
        ttk.Button(
            heading, text="记录经营数据", command=self._open_metric_dialog
        ).pack(side="right")
        if self.operations_management_service is not None:
            ttk.Button(
                heading, text="导入经营数据", command=self._import_operating_data
            ).pack(side="right", padx=(0, 8))
            ttk.Button(
                heading, text="经营数据历史", command=self._open_operating_history
            ).pack(side="right", padx=(0, 8))
        ttk.Label(
            frame,
            text="总顾问汇总五开、投资、装备和数据分析意见；预测与事实分层展示。",
            foreground="#5b6570",
        ).pack(fill="x", pady=(6, 0))
        self.operations_status = tk.StringVar(value="等待读取当前五开组合。")
        ttk.Label(frame, textvariable=self.operations_status, foreground="#2563a6").pack(
            fill="x", pady=(8, 0)
        )
        self.operations_text = StructuredTextTable(frame, height=19)
        self.operations_text.pack(fill="both", expand=True, pady=(10, 0))
        return frame

    def _build_memory_page(self) -> ttk.Frame:
        frame = ttk.Frame(self.root.notebook, padding=16)
        self.root.notebook.add(frame, text="长期记忆中心")
        heading = ttk.Frame(frame)
        heading.pack(fill="x")
        ttk.Label(
            heading,
            text="长期记忆中心",
            font=("Microsoft YaHei UI", 17, "bold"),
        ).pack(side="left")
        for label, command in (
            ("新增目标候选", self._create_goal_candidate),
            ("编辑", self._edit_memory),
            ("确认", lambda: self._transition_memory("CONFIRM")),
            ("撤销", lambda: self._transition_memory("REVOKE")),
            ("删除", lambda: self._transition_memory("DELETE")),
            ("刷新", self.refresh_memory),
        ):
            ttk.Button(heading, text=label, command=command).pack(side="right", padx=(6, 0))
        ttk.Label(
            frame,
            text="候选不会影响顾问建议；只有你明确确认的记忆才进入分析上下文。",
            foreground="#8a4b08",
        ).pack(fill="x", pady=(6, 8))
        self.memory_status = tk.StringVar(value="等待读取。")
        ttk.Label(frame, textvariable=self.memory_status, foreground="#2563a6").pack(fill="x")
        table_frame = ttk.Frame(frame)
        table_frame.pack(fill="x", pady=(8, 0))
        self.memory_tree = ttk.Treeview(
            table_frame,
            columns=("status", "category", "title", "source"),
            show="headings",
            height=11,
        )
        labels = {
            "status": "状态",
            "category": "分类",
            "title": "内容",
            "source": "来源",
        }
        widths = {"status": 90, "category": 140, "title": 420, "source": 190}
        for key in ("status", "category", "title", "source"):
            self.memory_tree.heading(key, text=labels[key])
            self.memory_tree.column(key, width=widths[key], minwidth=80, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.memory_tree.yview)
        controls = self.root._install_table_controls(
            table_frame,
            self.memory_tree,
            layout_key="long_term_memory",
            weights=(0.13, 0.18, 0.49, 0.20),
            minimums=(85, 105, 260, 125),
        )
        self.memory_tree.configure(yscrollcommand=scrollbar.set)
        controls.pack(fill="x")
        self.memory_tree.pack(side="left", fill="x", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.memory_text = StructuredTextTable(frame, height=8)
        self.memory_text.pack(fill="both", expand=True, pady=(10, 0))
        return frame

    def _build_review_page(self) -> ttk.Frame:
        frame = ttk.Frame(self.root.notebook, padding=16)
        self.root.notebook.add(frame, text="复盘中心")
        heading = ttk.Frame(frame)
        heading.pack(fill="x")
        ttk.Label(
            heading,
            text="自动复盘中心",
            font=("Microsoft YaHei UI", 17, "bold"),
        ).pack(side="left")
        self.review_period = tk.StringVar(value="DAY")
        for label, value in (("日复盘", "DAY"), ("周复盘", "WEEK"), ("月复盘", "MONTH")):
            ttk.Radiobutton(
                heading,
                text=label,
                value=value,
                variable=self.review_period,
                command=self.refresh_review,
            ).pack(side="right", padx=(8, 0))
        ttk.Label(
            frame,
            text="对比过去建议、真实执行和用户确认结果；没有结果时不虚构成功或失败。",
            foreground="#5b6570",
        ).pack(fill="x", pady=(6, 0))
        self.review_status = tk.StringVar(value="等待生成复盘。")
        ttk.Label(frame, textvariable=self.review_status, foreground="#2563a6").pack(
            fill="x", pady=(8, 0)
        )
        review_table = ttk.Frame(frame)
        review_table.pack(fill="both", expand=True, pady=(8, 0))
        columns = ("section", "account", "item", "status", "detail")
        self.review_tree = ttk.Treeview(
            review_table, columns=columns, show="headings", height=18,
        )
        for key, title, width, stretch in (
            ("section", "复盘部分", 105, False),
            ("account", "账号", 155, False),
            ("item", "建议 / 执行项目", 330, True),
            ("status", "状态", 105, False),
            ("detail", "结果 / 下一步", 330, True),
        ):
            self.review_tree.heading(key, text=title)
            self.review_tree.column(key, width=width, minwidth=75, stretch=stretch, anchor="w")
        yscroll = ttk.Scrollbar(review_table, orient="vertical", command=self.review_tree.yview)
        controls = self.root._install_table_controls(
            review_table,
            self.review_tree,
            layout_key="automatic_review",
            weights=(0.12, 0.17, 0.30, 0.12, 0.29),
            minimums=(90, 120, 190, 90, 190),
        )
        self.review_tree.configure(yscrollcommand=yscroll.set)
        controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.review_tree.grid(row=1, column=0, sticky="nsew")
        yscroll.grid(row=1, column=1, sticky="ns")
        review_table.columnconfigure(0, weight=1)
        review_table.rowconfigure(1, weight=1)
        # Keep the old read-only text target for exports/internal compatibility;
        # the visible review is the structured table above.
        self.review_text = tk.Text(frame)
        return frame

    def _populate_review_table(self, payload: dict[str, Any]) -> None:
        for item_id in self.review_tree.get_children():
            self.review_tree.delete(item_id)
        status_labels = {
            "NOT_STARTED": "未开始", "IN_PROGRESS": "进行中", "PAUSED": "已暂停",
            "COMPLETED": "已完成", "CANCELLED": "已取消",
        }
        def account_from(row: dict[str, Any], *texts: Any) -> str:
            explicit = str(row.get("account_label") or "").strip()
            if explicit:
                return explicit
            joined = " ".join(str(value or "") for value in texts)
            matched = re.search(r"([1-6]号\s*[^：:｜，。\s]{1,18})", joined)
            return matched.group(1) if matched else "账号归属未记录（旧记录）"

        for row in payload.get("past_advice") or []:
            if isinstance(row, dict):
                project = row.get("action") or row.get("project") or "未命名建议"
                detail = row.get("reason") or row.get("evidence") or "等待执行反馈"
                account = account_from(row, project, detail)
            else:
                project, detail, account = str(row), "等待执行反馈", "账号归属未记录（旧记录）"
            self.root._insert_wrapped_tree_row(
                self.review_tree,
                ("过去建议", account, project, "建议", detail),
                (10, 15, 27, 10, 27),
            )
        for row in payload.get("actual_execution") or []:
            raw_status = str(row.get("status") or "").upper()
            self.root._insert_wrapped_tree_row(
                self.review_tree,
                (
                    "实际执行", row.get("account_label") or "账号归属未记录（旧记录）",
                    row.get("task") or "未命名执行项",
                    status_labels.get(raw_status, row.get("status") or "待确认"),
                    row.get("updated_at") or "更新时间未记录",
                ),
                (10, 15, 27, 10, 27),
            )
        result = dict(payload.get("result") or {})
        self.root._insert_wrapped_tree_row(
            self.review_tree,
            (
                "结果判断", "全队", "用户确认结果",
                f"{int(result.get('confirmed_outcomes') or 0)}条",
                payload.get("evaluation") or "等待真实执行结果",
            ),
            (10, 15, 27, 10, 27),
        )
        for row in payload.get("next_adjustment") or []:
            if isinstance(row, dict):
                text = row.get("text") or "等待真实执行结果后再调整路线"
                account = account_from(row, text)
            else:
                account, text = "账号归属未记录（旧记录）", str(row)
            self.root._insert_wrapped_tree_row(
                self.review_tree,
                ("下一步调整", account, text, "待核对", "完成后重新复盘"),
                (10, 15, 27, 10, 27),
            )
        if not self.review_tree.get_children():
            self.root._insert_wrapped_tree_row(
                self.review_tree,
                ("复盘", "—", "当前周期没有记录", "无", "不会虚构执行结果"),
                (10, 15, 27, 10, 27),
            )

    def refresh_operations(self, *, force: bool = False) -> None:
        group_id = self._group()
        if group_id is None:
            self.operations_status.set("请先选择五开组合。")
            return
        if "operations" in self._busy:
            return
        self._busy.add("operations")
        self.operations_status.set("正在后台读取摘要并交叉复核；页面仍可操作……")

        def worker():
            return self.orchestrator.build(group_id, force=force, persist=True)

        def completed(payload):
            self._busy.discard("operations")
            self._set_text(self.operations_text, format_v8_operating_summary(payload))
            self.operations_status.set(
                f"分析完成｜{payload.get('generated_at') or ''}｜只写分析记录，不改账号事实"
            )

        def failed(exc):
            self._busy.discard("operations")
            self.operations_status.set(f"经营分析失败：{exc}")

        self.submit_background(worker, completed, failed)

    def refresh_memory(self) -> None:
        group_id = self._group()
        if group_id is None:
            self.memory_status.set("请先选择五开组合。")
            return
        try:
            payload = self.memory_service.build(group_id)
        except Exception as exc:
            self.memory_status.set(f"长期记忆读取失败：{exc}")
            return
        self._set_text(self.memory_text, format_memory_center(payload))
        self._memory_rows.clear()
        for item in self.memory_tree.get_children():
            self.memory_tree.delete(item)
        rows = [
            *(payload.get("candidates") or {}).get("registry", []),
            *self.memory_service.repository.list_long_term_memories(group_id, limit=500),
        ]
        seen: set[int] = set()
        for row in rows:
            memory_id = int(row.get("memory_id") or 0)
            if memory_id <= 0 or memory_id in seen:
                continue
            seen.add(memory_id)
            item_id = str(memory_id)
            self._memory_rows[item_id] = {**dict(row), "row_type": "REGISTRY"}
            status_label = {
                "CANDIDATE": "待确认",
                "CONFIRMED": "已确认",
                "ABANDONED": "已废弃",
            }.get(str(row.get("status") or ""), str(row.get("status") or ""))
            category_label = {
                "FIXED_PREFERENCE": "固定偏好",
                "HISTORICAL_DECISION": "历史决策",
                "AI_CORRECTION": "AI纠错",
                "LONG_TERM_GOAL": "长期目标",
            }.get(
                str(row.get("memory_category") or ""),
                str(row.get("memory_category") or ""),
            )
            self.memory_tree.insert(
                "",
                "end",
                iid=item_id,
                values=(
                    status_label, category_label, row.get("title"),
                    row.get("source_type"),
                ),
            )
        for index, row in enumerate(payload.get("system_user_rules") or [], 1):
            item_id = f"legacy:{int(row.get('legacy_memory_id') or 0)}:{index}"
            self._memory_rows[item_id] = {**dict(row), "row_type": "LEGACY_RULE"}
            self.memory_tree.insert(
                "", "end", iid=item_id,
                values=(
                    "已确认", "现有助手规则", f"{row.get('title')}：{row.get('content')}",
                    "原有AI长期记忆",
                ),
            )
        for row in payload.get("fixed_preferences") or []:
            if row.get("memory_id"):
                continue
            profile_id = int(row.get("profile_id") or 0)
            item_id = f"profile:{profile_id}"
            self._memory_rows[item_id] = {**dict(row), "row_type": "PROFILE"}
            self.memory_tree.insert(
                "", "end", iid=item_id,
                values=(
                    "已确认", "固定偏好/规则",
                    row.get("preference") or row.get("title") or "未命名偏好",
                    row.get("source") or "用户画像",
                ),
            )
        for row in payload.get("historical_decisions") or []:
            decision_id = int(row.get("user_decision_id") or 0)
            item_id = f"decision:{decision_id}"
            self._memory_rows[item_id] = {**dict(row), "row_type": "DECISION"}
            self.memory_tree.insert(
                "", "end", iid=item_id,
                values=(
                    "历史", "历史决策",
                    row.get("recommendation") or row.get("reason") or "未命名决策",
                    "用户决策记录",
                ),
            )
        for row in payload.get("ai_corrections") or []:
            error_id = int(row.get("error_case_id") or 0)
            item_id = f"correction:{error_id}"
            self._memory_rows[item_id] = {**dict(row), "row_type": "CORRECTION"}
            self.memory_tree.insert(
                "", "end", iid=item_id,
                values=(
                    "已确认", "AI纠错规则",
                    row.get("user_correction") or row.get("final_result") or row.get("question"),
                    "AI纠错记录",
                ),
            )
        for row in payload.get("requirement_history") or []:
            message_id = int(row.get("message_id") or 0)
            item_id = f"history:{message_id}"
            self._memory_rows[item_id] = {**dict(row), "row_type": "CHAT_REQUIREMENT"}
            self.memory_tree.insert(
                "", "end", iid=item_id,
                values=("历史线索", "待整理要求", row.get("content"), "AI对话历史"),
            )
        self.memory_status.set(
            f"已确认规则{len(payload.get('system_user_rules') or [])}项｜"
            f"已确认目标{len(payload.get('long_term_goals') or [])}项｜"
            f"待确认{(payload.get('candidates') or {}).get('count') or 0}项｜"
            f"历史要求线索{len(payload.get('requirement_history') or [])}项"
        )

    def refresh_review(self) -> None:
        group_id = self._group()
        if group_id is None:
            self.review_status.set("请先选择五开组合。")
            return
        if "review" in self._busy:
            return
        self._busy.add("review")
        period = self.review_period.get()
        self.review_status.set("正在后台生成复盘……")

        def worker():
            return self.review_service.build(group_id, period_type=period, persist=True)

        def completed(payload):
            self._busy.discard("review")
            self._populate_review_table(dict(payload))
            self._set_text(self.review_text, format_review_center(payload))
            self.review_status.set("复盘完成｜只有用户确认结果参与质量判断")

        def failed(exc):
            self._busy.discard("review")
            self.review_status.set(f"复盘失败：{exc}")

        self.submit_background(worker, completed, failed)

    def _selected_memory(self) -> dict[str, Any] | None:
        selected = self.memory_tree.selection()
        return self._memory_rows.get(selected[0]) if selected else None

    def _transition_memory(self, action: str) -> None:
        row = self._selected_memory()
        if row is None:
            messagebox.showinfo("长期记忆", "请先选择一条长期记忆。", parent=self.root)
            return
        if row.get("row_type") != "REGISTRY" or not row.get("memory_id"):
            messagebox.showinfo(
                "长期记忆",
                "这是一条历史来源记录，不能直接改变状态。可点击“编辑”整理成候选，再由你确认。",
                parent=self.root,
            )
            return
        labels = {"CONFIRM": "确认", "REVOKE": "撤销", "DELETE": "删除"}
        if not messagebox.askyesno(
            f"{labels[action]}长期记忆",
            f"确认{labels[action]}：{row.get('title')}？\n\n操作会保留审计历史。",
            parent=self.root,
        ):
            return
        try:
            if action == "CONFIRM":
                self.memory_service.confirm(int(row["memory_id"]))
            elif action == "REVOKE":
                self.memory_service.revoke(int(row["memory_id"]))
            else:
                self.memory_service.delete(int(row["memory_id"]))
        except Exception as exc:
            messagebox.showerror("长期记忆", str(exc), parent=self.root)
            return
        self.refresh_memory()

    @staticmethod
    def _editable_memory_text(row: dict[str, Any]) -> str:
        raw_content = row.get("content")
        if isinstance(raw_content, dict):
            content = dict(raw_content)
        else:
            content = {"text": str(raw_content or "")}
        for key in ("text", "rule", "preference", "goal", "decision", "correction"):
            if content.get(key):
                return str(content[key])
        return str(
            row.get("preference")
            or row.get("user_correction")
            or row.get("recommendation")
            or row.get("reason")
            or row.get("content")
            or row.get("title")
            or ""
        )

    def _edit_memory(self) -> None:
        row = self._selected_memory()
        if row is None:
            messagebox.showinfo("长期记忆", "请先选择要整理或修改的内容。", parent=self.root)
            return
        self._open_memory_candidate_editor(
            initial_text=self._editable_memory_text(row),
            supersedes_memory_id=(
                int(row["memory_id"])
                if row.get("row_type") == "REGISTRY" and row.get("memory_id") else None
            ),
        )

    def _create_goal_candidate(self) -> None:
        self._open_memory_candidate_editor()

    def _open_memory_candidate_editor(
        self,
        *,
        initial_text: str = "",
        supersedes_memory_id: int | None = None,
    ) -> None:
        group_id = self._group()
        if group_id is None:
            messagebox.showinfo("长期记忆", "请先选择五开组合。", parent=self.root)
            return
        window = tk.Toplevel(self.root)
        window.title("编辑长期记忆候选" if initial_text else "新增长期记忆候选")
        window.transient(self.root)
        window.grab_set()
        window.geometry("640x360")
        body = ttk.Frame(window, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(
            body,
            text=(
                "直接写你希望助手长期记住的要求、规则、决定或目标。\n"
                "系统会自动判断分类；先保存为候选，只有你再次确认后才影响顾问建议。"
            ),
            foreground="#5b6570",
            justify="left",
        ).grid(row=0, column=0, sticky="w")
        content = tk.Text(body, height=10, wrap="word")
        content.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        if initial_text:
            content.insert("1.0", initial_text)
        classification_var = tk.StringVar(value="分类：输入后保存时自动判断")
        ttk.Label(body, textvariable=classification_var, foreground="#2563a6").grid(
            row=2, column=0, sticky="w", pady=(8, 0)
        )
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)

        def save():
            raw_content = content.get("1.0", "end").strip()
            if not raw_content:
                messagebox.showwarning("长期记忆", "请输入要记住的内容。", parent=window)
                return
            parsed = self.memory_service.classify_natural_memory(raw_content)
            classification_var.set(
                f"分类：{parsed['category_label']}｜{parsed['reason']}"
            )
            if not messagebox.askyesno(
                "确认候选分类",
                f"系统判断为：{parsed['category_label']}\n\n{raw_content}\n\n"
                "确认保存为待确认候选？保存后仍不会立即影响AI分析。",
                parent=window,
            ):
                return
            self.memory_service.create_natural_candidate(
                group_id,
                raw_content,
                source_ref_id=f"memory-ui-{date.today().isoformat()}-{id(window)}",
                supersedes_memory_id=supersedes_memory_id,
            )
            window.destroy()
            self.refresh_memory()

        buttons = ttk.Frame(body)
        buttons.grid(row=3, column=0, sticky="e", pady=(14, 0))
        ttk.Button(buttons, text="取消", command=window.destroy).pack(side="right")
        ttk.Button(buttons, text="保存为候选", command=save).pack(side="right", padx=(0, 8))
        content.focus_set()

    def _open_metric_dialog(self) -> None:
        group_id = self._group()
        if group_id is None:
            messagebox.showinfo("经营数据", "请先选择五开组合。", parent=self.root)
            return
        window = tk.Toplevel(self.root)
        window.title("记录已确认经营数据")
        window.transient(self.root)
        window.grab_set()
        window.geometry("600x520")
        body = ttk.Frame(window, padding=16)
        body.pack(fill="both", expand=True)
        fields = (
            ("metric_date", "日期", date.today().isoformat()),
            ("daily_income_game_coin_wan", "当日收益（万游戏币）", ""),
            ("input_cost_game_coin_wan", "投入成本（万游戏币）", ""),
            ("activity_income_game_coin_wan", "活动收益（万游戏币）", ""),
            ("resource_consumption_game_coin_wan", "资源消耗（万游戏币）", ""),
            ("time_minutes", "投入时间（分钟）", ""),
            ("efficiency_score", "效率评分（0-100）", ""),
            ("resource_detail", "资源消耗说明", ""),
            ("source_evidence", "来源证据/备注", ""),
            ("note", "备注", ""),
        )
        entries: dict[str, ttk.Entry] = {}
        for index, (key, label, initial) in enumerate(fields):
            ttk.Label(body, text=label).grid(row=index, column=0, sticky="w", pady=5)
            entry = ttk.Entry(body)
            entry.insert(0, initial)
            entry.grid(row=index, column=1, sticky="ew", padx=(10, 0), pady=5)
            entries[key] = entry
        body.columnconfigure(1, weight=1)

        def save():
            payload: dict[str, Any] = {
                "metric_date": entries["metric_date"].get().strip(),
                "note": entries["note"].get().strip(),
            }
            for key in (
                "daily_income_game_coin_wan", "input_cost_game_coin_wan",
                "activity_income_game_coin_wan", "resource_consumption_game_coin_wan",
                "time_minutes", "efficiency_score",
            ):
                value = entries[key].get().strip()
                if value:
                    try:
                        payload[key] = float(value)
                    except ValueError:
                        messagebox.showwarning("经营数据", f"{key}必须是数字。", parent=window)
                        return
            resource_detail = entries["resource_detail"].get().strip()
            if resource_detail:
                payload["resource_consumption"] = {"description": resource_detail}
            evidence = entries["source_evidence"].get().strip()
            if evidence:
                payload["source_evidence"] = [{"description": evidence}]
            try:
                self.operations_service.record_confirmed(group_id, **payload)
            except Exception as exc:
                messagebox.showerror("经营数据", str(exc), parent=window)
                return
            window.destroy()
            self.refresh_operations(force=True)

        buttons = ttk.Frame(body)
        buttons.grid(row=len(fields), column=1, sticky="e", pady=(14, 0))
        ttk.Button(buttons, text="取消", command=window.destroy).pack(side="right")
        ttk.Button(buttons, text="确认保存", command=save).pack(side="right", padx=(0, 8))

    def _import_operating_data(self) -> None:
        group_id = self._group()
        if group_id is None or self.operations_management_service is None:
            messagebox.showinfo("经营数据", "请先选择五开组合。", parent=self.root)
            return
        path = filedialog.askopenfilename(
            parent=self.root,
            title="导入经营数据",
            filetypes=(
                ("经营数据", "*.xlsx *.csv *.json"),
                ("Excel", "*.xlsx"), ("CSV", "*.csv"), ("JSON", "*.json"),
            ),
        )
        if not path:
            return
        if "operations_import" in self._busy:
            return
        self._busy.add("operations_import")
        self.operations_status.set("正在后台读取并校验经营数据；尚未写入……")

        def worker():
            return self.operations_management_service.preview_file(
                path, default_group_id=group_id
            )

        def completed(preview):
            self._busy.discard("operations_import")
            errors = list(preview.get("errors") or [])
            if errors:
                messagebox.showwarning(
                    "导入校验未通过",
                    "\n".join(f"第{item['row']}行：{item['message']}" for item in errors[:20]),
                    parent=self.root,
                )
                self.operations_status.set(f"导入未保存｜发现{len(errors)}项错误")
                return
            rows = list(preview.get("rows") or [])
            duplicates = len(preview.get("duplicate_rows") or [])
            confirmed = sum(1 for row in rows if row.get("confirmed"))
            if not messagebox.askyesno(
                "确认导入经营数据",
                f"校验通过{len(rows)}条，其中已确认{confirmed}条；文件内重复{duplicates}条。\n\n"
                "未确认记录不会进入正式利润。是否写入已确认记录？",
                parent=self.root,
            ):
                self.operations_status.set("已取消导入，未写入数据。")
                return
            self.operations_status.set("正在后台保存已确认经营数据……")

            def save_worker():
                return self.operations_management_service.confirm_rows(
                    preview, source=f"IMPORT_{str(path).rsplit('.', 1)[-1].upper()}"
                )

            def saved(result):
                self.operations_status.set(
                    f"导入完成｜新增{result['saved_count']}条｜重复跳过{result['duplicate_count']}条｜"
                    f"未确认跳过{result['skipped_unconfirmed_count']}条"
                )
                self.refresh_operations(force=True)

            self.submit_background(save_worker, saved, failed)

        def failed(exc):
            self._busy.discard("operations_import")
            self.operations_status.set(f"经营数据导入失败：{exc}")

        self.submit_background(worker, completed, failed)

    def _open_operating_history(self) -> None:
        group_id = self._group()
        service = self.operations_management_service
        if group_id is None or service is None:
            messagebox.showinfo("经营数据", "请先选择五开组合。", parent=self.root)
            return
        window = tk.Toplevel(self.root)
        window.title("经营数据历史与修改记录")
        window.transient(self.root)
        window.geometry("980x560")
        body = ttk.Frame(window, padding=12)
        body.pack(fill="both", expand=True)
        tree = ttk.Treeview(
            body,
            columns=("id", "date", "revision", "activity", "income", "status", "source"),
            show="headings", selectmode="browse",
        )
        for key, title, width in (
            ("id", "记录", 70), ("date", "日期", 100), ("revision", "版本", 60),
            ("activity", "活动", 160), ("income", "游戏币收入", 110),
            ("status", "状态", 90), ("source", "来源", 180),
        ):
            tree.heading(key, text=title)
            tree.column(key, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="left", fill="y")
        rows = service.repository.list_managed_operating_metrics(
            group_id, include_void=True, limit=5000
        )
        by_id: dict[str, dict[str, Any]] = {}
        for row in rows:
            iid = str(row["operating_metric_id"])
            by_id[iid] = row
            tree.insert(
                "", "end", iid=iid,
                values=(
                    iid, row.get("metric_date"), row.get("revision_no"),
                    row.get("activity_name"), row.get("daily_income_game_coin_wan"),
                    row.get("data_status") or "CONFIRMED", row.get("source"),
                ),
            )
        actions = ttk.Frame(body)
        actions.pack(side="right", fill="y", padx=(12, 0))

        def selected() -> dict[str, Any] | None:
            keys = tree.selection()
            return by_id.get(keys[0]) if keys else None

        def revise_income():
            row = selected()
            if row is None:
                messagebox.showinfo("修改经营数据", "请先选择一条记录。", parent=window)
                return
            value = simpledialog.askfloat(
                "修改经营数据", "新的游戏币收入（万）：",
                initialvalue=row.get("daily_income_game_coin_wan"), minvalue=0,
                parent=window,
            )
            if value is None:
                return
            service.revise(
                int(row["operating_metric_id"]),
                {"group_id": group_id, "daily_income_game_coin_wan": value},
            )
            window.destroy()
            self._open_operating_history()

        def void_record():
            row = selected()
            if row is None:
                messagebox.showinfo("作废经营数据", "请先选择一条记录。", parent=window)
                return
            reason = simpledialog.askstring(
                "作废经营数据", "请输入作废原因：", parent=window
            )
            if not reason:
                return
            if not messagebox.askyesno(
                "确认作废", "作废不会物理删除，历史将永久保留。是否继续？", parent=window
            ):
                return
            service.void(
                int(row["operating_metric_id"]), group_id=group_id, reason=reason
            )
            window.destroy()
            self._open_operating_history()

        ttk.Button(actions, text="修改收入并保留历史", command=revise_income).pack(fill="x")
        ttk.Button(actions, text="作废记录", command=void_record).pack(fill="x", pady=(8, 0))
        ttk.Button(actions, text="关闭", command=window.destroy).pack(fill="x", pady=(24, 0))
