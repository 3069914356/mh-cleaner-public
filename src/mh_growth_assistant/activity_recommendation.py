from __future__ import annotations

import statistics
from collections.abc import Mapping
from typing import Any, Sequence

from .analysis_repository import AnalysisRepository
from .daily_decision import is_combat_account
from .repository import GrowthRepository, ValidationError


ACTIVITY_TYPE_LABELS = {
    "DAILY": "日常任务",
    "NORMAL_DUNGEON": "普通副本",
    "HERO_DUNGEON": "侠士副本",
    "WEEKEND": "周末活动",
}

RECOMMENDATION_STATUS_LABELS = {
    "RECOMMENDED": "推荐",
    "CONDITIONAL": "有条件推荐",
    "NOT_RECOMMENDED": "暂不推荐",
}

RECOMMENDATION_DOMAIN_LABELS = {
    "COMBAT": "战斗任务",
    "ECONOMIC": "经济经营",
    "GROWTH": "账号养成",
}


def recommendation_domain(rule: Mapping[str, Any]) -> str:
    code = str(rule.get("activity_code") or "")
    if code.startswith("ECON_"):
        return "ECONOMIC"
    if code.startswith("GROWTH_"):
        return "GROWTH"
    return "COMBAT"


def _rule(
    code: str,
    name: str,
    activity_type: str,
    query: str,
    *,
    min_level: int,
    cultivation: int,
    equipment: int,
    pets: int,
    minutes: int,
    risk: str,
    team: str = "五人组队，队长能够稳定操作",
    sect: str = "五开需具备输出、恢复或控制的基本分工",
) -> dict[str, Any]:
    return {
        "activity_code": code,
        "activity_name": name,
        "activity_type": activity_type,
        "source_query": query,
        "level_requirement": f"全队角色等级不低于{min_level}级",
        "team_requirement": team,
        "sect_requirement": sect,
        "cultivation_requirement": (
            "无硬性修炼要求，以任务效率为主"
            if cultivation == 0
            else f"建议主要攻修和双抗不低于{cultivation}"
        ),
        "pet_requirement": (
            "可不依赖战斗宝宝" if pets == 0 else "每个账号至少准备一只可用任务宝宝"
        ),
        "equipment_requirement": (
            "无硬性装备摘要要求"
            if equipment == 0
            else f"每个角色至少有{equipment}个已记录的核心装备摘要"
        ),
        "time_requirement": f"单次建议预留约{minutes}分钟",
        "risk_level": risk,
        "min_level": min_level,
        "min_team_size": 5,
        "min_core_cultivation": cultivation,
        "min_equipment_count": equipment,
        "min_pet_count": pets,
        "estimated_minutes": minutes,
    }


DEFAULT_ACTIVITY_RULES = (
    _rule("DAILY_SHIMEN", "师门任务", "DAILY", "师门任务", min_level=20, cultivation=0, equipment=0, pets=0, minutes=20, risk="LOW", team="各账号单独完成"),
    _rule("DAILY_GHOST", "捉鬼任务", "DAILY", "捉鬼", min_level=40, cultivation=5, equipment=3, pets=1, minutes=60, risk="LOW"),
    _rule("DAILY_TIANXIA", "天下识君", "DAILY", "天下识君", min_level=50, cultivation=0, equipment=0, pets=0, minutes=30, risk="LOW", team="按任务要求单人或组队完成"),
    _rule("DAILY_SEAL", "封妖", "DAILY", "封妖", min_level=60, cultivation=8, equipment=4, pets=1, minutes=30, risk="MEDIUM"),
    _rule("DAILY_BUSINESS", "跑商", "DAILY", "跑商", min_level=40, cultivation=0, equipment=0, pets=0, minutes=45, risk="LOW", team="各账号单独完成，需要加入帮派"),
    _rule("NORMAL_WUJI", "乌鸡国", "NORMAL_DUNGEON", "乌鸡国", min_level=50, cultivation=5, equipment=3, pets=1, minutes=60, risk="LOW"),
    _rule("NORMAL_SHUILU", "水陆大会", "NORMAL_DUNGEON", "水陆大会", min_level=50, cultivation=6, equipment=3, pets=1, minutes=60, risk="LOW"),
    _rule("NORMAL_SHIHOU", "石猴授徒", "NORMAL_DUNGEON", "石猴授徒", min_level=60, cultivation=8, equipment=4, pets=1, minutes=50, risk="MEDIUM"),
    _rule("NORMAL_QIANSHI", "前世今生2", "NORMAL_DUNGEON", "前世今生2", min_level=70, cultivation=9, equipment=4, pets=1, minutes=75, risk="MEDIUM"),
    _rule("NORMAL_HOUWANG", "猴王出世", "NORMAL_DUNGEON", "猴王出世", min_level=50, cultivation=6, equipment=3, pets=1, minutes=60, risk="LOW"),
    _rule("NORMAL_QITIAN", "齐天大圣", "NORMAL_DUNGEON", "齐天大圣", min_level=80, cultivation=10, equipment=4, pets=1, minutes=70, risk="MEDIUM"),
    _rule("NORMAL_DANAO", "大闹天宫", "NORMAL_DUNGEON", "大闹天宫", min_level=100, cultivation=12, equipment=5, pets=1, minutes=90, risk="HIGH"),
    _rule("NORMAL_CHECHI", "车迟斗法", "NORMAL_DUNGEON", "车迟斗法", min_level=70, cultivation=9, equipment=4, pets=1, minutes=75, risk="MEDIUM"),
    _rule("NORMAL_PINGDING", "平顶山", "NORMAL_DUNGEON", "平顶山", min_level=70, cultivation=9, equipment=4, pets=1, minutes=70, risk="MEDIUM"),
    _rule("NORMAL_QIJUE", "七绝山", "NORMAL_DUNGEON", "七绝山", min_level=80, cultivation=10, equipment=4, pets=1, minutes=75, risk="MEDIUM"),
    _rule("HERO_TONGTIAN", "通天河", "HERO_DUNGEON", "通天河", min_level=80, cultivation=12, equipment=5, pets=1, minutes=90, risk="HIGH"),
    _rule("HERO_HONGHAIER", "红孩儿", "HERO_DUNGEON", "红孩儿", min_level=80, cultivation=11, equipment=5, pets=1, minutes=75, risk="HIGH"),
    _rule("HERO_WUDIDONG", "无底洞副本", "HERO_DUNGEON", "无底洞副本", min_level=80, cultivation=12, equipment=5, pets=1, minutes=90, risk="HIGH"),
    _rule("HERO_SHUILU", "侠士水陆大会", "HERO_DUNGEON", "侠士水陆", min_level=60, cultivation=10, equipment=4, pets=1, minutes=80, risk="MEDIUM"),
    _rule("HERO_JINDOU", "金兜洞兕大王", "HERO_DUNGEON", "金兜洞", min_level=80, cultivation=12, equipment=5, pets=1, minutes=100, risk="HIGH"),
    _rule(
        "CHALLENGE_TIANGANG_DISHA", "天罡地煞", "HERO_DUNGEON", "天罡 地煞",
        min_level=109, cultivation=15, equipment=6, pets=1, minutes=120,
        risk="HIGH", team="五人战斗队伍，需具备稳定指挥、恢复和点杀能力",
        sect="五开需具备输出、恢复、控制与抗性分工",
    ),
    _rule("WEEKEND_CIXIN", "慈心渡鬼", "WEEKEND", "慈心渡鬼", min_level=30, cultivation=0, equipment=0, pets=0, minutes=90, risk="LOW"),
    _rule("WEEKEND_KEJU", "科举大赛", "WEEKEND", "科举", min_level=10, cultivation=0, equipment=0, pets=0, minutes=60, risk="LOW", team="各账号单独答题"),
    _rule("WEEKEND_SECT", "门派闯关", "WEEKEND", "门派闯关", min_level=40, cultivation=8, equipment=4, pets=1, minutes=120, risk="MEDIUM"),
    _rule("WEEKEND_RAINBOW", "彩虹争霸赛", "WEEKEND", "彩虹争霸赛", min_level=40, cultivation=8, equipment=4, pets=1, minutes=120, risk="MEDIUM"),
    _rule("WEEKEND_CHANGAN", "长安保卫战", "WEEKEND", "长安保卫战", min_level=30, cultivation=9, equipment=4, pets=1, minutes=120, risk="MEDIUM"),
    _rule("WEEKEND_WENYUN", "文韵墨香", "WEEKEND", "文韵墨香", min_level=30, cultivation=7, equipment=3, pets=1, minutes=120, risk="LOW"),
    _rule("WEEKEND_LINGDANG", "降妖伏魔（铃铛）", "WEEKEND", "降妖伏魔", min_level=40, cultivation=8, equipment=4, pets=1, minutes=120, risk="MEDIUM"),
    # V2 schedule rules use exact activity_code links.  Unknown requirements stay
    # at zero and the engine still refuses a formal recommendation when no
    # traceable guide document is available.
    _rule("WEEKLY_PALACE_THIEF", "皇宫飞贼", "DAILY", "皇宫飞贼", min_level=0, cultivation=0, equipment=0, pets=0, minutes=120, risk="LOW"),
    _rule("WEEKLY_MIAOSHOU", "妙手仁心", "DAILY", "妙手仁心", min_level=0, cultivation=0, equipment=0, pets=0, minutes=150, risk="LOW"),
    _rule("WEEKLY_TIANXIA_FOOD", "天下美食", "DAILY", "天下美食", min_level=0, cultivation=0, equipment=0, pets=0, minutes=130, risk="LOW"),
    _rule("WEEKLY_STARS", "天降辰星", "DAILY", "天降辰星", min_level=0, cultivation=0, equipment=0, pets=0, minutes=120, risk="MEDIUM"),
    _rule("WEEKLY_GUILD_MAZE", "帮派迷宫", "WEEKEND", "帮派迷宫", min_level=0, cultivation=0, equipment=0, pets=0, minutes=120, risk="MEDIUM"),
    _rule("WEEKLY_SPRING", "春色满园", "DAILY", "春色满园", min_level=0, cultivation=0, equipment=0, pets=0, minutes=90, risk="LOW"),
    _rule("WEEKLY_DRILL", "校场演兵", "DAILY", "校场演兵", min_level=0, cultivation=0, equipment=0, pets=0, minutes=90, risk="MEDIUM"),
    _rule("WEEKLY_MIAOFA", "妙法慧心", "DAILY", "妙法慧心", min_level=0, cultivation=0, equipment=0, pets=0, minutes=90, risk="LOW"),
    _rule("WEEKLY_LURE_DEMON", "巧诱妖灵", "DAILY", "巧诱妖灵", min_level=0, cultivation=0, equipment=0, pets=0, minutes=90, risk="LOW"),
    _rule("WEEKLY_TIANLAI", "天籁之音", "DAILY", "天籁之音", min_level=0, cultivation=0, equipment=0, pets=0, minutes=90, risk="LOW"),
    _rule("WEEKLY_GUILD_BUILD", "帮派竞赛建设", "WEEKEND", "帮派竞赛建设", min_level=0, cultivation=0, equipment=0, pets=0, minutes=120, risk="MEDIUM"),
    _rule("WEEKLY_GUILD_CONTEST", "帮派竞赛", "WEEKEND", "帮派竞赛", min_level=0, cultivation=0, equipment=0, pets=0, minutes=120, risk="MEDIUM"),
    _rule("WEEKLY_DREAM", "寻梦追忆", "WEEKEND", "寻梦追忆", min_level=0, cultivation=0, equipment=0, pets=0, minutes=120, risk="MEDIUM"),
    _rule("WEEKEND_HERO_TOURNAMENT", "英雄大会", "WEEKEND", "英雄大会", min_level=0, cultivation=0, equipment=0, pets=0, minutes=120, risk="HIGH"),
    _rule("WEEKLY_GUILD_FLAG", "帮派夺旗赛", "WEEKEND", "帮派夺旗", min_level=0, cultivation=0, equipment=0, pets=0, minutes=120, risk="HIGH"),
    _rule("ALLDAY_ARTIFACT", "神器任务", "DAILY", "神器任务", min_level=0, cultivation=0, equipment=0, pets=0, minutes=90, risk="MEDIUM"),
    _rule("ALLDAY_DUNGEON", "副本任务", "DAILY", "副本任务", min_level=0, cultivation=0, equipment=0, pets=0, minutes=90, risk="MEDIUM"),
    _rule("ALLDAY_THEATER", "奇遇看戏", "DAILY", "奇遇 看戏", min_level=0, cultivation=0, equipment=0, pets=0, minutes=90, risk="MEDIUM"),
    _rule("ALLDAY_OFFICIAL", "官职", "DAILY", "官职任务", min_level=0, cultivation=0, equipment=0, pets=0, minutes=60, risk="LOW"),
    _rule("ALLDAY_ESCORT", "押镖", "DAILY", "押镖", min_level=0, cultivation=0, equipment=0, pets=0, minutes=60, risk="LOW"),
    _rule("ALLDAY_SEVEN_STONE", "七色玲珑石", "DAILY", "七色玲珑石", min_level=0, cultivation=0, equipment=0, pets=0, minutes=60, risk="LOW"),
    _rule("ECON_STALL", "摆摊与库存变现", "DAILY", "摆摊 物品变现", min_level=0, cultivation=0, equipment=0, pets=0, minutes=30, risk="LOW", team="仅检查辅助/摆摊账号，不检查战斗队伍", sect="无需战斗门派要求"),
    _rule("ECON_PRICE", "历史价格观察", "DAILY", "摆摊 价格记录", min_level=0, cultivation=0, equipment=0, pets=0, minutes=15, risk="LOW", team="使用用户自己的历史价格样本", sect="无需战斗门派要求"),
    _rule("GROWTH_CULTIVATION", "修炼短板补齐", "DAILY", "109五开 修炼", min_level=109, cultivation=0, equipment=0, pets=0, minutes=0, risk="LOW"),
    _rule("GROWTH_EQUIPMENT", "装备完整度提升", "DAILY", "109五开 装备提升", min_level=109, cultivation=0, equipment=0, pets=0, minutes=0, risk="MEDIUM"),
    _rule("GROWTH_PET", "任务宝宝完整度提升", "DAILY", "109五开 宝宝培养", min_level=109, cultivation=0, equipment=0, pets=0, minutes=0, risk="MEDIUM"),
)


ACTIVITY_SOURCE_FALLBACKS: dict[str, tuple[str, ...]] = {
    "ECON_STALL": ("摆摊", "库存", "物品变现"),
    "ECON_PRICE": ("价格", "摆摊"),
    "GROWTH_CULTIVATION": ("修炼", "109五开"),
    "GROWTH_EQUIPMENT": ("装备", "符石"),
    "GROWTH_PET": ("宝宝", "召唤兽"),
}


def sync_default_activity_rules(
    analysis_repository: AnalysisRepository,
    knowledge_repository: Any,
) -> dict[str, int]:
    analysis_repository.upsert_activity_rules(DEFAULT_ACTIVITY_RULES)
    resolved = 0
    unresolved = 0
    for rule in DEFAULT_ACTIVITY_RULES:
        source: Mapping[str, Any] = {}
        queries = (rule["source_query"],) + ACTIVITY_SOURCE_FALLBACKS.get(
            rule["activity_code"], ()
        )
        for query in queries:
            results = knowledge_repository.search_knowledge(query, limit=5)
            if results:
                source = results[0]
                break
        analysis_repository.update_activity_source(rule["activity_code"], source)
        if source.get("document_id"):
            resolved += 1
        else:
            unresolved += 1
    return {"rules": len(DEFAULT_ACTIVITY_RULES), "resolved": resolved, "unresolved": unresolved}


def _core_cultivation(snapshot: Mapping[str, Any]) -> int | None:
    cultivation = snapshot.get("cultivation") or {}
    offense_values = [
        value for value in (
            cultivation.get("attack_cultivation"),
            cultivation.get("spell_cultivation"),
        ) if value is not None
    ]
    defense_values = [
        value for value in (
            cultivation.get("defense_cultivation"),
            cultivation.get("resistance_cultivation"),
        ) if value is not None
    ]
    if not offense_values or not defense_values:
        return None
    return int(min(max(offense_values), min(defense_values)))


class ActivityRecommendationEngine:
    def __init__(
        self,
        account_repository: GrowthRepository,
        analysis_repository: AnalysisRepository,
    ):
        self.account_repository = account_repository
        self.analysis_repository = analysis_repository

    @staticmethod
    def _status(score: int, shortfalls: Sequence[str], *, hard_fail: bool = False) -> str:
        if hard_fail or score < 45:
            return "NOT_RECOMMENDED"
        if shortfalls or score < 80:
            return "CONDITIONAL"
        return "RECOMMENDED"

    @staticmethod
    def _result(
        rule: Mapping[str, Any],
        *,
        domain: str,
        score: int,
        strengths: list[str],
        shortfalls: list[str],
        reason: str,
        preparation_cost: str,
        improvement_effect: str,
        hard_fail: bool = False,
    ) -> dict[str, Any]:
        score = max(0, min(100, int(score)))
        status = ActivityRecommendationEngine._status(
            score, shortfalls, hard_fail=hard_fail
        )
        return {
            "activity_rule_id": int(rule["activity_rule_id"]),
            "activity_code": str(rule["activity_code"]),
            "activity_name": rule["activity_name"],
            "activity_type": rule["activity_type"],
            "activity_type_label": RECOMMENDATION_DOMAIN_LABELS[domain],
            "recommendation_domain": domain,
            "status": status,
            "status_label": RECOMMENDATION_STATUS_LABELS[status],
            "score": score,
            "reason": reason,
            "strengths": strengths,
            "shortfalls": shortfalls,
            "preparation_cost": preparation_cost,
            "improvement_effect": improvement_effect,
            "risk_level": rule["risk_level"],
            "requirements": {
                "level": rule["level_requirement"],
                "team": rule["team_requirement"],
                "sect": rule["sect_requirement"],
                "cultivation": rule["cultivation_requirement"],
                "pet": rule["pet_requirement"],
                "equipment": rule["equipment_requirement"],
                "time": rule["time_requirement"],
            },
            "source_document_id": rule["source_document_id"],
            "source_file_name": rule["source_file_name"],
            "source_position": rule["source_position"],
            "source_snippet": rule["source_snippet"],
            "guide_count": 1 if rule["source_document_id"] else 0,
            "model_used": "本地结构化规则引擎（未调用DeepSeek）",
        }

    def _economic_result(
        self,
        rule: Mapping[str, Any],
        auxiliary_states: Sequence[Mapping[str, Any]],
        goal: str,
    ) -> dict[str, Any]:
        strengths: list[str] = []
        shortfalls: list[str] = []
        score = 70
        hard_fail = not bool(rule["source_document_id"])
        if hard_fail:
            shortfalls.append("没有可追溯攻略来源，不能形成正式经济建议")
            score = 0
        if auxiliary_states:
            names = [str(item["account"].get("character_name") or "辅助账号") for item in auxiliary_states]
            strengths.append("已识别辅助/摆摊账号：" + "、".join(names))
            score += 10
        else:
            shortfalls.append("未识别到辅助或摆摊账号，无法判断库存经营条件")
            score -= 25
        prices = self.analysis_repository.list_price_records(status="ACTIVE", limit=5000)
        usable_prices = [row for row in prices if str(row.get("credibility_grade")) in {"A", "B", "C"}]
        if len(usable_prices) >= 5:
            strengths.append(f"已有{len(usable_prices)}条可用历史价格样本")
            score += 8
        else:
            shortfalls.append(f"可用历史价格样本仅{len(usable_prices)}条，不能据此精准判断行情")
            score -= 15
        resource_known = any(
            bool((item.get("snapshot") or {}).get("resources"))
            for item in auxiliary_states
        )
        if resource_known:
            strengths.append("辅助账号已保存资源资料，可比较自用与变现")
        else:
            shortfalls.append("辅助账号库存或游戏币资料未记录完整")
            score -= 10
        if any(word in goal for word in ("收益", "赚钱", "变现", "游戏币")):
            score += 5
        return self._result(
            rule,
            domain="ECONOMIC",
            score=score,
            strengths=strengths,
            shortfalls=shortfalls,
            reason=(
                "只依据辅助号、库存资源和用户历史价格判断；"
                "5号不参与装备、宝宝和修炼的战斗培养评分。"
            ),
            preparation_cost=(
                "优先整理库存和补充真实成交/摆摊观察；不默认追加人民币投入。"
            ),
            improvement_effect=(
                "资料补齐后可更可靠地比较继续自用、内部流转与出售变现。"
            ),
            hard_fail=hard_fail,
        )

    def _growth_result(
        self,
        rule: Mapping[str, Any],
        combat_states: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        strengths: list[str] = []
        shortfalls: list[str] = []
        score = 70
        hard_fail = not bool(rule["source_document_id"])
        code = str(rule["activity_code"])
        if hard_fail:
            shortfalls.append("没有对应攻略来源，不能把养成方向当正式建议")
            score = 0
        if len(combat_states) == 5:
            strengths.append("已按1、2、3、4、6号五个参战账号分析")
        else:
            shortfalls.append(f"当前可识别参战账号为{len(combat_states)}个")
            score -= 25
        if code == "GROWTH_CULTIVATION":
            values = [
                _core_cultivation(item.get("snapshot") or {})
                for item in combat_states
            ]
            known = [value for value in values if value is not None]
            if len(known) != len(combat_states):
                shortfalls.append("部分参战账号缺少攻/法修或双抗数字")
                score -= 12
            if known:
                strengths.append(
                    f"已读取{len(known)}个参战账号的核心修炼，最低记录值为{min(known)}"
                )
                if len(set(known)) > 1:
                    shortfalls.append("参战账号修炼存在梯度，适合优先补最低项")
                    score += 12
            effect = "补齐最低修炼后，再按最新快照重新比较队伍短板和副本适配。"
        elif code == "GROWTH_EQUIPMENT":
            counts = [
                len((item.get("snapshot") or {}).get("equipment") or [])
                for item in combat_states
            ]
            if counts:
                strengths.append(f"已读取五号装备摘要，最低记录{min(counts)}件")
                if min(counts) < 6:
                    shortfalls.append("至少一个参战账号的六部位装备资料或装备本身未完整")
                    score += 10
            effect = "补齐装备数字后可比较当前装备与目标装备差值，避免只按名称购买。"
        else:
            counts = [
                len((item.get("snapshot") or {}).get("pets") or [])
                for item in combat_states
            ]
            if counts and min(counts) >= 1:
                strengths.append("每个参战账号均有至少一只已记录宝宝")
            else:
                shortfalls.append("至少一个参战账号没有完整主宠资料")
                score += 10
            effect = "补齐主宠成长、资质、技能和宠装后，才能判断更换是否有真实提升。"
        return self._result(
            rule,
            domain="GROWTH",
            score=score,
            strengths=strengths,
            shortfalls=shortfalls,
            reason="根据当前最新确认快照与对应109攻略生成长期养成方向，不生成每日任务或打卡。",
            preparation_cost="先使用储备金、现有游戏币和可变现库存；具体成本没有价格依据时不猜。",
            improvement_effect=effect,
            hard_fail=hard_fail,
        )

    def recommend(self, group_id: int, user_goal: str) -> dict[str, Any]:
        goal = str(user_goal or "").strip()
        if not goal:
            raise ValidationError("请先填写当前目标")
        group = self.account_repository.get_group(group_id)
        if group is None:
            raise ValidationError("五开组合不存在")
        all_accounts = self.account_repository.list_accounts(group_id)
        all_states: list[dict[str, Any]] = []
        snapshot_ids: list[int] = []
        for account in all_accounts:
            snapshot = self.account_repository.get_latest_snapshot(int(account["account_id"]))
            if snapshot is not None:
                snapshot_ids.append(int(snapshot["snapshot_id"]))
            all_states.append({"account": account, "snapshot": snapshot})
        account_states = [
            item for item in all_states if is_combat_account(dict(item["account"]))
        ]
        auxiliary_states = [
            item for item in all_states if not is_combat_account(dict(item["account"]))
        ]
        accounts = [item["account"] for item in account_states]

        levels = [
            state["snapshot"].get("character", {}).get("level")
            for state in account_states if state["snapshot"] is not None
        ]
        known_levels = [int(value) for value in levels if value is not None]
        daily_minutes = group.get("daily_minutes")
        if daily_minutes is None:
            resource_minutes = [
                state["snapshot"].get("resources", {}).get("daily_minutes")
                for state in account_states if state["snapshot"] is not None
            ]
            known_minutes = [int(value) for value in resource_minutes if value is not None]
            daily_minutes = min(known_minutes) if known_minutes else None

        results: list[dict[str, Any]] = []
        for rule in self.analysis_repository.list_activity_rules():
            domain = recommendation_domain(rule)
            if domain == "ECONOMIC":
                results.append(
                    self._economic_result(rule, auxiliary_states, goal)
                )
                continue
            if domain == "GROWTH":
                results.append(self._growth_result(rule, account_states))
                continue
            strengths: list[str] = []
            shortfalls: list[str] = []
            score = 100
            hard_fail = False

            if not rule["source_document_id"]:
                shortfalls.append("当前规则没有可追溯攻略来源，不能形成正式推荐")
                hard_fail = True
                score = 0
            if len(accounts) == 5:
                strengths.append("已录入完整五开组合")
            else:
                shortfalls.append(f"当前只录入{len(accounts)}个账号，无法完整判断五开")
                score -= 35
                if len(accounts) < 3:
                    hard_fail = True
            if len(known_levels) != len(accounts):
                shortfalls.append("部分角色缺少等级资料")
                score -= 20
            elif known_levels and min(known_levels) < int(rule["min_level"]):
                shortfalls.append(
                    f"全队最低等级为{min(known_levels)}，低于规则要求{rule['min_level']}"
                )
                score -= 60
                hard_fail = True
            elif known_levels:
                strengths.append(f"全队等级满足要求，最低等级{min(known_levels)}")

            sects = [state["account"].get("sect", "").strip() for state in account_states]
            if len(sects) == len(accounts) and all(sects):
                strengths.append("五个角色门派资料完整，可判断队伍分工")
            else:
                shortfalls.append("部分角色门派未填写，队伍分工判断受限")
                score -= 10

            cultivations = [
                _core_cultivation(state["snapshot"])
                for state in account_states if state["snapshot"] is not None
            ]
            if int(rule["min_core_cultivation"]) > 0:
                if len(cultivations) != len(accounts) or any(value is None for value in cultivations):
                    shortfalls.append("部分角色缺少攻修或双抗资料")
                    score -= 20
                elif min(cultivations) < int(rule["min_core_cultivation"]):
                    shortfalls.append(
                        f"队伍核心修炼最低为{min(cultivations)}，建议至少{rule['min_core_cultivation']}"
                    )
                    score -= 25
                else:
                    strengths.append(f"核心修炼满足建议，队伍最低为{min(cultivations)}")

            equipment_counts = [
                len(state["snapshot"].get("equipment", []))
                for state in account_states if state["snapshot"] is not None
            ]
            if int(rule["min_equipment_count"]) > 0:
                if len(equipment_counts) != len(accounts) or min(equipment_counts, default=0) < int(rule["min_equipment_count"]):
                    shortfalls.append(
                        f"至少一个角色的装备摘要少于{rule['min_equipment_count']}件，需先核对生存和输出"
                    )
                    score -= 20
                else:
                    strengths.append("全队装备摘要数量达到规则要求")

            pet_counts = [
                len(state["snapshot"].get("pets", []))
                for state in account_states if state["snapshot"] is not None
            ]
            if int(rule["min_pet_count"]) > 0:
                if len(pet_counts) != len(accounts) or min(pet_counts, default=0) < int(rule["min_pet_count"]):
                    shortfalls.append("至少一个角色没有可用任务宝宝摘要")
                    score -= 20
                else:
                    strengths.append("每个角色均有可用宝宝摘要")

            accessory_counts = []
            pet_equipment_counts = []
            for state in account_states:
                snapshot = state.get("snapshot") or {}
                slots = {
                    {"配饰": "佩饰"}.get(str(item.get("slot") or ""), str(item.get("slot") or ""))
                    for item in snapshot.get("equipment") or []
                }
                accessory_counts.append(len(slots.intersection({"戒指", "耳饰", "佩饰", "手镯"})))
                pet_equipment_counts.append(len(snapshot.get("pet_equipment") or []))
            if accessory_counts and min(accessory_counts) > 0:
                strengths.append(f"全队已记录灵饰，最低每号{min(accessory_counts)}件")
            elif str(rule.get("risk_level") or "LOW") in {"MEDIUM", "HIGH"}:
                shortfalls.append("至少一个角色没有灵饰记录，高难适配结论需保留条件")
                score -= 10
            if pet_equipment_counts and min(pet_equipment_counts) > 0:
                strengths.append(f"全队已记录宝宝装备，最低每号{min(pet_equipment_counts)}件")
            elif str(rule.get("risk_level") or "LOW") in {"MEDIUM", "HIGH"}:
                shortfalls.append("至少一个角色没有宝宝装备记录，无法确认主宠输出与生存")
                score -= 10

            if daily_minutes is None:
                shortfalls.append("未填写每日可用时间，无法确认时间是否充足")
                score -= 10
            elif int(daily_minutes) < int(rule["estimated_minutes"]):
                shortfalls.append(
                    f"每日可用时间{daily_minutes}分钟，低于该内容建议预留{rule['estimated_minutes']}分钟"
                )
                score -= 15
            else:
                strengths.append("当前可用时间覆盖规则建议时长")

            goal_bonus = 0
            if any(word in goal for word in ("低成本", "自产", "省钱")):
                goal_bonus = 8 if rule["risk_level"] == "LOW" else -5
            elif any(word in goal for word in ("成长", "提升", "保值")):
                goal_bonus = 5 if rule["activity_type"] in {"NORMAL_DUNGEON", "HERO_DUNGEON"} else 0
            elif any(word in goal for word in ("资源", "赚钱", "收益")):
                goal_bonus = 5 if rule["activity_type"] in {"DAILY", "WEEKEND"} else 0
            score = max(0, min(100, score + goal_bonus))

            if hard_fail or score < 45:
                status = "NOT_RECOMMENDED"
            elif shortfalls or score < 80:
                status = "CONDITIONAL"
            else:
                status = "RECOMMENDED"
            if shortfalls:
                preparation_cost = "现金成本待询价；先补录或补齐：" + "；".join(shortfalls[:3])
            else:
                preparation_cost = "无需为了参与该内容先新增现金投入；仍需按攻略准备常规消耗。"
            reason = (
                f"根据五开组合全部{len(accounts)}个账号、已记录快照和目标“{goal}”进行规则匹配；"
                f"当前评分{score}，结论为{RECOMMENDATION_STATUS_LABELS[status]}。"
            )
            results.append(
                {
                    "activity_rule_id": int(rule["activity_rule_id"]),
                    "activity_code": str(rule["activity_code"]),
                    "activity_name": rule["activity_name"],
                    "activity_type": rule["activity_type"],
                    "activity_type_label": RECOMMENDATION_DOMAIN_LABELS["COMBAT"],
                    "recommendation_domain": "COMBAT",
                    "status": status,
                    "status_label": RECOMMENDATION_STATUS_LABELS[status],
                    "score": score,
                    "reason": reason,
                    "strengths": strengths,
                    "shortfalls": shortfalls,
                    "preparation_cost": preparation_cost,
                    "risk_level": rule["risk_level"],
                    "requirements": {
                        "level": rule["level_requirement"],
                        "team": rule["team_requirement"],
                        "sect": rule["sect_requirement"],
                        "cultivation": rule["cultivation_requirement"],
                        "pet": rule["pet_requirement"],
                        "equipment": rule["equipment_requirement"],
                        "time": rule["time_requirement"],
                    },
                    "source_document_id": rule["source_document_id"],
                    "source_file_name": rule["source_file_name"],
                    "source_position": rule["source_position"],
                    "source_snippet": rule["source_snippet"],
                    "guide_count": 1 if rule["source_document_id"] else 0,
                    "model_used": "本地结构化规则引擎（未调用DeepSeek）",
                    "improvement_effect": (
                        "补齐已确认短板后可重新计算匹配分；"
                        "未记录字段不会被当作已存在问题。"
                    ),
                }
            )
        status_order = {"RECOMMENDED": 0, "CONDITIONAL": 1, "NOT_RECOMMENDED": 2}
        results.sort(key=lambda item: (status_order[item["status"]], -item["score"], item["activity_name"]))
        run_status = "COMPLETED" if results else "BLOCKED"
        run_id = self.analysis_repository.save_activity_recommendations(
            group_id=group_id,
            user_goal=goal,
            snapshot_ids=snapshot_ids,
            status=run_status,
            results=results,
        )
        return {
            "recommendation_run_id": run_id,
            "group": group,
            "user_goal": goal,
            "snapshot_ids": snapshot_ids,
            "snapshot_signature": "|".join(str(value) for value in snapshot_ids),
            "combat_account_count": len(account_states),
            "auxiliary_account_count": len(auxiliary_states),
            "model_used": "本地结构化规则引擎（未调用DeepSeek）",
            "results": results,
            "counts": {
                code: sum(1 for item in results if item["status"] == code)
                for code in RECOMMENDATION_STATUS_LABELS
            },
        }
