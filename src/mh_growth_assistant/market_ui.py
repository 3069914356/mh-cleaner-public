from __future__ import annotations

import tkinter as tk
from datetime import date
from tkinter import messagebox, ttk
from typing import Any

from .analysis_repository import AnalysisRepository
from .currency import format_dual_price
from .market_analysis import MarketPurchaseAnalyzer, format_market_analysis
from .market_parser import parse_market_observation
from .repository import ValidationError
from .structured_text_table import StructuredTextTable


KIND_LABELS = {"装备": "EQUIPMENT", "宝宝": "PET"}
KIND_CODES = {value: key for key, value in KIND_LABELS.items()}
CURRENCY_LABELS = {"游戏币（万）": "GAME_COIN_WAN", "人民币（元）": "CNY"}
CURRENCY_CODES = {value: key for key, value in CURRENCY_LABELS.items()}


def _value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return str(value)


class MarketUI:
    def __init__(self, owner: Any, analysis_repository: AnalysisRepository):
        self.owner = owner
        self.analysis_repository = analysis_repository
        self.analyzer = MarketPurchaseAnalyzer(
            owner.repository, analysis_repository, owner.knowledge_repository,
            getattr(owner, "game_rule_repository", None),
        )
        self.market_draft_ready = False
        self.market_rows: dict[str, dict[str, Any]] = {}
        self.observation_display_to_id: dict[str, int] = {}

        self.observation_tab = ttk.Frame(owner.notebook, padding=12)
        self.analysis_tab = ttk.Frame(owner.notebook, padding=12)
        owner.notebook.add(self.observation_tab, text="16. 市场观察")
        owner.notebook.add(self.analysis_tab, text="17. 装备宝宝购买分析")
        self._build_observation_tab()
        self._build_analysis_tab()
        self._refresh_observations()

    def _run(self, action) -> None:
        try:
            action()
        except ValidationError as exc:
            messagebox.showwarning("请检查内容", str(exc), parent=self.owner)
        except ValueError as exc:
            messagebox.showwarning("无法识别", str(exc), parent=self.owner)
        except Exception as exc:
            messagebox.showerror("操作失败", f"发生未预期错误：{exc}", parent=self.owner)

    def _build_observation_tab(self) -> None:
        pane = ttk.Panedwindow(self.observation_tab, orient="vertical")
        pane.pack(fill="both", expand=True)
        entry = ttk.LabelFrame(pane, text="自然语言录入市场观察（先识别，后人工确认）", padding=8)
        history = ttk.LabelFrame(pane, text="市场样本历史（不可覆盖、不可删除）", padding=8)
        pane.add(entry, weight=3)
        pane.add(history, weight=2)

        raw_row = ttk.Frame(entry)
        raw_row.pack(fill="x")
        self.market_raw_text = tk.Text(
            raw_row, height=3, wrap="word", font=("Microsoft YaHei UI", 10)
        )
        self.market_raw_text.pack(side="left", fill="x", expand=True)
        raw_buttons = ttk.Frame(raw_row)
        raw_buttons.pack(side="left", padx=(8, 0))
        ttk.Button(
            raw_buttons,
            text="自动识别（不保存）",
            command=lambda: self._run(self._parse_observation),
        ).pack(fill="x")
        ttk.Button(raw_buttons, text="清空", command=self._clear_form).pack(
            fill="x", pady=(6, 0)
        )

        fields = (
            "item_kind", "item_type", "standard_name", "item_level",
            "sect_requirement", "primary_attributes", "special_effects",
            "set_effect", "gem_summary", "growth", "qualification_summary",
            "skill_count", "skill_combo", "pet_equipment", "price_amount",
            "input_currency", "server_name", "observed_at", "source", "user_note",
        )
        self.market_vars = {key: tk.StringVar() for key in fields}
        self.market_vars["item_kind"].set("装备")
        self.market_vars["input_currency"].set("游戏币（万）")
        self.market_vars["observed_at"].set(date.today().isoformat())
        self.market_vars["source"].set("用户市场观察")
        form = ttk.Frame(entry)
        form.pack(fill="x", pady=(8, 0))
        labels = (
            ("类别*", "item_kind"), ("类型*", "item_type"), ("标准名称*", "standard_name"),
            ("等级", "item_level"), ("门派需求", "sect_requirement"), ("属性规格", "primary_attributes"),
            ("特技/特效", "special_effects"), ("套装", "set_effect"), ("宝石", "gem_summary"),
            ("成长", "growth"), ("资质", "qualification_summary"), ("技能数量", "skill_count"),
            ("技能组合", "skill_combo"), ("宝宝装备", "pet_equipment"), ("价格*", "price_amount"),
            ("输入币种*", "input_currency"), ("服务器", "server_name"), ("观察时间*", "observed_at"),
            ("来源*", "source"), ("用户备注", "user_note"),
        )
        for index, (label, key) in enumerate(labels):
            row, column = divmod(index, 3)
            ttk.Label(form, text=label).grid(
                row=row, column=column * 2, sticky="e", padx=(4, 6), pady=3
            )
            if key == "item_kind":
                widget = ttk.Combobox(
                    form, textvariable=self.market_vars[key], values=tuple(KIND_LABELS),
                    state="readonly", width=18,
                )
            elif key == "input_currency":
                widget = ttk.Combobox(
                    form, textvariable=self.market_vars[key], values=tuple(CURRENCY_LABELS),
                    state="readonly", width=18,
                )
            else:
                widget = ttk.Entry(form, textvariable=self.market_vars[key], width=24)
            widget.grid(row=row, column=column * 2 + 1, sticky="ew", padx=(0, 10), pady=3)
        for column in (1, 3, 5):
            form.columnconfigure(column, weight=1)
        self.market_parse_status_var = tk.StringVar(
            value="尚未识别。市场记录必须人工确认后保存，历史不会覆盖。"
        )
        bottom = ttk.Frame(entry)
        bottom.pack(fill="x", pady=(7, 0))
        ttk.Label(
            bottom, textvariable=self.market_parse_status_var,
            foreground="#2e74b5", wraplength=900,
        ).pack(side="left", fill="x", expand=True)
        ttk.Button(
            bottom,
            text="确认并保存市场观察",
            command=lambda: self._run(self._save_observation),
        ).pack(side="right")

        self.market_tree = ttk.Treeview(
            history,
            columns=("id", "kind", "name", "spec", "price", "server", "time", "source"),
            show="headings",
            height=9,
        )
        for key, title, width in (
            ("id", "观察ID", 70), ("kind", "类别", 65), ("name", "标准名称", 110),
            ("spec", "属性规格", 230), ("price", "游戏币优先价格", 210),
            ("server", "服务器", 90), ("time", "时间", 100), ("source", "来源", 140),
        ):
            self.market_tree.heading(key, text=title)
            self.market_tree.column(key, width=width, anchor="center")
        y_scroll = ttk.Scrollbar(history, orient="vertical", command=self.market_tree.yview)
        self.market_tree.configure(yscrollcommand=y_scroll.set)
        self.market_tree.pack(side="left", fill="both", expand=True)
        y_scroll.pack(side="right", fill="y")

    def _build_analysis_tab(self) -> None:
        controls = ttk.LabelFrame(
            self.analysis_tab, text="读取当前五开、历史样本、价格记录和攻略后分析", padding=8
        )
        controls.pack(fill="x")
        ttk.Label(controls, text="市场观察记录").pack(side="left", padx=(0, 6))
        self.market_analysis_observation_var = tk.StringVar()
        self.market_analysis_combo = ttk.Combobox(
            controls, textvariable=self.market_analysis_observation_var,
            state="readonly", width=72,
        )
        self.market_analysis_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(
            controls,
            text="分析是否适合与是否值得购买",
            command=lambda: self._run(self._analyze_purchase),
        ).pack(side="left")
        warning = ttk.Label(
            self.analysis_tab,
            text="禁止规则：没有两个以上相似样本时只显示“样本不足，仅供参考”；没有账号快照时不判断适配。",
            foreground="#9a6700",
        )
        warning.pack(fill="x", pady=(8, 0))
        result_frame = ttk.LabelFrame(self.analysis_tab, text="购买分析、样本依据与攻略来源", padding=8)
        result_frame.pack(fill="both", expand=True, pady=(8, 0))
        self.market_analysis_text = StructuredTextTable(result_frame, height=20)
        self.market_analysis_text.pack(fill="both", expand=True)

    def _parse_observation(self) -> None:
        parsed = parse_market_observation(self.market_raw_text.get("1.0", "end-1c"))
        for key in (
            "item_type", "standard_name", "item_level", "sect_requirement",
            "primary_attributes", "special_effects", "set_effect", "gem_summary",
            "growth", "qualification_summary", "skill_count", "skill_combo",
            "pet_equipment", "price_amount", "server_name", "observed_at", "source",
            "user_note",
        ):
            self.market_vars[key].set(_value(getattr(parsed, key)))
        self.market_vars["item_kind"].set(KIND_CODES[parsed.item_kind])
        self.market_vars["input_currency"].set(CURRENCY_CODES[parsed.input_currency])
        self.market_draft_ready = True
        display = "未识别价格"
        if parsed.price_amount is not None:
            rate = self.analysis_repository.get_exchange_rate()
            if parsed.input_currency == "GAME_COIN_WAN":
                display = format_dual_price(parsed.price_amount, rate=rate)
            else:
                game_coin = parsed.price_amount / float(rate["cny_per_game_coin_wan"])
                display = format_dual_price(game_coin, parsed.price_amount, input_currency="CNY")
        warnings = "；".join(parsed.warnings) or "主要字段已识别"
        self.market_parse_status_var.set(
            f"识别置信度：{parsed.confidence}。{warnings}。价格：{display}。请人工核对。"
        )

    def _payload(self) -> dict[str, Any]:
        if not self.market_draft_ready:
            raise ValidationError("必须先自动识别，再人工确认保存")
        raw_text = self.market_raw_text.get("1.0", "end-1c").strip()
        attributes = self.market_vars["primary_attributes"].get().strip()
        specification_parts = [
            f"{self.market_vars['item_level'].get().strip()}级"
            if self.market_vars["item_level"].get().strip() else "",
            self.market_vars["sect_requirement"].get().strip(),
            attributes,
            self.market_vars["special_effects"].get().strip(),
            self.market_vars["set_effect"].get().strip(),
            self.market_vars["gem_summary"].get().strip(),
            f"成长{self.market_vars['growth'].get().strip()}"
            if self.market_vars["growth"].get().strip() else "",
            f"{self.market_vars['skill_count'].get().strip()}技能"
            if self.market_vars["skill_count"].get().strip() else "",
            self.market_vars["skill_combo"].get().strip(),
        ]
        return {
            **{key: variable.get() for key, variable in self.market_vars.items()},
            "item_kind": KIND_LABELS[self.market_vars["item_kind"].get()],
            "input_currency": CURRENCY_LABELS[self.market_vars["input_currency"].get()],
            "attribute_spec": "、".join(part for part in specification_parts if part),
            "raw_text": raw_text,
        }

    def _save_observation(self) -> None:
        observation_id = self.analysis_repository.add_market_observation(self._payload())
        self._clear_form()
        self._refresh_observations()
        self.owner.status_var.set(f"市场观察 #{observation_id} 已保存，历史不会覆盖")

    def _clear_form(self) -> None:
        self.market_raw_text.configure(state="normal")
        self.market_raw_text.delete("1.0", "end")
        for variable in self.market_vars.values():
            variable.set("")
        self.market_vars["item_kind"].set("装备")
        self.market_vars["input_currency"].set("游戏币（万）")
        self.market_vars["observed_at"].set(date.today().isoformat())
        self.market_vars["source"].set("用户市场观察")
        self.market_draft_ready = False
        self.market_parse_status_var.set("尚未识别。市场记录必须人工确认后保存，历史不会覆盖。")

    def _refresh_observations(self) -> None:
        rows = self.analysis_repository.list_market_observations()
        self.market_rows = {}
        for item in self.market_tree.get_children():
            self.market_tree.delete(item)
        displays: list[str] = []
        self.observation_display_to_id = {}
        for row in rows:
            iid = str(row["market_observation_id"])
            self.market_rows[iid] = row
            price = format_dual_price(
                row["game_coin_price_wan"], row["cny_equivalent"],
                input_currency=row["input_currency"],
            )
            self.market_tree.insert(
                "", "end", iid=iid,
                values=(
                    row["market_observation_id"], KIND_CODES[row["item_kind"]],
                    row["standard_name"], row["attribute_spec"], price,
                    row["server_name"] or "未填", row["observed_at"], row["source"],
                ),
            )
            display = f"#{row['market_observation_id']}｜{KIND_CODES[row['item_kind']]}｜{row['standard_name']}｜{price}"
            displays.append(display)
            self.observation_display_to_id[display] = int(row["market_observation_id"])
        self.market_analysis_combo["values"] = tuple(displays)
        if displays:
            self.market_analysis_observation_var.set(displays[0])
        else:
            self.market_analysis_observation_var.set("")

    def _analyze_purchase(self) -> None:
        if self.owner.current_group_id is None:
            raise ValidationError("请先选择一个五开组合")
        observation_id = self.observation_display_to_id.get(
            self.market_analysis_observation_var.get()
        )
        if observation_id is None:
            raise ValidationError("请先选择一条市场观察记录")
        result = self.analyzer.analyze(observation_id, int(self.owner.current_group_id))
        self.market_analysis_text.configure(state="normal")
        self.market_analysis_text.delete("1.0", "end")
        self.market_analysis_text.insert("1.0", format_market_analysis(result))
        self.market_analysis_text.configure(state="disabled")
        self.owner.status_var.set(
            f"购买分析 #{result['market_analysis_id']} 已完成并保存来源"
        )

    def refresh_context(self) -> None:
        self._refresh_observations()
