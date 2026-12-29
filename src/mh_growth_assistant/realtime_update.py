from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import sqlite3
import uuid
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .analysis_repository import AnalysisRepository
from .currency import cny_to_game_coin, format_dual_price, game_coin_to_cny
from .equipment_effects import EquipmentEffectCalculator, format_contributions
from .price_parser import parse_price_text
from .repository import GrowthRepository, ValidationError


OPERATION_LABELS = {
    "ADD_EQUIPMENT": "新增装备",
    "REPLACE_EQUIPMENT": "更换装备",
    "ADD_PET": "新增宝宝",
    "REPLACE_PET": "更换宝宝",
    "SELL_ITEM": "出售物品",
    "REMOVE_EQUIPMENT": "拆下装备",
    "MODIFY_ATTRIBUTE": "修改属性/修炼",
    "PATCH_EQUIPMENT": "补充装备属性",
    "PATCH_PET": "补充宝宝属性",
    "COMPOSITE_UPDATE": "组合资料更新",
    "CORRECTION": "纠正已记录事实",
}

EQUIPMENT_SLOT_ALIASES = {
    "武器": "武器",
    "衣服": "衣服",
    "女衣": "衣服",
    "男衣": "衣服",
    "铠甲": "衣服",
    "头盔": "头盔/发钗",
    "发钗": "头盔/发钗",
    "项链": "项链",
    "腰带": "腰带",
    "鞋子": "鞋子",
    "戒指": "戒指",
    "耳饰": "耳饰",
    "手镯": "手镯",
    "佩饰": "佩饰",
}

CHARACTER_ATTRIBUTE_FIELDS = {
    "气血": "hp",
    "魔法": "mp",
    "伤害": "damage",
    "法伤": "spell_damage",
    "防御": "defense",
    "速度": "speed",
    "法防": "spell_defense",
    "固伤": "fixed_damage",
    "治疗": "healing",
    "力量": "strength",
    "魔力": "magic",
    "体质": "constitution",
    "耐力": "endurance",
    "敏捷": "agility",
}

CHARACTER_ATTRIBUTE_ALIASES = {
    **CHARACTER_ATTRIBUTE_FIELDS,
    "命中": "hit",
    "法术伤害": "spell_damage",
    "法术防御": "spell_defense",
}

CULTIVATION_FIELDS = {
    "攻修": "attack_cultivation",
    "攻击修炼": "attack_cultivation",
    "法修": "spell_cultivation",
    "法术修炼": "spell_cultivation",
    "防修": "defense_cultivation",
    "防御修炼": "defense_cultivation",
    "抗法": "resistance_cultivation",
    "抗法修": "resistance_cultivation",
    "抗法修炼": "resistance_cultivation",
    "抗攻": "defense_cultivation",
    "抗攻修": "defense_cultivation",
    "猎术": "hunting_cultivation",
    "宠攻修": "pet_attack_cultivation",
    "宝宝攻击修炼": "pet_attack_cultivation",
    "宠物攻击修炼": "pet_attack_cultivation",
    "宝宝法术修炼": "pet_spell_cultivation",
    "宠物法术修炼": "pet_spell_cultivation",
    "宝宝防御修炼": "pet_defense_cultivation",
    "宠物防御修炼": "pet_defense_cultivation",
    "宝宝抗法修炼": "pet_resistance_cultivation",
    "宠物抗法修炼": "pet_resistance_cultivation",
    "宠法修": "pet_spell_cultivation",
    "宠防修": "pet_defense_cultivation",
    "宠抗攻": "pet_defense_cultivation",
    "宠抗法": "pet_resistance_cultivation",
}

EQUIPMENT_NUMERIC_FIELDS = {
    "命中": "hit",
    "伤害": "damage_stat",
    "防御": "defense_stat",
    "气血": "hp_stat",
    "魔法": "mp_stat",
    "灵力": "spirit_stat",
    "灵": "spirit_stat",
    "速度": "speed_stat",
    "法伤": "spell_damage_stat",
    "力量": "strength_stat",
    "魔力": "magic_stat",
    "体质": "constitution_stat",
    "耐力": "endurance_stat",
    "敏捷": "agility_stat",
    "耐久": "durability",
}

PET_NUMERIC_FIELDS = {
    "攻资": "attack_qualification",
    "攻击资质": "attack_qualification",
    "防资": "defense_qualification",
    "防御资质": "defense_qualification",
    "体资": "health_qualification",
    "体力资质": "health_qualification",
    "法资": "mana_qualification",
    "法力资质": "mana_qualification",
    "速资": "speed_qualification",
    "速度资质": "speed_qualification",
    "躲闪资质": "dodge_qualification",
    "攻击": "attack_stat",
    "防御": "defense_stat",
    "气血": "hp_stat",
    "魔法": "mp_stat",
    "法伤": "spell_damage_stat",
    "灵力": "spell_damage_stat",
    "速度": "speed_stat",
}

CHINESE_DIGITS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}

ACCOUNT_KNOWN_ALIASES = {
    "执念莫有情": ("执念",),
    "龙V傲云0003": ("龙V", "龙v"),
    "飞梦e": ("飞梦",),
    "海城苏娜美": ("海城",),
    "曼歌引情ε": ("曼歌",),
    "S礼VII佳人": ("佳人", "S礼VII佳人", "s礼vii佳人"),
}

UPDATE_VALUE_RANGES: dict[str, tuple[float, float]] = {
    "level": (0, 200), "item_level": (0, 200), "pet_level": (0, 200),
    "growth": (0.5, 2.5), "skill_count": (0, 50), "gem_level": (0, 20),
    "rune_socket_count": (0, 5), "rune_level": (0, 20),
    "attack_cultivation": (0, 40), "spell_cultivation": (0, 40),
    "defense_cultivation": (0, 40), "resistance_cultivation": (0, 40),
    "pet_attack_cultivation": (0, 40), "pet_spell_cultivation": (0, 40),
    "pet_defense_cultivation": (0, 40), "pet_resistance_cultivation": (0, 40),
    "hunting_cultivation": (0, 40),
}


@dataclass(frozen=True)
class ParsedRealtimeUpdate:
    raw_text: str
    operation_type: str
    account_slot_no: int | None
    account_hint: str
    item_kind: str
    item_slot: str
    item_name: str
    item_level: int | None
    primary_attributes: str
    special_effects: str
    set_effect: str
    gem_summary: str
    pet_name: str
    pet_type: str
    pet_level: int | None
    growth: float | None
    qualification_summary: str
    skill_count: int | None
    skills_summary: str
    price_amount: float | None
    input_currency: str
    observed_date: str
    character_field: str
    character_value: int | None
    cultivation_field: str
    cultivation_value: int | None
    confidence: str
    warnings: tuple[str, ...]
    character_updates: dict[str, Any]
    cultivation_updates: dict[str, Any]
    equipment_updates: dict[str, Any]
    pet_updates: dict[str, Any]
    update_mode: str
    is_correction: bool
    missing_required: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["warnings"] = list(self.warnings)
        result["missing_required"] = list(self.missing_required)
        return result


def _label_value(text: str, *labels: str) -> str:
    joined = "|".join(map(re.escape, labels))
    match = re.search(rf"(?:{joined})\s*[:：]\s*([^，,；;。\n]+)", text)
    return match.group(1).strip() if match else ""


def classify_chat_fact_update(raw_text: str) -> dict[str, Any]:
    """Route explicit fact-changing statements before the general Advisor.

    The result is deterministic: it never asks an LLM to choose database fields.
    Questions and analysis requests keep using the normal Advisor route.
    """
    text = str(raw_text or "").strip()
    if not text:
        return {"route": "ADVISOR", "reason": "empty"}
    analysis_words = (
        "请分析", "告诉我", "当前阶段", "最大短板", "最大问题", "应该", "是否",
        "能不能", "适合", "怎么提升", "如何提升", "哪个优先", "建议", "分析",
        "逐个账号", "逐个分析", "五开整体", "培养路线", "投资方向",
    )
    update_words = (
        "已经", "改成", "改为", "升到", "提升到", "达到", "补充", "补一下", "换成",
        "换了", "换上", "更换", "替换", "拆下", "卸下", "脱下", "取下",
        "卖掉", "出售", "买了", "购买", "说错了", "纠正",
    )
    fact_terms = (
        tuple(CHARACTER_ATTRIBUTE_ALIASES)
        + tuple(CULTIVATION_FIELDS)
        + tuple(EQUIPMENT_SLOT_ALIASES)
        + tuple(EQUIPMENT_NUMERIC_FIELDS)
        + (
        "主宠", "宝宝", "宠物", "召唤兽", "攻资", "防资", "体资", "法资", "速资", "成长", "技能",
        )
    )
    explicit_account = bool(re.search(r"(?<!\d)[1-6]\s*号", text)) or any(
        alias.casefold() in text.casefold()
        for name, aliases in ACCOUNT_KNOWN_ALIASES.items()
        for alias in (name, *aliases)
    )
    value_patterns = (
        rf"(?:{'|'.join(map(re.escape, sorted(fact_terms, key=len, reverse=True)))})"
        r"\s*(?:[:：]|已经|现在(?:是)?|为|改成|改为|升到|提升到|达到|补充(?:一下)?)?"
        r"\s*[+-]?\d+(?:\.\d+)?",
        r"\d{1,3}\s*级\s*(?:武器|衣服|女衣|男衣|铠甲|头盔|发钗|项链|腰带|鞋子|宝宝|宠物|召唤兽|吸血鬼|画魂|童子|泪妖|鬼将)",
        r"(?:\d+|[一二两三四五])\s*孔",
        r"\d{1,2}\s*锻\s*[\u4e00-\u9fffA-Za-z]{1,12}",
        r"\d+\s*技能",
    )
    correction_value = bool(re.search(
        r"(?:不是|应为|改为|是)\s*(?:灵力?|伤害|命中|防御|速度|气血|魔法|攻修|法修)?\s*[+-]?\d+(?:\.\d+)?",
        text,
    ))
    has_explicit_value = any(re.search(pattern, text) for pattern in value_patterns) or correction_value
    has_analysis = any(word in text for word in analysis_words) or text.endswith(("?", "？"))

    # Work clause-by-clause so a message such as
    # “龙V攻修已经8了，现在应该换装备还是宝宝？” first produces a
    # confirmation card, then continues with the remaining analysis question.
    clauses = [item.strip() for item in re.split(r"[，,。；;！？?\n]+", text) if item.strip()]
    update_clauses: list[str] = []
    analysis_clauses: list[str] = []
    inherited_account = False
    for clause in clauses:
        clause_account = bool(re.search(r"(?<!\d)[1-6]\s*号", clause)) or any(
            alias.casefold() in clause.casefold()
            for name, aliases in ACCOUNT_KNOWN_ALIASES.items()
            for alias in (name, *aliases)
        )
        clause_fact = any(word in clause for word in fact_terms)
        clause_value = any(re.search(pattern, clause) for pattern in value_patterns)
        clause_action = any(word in clause for word in update_words)
        clause_analysis = any(word in clause for word in analysis_words)
        # A compact declaration such as “龙V攻修8” is treated as an implicit
        # assertion only when it contains no analytical wording.
        compact_assertion = clause_account and clause_fact and clause_value and not clause_analysis
        numeric_continuation = bool(update_clauses) and clause_value and not clause_analysis
        if (
            ((clause_account or inherited_account) and clause_fact and clause_value and
             (clause_action or compact_assertion))
            or numeric_continuation
        ):
            update_clauses.append(clause)
            inherited_account = clause_account or inherited_account
        else:
            analysis_clauses.append(clause)

    has_update_action = any(word in text for word in update_words)
    compact_statement = (
        explicit_account and has_explicit_value and any(word in text for word in fact_terms)
        and not has_analysis
    )
    correction_of_pending = any(word in text for word in ("说错了", "纠正", "更正"))
    if (explicit_account or correction_of_pending) and has_explicit_value and (
        has_update_action or compact_statement or correction_of_pending
    ):
        # When the clause recognizer is conservative (for example a correction
        # beginning with “刚才说错了”), retain the full fact statement.  Only
        # split off a genuine analytical tail; never split comma-separated
        # numeric fields from the same update.
        genuine_analysis_tail = [
            clause for clause in analysis_clauses
            if any(word in clause for word in analysis_words) or clause.endswith(("?", "？"))
        ]
        fact_text = "，".join(update_clauses) if update_clauses else text
        if not genuine_analysis_tail:
            fact_text = text
        # Keep the account identifier when a later update clause inherits it.
        if not any(
            token.casefold() in fact_text.casefold()
            for name, aliases in ACCOUNT_KNOWN_ALIASES.items()
            for token in (name, *aliases)
        ) and not re.search(r"(?<!\d)[1-6]\s*号", fact_text):
            fact_text = text
        return {
            "route": "CHAT_FACT_UPDATE",
            "reason": "explicit_fact_change" if any(word in fact_text for word in update_words) else "compact_fact_assertion",
            "fact_text": fact_text,
            "followup_question": "，".join(genuine_analysis_tail).strip(),
            "mixed": bool(genuine_analysis_tail),
        }
    removal_statement = (
        explicit_account
        and any(word in text for word in EQUIPMENT_SLOT_ALIASES)
        and any(word in text for word in ("拆下", "卸下", "脱下", "取下", "换下"))
    )
    if removal_statement:
        return {
            "route": "CHAT_FACT_UPDATE",
            "reason": "explicit_equipment_removal",
            "fact_text": text,
            "followup_question": "",
            "mixed": False,
        }
    if has_analysis:
        return {"route": "ADVISOR", "reason": "analysis_priority"}
    if explicit_account and any(word in text for word in fact_terms) and (
        "高了一点" in text or "变好" in text or "很好的" in text
    ):
        return {"route": "CHAT_FACT_UPDATE", "reason": "fact_change_missing_value", "fact_text": text}
    return {"route": "ADVISOR", "reason": "analysis_or_general_question"}


def _validated_number(field: str, value: int | float) -> int | float:
    minimum, maximum = UPDATE_VALUE_RANGES.get(field, (0, 99999999))
    number = float(value)
    if number < minimum or number > maximum:
        raise ValueError(f"字段{field}的数值{value}超出允许范围{minimum:g}—{maximum:g}")
    return int(number) if number.is_integer() else number


def _extract_numeric_updates(text: str, mapping: Mapping[str, str]) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    for label, field in sorted(mapping.items(), key=lambda item: -len(item[0])):
        match = re.search(
            rf"{re.escape(label)}\s*(?:[:：]|已经|现在(?:是)?|为|改成|改为|升到|提升到|达到|补充(?:一下)?)?\s*([+-]?\d+(?:\.\d+)?)",
            text,
        )
        if match:
            updates[field] = _validated_number(field, float(match.group(1)))
    return updates


def _extract_equipment_updates(text: str) -> dict[str, Any]:
    updates = _extract_numeric_updates(text, EQUIPMENT_NUMERIC_FIELDS)
    level_match = re.search(r"(?<!\d)(\d{1,3})\s*级\s*(?:武器|衣服|女衣|男衣|铠甲|头盔|发钗|项链|腰带|鞋子|戒指|耳饰|手镯|佩饰)", text)
    if level_match:
        updates["item_level"] = _validated_number("item_level", int(level_match.group(1)))
    gem_match = re.search(r"(?<!\d)(\d{1,2})\s*锻\s*([\u4e00-\u9fffA-Za-z]{1,12})", text)
    if gem_match:
        updates["gem_level"] = _validated_number("gem_level", int(gem_match.group(1)))
        updates["gem_type"] = gem_match.group(2).rstrip("，,。；; ")
        updates["gem_summary"] = f"{updates['gem_level']}锻{updates['gem_type']}"
    socket_match = re.search(r"(?:(\d+)|([一二两三四五]))\s*孔", text)
    if socket_match:
        value = int(socket_match.group(1)) if socket_match.group(1) else CHINESE_DIGITS[socket_match.group(2)]
        updates["rune_socket_count"] = _validated_number("rune_socket_count", value)
    for label, field in (
        ("符石组合", "rune_combination"), ("符石颜色", "rune_colors"),
        ("特技", "special_effects"), ("特效", "special_effects"),
        ("套装", "set_effect"),
    ):
        value = _label_value(text, label)
        if value:
            updates[field] = value
    # Only infer a combination when the user explicitly names a rune phrase.
    # Generic wording such as “项链补充一下，灵力104” must never turn “一下”
    # into a fictitious rune combination.
    rune_phrase = re.search(
        r"(?:打好|打了|补了|补充)\s*(?!一下)([\u4e00-\u9fff]{2,8}?)符石(?:组合)?(?:了|[，,。；;]|$)",
        text,
    )
    if rune_phrase:
        updates.setdefault("rune_combination", rune_phrase.group(1))
    return updates


def _extract_pet_updates(text: str) -> dict[str, Any]:
    updates = _extract_numeric_updates(text, PET_NUMERIC_FIELDS)
    level_match = re.search(r"(?<!\d)(\d{1,3})\s*级\s*(?=[\u4e00-\u9fffA-Za-z]{1,12})", text)
    if not level_match:
        level_match = re.search(r"(?:主宠|副宠|宝宝|宠物)?(?:现在是|换成|换为)?\s*[\u4e00-\u9fffA-Za-z]{2,12}\s*(\d{1,3})(?!\d)", text)
    if level_match:
        updates["pet_level"] = _validated_number("pet_level", int(level_match.group(1)))
    growth_match = re.search(r"成长(?:值)?\s*[:：]?\s*(\d+(?:\.\d+)?)", text)
    if growth_match:
        updates["growth"] = _validated_number("growth", float(growth_match.group(1)))
    skill_count_match = re.search(r"(?<!\d)(\d{1,2})\s*(?:个)?技能", text)
    if skill_count_match:
        updates["skill_count"] = _validated_number("skill_count", int(skill_count_match.group(1)))
    skill_names = _label_value(text, "技能名称", "技能组合")
    if skill_names:
        updates["skill_names"] = skill_names
        updates["skills_summary"] = skill_names
    purpose = _label_value(text, "用途")
    if purpose:
        updates["purpose"] = purpose
    if "主宠" in text:
        updates["pet_role"] = "主宠"
        updates.setdefault("purpose", "主宠")
    elif "副宠" in text:
        updates["pet_role"] = "副宠"
        updates.setdefault("purpose", "副宠")
    pet_equipment = _label_value(text, "宠物装备", "宝宝装备")
    pet_set = _label_value(text, "宠物套装", "宝宝套装", "套装")
    if pet_equipment:
        updates["pet_equipment_summary"] = pet_equipment
    if pet_set:
        updates["pet_set_summary"] = pet_set
    return updates


def parse_realtime_update(raw_text: str, *, today: date | None = None) -> ParsedRealtimeUpdate:
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("请先输入账号变化")
    today = today or date.today()
    price = parse_price_text(text, today=today)
    is_correction = bool(re.search(r"说错了|纠正|不是.+(?:是|应为)|改正", text))
    parse_text = text
    if is_correction:
        correction_tail = re.search(r"(?:不是[^，,。；;]*[,，]?\s*)?(?:是|应为)\s*([^。；;]+)", text)
        if correction_tail:
            prefix = text[: correction_tail.start()]
            parse_text = prefix + correction_tail.group(1)

    slot_match = re.search(r"(?<!\d)([1-6])号(?:账号)?", text)
    account_slot_no = int(slot_match.group(1)) if slot_match else None
    hint_match = re.search(
        r"(?:[1-6]号(?:账号)?)\s*([^，,。；;\s]{0,14}?)(?=买|购|换|更换|卖|出售|修|现在|速度|伤害|防御|气血|魔法|法伤|主宠|项链|武器|$)",
        text,
    )
    account_hint = hint_match.group(1).strip() if hint_match else ""
    item_slot = next((normalized for alias, normalized in EQUIPMENT_SLOT_ALIASES.items() if alias in text), "")
    pet_keyword = bool(re.search(r"宝宝|宠物|召唤兽|主宠|副宠|须弥|攻宠|法宠|血宠|吸血鬼|画魂|童子|泪妖|鬼将", text))
    item_kind = "PET" if pet_keyword and not item_slot else ("EQUIPMENT" if item_slot else "")
    is_sell = bool(re.search(r"卖掉|卖出|出售|卖了|处理掉", text))
    is_remove = bool(re.search(r"拆下|卸下|脱下|取下|换下", text)) and item_kind == "EQUIPMENT"
    is_replace = bool(re.search(r"更换|换了|换上|替换|换成|换\s*\d+级|已经装备|已装备", text))
    is_purchase = bool(re.search(r"买了|买入|购买|购入|入手", text))
    is_patch = (
        bool(re.search(r"补充|补一下|补全|更新(?:一下)?(?:资料|属性)?", text))
        or is_correction
        or (
            item_kind in {"EQUIPMENT", "PET"}
            and not is_replace and not is_purchase and not is_sell and not is_remove
        )
    )

    equipment_updates = _extract_equipment_updates(parse_text) if item_slot else {}
    pet_updates = _extract_pet_updates(parse_text) if item_kind == "PET" else {}
    # Equipment/pet numeric values belong to the asset, not the character panel.
    character_updates = {} if item_kind else _extract_numeric_updates(parse_text, CHARACTER_ATTRIBUTE_ALIASES)
    cultivation_updates = _extract_numeric_updates(parse_text, CULTIVATION_FIELDS)
    if cultivation_updates:
        for field in cultivation_updates:
            character_updates.pop(field, None)

    character_field = next(iter(character_updates), "")
    character_value = int(character_updates[character_field]) if character_field else None
    cultivation_field = next(iter(cultivation_updates), "")
    cultivation_value = int(cultivation_updates[cultivation_field]) if cultivation_field else None
    if not cultivation_updates:
        generic = re.search(r"修炼\s*(?:提升到|升到|改为|变为|达到|现在是|已经)?\s*(\d+)", parse_text)
        if generic:
            cultivation_value = int(generic.group(1))

    aliases = "|".join(map(re.escape, EQUIPMENT_SLOT_ALIASES))
    level_match = re.search(rf"(?<!\d)(\d{{1,3}})\s*级?\s*(?:{aliases})", text) if item_slot else None
    item_level = int(level_match.group(1)) if level_match else equipment_updates.get("item_level")
    if item_level is not None:
        equipment_updates["item_level"] = item_level
    item_name = _label_value(text, "装备名称", "物品名称")
    if not item_name and item_slot:
        item_name = f"{item_level or ''}级{item_slot}".lstrip("级")
    primary_attributes = "、".join(
        f"{label}{equipment_updates[field]}"
        for label, field in EQUIPMENT_NUMERIC_FIELDS.items()
        if field in equipment_updates and label not in {"灵", "耐久"}
    )
    primary_attributes = "、".join(dict.fromkeys(filter(None, primary_attributes.split("、"))))
    special_effects = str(equipment_updates.get("special_effects") or _label_value(text, "特技", "特效"))
    set_effect = str(equipment_updates.get("set_effect") or _label_value(text, "套装"))
    gem_summary = str(equipment_updates.get("gem_summary") or _label_value(text, "宝石", "锻数"))

    pet_name = _label_value(text, "宝宝名称", "宠物名称", "召唤兽名称")
    if not pet_name:
        name_match = re.search(r"(?:主宠|副宠)?\s*(?:换成|换为|现在是)\s*(?:一只)?\s*(?:\d{1,3}级)?\s*([\u4e00-\u9fffA-Za-z]{2,12})", text)
        if name_match:
            pet_name = name_match.group(1).rstrip("，,。；;")
        else:
            patch_name = re.search(r"(?:[1-6]号\s*)?([\u4e00-\u9fffA-Za-z]{2,10})(?=补充|补一下)", text)
            if patch_name and patch_name.group(1) not in {"项链", "武器", "鞋子", "衣服", "头盔", "腰带"}:
                pet_name = patch_name.group(1)
    if not pet_name:
        for keyword in ("吸血鬼", "画魂", "童子", "泪妖", "鬼将", "须弥宝宝", "须弥", "攻宠", "法宠", "血宠"):
            if keyword in text:
                pet_name = keyword if keyword not in {"须弥", "攻宠", "法宠", "血宠"} else f"{keyword}宝宝"
                break
    pet_type = "法宠" if "须弥" in text else ("攻宠" if "攻宠" in text else ("血宠" if "血宠" in text else _label_value(text, "宝宝类型", "宠物类型", "用途")))
    pet_level = pet_updates.get("pet_level")
    growth = pet_updates.get("growth")
    qualification_summary = "、".join(
        f"{label}{pet_updates[field]}" for label, field in PET_NUMERIC_FIELDS.items()
        if field in pet_updates and "资" in label and len(label) <= 4
    )
    skill_count = pet_updates.get("skill_count")
    skills_summary = str(pet_updates.get("skills_summary") or (f"{skill_count}技能（明细待补）" if skill_count is not None else ""))
    if "须弥" in text and "须弥" not in skills_summary:
        skills_summary = ("须弥，" + skills_summary) if skills_summary else "须弥（其余技能未逐项确认）"

    has_character = bool(character_updates or cultivation_updates or cultivation_value is not None)
    if is_sell:
        operation_type = "SELL_ITEM"
        update_mode = "SELL"
    elif is_remove:
        operation_type = "REMOVE_EQUIPMENT"
        update_mode = "REMOVE"
    elif item_kind == "PET":
        update_mode = "PATCH" if is_patch and not is_replace else ("REPLACE" if is_replace else "ADD")
        operation_type = "PATCH_PET" if update_mode == "PATCH" else ("REPLACE_PET" if update_mode == "REPLACE" else "ADD_PET")
    elif item_kind == "EQUIPMENT":
        update_mode = "PATCH" if is_patch and not is_replace else ("REPLACE" if is_replace else "ADD")
        operation_type = "PATCH_EQUIPMENT" if update_mode == "PATCH" else ("REPLACE_EQUIPMENT" if update_mode == "REPLACE" else "ADD_EQUIPMENT")
    elif has_character or any(label in text for label in CHARACTER_ATTRIBUTE_ALIASES) or "修" in text:
        operation_type = "CORRECTION" if is_correction else "MODIFY_ATTRIBUTE"
        update_mode = "PATCH"
    else:
        raise ValueError("暂时无法判断操作类型，请明确说明要补充、修改或更换的资料")
    if has_character and item_kind:
        operation_type = "COMPOSITE_UPDATE"

    warnings: list[str] = []
    missing_required: list[str] = []
    if account_slot_no is None and not account_hint:
        warnings.append("未明确识别账号，必须人工选择")
    if item_kind == "EQUIPMENT" and not item_slot:
        missing_required.append("装备部位")
    if item_kind == "PET" and update_mode == "REPLACE" and not pet_name:
        missing_required.append("宝宝名称")
    if item_kind == "EQUIPMENT" and update_mode == "REPLACE" and not equipment_updates:
        missing_required.append("至少一个明确的装备数字或可核对属性")
    if item_kind == "PET" and update_mode == "REPLACE" and not pet_updates:
        missing_required.append("至少一个明确的宝宝数字或可核对属性")
    if not item_kind and not character_updates and not cultivation_updates and cultivation_value is None:
        missing_required.append("明确的新数值")
    if (is_purchase or is_sell) and price.price_amount is None:
        warnings.append("未识别交易价格")
    warnings.extend(f"缺少{item}" for item in missing_required)
    confidence = "高" if not warnings else ("中" if len(warnings) == 1 else "低")
    return ParsedRealtimeUpdate(
        raw_text=text, operation_type=operation_type, account_slot_no=account_slot_no,
        account_hint=account_hint, item_kind=item_kind, item_slot=item_slot,
        item_name=item_name, item_level=item_level, primary_attributes=primary_attributes,
        special_effects=special_effects, set_effect=set_effect, gem_summary=gem_summary,
        pet_name=pet_name, pet_type=pet_type, pet_level=pet_level, growth=growth,
        qualification_summary=qualification_summary, skill_count=skill_count,
        skills_summary=skills_summary, price_amount=price.price_amount,
        input_currency=price.currency, observed_date=price.observed_date,
        character_field=character_field, character_value=character_value,
        cultivation_field=cultivation_field, cultivation_value=cultivation_value,
        confidence=confidence, warnings=tuple(warnings),
        character_updates=character_updates, cultivation_updates=cultivation_updates,
        equipment_updates=equipment_updates, pet_updates=pet_updates,
        update_mode=update_mode, is_correction=is_correction,
        missing_required=tuple(missing_required),
    )


class RealtimeUpdateService:
    """Preview-first account updates with immutable snapshots and source links."""

    def __init__(
        self, account_repository: GrowthRepository, analysis_repository: AnalysisRepository,
        asset_flow_service=None,
    ):
        self.account_repository = account_repository
        self.analysis_repository = analysis_repository
        self.asset_flow_service = asset_flow_service
        self.equipment_effect_calculator = EquipmentEffectCalculator()

    def prepare(self, raw_text: str, group_id: int) -> dict[str, Any]:
        parsed = parse_realtime_update(raw_text)
        accounts = self.account_repository.list_accounts(int(group_id))
        candidates: list[dict[str, Any]] = []
        for account in accounts:
            score = 0
            reasons: list[str] = []
            if parsed.account_slot_no is not None and int(account["slot_no"]) == parsed.account_slot_no:
                score += 80
                reasons.append("五开位置一致")
            character_name = str(account.get("character_name") or "").strip()
            aliases = {character_name}
            aliases.update(ACCOUNT_KNOWN_ALIASES.get(character_name, ()))
            if len(character_name) >= 2:
                aliases.update((character_name[:2], character_name[-2:]))
            raw_folded = parsed.raw_text.casefold()
            matched_aliases = sorted(
                {
                    alias for alias in aliases
                    if len(str(alias).strip()) >= 2 and str(alias).strip().casefold() in raw_folded
                },
                key=len,
                reverse=True,
            )
            if matched_aliases:
                score += 100 if character_name in matched_aliases else 80
                reasons.append(f"角色名称/简称一致：{matched_aliases[0]}")
            hint = parsed.account_hint.casefold()
            sect = str(account.get("sect") or "").casefold()
            if hint and hint in character_name.casefold():
                score += 35
                reasons.append("号位后的角色简称一致")
            if hint and sect and (sect in hint or hint in sect):
                score += 15
                reasons.append("门派一致")
            candidates.append({**account, "match_score": score, "match_reasons": reasons})
        candidates.sort(key=lambda item: (-item["match_score"], int(item["slot_no"])))
        suggested_account_id = None
        if candidates:
            best = candidates[0]
            second_score = candidates[1]["match_score"] if len(candidates) > 1 else -1
            if best["match_score"] >= 60 and best["match_score"] > second_score:
                suggested_account_id = int(best["account_id"])
            elif len(candidates) == 1 and parsed.account_slot_no is None:
                suggested_account_id = int(best["account_id"])
        return {
            "parsed": parsed.as_dict(),
            "account_candidates": candidates,
            "suggested_account_id": suggested_account_id,
        }

    def _coin_values(self, parsed: Mapping[str, Any]) -> tuple[float | None, float | None, dict[str, Any]]:
        rate = self.analysis_repository.get_exchange_rate()
        amount = parsed.get("price_amount")
        if amount is None:
            return None, None, rate
        if parsed.get("input_currency") == "CNY":
            return cny_to_game_coin(amount, rate), float(amount), rate
        return float(amount), game_coin_to_cny(amount, rate), rate

    def build_preview(
        self,
        prepared: Mapping[str, Any],
        account_id: int,
        *,
        operation_type: str | None = None,
        target_key: str = "",
    ) -> dict[str, Any]:
        parsed = dict(prepared["parsed"])
        operation = str(operation_type or parsed["operation_type"]).upper()
        if operation not in OPERATION_LABELS:
            raise ValidationError("请选择有效的更新操作")
        account = self.account_repository.get_account(int(account_id))
        if account is None:
            raise ValidationError("请选择有效账号")
        latest = self.account_repository.get_latest_snapshot(int(account_id))
        if latest is None:
            raise ValidationError("该账号尚无基础快照，请先建立账号档案")
        sections: dict[str, Any] = {}
        warnings = list(parsed.get("warnings") or [])
        change_lines: list[str] = []
        game_coin_wan, cny_amount, rate = self._coin_values(parsed)
        target_before = ""
        target_after = ""
        retired_asset: dict[str, Any] | None = None
        if parsed.get("missing_required"):
            raise ValidationError(
                "当前更新不能确认，仍缺少：" + "、".join(parsed["missing_required"])
            )

        character_updates = dict(parsed.get("character_updates") or {})
        cultivation_updates = dict(parsed.get("cultivation_updates") or {})
        field_changes: list[dict[str, Any]] = []
        asset_patch_origin_keys: list[str] = []
        before_parts: list[str] = []
        after_parts: list[str] = []

        if character_updates:
            character = copy.deepcopy(latest.get("character") or {})
            for field, value in character_updates.items():
                target_field = field
                if field == "hit":
                    target_field = "other_attributes"
                    old_text = str(character.get(target_field) or "")
                    old_value = old_text
                    character[target_field] = (old_text + f"；命中={value}").strip("；")
                else:
                    old_value = character.get(field)
                    character[field] = value
                field_changes.append(
                    {"entity": "character", "field": field, "before": old_value, "after": value}
                )
                change_lines.append(
                    f"人物属性 {field}：{old_value if old_value is not None else '未记录'} → {value}"
                )
                before_parts.append(f"{field}={old_value if old_value is not None else '未记录'}")
                after_parts.append(f"{field}={value}")
            sections["character"] = character

        if cultivation_updates:
            cultivation = copy.deepcopy(latest.get("cultivation") or {})
            for field, value in cultivation_updates.items():
                target_field = field
                if field == "hunting_cultivation":
                    target_field = "auxiliary_skill_summary"
                    old_value = cultivation.get(target_field)
                    cultivation[target_field] = (str(old_value or "") + f"；猎术={value}").strip("；")
                else:
                    old_value = cultivation.get(field)
                    cultivation[field] = value
                field_changes.append(
                    {"entity": "cultivation", "field": field, "before": old_value, "after": value}
                )
                change_lines.append(
                    f"修炼 {field}：{old_value if old_value is not None else '未记录'} → {value}"
                )
                before_parts.append(f"{field}={old_value if old_value is not None else '未记录'}")
                after_parts.append(f"{field}={value}")
            sections["cultivation"] = cultivation

        handles_equipment = operation in {
            "ADD_EQUIPMENT", "REPLACE_EQUIPMENT", "PATCH_EQUIPMENT", "COMPOSITE_UPDATE", "CORRECTION"
        } and parsed.get("item_kind") == "EQUIPMENT"
        handles_pet = operation in {
            "ADD_PET", "REPLACE_PET", "PATCH_PET", "COMPOSITE_UPDATE", "CORRECTION"
        } and parsed.get("item_kind") == "PET"

        if handles_equipment:
            slot = str(parsed.get("item_slot") or "").strip()
            if not slot:
                raise ValidationError("没有识别装备部位，暂不能生成变更")
            equipment = copy.deepcopy(latest.get("equipment") or [])
            existing = next((item for item in equipment if item.get("slot") == slot), None)
            mode = str(parsed.get("update_mode") or "").upper()
            if operation == "PATCH_EQUIPMENT" or (operation in {"CORRECTION", "COMPOSITE_UPDATE"} and mode == "PATCH"):
                if existing is None:
                    raise ValidationError(f"当前账号没有{slot}，无法执行属性补充；请改为“替换装备”")
                updated = copy.deepcopy(existing)
                asset_patch_origin_keys.append(
                    f"account:{int(account['account_id'])}:equipment:{slot}"
                )
                equipment_updates = dict(parsed.get("equipment_updates") or {})
                if not equipment_updates:
                    raise ValidationError("没有识别到需要补充的装备字段或明确数值")
                for field, value in equipment_updates.items():
                    target_field = "repair_summary" if field == "durability" else (
                        "special_attributes" if field == "rune_colors" else field
                    )
                    old_value = updated.get(target_field)
                    updated[target_field] = value
                    field_changes.append(
                        {"entity": "equipment", "asset_slot": slot, "field": target_field, "before": old_value, "after": value}
                    )
                    change_lines.append(
                        f"{slot} {target_field}：{old_value if old_value not in (None, '') else '未记录'} → {value}"
                    )
                if parsed.get("primary_attributes"):
                    old_primary = str(updated.get("primary_stats") or "")
                    additions = [part for part in parsed["primary_attributes"].split("、") if part and part not in old_primary]
                    updated["primary_stats"] = "、".join(filter(None, (old_primary, *additions)))
                if parsed.get("item_name") and not str(parsed.get("item_name")).startswith("级"):
                    # A generated name such as "项链" must never replace the confirmed name during PATCH.
                    if str(parsed.get("item_name")) not in {slot, f"{slot}（实时更新）"} and parsed.get("item_level"):
                        updated["item_name"] = parsed["item_name"]
                updated["notes"] = (str(updated.get("notes") or "") + f"；AI对话补充：{parsed['raw_text']}").strip("；")
                equipment = [updated if item.get("slot") == slot else item for item in equipment]
                sections["equipment"] = equipment
                target_before = f"{slot}：{existing.get('item_name') or '当前装备'}"
                target_after = f"{slot}：保留原装备并补充{len(equipment_updates)}个字段"
                before_parts.append(target_before)
                after_parts.append(target_after)
            else:
                effective_replace = operation == "REPLACE_EQUIPMENT" or mode == "REPLACE" or existing is not None
                if existing is not None and effective_replace:
                    retired_asset = copy.deepcopy(existing)
                    equipment = [item for item in equipment if item.get("slot") != slot]
                    target_before = f"{slot}：{existing.get('item_name') or '旧装备'}｜{existing.get('primary_stats') or '属性未填'}"
                elif operation == "REPLACE_EQUIPMENT" or mode == "REPLACE":
                    warnings.append("当前快照没有该部位旧装备，将按新增保存")
                equipment_updates = dict(parsed.get("equipment_updates") or {})
                new_item = {
                    "slot": slot,
                    "item_name": parsed.get("item_name") or f"{slot}（实时更新）",
                    "primary_stats": parsed.get("primary_attributes") or "",
                    "special_effects": parsed.get("special_effects") or "",
                    "set_effect": parsed.get("set_effect") or "",
                    "gem_summary": parsed.get("gem_summary") or "",
                    "repair_summary": "",
                    "acquisition_cost_yuan": cny_amount,
                    "estimated_value_yuan": None,
                    "notes": f"AI对话/实时更新来源：{parsed['raw_text']}",
                }
                for field, value in equipment_updates.items():
                    target_field = "repair_summary" if field == "durability" else (
                        "special_attributes" if field == "rune_colors" else field
                    )
                    new_item[target_field] = value
                    field_changes.append(
                        {
                            "entity": "equipment", "asset_slot": slot,
                            "field": target_field,
                            "before": existing.get(target_field) if existing else None,
                            "after": value,
                        }
                    )
                equipment.append(new_item)
                sections["equipment"] = equipment
                target_after = f"{slot}：{new_item['item_name']}｜{new_item['primary_stats'] or '属性见结构化字段'}"
                change_lines.append(("更换" if effective_replace else "新增") + f"装备：{target_after}")
                before_parts.append(target_before or f"{slot}=未记录")
                after_parts.append(target_after)
                operation = "REPLACE_EQUIPMENT" if effective_replace else "ADD_EQUIPMENT"

        elif handles_pet:
            pets = copy.deepcopy(latest.get("pets") or [])
            mode = str(parsed.get("update_mode") or "").upper()
            pet_name_hint = str(parsed.get("pet_name") or "").strip()
            matching_indexes = [
                index for index, item in enumerate(pets)
                if pet_name_hint and pet_name_hint in str(item.get("pet_name") or "")
            ]
            if parsed.get("pet_updates", {}).get("pet_role") == "主宠":
                main_indexes = [
                    index for index, item in enumerate(pets)
                    if "主宠" in str(item.get("purpose") or "") or "主宠" in str(item.get("notes") or "")
                ]
                if main_indexes:
                    matching_indexes = main_indexes
            if operation == "PATCH_PET" or (operation in {"CORRECTION", "COMPOSITE_UPDATE"} and mode == "PATCH"):
                if target_key:
                    matching_indexes = [int(target_key)]
                if len(matching_indexes) != 1:
                    if len(pets) == 1:
                        matching_indexes = [0]
                    else:
                        raise ValidationError("无法唯一确定要补充的宝宝，请人工选择宝宝")
                index = matching_indexes[0]
                old_pet = copy.deepcopy(pets[index])
                updated_pet = copy.deepcopy(old_pet)
                asset_patch_origin_keys.append(
                    f"account:{int(account['account_id'])}:pet:{old_pet.get('sort_order') if old_pet.get('sort_order') is not None else index}"
                )
                pet_updates = dict(parsed.get("pet_updates") or {})
                pet_updates.pop("pet_role", None)
                if not pet_updates:
                    raise ValidationError("没有识别到需要补充的宝宝字段或明确数值")
                for field, value in pet_updates.items():
                    target_field = field
                    if field in {"dodge_qualification", "pet_equipment_summary", "pet_set_summary"}:
                        target_field = "attribute_summary"
                        old_value = updated_pet.get(target_field)
                        label = {
                            "dodge_qualification": "躲闪资质",
                            "pet_equipment_summary": "宠物装备",
                            "pet_set_summary": "宠物套装",
                        }[field]
                        updated_pet[target_field] = (str(old_value or "") + f"；{label}={value}").strip("；")
                    else:
                        old_value = updated_pet.get(field)
                        updated_pet[field] = value
                    field_changes.append(
                        {"entity": "pet", "pet_name": old_pet.get("pet_name"), "field": field, "before": old_value, "after": value}
                    )
                    change_lines.append(
                        f"宝宝{old_pet.get('pet_name')} {field}：{old_value if old_value not in (None, '') else '未记录'} → {value}"
                    )
                updated_pet["notes"] = (str(updated_pet.get("notes") or "") + f"；AI对话补充：{parsed['raw_text']}").strip("；")
                pets[index] = updated_pet
                sections["pets"] = pets
                target_before = f"宝宝：{old_pet.get('pet_name')}"
                target_after = f"宝宝：保留原宝宝并补充{len(pet_updates)}个字段"
                before_parts.append(target_before)
                after_parts.append(target_after)
            else:
                if target_key:
                    target_index = int(target_key)
                elif len(matching_indexes) == 1:
                    target_index = matching_indexes[0]
                elif len(pets) == 1:
                    target_index = 0
                else:
                    main_indexes = [
                        index for index, item in enumerate(pets)
                        if "主宠" in str(item.get("purpose") or "") or "主宠" in str(item.get("notes") or "")
                    ]
                    if len(main_indexes) == 1:
                        target_index = main_indexes[0]
                    elif mode == "REPLACE" or operation == "REPLACE_PET":
                        raise ValidationError("更换宝宝时必须人工选择要替换的旧宝宝")
                    else:
                        target_index = -1
                if target_index >= 0:
                    try:
                        old_pet = pets.pop(target_index)
                        retired_asset = copy.deepcopy(old_pet)
                    except (ValueError, IndexError) as exc:
                        raise ValidationError("要替换的旧宝宝不存在，请重新选择") from exc
                    target_before = f"{old_pet.get('pet_name')}｜{old_pet.get('skills_summary') or '技能未填'}"
                pet_updates = dict(parsed.get("pet_updates") or {})
                pet_role = pet_updates.pop("pet_role", "")
                new_pet = {
                    "pet_name": parsed.get("pet_name") or "新宝宝（名称待补）",
                    "pet_type": parsed.get("pet_type") or "",
                    "qualification_summary": parsed.get("qualification_summary") or "",
                    "skills_summary": parsed.get("skills_summary") or "",
                    "attribute_summary": "",
                    "purpose": pet_updates.get("purpose") or pet_role or parsed.get("pet_type") or "",
                    "acquisition_cost_yuan": cny_amount,
                    "estimated_value_yuan": None,
                    "notes": f"AI对话/实时更新来源：{parsed['raw_text']}",
                }
                for field, value in pet_updates.items():
                    if field in {"dodge_qualification", "pet_equipment_summary", "pet_set_summary"}:
                        label = {
                            "dodge_qualification": "躲闪资质",
                            "pet_equipment_summary": "宠物装备",
                            "pet_set_summary": "宠物套装",
                        }[field]
                        new_pet["attribute_summary"] = (
                            str(new_pet.get("attribute_summary") or "") + f"；{label}={value}"
                        ).strip("；")
                    else:
                        new_pet[field] = value
                pets.append(new_pet)
                old_pet_for_diff = old_pet if target_index >= 0 else {}
                changed_pet_fields = {"pet_name", *pet_updates.keys()}
                for field in sorted(changed_pet_fields):
                    after_value = new_pet.get(field)
                    before_value = old_pet_for_diff.get(field)
                    if before_value != after_value:
                        field_changes.append(
                            {
                                "entity": "pet", "pet_name": new_pet.get("pet_name"),
                                "field": field, "before": before_value, "after": after_value,
                            }
                        )
                sections["pets"] = pets
                target_after = f"{new_pet['pet_name']}｜成长{new_pet.get('growth') if new_pet.get('growth') is not None else '未填'}｜{new_pet.get('skill_count') if new_pet.get('skill_count') is not None else '未填'}技能"
                change_lines.append(("更换" if target_index >= 0 else "新增") + f"宝宝：{target_after}")
                before_parts.append(target_before or "宝宝=未记录")
                after_parts.append(target_after)
                operation = "REPLACE_PET" if target_index >= 0 else "ADD_PET"

        elif operation in {"ADD_EQUIPMENT", "REPLACE_EQUIPMENT"}:
            # Kept only for defensive compatibility; all normal equipment paths
            # are handled above.
            raise ValidationError("没有识别装备数据")

        elif operation in {"ADD_PET", "REPLACE_PET"}:
            raise ValidationError("没有识别宝宝数据")

        if operation in {"SELL_ITEM", "REMOVE_EQUIPMENT"}:
            if parsed.get("item_kind") == "EQUIPMENT":
                equipment = copy.deepcopy(latest.get("equipment") or [])
                slot = parsed.get("item_slot")
                old = next((item for item in equipment if item.get("slot") == slot), None)
                if old is None:
                    raise ValidationError("当前快照没有识别到要出售的装备，请检查部位")
                equipment = [item for item in equipment if item.get("slot") != slot]
                retired_asset = copy.deepcopy(old)
                sections["equipment"] = equipment
                target_before = f"{slot}：{old.get('item_name') or '旧装备'}"
                target_after = f"已移出当前装备：{slot}"
            elif parsed.get("item_kind") == "PET" and operation == "SELL_ITEM":
                pets = copy.deepcopy(latest.get("pets") or [])
                if not target_key:
                    if len(pets) == 1:
                        target_key = "0"
                    else:
                        raise ValidationError("出售宝宝时必须人工选择要出售的旧宝宝")
                try:
                    old_pet = pets.pop(int(target_key))
                except (ValueError, IndexError) as exc:
                    raise ValidationError("要出售的旧宝宝不存在") from exc
                sections["pets"] = pets
                retired_asset = copy.deepcopy(old_pet)
                target_before = f"宝宝：{old_pet.get('pet_name')}"
                target_after = "已移出当前宝宝列表"
            else:
                raise ValidationError("出售操作必须识别出装备或宝宝")
            action_label = "出售" if operation == "SELL_ITEM" else "拆下"
            change_lines.append(f"{action_label}：{target_before}；{target_after}")

        elif operation in {"MODIFY_ATTRIBUTE", "CORRECTION"} and not sections:
            if (
                (parsed.get("cultivation_field") or target_key in set(CULTIVATION_FIELDS.values()))
                and parsed.get("cultivation_value") is not None
            ):
                cultivation = copy.deepcopy(latest.get("cultivation") or {})
                field = parsed.get("cultivation_field") or target_key
                old_value = cultivation.get(field)
                cultivation[field] = int(parsed["cultivation_value"])
                sections["cultivation"] = cultivation
                target_before = f"{field}={old_value if old_value is not None else '未填'}"
                target_after = f"{field}={parsed['cultivation_value']}"
                change_lines.append(f"修炼：{target_before} → {target_after}")
            else:
                raise ValidationError("没有识别要修改的具体属性或修炼，请补充“提升到多少”")

        # Only a confirmed wear/remove/replace event changes the observed
        # character panel.  PATCH and correction operations describe the same
        # physical item, so they must never add or subtract its contribution.
        physical_equipment_change = (
            "equipment" in sections
            and parsed.get("item_kind") == "EQUIPMENT"
            and operation in {
                "ADD_EQUIPMENT", "REPLACE_EQUIPMENT", "SELL_ITEM", "REMOVE_EQUIPMENT"
            }
        )
        if physical_equipment_change:
            character = copy.deepcopy(latest.get("character") or {})
            projection = self.equipment_effect_calculator.apply_panel_projection(
                character,
                list(latest.get("equipment") or []),
                list(sections.get("equipment") or []),
                account=account,
            )
            projection_changes = list(projection.get("field_changes") or [])
            if projection_changes:
                sections["character"] = projection["character"]
                field_changes.extend(projection_changes)
                delta_text = format_contributions(projection.get("deltas") or {})
                change_lines.append(f"装备公式同步人物面板：{delta_text}")
            warnings.extend(
                warning
                for item_result in (
                    projection.get("current_loadout", {}).get("items", [])
                    + projection.get("target_loadout", {}).get("items", [])
                )
                for warning in item_result.get("warnings", [])
            )

        if before_parts:
            target_before = "；".join(before_parts)
        if after_parts:
            target_after = "；".join(after_parts)
        if not sections:
            raise ValidationError("没有生成可确认的字段变化")

        resources = copy.deepcopy(latest.get("resources") or {})
        if game_coin_wan is not None and operation != "MODIFY_ATTRIBUTE":
            old_coin = resources.get("game_coin_wan")
            if old_coin is None:
                warnings.append("当前游戏币资源未填写，本次不自动推算余额")
            elif operation == "SELL_ITEM":
                resources["game_coin_wan"] = float(old_coin) + game_coin_wan
                sections["resources"] = resources
                change_lines.append(f"游戏币：{old_coin}万 → {resources['game_coin_wan']}万")
            elif float(old_coin) >= game_coin_wan:
                resources["game_coin_wan"] = float(old_coin) - game_coin_wan
                sections["resources"] = resources
                change_lines.append(f"游戏币：{old_coin}万 → {resources['game_coin_wan']}万")
            else:
                warnings.append("账号记录的游戏币不足以扣减，本次保留原余额并等待人工核对")

        return {
            "account": account,
            "parsed": parsed,
            "operation_type": operation,
            "operation_label": OPERATION_LABELS[operation],
            "before_snapshot_id": int(latest["snapshot_id"]),
            "before_version_no": int(latest["version_no"]),
            "sections": sections,
            "change_lines": change_lines,
            "target_before": target_before,
            "target_after": target_after,
            "warnings": list(dict.fromkeys(warnings)),
            "game_coin_wan": game_coin_wan,
            "cny_amount": cny_amount,
            "exchange_rate_id": int(rate["exchange_rate_id"]),
            "price_display": (
                format_dual_price(
                    game_coin_wan, cny_amount, input_currency=parsed.get("input_currency", "GAME_COIN_WAN")
                )
                if game_coin_wan is not None else "未填写"
            ),
            "retired_asset": retired_asset,
            "field_changes": field_changes,
            "event_type": "CORRECTED" if parsed.get("is_correction") else "UPDATED",
            "asset_patch_origin_keys": asset_patch_origin_keys,
            "equipment_panel_projection": (
                projection if physical_equipment_change else None
            ),
        }

    def list_targets(self, account_id: int, operation_type: str) -> list[tuple[str, str]]:
        latest = self.account_repository.get_latest_snapshot(int(account_id))
        if latest is None:
            return []
        if operation_type in {"REPLACE_PET", "PATCH_PET", "SELL_ITEM", "CORRECTION"}:
            return [
                (str(index), f"宝宝：{item.get('pet_name') or f'第{index + 1}只'}")
                for index, item in enumerate(latest.get("pets") or [])
            ]
        return []

    def confirm(
        self, preview: Mapping[str, Any], *, source: str = "用户实时文字更新",
        source_type: str = "REALTIME", conversation_id: str = "", session_id: str = "",
        event_type: str | None = None,
    ) -> dict[str, Any]:
        account = preview["account"]
        account_id = int(account["account_id"])
        latest = self.account_repository.get_latest_snapshot(account_id)
        if latest is None or int(latest["snapshot_id"]) != int(preview["before_snapshot_id"]):
            raise ValidationError("账号在预览后已产生新快照，请重新解析并确认，防止覆盖新数据")
        parsed = preview["parsed"]
        raw_text = str(parsed["raw_text"])
        operation = str(preview["operation_type"])
        normalized_source_type = str(source_type or "REALTIME").upper()
        source_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        snapshot = self.account_repository.save_sections_snapshot(
            account_id,
            preview["sections"],
            snapshot_note=(
                f"AI对话纠错（用户确认）：{raw_text}" if parsed.get("is_correction")
                else f"实时更新（用户确认）：{raw_text}"
            ),
            source_links=[
                {
                    "source_file_name": "AI对话",
                    "source_file_path": f"user-chat://{conversation_id or 'local'}/{session_id or 'session'}",
                    "source_file_type": normalized_source_type,
                    "source_file_hash": source_hash,
                    "parsed_content_types": ",".join(sorted(preview.get("sections") or {})),
                }
            ] if normalized_source_type == "USER_CHAT" else None,
            source_type="REALTIME",
            source_priority=90,
            confirmation_status="CONFIRMED",
            asset_patch_origin_keys=preview.get("asset_patch_origin_keys") or (),
            asset_event_type=(
                "SOLD" if operation == "SELL_ITEM"
                else ("CORRECTED" if parsed.get("is_correction") else "STATE_CONFIRMED")
            ),
        )
        is_purchase = operation in {
            "ADD_EQUIPMENT", "REPLACE_EQUIPMENT", "ADD_PET", "REPLACE_PET"
        } and (
            preview.get("game_coin_wan") is not None
            or bool(re.search(r"买了|买入|购买|购入|入手|花费", raw_text))
        )
        item_name = parsed.get("item_name") or parsed.get("pet_name") or "账号状态更新"
        category = "EQUIPMENT" if parsed.get("item_kind") == "EQUIPMENT" else (
            "PET" if parsed.get("item_kind") == "PET" else "CULTIVATION"
        )
        investment_id = None
        if is_purchase or operation == "SELL_ITEM":
            investment_id = self.account_repository.add_investment({
                "group_id": int(account["group_id"]),
                "account_id": account_id,
                "investment_date": parsed.get("observed_date") or date.today().isoformat(),
                "category": category,
                "target_name": item_name,
                "description": preview["operation_label"],
                "cash_cost_yuan": preview.get("cny_amount") if is_purchase else 0,
                "game_coin_cost_wan": preview.get("game_coin_wan") if is_purchase else 0,
                "resource_source": "实时更新购买" if is_purchase else (
                    "出售回收" if operation == "SELL_ITEM" else "日常成长"
                ),
                "status": "COMPLETED",
                "before_state": preview.get("target_before") or "",
                "after_state": preview.get("target_after") or "",
                "notes": parsed["raw_text"] + (
                    f"；出售获得{preview['price_display']}" if operation == "SELL_ITEM" else ""
                ),
            })

        market_observation_id = None
        price_record_id = None
        if is_purchase and preview.get("game_coin_wan") is not None:
            server_name = self.account_repository.get_group(int(account["group_id"]))["server_name"]
            attribute_spec = parsed.get("primary_attributes") or (
                f"成长{parsed.get('growth') or '未填'}、{parsed.get('skill_count') or '未填'}技能"
            )
            market_observation_id = self.analysis_repository.add_market_observation(
                {
                    "item_kind": parsed.get("item_kind"),
                    "item_type": "装备" if parsed.get("item_kind") == "EQUIPMENT" else (parsed.get("pet_type") or "宝宝"),
                    "standard_name": item_name,
                    "attribute_spec": attribute_spec,
                    "item_level": parsed.get("item_level") or parsed.get("pet_level"),
                    "sect_requirement": account.get("sect") or "",
                    "primary_attributes": parsed.get("primary_attributes") or "",
                    "special_effects": parsed.get("special_effects") or "",
                    "set_effect": parsed.get("set_effect") or "",
                    "gem_summary": parsed.get("gem_summary") or "",
                    "growth": parsed.get("growth"),
                    "qualification_summary": parsed.get("qualification_summary") or "",
                    "skill_count": parsed.get("skill_count"),
                    "skill_combo": parsed.get("skills_summary") or "",
                    "pet_equipment": "",
                    "price_amount": parsed.get("price_amount"),
                    "input_currency": parsed.get("input_currency"),
                    "exchange_rate_id": preview.get("exchange_rate_id"),
                    "server_name": server_name,
                    "observed_at": parsed.get("observed_date"),
                    "source": "实时更新购买",
                    "credibility_grade": "A",
                    "user_note": f"account_id:{account_id} snapshot_id:{snapshot['snapshot_id']}",
                    "raw_text": parsed["raw_text"],
                }
            )
            price_record_id = self.analysis_repository.add_price_record(
                {
                    "item_type": "装备" if category == "EQUIPMENT" else "宝宝",
                    "standard_name": item_name,
                    "attribute_spec": attribute_spec,
                    "server_name": server_name or "未填写服务器",
                    "price_amount": parsed.get("price_amount"),
                    "currency": parsed.get("input_currency"),
                    "quantity": 1,
                    "price_unit": "件" if category == "EQUIPMENT" else "只",
                    "observed_date": parsed.get("observed_date"),
                    "source": "实时更新购买",
                    "credibility_grade": "A",
                    "user_note": f"account_id:{account_id} snapshot_id:{snapshot['snapshot_id']}",
                    "raw_text": parsed["raw_text"],
                    "exchange_rate_id": preview.get("exchange_rate_id"),
                }
            )

        summary = f"更新完成：snapshot_id:{snapshot['snapshot_id']}"
        if investment_id is not None:
            summary += f"；投资记录investment_id:{investment_id}"
        result = {
            "snapshot_id": int(snapshot["snapshot_id"]),
            "version_no": int(snapshot["version_no"]),
            "investment_id": investment_id,
            "market_observation_id": market_observation_id,
            "price_record_id": price_record_id,
            "summary": summary,
            "change_lines": list(preview["change_lines"]),
            "source_type": normalized_source_type,
            "field_changes": list(preview.get("field_changes") or []),
        }
        if self.asset_flow_service is not None:
            result["asset_transition"] = self.asset_flow_service.record_realtime_transition(
                preview, result
            )
        related_asset_ids: list[str] = []
        for key in ("asset_ids", "created_asset_ids", "replaced_asset_ids"):
            related_asset_ids.extend(
                str(value) for value in (snapshot.get("v1_architecture") or {}).get(key, [])
            )
        related_asset_ids.extend(
            str(value) for value in ((result.get("asset_transition") or {}).get("team_asset_ids") or [])
        )
        audit_operation = operation if operation in {
            "ADD_EQUIPMENT", "REPLACE_EQUIPMENT", "ADD_PET", "REPLACE_PET",
            "SELL_ITEM", "MODIFY_ATTRIBUTE"
        } else "MODIFY_ATTRIBUTE"
        update_id = self.account_repository.add_realtime_update_record(
            {
                "group_id": int(account["group_id"]),
                "account_id": account_id,
                "operation_type": audit_operation,
                "item_kind": parsed.get("item_kind") or "ATTRIBUTE",
                "raw_text": parsed["raw_text"],
                "before_snapshot_id": preview["before_snapshot_id"],
                "after_snapshot_id": snapshot["snapshot_id"],
                "preview": {
                    "change_lines": preview["change_lines"],
                    "warnings": preview["warnings"],
                    "price_display": preview["price_display"],
                },
                "confirmed_changes": preview["sections"],
                "source": source,
                "source_type": normalized_source_type,
                "conversation_id": conversation_id,
                "session_id": session_id,
                "field_changes": preview.get("field_changes") or [],
                "related_asset_ids": list(dict.fromkeys(related_asset_ids)),
                "event_type": event_type or preview.get("event_type") or "UPDATED",
                "investment_id": investment_id,
                "market_observation_id": market_observation_id,
                "price_record_id": price_record_id,
                "result_summary": summary,
            }
        )
        result["realtime_update_id"] = update_id
        result["related_asset_ids"] = list(dict.fromkeys(related_asset_ids))
        return result

    @staticmethod
    def _backup_database(source_path: Path, target_path: Path) -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(str(source_path))
        target = sqlite3.connect(str(target_path))
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()

    @staticmethod
    def _restore_database(backup_path: Path, target_path: Path) -> None:
        source = sqlite3.connect(str(backup_path))
        target = sqlite3.connect(str(target_path))
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()

    def confirm_user_chat(
        self, preview: Mapping[str, Any], *, conversation_id: str, session_id: str,
        failure_injector=None,
    ) -> dict[str, Any]:
        """Recoverable cross-database orchestration for a confirmed chat fact.

        The existing snapshot/current/asset services still perform all business
        writes.  This wrapper only creates durable backups and an outbox so a
        failure in the analysis/runtime database cannot leave half a migration.
        """
        account = preview["account"]
        outbox_id = uuid.uuid4().hex
        main_path = Path(self.account_repository.database_path).resolve()
        database_paths: dict[str, Path] = {
            "accounts": main_path,
            "analysis": Path(self.analysis_repository.database_path).resolve(),
        }
        runtime_repository = getattr(self.asset_flow_service, "runtime_repository", None)
        if runtime_repository is not None:
            database_paths["runtime"] = Path(runtime_repository.database_path).resolve()
        backup_root = main_path.parent / "recovery" / "chat_fact_update" / outbox_id
        manifest = {
            name: {
                "database": str(path),
                "backup": str(backup_root / f"{name}.sqlite3"),
            }
            for name, path in database_paths.items()
        }
        self.account_repository.create_chat_fact_outbox(
            {
                "outbox_id": outbox_id,
                "group_id": int(account["group_id"]),
                "account_id": int(account["account_id"]),
                "conversation_id": conversation_id,
                "session_id": session_id,
                "raw_text": preview["parsed"]["raw_text"],
                "preview": {
                    "before_snapshot_id": preview["before_snapshot_id"],
                    "operation_type": preview["operation_type"],
                    "field_changes": preview.get("field_changes") or [],
                },
                "backup_manifest": manifest,
            }
        )
        try:
            for name, paths in manifest.items():
                self._backup_database(Path(paths["database"]), Path(paths["backup"]))
                if failure_injector:
                    failure_injector(f"backup:{name}")
            self.account_repository.update_chat_fact_outbox(
                outbox_id, backup_manifest=manifest
            )
            result = self.confirm(
                preview,
                source="AI对话（用户确认）",
                source_type="USER_CHAT",
                conversation_id=conversation_id,
                session_id=session_id,
                event_type="CORRECTED" if preview.get("event_type") == "CORRECTED" else "UPDATED",
            )
            if failure_injector:
                failure_injector("after_confirm")
            self.account_repository.update_chat_fact_outbox(
                outbox_id, status="COMMITTED", result=result
            )
            result["outbox_id"] = outbox_id
            return result
        except Exception as exc:
            restore_errors: list[str] = []
            for paths in reversed(list(manifest.values())):
                try:
                    self._restore_database(Path(paths["backup"]), Path(paths["database"]))
                except Exception as restore_exc:  # pragma: no cover - OS/storage failure
                    restore_errors.append(str(restore_exc))
            if not restore_errors:
                try:
                    self.account_repository.update_chat_fact_outbox(
                        outbox_id, status="ROLLED_BACK", error_text=str(exc)
                    )
                except Exception:
                    pass
            else:
                try:
                    self.account_repository.update_chat_fact_outbox(
                        outbox_id,
                        status="RECOVERY_REQUIRED",
                        error_text=f"{exc}；恢复失败：{'；'.join(restore_errors)}",
                    )
                except Exception:
                    pass
            raise ValidationError(
                "事实更新未完成，所有数据库已回滚。" if not restore_errors
                else "事实更新失败且自动恢复未完全成功，请停止写入并检查恢复记录。"
            ) from exc

    def recover_pending_user_chat_updates(self) -> list[dict[str, Any]]:
        """Roll back interrupted chat updates from their durable backup manifest."""
        recovered: list[dict[str, Any]] = []
        for row in self.account_repository.list_pending_chat_fact_outbox():
            try:
                manifest = json.loads(row.get("backup_manifest_json") or "{}")
            except json.JSONDecodeError:
                manifest = {}
            errors: list[str] = []
            restored = 0
            for paths in reversed(list(manifest.values())):
                backup = Path(paths.get("backup") or "")
                database = Path(paths.get("database") or "")
                if not backup.is_file() or not database:
                    continue
                try:
                    self._restore_database(backup, database)
                    restored += 1
                except Exception as exc:  # pragma: no cover - disk/runtime failure
                    errors.append(str(exc))
            status = "ROLLED_BACK" if not errors else "RECOVERY_REQUIRED"
            try:
                self.account_repository.update_chat_fact_outbox(
                    str(row["outbox_id"]), status=status,
                    error_text=("启动时恢复中断更新" if not errors else "；".join(errors)),
                )
            except Exception as exc:  # pragma: no cover
                errors.append(str(exc))
                status = "RECOVERY_REQUIRED"
            recovered.append(
                {"outbox_id": row["outbox_id"], "status": status, "restored_databases": restored, "errors": errors}
            )
        return recovered


def format_realtime_preview(preview: Mapping[str, Any]) -> str:
    account = preview["account"]
    lines = [
        "【变更预览——尚未写入】",
        f"账号：{account['slot_no']}号·{account['character_name']}·{account.get('sect') or '门派未填'}",
        f"当前快照：snapshot_id:{preview['before_snapshot_id']} / V{preview['before_version_no']}",
        f"操作：{preview['operation_label']}",
        f"价格：{preview['price_display']}",
        "",
        "【确认后将发生】",
    ]
    lines.extend(f"- {line}" for line in preview["change_lines"])
    lines.extend(("", "【安全说明】", "- 旧快照不会修改；确认后生成新snapshot_id。", "- 同时保存原始文字和用户确认记录。"))
    if preview["warnings"]:
        lines.extend(("", "【需要人工注意】"))
        lines.extend(f"- {warning}" for warning in preview["warnings"])
    return "\n".join(lines)
