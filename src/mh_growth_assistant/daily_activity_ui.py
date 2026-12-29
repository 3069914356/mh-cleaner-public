from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
import tkinter as tk
from tkinter import messagebox, ttk

from .daily_activity import DailyActivityService
from .structured_text_table import StructuredTextTable
from .ui_plain_language import schedule_text, status_text, user_friendly_text


WEEKDAY_NAMES = {
    1: "星期一", 2: "星期二", 3: "星期三", 4: "星期四",
    5: "星期五", 6: "星期六", 7: "星期日",
}


class DailyActivityUI:
    """Daily activity cockpit backed only by confirmed activity facts."""

    def __init__(
        self,
        app: Any,
        service: DailyActivityService,
        *,
        submit_background: Any,
        update_service: Any | None = None,
    ):
        self.app = app
        self.service = service
        self.submit_background = submit_background
        self.update_service = update_service
        self.frame = ttk.Frame(app.notebook)
        app.notebook.add(self.frame, text="每日活动")
        self.page_canvas = tk.Canvas(self.frame, highlightthickness=0)
        self.page_scrollbar = ttk.Scrollbar(
            self.frame, orient="vertical", command=self.page_canvas.yview
        )
        self.page_canvas.configure(yscrollcommand=self.page_scrollbar.set)
        self.page_canvas.pack(side="left", fill="both", expand=True)
        self.page_scrollbar.pack(side="right", fill="y")
        self.content = ttk.Frame(self.page_canvas, padding=14)
        self._content_window = self.page_canvas.create_window(
            (0, 0), window=self.content, anchor="nw"
        )
        self.content.bind(
            "<Configure>",
            lambda _event: self.page_canvas.configure(scrollregion=self.page_canvas.bbox("all")),
            add="+",
        )
        self.page_canvas.bind(
            "<Configure>",
            lambda event: self.page_canvas.itemconfigure(self._content_window, width=event.width),
            add="+",
        )
        self.page_canvas.bind(
            "<MouseWheel>",
            self._on_page_mousewheel,
            add="+",
        )
        app.bind_all("<MouseWheel>", self._on_page_mousewheel, add="+")
        self._activity_by_id: dict[str, dict[str, Any]] = {}
        self.activity_trees: dict[str, ttk.Treeview] = {}
        self._build()

    def _build(self) -> None:
        heading = ttk.Frame(self.content)
        heading.pack(fill="x")
        title_box = ttk.Frame(heading)
        title_box.pack(side="left", fill="x", expand=True)
        ttk.Label(
            title_box, text="每日活动", font=("Microsoft YaHei UI", 18, "bold")
        ).pack(anchor="w")
        ttk.Label(
            title_box,
            text="活动是否开放只读取有来源的事实；攻略和AI不会反推今天的活动。",
            foreground="#5b6570",
        ).pack(anchor="w", pady=(3, 0))
        if self.update_service is not None:
            ttk.Button(
                heading,
                text="重新核验来源",
                command=lambda: self.app._start_daily_activity_update(force=True),
            ).pack(side="right", padx=(6, 0))
        ttk.Button(
            heading,
            text="查看活动攻略资料",
            command=lambda: self.app._open_knowledge_module("ACTIVITY"),
        ).pack(side="right", padx=(6, 0))
        ttk.Button(heading, text="刷新显示", command=self.refresh).pack(side="right")

        metadata = ttk.LabelFrame(self.content, text="当前日期与事实状态", padding=10)
        metadata.pack(fill="x", pady=(12, 8))
        self.date_var = tk.StringVar(value="正在读取Windows系统日期……")
        self.status_var = tk.StringVar(value="等待刷新")
        ttk.Label(
            metadata, textvariable=self.date_var,
            font=("Microsoft YaHei UI", 12, "bold"), foreground="#174a7e",
        ).pack(side="left")
        ttk.Label(metadata, textvariable=self.status_var, foreground="#5b6570").pack(
            side="right"
        )

        self.special_frame = ttk.LabelFrame(
            self.content, text="今日已确认特殊活动", padding=10
        )
        self.week_frame = ttk.LabelFrame(
            self.content, text="本周活动与副本规划（只采用已确认开放时间）", padding=10
        )
        self.week_frame.pack(fill="x", pady=5)
        self.special_frame.pack(fill="x", pady=5)
        self.routine_frame = ttk.LabelFrame(
            self.content, text="固定日常（不是限时活动）", padding=10
        )
        self.routine_frame.pack(fill="x", pady=5)
        self.history_frame = ttk.LabelFrame(
            self.content, text="有攻略但今日未确认开放", padding=10
        )
        self.history_frame.pack(fill="x", pady=5)

        note = ttk.LabelFrame(self.content, text="显示规则", padding=10)
        note.pack(fill="x", pady=(8, 0))
        ttk.Label(
            note,
            text=(
                "仅显示：状态已确认、日期匹配、来源地址完整且可信等级为S/A的活动。"
                "没有这些证据时显示“暂无已确认”，不会让AI猜测。"
            ),
            foreground="#5b6570", wraplength=900, justify="left",
        ).pack(anchor="w")

    @staticmethod
    def _clear(frame: ttk.LabelFrame) -> None:
        for child in frame.winfo_children():
            child.destroy()

    def _render_group(
        self, frame: ttk.LabelFrame, rows: list[dict[str, Any]], empty_text: str
    ) -> None:
        self._clear(frame)
        columns = ("activity", "time", "status", "source", "trust")
        tree = ttk.Treeview(
            frame, columns=columns, show="headings",
            height=max(8, min(12, len(rows) or 1)), selectmode="browse",
        )
        self.activity_trees[str(frame.cget("text"))] = tree
        for key, title, width, stretch in (
            ("activity", "活动名称", 260, True),
            ("time", "开放时间", 210, True),
            ("status", "当前状态", 120, False),
            ("source", "验证来源", 260, True),
            ("trust", "可信等级", 80, False),
        ):
            tree.heading(key, text=title)
            tree.column(key, width=width, minwidth=65, stretch=stretch, anchor="w")
        yscroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        controls = self.app._install_table_controls(
            frame,
            tree,
            layout_key=f"daily_activity:{frame.cget('text')}",
            weights=(0.23, 0.25, 0.13, 0.31, 0.08),
            minimums=(130, 150, 95, 180, 65),
        )
        tree.configure(yscrollcommand=yscroll.set)
        controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        tree.grid(row=1, column=0, sticky="nsew")
        yscroll.grid(row=1, column=1, sticky="ns")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        if not rows:
            self.app._insert_wrapped_tree_row(
                tree, (empty_text, "—", "—", "—", "—"), (18, 24, 12, 32, 8)
            )
            tree.configure(selectmode="none")
            return
        for index, row in enumerate(rows):
            activity_id = str(row["activity_id"])
            self._activity_by_id[activity_id] = row
            time_label = schedule_text(
                row.get("time_windows") or row.get("open_time"),
                weekdays=row.get("weekdays") or [],
                all_day=bool(row.get("all_day")),
                fallback=row.get("start_date") or "固定玩法，具体时间尚未记录",
            )
            source_label = row.get("source_title") or row.get("source_name") or "已验证来源"
            status_label = status_text(row.get("display_status") or row.get("status") or "已确认")
            self.app._insert_wrapped_tree_row(
                tree,
                (
                    row.get("activity_name") or activity_id,
                    time_label,
                    status_label,
                    user_friendly_text(source_label),
                    row.get("source_trust_level") or row.get("trust_level") or "—",
                ),
                (18, 24, 12, 32, 8),
                iid=f"activity:{index}:{activity_id}",
                tags=(activity_id,),
            )

        def open_selected(_event=None) -> None:
            selected = tree.selection()
            if not selected:
                return
            tags = tree.item(selected[0], "tags")
            if tags:
                self.open_detail(str(tags[0]))

        tree.bind("<Double-1>", open_selected)
        tree.bind("<Return>", open_selected)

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
        now = datetime.now().astimezone()
        self.date_var.set(
            f"{now.year}年{now.month}月{now.day}日 {WEEKDAY_NAMES[now.isoweekday()]}"
        )
        self.status_var.set("正在读取活动事实……")

        def worker() -> dict[str, Any]:
            today = now.date()
            start = today - timedelta(days=today.weekday())
            week = []
            for offset in range(7):
                target = start + timedelta(days=offset)
                view = self.service.fact_store.day_view(target)
                week.append({"date": target.isoformat(), "view": view})
            recommendations: dict[str, dict[str, Any]] = {}
            if self.app.current_group_id is not None:
                try:
                    report = self.service.activity_engine.recommend(
                        int(self.app.current_group_id), "生成本周活动与副本规划"
                    )
                    recommendations = {
                        str(row.get("activity_code") or ""): dict(row)
                        for row in report.get("results") or []
                    }
                except Exception:
                    recommendations = {}
            return {
                "today": self.service.fact_store.day_view(today),
                "week": week,
                "recommendations": recommendations,
            }

        def completed(result: dict[str, Any]) -> None:
            payload = dict(result.get("today") or {})
            self._activity_by_id = {}
            self._render_week_plan(
                list(result.get("week") or []),
                dict(result.get("recommendations") or {}),
            )
            self._render_group(
                self.special_frame,
                list(payload.get("special_events") or []),
                "今日暂无已确认特殊活动。",
            )
            self._render_group(
                self.routine_frame,
                list(payload.get("daily_routines") or []),
                "暂无有来源的固定日常记录。",
            )
            self._render_group(
                self.history_frame,
                list(payload.get("historical_guides") or []),
                "暂无历史活动攻略。",
            )
            cache_label = "缓存命中" if payload.get("cache_hit") else "已按日期刷新"
            update = self.update_service.status(now.date()) if self.update_service else {}
            raw_status = str(update.get("status") or "")
            details = dict(update.get("details") or {})
            warning_count = len(details.get("warnings") or [])
            if raw_status == "COMPLETED_WITH_WARNINGS":
                update_label = f"已更新（{warning_count}个来源暂不可用）"
            elif raw_status == "COMPLETED":
                update_label = "已更新"
            elif raw_status == "FAILED":
                update_label = "更新失败，不展示无来源活动"
            elif raw_status == "RUNNING":
                update_label = "正在更新"
            else:
                update_label = "尚未执行今日更新"
            self.status_var.set(
                f"{cache_label}｜今日更新{update_label}｜"
                f"已确认事实{payload.get('confirmed_fact_count', 0)}条｜"
                f"显示刷新：{str(payload.get('refreshed_at') or '')[:19]}"
            )

        def failed(error: Exception) -> None:
            self.status_var.set(f"活动事实读取失败：{error}")
            messagebox.showerror("每日活动读取失败", str(error), parent=self.app)

        self.submit_background(worker, completed, failed)

    def _render_week_plan(
        self,
        week: list[dict[str, Any]],
        recommendations: dict[str, dict[str, Any]],
    ) -> None:
        self._clear(self.week_frame)
        columns = ("day", "time", "activity", "advice", "reason")
        tree = ttk.Treeview(
            self.week_frame,
            columns=columns,
            show="headings",
            height=8,
            selectmode="browse",
        )
        for key, title, width in (
            ("day", "星期 / 日期", 125),
            ("time", "开放时间", 190),
            ("activity", "活动或副本", 190),
            ("advice", "是否建议参加", 125),
            ("reason", "原因 / 需要注意", 360),
        ):
            tree.heading(key, text=title)
            tree.column(key, width=width, minwidth=75, stretch=True, anchor="w")
        yscroll = ttk.Scrollbar(self.week_frame, orient="vertical", command=tree.yview)
        controls = self.app._install_table_controls(
            self.week_frame,
            tree,
            layout_key="weekly_activity_plan",
            weights=(0.13, 0.19, 0.20, 0.14, 0.34),
            minimums=(100, 130, 130, 105, 220),
        )
        controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        tree.configure(yscrollcommand=yscroll.set)
        tree.grid(row=1, column=0, sticky="nsew")
        yscroll.grid(row=1, column=1, sticky="ns")
        self.week_frame.columnconfigure(0, weight=1)
        self.week_frame.rowconfigure(1, weight=1)
        row_count = 0
        for day in week:
            target = date.fromisoformat(str(day.get("date")))
            view = dict(day.get("view") or {})
            facts = [
                *list(view.get("special_events") or []),
                *list(view.get("daily_routines") or []),
            ]
            for fact in facts:
                code = str(fact.get("activity_code") or "")
                recommendation = dict(recommendations.get(code) or {})
                raw_status = str(recommendation.get("status") or "")
                advice = {
                    "RECOMMENDED": "建议参加",
                    "CONDITIONAL": "满足条件后参加",
                    "NOT_RECOMMENDED": "暂不建议",
                }.get(raw_status, "开放已确认，需查看详情")
                reason = str(
                    recommendation.get("reason")
                    or "活动开放时间有可靠来源；账号适配尚未形成确定结论"
                )
                self.app._insert_wrapped_tree_row(
                    tree,
                    (
                        f"{WEEKDAY_NAMES[target.isoweekday()]} {target.month}月{target.day}日",
                        schedule_text(
                            fact.get("time_windows"),
                            all_day=bool(fact.get("all_day")),
                            fallback="具体时间尚未记录",
                        ),
                        fact.get("activity_name") or code,
                        advice,
                        reason,
                    ),
                    (12, 18, 18, 13, 34),
                    tags=(str(fact.get("activity_id") or ""),),
                )
                row_count += 1
        if not row_count:
            self.app._insert_wrapped_tree_row(
                tree,
                ("本周", "—", "没有可靠来源确认的活动", "不安排", "不会根据旧攻略猜开放时间"),
                (12, 18, 18, 13, 34),
            )
        self.week_plan_tree = tree

    def open_detail(self, activity_id: str) -> None:
        if self.app.current_group_id is None:
            messagebox.showwarning("请选择五开", "请先选择当前五开组合。", parent=self.app)
            return
        fact = self._activity_by_id.get(activity_id) or {}
        window = tk.Toplevel(self.app)
        window.title(f"活动详情 · {fact.get('activity_name') or activity_id}")
        window.geometry("1040x760")
        window.minsize(860, 620)
        status = tk.StringVar(value="正在读取活动事实、V4攻略和当前账号……")
        ttk.Label(window, textvariable=status, padding=(12, 8), foreground="#174a7e").pack(
            fill="x"
        )
        notebook = ttk.Notebook(window)
        notebook.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        tabs: dict[str, StructuredTextTable] = {}
        for key, title in (
            ("basic", "活动基本信息"),
            ("fit", "AI账号适配"),
            ("guide", "完整攻略"),
            ("advice", "我的账号建议"),
        ):
            frame = ttk.Frame(notebook, padding=8)
            notebook.add(frame, text=title)
            table = StructuredTextTable(frame, height=20)
            table.pack(fill="both", expand=True)
            table.set_text("状态：正在读取……")
            tabs[key] = table

        def set_text(widget: StructuredTextTable, value: str) -> None:
            widget.set_text(value)

        def worker() -> dict[str, Any]:
            return self.service.get_activity_detail(
                activity_id,
                group_id=int(self.app.current_group_id),
                target_date=date.today(),
            )

        def completed(payload: dict[str, Any]) -> None:
            activity = payload["activity"]
            rule = payload.get("activity_rule") or {}
            recommendation = payload.get("account_recommendation") or {}
            guide = payload.get("guide") or {}
            sections = payload.get("guide_sections") or {}
            source = (
                f"来源标题：{activity.get('source_title')}\n"
                f"来源URL：{activity.get('source_url')}\n"
                f"来源时间：{activity.get('source_published_at') or '未标注'}\n"
                f"可信等级：{activity.get('source_trust_level')}\n"
            )
            set_text(
                tabs["basic"],
                f"活动名称：{activity.get('activity_name')}\n"
                f"当前状态：{status_text(payload.get('display_status'))}\n"
                f"今天开放：{'是' if payload.get('open_today') else '否/未确认'}\n"
                f"开放日期：{activity.get('start_date') or '固定玩法/未限定'}\n"
                f"结束日期：{activity.get('end_date') or '固定玩法/未限定'}\n"
                f"开放时间：{schedule_text(activity.get('time_windows'), weekdays=activity.get('weekdays') or [], all_day=bool(activity.get('all_day')), fallback='尚未记录')}\n\n"
                f"活动说明：{activity.get('description')}\n\n{source}\n"
                f"安全说明：{payload.get('safety')}",
            )
            stars = max(0, min(5, round(int(recommendation.get("score") or 0) / 20)))
            set_text(
                tabs["fit"],
                f"适合度：{'★' * stars}{'☆' * (5 - stars)}\n"
                f"结论：{recommendation.get('status_label') or '暂无可确认结论'}\n"
                f"原因：{recommendation.get('reason') or '活动没有精确适配规则'}\n\n"
                "当前优势：\n" + "\n".join(
                    f"- {item}" for item in recommendation.get("strengths") or ["暂无"]
                ) + "\n\n当前短板：\n" + "\n".join(
                    f"- {item}" for item in recommendation.get("shortfalls") or ["暂无"]
                ) + "\n\n"
                f"读取的攻略document_id：{payload.get('guide_link', {}).get('guide_document_id') or '无'}\n"
                f"V4攻略引擎调用：{'是' if payload.get('v4_guide_called') else '否'}\n"
                f"活动—攻略精确匹配：{'通过' if payload.get('guide_match_verified') else '未通过'}",
            )
            guide_text = str(guide.get("content") or "").strip()
            if not guide_text:
                guide_text = "当前活动存在，但没有通过activity_code精确关联到攻略，暂不显示相似攻略。"
            set_text(
                tabs["guide"],
                f"攻略标题：{guide.get('document_title') or guide.get('title') or '暂无'}\n"
                f"攻略document_id：{guide.get('document_id') or '暂无'}\n"
                f"进入条件：{sections.get('entry_conditions') or '原文未结构化记录'}\n"
                f"玩法流程：{sections.get('process') or '原文未结构化记录'}\n"
                f"五开要求：{rule.get('team_requirement') or '未记录'}；"
                f"{rule.get('cultivation_requirement') or ''}\n"
                f"奖励：{sections.get('rewards') or '原文未结构化记录'}\n"
                f"注意事项：{sections.get('cautions') or '原文未结构化记录'}\n\n"
                "—— 完整原文 ——\n" + guide_text,
            )
            set_text(
                tabs["advice"],
                f"推荐打法：{recommendation.get('reason') or '暂无'}\n\n"
                f"注意事项：{'；'.join(recommendation.get('shortfalls') or []) or '未发现已确认短板'}\n\n"
                f"准备成本：{recommendation.get('preparation_cost') or '无可靠价格依据，不猜成本'}\n\n"
                f"提升建议：{recommendation.get('improvement_effect') or '账号事实变化后重新分析'}\n\n"
                "5号辅助/摆摊账号不参与战斗适配评分。",
            )
            status.set(
                f"读取完成｜{status_text(payload.get('display_status'))}｜"
                f"V4攻略：{'已调用' if payload.get('v4_guide_called') else '未调用'}"
            )

        def failed(error: Exception) -> None:
            status.set(f"读取失败：{error}")
            for widget in tabs.values():
                set_text(widget, f"读取失败：{error}")

        self.submit_background(worker, completed, failed)
