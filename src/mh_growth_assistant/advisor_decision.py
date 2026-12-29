from __future__ import annotations

import copy
import re
from typing import Any, Mapping, Sequence


ADVISOR_DECISION_ENGINE_VERSION = "ADVISOR_DECISION_ENGINE_V5_1"

TRUST_DESCRIPTIONS = {
    "A": "A级｜当前确认事实直接支持",
    "B": "B级｜已审核攻略或规则共识支持",
    "C": "C级｜需要已审核公式和完整前后数字",
}


class AdvisorDecisionEngine:
    """Convert verified facts and approved rules into stable advisor actions.

    The engine does not query databases and never mutates facts.  Its caller
    supplies current account facts, approved guide/rule packets, investments
    and activity rules.  This keeps the decision layer deterministic and easy
    to validate independently from the LLM.
    """

    _FORMULA_TERMS = (
        "预计伤害", "伤害提升收益", "收益率", "提升百分比",
        "回本周期", "ROI", "%", "估值增加",
    )
    _FACT_TERMS = (
        "当前", "已记录", "缺少", "未记录", "阶段核对线", "差值",
        "兼容", "规则禁止", "补齐", "保留运营游戏币",
    )

    @staticmethod
    def _evidence_by_prefix(evidence: Sequence[str], prefix: str) -> list[str]:
        return [str(item) for item in evidence if str(item).startswith(prefix)]

    @classmethod
    def _classify_action(
        cls,
        action: Mapping[str, Any],
        *,
        evidence: Sequence[str],
        confirmed_formulas: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        row = copy.deepcopy(dict(action))
        text = f"{row.get('project') or ''} {row.get('reason') or ''}"
        formula_ids = cls._evidence_by_prefix(evidence, "formula_id:")
        snapshot_ids = cls._evidence_by_prefix(evidence, "snapshot_id:")
        document_ids = cls._evidence_by_prefix(evidence, "document_id:")
        investment_ids = cls._evidence_by_prefix(evidence, "investment_id:")
        formula_required = any(token.lower() in text.lower() for token in cls._FORMULA_TERMS)

        if formula_required:
            trust = "C"
            actionable = bool(formula_ids and confirmed_formulas)
            status = "ACTIONABLE" if actionable else "WAITING_FORMULA"
            if not actionable:
                row["project"] = "待公式确认：" + str(row.get("project") or "计算建议")
                row["reason"] = (
                    str(row.get("reason") or "")
                    + "；当前没有同时满足的已审核公式与完整前后数字，暂不计算收益"
                ).strip("；")
            action_evidence = formula_ids[:2]
        elif snapshot_ids and (
            any(token in text for token in cls._FACT_TERMS)
            or bool(re.search(r"\d+\s*(?:→|->)\s*\d+", text))
        ):
            trust = "A"
            status = "ACTIONABLE"
            action_evidence = snapshot_ids[:2] + investment_ids[:1]
        elif document_ids:
            trust = "B"
            status = "ACTIONABLE"
            action_evidence = document_ids[:2] + snapshot_ids[:1]
        elif snapshot_ids:
            trust = "A"
            status = "ACTIONABLE"
            action_evidence = snapshot_ids[:2]
        else:
            # A conservative operating rule is advice rather than a fact claim.
            # Keep it at B and label the absence of an external source.
            trust = "B"
            status = "CONSERVATIVE_RULE"
            action_evidence = []

        row.update(
            {
                "trust_level": trust,
                "trust_label": TRUST_DESCRIPTIONS[trust],
                "status": status,
                "formula_required": formula_required,
                "evidence": action_evidence,
            }
        )
        return row

    def build(
        self,
        *,
        route_type: str,
        question: str,
        account_facts: Sequence[Mapping[str, Any]],
        guide_rules: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
        investment_records: Sequence[Mapping[str, Any]],
        task_rules: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
        confirmed_formulas: Sequence[Mapping[str, Any]],
        draft: Mapping[str, Any],
    ) -> dict[str, Any]:
        decision = copy.deepcopy(dict(draft))
        evidence = list(dict.fromkeys(str(item) for item in decision.get("evidence") or []))
        priorities = [
            self._classify_action(
                row,
                evidence=evidence,
                confirmed_formulas=confirmed_formulas,
            )
            for row in decision.get("priorities") or []
        ][:3]
        while len(priorities) < 3:
            priorities.append(
                self._classify_action(
                    {
                        "project": "先补齐可比较资料",
                        "reason": "只补缺失字段，不把资料缺失当成账号缺陷",
                    },
                    evidence=evidence,
                    confirmed_formulas=confirmed_formulas,
                )
            )

        activity = dict(task_rules or {}) if isinstance(task_rules, Mapping) else {}
        activity_rows = [dict(row) for row in activity.get("results") or []]
        recommended_activities = [
            row for row in activity_rows
            if str(row.get("status") or "") in {"RECOMMENDED", "CONDITIONAL"}
        ]
        rejected_activities = [
            row for row in activity_rows
            if str(row.get("status") or "") == "NOT_RECOMMENDED"
        ]

        decision.update(
            {
                "engine_version": ADVISOR_DECISION_ENGINE_VERSION,
                "route_type": str(route_type or ""),
                "question": str(question or ""),
                "priorities": priorities,
                "confidence_summary": {
                    level: sum(row.get("trust_level") == level for row in priorities)
                    for level in ("A", "B", "C")
                },
                "formula_action_required": any(
                    row.get("trust_level") == "C" and row.get("status") == "ACTIONABLE"
                    for row in priorities
                ),
                "input_summary": {
                    "account_count": len(account_facts),
                    "investment_count": len(investment_records),
                    "guide_rule_count": (
                        len(guide_rules) if isinstance(guide_rules, Sequence) and not isinstance(guide_rules, (str, bytes))
                        else len((guide_rules or {}).get("recommendation_layer") or [])
                        if isinstance(guide_rules, Mapping)
                        else 0
                    ),
                    "activity_rule_count": len(activity_rows),
                    "confirmed_formula_count": len(confirmed_formulas),
                },
                "recommended_activities": recommended_activities[:5],
                "rejected_activities": rejected_activities[:5],
            }
        )
        return decision

    @staticmethod
    def _action_lines(priorities: Sequence[Mapping[str, Any]]) -> list[str]:
        lines: list[str] = []
        ordinals = ("第一", "第二", "第三")
        for index, row in enumerate(list(priorities)[:3], 1):
            lines.extend(
                [
                    f"{ordinals[index - 1]}：",
                    f"项目：{row.get('project') or '待确认'}",
                    f"原因：{row.get('reason') or '待确认'}",
                    f"建议可信等级：{row.get('trust_label') or '待确认'}",
                    "执行状态：" + (
                        "等待公式与完整数字" if row.get("status") == "WAITING_FORMULA" else "可以作为当前顾问建议"
                    ),
                ]
            )
        return lines

    @classmethod
    def render(cls, decision: Mapping[str, Any]) -> str:
        route_type = str(decision.get("route_type") or "")
        core_issue = str(decision.get("core_issue") or "尚未形成可排序短板")
        priorities = [dict(row) for row in decision.get("priorities") or []][:3]
        profile = dict(decision.get("china_user_decision_profile") or {})
        decision_style = dict(
            decision.get("decision_style_context")
            or profile.get("decision_style_context")
            or {}
        )
        objective = str(profile.get("recognized_objective") or "效率提升")
        funding = str(
            (profile.get("execution_constraints") or {}).get("funding")
            or "游戏币自循环，现金投入非优先"
        )
        lines = [
            "【结论】",
            f"当前先围绕“{objective}”处理最影响结果的确认短板；按前三项分步执行，不占满运营资金。",
            "本结论按性价比、长期价值和风险优先排序；不为面子属性冲动投入。",
            "",
            "【当前情况】",
            f"阶段：{decision.get('stage') or '当前事实确认期'}；目标：{objective}；资金约束：{funding}。",
            "时间层：当前先解决第一优先项，一个月核对变化，三个月按结果调整，长期服从账号目标。",
            "",
            "【当前阶段】",
            str(decision.get("stage") or "当前事实确认期"),
            "",
        ]

        if route_type == "TEAM_ANALYSIS":
            lines.extend([
                "【最大短板】", core_issue, "",
                "【核心问题】", core_issue, "",
            ])
        elif route_type == "ACCOUNT":
            profile = dict(decision.get("account_profile") or {})
            lines.extend(
                [
                    "【角色定位】",
                    str(profile.get("position") or "当前定位未记录"),
                    "",
                    "【当前优势】",
                    "；".join(str(item) for item in profile.get("advantages") or []) or "尚未形成可确认优势",
                    "",
                    "【最大短板】",
                    core_issue,
                    "",
                    "【核心问题】",
                    core_issue,
                    "",
                ]
            )
        else:
            lines.extend(["【核心问题】", core_issue, ""])

        lines.append("【当前优先事项】")
        for index, row in enumerate(priorities, 1):
            combined = f"{row.get('project') or ''} {row.get('reason') or ''}"
            category = (
                "资料补充"
                if any(token in combined for token in ("资料", "缺少", "未记录", "补齐", "补充"))
                else "提升建议"
            )
            lines.extend(
                [
                    f"{category}{index}：{row.get('project') or '待确认'}",
                    f"原因：{row.get('reason') or '待确认'}",
                    f"建议可靠程度：{row.get('trust_label') or '待确认'}",
                ]
            )

        if route_type == "ACCOUNT":
            lines.extend(
                [
                    "",
                    "【下一步建议】",
                    str(priorities[0].get("project") if priorities else "先补齐可比较资料"),
                ]
            )
        elif route_type in {"INVESTMENT", "INVESTMENT_ANALYSIS"}:
            lines.extend(["", "【投资比较】"])
            for row in priorities:
                project = str(row.get("project") or "")
                category = next((name for name in ("修炼", "装备", "宝宝") if name in project), "其他")
                lines.append(
                    f"{category}：{project}；原因：{row.get('reason') or '待确认'}；"
                    + ("风险：等待公式，不能计算收益" if row.get("status") == "WAITING_FORMULA" else "风险：分段投入并保护运营现金流")
                )
            lines.extend(
                [
                    "资金保留：禁止一次投入全部游戏币，先保留运营和应急资源，再分阶段验证。",
                    "长期判断：短期提升必须同时服务当前效率、账号完整度和未来出售价值。",
                ]
            )
        elif route_type == "ACTIVITY_RECOMMENDATION":
            recommended = list(decision.get("recommended_activities") or [])
            rejected = list(decision.get("rejected_activities") or [])
            lines.extend(["", "【活动与副本规划】", "【建议参加】"])
            lines.extend(
                f"{row.get('activity_name')}：{row.get('status_label') or row.get('status')}"
                for row in recommended[:5]
            )
            if not recommended:
                lines.append("当前没有满足完整门槛的确定推荐；请先看上方有条件建议。")
            lines.extend(["", "【适合原因】"])
            lines.extend(
                f"{row.get('activity_name')}：{row.get('reason') or '按已审核任务规则匹配'}"
                for row in recommended[:5]
            )
            lines.extend(["", "【不推荐任务】"])
            lines.extend(
                f"{row.get('activity_name')}：{row.get('reason') or '当前门槛不满足'}"
                for row in rejected[:5]
            )
            if not rejected:
                lines.append("当前没有被已审核规则明确判定为不推荐的任务。")
        elif route_type == "EQUIPMENT_DECISION":
            first = priorities[0] if priorities else {}
            project = str(first.get("project") or "")
            recommended = project.removeprefix("候选：") if project.startswith("候选：") else "暂不能确定"
            lines.extend(
                [
                    "",
                    "【推荐角色】",
                    recommended,
                    "",
                    "【推荐原因】",
                    str(first.get("reason") or "缺少候选装备数字，无法比较"),
                    "",
                    "【不推荐角色】",
                    "；".join(str(item) for item in decision.get("not_recommended") or [])
                    or "没有确认排除项",
                    "",
                    "【购买纪律】",
                    "先比较当前装备数字、目标装备数字和机会成本；资料不全时暂缓，避免冲动消费。",
                ]
            )
        elif route_type == "PET_DECISION":
            assessment = dict(decision.get("pet_investment_assessment") or {})
            lines.extend(
                [
                    "",
                    "【市场价值】",
                    str(assessment.get("market_value") or "当前资料不足，无法确定。"),
                    "",
                    "【五开价值】",
                    str(assessment.get("team_value") or "需要与当前主宠和团队职责比较"),
                    "",
                    "【账号适配】",
                    str(priorities[-1].get("project") if priorities else "暂不能确定适配账号"),
                    "",
                    "【培养纪律】",
                    "兼顾长期价值、五开适配和失败风险；打书先设预算上限，禁止赌概率和梭哈。",
                ]
            )

        lines.extend(
            [
                "",
                "【风险提醒】",
                "未记录数据可能改变排序；任何投入都要比较机会成本。",
                "",
                "【风险】",
                "未记录数据可能改变排序；任何投入都要比较机会成本。先小额验证并保留运营资源，结果不符合预期时采用暂缓或补资料的备用方案。",
                "",
                "【暂不建议】",
                "；".join(str(item) for item in decision.get("not_recommended") or [])
                or "暂不做没有数字和价格依据的高投入调整。",
                "",
                "【依据】",
                "、".join(str(item) for item in decision.get("evidence") or [])
                or "当前没有可引用的确认编号。",
                "调用模型：" + (
                    "、".join(
                        str(row.get("module"))
                        for row in decision.get("module_trace") or []
                        if row.get("called") and row.get("module")
                    )
                    or "AIAdvisorContext V1、AdvisorDecisionEngine"
                ),
                "",
                "【决策引擎】",
                (
                    str(decision.get("engine_version") or ADVISOR_DECISION_ENGINE_VERSION)
                    + "｜兼容标识：ADVISOR_DECISION_ENGINE_P3"
                ),
                "",
                "【决策思维】",
                str(decision_style.get("profile_name") or "中国用户务实决策模型"),
                "规则来源：" + (
                    "、".join(
                        str(row.get("file_name"))
                        for row in decision_style.get("source_files") or []
                        if row.get("file_name")
                    )
                    or "当前调用未附带来源文件"
                ),
            ]
        )
        return "\n".join(lines)
