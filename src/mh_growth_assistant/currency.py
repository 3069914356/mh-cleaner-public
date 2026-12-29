from __future__ import annotations

import math
from typing import Any, Mapping


DEFAULT_GAME_COIN_WAN = 100.0
DEFAULT_CNY_AMOUNT = 7.0


def _positive(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}必须是数字") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{label}必须大于0")
    return number


def rate_cny_per_wan(rate: Mapping[str, Any] | None = None) -> float:
    if not rate:
        return DEFAULT_CNY_AMOUNT / DEFAULT_GAME_COIN_WAN
    try:
        direct_rate = rate["cny_per_game_coin_wan"]
    except (KeyError, IndexError, TypeError):
        direct_rate = None
    if direct_rate is not None:
        return _positive(direct_rate, "兑换比例")
    coin = _positive(rate["game_coin_wan_amount"], "游戏币数量")
    cny = _positive(rate["cny_amount"], "人民币数量")
    return cny / coin


def game_coin_to_cny(game_coin_wan: Any, rate: Mapping[str, Any] | None = None) -> float:
    return float(game_coin_wan) * rate_cny_per_wan(rate)


def cny_to_game_coin(cny_amount: Any, rate: Mapping[str, Any] | None = None) -> float:
    return float(cny_amount) / rate_cny_per_wan(rate)


def format_number(value: Any, *, decimals: int = 2) -> str:
    if value is None or value == "":
        return ""
    number = float(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:.{decimals}f}".rstrip("0").rstrip(".")


def format_dual_price(
    game_coin_wan: Any,
    cny_equivalent: Any | None = None,
    *,
    rate: Mapping[str, Any] | None = None,
    input_currency: str = "GAME_COIN_WAN",
) -> str:
    if game_coin_wan is None or game_coin_wan == "":
        return "未填写"
    coin = float(game_coin_wan)
    cny = (
        game_coin_to_cny(coin, rate)
        if cny_equivalent is None or cny_equivalent == ""
        else float(cny_equivalent)
    )
    source_note = "，人民币来源" if str(input_currency).upper() == "CNY" else ""
    return (
        f"{format_number(coin)}万游戏币"
        f"（≈{format_number(cny)}元{source_note}）"
    )


def format_rate(rate: Mapping[str, Any]) -> str:
    return (
        f"{format_number(rate['game_coin_wan_amount'])}万游戏币 = "
        f"{format_number(rate['cny_amount'])}元人民币"
    )
