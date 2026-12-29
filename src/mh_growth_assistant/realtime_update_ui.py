from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Any

from .realtime_update import (
    CHARACTER_ATTRIBUTE_FIELDS,
    CULTIVATION_FIELDS,
    OPERATION_LABELS,
    RealtimeUpdateService,
    format_realtime_preview,
)
from .repository import ValidationError
from .structured_text_table import StructuredTextTable


OPERATION_CODES = {label: code for code, label in OPERATION_LABELS.items()}
CHARACTER_FIELD_LABELS = {value: key for key, value in CHARACTER_ATTRIBUTE_FIELDS.items()}
CULTIVATION_FIELD_LABELS = {value: key for key, value in CULTIVATION_FIELDS.items()}


class RealtimeUpdateUI:
    """Preview-and-confirm page for daily natural-language account updates."""

    def __init__(self, owner: Any):
        self.owner = owner
        self.service = RealtimeUpdateService(
            owner.repository,
            owner.analysis_repository,
            getattr(owner, "asset_flow_service", None),
        )
        self.prepared: dict[str, Any] | None = None
        self.preview: dict[str, Any] | None = None
        self.account_display_to_id: dict[str, int] = {}
        self.target_display_to_key: dict[str, str] = {}
        self.tab = ttk.Frame(owner.notebook, padding=12)
        owner.notebook.add(self.tab, text="18. 实时更新")
        self._build()

    def _run(self, action) -> None:
        try:
            action()
        except (ValidationError, ValueError) as exc:
            messagebox.showwarning("请核对更新内容", str(exc), parent=self.owner)
        except Exception as exc:
            messagebox.showerror("更新失败", f"发生未预期错误：{exc}", parent=self.owner)

    def _build(self) -> None:
        pane = ttk.Panedwindow(self.tab, orient="vertical")
        pane.pack(fill="both", expand=True)
        work = ttk.LabelFrame(
            pane, text="快速更新账号（识别 → 预览 → 用户确认）", padding=10
        )
        history = ttk.LabelFrame(pane, text="更新历史（不可覆盖、不可删除）", padding=8)
        pane.add(work, weight=3)
        pane.add(history, weight=2)

        ttk.Label(
            work,
            text=(
                "示例：2号无底洞买了一双120鞋子，敏捷40，速度55，"
                "花费3000万游戏币，已经穿上。"
            ),
            foreground="#5b6570",
        ).pack(fill="x")
        input_row = ttk.Frame(work)
        input_row.pack(fill="x", pady=(6, 0))
        self.raw_text = tk.Text(
            input_row, height=4, wrap="word", font=("Microsoft YaHei UI", 10)
        )
        self.raw_text.pack(side="left", fill="x", expand=True)
        button_box = ttk.Frame(input_row)
        button_box.pack(side="left", padx=(8, 0), fill="y")
        ttk.Button(
            button_box,
            text="1. 自动识别（不写入）",
            command=lambda: self._run(self._parse),
        ).pack(fill="x")
        ttk.Button(button_box, text="清空", command=self._clear).pack(
            fill="x", pady=(6, 0)
        )

        selectors = ttk.Frame(work)
        selectors.pack(fill="x", pady=(8, 0))
        self.account_var = tk.StringVar()
        self.operation_var = tk.StringVar()
        self.target_var = tk.StringVar()
        ttk.Label(selectors, text="识别账号*").grid(row=0, column=0, sticky="e", padx=(0, 6))
        self.account_combo = ttk.Combobox(
            selectors, textvariable=self.account_var, state="readonly", width=35
        )
        self.account_combo.grid(row=0, column=1, sticky="ew", padx=(0, 12))
        ttk.Label(selectors, text="操作类型*").grid(row=0, column=2, sticky="e", padx=(0, 6))
        self.operation_combo = ttk.Combobox(
            selectors,
            textvariable=self.operation_var,
            values=tuple(OPERATION_CODES),
            state="readonly",
            width=18,
        )
        self.operation_combo.grid(row=0, column=3, sticky="ew", padx=(0, 12))
        ttk.Label(selectors, text="替换/修改目标").grid(row=0, column=4, sticky="e", padx=(0, 6))
        self.target_combo = ttk.Combobox(
            selectors, textvariable=self.target_var, state="readonly", width=30
        )
        self.target_combo.grid(row=0, column=5, sticky="ew")
        for column in (1, 3, 5):
            selectors.columnconfigure(column, weight=1)
        self.account_combo.bind("<<ComboboxSelected>>", self._selection_changed)
        self.operation_combo.bind("<<ComboboxSelected>>", self._selection_changed)

        action_row = ttk.Frame(work)
        action_row.pack(fill="x", pady=(8, 0))
        self.recognition_var = tk.StringVar(value="尚未识别，不会修改任何账号数据。")
        ttk.Label(
            action_row,
            textvariable=self.recognition_var,
            foreground="#2e74b5",
            wraplength=760,
        ).pack(side="left", fill="x", expand=True)
        self.preview_button = ttk.Button(
            action_row,
            text="2. 生成变更预览",
            state="disabled",
            command=lambda: self._run(self._build_preview),
        )
        self.preview_button.pack(side="right", padx=(8, 0))

        preview_frame = ttk.LabelFrame(work, text="变更预览与影响", padding=6)
        preview_frame.pack(fill="both", expand=True, pady=(8, 0))
        self.preview_text = StructuredTextTable(preview_frame, height=12)
        self.preview_text.pack(fill="both", expand=True)

        confirm_row = ttk.Frame(work)
        confirm_row.pack(fill="x", pady=(8, 0))
        ttk.Label(
            confirm_row,
            text="只有点击右侧确认按钮后才会生成新快照；旧快照永久保留。",
            foreground="#9a6700",
        ).pack(side="left", fill="x", expand=True)
        self.confirm_button = ttk.Button(
            confirm_row,
            text="3. 确认生成新快照",
            state="disabled",
            command=lambda: self._run(self._confirm),
        )
        self.confirm_button.pack(side="right")

        self.history_tree = ttk.Treeview(
            history,
            columns=("id", "time", "account", "operation", "before", "after", "links"),
            show="headings",
            height=8,
        )
        for key, title, width in (
            ("id", "更新ID", 70),
            ("time", "确认时间", 150),
            ("account", "账号", 145),
            ("operation", "操作", 100),
            ("before", "原快照", 90),
            ("after", "新快照", 90),
            ("links", "关联记录", 280),
        ):
            self.history_tree.heading(key, text=title)
            self.history_tree.column(key, width=width, anchor="center")
        y_scroll = ttk.Scrollbar(history, orient="vertical", command=self.history_tree.yview)
        controls = self.owner._install_table_controls(
            history,
            self.history_tree,
            layout_key="realtime_update_history",
            weights=(0.07, 0.17, 0.15, 0.11, 0.10, 0.10, 0.30),
            minimums=(60, 115, 100, 85, 75, 75, 180),
        )
        controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.history_tree.configure(yscrollcommand=y_scroll.set)
        self.history_tree.grid(row=1, column=0, sticky="nsew")
        y_scroll.grid(row=1, column=1, sticky="ns")
        history.rowconfigure(1, weight=1)
        history.columnconfigure(0, weight=1)

    def _parse(self) -> None:
        if self.owner.current_group_id is None:
            raise ValidationError("请先选择一个五开组合")
        self.prepared = self.service.prepare(
            self.raw_text.get("1.0", "end-1c"), int(self.owner.current_group_id)
        )
        self.preview = None
        candidates = self.prepared["account_candidates"]
        values: list[str] = []
        self.account_display_to_id = {}
        for account in candidates:
            display = (
                f"{account['slot_no']}号·{account['character_name']}·"
                f"{account.get('sect') or '门派未填'}｜匹配{account['match_score']}分"
            )
            values.append(display)
            self.account_display_to_id[display] = int(account["account_id"])
        self.account_combo["values"] = tuple(values)
        suggested_id = self.prepared.get("suggested_account_id")
        selected = next(
            (display for display, account_id in self.account_display_to_id.items() if account_id == suggested_id),
            "",
        )
        if not selected and self.owner.current_account_id is not None:
            selected = next(
                (
                    display
                    for display, account_id in self.account_display_to_id.items()
                    if account_id == self.owner.current_account_id
                ),
                "",
            )
        self.account_var.set(selected)
        parsed = self.prepared["parsed"]
        self.operation_var.set(OPERATION_LABELS[parsed["operation_type"]])
        self._refresh_targets()
        warning_text = "；".join(parsed["warnings"]) or "主要字段已识别"
        self.recognition_var.set(
            f"识别置信度：{parsed['confidence']}｜{warning_text}。请核对账号、操作和目标。"
        )
        self.preview_button.configure(state="normal")
        self.confirm_button.configure(state="disabled")
        self._set_preview("已识别，尚未生成变更预览。")

    def _selection_changed(self, _event=None) -> None:
        self._refresh_targets()
        self.preview = None
        self.confirm_button.configure(state="disabled")

    def _refresh_targets(self) -> None:
        self.target_display_to_key = {}
        operation = OPERATION_CODES.get(self.operation_var.get(), "")
        account_id = self.account_display_to_id.get(self.account_var.get())
        values: list[str] = []
        if operation == "MODIFY_ATTRIBUTE":
            for field, label in {**CHARACTER_FIELD_LABELS, **CULTIVATION_FIELD_LABELS}.items():
                display = f"{label}（{field}）"
                values.append(display)
                self.target_display_to_key[display] = field
        elif account_id is not None and operation in {"REPLACE_PET", "PATCH_PET", "CORRECTION", "SELL_ITEM"}:
            latest = self.owner.repository.get_latest_snapshot(account_id)
            if latest:
                parsed_kind = (self.prepared or {}).get("parsed", {}).get("item_kind")
                if operation == "REPLACE_PET" or parsed_kind == "PET":
                    for index, item in enumerate(latest.get("pets") or []):
                        display = f"宝宝：{item.get('pet_name') or f'第{index + 1}只'}"
                        values.append(display)
                        self.target_display_to_key[display] = str(index)
        self.target_combo["values"] = tuple(values)
        parsed = (self.prepared or {}).get("parsed", {})
        parsed_field = parsed.get("character_field") or parsed.get("cultivation_field")
        selected = next(
            (display for display, key in self.target_display_to_key.items() if key == parsed_field),
            values[0] if len(values) == 1 else "",
        )
        self.target_var.set(selected)

    def _build_preview(self) -> None:
        if self.prepared is None:
            raise ValidationError("请先自动识别")
        account_id = self.account_display_to_id.get(self.account_var.get())
        if account_id is None:
            raise ValidationError("账号归属不明确，请人工选择账号")
        operation = OPERATION_CODES.get(self.operation_var.get())
        target_key = self.target_display_to_key.get(self.target_var.get(), "")
        self.preview = self.service.build_preview(
            self.prepared,
            account_id,
            operation_type=operation,
            target_key=target_key,
        )
        self._set_preview(format_realtime_preview(self.preview))
        self.confirm_button.configure(state="normal")

    def _confirm(self) -> None:
        if self.preview is None:
            raise ValidationError("请先生成并核对变更预览")
        result = self.service.confirm(self.preview)
        self.confirm_button.configure(state="disabled")
        self._set_preview(
            format_realtime_preview(self.preview)
            + "\n\n【已确认完成】\n"
            + result["summary"]
        )
        allocation_reports = (
            (result.get("asset_transition") or {}).get("asset_allocation_reports") or []
        )
        if allocation_reports:
            self._set_preview(
                format_realtime_preview(self.preview)
                + "\n\n【已确认完成】\n"
                + result["summary"]
                + "\n\n"
                + "\n\n".join(row.get("report_text") or "" for row in allocation_reports)
            )
            self._show_asset_allocation_report(allocation_reports[0])
        self.owner.current_account_id = int(self.preview["account"]["account_id"])
        self.owner._refresh_accounts()
        self.owner._refresh_investments()
        if hasattr(self.owner, "market_ui"):
            self.owner.market_ui.refresh_context()
        self.owner._refresh_panorama_versions()
        if getattr(self.owner, "current_group_id", None) is not None:
            group_id = int(self.owner.current_group_id)
            advisor = getattr(self.owner, "advisor_chat_service", None)
            if advisor is not None:
                advisor.invalidate_analysis_caches(group_id)
            invalidate_ui = getattr(self.owner, "_invalidate_analysis_caches", None)
            if invalidate_ui is not None:
                invalidate_ui(group_id)
            refresh_home = getattr(self.owner, "_refresh_home", None)
            if refresh_home is not None:
                refresh_home(force=True)
        self.refresh_context()
        self.owner.status_var.set(
            f"实时更新 #{result['realtime_update_id']} 完成；新snapshot_id:{result['snapshot_id']}"
        )

    def _show_asset_allocation_report(self, report: dict[str, Any]) -> None:
        window = tk.Toplevel(self.owner)
        window.title("资产流转分析报告")
        window.geometry("920x680")
        body = ttk.Frame(window, padding=10)
        body.pack(fill="both", expand=True)
        text = StructuredTextTable(body, height=20)
        text.pack(fill="both", expand=True)
        text.set_text(str(report.get("report_text") or ""))
        action = ttk.Frame(body)
        action.pack(fill="x", pady=(8, 0))

        def choose(choice: str) -> None:
            reason = simpledialog.askstring(
                "资产流转选择", "可选：记录原因。", parent=window
            )
            self.owner.runtime_repository.record_asset_allocation_choice(
                int(report["asset_allocation_decision_id"]),
                choice=choice,
                reason=reason or "",
            )
            self.owner.status_var.set(
                f"资产流转建议 #{report['asset_allocation_decision_id']} 已记录选择：{choice}"
            )
            window.destroy()

        for label, value in (
            ("接受推荐", "ACCEPTED"), ("拒绝", "REJECTED"),
            ("出售", "SELL"), ("暂存仓库", "WAREHOUSE"),
        ):
            ttk.Button(action, text=label, command=lambda selected=value: choose(selected)).pack(
                side="left", padx=(0, 6)
            )

    def _clear(self) -> None:
        self.raw_text.delete("1.0", "end")
        self.prepared = None
        self.preview = None
        self.account_var.set("")
        self.operation_var.set("")
        self.target_var.set("")
        self.account_combo["values"] = ()
        self.target_combo["values"] = ()
        self.recognition_var.set("尚未识别，不会修改任何账号数据。")
        self.preview_button.configure(state="disabled")
        self.confirm_button.configure(state="disabled")
        self._set_preview("")

    def _set_preview(self, value: str) -> None:
        self.preview_text.configure(state="normal")
        self.preview_text.delete("1.0", "end")
        self.preview_text.insert("1.0", value)
        self.preview_text.configure(state="disabled")

    def refresh_context(self) -> None:
        for item in self.history_tree.get_children():
            self.history_tree.delete(item)
        if self.owner.current_group_id is None:
            return
        for row in self.owner.repository.list_realtime_updates(
            group_id=int(self.owner.current_group_id)
        ):
            links = [f"investment_id:{row['investment_id']}"]
            if row.get("market_observation_id"):
                links.append(f"market_observation_id:{row['market_observation_id']}")
            if row.get("price_record_id"):
                links.append(f"price_record_id:{row['price_record_id']}")
            self.owner._insert_wrapped_tree_row(
                self.history_tree,
                iid=str(row["realtime_update_id"]),
                values=(
                    row["realtime_update_id"],
                    row["confirmed_at"],
                    f"{row['slot_no']}号·{row['character_name']}",
                    OPERATION_LABELS.get(row["operation_type"], row["operation_type"]),
                    f"snapshot_id:{row['before_snapshot_id'] or '无'}",
                    f"snapshot_id:{row['after_snapshot_id']}",
                    "；".join(links),
                ),
                widths=(7, 18, 15, 10, 10, 10, 28),
            )
