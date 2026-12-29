from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from .daily_decision import is_combat_account


EQUIPMENT_NUMERIC_FIELDS: tuple[tuple[str, str], ...] = (
    ("hit", "命中"),
    ("damage_stat", "伤害"),
    ("defense_stat", "防御"),
    ("hp_stat", "气血"),
    ("mp_stat", "魔法"),
    ("spirit_stat", "灵力"),
    ("speed_stat", "速度"),
    ("spell_damage_stat", "法伤"),
    ("strength_stat", "力量"),
    ("magic_stat", "魔力"),
    ("constitution_stat", "体质"),
    ("endurance_stat", "耐力"),
    ("agility_stat", "敏捷"),
)


def compare_equipment_numeric(
    current: Mapping[str, Any], target: Mapping[str, Any]
) -> dict[str, Any]:
    """Compare recorded numbers only; names and levels never imply attributes."""
    comparable: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    for field, label in EQUIPMENT_NUMERIC_FIELDS:
        before = current.get(field)
        after = target.get(field)
        if before in (None, "") or after in (None, ""):
            missing.append(
                {
                    "field": field,
                    "label": label,
                    "current": "未记录" if before in (None, "") else str(before),
                    "target": "未记录" if after in (None, "") else str(after),
                }
            )
            continue
        before_number = float(before)
        after_number = float(after)
        comparable.append(
            {
                "field": field,
                "label": label,
                "current": before_number,
                "target": after_number,
                "delta": round(after_number - before_number, 4),
            }
        )
    return {
        "comparison_status": "COMPARABLE" if comparable else "INSUFFICIENT_DATA",
        "comparable_fields": comparable,
        "missing_fields": missing,
        "rule": "只有当前装备和目标装备双方均有明确数字时才计算差值。",
    }


def build_equipment_investment_analysis(
    current: Mapping[str, Any],
    target: Mapping[str, Any],
    price_samples: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    comparison = compare_equipment_numeric(current, target)
    usable_prices = [
        item for item in price_samples
        if str(item.get("status") or "ACTIVE") == "ACTIVE"
        and str(item.get("credibility_grade") or "C") != "D"
        and item.get("game_coin_amount_wan", item.get("price_amount")) not in (None, "")
    ]
    prices = [
        float(item.get("game_coin_amount_wan", item.get("price_amount")))
        for item in usable_prices
    ]
    price_state = "REFERENCE_AVAILABLE" if len(prices) >= 2 else "INSUFFICIENT_DATA"
    price_reference = (
        {
            "sample_count": len(prices),
            "median_game_coin_wan": statistics.median(prices),
            "range_game_coin_wan": [min(prices), max(prices)],
            "price_record_ids": [
                item.get("price_record_id") for item in usable_prices
                if item.get("price_record_id")
            ],
        }
        if price_state == "REFERENCE_AVAILABLE" else {
            "sample_count": len(prices),
            "message": "样本不足，拒绝精准估价。",
        }
    )
    ready = comparison["comparison_status"] == "COMPARABLE" and price_state == "REFERENCE_AVAILABLE"
    return {
        "decision_status": "READY_FOR_ADVISOR" if ready else "NEEDS_MORE_DATA",
        "comparison": comparison,
        "price_reference": price_reference,
        "required_dimensions": [
            "资金来源", "游戏币成本", "提升效果", "周期", "替代方案", "回本逻辑",
            "失败风险", "运营资金影响", "账号价值影响",
        ],
        "plans": {
            "A": "零人民币方案：优先现有游戏币、储备金、仓库资源或自产资源；仓库资源需先比较自用价值与出售价值。",
            "B": "低成本游戏币投入方案：分阶段核算并保留日常运营资金。",
            "C": "高投入方案：只有数字提升和价格证据充分时才可讨论；如包含人民币，必须标注现金投入方案（非优先）。",
        },
        "operating_capital_rule": "不得只看提升效果，必须核对购买后是否影响日常运营和继续产出。",
        "sale_goal_rule": "必须同时评估效率、账号完整度和未来可出售价值，不能只追求战斗力。",
        "currency_rule": "游戏币为第一成本单位，人民币只作辅助换算。",
    }


def rank_combat_accounts_for_investment(
    accounts: Sequence[Mapping[str, Any]],
    active_tasks: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Rank only from persisted task scores; absent evidence yields no invented score."""
    result: list[dict[str, Any]] = []
    for account in accounts:
        account_dict = dict(account)
        if not is_combat_account(account_dict):
            continue
        related = [
            task for task in active_tasks
            if task.get("account_id") == account.get("account_id")
        ]
        scored = [task for task in related if task.get("priority_score") is not None]
        if not scored:
            result.append(
                {
                    "account_id": account.get("account_id"),
                    "slot_no": account.get("slot_no"),
                    "character_name": account.get("character_name"),
                    "score": None,
                    "basis": "没有已评分养成任务，无法排序",
                }
            )
            continue
        top = max(scored, key=lambda item: float(item["priority_score"]))
        result.append(
            {
                "account_id": account.get("account_id"),
                "slot_no": account.get("slot_no"),
                "character_name": account.get("character_name"),
                "score": float(top["priority_score"]),
                "growth_task_id": top.get("growth_task_id"),
                "basis": "取该账号当前最高优先评分任务，不代表自动估值",
            }
        )
    return sorted(
        result,
        key=lambda item: (
            item["score"] is None,
            -(item["score"] or 0),
            int(item.get("slot_no") or 999),
        ),
    )
