from __future__ import annotations

import json
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

from .v9_decision_hub import (
    format_v9_decision_hub,
    format_v9_goal_plan,
    format_v9_project_health,
)
from .structured_text_table import StructuredTextTable


class V9DecisionHubUI:
    """Small V9 presentation layer; all analysis remains in existing services."""

    def __init__(
        self,
        root,
        *,
        orchestrator,
        goal_service,
        simulator_service,
        validation_service,
        maintenance_service,
        diagnostic_service=None,
        environment_check_service=None,
        evidence_service=None,
        current_group: Callable[[], int | None],
        submit_background,
        environment: str,
    ) -> None:
        self.root = root
        self.orchestrator = orchestrator
        self.goal_service = goal_service
        self.simulator_service = simulator_service
        self.validation_service = validation_service
        self.maintenance_service = maintenance_service
        self.diagnostic_service = diagnostic_service
        self.environment_check_service = environment_check_service
        self.evidence_service = evidence_service
        self.current_group = current_group
        self.submit_background = submit_background
        self.environment = environment
        self._busy: set[str] = set()
        self._last_payload: dict[str, Any] = {}
        self._last_goal: dict[str, Any] = {}
        self.decision_frame = self._build_decision_page()
        self.goal_frame = self._build_goal_page()
        self.maintenance_frame = self._build_maintenance_page()

    @staticmethod
    def _text(parent) -> tk.Text:
        holder = ttk.Frame(parent)
        holder.pack(fill="both", expand=True, pady=(10, 0))
        widget = tk.Text(
            holder, wrap="word", relief="solid", borderwidth=1,
            padx=12, pady=10, font=("Microsoft YaHei UI", 10),
        )
        scrollbar = ttk.Scrollbar(holder, orient="vertical", command=widget.yview)
        widget.configure(yscrollcommand=scrollbar.set)
        widget.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        widget.configure(state="disabled")
        return widget

    @staticmethod
    def _set(widget: tk.Text | StructuredTextTable, value: str) -> None:
        if isinstance(widget, StructuredTextTable):
            widget.set_text(value)
            return
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")

    def _group(self) -> int | None:
        value = self.current_group()
        return int(value) if value is not None else None

    def _build_decision_page(self) -> ttk.Frame:
        frame = ttk.Frame(self.root.notebook, padding=16)
        self.root.notebook.add(frame, text="智能经营决策中枢")
        heading = ttk.Frame(frame)
        heading.pack(fill="x")
        ttk.Label(
            heading, text="智能经营决策中枢",
            font=("Microsoft YaHei UI", 17, "bold"),
        ).pack(side="left")
        for label, command in (
            ("重新决策", lambda: self.refresh_decision(force=True)),
            ("决策模拟", self._open_simulation_dialog),
            ("跟踪当前建议", self._track_current_advice),
            ("记录执行结果", self._open_result_dialog),
        ):
            ttk.Button(heading, text=label, command=command).pack(side="right", padx=(6, 0))
        ttk.Button(
            heading,
            text="查看决策参考资料",
            command=lambda: self.root._open_knowledge_module("STRATEGY"),
        ).pack(side="right", padx=(6, 0))
        ttk.Label(
            frame,
            text="真实经营数据、长期目标、路线比较、决策模拟、主动问题发现和五类顾问在同一闭环内工作。",
            foreground="#5b6570",
        ).pack(fill="x", pady=(6, 0))
        self.decision_status = tk.StringVar(value="等待读取当前五开组合。")
        ttk.Label(frame, textvariable=self.decision_status, foreground="#2563a6").pack(
            fill="x", pady=(8, 0)
        )
        self.decision_text = StructuredTextTable(frame, height=20)
        self.decision_text.pack(fill="both", expand=True, pady=(10, 0))
        return frame

    def _build_goal_page(self) -> ttk.Frame:
        frame = ttk.Frame(self.root.notebook, padding=16)
        self.root.notebook.add(frame, text="长期战略")
        heading = ttk.Frame(frame)
        heading.pack(fill="x")
        ttk.Label(
            heading, text="目标拆解与长期战略",
            font=("Microsoft YaHei UI", 17, "bold"),
        ).pack(side="left")
        ttk.Button(heading, text="刷新", command=self.refresh_goal).pack(side="right", padx=(6, 0))
        ttk.Button(heading, text="设为当前战略", command=self._activate_goal).pack(side="right")
        ttk.Label(
            frame,
            text="只拆解已经确认的长期目标；1/3/6个月阶段不是每日任务，未知预算不会猜金额。",
            foreground="#8a4b08",
        ).pack(fill="x", pady=(6, 0))
        self.goal_status = tk.StringVar(value="等待读取已确认目标。")
        ttk.Label(frame, textvariable=self.goal_status, foreground="#2563a6").pack(
            fill="x", pady=(8, 0)
        )
        self.goal_text = StructuredTextTable(frame, height=20)
        self.goal_text.pack(fill="both", expand=True, pady=(10, 0))
        return frame

    def _build_maintenance_page(self) -> ttk.Frame:
        frame = ttk.Frame(self.root.notebook, padding=16)
        self.root.notebook.add(frame, text="项目健康")
        heading = ttk.Frame(frame)
        heading.pack(fill="x")
        ttk.Label(
            heading, text="项目自动维护中心",
            font=("Microsoft YaHei UI", 17, "bold"),
        ).pack(side="left")
        ttk.Button(heading, text="重新检查", command=self.refresh_maintenance).pack(side="right")
        ttk.Button(
            heading,
            text="查看资料索引",
            command=lambda: self.root._open_knowledge_module("INDEX"),
        ).pack(side="right", padx=(0, 8))
        if self.diagnostic_service is not None:
            ttk.Button(
                heading, text="生成维护诊断包", command=self._open_diagnostic_dialog
            ).pack(side="right", padx=(0, 8))
        if self.environment_check_service is not None:
            ttk.Button(
                heading, text="只读环境检查", command=self._run_environment_check
            ).pack(side="right", padx=(0, 8))
        if self.evidence_service is not None:
            ttk.Button(
                heading, text="证据与缺口", command=self._show_evidence_center
            ).pack(side="right", padx=(0, 8))
        ttk.Label(
            frame,
            text="只读检查数据库、版本、备份、测试和治理文件；不会自动恢复、删除或降级。",
            foreground="#5b6570",
        ).pack(fill="x", pady=(6, 0))
        self.maintenance_status = tk.StringVar(value="等待项目健康检查。")
        ttk.Label(frame, textvariable=self.maintenance_status, foreground="#2563a6").pack(
            fill="x", pady=(8, 0)
        )
        self.maintenance_text = StructuredTextTable(frame, height=20)
        self.maintenance_text.pack(fill="both", expand=True, pady=(10, 0))
        return frame

    def _run_environment_check(self) -> None:
        if self.environment_check_service is None or "environment_check" in self._busy:
            return
        self._busy.add("environment_check")
        self.maintenance_status.set("正在后台执行只读环境检查；不会自动修复或安装……")

        def worker():
            return self.environment_check_service.run()

        def completed(payload):
            self._busy.discard("environment_check")
            lines = [
                "【V9.1只读环境检查】",
                f"操作系统：{payload.get('operating_system')}",
                f"Python：{(payload.get('python') or {}).get('version')}｜{(payload.get('python') or {}).get('bits')}",
                f"Node：{payload.get('node')}",
                f"Git：{payload.get('git')}",
                f"WebView2：{payload.get('webview2_runtime')}",
                f"数据库：{sum(1 for row in payload.get('databases', []) if row.get('integrity') == 'ok')}/"
                f"{len(payload.get('databases') or [])}完整",
                "",
                payload.get("policy") or "",
            ]
            self._set(self.maintenance_text, "\n".join(lines))
            self.maintenance_status.set("环境检查完成" if payload.get("passed") else "环境检查发现缺口")

        def failed(exc):
            self._busy.discard("environment_check")
            self.maintenance_status.set(f"环境检查失败：{exc}")

        self.submit_background(worker, completed, failed)

    def _open_diagnostic_dialog(self) -> None:
        if self.diagnostic_service is None or "diagnostic" in self._busy:
            return
        window = tk.Toplevel(self.root)
        window.title("生成V9.1维护诊断包")
        window.transient(self.root)
        window.geometry("540x250")
        body = ttk.Frame(window, padding=16)
        body.pack(fill="both", expand=True)
        level = tk.StringVar(value="STANDARD")
        ttk.Label(body, text="诊断包级别").pack(anchor="w")
        ttk.Combobox(
            body, textvariable=level, state="readonly",
            values=("BASIC", "STANDARD", "PRIVATE_LOCAL"),
        ).pack(fill="x", pady=(6, 8))
        ttk.Label(
            body,
            text="所有级别都不包含API Key明文；基础/标准包不包含数据库副本。",
            foreground="#8a4b08", wraplength=500,
        ).pack(anchor="w")
        progress = ttk.Progressbar(body, mode="indeterminate")
        progress.pack(fill="x", pady=(16, 0))
        status = tk.StringVar(value="等待开始。")
        ttk.Label(body, textvariable=status, foreground="#2563a6").pack(anchor="w", pady=(6, 0))
        cancelled = {"value": False}

        def start():
            output = filedialog.asksaveasfilename(
                parent=window, title="保存维护诊断包",
                initialfile=f"梦幻账号成长投资助手_V9.1_{level.get()}_诊断包.zip",
                defaultextension=".zip", filetypes=(("ZIP压缩包", "*.zip"),),
            )
            if not output:
                return
            self._busy.add("diagnostic")
            progress.start(12)
            status.set("正在后台生成并脱敏……")

            def worker():
                return self.diagnostic_service.generate(
                    Path(output), level=level.get(),
                    cancel_check=lambda: cancelled["value"],
                )

            def completed(path):
                self._busy.discard("diagnostic")
                progress.stop()
                window.destroy()
                self.maintenance_status.set(f"维护诊断包已生成：{path}")
                messagebox.showinfo("维护诊断包", f"已完成脱敏检查并保存：\n{path}", parent=self.root)

            def failed(exc):
                self._busy.discard("diagnostic")
                progress.stop()
                status.set(f"生成停止：{exc}")

            self.submit_background(worker, completed, failed)

        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(16, 0))
        ttk.Button(
            buttons, text="取消生成",
            command=lambda: cancelled.__setitem__("value", True),
        ).pack(side="right")
        ttk.Button(buttons, text="开始生成", command=start).pack(side="right", padx=(0, 8))

    def _show_evidence_center(self) -> None:
        if self.evidence_service is None:
            return
        rows = self.evidence_service.list_center(latest_only=True)
        counts: dict[str, int] = {}
        for row in rows:
            key = str(row.get("status") or "UNKNOWN")
            counts[key] = counts.get(key, 0) + 1
        lines = ["【规则、公式、价格与证据中心】", f"证据索引：{len(rows)}条（只索引，不覆盖来源库）"]
        for status in ("OFFICIAL", "AUDITED", "REFERENCE", "CANDIDATE", "CONFLICTED", "EXPIRED"):
            lines.append(f"{status}：{counts.get(status, 0)}")
        lines.extend(["", "冲突资料不会由AI自行择一；过期资料不能作为A级依据。"])
        self._set(self.maintenance_text, "\n".join(lines))
        self.maintenance_status.set("证据中心已刷新")

    def refresh_decision(self, *, force: bool = False) -> None:
        group_id = self._group()
        if group_id is None:
            self.decision_status.set("请先选择五开组合。")
            return
        if "decision" in self._busy:
            return
        self._busy.add("decision")
        self.decision_status.set("正在后台读取确认事实并完成多顾问交叉复核……")

        def worker():
            return self.orchestrator.build(group_id, persist=True, force=force)

        def completed(payload):
            self._busy.discard("decision")
            self._last_payload = dict(payload)
            self._last_goal = dict(payload.get("strategic_goal_plan") or {})
            self._set(self.decision_text, format_v9_decision_hub(payload))
            self.decision_status.set(
                f"决策完成｜{payload.get('generated_at') or ''}｜十个模块｜不修改账号事实"
            )

        def failed(exc):
            self._busy.discard("decision")
            self.decision_status.set(f"决策分析失败：{exc}")

        self.submit_background(worker, completed, failed)

    def refresh_goal(self) -> None:
        group_id = self._group()
        if group_id is None:
            self.goal_status.set("请先选择五开组合。")
            return
        if "goal" in self._busy:
            return
        self._busy.add("goal")
        self.goal_status.set("正在后台读取已确认长期目标……")

        def worker():
            return self.goal_service.build(group_id, persist=True)

        def completed(payload):
            self._busy.discard("goal")
            self._last_goal = dict(payload)
            self._set(self.goal_text, format_v9_goal_plan(payload))
            self.goal_status.set(
                "已生成1/3/6个月阶段" if payload.get("stages")
                else "尚无已确认长期目标"
            )

        def failed(exc):
            self._busy.discard("goal")
            self.goal_status.set(f"战略目标读取失败：{exc}")

        self.submit_background(worker, completed, failed)

    def refresh_maintenance(self) -> None:
        if "maintenance" in self._busy:
            return
        self._busy.add("maintenance")
        self.maintenance_status.set("正在后台检查数据库、版本、备份、测试和治理状态……")

        def worker():
            return self.maintenance_service.build(self.environment, persist=True)

        def completed(payload):
            self._busy.discard("maintenance")
            self._set(self.maintenance_text, format_v9_project_health(payload))
            self.maintenance_status.set(
                f"检查完成｜健康{payload.get('health_score')}分｜等级{payload.get('health_grade')}"
            )

        def failed(exc):
            self._busy.discard("maintenance")
            self.maintenance_status.set(f"项目健康检查失败：{exc}")

        self.submit_background(worker, completed, failed)

    def _track_current_advice(self) -> None:
        group_id = self._group()
        team = dict((self._last_payload.get("advisor_team") or {}).get("display_output") or {})
        recommendations = list(team.get("recommended_plans") or [])
        if group_id is None or not recommendations:
            messagebox.showinfo("结果验证", "请先完成一次智能经营决策。", parent=self.root)
            return
        row = dict(recommendations[0])
        recommendation = str(row.get("project") or "").strip()
        if not recommendation:
            messagebox.showinfo("结果验证", "当前没有可跟踪的明确建议。", parent=self.root)
            return
        if not messagebox.askyesno(
            "跟踪当前建议",
            f"是否把以下建议加入结果验证？\n\n{recommendation}\n\n"
            "只有你后续确认实际结果后才会评级。",
            parent=self.root,
        ):
            return
        result = self.validation_service.create_recommendation(
            group_id, recommendation=recommendation, source="V9_DECISION_HUB",
            evidence=[{"reason": row.get("reason")}],
        )
        outcome_id = (result.get("outcome") or {}).get("decision_outcome_id")
        messagebox.showinfo(
            "结果验证", f"已建立验证记录 #{outcome_id}。\n执行后可点击“记录执行结果”。",
            parent=self.root,
        )

    def _open_simulation_dialog(self) -> None:
        group_id = self._group()
        if group_id is None:
            messagebox.showinfo("决策模拟", "请先选择五开组合。", parent=self.root)
            return
        window = tk.Toplevel(self.root)
        window.title("智能决策模拟器2.0")
        window.transient(self.root)
        window.grab_set()
        window.geometry("620x360")
        body = ttk.Frame(window, padding=16)
        body.pack(fill="both", expand=True)
        labels = {"EQUIPMENT": "装备", "PET": "宝宝", "CULTIVATION": "修炼", "LEVEL": "等级"}
        scenario = tk.StringVar(value="CULTIVATION")
        ttk.Label(body, text="模拟类型").grid(row=0, column=0, sticky="w")
        combo = ttk.Combobox(body, state="readonly", textvariable=scenario)
        combo["values"] = list(labels)
        combo.grid(row=0, column=1, sticky="ew", padx=(10, 0))
        ttk.Label(body, text="问题").grid(row=1, column=0, sticky="w", pady=(10, 0))
        question = ttk.Entry(body)
        question.insert(0, "比较这个方案的短期、长期收益和风险")
        question.grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=(10, 0))
        ttk.Label(body, text="确认成本（万游戏币，可空）").grid(row=2, column=0, sticky="w", pady=(10, 0))
        cost = ttk.Entry(body)
        cost.grid(row=2, column=1, sticky="ew", padx=(10, 0), pady=(10, 0))
        ttk.Label(
            body,
            text="没有已审核公式或确认成本时，模拟器只返回证据缺口和定性风险，不生成精确回报率。",
            foreground="#8a4b08", wraplength=540,
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(16, 0))
        body.columnconfigure(1, weight=1)

        def run():
            candidate: dict[str, Any] = {}
            if cost.get().strip():
                try:
                    candidate["cost_game_coin_wan"] = float(cost.get().strip())
                except ValueError:
                    messagebox.showwarning("决策模拟", "成本必须是数字。", parent=window)
                    return
            window.destroy()
            self.decision_status.set("正在后台执行决策模拟……")

            def worker():
                return self.simulator_service.build(
                    group_id, scenario_type=scenario.get(), question=question.get().strip(),
                    candidate=candidate, persist=True,
                )

            def completed(payload):
                facts = payload.get("facts") or {}
                calculations = payload.get("calculations") or {}
                predictions = payload.get("predictions") or {}
                recommendation = payload.get("recommendation") or {}
                text = (
                    f"【模拟类型】{labels.get(scenario.get(), scenario.get())}\n\n"
                    f"【事实】当前阶段：{facts.get('current_stage')}；最大短板：{facts.get('maximum_shortfall')}；"
                    f"确认成本：{facts.get('confirmed_cost_game_coin_wan')}\n\n"
                    f"【计算】{calculations.get('calculation_status')}｜{calculations.get('basis')}\n\n"
                    f"【预测】短期：{predictions.get('short_term')}\n长期：{predictions.get('long_term')}\n\n"
                    f"【建议】{recommendation.get('decision')}｜{recommendation.get('reason')}\n\n"
                    "预测不是事实，本次模拟不会修改账号或资产。"
                )
                self._set(self.decision_text, text)
                self.decision_status.set("模拟完成｜事实、计算和预测已分层")

            def failed(exc):
                self.decision_status.set(f"决策模拟失败：{exc}")

            self.submit_background(worker, completed, failed)

        buttons = ttk.Frame(body)
        buttons.grid(row=4, column=1, sticky="e", pady=(24, 0))
        ttk.Button(buttons, text="取消", command=window.destroy).pack(side="right")
        ttk.Button(buttons, text="开始模拟", command=run).pack(side="right", padx=(0, 8))

    def _open_result_dialog(self) -> None:
        group_id = self._group()
        if group_id is None:
            messagebox.showinfo("结果验证", "请先选择五开组合。", parent=self.root)
            return
        pending = [
            row for row in self.validation_service.repository.list_advisor_decision_outcomes(
                group_id, confirmed_only=False, limit=100
            )
            if not int(row.get("confirmed") or 0)
        ]
        if not pending:
            messagebox.showinfo(
                "结果验证", "没有待验证建议。可先点击“跟踪当前建议”。", parent=self.root
            )
            return
        window = tk.Toplevel(self.root)
        window.title("记录已确认执行结果")
        window.transient(self.root)
        window.grab_set()
        window.geometry("700x520")
        body = ttk.Frame(window, padding=16)
        body.pack(fill="both", expand=True)
        by_label = {
            f"#{row['decision_outcome_id']}｜{str(row.get('recommendation') or '')[:50]}": row
            for row in pending
        }
        selected = tk.StringVar(value=next(iter(by_label)))
        ttk.Label(body, text="待验证建议").grid(row=0, column=0, sticky="w")
        combo = ttk.Combobox(body, state="readonly", textvariable=selected, values=list(by_label))
        combo.grid(row=0, column=1, sticky="ew", padx=(10, 0))
        ttk.Label(body, text="实际执行").grid(row=1, column=0, sticky="nw", pady=(12, 0))
        execution = tk.Text(body, height=5, wrap="word")
        execution.grid(row=1, column=1, sticky="nsew", padx=(10, 0), pady=(12, 0))
        ttk.Label(body, text="实际结果").grid(row=2, column=0, sticky="nw", pady=(12, 0))
        result = tk.Text(body, height=5, wrap="word")
        result.grid(row=2, column=1, sticky="nsew", padx=(10, 0), pady=(12, 0))
        ttk.Label(body, text="最终评价").grid(row=3, column=0, sticky="w", pady=(12, 0))
        rating = tk.StringVar(value="CORRECT")
        ttk.Combobox(
            body, state="readonly", textvariable=rating,
            values=("CORRECT", "GENERAL", "ERROR"),
        ).grid(row=3, column=1, sticky="w", padx=(10, 0), pady=(12, 0))
        body.columnconfigure(1, weight=1)
        body.rowconfigure(1, weight=1)
        body.rowconfigure(2, weight=1)

        def save():
            user_execution = execution.get("1.0", "end").strip()
            actual_result = result.get("1.0", "end").strip()
            if not user_execution or not actual_result:
                messagebox.showwarning("结果验证", "实际执行和实际结果都不能为空。", parent=window)
                return
            row = by_label[selected.get()]
            if not messagebox.askyesno(
                "确认实际结果",
                "确认保存实际执行、实际结果和最终评价？\n\n"
                "错误评价只会生成待确认纠错候选，不会自动改账号事实。",
                parent=window,
            ):
                return
            self.validation_service.record_execution(
                int(row["decision_outcome_id"]), group_id=group_id,
                user_execution=user_execution,
            )
            self.validation_service.confirm_result(
                int(row["decision_outcome_id"]), group_id=group_id,
                user_choice=user_execution, actual_result=actual_result,
                rating=rating.get(), question=str(row.get("recommendation") or ""),
            )
            window.destroy()
            messagebox.showinfo("结果验证", "实际结果已保存并进入下一次复盘。", parent=self.root)

        buttons = ttk.Frame(body)
        buttons.grid(row=4, column=1, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="取消", command=window.destroy).pack(side="right")
        ttk.Button(buttons, text="确认保存", command=save).pack(side="right", padx=(0, 8))

    def _activate_goal(self) -> None:
        plan_id = int(self._last_goal.get("strategic_plan_id") or 0)
        if plan_id <= 0:
            messagebox.showinfo("长期战略", "请先生成已确认目标的阶段计划。", parent=self.root)
            return
        if not messagebox.askyesno(
            "设为当前战略",
            "确认把这份阶段计划标记为当前战略参考？\n\n不会创建每日任务，也不会修改账号事实。",
            parent=self.root,
        ):
            return
        try:
            self.goal_service.repository.transition_strategic_goal_plan(plan_id, "ACTIVE")
        except Exception as exc:
            messagebox.showerror("长期战略", str(exc), parent=self.root)
            return
        self.refresh_goal()
