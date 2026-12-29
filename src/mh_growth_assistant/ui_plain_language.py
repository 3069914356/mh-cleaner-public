from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterable
from typing import Any


FIELD_LABELS = {
    "level": "等级",
    "hp": "气血",
    "mp": "魔法",
    "damage": "伤害",
    "spell_damage": "法术伤害",
    "defense": "防御",
    "spell_defense": "法术防御",
    "speed": "速度",
    "hit": "命中",
    "strength": "力量",
    "magic": "魔力",
    "constitution": "体质",
    "endurance": "耐力",
    "agility": "敏捷",
    "attack_cultivation": "人物攻修",
    "spell_cultivation": "人物法修",
    "defense_cultivation": "人物防修",
    "resistance_cultivation": "人物抗法修炼",
    "pet_attack_cultivation": "宝宝攻修",
    "pet_spell_cultivation": "宝宝法修",
    "pet_defense_cultivation": "宝宝防修",
    "pet_resistance_cultivation": "宝宝抗法修炼",
    "pet_equipment": "宝宝装备",
    "school_skill_summary": "门派技能",
    "character_role": "角色造型",
    "damage_stat": "伤害",
    "defense_stat": "防御",
    "spell_damage_stat": "法术伤害",
    "spirit_stat": "灵力",
    "speed_stat": "速度",
    "rune_socket_count": "开孔数量",
    "item_level": "装备等级",
    "snapshot_id": "资料版本",
    "document_id": "资料编号",
    "investment_id": "投资记录编号",
    "market_observation_id": "市场记录编号",
    "price_record_id": "价格记录编号",
    "realtime_update_id": "更新记录编号",
    "formula_id": "计算公式编号",
    "source_type": "资料来源类型",
    "reference_only": "仅供参考",
}


STATUS_LABELS = {
    "CONFIRMED": "已确认",
    "PENDING": "待确认",
    "REJECTED": "已拒绝",
    "DELETED": "已删除",
    "MIGRATED": "已整理",
    "ACTIVE": "使用中",
    "CURRENT_USE": "当前使用",
    "REPLACED": "已替换",
    "AVAILABLE": "可用",
    "UNAVAILABLE": "暂不可用",
    "OPEN": "开放中",
    "CLOSED": "未开放",
    "NOT_STARTED": "未开始",
    "IN_PROGRESS": "进行中",
    "PAUSED": "已暂停",
    "COMPLETED": "已完成",
    "CANCELLED": "已取消",
    "UNKNOWN": "尚未确认",
}


WEEKDAY_LABELS = {
    1: "周一",
    2: "周二",
    3: "周三",
    4: "周四",
    5: "周五",
    6: "周六",
    7: "周日",
}


_PLAIN_REPLACEMENTS = (
    ("账号资料缺口影响决策", "账号还有重要资料没补齐，会影响建议准确性"),
    ("账号资料缺口", "账号还有资料没有补齐"),
    ("关键缺失字段", "还没有补齐的重要资料"),
    ("字段缺失", "资料没有填写"),
    ("资料缺失", "资料还没有补齐"),
    ("数据完整度", "资料完整程度"),
    ("当前事实", "最新确认资料"),
    ("事实确认", "资料确认"),
    ("事实库", "账号资料库"),
    ("当前值", "现在是"),
    ("当前低于阶段核对线", "现在还没达到建议等级"),
    ("阶段核对线", "建议等级"),
    ("决策依据", "建议依据"),
    ("知识缺口", "缺少可用资料"),
    ("模型情景", "分析参考范围"),
    ("可信等级", "资料可靠程度"),
)


def user_friendly_text(value: Any) -> str:
    """Translate internal labels and terse advisor jargon for display only."""

    text = "" if value is None else str(value)
    if not text:
        return text
    stripped = text.strip()
    if stripped in STATUS_LABELS:
        return STATUS_LABELS[stripped]

    # Keep the current number and the recommended destination explicit.  The
    # user should never have to decode the old internal term "阶段核对线".
    text = re.sub(
        r"(?P<label>人物(?:攻修|法修|防修|抗法修炼)|宝宝(?:攻修|法修|防修|抗法修炼))"
        r"当前(?P<current>\d+)\s*[，,]\s*阶段核对线(?P<target>\d+)",
        lambda matched: (
            f"{matched.group('label')}现在是{matched.group('current')}级，"
            f"建议升到{matched.group('target')}级"
        ),
        text,
    )
    text = re.sub(
        r"当前(?P<current>\d+)\s*[，,]\s*阶段核对线(?P<target>\d+)",
        lambda matched: (
            f"现在是{matched.group('current')}级，建议升到{matched.group('target')}级"
        ),
        text,
    )
    text = re.sub(
        r"距当前阶段核对线(?P<target>\d+)还差(?P<gap>\d+)级",
        lambda matched: (
            f"建议升到{matched.group('target')}级，还差{matched.group('gap')}级"
        ),
        text,
    )
    text = re.sub(
        r"阶段核对线\s*(?P<target>\d+)",
        lambda matched: f"建议升到{matched.group('target')}级",
        text,
    )
    for source, target in _PLAIN_REPLACEMENTS:
        text = text.replace(source, target)

    # Translate standalone database field names while preserving punctuation.
    for source, target in sorted(FIELD_LABELS.items(), key=lambda item: -len(item[0])):
        text = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(source)}(?![A-Za-z0-9_])", target, text)
    for source, target in STATUS_LABELS.items():
        text = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(source)}(?![A-Za-z0-9_])", target, text)
    return text


def field_labels(values: Iterable[Any]) -> list[str]:
    result: list[str] = []
    for raw in values:
        key = str(raw or "").strip()
        if not key:
            continue
        label = FIELD_LABELS.get(key, user_friendly_text(key))
        if label not in result:
            result.append(label)
    return result


def field_list_text(value: Any) -> str:
    if isinstance(value, (list, tuple, set)):
        values = value
    else:
        values = re.split(r"\s*[,，、|/]\s*", str(value or ""))
    labels = field_labels(values)
    return "、".join(labels) if labels else "暂无"


def status_text(value: Any) -> str:
    key = str(value or "").strip()
    return STATUS_LABELS.get(key, user_friendly_text(key) or "尚未确认")


def _normalise_clock(value: Any) -> str:
    clock = str(value or "").strip()
    if not clock:
        return ""
    matched = re.match(r"^(\d{1,2}):(\d{2})$", clock)
    if not matched:
        return clock
    hour, minute = int(matched.group(1)), int(matched.group(2))
    return f"{hour}点" if minute == 0 else f"{hour}点{minute:02d}分"


def _coerce_time_windows(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        return [value]
    if isinstance(value, (list, tuple)):
        return [dict(item) for item in value if isinstance(item, dict)]
    text = str(value or "").strip()
    if not text:
        return []
    parsed: Any = None
    for loader in (json.loads, ast.literal_eval):
        try:
            parsed = loader(text)
            break
        except (ValueError, SyntaxError, TypeError, json.JSONDecodeError):
            continue
    if isinstance(parsed, dict):
        return [parsed]
    if isinstance(parsed, list):
        return [dict(item) for item in parsed if isinstance(item, dict)]
    return []


def schedule_text(
    time_windows: Any,
    *,
    weekdays: Iterable[Any] | None = None,
    all_day: bool = False,
    fallback: Any = "",
) -> str:
    """Format an activity schedule as concise Chinese instead of dict/JSON."""

    day_values: list[int] = []
    for raw in weekdays or []:
        try:
            day = int(raw)
        except (TypeError, ValueError):
            continue
        if day in WEEKDAY_LABELS and day not in day_values:
            day_values.append(day)
    day_label = "、".join(WEEKDAY_LABELS[day] for day in day_values)
    if all_day:
        return f"{day_label} 全天" if day_label else "全天开放"

    windows = _coerce_time_windows(time_windows)
    labels: list[str] = []
    for window in windows:
        start = _normalise_clock(window.get("start"))
        end = _normalise_clock(window.get("end"))
        if start and end:
            labels.append(f"{start}至{end}")
        elif start:
            labels.append(f"{start}开始")
        elif end:
            labels.append(f"{end}结束")
    time_label = "、".join(labels)
    if day_label and time_label:
        return f"{day_label} {time_label}"
    if day_label:
        return day_label
    if time_label:
        return time_label
    plain_fallback = user_friendly_text(fallback)
    return plain_fallback if plain_fallback else "时间尚未记录"


def is_urgent_text(value: Any) -> bool:
    text = user_friendly_text(value)
    return any(
        marker in text
        for marker in (
            "立即", "急需", "最高优先", "第一优先", "最大短板", "最大问题",
            "严重", "高风险", "还差", "没有补齐", "等待补充", "资料还没有补齐",
        )
    )
