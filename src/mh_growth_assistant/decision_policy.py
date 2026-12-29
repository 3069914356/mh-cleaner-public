from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any


DECISION_RULE_VERSION = "AI_DECISION_SAFETY_V2_GAME_COIN_CYCLE_V087_LEVEL_FORMULA_MEMORY"

QUESTION_TYPES = (
    "资料查询",
    "账号诊断",
    "账号分析",
    "装备分析",
    "宝宝分析",
    "价格分析",
    "投资判断",
    "培养路线",
    "任务规划",
)

REQUIRED_HEADINGS = (
    "【结论】", "【依据】", "【分析】", "【风险】", "【建议】", "【计算依据】", "【计算结果】"
)
FACT_SEPARATION_MARKERS = ("【已知事实】", "【分析推测】", "【建议方案】")
INVESTMENT_OUTPUT_MARKERS = (
    "【资金来源】",
    "【游戏币成本】",
    "【提升效果】",
    "【周期】",
    "【替代方案】",
    "【回本逻辑】",
)
INVESTMENT_PLAN_LABELS = (
    "方案A：零人民币方案",
    "方案B：低成本游戏币投入方案",
    "方案C：高投入方案",
)
SELF_CHECK_ITEMS = (
    "读取真实账号数据",
    "具有来源依据",
    "事实与预测分离",
    "考虑游戏币成本",
    "提供低成本替代",
    "符合养号出售目标",
    "保护当前运营资金",
)

PRICE_GRADE_POLICY = {
    "A": "真实成交",
    "B": "摆摊观察",
    "C": "历史估值",
    "D": "预算，不得参与购买建议",
}

PURCHASE_MARKERS = (
    "买",
    "购买",
    "投入",
    "投资",
    "值不值",
    "捡漏",
    "入手",
    "换一",
    "更换",
)


def classify_question(question: str) -> str:
    text = str(question or "")
    compact = re.sub(r"\s+", "", text)
    if any(
        token in compact for token in (
            "缺少什么资料", "还缺什么资料", "资料完整度", "哪些字段没有",
            "缺哪些字段", "账号检查", "数据缺口", "资料缺失", "缺失资料",
        )
    ):
        return "账号诊断"
    knowledge_definition = any(
        token in compact for token in (
            "技能效果", "什么效果", "有什么效果", "是什么", "什么意思",
            "介绍一下", "装备规则", "特效", "特技", "召唤兽技能",
            "人物技能", "门派介绍", "玩法说明", "资料查询",
        )
    )
    if knowledge_definition and not any(
        token in compact for token in ("我的", "账号", "五开", "适合", "提升", "购买", "投资", "价格")
    ):
        return "资料查询"
    if any(token in text for token in ("价格", "多少钱", "贵不贵", "便宜", "捡漏", "值不值")):
        return "价格分析"
    activity_intent = any(token in text for token in (
        "任务", "副本", "活动", "日常", "天罡", "地煞",
        "今天适合做什么", "今天做什么", "明天适合做什么",
    )) or (
        any(token in text for token in ("今天", "明天", "现在"))
        and "适合做什么" in text
        and any(token in text for token in ("五开", "账号", "玩法"))
    )
    if activity_intent:
        return "任务规划"
    if any(token in text for token in (
        "投资", "投入", "投入产出", "回报", "收益", "保值", "回本",
    )):
        return "投资判断"
    if any(token in text for token in (
        "装备", "武器", "衣服", "头盔", "项链", "腰带", "鞋子", "灵饰",
        "戒指", "耳饰", "佩饰", "手镯", "符石", "开孔", "宝石",
    )):
        return "装备分析"
    if any(token in text for token in ("宝宝", "召唤兽", "宠物", "技能", "成长", "资质")):
        return "宝宝分析"
    if any(token in text for token in ("路线", "培养", "提升", "养号", "三个月")):
        return "培养路线"
    return "账号分析"


def is_investment_related(question_type: str, question: str) -> bool:
    if question_type in {"装备分析", "宝宝分析", "投资判断", "培养路线"}:
        return True
    return any(marker in str(question or "") for marker in PURCHASE_MARKERS)


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_game_coin_cycle_context(
    account_context: Sequence[Mapping[str, Any]],
    warehouse_assets: Sequence[Mapping[str, Any]],
    *,
    strategic_goal: str,
) -> dict[str, Any]:
    game_coin_total = 0.0
    reserve_total = 0.0
    game_coin_sources: list[str] = []
    reserve_sources: list[str] = []
    inventory_sources: list[dict[str, Any]] = []

    for item in account_context:
        snapshot = item.get("latest_snapshot") or {}
        resources = snapshot.get("resources") or item.get("resources") or {}
        snapshot_id = snapshot.get("snapshot_id") or item.get("snapshot_id")
        game_coin = _number(resources.get("game_coin_wan"))
        reserve = _number(resources.get("reserve_coin_wan"))
        inventory = str(resources.get("inventory_summary") or "").strip()
        if game_coin is not None:
            game_coin_total += game_coin
            game_coin_sources.append(f"snapshot_id:{snapshot_id}" if snapshot_id else "来源快照未记录")
        if reserve is not None:
            reserve_total += reserve
            reserve_sources.append(f"snapshot_id:{snapshot_id}" if snapshot_id else "来源快照未记录")
        if inventory:
            inventory_sources.append(
                {
                    "snapshot_id": snapshot_id,
                    "summary": inventory,
                    "rule": "必须比较自用价值与出售价值，未核价前不能视为免费资源",
                }
            )

    return {
        "operating_model": "五开产出游戏币→物品变现→游戏币再投入→提升效率和账号完整度→支持未来出售",
        "default_cash_policy": "当前默认不投入人民币；人民币只作换算辅助，现金方案不得成为默认推荐",
        "strategic_goal": strategic_goal or "SELL_GROWTH",
        "confirmed_game_coin_wan": game_coin_total if game_coin_sources else None,
        "game_coin_source_ids": list(dict.fromkeys(game_coin_sources)),
        "confirmed_reserve_coin_wan": reserve_total if reserve_sources else None,
        "reserve_source_ids": list(dict.fromkeys(reserve_sources)),
        "inventory_resources": inventory_sources,
        "warehouse_assets": list(warehouse_assets),
        "warehouse_rule": "仓库不是免费资源；使用前必须比较自用价值与出售价值，并核对价格证据可信等级",
        "funding_priority": ["当前游戏币", "储备金", "仓库资产变现", "日常游戏产出"],
        "plan_order": [
            "方案A：零人民币方案，优先现有游戏币、储备金、仓库资源和自产资源",
            "方案B：低成本游戏币投入方案，分阶段投入并保留运营资金",
            "方案C：高投入方案；如包含人民币，必须标注现金投入方案且非优先",
        ],
        "cashflow_guard": "不得只看提升效果；必须说明投入后是否影响日常运营和后续产出",
        "sale_goal_guard": "不得只追求战斗力；必须同时分析效率、账号完整度和未来可出售价值",
        "price_grade_policy": PRICE_GRADE_POLICY,
    }


def find_context_gaps(context: Mapping[str, Any], question_type: str, question: str) -> list[str]:
    gaps: list[str] = []
    accounts = context.get("accounts") or []
    combat_snapshots = [
        item.get("latest_snapshot")
        for item in accounts
        if item.get("latest_snapshot")
    ]
    if not combat_snapshots:
        return ["参战账号最新确认快照"]

    if question_type == "装备分析" and not any(
        (snapshot or {}).get("equipment") for snapshot in combat_snapshots
    ):
        gaps.append("参战账号当前装备数字或装备明细")
    if question_type == "宝宝分析" and not any(
        (snapshot or {}).get("pets") for snapshot in combat_snapshots
    ):
        gaps.append("参战账号当前宝宝数字或宝宝明细")
    if question_type == "价格分析":
        sample_count = len(context.get("price_records") or []) + len(
            context.get("market_observations") or []
        )
        if sample_count < 2:
            gaps.append("至少2条与当前物品明确可比的A/B/C级价格样本")
    if question_type in {"培养路线", "任务规划"} and not any(
        (snapshot or {}).get("cultivation") for snapshot in combat_snapshots
    ):
        gaps.append("参战账号修炼数据")
    if is_investment_related(question_type, question):
        cycle = context.get("game_coin_cycle") or {}
        if (
            cycle.get("confirmed_game_coin_wan") is None
            and cycle.get("confirmed_reserve_coin_wan") is None
            and not cycle.get("inventory_resources")
            and not cycle.get("warehouse_assets")
        ):
            gaps.append("当前游戏币、储备金、仓库资产或可确认的日常产出来源")
    if "仓库" in str(question or "") and not (context.get("game_coin_cycle") or {}).get(
        "warehouse_assets"
    ) and not (context.get("game_coin_cycle") or {}).get("inventory_resources"):
        gaps.append("仓库资产清单及可比价格证据")
    return list(dict.fromkeys(gaps))


def validate_text_response(
    response: str,
    *,
    question_type: str,
    question: str,
) -> tuple[list[str], dict[str, bool]]:
    text = str(response or "")
    errors: list[str] = []
    for heading in REQUIRED_HEADINGS:
        if heading not in text:
            errors.append(f"缺少固定回答段落：{heading}")
    for marker in FACT_SEPARATION_MARKERS:
        if marker not in text:
            errors.append(f"没有完成事实与推测分离：缺少{marker}")

    question_text = str(question or "")
    equipment_reallocation = (
        question_type == "装备分析"
        and any(token in question_text for token in ("重新分配", "调配", "不合理", "错配", "互换"))
        and not any(token in question_text for token in PURCHASE_MARKERS)
    )
    # Auditing equipment already owned by the five-account team is an internal
    # allocation question, not a purchase/investment plan.  Requiring three
    # funding plans here was the main reason a simple request expanded into a
    # long, irrelevant answer.
    investment_related = is_investment_related(question_type, question) and not equipment_reallocation
    if investment_related:
        for marker in INVESTMENT_PLAN_LABELS:
            if marker not in text:
                errors.append(f"缺少游戏币自循环方案：{marker}")
        for marker in INVESTMENT_OUTPUT_MARKERS:
            if marker not in text:
                errors.append(f"缺少投资说明：{marker}")
        if "运营资金" not in text and "流动资金" not in text:
            errors.append("没有说明投入对当前运营资金的影响")
        if "账号价值" not in text and "出售价值" not in text:
            errors.append("没有说明对未来账号出售价值的影响")
        if re.search(r"\d+(?:\.\d+)?\s*元", text) and "游戏币" not in text:
            errors.append("价格只显示人民币，没有以游戏币为第一单位")
        if re.search(r"(?:建议|优先).{0,12}(?:现金投入|人民币购买|充值)", text):
            errors.append("把人民币投入作为了默认或优先方案")
        if ("现金投入" in text or "人民币购买" in text) and (
            "现金投入方案" not in text or "非优先" not in text
        ):
            errors.append("人民币内容没有单独标注为非优先现金投入方案")
        plan_a = text.split("方案A：零人民币方案", 1)[-1].split(
            "方案B：低成本游戏币投入方案", 1
        )[0]
        if any(token in plan_a for token in ("充值", "现金购买", "人民币购买")):
            errors.append("方案A包含现金投入，不是零人民币方案")

    if "仓库" in str(question or ""):
        if "自用价值" not in text or "出售价值" not in text:
            errors.append("仓库资产没有比较自用价值与出售价值")

    requires_account = question_type not in {"资料查询"}
    visible_source = bool(
        re.search(
            r"(?:^|\n)(?:【依据】|来源(?:名称)?|攻略依据|官方依据)[:：]?[ \t]*\S+",
            text,
        )
    )
    internal_evidence_id = bool(
        re.search(
            r"(?:snapshot_id|document_id|price_record_id|market_observation_id|investment_id):[A-Za-z0-9_-]+",
            text,
        )
    )
    check = {
        "读取真实账号数据": (not requires_account) or "snapshot_id:" in text,
        # 老板模式不向用户暴露数据库主键；可读来源名称与内部证据编号均可通过本层校验。
        "具有来源依据": internal_evidence_id or visible_source,
        "事实与预测分离": all(marker in text for marker in FACT_SEPARATION_MARKERS),
        "考虑游戏币成本": (not investment_related) or "【游戏币成本】" in text,
        "提供低成本替代": (not investment_related) or "【替代方案】" in text,
        "符合养号出售目标": (not investment_related) or (
            "账号价值" in text or "出售价值" in text
        ),
        "保护当前运营资金": (not investment_related) or (
            "运营资金" in text or "流动资金" in text
        ),
    }
    for label, passed in check.items():
        if not passed:
            errors.append(f"最终自检失败：{label}")
    return list(dict.fromkeys(errors)), check


def corrective_prompt(errors: Sequence[str]) -> str:
    return (
        "上一版回答未通过AI回答安全约束V2。请从原始本地证据重新分析，不要只做文字补丁。\n"
        "失败项：" + "；".join(errors) + "\n"
        "必须重新检查真实账号、来源、事实与推测、游戏币成本、低成本替代、养号出售目标和运营资金。"
    )
