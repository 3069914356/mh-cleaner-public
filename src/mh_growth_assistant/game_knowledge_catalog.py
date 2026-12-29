from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .game_rule_database import connect_game_rule_database


CATALOG_VERSION = "MH_GAME_KNOWLEDGE_CATALOG_V1"

OFFICIAL_SUMMON_KEYS_URL = (
    "https://comp-sync.webapp.163.com/xyqpets/gsync_keys"
    "?tag=xyq_summon_info&callback=cb"
)
OFFICIAL_SUMMON_DATA_URL = (
    "https://comp-sync.webapp.163.com/xyqpets/gsync_paged_list"
    "?tag=xyq_summon_info&version={version}&page=1&per_page=500&callback=cb"
)


@dataclass(frozen=True)
class OfficialSourceSpec:
    url: str
    parser_kind: str
    category: str


# Controlled official-source manifest.  It is deliberately finite: the
# assistant never performs a blind site crawl and therefore remains auditable.
OFFICIAL_SOURCE_SPECS: tuple[OfficialSourceSpec, ...] = (
    OfficialSourceSpec("https://xyq.163.com/introduce/dj004.html", "WEAPON_PAGE", "装备"),
    OfficialSourceSpec("https://xyq.163.com/introduce/jn002.html", "EQUIPMENT_SPECIAL", "装备"),
    OfficialSourceSpec("https://xyq.163.com/introduce/dj008.html", "GEM", "装备"),
    OfficialSourceSpec("https://xyq.163.com/introduce/dj020.html", "RUNE_PAGE", "装备"),
    OfficialSourceSpec("https://xyq.163.com/introduce/2014/11/6/5015_474275.html", "SPIRIT_ACCESSORY", "装备"),
    OfficialSourceSpec("https://xyq.163.com/introduce/dj006.html", "ITEM_TABLE", "道具"),
    OfficialSourceSpec("https://xyq.163.com/introduce/dj014.html", "ITEM_TABLE", "道具"),
    OfficialSourceSpec("https://xyq.163.com/introduce/jn001.html", "LIFE_SKILL", "技能"),
    OfficialSourceSpec("https://xyq.163.com/introduce/jn006.html", "STORY_SKILL", "技能"),
    OfficialSourceSpec("https://xyq.163.com/introduce/zhs001.html", "SUMMON_PAGE", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/zhs002.html", "SUMMON_PAGE", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/zhs003.html", "SUMMON_PAGE", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/zhs004.html", "SUMMON_PAGE", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/zhs005.html", "SUMMON_PAGE", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/zhs006.html", "SUMMON_APTITUDE", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/zhs007.html", "SUMMON_PAGE", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/zhs008.html", "SUMMON_PAGE", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/zhs010.html", "SUMMON_CULTIVATION", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/2014/1/6/5018_416041.html", "SUMMON_ACCESSORY", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/2015/11/16/5018_580451.html", "SUMMON_EQUIPMENT_PAGE", "召唤兽"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg001_2.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg002.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg003.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg004.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg005.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg006.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg007.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg008.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg009.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg010.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg011.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/cg015.html", "ACTIVITY_PAGE", "任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/bp001.html", "ACTIVITY_PAGE", "帮派任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/bp002.html", "ACTIVITY_PAGE", "帮派任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/bp003.html", "ACTIVITY_PAGE", "帮派任务"),
    OfficialSourceSpec("https://xyq.163.com/introduce/task/bp004.html", "ACTIVITY_PAGE", "帮派任务"),
    OfficialSourceSpec(OFFICIAL_SUMMON_KEYS_URL, "SUMMON_API", "召唤兽"),
)

# These are the task and dungeon entries published by the official game-data
# index.  The list is intentionally explicit so one user-triggered refresh
# cannot turn into an unrestricted site crawler.
_OFFICIAL_EXTRA_ACTIVITY_URLS: tuple[str, ...] = (
    "https://xyq.163.com/introduce/task/2013/6/14/5036_377167.html",
    "https://xyq.163.com/introduce/task/cg012.html",
    "https://xyq.163.com/introduce/task/2013/2/18/5036_361207.html",
    "https://xyq.163.com/introduce/task/2013/10/21/5037_399505.html",
    "https://xyq.163.com/introduce/task/20200407/5038_873826.html",
    "https://xyq.163.com/introduce/task/20200407/5038_873825.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382733.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382723.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382699.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382695.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382691.html",
    "https://xyq.163.com/introduce/task/20210628/5038_956523.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382635.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382633.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382603.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382595.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382587.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382583.html",
    "https://xyq.163.com/introduce/task/2013/7/18/5038_382671.html",
    "https://xyq.163.com/introduce/task/2013/7/17/5038_382569.html",
    "https://xyq.163.com/introduce/task/2013/7/17/5038_382565.html",
    "https://xyq.163.com/introduce/task/2013/7/17/5038_382563.html",
    "https://xyq.163.com/introduce/task/2013/7/17/5038_382561.html",
    "https://xyq.163.com/introduce/task/2013/7/17/5038_382559.html",
    "https://xyq.163.com/introduce/task/2013/7/17/5038_382553.html",
    "https://xyq.163.com/introduce/task/2013/7/17/5038_382547.html",
    "https://xyq.163.com/introduce/task/2013/7/17/5038_382487.html",
    "https://xyq.163.com/introduce/task/2013/7/17/5038_382447.html",
)

_OFFICIAL_DUNGEON_URLS: tuple[str, ...] = (
    "https://xyq.163.com/introduce/sys/fb001.html",
    "https://xyq.163.com/introduce/sys/fb002.html",
    "https://xyq.163.com/introduce/sys/fb003.html",
    "https://xyq.163.com/introduce/sys/fb004.html",
    "https://xyq.163.com/introduce/fb/20260309/5039_1290082.html",
    "https://xyq.163.com/introduce/fb/20251120/5039_1272253.html",
    "https://xyq.163.com/introduce/fb/20250908/5039_1258085.html",
    "https://xyq.163.com/introduce/fb/20240617/5039_1160850.html",
    "https://xyq.163.com/introduce/fb/20240422/5039_1150157.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110534.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110533.html",
    "https://xyq.163.com/introduce/fb/20240229/5039_1110531.html",
    "https://xyq.163.com/introduce/fb/20240229/5039_1110514.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110513.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110512.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110511.html",
    "https://xyq.163.com/introduce/fb/20240229/5039_1110510.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110509.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110508.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110507.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110506.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110505.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110504.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110503.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110502.html",
    "https://xyq.163.com/introduce/fb/20240229/5039_1110501.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110500.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110499.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110498.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110497.html",
    "https://xyq.163.com/introduce/fb/20240229/5039_1110496.html",
    "https://xyq.163.com/introduce/fb/20240229/5039_1110495.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110494.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110493.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110488.html",
    "https://xyq.163.com/introduce/fb/20240301/5039_1110485.html",
    "https://xyq.163.com/introduce/fb/20240229/5039_887797.html",
)

OFFICIAL_SOURCE_SPECS += tuple(
    OfficialSourceSpec(url, "ACTIVITY_PAGE", "任务")
    for url in _OFFICIAL_EXTRA_ACTIVITY_URLS
)
OFFICIAL_SOURCE_SPECS += tuple(
    OfficialSourceSpec(url, "DUNGEON_PAGE", "副本")
    for url in _OFFICIAL_DUNGEON_URLS
)


DOMAIN_SPECS: tuple[dict[str, Any], ...] = (
    {"key": "CHARACTER", "name": "角色造型", "native": "character_rules", "minimum": 19,
     "scope": "全部可选角色、性别、种族及武器兼容", "missing": []},
    {"key": "WEAPON", "name": "武器名称与类型", "native": "weapon_catalog", "minimum": 100,
     "scope": "武器名称、类型、等级与角色兼容", "missing": ["后续新武器需随版本更新"]},
    {"key": "EQUIPMENT_BASELINE", "name": "装备基础属性范围", "native": "equipment_knowledge_items", "minimum": 200,
     "scope": "60-120级人物装备与灵饰最低/最高属性", "missing": ["60级以下和130级以上范围"]},
    {"key": "EQUIPMENT_SPECIAL_SKILL", "name": "装备特技", "entity": "EQUIPMENT_SPECIAL_SKILL", "minimum": 20,
     "scope": "特技名称、愤怒消耗与官方效果", "missing": ["需按维护公告持续校验"]},
    {"key": "EQUIPMENT_SPECIAL_EFFECT", "name": "装备特效", "entity": "EQUIPMENT_SPECIAL_EFFECT", "minimum": 10,
     "scope": "特效名称与官方效果", "missing": ["需按维护公告持续校验"]},
    {"key": "GEM", "name": "宝石", "entity": "GEM", "minimum": 10,
     "scope": "宝石种类、可镶嵌部位和每级效果", "missing": []},
    {"key": "RUNE", "name": "符石与组合", "entity": "RUNE_RULE", "minimum": 1,
     "scope": "符石属性、使用与组合", "missing": ["静态官网页未提供完整组合明细"]},
    {"key": "SPIRIT_ACCESSORY", "name": "灵饰目录", "entity": "SPIRIT_ACCESSORY", "minimum": 20,
     "scope": "戒指、耳饰、手镯、佩饰名称与等级", "missing": ["完整属性生成规则需继续核验"]},
    {"key": "SUMMON", "name": "召唤兽目录", "entity": "SUMMON", "minimum": 200,
     "scope": "官方宠物站当前版本召唤兽名称、参战等级、资质、成长与技能", "missing": ["新版本需重新同步官方宠物站接口"]},
    {"key": "SUMMON_SKILL", "name": "召唤兽技能", "entity": "SUMMON_SKILL", "minimum": 500,
     "scope": "官方宠物站当前版本技能名称与效果说明", "missing": ["新版本需重新同步官方宠物站接口"]},
    {"key": "SUMMON_RULE", "name": "召唤兽资质成长规则", "entity": "SUMMON_RULE", "minimum": 6,
     "scope": "资质、成长、修炼等官方解释；具体召唤兽数值由官方宠物站实体提供", "missing": ["规则变更需随官方维护公告复核"]},
    {"key": "SUMMON_EQUIPMENT", "name": "召唤兽装备", "entity": "SUMMON_EQUIPMENT", "minimum": 1,
     "scope": "宠装名称、等级、部位、主属性与附加属性范围", "missing": ["完整宠装数值范围尚未官方结构化"]},
    {"key": "ITEM", "name": "道具", "entity": "ITEM", "minimum": 20,
     "scope": "道具名称、用途、获得与限制", "missing": ["当前仅覆盖官方剧情和渔类等结构化页面"]},
    {"key": "ACTIVITY", "name": "任务与活动", "entity": "ACTIVITY", "minimum": 12,
     "scope": "名称、条件、流程、时间、奖励及当前版本状态", "missing": ["实时活动必须由当日官方公告单独验证"]},
    {"key": "DUNGEON", "name": "副本", "entity": "DUNGEON", "minimum": 1,
     "scope": "官方副本页面名称与正文；用于要求、流程、奖励和队伍适配检索", "missing": ["当周开放状态与临时奖励必须由当前官方公告验证"]},
)

ATTRIBUTE_DISPLAY_NAMES: dict[str, str] = {
    "allowed_equipment": "可镶嵌部位",
    "per_level_effect": "每级效果",
    "anger_cost": "愤怒消耗",
    "appearance_scene": "出现场景",
    "carry_level": "参战等级",
    "skills": "技能",
    "attack_aptitude_minimum": "攻击资质下限",
    "attack_aptitude_maximum": "攻击资质上限",
    "defense_aptitude_minimum": "防御资质下限",
    "defense_aptitude_maximum": "防御资质上限",
    "health_aptitude_minimum": "体力资质下限",
    "health_aptitude_maximum": "体力资质上限",
    "magic_aptitude_minimum": "法力资质下限",
    "magic_aptitude_maximum": "法力资质上限",
    "dodge_aptitude_minimum": "躲闪资质下限",
    "dodge_aptitude_maximum": "躲闪资质上限",
    "speed_aptitude_minimum": "速度资质下限",
    "speed_aptitude_maximum": "速度资质上限",
    "growth_minimum": "成长下限",
    "growth_maximum": "成长上限",
    "lifespan_minimum": "寿命下限",
    "lifespan_maximum": "寿命上限",
    "battle_level": "参战等级",
    "attack_aptitude_max": "攻击资质上限",
    "defense_aptitude_max": "防御资质上限",
    "health_aptitude_max": "体力资质上限",
    "magic_aptitude_max": "法力资质上限",
    "speed_aptitude_max": "速度资质上限",
    "growth_max": "成长上限",
    "innate_skills": "技能参考",
    "level": "等级",
    "part": "部位",
    "applicable_summon": "适用召唤兽",
}

HIDDEN_ATTRIBUTE_KEYS = {
    "official_skill_id", "official_summon_id", "skill_ids", "summon_type",
    "guide_available",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


class _DocumentParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.tables: list[list[list[str]]] = []
        self._ignored = 0
        self._in_title = False
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored += 1
            return
        if self._ignored:
            return
        if tag == "title":
            self._in_title = True
        elif tag == "table":
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in {"td", "th"} and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored = max(0, self._ignored - 1)
            return
        if self._ignored:
            return
        if tag == "title":
            self._in_title = False
        elif tag in {"td", "th"} and self._cell is not None and self._row is not None:
            self._row.append(" ".join(" ".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None and self._table is not None:
            if any(self._row):
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            if self._table:
                self.tables.append(self._table)
            self._table = None

    def handle_data(self, data: str) -> None:
        if self._ignored:
            return
        text = " ".join(str(data).split())
        if not text:
            return
        if self._in_title:
            self.title_parts.append(text)
        self.text_parts.append(text)
        if self._cell is not None:
            self._cell.append(text)


class _ArticleTextParser(HTMLParser):
    """Extract the official article body without global navigation/footer noise."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._capture_depth = 0
        self._ignored_depth = 0
        self._completed = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attrs_map = {str(key).lower(): str(value or "") for key, value in attrs}
        classes = set(attrs_map.get("class", "").split())
        if not self._completed and self._capture_depth == 0 and tag in {"div", "article", "section"} and (
            "artText" in classes or attrs_map.get("id") in {"article-content", "content"}
        ):
            self._capture_depth = 1
            return
        if not self._capture_depth:
            return
        # HTML void elements have no end tag.  Counting them as a nested level
        # would keep capture active beyond </div class="artText"> and leak the
        # footer, gift codes and recommendation widgets into AI context.
        if tag in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}:
            if tag == "br":
                self.parts.append("\n")
            return
        self._capture_depth += 1
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored_depth += 1
        elif tag in {"p", "h1", "h2", "h3", "h4", "li", "tr"}:
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # Do not call HTMLParser's default start+end implementation: void tags
        # such as <img /> must not decrement the enclosing article depth.
        if self._capture_depth and tag.lower() == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if not self._capture_depth:
            return
        tag = tag.lower()
        if tag in {"script", "style", "noscript", "svg"} and self._ignored_depth:
            self._ignored_depth -= 1
        if tag in {"p", "h1", "h2", "h3", "h4", "li", "tr"}:
            self.parts.append("\n")
        self._capture_depth -= 1
        if self._capture_depth == 0:
            self._completed = True

    def handle_data(self, data: str) -> None:
        if not self._capture_depth or self._ignored_depth:
            return
        text = " ".join(str(data).split())
        if text:
            self.parts.append(text)

    def text(self) -> str:
        text = "".join(self.parts)
        lines = [" ".join(line.split()) for line in text.splitlines()]
        return "\n".join(line for line in lines if line)


def _decode_html(raw: bytes) -> str:
    match = re.search(br"charset\s*=\s*[\"']?([\w-]+)", raw[:6000], re.I)
    encoding = match.group(1).decode("ascii", "ignore").lower() if match else "utf-8"
    if encoding in {"gb2312", "gbk"}:
        encoding = "gb18030"
    try:
        return raw.decode(encoding)
    except (LookupError, UnicodeDecodeError):
        return raw.decode("utf-8", "replace")


def _parse_document(raw: bytes) -> dict[str, Any]:
    decoded = _decode_html(raw)
    parser = _DocumentParser()
    parser.feed(decoded)
    article_parser = _ArticleTextParser()
    article_parser.feed(decoded)
    title = " ".join(parser.title_parts).strip()
    title = re.sub(r"\s*[_|-]\s*《梦幻西游》电脑版官方网站.*$", "", title).strip()
    clean_text = "\n".join(dict.fromkeys(parser.text_parts))
    return {
        "raw": decoded,
        "title": title,
        "text": clean_text,
        "article_text": article_parser.text(),
        "tables": parser.tables,
    }


def _parse_jsonp(raw: bytes) -> dict[str, Any]:
    text = raw.decode("utf-8", "strict").strip()
    start = text.find("(")
    end = text.rfind(")")
    if start <= 0 or end <= start:
        raise ValueError("官方宠物站接口没有返回有效JSONP")
    payload = json.loads(text[start + 1:end])
    if not isinstance(payload, dict) or not payload.get("status"):
        raise ValueError("官方宠物站接口状态异常")
    return payload


def _clean_official_rich_text(value: Any) -> str:
    text = str(value or "")
    text = text.replace("#r", "\n")
    text = re.sub(r"#[A-Za-z]+(?:\d+)?:?", "", text)
    return "\n".join(part.strip() for part in text.splitlines() if part.strip())


def _range_attributes(value: Any, prefix: str) -> dict[str, Any]:
    parts = [part.strip() for part in str(value or "").split(",") if part.strip()]
    if not parts:
        return {}
    converted: list[int | float | str] = []
    for part in parts[:2]:
        try:
            converted.append(float(part) if "." in part else int(part))
        except ValueError:
            converted.append(part)
    result: dict[str, Any] = {f"{prefix}_minimum": converted[0]}
    result[f"{prefix}_maximum"] = converted[-1]
    return result


def _official_summon_entities(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    data_rows = list(payload.get("data") or [])
    if not data_rows:
        raise ValueError("官方宠物站接口没有版本数据")
    json_data = dict(data_rows[0].get("json_data") or {})
    skills = dict(json_data.get("skill_desc") or {})
    summons = dict(json_data.get("summon") or {})
    entities: list[dict[str, Any]] = []
    for skill_id, skill in skills.items():
        skill = dict(skill or {})
        name = str(skill.get("name") or "").strip()
        if not name:
            continue
        entities.append(_entity(
            "SUMMON_SKILL", name, category="召唤兽技能",
            attributes={"official_skill_id": str(skill_id)},
            effect=_clean_official_rich_text(skill.get("desc")),
            position=f"skill_desc.{skill_id}",
        ))
    for summon_id, summon in summons.items():
        summon = dict(summon or {})
        name = str(summon.get("name") or "").strip()
        if not name:
            continue
        skill_ids = list(dict.fromkeys(
            skill_id.strip()
            for field in ("skill1", "skill2", "skill_base")
            for skill_id in str(summon.get(field) or "").split(",")
            if skill_id.strip()
        ))
        skill_names = [
            str((skills.get(skill_id) or {}).get("name") or skill_id)
            for skill_id in skill_ids
        ]
        attributes: dict[str, Any] = {
            "official_summon_id": str(summon_id),
            "summon_type": str(summon.get("iType") or ""),
            "appearance_scene": str(summon.get("scene") or ""),
            "skill_ids": skill_ids,
            "skills": skill_names,
            "guide_available": str(summon.get("guide") or "") == "1",
        }
        carry_level = str(summon.get("carry_lv") or "").strip()
        attributes["carry_level"] = int(carry_level) if carry_level.isdigit() else carry_level
        for field, prefix in (
            ("iStr", "attack_aptitude"), ("iDef", "defense_aptitude"),
            ("iCor", "health_aptitude"), ("iMag", "magic_aptitude"),
            ("iDex", "dodge_aptitude"), ("iSpe", "speed_aptitude"),
            ("grow", "growth"), ("iRes", "lifespan"),
        ):
            attributes.update(_range_attributes(summon.get(field), prefix))
        entities.append(_entity(
            "SUMMON", name, category="官方宠物站召唤兽",
            attributes=attributes,
            effect=_clean_official_rich_text(summon.get("desc")),
            usage=(f"参战等级：{attributes['carry_level']}；技能：" + "、".join(skill_names)),
            restrictions={"carry_level": attributes["carry_level"]},
            position=f"summon.{summon_id}",
        ))
    return entities


def _entity(
    entity_type: str,
    name: str,
    *,
    category: str,
    attributes: Mapping[str, Any] | None = None,
    effect: str = "",
    usage: str = "",
    position: str = "",
    restrictions: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "entity_type": entity_type,
        "entity_name": str(name).strip(" ：:"),
        "aliases": [],
        "category": category,
        "attributes": dict(attributes or {}),
        "effect_text": str(effect).strip(),
        "usage_text": str(usage).strip(),
        "restrictions": dict(restrictions or {}),
        "source_position": position,
    }


def _title_entity(spec: OfficialSourceSpec, document: Mapping[str, Any], entity_type: str) -> list[dict[str, Any]]:
    title = str(document.get("title") or spec.category).strip()
    body = str(document.get("article_text") or document.get("text") or "")[:16000]
    return [_entity(entity_type, title, category=spec.category, effect=body, position="页面正文")]


def _entities_from_document(spec: OfficialSourceSpec, document: Mapping[str, Any]) -> list[dict[str, Any]]:
    tables = list(document.get("tables") or [])
    rows: list[dict[str, Any]] = []
    if spec.parser_kind == "EQUIPMENT_SPECIAL":
        if tables:
            for index, cells in enumerate(tables[0][1:], 2):
                if len(cells) >= 3 and cells[0]:
                    anger = int(cells[1]) if str(cells[1]).isdigit() else None
                    rows.append(_entity(
                        "EQUIPMENT_SPECIAL_SKILL", cells[0], category="装备特技",
                        attributes={"anger_cost": anger}, effect=cells[2],
                        position=f"特技表第{index}行",
                    ))
        if len(tables) >= 3:
            for index, cells in enumerate(tables[2], 1):
                if len(cells) >= 3 and cells[0] and cells[0] not in {"名称", "特效名称"}:
                    rows.append(_entity(
                        "EQUIPMENT_SPECIAL_EFFECT", cells[0], category="装备特效",
                        effect=cells[2], position=f"特效表第{index}行",
                    ))
    elif spec.parser_kind == "GEM" and tables:
        for index, cells in enumerate(tables[0][1:], 2):
            if len(cells) >= 4 and cells[1]:
                rows.append(_entity(
                    "GEM", cells[1], category="宝石",
                    attributes={"allowed_equipment": cells[2], "per_level_effect": cells[3]},
                    effect=cells[3], restrictions={"allowed_equipment": cells[2]},
                    position=f"宝石表第{index}行",
                ))
    elif spec.parser_kind == "ITEM_TABLE" and tables:
        for index, cells in enumerate(tables[0][1:], 2):
            if len(cells) >= 3 and cells[1]:
                rows.append(_entity(
                    "ITEM", cells[1], category=spec.category, effect=cells[2],
                    position=f"道具表第{index}行",
                ))
    elif spec.parser_kind == "SPIRIT_ACCESSORY":
        type_names = {1: "戒指", 2: "耳饰", 3: "手镯", 4: "佩饰"}
        for table_index, accessory_type in type_names.items():
            if table_index >= len(tables):
                continue
            for row_index, cells in enumerate(tables[table_index][1:], 2):
                if len(cells) < 4 or not cells[2]:
                    continue
                level = int(cells[1]) if str(cells[1]).isdigit() else None
                rows.append(_entity(
                    "SPIRIT_ACCESSORY", cells[2], category=accessory_type,
                    attributes={"level": level, "part": accessory_type}, effect=cells[3],
                    position=f"{accessory_type}表第{row_index}行",
                ))
    elif spec.parser_kind == "SUMMON_ACCESSORY":
        if len(tables) >= 3:
            for index, cells in enumerate(tables[2][1:], 2):
                if len(cells) >= 2 and cells[0] and cells[1]:
                    rows.append(_entity(
                        "SUMMON_ACCESSORY", cells[1], category="召唤兽饰品",
                        attributes={"applicable_summon": cells[0]},
                        usage=f"适用于召唤兽：{cells[0]}", position=f"饰品表第{index}行",
                    ))
    elif spec.parser_kind == "SUMMON_APTITUDE" and len(tables) >= 2:
        for index, cells in enumerate(tables[1], 1):
            if len(cells) >= 2 and cells[0]:
                rows.append(_entity(
                    "SUMMON_RULE", cells[0], category="召唤兽资质",
                    effect=cells[1], position=f"资质说明第{index}行",
                ))
    elif spec.parser_kind == "STORY_SKILL" and tables:
        pending = ""
        for index, cells in enumerate(tables[0], 1):
            if cells and cells[0] and (len(cells) == 1 or not any(cells[1:])):
                pending = cells[0]
            elif pending and len(cells) >= 2:
                effect = next((cell for cell in reversed(cells) if cell), "")
                rows.append(_entity(
                    "STORY_SKILL", pending, category="剧情技能", effect=effect,
                    position=f"技能表第{index}行",
                ))
                pending = ""
    elif spec.parser_kind == "ACTIVITY_PAGE":
        rows.extend(_title_entity(spec, document, "ACTIVITY"))
    elif spec.parser_kind == "DUNGEON_PAGE":
        rows.extend(_title_entity(spec, document, "DUNGEON"))
    elif spec.parser_kind == "RUNE_PAGE":
        rows.extend(_title_entity(spec, document, "RUNE_RULE"))
    elif spec.parser_kind == "SUMMON_CULTIVATION":
        rows.extend(_title_entity(spec, document, "SUMMON_RULE"))
    elif spec.parser_kind == "SUMMON_EQUIPMENT_PAGE":
        rows.extend(_title_entity(spec, document, "SUMMON_EQUIPMENT"))
    elif spec.parser_kind == "WEAPON_PAGE":
        rows.extend(_title_entity(spec, document, "EQUIPMENT_RULE"))
    elif spec.parser_kind == "LIFE_SKILL":
        if len(tables) >= 2:
            for index, cells in enumerate(tables[1][1:], 2):
                if len(cells) >= 3 and cells[1]:
                    rows.append(_entity(
                        "LIFE_SKILL_RULE", cells[1], category="生活技能",
                        effect=cells[2], position=f"生活技能表第{index}行",
                    ))
        if not rows:
            rows.extend(_title_entity(spec, document, "LIFE_SKILL_RULE"))
    elif spec.parser_kind == "SUMMON_PAGE":
        rows.extend(_title_entity(spec, document, "SUMMON_RULE"))
    return [row for row in rows if row["entity_name"]]


class GameKnowledgeCatalogService:
    """Source-bound catalogue shared by search, equipment and activity advice."""

    def __init__(self, database_path: Path):
        self.database_path = Path(database_path).resolve()
        # GameRuleRepository normally initializes the schema before this
        # service.  Executing the shared initializer is avoided here to keep
        # the service dependency direction simple.

    @staticmethod
    def _default_fetch(url: str) -> bytes:
        request = Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 Chrome/126 Safari/537.36"
                )
            },
        )
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                with urlopen(request, timeout=25) as response:
                    return response.read()
            except Exception as exc:  # recorded by the caller after bounded retries
                last_error = exc
                if attempt < 2:
                    time.sleep(0.5 * (attempt + 1))
        assert last_error is not None
        raise last_error

    @staticmethod
    def _is_confirmable_official(url: str) -> bool:
        parsed = urlparse(url)
        return parsed.scheme == "https" and parsed.hostname in {
            "xyq.163.com", "xyq.netease.com", "comp-sync.webapp.163.com",
        }

    def _upsert_source(
        self,
        spec: OfficialSourceSpec,
        document: Mapping[str, Any],
        raw_bytes: bytes,
        entities: Sequence[Mapping[str, Any]],
        *,
        source_key: str | None = None,
        source_url: str | None = None,
        source_title: str | None = None,
        source_type: str = "OFFICIAL_WEB",
        trust_level: str = "S",
        review_status: str | None = None,
        game_version: str = "官方资料页（需结合最新维护公告）",
    ) -> dict[str, int]:
        digest = hashlib.sha256(raw_bytes).hexdigest()
        resolved_url = spec.url if source_url is None else str(source_url)
        source_key = source_key or ("OFFICIAL:" + resolved_url)
        fetched_at = _utc_now()
        review_status = review_status or (
            "CONFIRMED" if self._is_confirmable_official(resolved_url) else "PENDING_REVIEW"
        )
        resolved_title = source_title or str(document.get("title") or spec.category)
        with connect_game_rule_database(self.database_path) as connection:
            current = connection.execute(
                "SELECT * FROM game_knowledge_sources WHERE source_key=?", (source_key,)
            ).fetchone()
            changed = current is None or str(current["content_sha256"]) != digest
            if current is None:
                cursor = connection.execute(
                    """
                    INSERT INTO game_knowledge_sources(
                        source_key, source_url, source_title, source_type, trust_level,
                        game_version, fetched_at, content_sha256, raw_content, clean_text,
                        metadata_json, review_status, version_no
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                    """,
                    (
                        source_key, resolved_url, resolved_title, source_type, trust_level,
                        game_version, fetched_at, digest,
                        str(document.get("raw") or ""), str(document.get("text") or ""),
                        _json({"catalog_version": CATALOG_VERSION, "parser_kind": spec.parser_kind}),
                        review_status,
                    ),
                )
                source_id = int(cursor.lastrowid)
                version_no = 1
            else:
                source_id = int(current["source_id"])
                version_no = int(current["version_no"])
                if changed:
                    version_no += 1
                    connection.execute(
                        "UPDATE game_knowledge_entities SET rule_status='OBSOLETE', "
                        "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE source_id=?",
                        (source_id,),
                    )
                connection.execute(
                    """
                    UPDATE game_knowledge_sources SET
                        source_title=?, fetched_at=?, content_sha256=?, raw_content=?, clean_text=?,
                        metadata_json=?, review_status=?, version_no=?,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE source_id=?
                    """,
                    (
                        resolved_title, fetched_at, digest,
                        str(document.get("raw") or ""), str(document.get("text") or ""),
                        _json({"catalog_version": CATALOG_VERSION, "parser_kind": spec.parser_kind}),
                        review_status, version_no, source_id,
                    ),
                )
            if changed:
                connection.execute(
                    """
                    INSERT INTO game_knowledge_source_versions(
                        source_id, version_no, content_sha256, raw_content, clean_text,
                        fetched_at, metadata_json
                    ) VALUES(?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_id, version_no, digest, str(document.get("raw") or ""),
                        str(document.get("text") or ""), fetched_at,
                        _json({"parser_kind": spec.parser_kind}),
                    ),
                )
            inserted = 0
            for row in entities:
                connection.execute(
                    """
                    INSERT INTO game_knowledge_entities(
                        source_id, entity_type, entity_name, aliases_json, category,
                        level_min, level_max, attributes_json, effect_text, usage_text,
                        restrictions_json, source_position, rule_status, game_version, version_no
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(source_id, entity_type, entity_name, source_position) DO UPDATE SET
                        aliases_json=excluded.aliases_json, category=excluded.category,
                        level_min=excluded.level_min, level_max=excluded.level_max,
                        attributes_json=excluded.attributes_json, effect_text=excluded.effect_text,
                        usage_text=excluded.usage_text, restrictions_json=excluded.restrictions_json,
                        rule_status=excluded.rule_status, game_version=excluded.game_version,
                        version_no=excluded.version_no,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    """,
                    (
                        source_id, str(row.get("entity_type") or "REFERENCE"),
                        str(row.get("entity_name") or ""), _json(row.get("aliases") or []),
                        str(row.get("category") or spec.category), row.get("level_min"),
                        row.get("level_max"), _json(row.get("attributes") or {}),
                        str(row.get("effect_text") or ""), str(row.get("usage_text") or ""),
                        _json(row.get("restrictions") or {}), str(row.get("source_position") or ""),
                        review_status, game_version, version_no,
                    ),
                )
                inserted += 1
            return {"source_id": source_id, "entities": inserted, "changed": int(changed)}

    @staticmethod
    def _markdown_cells(line: str) -> list[str]:
        return [
            re.sub(r"\*+", "", cell).strip()
            for cell in str(line).strip().strip("|").split("|")
        ]

    def import_reviewed_local_markdown(self, path: Path) -> dict[str, Any]:
        """Import only explicit structured tables from a user-approved guide.

        This is B-level knowledge, never official S-level truth.  Account
        examples and rows containing unknown values are intentionally skipped.
        """

        source_path = Path(path).resolve()
        raw = source_path.read_bytes()
        text = raw.decode("utf-8-sig", "replace")
        entities: list[dict[str, Any]] = []
        section = ""
        battle_level: int | None = None
        for line_no, line in enumerate(text.splitlines(), 1):
            heading = re.match(r"^#{1,4}\s+(.+)$", line.strip())
            if heading:
                section = heading.group(1).strip()
                level_match = re.search(r"(\d+)级参战", section)
                battle_level = int(level_match.group(1)) if level_match else None
                continue
            if not line.lstrip().startswith("|") or re.match(r"^\s*\|?\s*:?-+", line):
                continue
            cells = self._markdown_cells(line)
            if battle_level and len(cells) >= 7 and cells[0] not in {"名称", "宠物"}:
                name = cells[0].strip()
                numeric = cells[1:6]
                if not name or any(value in {"", "—", "-", "待官方数据"} for value in numeric):
                    continue
                try:
                    attributes = {
                        "battle_level": battle_level,
                        "attack_aptitude_max": int(float(numeric[0])),
                        "defense_aptitude_max": int(float(numeric[1])),
                        "health_aptitude_max": int(float(numeric[2])),
                        "magic_aptitude_max": int(float(numeric[3])),
                        "speed_aptitude_max": int(float(numeric[4])),
                        "growth_max": float(cells[6]),
                        "innate_skills": cells[7] if len(cells) > 7 else "",
                    }
                except ValueError:
                    continue
                entities.append(_entity(
                    "SUMMON", name, category=f"{battle_level}级参战召唤兽",
                    attributes=attributes,
                    effect=f"本地交叉整理的参战{battle_level}级资质上限参考",
                    position=f"{section} 表格第{line_no}行",
                ))
            elif "宠物装备名称" in section and len(cells) >= 4 and cells[0] != "等级":
                try:
                    level = int(cells[0])
                except ValueError:
                    continue
                for part, name in zip(("项圈", "铠甲", "护腕"), cells[1:4]):
                    if name and name not in {"—", "-"}:
                        entities.append(_entity(
                            "SUMMON_EQUIPMENT", name, category="召唤兽装备",
                            attributes={"level": level, "part": part},
                            usage=f"{level}级召唤兽{part}",
                            position=f"宠物装备名称表第{line_no}行-{part}",
                        ))
        document = {
            "raw": text,
            "title": source_path.stem,
            "text": text,
            "tables": [],
        }
        source_key = "LOCAL_REVIEWED:" + hashlib.sha256(
            str(source_path).lower().encode("utf-8")
        ).hexdigest()
        result = self._upsert_source(
            OfficialSourceSpec(str(source_path), "LOCAL_REVIEWED_MARKDOWN", "本地审核资料"),
            document,
            raw,
            entities,
            source_key=source_key,
            source_url="",
            source_title=source_path.stem,
            source_type="LOCAL_REVIEWED_GUIDE",
            trust_level="B",
            review_status="CONFIRMED",
            game_version="本地资料标注版本；数值使用前需与当前维护公告核对",
        )
        coverage = self.refresh_coverage()
        return {
            "source_file": str(source_path),
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "entity_count": len(entities),
            **result,
            "coverage": coverage,
            "policy": "B级已审核参考；不会覆盖官方S级规则或账号事实。",
        }

    def import_official_catalog(
        self,
        *,
        fetcher: Callable[[str], bytes] | None = None,
        specs: Iterable[OfficialSourceSpec] = OFFICIAL_SOURCE_SPECS,
    ) -> dict[str, Any]:
        loader = fetcher or self._default_fetch
        successes: list[dict[str, Any]] = []
        failures: list[dict[str, str]] = []
        digests: list[str] = []
        for spec in tuple(specs):
            try:
                if spec.parser_kind == "SUMMON_API":
                    keys_raw = loader(spec.url)
                    keys_payload = _parse_jsonp(keys_raw)
                    versions = list(keys_payload.get("version") or [])
                    if not versions:
                        raise ValueError("官方宠物站接口没有可用版本")
                    version = int(versions[0])
                    data_url = OFFICIAL_SUMMON_DATA_URL.format(version=version)
                    data_raw = loader(data_url)
                    payload = _parse_jsonp(data_raw)
                    entities = _official_summon_entities(payload)
                    data_rows = list(payload.get("data") or [])
                    op_time = str(data_rows[0].get("op_time") or "") if data_rows else ""
                    raw = keys_raw + b"\n" + data_raw
                    document = {
                        "raw": raw.decode("utf-8", "strict"),
                        "title": "梦幻西游电脑版官方宠物站数据",
                        "text": (
                            f"官方数据版本：{version}\n数据时间：{op_time}\n"
                            f"召唤兽与技能实体：{len(entities)}"
                        ),
                        "tables": [],
                    }
                    result = self._upsert_source(
                        spec, document, raw, entities,
                        source_key="OFFICIAL:XYQ_SUMMON_INFO_API",
                        source_url=data_url,
                        source_title="梦幻西游电脑版官方宠物站数据",
                        game_version=f"官方宠物站数据版本{version}；数据时间{op_time}",
                    )
                    result["official_data_version"] = version
                    result["official_data_time"] = op_time
                    reported_url = data_url
                else:
                    raw = loader(spec.url)
                    if not raw:
                        raise ValueError("官方页面返回空内容")
                    document = _parse_document(raw)
                    entities = _entities_from_document(spec, document)
                    result = self._upsert_source(spec, document, raw, entities)
                    reported_url = spec.url
                digests.append(hashlib.sha256(raw).hexdigest())
                successes.append({
                    "url": reported_url, "title": document.get("title"),
                    "parser_kind": spec.parser_kind, **result,
                })
            except Exception as exc:  # keep a complete, inspectable import report
                failures.append({"url": spec.url, "error": f"{type(exc).__name__}: {exc}"})
        coverage = self.refresh_coverage()
        batch_digest = hashlib.sha256("|".join(digests).encode("ascii")).hexdigest()[:20]
        batch_key = f"official-catalog-v1:{batch_digest}"
        summary = {
            "catalog_version": CATALOG_VERSION,
            "sources_ok": len(successes),
            "sources_failed": len(failures),
            "entities": sum(int(row["entities"]) for row in successes),
            "failures": failures,
        }
        with connect_game_rule_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO game_knowledge_import_batches(
                    batch_key, source_count, entity_count, relation_count,
                    import_status, summary_json, completed_at
                ) VALUES(?, ?, ?, 0, ?, ?, ?)
                ON CONFLICT(batch_key) DO UPDATE SET
                    source_count=excluded.source_count, entity_count=excluded.entity_count,
                    import_status=excluded.import_status, summary_json=excluded.summary_json,
                    completed_at=excluded.completed_at
                """,
                (
                    batch_key, len(successes), summary["entities"],
                    "COMPLETED" if not failures else "FAILED", _json(summary), _utc_now(),
                ),
            )
        return {"batch_key": batch_key, "sources": successes, "failures": failures, "coverage": coverage}

    def refresh_coverage(self) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        with connect_game_rule_database(self.database_path) as connection:
            for spec in DOMAIN_SPECS:
                if spec.get("native"):
                    total = int(connection.execute(
                        f'SELECT COUNT(*) FROM "{spec["native"]}"'
                    ).fetchone()[0])
                    confirmed = total
                else:
                    total = int(connection.execute(
                        "SELECT COUNT(*) FROM game_knowledge_entities WHERE entity_type=?",
                        (str(spec.get("entity") or ""),),
                    ).fetchone()[0])
                    confirmed = int(connection.execute(
                        "SELECT COUNT(*) FROM game_knowledge_entities "
                        "WHERE entity_type=? AND rule_status='CONFIRMED'",
                        (str(spec.get("entity") or ""),),
                    ).fetchone()[0])
                minimum = int(spec.get("minimum") or 1)
                status = "EMPTY" if confirmed == 0 else ("BASELINE" if confirmed >= minimum else "PARTIAL")
                missing = list(spec.get("missing") or [])
                if status != "BASELINE" and not missing:
                    missing.append("尚未达到可用基础覆盖")
                notes = "BASELINE仅表示已有可用基础，不代表覆盖游戏全部历史与当前版本内容。"
                connection.execute(
                    """
                    INSERT INTO knowledge_domain_coverage(
                        domain_key, display_name, expected_scope, source_policy,
                        current_count, confirmed_count, coverage_status,
                        missing_json, notes, audited_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(domain_key) DO UPDATE SET
                        display_name=excluded.display_name, expected_scope=excluded.expected_scope,
                        source_policy=excluded.source_policy, current_count=excluded.current_count,
                        confirmed_count=excluded.confirmed_count,
                        coverage_status=excluded.coverage_status,
                        missing_json=excluded.missing_json, notes=excluded.notes,
                        audited_at=excluded.audited_at
                    """,
                    (
                        spec["key"], spec["name"], spec["scope"],
                        "官方S级 > 已审核A/B级 > 普通经验C级；版本变化需重新核验",
                        total, confirmed, status, _json(missing), notes, _utc_now(),
                    ),
                )
                results.append({
                    "domain_key": spec["key"], "display_name": spec["name"],
                    "current_count": total, "confirmed_count": confirmed,
                    "coverage_status": status, "missing": missing, "notes": notes,
                })
        return results

    def coverage_report(self) -> list[dict[str, Any]]:
        with connect_game_rule_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM knowledge_domain_coverage ORDER BY domain_key"
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["missing"] = json.loads(item.pop("missing_json") or "[]")
            result.append(item)
        return result

    def search(self, query: str, *, limit: int = 12, entity_types: Sequence[str] = ()) -> list[dict[str, Any]]:
        text = re.sub(r"\s+", "", str(query or ""))
        if not text:
            return []
        terms = re.findall(r"[\u4e00-\u9fffA-Za-z0-9·]{2,20}", text)
        terms.extend(token for token in (
            "高级必杀", "装备特技", "装备特效", "宝石", "符石", "召唤兽", "灵饰",
            "抓鬼", "师门", "押镖", "剧情技能",
        ) if token in text)
        terms = list(dict.fromkeys([text, *terms]))[:12]
        with connect_game_rule_database(self.database_path) as connection:
            clauses = [
                "e.rule_status='CONFIRMED'", "s.review_status='CONFIRMED'",
                "(? LIKE '%' || e.entity_name || '%' OR " + " OR ".join(
                    "e.entity_name LIKE ? OR e.aliases_json LIKE ? OR e.effect_text LIKE ? OR e.usage_text LIKE ?"
                    for _ in terms
                ) + ")",
            ]
            params: list[Any] = [text]
            for term in terms:
                value = f"%{term}%"
                params.extend((value, value, value, value))
            if entity_types:
                clauses.append("e.entity_type IN (" + ",".join("?" for _ in entity_types) + ")")
                params.extend(str(value) for value in entity_types)
            sql = (
                "SELECT e.*, s.source_title, s.source_url, s.source_type, s.trust_level, "
                "s.published_at, s.fetched_at FROM game_knowledge_entities e "
                "JOIN game_knowledge_sources s USING(source_id) WHERE "
                + " AND ".join(clauses)
            )
            candidates = connection.execute(sql, params).fetchall()
        scored: list[tuple[float, dict[str, Any]]] = []
        for row in candidates:
            item = dict(row)
            item["aliases"] = json.loads(item.pop("aliases_json") or "[]")
            item["attributes"] = json.loads(item.pop("attributes_json") or "{}")
            item["restrictions"] = json.loads(item.pop("restrictions_json") or "{}")
            haystack = " ".join((item["entity_name"], item["effect_text"], item["usage_text"]))
            score = 0.0
            if item["entity_name"] in text or text in item["entity_name"]:
                score += 20
            score += sum(5 for term in terms if term in item["entity_name"])
            score += sum(1 for term in terms if term in haystack)
            score += {"S": 4, "A": 3, "B": 2, "C": 1}.get(item["trust_level"], 0)
            scored.append((score, item))
        scored.sort(key=lambda pair: (-pair[0], pair[1]["entity_name"]))
        return [item for _score, item in scored[: max(1, int(limit))]]

    def ai_context(self, query: str, *, limit: int = 10) -> dict[str, Any]:
        rows = self.search(query, limit=limit)
        return {
            "catalog_version": CATALOG_VERSION,
            "matches": [
                {
                    "entity_type": row["entity_type"], "entity_name": row["entity_name"],
                    "category": row["category"], "attributes": row["attributes"],
                    "effect": row["effect_text"], "usage": row["usage_text"],
                    "restrictions": row["restrictions"], "source_title": row["source_title"],
                    "source_url": row["source_url"], "trust_level": row["trust_level"],
                    "game_version": row["game_version"],
                }
                for row in rows
            ],
            "coverage_policy": "只返回已确认来源；没有覆盖时进入知识缺口流程，不根据名称猜效果。",
        }

    def answer_query(self, question: str) -> dict[str, Any] | None:
        rows = self.search(question, limit=8)
        if not rows:
            return None
        text = str(question or "")
        if any(token in text for token in ("资质", "成长", "参战等级", "召唤兽", "宝宝")):
            exact_summons = [
                row for row in rows
                if row["entity_type"] == "SUMMON" and row["entity_name"] in text
            ]
            if exact_summons:
                rows = exact_summons
        elif "副本" in text:
            filtered = [row for row in rows if row["entity_type"] in {"DUNGEON", "ACTIVITY"}]
            rows = filtered or rows
        elif any(token in text for token in ("装备特技", "特技", "装备特效", "特效")):
            filtered = [
                row for row in rows
                if row["entity_type"] in {"EQUIPMENT_SPECIAL_SKILL", "EQUIPMENT_SPECIAL_EFFECT"}
            ]
            rows = filtered or rows
        elif "技能" in text:
            filtered = [
                row for row in rows
                if row["entity_type"] in {"SUMMON_SKILL", "LIFE_SKILL_RULE", "STORY_SKILL"}
            ]
            rows = filtered or rows
        exact = [row for row in rows if row["entity_name"] in text]
        exact_names = [str(row["entity_name"]) for row in exact]
        exact = [
            row for row in exact
            if not any(
                str(row["entity_name"]) != other
                and str(row["entity_name"]) in other
                for other in exact_names
            )
        ]
        selected_candidates = exact or rows[:3]
        selected = []
        seen_entities: set[tuple[str, str]] = set()
        for row in selected_candidates:
            key = (str(row.get("entity_type") or ""), str(row.get("entity_name") or ""))
            if key in seen_entities:
                continue
            seen_entities.add(key)
            selected.append(row)
        parts = []
        for row in selected[:5]:
            details = row["effect_text"] or row["usage_text"]
            if row["attributes"]:
                attribute_parts = []
                for key, value in row["attributes"].items():
                    if key in HIDDEN_ATTRIBUTE_KEYS:
                        continue
                    label = ATTRIBUTE_DISPLAY_NAMES.get(key, key)
                    display_value = "、".join(str(item) for item in value) if isinstance(value, list) else value
                    attribute_parts.append(f"{label}：{display_value}")
                attribute_text = "；".join(attribute_parts)
                details = "；".join(value for value in (attribute_text, details) if value)
            parts.append(
                f"- {row['entity_name']}：{details or '官方资料页已收录，具体说明见来源'}"
                f"\n  来源：{row['source_title']}（{row['trust_level']}级） {row['source_url']}"
            )
        response = (
            "【结论】\n" + "\n".join(parts) + "\n\n"
            "【依据】\n以上内容来自已确认的来源绑定知识目录；没有读取账号快照。\n\n"
            "【风险提醒】\n官网静态资料页可能早于当前维护版本；涉及近期调整时必须再核对最新维护公告。"
        )
        return {"response": response, "matches": selected, "blocked": False}
