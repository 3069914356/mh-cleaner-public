from __future__ import annotations

import re
from typing import Any, Mapping, Sequence


_MONEY_PATTERN = re.compile(r"(?P<amount>\d+(?:\.\d+)?)\s*(?P<unit>亿|万)?(?:游戏币)?")


def _game_coin_wan(text: str) -> list[float]:
    values: list[float] = []
    for match in _MONEY_PATTERN.finditer(str(text or "")):
        raw = float(match.group("amount"))
        unit = match.group("unit") or ""
        if unit == "亿":
            raw *= 10000
        elif unit != "万":
            continue
        values.append(raw)
    return values


class ComplexInvestmentPlanner:
    """Deterministic planner for multi-option investment questions.

    The planner never invents an improvement or return.  It only exposes the
    tool calls and costs that are present in structured stores or the user's
    question; the model is then allowed to explain the comparison.
    """

    @staticmethod
    def needs_planning(question: str) -> bool:
        text = str(question or "")
        return any(
            token in text
            for token in (
                "卖宝宝换修炼", "卖装备换修炼", "卖掉换", "机会成本",
                "哪个更划算", "还是更划算", "更划算", "方案对比", "比较方案", "vs", "VS",
            )
        )

    @staticmethod
    def tool_plan() -> list[dict[str, str]]:
        return [
            {"step": "读取当前账号事实", "source": "snapshot_id"},
            {"step": "读取团队仓库与可变现资产", "source": "team_asset_id"},
            {"step": "读取真实投资记录", "source": "investment_id"},
            {"step": "读取非预算价格样本", "source": "price_record_id"},
            {"step": "读取已审核公式和当前游戏版本", "source": "formula_id/game_version"},
            {"step": "比较方案投入、替代用途和机会成本", "source": "structured_comparison"},
        ]

    def build(
        self,
        question: str,
        *,
        accounts: Sequence[Mapping[str, Any]],
        investments: Sequence[Mapping[str, Any]],
        price_records: Sequence[Mapping[str, Any]],
        team_assets: Sequence[Mapping[str, Any]],
        game_version: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        explicit_costs = _game_coin_wan(question)
        evidence: list[str] = []
        evidence.extend(
            f"snapshot_id:{int(row['snapshot_id'])}"
            for row in accounts
            if row.get("snapshot_id")
        )
        evidence.extend(
            f"investment_id:{int(row['investment_id'])}"
            for row in investments
            if row.get("investment_id")
        )
        evidence.extend(
            f"price_record_id:{int(row['price_record_id'])}"
            for row in price_records
            if row.get("price_record_id")
        )
        evidence.extend(
            f"team_asset_id:{int(row['team_asset_id'])}"
            for row in team_assets
            if row.get("team_asset_id")
        )

        options = [
            {
                "option_code": "A",
                "name": "零人民币方案",
                "funding_source": "当前游戏币、储备金或经比较后决定变现的团队资产",
                "game_coin_cost_wan": explicit_costs[0] if explicit_costs else None,
                "expected_improvement": None,
                "opportunity_cost": "需要与资产自用价值和出售价值比较；资料不足时不计算收益",
            },
            {
                "option_code": "B",
                "name": "低成本游戏币投入方案",
                "funding_source": "后续游戏产出，保留运营现金流",
                "game_coin_cost_wan": explicit_costs[1] if len(explicit_costs) > 1 else None,
                "expected_improvement": None,
                "opportunity_cost": "同额游戏币用于另一账号、修炼或装备的提升尚需公式与事实支持",
            },
            {
                "option_code": "C",
                "name": "暂缓投入方案",
                "funding_source": "不占用当前运营资金",
                "game_coin_cost_wan": 0.0,
                "expected_improvement": None,
                "opportunity_cost": "可能延后效率改善，但不会虚构延后造成的收益损失",
            },
        ]
        priced_options = [row for row in options if row["game_coin_cost_wan"] is not None]
        status = "READY" if accounts and len(priced_options) >= 2 else "INSUFFICIENT_DATA"
        missing: list[str] = []
        if not accounts:
            missing.append("当前确认账号快照")
        if len(priced_options) < 2:
            missing.append("至少两个可比较方案的游戏币成本")
        if not price_records:
            missing.append("非D级价格样本")
        if not investments:
            missing.append("真实投资记录（可选，但会降低复盘可信度）")
        return {
            "result_status": status,
            "tool_plan": self.tool_plan(),
            "option_comparison": options,
            "explicit_game_coin_values_wan": explicit_costs,
            "missing": missing,
            "evidence": list(dict.fromkeys(evidence)),
            "game_version": dict(game_version or {}),
            "policy": "只比较已记录成本与事实；不编造收益、属性差值或回本周期。",
        }
