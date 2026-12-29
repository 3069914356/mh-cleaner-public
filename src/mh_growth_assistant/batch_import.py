from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from mh_cleaner.markdown_parser import looks_like_markdown_ai_history

from .batch_import_database import (
    connect_batch_import_database,
    initialize_batch_import_database,
)
from .database import connect_database
from .analysis_repository import AnalysisRepository
from .knowledge_repository import KnowledgeRepository
from .personal_loader import (
    SUPPORTED_PERSONAL_EXTENSIONS,
    LoadedPersonalDocument,
    PersonalDocumentLoadError,
    load_personal_document,
)
from .repository import GrowthRepository, ValidationError
from .content_analysis import (
    CONTENT_ANALYSIS_DATABASE,
    ContentAnalysisRepository,
    canonical_json,
)


CONTENT_ACCOUNT = "A. 账号基础信息"
CONTENT_CHARACTER = "B. 人物属性"
CONTENT_EQUIPMENT = "C. 装备信息"
CONTENT_PET = "D. 宝宝信息"
CONTENT_PET_EQUIPMENT = "E. 宝宝装备"
CONTENT_CULTIVATION = "F. 修炼与资源"
CONTENT_AI_HISTORY = "G. 历史AI方案"
CONTENT_PRICE_HISTORY = "H. 历史价格资料"
CONTENT_UNCERTAIN = "待人工确认"

REFERENCE_CONTENT_TYPES = frozenset({CONTENT_AI_HISTORY, CONTENT_PRICE_HISTORY})

IMPORT_MODE_FIRST = "FIRST_IMPORT"
IMPORT_MODE_UPDATE = "EXISTING_UPDATE"

CONFIDENCE_HIGH = "高"
CONFIDENCE_MEDIUM = "中"
CONFIDENCE_LOW = "低"


def _is_account_fact_path(value: str | Path) -> bool:
    """Recognize the dedicated highest-priority account fact source folder."""
    try:
        return any(part.strip() == "账号属性" for part in Path(value).parts)
    except (TypeError, ValueError):
        return False

_SLOT_WORDS = {
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "6": 6,
}

_EQUIPMENT_SLOTS = (
    "武器",
    "头盔",
    "发钗",
    "项链",
    "衣服",
    "女衣",
    "男衣",
    "腰带",
    "鞋子",
    "戒指",
    "耳饰",
    "手镯",
    "佩饰",
)

_PET_EQUIPMENT_TYPES = ("项圈", "铠甲", "护腕", "宠物饰品", "宝宝饰品")

_EQUIPMENT_SLOT_ALIASES = {
    "武": "武器",
    "头": "头盔/发钗",
    "盔": "头盔/发钗",
    "头盔": "头盔/发钗",
    "发钗": "头盔/发钗",
    "链": "项链",
    "衣": "衣服",
    "女衣": "衣服",
    "男衣": "衣服",
    "腰": "腰带",
    "鞋": "鞋子",
}

_PAIRABLE_LABELS = {
    "账号名称", "角色名称", "角色名", "服务器", "区服", "等级", "人物等级",
    "门派", "五开位置", "号位", "位置", "气血", "魔法", "伤害", "法伤",
    "防御", "法防", "速度", "力量", "魔力", "体质", "耐力", "敏捷", "部位",
    "装备名称", "名称", "属性", "特技", "套装", "宝石", "宝宝名称",
    "宠物名称", "类型", "成长", "资质", "技能", "装备类型", "人物修炼",
    "宝宝修炼", "门派技能", "辅助技能", "攻击资质", "防御资质", "体力资质",
    "法力资质", "速度资质", "技能数量", "符石等级", "孔数",
    "加点", "法修", "攻修", "防修", "抗修", "双抗", "强身",
    "性别", "角色造型", "人物角色", "角色模型", "武器类型", "团队职责",
}


@dataclass(frozen=True, slots=True)
class BatchPreviewResult:
    batch_id: int
    selected_files: int
    parsed_files: int
    failed_files: int
    segments: int
    pending_segments: int
    unresolved_conflicts: int
    duplicate_contents: int = 0
    merged_contents: int = 0
    historical_versions: int = 0
    analysis_conflicts: int = 0


@dataclass(frozen=True, slots=True)
class BatchConfirmationResult:
    batch_id: int
    status: str
    group_id: int
    account_ids: tuple[int, ...]
    snapshot_ids: tuple[int, ...]
    personal_document_ids: tuple[int, ...]
    skipped_segments: int


@dataclass(frozen=True, slots=True)
class FinalImportResult:
    confirmation: BatchConfirmationResult
    price_record_ids: tuple[int, ...]
    historical_ai_plan_count: int


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_token(value: Any) -> str:
    return re.sub(r"[\s·._\-—（）()]+", "", str(value or "")).casefold()


def _names_are_aliases(first: Any, second: Any) -> bool:
    left = _normalize_token(first)
    right = _normalize_token(second)
    return bool(left and right and (left == right or (min(len(left), len(right)) >= 2 and (left in right or right in left))))


def _infer_account_type(
    identity: Mapping[str, Any] | None,
    context: str = "",
) -> str:
    identity = identity or {}
    explicit = str(identity.get("account_type") or "").strip()
    if explicit in {"参战账号", "辅助账号", "仓库账号", "摆摊账号"}:
        return explicit
    combined = f"{identity.get('role_position') or ''}\n{context}"
    if any(marker in combined for marker in ("辅助账号", "不参战", "非参战")):
        return "辅助账号"
    if any(marker in combined for marker in ("仓库账号", "仓库号")):
        return "仓库账号"
    if any(marker in combined for marker in ("摆摊账号", "摆摊号")):
        return "摆摊账号"
    return "参战账号"


def _slot_from_text(text: str) -> int | None:
    patterns = (
        r"(?:五开位置|五开号位|账号编号|编号|号位|位置)\s*[:：=|]?\s*第?([一二三四五六1-6])号?",
        r"(?:^|\s|[-_（(：·])第?([一二三四五六1-6])号(?:\s|$|[-_）)：·])",
        r"(?:^|\s|[-_（(：·])号\s*([一二三四五六1-6])(?:\s|$|[-_）)：·（(])",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return _SLOT_WORDS.get(match.group(1))
    return None


_ACCOUNT_HEADING_PATTERN = re.compile(
    r"^\s{0,3}(?P<marks>#{1,6})\s*"
    r"(?:(?:账号|角色)?\s*)?"
    r"(?:(?:号\s*(?P<slot_a>[一二三四五六1-6]))|"
    r"(?P<slot_b>[一二三四五六1-6])\s*号)"
    r"\s*[·.、:：\-—\s]+"
    r"(?P<name>[^（(｜|\n]+?)\s*"
    r"(?:[（(](?P<meta>[^）)]*)[）)])?\s*$"
)


def _account_heading_identity(text: str) -> dict[str, Any]:
    """Extract identity from headings such as ``## 号1·执念（109PT）``."""
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        line = raw_line if raw_line.lstrip().startswith("#") else f"## {raw_line.strip()}"
        match = _ACCOUNT_HEADING_PATTERN.match(line)
        if not match:
            continue
        slot_token = match.group("slot_a") or match.group("slot_b")
        slot_no = _SLOT_WORDS.get(slot_token)
        name = match.group("name").strip(" ·.-—：:")
        meta = (match.group("meta") or "").strip()
        identity: dict[str, Any] = {"slot_no": slot_no, "character_name": name}
        sect_aliases = {
            "PT": "普陀山", "普陀": "普陀山", "普陀山": "普陀山",
            "TG": "天宫", "天宫": "天宫", "WDD": "无底洞", "无底洞": "无底洞",
            "NR": "女儿村", "女儿": "女儿村", "女儿村": "女儿村",
            "LG": "龙宫", "龙宫": "龙宫", "SML": "神木林", "神木林": "神木林",
        }
        for token, sect in sect_aliases.items():
            if re.search(rf"(?<![A-Za-z]){re.escape(token)}(?![A-Za-z])", meta, re.IGNORECASE):
                identity["sect"] = sect
                break
        role_parts = [
            part.strip()
            for part in re.split(r"[·|，,]", meta)
            if any(marker in part for marker in ("摆摊", "仓库", "不参战", "队长", "主", "副", "奶", "固伤", "物理"))
        ]
        if "不参战" in text[:500] or "摆摊专用" in text[:500]:
            # The heading often already contains ``摆摊专用``.  Replace that
            # partial label with one canonical non-combat role instead of
            # producing ``摆摊专用·摆摊专用·不参战`` in the preview.
            role_parts = [part for part in role_parts if "摆摊" not in part and "不参战" not in part]
            role_parts.append("摆摊专用·不参战")
        if role_parts:
            identity["role_position"] = "·".join(dict.fromkeys(role_parts))
        return {key: value for key, value in identity.items() if value not in (None, "")}
    return {}


def _semantic_lines(content: str) -> list[str]:
    lines: list[str] = []
    for raw in content.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = _semantic_markdown_line(raw)
        if not line:
            continue
        cell = re.match(r"^[A-Z]+\d+（[^）]+）：(.*)$", line)
        if cell:
            line = cell.group(1).strip()
        table_row = re.match(r"^第\d+行：(.*)$", line)
        if table_row:
            line = table_row.group(1).strip()
        if line:
            lines.append(line)

    expanded: list[str] = []
    table_headers: list[str] | None = None
    for line in lines:
        if "|" in line:
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            cells = [cell for cell in cells if cell]
            if (
                len(cells) == 2
                and cells[0].rstrip("：:=|").strip() in _PAIRABLE_LABELS
                and not re.fullmatch(r":?-{3,}:?", cells[1])
            ):
                expanded.append(f"{cells[0].rstrip('：:=|').strip()}：{cells[1]}")
                continue
            header_hits = sum(
                cell.rstrip("：:=|").strip() in _PAIRABLE_LABELS for cell in cells
            )
            if len(cells) >= 2 and header_hits >= 2:
                table_headers = cells
                continue
            if table_headers and len(cells) == len(table_headers):
                expanded.extend(
                    f"{header.rstrip('：:=|').strip()}：{value}"
                    for header, value in zip(table_headers, cells)
                    if value
                )
                continue
        else:
            table_headers = None
        expanded.append(line)

    paired = list(expanded)
    for index, line in enumerate(expanded[:-1]):
        if line.rstrip("：:=|").strip() in _PAIRABLE_LABELS:
            next_value = expanded[index + 1]
            if not any(marker in next_value for marker in ("【", "工作表", "单元格文字")):
                paired.append(f"{line.rstrip('：:=|').strip()}：{next_value}")
    return paired


def _semantic_markdown_line(raw: str) -> str:
    """Turn Markdown decoration into importable text without executing anything."""
    line = str(raw or "").strip()
    if not line or line in {"【Markdown标题结构】", "【Markdown正文】"}:
        return ""
    if re.match(r"^H[1-6]｜原文第\d+行｜", line):
        return ""
    if line.startswith("主标题："):
        line = line.removeprefix("主标题：").strip()
    line = re.sub(r"^#{1,6}\s+", "", line)
    line = re.sub(r"^>\s?", "", line)
    line = re.sub(r"^(?:[-+*]|\d+[.)])\s+", "", line)
    if re.fullmatch(r"\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?", line):
        return ""
    return line.strip()


def _find_value(text: str, labels: Sequence[str]) -> str:
    label_expression = "|".join(re.escape(label) for label in sorted(labels, key=len, reverse=True))
    pattern = rf"(?:^|[\n|，,；;])\s*(?:{label_expression})\s*[:：=|]\s*([^\n|，,；;]+)"
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(1).strip() if match else ""


def _find_number(text: str, labels: Sequence[str], *, integer: bool = True) -> int | float | None:
    label_expression = "|".join(re.escape(label) for label in sorted(labels, key=len, reverse=True))
    pattern = rf"(?:^|[\n|，,；;])\s*(?:{label_expression})\s*[:：=|]?\s*(-?\d+(?:\.\d+)?)"
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
        return None
    value = float(match.group(1))
    return int(value) if integer and value.is_integer() else value


def _line_value(line: str, labels: Sequence[str]) -> str:
    return _find_value("\n" + line, labels)


_CHINESE_NUMBERS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
                    "七": 7, "八": 8, "九": 9, "十": 10}


def _compact_numeric_fields(text: str, mappings: Sequence[tuple[str, Sequence[str]]]) -> dict[str, int]:
    """Extract explicit ``标签+数字`` facts without inferring missing values."""
    result: dict[str, int] = {}
    for field, labels in mappings:
        expression = "|".join(re.escape(label) for label in sorted(labels, key=len, reverse=True))
        pattern = rf"(?:^|[\s·，,；;|:：（(])(?:{expression})\s*[+:：=]?\s*(-?\d+)"
        match = re.search(pattern, str(text or ""), re.IGNORECASE)
        if match:
            result[field] = int(match.group(1))
    return result


_EQUIPMENT_NUMERIC_MAPPINGS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("spell_damage_stat", ("法术伤害", "法伤")),
    ("hit", ("命中", "命")),
    ("damage_stat", ("伤害", "伤")),
    ("defense_stat", ("防御", "防")),
    ("hp_stat", ("气血", "气")),
    ("mp_stat", ("魔法", "魔")),
    ("spirit_stat", ("灵力", "灵")),
    ("speed_stat", ("速度", "速")),
    ("strength_stat", ("力量", "力")),
    ("magic_stat", ("魔力",)),
    ("constitution_stat", ("体质", "体")),
    ("endurance_stat", ("耐力", "耐")),
    ("agility_stat", ("敏捷", "敏")),
)

_PET_NUMERIC_MAPPINGS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("attack_qualification", ("攻击资质", "攻资")),
    ("defense_qualification", ("防御资质", "防资")),
    ("health_qualification", ("体力资质", "体资")),
    ("mana_qualification", ("法力资质", "法资")),
    ("speed_qualification", ("速度资质", "速资")),
    ("spell_damage_stat", ("法术伤害", "法伤", "法")),
    ("attack_stat", ("攻击", "攻")),
    ("defense_stat", ("防御", "防")),
    ("hp_stat", ("气血", "血")),
    ("mp_stat", ("魔法", "魔")),
    ("speed_stat", ("速度", "速")),
)


def _skill_names(value: str) -> list[str]:
    ignored = {"无", "未记录", "待确认", "—", "-"}
    names = [
        re.sub(r"^[✅⭐⚠️]+|[✅⭐⚠️]+$", "", part).strip()
        for part in re.split(r"[·、，,；;|/+]+", str(value or ""))
    ]
    return [name for name in names if name and name not in ignored and not re.fullmatch(r"\d+技能", name)]


def _rune_and_gem_fields(text: str) -> dict[str, Any]:
    value = re.sub(r"[*`]", "", str(text or "")).strip()
    result: dict[str, Any] = {}
    sockets = re.search(r"(?<!\d)(\d+)\s*孔", value)
    if sockets:
        result["rune_socket_count"] = int(sockets.group(1))
    else:
        chinese_socket = re.search(r"([一二三四五六])\s*孔", value)
        if chinese_socket:
            result["rune_socket_count"] = _CHINESE_NUMBERS[chinese_socket.group(1)]
    rune_level = re.search(r"符石(?:等级)?\s*[:：=]?\s*(\d+)\s*级?", value)
    if rune_level:
        result["rune_level"] = int(rune_level.group(1))
    gem_types = (
        "舍利子", "红玛瑙", "太阳石", "月亮石", "黑宝石", "光芒石",
        "翡翠石", "神秘石", "星辉石",
    )
    for gem_type in gem_types:
        if gem_type in value:
            result["gem_type"] = gem_type
            before = re.search(rf"(\d+)\s*(?:级|锻|段)?\s*{re.escape(gem_type)}", value)
            after = re.search(rf"{re.escape(gem_type)}\s*(\d+)\s*(?:级|锻|段)", value)
            level_match = before or after
            if level_match:
                result["gem_level"] = int(level_match.group(1))
            break
    rune_combinations = (
        "行云流水", "天雷地火", "万丈霞光", "飞檐走壁", "心灵手巧",
    )
    for combination in rune_combinations:
        combo = re.search(rf"{re.escape(combination)}\s*[（(]([^）)]{{1,12}})[）)]", value)
        if combo:
            result["rune_combination"] = f"{combination}({combo.group(1)})"
            break
    return result


def _parse_identity(text: str) -> dict[str, Any]:
    slot_no = _slot_from_text(text)
    identity = {
        "account_name": _find_value(text, ("账号名称", "游戏账号", "账号")),
        "character_name": _find_value(text, ("角色名称", "人物名称", "角色名")),
        "server_name": _find_value(text, ("服务器", "区服", "大区")),
        "sect": _find_value(text, ("门派",)),
        "slot_no": slot_no,
        "role_position": _find_value(text, ("队伍定位", "角色定位", "五开定位")),
        "gender": _find_value(text, ("性别",)),
        "character_role": _find_value(text, ("角色造型", "人物角色", "角色模型")),
        "race": _find_value(text, ("种族",)),
        "weapon_type": _find_value(text, ("武器类型", "当前武器类型")),
        "team_duty": _find_value(text, ("团队职责", "五开职责", "队内职责")),
        "account_type": _find_value(text, ("账号类型", "账户类型")),
    }
    gender = str(identity.get("gender") or "").strip()
    if gender:
        identity["gender"] = (
            "MALE" if gender in {"男", "男性", "男号", "MALE"}
            else "FEMALE" if gender in {"女", "女性", "女号", "FEMALE"}
            else ""
        )
    heading_identity = _account_heading_identity(text)
    for key, value in heading_identity.items():
        if identity.get(key) in (None, ""):
            identity[key] = value
    identity["account_type"] = _infer_account_type(identity, text[:4000])
    return {key: value for key, value in identity.items() if value not in (None, "")}


def _parse_group_metadata(text: str) -> dict[str, str]:
    semantic_text = "\n" + "\n".join(_semantic_lines(text))
    group_name = _find_value(
        semantic_text,
        ("五开组合名称", "五开名称", "组合名称", "五开组合", "队伍名称"),
    )
    server_name = _find_value(semantic_text, ("服务器", "区服", "大区"))
    if not group_name:
        level_match = re.search(r"(?<!\d)(\d{2,3})\s*五开", semantic_text)
        if level_match and server_name:
            short_server = re.split(r"[·｜|]", server_name)[-1]
            short_server = re.sub(r"[（(].*$", "", short_server).strip()
            group_name = f"{short_server}{level_match.group(1)}五开"
    return {
        key: value
        for key, value in {"group_name": group_name, "server_name": server_name}.items()
        if value
    }


def _parse_character(text: str) -> dict[str, Any]:
    safe_lines: list[str] = []
    blocked = False
    stop_sections = (
        "装备", "装备表", "人物装备", "当前装备", "法宝", "灵饰", "宝宝", "宠物",
        "召唤兽", "宠物装备", "宝宝装备", "未来采购", "仓库", "价格", "物价",
    )
    resume_sections = ("基础属性", "人物属性", "角色属性", "账号属性")
    for line in text.splitlines():
        section = line.strip(" #：:")
        if any(section == marker or section.startswith(marker) for marker in stop_sections):
            blocked = True
            continue
        if section in resume_sections:
            blocked = False
            continue
        if blocked or any(
            marker in line
            for marker in ("宝宝名称", "宠物名称", "召唤兽名称", "装备部位", "宝宝装备", "宠物装备")
        ):
            continue
        safe_lines.append(line)
    safe_text = "\n" + "\n".join(safe_lines)
    mapping: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("level", ("人物等级", "角色等级", "等级")),
        ("hp", ("气血", "HP")),
        ("mp", ("魔法", "MP")),
        ("damage", ("人物伤害", "伤害")),
        ("spell_damage", ("法术伤害", "法伤")),
        ("defense", ("人物防御", "防御")),
        ("speed", ("人物速度", "速度")),
        ("spell_defense", ("法术防御", "法防")),
        ("fixed_damage", ("固定伤害", "固伤")),
        ("healing", ("治疗能力", "治疗")),
        ("strength", ("力量",)),
        ("magic", ("魔力",)),
        ("constitution", ("体质",)),
        ("endurance", ("耐力",)),
        ("agility", ("敏捷",)),
    )
    result: dict[str, Any] = {}
    for field, labels in mapping:
        value = _find_number(safe_text, labels)
        if value is not None:
            result[field] = value
    if "level" not in result:
        heading = _account_heading_identity(safe_text)
        if heading:
            level_match = re.search(
                r"(?:号\s*[一二三四五六1-6]|[一二三四五六1-6]\s*号).*?[（(]\s*(\d{2,3})",
                safe_text,
            )
            if level_match:
                result["level"] = int(level_match.group(1))
    attribute_points = _find_value(safe_text, ("属性点", "加点方案", "人物加点"))
    if not attribute_points:
        attribute_points = _find_value(safe_text, ("加点",))
    if attribute_points:
        result["other_attributes"] = f"属性点：{attribute_points}"
    skill_levels: dict[str, int] = {}
    for match in re.finditer(
        r"(?:^|\n)\s*(强身|冥想|健身术|养生之道|逃离技巧|追捕技巧|"
        r"(?:门派|师门|辅助|生活)?技能[\u4e00-\u9fffA-Za-z0-9_]*)\s*[:：=|]?\s*[~≈]?\s*(\d+)",
        safe_text,
    ):
        skill_levels[match.group(1)] = int(match.group(2))
    school_text = _find_value(safe_text, ("门派技能", "师门技能", "主要技能等级"))
    for name, level in re.findall(r"([\u4e00-\u9fffA-Za-z]{2,12})\s*(\d{1,3})", school_text):
        skill_levels[name] = int(level)
    if skill_levels:
        result["skill_levels_json"] = json.dumps(
            skill_levels, ensure_ascii=False, sort_keys=True
        )
    return result


def _apply_equipment_line(item: dict[str, Any], line: str) -> None:
    cleaned_line = re.sub(r"^[\s>*-]+", "", str(line or "")).strip()
    if (
        re.match(r"^(?:旧|原装备|退休|备用|难度本|切换|替换前|曾用|仓库备选)", cleaned_line)
        or "已退休" in cleaned_line
    ):
        # These lines describe historical or alternate equipment inside the
        # current item's paragraph.  They are useful as notes/history, but must
        # never overwrite the current item's confirmed numeric fields.
        return
    name = _line_value(line, ("装备名称", "物品名称", "名称"))
    if name:
        item["item_name"] = name
    level = _find_number("\n" + line, ("装备等级", "物品等级", "等级"))
    if level is not None:
        item["item_level"] = int(level)
        level_text = _line_value(line, ("装备等级", "物品等级", "等级"))
        suffix = re.sub(r"^\s*\d{1,3}\s*", "", level_text).strip()
        if suffix and suffix not in {"愤怒", "专注"} and re.search(
            r"(?:枪|剑|刀|扇|锤|飘带|铠|衣|靴|鞋|腰带|头盔|发钗|项链)$", suffix
        ):
            item.setdefault("item_name", suffix)
    mappings = (
        ("primary_stats", ("主要属性", "基础属性", "属性")),
        ("special_effects", ("特技特效", "特技/套装", "特技", "特效")),
        ("set_effect", ("套装效果", "套装")),
        ("gem_summary", ("符石/宝石", "符石", "宝石段数", "宝石")),
    )
    for field, labels in mappings:
        value = _line_value(line, labels)
        if value:
            item[field] = value
    item.update(_compact_numeric_fields(line, _EQUIPMENT_NUMERIC_MAPPINGS))
    focused_spirit = re.search(r"(?:^|[：:·，,；;|])(?:专注)?灵\s*(-?\d+)", line)
    if focused_spirit:
        item["spirit_stat"] = int(focused_spirit.group(1))
    item.update(_rune_and_gem_fields(line))
    stat_text = _line_value(line, ("主要属性", "基础属性", "属性"))
    if stat_text:
        special_tokens = [
            token.strip()
            for token in re.split(r"[·，,；;|]", stat_text)
            if token.strip()
            and (
                not re.search(r"-?\d", token)
                or any(mark in token for mark in ("不磨", "易修", "高气血", "愤怒", "专注", "四孔", "空"))
            )
        ]
        if special_tokens:
            item["special_attributes"] = "·".join(dict.fromkeys(special_tokens))
        if not item.get("item_name"):
            leading = re.match(r"^([\u4e00-\u9fffA-Za-z]{2,16})(?=·(?:防|伤|气|魔|灵|速|敏|体|力|命)-?\d)", stat_text)
            if leading:
                item["item_name"] = leading.group(1)
    combined = _line_value(line, ("特技/套装",))
    if combined and combined not in {"—", "-"}:
        if "套" in combined:
            item["set_effect"] = combined
            if item.get("special_effects") == combined:
                item.pop("special_effects", None)
        else:
            item["special_effects"] = combined
    cost = _find_number("\n" + line, ("购买成本", "入手成本", "成本"), integer=False)
    if cost is not None:
        item["acquisition_cost_yuan"] = float(cost)


def _normalize_equipment_slot(slot: str) -> str:
    raw = str(slot or "").strip()
    variant = ""
    variant_match = re.match(r"^([^（(]+)([（(].+[）)])$", raw)
    if variant_match:
        raw, variant = variant_match.group(1).strip(), variant_match.group(2)
    canonical = _EQUIPMENT_SLOT_ALIASES.get(raw, raw)
    # Alternate loadouts remain separate records, while their base slot is
    # still canonical (for example ``腰(日常)`` -> ``腰带(日常)``).
    return f"{canonical}{variant}" if variant else canonical


def _parse_equipment(lines: Sequence[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    active = False
    for line in lines:
        if "宝宝装备" in line or "宠物装备" in line:
            active = False
            current = None
            continue
        section_name = line.strip(" #：:")
        if section_name in {
            "装备", "装备表", "装备详情", "人物装备", "当前装备", "装备信息"
        }:
            active = True
            current = None
            continue
        if active and any(
            section_name.startswith(marker)
            for marker in ("法宝", "灵饰", "宝宝", "宠物", "召唤兽", "修炼", "资源", "未来采购", "特殊说明")
        ):
            active = False
            current = None
            continue
        slot = _line_value(line, ("装备部位", "部位"))
        slot_from_field = bool(slot)
        slot_from_heading = False
        if not slot:
            for known_slot in _EQUIPMENT_SLOTS:
                if re.match(rf"^(?:装备\s*)?{re.escape(known_slot)}\s*[:：|]", line):
                    slot = known_slot
                    break
                heading_match = re.fullmatch(
                    rf"{re.escape(known_slot)}(?:[（(][^）)]*[）)])?",
                    line.strip(),
                )
                if active and heading_match:
                    slot = line.strip()
                    slot_from_heading = True
                    break
        if slot:
            active = True
            normalized_slot = _normalize_equipment_slot(slot)
            if slot_from_heading:
                normalized_slot = _normalize_equipment_slot(
                    re.sub(r"[（(].*$", "", slot).strip()
                )
            current = {"slot": normalized_slot}
            items.append(current)
            if not slot_from_field and not slot_from_heading:
                remainder = re.sub(
                    rf"^(?:装备\s*)?{re.escape(slot)}\s*[:：|]\s*", "", line
                )
                if remainder and not any(label in remainder for label in ("属性", "特技", "套装", "宝石")):
                    current["item_name"] = re.split(r"[，,；;|]", remainder, maxsplit=1)[0].strip()
        if current is not None:
            _apply_equipment_line(current, line)
    return [item for item in items if item.get("slot")]


def _apply_pet_line(item: dict[str, Any], line: str) -> None:
    pet_type = _line_value(line, ("宝宝类型", "宠物类型", "类型"))
    if pet_type:
        item["pet_type"] = pet_type
    level = _find_number("\n" + line, ("宝宝等级", "宠物等级", "等级"))
    if level is not None:
        item["pet_level"] = int(level)
    elif "pet_level" not in item:
        level_match = re.search(r"(?<!\d)(\d{1,3})\s*级", line)
        if level_match:
            item["pet_level"] = int(level_match.group(1))
    growth = _find_number("\n" + line, ("成长",), integer=False)
    if growth is not None:
        item["growth"] = float(growth)
    for field, labels in (
        ("qualification_summary", ("资质汇总", "资质")),
        ("skills_summary", ("宝宝技能", "宠物技能", "技能")),
        ("attribute_summary", ("宝宝属性", "宠物属性")),
        ("purpose", ("用途", "定位")),
    ):
        value = _line_value(line, labels)
        if value:
            item[field] = value
    item.update(_compact_numeric_fields(line, _PET_NUMERIC_MAPPINGS))
    skill_value = _line_value(line, ("宝宝技能", "宠物技能", "技能"))
    count_match = re.search(r"(?<!\d)(\d+)\s*技能", line)
    if count_match:
        item["skill_count"] = int(count_match.group(1))
    if skill_value:
        names = _skill_names(skill_value)
        if names:
            item["skill_names"] = "、".join(names)
            item["skill_count"] = len(names)
    elif item.get("skills_summary"):
        names = _skill_names(str(item["skills_summary"]))
        if names and not all("套" in name for name in names):
            item["skill_names"] = "、".join(names)
            item.setdefault("skill_count", len(names))
    if not item.get("attribute_summary"):
        numeric = _compact_numeric_fields(line, _PET_NUMERIC_MAPPINGS)
        if any(key.endswith("_stat") for key in numeric):
            item["attribute_summary"] = line.strip()
    cost = _find_number("\n" + line, ("购买成本", "入手成本", "成本"), integer=False)
    if cost is not None:
        item["acquisition_cost_yuan"] = float(cost)


def _parse_pets(lines: Sequence[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    active = False
    for line in lines:
        if "宝宝装备" in line or "宠物装备" in line or re.search(r"(?:^|[：:\s-])宠装[：:]", line):
            continue
        section_name = line.strip(" #：:")
        if section_name in {"宝宝", "宠物", "宝宝列表", "宠物列表", "召唤兽"}:
            active = True
            current = None
            continue
        if active and any(
            section_name.startswith(marker)
            for marker in ("灵饰", "法宝", "未来采购", "装备", "修炼", "特殊说明")
        ):
            active = False
            current = None
        compact_line = re.sub(r"^[-*+]\s*", "", line.strip())
        if active and current is not None and compact_line in {"主宠", "副宠"}:
            current["purpose"] = compact_line
            continue
        name = _line_value(
            line,
            ("宝宝名称", "宠物名称", "召唤兽名称", "名称") if active
            else ("宝宝名称", "宠物名称", "召唤兽名称"),
        )
        if not name:
            match = re.match(r"^(?:宝宝|宠物|召唤兽)\s*[:：|]\s*([^，,；;|]+)", line)
            if match:
                name = match.group(1).strip()
        if not name and active and not re.search(
            r"^(?:状态|属性|技能|等级|用途|定位|类型|成长|资质|套装|名称)\s*[:：=|]",
            line,
        ) and not re.search(
            r"^(?:(?:穿|全队|内丹|进阶|采购|待买|现状|说明|备注|来源)|[-—]+)",
            line,
        ):
            match = re.match(r"^([^·|，,；;（(]+?)(?=\d{1,3}\s*级|[·（(]|$)", line.strip())
            if match and match.group(1).strip() not in {"名称", "—", "-", "---"}:
                name = match.group(1).strip()
        if name:
            current = {"pet_name": name}
            items.append(current)
        if current is not None:
            _apply_pet_line(current, line)
            if active and "attribute_summary" not in current and "·" in line:
                current["attribute_summary"] = line.strip()
    return [item for item in items if item.get("pet_name")]


def _parse_pet_equipment(lines: Sequence[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    active = False
    for line in lines:
        compact_line = line.strip()
        inline_pet_equipment = bool(re.search(r"宠装\s*[：:]", compact_line))
        if "宝宝装备" in line or "宠物装备" in line or re.search(r"(?:^|[：:\s-])宠装[：:]", line):
            active = True
        equipment_type = _line_value(line, ("宝宝装备类型", "宠物装备类型", "装备类型"))
        if not equipment_type and active:
            for known_type in _PET_EQUIPMENT_TYPES:
                if re.search(rf"(?:^|[：:|，,])\s*{re.escape(known_type)}(?:[：:|，,]|$)", line):
                    equipment_type = known_type
                    break
        if not equipment_type and re.search(r"宠装\s*[：:]", compact_line):
            equipment_type = "宠装"
        if equipment_type:
            current = {"equipment_type": equipment_type}
            items.append(current)
        if current is None:
            continue
        linked_pet = _line_value(line, ("关联宝宝", "所属宝宝", "宝宝名称"))
        if linked_pet:
            current["linked_pet_name"] = linked_pet
        item_name = _line_value(line, ("宝宝装备名称", "宠物装备名称", "装备名称", "名称"))
        if item_name:
            current["item_name"] = item_name
        elif current.get("equipment_type") == "宠装":
            value = re.split(r"宠装\s*[：:]", compact_line, maxsplit=1)
            if len(value) == 2 and value[1].strip():
                current["item_name"] = value[1].strip()
        level = _find_number("\n" + line, ("宝宝装备等级", "宠物装备等级", "装备等级", "等级"))
        if level is None and current.get("equipment_type") == "宠装":
            level_match = re.search(r"(?<!\d)(\d{1,3})\s*(?:级)?宠装", line)
            if level_match:
                level = int(level_match.group(1))
        if level is not None:
            current["item_level"] = int(level)
        stats = _line_value(line, ("装备属性", "主要属性", "属性"))
        if stats:
            current["primary_stats"] = stats
        elif current.get("equipment_type") == "宠装":
            current.setdefault("primary_stats", compact_line)
        pet_equipment_mappings = (
            ("damage_stat", ("伤害", "伤")),
            ("defense_stat", ("防御", "防")),
            ("hp_stat", ("气血", "气")),
            ("speed_stat", ("速度", "速")),
        )
        numeric = _compact_numeric_fields(line, pet_equipment_mappings)
        current.update(numeric)
        if stats:
            known_spans = tuple(label for _, labels in pet_equipment_mappings for label in labels)
            extras = [
                token.strip() for token in re.split(r"[·，,；;|]", stats)
                if token.strip() and not any(
                    re.search(rf"(?:^|\s){re.escape(label)}\s*[+:：=]?\s*-?\d+", token)
                    for label in known_spans
                )
            ]
            if extras:
                current["other_numeric_attributes"] = "·".join(extras)
        skill = _line_value(line, ("装备技能", "套装技能", "技能"))
        if skill:
            current["skills_summary"] = skill
        cost = _find_number("\n" + line, ("购买成本", "入手成本", "成本"), integer=False)
        if cost is not None:
            current["acquisition_cost_yuan"] = float(cost)
        if inline_pet_equipment:
            # The compact line is a complete pet-equipment record. Do not let
            # the following pet or note line overwrite its level/attributes.
            current = None
            active = False
    return [item for item in items if item.get("equipment_type")]


def _parse_cultivation(text: str) -> dict[str, Any]:
    mapping: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("pet_attack_cultivation", ("宝宝攻击修炼", "宠物攻击修炼", "宝宝攻修", "宠物攻修")),
        ("pet_spell_cultivation", ("宝宝法术修炼", "宠物法术修炼", "宝宝法修", "宠物法修")),
        ("pet_defense_cultivation", ("宝宝防御修炼", "宠物防御修炼", "宝宝防修", "宠物防修")),
        ("pet_resistance_cultivation", ("宝宝抗法修炼", "宠物抗法修炼", "宝宝抗修", "宠物抗修")),
        ("attack_cultivation", ("人物攻击修炼", "人物攻修", "攻击修炼", "攻修")),
        ("spell_cultivation", ("人物法术修炼", "人物法修", "法术修炼", "法修")),
        ("defense_cultivation", ("人物防御修炼", "人物防修", "防御修炼", "防修")),
        ("resistance_cultivation", ("人物抗法修炼", "人物抗修", "抗法修炼", "抗修")),
    )
    result: dict[str, Any] = {}
    for field, labels in mapping:
        value = _find_number(text, labels)
        if value is not None:
            result[field] = int(value)
    dual_resistance = re.search(r"(?:^|[\n|])\s*双抗\s*[:：=|]?\s*[~≈]?\s*(\d+)", text)
    if dual_resistance:
        value = int(dual_resistance.group(1))
        result.setdefault("defense_cultivation", value)
        result.setdefault("resistance_cultivation", value)
    school = _find_value(text, ("门派技能", "师门技能", "主要技能等级"))
    auxiliary = _find_value(text, ("辅助技能", "生活技能"))
    if school:
        result["school_skill_summary"] = school
    if auxiliary:
        result["auxiliary_skill_summary"] = auxiliary
    return result


def _parse_resources(text: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    numeric_mapping: tuple[tuple[str, tuple[str, ...], bool], ...] = (
        ("available_cash_yuan", ("可投入现金", "现金资源", "现金预算"), False),
        ("game_coin_wan", ("游戏币", "梦幻币"), False),
        ("reserve_coin_wan", ("储备金",), False),
        ("experience_wan", ("经验", "可用经验"), False),
        ("daily_minutes", ("每日可用时间", "每日时间"), True),
        ("weekly_hours", ("每周可用时间", "每周时间"), False),
    )
    for field, labels, integer in numeric_mapping:
        value = _find_number(text, labels, integer=integer)
        if value is not None:
            result[field] = value
    inventory = _find_value(text, ("可投入资源", "当前资源", "库存资源", "库存"))
    points = _find_value(text, ("积分", "活动积分", "副本积分"))
    if inventory:
        result["inventory_summary"] = inventory
    if points:
        result["points_summary"] = points
    return result


def _document_body_lines(text: str) -> list[tuple[int, str]]:
    """Return body lines with original Markdown line numbers when available."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.splitlines()
    try:
        marker_index = lines.index("【Markdown正文】")
    except ValueError:
        return list(enumerate(lines, start=1))
    return list(enumerate(lines[marker_index + 1 :], start=1))


def _document_date(file_name: str, text: str) -> str:
    match = re.search(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})日?", text)
    if not match:
        match = re.search(r"(20\d{2})(\d{2})(\d{2})", file_name)
    if not match:
        return ""
    return f"{int(match.group(1)):04d}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"


def _game_coin_wan(price_text: str, *, default_wan: bool = False) -> float | None:
    value_text = str(price_text or "").replace(",", "").strip()
    number = re.search(r"(?<!\d)(\d+(?:\.\d+)?)", value_text)
    if not number:
        return None
    value = float(number.group(1))
    if "亿" in value_text:
        return value * 10000
    if re.search(r"(?:万|[Ww])", value_text):
        return value
    if "游戏币" in value_text:
        return value / 10000
    if default_wan and "元" not in value_text:
        return value
    return None


def _game_coin_range_wan(
    price_text: str, *, default_wan: bool = False
) -> tuple[float | None, float | None]:
    """Return explicit lower/upper prices in ten-thousand game-coin units."""
    value_text = str(price_text or "").replace(",", "").strip()
    range_match = re.search(
        r"(?<!\d)(\d+(?:\.\d+)?)\s*[-~～至]\s*(\d+(?:\.\d+)?)\s*(亿|万|[Ww])",
        value_text,
    )
    if range_match:
        scale = 10000 if range_match.group(3) == "亿" else 1
        return (
            float(range_match.group(1)) * scale,
            float(range_match.group(2)) * scale,
        )
    value = _game_coin_wan(value_text, default_wan=default_wan)
    return value, value


def _split_markdown_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _extract_price_observations(
    file_name: str, text: str, source_path: str = ""
) -> list[dict[str, Any]]:
    """Extract historical game-price rows without writing the formal price DB."""
    body_lines = _document_body_lines(text)
    observed_at = _document_date(file_name, text)
    observations: list[dict[str, Any]] = []
    heading_stack: dict[int, str] = {}
    index = 0
    price_headers = ("价格", "售价", "摆摊价", "成交价", "预算", "估值", "花费", "成本")
    while index < len(body_lines):
        line_no, raw = body_lines[index]
        heading = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$", raw)
        if heading:
            level = len(heading.group(1))
            heading_stack = {key: value for key, value in heading_stack.items() if key < level}
            heading_stack[level] = heading.group(2).strip()
            index += 1
            continue
        if "|" not in raw or index + 1 >= len(body_lines):
            index += 1
            continue
        separator = body_lines[index + 1][1]
        if not re.fullmatch(r"\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*", separator):
            index += 1
            continue
        headers = _split_markdown_cells(raw)
        index += 2
        while index < len(body_lines) and "|" in body_lines[index][1]:
            row_no, row_raw = body_lines[index]
            cells = _split_markdown_cells(row_raw)
            if len(cells) < len(headers):
                cells.extend([""] * (len(headers) - len(cells)))
            money_columns: list[int] = []
            for column, cell in enumerate(cells[: len(headers)]):
                header = headers[column]
                header_price = any(token in header for token in price_headers)
                money_value = bool(
                    re.search(r"\d+(?:\.\d+)?\s*(?:万|[Ww]|亿)(?:\s*游戏币)?", cell)
                    or re.search(r"\d+(?:\.\d+)?\s*游戏币", cell)
                )
                if (header_price and re.search(r"\d", cell)) or money_value:
                    money_columns.append(column)
            for column in money_columns:
                price_text = cells[column].strip()
                if not price_text or price_text in {"—", "-", "无", "待询价"}:
                    continue
                amount_min, amount_max = _game_coin_range_wan(
                    price_text,
                    default_wan=any(token in headers[column] for token in price_headers),
                )
                if amount_min is None:
                    continue
                context = next(
                    (heading_stack[level] for level in sorted(heading_stack, reverse=True)),
                    Path(file_name).stem,
                )
                name_parts: list[str] = []
                attribute_parts: list[str] = []
                for cell_index, (header, cell) in enumerate(zip(headers, cells)):
                    cell = cell.strip()
                    if not cell or cell in {"—", "-"} or cell_index in money_columns:
                        continue
                    if any(token in header for token in ("物品", "法宝", "名称", "套装", "类型")):
                        name_parts.append(cell)
                    elif header in {"等级", "级别"} and re.fullmatch(r"\d{1,3}", cell):
                        attribute_parts.append(f"{header}={cell}")
                    else:
                        attribute_parts.append(f"{header}={cell}")
                if not name_parts:
                    first_value = next(
                        (cell for idx, cell in enumerate(cells) if idx not in money_columns and cell not in {"", "—", "-"}),
                        "",
                    )
                    if first_value:
                        name_parts.append(first_value)
                item_name = "·".join(dict.fromkeys([context, *name_parts]))
                if len(money_columns) > 1 or not any(token in headers[column] for token in price_headers):
                    item_name = "·".join(dict.fromkeys([item_name, headers[column]]))
                source_kind = (
                    "摆摊记录" if "摆摊" in text[:1200] or "摆摊" in context
                    else "预算记录" if "预算" in headers[column] or "预算" in context
                    else "估值记录" if "估值" in headers[column] or "估值" in context
                    else "历史价格"
                )
                item_level: int | None = None
                for header, cell in zip(headers, cells):
                    if header in {"等级", "级别"}:
                        level_match = re.search(r"(?<!\d)(\d{1,3})(?!\d)", cell)
                        if level_match:
                            item_level = int(level_match.group(1))
                            break
                cny_min = round(float(amount_min) * 0.07, 2)
                cny_max = round(float(amount_max or amount_min) * 0.07, 2)
                observations.append(
                    {
                        "item_name": item_name.strip("·"),
                        "attributes": "；".join(attribute_parts),
                        "item_level": item_level,
                        "game_coin_wan": round(float(amount_min), 4),
                        "game_coin_min_wan": round(float(amount_min), 4),
                        "game_coin_max_wan": round(float(amount_max or amount_min), 4),
                        "cny_equivalent": cny_min,
                        "cny_min": cny_min,
                        "cny_max": cny_max,
                        "exchange_rate_text": "100万游戏币=7元人民币（预览默认比例）",
                        "price_text": price_text,
                        "observed_at": observed_at,
                        "source_file": file_name,
                        "source_path": source_path,
                        "source_position": f"原文第{row_no}行",
                        "source_kind": source_kind,
                    }
                )
            index += 1
    return observations


def _document_kind(file_name: str, text: str, source_path: str = "") -> str:
    name = file_name.casefold()
    path_text = source_path.casefold()
    head = text[:6000]
    explicit_account = bool(_account_heading_identity(text)) or len(
        re.findall(r"(?:角色名称|人物名称|五开位置|门派|人物等级|角色等级)\s*[:：=|]", head)
    ) >= 3
    explicit_ai_name = bool(
        re.search(r"ai|deepseek|分析方案|推荐方案|培养方案|投资建议|培养路线|规划方案|终极方案|养号流", name, re.IGNORECASE)
    )
    explicit_price_name = bool(
        re.search(r"原始资料.*价格|价格参考|物价|价目|市场价格|摆摊价", name, re.IGNORECASE)
    )
    explicit_price_section = bool(
        re.search(r"(?m)^\s{0,3}#{1,6}\s+.*(?:物价|价格|摆摊价|价目)", text)
    )
    ai_terms = (
        "分析方案", "推荐", "培养路线", "投资建议", "装备建议", "宝宝建议", "五开规划",
        "培养方案", "方案A", "方案B", "方案C", "风险", "可信度",
    )
    price_terms = (
        "价格", "物品", "摆摊", "售价", "游戏币", "物价", "成交价", "估值",
        "预算", "花费", "成本",
    )
    ai_hits = sum(term in head for term in ai_terms)
    price_hits = sum(term in head for term in price_terms)
    price_rows = _extract_price_observations(file_name, text, source_path)

    if explicit_account:
        return "ACCOUNT"
    if (explicit_price_name or (explicit_price_section and price_rows)) and not explicit_ai_name:
        return "PRICE_HISTORY"
    if explicit_ai_name:
        return "AI_HISTORY"
    if "deepseek分析" in path_text:
        if price_rows and price_hits >= 3 and ai_hits == 0:
            return "PRICE_HISTORY"
        return "AI_HISTORY" if ai_hits else "PRICE_HISTORY"
    if len(price_rows) >= 2 and price_hits >= 2:
        return "PRICE_HISTORY"
    if ai_hits >= 2 or looks_like_markdown_ai_history(file_name, text):
        return "AI_HISTORY"
    return "ACCOUNT"


def _parse_ai_history(file_name: str, text: str, source_path: str) -> dict[str, Any]:
    categories: list[str] = []
    for category, terms in (
        ("装备提升", ("装备", "符石", "灵饰", "武器")),
        ("宝宝培养", ("宝宝", "宠物", "召唤兽")),
        ("五开规划", ("五开", "组合", "养号", "培养路线")),
        ("投资建议", ("投资", "预算", "成本", "收益", "变现")),
    ):
        if any(term in text for term in terms):
            categories.append(category)
    heading = next(
        (
            re.sub(r"^#{1,6}\s+", "", line).strip()
            for _, line in _document_body_lines(text)
            if re.match(r"^#{1,6}\s+", line)
        ),
        Path(file_name).stem,
    )
    return {
        "reference_only": True,
        "source_type": "AI历史方案",
        "model_source": "DeepSeek" if "deepseek" in source_path.casefold() or "deepseek" in text.casefold() else "未注明",
        "analysis_time": _document_date(file_name, text),
        "analysis_target": heading,
        "categories": categories or ["五开规划"],
    }


def _looks_like_ai_history(file_name: str, text: str, source_path: str = "") -> bool:
    return _document_kind(file_name, text, source_path) == "AI_HISTORY"


def _parse_segment_payload(
    file_name: str,
    text: str,
    *,
    source_path: str = "",
    default_server: str = "",
) -> tuple[dict[str, Any], list[str], list[str]]:
    semantic_lines = _semantic_lines(text)
    semantic_text = "\n" + "\n".join(semantic_lines)
    document_kind = _document_kind(file_name, text, source_path)
    if document_kind == "AI_HISTORY":
        return {
            "identity": {},
            "history_ai": _parse_ai_history(file_name, text, source_path),
        }, [CONTENT_AI_HISTORY], []
    if document_kind == "PRICE_HISTORY":
        observations = _extract_price_observations(file_name, text, source_path)
        warnings = [] if observations else ["识别为历史价格资料，但没有提取到可结构化价格行"]
        return {
            "identity": {},
            "price_history": {
                "source_type": "历史价格资料",
                "reference_only": True,
                "observations": observations,
            },
        }, [CONTENT_PRICE_HISTORY], warnings
    identity = _parse_identity(semantic_text)
    if default_server and not identity.get("server_name"):
        identity["server_name"] = default_server
    character = _parse_character(semantic_text)
    equipment = _parse_equipment(semantic_lines)
    pets = _parse_pets(semantic_lines)
    pet_equipment = _parse_pet_equipment(semantic_lines)
    cultivation = _parse_cultivation(semantic_text)
    resources = _parse_resources(semantic_text)

    payload: dict[str, Any] = {"identity": identity}
    content_types: list[str] = []
    warnings: list[str] = []
    if identity:
        content_types.append(CONTENT_ACCOUNT)
    if character:
        payload["character"] = character
        content_types.append(CONTENT_CHARACTER)
    if equipment:
        payload["equipment"] = equipment
        content_types.append(CONTENT_EQUIPMENT)
    if pets:
        payload["pets"] = pets
        content_types.append(CONTENT_PET)
    if pet_equipment:
        payload["pet_equipment"] = pet_equipment
        content_types.append(CONTENT_PET_EQUIPMENT)
    if cultivation:
        payload["cultivation"] = cultivation
        content_types.append(CONTENT_CULTIVATION)
    if resources:
        payload["resources"] = resources
        if CONTENT_CULTIVATION not in content_types:
            content_types.append(CONTENT_CULTIVATION)
    if not content_types:
        content_types.append(CONTENT_UNCERTAIN)
        warnings.append("没有识别到可写入账号快照的结构化字段")
    return payload, content_types, warnings


def _explicit_anchor(line: str, accounts: Sequence[Mapping[str, Any]]) -> str:
    label = _find_value("\n" + line, ("账号名称", "角色名称", "人物名称", "角色名", "账号"))
    if label:
        normalized_label = _normalize_token(label)
        matched = [
            account for account in accounts
            if _normalize_token(account.get("character_name")) == normalized_label
        ]
        if len(matched) == 1:
            return f"account:{matched[0]['account_id']}"
        return f"name:{_normalize_token(label)}"
    slot = _slot_from_text(line)
    if slot is not None:
        matched = [account for account in accounts if int(account["slot_no"]) == slot]
        if len(matched) == 1:
            return f"account:{matched[0]['account_id']}"
        return f"slot:{slot}"
    matches = [
        account for account in accounts
        if _normalize_token(account.get("character_name"))
        and _normalize_token(account.get("character_name")) in _normalize_token(line)
    ]
    if len(matches) == 1:
        return f"account:{matches[0]['account_id']}"
    return ""


def _split_document(
    file_name: str, content: str, accounts: Sequence[Mapping[str, Any]]
) -> list[tuple[str, str]]:
    body_lines = _document_body_lines(content)
    heading_records: list[dict[str, Any]] = []
    for body_index, (original_line, raw_line) in enumerate(body_lines):
        match = _ACCOUNT_HEADING_PATTERN.match(raw_line)
        if not match:
            continue
        slot_token = match.group("slot_a") or match.group("slot_b")
        slot_no = _SLOT_WORDS.get(slot_token)
        heading_records.append(
            {
                "body_index": body_index,
                "original_line": original_line,
                "level": len(match.group("marks")),
                "slot_no": slot_no,
                "name": match.group("name").strip(" ·.-—：:"),
            }
        )

    # A single-account dossier often mentions other characters only as an
    # equipment source (for example ``来源：曼歌仓库``).  Those references are
    # not account boundaries.  When the document has one explicit numbered
    # account heading, keep it intact so equipment/pet sections cannot be
    # reassigned to a referenced character by the fallback anchor splitter.
    heading_slots = {row["slot_no"] for row in heading_records if row["slot_no"]}
    if len(heading_slots) == 1:
        return [(file_name, content)]

    if len(heading_slots) >= 2:
        structured_segments: list[tuple[str, str]] = []
        for record in heading_records:
            start = int(record["body_index"])
            level = int(record["level"])
            end = len(body_lines)
            for candidate_index in range(start + 1, len(body_lines)):
                candidate = re.match(r"^\s{0,3}(#{1,6})\s+", body_lines[candidate_index][1])
                if candidate and len(candidate.group(1)) <= level:
                    end = candidate_index
                    break
            segment_lines = [raw for _, raw in body_lines[start:end]]
            segment_text = "\n".join(segment_lines).strip()
            if not segment_text:
                continue
            last_original = body_lines[end - 1][0] if end > start else record["original_line"]
            structured_segments.append(
                (
                    f"{file_name} / {record['slot_no']}号·{record['name']} / "
                    f"原文第{record['original_line']}-{last_original}行",
                    segment_text,
                )
            )

        # A mixed account document may contain a later top-level price appendix.
        # Keep that appendix as a separate reference segment instead of attaching
        # it to the last account snapshot.
        selected_price_ranges: list[tuple[int, int, int, str]] = []
        for body_index, (original_line, raw_line) in enumerate(body_lines):
            heading = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$", raw_line)
            if not heading or not re.search(r"物价|价格|摆摊价|价目", heading.group(2)):
                continue
            level = len(heading.group(1))
            if any(start <= body_index < end for start, end, _, _ in selected_price_ranges):
                continue
            end = len(body_lines)
            for candidate_index in range(body_index + 1, len(body_lines)):
                candidate = re.match(r"^\s{0,3}(#{1,6})\s+", body_lines[candidate_index][1])
                if candidate and len(candidate.group(1)) <= level:
                    end = candidate_index
                    break
            selected_price_ranges.append((body_index, end, original_line, heading.group(2).strip()))
        for start, end, original_line, heading_text in selected_price_ranges:
            segment_text = "\n".join(raw for _, raw in body_lines[start:end]).strip()
            if segment_text:
                last_original = body_lines[end - 1][0] if end > start else original_line
                structured_segments.append(
                    (
                        f"{file_name} / 历史价格·{heading_text} / 原文第{original_line}-{last_original}行",
                        segment_text,
                    )
                )
        return structured_segments

    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    anchors: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        anchor = _explicit_anchor(_semantic_markdown_line(line), accounts)
        if anchor:
            anchors.append((index, anchor))
    if not accounts and len(anchors) >= 2:
        normalized_anchors = list(anchors)
        for index in range(len(normalized_anchors) - 1):
            line_a, anchor_a = normalized_anchors[index]
            line_b, anchor_b = normalized_anchors[index + 1]
            if line_b - line_a > 3:
                continue
            pair = (anchor_a, anchor_b)
            slot_anchor = next(
                (anchor for anchor in pair if anchor.startswith("slot:")), None
            )
            name_anchor = next(
                (anchor for anchor in pair if anchor.startswith("name:")), None
            )
            if slot_anchor and name_anchor:
                normalized_anchors[index] = (line_a, slot_anchor)
                normalized_anchors[index + 1] = (line_b, slot_anchor)
        anchors = normalized_anchors
    if len({anchor for _, anchor in anchors}) < 2:
        return [(file_name, content)]

    starts: list[tuple[int, str]] = []
    current_anchor = ""
    for index, anchor in anchors:
        if anchor != current_anchor:
            starts.append((index, anchor))
            current_anchor = anchor
    if len(starts) < 2:
        return [(file_name, content)]

    segments: list[tuple[str, str]] = []
    for position, (start, anchor) in enumerate(starts):
        end = starts[position + 1][0] if position + 1 < len(starts) else len(lines)
        if position == 0 and start > 0:
            start = 0
        segment_text = "\n".join(lines[start:end]).strip()
        if segment_text:
            segments.append((f"{file_name} / 片段{position + 1}", segment_text))
    return segments or [(file_name, content)]


def _match_account(
    payload: Mapping[str, Any],
    text: str,
    file_name: str,
    accounts: Sequence[Mapping[str, Any]],
) -> tuple[int | None, str, str, float, list[str]]:
    identity = payload.get("identity") or {}
    warnings: list[str] = []
    labels = [identity.get("character_name"), identity.get("account_name")]
    explicit = {_normalize_token(label) for label in labels if label}
    exact = [
        account for account in accounts
        if _normalize_token(account.get("character_name")) in explicit
    ]
    if len(exact) == 1:
        account = exact[0]
        return int(account["account_id"]), str(account["character_name"]), "角色/账号名称精确匹配", 0.98, warnings
    if len(exact) > 1:
        warnings.append("账号名称同时匹配多个现有账号")
        return None, "", "名称冲突", 0.15, warnings

    normalized_text = _normalize_token(text)
    name_matches = [
        account for account in accounts
        if _normalize_token(account.get("character_name"))
        and _normalize_token(account.get("character_name")) in normalized_text
    ]
    if len(name_matches) == 1:
        account = name_matches[0]
        return int(account["account_id"]), str(account["character_name"]), "正文角色名称匹配", 0.93, warnings
    if len(name_matches) > 1:
        warnings.append("当前片段包含多个现有角色名称，禁止自动归属")
        return None, "", "正文多账号冲突", 0.2, warnings

    slot_no = identity.get("slot_no") or _slot_from_text(text)
    if slot_no:
        slot_matches = [account for account in accounts if int(account["slot_no"]) == int(slot_no)]
        if len(slot_matches) == 1:
            account = slot_matches[0]
            return int(account["account_id"]), str(account["character_name"]), "五开位置匹配", 0.88, warnings

    normalized_file = _normalize_token(Path(file_name).stem)
    file_matches = [
        account for account in accounts
        if _normalize_token(account.get("character_name"))
        and _normalize_token(account.get("character_name")) in normalized_file
    ]
    if len(file_matches) == 1:
        account = file_matches[0]
        return int(account["account_id"]), str(account["character_name"]), "文件标题匹配", 0.9, warnings

    role = _normalize_token(identity.get("role_position"))
    if role:
        role_matches = [
            account for account in accounts
            if role == _normalize_token(account.get("role_position"))
        ]
        if len(role_matches) == 1:
            account = role_matches[0]
            return int(account["account_id"]), str(account["character_name"]), "角色定位匹配", 0.68, warnings

    warnings.append("无法自动确定账号归属，需要人工选择")
    return None, "", "未匹配", 0.25, warnings


def _draft_account_identity(
    payload: dict[str, Any], text: str, file_name: str
) -> tuple[int | None, str, str, list[str]]:
    identity = payload.setdefault("identity", {})
    warnings: list[str] = []
    slot_no = identity.get("slot_no") or _slot_from_text(text) or _slot_from_text(file_name)
    if slot_no is not None:
        slot_no = int(slot_no)
        identity["slot_no"] = slot_no
    character_name = str(
        identity.get("character_name") or identity.get("account_name") or ""
    ).strip()
    if character_name and not identity.get("character_name"):
        identity["character_name"] = character_name
    if not character_name and slot_no is not None:
        character_name = f"未命名角色-{slot_no}号"
        identity["character_name"] = character_name
        warnings.append("没有识别到角色名称，已生成待修改的临时角色名称")
    if slot_no is None and not character_name:
        warnings.append("无法识别五开号位或角色名称，需要人工确认归属")
    return slot_no, character_name, str(identity.get("server_name") or "").strip(), warnings


def _match_draft_account(
    payload: dict[str, Any],
    text: str,
    file_name: str,
    draft_accounts: dict[int, dict[str, Any]],
) -> tuple[int | None, str, str, float, list[str]]:
    slot_no, character_name, server_name, warnings = _draft_account_identity(
        payload, text, file_name
    )
    normalized_name = _normalize_token(character_name)

    name_matches = [
        virtual_id
        for virtual_id, account in draft_accounts.items()
        if normalized_name
        and _normalize_token(account.get("character_name")) == normalized_name
    ]
    slot_matches = [
        virtual_id
        for virtual_id, account in draft_accounts.items()
        if slot_no is not None and account.get("slot_no") == slot_no
    ]
    if name_matches:
        virtual_id = name_matches[0]
    elif slot_matches:
        virtual_id = slot_matches[0]
    elif slot_no is not None:
        virtual_id = -int(slot_no)
    elif normalized_name:
        used_slots = {
            int(account["slot_no"])
            for account in draft_accounts.values()
            if account.get("slot_no") is not None
        }
        generated_slot = next((slot for slot in range(1, 6) if slot not in used_slots), None)
        if generated_slot is None:
            return None, "", "首次导入账号数量超过五个", 0.15, [
                *warnings, "识别出的账号超过五个，必须人工核对并跳过错误片段"
            ]
        slot_no = generated_slot
        payload.setdefault("identity", {})["slot_no"] = slot_no
        warnings.append(f"文档没有五开号位，按发现顺序暂定为{slot_no}号，确认前请核对")
        virtual_id = -slot_no
    else:
        return None, "", "首次导入待人工确认", 0.2, warnings

    current = draft_accounts.setdefault(
        virtual_id,
        {
            "slot_no": slot_no,
            "character_name": character_name,
            "server_name": server_name,
        },
    )
    if current.get("slot_no") is None and slot_no is not None:
        current["slot_no"] = slot_no
    if not current.get("character_name") and character_name:
        current["character_name"] = character_name
    elif _names_are_aliases(current.get("character_name"), character_name):
        if len(_normalize_token(character_name)) > len(_normalize_token(current.get("character_name"))):
            current["character_name"] = character_name
            payload.setdefault("identity", {})["character_name"] = character_name
    if not current.get("server_name") and server_name:
        current["server_name"] = server_name
    if slot_no is not None and current.get("slot_no") not in (None, slot_no):
        warnings.append("同一角色识别到不同五开号位，必须处理冲突")
    if (
        normalized_name
        and current.get("character_name")
        and not _names_are_aliases(current["character_name"], character_name)
    ):
        warnings.append("同一五开号位识别到不同角色名称，必须处理冲突")

    display_slot = current.get("slot_no") or "?"
    display_name = current.get("character_name") or "未命名角色"
    generated_slot_warning = any("按发现顺序暂定" in item for item in warnings)
    score = 0.62 if generated_slot_warning else (0.96 if slot_no is not None and character_name else 0.72)
    method = (
        "首次导入：按发现顺序暂定号位"
        if generated_slot_warning
        else ("首次导入：号位和角色识别" if score >= 0.85 else "首次导入：单项识别")
    )
    return virtual_id, f"{display_slot}号·{display_name}", method, score, warnings


def _select_existing_group(
    repository: GrowthRepository,
    parsed_texts: Sequence[str],
    group_name_hint: str,
    server_hint: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    groups = repository.list_groups()
    if not groups:
        raise ValidationError("系统中还没有五开组合，请选择“首次账号导入”")
    if len(groups) == 1:
        group = groups[0]
        return group, repository.list_accounts(int(group["group_id"]))

    combined = "\n".join(parsed_texts)
    identity = _parse_identity("\n" + combined)
    names = {
        _normalize_token(value)
        for value in (identity.get("character_name"), identity.get("account_name"))
        if value
    }
    normalized_text = _normalize_token(combined)
    scored: list[tuple[int, dict[str, Any], list[dict[str, Any]]]] = []
    for group in groups:
        accounts = repository.list_accounts(int(group["group_id"]))
        score = 0
        if group_name_hint:
            current = _normalize_token(group.get("group_name"))
            expected = _normalize_token(group_name_hint)
            score += 8 if current == expected else (3 if expected in current or current in expected else 0)
        if server_hint and _normalize_token(group.get("server_name")) == _normalize_token(server_hint):
            score += 5
        for account in accounts:
            normalized = _normalize_token(account.get("character_name"))
            if normalized in names:
                score += 8
            elif normalized and normalized in normalized_text:
                score += 5
        scored.append((score, group, accounts))
    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored or scored[0][0] <= 0 or (
        len(scored) > 1 and scored[0][0] == scored[1][0]
    ):
        raise ValidationError("无法自动确定已有五开组合，请在顶部选择目标组合后重试")
    return scored[0][1], scored[0][2]


def _confidence_label(score: float) -> str:
    if score >= 0.85:
        return CONFIDENCE_HIGH
    if score >= 0.55:
        return CONFIDENCE_MEDIUM
    return CONFIDENCE_LOW


def _merge_mapping(base: Mapping[str, Any] | None, incoming: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(base or {})
    for key, value in incoming.items():
        if value in (None, ""):
            continue
        if _is_empty_fact(value) and not _is_empty_fact(result.get(key)):
            continue
        result[key] = value
    return result


def _merge_identity(base: Mapping[str, Any] | None, incoming: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(base or {})
    old_name = result.get("character_name") or result.get("account_name")
    new_name = incoming.get("character_name") or incoming.get("account_name")
    old_role = result.get("role_position")
    new_role = incoming.get("role_position")
    old_server = result.get("server_name")
    new_server = incoming.get("server_name")
    result = _merge_mapping(result, incoming)
    if _names_are_aliases(old_name, new_name):
        preferred = max((str(old_name or ""), str(new_name or "")), key=lambda value: len(_normalize_token(value)))
        if preferred:
            result["character_name"] = preferred
    if old_role and new_role:
        left, right = _normalize_token(old_role), _normalize_token(new_role)
        if left in right or right in left:
            result["role_position"] = max(
                (str(old_role), str(new_role)), key=lambda value: len(_normalize_token(value))
            )
    if _server_names_equivalent(old_server, new_server):
        result["server_name"] = max(
            (str(old_server or ""), str(new_server or "")),
            key=lambda value: len(_normalize_token(value)),
        )
    return result


def _merge_items(
    existing: Sequence[Mapping[str, Any]],
    incoming: Sequence[Mapping[str, Any]],
    key_fields: Sequence[str],
) -> list[dict[str, Any]]:
    result = [dict(item) for item in existing]
    index: dict[tuple[str, ...], int] = {}
    for item_index, item in enumerate(result):
        key = tuple(_normalize_token(item.get(field)) for field in key_fields)
        if any(key):
            index[key] = item_index
    for incoming_item in incoming:
        key = tuple(_normalize_token(incoming_item.get(field)) for field in key_fields)
        if any(key) and key in index:
            result[index[key]] = _merge_mapping(result[index[key]], incoming_item)
        else:
            result.append(dict(incoming_item))
            if any(key):
                index[key] = len(result) - 1
    return result


def _payload_candidates(
    payload: Mapping[str, Any], segment_id: int
) -> list[tuple[str, str, str, Any, int]]:
    candidates: list[tuple[str, str, str, Any, int]] = []
    for section in ("identity", "character", "cultivation", "resources"):
        for field, value in (payload.get(section) or {}).items():
            if value not in (None, ""):
                candidates.append((section, "", field, value, segment_id))
    for section, key_fields in (
        ("equipment", ("slot",)),
        ("pets", ("pet_name",)),
        ("pet_equipment", ("equipment_type", "linked_pet_name")),
    ):
        for item in payload.get(section) or []:
            entity = {field: item.get(field) or "" for field in key_fields}
            entity_key = _json(entity)
            derived_parent: dict[str, str] = {}
            if section == "equipment":
                derived_parent.update({
                    field: "primary_stats" for field in (
                        "hit", "damage_stat", "defense_stat", "hp_stat", "mp_stat",
                        "spirit_stat", "speed_stat", "spell_damage_stat", "strength_stat",
                        "magic_stat", "constitution_stat", "endurance_stat", "agility_stat",
                        "special_attributes",
                    )
                })
                derived_parent.update({
                    field: "gem_summary" for field in (
                        "gem_level", "gem_type", "rune_socket_count",
                        "rune_combination", "rune_level",
                    )
                })
            elif section == "pets":
                derived_parent.update({
                    field: "qualification_summary" for field in (
                        "attack_qualification", "defense_qualification", "health_qualification",
                        "mana_qualification", "speed_qualification",
                    )
                })
                derived_parent.update({
                    field: "skills_summary" for field in ("skill_count", "skill_names")
                })
                derived_parent.update({
                    field: "attribute_summary" for field in (
                        "attack_stat", "defense_stat", "hp_stat", "mp_stat",
                        "spell_damage_stat", "speed_stat",
                    )
                })
            elif section == "pet_equipment":
                derived_parent.update({
                    field: "primary_stats" for field in (
                        "damage_stat", "defense_stat", "hp_stat", "speed_stat",
                        "other_numeric_attributes",
                    )
                })
            for field, value in item.items():
                if field in key_fields or value in (None, ""):
                    continue
                parent = derived_parent.get(field)
                if parent and item.get(parent) not in (None, ""):
                    continue
                candidates.append((section, entity_key, field, value, segment_id))
    return candidates


def _apply_conflict_resolution(
    combined: dict[str, Any], conflict: Mapping[str, Any]
) -> None:
    value = conflict["resolved_value"]
    section = conflict["section_name"]
    field = conflict["field_name"]
    entity_key = conflict["entity_key"]
    if not entity_key:
        combined.setdefault(section, {})[field] = value
        return
    entity = json.loads(entity_key)
    items = combined.setdefault(section, [])
    for item in items:
        if all(_normalize_token(item.get(key)) == _normalize_token(expected) for key, expected in entity.items()):
            item[field] = value
            return
    new_item = dict(entity)
    new_item[field] = value
    items.append(new_item)


_EMPTY_FACT_MARKERS = {"", "-", "—", "---", "未知", "待确认", "待查", "无数据"}


def _is_empty_fact(value: Any) -> bool:
    if value in (None, "", [], {}):
        return True
    if isinstance(value, str):
        return value.strip() in _EMPTY_FACT_MARKERS
    return False


def _server_names_equivalent(value_a: Any, value_b: Any) -> bool:
    def base(value: Any) -> str:
        text = re.sub(r"[（(][^）)]*[）)]", "", str(value or ""))
        return _normalize_token(text)

    left, right = base(value_a), base(value_b)
    return bool(left and right and (left == right or left.startswith(right) or right.startswith(left)))


def _conflict_values_equivalent(
    section: str, field: str, value_a: Any, value_b: Any
) -> bool:
    """Return true for harmless aliases that must not enter manual review."""
    if _json(value_a) == _json(value_b):
        return True
    if section == "identity" and field == "character_name":
        return _names_are_aliases(str(value_a or ""), str(value_b or ""))
    if section == "identity" and field == "server_name":
        return _server_names_equivalent(value_a, value_b)
    if isinstance(value_a, str) and isinstance(value_b, str):
        fact_a = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value_a).casefold()
        fact_b = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value_b).casefold()
        if fact_a and fact_a == fact_b:
            return True
    return False


def _conflict_classification(row: Mapping[str, Any]) -> dict[str, Any]:
    value_a = row.get("source_a_value")
    value_b = row.get("source_b_value")
    combined_text = f"{value_a or ''}\n{value_b or ''}"
    if row.get("section_name") == "pets" and re.search(
        r"(?:待确认|二选一|\bvs\b|或.{0,12}(?:宝宝|宠|级))", combined_text, re.IGNORECASE
    ):
        return {
            "conflict_category": "A",
            "conflict_label": "必须确认",
            "blocking": True,
            "recommended_action": "宠物归属或主宠候选不唯一，必须人工确认当前事实",
        }
    if _is_empty_fact(value_a) or _is_empty_fact(value_b):
        return {
            "conflict_category": "C",
            "conflict_label": "补充资料",
            "blocking": False,
            "recommended_action": "合并非空字段并保留两个来源",
        }
    if row.get("section_name") == "identity" and row.get("field_name") == "role_position":
        left = _normalize_token(value_a)
        right = _normalize_token(value_b)
        if left and right and (left in right or right in left):
            return {
                "conflict_category": "C",
                "conflict_label": "补充资料",
                "blocking": False,
                "recommended_action": "保留信息更完整的定位并合并两个来源",
            }
    if isinstance(value_a, str) and isinstance(value_b, str):
        left = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value_a).casefold()
        right = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", value_b).casefold()
        if left and right and (left in right or right in left):
            return {
                "conflict_category": "C",
                "conflict_label": "补充资料",
                "blocking": False,
                "recommended_action": "保留信息更完整的值并合并两个来源",
            }
    dates: list[str] = []
    for prefix in ("source_a", "source_b"):
        filename = str(row.get(f"{prefix}_file_name") or "")
        modified = str(row.get(f"{prefix}_modified_time") or "")[:10]
        dates.append(_document_date(filename, filename) or modified)
    if dates[0] and dates[1] and dates[0] != dates[1]:
        return {
            "conflict_category": "B",
            "conflict_label": "历史版本",
            "blocking": False,
            "recommended_action": "按时间形成版本时间线，不覆盖旧记录",
        }
    return {
        "conflict_category": "A",
        "conflict_label": "必须确认",
        "blocking": True,
        "recommended_action": "选择指定来源或人工修正后再生成该账号快照",
    }


def _count_recognized_fields(value: Any) -> int:
    if isinstance(value, Mapping):
        return sum(_count_recognized_fields(item) for item in value.values())
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return sum(_count_recognized_fields(item) for item in value)
    return 0 if value in (None, "") else 1


def _coverage_percent(values: Sequence[Any]) -> int:
    if not values:
        return 0
    present = sum(value not in (None, "", [], {}) for value in values)
    return int(round(100 * present / len(values)))


def _account_completeness(combined: Mapping[str, Any]) -> dict[str, int]:
    identity = combined.get("identity") or {}
    character = combined.get("character") or {}
    cultivation = combined.get("cultivation") or {}
    equipment = combined.get("equipment") or []
    pets = combined.get("pets") or []
    person = _coverage_percent(
        [
            identity.get("character_name"), identity.get("server_name"), identity.get("sect"),
            identity.get("slot_no"), identity.get("role_position"), character.get("level"),
            character.get("hp"), character.get("mp"), character.get("damage"),
            character.get("spell_damage"), character.get("defense"), character.get("speed"),
            character.get("strength"), character.get("magic"), character.get("constitution"),
            character.get("endurance"), character.get("agility"),
        ]
    )
    equipment_slots = {
        _normalize_token(item.get("slot")) for item in equipment if item.get("slot")
    }
    equipment_base = min(70, int(round(70 * len(equipment_slots) / 6)))
    equipment_detail = (
        int(
            round(
                30
                * sum(bool(item.get("primary_stats") or item.get("item_name")) for item in equipment)
                / len(equipment)
            )
        )
        if equipment else 0
    )
    equipment_percent = min(100, equipment_base + equipment_detail)
    if pets:
        pet_fields = sum(
            _coverage_percent(
                [
                    pet.get("pet_name"), pet.get("pet_type"), pet.get("pet_level"),
                    pet.get("growth"), pet.get("qualification_summary"),
                    pet.get("skills_summary"), pet.get("attribute_summary"), pet.get("purpose"),
                ]
            )
            for pet in pets
        )
        pet_percent = int(round(pet_fields / len(pets)))
    else:
        pet_percent = 0
    cultivation_percent = _coverage_percent(
        [
            cultivation.get("attack_cultivation"), cultivation.get("spell_cultivation"),
            cultivation.get("defense_cultivation"), cultivation.get("resistance_cultivation"),
            cultivation.get("pet_attack_cultivation"), cultivation.get("pet_spell_cultivation"),
            cultivation.get("pet_defense_cultivation"), cultivation.get("pet_resistance_cultivation"),
            cultivation.get("school_skill_summary"), cultivation.get("auxiliary_skill_summary"),
        ]
    )
    overall = int(round((person + equipment_percent + pet_percent + cultivation_percent) / 4))
    return {
        "person": person,
        "equipment": equipment_percent,
        "pet": pet_percent,
        "cultivation": cultivation_percent,
        "overall": overall,
    }


def _analysis_objects(
    payload: Mapping[str, Any], account_key: str
) -> list[tuple[str, str, Any]]:
    objects: list[tuple[str, str, Any]] = []
    type_names = {
        "identity": "账号基础信息",
        "character": "人物属性",
        "cultivation": "修炼资料",
        "resources": "资源资料",
    }
    for section, object_type in type_names.items():
        value = payload.get(section) or {}
        if value:
            objects.append((object_type, f"{account_key}:{section}", value))
    for item in payload.get("equipment") or []:
        key = _normalize_token(item.get("slot") or item.get("item_name") or "unknown")
        objects.append(("装备资料", f"{account_key}:equipment:{key}", item))
    for item in payload.get("pets") or []:
        key = _normalize_token(item.get("pet_name") or "unknown")
        objects.append(("宝宝资料", f"{account_key}:pet:{key}", item))
    for item in payload.get("pet_equipment") or []:
        key = ":".join(
            (
                _normalize_token(item.get("linked_pet_name") or "unknown"),
                _normalize_token(item.get("equipment_type") or item.get("item_name") or "unknown"),
            )
        )
        objects.append(("宠物装备", f"{account_key}:pet-equipment:{key}", item))
    if payload.get("history_ai"):
        objects.append(("历史AI方案", f"{account_key}:ai-history", payload["history_ai"]))
    if payload.get("price_history"):
        for item in payload["price_history"].get("observations") or []:
            key = ":".join(
                (
                    _normalize_token(item.get("item_name")),
                    str(item.get("game_coin_wan") or ""),
                    str(item.get("observed_at") or ""),
                )
            )
            objects.append(("历史价格资料", f"price:{key}", item))
    return objects


class BatchImportService:
    """Preview-first batch import with immutable source and confirmation audit."""

    def __init__(
        self,
        database_path: Path,
        account_repository: GrowthRepository,
        knowledge_repository: KnowledgeRepository,
        *,
        loader: Callable[[Path], LoadedPersonalDocument] = load_personal_document,
        content_analysis_database_path: Path | None = None,
        analysis_repository: AnalysisRepository | None = None,
    ):
        self.database_path = initialize_batch_import_database(database_path)
        self.account_repository = account_repository
        self.knowledge_repository = knowledge_repository
        self.loader = loader
        self.analysis_repository = analysis_repository
        self.content_analysis_repository = ContentAnalysisRepository(
            content_analysis_database_path
            or self.database_path.parent / CONTENT_ANALYSIS_DATABASE
        )

    def _analyze_preview(self, batch_id: int) -> dict[str, Any]:
        preview = self.get_preview(batch_id)
        batch_reference = f"import:{batch_id}"
        for row in preview["segments"]:
            account_key = str(
                row.get("matched_account_id")
                or row.get("detected_account_label")
                or f"segment-{row['import_segment_id']}"
            )
            for object_type, object_key, payload in _analysis_objects(
                row["parsed_payload"], account_key
            ):
                self.content_analysis_repository.analyze(
                    scope="账号导入资料",
                    object_type=object_type,
                    object_key=object_key,
                    payload=payload,
                    raw_content=row["raw_segment_text"],
                    source_reference=f"import_segment_id:{row['import_segment_id']}",
                    source_file_name=row["file_name"],
                    source_file_path=row["file_path"],
                    source_time=row.get("modified_time") or "",
                    batch_reference=batch_reference,
                    is_confirmed=False,
                )
        return self.content_analysis_repository.report(batch_reference)

    def get_smart_check_report(self, batch_id: int) -> dict[str, Any]:
        report = self.content_analysis_repository.report(f"import:{int(batch_id)}")
        conflicts = [
            row for row in self.get_preview(int(batch_id))["conflicts"]
            if row["resolution_status"] == "UNRESOLVED"
        ]
        report["waiting_confirmation"] = sum(bool(row.get("blocking")) for row in conflicts)
        report["conflict_categories"] = {
            category: sum(row.get("conflict_category") == category for row in conflicts)
            for category in ("A", "B", "C")
        }
        return report

    def _rebuild_conflicts(self, batch_id: int) -> int:
        preview = self.get_preview(batch_id)
        if preview["batch"]["status"] != "PREVIEW_READY":
            return len(preview.get("conflicts", []))
        usable = [
            row for row in preview["segments"]
            if row["decision"] != "SKIP"
            and row["matched_account_id"] is not None
            and not REFERENCE_CONTENT_TYPES.intersection(row["content_types"])
        ]
        seen: dict[tuple[int, str, str, str], tuple[Any, int]] = {}
        conflicts: list[tuple[Any, ...]] = []
        for row in usable:
            account_id = int(row["matched_account_id"])
            for section, entity_key, field, value, segment_id in _payload_candidates(
                row["parsed_payload"], int(row["import_segment_id"])
            ):
                key = (account_id, section, entity_key, field)
                if key not in seen:
                    seen[key] = (value, segment_id)
                    continue
                first_value, first_segment = seen[key]
                if _conflict_values_equivalent(section, field, first_value, value):
                    continue
                conflicts.append(
                    (
                        batch_id, account_id, row["matched_account_label"], section,
                        entity_key, field, first_segment, _json(first_value),
                        segment_id, _json(value),
                    )
                )
        with connect_batch_import_database(self.database_path) as connection:
            connection.execute("DELETE FROM import_conflicts WHERE batch_id = ?", (batch_id,))
            connection.executemany(
                """
                INSERT INTO import_conflicts(
                    batch_id, account_id, account_label, section_name, entity_key,
                    field_name, source_a_segment_id, source_a_value_json,
                    source_b_segment_id, source_b_value_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                conflicts,
            )
        return len(conflicts)

    def create_preview(
        self,
        paths: Sequence[Path],
        group_id: int | None = None,
        *,
        import_mode: str | None = None,
        proposed_group_name: str = "",
        proposed_server_name: str = "",
    ) -> BatchPreviewResult:
        mode = (import_mode or (IMPORT_MODE_UPDATE if group_id else IMPORT_MODE_FIRST)).strip().upper()
        if mode not in {IMPORT_MODE_FIRST, IMPORT_MODE_UPDATE}:
            raise ValidationError("批量导入模式不合法")
        unique_paths: list[Path] = []
        seen: set[str] = set()
        for raw_path in paths:
            path = Path(raw_path).resolve()
            identity = str(path).casefold()
            if identity not in seen:
                seen.add(identity)
                unique_paths.append(path)
        if not unique_paths:
            raise ValidationError("请至少选择一个账号资料文件")
        if len(unique_paths) > 100:
            raise ValidationError("一次最多导入100个文件")
        for path in unique_paths:
            if path.suffix.casefold() not in SUPPORTED_PERSONAL_EXTENSIONS:
                raise ValidationError(f"不支持的文件格式：{path.name}")

        loaded_files: list[dict[str, Any]] = []
        parsed_texts: list[str] = []
        parsed_files = failed_files = 0
        detected_group_names: list[str] = []
        detected_servers: list[str] = []
        for file_order, path in enumerate(unique_paths, start=1):
            file_type = path.suffix.lstrip(".").upper()
            modified_time = ""
            file_digest = ""
            try:
                if not path.exists() or not path.is_file():
                    raise PersonalDocumentLoadError(f"文件不存在：{path}")
                file_digest = _file_hash(path)
                loaded = self.loader(path)
                modified_time = loaded.modified_time
                parse_status = "SUCCESS"
                parse_error = ""
                parsed_text = loaded.content
                parsed_texts.append(parsed_text)
                metadata = _parse_group_metadata("\n" + parsed_text)
                if metadata.get("group_name"):
                    detected_group_names.append(metadata["group_name"])
                if metadata.get("server_name"):
                    detected_servers.append(metadata["server_name"])
                parsed_files += 1
            except Exception as exc:
                parse_status = (
                    "PENDING_OCR" if "未执行OCR" in str(exc) or "没有可提取文字" in str(exc)
                    else "FAILED"
                )
                parse_error = f"{type(exc).__name__}: {exc}"
                parsed_text = ""
                failed_files += 1
            loaded_files.append(
                {
                    "file_order": file_order,
                    "path": path,
                    "file_type": file_type,
                    "modified_time": modified_time,
                    "file_hash": file_digest,
                    "parse_status": parse_status,
                    "parse_error": parse_error,
                    "parsed_text": parsed_text,
                    "group_metadata": metadata if parse_status == "SUCCESS" else {},
                }
            )

        detected_group_name = str(proposed_group_name or "").strip()
        if not detected_group_name and detected_group_names:
            detected_group_name = detected_group_names[0]
        detected_server = str(proposed_server_name or "").strip()
        if not detected_server and detected_servers:
            detected_server = detected_servers[0]

        if mode == IMPORT_MODE_UPDATE:
            group = self.account_repository.get_group(int(group_id)) if group_id else None
            if group is None:
                group, accounts = _select_existing_group(
                    self.account_repository,
                    parsed_texts,
                    detected_group_name,
                    detected_server,
                )
            else:
                accounts = self.account_repository.list_accounts(int(group["group_id"]))
            resolved_group_id = int(group["group_id"])
            group_label = str(group["group_name"])
            detected_server = detected_server or str(group.get("server_name") or "")
        else:
            group = None
            accounts = []
            resolved_group_id = 0
            group_label = detected_group_name or f"未命名五开-{date.today().isoformat()}"

        with connect_batch_import_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO import_batches(
                    group_id, group_label, import_mode, proposed_server_name,
                    selected_file_count
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    resolved_group_id, group_label, mode, detected_server,
                    len(unique_paths),
                ),
            )
            batch_id = int(cursor.lastrowid)

        segment_count = pending_count = 0
        draft_accounts: dict[int, dict[str, Any]] = {}
        for loaded_file in loaded_files:
            path = loaded_file["path"]
            parse_status = loaded_file["parse_status"]
            parsed_text = loaded_file["parsed_text"]
            with connect_batch_import_database(self.database_path) as connection:
                file_cursor = connection.execute(
                    """
                    INSERT INTO import_files(
                        batch_id, file_order, file_name, file_path, file_type,
                        modified_time, file_hash, parse_status, parsed_text, parse_error
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        batch_id, loaded_file["file_order"], path.name, str(path),
                        loaded_file["file_type"], loaded_file["modified_time"],
                        loaded_file["file_hash"], parse_status, parsed_text,
                        loaded_file["parse_error"],
                    ),
                )
                import_file_id = int(file_cursor.lastrowid)
                if parse_status != "SUCCESS":
                    continue
                for segment_order, (segment_title, segment_text) in enumerate(
                    _split_document(path.name, parsed_text, accounts), start=1
                ):
                    payload, content_types, warnings = _parse_segment_payload(
                        path.name,
                        segment_text,
                        source_path=str(path),
                        default_server=str(
                            (loaded_file.get("group_metadata") or {}).get("server_name")
                            or detected_server
                            or ""
                        ),
                    )
                    is_reference = bool(REFERENCE_CONTENT_TYPES.intersection(content_types))
                    if is_reference:
                        account_id = None
                        account_label = ""
                        method = (
                            "历史AI方案分类" if CONTENT_AI_HISTORY in content_types
                            else "历史价格资料分流"
                        )
                        score = 1.0
                        match_warnings = []
                    elif mode == IMPORT_MODE_FIRST:
                        account_id, account_label, method, score, match_warnings = _match_draft_account(
                            payload, segment_text, path.name, draft_accounts
                        )
                    else:
                        account_id, account_label, method, score, match_warnings = _match_account(
                            payload, segment_text, path.name, accounts
                        )
                    warnings.extend(match_warnings)
                    confidence = _confidence_label(score)
                    is_history = CONTENT_AI_HISTORY in content_types
                    # Regular account facts wait for account confirmation. AI plans are
                    # reference-only. Price rows are held in their own preview pipeline
                    # and therefore never enter an account snapshot.
                    decision = (
                        "SKIP" if CONTENT_PRICE_HISTORY in content_types
                        else ("INCLUDE" if is_history else "PENDING")
                    )
                    detected = (
                        str((payload.get("identity") or {}).get("character_name") or "")
                        or str((payload.get("identity") or {}).get("account_name") or "")
                        or (
                            f"{(payload.get('identity') or {}).get('slot_no')}号位"
                            if (payload.get("identity") or {}).get("slot_no")
                            else ""
                        )
                        or ("AI历史方案" if is_history else "")
                        or ("历史价格资料" if CONTENT_PRICE_HISTORY in content_types else "")
                    )
                    connection.execute(
                        """
                        INSERT INTO import_segments(
                            import_file_id, segment_order, segment_title,
                            detected_account_label, matched_account_id,
                            matched_account_label, match_method, confidence_score,
                            confidence_label, content_types_json, parsed_payload_json,
                            warnings_json, raw_segment_text, decision
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            import_file_id, segment_order, segment_title, detected,
                            account_id, account_label, method, score, confidence,
                            _json(content_types), _json(payload), _json(warnings),
                            segment_text, decision,
                        ),
                    )
                    segment_count += 1
                    if decision == "PENDING":
                        pending_count += 1

        with connect_batch_import_database(self.database_path) as connection:
            if mode == IMPORT_MODE_FIRST and not detected_server:
                detected_server = next(
                    (
                        str(account.get("server_name") or "")
                        for account in draft_accounts.values()
                        if account.get("server_name")
                    ),
                    "",
                )
            connection.execute(
                """
                UPDATE import_batches
                SET status = 'PREVIEW_READY', parsed_file_count = ?,
                    failed_file_count = ?,
                    proposed_server_name = ?, proposed_account_count = ?,
                    previewed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE batch_id = ?
                """,
                (
                    parsed_files, failed_files, detected_server,
                    len(draft_accounts), batch_id,
                ),
            )
        unresolved_conflicts = self._rebuild_conflicts(batch_id)
        smart_report = self._analyze_preview(batch_id)
        smart_counts = smart_report["counts"]
        return BatchPreviewResult(
            batch_id=batch_id,
            selected_files=len(unique_paths),
            parsed_files=parsed_files,
            failed_files=failed_files,
            segments=segment_count,
            pending_segments=pending_count,
            unresolved_conflicts=unresolved_conflicts,
            duplicate_contents=smart_counts["duplicate"],
            merged_contents=smart_counts["merged"],
            historical_versions=smart_counts["version"],
            analysis_conflicts=smart_counts["conflict"],
        )

    def get_preview(self, batch_id: int) -> dict[str, Any]:
        with connect_batch_import_database(self.database_path) as connection:
            batch = connection.execute(
                "SELECT * FROM import_batches WHERE batch_id = ?", (batch_id,)
            ).fetchone()
            if batch is None:
                raise ValidationError("导入批次不存在")
            files = connection.execute(
                "SELECT * FROM import_files WHERE batch_id = ? ORDER BY file_order",
                (batch_id,),
            ).fetchall()
            segments = connection.execute(
                """
                SELECT s.*, f.file_name, f.file_path, f.file_type, f.file_hash,
                       f.modified_time,
                       f.parse_status, f.parse_error
                FROM import_segments s
                JOIN import_files f ON f.import_file_id = s.import_file_id
                WHERE f.batch_id = ?
                ORDER BY f.file_order, s.segment_order
                """,
                (batch_id,),
            ).fetchall()
            conflicts = connection.execute(
                """
                SELECT c.*,
                       fa.file_name AS source_a_file_name,
                       fa.file_path AS source_a_file_path,
                       fa.modified_time AS source_a_modified_time,
                       fa.file_order AS source_a_file_order,
                       fb.file_name AS source_b_file_name,
                       fb.file_path AS source_b_file_path,
                       fb.modified_time AS source_b_modified_time,
                       fb.file_order AS source_b_file_order
                FROM import_conflicts c
                JOIN import_segments sa ON sa.import_segment_id = c.source_a_segment_id
                JOIN import_files fa ON fa.import_file_id = sa.import_file_id
                JOIN import_segments sb ON sb.import_segment_id = c.source_b_segment_id
                JOIN import_files fb ON fb.import_file_id = sb.import_file_id
                WHERE c.batch_id = ? ORDER BY c.conflict_id
                """,
                (batch_id,),
            ).fetchall()
        prepared_conflicts: list[dict[str, Any]] = []
        for row in conflicts:
            item = {
                **dict(row),
                "source_a_value": json.loads(row["source_a_value_json"]),
                "source_b_value": json.loads(row["source_b_value_json"]),
                "resolved_value": (
                    json.loads(row["resolved_value_json"])
                    if row["resolved_value_json"] else None
                ),
            }
            item.update(_conflict_classification(item))
            prepared_conflicts.append(item)
        return {
            "batch": dict(batch),
            "files": [dict(row) for row in files],
            "segments": [
                {
                    **dict(row),
                    "content_types": json.loads(row["content_types_json"]),
                    "parsed_payload": json.loads(row["parsed_payload_json"]),
                    "warnings": json.loads(row["warnings_json"]),
                }
                for row in segments
            ],
            "conflicts": prepared_conflicts,
        }

    def get_account_preview(self, batch_id: int) -> dict[str, Any]:
        preview = self.get_preview(batch_id)
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in preview["segments"]:
            if REFERENCE_CONTENT_TYPES.intersection(row["content_types"]):
                continue
            matched_id = row.get("matched_account_id")
            key = (
                f"account:{int(matched_id)}"
                if matched_id is not None
                else f"segment:{int(row['import_segment_id'])}"
            )
            grouped[key].append(row)

        accounts: list[dict[str, Any]] = []
        for account_key, rows in grouped.items():
            combined: dict[str, Any] = {}
            for row in rows:
                payload = row["parsed_payload"]
                for section in ("identity", "character", "cultivation", "resources"):
                    incoming = payload.get(section) or {}
                    if incoming:
                        combined[section] = (
                            _merge_identity(combined.get(section), incoming)
                            if section == "identity"
                            else _merge_mapping(combined.get(section), incoming)
                        )
                for section, key_fields in (
                    ("equipment", ("slot",)),
                    ("pets", ("pet_name",)),
                    ("pet_equipment", ("equipment_type", "linked_pet_name")),
                ):
                    incoming_items = payload.get(section) or []
                    if incoming_items:
                        combined[section] = _merge_items(
                            combined.get(section, []), incoming_items, key_fields
                        )

            identity = dict(combined.get("identity") or {})
            character = dict(combined.get("character") or {})
            matched_id = rows[0].get("matched_account_id")
            formal_account = (
                self.account_repository.get_account(int(matched_id))
                if matched_id is not None and int(matched_id) > 0
                else None
            )
            latest = (
                self.account_repository.get_latest_snapshot(int(matched_id))
                if formal_account is not None else None
            )
            if formal_account:
                identity.setdefault("slot_no", formal_account.get("slot_no"))
                identity.setdefault("character_name", formal_account.get("character_name"))
                identity.setdefault("sect", formal_account.get("sect"))
            if latest:
                for field, value in (latest.get("character") or {}).items():
                    character.setdefault(field, value)
            combined["identity"] = identity
            combined["character"] = character

            slot_no = identity.get("slot_no")
            character_name = str(
                identity.get("character_name") or identity.get("account_name") or "未识别"
            )
            sect = str(identity.get("sect") or "未识别")
            level = character.get("level")
            missing: list[str] = []
            if character_name == "未识别":
                missing.append("角色名称")
            if slot_no in (None, ""):
                missing.append("五开号位")
            if sect == "未识别":
                missing.append("门派")
            if level in (None, ""):
                missing.append("等级")
            if not combined.get("equipment"):
                missing.append("人物装备")
            if not combined.get("pets"):
                missing.append("宝宝")
            if not combined.get("cultivation"):
                missing.append("修炼")
            statuses = {
                "SKIPPED" if row["decision"] == "SKIP"
                else "CONFIRMED" if row["decision"] == "INCLUDE"
                else "PENDING"
                for row in rows
            }
            review_status = (
                "SKIPPED" if statuses == {"SKIPPED"}
                else ("CONFIRMED" if statuses == {"CONFIRMED"} else "PENDING")
            )
            confidence_score = min(float(row["confidence_score"]) for row in rows)
            confidence_label = _confidence_label(confidence_score)
            character_labels = (
                ("hp", "气血"), ("mp", "魔法"), ("damage", "伤害"),
                ("spell_damage", "法伤"), ("defense", "防御"), ("speed", "速度"),
            )
            character_summary = "；".join(
                f"{label}{character[field]}"
                for field, label in character_labels if character.get(field) not in (None, "")
            ) or "未识别人物数值"
            warnings = list(
                dict.fromkeys(
                    warning
                    for row in rows
                    for warning in row.get("warnings", [])
                )
            )
            role_position = str(identity.get("role_position") or "")
            account_type = _infer_account_type(
                identity, "\n".join(row["raw_segment_text"] for row in rows)
            )
            identity["account_type"] = account_type
            combined["identity"] = identity
            is_combat = account_type == "参战账号"
            source_positions = []
            for row in rows:
                location = re.search(r"原文第\d+(?:-\d+)?行", row.get("segment_title") or "")
                semantic = _semantic_lines(row.get("raw_segment_text") or "")
                source_positions.append(
                    {
                        "file_name": row["file_name"],
                        "file_path": row["file_path"],
                        "source_position": location.group(0) if location else f"片段{row['segment_order']}",
                        "content_snippet": "；".join(semantic[:4])[:240],
                    }
                )
            accounts.append(
                {
                    "account_key": account_key,
                    "matched_account_id": int(matched_id) if matched_id is not None else None,
                    "slot_no": int(slot_no) if slot_no not in (None, "") else None,
                    "character_name": character_name,
                    "level": level,
                    "sect": sect,
                    "role_position": role_position,
                    "is_combat": is_combat,
                    "account_type": account_type,
                    "completeness": _account_completeness(combined),
                    "recognized_field_count": _count_recognized_fields(combined),
                    "character_summary": character_summary,
                    "equipment_count": len(combined.get("equipment") or []),
                    "pet_count": len(combined.get("pets") or []),
                    "pet_equipment_count": len(combined.get("pet_equipment") or []),
                    "confidence_score": confidence_score,
                    "confidence_label": confidence_label,
                    "review_status": review_status,
                    "missing_fields": missing,
                    "warnings": warnings,
                    "file_names": list(dict.fromkeys(row["file_name"] for row in rows)),
                    "segment_ids": [int(row["import_segment_id"]) for row in rows],
                    "source_positions": source_positions,
                    "content_types": list(
                        dict.fromkeys(
                            content_type
                            for row in rows for content_type in row["content_types"]
                        )
                    ),
                }
            )
        accounts.sort(
            key=lambda row: (
                row["slot_no"] is None,
                row["slot_no"] or 99,
                row["character_name"],
            )
        )
        unresolved_conflicts = sum(
            row["resolution_status"] == "UNRESOLVED" for row in preview["conflicts"]
        )
        blocking_conflicts = [
            row for row in preview["conflicts"]
            if row["resolution_status"] == "UNRESOLVED" and row.get("blocking")
        ]
        blocked_account_ids = {int(row["account_id"]) for row in blocking_conflicts}
        for account in accounts:
            matched_account_id = account.get("matched_account_id")
            account["blocking_conflict_count"] = sum(
                int(row["account_id"]) == int(matched_account_id)
                for row in blocking_conflicts
                if matched_account_id is not None
            )
            account["can_confirm_independently"] = (
                matched_account_id is not None
                and int(matched_account_id) not in blocked_account_ids
            )
        pending_accounts = sum(row["review_status"] == "PENDING" for row in accounts)
        unmatched_accounts = sum(
            row["matched_account_id"] is None
            and row["review_status"] != "SKIPPED"
            for row in accounts
        )
        return {
            "batch": preview["batch"],
            "accounts": accounts,
            "account_count": len(accounts),
            "confirmed_accounts": sum(
                row["review_status"] == "CONFIRMED" for row in accounts
            ),
            "pending_accounts": pending_accounts,
            "skipped_accounts": sum(row["review_status"] == "SKIPPED" for row in accounts),
            "unmatched_accounts": unmatched_accounts,
            "missing_information_count": sum(len(row["missing_fields"]) for row in accounts),
            "unresolved_conflicts": unresolved_conflicts,
            "blocking_conflicts": len(blocking_conflicts),
            "conflict_category_counts": {
                category: sum(
                    row.get("conflict_category") == category
                    and row["resolution_status"] == "UNRESOLVED"
                    for row in preview["conflicts"]
                )
                for category in ("A", "B", "C")
            },
            "independently_confirmable_accounts": sum(
                bool(row.get("can_confirm_independently")) for row in accounts
            ),
            "ready_for_snapshot": (
                pending_accounts == 0
                and unmatched_accounts == 0
                and not blocking_conflicts
                and any(row["review_status"] == "CONFIRMED" for row in accounts)
            ),
        }

    def get_price_preview(self, batch_id: int) -> dict[str, Any]:
        preview = self.get_preview(batch_id)
        raw_rows: list[dict[str, Any]] = []
        for segment in preview["segments"]:
            if CONTENT_PRICE_HISTORY not in segment["content_types"]:
                continue
            for observation in (
                segment["parsed_payload"].get("price_history", {}).get("observations") or []
            ):
                raw_rows.append(
                    {
                        **observation,
                        "import_segment_id": int(segment["import_segment_id"]),
                        "segment_title": segment["segment_title"],
                    }
                )
        merged: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        for row in raw_rows:
            key = (
                _normalize_token(row.get("item_name")),
                _normalize_token(row.get("attributes")),
                str(row.get("game_coin_wan") or ""),
                str(row.get("observed_at") or ""),
            )
            if key not in merged:
                merged[key] = {
                    **row,
                    "source_count": 1,
                    "sources": [
                        {
                            "file_name": row.get("source_file"),
                            "file_path": row.get("source_path"),
                            "source_position": row.get("source_position"),
                        }
                    ],
                }
                continue
            existing_sources = merged[key]["sources"]
            source = {
                "file_name": row.get("source_file"),
                "file_path": row.get("source_path"),
                "source_position": row.get("source_position"),
            }
            if source not in existing_sources:
                existing_sources.append(source)
                merged[key]["source_count"] = len(existing_sources)
        rows = sorted(
            merged.values(),
            key=lambda row: (
                str(row.get("observed_at") or ""),
                str(row.get("item_name") or ""),
                float(row.get("game_coin_wan") or 0),
            ),
            reverse=True,
        )
        return {
            "batch": preview["batch"],
            "raw_count": len(raw_rows),
            "duplicate_count": len(raw_rows) - len(rows),
            "unique_count": len(rows),
            "records": rows,
            "formal_write": False,
            "destination_after_confirmation": "price_records",
        }

    def get_ai_history_preview(self, batch_id: int) -> dict[str, Any]:
        preview = self.get_preview(batch_id)
        plans: list[dict[str, Any]] = []
        for segment in preview["segments"]:
            if CONTENT_AI_HISTORY not in segment["content_types"]:
                continue
            metadata = dict(segment["parsed_payload"].get("history_ai") or {})
            plans.append(
                {
                    "file_name": segment["file_name"],
                    "file_path": segment["file_path"],
                    "segment_title": segment["segment_title"],
                    "source_type": "AI历史方案",
                    "reference_only": True,
                    **metadata,
                }
            )
        category_counts: dict[str, int] = defaultdict(int)
        for plan in plans:
            for category in plan.get("categories") or []:
                category_counts[str(category)] += 1
        return {
            "batch": preview["batch"],
            "plan_count": len(plans),
            "plans": plans,
            "category_counts": dict(sorted(category_counts.items())),
            "formal_write": False,
            "facts_override_allowed": False,
        }

    def get_real_account_recognition_report(self, batch_id: int) -> dict[str, Any]:
        account_preview = self.get_account_preview(batch_id)
        accounts = account_preview["accounts"]
        return {
            "group_name": account_preview["batch"].get("group_label") or "",
            "server_name": account_preview["batch"].get("proposed_server_name") or "",
            "account_count": len(accounts),
            "combat_account_count": sum(bool(row.get("is_combat")) for row in accounts),
            "non_combat_account_count": sum(not bool(row.get("is_combat")) for row in accounts),
            "accounts": accounts,
            "price_preview": self.get_price_preview(batch_id),
            "ai_history_preview": self.get_ai_history_preview(batch_id),
            "formal_write": False,
        }

    def get_final_confirmation_preview(self, batch_id: int) -> dict[str, Any]:
        """Build the last, read-only review shown immediately before import.

        This method deliberately performs no confirmation and no formal write.
        It joins the account, conflict, historical-price and historical-AI
        previews so the user can review one complete import plan.
        """
        preview = self.get_preview(int(batch_id))
        account_preview = self.get_account_preview(int(batch_id))
        price_preview = self.get_price_preview(int(batch_id))
        ai_preview = self.get_ai_history_preview(int(batch_id))
        accounts = account_preview["accounts"]
        conflict_groups = {"A": [], "B": [], "C": []}
        for row in preview["conflicts"]:
            if row["resolution_status"] != "UNRESOLVED":
                continue
            category = str(row.get("conflict_category") or "A")
            conflict_groups.setdefault(category, []).append(row)

        price_category_counts = {
            "摆摊记录": 0,
            "估值记录": 0,
            "历史价格": 0,
            "预算记录": 0,
        }
        for row in price_preview["records"]:
            category = str(row.get("source_kind") or "历史价格")
            price_category_counts[category] = price_category_counts.get(category, 0) + 1

        combat_accounts = [row for row in accounts if row.get("is_combat")]
        auxiliary_accounts = [row for row in accounts if not row.get("is_combat")]
        blocking_reasons: list[str] = []
        if account_preview["pending_accounts"]:
            blocking_reasons.append(
                f"仍有{account_preview['pending_accounts']}个账号尚未逐个确认"
            )
        if account_preview["unmatched_accounts"]:
            blocking_reasons.append(
                f"仍有{account_preview['unmatched_accounts']}个资料块无法确定账号归属"
            )
        if conflict_groups["A"]:
            blocking_reasons.append(
                f"仍有{len(conflict_groups['A'])}项A类当前事实冲突必须确认"
            )
        if price_preview["unique_count"] and self.analysis_repository is None:
            blocking_reasons.append("历史价格写入服务未连接，禁止执行不完整导入")
        if not accounts:
            blocking_reasons.append("没有识别到可创建或更新的账号")

        mode = str(preview["batch"].get("import_mode") or IMPORT_MODE_UPDATE)
        fact_source_files = [
            row for row in preview["files"]
            if row.get("parse_status") == "SUCCESS"
            and _is_account_fact_path(row.get("file_path") or "")
        ]
        is_account_fact_batch = bool(fact_source_files) and len(fact_source_files) == sum(
            row.get("parse_status") == "SUCCESS" for row in preview["files"]
        )
        fact_version_no = None
        if is_account_fact_batch:
            fact_version_no = (
                1
                if mode == IMPORT_MODE_FIRST
                else self.account_repository.next_account_fact_version_no(
                    int(preview["batch"]["group_id"])
                )
            )
        return {
            "batch": preview["batch"],
            "mode": mode,
            "group_name": preview["batch"].get("group_label") or "",
            "server_name": preview["batch"].get("proposed_server_name") or "",
            "accounts": accounts,
            "combat_accounts": combat_accounts,
            "auxiliary_accounts": auxiliary_accounts,
            "account_count": len(accounts),
            "conflicts": conflict_groups,
            "conflict_category_counts": {
                category: len(rows) for category, rows in conflict_groups.items()
            },
            "prices": price_preview["records"],
            "price_count": price_preview["unique_count"],
            "price_category_counts": price_category_counts,
            "price_destination": "price_records",
            "historical_ai_plans": ai_preview["plans"],
            "historical_ai_plan_count": ai_preview["plan_count"],
            "historical_ai_source_type": "AI历史方案",
            "historical_ai_reference_only": True,
            "account_fact_source": is_account_fact_batch,
            "account_fact_source_priority": 100 if is_account_fact_batch else None,
            "account_fact_version_no": fact_version_no,
            "account_fact_version_label": (
                f"账号属性V{fact_version_no}" if fact_version_no else ""
            ),
            "will_create": {
                "group_count": 1 if mode == IMPORT_MODE_FIRST else 0,
                "account_count": len(accounts),
                "initial_snapshot_count": len(accounts),
                "price_record_count": price_preview["unique_count"],
                "historical_ai_plan_count": ai_preview["plan_count"],
            },
            "blocking_reasons": blocking_reasons,
            "confirmation_allowed": bool(
                account_preview["ready_for_snapshot"]
                and not conflict_groups["A"]
                and (not price_preview["unique_count"] or self.analysis_repository is not None)
            ),
            "formal_write": False,
            "formal_ai_analysis": False,
        }

    def confirm_preview_account(self, batch_id: int, account_key: str) -> None:
        account_id = self._preview_account_id(account_key)
        if account_id is None:
            raise ValidationError("未识别账号必须先修改归属，不能直接确认")
        with connect_batch_import_database(self.database_path) as connection:
            batch = connection.execute(
                "SELECT status FROM import_batches WHERE batch_id = ?", (int(batch_id),)
            ).fetchone()
            if batch is None or batch["status"] != "PREVIEW_READY":
                raise ValidationError("该批次不是待确认状态")
            cursor = connection.execute(
                """
                UPDATE import_segments SET decision = 'INCLUDE',
                    decision_note = '用户在账号识别预览页确认账号信息'
                WHERE matched_account_id = ? AND import_file_id IN (
                    SELECT import_file_id FROM import_files WHERE batch_id = ?
                ) AND decision != 'SKIP'
                """,
                (account_id, int(batch_id)),
            )
            if cursor.rowcount <= 0:
                raise ValidationError("没有找到可确认的账号资料块")

    def skip_preview_account(self, batch_id: int, account_key: str) -> None:
        account_id = self._preview_account_id(account_key)
        with connect_batch_import_database(self.database_path) as connection:
            batch = connection.execute(
                "SELECT status FROM import_batches WHERE batch_id = ?", (int(batch_id),)
            ).fetchone()
            if batch is None or batch["status"] != "PREVIEW_READY":
                raise ValidationError("该批次不是待确认状态")
            if account_id is None:
                segment_id = int(account_key.split(":", 1)[1])
                cursor = connection.execute(
                    """
                    UPDATE import_segments SET decision = 'SKIP',
                        decision_note = '用户在账号识别预览页跳过未识别资料块'
                    WHERE import_segment_id = ?
                    """,
                    (segment_id,),
                )
            else:
                cursor = connection.execute(
                    """
                    UPDATE import_segments SET decision = 'SKIP',
                        decision_note = '用户在账号识别预览页跳过该账号资料'
                    WHERE matched_account_id = ? AND import_file_id IN (
                        SELECT import_file_id FROM import_files WHERE batch_id = ?
                    )
                    """,
                    (account_id, int(batch_id)),
                )
            if cursor.rowcount <= 0:
                raise ValidationError("没有找到可跳过的账号资料块")
        self._rebuild_conflicts(int(batch_id))

    @staticmethod
    def _preview_account_id(account_key: str) -> int | None:
        if account_key.startswith("account:"):
            return int(account_key.split(":", 1)[1])
        if account_key.startswith("segment:"):
            return None
        raise ValidationError("账号预览标识不合法")

    def reassign_preview_account(
        self, batch_id: int, source_account_key: str, target_account_id: int
    ) -> None:
        target_account_id = int(target_account_id)
        preview = self.get_preview(int(batch_id))
        if preview["batch"]["status"] != "PREVIEW_READY":
            raise ValidationError("该批次不是待确认状态")
        target_label = ""
        if target_account_id > 0:
            account = self.account_repository.get_account(target_account_id)
            if account is None or int(account["group_id"]) != int(preview["batch"]["group_id"]):
                raise ValidationError("选择的账号不属于当前五开组合")
            target_label = f"{account['slot_no']}号·{account['character_name']}"
        else:
            target_label = next(
                (
                    str(row["matched_account_label"])
                    for row in preview["segments"]
                    if row.get("matched_account_id") == target_account_id
                    and row.get("matched_account_label")
                ),
                "",
            )
            if not target_label:
                raise ValidationError("选择的首次导入账号不存在")
        source_account_id = self._preview_account_id(source_account_key)
        with connect_batch_import_database(self.database_path) as connection:
            if source_account_id is None:
                segment_id = int(source_account_key.split(":", 1)[1])
                cursor = connection.execute(
                    """
                    UPDATE import_segments SET matched_account_id = ?,
                        matched_account_label = ?, decision = 'PENDING',
                        match_method = '用户修改账号归属',
                        confidence_score = 1, confidence_label = '高',
                        decision_note = '用户修改归属后等待再次确认'
                    WHERE import_segment_id = ?
                    """,
                    (target_account_id, target_label, segment_id),
                )
            else:
                cursor = connection.execute(
                    """
                    UPDATE import_segments SET matched_account_id = ?,
                        matched_account_label = ?, decision = 'PENDING',
                        match_method = '用户修改账号归属',
                        confidence_score = 1, confidence_label = '高',
                        decision_note = '用户修改归属后等待再次确认'
                    WHERE matched_account_id = ? AND import_file_id IN (
                        SELECT import_file_id FROM import_files WHERE batch_id = ?
                    )
                    """,
                    (target_account_id, target_label, source_account_id, int(batch_id)),
                )
            if cursor.rowcount <= 0:
                raise ValidationError("没有找到需要修改归属的账号资料块")
        self._rebuild_conflicts(int(batch_id))

    def set_segment_decision(
        self,
        import_segment_id: int,
        *,
        decision: str,
        account_id: int | None = None,
        note: str = "",
    ) -> None:
        decision = decision.strip().upper()
        if decision not in {"INCLUDE", "SKIP"}:
            raise ValidationError("预览项目只能选择导入或跳过")
        batch_id: int
        with connect_batch_import_database(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT s.*, f.batch_id, b.group_id, b.status, b.import_mode
                FROM import_segments s
                JOIN import_files f ON f.import_file_id = s.import_file_id
                JOIN import_batches b ON b.batch_id = f.batch_id
                WHERE s.import_segment_id = ?
                """,
                (import_segment_id,),
            ).fetchone()
            if row is None:
                raise ValidationError("预览项目不存在")
            if row["status"] != "PREVIEW_READY":
                raise ValidationError("该批次已经结束，不能修改预览")
            content_types = json.loads(row["content_types_json"])
            is_history = CONTENT_AI_HISTORY in content_types
            account_label = row["matched_account_label"]
            if account_id is not None:
                if int(account_id) < 0 and row["import_mode"] == IMPORT_MODE_FIRST:
                    draft = connection.execute(
                        """
                        SELECT matched_account_label FROM import_segments s
                        JOIN import_files f ON f.import_file_id = s.import_file_id
                        WHERE f.batch_id = ? AND s.matched_account_id = ?
                              AND trim(s.matched_account_label) != ''
                        ORDER BY s.import_segment_id LIMIT 1
                        """,
                        (row["batch_id"], int(account_id)),
                    ).fetchone()
                    if draft is None:
                        raise ValidationError("选择的首次导入账号不存在")
                    account_label = str(draft["matched_account_label"])
                else:
                    account = self.account_repository.get_account(int(account_id))
                    if account is None or int(account["group_id"]) != int(row["group_id"]):
                        raise ValidationError("选择的账号不属于当前五开组合")
                    account_label = f"{account['slot_no']}号·{account['character_name']}"
            else:
                account_id = row["matched_account_id"]
            if decision == "INCLUDE" and not is_history:
                if account_id is None:
                    raise ValidationError("该项目无法确定归属，请先人工选择账号")
            connection.execute(
                """
                UPDATE import_segments
                SET decision = ?, matched_account_id = ?, matched_account_label = ?,
                    decision_note = ?, match_method = CASE
                        WHEN ? IS NOT NULL THEN '用户预览确认' ELSE match_method END,
                    confidence_score = CASE WHEN ? IS NOT NULL THEN 1 ELSE confidence_score END,
                    confidence_label = CASE WHEN ? IS NOT NULL THEN '高' ELSE confidence_label END
                WHERE import_segment_id = ?
                """,
                (
                    decision, account_id, account_label,
                    note.strip(), account_id,
                    account_id, account_id, import_segment_id,
                ),
            )
            batch_id = int(row["batch_id"])
        self._rebuild_conflicts(batch_id)

    def resolve_conflict(
        self,
        conflict_id: int,
        *,
        resolution: str,
        selected_source_segment_id: int | None = None,
        manual_value: Any = None,
        note: str = "",
    ) -> None:
        resolution = resolution.strip().upper()
        if resolution not in {"USE_LATEST", "USE_SOURCE", "MANUAL"}:
            raise ValidationError("冲突处理方式不合法")
        with connect_batch_import_database(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT c.*, b.status,
                       fa.modified_time AS time_a, fa.file_order AS order_a,
                       fb.modified_time AS time_b, fb.file_order AS order_b
                FROM import_conflicts c
                JOIN import_batches b ON b.batch_id = c.batch_id
                JOIN import_segments sa ON sa.import_segment_id = c.source_a_segment_id
                JOIN import_files fa ON fa.import_file_id = sa.import_file_id
                JOIN import_segments sb ON sb.import_segment_id = c.source_b_segment_id
                JOIN import_files fb ON fb.import_file_id = sb.import_file_id
                WHERE c.conflict_id = ?
                """,
                (int(conflict_id),),
            ).fetchone()
            if row is None:
                raise ValidationError("冲突记录不存在")
            if row["status"] != "PREVIEW_READY":
                raise ValidationError("该批次已经确认，不能修改冲突处理结果")
            if resolution == "USE_LATEST":
                key_a = (row["time_a"] or "", int(row["order_a"]))
                key_b = (row["time_b"] or "", int(row["order_b"]))
                selected_source_segment_id = (
                    int(row["source_b_segment_id"]) if key_b >= key_a
                    else int(row["source_a_segment_id"])
                )
                value_json = (
                    row["source_b_value_json"]
                    if selected_source_segment_id == int(row["source_b_segment_id"])
                    else row["source_a_value_json"]
                )
            elif resolution == "USE_SOURCE":
                allowed = {int(row["source_a_segment_id"]), int(row["source_b_segment_id"])}
                if selected_source_segment_id not in allowed:
                    raise ValidationError("请选择冲突中列出的来源A或来源B")
                value_json = (
                    row["source_a_value_json"]
                    if selected_source_segment_id == int(row["source_a_segment_id"])
                    else row["source_b_value_json"]
                )
            else:
                if manual_value in (None, ""):
                    raise ValidationError("手工修改值不能为空")
                value_json = _json(manual_value)
                selected_source_segment_id = None
            connection.execute(
                """
                UPDATE import_conflicts SET resolution_status = ?,
                    selected_source_segment_id = ?, resolved_value_json = ?,
                    resolution_note = ?,
                    resolved_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE conflict_id = ?
                """,
                (
                    resolution, selected_source_segment_id, value_json,
                    note.strip(), int(conflict_id),
                ),
            )

    def _fill_blank_identity_metadata(
        self, group_id: int, account_id: int, identity: Mapping[str, Any]
    ) -> None:
        with connect_database(self.account_repository.database_path) as connection:
            connection.execute(
                """
                UPDATE accounts SET
                    sect = CASE WHEN trim(sect) = '' THEN ? ELSE sect END,
                    role_position = CASE WHEN trim(role_position) = '' THEN ? ELSE role_position END,
                    account_type = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE account_id = ?
                """,
                (
                    str(identity.get("sect") or "").strip(),
                    str(identity.get("role_position") or "").strip(),
                    _infer_account_type(identity),
                    account_id,
                ),
            )
            connection.execute(
                """
                UPDATE five_open_groups SET
                    server_name = CASE WHEN trim(server_name) = '' THEN ? ELSE server_name END,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE group_id = ?
                """,
                (str(identity.get("server_name") or "").strip(), group_id),
            )

    def _combined_sections(
        self,
        account_id: int,
        segment_rows: Sequence[Mapping[str, Any]],
        conflicts: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        latest = self.account_repository.get_latest_snapshot(account_id) or {}
        authoritative_account_fact = bool(segment_rows) and all(
            _is_account_fact_path(row.get("file_path") or "") for row in segment_rows
        )
        combined: dict[str, Any] = {}
        for row in segment_rows:
            payload = row["parsed_payload"]
            for section in ("identity", "character", "cultivation", "resources"):
                incoming = payload.get(section) or {}
                if incoming:
                    combined[section] = (
                        _merge_identity(combined.get(section), incoming)
                        if section == "identity"
                        else _merge_mapping(combined.get(section), incoming)
                    )
            for section, key_fields in (
                ("equipment", ("slot",)),
                ("pets", ("pet_name",)),
                ("pet_equipment", ("equipment_type", "linked_pet_name")),
            ):
                incoming_items = payload.get(section) or []
                if incoming_items:
                    combined[section] = _merge_items(
                        combined.get(section, []), incoming_items, key_fields
                    )

        for conflict in conflicts:
            _apply_conflict_resolution(combined, conflict)

        if authoritative_account_fact:
            # Files in 威海卫/账号属性 are the user-designated current fact
            # source.  They replace stale current sections instead of merging
            # old item labels (for example “项链” and “项链（新版）”) into a
            # duplicate current loadout.  The former snapshot remains in the
            # backend audit history.
            result = {
                "identity": dict(combined.get("identity") or {}),
                "character": dict(combined.get("character") or {}),
                "cultivation": dict(combined.get("cultivation") or {}),
                "resources": dict(combined.get("resources") or {}),
                "equipment": list(combined.get("equipment") or []),
                "pets": list(combined.get("pets") or []),
                "pet_equipment": list(combined.get("pet_equipment") or []),
            }
            # User-confirmed migration exception D: the four-socket status of
            # S礼VII佳人's weapon remains unresolved.  Keep the weapon, but do
            # not turn the disputed socket count into a current fact.
            if str(result["identity"].get("character_name") or "") == "S礼VII佳人":
                for item in result["equipment"]:
                    if str(item.get("slot") or "").startswith("武器"):
                        item["slot"] = "武器"
                        item.pop("rune_socket_count", None)
                        item.pop("rune_combination", None)
                        item.pop("rune_level", None)
                        existing_note = str(item.get("notes") or "").strip()
                        item["notes"] = (
                            existing_note + "；" if existing_note else ""
                        ) + "四孔状态待用户确认，不作为当前事实"
            return result

        result: dict[str, Any] = {}
        for section in ("identity", "character", "cultivation", "resources"):
            if section in combined:
                result[section] = _merge_mapping(latest.get(section), combined[section])
        for section, key_fields in (
            ("equipment", ("slot",)),
            ("pets", ("pet_name",)),
            ("pet_equipment", ("equipment_type", "linked_pet_name")),
        ):
            if section in combined:
                result[section] = _merge_items(
                    latest.get(section, []), combined[section], key_fields
                )
        return result

    def confirm_batch(
        self,
        batch_id: int,
        *,
        confirmed_by: str = "本机用户",
        confirmation_note: str = "用户在导入预览页面确认",
        proposed_group_name: str = "",
        proposed_server_name: str = "",
    ) -> BatchConfirmationResult:
        preview = self.get_preview(batch_id)
        if preview["batch"]["status"] != "PREVIEW_READY":
            raise ValidationError("该导入批次不是待确认状态")
        pending = [row for row in preview["segments"] if row["decision"] == "PENDING"]
        if pending:
            raise ValidationError(
                "账号识别预览尚未逐个确认："
                f"仍有{len(pending)}个资料块待确认，请确认归属或明确跳过"
            )
        blocking_conflicts = [
            row for row in preview["conflicts"]
            if row["resolution_status"] == "UNRESOLVED" and row.get("blocking")
        ]
        if blocking_conflicts:
            raise ValidationError(
                f"仍有{len(blocking_conflicts)}项A类来源冲突未处理，禁止写入受影响账号；"
                "B类历史版本和C类补充资料不会阻止其他账号确认"
            )
        included = [row for row in preview["segments"] if row["decision"] == "INCLUDE"]
        if not included:
            raise ValidationError("当前批次没有选择任何可导入项目")
        mode = str(preview["batch"].get("import_mode") or IMPORT_MODE_UPDATE)
        group_id = int(preview["batch"]["group_id"])

        personal_ids: dict[int, int] = {}
        snapshots: dict[int, int] = {}
        created_snapshot_ids: set[int] = set()
        source_merged_accounts: set[int] = set()
        skipped = [row for row in preview["segments"] if row["decision"] == "SKIP"]
        regular_by_account: dict[int, list[dict[str, Any]]] = defaultdict(list)
        history_rows: list[dict[str, Any]] = []
        for row in included:
            if CONTENT_AI_HISTORY in row["content_types"]:
                history_rows.append(row)
            else:
                account_id = row["matched_account_id"]
                if account_id is None:
                    raise ValidationError("存在未选择账号的正式资料，已阻止写入")
                if mode == IMPORT_MODE_UPDATE:
                    account = self.account_repository.get_account(int(account_id))
                    if account is None or int(account["group_id"]) != group_id:
                        raise ValidationError("预览中的账号归属已失效，已阻止写入")
                elif int(account_id) >= 0:
                    raise ValidationError("首次导入预览账号标识无效，已阻止写入")
                regular_by_account[int(account_id)].append(row)

        virtual_to_real: dict[int, int] = {}
        if mode == IMPORT_MODE_FIRST:
            group_name = str(
                proposed_group_name or preview["batch"]["group_label"]
                or f"未命名五开-{date.today().isoformat()}"
            ).strip()
            server_name = str(
                proposed_server_name or preview["batch"].get("proposed_server_name") or ""
            ).strip()
            draft_accounts: list[tuple[int, int, dict[str, Any]]] = []
            used_slots: set[int] = set()
            for virtual_id, rows in regular_by_account.items():
                identity: dict[str, Any] = {}
                for row in rows:
                    identity = _merge_identity(
                        identity, row["parsed_payload"].get("identity") or {}
                    )
                slot_no = int(identity.get("slot_no") or abs(virtual_id))
                if slot_no < 1 or slot_no in used_slots:
                    raise ValidationError("首次导入的账号号位缺失或重复，请在预览中人工核对")
                used_slots.add(slot_no)
                character_name = str(
                    identity.get("character_name")
                    or identity.get("account_name")
                    or f"未命名角色-{slot_no}号"
                ).strip()
                identity["character_name"] = character_name
                identity["slot_no"] = slot_no
                identity["account_type"] = _infer_account_type(
                    identity, "\n".join(row["raw_segment_text"] for row in rows)
                )
                draft_accounts.append((virtual_id, slot_no, identity))
            if not draft_accounts and not history_rows:
                raise ValidationError("首次导入没有识别出可创建的账号")

            group_id = self.account_repository.create_group(
                {
                    "group_name": group_name,
                    "server_name": server_name,
                    "notes": f"由批量智能导入批次#{batch_id}经用户确认创建",
                }
            )
            for virtual_id, slot_no, identity in sorted(draft_accounts, key=lambda item: item[1]):
                account_id = self.account_repository.upsert_account(
                    group_id,
                    slot_no,
                    {
                        "character_name": identity["character_name"],
                        "sect": identity.get("sect"),
                        "role_position": identity.get("role_position"),
                        "team_duty": identity.get("team_duty"),
                        "account_type": identity.get("account_type") or "参战账号",
                        "status": "ACTIVE",
                        "notes": f"由批量智能导入批次#{batch_id}经用户确认创建",
                    },
                )
                virtual_to_real[virtual_id] = account_id
            regular_by_account = {
                virtual_to_real[virtual_id]: rows
                for virtual_id, rows in regular_by_account.items()
            }
            with connect_batch_import_database(self.database_path) as connection:
                connection.execute(
                    """
                    UPDATE import_batches SET group_id = ?, group_label = ?,
                        proposed_server_name = ?, proposed_account_count = ?
                    WHERE batch_id = ? AND status = 'PREVIEW_READY'
                    """,
                    (group_id, group_name, server_name, len(virtual_to_real), batch_id),
                )
        else:
            if self.account_repository.get_group(group_id) is None:
                raise ValidationError("已有账号更新的目标五开组合已失效")

        account_fact_accounts = {
            int(account_id)
            for account_id, rows in regular_by_account.items()
            if rows and all(_is_account_fact_path(row.get("file_path") or "") for row in rows)
        }
        fact_version_no = (
            self.account_repository.next_account_fact_version_no(group_id)
            if account_fact_accounts else None
        )
        fact_version_label = (
            f"账号属性V{fact_version_no}" if fact_version_no is not None else ""
        )

        for row in included:
            preview_account_id = (
                int(row["matched_account_id"]) if row["matched_account_id"] else None
            )
            account_id = (
                virtual_to_real.get(preview_account_id)
                if preview_account_id is not None and preview_account_id < 0
                else preview_account_id
            )
            account = self.account_repository.get_account(account_id) if account_id else None
            is_history = CONTENT_AI_HISTORY in row["content_types"]
            imported = self.knowledge_repository.import_personal_text(
                title=f"批量导入-{row['file_name']}-片段{row['segment_order']}",
                content=row["raw_segment_text"],
                content_type="历史AI分析方案" if is_history else "账号详情资料",
                source_type="AI历史方案" if is_history else "账号资料",
                source=row["file_path"],
                linked_group_id=group_id,
                linked_account_id=account_id,
                linked_account_label=(
                    f"{account['slot_no']}号·{account['character_name']}" if account else "整个五开"
                ),
                tags="批量智能导入," + ",".join(row["content_types"]),
            )
            personal_ids[int(row["import_segment_id"])] = imported.personal_document_id

        real_to_virtual = {real: virtual for virtual, real in virtual_to_real.items()}
        for account_id, rows in regular_by_account.items():
            conflict_account_id = real_to_virtual.get(account_id, account_id)
            account_conflicts = [
                row for row in preview["conflicts"]
                if int(row["account_id"]) == conflict_account_id
            ]
            sections = self._combined_sections(account_id, rows, account_conflicts)
            if not sections:
                raise ValidationError("确认项目没有可生成快照的结构化账号数据")
            identity: dict[str, Any] = {}
            for row in rows:
                identity = _merge_identity(identity, row["parsed_payload"].get("identity") or {})
            account = self.account_repository.get_account(account_id)
            if account is None:
                raise ValidationError("确认项目对应账号不存在")
            identity["account_type"] = str(account["account_type"])
            sections.setdefault("identity", {})["account_type"] = str(account["account_type"])
            self._fill_blank_identity_metadata(group_id, account_id, identity)
            source_links = [
                {
                    "import_batch_id": batch_id,
                    "import_segment_id": row["import_segment_id"],
                    "source_file_name": row["file_name"],
                    "source_file_path": row["file_path"],
                    "source_file_type": row["file_type"],
                    "source_file_hash": row["file_hash"],
                    "parsed_content_types": ",".join(row["content_types"]),
                }
                for row in rows
            ]
            latest = self.account_repository.get_latest_snapshot(account_id)
            same_as_latest = bool(latest) and all(
                canonical_json(latest.get(section)) == canonical_json(value)
                for section, value in sections.items()
            )
            is_account_fact = account_id in account_fact_accounts
            if same_as_latest:
                snapshot_id = int(latest["snapshot_id"])
                self.account_repository.add_snapshot_source_links(snapshot_id, source_links)
                source_merged_accounts.add(account_id)
            else:
                result = self.account_repository.save_sections_snapshot(
                    account_id,
                    sections,
                    snapshot_note=(
                        f"批量智能导入批次#{batch_id}；用户确认；来源文件："
                        + "、".join(dict.fromkeys(row["file_name"] for row in rows))
                    ),
                    source_links=source_links,
                    source_type="ACCOUNT_FACT" if is_account_fact else "IMPORT",
                    source_priority=100 if is_account_fact else 70,
                    confirmation_status="CONFIRMED",
                    fact_version_no=fact_version_no if is_account_fact else None,
                    fact_version_label=fact_version_label if is_account_fact else "",
                    import_batch_key=(
                        f"batch_import:{batch_id}" if is_account_fact else ""
                    ),
                )
                snapshot_id = int(result["snapshot_id"])
                created_snapshot_ids.add(snapshot_id)
            snapshots[account_id] = snapshot_id
            identity_section = sections.get("identity") or {}
            if identity_section.get("team_duty"):
                current_account = self.account_repository.get_account(int(account_id)) or {}
                self.account_repository.upsert_account(
                    int(current_account["group_id"]),
                    int(current_account["slot_no"]),
                    {
                        **current_account,
                        "team_duty": identity_section.get("team_duty"),
                    },
                )
            for object_type, object_key, object_payload in _analysis_objects(
                sections, str(account_id)
            ):
                self.content_analysis_repository.analyze(
                    scope="账号导入资料",
                    object_type=object_type,
                    object_key=object_key,
                    payload=object_payload,
                    raw_content=sections,
                    source_reference=f"snapshot_id:{snapshot_id}",
                    source_file_name="、".join(dict.fromkeys(row["file_name"] for row in rows)),
                    source_file_path="；".join(dict.fromkeys(row["file_path"] for row in rows)),
                    source_time=str((latest or {}).get("created_at") or ""),
                    snapshot_id=snapshot_id,
                    batch_reference=f"snapshot:{snapshot_id}",
                    is_confirmed=True,
                )

        with connect_batch_import_database(self.database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            for row in preview["segments"]:
                segment_id = int(row["import_segment_id"])
                if row["decision"] == "SKIP":
                    action = "SKIPPED"
                    snapshot_id = personal_id = account_id = None
                    sections = ""
                elif CONTENT_AI_HISTORY in row["content_types"]:
                    action = "REFERENCE_IMPORTED"
                    snapshot_id = None
                    personal_id = personal_ids[segment_id]
                    preview_account_id = row["matched_account_id"]
                    account_id = (
                        virtual_to_real.get(int(preview_account_id))
                        if preview_account_id is not None and int(preview_account_id) < 0
                        else preview_account_id
                    )
                    sections = CONTENT_AI_HISTORY
                else:
                    preview_account_id = int(row["matched_account_id"])
                    account_id = virtual_to_real.get(preview_account_id, preview_account_id)
                    action = (
                        "REFERENCE_IMPORTED"
                        if account_id in source_merged_accounts
                        else "SNAPSHOT_CREATED"
                    )
                    snapshot_id = snapshots[account_id]
                    personal_id = personal_ids[segment_id]
                    sections = ",".join(
                        key for key in row["parsed_payload"]
                        if key in {"identity", "character", "equipment", "pets", "pet_equipment", "cultivation", "resources"}
                        and row["parsed_payload"].get(key)
                    )
                connection.execute(
                    """
                    INSERT INTO import_confirmations(
                        batch_id, import_segment_id, account_id, snapshot_id,
                        personal_document_id, action, confirmed_sections,
                        confirmation_note
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        batch_id, segment_id, account_id, snapshot_id, personal_id,
                        action, sections, row["decision_note"],
                    ),
                )
            status = "PARTIAL" if int(preview["batch"]["failed_file_count"]) else "CONFIRMED"
            connection.execute(
                """
                UPDATE import_batches SET status = ?,
                    confirmed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                    confirmed_by = ?, confirmation_note = ?
                WHERE batch_id = ?
                """,
                (status, confirmed_by.strip(), confirmation_note.strip(), batch_id),
            )
            connection.commit()
        return BatchConfirmationResult(
            batch_id=batch_id,
            status=status,
            group_id=group_id,
            account_ids=tuple(sorted(regular_by_account)),
            snapshot_ids=tuple(sorted(created_snapshot_ids)),
            personal_document_ids=tuple(sorted(set(personal_ids.values()))),
            skipped_segments=len(skipped),
        )

    def confirm_final_import(
        self,
        batch_id: int,
        *,
        expected_account_count: int,
        expected_price_count: int,
        expected_ai_plan_count: int,
        confirmed_by: str = "本机用户",
        proposed_group_name: str = "",
        proposed_server_name: str = "",
    ) -> FinalImportResult:
        """Execute the exact plan that was shown on the final confirmation page."""
        final = self.get_final_confirmation_preview(batch_id)
        actual = (
            int(final["account_count"]),
            int(final["price_count"]),
            int(final["historical_ai_plan_count"]),
        )
        expected = (
            int(expected_account_count),
            int(expected_price_count),
            int(expected_ai_plan_count),
        )
        if actual != expected:
            raise ValidationError(
                "最终摘要已变化，请重新查看后再确认："
                f"当前为账号{actual[0]}、价格{actual[1]}、AI方案{actual[2]}"
            )
        if not final["confirmation_allowed"]:
            raise ValidationError("最终导入门禁未通过：" + "；".join(final["blocking_reasons"]))
        if self.analysis_repository is None and expected_price_count:
            raise ValidationError("历史价格写入服务未连接")

        server_name = str(
            proposed_server_name or final["server_name"] or "未识别服务器"
        )
        if expected_price_count:
            validated_count = self.analysis_repository.validate_historical_price_records(
                final["prices"], server_name=server_name
            )
            if validated_count != expected_price_count:
                raise ValidationError("历史价格预检数量与最终确认摘要不一致")

        confirmation = self.confirm_batch(
            batch_id,
            confirmed_by=confirmed_by,
            confirmation_note=(
                f"最终摘要确认：账号{expected[0]}、历史价格{expected[1]}、"
                f"AI历史方案{expected[2]}；未运行AI分析"
            ),
            proposed_group_name=proposed_group_name,
            proposed_server_name=proposed_server_name,
        )
        price_ids: tuple[int, ...] = ()
        if expected_price_count:
            price_ids = self.analysis_repository.add_historical_price_records(
                final["prices"],
                server_name=server_name,
            )
            if len(price_ids) != expected_price_count:
                raise RuntimeError("历史价格写入数量与最终确认摘要不一致")
        return FinalImportResult(
            confirmation=confirmation,
            price_record_ids=price_ids,
            historical_ai_plan_count=expected_ai_plan_count,
        )

    def database_counts(self) -> dict[str, int]:
        with connect_batch_import_database(self.database_path) as connection:
            return {
                table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in (
                    "import_batches", "import_files", "import_segments",
                    "import_conflicts", "import_confirmations"
                )
            }
