from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Mapping, Sequence

from .formula_database import FormulaRepository


NUMBER = int | float


STAT_META: dict[str, tuple[str, str]] = {
    "hit": ("命中", "hit"),
    "damage": ("伤害", "damage"),
    "defense": ("防御", "defense"),
    "hp": ("气血", "hp"),
    "mp": ("魔法", "mp"),
    "spirit": ("灵力", "spirit"),
    "speed": ("速度", "speed"),
    "spell_damage": ("法伤", "spell_damage"),
    "spell_defense": ("法防", "spell_defense"),
    "healing": ("治疗能力", "healing"),
    "fixed_damage": ("固定伤害", "fixed_damage"),
    "strength": ("力量", "strength"),
    "magic": ("魔力", "magic"),
    "constitution": ("体质", "constitution"),
    "endurance": ("耐力", "endurance"),
    "agility": ("敏捷", "agility"),
    "dodge": ("躲避力", "dodge"),
    "fire_absorption": ("火系法术吸收率", "fire_absorption"),
    "thunder_absorption": ("雷系法术吸收率", "thunder_absorption"),
    "water_absorption": ("水系法术吸收率", "water_absorption"),
    "earth_absorption": ("土系法术吸收率", "earth_absorption"),
    "physical_crit": ("物理暴击等级", "physical_crit"),
    "spell_crit": ("法术暴击等级", "spell_crit"),
    "seal": ("封印命中等级", "seal"),
    "rage": ("狂暴等级", "rage"),
    "pierce": ("穿刺等级", "pierce"),
    "hp_recovery": ("气血恢复效果", "hp_recovery"),
    "seal_resistance": ("抵抗封印等级", "seal_resistance"),
    "block": ("格挡值", "block"),
    "spell_damage_result": ("法术伤害结果", "spell_damage_result"),
    "anti_physical_crit": ("抗物理暴击等级", "anti_physical_crit"),
    "anti_spell_crit": ("抗法术暴击等级", "anti_spell_crit"),
}


EQUIPMENT_NUMERIC_FIELDS: dict[str, tuple[str, ...]] = {
    "hit": ("hit", "hit_stat"),
    "damage": ("damage_stat", "bonus_damage_stat"),
    "defense": ("defense_stat",),
    "hp": ("hp_stat",),
    "mp": ("mp_stat",),
    "spirit": ("spirit_stat",),
    "speed": ("speed_stat",),
    "spell_damage": ("spell_damage_stat", "bonus_spell_damage_stat"),
    "spell_defense": ("spell_defense_stat",),
    "healing": ("healing_stat",),
    "fixed_damage": ("fixed_damage_stat", "bonus_fixed_damage_stat"),
    "strength": ("strength_stat",),
    "magic": ("magic_stat",),
    "constitution": ("constitution_stat",),
    "endurance": ("endurance_stat",),
    "agility": ("agility_stat",),
    "dodge": ("dodge_stat",),
    "fire_absorption": ("fire_absorption_stat",),
    "thunder_absorption": ("thunder_absorption_stat",),
    "water_absorption": ("water_absorption_stat",),
    "earth_absorption": ("earth_absorption_stat",),
    "physical_crit": ("physical_crit_stat",),
    "spell_crit": ("spell_crit_stat",),
    "seal": ("seal_stat", "seal_hit_stat"),
    "rage": ("rage_stat",),
    "pierce": ("pierce_stat",),
    "hp_recovery": ("hp_recovery_stat",),
    "seal_resistance": ("seal_resistance_stat",),
    "block": ("block_stat",),
    "spell_damage_result": ("spell_damage_result_stat",),
    "anti_physical_crit": ("anti_physical_crit_stat",),
    "anti_spell_crit": ("anti_spell_crit_stat",),
}


GEM_RULES: dict[str, dict[str, Any]] = {
    "红玛瑙": {"stat": "hit", "per_level": 25.0, "formula_name": "红玛瑙命中提升"},
    "太阳石": {"stat": "damage", "per_level": 8.0, "formula_name": "太阳石伤害提升"},
    "舍利子": {"stat": "spirit", "per_level": 6.0, "formula_name": "舍利子灵力提升"},
    "月亮石": {"stat": "defense", "per_level": 12.0, "formula_name": "月亮石防御提升"},
    "光芒石": {"stat": "hp", "per_level": 40.0, "formula_name": "光芒石气血提升"},
    "黑宝石": {"stat": "speed", "per_level": 8.0, "formula_name": "黑宝石速度提升"},
    "神秘石": {"stat": "dodge", "per_level": 20.0, "formula_name": "神秘石躲避提升"},
    "翡翠石": {"stat": "spell_defense", "per_level": 12.0, "formula_name": "翡翠石法防提升"},
    "红宝石": {"stat": "fire_absorption", "per_level": 4.0, "formula_name": "红宝石火系吸收率提升"},
    "黄宝石": {"stat": "thunder_absorption", "per_level": 4.0, "formula_name": "黄宝石雷系吸收率提升"},
    "蓝宝石": {"stat": "water_absorption", "per_level": 4.0, "formula_name": "蓝宝石水系吸收率提升"},
    "绿宝石": {"stat": "earth_absorption", "per_level": 4.0, "formula_name": "绿宝石土系吸收率提升"},
}


STAR_STONE_RULES: dict[str, float] = {
    "fixed_damage": 4.0, "damage": 4.0, "speed": 3.0, "spell_damage": 4.0,
    "rage": 3.0, "physical_crit": 4.0, "spell_crit": 4.0, "seal": 4.0,
    "pierce": 4.0, "healing": 3.0, "defense": 8.0, "hp": 28.0,
    "spell_defense": 8.0, "seal_resistance": 8.0, "block": 8.0,
    "hp_recovery": 4.0, "spell_damage_result": 3.0,
    "anti_physical_crit": 8.0, "anti_spell_crit": 8.0,
}


RUNE_COMBINATION_RULES: dict[str, dict[str, str]] = {
    "行云流水": {"sect": "普陀山", "effect": "五行法术对NPC伤害"},
    "天雷地火": {"sect": "天宫", "effect": "天雷斩/雷霆万钧对NPC伤害"},
    "凤舞九天": {"sect": "女儿村", "effect": "暗器对NPC伤害"},
    "索命无常": {"sect": "阴曹地府", "effect": "阎罗令对NPC伤害"},
    "石破天惊": {"sect": "方寸山", "effect": "落雷符对NPC伤害"},
    "福泽天下": {"sect": "化生寺", "effect": "唧唧歪歪对NPC伤害"},
    "网罗乾坤": {"sect": "盘丝岭", "effect": "天罗地网对NPC伤害"},
}


_CHINESE_STAT_KEYS = {
    "命中": "hit", "伤害": "damage", "防御": "defense", "气血": "hp",
    "魔法": "mp", "灵力": "spirit", "速度": "speed", "法伤": "spell_damage",
    "法术伤害": "spell_damage", "法防": "spell_defense", "法术防御": "spell_defense",
    "治疗能力": "healing", "固定伤害": "fixed_damage", "力量": "strength",
    "魔力": "magic", "体质": "constitution", "耐力": "endurance", "敏捷": "agility",
    "躲避力": "dodge", "物理暴击等级": "physical_crit",
    "法术暴击等级": "spell_crit", "封印命中等级": "seal",
    "狂暴等级": "rage", "穿刺等级": "pierce", "格挡值": "block",
    "抵抗封印等级": "seal_resistance", "气血恢复效果": "hp_recovery",
}


def _explicit_stat_values(text: str) -> dict[str, float]:
    """Read visible equipment numbers such as ``防御115`` or ``防御+115``.

    This parser is deliberately limited to known stat labels.  It is used for
    the free-text editor, where older snapshots may not have populated the
    corresponding structured numeric column.
    """
    result: dict[str, float] = {}
    ordered_tokens = sorted(_CHINESE_STAT_KEYS, key=len, reverse=True)
    token_pattern = "|".join(re.escape(token) for token in ordered_tokens)
    for match in re.finditer(
        rf"(?P<name>{token_pattern})\s*(?:[:：=]|[+＋])?\s*(?P<value>-?\d+(?:\.\d+)?)",
        str(text or ""),
    ):
        stat = _CHINESE_STAT_KEYS[match.group("name")]
        # The same label can occur in a base line and later in a rune note.
        # Keep the first visible equipment value here; explicit rune bonuses
        # are handled separately below.
        result.setdefault(stat, float(match.group("value")))
    return result


def _recorded_values_include_gems(item: Mapping[str, Any], gem_type: str) -> bool:
    """Return whether structured numbers are already the in-game final value.

    Imported screenshots normally contain final equipment numbers and repeat
    the embedded gem in ``primary_stats``.  Ad-hoc calculation inputs (for
    example base defense 115 + five Moon Stones) normally have no such full
    display text and are treated as base values.  Callers may always override
    the inference with ``numeric_basis`` or ``attribute_values_include_gem``.
    """
    explicit = item.get("attribute_values_include_gem")
    if explicit is not None:
        return bool(explicit)
    basis = str(item.get("numeric_basis") or "").strip().upper()
    if basis in {"FINAL", "FINAL_DISPLAY", "INCLUDES_GEM", "INCLUDES_ENHANCEMENT"}:
        return True
    if basis in {"BASE", "BASE_VALUE", "EXCLUDES_GEM", "EXCLUDES_ENHANCEMENT"}:
        return False
    primary = str(item.get("primary_stats") or "")
    return bool(primary and gem_type in primary and ("镶嵌" in primary or "宝石" in primary))


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clean_number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else round(float(value), 4)


def _parse_gems(item: Mapping[str, Any]) -> list[tuple[str, int]]:
    text = " ".join(
        str(item.get(key) or "") for key in ("gem_type", "gem_summary", "primary_stats", "notes")
    )
    results: list[tuple[str, int]] = []
    details = item.get("gem_details")
    if isinstance(details, Sequence) and not isinstance(details, (str, bytes)):
        for detail in details:
            if not isinstance(detail, Mapping):
                continue
            name = str(detail.get("gem_type") or detail.get("name") or "")
            level = int(_number(detail.get("gem_level") or detail.get("level")) or 0)
            if name in GEM_RULES:
                results.append((name, max(0, level)))
    structured_name = str(item.get("gem_type") or "")
    structured_level = int(_number(item.get("gem_level")) or 0)
    if structured_name in GEM_RULES:
        results.append((structured_name, max(0, structured_level)))
    for gem_type in GEM_RULES:
        if gem_type not in text:
            continue
        level = 0
        patterns = (
            rf"(\d+)\s*(?:锻|段|级)\s*{re.escape(gem_type)}",
            rf"{re.escape(gem_type)}\s*(\d+)\s*(?:锻|段|级)",
        )
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                level = int(match.group(1))
                break
        results.append((gem_type, max(0, level)))
    unique: dict[str, int] = {}
    for name, level in results:
        unique[name] = max(unique.get(name, 0), int(level))
    return list(unique.items())


class EquipmentEffectCalculator:
    """Calculate traceable equipment contributions without mutating facts.

    Character screenshots are treated as observed panel facts that already
    contain the currently equipped loadout.  Therefore projections use
    ``observed - current contribution + target contribution`` and never add the
    current equipment a second time.
    """

    def __init__(self, formula_repository: FormulaRepository | None = None):
        self.formula_repository = formula_repository

    def _formula_ids(self) -> dict[str, int]:
        if self.formula_repository is None:
            return {}
        rows = self.formula_repository.list_formulas(status="CONFIRMED", limit=500)
        return {
            str(row.get("formula_name") or ""): int(row["formula_id"])
            for row in rows
            if row.get("formula_name") and row.get("formula_id")
        }

    @staticmethod
    def _add(target: dict[str, float], stat: str, value: Any) -> None:
        number = _number(value)
        if number is not None:
            target[stat] = float(target.get(stat, 0.0)) + number

    @staticmethod
    def _explicit_effects(text: str) -> dict[str, float]:
        return _explicit_stat_values(text)

    def calculate_item(
        self,
        item: Mapping[str, Any],
        *,
        character: Mapping[str, Any] | None = None,
        account: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        base: dict[str, float] = {}
        for stat, fields in EQUIPMENT_NUMERIC_FIELDS.items():
            for field in fields:
                self._add(base, stat, item.get(field))
        for stat, value in _explicit_stat_values(str(item.get("primary_stats") or "")).items():
            if stat not in base:
                base[stat] = value

        enhancement: dict[str, float] = {}
        formula_ids = self._formula_ids()
        formulas: list[dict[str, Any]] = []
        warnings: list[str] = []

        gems = _parse_gems(item)
        included_gem_stats: set[str] = set()
        for gem_type, gem_level in gems:
            if not gem_level:
                warnings.append(f"已识别{gem_type}，但没有明确锻数，未计入")
                continue
            rule = GEM_RULES[gem_type]
            value = float(gem_level) * float(rule["per_level"])
            stat = str(rule["stat"])
            enhancement[stat] = enhancement.get(stat, 0.0) + value
            included = _recorded_values_include_gems(item, gem_type)
            if included and stat in base:
                if float(base[stat]) >= value:
                    base[stat] = float(base[stat]) - value
                    included_gem_stats.add(stat)
                else:
                    warnings.append(
                        f"{gem_type}理论加成{_clean_number(value)}大于记录数字"
                        f"{_clean_number(base[stat])}，未反推基础值"
                    )
                    # Do not add a second copy of a gem that the imported
                    # finished-value record already includes.
                    enhancement[stat] = enhancement.get(stat, 0.0) - value
            formulas.append({
                "formula_id": formula_ids.get(str(rule["formula_name"])),
                "formula_name": rule["formula_name"],
                "calculation": f"{_clean_number(rule['per_level'])}×{gem_level}={_clean_number(value)}",
                "stat": str(rule["stat"]),
                "value": _clean_number(value),
                "included_in_recorded_value": included,
            })
        if not gems and str(item.get("gem_summary") or "").strip():
            warnings.append("宝石文字未能匹配已确认公式，未计入")

        # Only explicit rune numbers are static.  A combination name alone may
        # be conditional, skill-level based or combat-only and cannot be added
        # to the panel without its exact rule.
        rune_text = str(item.get("rune_combination") or "")
        for stat, value in self._explicit_effects(rune_text).items():
            enhancement[stat] = enhancement.get(stat, 0.0) + value
            formulas.append({
                "formula_id": None,
                "formula_name": "符石文字中的明确静态数值",
                "calculation": f"已记录数值={_clean_number(value)}",
                "stat": stat,
                "value": _clean_number(value),
            })
        conditional_calculations: list[dict[str, Any]] = []
        matched_rune = next(
            (name for name in RUNE_COMBINATION_RULES if name in rune_text), ""
        )
        if matched_rune:
            rule = RUNE_COMBINATION_RULES[matched_rune]
            level = _number((character or {}).get("level"))
            holes = int(_number(item.get("rune_socket_count")) or 0)
            sect = str((account or {}).get("sect") or (character or {}).get("sect") or "")
            if level is None or holes < 2:
                warnings.append(f"{matched_rune}已识别，但缺人物等级或实际孔数，未计算战斗加成")
            elif sect and sect != rule["sect"]:
                warnings.append(f"{matched_rune}为{rule['sect']}组合，当前{sect}不适配，不计算")
            else:
                combination_level = 1 if holes == 2 else (2 if holes == 3 else 3)
                divisor = 2.0 if combination_level == 1 else (1.5 if combination_level == 2 else 1.0)
                bonus = float(level) / divisor
                conditional_calculations.append({
                    "formula_id": formula_ids.get("门派伤害符石组合"),
                    "formula_name": matched_rune,
                    "condition": f"{rule['sect']}使用{rule['effect']}，仅对NPC",
                    "calculation": f"{_clean_number(level)}÷{divisor:g}={_clean_number(bonus)}",
                    "value": _clean_number(bonus),
                    "unit": "战斗伤害",
                    "side_effect": "防御降低5%；同种组合最多累加两件",
                })
        elif rune_text and not self._explicit_effects(rune_text):
            warnings.append("符石组合未命中已验证规则，未凭名称猜数值")

        explicit_fields = self._explicit_effects(str(item.get("special_attributes") or ""))
        for stat, value in explicit_fields.items():
            # Avoid double counting when the structured field already contains
            # the same stat extracted from this text.
            if stat not in base:
                enhancement[stat] = enhancement.get(stat, 0.0) + value
                formulas.append({
                    "formula_id": None,
                    "formula_name": "装备明确附加属性",
                    "calculation": f"已记录数值={_clean_number(value)}",
                    "stat": stat,
                    "value": _clean_number(value),
                })

        conditional = [
            str(value).strip() for value in (
                item.get("special_effects"), item.get("set_effect")
            ) if str(value or "").strip()
        ]
        if conditional:
            warnings.append("特技、特效或套装按触发条件单列，不加入常驻面板")
        star_level = int(_number(item.get("star_stone_level")) or 0)
        star_base = item.get("star_stone_base_attributes")
        if star_level and isinstance(star_base, Mapping):
            for stat, raw_value in star_base.items():
                stat = str(stat)
                per_level = STAR_STONE_RULES.get(stat)
                if per_level is None:
                    warnings.append(f"星辉石属性{stat}没有命中已验证规则，未计入")
                    continue
                base[stat] = float(_number(raw_value) or 0.0)
                value = float(star_level) * per_level
                enhancement[stat] = enhancement.get(stat, 0.0) + value
                label = STAT_META.get(stat, (stat, stat))[0]
                formulas.append({
                    "formula_id": formula_ids.get(f"星辉石{label}提升"),
                    "formula_name": f"星辉石{label}提升",
                    "calculation": f"{_clean_number(per_level)}×{star_level}={_clean_number(value)}",
                    "stat": stat,
                    "value": _clean_number(value),
                })
        elif star_level:
            warnings.append("星辉石已识别；现有灵饰数字默认为成品值，不重复叠加；新采集基础绿字后可自动计算")

        total: dict[str, float] = defaultdict(float)
        for source in (base, enhancement):
            for stat, value in source.items():
                total[stat] += float(value)

        weapon_total_damage = None
        if str(item.get("slot") or "") == "武器":
            damage = float(base.get("damage", 0.0)) + float(enhancement.get("damage", 0.0))
            hit = float(base.get("hit", 0.0)) + float(enhancement.get("hit", 0.0))
            if damage or hit:
                weapon_total_damage = damage + hit / 3.0
                formulas.append({
                    "formula_id": formula_ids.get("武器总伤"),
                    "formula_name": "武器总伤",
                    "calculation": (
                        f"{_clean_number(damage)}+{_clean_number(hit)}÷3="
                        f"{_clean_number(weapon_total_damage)}"
                    ),
                    "stat": "weapon_total_damage",
                    "value": _clean_number(weapon_total_damage),
                })

        panel = dict(total)
        # The character panel converts weapon hit into damage at 3:1.  Keep
        # raw hit/damage for equipment display, but use the converted damage
        # when projecting character wear/remove changes.
        if weapon_total_damage is not None:
            panel["damage"] = float(weapon_total_damage)

        return {
            "slot": item.get("slot") or item.get("equipment_type") or "未分部位",
            "item_name": item.get("item_name") or "名称未记录",
            "equipped_state": item.get("equipped_state") or "CURRENT",
            "base_contributions": {key: _clean_number(value) for key, value in base.items()},
            "enhancement_contributions": {key: _clean_number(value) for key, value in enhancement.items()},
            "total_contributions": {key: _clean_number(value) for key, value in total.items()},
            "panel_contributions": {key: _clean_number(value) for key, value in panel.items()},
            "weapon_total_damage": _clean_number(weapon_total_damage) if weapon_total_damage is not None else None,
            "formula_calculations": formulas,
            "conditional_calculations": conditional_calculations,
            "conditional_effects": conditional,
            "warnings": warnings,
            "recorded_value_basis": (
                "FINAL_DISPLAY" if included_gem_stats else "BASE_OR_NO_ENHANCEMENT"
            ),
            "calculation_status": "CALCULATED" if formulas or base else "NO_NUMERIC_DATA",
        }

    def calculate_loadout(
        self,
        equipment: Sequence[Mapping[str, Any]],
        *,
        character: Mapping[str, Any] | None = None,
        account: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        items = [
            self.calculate_item(item, character=character, account=account) for item in equipment
            if str(item.get("equipped_state") or "CURRENT").upper() in {"CURRENT", "CURRENT_USE", "ACTIVE"}
        ]
        total: dict[str, float] = defaultdict(float)
        panel_total: dict[str, float] = defaultdict(float)
        for item in items:
            for stat, value in dict(item.get("total_contributions") or {}).items():
                total[stat] += float(value)
            for stat, value in dict(item.get("panel_contributions") or {}).items():
                panel_total[stat] += float(value)
        return {
            "items": items,
            "equipment_count": len(items),
            "total_contributions": {key: _clean_number(value) for key, value in total.items()},
            "panel_total_contributions": {
                key: _clean_number(value) for key, value in panel_total.items()
            },
            "policy": "当前人物面板视为已包含现穿装备；贡献用于拆穿/替换差额推演，禁止二次叠加",
        }

    def project_panel(
        self,
        character: Mapping[str, Any],
        current_equipment: Sequence[Mapping[str, Any]],
        target_equipment: Sequence[Mapping[str, Any]],
        *,
        account: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        current = self.calculate_loadout(current_equipment, character=character, account=account)
        target = self.calculate_loadout(target_equipment, character=character, account=account)
        current_total = dict(current.get("panel_total_contributions") or {})
        target_total = dict(target.get("panel_total_contributions") or {})
        projected: dict[str, int | float] = {}
        deltas: dict[str, int | float] = {}
        for stat, (_label, character_key) in STAT_META.items():
            observed = _number(character.get(character_key))
            if observed is None:
                continue
            delta = float(target_total.get(stat, 0.0)) - float(current_total.get(stat, 0.0))
            projected[stat] = _clean_number(observed + delta)
            if delta:
                deltas[stat] = _clean_number(delta)
        return {
            "observed_panel": {
                stat: _clean_number(value)
                for stat, (_label, key) in STAT_META.items()
                if (value := _number(character.get(key))) is not None
            },
            "current_loadout": current,
            "target_loadout": target,
            "deltas": deltas,
            "projected_panel": projected,
            "formula": "推演值=当前已确认面板-当前装备贡献+目标装备贡献",
            "fact_policy": "穿脱或替换由用户确认后写入新快照；旧面板与旧装备历史永久保留",
        }

    def apply_panel_projection(
        self,
        character: Mapping[str, Any],
        current_equipment: Sequence[Mapping[str, Any]],
        target_equipment: Sequence[Mapping[str, Any]],
        *,
        account: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return a full character section plus traceable changed fields."""
        result = self.project_panel(
            character, current_equipment, target_equipment, account=account
        )
        updated = dict(character)
        field_changes: list[dict[str, Any]] = []
        for stat, after in dict(result.get("projected_panel") or {}).items():
            if stat not in dict(result.get("deltas") or {}):
                continue
            character_key = STAT_META.get(stat, (stat, stat))[1]
            if character_key not in updated:
                continue
            before = updated.get(character_key)
            updated[character_key] = after
            field_changes.append({
                "entity": "character",
                "field": character_key,
                "stat": stat,
                "before": before,
                "after": after,
                "delta": result["deltas"][stat],
                "source": "EQUIPMENT_FORMULA",
            })
        result["character"] = updated
        result["field_changes"] = field_changes
        return result

    def project_remove_slot(
        self,
        character: Mapping[str, Any],
        current_equipment: Sequence[Mapping[str, Any]],
        slot: str,
    ) -> dict[str, Any]:
        target = [item for item in current_equipment if str(item.get("slot") or "") != str(slot)]
        result = self.project_panel(character, current_equipment, target)
        result["operation"] = "REMOVE"
        result["slot"] = str(slot)
        return result

    def project_replace_slot(
        self,
        character: Mapping[str, Any],
        current_equipment: Sequence[Mapping[str, Any]],
        replacement: Mapping[str, Any],
    ) -> dict[str, Any]:
        slot = str(replacement.get("slot") or "")
        target = [item for item in current_equipment if str(item.get("slot") or "") != slot]
        target.append(dict(replacement))
        result = self.project_panel(character, current_equipment, target)
        result["operation"] = "REPLACE"
        result["slot"] = slot
        return result


def format_contributions(values: Mapping[str, Any]) -> str:
    parts = []
    for stat, value in values.items():
        label = STAT_META.get(str(stat), (str(stat), str(stat)))[0]
        parts.append(f"{label}+{value}")
    return "；".join(parts) or "无可计算数字"
