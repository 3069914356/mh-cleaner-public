from __future__ import annotations

from typing import Any


LIQUIDITY_CLASSES = {"LIQUID", "RESERVE", "CONSUMABLE"}


def classify_asset_liquidity(asset_type: Any, item_name: Any = "") -> str:
    """Classify team assets without estimating a price or changing ownership."""
    text = f"{asset_type or ''} {item_name or ''}"
    if any(token in text for token in ("符石", "宝石", "强化石", "吸附石", "材料", "消耗品")):
        return "CONSUMABLE"
    if any(token in text for token in ("兽决", "魔兽要诀", "高兽决", "环装", "可交易道具")):
        return "LIQUID"
    return "RESERVE"


def liquidity_label(value: str) -> str:
    return {
        "LIQUID": "流通资产",
        "RESERVE": "备用资产",
        "CONSUMABLE": "消耗资产",
    }.get(str(value or "").upper(), "备用资产")
