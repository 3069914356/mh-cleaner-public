from __future__ import annotations

"""Module projections for trusted knowledge kept in the existing library.

The module key is stored as a normal tag on ``personal_documents``.  This is
deliberately a projection, not a second knowledge store: one source document
may be useful to several assistant modules and remains a single versioned
personal-document record.
"""

import re
from pathlib import Path
from typing import Iterable


MODULE_DEFINITIONS: tuple[tuple[str, str], ...] = (
    ("GAME_RULES", "游戏规则与道具"),
    ("EQUIPMENT", "装备、宝石与符石"),
    ("PET", "召唤兽与宝宝装备"),
    ("ACTIVITY", "活动、任务与副本"),
    ("GUIDE", "玩法攻略"),
    ("MARKET", "物价与市场参考"),
    ("ACCOUNT_REFERENCE", "账号参考资料"),
    ("ASSET_REFERENCE", "仓库与资产参考"),
    ("STRATEGY", "培养与经营规划"),
    ("IMAGE_RECOGNITION", "截图识别方法"),
    ("INDEX", "资料索引"),
    ("IMPORT_MANIFEST", "导入说明"),
    ("HISTORICAL_ARCHIVE", "历史归档"),
)

MODULE_LABELS = dict(MODULE_DEFINITIONS)
MODULE_KEYS = tuple(key for key, _label in MODULE_DEFINITIONS)
CURRENT_REFERENCE = "CURRENT_REFERENCE"
HISTORICAL_ARCHIVE = "HISTORICAL_ARCHIVE"


def module_tag(module_key: str) -> str:
    return f"模块={str(module_key or '').strip().upper()}"


def status_tag(status: str) -> str:
    return f"知识状态={str(status or '').strip().upper()}"


def module_label(module_key: str) -> str:
    return MODULE_LABELS.get(str(module_key or "").strip().upper(), str(module_key or ""))


def parse_module_tags(tags: str) -> tuple[str, ...]:
    values: list[str] = []
    for raw in str(tags or "").split("、"):
        if not raw.startswith("模块="):
            continue
        key = raw.partition("=")[2].strip().upper()
        if key in MODULE_LABELS and key not in values:
            values.append(key)
    return tuple(values)


def parse_knowledge_status(tags: str) -> str:
    for raw in str(tags or "").split("、"):
        if raw.startswith("知识状态="):
            return raw.partition("=")[2].strip().upper() or CURRENT_REFERENCE
    return CURRENT_REFERENCE


def _contains_any(text: str, tokens: Iterable[str]) -> bool:
    return any(token in text for token in tokens)


def classify_knowledge_status(path: Path, content: str) -> str:
    joined = "\\".join(path.parts)
    name = path.name
    if "历史快照" in joined:
        return HISTORICAL_ARCHIVE
    if re.search(r"(?:终极方案|方案)[-_ ]?v7(?:\D|$)", name, re.I):
        return HISTORICAL_ARCHIVE
    if any(token in name for token in ("20260809", "合并版V1")):
        return HISTORICAL_ARCHIVE
    if "【历史】" in content[:50000] and "当前" not in name:
        return HISTORICAL_ARCHIVE
    return CURRENT_REFERENCE


def classify_knowledge_modules(path: Path, content: str) -> tuple[str, ...]:
    """Return one or more assistant modules for a trusted source document."""

    joined = "\\".join(path.parts)
    name = path.name
    sample = f"{name}\n{content[:80000]}"
    modules: list[str] = []

    def add(*keys: str) -> None:
        for key in keys:
            if key in MODULE_LABELS and key not in modules:
                modules.append(key)

    if "README" in name.upper() or "备份说明" in name or "迁移包" in name:
        add("IMPORT_MANIFEST")
    if "资料库索引" in joined or "manifest" in name.casefold() or "索引" in name:
        add("INDEX")
    if "账号属性" in joined or _contains_any(sample, ("六账号完整属性", "账号属性全量", "三账号最新属性")):
        add("ACCOUNT_REFERENCE")
    if "执行清单" in joined or _contains_any(sample, ("完整度追踪", "资料缺口", "缺口清单")):
        add("ACCOUNT_REFERENCE", "STRATEGY")
    if _contains_any(sample, ("仓库", "库存", "可用装备清单", "采购历史", "资产与物品")):
        add("ASSET_REFERENCE")
    if "物价与参考数据" in joined or _contains_any(
        sample, ("物价", "摆摊价", "价格表", "市场价值", "价格分析", "捡漏")
    ):
        add("MARKET")
    if "游戏知识库机制" in joined or _contains_any(
        sample, ("游戏知识库", "机制", "属性区间", "数值区间", "全解", "总表")
    ):
        add("GAME_RULES")
    if _contains_any(
        sample,
        (
            "装备", "武器", "头盔", "发钗", "项链", "腰带", "鞋子", "衣服", "铠甲",
            "灵饰", "宝石", "符石", "特技", "特效", "套装", "法宝", "临时符", "变身卡",
        ),
    ):
        add("EQUIPMENT")
    if _contains_any(sample, ("召唤兽", "宝宝", "宠装", "兽决", "内丹", "资质", "成长")):
        add("PET")
    if _contains_any(
        sample, ("活动", "任务", "副本", "捉鬼", "抓鬼", "红尘", "藏宝图", "押镖", "慈心", "降妖")
    ):
        add("ACTIVITY")
    if "分析总结" in joined or _contains_any(sample, ("攻略", "玩法", "指南", "实战", "养号顺序")):
        add("GUIDE")
    if _contains_any(sample, ("提升方案", "终极方案", "投资建议", "经营", "培养方案", "成长路线", "养成顺序")):
        add("STRATEGY")
    if _contains_any(sample, ("截图识别", "图标速查", "形状×颜色", "图片提取")):
        add("IMAGE_RECOGNITION")

    if classify_knowledge_status(path, content) == HISTORICAL_ARCHIVE:
        add("HISTORICAL_ARCHIVE")
    if not modules:
        add("GUIDE")
    return tuple(modules)


def module_tags(path: Path, content: str) -> tuple[str, ...]:
    modules = classify_knowledge_modules(path, content)
    status = classify_knowledge_status(path, content)
    return (
        *(module_tag(key) for key in modules),
        *(MODULE_LABELS[key] for key in modules),
        status_tag(status),
        "当前可参与检索" if status == CURRENT_REFERENCE else "只作历史追溯",
    )


def modules_for_advisor_query(
    question: str,
    *,
    route_type: str = "",
    question_type: str = "",
    route_modes: Iterable[str] = (),
) -> tuple[str, ...]:
    """Select relevant projections without loading the entire knowledge base."""

    text = str(question or "")
    route = str(route_type or "").upper()
    modes = {str(value or "").upper() for value in route_modes}
    keys: list[str] = []

    def add(*values: str) -> None:
        for value in values:
            if value in MODULE_LABELS and value not in keys:
                keys.append(value)

    if _contains_any(text, ("装备", "武器", "灵饰", "宝石", "符石", "特技", "特效", "法宝", "套装")):
        add("EQUIPMENT", "GAME_RULES")
    if _contains_any(text, ("宝宝", "召唤兽", "宠装", "兽决", "内丹", "资质", "成长")):
        add("PET", "GAME_RULES")
    if _contains_any(text, ("活动", "副本", "任务", "今天", "本周", "捉鬼", "抓鬼", "红尘")):
        add("ACTIVITY", "GUIDE")
    if _contains_any(text, ("价格", "多少钱", "投入", "投资", "购买", "出售", "捡漏", "收益")):
        add("MARKET")
    if _contains_any(text, ("仓库", "库存", "备用", "闲置", "资源利用")) or "ASSET_REFERENCE" in modes:
        add("ASSET_REFERENCE", "MARKET")
    if _contains_any(text, ("资料", "属性", "哪个号", "账号")):
        add("ACCOUNT_REFERENCE")
    if route in {"TEAM_ANALYSIS", "INVESTMENT_ANALYSIS", "INVESTMENT", "DOCUMENT_ADAPTATION_ANALYSIS"}:
        add("STRATEGY", "GUIDE")
    if route in {"EQUIPMENT_DECISION"} or question_type == "装备分析":
        add("EQUIPMENT", "GAME_RULES")
    if route in {"PET_DECISION"} or question_type == "宝宝分析":
        add("PET", "GAME_RULES")
    if route in {"ACTIVITY_RECOMMENDATION"} or question_type == "任务规划":
        add("ACTIVITY", "GUIDE")
    if _contains_any(text, ("截图", "图片", "识别")):
        add("IMAGE_RECOGNITION")
    return tuple(keys[:5])


def compact_search_terms(question: str) -> str:
    """Extract stable game terms from a natural-language question for FTS."""

    text = str(question or "")
    vocabulary = (
        "装备", "武器", "头盔", "项链", "腰带", "鞋子", "衣服", "灵饰", "宝石", "符石",
        "特技", "特效", "法宝", "套装", "宝宝", "召唤兽", "宠装", "兽决", "内丹", "资质",
        "成长", "活动", "副本", "任务", "捉鬼", "红尘", "价格", "捡漏", "仓库", "库存",
        "修炼", "提升", "投资", "收益", "截图", "识别",
    )
    terms = [term for term in vocabulary if term in text]
    return " ".join(dict.fromkeys(terms[:6]))
