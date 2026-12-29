from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any


ITEM_KEYWORDS = (
    ("女衣", "装备"),
    ("男衣", "装备"),
    ("铠甲", "装备"),
    ("头盔", "装备"),
    ("发钗", "装备"),
    ("项链", "装备"),
    ("腰带", "装备"),
    ("鞋子", "装备"),
    ("武器", "装备"),
    ("戒指", "灵饰"),
    ("耳饰", "灵饰"),
    ("手镯", "灵饰"),
    ("佩饰", "灵饰"),
    ("召唤兽", "宝宝"),
    ("宝宝", "宝宝"),
    ("须弥", "宝宝"),
    ("攻宠", "宝宝"),
    ("法宠", "宝宝"),
    ("血宠", "宝宝"),
    ("账号", "账号"),
    ("法宝", "法宝"),
    ("兽诀", "消耗品"),
    ("宝石", "消耗品"),
    ("游戏币", "游戏币"),
    ("梦幻币", "游戏币"),
)

SOURCE_WORDS = ("藏宝阁", "游戏内摆摊", "摆摊", "玩家报价", "朋友报价", "交易群")


@dataclass(frozen=True)
class ParsedPriceDraft:
    item_type: str
    standard_name: str
    attribute_spec: str
    server_name: str
    price_amount: float | None
    currency: str
    quantity: float
    price_unit: str
    observed_date: str
    source: str
    user_note: str
    raw_text: str
    confidence: str
    warnings: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["warnings"] = list(self.warnings)
        return result


def normalize_identity(value: str) -> str:
    return re.sub(r"[\s，,。；;、:：()（）\-_]+", "", str(value or "")).casefold()


def _label_value(text: str, labels: tuple[str, ...]) -> str:
    joined = "|".join(map(re.escape, labels))
    match = re.search(
        rf"(?:{joined})\s*[:：]\s*([^，,；;\n]+)", text, flags=re.IGNORECASE
    )
    return match.group(1).strip() if match else ""


def _parse_date(text: str, today: date) -> str:
    match = re.search(r"(20\d{2})[年/\-.](\d{1,2})[月/\-.](\d{1,2})日?", text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
        except ValueError:
            return ""
    match = re.search(r"(?<!\d)(\d{1,2})月(\d{1,2})日", text)
    if match:
        try:
            return date(today.year, int(match.group(1)), int(match.group(2))).isoformat()
        except ValueError:
            return ""
    return today.isoformat()


def _parse_amount(text: str) -> tuple[float | None, str, tuple[int, int] | None]:
    cny_patterns = (
        r"(?:价格\s*[:：]?\s*)?[￥¥]?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:元|块|人民币|RMB)",
        r"[￥¥]\s*([0-9]+(?:\.[0-9]+)?)",
    )
    for pattern in cny_patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return float(match.group(1)), "CNY", match.span()
    coin = re.search(
        r"(?:价格\s*[:：]?\s*)?([0-9]+(?:\.[0-9]+)?)\s*万(?:游戏币|梦幻币)?",
        text,
    )
    if coin:
        return float(coin.group(1)), "GAME_COIN_WAN", coin.span()
    return None, "CNY", None


def _parse_quantity(text: str) -> tuple[float, str]:
    match = re.search(
        r"(?:数量\s*[:：]?\s*)?([0-9]+(?:\.[0-9]+)?)\s*(件|只|个|套|组|本|颗|车)",
        text,
    )
    if not match:
        return 1.0, "件"
    return float(match.group(1)), match.group(2)


def _infer_name_and_type(first_segment: str, full_text: str) -> tuple[str, str, str]:
    explicit_name = _label_value(full_text, ("标准名称", "物品名称", "名称"))
    explicit_type = _label_value(full_text, ("物品类型", "类型", "分类"))
    subject = explicit_name or first_segment.strip()
    for keyword, item_type in ITEM_KEYWORDS:
        if keyword in subject:
            specification = subject.replace(keyword, "", 1).strip(" ，,。；;、")
            return explicit_type or item_type, explicit_name or keyword, specification
    return explicit_type or "其他", explicit_name or subject, ""


def parse_price_text(raw_text: str, *, today: date | None = None) -> ParsedPriceDraft:
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("请先输入价格描述")
    today = today or date.today()
    segments = [part.strip() for part in re.split(r"[，,；;\n]+", text) if part.strip()]
    first_segment = segments[0] if segments else text
    price_amount, currency, _price_span = _parse_amount(text)
    quantity, price_unit = _parse_quantity(text)
    item_type, standard_name, inferred_spec = _infer_name_and_type(first_segment, text)

    attribute_spec = _label_value(text, ("属性规格", "规格", "属性")) or inferred_spec
    server_name = _label_value(text, ("服务器", "区服", "大区"))
    if not server_name:
        for segment in segments[1:]:
            if (
                not re.search(r"\d+(?:\.\d+)?\s*(?:元|万|件|只|个|套|组)", segment)
                and not re.search(r"20\d{2}[年/\-.]", segment)
                and not any(word in segment for word in SOURCE_WORDS)
                and not re.match(r"(?:来源|备注|数量|价格)\s*[:：]", segment)
            ):
                server_name = segment
                break

    source = _label_value(text, ("来源", "价格来源"))
    if not source:
        source = next((word for word in SOURCE_WORDS if word in text), "用户文字录入")
    user_note = _label_value(text, ("备注", "说明"))
    observed_date = _parse_date(text, today)

    warnings: list[str] = []
    if not standard_name:
        warnings.append("未识别标准名称，请人工填写")
    if not server_name:
        warnings.append("未识别服务器，请人工填写")
    if price_amount is None:
        warnings.append("未识别价格，请人工填写")
    if not observed_date:
        warnings.append("日期无效，请人工填写YYYY-MM-DD")
    confidence = "高" if not warnings else ("中" if len(warnings) == 1 else "低")
    return ParsedPriceDraft(
        item_type=item_type,
        standard_name=standard_name,
        attribute_spec=attribute_spec,
        server_name=server_name,
        price_amount=price_amount,
        currency=currency,
        quantity=quantity,
        price_unit=price_unit,
        observed_date=observed_date,
        source=source,
        user_note=user_note,
        raw_text=text,
        confidence=confidence,
        warnings=tuple(warnings),
    )
