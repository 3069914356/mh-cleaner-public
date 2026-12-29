from __future__ import annotations

import hashlib
import json
import math
import re
import statistics
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any, Mapping, Sequence

from .analysis_database import connect_analysis_database
from .analysis_repository import AnalysisRepository
from .currency import cny_to_game_coin, game_coin_to_cny
from .price_parser import normalize_identity


MARKET_ITEM_KINDS = {
    "EQUIPMENT", "PET", "RUNE", "GEM", "MAGIC_ITEM", "OTHER_ITEM",
}
SOURCE_GRADE = {
    "USER_PURCHASE": "A",
    "USER_SALE": "A",
    "STALL_OBSERVATION": "B",
    "CANGBAOGE_REFERENCE": "C",
    "OFFICIAL": "C",
    "OTHER_REFERENCE": "C",
}
TIME_DECAY_DAYS = ((7, 1.00), (30, 0.85), (90, 0.60), (180, 0.35))

EQUIPMENT_SLOTS = (
    "武器", "头盔", "发钗", "项链", "衣服", "铠甲", "女衣", "男衣",
    "腰带", "鞋子", "戒指", "耳饰", "手镯", "佩饰", "灵饰", "宠物装备", "装备",
)
PET_MARKERS = ("宝宝", "召唤兽", "吸血鬼", "须弥", "攻宠", "法宠", "血宠", "胚子")
RUNE_MARKERS = ("符石",)
GEM_MARKERS = (
    "宝石", "舍利子", "黑宝石", "红玛瑙", "太阳石", "月亮石", "光芒石",
    "翡翠石", "神秘石",
)
MAGIC_MARKERS = ("法宝", "金甲仙衣", "试剑石", "风袋", "葫芦", "灵宝")

FEATURE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("damage", r"伤害\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("hit", r"命中\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("defense", r"防御\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("hp", r"气血\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("mp", r"魔法\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("spirit", r"(?:灵力|灵饰灵力)\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("speed", r"速度\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("spell_damage", r"法伤\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("agility", r"敏捷\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("strength", r"力量\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("constitution", r"体质\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("endurance", r"耐力\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("magic", r"魔力\s*[:：+]?\s*(-?\d+(?:\.\d+)?)"),
    ("attack_qualification", r"(?:攻资|攻击资质)\s*[:：]?\s*(\d+)"),
    ("defense_qualification", r"(?:防资|防御资质)\s*[:：]?\s*(\d+)"),
    ("hp_qualification", r"(?:体资|体力资质)\s*[:：]?\s*(\d+)"),
    ("mp_qualification", r"(?:法资|法力资质)\s*[:：]?\s*(\d+)"),
    ("speed_qualification", r"(?:速资|速度资质)\s*[:：]?\s*(\d+)"),
    ("dodge_qualification", r"(?:躲资|躲闪资质)\s*[:：]?\s*(\d+)"),
    ("growth", r"成长\s*[:：]?\s*(\d+(?:\.\d+)?)"),
    ("durability", r"耐久\s*[:：]?\s*(\d+)"),
)


@dataclass(slots=True)
class MarketDraft:
    item_kind: str
    item_type: str
    standard_name: str
    features: dict[str, Any]
    game_coin_price_wan: float | None
    input_currency: str
    input_amount: float | None
    server_name: str
    source_type: str
    price_type: str
    credibility_grade: str
    observed_at: str
    raw_text: str
    user_note: str
    confidence: str
    warnings: list[str]
    market_item_fingerprint: str
    layered_match_key: str
    is_correction: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def classify_market_message(text: str) -> dict[str, str]:
    value = str(text or "").strip()
    asks_for_analysis = bool(
        re.search(r"(?:适合谁|适不适合|能不能用|是否值得|值不值得|能买吗|要不要买|"
                  r"价格合理|是否捡漏|分析(?:一下)?|给谁用|怎么样)[？?]?", value)
    )
    explicitly_records = bool(
        re.search(r"(?:记录|保存|记一下|市场观察|行情样本|摊位看到|看到一个|成交了|已经买|已经卖)", value)
    )
    has_item = any(
        token in value
        for token in (*EQUIPMENT_SLOTS, *PET_MARKERS, *RUNE_MARKERS, *GEM_MARKERS, *MAGIC_MARKERS)
    )
    has_price = bool(
        re.search(r"\d+(?:\.\d+)?\s*(?:万|元|游戏币|梦幻币)", value)
        or (
            re.search(r"(?:价格|售价|卖|买|成交|摊位|挂牌|看到|观察|报价)", value)
            and re.search(r"\d{3,}", value)
        )
    )
    correction = bool(re.search(r"刚才|说错|纠正|不是.+是", value)) and bool(
        re.search(r"(?:价格|售价|成交|摊位|挂牌|买|卖|\d+(?:\.\d+)?\s*(?:万|元|游戏币|梦幻币))", value)
    )
    if asks_for_analysis and not explicitly_records and not correction:
        return {"route": "ADVISOR", "reason": "market_analysis_question"}
    if (has_item and has_price) or correction:
        return {"route": "MARKET_OBSERVATION", "reason": "market_item_with_price"}
    return {"route": "ADVISOR", "reason": "not_market_observation"}


def _extract_amount(text: str) -> tuple[float | None, str, float | None]:
    cny = re.search(r"(?:价格|售价|成交|买|卖)?\s*[:：]?\s*[￥¥]?\s*(\d+(?:\.\d+)?)\s*(?:元|人民币)", text)
    if cny:
        return None, "CNY", float(cny.group(1))
    wan_matches = list(re.finditer(r"(\d+(?:\.\d+)?)\s*万(?:游戏币|梦幻币)?", text))
    if wan_matches:
        amount = float(wan_matches[-1].group(1))
        return amount, "GAME_COIN_WAN", amount
    explicit_coin = re.search(
        r"(?:价格|售价|成交|买(?:下|了)?|卖(?:掉|了)?|报价)\s*[:：]?\s*(\d{3,})\s*(?:游戏币|梦幻币)?",
        text,
    )
    if explicit_coin:
        raw = float(explicit_coin.group(1))
        return raw / 10000.0, "GAME_COIN_WAN", raw
    trailing = re.search(r"(?:看到|摊位|这个|该物品)?[^\d]*(\d{4,})\s*$", text)
    if trailing:
        raw = float(trailing.group(1))
        return raw / 10000.0, "GAME_COIN_WAN", raw
    return None, "GAME_COIN_WAN", None


def _kind_and_name(text: str) -> tuple[str, str, str]:
    if any(token in text for token in RUNE_MARKERS):
        name = next((m.group(1) for m in [re.search(r"([\u4e00-\u9fffA-Za-z0-9]+符石)", text)] if m), "符石")
        return "RUNE", "符石", name
    gem_name = next((token for token in GEM_MARKERS if token != "宝石" and token in text), "")
    if gem_name or "宝石" in text:
        return "GEM", "宝石", gem_name or "宝石"
    if any(token in text for token in MAGIC_MARKERS):
        name = next((token for token in MAGIC_MARKERS if token not in {"法宝", "灵宝"} and token in text), "法宝")
        return "MAGIC_ITEM", "法宝", name
    if any(token in text for token in PET_MARKERS):
        name = next((token for token in PET_MARKERS if token not in {"宝宝", "召唤兽", "攻宠", "法宠", "血宠", "胚子"} and token in text), "")
        if not name:
            match = re.search(r"(?:级)?([\u4e00-\u9fffA-Za-z0-9]+)(?:宝宝|召唤兽)", text)
            name = match.group(1) if match else "宝宝"
        pet_type = next((token for token in ("攻宠", "法宠", "血宠", "须弥") if token in text), "宝宝")
        return "PET", pet_type, name
    slot = next((token for token in EQUIPMENT_SLOTS if token in text), "")
    if slot:
        return "EQUIPMENT", slot, slot
    name_match = re.search(r"(?:看到|买了|卖了|出售|价格)?\s*([^，,；;\d]{1,20})", text)
    return "OTHER_ITEM", "其他物品", (name_match.group(1).strip() if name_match else "其他物品")


def _extract_features(text: str, item_kind: str, item_type: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    level = re.search(r"(?<!\d)(\d{1,3})\s*级", text)
    if level:
        result["level"] = int(level.group(1))
    if item_kind == "EQUIPMENT":
        result["slot"] = item_type
    for key, pattern in FEATURE_PATTERNS:
        match = re.search(pattern, text)
        if match:
            value = float(match.group(1))
            result[key] = int(value) if value.is_integer() else value
    skills = re.search(r"(\d+)\s*技能", text)
    if skills:
        result["skill_count"] = int(skills.group(1))
    names = re.search(r"(?:技能|技能组合)\s*[:：]\s*([^，,；;。]+)", text)
    if names:
        result["skills"] = [part for part in re.split(r"[、/ ]+", names.group(1).strip()) if part]
    gem_level = re.search(r"(\d+)\s*(?:锻|级)(舍利子|黑宝石|红玛瑙|太阳石|月亮石|光芒石|翡翠石|神秘石)", text)
    if gem_level:
        result["gem_level"] = int(gem_level.group(1))
        result["gem_type"] = gem_level.group(2)
    sockets = re.search(r"([一二三四五六七八九\d]+)\s*孔", text)
    if sockets:
        chinese = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
        result["socket_count"] = chinese.get(sockets.group(1), int(sockets.group(1)) if sockets.group(1).isdigit() else None)
    for field, labels in (
        ("special_skill", ("特技",)), ("special_effect", ("特效",)),
        ("set_effect", ("套装", "套装效果")), ("rune_combo", ("符石组合",)),
        ("purpose", ("用途",)),
    ):
        joined = "|".join(labels)
        match = re.search(rf"(?:{joined})\s*[:：]?\s*([^，,；;。]+)", text)
        if match:
            result[field] = match.group(1).strip()
    if "男" in text and any(token in text for token in ("男衣", "男头", "男用")):
        result["gender_limit"] = "MALE"
    elif "女" in text and any(token in text for token in ("女衣", "发钗", "女用")):
        result["gender_limit"] = "FEMALE"
    return {key: value for key, value in result.items() if value not in (None, "", [])}


def _fingerprint(kind: str, item_type: str, name: str, features: Mapping[str, Any]) -> tuple[str, str]:
    stable = {
        key: features[key]
        for key in sorted(features)
        if key not in {"durability", "user_note"}
    }
    material = json.dumps(
        [kind, normalize_identity(item_type), normalize_identity(name), stable],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    fingerprint = hashlib.sha256(material.encode("utf-8")).hexdigest().upper()
    match_key = "|".join(
        [kind, normalize_identity(item_type), str(features.get("level") or ""), normalize_identity(name)]
    )
    return fingerprint, match_key


def parse_personal_market_text(
    raw_text: str, *, default_server: str = "威海卫", today: date | None = None,
    exchange_rate: Mapping[str, Any] | None = None,
) -> MarketDraft:
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("请先输入市场商品和价格")
    today = today or date.today()
    item_kind, item_type, name = _kind_and_name(text)
    game_coin, input_currency, input_amount = _extract_amount(text)
    if input_currency == "CNY" and input_amount is not None and exchange_rate is not None:
        game_coin = cny_to_game_coin(input_amount, exchange_rate)
    features = _extract_features(text, item_kind, item_type)
    fingerprint, match_key = _fingerprint(item_kind, item_type, name, features)
    if re.search(r"我(?:已经)?(?:买|购)|买下|成交买", text):
        source_type, price_type = "USER_PURCHASE", "TRANSACTION_PRICE"
    elif re.search(r"我(?:已经)?(?:卖|出售)|卖掉|成交卖", text):
        source_type, price_type = "USER_SALE", "TRANSACTION_PRICE"
    elif "藏宝阁" in text:
        source_type, price_type = "CANGBAOGE_REFERENCE", "REFERENCE_PRICE"
    elif re.search(r"摊位|摆摊|看到|逛摊|挂牌", text):
        source_type, price_type = "STALL_OBSERVATION", "ASKING_PRICE"
    else:
        source_type, price_type = "OTHER_REFERENCE", "REFERENCE_PRICE"
    server_match = re.search(r"(?:服务器|区服|大区)\s*[:：]?\s*([\u4e00-\u9fffA-Za-z0-9]+)", text)
    server = server_match.group(1) if server_match else ("威海卫" if "威海卫" in text else default_server)
    warnings: list[str] = []
    if game_coin in (None, 0):
        warnings.append("未识别明确价格")
    if item_kind in {"EQUIPMENT", "PET"} and len(features) <= 1:
        warnings.append("商品数字属性较少，行情比较将降级")
    if item_kind == "OTHER_ITEM" and name == "其他物品":
        warnings.append("未识别商品名称")
    return MarketDraft(
        item_kind=item_kind,
        item_type=item_type,
        standard_name=name,
        features=features,
        game_coin_price_wan=round(float(game_coin), 6) if game_coin else None,
        input_currency=input_currency,
        input_amount=input_amount,
        server_name=server or default_server,
        source_type=source_type,
        price_type=price_type,
        credibility_grade=SOURCE_GRADE[source_type],
        observed_at=today.isoformat(),
        raw_text=text,
        user_note="",
        confidence="高" if not warnings else ("中" if len(warnings) == 1 else "低"),
        warnings=warnings,
        market_item_fingerprint=fingerprint,
        layered_match_key=match_key,
        is_correction=bool(re.search(r"刚才|说错|纠正|不是.+是", text)),
    )


def _feature_similarity(left: Mapping[str, Any], right: Mapping[str, Any]) -> float:
    shared = set(left) & set(right)
    if not shared:
        return 0.45
    scores: list[float] = []
    for key in shared:
        a, b = left[key], right[key]
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            scale = max(abs(float(a)), abs(float(b)), 1.0)
            scores.append(max(0.0, 1.0 - abs(float(a) - float(b)) / scale))
        else:
            scores.append(1.0 if normalize_identity(str(a)) == normalize_identity(str(b)) else 0.35)
    return sum(scores) / len(scores)


def _weighted_median(values: Sequence[tuple[float, float]]) -> float:
    rows = sorted(values)
    total = sum(weight for _, weight in rows)
    cursor = 0.0
    for value, weight in rows:
        cursor += weight
        if cursor >= total / 2:
            return float(value)
    return float(rows[-1][0])


class PersonalMarketService:
    """User-confirmed, server-isolated market memory and bargain analysis."""

    def __init__(self, analysis_repository: AnalysisRepository):
        self.analysis_repository = analysis_repository
        self.database_path = analysis_repository.database_path

    def prepare(self, raw_text: str, *, default_server: str = "威海卫") -> dict[str, Any]:
        rate = self.analysis_repository.get_exchange_rate()
        draft = parse_personal_market_text(
            raw_text, default_server=default_server, exchange_rate=rate
        )
        if draft.game_coin_price_wan is None:
            raise ValueError("检测到市场信息，但没有明确游戏币价格；请补充具体价格")
        duplicate = self._find_exact_duplicate(draft)
        return {
            "route": "MARKET_OBSERVATION",
            "draft": draft.as_dict(),
            "possible_duplicate": duplicate,
            "requires_confirmation": True,
        }

    def _find_exact_duplicate(self, draft: MarketDraft) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT * FROM personal_market_samples
                WHERE market_item_fingerprint=? AND server_name=?
                  AND ABS(game_coin_price_wan-?)<0.000001
                  AND source_type=? AND observed_at=? AND status<>'VOID'
                ORDER BY market_sample_id DESC LIMIT 1
                """,
                (
                    draft.market_item_fingerprint, draft.server_name,
                    draft.game_coin_price_wan, draft.source_type, draft.observed_at,
                ),
            ).fetchone()
        return dict(row) if row is not None else None

    def _insert_sample(
        self, draft: Mapping[str, Any], *, corrects_sample_id: int | None = None,
        duplicate_of_sample_id: int | None = None,
    ) -> int:
        rate = self.analysis_repository.get_exchange_rate()
        game_coin = float(draft["game_coin_price_wan"])
        cny = game_coin_to_cny(game_coin, rate)
        status = "CORRECTION" if corrects_sample_id is not None else "ACTIVE"
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO personal_market_samples(
                    item_kind,item_type,standard_name,normalized_name,feature_json,
                    market_item_fingerprint,layered_match_key,game_coin_price_wan,
                    cny_equivalent,input_currency,exchange_rate_id,server_name,
                    source_type,price_type,credibility_grade,observed_at,raw_text,
                    user_note,status,corrects_sample_id,duplicate_of_sample_id,
                    linked_asset_id,account_id
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    draft["item_kind"], draft["item_type"], draft["standard_name"],
                    normalize_identity(draft["standard_name"]),
                    json.dumps(draft.get("features") or {}, ensure_ascii=False, sort_keys=True),
                    draft["market_item_fingerprint"], draft["layered_match_key"],
                    game_coin, cny, draft.get("input_currency") or "GAME_COIN_WAN",
                    int(rate["exchange_rate_id"]), draft.get("server_name") or "威海卫",
                    draft["source_type"], draft["price_type"], draft["credibility_grade"],
                    draft.get("observed_at") or date.today().isoformat(), draft["raw_text"],
                    draft.get("user_note") or "", status, corrects_sample_id,
                    duplicate_of_sample_id, draft.get("linked_asset_id"), draft.get("account_id"),
                ),
            )
            return int(cursor.lastrowid)

    def confirm_and_analyze(
        self, prepared: Mapping[str, Any], *, group_id: int | None = None,
        allow_duplicate: bool = False,
    ) -> dict[str, Any]:
        draft = dict(prepared["draft"])
        duplicate = prepared.get("possible_duplicate")
        if duplicate and not allow_duplicate:
            raise ValueError(
                f"可能是重复观察（market_sample_id:{duplicate['market_sample_id']}）；"
                "请明确选择重复记录或忽略"
            )
        sample_id = self._insert_sample(
            draft,
            duplicate_of_sample_id=(int(duplicate["market_sample_id"]) if duplicate else None),
        )
        result = self.analyze(sample_id, group_id=group_id)
        self._close_trade_cycle_if_possible(sample_id)
        return result

    def correct(self, original_sample_id: int, raw_text: str) -> dict[str, Any]:
        original = self.get_sample(original_sample_id)
        if original is None:
            raise ValueError("需要纠正的市场记录不存在")
        draft = parse_personal_market_text(
            raw_text,
            default_server=str(original["server_name"]),
            exchange_rate=self.analysis_repository.get_exchange_rate(),
        ).as_dict()
        # A price correction is append-only and keeps the original item
        # identity.  Changing the item itself is a new observation, not a
        # correction of the old market fact.
        for key in (
            "item_kind", "item_type", "standard_name", "features",
            "market_item_fingerprint", "layered_match_key", "server_name",
        ):
            draft[key] = original.get(key)
        if draft.get("game_coin_price_wan") is None:
            raise ValueError("纠错必须包含明确的新价格")
        correction_id = self._insert_sample(draft, corrects_sample_id=int(original_sample_id))
        return {"original_sample_id": int(original_sample_id), "correction_sample_id": correction_id}

    def get_sample(self, sample_id: int) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM personal_market_samples WHERE market_sample_id=?",
                (int(sample_id),),
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["features"] = json.loads(result.pop("feature_json"))
        return result

    def list_samples(self, *, server_name: str = "", limit: int = 500) -> list[dict[str, Any]]:
        sql = "SELECT * FROM personal_market_samples WHERE status<>'VOID'"
        values: list[Any] = []
        if server_name:
            sql += " AND server_name=?"
            values.append(server_name)
        sql += " ORDER BY observed_at DESC, market_sample_id DESC LIMIT ?"
        values.append(max(1, min(int(limit), 5000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(sql, values).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["features"] = json.loads(item.pop("feature_json"))
            result.append(item)
        return result

    def _similar_samples(self, current: Mapping[str, Any]) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM personal_market_samples
                WHERE server_name=? AND item_kind=? AND market_sample_id<>?
                  AND status<>'VOID' AND credibility_grade<>'D'
                ORDER BY observed_at DESC, market_sample_id DESC LIMIT 1000
                """,
                (current["server_name"], current["item_kind"], current["market_sample_id"]),
            ).fetchall()
        current_features = current.get("features") or {}
        candidates = []
        for row in rows:
            item = dict(row)
            item["features"] = json.loads(item.pop("feature_json"))
            same_name = item["normalized_name"] == normalize_identity(current["standard_name"])
            same_type = normalize_identity(item["item_type"]) == normalize_identity(current["item_type"])
            level_left = current_features.get("level")
            level_right = item["features"].get("level")
            level_score = 1.0 if level_left == level_right else (
                0.65 if level_left is None or level_right is None else max(0.0, 1.0 - abs(float(level_left) - float(level_right)) / 20.0)
            )
            feature_score = _feature_similarity(current_features, item["features"])
            similarity = 0.25 + (0.20 if same_name else 0) + (0.20 if same_type else 0) + 0.15 * level_score + 0.20 * feature_score
            if item["market_item_fingerprint"] == current["market_item_fingerprint"]:
                similarity = 1.0
                tier = "EXACT_FEATURE"
            elif same_type and level_score >= 0.95:
                tier = "SAME_LEVEL_TYPE"
            else:
                tier = "LEVEL_MARKET_BASE"
            if similarity >= 0.45:
                item["similarity"] = round(similarity, 4)
                item["similarity_tier"] = tier
                candidates.append(item)
        return sorted(candidates, key=lambda row: (row["similarity"], row["observed_at"]), reverse=True)[:200]

    @staticmethod
    def _time_weight(observed_at: str) -> float:
        try:
            age = max(0, (date.today() - date.fromisoformat(str(observed_at)[:10])).days)
        except ValueError:
            return 0.25
        for max_days, weight in TIME_DECAY_DAYS:
            if age <= max_days:
                return weight
        return 0.20

    def analyze(self, sample_id: int, *, group_id: int | None = None) -> dict[str, Any]:
        current = self.get_sample(sample_id)
        if current is None:
            raise ValueError("市场样本不存在")
        samples = self._similar_samples(current)
        weighted: list[tuple[float, float]] = []
        for item in samples:
            grade_weight = {"A": 1.40, "B": 1.00, "C": 0.60}.get(item["credibility_grade"], 0.0)
            weight = grade_weight * self._time_weight(item["observed_at"]) * max(0.45, float(item["similarity"]))
            if weight > 0:
                weighted.append((float(item["game_coin_price_wan"]), weight))
        values = [value for value, _ in weighted]
        current_price = float(current["game_coin_price_wan"])
        median = _weighted_median(weighted) if weighted else None
        recent_values = [
            float(item["game_coin_price_wan"])
            for item in samples
            if self._time_weight(item["observed_at"]) >= 0.85
        ]
        transaction_values = [
            float(item["game_coin_price_wan"])
            for item in samples if item["price_type"] == "TRANSACTION_PRICE"
        ]
        asking_values = [
            float(item["game_coin_price_wan"])
            for item in samples if item["price_type"] == "ASKING_PRICE"
        ]
        if len(values) < 2 or median is None or median <= 0:
            judgement = "INSUFFICIENT_DATA"
        else:
            ratio = current_price / median
            quality = sum(float(item["similarity"]) for item in samples[:10]) / min(len(samples), 10)
            if ratio <= 0.55 and len(values) >= 5 and quality >= 0.7:
                judgement = "S"
            elif ratio <= 0.80 and len(values) >= 3:
                judgement = "A"
            elif ratio <= 0.92:
                judgement = "B"
            elif ratio <= 1.15:
                judgement = "NORMAL"
            else:
                judgement = "EXPENSIVE"
        high_grade_count = sum(1 for item in samples if item["credibility_grade"] in {"A", "B"})
        if len(values) >= 10 and high_grade_count >= 5:
            confidence = "高"
        elif len(values) >= 3:
            confidence = "中"
        else:
            confidence = "低"
        if judgement == "INSUFFICIENT_DATA":
            confidence = "低"
        sorted_values = sorted(values)
        if len(sorted_values) >= 4:
            quartiles = statistics.quantiles(sorted_values, n=4, method="inclusive")
            range_low, range_high = quartiles[0], quartiles[2]
        elif sorted_values:
            range_low, range_high = min(sorted_values), max(sorted_values)
        else:
            range_low = range_high = None
        ratio_delta = ((current_price / median - 1) * 100) if median else None
        warnings = []
        features = current.get("features") or {}
        if current["item_kind"] in {"EQUIPMENT", "PET"} and len(features) <= 1:
            warnings.append("关键属性较少，异常低价可能来自属性、技能或资质缺陷")
        if float(features.get("durability") or 9999) < 100:
            warnings.append("耐久较低，需核对修理成本和失败风险")
        if features.get("gender_limit"):
            warnings.append("存在性别限制，购买前必须核对使用角色")
        if judgement in {"S", "A"}:
            warnings.append("疑似低价不等于确认捡漏，建议查看其他摊位或藏宝阁进行二次核价")
        result = {
            "market_sample_id": int(sample_id),
            "group_id": group_id,
            "current": current,
            "judgement": judgement,
            "confidence": confidence,
            "sample_count": len(values),
            "high_grade_sample_count": high_grade_count,
            "median_wan": median,
            "recent_median_wan": statistics.median(recent_values) if recent_values else None,
            "transaction_median_wan": statistics.median(transaction_values) if transaction_values else None,
            "asking_median_wan": statistics.median(asking_values) if asking_values else None,
            "range_low_wan": range_low,
            "range_high_wan": range_high,
            "minimum_wan": min(values) if values else None,
            "maximum_wan": max(values) if values else None,
            "price_delta_percent": round(ratio_delta, 2) if ratio_delta is not None else None,
            "sample_time_range": (
                [min(item["observed_at"] for item in samples), max(item["observed_at"] for item in samples)]
                if samples else []
            ),
            "similarity_tier": samples[0]["similarity_tier"] if samples else "NONE",
            "sample_ids": [int(item["market_sample_id"]) for item in samples[:30]],
            "warnings": warnings,
            "second_price_check": judgement in {"S", "A"},
            "rule": "同服、分层相似匹配；中位数与时间衰减；D级预算已排除；禁止自动购买",
        }
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO personal_market_analysis_records(
                    market_sample_id,group_id,judgement,confidence,similarity_tier,result_json
                ) VALUES(?,?,?,?,?,?)
                """,
                (
                    int(sample_id), group_id, judgement, confidence,
                    result["similarity_tier"], json.dumps(result, ensure_ascii=False, default=str),
                ),
            )
            result["market_decision_id"] = int(cursor.lastrowid)
        return result

    def _close_trade_cycle_if_possible(self, sample_id: int) -> dict[str, Any] | None:
        sale = self.get_sample(sample_id)
        if sale is None or sale["source_type"] != "USER_SALE":
            return None
        with connect_analysis_database(self.database_path) as connection:
            purchase = connection.execute(
                """
                SELECT * FROM personal_market_samples
                WHERE market_item_fingerprint=? AND server_name=?
                  AND source_type='USER_PURCHASE' AND market_sample_id<?
                  AND market_sample_id NOT IN (
                      SELECT purchase_sample_id FROM personal_market_trade_cycles
                  )
                ORDER BY market_sample_id DESC LIMIT 1
                """,
                (sale["market_item_fingerprint"], sale["server_name"], int(sample_id)),
            ).fetchone()
            if purchase is None:
                return None
            gross = float(sale["game_coin_price_wan"]) - float(purchase["game_coin_price_wan"])
            cost = 0.0
            net = gross - cost
            rate = net / float(purchase["game_coin_price_wan"]) if purchase["game_coin_price_wan"] else None
            cursor = connection.execute(
                """
                INSERT INTO personal_market_trade_cycles(
                    purchase_sample_id,sale_sample_id,gross_profit_wan,other_cost_wan,
                    net_profit_wan,profit_rate,item_fingerprint
                ) VALUES(?,?,?,?,?,?,?)
                """,
                (
                    int(purchase["market_sample_id"]), int(sample_id), gross, cost,
                    net, rate, sale["market_item_fingerprint"],
                ),
            )
            return {"trade_cycle_id": int(cursor.lastrowid), "net_profit_wan": net, "profit_rate": rate}

    def performance_summary(self) -> dict[str, Any]:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT COUNT(*) AS sales, COALESCE(SUM(net_profit_wan),0) AS profit,
                       AVG(profit_rate) AS average_rate
                FROM personal_market_trade_cycles
                """
            ).fetchone()
            purchases = connection.execute(
                "SELECT COUNT(*) AS c FROM personal_market_samples WHERE source_type='USER_PURCHASE'"
            ).fetchone()["c"]
        return {
            "actual_purchases": int(purchases),
            "successful_resales": int(row["sales"]),
            "cumulative_profit_wan": float(row["profit"]),
            "average_profit_rate": row["average_rate"],
        }


def format_market_decision(result: Mapping[str, Any]) -> str:
    current = result["current"]
    grade_labels = {
        "S": "S级强捡漏候选", "A": "A级明显偏低", "B": "B级略低",
        "NORMAL": "正常行情", "EXPENSIVE": "偏贵",
        "INSUFFICIENT_DATA": "样本不足",
    }
    def price(value: Any) -> str:
        return "未形成" if value in (None, "") else f"{float(value):g}万游戏币"
    lines = [
        "【结论】",
        f"{current['standard_name']}：{grade_labels[result['judgement']]}，可信度{result['confidence']}。",
        "",
        "【依据】",
        f"market_sample_id:{result['market_sample_id']}｜服务器：{current['server_name']}｜"
        f"来源：{current['source_type']}（{current['credibility_grade']}级）",
        f"当前价：{price(current['game_coin_price_wan'])}｜相似样本：{result['sample_count']}条｜"
        f"高可信样本：{result['high_grade_sample_count']}条",
        f"历史中位：{price(result['median_wan'])}｜近期中位：{price(result['recent_median_wan'])}｜"
        f"常见区间：{price(result['range_low_wan'])}—{price(result['range_high_wan'])}",
        "",
        "【分析】",
        (
            "当前只有一条或没有可比样本，不能判断是否捡漏。"
            if result.get("judgement") == "INSUFFICIENT_DATA"
            else f"当前价格相对同服相似样本中位数变化{result['price_delta_percent']:+g}%。"
            if result.get("price_delta_percent") is not None
            else "当前同服相似样本不足，不能判断是否捡漏。"
        ),
        f"匹配层级：{result['similarity_tier']}。挂牌价与成交价分开统计，D级预算未参与判断。",
        "",
        "【风险】",
    ]
    lines.extend(f"- {item}" for item in (result.get("warnings") or ["服务器价格会随时间波动"]))
    lines.extend((
        "",
        "【建议】",
        (
            "建议二次核价：查看威海卫其他摊位、个人历史行情或藏宝阁；确认属性、耐久和角色限制后再决定。"
            if result.get("second_price_check")
            else "继续积累同服同类样本；样本不足时不做精准估价，不自动购买。"
        ),
    ))
    return "\n".join(lines)
