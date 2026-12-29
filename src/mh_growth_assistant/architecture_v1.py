from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from .combat_assets import CombatAssetRepository


QUERY_TYPES = {
    "ACCOUNT", "ACCOUNT_DIAGNOSTIC", "TEAM_ANALYSIS", "KNOWLEDGE",
    "KNOWLEDGE_QUERY", "KNOWLEDGE_GAP_SEARCH", "CALCULATION", "PRICE",
    "INVESTMENT", "INVESTMENT_ANALYSIS", "ACTIVITY_RECOMMENDATION",
    "EQUIPMENT_DECISION", "PET_DECISION", "DOCUMENT_ADAPTATION_ANALYSIS",
    "ASSET_REFERENCE",
}
ASSET_TYPES = {"EQUIPMENT", "PET", "PET_EQUIPMENT", "ITEM", "OTHER"}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _loads(value: Any, default: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value))
    except (TypeError, ValueError):
        return default


def _fingerprint(value: Any) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class QueryRoute:
    primary_type: str
    required_sources: tuple[str, ...]
    optional_sources: tuple[str, ...] = ()
    needs_model: bool = True
    reason: str = ""
    planner_required: bool = False
    analysis_modes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "primary_type": self.primary_type,
            "required_sources": list(self.required_sources),
            "optional_sources": list(self.optional_sources),
            "needs_model": self.needs_model,
            "reason": self.reason,
            "planner_required": self.planner_required,
            "analysis_modes": list(self.analysis_modes),
        }


class QueryRouter:
    """Deterministic evidence router used before any knowledge lookup.

    It deliberately selects the smallest set of stores.  Account fact queries
    never trigger a guide-library scan, while calculations always go through
    the reviewed formula engine.
    """

    _price = ("价格", "多少钱", "估价", "行情", "摆摊", "成交", "便宜", "捡漏")
    _calculation = ("计算", "差值", "提升多少", "总伤", "公式", "折算", "属性价值")
    _investment = (
        "投资", "回本", "投入产出", "ROI", "购买", "买不买", "值得买", "现金流",
        "需要更换", "更换吗", "是否需要更换", "卖掉还是", "卖还是", "自己用",
    )
    _knowledge = ("攻略", "规则", "玩法", "副本", "活动", "适合做什么", "怎么打")
    _knowledge_query = (
        "技能效果", "什么效果", "有什么效果", "是什么", "什么意思",
        "介绍一下", "装备规则", "特效", "特技", "召唤兽技能",
        "人物技能", "门派介绍", "玩法说明", "资料查询",
    )
    _account_diagnostic = (
        "缺少什么资料", "还缺什么资料", "资料完整度", "哪些字段没有",
        "缺哪些字段", "账号检查", "数据缺口", "资料缺失", "缺失资料",
    )
    _account_attribute_summary = (
        "哪些号没有补充属性", "哪些账号没有补充属性", "还有哪些号没有补充属性",
        "还有哪些账号没有补充属性", "哪些号还没补属性", "哪些账号还没补属性",
        "还有哪些号没补属性", "还有哪些账号没补属性", "哪些号属性没补齐",
        "哪些账号属性没补齐", "还有哪些号属性没补齐", "还有哪些账号属性没补齐",
    )
    _missing_attribute_scope = (
        "哪些号", "哪些账号", "哪个号", "哪个账号", "哪几个号", "哪几个账号",
        "几个号", "几个账号", "还有谁", "谁还", "谁的", "哪些角色",
    )
    _missing_attribute_signal = (
        "没有", "没", "缺", "不全", "不完整", "还差", "尚未",
        "未补", "没补", "未录入", "没录入", "未填写", "没填",
        "未齐", "未完成",
    )
    _character_attribute_subject = (
        "人物属性", "角色属性", "人物的属性", "角色的属性", "人物面板",
        "角色面板", "面板属性", "属性资料", "属性数据", "面板数据",
        "面板信息", "人物资料", "角色资料", "人物信息", "角色信息",
        "人物数据", "角色数据",
    )
    _account = ("账号", "属性", "装备", "宝宝", "宠物", "修炼", "资源", "仓库", "当前状态")
    _team_analysis = (
        "五开", "整体情况", "当前阶段", "最大问题", "最大短板", "短板",
        "发展方向", "养号路线", "逐个账号", "每个账号", "继续停109",
        "考虑129", "停109还是", "全队培养", "五开规划", "长期规划",
        "未来三个月", "三个月规划", "三个月路线", "阶段路线",
    )
    _complex_planning = (
        "卖宝宝换修炼", "卖装备换修炼", "卖掉换", "机会成本", "哪个更划算",
        "还是更划算", "更划算", "方案对比", "比较方案", "vs", "VS",
    )
    _activity_recommendation = (
        "哪些任务适合", "什么任务适合", "适合做什么任务", "任务适合我",
        "推荐任务", "推荐活动", "适合做哪些任务", "现在做什么任务",
        "今天适合做什么", "今天做什么", "明天适合做什么",
        "为什么天罡地煞不推荐", "为什么不推荐天罡地煞",
    )
    _equipment_decision = (
        "适合买哪个号", "适合哪个号", "给哪个号", "哪个号能用",
        "适合谁用", "谁能用", "分配给哪个号", "买给哪个号",
    )
    _equipment_reallocation = (
        "重新分配装备", "装备重新分配", "装备分配", "分配装备",
        "调配装备", "装备调配", "装备错配", "装备是否合理",
        "装备有没有不合理", "装备有不合理", "装备合理吗",
    )
    _purchase_decision = (
        "值得买吗", "值不值得买", "是否值得买", "能买吗", "适合买",
        "购买建议", "买不买", "值多少钱",
    )
    _document_adaptation = (
        "方案", "攻略", "规划文档", "路线文档", "终极方案", "V7", "v7",
    )
    _document_fit = (
        "适合执行", "是否适合", "适配", "匹配账号", "对照账号", "符合当前",
    )
    _team_priority_compare = (
        "哪个账号最需要", "哪个号最需要", "谁最需要优先", "哪个账号优先",
        "哪个号优先", "优先提升哪个账号", "优先提升哪个号", "逐号比较",
    )
    _warehouse_use = (
        "仓库里面哪些资源可以利用", "仓库哪些资源可以利用", "仓库资源可以利用",
        "仓库有什么能用", "库存哪些可以利用", "库存资源可以利用",
    )
    _solution_action = (
        "提升", "优化", "调整", "怎么配", "如何配", "配好", "配齐",
        "是否值得", "值不值得", "最大化利用", "投资", "购买",
    )
    _equipment_subject = (
        "装备", "武器", "衣服", "头盔", "发钗", "项链", "腰带", "鞋子",
        "灵饰", "戒指", "耳饰", "佩饰", "手镯", "符石", "开孔", "宝石",
    )
    _pet_subject = ("宝宝", "宠物", "召唤兽", "主宠", "须弥", "攻宠", "法宠")

    @classmethod
    def _is_missing_account_attribute_query(cls, text: str) -> bool:
        """Recognize natural paraphrases of “which accounts lack panel facts”.

        This intentionally uses composable semantic signals rather than a
        growing list of complete sentences.  All three groups are required so
        generic team-analysis questions containing only “五开/账号/属性” do
        not get downgraded to a diagnostic summary.
        """

        has_scope = any(token in text for token in cls._missing_attribute_scope)
        has_missing = any(token in text for token in cls._missing_attribute_signal)
        has_subject = any(token in text for token in cls._character_attribute_subject)
        if not has_subject:
            has_subject = "属性" in text and any(
                token in text for token in ("账号", "号的", "角色", "人物", "面板")
            )
        return has_scope and has_missing and has_subject

    def route(self, question: str) -> QueryRoute:
        text = re.sub(r"\s+", "", str(question or ""))
        if any(token in text for token in ("搜索所有", "搜索全部", "搜索装备大全", "搜索召唤兽大全", "建立资料库")):
            return QueryRoute(
                "KNOWLEDGE_GAP_SEARCH", ("confirmed_knowledge",),
                ("official_web", "player_guides"), False,
                "知识建设请求必须先查本地，再由用户确认外部搜索范围",
            )
        if (
            any(token in text for token in self._account_attribute_summary)
            or self._is_missing_account_attribute_query(text)
        ):
            return QueryRoute(
                "ACCOUNT_DIAGNOSTIC", ("account_current",), (), False,
                "询问哪些账号尚未补齐人物属性时，只返回账号清单和关键缺口，不调用大模型",
                False,
                ("MISSING_ACCOUNT_SUMMARY",),
            )
        if any(token in text for token in self._account_diagnostic):
            return QueryRoute(
                "ACCOUNT_DIAGNOSTIC", ("account_current",), (), False,
                "账号资料完整度问题直接调用结构化诊断服务，不调用大模型",
            )
        concise_team_shortfall = (
            "短板" in text
            and any(token in text for token in ("五开", "全队", "队伍"))
            and any(token in text for token in ("查看", "直接告诉", "最新快照", "最新事实"))
            and not any(
                token in text
                for token in (
                    "下一步", "怎么提升", "如何提升", "提升方案", "优化方案",
                    "投资", "预算", "购买", "未来", "三个月", "路线", "规划",
                )
            )
        )
        if concise_team_shortfall:
            return QueryRoute(
                "TEAM_ANALYSIS", ("account_current", "level_guides"), (), False,
                "当前短板查看只需读取最新确认事实并做确定性排序，不需要生成完整投资方案",
                False,
                ("CONCISE_TEAM_SHORTFALL",),
            )
        document_adaptation = (
            any(token in text for token in self._document_adaptation)
            and any(token in text for token in self._document_fit)
            and any(token in text for token in ("我的", "账号", "五开", "当前"))
        )
        if document_adaptation:
            return QueryRoute(
                "TEAM_ANALYSIS",
                (
                    "account_current", "document_requirements", "level_guides",
                    "investment_history",
                ),
                ("price_samples", "game_rules", "historical_ai_reference"),
                True,
                "方案/攻略/规划文档适配必须先提取文档要求，再与全部当前账号事实比较",
                True,
                ("DOCUMENT_ADAPTATION_ANALYSIS",),
            )
        if any(token in text for token in self._team_priority_compare):
            return QueryRoute(
                "TEAM_ANALYSIS",
                ("account_current", "level_guides", "investment_history"),
                ("price_samples", "game_rules", "historical_ai_reference"),
                True,
                "多账号优先级问题必须横向比较1、2、3、4、6号，并单列5号辅助定位",
                False,
                ("MULTI_ACCOUNT_PRIORITY",),
            )
        if any(token in text for token in self._warehouse_use) or (
            any(token in text for token in ("仓库", "库存"))
            and any(token in text for token in ("哪些资源", "可以利用", "能利用", "自用", "变现"))
        ):
            return QueryRoute(
                "INVESTMENT_ANALYSIS",
                (
                    "account_current", "warehouse_assets", "inventory",
                    "price_samples", "investment_history", "cash_flow",
                ),
                ("game_rules", "level_guides"),
                True,
                "仓库资源利用必须同时执行资产引用和投资比较，比较自用、备用与变现价值",
                True,
                ("ASSET_REFERENCE",),
            )
        knowledge_query = any(token in text for token in self._knowledge_query)
        knowledge_entity = any(
            token in text for token in (
                "高级必杀", "高级偷袭", "须弥真言", "召唤兽技能",
                "人物技能", "门派技能", "装备规则", "游戏规则",
            )
        )
        equipment_reference_query = (
            any(token in text for token in (
                "武器", "头盔", "发钗", "项链", "铠甲", "女衣", "腰带", "鞋子",
                "灵饰", "戒指", "耳饰", "佩饰", "手镯",
            ))
            and any(token in text for token in (
                "属性范围", "国标", "理论范围", "最高属性", "最低属性",
                "属性上限", "属性下限", "查询",
            ))
            and not any(token in text for token in (
                "我的", "账号", "适合买", "给哪个号", "购买", "投资", "价格",
            ))
        )
        guide_reference_query = (
            any(token in text for token in ("副本", "任务", "活动", "玩法"))
            and any(token in text for token in (
                "怎么做", "怎么玩", "流程", "领取条件", "开放条件", "有什么奖励", "攻略",
            ))
            and not any(token in text for token in (
                "我的", "账号", "五开", "适合", "推荐", "当前", "今天", "明天",
                "投资", "购买", "价格", "提升", "优化",
            ))
        )
        solution_intent = any(token in text for token in self._solution_action)
        analytical_markers = (
            "我的", "账号", "五开", "适合", "价格", *self._solution_action,
        )
        if (knowledge_query or knowledge_entity or equipment_reference_query or guide_reference_query) and not any(
            token in text for token in analytical_markers
        ):
            return QueryRoute(
                "KNOWLEDGE_QUERY", ("confirmed_knowledge", "reviewed_game_rules"), (), False,
                "资料定义或技能效果问题只读取已确认知识与规则，不加载账号快照",
            )
        equipment_subject = any(token in text for token in self._equipment_subject)
        pet_subject = any(token in text for token in self._pet_subject)
        equipment_reallocation_intent = (
            equipment_subject
            and (
                any(token in text for token in self._equipment_reallocation)
                or (
                    any(token in text for token in ("分配", "调配", "不合理", "错配", "互换"))
                    and any(token in text for token in ("我的", "账号", "角色", "五开", "所有"))
                )
            )
        )
        if equipment_reallocation_intent:
            return QueryRoute(
                "EQUIPMENT_DECISION",
                ("account_current", "team_assets", "game_rules", "formulas"),
                ("level_guides", "price_samples", "investment_history"),
                True,
                "现有装备合理性与重新分配必须读取全部当前装备，先校验角色兼容，再按同部位数字横向比较",
                True,
                ("EQUIPMENT_REALLOCATION", "ASSET_REFERENCE", "AI_SOLUTION_GENERATOR"),
            )
        equipment_configuration_intent = (
            equipment_subject
            and "分析" in text
            and any(token in text for token in ("组合", "搭配", "配置", "配好", "没配"))
        )
        if solution_intent or equipment_configuration_intent:
            if any(token in text for token in ("逐个账号", "每个账号", "分别账号", "逐号")):
                return QueryRoute(
                    "TEAM_ANALYSIS",
                    ("account_current", "level_guides", "investment_history"),
                    ("price_samples", "game_rules", "historical_ai_reference"),
                    True,
                    "逐账号提升或优化问题必须先横向读取全部账号，再生成团队方案",
                    False,
                    ("AI_SOLUTION_GENERATOR", "MULTI_ACCOUNT_PRIORITY"),
                )
            if equipment_subject:
                return QueryRoute(
                    "EQUIPMENT_DECISION",
                    ("account_current", "game_rules", "formulas"),
                    ("level_guides", "price_samples", "investment_history"),
                    True,
                    "装备、符石、灵饰或宝石的提升/优化问题必须进入装备决策并生成执行方案",
                    True,
                    ("AI_SOLUTION_GENERATOR",),
                )
            if pet_subject:
                return QueryRoute(
                    "PET_DECISION",
                    ("account_current", "game_rules", "price_samples"),
                    ("level_guides", "investment_history", "formulas"),
                    True,
                    "宝宝提升、配置或购买问题必须结合当前团队需求生成决策方案",
                    True,
                    ("AI_SOLUTION_GENERATOR",),
                )
            if "游戏币" in text and any(
                token in text for token in ("先提升谁", "先提升什么", "怎么分配", "如何分配")
            ):
                return QueryRoute(
                    "INVESTMENT",
                    (
                        "account_current", "investment_history", "cash_flow",
                        "price_samples", "formulas", "team_assets",
                    ),
                    ("game_rules", "level_guides", "historical_ai_reference"),
                    True,
                    "限定游戏币预算的全队投入问题必须比较账号、资金来源和机会成本",
                    True,
                    ("AI_SOLUTION_GENERATOR",),
                )
            if any(token in text for token in ("投资", "购买", "最大化利用")) or any(
                token in text for token in ("仓库", "库存", "资源", "游戏币")
            ):
                return QueryRoute(
                    "INVESTMENT_ANALYSIS",
                    ("account_current", "investment_history", "cash_flow", "price_samples"),
                    ("formulas", "team_assets", "game_rules", "level_guides"),
                    True,
                    "投资、购买或资源最大化利用问题必须进入投资比较并生成方案",
                    True,
                    ("AI_SOLUTION_GENERATOR",),
                )
            if "五开" in text or any(token in text for token in ("全队", "整体账号", "所有账号")):
                return QueryRoute(
                    "TEAM_ANALYSIS",
                    ("account_current", "level_guides", "investment_history"),
                    ("price_samples", "game_rules", "historical_ai_reference"),
                    True,
                    "五开提升或优化问题必须读取全队事实并生成团队方案",
                    False,
                    ("AI_SOLUTION_GENERATOR",),
                )
        explicit_slots = set(re.findall(r"(?<!\d)([1-6])号", text))
        analytical_account_request = (
            any(token in text for token in ("请分析", "告诉我", "是否", "应该", "怎么提升", "如何提升"))
            and any(token in text for token in self._account)
            and not any(token in text for token in self._price + self._calculation)
            and len(explicit_slots) != 1
        )
        contextual_activity = (
            any(token in text for token in self._activity_recommendation)
            or (
                any(token in text for token in ("今天", "明天", "当前", "现在"))
                and any(token in text for token in ("适合做什么", "做什么好", "能做什么"))
                and any(token in text for token in ("五开", "账号", "任务", "活动", "副本", "玩法"))
            )
            or (
                "不推荐" in text
                and any(token in text for token in ("天罡", "地煞", "副本", "任务", "活动", "玩法"))
            )
        )
        if contextual_activity:
            return QueryRoute(
                "ACTIVITY_RECOMMENDATION",
                ("account_current", "level_guides", "activity_rules"),
                ("investment_history", "price_samples"),
                True,
                "玩法适配问题必须比较五个参战账号、已审核攻略和活动门槛；5号只参与经济经营类判断",
            )
        pet_purchase = (
            any(token in text for token in ("宝宝", "宠物", "召唤兽", "主宠"))
            and any(token in text for token in self._purchase_decision)
        )
        if pet_purchase:
            return QueryRoute(
                "PET_DECISION",
                ("account_current", "game_rules", "price_samples"),
                ("level_guides", "investment_history", "formulas"),
                True,
                "宝宝购买决策必须比较技能、资质、成长、当前五开需求和可靠价格样本",
                True,
            )
        equipment_purchase = (
            any(token in text for token in (
                "装备", "武器", "衣服", "头盔", "发钗", "项链", "腰带", "鞋子", "灵饰",
            ))
            and any(token in text for token in self._purchase_decision)
        )
        if any(token in text for token in self._equipment_decision) or equipment_purchase:
            return QueryRoute(
                "EQUIPMENT_DECISION",
                ("account_current", "game_rules", "formulas"),
                ("level_guides", "price_samples", "investment_history"),
                True,
                "装备跨账号决策必须先校验角色合法性，再比较当前装备数字和投资价值",
                True,
            )
        budget_investment = bool(
            re.search(
                r"\d+(?:\.\d+)?(?:万|亿)(?:游戏币)?(?:应该|可以|打算|准备)?"
                r"(?:怎么|如何)?(?:投入|分配|使用|花)",
                text,
            )
        ) or any(token in text for token in ("预算怎么投入", "游戏币怎么投入", "游戏币如何投入"))
        if budget_investment:
            return QueryRoute(
                "INVESTMENT_ANALYSIS",
                (
                    "account_current", "investment_history", "cash_flow",
                    "price_samples", "formulas", "team_assets",
                ),
                ("game_rules", "level_guides", "historical_ai_reference"),
                True,
                "明确游戏币预算需要比较修炼、装备、宝宝和运营现金流的机会成本",
                True,
            )
        if "游戏币" in text and any(
            token in text for token in ("先提升谁", "先提升什么", "怎么分配", "如何分配")
        ):
            return QueryRoute(
                "INVESTMENT",
                (
                    "account_current", "investment_history", "cash_flow",
                    "price_samples", "formulas", "team_assets",
                ),
                ("game_rules", "level_guides", "historical_ai_reference"),
                True,
                "限定游戏币预算的全队投入问题必须比较账号、资金来源和机会成本",
                True,
            )
        if any(token in text for token in self._complex_planning):
            return QueryRoute(
                "INVESTMENT",
                (
                    "account_current", "investment_history", "cash_flow",
                    "price_samples", "formulas", "team_assets",
                ),
                ("game_rules", "level_guides", "historical_ai_reference"),
                True,
                "复杂投资问题需要规划器调用多项结构化数据并比较机会成本",
                True,
            )
        team_analysis_intent = (
            any(token in text for token in self._team_analysis if token != "五开")
            or "逐个分析" in text
            or analytical_account_request
            or (
                "五开" in text
                and any(token in text for token in (
                    "分析", "整体", "阶段", "短板", "问题", "方向", "路线",
                    "应该", "是否", "怎么提升", "如何提升", "下一步提升",
                    "提升什么", "逐个", "规划",
                ))
            )
        )
        if team_analysis_intent:
            return QueryRoute(
                "TEAM_ANALYSIS",
                ("account_current", "level_guides", "investment_history"),
                ("price_samples", "game_rules", "historical_ai_reference"),
                True,
                "五开整体分析必须读取全部参战账号当前事实和对应等级规则",
            )
        if any(token.lower() in text.lower() for token in self._investment):
            return QueryRoute(
                "INVESTMENT",
                ("account_current", "investment_history", "cash_flow", "price_samples", "formulas"),
                ("game_rules", "level_guides", "historical_ai_reference"),
                True,
                "涉及购买、投入产出或现金流",
            )
        if any(token in text for token in self._price):
            return QueryRoute(
                "PRICE", ("price_samples",), ("account_current",), True,
                "需要服务器、时间和来源绑定的价格样本",
            )
        if any(token in text for token in self._calculation):
            return QueryRoute(
                "CALCULATION", ("account_current", "formulas"), ("price_samples",), True,
                "需要已审核公式和结构化数字",
            )
        if any(token in text for token in self._knowledge):
            return QueryRoute(
                "KNOWLEDGE", ("level_guides", "game_rules"), ("account_current",), True,
                "需要对应等级生态的规则和攻略",
            )
        pure_fact = any(
            token in text for token in (
                "我的账号属性", "当前属性", "账号资料", "查看账号", "有哪些装备",
                "现有装备", "修炼多少", "当前修炼", "当前宝宝", "已有数据",
            )
        ) and not any(
            token in text for token in ("分析", "建议", "提升", "培养", "短板", "对比", "比较", "适合", "怎么")
        )
        analytical = not pure_fact
        return QueryRoute(
            "ACCOUNT", ("account_current",),
            ("level_guides", "investment_history") if analytical else ("investment_history",),
            analytical,
            "账号分析先读当前事实；只有需要判断或建议时才按需补充攻略",
        )


class RequestCache:
    """L1 request cache with explicit request lifetime and thread isolation."""

    def __init__(self) -> None:
        self._local = threading.local()

    def begin(self) -> None:
        self._local.values = {}

    def get_or_load(self, key: str, loader: Callable[[], Any]) -> Any:
        values = getattr(self._local, "values", None)
        if values is None:
            values = {}
            self._local.values = values
        if key not in values:
            values[key] = loader()
        return values[key]

    def clear(self) -> None:
        self._local.values = {}


class StructuredAccountAPI:
    """Small, stable account-fact API used by the Agent and tests."""

    def __init__(self, repository) -> None:
        self.repository = repository
        self.request_cache = RequestCache()
        self.combat_assets = CombatAssetRepository(repository.database_path)
        self.combat_assets.bootstrap_profiles()

    def begin_request(self) -> None:
        self.request_cache.begin()

    def _account(self, account_id: int) -> dict[str, Any]:
        account = self.request_cache.get_or_load(
            f"account:{int(account_id)}", lambda: self.repository.get_account(int(account_id))
        )
        if not account:
            raise ValueError("账号不存在")
        return dict(account)

    def _snapshot(self, account_id: int) -> dict[str, Any]:
        snapshot = self.request_cache.get_or_load(
            f"snapshot:{int(account_id)}",
            lambda: self.repository.get_latest_snapshot(int(account_id)),
        )
        return dict(snapshot or {})

    def get_character(self, account_id: int) -> dict[str, Any]:
        account = self._account(account_id)
        snapshot = self._snapshot(account_id)
        return {
            "account_id": int(account_id),
            "snapshot_id": snapshot.get("snapshot_id"),
            "character_name": account.get("character_name"),
            "sect": account.get("sect"),
            "role_position": account.get("role_position"),
            "account_type": account.get("account_type"),
            "identity": snapshot.get("identity") or {},
            "character": snapshot.get("character") or {},
            "source_links": snapshot.get("source_links") or [],
        }

    def get_equipment(self, account_id: int, slot: str | None = None) -> dict[str, Any]:
        snapshot = self._snapshot(account_id)
        items = [dict(item) for item in snapshot.get("equipment") or []]
        if slot:
            items = [item for item in items if str(item.get("slot") or "") == str(slot)]
        return {
            "account_id": int(account_id), "snapshot_id": snapshot.get("snapshot_id"),
            "items": items, "count": len(items),
        }

    def get_pet(self, account_id: int, pet_name: str | None = None) -> dict[str, Any]:
        snapshot = self._snapshot(account_id)
        items = []
        for raw in snapshot.get("pets") or []:
            item = dict(raw)
            # Older importers used several aliases.  Normalize at the stable
            # API boundary so analysis never confuses “no new pet name in the
            # question” with “the current account has no named pet”.
            if not str(item.get("pet_name") or "").strip():
                item["pet_name"] = (
                    item.get("summon_name")
                    or item.get("current_pet")
                    or item.get("target_pet")
                    or ""
                )
            items.append(item)
        if pet_name:
            items = [item for item in items if str(pet_name) in str(item.get("pet_name") or "")]
        return {
            "account_id": int(account_id), "snapshot_id": snapshot.get("snapshot_id"),
            "items": items, "pet_equipment": snapshot.get("pet_equipment") or [],
            "count": len(items),
        }

    def get_xiulian(self, account_id: int) -> dict[str, Any]:
        snapshot = self._snapshot(account_id)
        return {
            "account_id": int(account_id), "snapshot_id": snapshot.get("snapshot_id"),
            "cultivation": snapshot.get("cultivation") or {},
        }

    def get_investment(self, account_id: int) -> dict[str, Any]:
        account = self._account(account_id)
        rows = [
            dict(item) for item in self.repository.list_investments(int(account["group_id"]))
            if int(item.get("account_id") or 0) == int(account_id)
        ]
        return {"account_id": int(account_id), "items": rows, "count": len(rows)}

    def get_combat_assets(
        self, account_id: int, *, categories: Sequence[str] = (),
        include_inventory: bool = False, limit: int = 120,
    ) -> dict[str, Any]:
        account = self._account(account_id)
        statuses = ("CURRENT", "BACKUP", "STORAGE", "PLAN", "SELL") if include_inventory else ("CURRENT",)
        rows = self.combat_assets.list_assets(
            group_id=int(account["group_id"]), account_id=int(account_id),
            categories=categories, statuses=statuses, limit=limit,
        )
        return {
            "account_id": int(account_id), "items": rows, "count": len(rows),
            "include_inventory": bool(include_inventory), "selective": True,
        }

    def get_loadouts(self, account_id: int) -> dict[str, Any]:
        rows = self.combat_assets.list_loadouts(int(account_id))
        return {"account_id": int(account_id), "items": rows, "count": len(rows)}

    def get_relevant_combat_assets(
        self, group_id: int, question: str, *, account_id: int | None = None,
        limit: int = 80,
    ) -> dict[str, Any]:
        return self.combat_assets.relevant_assets(
            group_id=int(group_id), question=str(question), account_id=account_id, limit=limit,
        )

    def get_current_bundle(self, account_id: int) -> dict[str, Any]:
        return {
            "character": self.get_character(account_id),
            "equipment": self.get_equipment(account_id),
            "pet": self.get_pet(account_id),
            "xiulian": self.get_xiulian(account_id),
            "investment": self.get_investment(account_id),
            "combat_assets": self.get_combat_assets(account_id, include_inventory=True),
            "loadouts": self.get_loadouts(account_id),
        }

    @staticmethod
    def _confirmed_field_count(value: Any) -> int:
        if isinstance(value, Mapping):
            return sum(
                StructuredAccountAPI._confirmed_field_count(item)
                for key, item in value.items()
                if key not in {"source_links"}
            )
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
            return sum(StructuredAccountAPI._confirmed_field_count(item) for item in value)
        return 0 if value in (None, "", [], {}) else 1

    def get_team_bundle(self, group_id: int) -> dict[str, Any]:
        """Read one complete, current structured packet for every account.

        ``get_current_bundle`` is intentionally the only composite entrypoint;
        it in turn calls the stable character/equipment/pet/xiulian methods so
        the Agent never falls back to a text-only knowledge lookup.
        """
        accounts: list[dict[str, Any]] = []
        for account in self.repository.list_accounts(int(group_id)):
            account_id = int(account["account_id"])
            bundle = self.get_current_bundle(account_id)
            character = bundle["character"]
            equipment = bundle["equipment"]
            pet = bundle["pet"]
            xiulian = bundle["xiulian"]
            identity = dict(character.get("identity") or {})
            row = {
                **dict(account),
                "snapshot_id": character.get("snapshot_id"),
                "snapshot_updated_at": self._snapshot(account_id).get("confirmed_at")
                or self._snapshot(account_id).get("created_at"),
                "identity": identity,
                "character": dict(character.get("character") or {}),
                "equipment": list(equipment.get("items") or []),
                "pets": list(pet.get("items") or []),
                "pet_equipment": list(pet.get("pet_equipment") or []),
                "cultivation": dict(xiulian.get("cultivation") or {}),
                "resources": dict(self._snapshot(account_id).get("resources") or {}),
                "investments": list(bundle["investment"].get("items") or []),
                "combat_assets": list(bundle["combat_assets"].get("items") or []),
                "loadouts": list(bundle["loadouts"].get("items") or []),
                "source_links": list(character.get("source_links") or []),
            }
            row["confirmed_field_count"] = self._confirmed_field_count(row)
            accounts.append(row)
        def is_combat(item: Mapping[str, Any]) -> bool:
            if str(item.get("account_type") or "参战账号") != "参战账号":
                return False
            role = str(item.get("role_position") or "")
            return not any(marker in role for marker in ("不参战", "摆摊", "仓库"))

        return {
            "group_id": int(group_id),
            "accounts": accounts,
            "account_count": len(accounts),
            "combat_accounts": [
                item for item in accounts
                if is_combat(item)
            ],
            "auxiliary_accounts": [
                item for item in accounts
                if not is_combat(item)
            ],
            "api_chain": (
                "get_current_bundle", "get_character", "get_equipment", "get_pet", "get_xiulian"
            ),
            "combat_asset_api_chain": (
                "get_combat_assets", "get_loadouts", "get_relevant_combat_assets",
            ),
        }


def synchronize_snapshot_architecture(
    connection: sqlite3.Connection,
    *,
    account_id: int,
    snapshot_id: int,
    source_type: str,
    source_priority: int,
    confirmation_status: str,
    changed_sections: Sequence[str],
    import_batch_key: str = "",
    source_links: Sequence[Mapping[str, Any]] = (),
    asset_patch_origin_keys: Sequence[str] = (),
    asset_event_type: str = "STATE_CONFIRMED",
    preserve_asset_lifecycle: bool = False,
) -> dict[str, Any]:
    """Update V1 current pointers and stable asset identities in one transaction."""
    if str(confirmation_status).upper() != "CONFIRMED":
        return {"current_updated": False, "asset_ids": []}
    previous = connection.execute(
        "SELECT snapshot_id FROM account_current_states WHERE account_id=?", (int(account_id),)
    ).fetchone()
    previous_snapshot_id = int(previous["snapshot_id"]) if previous else None
    confirmed_at = _now()
    connection.execute(
        """
        INSERT INTO account_current_states(
            account_id, snapshot_id, source_priority, confirmation_status, confirmed_at
        ) VALUES (?, ?, ?, 'CONFIRMED', ?)
        ON CONFLICT(account_id) DO UPDATE SET
            snapshot_id=excluded.snapshot_id,
            source_priority=excluded.source_priority,
            confirmation_status='CONFIRMED',
            confirmed_at=excluded.confirmed_at,
            updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
        """,
        (int(account_id), int(snapshot_id), int(source_priority), confirmed_at),
    )
    account = connection.execute(
        "SELECT group_id FROM accounts WHERE account_id=?", (int(account_id),)
    ).fetchone()
    if not account:
        raise ValueError("账号不存在")
    group_id = int(account["group_id"])
    lineage_ids: list[int] = []
    links = list(source_links) or [
        {
            "source_file_name": "",
            "source_file_path": "",
            "source_file_hash": "",
            "import_batch_id": None,
        }
    ]
    for link in links:
        connection.execute(
            """
            INSERT INTO data_lineage_records(
                entity_type, entity_id, source_file_name, source_file_path,
                source_file_hash, import_batch_key, import_batch_id,
                modification_record, confirmation_status, confirmed_at
            ) VALUES ('ACCOUNT_SNAPSHOT', ?, ?, ?, ?, ?, ?, ?, 'CONFIRMED', ?)
            ON CONFLICT(entity_type, entity_id, source_file_path, source_file_hash, import_batch_key)
            DO UPDATE SET
                modification_record=excluded.modification_record,
                confirmation_status='CONFIRMED', confirmed_at=excluded.confirmed_at,
                updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (
                str(snapshot_id), str(link.get("source_file_name") or ""),
                str(link.get("source_file_path") or ""), str(link.get("source_file_hash") or ""),
                str(import_batch_key or ""), link.get("import_batch_id"),
                ",".join(sorted(str(item) for item in changed_sections)), confirmed_at,
            ),
        )
        lineage = connection.execute(
            """
            SELECT lineage_id FROM data_lineage_records
            WHERE entity_type='ACCOUNT_SNAPSHOT' AND entity_id=?
              AND source_file_path=? AND source_file_hash=? AND import_batch_key=?
            """,
            (
                str(snapshot_id), str(link.get("source_file_path") or ""),
                str(link.get("source_file_hash") or ""), str(import_batch_key or ""),
            ),
        ).fetchone()
        if lineage:
            lineage_ids.append(int(lineage["lineage_id"]))
    connection.execute(
        """
        INSERT INTO account_history_events(
            account_id, snapshot_id, event_type, changed_sections,
            before_snapshot_id, source, lineage_id
        ) VALUES (?, ?, 'SNAPSHOT_CONFIRMED', ?, ?, ?, ?)
        """,
        (
            int(account_id), int(snapshot_id), ",".join(sorted(changed_sections)),
            previous_snapshot_id, str(source_type), lineage_ids[0] if lineage_ids else None,
        ),
    )

    # A source-recovery snapshot may refresh the structured account facts from
    # a trusted document while deliberately leaving the independently managed
    # asset lifecycle untouched.  This prevents an archival/fact-completion
    # import from creating replacement assets or changing stable asset_ids.
    if preserve_asset_lifecycle:
        current_assets = connection.execute(
            """
            SELECT asset_id FROM asset_registry
            WHERE group_id=? AND current_account_id=? AND status='CURRENT_USE'
            ORDER BY asset_id
            """,
            (group_id, int(account_id)),
        ).fetchall()
        return {
            "current_updated": True,
            "previous_snapshot_id": previous_snapshot_id,
            "lineage_ids": lineage_ids,
            "asset_ids": [str(row["asset_id"]) for row in current_assets],
            "updated_asset_ids": [],
            "asset_sync_skipped": True,
            "asset_sync_reason": "PRESERVE_ASSET_LIFECYCLE",
        }

    # A character/identity/cultivation-only snapshot inherits the prior asset
    # payload for historical completeness. It is not an asset mutation. Do not
    # replay inherited equipment or pets through the lifecycle registry.
    asset_sections = {"equipment", "pets", "pet_equipment"}
    if not asset_sections.intersection({str(item) for item in changed_sections}):
        current_assets = connection.execute(
            """
            SELECT asset_id FROM asset_registry
            WHERE group_id=? AND current_account_id=? AND status='CURRENT_USE'
            ORDER BY asset_id
            """,
            (group_id, int(account_id)),
        ).fetchall()
        return {
            "current_updated": True,
            "previous_snapshot_id": previous_snapshot_id,
            "lineage_ids": lineage_ids,
            "asset_ids": [str(row["asset_id"]) for row in current_assets],
            "updated_asset_ids": [],
            "asset_sync_skipped": True,
            "asset_sync_reason": "NO_ASSET_SECTION_CHANGED",
        }

    table_specs = (
        ("EQUIPMENT", "equipment_summaries", "equipment_id", "slot", "item_name"),
        ("PET", "pet_summaries", "pet_id", "sort_order", "pet_name"),
        ("PET_EQUIPMENT", "pet_equipment_summaries", "pet_equipment_id", "sort_order", "item_name"),
    )
    current_origin_keys: set[tuple[str, str]] = set()
    asset_ids: list[str] = []
    updated_asset_ids: list[str] = []
    patch_origins = {str(value) for value in asset_patch_origin_keys}
    patch_event = str(asset_event_type or "STATE_CONFIRMED").upper()
    if patch_event not in {"STATE_CONFIRMED", "CORRECTED", "SOLD"}:
        patch_event = "STATE_CONFIRMED"
    for asset_type, table, id_column, origin_column, name_column in table_specs:
        rows = connection.execute(
            f"SELECT * FROM {table} WHERE snapshot_id=? ORDER BY {id_column}",
            (int(snapshot_id),),
        ).fetchall()
        for ordinal, row in enumerate(rows, start=1):
            state = dict(row)
            state.pop(id_column, None)
            state.pop("snapshot_id", None)
            origin_value = state.get(origin_column)
            if asset_type == "EQUIPMENT":
                origin_key = f"account:{account_id}:equipment:{origin_value or ordinal}"
            elif asset_type == "PET":
                pet_key = str(state.get("pet_name") or "").strip() or str(origin_value or ordinal)
                origin_key = f"account:{account_id}:pet:{pet_key}"
                origin_value = pet_key
            elif asset_type == "PET_EQUIPMENT":
                pet_key = str(state.get("linked_pet_name") or "未关联宝宝").strip()
                equipment_key = str(state.get("equipment_type") or "宠装").strip()
                origin_value = f"{pet_key}:{equipment_key}:{ordinal}"
                origin_key = f"account:{account_id}:pet_equipment:{origin_value}"
            else:
                origin_key = f"account:{account_id}:{asset_type.lower()}:{origin_value if origin_value not in (None, '') else ordinal}"
            state_hash = _fingerprint(state)
            if asset_type in {"PET", "PET_EQUIPMENT"}:
                # V1 used sort_order as the pet origin key.  Reuse an exact
                # historical state before adopting the collision-free V2 key,
                # so existing production asset_ids are never replaced by the migration.
                legacy_match = connection.execute(
                    """
                    SELECT asset_id, origin_key FROM asset_registry
                    WHERE group_id=? AND asset_type=? AND state_fingerprint=?
                      AND (current_account_id=? OR first_account_id=?)
                    ORDER BY CASE status WHEN 'CURRENT_USE' THEN 0 ELSE 1 END, updated_at DESC
                    LIMIT 1
                    """,
                    (group_id, asset_type, state_hash, account_id, account_id),
                ).fetchone()
                if legacy_match is not None:
                    origin_key = str(legacy_match["origin_key"])
            current_origin_keys.add((asset_type, origin_key))
            existing = connection.execute(
                """
                SELECT asset_id FROM asset_registry
                WHERE group_id=? AND asset_type=? AND origin_key=? AND state_fingerprint=?
                """,
                (group_id, asset_type, origin_key, state_hash),
            ).fetchone()
            patch_existing = None
            if existing is None and origin_key in patch_origins:
                patch_existing = connection.execute(
                    """
                    SELECT asset_id, state_fingerprint FROM asset_registry
                    WHERE group_id=? AND asset_type=? AND origin_key=?
                      AND status='CURRENT_USE'
                    ORDER BY updated_at DESC LIMIT 1
                    """,
                    (group_id, asset_type, origin_key),
                ).fetchone()
                if patch_existing is not None:
                    existing = patch_existing
            asset_id = str(existing["asset_id"]) if existing else uuid.uuid4().hex
            name = str(state.get(name_column) or state.get("equipment_type") or "未命名资产")
            if not existing:
                connection.execute(
                    """
                    INSERT INTO asset_registry(
                        asset_id, group_id, asset_type, canonical_name, origin_key,
                        state_fingerprint, first_account_id, current_account_id, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'CURRENT_USE')
                    """,
                    (asset_id, group_id, asset_type, name, origin_key, state_hash, account_id, account_id),
                )
                connection.execute(
                    """
                    INSERT INTO asset_history_events(
                        asset_id, event_type, to_account_id, after_state_json,
                        snapshot_id, source, lineage_id, user_confirmed
                    ) VALUES (?, 'CREATED', ?, ?, ?, ?, ?, 1)
                    """,
                    (asset_id, account_id, _json(state), snapshot_id, source_type, lineage_ids[0] if lineage_ids else None),
                )
            elif patch_existing is not None and str(patch_existing["state_fingerprint"]) != state_hash:
                before_state = connection.execute(
                    "SELECT state_json FROM asset_current_states WHERE asset_id=?", (asset_id,)
                ).fetchone()
                connection.execute(
                    """
                    INSERT INTO asset_history_events(
                        asset_id, event_type, from_account_id, to_account_id,
                        before_state_json, after_state_json, snapshot_id, source,
                        lineage_id, user_confirmed
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                    """,
                    (
                        asset_id, patch_event, account_id, account_id,
                        before_state["state_json"] if before_state else "{}", _json(state),
                        snapshot_id, source_type, lineage_ids[0] if lineage_ids else None,
                    ),
                )
                updated_asset_ids.append(asset_id)
            replaced = connection.execute(
                """
                SELECT asset_id FROM asset_registry
                WHERE group_id=? AND asset_type=? AND origin_key=?
                  AND asset_id<>? AND status='CURRENT_USE'
                """,
                (group_id, asset_type, origin_key, asset_id),
            ).fetchall()
            for old in replaced:
                old_id = str(old["asset_id"])
                old_state = connection.execute(
                    "SELECT state_json FROM asset_current_states WHERE asset_id=?", (old_id,)
                ).fetchone()
                connection.execute(
                    "UPDATE asset_registry SET status='REPLACED', current_account_id=NULL, updated_at=? WHERE asset_id=?",
                    (confirmed_at, old_id),
                )
                connection.execute(
                    """
                    INSERT INTO asset_history_events(
                        asset_id, event_type, from_account_id, before_state_json,
                        snapshot_id, source, user_confirmed
                    ) VALUES (?, 'REPLACED', ?, ?, ?, ?, 1)
                    """,
                    (old_id, account_id, old_state["state_json"] if old_state else "{}", snapshot_id, source_type),
                )
            connection.execute(
                "UPDATE asset_registry SET canonical_name=?, state_fingerprint=?, current_account_id=?, status='CURRENT_USE', updated_at=? WHERE asset_id=?",
                (name, state_hash, account_id, confirmed_at, asset_id),
            )
            connection.execute(
                """
                INSERT INTO asset_current_states(
                    asset_id, snapshot_id, source_record_type, source_record_id,
                    slot_or_usage, state_json, state_fingerprint, confirmation_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'CONFIRMED')
                ON CONFLICT(asset_id) DO UPDATE SET
                    snapshot_id=excluded.snapshot_id,
                    source_record_type=excluded.source_record_type,
                    source_record_id=excluded.source_record_id,
                    slot_or_usage=excluded.slot_or_usage,
                    state_json=excluded.state_json,
                    state_fingerprint=excluded.state_fingerprint,
                    confirmation_status='CONFIRMED',
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (asset_id, snapshot_id, table, row[id_column], str(origin_value or ""), _json(state), state_hash),
            )
            asset_ids.append(asset_id)
    retired_asset_ids: list[str] = []
    changed_asset_types = {
        asset_type
        for asset_type, section in (
            ("EQUIPMENT", "equipment"),
            ("PET", "pets"),
            ("PET_EQUIPMENT", "pet_equipment"),
        )
        if section in {str(item) for item in changed_sections}
    }
    if changed_asset_types:
        placeholders = ",".join("?" for _ in changed_asset_types)
        active_rows = connection.execute(
            f"""
            SELECT asset_id, asset_type, origin_key
            FROM asset_registry
            WHERE group_id=? AND current_account_id=? AND status='CURRENT_USE'
              AND asset_type IN ({placeholders})
            """,
            (group_id, int(account_id), *sorted(changed_asset_types)),
        ).fetchall()
        for row in active_rows:
            key = (str(row["asset_type"]), str(row["origin_key"]))
            if key in current_origin_keys:
                continue
            asset_id = str(row["asset_id"])
            before_state = connection.execute(
                "SELECT state_json FROM asset_current_states WHERE asset_id=?", (asset_id,)
            ).fetchone()
            removed_status = "SOLD" if patch_event == "SOLD" else "IDLE"
            history_event = "SOLD" if patch_event == "SOLD" else "STATE_CONFIRMED"
            connection.execute(
                """
                UPDATE asset_registry
                SET status=?, current_account_id=NULL, updated_at=?
                WHERE asset_id=?
                """,
                (removed_status, confirmed_at, asset_id),
            )
            connection.execute(
                """
                INSERT INTO asset_history_events(
                    asset_id, event_type, from_account_id, before_state_json,
                    snapshot_id, source, lineage_id, user_confirmed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    asset_id, history_event, int(account_id),
                    before_state["state_json"] if before_state else "{}",
                    int(snapshot_id), str(source_type),
                    lineage_ids[0] if lineage_ids else None,
                ),
            )
            retired_asset_ids.append(asset_id)
    return {
        "current_updated": True,
        "previous_snapshot_id": previous_snapshot_id,
        "lineage_ids": lineage_ids,
        "asset_ids": asset_ids,
        "updated_asset_ids": updated_asset_ids,
        "retired_asset_ids": retired_asset_ids,
    }


class AssetRepositoryV1:
    def __init__(self, database_path) -> None:
        self.database_path = database_path

    def list_current(self, *, group_id: int, account_id: int | None = None) -> list[dict[str, Any]]:
        from .database import connect_database

        query = """
            SELECT r.*, s.snapshot_id, s.slot_or_usage, s.state_json, s.updated_at AS state_updated_at
            FROM asset_registry r JOIN asset_current_states s ON s.asset_id=r.asset_id
            WHERE r.group_id=? AND r.status='CURRENT_USE'
        """
        params: list[Any] = [int(group_id)]
        if account_id is not None:
            query += " AND r.current_account_id=?"
            params.append(int(account_id))
        query += " ORDER BY r.asset_type, r.origin_key"
        with connect_database(self.database_path) as connection:
            rows = connection.execute(query, params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["state"] = _loads(item.pop("state_json"), {})
            result.append(item)
        return result

    def history(self, asset_id: str) -> list[dict[str, Any]]:
        from .database import connect_database

        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM asset_history_events WHERE asset_id=? ORDER BY asset_event_id",
                (str(asset_id),),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_replaced_by_snapshot(
        self, *, group_id: int, snapshot_id: int
    ) -> list[dict[str, Any]]:
        from .database import connect_database

        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT r.*, s.snapshot_id AS state_snapshot_id, s.slot_or_usage,
                       s.state_json, e.from_account_id, e.asset_event_id
                FROM asset_history_events e
                JOIN asset_registry r ON r.asset_id=e.asset_id
                LEFT JOIN asset_current_states s ON s.asset_id=r.asset_id
                WHERE r.group_id=? AND e.snapshot_id=? AND e.event_type='REPLACED'
                  AND r.status='REPLACED'
                ORDER BY e.asset_event_id
                """,
                (int(group_id), int(snapshot_id)),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["state"] = _loads(item.pop("state_json"), {})
            result.append(item)
        return result


class LineageRepository:
    def __init__(self, database_path) -> None:
        self.database_path = database_path

    def add(
        self,
        *,
        entity_type: str,
        entity_id: str | int,
        source_file_name: str = "",
        source_file_path: str = "",
        source_file_hash: str = "",
        import_batch_key: str = "",
        import_batch_id: int | None = None,
        modification_record: str = "",
        confirmation_status: str = "CONFIRMED",
        confirmed_by: str = "",
    ) -> int:
        from .database import connect_database

        status = str(confirmation_status).upper()
        if status not in {"PENDING", "CONFIRMED", "REJECTED"}:
            raise ValueError("确认状态不合法")
        confirmed_at = _now() if status == "CONFIRMED" else None
        with connect_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO data_lineage_records(
                    entity_type, entity_id, source_file_name, source_file_path,
                    source_file_hash, import_batch_key, import_batch_id,
                    modification_record, confirmation_status, confirmed_by, confirmed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(entity_type, entity_id, source_file_path, source_file_hash, import_batch_key)
                DO UPDATE SET modification_record=excluded.modification_record,
                    confirmation_status=excluded.confirmation_status,
                    confirmed_by=excluded.confirmed_by, confirmed_at=excluded.confirmed_at,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    str(entity_type), str(entity_id), str(source_file_name), str(source_file_path),
                    str(source_file_hash), str(import_batch_key), import_batch_id,
                    str(modification_record), status, str(confirmed_by), confirmed_at,
                ),
            )
            row = connection.execute(
                """
                SELECT lineage_id FROM data_lineage_records
                WHERE entity_type=? AND entity_id=? AND source_file_path=?
                  AND source_file_hash=? AND import_batch_key=?
                """,
                (str(entity_type), str(entity_id), str(source_file_path), str(source_file_hash), str(import_batch_key)),
            ).fetchone()
        return int(row["lineage_id"])

    def list_for(self, entity_type: str, entity_id: str | int) -> list[dict[str, Any]]:
        from .database import connect_database

        with connect_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM data_lineage_records
                WHERE entity_type=? AND entity_id=? ORDER BY created_at, lineage_id
                """,
                (str(entity_type), str(entity_id)),
            ).fetchall()
        return [dict(row) for row in rows]


class DataQualityService:
    """Conservative validation: suspicious data is queued, never auto-corrected."""

    LIMITS = {
        "character.level": (1, 175),
        "character.hp": (0, 100000),
        "character.mp": (0, 100000),
        "character.damage": (0, 30000),
        "character.defense": (0, 30000),
        "character.speed": (0, 10000),
        "equipment.item_level": (0, 200),
        "pet.growth": (0.5, 2.0),
        "pet.skill_count": (0, 30),
    }

    def __init__(self, database_path) -> None:
        self.database_path = database_path

    def validate_snapshot(self, account_id: int, snapshot: Mapping[str, Any]) -> list[dict[str, Any]]:
        findings: list[dict[str, Any]] = []
        sections = (
            ("character", [dict(snapshot.get("character") or {})]),
            ("equipment", [dict(item) for item in snapshot.get("equipment") or []]),
            ("pet", [dict(item) for item in snapshot.get("pets") or []]),
        )
        for section, rows in sections:
            for row in rows:
                for key, value in row.items():
                    limit = self.LIMITS.get(f"{section}.{key}")
                    if limit is None or value in (None, ""):
                        continue
                    try:
                        number = float(value)
                    except (TypeError, ValueError):
                        continue
                    if not math.isfinite(number) or not limit[0] <= number <= limit[1]:
                        findings.append(
                            {
                                "entity_type": "ACCOUNT",
                                "entity_id": str(account_id),
                                "issue_code": "OUT_OF_REASONABLE_RANGE",
                                "severity": "WARNING",
                                "field_name": f"{section}.{key}",
                                "observed_value": str(value),
                                "message": "数值超出保守合理范围，已进入待确认，不自动修正。",
                            }
                        )
        return findings

    def persist(self, findings: Sequence[Mapping[str, Any]]) -> tuple[int, ...]:
        from .database import connect_database

        ids: list[int] = []
        with connect_database(self.database_path) as connection:
            for item in findings:
                duplicate = connection.execute(
                    """
                    SELECT quality_issue_id FROM data_quality_issues
                    WHERE entity_type=? AND entity_id=? AND issue_code=? AND field_name=?
                      AND observed_value=? AND status='PENDING'
                    """,
                    (
                        item["entity_type"], item["entity_id"], item["issue_code"],
                        item.get("field_name", ""), item.get("observed_value", ""),
                    ),
                ).fetchone()
                if duplicate:
                    ids.append(int(duplicate["quality_issue_id"]))
                    continue
                cursor = connection.execute(
                    """
                    INSERT INTO data_quality_issues(
                        entity_type, entity_id, issue_code, severity, field_name,
                        observed_value, message
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["entity_type"], item["entity_id"], item["issue_code"],
                        item["severity"], item.get("field_name", ""),
                        item.get("observed_value", ""), item["message"],
                    ),
                )
                ids.append(int(cursor.lastrowid))
        return tuple(ids)


class InvestmentDecisionEngine:
    """Traceable game-coin-first comparison, cash-flow and valuation service."""

    def __init__(self, formula_repository=None) -> None:
        self.formula_repository = formula_repository

    @staticmethod
    def cash_flow_check(
        *, available_game_coin_wan: float | None, cost_game_coin_wan: float | None,
        reserve_floor_game_coin_wan: float = 0,
    ) -> dict[str, Any]:
        if available_game_coin_wan is None or cost_game_coin_wan is None:
            return {"status": "INSUFFICIENT_DATA", "message": "缺少当前游戏币或投入成本。"}
        remaining = float(available_game_coin_wan) - float(cost_game_coin_wan)
        safe = remaining >= float(reserve_floor_game_coin_wan)
        return {
            "status": "PASS" if safe else "BLOCKED",
            "available_game_coin_wan": float(available_game_coin_wan),
            "cost_game_coin_wan": float(cost_game_coin_wan),
            "reserve_floor_game_coin_wan": float(reserve_floor_game_coin_wan),
            "remaining_game_coin_wan": remaining,
            "message": "运营资金安全" if safe else "投入后将低于运营资金保留线",
        }

    @staticmethod
    def roi(*, expected_value_gain_game_coin_wan: float | None, cost_game_coin_wan: float | None) -> dict[str, Any]:
        if expected_value_gain_game_coin_wan is None or cost_game_coin_wan in (None, 0):
            return {"status": "INSUFFICIENT_DATA", "roi": None}
        value = (float(expected_value_gain_game_coin_wan) - float(cost_game_coin_wan)) / float(cost_game_coin_wan)
        return {"status": "CALCULATED", "roi": round(value, 6), "formula": "(预期价值提升-投入)/投入"}

    def compare(
        self,
        *,
        available_game_coin_wan: float | None,
        reserve_floor_game_coin_wan: float,
        options: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        for raw in options:
            item = dict(raw)
            cost = item.get("cost_game_coin_wan")
            cash = self.cash_flow_check(
                available_game_coin_wan=available_game_coin_wan,
                cost_game_coin_wan=float(cost) if cost not in (None, "") else None,
                reserve_floor_game_coin_wan=reserve_floor_game_coin_wan,
            )
            roi = self.roi(
                expected_value_gain_game_coin_wan=(
                    float(item["expected_value_gain_game_coin_wan"])
                    if item.get("expected_value_gain_game_coin_wan") not in (None, "") else None
                ),
                cost_game_coin_wan=float(cost) if cost not in (None, "") else None,
            )
            item.update({"cash_flow": cash, "roi": roi})
            rows.append(item)
        eligible = [item for item in rows if item["cash_flow"]["status"] == "PASS"]
        ranked = sorted(
            eligible,
            key=lambda item: (
                item["roi"].get("roi") is None,
                -(item["roi"].get("roi") or 0),
                float(item.get("cost_game_coin_wan") or 0),
            ),
        )
        return {
            "options": rows,
            "recommended_option": ranked[0].get("option_id") if ranked else None,
            "rule": "默认游戏币自循环；现金流未通过的方案不推荐，人民币方案不作为默认。",
        }

    @staticmethod
    def valuation(
        *, liquid_game_coin_wan: float, bound_game_coin_wan: float,
        operating_cash_game_coin_wan: float, risk_discount_rate: float,
    ) -> dict[str, float]:
        if not 0 <= float(risk_discount_rate) <= 1:
            raise ValueError("风险折扣率必须在0到1之间")
        risky_base = float(liquid_game_coin_wan) + float(bound_game_coin_wan)
        risk_discount = risky_base * float(risk_discount_rate)
        return {
            "liquid_assets_game_coin_wan": float(liquid_game_coin_wan),
            "bound_assets_game_coin_wan": float(bound_game_coin_wan),
            "operating_cash_game_coin_wan": float(operating_cash_game_coin_wan),
            "risk_discount_game_coin_wan": round(risk_discount, 4),
            "adjusted_total_game_coin_wan": round(risky_base + float(operating_cash_game_coin_wan) - risk_discount, 4),
        }


class PurchaseDecisionService:
    """Combine compatibility, comparable prices and operating cash safely."""

    def analyze(
        self,
        *,
        item: Mapping[str, Any],
        current_account: Mapping[str, Any] | None,
        price_samples: Sequence[Mapping[str, Any]],
        available_game_coin_wan: float | None,
        reserve_floor_game_coin_wan: float = 0,
        compatibility: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        item_price = item.get("game_coin_price_wan")
        cash_flow = InvestmentDecisionEngine.cash_flow_check(
            available_game_coin_wan=available_game_coin_wan,
            cost_game_coin_wan=float(item_price) if item_price not in (None, "") else None,
            reserve_floor_game_coin_wan=reserve_floor_game_coin_wan,
        )
        compatibility = dict(compatibility or {})
        if compatibility.get("allowed") is False:
            suitability = "UNSUITABLE"
        elif current_account is None:
            suitability = "INSUFFICIENT_DATA"
        elif compatibility.get("allowed") is True:
            suitability = "SUITABLE"
        else:
            suitability = "CONDITIONAL"

        usable = [
            dict(sample) for sample in price_samples
            if str(sample.get("credibility_grade") or "C") in {"A", "B", "C"}
            and str(sample.get("status") or "ACTIVE") == "ACTIVE"
            and sample.get("game_coin_amount_wan", sample.get("price_amount")) not in (None, "")
            and str(sample.get("server_name") or "") == str(item.get("server_name") or sample.get("server_name") or "")
        ]
        values = sorted(
            float(sample.get("game_coin_amount_wan", sample.get("price_amount"))) for sample in usable
        )
        if len(values) < 2 or item_price in (None, ""):
            price_status = "OBSERVATION_ONLY" if values else "INSUFFICIENT_DATA"
            reference = {"sample_count": len(values), "message": "样本不足，仅供参考"}
        else:
            median = values[len(values) // 2] if len(values) % 2 else (values[len(values) // 2 - 1] + values[len(values) // 2]) / 2
            current = float(item_price)
            price_status = "LOW" if current < median * 0.9 else "HIGH" if current > median * 1.1 else "NORMAL"
            reference = {
                "sample_count": len(values), "median_game_coin_wan": median,
                "range_game_coin_wan": [values[0], values[-1]],
                "price_record_ids": [sample.get("price_record_id") for sample in usable if sample.get("price_record_id")],
            }
        if suitability == "UNSUITABLE" or cash_flow["status"] == "BLOCKED" or price_status == "HIGH":
            decision = "DO_NOT_BUY"
        elif suitability == "SUITABLE" and cash_flow["status"] == "PASS" and price_status in {"LOW", "NORMAL"}:
            decision = "RECOMMEND"
        elif "INSUFFICIENT_DATA" in {suitability, cash_flow["status"], price_status}:
            decision = "INSUFFICIENT_DATA"
        else:
            decision = "CONDITIONAL"
        return {
            "decision": decision,
            "suitability_status": suitability,
            "price_status": price_status,
            "cash_flow": cash_flow,
            "price_reference": reference,
            "risk": "服务器、观察时间、属性规格或来源等级不一致会降低可比性。",
        }


class LongTermRiskService:
    """Only material long-term risks; never emits daily task reminders."""

    def inspect(
        self,
        *,
        group_id: int,
        account_id: int | None = None,
        operating_cash_game_coin_wan: float | None = None,
        planned_outflow_game_coin_wan: float | None = None,
        reserve_floor_game_coin_wan: float = 0,
        pending_quality_issues: int = 0,
        unpriced_asset_ratio: float | None = None,
    ) -> list[dict[str, Any]]:
        alerts: list[dict[str, Any]] = []
        if operating_cash_game_coin_wan is not None and planned_outflow_game_coin_wan is not None:
            if float(operating_cash_game_coin_wan) - float(planned_outflow_game_coin_wan) < float(reserve_floor_game_coin_wan):
                alerts.append(
                    {
                        "group_id": int(group_id), "account_id": account_id,
                        "risk_type": "OPERATING_CASH_SHORTAGE", "severity": "CRITICAL",
                        "title": "计划投入可能挤占运营资金",
                        "description": "计划支出后将低于游戏币运营保留线，建议暂缓或拆分投入。",
                    }
                )
        if int(pending_quality_issues) >= 3:
            alerts.append(
                {
                    "group_id": int(group_id), "account_id": account_id,
                    "risk_type": "FACT_QUALITY", "severity": "WARNING",
                    "title": "关键账号事实存在多项待确认异常",
                    "description": "待确认数据可能影响长期投资判断；这不是每日任务提醒。",
                }
            )
        if unpriced_asset_ratio is not None and float(unpriced_asset_ratio) >= 0.5:
            alerts.append(
                {
                    "group_id": int(group_id), "account_id": account_id,
                    "risk_type": "VALUATION_COVERAGE", "severity": "WARNING",
                    "title": "资产估值覆盖率偏低",
                    "description": "超过一半资产缺少可追溯估值，出售价值判断可信度不足。",
                }
            )
        return alerts

    def persist(self, database_path, alerts: Sequence[Mapping[str, Any]]) -> tuple[int, ...]:
        from .database import connect_database

        result: list[int] = []
        with connect_database(database_path) as connection:
            for item in alerts:
                existing = connection.execute(
                    """
                    SELECT risk_alert_id FROM long_term_risk_alerts
                    WHERE group_id=? AND COALESCE(account_id, 0)=COALESCE(?, 0)
                      AND risk_type=? AND status='OPEN'
                    """,
                    (int(item["group_id"]), item.get("account_id"), item["risk_type"]),
                ).fetchone()
                if existing:
                    result.append(int(existing["risk_alert_id"]))
                    continue
                cursor = connection.execute(
                    """
                    INSERT INTO long_term_risk_alerts(
                        group_id, account_id, risk_type, severity, title, description, evidence_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(item["group_id"]), item.get("account_id"), item["risk_type"],
                        item["severity"], item["title"], item["description"],
                        _json(item.get("evidence") or []),
                    ),
                )
                result.append(int(cursor.lastrowid))
        return tuple(result)

class SessionSummaryBuilder:
    """Sliding-window summary that preserves exact numeric and correction facts."""

    _number_pattern = re.compile(r"\d+(?:\.\d+)?(?:万|亿|级|元|%)?")
    _id_pattern = re.compile(r"(?:snapshot_id|price_record_id|investment_id|asset_id|formula_id):[A-Za-z0-9_-]+")

    def build(self, messages: Sequence[Mapping[str, Any]], *, window: int = 8) -> dict[str, Any]:
        older = list(messages[:-max(1, int(window))])
        recent = [dict(item) for item in messages[-max(1, int(window)):]]
        preserved: list[str] = []
        corrections: list[str] = []
        for item in older:
            content = str(item.get("content") or "")
            ids = self._id_pattern.findall(content)
            numbers = self._number_pattern.findall(content)
            if ids or numbers:
                preserved.append("；".join([*ids, *numbers]))
            if any(token in content for token in ("更正", "不是", "改为", "实际", "我确认")):
                corrections.append(content[:300])
        return {
            "recent_messages": recent,
            "preserved_facts": list(dict.fromkeys(preserved))[-30:],
            "user_corrections": corrections[-10:],
            "summarized_message_count": len(older),
        }
