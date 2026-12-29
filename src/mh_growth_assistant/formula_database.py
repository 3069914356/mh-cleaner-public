from __future__ import annotations

import ast
import hashlib
import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .database import ManagedConnection
from .knowledge_database import connect_knowledge_database


FORMULA_DATABASE = "梦幻账号成长投资助手_公式库.sqlite3"
FORMULA_SCHEMA_VERSION = 3
FORMULA_CATEGORIES = (
    "人物属性公式", "装备属性公式", "武器伤害公式", "宝石提升公式", "符石组合公式",
    "灵饰公式", "召唤兽公式", "修炼公式", "法宝公式", "战斗伤害相关公式",
    "修炼成本公式", "人物属性换算公式", "装备比较公式", "召唤兽计算公式",
    "宝石成本公式", "投资回报公式", "资产估值公式",
)
REVIEW_STATUSES = {"CONFIRMED", "REJECTED", "CONFLICTED", "DEPRECATED"}

_AUTO_TRUSTED_SOURCE_TYPES = {
    "SYSTEM_ARITHMETIC",
    "USER_DIRECTIVE",
    "USER_CONFIRMED_LOCAL_REFERENCE",
    "OFFICIAL",
    "官方资料",
    "官方数据表",
    "本地结构化资料",
    "本地攻略",
    "CROSS_VERIFIED_PUBLIC_REFERENCE",
}


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS formula_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS formulas (
    formula_id INTEGER PRIMARY KEY AUTOINCREMENT,
    formula_key TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL,
    formula_name TEXT NOT NULL,
    expression TEXT NOT NULL DEFAULT '',
    variables_json TEXT NOT NULL DEFAULT '{}',
    applicability_json TEXT NOT NULL DEFAULT '{}',
    result_unit TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL,
    source_reference TEXT NOT NULL,
    source_excerpt TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    review_status TEXT NOT NULL DEFAULT 'REJECTED',
    review_note TEXT NOT NULL DEFAULT '',
    formula_version INTEGER NOT NULL DEFAULT 1 CHECK (formula_version >= 1),
    parameter_schema_json TEXT NOT NULL DEFAULT '{}',
    effective_from TEXT NOT NULL DEFAULT '',
    effective_to TEXT NOT NULL DEFAULT '',
    supersedes_formula_id INTEGER REFERENCES formulas(formula_id),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    approved_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    reviewed_at TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_formula_status_category
    ON formulas(review_status, category, formula_name);

CREATE TABLE IF NOT EXISTS formula_calculation_records (
    calculation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    formula_id INTEGER NOT NULL REFERENCES formulas(formula_id),
    input_json TEXT NOT NULL,
    result_value REAL,
    result_text TEXT NOT NULL,
    source_question TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
"""


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _loads(value: str, default: Any) -> Any:
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def connect_formula_database(database_path: Path) -> sqlite3.Connection:
    path = Path(database_path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10, factory=ManagedConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=5000")
    connection.execute("PRAGMA journal_mode=WAL")
    return connection


def initialize_formula_database(database_path: Path) -> Path:
    path = Path(database_path).resolve()
    with connect_formula_database(path) as connection:
        connection.executescript(SCHEMA_SQL)
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(formulas)").fetchall()
        }
        additions = (
            ("formula_version", "INTEGER NOT NULL DEFAULT 1"),
            ("parameter_schema_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("effective_from", "TEXT NOT NULL DEFAULT ''"),
            ("effective_to", "TEXT NOT NULL DEFAULT ''"),
            ("supersedes_formula_id", "INTEGER"),
            ("is_active", "INTEGER NOT NULL DEFAULT 1"),
            ("approved_by", "TEXT NOT NULL DEFAULT ''"),
        )
        for column_name, definition in additions:
            if column_name not in columns:
                connection.execute(f"ALTER TABLE formulas ADD COLUMN {column_name} {definition}")
        connection.execute(
            "INSERT OR REPLACE INTO formula_meta(key, value) VALUES ('schema_version', ?)",
            (str(FORMULA_SCHEMA_VERSION),),
        )
    return path


class SafeFormulaEvaluator:
    _binary = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b,
        ast.FloorDiv: lambda a, b: a // b,
        ast.Mod: lambda a, b: a % b,
        ast.Pow: lambda a, b: a ** b,
    }
    _unary = {ast.UAdd: lambda a: a, ast.USub: lambda a: -a}
    _functions = {"min": min, "max": max, "round": round, "abs": abs}

    @classmethod
    def evaluate(cls, expression: str, variables: Mapping[str, float]) -> float:
        tree = ast.parse(str(expression), mode="eval")

        def visit(node: ast.AST) -> float:
            if isinstance(node, ast.Expression):
                return visit(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return float(node.value)
            if isinstance(node, ast.Name):
                if node.id not in variables:
                    raise ValueError(f"缺少公式变量：{node.id}")
                return float(variables[node.id])
            if isinstance(node, ast.BinOp) and type(node.op) in cls._binary:
                return float(cls._binary[type(node.op)](visit(node.left), visit(node.right)))
            if isinstance(node, ast.UnaryOp) and type(node.op) in cls._unary:
                return float(cls._unary[type(node.op)](visit(node.operand)))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in cls._functions:
                return float(cls._functions[node.func.id](*(visit(arg) for arg in node.args)))
            raise ValueError("公式包含不允许的语法")

        result = visit(tree)
        if not math.isfinite(result):
            raise ValueError("公式计算结果不是有限数字")
        return result


def _category_for_text(text: str) -> str:
    mapping = (
        ("ROI", "投资回报公式"), ("回报", "投资回报公式"), ("估值", "资产估值公式"),
        ("修炼成本", "修炼成本公式"), ("宝石成本", "宝石成本公式"),
        ("装备比较", "装备比较公式"),
        ("召唤兽", "召唤兽公式"), ("宝宝", "召唤兽公式"), ("武器", "武器伤害公式"),
        ("宝石", "宝石提升公式"), ("符石", "符石组合公式"), ("灵饰", "灵饰公式"),
        ("修炼", "修炼公式"), ("法宝", "法宝公式"), ("战斗", "战斗伤害相关公式"),
        ("装备", "装备属性公式"),
    )
    return next((category for token, category in mapping if token in text), "人物属性公式")


def _formula_lines(content: str) -> list[str]:
    result = []
    for line in str(content or "").splitlines():
        value = line.strip(" |-\t")
        if len(value) < 6 or len(value) > 500:
            continue
        if "公式" in value or re.search(r"[\u4e00-\u9fffA-Za-z_]+\s*[=＝]\s*[^=＝]+", value):
            result.append(value)
    return list(dict.fromkeys(result))[:30]


def _formula_variable_names(expression: str) -> set[str]:
    """Return referenced names while rejecting unsafe expression syntax."""
    tree = ast.parse(str(expression or ""), mode="eval")
    names: set[str] = set()
    allowed_nodes = (
        ast.Expression, ast.Constant, ast.Name, ast.BinOp, ast.UnaryOp, ast.Call,
        ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
        ast.UAdd, ast.USub, ast.Load,
    )
    for node in ast.walk(tree):
        if not isinstance(node, allowed_nodes):
            raise ValueError("公式包含不允许的语法")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in SafeFormulaEvaluator._functions:
                raise ValueError("公式包含不允许的函数")
        if isinstance(node, ast.Name) and node.id not in SafeFormulaEvaluator._functions:
            names.add(node.id)
    return names


def _automatic_formula_review(
    *, expression: str, variables: Mapping[str, Any] | None,
    source_type: str, source_reference: str,
) -> tuple[str, str]:
    """Automatic review replaces the former manual PENDING_REVIEW queue.

    A formula is executable only when it has a safe expression, declares every
    referenced variable and has a traceable trusted/local source.  Everything
    else is retained for audit as REJECTED instead of waiting for a person.
    """
    expression = str(expression or "").strip()
    if not expression:
        return "REJECTED", "自动审核：只有文字说明，没有可执行表达式"
    try:
        referenced = _formula_variable_names(expression)
    except (SyntaxError, ValueError) as exc:
        return "REJECTED", f"自动审核：表达式不安全或不可执行（{exc}）"
    declared = {str(key) for key in dict(variables or {})}
    missing = sorted(referenced - declared)
    if missing:
        return "REJECTED", "自动审核：缺少变量定义 " + "、".join(missing)
    if not str(source_reference or "").strip():
        return "REJECTED", "自动审核：缺少可追溯来源"
    source = str(source_type or "").strip()
    if source not in _AUTO_TRUSTED_SOURCE_TYPES:
        return "REJECTED", f"自动审核：来源等级不足（{source or '未标明'}）"
    try:
        SafeFormulaEvaluator.evaluate(expression, {name: 1.0 for name in referenced})
    except (TypeError, ValueError, ZeroDivisionError) as exc:
        # A valid formula may have a denominator that becomes zero for the
        # generic probe.  Re-run with non-zero varied values before rejecting.
        try:
            SafeFormulaEvaluator.evaluate(
                expression, {name: float(index + 2) for index, name in enumerate(sorted(referenced))}
            )
        except Exception:
            return "REJECTED", f"自动审核：试算失败（{exc}）"
    return "CONFIRMED", "自动审核通过：表达式、变量、来源与试算均有效"


class FormulaRepository:
    def __init__(self, database_path: Path, knowledge_database_path: Path):
        self.database_path = initialize_formula_database(database_path)
        self.knowledge_database_path = Path(knowledge_database_path).resolve()

    def add_candidate(
        self,
        *,
        category: str,
        formula_name: str,
        expression: str = "",
        variables: Mapping[str, Any] | None = None,
        applicability: Mapping[str, Any] | None = None,
        result_unit: str = "",
        source_type: str,
        source_reference: str,
        source_excerpt: str = "",
        source_url: str = "",
        formula_version: int = 1,
        parameter_schema: Mapping[str, Any] | None = None,
        effective_from: str = "",
        effective_to: str = "",
    ) -> int:
        if category not in FORMULA_CATEGORIES:
            raise ValueError("公式分类不合法")
        key_material = f"{category}|{formula_name}|{expression}|{source_reference}|{source_excerpt}"
        formula_key = hashlib.sha256(key_material.encode("utf-8")).hexdigest()
        automatic_status, automatic_note = _automatic_formula_review(
            expression=expression,
            variables=variables,
            source_type=source_type,
            source_reference=source_reference,
        )
        reviewed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with connect_formula_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO formulas(
                    formula_key, category, formula_name, expression, variables_json,
                    applicability_json, result_unit, source_type, source_reference,
                    source_excerpt, source_url, review_status, review_note,
                    formula_version, parameter_schema_json, effective_from, effective_to,
                    approved_by, reviewed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(formula_key) DO NOTHING
                """,
                (
                    formula_key, category, formula_name.strip(), expression.strip(),
                    _json(dict(variables or {})), _json(dict(applicability or {})),
                    result_unit.strip(), source_type.strip(), source_reference.strip(),
                    source_excerpt.strip(), source_url.strip(), automatic_status,
                    automatic_note, int(formula_version),
                    _json(dict(parameter_schema or variables or {})),
                    str(effective_from or ""), str(effective_to or ""),
                    "AUTO_REVIEW_ENGINE" if automatic_status == "CONFIRMED" else "",
                    reviewed_at,
                ),
            )
            row = connection.execute(
                "SELECT formula_id FROM formulas WHERE formula_key=?", (formula_key,)
            ).fetchone()
        return int(row["formula_id"])

    def collect_local_candidates(self) -> dict[str, int]:
        with connect_knowledge_database(self.knowledge_database_path) as connection:
            rows = [
                dict(row) for row in connection.execute(
                    "SELECT document_id, file_name, content FROM knowledge_documents WHERE is_active=1"
                ).fetchall()
            ]
        added_before = self.count()
        scanned_lines = 0
        for row in rows:
            for line in _formula_lines(row["content"]):
                scanned_lines += 1
                self.add_candidate(
                    category=_category_for_text(line),
                    formula_name=f"{row['file_name']}中的公式候选",
                    source_type="攻略知识库",
                    source_reference=f"document_id:{row['document_id']}",
                    source_excerpt=line,
                )
        return {
            "documents": len(rows),
            "candidate_lines": scanned_lines,
            "confirmed_total": self.count("CONFIRMED"),
            "rejected_total": self.count("REJECTED"),
            "new_candidates": max(0, self.count() - added_before),
            "rule": "公式自动审核；不再产生人工待审核状态",
        }

    def add_web_candidate(self, *, url: str, title: str, excerpt: str) -> int:
        """Store and automatically review a user-specified/public result."""
        return self.add_candidate(
            category=_category_for_text(f"{title} {excerpt}"),
            formula_name=title,
            source_type="网页候选",
            source_reference=url,
            source_excerpt=excerpt,
            source_url=url,
        )

    def add_user_webpage_candidates(
        self, *, url: str, title: str, content_text: str
    ) -> dict[str, Any]:
        """Extract formula candidates from one user-requested webpage.

        This is deliberately not a crawler.  Every extracted line is reviewed
        immediately; plain prose without a safe expression becomes REJECTED
        and therefore cannot enter calculations.
        """
        lines = _formula_lines(content_text)
        candidate_ids = [
            self.add_web_candidate(
                url=url,
                title=f"{title}｜公式候选{index}",
                excerpt=line,
            )
            for index, line in enumerate(lines, start=1)
        ]
        return {
            "status": "AUTO_REVIEWED" if candidate_ids else "NOT_FOUND",
            "url": str(url),
            "title": str(title),
            "candidate_ids": list(dict.fromkeys(candidate_ids)),
            "candidate_count": len(set(candidate_ids)),
            "rule": "用户指定网页公式自动审核；只有通过来源与可执行性校验的公式参与计算",
        }

    def discover_candidates(
        self,
        question: str,
        *,
        public_search: Callable[[str], Sequence[Mapping[str, Any]]] | None = None,
    ) -> dict[str, Any]:
        """Find safe formula knowledge without promoting it to a confirmed rule.

        The desktop application can supply a public-search adapter when the user
        explicitly allows network lookup.  Search results are reviewed
        automatically and never wait in a manual review queue.
        """
        confirmed = self.relevant_confirmed(question, limit=20)
        if confirmed:
            return {
                "status": "CONFIRMED_FOUND",
                "confirmed": confirmed,
                "candidate_ids": [],
                "searched_public": False,
            }
        local_report = self.collect_local_candidates()
        category = _category_for_text(question)
        reviewed = [
            *self.list_formulas(status="CONFIRMED", category=category, limit=50),
            *self.list_formulas(status="REJECTED", category=category, limit=50),
        ]
        candidate_ids = [int(item["formula_id"]) for item in reviewed]
        searched_public = False
        if not reviewed and public_search is not None:
            searched_public = True
            for result in public_search(question) or ():
                url = str(result.get("url") or "").strip()
                title = str(result.get("title") or "公开资料公式候选").strip()
                excerpt = str(result.get("excerpt") or result.get("snippet") or "").strip()
                if not url or not excerpt:
                    continue
                candidate_ids.append(
                    self.add_web_candidate(url=url, title=title, excerpt=excerpt)
                )
        return {
            "status": "AUTO_REVIEWED" if candidate_ids else "NOT_FOUND",
            "confirmed": [],
            "candidate_ids": list(dict.fromkeys(candidate_ids)),
            "searched_public": searched_public,
            "local_scan": local_report,
            "rule": "公式已自动审核；只有CONFIRMED状态可作为正式计算依据",
        }

    def review(self, formula_id: int, *, status: str, note: str = "") -> None:
        if status not in REVIEW_STATUSES:
            raise ValueError("公式审核状态不合法")
        with connect_formula_database(self.database_path) as connection:
            connection.execute(
                "UPDATE formulas SET review_status=?, review_note=?, reviewed_at=?, "
                "approved_by=CASE WHEN ?='CONFIRMED' THEN 'USER_REVIEW' ELSE approved_by END "
                "WHERE formula_id=?",
                (
                    status, note.strip(),
                    datetime.now(timezone.utc).isoformat(timespec="seconds"), status,
                    int(formula_id),
                ),
            )

    def list_formulas(
        self, *, status: str | None = None, category: str = "", query: str = "", limit: int = 100
    ) -> list[dict[str, Any]]:
        conditions = ["1=1"]
        values: list[Any] = []
        if status:
            conditions.append("review_status=?")
            values.append(status)
        if category:
            conditions.append("category=?")
            values.append(category)
        if query.strip():
            conditions.append("(formula_name LIKE ? OR source_excerpt LIKE ?)")
            values.extend((f"%{query.strip()}%", f"%{query.strip()}%"))
        values.append(max(1, min(int(limit), 500)))
        with connect_formula_database(self.database_path) as connection:
            rows = connection.execute(
                f"SELECT * FROM formulas WHERE {' AND '.join(conditions)} ORDER BY formula_id DESC LIMIT ?",
                values,
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["variables"] = _loads(item.pop("variables_json"), {})
            item["applicability"] = _loads(item.pop("applicability_json"), {})
            item["parameter_schema"] = _loads(item.pop("parameter_schema_json", "{}"), {})
            result.append(item)
        return result

    def relevant_confirmed(self, question: str, limit: int = 8) -> list[dict[str, Any]]:
        rows = [item for item in self.list_formulas(status="CONFIRMED", query=question, limit=limit) if item.get("is_active", 1)]
        if rows:
            return rows
        categories = [category for category in FORMULA_CATEGORIES if category[:2] in question]
        result: list[dict[str, Any]] = []
        for category in categories or [_category_for_text(question)]:
            result.extend(
                item for item in self.list_formulas(status="CONFIRMED", category=category, limit=limit)
                if item.get("is_active", 1)
            )
        return result[:limit]

    def register_system_formula(
        self,
        *,
        category: str,
        formula_name: str,
        expression: str,
        variables: Mapping[str, Any],
        result_unit: str = "",
        formula_version: int = 1,
    ) -> int:
        """Register deterministic arithmetic owned by the application.

        This method is intentionally limited to generic arithmetic.  Game
        mechanics discovered in guides or on the web still enter through
        ``add_candidate`` and must pass the automatic source/expression review
        before they can become executable.
        """
        if category not in {"投资回报公式", "资产估值公式", "装备比较公式"}:
            raise ValueError("只有系统通用算术可由程序直接登记")
        formula_id = self.add_candidate(
            category=category,
            formula_name=formula_name,
            expression=expression,
            variables=variables,
            parameter_schema=variables,
            result_unit=result_unit,
            source_type="SYSTEM_ARITHMETIC",
            source_reference="梦幻账号成长投资助手V1.0内置通用算术",
            source_excerpt="仅执行用户提供数字之间的确定性算术，不包含游戏机制猜测。",
            formula_version=formula_version,
        )
        with connect_formula_database(self.database_path) as connection:
            connection.execute(
                """
                UPDATE formulas SET review_status='CONFIRMED', approved_by='SYSTEM_ARITHMETIC',
                    review_note='通用算术，不代表游戏规则',
                    reviewed_at=?, is_active=1
                WHERE formula_id=? AND source_type='SYSTEM_ARITHMETIC'
                """,
                (datetime.now(timezone.utc).isoformat(timespec="seconds"), int(formula_id)),
            )
        return formula_id

    def seed_v1_system_formulas(self) -> dict[str, int]:
        return {
            "numeric_delta": self.register_system_formula(
                category="装备比较公式", formula_name="结构化数字差值",
                expression="target-current", variables={"current": "当前记录值", "target": "目标记录值"},
            ),
            "roi": self.register_system_formula(
                category="投资回报公式", formula_name="投资回报率ROI",
                expression="(expected_gain-cost)/cost", variables={"expected_gain": "预期价值提升", "cost": "游戏币投入"},
            ),
            "risk_adjusted_value": self.register_system_formula(
                category="资产估值公式", formula_name="风险折扣后资产值",
                expression="liquid+bound+cash-(liquid+bound)*risk_rate",
                variables={"liquid": "流通资产", "bound": "绑定资产", "cash": "运营游戏币", "risk_rate": "风险折扣率"},
            ),
        }

    def register_verified_game_formula(
        self,
        *,
        category: str,
        formula_name: str,
        expression: str,
        variables: Mapping[str, Any],
        result_unit: str,
        source_reference: str,
        source_excerpt: str,
        applicability: Mapping[str, Any] | None = None,
        formula_version: int = 1,
        source_type: str = "USER_CONFIRMED_LOCAL_REFERENCE",
    ) -> int:
        """Register a structured game formula that passed automatic review.

        The source is the user's curated local reference plus the current user
        directive.  This is distinct from accepting arbitrary web prose.
        """
        return self.add_candidate(
            category=category,
            formula_name=formula_name,
            expression=expression,
            variables=variables,
            applicability=applicability or {},
            result_unit=result_unit,
            source_type=source_type,
            source_reference=source_reference,
            source_excerpt=source_excerpt,
            formula_version=formula_version,
        )

    def seed_verified_equipment_formulas(self) -> dict[str, int]:
        local_reference = (
            r"E:\开发者\梦幻西游\威海卫\参考数据\装备与召唤兽属性大全.md"
        )
        common = {
            "category": "宝石提升公式",
            "variables": {"level": "装备宝石锻数"},
            "formula_version": 1,
        }
        definitions = {
            "red_agate_hit": ("红玛瑙命中提升", "level*25", "命中", "红玛瑙每锻命中+25", ("武器", "头盔", "发钗")),
            "sun_stone_damage": ("太阳石伤害提升", "level*8", "伤害", "太阳石每锻伤害+8", ("武器", "头盔", "发钗")),
            "relic_spirit": ("舍利子灵力提升", "level*6", "灵力", "舍利子每锻灵力+6", ("项链",)),
            "moon_stone_defense": ("月亮石防御提升", "level*12", "防御", "月亮石每锻防御+12", ("衣服", "铠甲", "女衣", "头盔", "发钗")),
            "light_stone_hp": ("光芒石气血提升", "level*40", "气血", "光芒石每锻气血+40", ("衣服", "铠甲", "女衣", "腰带")),
            "black_stone_speed": ("黑宝石速度提升", "level*8", "速度", "黑宝石每锻速度+8", ("腰带", "鞋子", "靴")),
        }
        result: dict[str, int] = {}
        for key, (name, expression, unit, excerpt, slots) in definitions.items():
            result[key] = self.register_verified_game_formula(
                **common,
                formula_name=name,
                expression=expression,
                result_unit=unit,
                source_reference=local_reference,
                source_excerpt=excerpt,
                applicability={"equipment_slots": list(slots), "effect_scope": "PANEL_STATIC"},
            )
        public_gems = {
            "mystery_stone_dodge": (
                "神秘石躲避提升", "level*20", "躲避力",
                "神秘石每锻躲避力+20", ("武器", "腰带", "鞋子"),
                "https://xyq.yzz.cn/guide/200910/81104.shtml | https://xyq.17173.com/content/02182023/173753936_all.shtml",
            ),
            "emerald_spell_defense": (
                "翡翠石法防提升", "level*12", "法术防御",
                "翡翠石每锻法术防御+12", ("衣服", "铠甲", "女衣", "项链"),
                "https://xyq.17173.com/zt/rwlsfn43.shtml | https://ol.3dmgame.com/gl/195533.html",
            ),
            "ruby_fire_absorption": (
                "红宝石火系吸收率提升", "level*4", "%",
                "红宝石每锻火系法术吸收率+4%", ("饰品", "项链", "鞋子"),
                "https://xyq.yzz.cn/guide/200910/81104.shtml | https://xyq.yzz.cn/pa/htmldata/25/55/53/2004_08/5348_1.shtml",
            ),
            "topaz_thunder_absorption": (
                "黄宝石雷系吸收率提升", "level*4", "%",
                "黄宝石每锻雷系法术吸收率+4%", ("饰品", "项链", "鞋子"),
                "https://xyq.yzz.cn/guide/200910/81104.shtml | https://xyq.yzz.cn/pa/htmldata/25/55/53/2004_08/5348_1.shtml",
            ),
            "sapphire_water_absorption": (
                "蓝宝石水系吸收率提升", "level*4", "%",
                "蓝宝石每锻水系法术吸收率+4%", ("饰品", "项链", "鞋子"),
                "https://xyq.yzz.cn/guide/200910/81104.shtml | https://xyq.yzz.cn/pa/htmldata/25/55/53/2004_08/5348_1.shtml",
            ),
            "emerald_earth_absorption": (
                "绿宝石土系吸收率提升", "level*4", "%",
                "绿宝石每锻土系法术吸收率+4%", ("饰品", "项链", "鞋子"),
                "https://xyq.yzz.cn/guide/200910/81104.shtml | https://xyq.yzz.cn/pa/htmldata/25/55/53/2004_08/5348_1.shtml",
            ),
        }
        for key, (name, expression, unit, excerpt, slots, references) in public_gems.items():
            result[key] = self.register_verified_game_formula(
                category="宝石提升公式",
                formula_name=name,
                expression=expression,
                variables={"level": "装备宝石锻数"},
                result_unit=unit,
                source_reference=references,
                source_excerpt=excerpt,
                applicability={"equipment_slots": list(slots), "effect_scope": "PANEL_STATIC"},
                source_type="CROSS_VERIFIED_PUBLIC_REFERENCE",
            )
        star_units = {
            "固定伤害": 4, "伤害": 4, "速度": 3, "法术伤害": 4,
            "狂暴等级": 3, "物理暴击等级": 4, "法术暴击等级": 4,
            "封印命中等级": 4, "穿刺等级": 4, "治疗能力": 3,
            "防御": 8, "气血": 28, "法术防御": 8, "抵抗封印等级": 8,
            "格挡值": 8, "气血恢复效果": 4, "法术伤害结果": 3,
            "抗物理暴击等级": 8, "抗法术暴击等级": 8,
        }
        for label, per_level in star_units.items():
            result[f"star_stone_{label}"] = self.register_verified_game_formula(
                category="灵饰公式",
                formula_name=f"星辉石{label}提升",
                expression=f"level*{per_level}",
                variables={"level": "星辉石锻数"},
                result_unit=label,
                source_reference=(
                    "https://moegirl.uk/梦幻西游/灵饰 | "
                    "https://xyq.17173.com/content/2014-12-16/20141216090150215_all.shtml"
                ),
                source_excerpt=f"每锻星辉石使灵饰每条{label}+{per_level}",
                applicability={"equipment_slots": ["戒指", "耳饰", "手镯", "佩饰"], "effect_scope": "PANEL_STATIC_PER_LINE"},
                source_type="CROSS_VERIFIED_PUBLIC_REFERENCE",
            )
        result["school_damage_rune_combination"] = self.register_verified_game_formula(
            category="符石组合公式",
            formula_name="门派伤害符石组合",
            expression="character_level/divisor",
            variables={"character_level": "人物等级", "divisor": "组合等级除数（2/1.5/1）"},
            result_unit="对NPC战斗伤害",
            source_reference=(
                "https://xyq.yzz.cn/focus/201810/1520344.shtml | "
                "https://www.9game.cn/menghuanxiyou/10016123.html"
            ),
            source_excerpt=(
                "行云流水、天雷地火等门派伤害组合："
                "1/2/3级为人物等级÷2/÷1.5/÷1，仅对NPC，防御-5%"
            ),
            applicability={"effect_scope": "COMBAT_CONDITIONAL", "max_same_combination": 2},
            source_type="CROSS_VERIFIED_PUBLIC_REFERENCE",
        )
        result["weapon_total_damage"] = self.register_verified_game_formula(
            category="武器伤害公式",
            formula_name="武器总伤",
            expression="damage+hit/3",
            variables={"damage": "武器伤害", "hit": "武器命中"},
            result_unit="总伤",
            source_reference=(
                "https://xyq.netease.com/thread-2680675-1-1.html | "
                "用户本地多源资料 | 2026-08-19自动交叉验证"
            ),
            source_excerpt="武器总伤=伤害+命中÷3；3点命中折算1点伤害",
            applicability={"equipment_slots": ["武器"], "effect_scope": "EQUIPMENT_VALUE"},
        )
        result["equipment_final_stat"] = self.register_verified_game_formula(
            category="装备属性公式",
            formula_name="装备基础属性与静态强化合计",
            expression="base+enhancement",
            variables={"base": "装备基础数字", "enhancement": "宝石/符石等已确认静态加成"},
            result_unit="属性",
            source_reference="用户2026-08-19装备自动计算指令",
            source_excerpt="最终装备属性=装备基础属性+可验证的静态强化属性",
            applicability={"effect_scope": "PANEL_STATIC"},
        )
        result["wear_projection"] = self.register_verified_game_formula(
            category="装备属性公式",
            formula_name="装备穿脱面板推演",
            expression="observed-current_contribution+target_contribution",
            variables={
                "observed": "当前已确认人物面板",
                "current_contribution": "当前穿戴装备的可验证贡献",
                "target_contribution": "目标穿戴方案的可验证贡献",
            },
            result_unit="推演属性",
            source_reference="用户2026-08-19装备穿脱自动重算指令",
            source_excerpt="拆下装备时减去其贡献；穿上或替换时按新旧贡献差额重算",
            applicability={"effect_scope": "PANEL_PROJECTION"},
        )
        return result

    def auto_review_existing(self) -> dict[str, int]:
        """Eliminate the legacy manual queue without blindly approving prose."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with connect_formula_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT formula_id, expression, variables_json, source_type, source_reference "
                "FROM formulas WHERE review_status='PENDING_REVIEW'"
            ).fetchall()
            counts = {"confirmed": 0, "rejected": 0, "conflicted": 0}
            for row in rows:
                status, note = _automatic_formula_review(
                    expression=str(row["expression"] or ""),
                    variables=_loads(str(row["variables_json"] or "{}"), {}),
                    source_type=str(row["source_type"] or ""),
                    source_reference=str(row["source_reference"] or ""),
                )
                connection.execute(
                    "UPDATE formulas SET review_status=?, review_note=?, reviewed_at=?, "
                    "approved_by=CASE WHEN ?='CONFIRMED' THEN 'AUTO_REVIEW_ENGINE' ELSE '' END "
                    "WHERE formula_id=?",
                    (status, note, now, status, int(row["formula_id"])),
                )
                counts[status.lower()] = counts.get(status.lower(), 0) + 1
        counts["processed"] = len(rows)
        return counts

    def calculate(
        self, formula_id: int, inputs: Mapping[str, Any], *, source_question: str = ""
    ) -> dict[str, Any]:
        with connect_formula_database(self.database_path) as connection:
            row = connection.execute("SELECT * FROM formulas WHERE formula_id=?", (int(formula_id),)).fetchone()
        if row is None:
            raise ValueError("公式不存在")
        if row["review_status"] != "CONFIRMED":
            raise ValueError("未通过自动审核的公式不能参与正式计算")
        if not str(row["expression"] or "").strip():
            raise ValueError("该已确认知识仅包含文字规则，没有可执行表达式")
        numeric = {key: float(value) for key, value in inputs.items()}
        result = SafeFormulaEvaluator.evaluate(str(row["expression"]), numeric)
        result_text = f"{result:g}{row['result_unit'] or ''}"
        with connect_formula_database(self.database_path) as connection:
            cursor = connection.execute(
                "INSERT INTO formula_calculation_records(formula_id, input_json, result_value, result_text, source_question) VALUES (?, ?, ?, ?, ?)",
                (int(formula_id), _json(numeric), result, result_text, source_question),
            )
        return {
            "calculation_id": int(cursor.lastrowid),
            "formula_id": int(formula_id),
            "formula_name": row["formula_name"],
            "source_reference": row["source_reference"],
            "inputs": numeric,
            "result_value": result,
            "result_text": result_text,
        }

    def preview_calculate(self, formula_id: int, inputs: Mapping[str, Any]) -> dict[str, Any]:
        """Evaluate a confirmed formula without creating a calculation record."""
        with connect_formula_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM formulas WHERE formula_id=?", (int(formula_id),)
            ).fetchone()
        if row is None:
            raise ValueError("公式不存在")
        if row["review_status"] != "CONFIRMED":
            raise ValueError("未经审核公式不能参与正式计算")
        if not str(row["expression"] or "").strip():
            raise ValueError("该已确认知识仅包含文字规则，没有可执行表达式")
        numeric = {key: float(value) for key, value in inputs.items()}
        result = SafeFormulaEvaluator.evaluate(str(row["expression"]), numeric)
        return {
            "formula_id": int(formula_id),
            "formula_name": row["formula_name"],
            "source_reference": row["source_reference"],
            "inputs": numeric,
            "result_value": result,
            "result_text": f"{result:g}{row['result_unit'] or ''}",
            "preview_only": True,
        }

    def count(self, status: str = "") -> int:
        with connect_formula_database(self.database_path) as connection:
            if status:
                row = connection.execute("SELECT COUNT(*) AS amount FROM formulas WHERE review_status=?", (status,)).fetchone()
            else:
                row = connection.execute("SELECT COUNT(*) AS amount FROM formulas").fetchone()
        return int(row["amount"])
