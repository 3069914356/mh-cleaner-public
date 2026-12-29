from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from docx import Document

from .game_rule_database import connect_game_rule_database, initialize_game_rule_database


LEVELS = (60, 70, 80, 90, 100, 110, 120)
PRODUCTION_LABELS = {
    "普通": "NORMAL",
    "普通打造": "NORMAL",
    "强化": "ENHANCED",
    "强化打造": "ENHANCED",
    "玲珑宝图": "TREASURE_MAP",
}
ATTRIBUTE_ALIASES = {
    "命中": "命中",
    "伤害": "伤害",
    "防御": "防御",
    "魔法": "魔法",
    "灵力": "灵力",
    "气血": "气血",
    "敏捷": "敏捷",
    "速度": "速度",
    "法伤": "法术伤害",
    "法术伤害": "法术伤害",
    "法防": "法术防御",
    "法术防御": "法术防御",
    "封印": "封印命中等级",
    "封印命中": "封印命中等级",
    "封印命中等级": "封印命中等级",
    "抗封": "抵抗封印等级",
    "抵抗封印": "抵抗封印等级",
    "抵抗封印等级": "抵抗封印等级",
}
CANDIDATE_ATTRIBUTE_KEYS = {
    "hit": "命中", "hit_stat": "命中", "命中": "命中",
    "damage": "伤害", "damage_stat": "伤害", "伤害": "伤害",
    "defense": "防御", "defense_stat": "防御", "防御": "防御",
    "mp": "魔法", "mp_stat": "魔法", "魔法": "魔法",
    "spirit": "灵力", "spirit_stat": "灵力", "灵力": "灵力",
    "hp": "气血", "hp_stat": "气血", "气血": "气血",
    "agility": "敏捷", "agility_stat": "敏捷", "敏捷": "敏捷",
    "speed": "速度", "speed_stat": "速度", "速度": "速度",
    "spell_damage": "法术伤害", "spell_damage_stat": "法术伤害", "法伤": "法术伤害",
    "spell_defense": "法术防御", "spell_defense_stat": "法术防御", "法防": "法术防御",
    "seal": "封印命中等级", "封印": "封印命中等级",
    "resist_seal": "抵抗封印等级", "抗封": "抵抗封印等级",
}
SPIRIT_ATTRIBUTES = {
    "戒指": ("伤害", "防御"),
    "耳饰": ("法术伤害", "法术防御"),
    "佩饰": ("速度",),
    "手镯": ("封印命中等级", "抵抗封印等级"),
}
PART_ALIASES = {
    "武器": "武器", "头盔": "头部", "发钗": "头部", "头部": "头部",
    "项链": "项链", "铠甲": "衣服", "男衣": "衣服", "女衣": "衣服", "衣服": "衣服",
    "腰带": "腰带", "鞋子": "鞋子", "灵饰": "灵饰",
    "戒指": "戒指", "耳饰": "耳饰", "佩饰": "佩饰", "手镯": "手镯",
}


@dataclass(frozen=True)
class ParsedAttribute:
    production_method: str
    attribute_name: str
    minimum_value: float
    maximum_value: float
    source_text: str


@dataclass(frozen=True)
class ParsedEquipmentItem:
    item_name: str
    equipment_level: int
    item_kind: str
    equipment_type: str
    equipment_part: str
    weapon_type: str
    gender_rule: str
    growth_rule: str
    additional_attribute_rule: str
    special_notes: str
    source_position: str
    attributes: tuple[ParsedAttribute, ...]


@dataclass(frozen=True)
class ParsedRule:
    rule_key: str
    rule_category: str
    rule_text: str
    source_position: str


def _split_names(value: str) -> list[str]:
    return [
        part.strip()
        for part in re.split(r"[、,，/]", str(value or ""))
        if part.strip()
    ]


def _normalize_attr(value: str) -> str:
    text = re.sub(r"[^\u4e00-\u9fff]", "", str(value or ""))
    return ATTRIBUTE_ALIASES.get(text, text)


def _range_pairs(payload: str, defaults: Sequence[str]) -> list[tuple[str, float, float]]:
    text = str(payload or "").strip()
    rows: list[tuple[str, float, float]] = []
    labelled = re.findall(
        r"(命中|伤害|防御|魔法|灵力|气血|敏捷|速度|法术伤害|法伤|法术防御|法防|"
        r"封印命中等级|封印命中|封印|抵抗封印等级|抵抗封印|抗封)\s*"
        r"(\d+(?:\.\d+)?)\s*[-—~～]\s*(\d+(?:\.\d+)?)",
        text,
    )
    for label, low, high in labelled:
        rows.append((_normalize_attr(label), float(low), float(high)))
    if rows:
        return rows
    generic = re.search(r"(\d+(?:\.\d+)?)\s*[-—~～]\s*(\d+(?:\.\d+)?)", text)
    if generic:
        for label in defaults:
            rows.append((_normalize_attr(label), float(generic.group(1)), float(generic.group(2))))
    return rows


def _equipment_range_lines(lines: Sequence[tuple[int, str]]) -> tuple[ParsedAttribute, ...]:
    rows: list[ParsedAttribute] = []
    for _index, text in lines:
        match = re.match(r"(普通打造|强化打造|普通|强化)\s*[：:]\s*(.+)$", text)
        if not match:
            continue
        method = PRODUCTION_LABELS[match.group(1)]
        for label, low, high in _range_pairs(match.group(2), ()):
            rows.append(ParsedAttribute(method, label, low, high, text))
    return tuple(rows)


def _spirit_range_line(part: str, text: str) -> tuple[ParsedAttribute, ...]:
    body = text.split("｜", 1)[1] if "｜" in text else ""
    rows: list[ParsedAttribute] = []
    for segment in re.split(r"[；;]", body):
        segment = segment.strip()
        if not segment:
            continue
        method = "TREASURE_MAP"
        payload = segment
        match = re.match(r"(普通|强化)\s*[：:]\s*(.+)$", segment)
        if match:
            method = PRODUCTION_LABELS[match.group(1)]
            payload = match.group(2)
        for label, low, high in _range_pairs(payload, SPIRIT_ATTRIBUTES[part]):
            rows.append(ParsedAttribute(method, label, low, high, text))
    return tuple(rows)


def _rule(category: str, text: str, index: int) -> ParsedRule:
    key = hashlib.sha256(f"{category}|{text}".encode("utf-8")).hexdigest()[:24]
    return ParsedRule(key, category, text, f"paragraph:{index}")


def parse_equipment_knowledge_docx(path: Path) -> dict[str, Any]:
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"装备资料不存在：{source}")
    document = Document(source)
    paragraphs = [(index, row.text.strip()) for index, row in enumerate(document.paragraphs)]
    paragraphs = [(index, text) for index, text in paragraphs if text]

    items: list[ParsedEquipmentItem] = []
    rules: list[ParsedRule] = []
    level_positions = [
        (position, int(match.group(1)), text)
        for position, (_index, text) in enumerate(paragraphs)
        if (match := re.match(r"^(60|70|80|90|100|110|120)级", text))
    ]
    # The document contains two complete level sequences: equipment, then spirit accessories.
    if len(level_positions) < 14:
        raise ValueError("文档没有同时包含60-120级装备和灵饰的完整七档数据")
    equipment_levels = level_positions[:7]
    spirit_levels = level_positions[7:14]
    if tuple(level for _pos, level, _text in equipment_levels) != LEVELS:
        raise ValueError("装备等级顺序不完整，必须包含60/70/80/90/100/110/120")
    if tuple(level for _pos, level, _text in spirit_levels) != LEVELS:
        raise ValueError("灵饰等级顺序不完整，必须包含60/70/80/90/100/110/120")

    additional_rule = next(
        (text for _idx, text in paragraphs if text.startswith("3. 附加属性")),
        "附加属性规则未记录",
    )
    growth_rule = "同部位、同打造方式随等级提高；每一级的已审核理论区间以属性表为准。"

    equipment_end = spirit_levels[0][0]
    heading_pattern = re.compile(r"^(头盔(?:\(男\))?/发钗(?:\(女\))?|头盔/发钗|项链|"
                                 r"铠甲(?:\(男\))?/女衣|铠甲/女衣|腰带|鞋子)\s*[：:]")
    for level_index, (start, level, level_title) in enumerate(equipment_levels):
        end = equipment_levels[level_index + 1][0] if level_index + 1 < 7 else equipment_end
        block = paragraphs[start + 1:end]
        level_notes = level_title if "（" in level_title else ""
        weapon_marker = next((pos for pos, (_idx, text) in enumerate(block) if text == "武器"), None)
        if weapon_marker is None or weapon_marker + 3 >= len(block):
            raise ValueError(f"{level}级武器区块缺失")
        catalog_index, catalog_text = block[weapon_marker + 1]
        weapon_attrs = _equipment_range_lines(block[weapon_marker + 2:weapon_marker + 4])
        for group in re.split(r"[；;]", catalog_text.lstrip("- ")):
            if "：" not in group and ":" not in group:
                continue
            weapon_type, names_text = re.split(r"[：:]", group, maxsplit=1)
            weapon_type = weapon_type.strip()
            for name in _split_names(names_text):
                items.append(
                    ParsedEquipmentItem(
                        name, level, "EQUIPMENT", "武器", "武器", weapon_type,
                        "ANY", growth_rule, additional_rule, level_notes,
                        f"paragraph:{catalog_index}", weapon_attrs,
                    )
                )

        headers = [pos for pos, (_idx, text) in enumerate(block) if heading_pattern.match(text)]
        for header_no, header_pos in enumerate(headers):
            source_index, header = block[header_pos]
            next_pos = headers[header_no + 1] if header_no + 1 < len(headers) else len(block)
            attrs = _equipment_range_lines(block[header_pos + 1:next_pos])
            label, names_text = re.split(r"[：:]", header, maxsplit=1)
            label = label.strip()
            names = _split_names(names_text)
            typed_names: list[tuple[str, str, str]] = []
            if label.startswith("头盔"):
                if len(names) != 2:
                    raise ValueError(f"{level}级头盔/发钗名称数量异常")
                typed_names = [("头盔", names[0], "MALE"), ("发钗", names[1], "FEMALE")]
            elif label.startswith("铠甲"):
                if len(names) != 2:
                    raise ValueError(f"{level}级铠甲/女衣名称数量异常")
                typed_names = [("铠甲", names[0], "MALE"), ("女衣", names[1], "FEMALE")]
            else:
                equipment_type = label
                typed_names = [(equipment_type, name, "ANY") for name in names]
            for equipment_type, name, gender in typed_names:
                part = PART_ALIASES.get(equipment_type, equipment_type)
                items.append(
                    ParsedEquipmentItem(
                        name, level, "EQUIPMENT", equipment_type, part, "", gender,
                        growth_rule, additional_rule, level_notes, f"paragraph:{source_index}", attrs,
                    )
                )

    spirit_end = len(paragraphs)
    for level_index, (start, level, level_title) in enumerate(spirit_levels):
        end = spirit_levels[level_index + 1][0] if level_index + 1 < 7 else spirit_end
        block = paragraphs[start + 1:end]
        for source_index, text in block:
            match = re.match(r"^-\s*(戒指|耳饰|佩饰|手镯)\s*[：:]\s*([^｜]+)", text)
            if not match:
                continue
            part, name = match.group(1), match.group(2).strip()
            attrs = _spirit_range_line(part, text)
            if not attrs:
                raise ValueError(f"{level}级{name}没有可识别主属性范围")
            items.append(
                ParsedEquipmentItem(
                    name, level, "SPIRIT_ACCESSORY", part, part, "", "ANY",
                    growth_rule,
                    "灵饰绿字最多3条随机；专用可突破上限；强化打造只提升主属性。",
                    level_title if "（" in level_title else "",
                    f"paragraph:{source_index}", attrs,
                )
            )

    rule_predicates: tuple[tuple[str, Any], ...] = (
        ("BUILD", lambda text: "普通打造" in text or "强化打造" in text),
        ("DROP", lambda text: "系统掉落" in text),
        ("ADDITIONAL", lambda text: "附加属性" in text or "绿字" in text),
        ("FORMULA", lambda text: "总伤=" in text),
        ("PART", lambda text: text.startswith("5. 头盔") or "主属性【" in text or "主属性固定【" in text),
        ("BASELINE", lambda text: "国标定义" in text or "环装只看" in text),
        ("EXCLUSIVE", lambda text: "专用装备" in text or "专用可以突破" in text),
        ("SMELTING", lambda text: "熔炼可以" in text),
        ("SPIRIT", lambda text: "灵饰4部位" in text or "玲珑宝图" in text or "星辉石最高" in text),
    )
    seen_rules: set[str] = set()
    for index, text in paragraphs:
        for category, predicate in rule_predicates:
            if predicate(text):
                row = _rule(category, text, index)
                if row.rule_key not in seen_rules:
                    rules.append(row)
                    seen_rules.add(row.rule_key)
                break

    if not items or any(not item.attributes for item in items):
        raise ValueError("装备文档解析不完整：存在无属性区间的条目")
    levels = sorted({item.equipment_level for item in items})
    if levels != list(LEVELS):
        raise ValueError(f"装备等级覆盖异常：{levels}")
    return {
        "source_file": str(source),
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "source_title": str(document.paragraphs[0].text or source.stem).lstrip("# ").strip(),
        "items": items,
        "rules": rules,
        "levels": levels,
        "paragraph_count": len(document.paragraphs),
    }


class EquipmentKnowledgeRepository:
    def __init__(self, database_path: Path):
        self.database_path = initialize_game_rule_database(Path(database_path))

    @staticmethod
    def _metadata(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    def import_reviewed_docx(self, path: Path) -> dict[str, Any]:
        parsed = parse_equipment_knowledge_docx(path)
        with connect_game_rule_database(self.database_path) as connection:
            existing = connection.execute(
                "SELECT * FROM equipment_knowledge_imports WHERE source_sha256=?",
                (parsed["source_sha256"],),
            ).fetchone()
            if existing is not None:
                result = dict(existing)
                result.update({"already_imported": True, "inserted": False})
                return result
            cursor = connection.execute(
                """
                INSERT INTO equipment_knowledge_imports(
                    source_file, source_sha256, source_title, review_status,
                    level_min, level_max, metadata_json
                ) VALUES(?, ?, ?, 'CONFIRMED', ?, ?, ?)
                """,
                (
                    parsed["source_file"], parsed["source_sha256"], parsed["source_title"],
                    min(parsed["levels"]), max(parsed["levels"]),
                    self._metadata({
                        "review_basis": "用户明确声明已人工审核装备名称、等级和属性",
                        "paragraph_count": parsed["paragraph_count"],
                        "levels": parsed["levels"],
                        "fact_scope": "装备基础知识；不属于账号事实",
                    }),
                ),
            )
            import_id = int(cursor.lastrowid)
            attribute_count = 0
            for item in parsed["items"]:
                item_cursor = connection.execute(
                    """
                    INSERT INTO equipment_knowledge_items(
                        equipment_import_id, item_name, equipment_level, item_kind,
                        equipment_type, equipment_part, weapon_type, gender_rule,
                        growth_rule, additional_attribute_rule, special_notes,
                        rule_status, source_position
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'CONFIRMED', ?)
                    """,
                    (
                        import_id, item.item_name, item.equipment_level, item.item_kind,
                        item.equipment_type, item.equipment_part, item.weapon_type,
                        item.gender_rule, item.growth_rule, item.additional_attribute_rule,
                        item.special_notes, item.source_position,
                    ),
                )
                item_id = int(item_cursor.lastrowid)
                for attribute in item.attributes:
                    connection.execute(
                        """
                        INSERT INTO equipment_knowledge_attributes(
                            equipment_knowledge_id, production_method, attribute_name,
                            minimum_value, maximum_value, unit, is_primary, source_text
                        ) VALUES(?, ?, ?, ?, ?, '点', 1, ?)
                        """,
                        (
                            item_id, attribute.production_method, attribute.attribute_name,
                            attribute.minimum_value, attribute.maximum_value, attribute.source_text,
                        ),
                    )
                    attribute_count += 1
            for rule in parsed["rules"]:
                connection.execute(
                    """
                    INSERT INTO equipment_knowledge_rules(
                        equipment_import_id, rule_key, rule_category, rule_text,
                        rule_status, source_position
                    ) VALUES(?, ?, ?, ?, 'CONFIRMED', ?)
                    """,
                    (import_id, rule.rule_key, rule.rule_category, rule.rule_text, rule.source_position),
                )
            connection.execute(
                """
                UPDATE equipment_knowledge_imports
                SET item_count=?, attribute_count=?, rule_count=?
                WHERE equipment_import_id=?
                """,
                (len(parsed["items"]), attribute_count, len(parsed["rules"]), import_id),
            )
            result = dict(connection.execute(
                "SELECT * FROM equipment_knowledge_imports WHERE equipment_import_id=?",
                (import_id,),
            ).fetchone())
            result.update({"already_imported": False, "inserted": True})
            return result

    @staticmethod
    def _hydrate_rows(connection, rows: Iterable[Any]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for raw in rows:
            item = dict(raw)
            item["attributes"] = [
                dict(row) for row in connection.execute(
                    """
                    SELECT equipment_attribute_id, production_method, attribute_name,
                           minimum_value, maximum_value, unit, is_primary, source_text
                    FROM equipment_knowledge_attributes
                    WHERE equipment_knowledge_id=?
                    ORDER BY CASE production_method
                        WHEN 'NORMAL' THEN 0 WHEN 'ENHANCED' THEN 1 ELSE 2 END,
                        attribute_name
                    """,
                    (int(item["equipment_knowledge_id"]),),
                ).fetchall()
            ]
            result.append(item)
        return result

    def query_by_name(self, name: str, *, exact: bool = False, limit: int = 100) -> list[dict[str, Any]]:
        text = str(name or "").strip()
        if not text:
            return []
        with connect_game_rule_database(self.database_path) as connection:
            operator = "=" if exact else "LIKE"
            value = text if exact else f"%{text}%"
            rows = connection.execute(
                f"""
                SELECT i.*, b.source_file, b.source_sha256, b.source_title, b.imported_at
                FROM equipment_knowledge_items i
                JOIN equipment_knowledge_imports b USING(equipment_import_id)
                WHERE i.rule_status='CONFIRMED' AND b.review_status='CONFIRMED'
                  AND i.item_name {operator} ?
                ORDER BY i.equipment_level, i.equipment_type, i.item_name LIMIT ?
                """,
                (value, max(1, int(limit))),
            ).fetchall()
            return self._hydrate_rows(connection, rows)

    def query_by_level(self, level: int, *, limit: int = 500) -> list[dict[str, Any]]:
        with connect_game_rule_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT i.*, b.source_file, b.source_sha256, b.source_title, b.imported_at
                FROM equipment_knowledge_items i
                JOIN equipment_knowledge_imports b USING(equipment_import_id)
                WHERE i.rule_status='CONFIRMED' AND b.review_status='CONFIRMED'
                  AND i.equipment_level=?
                ORDER BY i.item_kind, i.equipment_part, i.weapon_type, i.item_name LIMIT ?
                """,
                (int(level), max(1, int(limit))),
            ).fetchall()
            return self._hydrate_rows(connection, rows)

    def query_by_part(
        self, part: str, *, level: int | None = None, limit: int = 500
    ) -> list[dict[str, Any]]:
        raw = str(part or "").strip()
        normalized = PART_ALIASES.get(raw, raw)
        with connect_game_rule_database(self.database_path) as connection:
            clauses = [
                "i.rule_status='CONFIRMED'", "b.review_status='CONFIRMED'",
                "(i.equipment_part=? OR i.equipment_type=?)",
            ]
            params: list[Any] = [normalized, raw]
            if level is not None:
                clauses.append("i.equipment_level=?")
                params.append(int(level))
            params.append(max(1, int(limit)))
            rows = connection.execute(
                f"""
                SELECT i.*, b.source_file, b.source_sha256, b.source_title, b.imported_at
                FROM equipment_knowledge_items i
                JOIN equipment_knowledge_imports b USING(equipment_import_id)
                WHERE {' AND '.join(clauses)}
                ORDER BY i.equipment_level, i.equipment_type, i.item_name LIMIT ?
                """,
                params,
            ).fetchall()
            return self._hydrate_rows(connection, rows)

    def query_by_attribute_range(
        self,
        attribute_name: str,
        *,
        value: float | None = None,
        minimum_value: float | None = None,
        maximum_value: float | None = None,
        level: int | None = None,
        part: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        attr = _normalize_attr(attribute_name)
        clauses = [
            "i.rule_status='CONFIRMED'", "b.review_status='CONFIRMED'",
            "a.attribute_name=?",
        ]
        params: list[Any] = [attr]
        if value is not None:
            clauses.extend(("a.minimum_value<=?", "a.maximum_value>=?"))
            params.extend((float(value), float(value)))
        if minimum_value is not None:
            clauses.append("a.maximum_value>=?")
            params.append(float(minimum_value))
        if maximum_value is not None:
            clauses.append("a.minimum_value<=?")
            params.append(float(maximum_value))
        if level is not None:
            clauses.append("i.equipment_level=?")
            params.append(int(level))
        if part:
            normalized = PART_ALIASES.get(str(part), str(part))
            clauses.append("(i.equipment_part=? OR i.equipment_type=?)")
            params.extend((normalized, str(part)))
        params.append(max(1, int(limit)))
        with connect_game_rule_database(self.database_path) as connection:
            rows = connection.execute(
                f"""
                SELECT DISTINCT i.*, b.source_file, b.source_sha256, b.source_title, b.imported_at
                FROM equipment_knowledge_attributes a
                JOIN equipment_knowledge_items i USING(equipment_knowledge_id)
                JOIN equipment_knowledge_imports b USING(equipment_import_id)
                WHERE {' AND '.join(clauses)}
                ORDER BY i.equipment_level, i.equipment_part, i.item_name LIMIT ?
                """,
                params,
            ).fetchall()
            return self._hydrate_rows(connection, rows)

    def list_imports(self) -> list[dict[str, Any]]:
        with connect_game_rule_database(self.database_path) as connection:
            return [
                dict(row) for row in connection.execute(
                    "SELECT * FROM equipment_knowledge_imports ORDER BY equipment_import_id"
                ).fetchall()
            ]

    def list_rules(self) -> list[dict[str, Any]]:
        with connect_game_rule_database(self.database_path) as connection:
            return [
                dict(row) for row in connection.execute(
                    """
                    SELECT r.*, b.source_title, b.source_sha256
                    FROM equipment_knowledge_rules r
                    JOIN equipment_knowledge_imports b USING(equipment_import_id)
                    WHERE r.rule_status='CONFIRMED' AND b.review_status='CONFIRMED'
                    ORDER BY r.equipment_rule_knowledge_id
                    """
                ).fetchall()
            ]


class EquipmentKnowledgeService:
    def __init__(self, database_path: Path, *, game_knowledge_catalog_service=None):
        self.repository = EquipmentKnowledgeRepository(database_path)
        self.game_knowledge_catalog_service = game_knowledge_catalog_service

    def import_reviewed_docx(self, path: Path) -> dict[str, Any]:
        return self.repository.import_reviewed_docx(path)

    def get_by_name(self, name: str) -> list[dict[str, Any]]:
        return self.repository.query_by_name(name)

    def get_by_level(self, level: int) -> list[dict[str, Any]]:
        return self.repository.query_by_level(level)

    def get_by_part(self, part: str, *, level: int | None = None) -> list[dict[str, Any]]:
        return self.repository.query_by_part(part, level=level)

    def find_by_attribute_range(self, attribute_name: str, **kwargs: Any) -> list[dict[str, Any]]:
        return self.repository.query_by_attribute_range(attribute_name, **kwargs)

    @staticmethod
    def _candidate_values(candidate: Mapping[str, Any]) -> dict[str, float]:
        values: dict[str, float] = {}
        for key, label in CANDIDATE_ATTRIBUTE_KEYS.items():
            value = candidate.get(key)
            if value in (None, ""):
                continue
            try:
                values[label] = float(value)
            except (TypeError, ValueError):
                continue
        return values

    @staticmethod
    def _candidate_level(candidate: Mapping[str, Any]) -> int | None:
        value = candidate.get("item_level") or candidate.get("equipment_level") or candidate.get("level")
        try:
            return int(value) if value not in (None, "") else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _method(candidate: Mapping[str, Any]) -> str | None:
        value = str(candidate.get("production_method") or candidate.get("build_method") or "").strip()
        aliases = {"普通": "NORMAL", "普通打造": "NORMAL", "强化": "ENHANCED", "强化打造": "ENHANCED",
                   "玲珑宝图": "TREASURE_MAP", "NORMAL": "NORMAL", "ENHANCED": "ENHANCED",
                   "TREASURE_MAP": "TREASURE_MAP"}
        return aliases.get(value)

    def evaluate(self, candidate: Mapping[str, Any]) -> dict[str, Any]:
        name = str(candidate.get("item_name") or candidate.get("equipment_name") or "").strip()
        level = self._candidate_level(candidate)
        raw_part = str(candidate.get("slot") or candidate.get("equipment_part") or candidate.get("equipment_type") or "").strip()
        rows = self.get_by_name(name) if name else []
        if level is not None:
            rows = [row for row in rows if int(row.get("equipment_level") or 0) == level]
        if not rows and level is not None and raw_part:
            rows = self.get_by_part(raw_part, level=level)
        if not rows and level is not None and raw_part in {"装备", "灵饰"}:
            rows = self.get_by_level(level)
        if not rows:
            return {
                "status": "INSUFFICIENT_BASELINE",
                "conclusion": "当前装备基础属性库没有找到可直接匹配的已确认范围。",
                "missing": [value for value, present in (("装备名称或部位", bool(name or raw_part)), ("装备等级", level is not None)) if not present],
                "source": "EquipmentKnowledgeBase",
            }
        method = self._method(candidate)
        values = self._candidate_values(candidate)
        attributes: dict[tuple[str, str], dict[str, Any]] = {}
        citation_ids: list[int] = []
        for row in rows:
            citation_ids.append(int(row["equipment_knowledge_id"]))
            for attribute in row.get("attributes") or []:
                if method and attribute["production_method"] != method:
                    continue
                key = (str(attribute["production_method"]), str(attribute["attribute_name"]))
                current = attributes.get(key)
                if current is None:
                    attributes[key] = dict(attribute)
                else:
                    current["minimum_value"] = min(float(current["minimum_value"]), float(attribute["minimum_value"]))
                    current["maximum_value"] = max(float(current["maximum_value"]), float(attribute["maximum_value"]))
        comparisons: list[dict[str, Any]] = []
        method_scores: dict[str, list[float]] = {}
        for (production_method, attribute_name), baseline in attributes.items():
            if attribute_name not in values:
                continue
            observed = values[attribute_name]
            low = float(baseline["minimum_value"])
            high = float(baseline["maximum_value"])
            if observed < low:
                level_label, ratio = "低于理论范围", -1.0
            elif observed > high:
                level_label, ratio = "高于原始上限（需核验专用、熔炼或录入）", 2.0
            else:
                ratio = 1.0 if high == low else (observed - low) / (high - low)
                level_label = "极品" if ratio >= 0.85 else ("优秀" if ratio >= 0.60 else "普通")
                method_scores.setdefault(production_method, []).append(ratio)
            comparisons.append({
                "production_method": production_method,
                "attribute_name": attribute_name,
                "observed_value": observed,
                "minimum_value": low,
                "maximum_value": high,
                "position_ratio": ratio,
                "rating": level_label,
            })
        method_ratings: dict[str, str] = {}
        numeric_scores: list[float] = []
        for production_method, scores in method_scores.items():
            average = sum(scores) / len(scores)
            numeric_scores.extend(scores)
            method_ratings[production_method] = "极品" if average >= 0.85 else ("优秀" if average >= 0.60 else "普通")
        status = "EVALUATED" if comparisons else "RANGE_ONLY"
        method_labels = {
            "NORMAL": "普通打造基准",
            "ENHANCED": "强化打造基准",
            "TREASURE_MAP": "玲珑宝图基准",
        }
        conclusion = (
            "；".join(
                f"{method_labels.get(key, key)}：{value}"
                for key, value in method_ratings.items()
            )
            if method_ratings else "已找到理论属性范围；候选装备缺少可对照数字。"
        )
        quality_score = (
            round(max(0.0, min(1.0, sum(numeric_scores) / len(numeric_scores))) * 100, 1)
            if numeric_scores else None
        )
        special_rules: list[dict[str, Any]] = []
        gem_rules: list[dict[str, Any]] = []
        if self.game_knowledge_catalog_service is not None:
            for field, entity_type in (
                ("special_skill", "EQUIPMENT_SPECIAL_SKILL"),
                ("special_technique", "EQUIPMENT_SPECIAL_SKILL"),
                ("special_effect", "EQUIPMENT_SPECIAL_EFFECT"),
            ):
                value = str(candidate.get(field) or "").strip()
                if not value:
                    continue
                for token in re.split(r"[、,，/；;\s]+", value):
                    if not token:
                        continue
                    matches = self.game_knowledge_catalog_service.search(
                        token, limit=3, entity_types=(entity_type,)
                    )
                    special_rules.extend(
                        {
                            "name": row.get("entity_name"),
                            "type": row.get("entity_type"),
                            "effect": row.get("effect_text"),
                            "attributes": row.get("attributes") or {},
                            "source_title": row.get("source_title"),
                            "source_url": row.get("source_url"),
                            "trust_level": row.get("trust_level"),
                        }
                        for row in matches
                        if row.get("entity_name") == token
                    )
            gem_name = str(candidate.get("gem_type") or candidate.get("gem_name") or "").strip()
            if gem_name:
                gem_level = candidate.get("gem_level") or candidate.get("gem_grade")
                for row in self.game_knowledge_catalog_service.search(
                    gem_name, limit=3, entity_types=("GEM",)
                ):
                    if row.get("entity_name") != gem_name:
                        continue
                    gem_rules.append({
                        "name": row.get("entity_name"),
                        "level": gem_level,
                        "per_level_effect": (row.get("attributes") or {}).get("per_level_effect"),
                        "allowed_equipment": (row.get("attributes") or {}).get("allowed_equipment"),
                        "source_title": row.get("source_title"),
                        "source_url": row.get("source_url"),
                        "trust_level": row.get("trust_level"),
                    })
        # Attribute quality alone cannot prove a bargain.  A price conclusion
        # requires an explicit current price and a comparable market reference.
        observed_price = candidate.get("price_wan") or candidate.get("price")
        reference_price = (
            candidate.get("market_median_wan")
            or candidate.get("confirmed_market_price_wan")
            or candidate.get("quick_sale_price_wan")
        )
        bargain: dict[str, Any]
        try:
            observed_number = float(observed_price) if observed_price not in (None, "") else None
            reference_number = float(reference_price) if reference_price not in (None, "") else None
        except (TypeError, ValueError):
            observed_number = reference_number = None
        if observed_number is not None and reference_number and reference_number > 0:
            price_ratio = observed_number / reference_number
            likely = bool(price_ratio <= 0.85 and (quality_score or 0) >= 60)
            bargain = {
                "status": "POSSIBLE_BARGAIN" if likely else "NOT_OBVIOUS_BARGAIN",
                "observed_price_wan": observed_number,
                "reference_price_wan": reference_number,
                "price_ratio": round(price_ratio, 4),
                "conclusion": (
                    "属性达到优秀以上且价格不高于可比样本85%，可列为捡漏候选；成交前仍需核验服务器、耐久和隐藏条件。"
                    if likely else "当前价格与属性组合没有形成明确捡漏证据。"
                ),
            }
        else:
            bargain = {
                "status": "INSUFFICIENT_PRICE_EVIDENCE",
                "conclusion": "已完成属性水平判断；缺少同服近期可比价格，不能直接认定捡漏。",
                "missing": ["候选价格", "同服近期可比成交/摆摊样本"],
            }
        return {
            "status": status,
            "conclusion": conclusion,
            "candidate": dict(candidate),
            "matched_items": [
                {key: row.get(key) for key in (
                    "equipment_knowledge_id", "item_name", "equipment_level", "equipment_type",
                    "equipment_part", "weapon_type", "source_position", "source_title", "source_sha256",
                )}
                for row in rows[:30]
            ],
            "ranges": list(attributes.values()),
            "comparisons": comparisons,
            "method_ratings": method_ratings,
            "attribute_quality_score": quality_score,
            "special_rules": special_rules,
            "gem_rules": gem_rules,
            "special_value_policy": "特技/特效按官方效果解释；实际价值必须结合门派、团队定位、任务场景和价格。",
            "bargain_evaluation": bargain,
            "equipment_knowledge_ids": sorted(set(citation_ids)),
            "source": "EquipmentKnowledgeBase（用户已审核正式资料）",
            "policy": "仅比较明确数字；高于原始上限需核验专用、熔炼或录入，不按名称猜属性。",
        }

    def looks_like_equipment_query(self, question: str) -> bool:
        text = str(question or "")
        if not any(token in text for token in ("装备", "武器", "头盔", "发钗", "项链", "铠甲", "女衣", "腰带", "鞋子", "灵饰", "戒指", "耳饰", "佩饰", "手镯")):
            return False
        if any(token in text for token in ("属性", "范围", "国标", "上限", "下限", "最高", "最低", "多少", "查询", "是什么")):
            return True
        return any(self.get_by_name(token) for token in re.findall(r"[\u4e00-\u9fff·]{2,12}", text))

    def answer_query(self, question: str) -> dict[str, Any] | None:
        if not self.looks_like_equipment_query(question):
            return None
        text = str(question or "")
        level_match = re.search(r"(?<!\d)(60|70|80|90|100|110|120)\s*级", text)
        level = int(level_match.group(1)) if level_match else None
        matches: list[dict[str, Any]] = []
        # Prefer exact names found inside the question.
        with connect_game_rule_database(self.repository.database_path) as connection:
            names = [
                str(row["item_name"]) for row in connection.execute(
                    "SELECT DISTINCT item_name FROM equipment_knowledge_items WHERE rule_status='CONFIRMED'"
                ).fetchall()
                if str(row["item_name"]) in text
            ]
        for name in names:
            matches.extend(self.get_by_name(name))
        if not matches and level is not None:
            part = next((token for token in PART_ALIASES if token in text), "")
            matches = self.get_by_part(part, level=level) if part else self.get_by_level(level)
        if not matches:
            return None
        # Collapse identical ranges so a 100-level weapon query remains concise.
        range_groups: dict[tuple[str, str, float, float], set[str]] = {}
        for item in matches:
            for attr in item.get("attributes") or []:
                key = (
                    str(attr["production_method"]), str(attr["attribute_name"]),
                    float(attr["minimum_value"]), float(attr["maximum_value"]),
                )
                range_groups.setdefault(key, set()).add(str(item["equipment_type"]))
        method_labels = {"NORMAL": "普通打造", "ENHANCED": "强化打造", "TREASURE_MAP": "玲珑宝图"}
        lines = [
            f"{method_labels.get(method, method)}｜{attribute}：{low:g}-{high:g}｜适用：{'、'.join(sorted(types))}"
            for (method, attribute, low, high), types in sorted(range_groups.items())
        ]
        ids = sorted({int(item["equipment_knowledge_id"]) for item in matches})
        source = matches[0]
        response = (
            "【结论】\n" + "\n".join(lines[:40]) + "\n\n"
            "【依据】\n【已知事实】\n"
            f"来源：{source.get('source_title')}（用户已审核正式资料）\n\n"
            "【分析】\n以上范围来自用户已人工审核的60-120级装备资料，按等级、部位、打造方式和属性字段查询；没有读取账号快照。\n\n"
            "【风险】\n专用装备和熔炼后属性可超过原始范围；系统掉落下限可能更低，超界数据应单独核验。\n\n"
            "【建议】\n购买判断时再同时比较候选装备明确数字、当前装备、可用角色、价格样本和现金流。\n\n"
            "【计算依据】\n武器总伤规则：伤害+命中÷3；仅在伤害和命中均已记录时计算。\n\n"
            "【计算结果】\n本次只查询理论范围，未提供候选装备数字时不计算。"
        )
        return {"response": response, "matches": matches, "equipment_knowledge_ids": ids}
