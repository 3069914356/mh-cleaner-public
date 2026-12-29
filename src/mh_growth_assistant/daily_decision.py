from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .level_strategy import LevelStrategyRepository


PRIORITY_ORDER = {"RED": 0, "YELLOW": 1, "GREEN": 2}
COMBAT_ACCOUNT_TYPE = "参战账号"
NON_COMBAT_ROLE_MARKERS = ("不参战", "摆摊", "仓库")
STANDARD_EQUIPMENT_SLOTS = (
    "武器", "衣服", "头盔/发钗", "项链", "腰带", "鞋子"
)
RUNE_NAMES = ("行云流水", "万丈霞光", "飞檐走壁", "天雷地火")
EQUIPMENT_SLOT_ORDER = (
    "武器", "头盔/发钗", "项链", "衣服", "腰带", "鞋子", "灵饰",
)
FIELD_LABELS = {
    "item_level": "等级", "hit": "命中", "damage_stat": "伤害",
    "defense_stat": "防御", "hp_stat": "气血", "mp_stat": "魔法",
    "spirit_stat": "灵力", "speed_stat": "速度", "spell_damage_stat": "法伤",
    "strength_stat": "力量", "magic_stat": "魔力", "constitution_stat": "体质",
    "endurance_stat": "耐力", "agility_stat": "敏捷", "gem_level": "宝石等级",
    "gem_type": "宝石类型", "rune_socket_count": "开孔", "rune_combination": "符石组合",
}


def is_combat_account(account: dict[str, Any]) -> bool:
    """兼容旧数据：账号类型尚未修正时，以明确的“不参战”定位兜底。"""
    if str(account.get("account_type") or COMBAT_ACCOUNT_TYPE) != COMBAT_ACCOUNT_TYPE:
        return False
    role = str(account.get("role_position") or "")
    return not any(marker in role for marker in NON_COMBAT_ROLE_MARKERS)


def _equipment_text(item: dict[str, Any]) -> str:
    return " ".join(
        str(item.get(key) or "")
        for key in (
            "item_name", "primary_stats", "special_effects", "set_effect",
            "gem_summary", "repair_summary", "notes",
        )
    )


def _slot_key(value: str) -> str:
    text = str(value or "")
    if "头" in text or "钗" in text:
        return "头盔/发钗"
    for slot in STANDARD_EQUIPMENT_SLOTS:
        if slot in text:
            return slot
    return text


def _rune_target(sect: str, slot: str) -> str:
    if "天宫" in str(sect or ""):
        return "天雷地火符石组合（同角色最多保留两件有效组合，具体位置按攻略确认）"
    mapping = {
        "武器": "行云流水符石组合",
        "头盔/发钗": "万丈霞光符石组合",
        "衣服": "飞檐走壁符石组合",
        "鞋子": "行云流水符石组合",
    }
    return mapping.get(slot, "当前定位对应符石组合（具体符石按攻略确认）")


class DailyDecisionService:
    """Read-only decision layer for the AI home page.

    It never treats a missing field as a confirmed equipment or pet defect. Only
    explicit source text such as “四孔空”“缺符石”“待补宝石” can create an
    equipment task. Auxiliary accounts are excluded from every combat check.
    """

    def __init__(self, repository, analysis_repository, knowledge_repository):
        self.repository = repository
        self.analysis_repository = analysis_repository
        self.knowledge_repository = knowledge_repository
        knowledge_path = getattr(knowledge_repository, "database_path", None)
        self.level_strategy_repository = (
            LevelStrategyRepository(
                Path(knowledge_path).parent / "梦幻账号成长投资助手_等级生态库.sqlite3",
                Path(knowledge_path),
            )
            if knowledge_path is not None else None
        )

    def _guide_source(self, query: str) -> str:
        try:
            rows = self.knowledge_repository.search_knowledge(query, limit=1)
        except Exception:
            rows = []
        if not rows:
            return "攻略来源：未检索到可确认条目"
        row = rows[0]
        return f"攻略document_id:{row['document_id']}"

    def _guide_evidence(self, *queries: str) -> dict[str, Any] | None:
        """Return one scoped guide reference without treating it as an absolute rule."""
        for query in queries:
            try:
                structured = (
                    self.level_strategy_repository.relevant_guides(109, query, limit=3)
                    if self.level_strategy_repository is not None else []
                )
            except Exception:
                structured = []
            if structured:
                row = structured[0]
                return {
                    "document_id": row.get("document_id"),
                    "title": row.get("title") or "未命名109攻略",
                    "location": row.get("source_position") or "原文正文",
                    "snippet": str(row.get("source_excerpt") or "")[:360],
                    "scope_note": "只作为当前109任务/五开阶段的内部核对线，不是所有账号的绝对标准。",
                    "review_status": "CONFIRMED",
                    "applicable_level": 109,
                }
            try:
                rows = self.knowledge_repository.search_knowledge(query, limit=3)
            except Exception:
                rows = []
            if not rows:
                continue
            row = rows[0]
            return {
                "document_id": row.get("document_id"),
                "title": row.get("document_title") or row.get("file_name") or "未命名攻略",
                "location": row.get("source_position") or row.get("match_position") or "原文正文",
                "snippet": str(row.get("snippet") or row.get("content_summary") or "")[:360],
                "scope_note": "只作为当前109任务/五开阶段的内部核对线，不是所有账号的绝对标准。",
            }
        return None

    @staticmethod
    def _known_equipment_numbers(item: dict[str, Any]) -> list[str]:
        values = []
        for field in (
            "item_level", "hit", "damage_stat", "defense_stat", "hp_stat", "mp_stat",
            "spirit_stat", "speed_stat", "spell_damage_stat", "strength_stat", "magic_stat",
            "constitution_stat", "endurance_stat", "agility_stat",
        ):
            if item.get(field) not in (None, ""):
                values.append(f"{FIELD_LABELS[field]}{item[field]}")
        return values

    @staticmethod
    def _equipment_direction(account: dict[str, Any], slot: str) -> str:
        physical = "天宫" in str(account.get("sect") or "")
        role = str(account.get("role_position") or "")
        if slot == "武器":
            return "优先比较伤害、命中与力量" if physical else "优先比较伤害、敏捷及与固伤定位相符的明确数字"
        if slot == "头盔/发钗":
            return "核对防御、宝石、开孔及定位对应符石组合"
        if slot == "项链":
            return "核对灵力、舍利子等级及必要特技；没有目标数字时不换"
        if slot == "衣服":
            return "核对防御、体耐敏属性、宝石与开孔符石"
        if slot == "腰带":
            return "核对气血、防御、愤怒/团队特技需求与速度取舍"
        if slot == "鞋子":
            return "核对速度、敏捷和全队配速" if "肉奶" not in role else "先保证生存定位，再核对速度与敏捷"
        return "核对主属性、附加属性、套装与当前角色定位"

    def _build_equipment_advice(
        self, account: dict[str, Any], snapshot: dict[str, Any], guide: dict[str, Any] | None
    ) -> list[dict[str, Any]]:
        by_slot = {_slot_key(item.get("slot") or ""): dict(item) for item in snapshot.get("equipment") or []}
        result = []
        for slot in EQUIPMENT_SLOT_ORDER:
            item = by_slot.get(slot)
            if item is None:
                result.append(
                    {
                        "slot": slot, "current": "未记录", "problem": "资料缺失，不等于没有装备",
                        "target_direction": self._equipment_direction(account, slot),
                        "target_range": "当前资料不足，不能生成精确区间",
                        "suggested_special": "先补资料，不指定特技/特效",
                        "suggested_rune": _rune_target(account.get("sect") or "", slot),
                        "suggested_gem": self._suggested_gem(account, slot),
                        "action": "先补当前装备字段；暂缓购买", "replace_now": False,
                        "confidence": "待确认",
                    }
                )
                continue
            numbers = self._known_equipment_numbers(item)
            rune = str(item.get("rune_combination") or "").strip()
            gem = str(item.get("gem_type") or item.get("gem_summary") or "").strip()
            problems = []
            if not numbers:
                problems.append("基础数字未记录")
            if not gem:
                problems.append("宝石资料未记录")
            if item.get("rune_socket_count") in (None, "") and not rune:
                problems.append("开孔/符石资料未记录")
            current = (
                f"{item.get('item_name') or '名称未记录'}；"
                f"{'、'.join(numbers) or '数字未记录'}；"
                f"宝石{gem or '未记录'}；开孔{item.get('rune_socket_count') if item.get('rune_socket_count') not in (None, '') else '未记录'}；"
                f"符石{rune or '未记录'}；特技{item.get('special_effects') or '未记录'}；套装{item.get('set_effect') or '未记录'}"
            )
            result.append(
                {
                    "slot": slot, "current": current,
                    "problem": "；".join(problems) or "没有从已确认字段发现必须立即更换的问题",
                    "target_direction": self._equipment_direction(account, slot),
                    "target_range": "需用同等级攻略、目标装备数字和同类价格共同确认；本卡不猜区间",
                    "suggested_special": (
                        "优先保留团队所需晶清、慈航、愤怒或回魂等已确认特技；"
                        "没有团队缺口依据时不为特技额外加价"
                    ),
                    "suggested_rune": _rune_target(account.get("sect") or "", slot),
                    "suggested_gem": self._suggested_gem(account, slot),
                    "action": "继续使用；出现数字明确更优且不挤占运营资金的候选时再比较",
                    "replace_now": False,
                    "confidence": "B级" if guide else "C级",
                }
            )
        return result

    @staticmethod
    def _suggested_gem(account: dict[str, Any], slot: str) -> str:
        physical = "天宫" in str(account.get("sect") or "")
        if slot == "项链":
            return "舍利子；先核对当前灵力与锻数，再决定是否补锻"
        if slot == "鞋子":
            return "黑宝石或定位所需宝石；必须结合全队速度线，不能只看单号"
        if slot == "腰带":
            return "生存与速度二选一，按团队职责核对后决定"
        if slot == "武器":
            return "物理定位优先核算太阳石/红玛瑙收益" if physical else "按固伤/辅助定位与攻略核对"
        return "按部位和角色定位核对；资料不足时不猜宝石方案"

    @staticmethod
    def _cultivation_stage_target(current: Any) -> int | None:
        if current in (None, ""):
            return None
        value = int(current)
        if value < 8:
            return 8
        if value < 10:
            return 10
        if value < 13:
            return value + 1
        return value

    @staticmethod
    def _primary_cultivation_field(account: dict[str, Any]) -> tuple[str | None, str]:
        """Return only a cultivation field supported by the recorded team role.

        Fixed-damage, healing and support roles do not automatically use spell
        cultivation as their primary shortfall.  Treating every non-Tiangong
        character as a spell role was the source of misleading team rankings.
        """

        role = " ".join(
            str(account.get(key) or "")
            for key in ("role_position", "team_duty")
        )
        if "物理" in role:
            return "attack_cultivation", "账号团队定位明确为物理"
        if any(token in role for token in ("法系", "法术输出", "法伤输出")):
            return "spell_cultivation", "账号团队定位明确为法系"
        if any(token in role for token in ("固伤", "治疗", "辅助", "奶", "封系")):
            return None, "固伤/治疗/辅助定位不能把法修直接当作第一短板"
        if "天宫" in str(account.get("sect") or ""):
            return "attack_cultivation", "团队定位未记录，沿用现有天宫物理核对规则"
        return None, "团队输出定位未确认，不自动指定主修"

    def _build_account_growth_advice(
        self, account: dict[str, Any], snapshot: dict[str, Any] | None
    ) -> dict[str, Any]:
        auxiliary = not is_combat_account(account)
        if snapshot is None:
            return {
                "account_id": int(account["account_id"]), "slot_no": int(account["slot_no"]),
                "character_name": account.get("character_name"), "auxiliary": auxiliary,
                "position": account.get("role_position") or "未记录", "stage": "事实确认期",
                "advantages": ["账号档案已存在"], "shortfalls": ["缺少最新确认快照"],
                "equipment": [], "pets": [], "cultivation": [], "missing": ["最新确认快照"],
                "priority": "先确认当前事实", "budget": "0万游戏币", "confidence": "待确认",
                "updated_at": None, "evidence": [],
            }
        evidence = [f"snapshot_id:{snapshot['snapshot_id']}"]
        if auxiliary:
            return {
                "account_id": int(account["account_id"]), "slot_no": int(account["slot_no"]),
                "character_name": account.get("character_name"), "auxiliary": True,
                "position": account.get("role_position") or "辅助/摆摊", "stage": "团队资产与变现支持",
                "advantages": ["可承担摆摊、仓库和物品变现"],
                "shortfalls": ["只核对库存、价格、出货和变现资料"],
                "equipment": [], "pets": [], "cultivation": [],
                "missing": ["仓库/摆摊/成交明细"] if not (snapshot.get("resources") or {}).get("inventory_summary") else [],
                "priority": "维护库存来源、价格等级和真实成交记录",
                "budget": "0万游戏币；不产生战斗培养建议", "confidence": "B级",
                "updated_at": snapshot.get("created_at"), "evidence": evidence,
            }
        equipment_guide = self._guide_evidence("109 五开 装备", "装备 提升")
        pet_guide = self._guide_evidence("109 五开 宝宝", "宝宝 提升")
        cultivation_guide = self._guide_evidence("109 五开 修炼", "修炼")
        for guide in (equipment_guide, pet_guide, cultivation_guide):
            if guide and guide.get("document_id"):
                evidence.append(f"document_id:{guide['document_id']}")
        equipment = self._build_equipment_advice(account, snapshot, equipment_guide)
        pets = []
        primary_field, primary_basis = self._primary_cultivation_field(account)
        physical = primary_field == "attack_cultivation"
        pet_direction = (
            "任务攻宠为主，法宠补清场，血/耐宠作为高风险玩法容错"
            if physical else "任务法宠或须弥负责清场，血攻/耐攻作为容错；最终按现有宠数字比较"
        )
        for pet in snapshot.get("pets") or []:
            known = []
            for field, label in (
                ("pet_level", "等级"), ("growth", "成长"), ("attack_qualification", "攻资"),
                ("defense_qualification", "防资"), ("health_qualification", "体资"),
                ("mana_qualification", "法资"), ("speed_qualification", "速资"),
                ("skill_count", "技能数"), ("speed_stat", "速度"),
            ):
                if pet.get(field) not in (None, ""):
                    known.append(f"{label}{pet[field]}")
            missing = [
                label for field, label in (
                    ("growth", "成长"), ("skill_count", "技能数"),
                    ("attack_qualification", "攻资"), ("speed_qualification", "速资"),
                ) if pet.get(field) in (None, "")
            ]
            pets.append(
                {
                    "name": pet.get("pet_name") or "名称未记录",
                    "current": "、".join(known) or pet.get("attribute_summary") or "数字未记录",
                    "purpose": pet.get("purpose") or "用途未记录", "missing": missing,
                    "direction": pet_direction,
                    "action": "缺少关键数字时先继续使用并补资料；不因名称直接建议换宠",
                    "confidence": "B级" if pet_guide and not missing else "待确认",
                }
            )
        if not pets:
            pets.append(
                {"name": "未记录", "current": "未记录", "purpose": "未记录", "missing": ["宝宝明细"],
                 "direction": pet_direction, "action": "先补主宠资料，暂不购买", "confidence": "待确认"}
            )
        cultivation = snapshot.get("cultivation") or {}
        cultivation_rows = []
        primary_fields = (
            ("attack_cultivation", "人物攻修"), ("spell_cultivation", "人物法修"),
            ("defense_cultivation", "人物防修"), ("resistance_cultivation", "人物抗法"),
            ("pet_attack_cultivation", "宝宝攻修"), ("pet_spell_cultivation", "宝宝法修"),
            ("pet_defense_cultivation", "宝宝防修"), ("pet_resistance_cultivation", "宝宝抗法"),
        )
        main_field = primary_field
        for field, label in primary_fields:
            current = cultivation.get(field)
            target = self._cultivation_stage_target(current)
            is_main = bool(main_field) and field == main_field
            cultivation_rows.append(
                {
                    "field": field, "label": label, "current": current,
                    "target": target,
                    "stage_target": (
                        f"{current}→{target}，作为当前阶段内部核对线；完成后再评估"
                        if target is not None and int(target) != int(current)
                        else (f"当前{current}，本阶段先保持" if current is not None else "当前未记录，不能计算缺口")
                    ),
                    "priority": "高" if is_main and current is not None and int(current) < 8 else ("中" if is_main else "低"),
                    "cost": "优先储备金；没有消耗表和余额时不生成精确成本",
                    "source": cultivation_guide,
                    "confidence": "B级" if current is not None and cultivation_guide else "待确认",
                }
            )
        missing = []
        character = snapshot.get("character") or {}
        for field, label in (("hp", "气血"), ("defense", "防御"), ("speed", "速度")):
            if character.get(field) in (None, ""):
                missing.append(label)
        if not snapshot.get("pet_equipment"):
            missing.append("宠物装备")
        for row in cultivation_rows:
            if row["current"] is None:
                missing.append(row["label"])
        primary = next(
            (row for row in cultivation_rows if main_field and row["field"] == main_field),
            None,
        )
        high_known = sum(bool(self._known_equipment_numbers(item)) for item in snapshot.get("equipment") or [])
        advantages = [f"已确认{len(snapshot.get('equipment') or [])}个装备部位，{high_known}件含数字"]
        if snapshot.get("pets"):
            advantages.append(f"已记录{len(snapshot['pets'])}只宝宝")
        shortfalls = []
        cultivation_gap = 0
        if (
            primary is not None
            and primary["current"] is not None
            and primary["target"] != primary["current"]
        ):
            shortfalls.append(
                f"{primary['label']}现在是{primary['current']}级，"
                f"建议升到{primary['target']}级"
            )
            cultivation_gap = max(0, int(primary["target"]) - int(primary["current"]))
        if missing:
            shortfalls.append("资料缺失：" + "、".join(missing[:5]))
        return {
            "account_id": int(account["account_id"]), "slot_no": int(account["slot_no"]),
            "character_name": account.get("character_name"), "auxiliary": False,
            "position": account.get("role_position") or "团队职责未记录",
            "stage": "基础补缺" if missing else ("修炼补底板" if shortfalls else "稳定运营观察"),
            "advantages": advantages, "shortfalls": shortfalls or ["没有从当前确认字段发现必须立即处理的问题"],
            "equipment": equipment, "pets": pets, "cultivation": cultivation_rows,
            "missing": list(dict.fromkeys(missing)),
            "priority": shortfalls[0] if shortfalls else "维持现状，等待可比较候选",
            "budget": "零人民币优先；现有游戏币/储备金/仓库变现，未记录余额时不作精确分配",
            "confidence": "B级" if any((equipment_guide, pet_guide, cultivation_guide)) else "C级",
            "updated_at": snapshot.get("created_at"), "evidence": list(dict.fromkeys(evidence)),
            "guide_scope": "攻略结论只作当前等级和玩法的内部核对线，不作为绝对命令。",
            "primary_cultivation_field": main_field,
            "primary_cultivation_basis": primary_basis,
            "cultivation_gap": cultivation_gap,
            "priority_score": (100 + cultivation_gap * 10) if cultivation_gap else 0,
        }

    def build_account_growth_advice(self, account_id: int) -> dict[str, Any]:
        account = self.repository.get_account(int(account_id))
        if account is None:
            raise ValueError("账号不存在")
        return self._build_account_growth_advice(
            account, self.repository.get_latest_snapshot(int(account_id))
        )

    def _build_team_growth_advice(
        self,
        group: dict[str, Any],
        combat_accounts: list[dict[str, Any]],
        auxiliary_accounts: list[dict[str, Any]],
        account_advice: list[dict[str, Any]],
        investments: list[dict[str, Any]],
    ) -> dict[str, Any]:
        levels_by_slot: list[tuple[dict[str, Any], int]] = []
        snapshot_ids: list[int] = []
        latest_times: list[str] = []
        game_coin = reserve_coin = 0.0
        resource_count = 0
        for account in combat_accounts:
            snapshot = self.repository.get_latest_snapshot(int(account["account_id"]))
            if not snapshot:
                continue
            snapshot_ids.append(int(snapshot["snapshot_id"]))
            if snapshot.get("created_at"):
                latest_times.append(str(snapshot["created_at"]))
            character = snapshot.get("character") or {}
            if character.get("level") not in (None, ""):
                levels_by_slot.append((account, int(character["level"])))
            resources = snapshot.get("resources") or {}
            if resources.get("game_coin_wan") not in (None, ""):
                game_coin += float(resources["game_coin_wan"])
                resource_count += 1
            if resources.get("reserve_coin_wan") not in (None, ""):
                reserve_coin += float(resources["reserve_coin_wan"])

        transitions = [
            f"{item['slot_no']}号{item['character_name']}当前{level}级"
            for item, level in levels_by_slot if level != 109
        ]
        ecosystem = "109五开目标生态"
        if transitions:
            ecosystem += "；" + "、".join(transitions) + "属于当前事实中的过渡等级"
        guide = self._guide_evidence("109 五开", "109五开")
        evidence = [f"snapshot_id:{item}" for item in snapshot_ids]
        if guide and guide.get("document_id"):
            evidence.append(f"document_id:{guide['document_id']}")

        missing_count = sum(
            len(item.get("missing") or []) for item in account_advice
            if not item.get("auxiliary")
        )
        if len(snapshot_ids) < len(combat_accounts):
            stage = "当前事实确认期"
        elif missing_count >= 12:
            stage = "资料补全与基础修复期"
        elif any(item.get("stage") == "修炼补底板" for item in account_advice):
            stage = "低成本修炼补底板期"
        else:
            stage = "低成本养号与稳定运营期"

        directions: list[dict[str, Any]] = []
        for item in account_advice:
            if item.get("auxiliary"):
                continue
            shortfalls = item.get("shortfalls") or []
            directions.append(
                {
                    "slot_no": item["slot_no"],
                    "account_name": item["character_name"],
                    "direction": item.get("priority") or "维持现状",
                    "reason": shortfalls[0] if shortfalls else "没有确认字段触发的紧急缺口",
                    "funding": "优先储备金、五开自产游戏币和仓库变现",
                    "risk": "先保留运营现金流；目标数字或价格不足时不采购",
                    "confidence": item.get("confidence") or "待确认",
                    "priority_score": int(item.get("priority_score") or 0),
                    "primary_cultivation_field": item.get("primary_cultivation_field"),
                    "primary_cultivation_basis": item.get("primary_cultivation_basis"),
                    "cultivation_gap": int(item.get("cultivation_gap") or 0),
                }
            )
        directions.sort(
            key=lambda item: (
                -int(item.get("priority_score") or 0),
                int(item["slot_no"]),
            )
        )
        top_directions = directions[:3]
        maximum = top_directions[0] if top_directions else {
            "direction": "继续补充可核验数据", "reason": "没有可确定的战斗缺口"
        }
        resource_text = (
            f"已记录游戏币{game_coin:.1f}万、储备金{reserve_coin:.1f}万；"
            "建议先留运营周转，再分段投入"
            if resource_count else
            "游戏币/储备金余额未完整记录，无法精确分配；默认零人民币投入"
        )
        health_total = max(len(combat_accounts) * 10, 1)
        health = round(max(health_total - missing_count, 0) / health_total * 100)
        return {
            "group_id": int(group.get("group_id") or 0),
            "group_name": group.get("group_name") or "未命名五开",
            "target_ecosystem": ecosystem,
            "stage": stage,
            "stay_level_decision": (
                "继续按109成熟生态补底板和现金流；当前事实与已审核攻略不足以支持转129。"
                "不推荐把110或120当作培养路线。"
            ),
            "maximum_shortfall": maximum,
            "top_directions": top_directions,
            "cash_flow": resource_text,
            "data_health": {"score": health, "missing_field_count": missing_count},
            "strategic_goal": group.get("strategic_goal") or "SELL_GROWTH",
            "analysis_time": datetime.now().isoformat(timespec="seconds"),
            "latest_fact_time": max(latest_times) if latest_times else None,
            "needs_refresh": False,
            "refresh_note": "本卡按最新确认快照实时生成；账号事实更新后旧缓存会失效。",
            "combat_slots": [int(item["slot_no"]) for item in combat_accounts],
            "auxiliary_slots": [int(item["slot_no"]) for item in auxiliary_accounts],
            "investment_count": len(investments),
            "confidence": "B级" if guide and len(snapshot_ids) == len(combat_accounts) else "C级",
            "evidence": evidence,
            "guide_scope": (
                "攻略只作为109任务生态内部核对线；具体装备、宝宝与修炼仍以当前事实、"
                "可比较数字和资金状况为准。"
            ),
        }

    def _equipment_checks(
        self, account: dict[str, Any], snapshot: dict[str, Any]
    ) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
        items = snapshot.get("equipment") or []
        by_slot = {_slot_key(item.get("slot") or ""): item for item in items}
        checks: list[dict[str, Any]] = []
        explicit_rune_checks: list[dict[str, Any]] = []
        explicit_complete = 0
        for slot in STANDARD_EQUIPMENT_SLOTS:
            item = by_slot.get(slot)
            if item is None:
                checks.append(
                    {
                        "slot": slot,
                        "status": "DATA_MISSING",
                        "current": "当前快照未记录该部位",
                        "finding": "资料不足，不判断为缺少装备",
                    }
                )
                continue
            text = _equipment_text(item)
            finding = "已记录；完整属性不足，暂不判断是否需要更换"
            if slot == "武器" and "天宫" in str(account.get("sect") or ""):
                finding = (
                    "已记录伤害属性，符合物理定位的基础信息"
                    if re.search(r"伤\s*\d+", text)
                    else "伤害信息不足，暂不判断是否符合物理定位"
                )
            elif slot == "鞋子":
                finding = (
                    "已记录速度或敏捷；是否达标仍需人物速度面板"
                    if re.search(r"(?:速|敏)\s*-?\d+", text)
                    else "速度信息不足，不判断为速度装备问题"
                )
            elif slot == "腰带":
                finding = (
                    "已记录特技需求信息"
                    if any(token in text for token in ("愤怒", "慈航", "晶清", "回魂"))
                    else "特技需求未记录，不判断为腰带问题"
                )
            incomplete = bool(
                re.search(r"四孔\s*空|符石\s*(?:空|未|缺|待)|(?:空|未打|缺少|待补).*符石", text)
            )
            complete = any(name in text for name in RUNE_NAMES) and not incomplete
            rune_status = "UNKNOWN"
            if incomplete:
                rune_status = "INCOMPLETE"
            elif complete:
                rune_status = "COMPLETE"
                explicit_complete += 1
            if incomplete or complete:
                explicit_rune_checks.append(
                    {
                        "slot": slot,
                        "status": rune_status,
                        "current": text.strip() or "已记录符石状态",
                        "missing": "" if complete else _rune_target(account.get("sect") or "", slot),
                    }
                )
            checks.append(
                {
                    "slot": slot,
                    "status": "RECORDED",
                    "current": text.strip() or "已记录装备，详细属性未填写",
                    "finding": finding,
                }
            )

        known = len(explicit_rune_checks)
        rune_completion = {
            "known_items": known,
            "complete_items": explicit_complete,
            "percent": round(explicit_complete / known * 100) if known else None,
            "display": (
                f"{round(explicit_complete / known * 100)}%（仅计算{known}件有明确符石记录的装备）"
                if known else "资料不足，无法计算"
            ),
            "items": explicit_rune_checks,
        }
        tasks: list[dict[str, Any]] = []
        for item in explicit_rune_checks:
            if item["status"] != "INCOMPLETE":
                continue
            tasks.append(
                {
                    "priority": "RED",
                    "category": "RUNE",
                    "account_id": int(account["account_id"]),
                    "slot_no": int(account["slot_no"]),
                    "account_name": account["character_name"],
                    "task": f"{account['character_name']}·{item['slot']}符石完善",
                    "current_status": item["current"],
                    "missing": item["missing"],
                    "target": "先核对孔位，再按攻略补齐",
                    "cost": "待询价；没有同类价格样本时不生成金额",
                    "impact": "补齐已明确为空的符石孔位，改善与角色定位相关的战斗属性",
                    "source": f"snapshot_id:{snapshot['snapshot_id']}；{self._guide_source('符石 属性')}",
                }
            )
        return checks, rune_completion, tasks

    @staticmethod
    def _pet_check(snapshot: dict[str, Any]) -> dict[str, Any]:
        pets = snapshot.get("pets") or []
        pet_equipment = snapshot.get("pet_equipment") or []
        if not pets:
            return {
                "current_pet": "未记录",
                "missing": ["主宠资料"],
                "status": "DATA_MISSING",
                "note": "资料不足，不判断为没有宝宝",
            }
        pet = pets[0]
        missing = []
        if pet.get("growth") in (None, ""):
            missing.append("成长")
        if not str(pet.get("qualification_summary") or "").strip():
            missing.append("资质")
        if not str(pet.get("skills_summary") or "").strip():
            missing.append("技能")
        if not pet_equipment:
            missing.append("宠装")
        return {
            "current_pet": pet.get("pet_name") or "名称未记录",
            "missing": missing,
            "status": "DATA_MISSING" if missing else "COMPLETE",
            "note": "资料不足，不猜测缺失技能或实际战斗能力" if missing else "主要资料已记录",
        }

    def _cultivation_task(
        self, account: dict[str, Any], snapshot: dict[str, Any]
    ) -> dict[str, Any] | None:
        cultivation = snapshot.get("cultivation") or {}
        is_physical = "天宫" in str(account.get("sect") or "")
        field = "attack_cultivation" if is_physical else "spell_cultivation"
        label = "攻修" if is_physical else "法修"
        current = cultivation.get(field)
        if current is None:
            return None
        current = int(current)
        target = self._cultivation_stage_target(current)
        if target is None or target == current:
            return None
        priority = "RED" if current < 8 else "YELLOW"
        return {
            "priority": priority,
            "category": "CULTIVATION",
            "account_id": int(account["account_id"]),
            "slot_no": int(account["slot_no"]),
            "account_name": account["character_name"],
            "task": f"{account['character_name']}·{label}提升",
            "current_status": f"当前{label}{current}",
            "missing": f"现在是{current}级，建议升到{target}级，还差{target - current}级",
            "target": f"{label}{current}→{target}，完成后重新评估，不一次定过远",
            "cost": "优先使用储备金；具体消耗待资源余额核算",
            "impact": "补齐参战输出底板；实际改善以同类任务耗时和战斗轮次验证",
            "source": f"snapshot_id:{snapshot['snapshot_id']}；{self._guide_source('修炼 技能 五开')}",
        }

    def build(self, group_id: int) -> dict[str, Any]:
        group = self.repository.get_group(int(group_id)) or {}
        accounts = self.repository.list_accounts(int(group_id))
        combat_accounts = [item for item in accounts if is_combat_account(item)]
        auxiliary_accounts = [item for item in accounts if not is_combat_account(item)]
        investments = self.repository.list_investments(int(group_id))
        try:
            prices = self.analysis_repository.list_price_records(limit=200)
            observations = self.analysis_repository.list_market_observations(limit=50)
            ai_runs = self.analysis_repository.list_analysis_runs(int(group_id), limit=10)
        except Exception:
            prices, observations, ai_runs = [], [], []

        account_checks = []
        account_growth_advice: list[dict[str, Any]] = []
        all_tasks: list[dict[str, Any]] = []
        for account in sorted(combat_accounts, key=lambda item: int(item["slot_no"])):
            snapshot = self.repository.get_latest_snapshot(int(account["account_id"]))
            account_growth_advice.append(self._build_account_growth_advice(account, snapshot))
            if snapshot is None:
                task = {
                    "priority": "YELLOW",
                    "category": "DATA",
                    "account_id": int(account["account_id"]),
                    "slot_no": int(account["slot_no"]),
                    "account_name": account["character_name"],
                    "task": f"{account['character_name']}·确认最新快照",
                    "current_status": "尚无确认快照",
                    "missing": "当前账号事实",
                    "target": "先确认资料，不判断装备、宝宝或修炼问题",
                    "cost": "0万游戏币",
                    "impact": "避免依据缺失资料生成错误建议",
                    "source": "账号数据库",
                }
                all_tasks.append(task)
                account_checks.append(
                    {
                        "account": account,
                        "snapshot_id": None,
                        "equipment": [],
                        "runes": {"display": "资料不足，无法计算", "items": []},
                        "pet": {"current_pet": "未记录", "missing": ["主宠资料"], "status": "DATA_MISSING"},
                        "tasks": [task],
                    }
                )
                continue
            equipment, runes, rune_tasks = self._equipment_checks(account, snapshot)
            pet = self._pet_check(snapshot)
            cultivation_task = self._cultivation_task(account, snapshot)
            tasks = [*rune_tasks]
            if cultivation_task:
                tasks.append(cultivation_task)
            if not tasks and pet["missing"]:
                tasks.append(
                    {
                        "priority": "YELLOW",
                        "category": "PET_DATA",
                        "account_id": int(account["account_id"]),
                        "slot_no": int(account["slot_no"]),
                        "account_name": account["character_name"],
                        "task": f"{account['character_name']}·确认主宠资料",
                        "current_status": f"当前记录：{pet['current_pet']}",
                        "missing": "、".join(pet["missing"]),
                        "target": "补充明确资料后再判断是否需要培养或更换",
                        "cost": "0万游戏币",
                        "impact": "防止把资料缺失误判为宝宝能力缺陷",
                        "source": f"snapshot_id:{snapshot['snapshot_id']}",
                    }
                )
            if not tasks:
                tasks.append(
                    {
                        "priority": "GREEN",
                        "category": "HOLD",
                        "account_id": int(account["account_id"]),
                        "slot_no": int(account["slot_no"]),
                        "account_name": account["character_name"],
                        "task": f"{account['character_name']}·暂不新增投入",
                        "current_status": "没有发现来自明确字段的紧急问题",
                        "missing": "无确认缺项",
                        "target": "维持现状，等待真实任务数据",
                        "cost": "0万游戏币",
                        "impact": "避免无依据投入",
                        "source": f"snapshot_id:{snapshot['snapshot_id']}",
                    }
                )
            all_tasks.extend(tasks)
            account_checks.append(
                {
                    "account": account,
                    "snapshot_id": int(snapshot["snapshot_id"]),
                    "equipment": equipment,
                    "runes": runes,
                    "pet": pet,
                    "tasks": tasks,
                }
            )

        # Home shows one highest-priority item per combat account, so all five
        # combat accounts remain visible without allowing one account to crowd out the rest.
        home_tasks = []
        for check in account_checks:
            tasks = sorted(
                check["tasks"],
                key=lambda item: (PRIORITY_ORDER[item["priority"]], item["category"]),
            )
            if tasks:
                home_tasks.append(tasks[0])
        home_tasks.sort(
            key=lambda item: (PRIORITY_ORDER[item["priority"]], int(item["slot_no"]))
        )

        auxiliary_tasks = []
        for account in auxiliary_accounts:
            auxiliary_tasks.append(
                {
                    "account_id": int(account["account_id"]),
                    "slot_no": int(account["slot_no"]),
                    "account_name": account["character_name"],
                    "allowed_scope": ["仓库资产", "摆摊功能", "历史价格记录", "物品变现"],
                    "task": "维护仓库与价格成交记录",
                    "cost": "0万游戏币",
                    "source": f"账号类型：{account.get('account_type') or '辅助账号'}",
                }
            )

        confirmed_snapshots = sum(1 for item in account_checks if item["snapshot_id"] is not None)
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        try:
            realtime_updates = self.repository.list_realtime_updates(
                group_id=int(group_id), limit=200
            )
        except Exception:
            realtime_updates = []
        yesterday_changes = [
            item for item in realtime_updates
            if str(item.get("confirmed_at") or "").startswith(yesterday)
        ]
        yesterday_investments = [
            item for item in investments
            if str(item.get("investment_date") or "") == yesterday
        ]
        active_non_budget_prices = [
            item for item in prices
            if item.get("status") == "ACTIVE"
            and str(item.get("credibility_grade") or "C") != "D"
        ]
        trusted_price_count = sum(
            str(item.get("credibility_grade") or "C") in {"A", "B"}
            for item in active_non_budget_prices
        )
        missing_snapshot_accounts = [
            item["account"]["character_name"]
            for item in account_checks if item["snapshot_id"] is None
        ]
        risk_items: list[str] = []
        if missing_snapshot_accounts:
            risk_items.append(
                "参战账号缺少确认快照：" + "、".join(missing_snapshot_accounts)
            )
        if not active_non_budget_prices:
            risk_items.append("没有A/B/C级有效价格样本，禁止精准估价")
        elif trusted_price_count == 0:
            risk_items.append("价格库只有C级历史估值，价格结论可信度低")
        fact_versions = self.repository.list_account_fact_versions(int(group_id))
        for account in auxiliary_accounts:
            account_growth_advice.append(
                self._build_account_growth_advice(
                    account, self.repository.get_latest_snapshot(int(account["account_id"]))
                )
            )
        account_growth_advice.sort(key=lambda item: int(item["slot_no"]))
        team_growth_advice = self._build_team_growth_advice(
            group, combat_accounts, auxiliary_accounts, account_growth_advice, investments
        )
        current_issue = home_tasks[0] if home_tasks else None
        daily_inspection = {
            "inspection_date": date.today().isoformat(),
            "strategic_goal": str(group.get("strategic_goal") or "SELL_GROWTH"),
            "yesterday_changes": {
                "realtime_update_count": len(yesterday_changes),
                "investment_count": len(yesterday_investments),
                "summary": (
                    f"{len(yesterday_changes)}次账号更新、{len(yesterday_investments)}条投资"
                    if yesterday_changes or yesterday_investments
                    else "未记录昨日账号或投资变化"
                ),
            },
            "current_max_issue": (
                {
                    "task": current_issue.get("task"),
                    "reason": current_issue.get("missing"),
                    "source": current_issue.get("source"),
                }
                if current_issue else {
                    "task": "没有来自确认字段的紧急问题",
                    "reason": "继续积累真实变化数据",
                    "source": "最新确认快照",
                }
            ),
            "today_tasks": [],
            "account_recommendations": home_tasks[:5],
            "market_opportunity": {
                "trusted_sample_count": trusted_price_count,
                "observation_count": len(observations),
                "summary": (
                    "有A/B级价格样本可供比较，但仍需匹配同类规格"
                    if trusted_price_count else "暂无足够高可信市场样本"
                ),
            },
            "risk_reminders": risk_items or ["暂无由本地数据触发的高风险提醒"],
            "pending_items": {
                "account_fact_version_count": len(fact_versions),
                "summary": f"账号事实版本{len(fact_versions)}版",
            },
        }
        return {
            "stage": "数据化养号期" if confirmed_snapshots else "资料确认期",
            "combat_account_ids": [int(item["account_id"]) for item in combat_accounts],
            "auxiliary_account_ids": [int(item["account_id"]) for item in auxiliary_accounts],
            "account_checks": account_checks,
            "tasks": all_tasks,
            "home_tasks": home_tasks[:5],
            "account_recommendations": home_tasks[:5],
            "team_growth_advice": team_growth_advice,
            "account_growth_advice": account_growth_advice,
            "auxiliary_tasks": auxiliary_tasks,
            "evidence": {
                "snapshot_count": confirmed_snapshots,
                "investment_count": len(investments),
                "price_record_count": len(prices),
                "market_observation_count": len(observations),
                "analysis_run_count": len(ai_runs),
            },
            "daily_inspection": daily_inspection,
        }


def format_team_growth_advice(payload: dict[str, Any]) -> str:
    lines = [
        f"当前整体阶段：{payload.get('stage') or '待确认'}",
        f"等级生态：{payload.get('target_ecosystem') or '待确认'}",
        f"是否继续停109：{payload.get('stay_level_decision') or '待确认'}",
    ]
    maximum = payload.get("maximum_shortfall") or {}
    lines.append(
        "当前最大短板：" + str(maximum.get("direction") or maximum.get("reason") or "待确认")
    )
    lines.append("全队优先提升方向：")
    for index, item in enumerate(payload.get("top_directions") or [], 1):
        lines.append(
            f"{index}. {item['slot_no']}号{item['account_name']}：{item['direction']}｜"
            f"{item['reason']}｜{item['confidence']}"
        )
    lines.extend(
        (
            f"当前游戏币现金流：{payload.get('cash_flow') or '未记录'}",
            f"数据健康度：{(payload.get('data_health') or {}).get('score', 0)}%｜"
            f"缺失{(payload.get('data_health') or {}).get('missing_field_count', 0)}项",
            f"最近分析时间：{payload.get('analysis_time') or '未记录'}",
            f"状态：{'需要重新分析' if payload.get('needs_refresh') else '已按最新事实生成'}",
        )
    )
    return "\n".join(lines)


def format_account_growth_advice(payload: dict[str, Any], *, include_evidence: bool = False) -> str:
    lines = [
        f"当前定位：{payload.get('position') or '未记录'}",
        f"当前培养阶段：{payload.get('stage') or '待确认'}",
        "当前优势：" + "；".join(payload.get("advantages") or ["尚无可确定优势"]),
        "当前最大短板：" + "；".join(payload.get("shortfalls") or ["尚无可确定短板"]),
        f"建议优先级：{payload.get('priority') or '待确认'}",
        f"游戏币预算与资金来源：{payload.get('budget') or '未记录'}",
        f"可信等级：{payload.get('confidence') or '待确认'}",
        f"最近更新时间：{payload.get('updated_at') or '未记录'}",
    ]
    if payload.get("auxiliary"):
        lines.append("本号仅分析摆摊、库存、价格观察、出货和资产变现，不生成战斗培养要求。")
    else:
        lines.append("\n【装备提升建议】")
        for item in payload.get("equipment") or []:
            lines.extend(
                (
                    f"• {item['slot']}｜当前：{item['current']}",
                    f"  问题：{item['problem']}",
                    f"  方向：{item['target_direction']}｜目标区间：{item['target_range']}",
                    f"  特技/符石/宝石：{item.get('suggested_special','待核对')}；"
                    f"{item.get('suggested_rune','待核对')}；{item.get('suggested_gem','待核对')}",
                    f"  处理：{item['action']}｜{item['confidence']}",
                )
            )
        lines.append("\n【宝宝提升建议】")
        for pet in payload.get("pets") or []:
            lines.append(
                f"• {pet['name']}｜当前：{pet['current']}｜用途：{pet['purpose']}｜"
                f"缺失：{'、'.join(pet.get('missing') or []) or '无'}｜方向：{pet['direction']}｜"
                f"处理：{pet['action']}｜{pet['confidence']}"
            )
        lines.append("\n【人物与宝宝修炼】")
        for row in payload.get("cultivation") or []:
            lines.append(
                f"• {row['label']}：当前{row['current'] if row['current'] is not None else '未记录'}｜"
                f"阶段目标：{row['stage_target']}｜优先级：{row['priority']}｜"
                f"成本：{row['cost']}｜{row['confidence']}"
            )
        lines.append("\n数据缺失：" + ("、".join(payload.get("missing") or []) or "未发现明确缺失"))
        lines.extend(
            (
                "\n【分阶段与机会成本】",
                "当前阶段：先做储备金可完成的主修补底板、补齐已持有装备/宝宝数字；不因资料缺失直接采购。",
                "下一阶段：完成当前阶段后，再用目标装备/宝宝数字与同类价格比较是否值得更换。",
                "长期方向：维持109目标生态和五开现金流；129只在全队底板、资金与已审核攻略条件同时满足后评估。",
                "同一笔游戏币比较：A点主修（低现金压力）｜B换有明确差值的装备｜C买能补团队缺口的宝宝；"
                "价格、差值或资金余额不足时优先A或暂缓，不能只给一条购买方案。",
                "资金来源：五开自产游戏币、储备金、仓库资产变现和5号摆摊出货；人民币方案默认不推荐。",
            )
        )
    if include_evidence:
        lines.append("\n【查看依据】")
        lines.extend(f"• {item}" for item in payload.get("evidence") or ["暂无可显示依据"])
        if payload.get("guide_scope"):
            lines.append("适用范围：" + str(payload["guide_scope"]))
    return "\n".join(lines)


def format_growth_check_report(payload: dict[str, Any]) -> str:
    lines = [
        f"当前阶段：{payload['stage']}",
        f"参战账号：{len(payload['combat_account_ids'])}个；辅助账号：{len(payload['auxiliary_account_ids'])}个",
        "",
        "【当前养成任务】",
    ]
    color_names = {"RED": "红色·影响效率", "YELLOW": "黄色·建议优化", "GREEN": "绿色·暂不处理"}
    for task in payload["home_tasks"]:
        lines.extend(
            (
                f"{color_names[task['priority']]}｜{task['slot_no']}号 {task['task']}",
                f"当前状态：{task['current_status']}",
                f"缺少/目标：{task['missing']}；{task['target']}",
                f"预计成本：{task['cost']}",
                f"影响：{task['impact']}",
                f"来源：{task['source']}",
                "",
            )
        )
    lines.append("【参战账号装备、符石与主宠检查】")
    for check in payload["account_checks"]:
        account = check["account"]
        lines.append(f"\n{account['slot_no']}号 {account['character_name']}（{account.get('sect') or '门派未填'}）")
        lines.append(f"符石完成度：{check['runes']['display']}")
        for item in check["runes"].get("items", []):
            lines.append(
                f"- {item['slot']}：{item['current']}"
                + (f"；缺：{item['missing']}" if item.get("missing") else "；已完成")
            )
        pet = check["pet"]
        lines.append(
            f"当前主宠记录：{pet['current_pet']}；"
            f"缺少资料：{'、'.join(pet.get('missing') or []) or '无'}；"
            f"{pet.get('note') or ''}"
        )
        for item in check["equipment"]:
            lines.append(f"- {item['slot']}：{item['finding']}")
    if payload["auxiliary_tasks"]:
        lines.append("\n【辅助账号】")
        for item in payload["auxiliary_tasks"]:
            lines.append(
                f"{item['slot_no']}号 {item['account_name']}：{item['task']}。"
                "仅检查仓库、摆摊、价格与变现，不参与战斗分析。"
            )
    evidence = payload["evidence"]
    lines.extend(
        (
            "",
            "【读取范围】",
            f"最新快照：{evidence['snapshot_count']}；历史投资：{evidence['investment_count']}；"
            f"价格记录：{evidence['price_record_count']}；市场观察：{evidence['market_observation_count']}；"
            f"AI历史：{evidence['analysis_run_count']}。",
        )
    )
    return "\n".join(lines)
