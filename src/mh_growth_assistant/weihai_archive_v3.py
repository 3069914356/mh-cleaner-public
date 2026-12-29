from __future__ import annotations

"""威海卫完整资料归档与账号事实恢复 V3。

该模块只做两件事：

* 将用户指定目录中的原始文件按哈希归档，并复用个人知识库完成去重、索引；
* 从六账号汇编恢复六个当前事实快照，其中桌面三份最新实机属性拥有字段级最高优先级。

成长方案、价格、仓库和历史迁移资料永远不会进入账号事实快照。事实恢复也明确
跳过资产生命周期同步，避免补充属性时改变稳定 asset_id 或生成虚假的替换事件。
"""

import copy
import hashlib
import json
import re
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from docx import Document
from docx.document import Document as DocumentObject
from docx.table import Table
from docx.text.paragraph import Paragraph

from .account_diagnostics import diagnose_account
from .batch_import import (
    _parse_character,
    _parse_cultivation,
    _parse_equipment,
    _parse_identity,
    _parse_pet_equipment,
    _parse_pets,
    _parse_resources,
)
from .knowledge_repository import KnowledgeRepository
from .repository import GrowthRepository


ARCHIVE_CATEGORIES = (
    "ACCOUNT_SOURCE_DATA",
    "ACCOUNT_FACT_REFERENCE",
    "GAME_RULE_REFERENCE",
    "GROWTH_PLAN_REFERENCE",
    "MARKET_REFERENCE",
    "ASSET_REFERENCE",
    "MIGRATION_REFERENCE",
    "ARCHIVE_DOCUMENT",
)

_CHARACTER_FIELDS = {
    "气血": "hp",
    "魔法": "mp",
    "伤害": "damage",
    "法伤": "spell_damage",
    "法术伤害": "spell_damage",
    "防御": "defense",
    "速度": "speed",
    "法防": "spell_defense",
    "法术防御": "spell_defense",
    "力量": "strength",
    "魔力": "magic",
    "体质": "constitution",
    "耐力": "endurance",
    "敏捷": "agility",
}

_EQUIPMENT_SLOTS = {
    "头部": "头盔/发钗",
    "头盔": "头盔/发钗",
    "发钗": "头盔/发钗",
    "项链": "项链",
    "武器": "武器",
    "衣服": "衣服",
    "腰带": "腰带",
    "鞋子": "鞋子",
    "鞋": "鞋子",
    "耳饰": "耳饰",
    "佩饰": "佩饰",
    "配饰": "佩饰",
    "戒指": "戒指",
    "手镯": "手镯",
}

_EQUIPMENT_NUMERIC = (
    ("spell_defense_stat", "法术防御"),
    ("bonus_spell_damage_stat", "法术伤害"),
    ("bonus_fixed_damage_stat", "固定伤害"),
    ("damage_stat", "伤害"),
    ("defense_stat", "防御"),
    ("hp_stat", "气血"),
    ("mp_stat", "魔法"),
    ("spirit_stat", "灵力"),
    ("speed_stat", "速度"),
    ("hit", "命中"),
    ("strength_stat", "力量"),
    ("magic_stat", "魔力"),
    ("constitution_stat", "体质"),
    ("endurance_stat", "耐力"),
    ("agility_stat", "敏捷"),
)

_PET_NUMERIC = (
    ("attack_qualification", "攻击资质"),
    ("defense_qualification", "防御资质"),
    ("health_qualification", "体力资质"),
    ("mana_qualification", "法力资质"),
    ("speed_qualification", "速度资质"),
    ("attack_stat", "攻击"),
    ("defense_stat", "防御"),
    ("hp_stat", "气血"),
    ("mp_stat", "魔法"),
    ("spell_damage_stat", "法伤"),
    ("speed_stat", "速度"),
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _present(value: Any) -> bool:
    return value not in (None, "", [], {})


def _first_number(value: Any, *, floating: bool = False) -> int | float | None:
    match = re.search(r"-?\d+(?:\.\d+)?", str(value or ""))
    if not match:
        return None
    return float(match.group(0)) if floating else int(float(match.group(0)))


def _cell_text(cell) -> str:
    return "\n".join(
        part.strip() for part in (paragraph.text for paragraph in cell.paragraphs) if part.strip()
    ).strip()


def _table_rows(table: Table) -> list[list[str]]:
    return [[_cell_text(cell) for cell in row.cells] for row in table.rows]


def _iter_blocks(document: DocumentObject) -> Iterable[Paragraph | Table]:
    body = document.element.body
    paragraph_by_element = {paragraph._p: paragraph for paragraph in document.paragraphs}
    table_by_element = {table._tbl: table for table in document.tables}
    for child in body.iterchildren():
        if child in paragraph_by_element:
            yield paragraph_by_element[child]
        elif child in table_by_element:
            yield table_by_element[child]


def _section_name(text: str) -> str:
    value = re.sub(r"^[一二三四五六七八九十百0-9、.．\s]+", "", str(text or "")).strip()
    return value


def _pairs(rows: Sequence[Sequence[str]]) -> list[tuple[str, str]]:
    if len(rows) < 2:
        return []
    header = [str(value).strip() for value in rows[0]]
    output: list[tuple[str, str]] = []
    if header and sum(value in {"属性", "数值", "技能", "等级"} for value in header) >= 2:
        for row in rows[1:]:
            for index in range(0, len(row) - 1, 2):
                label, value = str(row[index]).strip(), str(row[index + 1]).strip()
                if label and value:
                    output.append((label, value))
        return output
    for row in rows[1:]:
        for label, value in zip(header, row):
            label, value = str(label).strip(), str(value).strip()
            if label and value:
                output.append((label, value))
    return output


def _parse_equipment_row(header: Sequence[str], row: Sequence[str]) -> dict[str, Any] | None:
    values = {str(key).strip(): str(value).strip() for key, value in zip(header, row)}
    raw_slot = values.get("部位", "")
    if not raw_slot or raw_slot == "背包":
        return None
    slot = _EQUIPMENT_SLOTS.get(raw_slot, raw_slot)
    if slot not in set(_EQUIPMENT_SLOTS.values()):
        return None
    item: dict[str, Any] = {
        "slot": slot,
        "item_name": values.get("名称", ""),
        "equipped_state": "CURRENT",
    }
    level = _first_number(values.get("等级"))
    if level is not None:
        item["item_level"] = int(level)
    combined_parts = [
        values.get("属性", ""), values.get("属性 / 特效 / 符石组合", ""),
        values.get("属性词条", ""), values.get("特技/特效", ""),
        values.get("符石/宝石", ""), values.get("耐久", ""),
    ]
    combined = "；".join(part for part in combined_parts if part and part not in {"—", "-"})
    item["primary_stats"] = combined
    numeric_text = combined.split("符石：", 1)[0]
    for field, label in _EQUIPMENT_NUMERIC:
        match = re.search(rf"(?<![\u4e00-\u9fff]){re.escape(label)}\s*[+:：]?\s*(-?\d+)", numeric_text)
        if match:
            item[field] = int(match.group(1))
    rune_damage = re.search(r"符石：[^；]*伤害\s*[+:：]?\s*(-?\d+(?:\.\d+)?)", combined)
    if rune_damage:
        item["bonus_damage_stat"] = float(rune_damage.group(1))
    special = values.get("特技/特效", "")
    quoted = re.findall(r"[「『“\"]([^」』”\"]+)[」』”\"]", combined)
    special_tokens = [token for token in quoted if token not in {"行云流水", "天雷地火", "万丈霞光", "飞檐走壁", "心灵手巧"}]
    if special and special not in {"—", "-"}:
        special_tokens.insert(0, special)
    for known in ("永不磨损", "易修理", "回魂咒", "慈航普渡", "愤怒", "专注"):
        if known in combined:
            special_tokens.append(known)
    if special_tokens:
        item["special_effects"] = "、".join(dict.fromkeys(special_tokens))
    set_match = re.search(r"套装\s*[:：]?\s*([^；，,]+)", combined)
    if set_match:
        item["set_effect"] = set_match.group(1).strip()
    if any(token in combined for token in ("宝石", "舍利子", "玛瑙", "星辉石", "符石", "孔")):
        item["gem_summary"] = combined
    for gem in ("舍利子", "红玛瑙", "太阳石", "月亮石", "黑宝石", "光芒石", "星辉石"):
        if gem in combined:
            item["gem_type"] = gem
            around = re.search(rf"{re.escape(gem)}\s*(\d+)\s*级|(?:镶嵌|锻造)?\s*(\d+)\s*(?:级|锻)?\s*{re.escape(gem)}", combined)
            if around:
                item["gem_level"] = int(next(group for group in around.groups() if group))
            break
    socket = re.search(r"(\d+)\s*孔", combined)
    if socket:
        item["rune_socket_count"] = int(socket.group(1))
    for combination in ("行云流水", "天雷地火", "万丈霞光", "飞檐走壁", "心灵手巧"):
        if combination in combined:
            item["rune_combination"] = combination
            break
    repair_tokens = [token for token in re.split(r"[；，,]", combined) if "耐久" in token or "修理" in token]
    if repair_tokens:
        item["repair_summary"] = "；".join(repair_tokens)
    return item


def parse_latest_account_docx(path: Path) -> dict[str, Any]:
    """Parse one user-confirmed current-account DOCX without model inference."""

    source = Path(path).resolve()
    document = Document(str(source))
    tables: list[tuple[str, list[list[str]]]] = []
    section = ""
    for block in _iter_blocks(document):
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if text:
                section = _section_name(text)
        else:
            tables.append((section, _table_rows(block)))

    identity: dict[str, Any] = {}
    character: dict[str, Any] = {}
    cultivation: dict[str, Any] = {}
    equipment: list[dict[str, Any]] = []
    pet_equipment: list[dict[str, Any]] = []
    pets: list[dict[str, Any]] = []
    skills: dict[str, int] = {}
    backpack_items: list[dict[str, Any]] = []
    pets_explicit = False
    pet_equipment_explicit = False
    current_pet: dict[str, Any] | None = None

    for section_name, rows in tables:
        if not rows:
            continue
        header = [str(value).strip() for value in rows[0]]
        section_text = str(section_name)
        if "基本信息" in section_text and any(value in header for value in ("角色名", "账号ID")):
            for label, value in _pairs(rows):
                if label == "角色名":
                    identity["source_character_name"] = value
                elif label == "门派":
                    identity["sect"] = value
                elif label == "等级":
                    character["level"] = _first_number(value)
                elif label == "账号ID":
                    identity["account_name"] = value
            continue
        if "人物属性" in section_text:
            extras: list[str] = []
            for label, value in _pairs(rows):
                field = _CHARACTER_FIELDS.get(label)
                number = _first_number(value)
                if field and number is not None:
                    character[field] = number
                elif label not in {"属性", "数值"} and value:
                    extras.append(f"{label}:{value}")
            if extras:
                character["other_attributes"] = "；".join(extras)
            continue
        if "师门技能" in section_text or "生活/剧情技能" in section_text or section_text in {"生活技能", "剧情技能"}:
            for label, value in _pairs(rows):
                number = _first_number(value)
                if number is not None and label not in {"技能", "等级", "生活技能", "剧情技能"}:
                    skills[label] = int(number)
            continue
        if "修炼" in section_text:
            pairs = _pairs(rows)
            is_pet = (
                "召唤兽" in section_text
                or any("召唤兽" in label for label in header)
                or "召唤兽" in "".join(header)
            )
            mapping = {
                "攻击修炼": "attack_cultivation", "攻击": "attack_cultivation",
                "防御修炼": "defense_cultivation", "防御": "defense_cultivation",
                "法术修炼": "spell_cultivation", "法术": "spell_cultivation",
                "抗法修炼": "resistance_cultivation", "抗法": "resistance_cultivation",
            }
            pet_mapping = {
                "攻击控制力": "pet_attack_cultivation", "攻击": "pet_attack_cultivation",
                "防御控制力": "pet_defense_cultivation", "防御": "pet_defense_cultivation",
                "法术控制力": "pet_spell_cultivation", "法术": "pet_spell_cultivation",
                "抗法控制力": "pet_resistance_cultivation", "抗法": "pet_resistance_cultivation",
            }
            for label, value in pairs:
                field = (pet_mapping if is_pet else mapping).get(label)
                number = _first_number(value)
                if field and number is not None:
                    cultivation[field] = int(number)
            continue
        if ("装备" in section_text or "灵饰" in section_text) and "宠物装备" not in section_text:
            if "部位" in header:
                for row in rows[1:]:
                    values = {str(key).strip(): str(value).strip() for key, value in zip(header, row)}
                    if values.get("部位") == "背包":
                        backpack_items.append(values)
                        continue
                    item = _parse_equipment_row(header, row)
                    if item:
                        equipment.append(item)
            continue
        if "召唤兽" in section_text and "坐骑" not in section_text:
            pets_explicit = True
            if any(value == "召唤兽" for value in header) and any("无" in cell for row in rows[1:] for cell in row):
                pets = []
                pet_equipment_explicit = True
                pet_equipment = []
                continue
            if "名称" in header and "等级" in header and "参战等级" in header:
                for row in rows[1:]:
                    values = {str(key).strip(): str(value).strip() for key, value in zip(header, row)}
                    name = values.get("名称", "")
                    if not name or name == "无":
                        continue
                    pet = {"pet_name": name, "pet_level": _first_number(values.get("等级"))}
                    if values.get("内丹") and values.get("内丹") != "无":
                        pet["notes"] = f"内丹：{values['内丹']}"
                    pets.append(pet)
                    current_pet = pet
                continue
            if current_pet is not None:
                for label, value in _pairs(rows):
                    if label == "成长":
                        growth = _first_number(value, floating=True)
                        if growth is not None:
                            current_pet["growth"] = growth
                    for field, known_label in _PET_NUMERIC:
                        if label == known_label:
                            number = _first_number(value)
                            if number is not None:
                                current_pet[field] = int(number)
            continue
        if "宠物装备" in section_text:
            pet_equipment_explicit = True
            if "名称" in header and "等级" in header:
                for row in rows[1:]:
                    values = {str(key).strip(): str(value).strip() for key, value in zip(header, row)}
                    name = values.get("名称", "")
                    if not name or name == "无":
                        continue
                    item: dict[str, Any] = {
                        "equipment_type": "宠物装备",
                        "item_name": name,
                        "item_level": _first_number(values.get("等级")),
                        "primary_stats": values.get("属性", ""),
                        "equipped_state": "CURRENT",
                    }
                    pet_equipment.append(item)

    if skills:
        character["skill_levels_json"] = json.dumps(skills, ensure_ascii=False, sort_keys=True)
        cultivation["school_skill_summary"] = "、".join(f"{key}{value}" for key, value in skills.items())
    return {
        "source": {
            "path": str(source), "file_name": source.name,
            "file_type": "DOCX", "sha256": sha256_file(source),
            "modified_time": datetime.fromtimestamp(source.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
        },
        "identity": identity,
        "character": {key: value for key, value in character.items() if _present(value)},
        "cultivation": {key: value for key, value in cultivation.items() if _present(value)},
        "equipment": equipment,
        "pets": pets,
        "pet_equipment": pet_equipment,
        "explicit_sections": {
            "equipment": bool(equipment) or any("装备" in name for name, _ in tables),
            "pets": pets_explicit,
            "pet_equipment": pet_equipment_explicit,
        },
        "backpack_items": backpack_items,
    }


def _split_backup_accounts(path: Path) -> dict[int, dict[str, Any]]:
    raw = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    body = raw.split("【Markdown正文】", 1)[-1]
    matches = list(re.finditer(r"(?m)^#\s*号([1-6])(?:[·\s])", body))
    result: dict[int, dict[str, Any]] = {}
    for index, match in enumerate(matches):
        slot = int(match.group(1))
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        text = body[match.start():end].strip()
        lines = text.splitlines()
        result[slot] = {
            "identity": _parse_identity(text),
            "character": _parse_character(text),
            "equipment": _parse_equipment(lines),
            "pets": _parse_pets(lines),
            "pet_equipment": _parse_pet_equipment(lines),
            "cultivation": _parse_cultivation(text),
            "resources": _parse_resources(text),
            "raw_text": text,
        }
    return result


def _merge_mapping(current: Mapping[str, Any], incoming: Mapping[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(dict(current or {}))
    for key, value in incoming.items():
        if _present(value):
            merged[key] = copy.deepcopy(value)
    return merged


def _normalized_name(value: str) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", str(value or "")).casefold()


def _match_latest_account(
    parsed: Mapping[str, Any], accounts: Sequence[Mapping[str, Any]], snapshots: Mapping[int, Mapping[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any]]:
    source_name = str((parsed.get("identity") or {}).get("source_character_name") or "")
    source_key = _normalized_name(source_name)
    source_sect = str((parsed.get("identity") or {}).get("sect") or "")
    source_level = (parsed.get("character") or {}).get("level")
    ranked: list[tuple[int, dict[str, Any], list[str]]] = []
    for account in accounts:
        current_name = str(account.get("character_name") or "")
        current_key = _normalized_name(current_name)
        score = 0
        evidence: list[str] = []
        if source_key and source_key == current_key:
            score += 120
            evidence.append("角色名完全一致")
        elif source_key and (source_key in current_key or current_key in source_key):
            score += 80
            evidence.append("角色名主体一致")
        elif len(source_key) >= 2 and len(current_key) >= 2 and source_key[-2:] == current_key[-2:]:
            score += 25
            evidence.append("角色名末尾特征一致")
        snapshot = snapshots[int(account["account_id"])]
        current_identity = snapshot.get("identity") or {}
        current_character = snapshot.get("character") or {}
        if source_sect and source_sect == str(current_identity.get("sect") or account.get("sect") or ""):
            score += 20
            evidence.append("门派一致")
        if source_level is not None and int(source_level) == int(current_character.get("level") or -1):
            score += 20
            evidence.append("等级一致")
        ranked.append((score, dict(account), evidence))
    ranked.sort(key=lambda item: (-item[0], int(item[1].get("slot_no") or 0)))
    if not ranked or ranked[0][0] < 50 or (len(ranked) > 1 and ranked[0][0] == ranked[1][0]):
        raise ValueError(f"最新账号文档无法唯一匹配正式账号：{source_name}")
    score, account, evidence = ranked[0]
    return account, {
        "source_character_name": source_name,
        "matched_character_name": account.get("character_name"),
        "slot_no": account.get("slot_no"),
        "score": score,
        "evidence": evidence,
    }


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, Mapping):
        output: dict[str, Any] = {}
        for key, item in value.items():
            output.update(_flatten(item, f"{prefix}.{key}" if prefix else str(key)))
        return output
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        output: dict[str, Any] = {}
        for index, item in enumerate(value):
            label = str(index)
            if isinstance(item, Mapping):
                label = str(item.get("slot") or item.get("pet_name") or item.get("item_name") or index)
            output.update(_flatten(item, f"{prefix}[{label}]"))
        if not value:
            output[prefix] = []
        return output
    return {prefix: value}


def _changes(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[dict[str, Any]]:
    left, right = _flatten(before), _flatten(after)
    rows: list[dict[str, Any]] = []
    for key in sorted(set(left) | set(right)):
        if left.get(key) != right.get(key):
            rows.append({"field": key, "before": left.get(key), "after": right.get(key)})
    return rows


def _archive_categories(path: Path, *, latest: bool = False) -> tuple[str, ...]:
    name = path.name
    categories: list[str] = ["ARCHIVE_DOCUMENT"]
    if latest or name in {"威海卫账号属性全量汇编.md", "06_全量数据汇编.md"}:
        categories[:0] = ["ACCOUNT_SOURCE_DATA", "ACCOUNT_FACT_REFERENCE"]
    elif name.startswith("00_"):
        categories.insert(0, "ACCOUNT_SOURCE_DATA")
    elif name.startswith("01_") or "方案" in name or "循环变现" in name:
        categories.insert(0, "GROWTH_PLAN_REFERENCE")
    elif name.startswith("02_") or "物价" in name:
        categories.insert(0, "MARKET_REFERENCE")
    elif name.startswith("03_") or "属性大全" in name:
        categories.insert(0, "GAME_RULE_REFERENCE")
    elif name.startswith("04_") or "仓库资产" in name:
        categories.insert(0, "ASSET_REFERENCE")
    elif name.startswith("05_") or "原始素材" in path.parts or name == "scan_result.json":
        categories.insert(0, "MIGRATION_REFERENCE")
    return tuple(dict.fromkeys(categories))


def _personal_types(categories: Sequence[str]) -> tuple[str, str]:
    if "ACCOUNT_SOURCE_DATA" in categories or "ACCOUNT_FACT_REFERENCE" in categories:
        return "账号详情资料", "账号资料"
    if "GROWTH_PLAN_REFERENCE" in categories:
        return "历史AI分析方案", "AI历史方案"
    if "GAME_RULE_REFERENCE" in categories:
        return "用户个人备注", "玩家攻略"
    return "用户个人备注", "用户笔记"


@dataclass(frozen=True, slots=True)
class WeihaiArchiveV3Preview:
    group_id: int
    backup_dir: str
    latest_dir: str
    generated_at: str
    documents: tuple[dict[str, Any], ...]
    accounts: tuple[dict[str, Any], ...]
    latest_matches: tuple[dict[str, Any], ...]
    batch_key: str

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["documents"] = list(self.documents)
        payload["accounts"] = list(self.accounts)
        payload["latest_matches"] = list(self.latest_matches)
        return payload


class WeihaiArchiveV3Service:
    def __init__(
        self,
        account_repository: GrowthRepository,
        knowledge_repository: KnowledgeRepository,
        archive_root: Path,
    ) -> None:
        self.accounts = account_repository
        self.knowledge = knowledge_repository
        self.archive_root = Path(archive_root).resolve()

    def preview(self, *, backup_dir: Path, latest_dir: Path, group_id: int) -> WeihaiArchiveV3Preview:
        backup_root = Path(backup_dir).resolve()
        latest_root = Path(latest_dir).resolve()
        if not backup_root.is_dir():
            raise ValueError(f"备份目录不存在：{backup_root}")
        if not latest_root.is_dir():
            raise ValueError(f"最新三账号目录不存在：{latest_root}")
        backup_compilation = backup_root / "威海卫账号属性全量汇编.md"
        if not backup_compilation.is_file():
            raise ValueError("备份目录缺少威海卫账号属性全量汇编.md")
        account_rows = [dict(row) for row in self.accounts.list_accounts(int(group_id))]
        if len(account_rows) != 6:
            raise ValueError(f"正式威海卫组应有6个账号，当前为{len(account_rows)}个")
        snapshots = {
            int(row["account_id"]): dict(self.accounts.get_latest_snapshot(int(row["account_id"])) or {})
            for row in account_rows
        }
        backup_accounts = _split_backup_accounts(backup_compilation)
        if set(backup_accounts) != {1, 2, 3, 4, 5, 6}:
            raise ValueError(f"备份汇编账号不完整：{sorted(backup_accounts)}")

        latest_by_slot: dict[int, dict[str, Any]] = {}
        latest_matches: list[dict[str, Any]] = []
        for path in sorted(latest_root.glob("*.docx")):
            parsed = parse_latest_account_docx(path)
            matched, evidence = _match_latest_account(parsed, account_rows, snapshots)
            slot = int(matched["slot_no"])
            if slot in latest_by_slot:
                raise ValueError(f"最新资料重复匹配{slot}号")
            parsed["matched_account"] = matched
            latest_by_slot[slot] = parsed
            latest_matches.append({**evidence, "source_file": path.name, "source_hash": parsed["source"]["sha256"]})
        if len(latest_by_slot) != 3:
            raise ValueError(f"最新账号资料应为3份，当前成功匹配{len(latest_by_slot)}份")

        compilation_source = {
            "path": str(backup_compilation), "file_name": backup_compilation.name,
            "file_type": "MD", "sha256": sha256_file(backup_compilation),
        }
        account_previews: list[dict[str, Any]] = []
        for account in sorted(account_rows, key=lambda row: int(row["slot_no"])):
            slot = int(account["slot_no"])
            current = snapshots[int(account["account_id"])]
            backup_payload = backup_accounts[slot]
            incoming_identity = dict(backup_payload.get("identity") or {})
            incoming_character = dict(backup_payload.get("character") or {})
            incoming_cultivation = dict(backup_payload.get("cultivation") or {})
            incoming_resources = dict(backup_payload.get("resources") or {})
            incoming_equipment = list(backup_payload.get("equipment") or [])
            incoming_pets = list(backup_payload.get("pets") or [])
            incoming_pet_equipment = list(backup_payload.get("pet_equipment") or [])
            source_links = [compilation_source]
            precedence = "BACKUP_CONFIRMED"

            latest = latest_by_slot.get(slot)
            if latest is not None:
                precedence = "LATEST_DESKTOP_CONFIRMED"
                source_links.append(dict(latest["source"]))
                incoming_identity.update({
                    key: value for key, value in (latest.get("identity") or {}).items()
                    if key != "source_character_name" and _present(value)
                })
                incoming_character.update(latest.get("character") or {})
                incoming_cultivation.update(latest.get("cultivation") or {})
                explicit = latest.get("explicit_sections") or {}
                if explicit.get("equipment"):
                    incoming_equipment = list(latest.get("equipment") or [])
                if explicit.get("pets"):
                    incoming_pets = list(latest.get("pets") or [])
                if explicit.get("pet_equipment"):
                    incoming_pet_equipment = list(latest.get("pet_equipment") or [])

            incoming_identity["character_name"] = account["character_name"]
            incoming_identity["slot_no"] = slot
            incoming_identity["sect"] = incoming_identity.get("sect") or account.get("sect")
            incoming_identity["role_position"] = account.get("role_position")
            incoming_identity["account_type"] = (
                "辅助账号" if slot == 5 else str((current.get("identity") or {}).get("account_type") or "参战账号")
            )
            sections = {
                "identity": _merge_mapping(current.get("identity") or {}, incoming_identity),
                "character": _merge_mapping(current.get("character") or {}, incoming_character),
                "equipment": incoming_equipment if incoming_equipment or latest is not None else list(current.get("equipment") or []),
                "pets": incoming_pets if incoming_pets or latest is not None else list(current.get("pets") or []),
                "pet_equipment": incoming_pet_equipment if incoming_pet_equipment or latest is not None else list(current.get("pet_equipment") or []),
                "cultivation": _merge_mapping(current.get("cultivation") or {}, incoming_cultivation),
                "resources": _merge_mapping(current.get("resources") or {}, incoming_resources),
            }
            before = {key: current.get(key) or ([] if key in {"equipment", "pets", "pet_equipment"} else {}) for key in sections}
            account_previews.append({
                "slot_no": slot,
                "account_id": int(account["account_id"]),
                "character_name": account["character_name"],
                "before_snapshot_id": current.get("snapshot_id"),
                "precedence": precedence,
                "sections": sections,
                "changes": _changes(before, sections),
                "source_links": source_links,
                "latest_backpack_reference_count": len((latest or {}).get("backpack_items") or []),
            })

        documents: list[dict[str, Any]] = []
        for root, label, latest_flag in ((backup_root, "BACKUP", False), (latest_root, "LATEST_ACCOUNT", True)):
            for path in sorted((item for item in root.rglob("*") if item.is_file()), key=lambda item: str(item).casefold()):
                categories = _archive_categories(path, latest=latest_flag)
                content_type, source_type = _personal_types(categories)
                linked = None
                if latest_flag:
                    parsed = next(
                        (item for item in latest_by_slot.values() if Path(item["source"]["path"]) == path.resolve()), None
                    )
                    if parsed:
                        linked = parsed["matched_account"]
                documents.append({
                    "source_set": label,
                    "path": str(path.resolve()),
                    "relative_path": str(path.relative_to(root)),
                    "file_name": path.name,
                    "file_type": path.suffix.lstrip(".").upper(),
                    "size_bytes": path.stat().st_size,
                    "modified_time": datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
                    "sha256": sha256_file(path),
                    "categories": list(categories),
                    "content_type": content_type,
                    "source_type": source_type,
                    "linked_group_id": int(group_id),
                    "linked_account_id": int(linked["account_id"]) if linked else None,
                    "linked_account_label": (
                        f"{linked['slot_no']}号 {linked['character_name']}" if linked else "威海卫六账号"
                    ),
                })
        material = json.dumps(
            [(row["path"], row["sha256"]) for row in documents],
            ensure_ascii=False, sort_keys=True,
        ).encode("utf-8")
        batch_key = "WEIHAI_ARCHIVE_V3-" + hashlib.sha256(material).hexdigest()[:16].upper()
        return WeihaiArchiveV3Preview(
            group_id=int(group_id), backup_dir=str(backup_root), latest_dir=str(latest_root),
            generated_at=_now(), documents=tuple(documents), accounts=tuple(account_previews),
            latest_matches=tuple(latest_matches), batch_key=batch_key,
        )

    def apply(self, preview: WeihaiArchiveV3Preview | Mapping[str, Any]) -> dict[str, Any]:
        payload = preview.as_dict() if isinstance(preview, WeihaiArchiveV3Preview) else dict(preview)
        self.archive_root.mkdir(parents=True, exist_ok=True)
        archive_results: list[dict[str, Any]] = []
        for row in payload.get("documents") or []:
            source = Path(row["path"]).resolve()
            if sha256_file(source) != str(row["sha256"]):
                raise RuntimeError(f"来源文件在预览后发生变化：{source}")
            target = self.archive_root / str(row["source_set"]) / str(row["sha256"])[:12].upper() / source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copy2(source, target)
            if sha256_file(target) != str(row["sha256"]):
                raise RuntimeError(f"归档副本哈希校验失败：{target}")
            tags = "、".join((*row["categories"], "威海卫完整资料归档V3"))
            first = self.knowledge.import_personal_file(
                source, content_type=row["content_type"], source_type=row["source_type"],
                source=f"威海卫完整资料归档V3：{row['source_set']}",
                linked_group_id=row.get("linked_group_id"), linked_account_id=row.get("linked_account_id"),
                linked_account_label=row.get("linked_account_label") or "", tags=tags,
            )
            archived = self.knowledge.import_personal_file(
                target, content_type=row["content_type"], source_type=row["source_type"],
                source=f"威海卫完整资料归档V3归档副本：{row['source_set']}",
                linked_group_id=row.get("linked_group_id"), linked_account_id=row.get("linked_account_id"),
                linked_account_label=row.get("linked_account_label") or "", tags=tags,
            )
            archive_results.append({
                "source_file": str(source), "archived_file": str(target), "sha256": row["sha256"],
                "categories": row["categories"], "primary_status": first.status,
                "archive_source_status": archived.status, "personal_document_id": first.personal_document_id,
            })

        fact_version = self.accounts.next_account_fact_version_no(int(payload["group_id"]))
        imported_accounts: list[dict[str, Any]] = []
        for row in payload.get("accounts") or []:
            source_links = [
                {
                    "source_file_name": source["file_name"],
                    "source_file_path": source["path"],
                    "source_file_type": source["file_type"],
                    "source_file_hash": source["sha256"],
                    "parsed_content_types": "identity,character,equipment,pets,pet_equipment,cultivation,resources",
                }
                for source in row.get("source_links") or []
            ]
            saved = self.accounts.save_sections_snapshot(
                int(row["account_id"]), dict(row["sections"]),
                snapshot_note=(
                    f"威海卫完整资料归档与账号事实恢复V3；来源优先级={row['precedence']}；"
                    f"明确变化{len(row.get('changes') or [])}项"
                ),
                source_links=source_links, source_type="ACCOUNT_FACT", source_priority=100,
                confirmation_status="CONFIRMED", fact_version_no=fact_version,
                fact_version_label="威海卫账号事实恢复V3", import_batch_key=str(payload["batch_key"]),
                preserve_asset_lifecycle=True,
            )
            latest = self.accounts.get_latest_snapshot(int(row["account_id"])) or {}
            account = self.accounts.get_account(int(row["account_id"])) or {}
            imported_accounts.append({
                "slot_no": row["slot_no"], "account_id": row["account_id"],
                "character_name": row["character_name"], "before_snapshot_id": row["before_snapshot_id"],
                "after_snapshot_id": saved["snapshot_id"], "precedence": row["precedence"],
                "change_count": len(row.get("changes") or []), "changes": row.get("changes") or [],
                "source_files": [source["file_name"] for source in row.get("source_links") or []],
                "asset_sync": saved.get("v1_architecture") or {},
                "diagnostic": diagnose_account(account, latest),
            })
        manifest = {
            "batch_key": payload["batch_key"], "generated_at": _now(),
            "documents": archive_results, "accounts": imported_accounts,
        }
        manifest_path = self.archive_root / f"manifest_{payload['batch_key']}.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "batch_key": payload["batch_key"], "fact_version_no": fact_version,
            "document_count": len(archive_results), "archive_results": archive_results,
            "account_count": len(imported_accounts), "accounts": imported_accounts,
            "manifest_path": str(manifest_path),
        }
