from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from .price_parser import parse_price_text


EQUIPMENT_KEYWORDS = (
    "武器", "衣服", "女衣", "男衣", "铠甲", "头盔", "发钗", "项链",
    "腰带", "鞋子", "戒指", "耳饰", "手镯", "佩饰", "灵饰",
)
SECT_NAMES = (
    "大唐官府", "方寸山", "化生寺", "女儿村", "神木林", "天机城",
    "阴曹地府", "魔王寨", "狮驼岭", "盘丝洞", "无底洞", "花果山",
    "天宫", "龙宫", "五庄观", "普陀山", "凌波城", "东海渊",
)


@dataclass(frozen=True)
class ParsedMarketObservation:
    item_kind: str
    item_type: str
    standard_name: str
    attribute_spec: str
    item_level: int | None
    sect_requirement: str
    primary_attributes: str
    special_effects: str
    set_effect: str
    gem_summary: str
    growth: float | None
    qualification_summary: str
    skill_count: int | None
    skill_combo: str
    pet_equipment: str
    price_amount: float | None
    input_currency: str
    server_name: str
    observed_at: str
    source: str
    user_note: str
    raw_text: str
    confidence: str
    warnings: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["warnings"] = list(self.warnings)
        return result


def _label(text: str, *names: str) -> str:
    labels = "|".join(map(re.escape, names))
    match = re.search(rf"(?:{labels})\s*[:：]?\s*([^，,；;\n]+)", text)
    return match.group(1).strip() if match else ""


def parse_market_observation(raw_text: str, *, today: date | None = None) -> ParsedMarketObservation:
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("请先输入看到的装备或宝宝信息")
    today = today or date.today()
    is_pet = bool(re.search(r"宝宝|召唤兽|须弥|攻宠|法宠|血宠|成长|\d+\s*技能", text))
    item_kind = "PET" if is_pet else "EQUIPMENT"
    price = parse_price_text(text, today=today)

    if is_pet:
        if "须弥" in text:
            standard_name = "须弥宝宝"
            item_type = "法宠"
        elif "攻宠" in text:
            standard_name = "攻宠"
            item_type = "攻宠"
        elif "血宠" in text:
            standard_name = "血宠"
            item_type = "血宠"
        else:
            standard_name = _label(text, "宝宝名称", "名称") or "宝宝"
            item_type = _label(text, "宝宝类型", "类型") or "宝宝"
    else:
        standard_name = next((word for word in EQUIPMENT_KEYWORDS if word in text), "装备")
        item_type = "灵饰" if standard_name in {"戒指", "耳饰", "手镯", "佩饰", "灵饰"} else "装备"

    level_match = re.search(r"(?<!\d)(\d{2,3})\s*级", text)
    if level_match is None:
        level_match = re.search(r"^\s*(\d{2,3})(?=[^\d])", text)
    item_level = int(level_match.group(1)) if level_match else None
    sect_requirement = next((name for name in SECT_NAMES if name in text), "")

    attribute_matches = re.findall(
        r"(敏捷|速度|伤害|法伤|防御|气血|魔法|力量|体质|耐力)\s*[:：+]?\s*(-?\d+(?:\.\d+)?)",
        text,
    )
    primary_attributes = "、".join(f"{name}{value}" for name, value in attribute_matches)
    special_effects = _label(text, "特技", "特效")
    set_effect = _label(text, "套装")
    gem_summary = _label(text, "宝石", "锻数")
    growth_match = re.search(r"成长\s*[:：]?\s*(\d+(?:\.\d+)?)", text)
    growth = float(growth_match.group(1)) if growth_match else None
    qualification_summary = _label(text, "资质", "攻击资质", "法力资质", "速度资质")
    skill_count_match = re.search(r"(\d+)\s*技能", text)
    skill_count = int(skill_count_match.group(1)) if skill_count_match else None
    skill_combo = _label(text, "技能组合", "技能")
    pet_equipment = _label(text, "宝宝装备", "宠物装备")

    attribute_spec = "、".join(
        part for part in (
            f"{item_level}级" if item_level is not None else "",
            sect_requirement,
            primary_attributes,
            f"成长{growth}" if growth is not None else "",
            f"{skill_count}技能" if skill_count is not None else "",
            special_effects,
            set_effect,
            gem_summary,
            qualification_summary,
            skill_combo,
            pet_equipment,
        )
        if part
    )

    warnings: list[str] = []
    if price.price_amount is None:
        warnings.append("未识别价格")
    if standard_name in {"装备", "宝宝"}:
        warnings.append("标准名称较宽泛，请人工核对")
    if item_kind == "EQUIPMENT" and not primary_attributes and not special_effects and not set_effect:
        warnings.append("未识别装备属性、特技或套装")
    if item_kind == "PET" and growth is None and skill_count is None and not qualification_summary:
        warnings.append("未识别宝宝成长、资质或技能数量")
    confidence = "高" if not warnings else ("中" if len(warnings) == 1 else "低")
    return ParsedMarketObservation(
        item_kind=item_kind,
        item_type=item_type,
        standard_name=standard_name,
        attribute_spec=attribute_spec,
        item_level=item_level,
        sect_requirement=sect_requirement,
        primary_attributes=primary_attributes,
        special_effects=special_effects,
        set_effect=set_effect,
        gem_summary=gem_summary,
        growth=growth,
        qualification_summary=qualification_summary,
        skill_count=skill_count,
        skill_combo=skill_combo,
        pet_equipment=pet_equipment,
        price_amount=price.price_amount,
        input_currency=price.currency,
        server_name=_label(text, "服务器", "区服", "大区"),
        observed_at=price.observed_date,
        source=price.source or "用户市场观察",
        user_note=price.user_note,
        raw_text=text,
        confidence=confidence,
        warnings=tuple(warnings),
    )
