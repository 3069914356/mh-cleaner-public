from __future__ import annotations

import json
import threading
import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any

from .activity_recommendation import (
    ACTIVITY_TYPE_LABELS,
    RECOMMENDATION_STATUS_LABELS,
    ActivityRecommendationEngine,
)
from .ai_analysis import AIAnalysisEngine, format_analysis_output
from .ai_provider import (
    AIProviderManager,
    COMPATIBILITY_MODE_CODES,
    COMPATIBILITY_MODE_LABELS,
    DEEPSEEK_PROFILE_TEMPLATE,
)
from .analysis_repository import AnalysisRepository
from .currency import format_dual_price, format_number, format_rate
from .price_parser import parse_price_text
from .repository import ValidationError
from .model_router import infer_model_metadata
from .provider_catalog import (
    PROVIDER_DEFINITIONS,
    provider_definition,
)
from .structured_text_table import StructuredTextTable


CURRENCY_LABELS = {"游戏币（万）": "GAME_COIN_WAN", "人民币（元）": "CNY"}
CURRENCY_CODES = {value: key for key, value in CURRENCY_LABELS.items()}
PRICE_STATUS_LABELS = {"ACTIVE": "有效", "VOID": "已作废"}
PRICE_GRADE_LABELS = {
    "A级·真实成交": "A",
    "B级·摆摊观察": "B",
    "C级·历史估值": "C",
    "D级·预算": "D",
}
PRICE_GRADE_CODES = {value: key for key, value in PRICE_GRADE_LABELS.items()}
ACTIVITY_STATUS_ORDER = ("推荐", "有条件推荐", "暂不推荐")
ANALYSIS_STATUS_LABELS = {
    "PREPARING": "准备中",
    "BLOCKED": "资料检查未通过",
    "MODEL_FAILED": "模型调用失败",
    "VALIDATION_FAILED": "自动校验未通过",
    "COMPLETED": "已完成",
}
ADOPTION_LABELS = {
    "UNDECIDED": "未决定",
    "ADOPTED_A": "采纳方案A",
    "ADOPTED_B": "采纳方案B",
    "ADOPTED_C": "采纳方案C",
    "REJECTED": "未采纳",
}


def _value(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return "" if value is None else str(value)


class ThirdStageUI:
    def __init__(self, owner: Any, analysis_repository: AnalysisRepository):
        self.owner = owner
        self.account_repository = owner.repository
        self.knowledge_repository = owner.knowledge_repository
        self.analysis_repository = analysis_repository
        self.activity_engine = ActivityRecommendationEngine(
            self.account_repository, self.analysis_repository
        )
        self.ai_engine = AIAnalysisEngine(
            self.account_repository, self.knowledge_repository, self.analysis_repository,
            live_sync_service=getattr(owner, "live_sync_service", None),
            game_rule_repository=getattr(owner, "game_rule_repository", None),
            runtime_repository=getattr(owner, "runtime_repository", None),
        )
        self.price_draft_ready = False
        self.correcting_price_id: int | None = None
        self.price_rows: dict[str, dict[str, Any]] = {}
        self.activity_rows: dict[str, dict[str, Any]] = {}
        self.activity_last_snapshot_signature = ""
        self.model_rows: dict[str, dict[str, Any]] = {}
        self.model_catalog_rows: dict[str, dict[str, Any]] = {}
        self.selected_model_catalog_row: dict[str, Any] | None = None
        self.pending_model_catalog_rows: list[dict[str, Any]] = []
        self.analysis_rows: dict[str, dict[str, Any]] = {}
        self.editing_model_profile_id: int | None = None

        self.price_tab = ttk.Frame(owner.notebook, padding=12)
        self.activity_tab = ttk.Frame(owner.notebook, padding=12)
        self.ai_tab = ttk.Frame(owner.notebook, padding=12)
        self.model_tab = ttk.Frame(owner.notebook, padding=12)
        self.history_tab = ttk.Frame(owner.notebook, padding=12)
        owner.notebook.add(self.price_tab, text="10. 价格记录")
        owner.notebook.add(self.activity_tab, text="11. 我的适配建议")
        owner.notebook.add(self.ai_tab, text="12. AI分析")
        owner.notebook.add(self.model_tab, text="13. 模型设置")
        owner.notebook.add(self.history_tab, text="14. 分析历史")
        self._build_price_tab()
        self._build_activity_tab()
        self._build_ai_tab()
        self._build_model_tab()
        self._build_history_tab()
        self._refresh_prices()
        self._refresh_models()
        self._refresh_analysis_history()

    def _run(self, action) -> None:
        try:
            action()
        except ValidationError as exc:
            messagebox.showwarning("请检查录入内容", str(exc), parent=self.owner)
        except Exception as exc:
            messagebox.showerror("操作失败", f"发生未预期错误：{exc}", parent=self.owner)

    def _status(self, message: str) -> None:
        self.owner.status_var.set(message)

    def _current_group_id(self) -> int:
        if self.owner.current_group_id is None:
            raise ValidationError("请先创建并选择一个五开组合")
        return int(self.owner.current_group_id)

    @staticmethod
    def _set_text(widget: tk.Text, text: str, *, readonly: bool = False) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        if readonly:
            widget.configure(state="disabled")

    def refresh_context(self) -> None:
        self._refresh_analysis_history()
        if self.activity_rows and self.owner.current_group_id is not None:
            signature = self._activity_snapshot_signature()
            if signature != self.activity_last_snapshot_signature:
                self.owner.after_idle(
                    lambda: self._run(self._recommend_activities)
                )

    # ----- price UI -----

    def _build_price_tab(self) -> None:
        tabs = ttk.Notebook(self.price_tab)
        tabs.pack(fill="both", expand=True)
        entry_tab = ttk.Frame(tabs, padding=10)
        history_tab = ttk.Frame(tabs, padding=10)
        rate_tab = ttk.Frame(tabs, padding=10)
        tabs.add(entry_tab, text="录入与人工确认")
        tabs.add(history_tab, text="历史查询与参考价")
        tabs.add(rate_tab, text="游戏币兑换设置")

        raw_frame = ttk.LabelFrame(entry_tab, text="第一步：粘贴一条价格描述", padding=8)
        raw_frame.pack(fill="x")
        self.price_raw_text = tk.Text(raw_frame, height=3, wrap="word", font=("Microsoft YaHei UI", 10))
        self.price_raw_text.pack(side="left", fill="x", expand=True)
        raw_buttons = ttk.Frame(raw_frame)
        raw_buttons.pack(side="left", padx=(8, 0))
        ttk.Button(raw_buttons, text="自动识别（不保存）", command=lambda: self._run(self._parse_price)).pack(fill="x")
        ttk.Button(raw_buttons, text="清空", command=self._clear_price_form).pack(fill="x", pady=(6, 0))

        confirm = ttk.LabelFrame(entry_tab, text="第二步：核对结构化结果后确认保存", padding=8)
        confirm.pack(fill="x", pady=(10, 0))
        fields = (
            "item_type", "standard_name", "attribute_spec", "server_name", "price_amount",
            "currency", "quantity", "price_unit", "observed_date", "source", "credibility_grade", "user_note",
        )
        self.price_vars = {key: tk.StringVar() for key in fields}
        self.price_vars["currency"].set("游戏币（万）")
        self.price_vars["quantity"].set("1")
        self.price_vars["price_unit"].set("件")
        self.price_vars["observed_date"].set(date.today().isoformat())
        self.price_vars["credibility_grade"].set("C级·历史估值")
        labels = (
            ("物品类型*", "item_type"), ("标准名称*", "standard_name"),
            ("属性规格", "attribute_spec"), ("服务器*", "server_name"),
            ("价格*", "price_amount"), ("币种*", "currency"),
            ("数量*", "quantity"), ("单位*", "price_unit"),
            ("时间*", "observed_date"), ("来源*", "source"),
            ("可信等级*", "credibility_grade"),
            ("用户备注", "user_note"),
        )
        for index, (label, key) in enumerate(labels):
            row, column = divmod(index, 3)
            ttk.Label(confirm, text=label).grid(row=row, column=column * 2, sticky="e", padx=(4, 6), pady=5)
            if key == "item_type":
                widget = ttk.Combobox(
                    confirm, textvariable=self.price_vars[key],
                    values=("装备", "灵饰", "宝宝", "账号", "法宝", "消耗品", "游戏币", "其他"),
                    width=20,
                )
            elif key == "currency":
                widget = ttk.Combobox(
                    confirm, textvariable=self.price_vars[key], values=list(CURRENCY_LABELS),
                    state="readonly", width=20,
                )
            elif key == "credibility_grade":
                widget = ttk.Combobox(
                    confirm, textvariable=self.price_vars[key],
                    values=tuple(PRICE_GRADE_LABELS), state="readonly", width=20,
                )
            else:
                widget = ttk.Entry(confirm, textvariable=self.price_vars[key], width=24)
            widget.grid(row=row, column=column * 2 + 1, sticky="ew", padx=(0, 12), pady=5)
        for column in (1, 3, 5):
            confirm.columnconfigure(column, weight=1)
        self.price_parse_status_var = tk.StringVar(value="尚未识别；未确认内容不会写入数据库。")
        ttk.Label(confirm, textvariable=self.price_parse_status_var, foreground="#2e74b5").grid(
            row=4, column=0, columnspan=5, sticky="w", pady=(8, 2)
        )
        ttk.Button(confirm, text="确认无误并保存", command=lambda: self._run(self._save_price)).grid(
            row=4, column=5, sticky="e", pady=(8, 2)
        )

        filters = ttk.LabelFrame(history_tab, text="筛选历史价格", padding=8)
        filters.pack(fill="x")
        self.price_filter_vars = {
            "date_from": tk.StringVar(), "date_to": tk.StringVar(),
            "server_name": tk.StringVar(), "item_type": tk.StringVar(),
            "name_query": tk.StringVar(), "status": tk.StringVar(value="全部"),
        }
        filter_labels = (
            ("开始日期", "date_from"), ("结束日期", "date_to"),
            ("服务器", "server_name"), ("物品类型", "item_type"),
            ("名称/规格", "name_query"),
        )
        for index, (label, key) in enumerate(filter_labels):
            ttk.Label(filters, text=label).grid(row=0, column=index * 2, padx=(4, 4))
            ttk.Entry(filters, textvariable=self.price_filter_vars[key], width=15).grid(
                row=0, column=index * 2 + 1, padx=(0, 8)
            )
        ttk.Combobox(
            filters, textvariable=self.price_filter_vars["status"],
            values=("全部", "有效", "已作废"), state="readonly", width=10,
        ).grid(row=0, column=11, padx=(0, 8))
        ttk.Button(filters, text="查询", command=lambda: self._run(self._refresh_prices)).grid(row=0, column=12)

        list_frame = ttk.LabelFrame(history_tab, text="价格历史（历史记录不可删除）", padding=6)
        list_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.price_tree = ttk.Treeview(
            list_frame,
            columns=("id", "date", "type", "name", "spec", "server", "price", "grade", "source", "status"),
            show="headings", height=11,
        )
        for key, title, width in (
            ("id", "记录ID", 70), ("date", "时间", 100), ("type", "类型", 75),
            ("name", "标准名称", 110), ("spec", "属性规格", 170), ("server", "服务器", 95),
            ("price", "价格/数量", 130), ("source", "来源", 130), ("status", "状态", 80),
            ("grade", "可信等级", 80),
        ):
            self.price_tree.heading(key, text=title)
            self.price_tree.column(key, width=width, anchor="center")
        self.price_tree.pack(fill="both", expand=True)
        self.price_tree.bind("<<TreeviewSelect>>", self._on_price_select)

        actions = ttk.Frame(history_tab)
        actions.pack(fill="x", pady=(8, 0))
        ttk.Button(actions, text="计算所选记录参考价", command=lambda: self._run(self._calculate_reference)).pack(side="left")
        ttk.Button(actions, text="标记所选记录作废", command=lambda: self._run(self._void_price)).pack(side="left", padx=6)
        ttk.Button(actions, text="新增修正记录", command=lambda: self._run(lambda: self._prepare_price_correction(tabs))).pack(side="left")
        self.price_reference_var = tk.StringVar(value="选择一条记录后计算。1条样本只显示观察价，至少2条才生成参考区间。")
        ttk.Label(actions, textvariable=self.price_reference_var, foreground="#2e74b5", wraplength=680).pack(side="left", padx=(14, 0))

        rate_current = ttk.LabelFrame(rate_tab, text="当前兑换比例", padding=10)
        rate_current.pack(fill="x")
        self.current_exchange_rate_var = tk.StringVar()
        ttk.Label(
            rate_current,
            textvariable=self.current_exchange_rate_var,
            foreground="#2e74b5",
            font=("Microsoft YaHei UI", 11, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            rate_current,
            text="默认比例：3000万游戏币 = 210元，即100万游戏币 = 7元。修改后旧比例永久保留。",
        ).pack(anchor="w", pady=(5, 0))

        rate_entry = ttk.LabelFrame(rate_tab, text="新增兑换比例版本", padding=10)
        rate_entry.pack(fill="x", pady=(10, 0))
        self.rate_coin_var = tk.StringVar(value="100")
        self.rate_cny_var = tk.StringVar(value="7")
        self.rate_source_var = tk.StringVar(value="用户手工设置")
        ttk.Label(rate_entry, text="游戏币数量（万）*").grid(row=0, column=0, padx=(0, 6), pady=4)
        ttk.Entry(rate_entry, textvariable=self.rate_coin_var, width=18).grid(row=0, column=1, padx=(0, 12), pady=4)
        ttk.Label(rate_entry, text="人民币（元）*").grid(row=0, column=2, padx=(0, 6), pady=4)
        ttk.Entry(rate_entry, textvariable=self.rate_cny_var, width=18).grid(row=0, column=3, padx=(0, 12), pady=4)
        ttk.Label(rate_entry, text="来源*").grid(row=0, column=4, padx=(0, 6), pady=4)
        ttk.Entry(rate_entry, textvariable=self.rate_source_var, width=30).grid(row=0, column=5, sticky="ew", padx=(0, 12), pady=4)
        ttk.Button(
            rate_entry,
            text="保存为新比例版本",
            command=lambda: self._run(self._save_exchange_rate),
        ).grid(row=0, column=6, pady=4)
        rate_entry.columnconfigure(5, weight=1)

        rate_history = ttk.LabelFrame(rate_tab, text="兑换比例历史（不可覆盖、不可删除）", padding=8)
        rate_history.pack(fill="both", expand=True, pady=(10, 0))
        self.rate_tree = ttk.Treeview(
            rate_history,
            columns=("id", "effective", "coin", "cny", "rate", "source"),
            show="headings",
            height=14,
        )
        for key, title, width in (
            ("id", "版本ID", 80),
            ("effective", "设置时间", 190),
            ("coin", "游戏币（万）", 120),
            ("cny", "人民币（元）", 120),
            ("rate", "每100万折合", 150),
            ("source", "来源", 360),
        ):
            self.rate_tree.heading(key, text=title)
            self.rate_tree.column(key, width=width, anchor="center")
        rate_scroll = ttk.Scrollbar(rate_history, orient="vertical", command=self.rate_tree.yview)
        self.rate_tree.configure(yscrollcommand=rate_scroll.set)
        self.rate_tree.pack(side="left", fill="both", expand=True)
        rate_scroll.pack(side="right", fill="y")
        self._refresh_exchange_rates()

    def _parse_price(self) -> None:
        raw_text = self.price_raw_text.get("1.0", "end-1c")
        draft = parse_price_text(raw_text)
        for key in ("item_type", "standard_name", "attribute_spec", "server_name", "price_amount", "quantity", "price_unit", "observed_date", "source", "user_note"):
            self.price_vars[key].set(_value(getattr(draft, key)))
        self.price_vars["currency"].set(CURRENCY_CODES[draft.currency])
        auto_grade = (
            "A级·真实成交" if "成交" in raw_text
            else "B级·摆摊观察" if any(token in raw_text for token in ("摆摊", "观察"))
            else "D级·预算" if "预算" in raw_text
            else "C级·历史估值"
        )
        self.price_vars["credibility_grade"].set(auto_grade)
        self.price_draft_ready = True
        self.correcting_price_id = None
        warnings = "；".join(draft.warnings) if draft.warnings else "所有主要字段均已识别"
        display = ""
        if draft.price_amount is not None:
            rate = self.analysis_repository.get_exchange_rate()
            if draft.currency == "GAME_COIN_WAN":
                display = format_dual_price(draft.price_amount, rate=rate)
            else:
                game_coin = float(draft.price_amount) / float(rate["cny_per_game_coin_wan"])
                display = format_dual_price(
                    game_coin, draft.price_amount, input_currency="CNY"
                )
        self.price_parse_status_var.set(
            f"识别可信度：{draft.confidence}。{warnings}。"
            f"价格预览：{display or '未识别'}。请人工核对后保存。"
        )

    def _price_payload(self) -> dict[str, Any]:
        if not self.price_draft_ready:
            raise ValidationError("必须先点击“自动识别”，再人工核对并保存")
        return {
            "item_type": self.price_vars["item_type"].get(),
            "standard_name": self.price_vars["standard_name"].get(),
            "attribute_spec": self.price_vars["attribute_spec"].get(),
            "server_name": self.price_vars["server_name"].get(),
            "price_amount": self.price_vars["price_amount"].get(),
            "currency": CURRENCY_LABELS.get(
                self.price_vars["currency"].get(), "GAME_COIN_WAN"
            ),
            "quantity": self.price_vars["quantity"].get(),
            "price_unit": self.price_vars["price_unit"].get(),
            "observed_date": self.price_vars["observed_date"].get(),
            "source": self.price_vars["source"].get(),
            "credibility_grade": PRICE_GRADE_LABELS.get(
                self.price_vars["credibility_grade"].get(), "C"
            ),
            "user_note": self.price_vars["user_note"].get(),
            "raw_text": self.price_raw_text.get("1.0", "end-1c").strip(),
        }

    def _save_price(self) -> None:
        reason = ""
        if self.correcting_price_id is not None:
            reason = simpledialog.askstring("修正原因", "请说明原记录为什么需要修正：", parent=self.owner) or ""
            if not reason.strip():
                raise ValidationError("新增修正记录必须填写修正原因")
        record_id = self.analysis_repository.add_price_record(
            self._price_payload(), corrects_record_id=self.correcting_price_id,
            correction_reason=reason,
        )
        self._clear_price_form()
        self._refresh_prices()
        self._status(f"价格记录 #{record_id} 已经人工确认并保存")

    def _clear_price_form(self) -> None:
        self._set_text(self.price_raw_text, "")
        for variable in self.price_vars.values():
            variable.set("")
        self.price_vars["currency"].set("游戏币（万）")
        self.price_vars["quantity"].set("1")
        self.price_vars["price_unit"].set("件")
        self.price_vars["observed_date"].set(date.today().isoformat())
        self.price_vars["credibility_grade"].set("C级·历史估值")
        self.price_draft_ready = False
        self.correcting_price_id = None
        self.price_parse_status_var.set("尚未识别；未确认内容不会写入数据库。")

    def _refresh_prices(self) -> None:
        if not hasattr(self, "price_tree"):
            return
        status_label = self.price_filter_vars["status"].get()
        status = "ACTIVE" if status_label == "有效" else ("VOID" if status_label == "已作废" else "")
        rows = self.analysis_repository.list_price_records(
            date_from=self.price_filter_vars["date_from"].get().strip(),
            date_to=self.price_filter_vars["date_to"].get().strip(),
            server_name=self.price_filter_vars["server_name"].get().strip(),
            item_type=self.price_filter_vars["item_type"].get().strip(),
            name_query=self.price_filter_vars["name_query"].get().strip(),
            status=status,
        )
        self.price_rows = {}
        for item in self.price_tree.get_children():
            self.price_tree.delete(item)
        for row in rows:
            iid = str(row["price_record_id"])
            self.price_rows[iid] = row
            self.price_tree.insert(
                "", "end", iid=iid,
                values=(
                    row["price_record_id"], row["observed_date"], row["item_type"],
                    row["standard_name"], row["attribute_spec"], row["server_name"],
                    f"{format_dual_price(row['game_coin_amount_wan'], row['cny_equivalent'], input_currency=row['input_currency'])}"
                    f" / {_value(row['quantity'])}{row['price_unit']}",
                    row.get("credibility_grade") or "C",
                    row["source"], PRICE_STATUS_LABELS[row["status"]],
                ),
            )

    def _selected_price(self) -> dict[str, Any]:
        selection = self.price_tree.selection()
        if not selection:
            raise ValidationError("请先选择一条价格记录")
        return self.price_rows[selection[0]]

    def _on_price_select(self, _event=None) -> None:
        if not self.price_tree.selection():
            return
        row = self.price_rows[self.price_tree.selection()[0]]
        if row["status"] == "VOID":
            self.price_reference_var.set(f"记录 #{row['price_record_id']} 已作废：{row['void_reason']}")

    def _calculate_reference(self) -> None:
        row = self._selected_price()
        result = self.analysis_repository.calculate_reference(
            int(row["price_record_id"]),
            date_from=self.price_filter_vars["date_from"].get().strip(),
            date_to=self.price_filter_vars["date_to"].get().strip(),
        )
        if result["state"] == "OBSERVATION_ONLY":
            text = (
                "样本1条｜仅观察价："
                f"{format_dual_price(result['observation_price'], result['observation_price_cny'])}"
                "｜不能生成参考价格"
            )
        else:
            text = (
                f"样本{result['sample_count']}条（采用{result['usable_sample_count']}条）｜"
                f"时间加权参考：{format_dual_price(result.get('time_weighted_reference_price') or result['median_price'], result.get('time_weighted_reference_price_cny') or result['median_price_cny'])}｜"
                f"原始中位数：{format_dual_price(result['median_price'], result['median_price_cny'])}｜"
                "参考区间："
                f"{format_dual_price(result['range_low'], result['range_low_cny'])}～"
                f"{format_dual_price(result['range_high'], result['range_high_cny'])}｜"
                f"可信度：{result['confidence']}｜采用等级：{result.get('selected_grade') or '未记录'}｜"
                f"排除D级预算{result.get('budget_excluded_count', 0)}条"
            )
        self.price_reference_var.set(text)

    def _void_price(self) -> None:
        row = self._selected_price()
        reason = simpledialog.askstring("标记作废", "请填写作废原因（记录仍会永久保留）：", parent=self.owner) or ""
        self.analysis_repository.void_price_record(int(row["price_record_id"]), reason)
        self._refresh_prices()
        self._status(f"价格记录 #{row['price_record_id']} 已标记作废，历史仍保留")

    def _prepare_price_correction(self, tabs: ttk.Notebook) -> None:
        row = self._selected_price()
        if row["status"] != "ACTIVE":
            raise ValidationError("只能基于有效记录新增修正记录")
        self.correcting_price_id = int(row["price_record_id"])
        self.price_draft_ready = True
        for key in ("item_type", "standard_name", "attribute_spec", "server_name", "quantity", "price_unit", "observed_date", "source", "user_note"):
            self.price_vars[key].set(_value(row[key]))
        self.price_vars["credibility_grade"].set(
            PRICE_GRADE_CODES.get(row.get("credibility_grade") or "C", "C级·历史估值")
        )
        input_currency = row.get("input_currency") or "GAME_COIN_WAN"
        input_amount = (
            row["cny_equivalent"]
            if input_currency == "CNY"
            else row["game_coin_amount_wan"]
        )
        self.price_vars["price_amount"].set(_value(input_amount))
        self.price_vars["currency"].set(CURRENCY_CODES[input_currency])
        self._set_text(self.price_raw_text, row["raw_text"] or f"修正价格记录 #{row['price_record_id']}")
        self.price_parse_status_var.set(f"正在新增记录 #{row['price_record_id']} 的修正版；保存后原记录自动作废但不会删除。")
        tabs.select(0)

    def _save_exchange_rate(self) -> None:
        rate_id = self.analysis_repository.add_exchange_rate(
            self.rate_coin_var.get(), self.rate_cny_var.get(), self.rate_source_var.get()
        )
        self._refresh_exchange_rates()
        self._refresh_prices()
        self._status(f"游戏币兑换比例版本 #{rate_id} 已保存；旧比例仍保留")

    def _refresh_exchange_rates(self) -> None:
        if not hasattr(self, "rate_tree"):
            return
        rows = self.analysis_repository.list_exchange_rates()
        for item in self.rate_tree.get_children():
            self.rate_tree.delete(item)
        for row in rows:
            per_100 = float(row["cny_per_game_coin_wan"]) * 100
            self.rate_tree.insert(
                "",
                "end",
                values=(
                    row["exchange_rate_id"],
                    row["effective_at"],
                    format_number(row["game_coin_wan_amount"]),
                    format_number(row["cny_amount"]),
                    f"≈{format_number(per_100)}元",
                    row["source"],
                ),
            )
        current = rows[0]
        self.current_exchange_rate_var.set(
            f"当前：{format_rate(current)}（比例版本 #{current['exchange_rate_id']}）"
        )

    # ----- activity UI -----

    def _build_activity_tab(self) -> None:
        controls = ttk.LabelFrame(
            self.activity_tab,
            text="AI推荐我的任务（顾问建议，不是待办或打卡）",
            padding=8,
        )
        controls.pack(fill="x")
        self.activity_goal_var = tk.StringVar(value="低成本获取资源并稳步提升账号")
        ttk.Label(controls, text="当前目标*").pack(side="left")
        ttk.Entry(controls, textvariable=self.activity_goal_var, width=58).pack(side="left", padx=8, fill="x", expand=True)
        ttk.Button(controls, text="AI推荐我的任务", command=lambda: self._run(self._recommend_activities)).pack(side="left")
        self.activity_summary_var = tk.StringVar(value="战斗只读取1、2、3、4、6号；5号只判断摆摊、库存和变现。")
        ttk.Label(controls, textvariable=self.activity_summary_var, foreground="#2e74b5").pack(side="left", padx=(12, 0))

        pane = ttk.Panedwindow(self.activity_tab, orient="vertical")
        pane.pack(fill="both", expand=True, pady=(10, 0))
        list_frame = ttk.LabelFrame(pane, text="推荐结果", padding=6)
        detail_frame = ttk.LabelFrame(pane, text="原因、优势、不足、提升变化与攻略来源", padding=6)
        pane.add(list_frame, weight=3)
        pane.add(detail_frame, weight=2)
        self.activity_tree = ttk.Treeview(
            list_frame, columns=("status", "score", "type", "name", "risk", "source"), show="headings"
        )
        for key, title, width in (
            ("status", "结论", 110), ("score", "匹配分", 75), ("type", "类型", 105),
            ("name", "活动/副本", 190), ("risk", "风险", 80), ("source", "攻略document_id", 230),
        ):
            self.activity_tree.heading(key, text=title)
            self.activity_tree.column(key, width=width, anchor="center")
        self.activity_tree.pack(fill="both", expand=True)
        self.activity_tree.bind("<<TreeviewSelect>>", self._on_activity_select)
        self.activity_detail = StructuredTextTable(detail_frame, height=12)
        self.activity_detail.pack(fill="both", expand=True)

    def _recommend_activities(self) -> None:
        report = self.activity_engine.recommend(self._current_group_id(), self.activity_goal_var.get())
        self.activity_last_snapshot_signature = str(report.get("snapshot_signature") or "")
        self.activity_rows = {}
        for item in self.activity_tree.get_children():
            self.activity_tree.delete(item)
        for index, result in enumerate(report["results"], start=1):
            iid = f"A{index}"
            self.activity_rows[iid] = result
            self.activity_tree.insert(
                "", "end", iid=iid,
                values=(result["status_label"], result["score"], result["activity_type_label"],
                        result["activity_name"], result["risk_level"], result["source_document_id"]),
            )
        counts = report["counts"]
        self.activity_summary_var.set(
            f"第{report['recommendation_run_id']}次匹配：推荐{counts['RECOMMENDED']}项，"
            f"有条件{counts['CONDITIONAL']}项，暂不推荐{counts['NOT_RECOMMENDED']}项｜"
            f"参战{report.get('combat_account_count', 0)}号·辅助{report.get('auxiliary_account_count', 0)}号｜"
            "本地规则计算，未占用高级模型。"
        )
        if self.activity_rows:
            first = next(iter(self.activity_rows))
            self.activity_tree.selection_set(first)
            self._show_activity_detail(self.activity_rows[first])

    def _on_activity_select(self, _event=None) -> None:
        selection = self.activity_tree.selection()
        if selection:
            self._show_activity_detail(self.activity_rows[selection[0]])

    def _show_activity_detail(self, result: dict[str, Any]) -> None:
        requirements = result["requirements"]
        lines = [
            f"{result['status_label']}｜{result['activity_name']}｜匹配分 {result['score']}｜风险 {result['risk_level']}",
            "", f"原因：{result['reason']}", "", "当前优势：",
            *(f"- {item}" for item in result["strengths"] or ["暂无可确认优势"]),
            "", "当前短板：", *(f"- {item}" for item in result["shortfalls"] or ["未发现硬性短板"]),
            "", f"准备成本：{result['preparation_cost']}",
            "", f"提升以后变化：{result.get('improvement_effect') or '账号变化后重新计算。'}",
            f"计算方式：{result.get('model_used') or '本地规则引擎'}",
            "", "规则要求：",
            f"- 等级：{requirements['level']}", f"- 队伍：{requirements['team']}",
            f"- 门派：{requirements['sect']}", f"- 修炼：{requirements['cultivation']}",
            f"- 宝宝：{requirements['pet']}", f"- 装备：{requirements['equipment']}",
            f"- 时间：{requirements['time']}", "", "攻略来源：",
            f"- document_id：{result['source_document_id']}",
            f"- 文件：{result['source_file_name']}", f"- 原文位置：{result['source_position']}",
            f"- 相关片段：{result['source_snippet']}",
        ]
        self._set_text(self.activity_detail, "\n".join(lines), readonly=True)

    def _activity_snapshot_signature(self) -> str:
        if self.owner.current_group_id is None:
            return ""
        snapshot_ids: list[int] = []
        for account in self.account_repository.list_accounts(
            int(self.owner.current_group_id)
        ):
            snapshot = self.account_repository.get_latest_snapshot(
                int(account["account_id"])
            )
            if snapshot and snapshot.get("snapshot_id"):
                snapshot_ids.append(int(snapshot["snapshot_id"]))
        return "|".join(str(value) for value in snapshot_ids)

    # ----- model UI -----

    def _build_model_tab(self) -> None:
        self.model_tab.columnconfigure(0, weight=1)
        self.model_tab.rowconfigure(3, weight=1)

        intro = ttk.LabelFrame(
            self.model_tab,
            text="添加模型：只需选择服务商并填写API Key",
            padding=10,
        )
        intro.grid(row=0, column=0, sticky="ew")
        intro.columnconfigure(3, weight=1)

        keys = (
            "profile_name", "provider_key", "provider_name", "provider_kind", "auth_scheme",
            "api_base_url", "api_key", "model_name",
            "model_release", "temperature", "max_output_tokens", "timeout_seconds", "retry_count",
            "reasoning_effort", "thinking_mode", "compatibility_mode",
        )
        self.model_vars = {key: tk.StringVar() for key in keys}
        self.model_default_var = tk.BooleanVar(value=False)
        self.provider_choice_var = tk.StringVar(value="DeepSeek")
        self.provider_by_display = {
            item.display_name: item for item in PROVIDER_DEFINITIONS
        }
        self._apply_deepseek_template()

        ttk.Label(intro, text="1. 选择服务商").grid(
            row=0, column=0, sticky="w", padx=(0, 8)
        )
        self.provider_choice_combo = ttk.Combobox(
            intro,
            textvariable=self.provider_choice_var,
            values=tuple(self.provider_by_display),
            state="readonly",
            width=24,
        )
        self.provider_choice_combo.grid(row=0, column=1, sticky="w", padx=(0, 20))
        self.provider_choice_combo.bind(
            "<<ComboboxSelected>>", self._on_provider_choice
        )
        ttk.Label(intro, text="2. 填写API Key").grid(
            row=0, column=2, sticky="w", padx=(0, 8)
        )
        self.model_api_key_entry = ttk.Entry(
            intro,
            textvariable=self.model_vars["api_key"],
            show="*",
            width=42,
        )
        self.model_api_key_entry.grid(row=0, column=3, sticky="ew", padx=(0, 10))
        self.model_catalog_button = ttk.Button(
            intro,
            text="3. 读取可用模型",
            width=17,
            command=lambda: self._run(self._start_model_catalog_refresh),
        )
        self.model_catalog_button.grid(row=0, column=4, sticky="e")

        self.model_key_hint_var = tk.StringVar(
            value="API Key仅在保存模型时使用Windows账户加密；读取列表不会提前写入数据库。"
        )
        ttk.Label(
            intro,
            textvariable=self.model_key_hint_var,
            foreground="#5b6570",
            wraplength=900,
        ).grid(row=1, column=0, columnspan=5, sticky="w", pady=(8, 0))
        self.model_template_var = tk.StringVar()
        self._update_model_template_text()
        ttk.Label(
            intro,
            textvariable=self.model_template_var,
            foreground="#4b5563",
            wraplength=900,
        ).grid(row=2, column=0, columnspan=5, sticky="w", pady=(5, 0))

        catalog_box = ttk.LabelFrame(
            self.model_tab,
            text="4. 单击选择API返回的模型",
            padding=8,
        )
        catalog_box.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        catalog_box.columnconfigure(0, weight=1)
        catalog_box.rowconfigure(1, weight=1)
        self.model_catalog_hint_var = tk.StringVar(
            value="请先读取可用模型；单击一行后，模型名称、能力标签和默认参数会自动填写。"
        )
        ttk.Label(
            catalog_box,
            textvariable=self.model_catalog_hint_var,
            foreground="#2e74b5",
            wraplength=940,
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.model_catalog_tree = ttk.Treeview(
            catalog_box,
            columns=("name", "model", "type", "capabilities", "reasoning"),
            show="headings",
            height=8,
            selectmode="browse",
        )
        for key, title, width in (
            ("name", "模型名称", 180),
            ("model", "Model ID", 210),
            ("type", "类型", 85),
            ("capabilities", "能力标签", 250),
            ("reasoning", "推理能力", 90),
        ):
            self.model_catalog_tree.heading(key, text=title)
            self.model_catalog_tree.column(
                key,
                width=width,
                minwidth=70,
                anchor="w" if key in {"name", "model", "capabilities"} else "center",
            )
        catalog_y = ttk.Scrollbar(
            catalog_box, orient="vertical", command=self.model_catalog_tree.yview
        )
        self.model_catalog_tree.configure(yscrollcommand=catalog_y.set)
        self.model_catalog_tree.grid(row=1, column=0, sticky="nsew")
        catalog_y.grid(row=1, column=1, sticky="ns")
        if hasattr(self.owner, "_install_table_controls"):
            self.owner._install_table_controls(
                catalog_box,
                self.model_catalog_tree,
                layout_key="model_catalog",
                weights=(18, 23, 10, 35, 14),
                minimums=(120, 140, 75, 190, 85),
            ).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        self.model_catalog_tree.bind(
            "<<TreeviewSelect>>", self._on_model_catalog_select
        )

        selected = ttk.LabelFrame(
            self.model_tab,
            text="5. 自动填写并保存",
            padding=8,
        )
        selected.grid(row=2, column=0, sticky="new", pady=(10, 0))
        selected.columnconfigure(1, weight=1)
        ttk.Label(selected, text="Model名称").grid(
            row=0, column=0, sticky="e", padx=(0, 8)
        )
        self.model_name_entry = ttk.Entry(
            selected,
            textvariable=self.model_vars["model_name"],
            state="readonly",
        )
        self.model_name_entry.grid(row=0, column=1, sticky="ew", padx=(0, 10))
        ttk.Label(selected, text="接口兼容").grid(
            row=1, column=0, sticky="e", padx=(0, 8), pady=(7, 0)
        )
        self.model_compatibility_combo = ttk.Combobox(
            selected,
            textvariable=self.model_vars["compatibility_mode"],
            values=tuple(COMPATIBILITY_MODE_CODES),
            state="readonly",
            width=18,
        )
        self.model_compatibility_combo.grid(
            row=1, column=1, sticky="w", pady=(7, 0)
        )
        self.model_compatibility_combo.bind(
            "<<ComboboxSelected>>", lambda _event: self._update_model_template_text()
        )
        self.model_selected_summary_var = tk.StringVar(
            value="尚未选择模型"
        )
        ttk.Label(
            selected,
            textvariable=self.model_selected_summary_var,
            foreground="#1f6f43",
            wraplength=720,
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(7, 0))
        action_buttons = ttk.Frame(selected)
        action_buttons.grid(row=0, column=2, rowspan=3, sticky="ne")
        self.model_save_button = ttk.Button(
            action_buttons,
            text="保存选中模型",
            width=15,
            command=lambda: self._run(self._save_model),
        )
        self.model_save_button.grid(row=0, column=0, padx=(0, 6))
        self.model_test_button = ttk.Button(
            action_buttons,
            text="测试连接",
            width=12,
            command=lambda: self._run(self._start_model_test),
        )
        self.model_test_button.grid(row=0, column=1, padx=(0, 6))
        self.model_default_button = ttk.Button(
            action_buttons,
            text="设为默认模型",
            width=14,
            command=lambda: self._run(self._set_default_model),
        )
        self.model_default_button.grid(row=0, column=2, padx=(0, 6))
        ttk.Button(
            action_buttons,
            text="删除模型",
            width=12,
            command=lambda: self._run(self._delete_model),
        ).grid(row=0, column=3)

        lower = ttk.Panedwindow(self.model_tab, orient="horizontal")
        lower.grid(row=3, column=0, sticky="nsew", pady=(10, 0))
        self.model_tab.rowconfigure(3, weight=1)
        left = ttk.LabelFrame(lower, text="已保存模型", padding=6)
        right = ttk.LabelFrame(lower, text="智能模型路由", padding=8)
        lower.add(left, weight=3)
        lower.add(right, weight=2)
        self.model_tree = ttk.Treeview(
            left,
            columns=("profile", "status", "default", "provider", "model"),
            show="headings",
            height=8,
        )
        for key, title, width in (
            ("profile", "名称", 135), ("status", "状态", 75),
            ("default", "默认", 55), ("provider", "服务商", 85),
            ("model", "模型", 145),
        ):
            self.model_tree.heading(key, text=title)
            self.model_tree.column(key, width=width, anchor="center")
        self.model_tree.pack(fill="both", expand=True)
        self.model_tree.bind("<<TreeviewSelect>>", self._on_model_select)
        provider_box = ttk.LabelFrame(left, text="服务商账户（共享API Key）", padding=5)
        provider_box.pack(fill="x", pady=(8, 0))
        self.provider_credential_tree = ttk.Treeview(
            provider_box,
            columns=("provider", "base", "models", "key"),
            show="headings",
            height=8,
        )
        for key, title, width in (
            ("provider", "服务商", 85),
            ("base", "Base URL", 170),
            ("models", "模型数", 55),
            ("key", "Key", 90),
        ):
            self.provider_credential_tree.heading(key, text=title)
            self.provider_credential_tree.column(key, width=width, anchor="center")
        self.provider_credential_tree.pack(fill="x")

        self.model_routing_mode_var = tk.StringVar(value="自动选择")
        ttk.Label(right, text="默认模式").grid(row=0, column=0, sticky="w")
        self.model_routing_mode_combo = ttk.Combobox(
            right,
            textvariable=self.model_routing_mode_var,
            values=("自动选择", "手动固定"),
            state="readonly",
            width=12,
        )
        self.model_routing_mode_combo.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        self.model_manual_var = tk.StringVar()
        self.model_manual_combo = ttk.Combobox(
            right,
            textvariable=self.model_manual_var,
            state="readonly",
            width=28,
        )
        self.model_manual_combo.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(
            right,
            text="保存路由设置",
            width=16,
            command=lambda: self._run(self._save_model_routing_setting),
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        right.columnconfigure(1, weight=1)
        self.model_usage_stats_var = tk.StringVar(value="模型使用统计：暂无记录")
        ttk.Label(
            right,
            textvariable=self.model_usage_stats_var,
            foreground="#5b6570",
            wraplength=360,
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))
        if getattr(self.owner, "model_configuration_template_v91_service", None) is not None:
            template_actions = ttk.Frame(right)
            template_actions.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(12, 0))
            ttk.Button(
                template_actions, text="导出模型配置模板",
                command=lambda: self._run(self._export_model_configuration_template),
            ).pack(side="left")
            ttk.Button(
                template_actions, text="导入模型配置模板",
                command=lambda: self._run(self._import_model_configuration_template),
            ).pack(side="left", padx=(8, 0))

    def _apply_deepseek_template(self) -> None:
        for key, value in DEEPSEEK_PROFILE_TEMPLATE.items():
            if key in getattr(self, "model_vars", {}):
                if key == "compatibility_mode":
                    value = COMPATIBILITY_MODE_LABELS[str(value)]
                self.model_vars[key].set(str(value))
        definition = provider_definition("deepseek")
        for key, value in (
            ("provider_key", definition.key),
            ("provider_name", definition.display_name),
            ("provider_kind", definition.provider_kind),
            ("auth_scheme", definition.auth_scheme),
        ):
            if key in getattr(self, "model_vars", {}):
                self.model_vars[key].set(value)
        if hasattr(self, "provider_choice_var"):
            self.provider_choice_var.set(definition.display_name)

    def _export_model_configuration_template(self) -> None:
        service = getattr(self.owner, "model_configuration_template_v91_service", None)
        if service is None:
            raise ValidationError("模型配置模板服务尚未启用")
        path = filedialog.asksaveasfilename(
            parent=self.owner, title="导出模型配置模板",
            initialfile="梦幻账号成长投资助手_模型配置模板.json",
            defaultextension=".json", filetypes=(("JSON", "*.json"),),
        )
        if not path:
            return
        service.export(path)
        messagebox.showinfo(
            "模型配置模板",
            "已导出模型、能力和路由配置。\n模板不包含API Key，换机后需要重新填写。",
            parent=self.owner,
        )

    def _import_model_configuration_template(self) -> None:
        service = getattr(self.owner, "model_configuration_template_v91_service", None)
        if service is None:
            raise ValidationError("模型配置模板服务尚未启用")
        path = filedialog.askopenfilename(
            parent=self.owner, title="导入模型配置模板",
            filetypes=(("JSON", "*.json"),),
        )
        if not path:
            return
        preview = service.preview_import(path)
        if preview.get("errors"):
            raise ValidationError("；".join(preview["errors"]))
        providers = list((preview.get("template") or {}).get("credentials_required_after_import") or [])
        if not messagebox.askyesno(
            "确认导入模型配置",
            f"检测到{preview['profile_count']}个模型配置。\n"
            "不会从模板读取密钥；下一步将逐个服务商询问API Key。是否继续？",
            parent=self.owner,
        ):
            return
        api_keys: dict[str, str] = {}
        for provider_key in providers:
            key = simpledialog.askstring(
                "填写服务商API Key", f"请输入 {provider_key} 的API Key：",
                show="*", parent=self.owner,
            )
            if not key:
                raise ValidationError(f"未填写{provider_key}的API Key，导入已取消")
            api_keys[str(provider_key)] = key
        result = service.confirm_import(preview, api_keys)
        self._refresh_models()
        messagebox.showinfo(
            "模型配置模板", f"已导入{result['saved_count']}个模型配置。", parent=self.owner
        )

    def _on_provider_choice(self, _event=None) -> None:
        definition = self.provider_by_display.get(self.provider_choice_var.get())
        if definition is None:
            return
        self.editing_model_profile_id = None
        self.model_vars["provider_key"].set(definition.key)
        self.model_vars["provider_name"].set(definition.display_name)
        self.model_vars["provider_kind"].set(definition.provider_kind)
        self.model_vars["auth_scheme"].set(definition.auth_scheme)
        self.model_vars["api_base_url"].set(definition.api_base_url)
        self.model_vars["profile_name"].set("")
        self.model_vars["model_name"].set("")
        self.model_vars["api_key"].set("")
        self.selected_model_catalog_row = None
        self.pending_model_catalog_rows = []
        if hasattr(self, "model_selected_summary_var"):
            self.model_selected_summary_var.set("尚未选择模型")
        if hasattr(self, "model_catalog_hint_var"):
            self.model_catalog_hint_var.set(
                "服务商已切换。请填写API Key并读取模型，随后单击选择。"
            )
        self._update_model_template_text()
        self._refresh_model_catalog()

    def _update_model_template_text(self) -> None:
        if hasattr(self, "model_template_var"):
            self.model_template_var.set(
                f"API地址自动使用：{self.model_vars['api_base_url'].get()}｜"
                f"接口兼容：{self.model_vars['compatibility_mode'].get() or '自动兼容'}｜"
                "模型名称、能力标签及参数均由所选API模型自动填写。"
            )

    @staticmethod
    def _model_type_label(value: Any) -> str:
        return {
            "FAST": "快速",
            "CHAT": "普通",
            "REASONING": "推理",
        }.get(str(value or "").upper(), str(value or "普通"))

    @classmethod
    def _catalog_model_form_values(cls, row: dict[str, Any]) -> dict[str, Any]:
        model_id = str(row.get("model_id") or "").strip()
        if not model_id:
            raise ValidationError("API返回的模型缺少Model ID")
        provider_name = str(row.get("provider_name") or "AI").strip()
        tags = {str(item).casefold() for item in row.get("capability_tags") or []}
        model_type = str(row.get("model_type") or "CHAT").upper()
        reasoning = "reasoning" in tags or model_type == "REASONING"
        return {
            "profile_name": cls._catalog_profile_name(model_id, provider_name),
            "model_name": model_id,
            "model_release": "API自动读取",
            "temperature": "0.2",
            "max_output_tokens": "4000",
            "timeout_seconds": "90",
            "retry_count": "1",
            "reasoning_effort": "high" if reasoning else "low",
            "thinking_mode": "enabled" if reasoning else "disabled",
            "compatibility_mode": "自动兼容",
        }

    def _on_model_catalog_select(self, _event=None) -> None:
        selection = self.model_catalog_tree.selection()
        if not selection or selection[0] not in self.model_catalog_rows:
            return
        row = self.model_catalog_rows[selection[0]]
        values = self._catalog_model_form_values(row)
        for key, value in values.items():
            self.model_vars[key].set(str(value))
        for key in (
            "provider_key", "provider_name", "provider_kind", "auth_scheme",
            "api_base_url",
        ):
            value = row.get(key)
            if value:
                self.model_vars[key].set(str(value))

        model_id = str(row["model_id"])
        provider_key = str(
            row.get("provider_key") or self.model_vars["provider_key"].get()
        ).casefold()
        existing = next(
            (
                profile for profile in self.analysis_repository.list_model_profiles()
                if str(profile.get("provider_key") or "").casefold() == provider_key
                and str(profile.get("model_id") or profile.get("model_name") or "") == model_id
            ),
            None,
        )
        self.editing_model_profile_id = (
            int(existing["model_profile_id"]) if existing else None
        )
        profiles = self.analysis_repository.list_model_profiles()
        self.model_default_var.set(
            bool(existing and existing.get("is_default"))
            or not any(bool(profile.get("is_default")) for profile in profiles)
        )
        self.selected_model_catalog_row = dict(row)
        tags = " / ".join(str(item) for item in row.get("capability_tags") or []) or "chat"
        reasoning = "支持" if (
            str(row.get("model_type") or "").upper() == "REASONING"
            or "reasoning" in {str(item).casefold() for item in row.get("capability_tags") or []}
        ) else "普通"
        self.model_selected_summary_var.set(
            f"已选择：{values['profile_name']}｜类型："
            f"{self._model_type_label(row.get('model_type'))}｜能力：{tags}｜"
            f"推理：{reasoning}｜默认参数已填写"
        )
        self.model_catalog_hint_var.set(
            "模型信息已自动填写。确认无误后点击“保存选中模型”。"
        )
        self._update_model_template_text()

    def _model_payload(self) -> dict[str, Any]:
        return {
            "profile_name": self.model_vars["profile_name"].get(),
            "provider_key": self.model_vars["provider_key"].get(),
            "provider_name": self.model_vars["provider_name"].get(),
            "provider_kind": self.model_vars["provider_kind"].get(),
            "auth_scheme": self.model_vars["auth_scheme"].get(),
            "api_base_url": self.model_vars["api_base_url"].get(),
            "model_name": self.model_vars["model_name"].get(),
            "model_release": self.model_vars["model_release"].get(),
            "temperature": self.model_vars["temperature"].get(),
            "max_output_tokens": self.model_vars["max_output_tokens"].get(),
            "timeout_seconds": self.model_vars["timeout_seconds"].get(),
            "retry_count": self.model_vars["retry_count"].get(),
            "reasoning_effort": self.model_vars["reasoning_effort"].get(),
            "thinking_mode": self.model_vars["thinking_mode"].get(),
            "compatibility_mode": COMPATIBILITY_MODE_CODES.get(
                self.model_vars["compatibility_mode"].get(), "AUTO"
            ),
            "is_default": self.model_default_var.get(),
        }

    def _save_model(self) -> None:
        row = self.selected_model_catalog_row
        if row is None:
            raise ValidationError("请先读取模型列表，并单击选择一个模型")
        api_key = self.model_vars["api_key"].get().strip()
        if row.get("pending_discovery") and not api_key:
            raise ValidationError("首次保存该服务商模型时必须填写API Key")
        result = self.analysis_repository.save_model_profile(
            self._model_payload(), api_key=api_key,
            model_profile_id=self.editing_model_profile_id,
        )
        catalog_rows = list(self.pending_model_catalog_rows or [row])
        self.analysis_repository.save_available_models(
            int(result["model_profile_id"]), catalog_rows
        )
        self.model_vars["api_key"].set("")
        self.pending_model_catalog_rows = []
        self.selected_model_catalog_row = None
        self.editing_model_profile_id = result["model_profile_id"]
        self._refresh_models(select_id=result["model_profile_id"])
        self._status(
            f"{row['model_id']}已保存并进入模型列表；API Key已加密，自动路由可立即使用"
        )

    def _refresh_models(self, select_id: int | None = None) -> None:
        if not hasattr(self, "model_tree"):
            return
        profiles = self.analysis_repository.list_model_profiles()
        self.model_rows = {}
        for item in self.model_tree.get_children():
            self.model_tree.delete(item)
        for profile in profiles:
            iid = str(profile["model_profile_id"])
            self.model_rows[iid] = profile
            self.model_tree.insert(
                "", "end", iid=iid,
                values=(
                    profile["profile_name"],
                    {"CONNECTED": "已连接", "FAILED": "未连接", "UNTESTED": "未测试"}.get(
                        profile.get("connection_status"), "未测试"
                    ),
                    "是" if profile["is_default"] else "否",
                    profile["provider_name"], profile["model_name"],
                ),
            )
        self.ai_model_combo["values"] = [
            f"{profile['profile_name']} · {profile['model_name']} · V{profile['version_no']}"
            for profile in profiles
        ] if hasattr(self, "ai_model_combo") else []
        self.ai_model_display_to_id = {
            f"{profile['profile_name']} · {profile['model_name']} · V{profile['version_no']}": profile["model_profile_id"]
            for profile in profiles
        }
        default_display = next(
            (display for display, profile_id in self.ai_model_display_to_id.items()
             if next((p for p in profiles if p["model_profile_id"] == profile_id), {}).get("is_default")),
            next(iter(self.ai_model_display_to_id), ""),
        )
        if hasattr(self, "ai_model_combo"):
            if self.ai_model_combo.get() not in self.ai_model_display_to_id:
                self.ai_model_combo.set(default_display)
        candidate = select_id or self.editing_model_profile_id
        if candidate is not None and str(candidate) in self.model_rows:
            self.model_tree.selection_set(str(candidate))
            self._load_model_form(self.model_rows[str(candidate)])
        self._refresh_model_catalog()

    def _on_model_select(self, _event=None) -> None:
        selection = self.model_tree.selection()
        if selection:
            self._load_model_form(self.model_rows[selection[0]])

    def _load_model_form(self, profile: dict[str, Any]) -> None:
        self.editing_model_profile_id = int(profile["model_profile_id"])
        for key in (
            "profile_name", "provider_key", "provider_name", "provider_kind", "auth_scheme",
            "api_base_url", "model_name", "model_release",
            "temperature", "max_output_tokens", "timeout_seconds", "retry_count",
            "reasoning_effort", "thinking_mode",
        ):
            self.model_vars[key].set(_value(profile[key]))
        definition = provider_definition(
            str(profile.get("provider_key") or profile.get("provider_name") or "custom")
        )
        self.provider_choice_var.set(definition.display_name)
        self.model_vars["compatibility_mode"].set(
            COMPATIBILITY_MODE_LABELS.get(
                str(profile.get("compatibility_mode") or "AUTO"), "自动兼容"
            )
        )
        self.model_vars["api_key"].set("")
        self.model_default_var.set(bool(profile["is_default"]))
        self.selected_model_catalog_row = None
        if hasattr(self, "model_selected_summary_var"):
            self.model_selected_summary_var.set(
                f"已保存模型：{profile['profile_name']}｜Model ID：{profile['model_name']}"
            )
        self._update_model_template_text()
        self.model_key_hint_var.set(
            f"已加密保存：{profile['api_key_hint']}。不填写新Key将继续使用原Key；每次保存生成新版本。"
        )

    def _new_model_form(self) -> None:
        self.editing_model_profile_id = None
        for variable in self.model_vars.values():
            variable.set("")
        self._apply_deepseek_template()
        self.model_vars["model_name"].set("")
        self.model_vars["profile_name"].set("")
        self.selected_model_catalog_row = None
        self.pending_model_catalog_rows = []
        self._update_model_template_text()
        self.model_default_var.set(False)
        self.model_key_hint_var.set(
            "同一服务商可复用已加密的共享API Key；首次配置该服务商时才需要填写。"
        )
        if hasattr(self, "model_selected_summary_var"):
            self.model_selected_summary_var.set("尚未选择模型")
        if hasattr(self, "model_catalog_hint_var"):
            self.model_catalog_hint_var.set(
                "请填写API Key并读取模型；系统不再要求手动输入模型名称和能力。"
            )

    def _edit_selected_model(self) -> None:
        selection = self.model_tree.selection()
        if not selection:
            raise ValidationError("请先在模型列表中选择要编辑的配置")
        self._load_model_form(self.model_rows[selection[0]])
        self._status("已进入编辑状态；保存后生成新的配置版本")

    def _set_default_model(self) -> None:
        if self.editing_model_profile_id is None:
            raise ValidationError("请先选择一个已保存配置")
        self.analysis_repository.set_default_model(self.editing_model_profile_id)
        self._refresh_models(select_id=self.editing_model_profile_id)
        self._status("默认分析模型已切换")

    def _delete_model(self) -> None:
        if self.editing_model_profile_id is None:
            raise ValidationError("请先选择要删除的模型配置")
        profile = self.analysis_repository.get_model_profile(self.editing_model_profile_id)
        if profile is None:
            raise ValidationError("模型配置不存在或已删除")
        message = "确定删除该模型配置？"
        if profile["is_default"]:
            message += "\n\n该模型当前为默认模型；删除后将暂时没有默认模型，需要重新设置。"
        if not messagebox.askyesno("删除模型", message, parent=self.owner):
            self._status("已取消删除模型")
            return
        result = self.analysis_repository.delete_model_profile(self.editing_model_profile_id)
        self.editing_model_profile_id = None
        self._new_model_form()
        self._refresh_models()
        suffix = "；当前已没有默认模型" if result["was_default"] else ""
        messagebox.showinfo(
            "删除成功", f"模型“{result['profile_name']}”已删除{suffix}。", parent=self.owner
        )
        self._status(f"模型配置已删除{suffix}")

    def _start_model_test(self) -> None:
        if self.editing_model_profile_id is None:
            raise ValidationError("请先保存模型配置，再执行连接测试")
        profile = self.analysis_repository.get_model_profile(self.editing_model_profile_id)
        if profile is None:
            raise ValidationError("模型配置不存在")
        self.model_test_button.configure(state="disabled")
        self._status("正在测试模型连接，不会记录API Key……")

        def worker() -> None:
            try:
                key = self.analysis_repository.get_model_api_key(profile["current_version_id"])
                result = AIProviderManager().test_connection(profile, key)
                self.analysis_repository.record_model_connection_test(
                    profile["model_profile_id"], connected=True
                )
                error = None
            except Exception as exc:
                result, error = None, str(exc)
                try:
                    self.analysis_repository.record_model_connection_test(
                        profile["model_profile_id"], connected=False, error=error
                    )
                except Exception:
                    pass
            self.owner.after(
                0,
                lambda: self._finish_model_test(
                    profile["model_profile_id"], result, error
                ),
            )

        threading.Thread(target=worker, daemon=True).start()

    def _finish_model_test(
        self,
        model_profile_id: int,
        result: dict[str, Any] | None,
        error: str | None,
    ) -> None:
        self.model_test_button.configure(state="normal")
        self._refresh_models(select_id=model_profile_id)
        if error:
            messagebox.showerror("连接测试失败", error, parent=self.owner)
            self._status("模型连接测试失败；API Key未写入日志")
        else:
            messagebox.showinfo(
                "连接成功", f"模型响应：{result['response_model']}\nAPI Key未显示、未记录。", parent=self.owner
            )
            self._status("模型连接测试通过")

    def _start_model_catalog_refresh(self) -> None:
        entered_api_key = self.model_vars["api_key"].get().strip()
        pending = bool(entered_api_key) or self.editing_model_profile_id is None
        if pending:
            api_key = entered_api_key
            if not api_key:
                raise ValidationError("请先填写API Key，再读取可用模型")
            profile = self._model_payload()
            profile["model_name"] = profile.get("model_name") or "discovery-only"
        else:
            profile = self.analysis_repository.get_model_profile(self.editing_model_profile_id)
            if profile is None:
                raise ValidationError("模型配置不存在")
            api_key = ""
        discovery_context = {
            "provider_key": str(self.model_vars["provider_key"].get()),
            "provider_name": str(self.model_vars["provider_name"].get()),
            "provider_kind": str(self.model_vars["provider_kind"].get()),
            "auth_scheme": str(self.model_vars["auth_scheme"].get()),
            "api_base_url": str(self.model_vars["api_base_url"].get()),
        }
        self.selected_model_catalog_row = None
        self.pending_model_catalog_rows = []
        self.model_vars["model_name"].set("")
        self.model_vars["profile_name"].set("")
        self.model_selected_summary_var.set("正在读取模型列表……")
        self.model_catalog_hint_var.set("正在调用供应商API，请稍候。")
        self._refresh_model_catalog()
        self.model_catalog_button.configure(state="disabled")
        self._status("正在通过模型供应商API读取可用模型；不会重新保存API Key……")

        def worker() -> None:
            try:
                key = api_key or self.analysis_repository.get_model_api_key(profile["current_version_id"])
                raw_models = AIProviderManager().list_models(profile, key)
                if pending:
                    rows = [
                        {
                            **infer_model_metadata(str(item.get("model_id") or "")),
                            **dict(item),
                            **discovery_context,
                            "pending_discovery": True,
                        }
                        for item in raw_models
                    ]
                else:
                    rows = self.analysis_repository.save_available_models(
                        profile["model_profile_id"], raw_models
                    )
                error = None
            except Exception as exc:
                rows, error = [], str(exc)
            self.owner.after(
                0,
                lambda: self._finish_model_catalog_refresh(rows, error, pending=pending),
            )

        threading.Thread(target=worker, daemon=True).start()

    def _finish_model_catalog_refresh(
        self,
        rows: list[dict[str, Any]],
        error: str | None,
        *,
        pending: bool = False,
    ) -> None:
        self.model_catalog_button.configure(state="normal")
        if error:
            self.pending_model_catalog_rows = []
            self._refresh_model_catalog()
            messagebox.showerror("读取模型失败", error, parent=self.owner)
            self._status("可用模型读取失败；现有模型配置和API Key均未改变")
            self.model_catalog_hint_var.set(
                "读取失败。请检查服务商、API Key和网络后重试。"
            )
            self.model_selected_summary_var.set("尚未选择模型")
            return
        if pending:
            self.pending_model_catalog_rows = rows
        self._refresh_model_catalog()
        self.model_catalog_hint_var.set(
            f"已读取{len(rows)}个模型。请单击一行选择；无需手动填写名称或能力。"
        )
        self.model_selected_summary_var.set("尚未选择模型")
        self._status(f"已从API读取{len(rows)}个可用模型，并更新能力标签")
        messagebox.showinfo(
            "读取完成",
            f"已读取{len(rows)}个可用模型。\n模型名称来自API，能力标签为本地保守推断。",
            parent=self.owner,
        )

    def _refresh_model_catalog(self) -> None:
        if not hasattr(self, "model_catalog_tree"):
            return
        saved_rows = self.analysis_repository.list_available_models()
        pending_rows = list(getattr(self, "pending_model_catalog_rows", []) or [])
        current_provider = str(
            self.model_vars["provider_name"].get()
            if hasattr(self, "model_vars") else ""
        ).casefold()
        visible_saved_rows = [
            row for row in saved_rows
            if not current_provider
            or str(row.get("provider_name") or "").casefold() == current_provider
        ]
        visible_by_identity: dict[tuple[str, str], dict[str, Any]] = {}
        for row in visible_saved_rows + pending_rows:
            identity = (
                str(row.get("provider_name") or current_provider).casefold(),
                str(row.get("model_id") or "").casefold(),
            )
            if identity[1]:
                visible_by_identity[identity] = row
        rows = list(visible_by_identity.values())
        self.model_catalog_rows = {}
        for item in self.model_catalog_tree.get_children():
            self.model_catalog_tree.delete(item)
        manual_choices: dict[str, tuple[int, str]] = {}
        for row in rows:
            iid = (
                f"C{row['model_catalog_id']}"
                if row.get("model_catalog_id")
                else f"P{len(self.model_catalog_rows) + 1}"
            )
            self.model_catalog_rows[iid] = row
            self.model_catalog_tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    self._catalog_profile_name(
                        str(row["model_id"]),
                        str(row.get("provider_name") or "AI"),
                    ),
                    row["model_id"],
                    self._model_type_label(row.get("model_type")),
                    " / ".join(row.get("capability_tags") or []),
                    "支持" if (
                        str(row.get("model_type") or "").upper() == "REASONING"
                        or "reasoning" in {
                            str(item).casefold()
                            for item in row.get("capability_tags") or []
                        }
                    ) else "普通",
                ),
            )
        for row in saved_rows:
            if not row.get("model_profile_id"):
                continue
            display = (
                f"{row.get('model_name') or row['model_id']} · "
                f"{row.get('profile_name') or ''}"
            )
            manual_choices[display] = (
                int(row["model_profile_id"]), str(row["model_id"])
            )
        if hasattr(self, "provider_credential_tree"):
            for item in self.provider_credential_tree.get_children():
                self.provider_credential_tree.delete(item)
            for credential in self.analysis_repository.list_provider_credentials():
                self.provider_credential_tree.insert(
                    "",
                    "end",
                    values=(
                        credential["provider_name"],
                        credential["api_base_url"],
                        credential["model_count"],
                        credential["api_key_hint"] or "已加密",
                    ),
                )
        self.model_manual_choices = manual_choices
        self.model_manual_combo.configure(values=tuple(manual_choices))
        setting = self.analysis_repository.get_model_routing_settings()
        mode = str(setting.get("selection_mode") or "AUTO")
        self.model_routing_mode_var.set("手动固定" if mode == "MANUAL" else "自动选择")
        selected = next(
            (
                label for label, value in manual_choices.items()
                if value == (
                    int(setting.get("manual_model_profile_id") or 0),
                    str(setting.get("manual_model_id") or ""),
                )
            ),
            next(iter(manual_choices), ""),
        )
        self.model_manual_var.set(selected)
        stats = self.analysis_repository.model_usage_statistics()
        self.model_usage_stats_var.set(
            "模型使用统计："
            f"调用{stats['call_count']}次｜Token {stats['total_tokens']}｜"
            f"简单{stats['simple_calls']} / 中等{stats['medium_calls']} / 复杂{stats['complex_calls']}"
        )
        if hasattr(self.owner, "_refresh_ai_model_route_choices"):
            self.owner._refresh_ai_model_route_choices()

    def _show_model_catalog_menu(self, event: tk.Event) -> None:
        iid = self.model_catalog_tree.identify_row(event.y)
        if not iid:
            return
        self.model_catalog_tree.selection_set(iid)
        self.model_catalog_tree.focus(iid)
        self.model_catalog_menu.tk_popup(event.x_root, event.y_root)

    @staticmethod
    def _catalog_profile_name(model_id: str, provider_name: str) -> str:
        lowered = model_id.casefold()
        if "deepseek-v4-pro" in lowered:
            return "DeepSeek V4 PRO"
        if "deepseek-v4-flash" in lowered:
            return "DeepSeek V4 Flash"
        return f"{provider_name} · {model_id}"

    def _add_selected_catalog_model(self) -> None:
        self._on_model_catalog_select()
        self._save_model()

    def _save_model_routing_setting(self) -> None:
        mode = "MANUAL" if self.model_routing_mode_var.get() == "手动固定" else "AUTO"
        profile_id = None
        model_id = ""
        if mode == "MANUAL":
            selected = self.model_manual_choices.get(self.model_manual_var.get())
            if selected is None:
                raise ValidationError("手动模式必须选择一个API返回的可用模型")
            profile_id, model_id = selected
        self.analysis_repository.save_model_routing_settings(
            selection_mode=mode,
            manual_model_profile_id=profile_id,
            manual_model_id=model_id,
        )
        self._refresh_model_catalog()
        self._status("智能模型路由设置已保存；聊天窗口仍可对单次问题手动覆盖")

    # ----- AI analysis UI -----

    def _build_ai_tab(self) -> None:
        controls = ttk.LabelFrame(self.ai_tab, text="账号成长投资分析", padding=8)
        controls.pack(fill="x")
        self.ai_goal_var = tk.StringVar(value="最低成本补齐五开短板并提升账号保值能力")
        ttk.Label(controls, text="本次目标*").grid(row=0, column=0, padx=(4, 6))
        ttk.Entry(controls, textvariable=self.ai_goal_var, width=60).grid(row=0, column=1, sticky="ew", padx=(0, 10))
        ttk.Label(controls, text="使用模型").grid(row=0, column=2, padx=(0, 6))
        self.ai_model_combo = ttk.Combobox(controls, state="readonly", width=32)
        self.ai_model_combo.grid(row=0, column=3, padx=(0, 10))
        self.ai_model_display_to_id: dict[str, int] = {}
        self.ai_start_button = ttk.Button(controls, text="开始正式分析", command=lambda: self._run(self._start_ai_analysis))
        self.ai_start_button.grid(row=0, column=4)
        controls.columnconfigure(1, weight=1)
        self.ai_gate_var = tk.StringVar(
            value="正式输出前自动检查：账号、目标、来源、数字依据、三个方案和风险；任一失败则不显示正式方案。"
        )
        ttk.Label(controls, textvariable=self.ai_gate_var, foreground="#2e74b5").grid(
            row=1, column=0, columnspan=5, sticky="w", pady=(8, 0)
        )
        result_frame = ttk.LabelFrame(self.ai_tab, text="经自动校验的正式方案", padding=6)
        result_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.ai_result_text = StructuredTextTable(result_frame, height=20)
        self.ai_result_text.pack(fill="both", expand=True)

    def _start_ai_analysis(self) -> None:
        group_id = self._current_group_id()
        goal = self.ai_goal_var.get().strip()
        if not goal:
            raise ValidationError("分析前必须确认用户目标")
        profile_id = self.ai_model_display_to_id.get(self.ai_model_combo.get())
        if profile_id is None:
            raise ValidationError("请先在“模型设置”页保存并选择模型")
        self.ai_start_button.configure(state="disabled")
        self.ai_gate_var.set("正在依次读取账号、个人资料、攻略、价格和投资历史，并执行分析……")
        self._set_text(self.ai_result_text, "分析进行中。只有通过全部自动校验后才会显示正式方案。", readonly=True)

        def worker() -> None:
            try:
                result = self.ai_engine.run(group_id, goal, profile_id)
                error = None
            except Exception as exc:
                result, error = None, str(exc)
            self.owner.after(0, lambda: self._finish_ai_analysis(result, error))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_ai_analysis(self, result: dict[str, Any] | None, error: str | None) -> None:
        self.ai_start_button.configure(state="normal")
        if error:
            self.ai_gate_var.set("分析发生错误，未输出正式方案。")
            self._set_text(self.ai_result_text, f"分析失败：{error}", readonly=True)
        elif result and result["status"] == "COMPLETED":
            self.ai_gate_var.set(
                f"分析 #{result['analysis_run_id']} 已通过六项自动校验；以下方案可追溯但仍需你决定是否采纳。"
            )
            self._set_text(
                self.ai_result_text,
                format_analysis_output(result["output"], result.get("evidence_registry")),
                readonly=True,
            )
        else:
            errors = (result or {}).get("validation", {}).get("errors", ["未知错误"])
            self.ai_gate_var.set("自动校验未通过，因此没有输出正式方案。")
            self._set_text(
                self.ai_result_text,
                "本次分析未形成正式方案：\n\n" + "\n".join(f"- {item}" for item in errors),
                readonly=True,
            )
        self._refresh_analysis_history()

    # ----- analysis history UI -----

    def _build_history_tab(self) -> None:
        controls = ttk.Frame(self.history_tab)
        controls.pack(fill="x")
        ttk.Button(controls, text="刷新历史", command=self._refresh_analysis_history).pack(side="left")
        ttk.Label(controls, text="旧分析永久保留；只能记录是否采纳，不会覆盖方案。", foreground="#5b6570").pack(side="left", padx=12)
        pane = ttk.Panedwindow(self.history_tab, orient="vertical")
        pane.pack(fill="both", expand=True, pady=(8, 0))
        list_frame = ttk.LabelFrame(pane, text="分析历史", padding=6)
        detail_frame = ttk.LabelFrame(pane, text="分析详情与证据", padding=6)
        pane.add(list_frame, weight=2)
        pane.add(detail_frame, weight=3)
        self.analysis_tree = ttk.Treeview(
            list_frame, columns=("id", "time", "goal", "model", "status", "adoption"), show="headings"
        )
        for key, title, width in (
            ("id", "分析ID", 70), ("time", "分析时间", 155), ("goal", "用户目标", 330),
            ("model", "模型/版本", 180), ("status", "状态", 120), ("adoption", "采纳情况", 100),
        ):
            self.analysis_tree.heading(key, text=title)
            self.analysis_tree.column(key, width=width, anchor="center")
        self.analysis_tree.pack(fill="both", expand=True)
        self.analysis_tree.bind("<<TreeviewSelect>>", self._on_analysis_history_select)
        actions = ttk.Frame(detail_frame)
        actions.pack(fill="x", pady=(0, 6))
        for label, code in (
            ("采纳A", "ADOPTED_A"), ("采纳B", "ADOPTED_B"), ("采纳C", "ADOPTED_C"),
            ("不采纳", "REJECTED"), ("恢复未决定", "UNDECIDED"),
        ):
            ttk.Button(actions, text=label, command=lambda value=code: self._run(lambda: self._set_adoption(value))).pack(side="left", padx=(0, 5))
        self.analysis_detail = StructuredTextTable(detail_frame, height=18)
        self.analysis_detail.pack(fill="both", expand=True)

    def _refresh_analysis_history(self) -> None:
        if not hasattr(self, "analysis_tree"):
            return
        rows = self.analysis_repository.list_analysis_runs(self.owner.current_group_id)
        self.analysis_rows = {}
        for item in self.analysis_tree.get_children():
            self.analysis_tree.delete(item)
        for row in rows:
            iid = str(row["analysis_run_id"])
            self.analysis_rows[iid] = row
            model_label = f"{row.get('profile_name') or '未调用'} / {row.get('model_name') or '-'}"
            self.analysis_tree.insert(
                "", "end", iid=iid,
                values=(row["analysis_run_id"], row["created_at"], row["user_goal"], model_label,
                        ANALYSIS_STATUS_LABELS[row["status"]], ADOPTION_LABELS[row["user_adoption"]]),
            )

    def _on_analysis_history_select(self, _event=None) -> None:
        selection = self.analysis_tree.selection()
        if not selection:
            return
        detail = self.analysis_repository.get_analysis_run(int(selection[0]))
        if detail is None:
            return
        lines = [
            f"分析ID：{detail['analysis_run_id']}", f"时间：{detail['created_at']}",
            f"目标：{detail['user_goal']}",
            f"模型：{detail.get('profile_name') or '未调用'} / {detail.get('model_name') or '-'} / V{detail.get('version_no') or '-'}",
            f"提示规则版本：{detail['prompt_rule_version']}",
            f"状态：{ANALYSIS_STATUS_LABELS[detail['status']]}",
            f"采纳情况：{ADOPTION_LABELS[detail['user_adoption']]}", "",
            "自动校验：", json.dumps(detail["validation"], ensure_ascii=False, indent=2), "",
            "使用证据：",
            *(f"- {item['evidence_type']} {item['evidence_external_id']}｜{item['source_position']}" for item in detail["evidence"]),
            "", "输出：",
        ]
        if detail["final_output"]:
            lines.append(
                format_analysis_output(detail["final_output"], detail["evidence_registry"])
            )
        else:
            lines.append("没有通过校验的正式方案。")
        self._set_text(self.analysis_detail, "\n".join(lines), readonly=True)

    def _set_adoption(self, adoption: str) -> None:
        selection = self.analysis_tree.selection()
        if not selection:
            raise ValidationError("请先选择一条分析历史")
        self.analysis_repository.set_analysis_adoption(int(selection[0]), adoption)
        selected = int(selection[0])
        self._refresh_analysis_history()
        if str(selected) in self.analysis_rows:
            self.analysis_tree.selection_set(str(selected))
            self._on_analysis_history_select()
        self._status(f"分析 #{selected} 的采纳状态已更新；原方案内容没有改变")
