from __future__ import annotations

import statistics
from typing import Any, Mapping

from .analysis_repository import AnalysisRepository
from .currency import format_dual_price
from .knowledge_repository import KnowledgeRepository
from .repository import GrowthRepository, ValidationError
from .daily_decision import is_combat_account


def _account_label(account: Mapping[str, Any], snapshot: Mapping[str, Any] | None) -> str:
    level = (snapshot or {}).get("character", {}).get("level")
    prefix = f"{level}级" if level is not None else "等级未填"
    return f"{prefix}{account.get('sect') or '门派未填'}{account['slot_no']}号（{account['character_name']}）"


class MarketPurchaseAnalyzer:
    def __init__(
        self,
        account_repository: GrowthRepository,
        analysis_repository: AnalysisRepository,
        knowledge_repository: KnowledgeRepository,
        game_rule_repository=None,
    ):
        self.account_repository = account_repository
        self.analysis_repository = analysis_repository
        self.knowledge_repository = knowledge_repository
        self.game_rule_repository = game_rule_repository

    def _match_account(
        self, observation: Mapping[str, Any], group_id: int
    ) -> dict[str, Any]:
        candidates: list[dict[str, Any]] = []
        accounts = self.account_repository.list_accounts(group_id)
        for account in accounts:
            if not is_combat_account(account):
                continue
            snapshot = self.account_repository.get_latest_snapshot(int(account["account_id"]))
            if snapshot is None:
                continue
            character = snapshot.get("character") or {}
            score = 45
            reasons: list[str] = []
            risks: list[str] = []
            rule_result: dict[str, Any] = {"status": "NOT_APPLICABLE", "evidence": []}
            if observation["item_kind"] == "EQUIPMENT":
                if self.game_rule_repository is not None:
                    identity = dict(snapshot.get("identity") or {})
                    identity.update({key: value for key, value in character.items() if key not in identity})
                    rule_result = self.game_rule_repository.check_equipment_compatibility(
                        identity,
                        {
                            "slot": observation.get("item_type"),
                            "equipment_category": observation.get("item_type"),
                            "weapon_name": (
                                observation.get("standard_name")
                                if "武器" in str(observation.get("item_type") or "") else ""
                            ),
                            "item_name": observation.get("standard_name"),
                            "weapon_type": observation.get("weapon_type"),
                        },
                    )
                    if rule_result["status"] == "BLOCKED":
                        score = 0
                        risks.extend(rule_result["blockers"])
                    elif rule_result["status"] == "UNKNOWN":
                        score = min(score, 40)
                        risks.append(rule_result["conclusion"] + "；缺少：" + "、".join(rule_result["missing"]))
                    else:
                        reasons.append("已通过游戏规则适配检查")
                sect_requirement = str(observation.get("sect_requirement") or "")
                if sect_requirement:
                    if sect_requirement in str(account.get("sect") or ""):
                        score += 25
                        reasons.append(f"门派匹配：{account.get('sect')}")
                    else:
                        score -= 35
                        risks.append("门派需求不匹配")
                item_level = observation.get("item_level")
                character_level = character.get("level")
                if item_level is not None and character_level is not None:
                    if int(character_level) >= int(item_level):
                        score += 10
                        reasons.append(f"等级满足：snapshot_id:{snapshot['snapshot_id']}")
                    else:
                        score -= 25
                        risks.append("当前等级可能无法使用")
                attributes = str(observation.get("primary_attributes") or "")
                if "速度" in attributes or "敏捷" in attributes:
                    score += 15
                    current_speed = character.get("speed")
                    reasons.append(
                        f"候选装备包含速度相关属性；当前速度{current_speed if current_speed is not None else '未填'}"
                    )
                elif "伤害" in attributes or "力量" in attributes:
                    score += 10
                    reasons.append("候选装备包含伤害相关属性")
                elif not attributes:
                    risks.append("装备属性信息不完整")
            else:
                pets = snapshot.get("pets") or []
                text = " ".join(
                    str(observation.get(key) or "")
                    for key in ("standard_name", "item_type", "skill_combo")
                )
                if "须弥" in text or "法宠" in text:
                    has_similar = any(
                        "须弥" in f"{pet.get('pet_name', '')}{pet.get('skills_summary', '')}"
                        or "法宠" in str(pet.get("pet_type") or "")
                        for pet in pets
                    )
                    if not has_similar:
                        score += 25
                        reasons.append("当前账号档案未发现同类任务法宠，可补充日常效率用途")
                    else:
                        score += 8
                        reasons.append("已有同类宝宝，购买前需要比较技能和资质")
                skill_count = observation.get("skill_count")
                if skill_count is not None and int(skill_count) >= 6:
                    score += 10
                    reasons.append(f"技能数量为{skill_count}，具备进一步核对价值")
                if observation.get("growth") is not None:
                    reasons.append(f"已记录成长{observation['growth']}，仍需结合资质判断")
                if not pets:
                    score += 10
                    reasons.append("当前账号没有宝宝摘要，存在资料缺口或配置需求")
            candidates.append(
                {
                    "account": account,
                    "snapshot": snapshot,
                    "score": max(0, min(95, score)),
                    "reasons": reasons,
                    "risks": risks,
                    "rule_result": rule_result,
                }
            )
        if not candidates:
            return {
                "available": False,
                "recommended_account_id": None,
                "account_label": "无法判断",
                "fit_score": None,
                "reasons": ["没有可读取的当前账号快照"],
                "risks": ["未读取账号数据，禁止直接判断适配"],
                "snapshot_id": None,
            }
        allowed_candidates = [
            item for item in candidates
            if item["rule_result"].get("status") not in {"BLOCKED", "UNKNOWN"}
        ]
        if not allowed_candidates:
            return {
                "available": False,
                "recommended_account_id": None,
                "account_label": "无法确定合法适配账号",
                "fit_score": None,
                "reasons": ["游戏规则不允许，或角色造型/性别资料不足"],
                "risks": [risk for item in candidates for risk in item["risks"]],
                "snapshot_id": None,
            }
        best = max(allowed_candidates, key=lambda item: item["score"])
        return {
            "available": True,
            "recommended_account_id": int(best["account"]["account_id"]),
            "account_label": _account_label(best["account"], best["snapshot"]),
            "fit_score": int(best["score"]),
            "reasons": best["reasons"] or ["账号基础条件可进一步人工核对"],
            "risks": best["risks"],
            "snapshot_id": int(best["snapshot"]["snapshot_id"]),
            "resources": best["snapshot"].get("resources") or {},
            "game_rule_result": best["rule_result"],
        }

    def _price_analysis(self, observation: Mapping[str, Any]) -> dict[str, Any]:
        market_samples = self.analysis_repository.find_similar_market_observations(
            observation
        )
        price_records = self.analysis_repository.list_price_records(
            name_query=str(observation["standard_name"]), status="ACTIVE", limit=200
        )
        sample_rows: list[dict[str, Any]] = []
        for row in market_samples:
            sample_rows.append(
                {
                    "source_id": f"market_observation_id:{row['market_observation_id']}",
                    "game_coin_wan": float(row["game_coin_price_wan"]),
                    "source": row["source"],
                    "credibility_grade": str(row.get("credibility_grade") or "B"),
                }
            )
        for row in price_records:
            if str(row.get("credibility_grade") or "C") == "D":
                continue
            if (
                str(row.get("raw_text") or "").strip()
                and str(row.get("raw_text") or "").strip()
                == str(observation.get("raw_text") or "").strip()
                and str(row.get("observed_date") or "")
                == str(observation.get("observed_at") or "")
                and abs(
                    float(row["game_coin_amount_wan"])
                    - float(observation["game_coin_price_wan"])
                )
                < 1e-9
            ):
                # A confirmed realtime purchase is intentionally written to both
                # ledgers.  It is still one market fact and must not count twice.
                continue
            sample_rows.append(
                {
                    "source_id": f"price_record_id:{row['price_record_id']}",
                    "game_coin_wan": float(row["game_coin_amount_wan"]),
                    "source": row["source"],
                    "credibility_grade": str(row.get("credibility_grade") or "C"),
                }
            )
        by_grade = {
            grade: [row for row in sample_rows if row["credibility_grade"] == grade]
            for grade in ("A", "B", "C")
        }
        if len(by_grade["A"]) >= 2:
            selected = by_grade["A"]
        elif by_grade["A"]:
            selected = by_grade["A"] + by_grade["B"]
            if len(selected) < 2:
                selected += by_grade["C"]
        elif len(by_grade["B"]) >= 2:
            selected = by_grade["B"]
        elif by_grade["B"]:
            selected = by_grade["B"] + by_grade["C"]
        else:
            selected = by_grade["C"]
        sample_rows = selected
        values = [row["game_coin_wan"] for row in sample_rows]
        current = float(observation["game_coin_price_wan"])
        if len(values) < 2:
            return {
                "judgement": "样本不足",
                "sample_count": len(values),
                "message": "样本不足，仅供参考；D级预算已排除",
                "range_low": min(values) if values else None,
                "range_high": max(values) if values else None,
                "median": statistics.median(values) if values else None,
                "sample_rows": sample_rows,
            }
        median = float(statistics.median(values))
        ratio = current / median if median > 0 else 1
        judgement = "偏低" if ratio <= 0.85 else ("正常" if ratio <= 1.15 else "偏高")
        return {
            "judgement": judgement,
            "sample_count": len(values),
            "message": "按A真实成交、B摆摊观察、C历史估值的顺序取样；D预算已排除，不代表实时市场成交价",
            "range_low": min(values),
            "range_high": max(values),
            "median": median,
            "sample_rows": sample_rows,
        }

    def analyze(self, market_observation_id: int, group_id: int) -> dict[str, Any]:
        observation = self.analysis_repository.get_market_observation(market_observation_id)
        if observation is None:
            raise ValidationError("市场观察记录不存在")
        account_match = self._match_account(observation, int(group_id))
        price_analysis = self._price_analysis(observation)
        query = (
            f"{observation['standard_name']} "
            f"{'装备提升' if observation['item_kind'] == 'EQUIPMENT' else '宝宝提升'}"
        )
        guides = self.knowledge_repository.search_knowledge(query, limit=5)
        fit_score = account_match["fit_score"]
        judgement = price_analysis["judgement"]
        funding_analysis = {
            "default_currency": "游戏币",
            "cash_policy": "当前默认不投入人民币；人民币只作辅助换算",
            "funding_source": "当前游戏币、储备金、仓库资产变现或日常游戏产出",
            "game_coin_cost_wan": float(observation["game_coin_price_wan"]),
            "current_game_coin_wan": None,
            "remaining_game_coin_wan": None,
            "can_cover_from_current_game_coin": None,
            "operating_capital_rule": "购买前必须人工确认剩余游戏币是否足以维持日常运营",
        }
        if account_match.get("available"):
            current_coin = (account_match.get("resources") or {}).get("game_coin_wan")
            if current_coin not in (None, ""):
                current_coin = float(current_coin)
                cost = float(observation["game_coin_price_wan"])
                funding_analysis.update(
                    {
                        "current_game_coin_wan": current_coin,
                        "remaining_game_coin_wan": round(current_coin - cost, 4),
                        "can_cover_from_current_game_coin": current_coin >= cost,
                    }
                )
        if not account_match["available"]:
            recommendation = "无法判断是否适合；请先补齐当前账号快照。"
        elif funding_analysis["can_cover_from_current_game_coin"] is False:
            recommendation = "当前确认游戏币不足；零人民币运营模式下应暂缓购买或先通过日常产出、物品变现筹集游戏币。"
        elif price_analysis["sample_count"] < 2:
            recommendation = "样本不足，仅供参考；不建议只凭当前单价购买。"
        elif judgement == "偏低" and (fit_score or 0) >= 70:
            recommendation = "价格相对样本偏低且账号适配较好，可进一步核验后购买，可能存在捡漏。"
        elif judgement == "正常" and (fit_score or 0) >= 70:
            recommendation = "价格处于历史样本范围且账号较适配，可在核对细节后考虑购买。"
        elif judgement == "偏高":
            recommendation = "价格相对历史样本偏高，当前不建议直接购买。"
        else:
            recommendation = "账号适配或样本依据不足，建议继续观察。"
        risks = list(account_match["risks"])
        if funding_analysis["current_game_coin_wan"] is None:
            risks.append("未记录当前游戏币余额，无法判断购买后是否影响运营资金")
        elif funding_analysis["can_cover_from_current_game_coin"]:
            risks.append(
                "购买后预计剩余"
                f"{funding_analysis['remaining_game_coin_wan']}万游戏币；"
                "是否足够继续运营必须由用户结合日常开销确认"
            )
        risks.append("服务器和时间不同会造成价格波动")
        if len(guides) == 0:
            risks.append("未检索到直接攻略依据，用途判断需人工复核")
        result = {
            "observation": observation,
            "price_display": format_dual_price(
                observation["game_coin_price_wan"],
                observation["cny_equivalent"],
                input_currency=observation["input_currency"],
            ),
            "account_match": account_match,
            "price_analysis": price_analysis,
            "funding_analysis": funding_analysis,
            "investment_plans": {
                "A": "零人民币方案：使用现有游戏币、储备金或已核价自产资源",
                "B": "低成本游戏币投入方案：继续观察并分阶段购买，保留运营资金",
                "C": "高投入方案：如包含人民币，必须标注现金投入方案（非优先）",
            },
            "guides": guides,
            "recommendation": recommendation,
            "risks": risks,
        }
        analysis_id = self.analysis_repository.save_market_purchase_analysis(
            {
                "market_observation_id": market_observation_id,
                "group_id": group_id,
                "recommended_account_id": account_match["recommended_account_id"],
                "fit_score": fit_score,
                "price_judgement": judgement,
                "sample_observation_ids": [
                    int(row["source_id"].split(":", 1)[1])
                    for row in price_analysis["sample_rows"]
                    if row["source_id"].startswith("market_observation_id:")
                ],
                "sample_price_record_ids": [
                    int(row["source_id"].split(":", 1)[1])
                    for row in price_analysis["sample_rows"]
                    if row["source_id"].startswith("price_record_id:")
                ],
                "guide_document_ids": [row["document_id"] for row in guides],
                "result": result,
            }
        )
        result["market_analysis_id"] = analysis_id
        return result


def format_market_analysis(result: Mapping[str, Any]) -> str:
    observation = result["observation"]
    match = result["account_match"]
    price = result["price_analysis"]
    funding = result.get("funding_analysis") or {}
    lines = [
        f"购买分析编号：{result['market_analysis_id']}",
        f"物品：{observation['standard_name']}｜{observation['attribute_spec'] or '规格未填'}",
        f"价格：{result['price_display']}",
        "",
        "【已知事实】",
        "【账号匹配】",
        f"推荐账号：{match['account_label']}",
        f"适配度：{match['fit_score'] if match['fit_score'] is not None else '无法评分'}"
        + ("分" if match["fit_score"] is not None else ""),
        f"账号证据：snapshot_id:{match['snapshot_id']}" if match["snapshot_id"] else "账号证据：无",
        "原因：" + "；".join(match["reasons"]),
        "",
        "【分析推测】",
        "【价格判断】",
        f"结论：{price['judgement']}",
        f"样本数量：{price['sample_count']}条",
        f"说明：{price['message']}",
    ]
    if price["range_low"] is not None:
        cny_per_wan = float(observation["cny_equivalent"]) / float(
            observation["game_coin_price_wan"]
        )
        lines.append(
            "参考价格："
            f"{format_dual_price(price['range_low'], float(price['range_low']) * cny_per_wan)}～"
            f"{format_dual_price(price['range_high'], float(price['range_high']) * cny_per_wan)}"
        )
    lines.append("参考记录：")
    lines.extend(
        f"- {row['source_id']}｜{row['game_coin_wan']}万游戏币｜"
        f"{row.get('credibility_grade') or 'C'}级｜{row['source']}"
        for row in price["sample_rows"]
    )
    if not price["sample_rows"]:
        lines.append("- 无；样本不足，仅供参考")
    lines.extend(("", "【建议】", result["recommendation"], "", "【风险】"))
    lines.extend(f"- {risk}" for risk in result["risks"])
    lines.extend(("", "【攻略依据】"))
    if result["guides"]:
        for guide in result["guides"]:
            lines.extend(
                (
                    f"- {guide['file_name']}｜document_id:{guide['document_id']}",
                    f"  位置：{guide['source_position']}｜片段：{guide['snippet']}",
                )
            )
    else:
        lines.append("- 未找到直接攻略依据，禁止给出确定用途结论")
    lines.extend(
        (
            "",
            "【建议方案】",
            f"方案A：{result['investment_plans']['A']}",
            f"方案B：{result['investment_plans']['B']}",
            f"方案C：{result['investment_plans']['C']}",
            "【资金来源】" + str(funding.get("funding_source") or "待确认"),
            f"【游戏币成本】{funding.get('game_coin_cost_wan')}万游戏币",
            "【提升效果】只有账号适配和数字差值有依据时才确认；当前结果不承诺收益",
            "【周期】按日常产出与可用流动资金分阶段决定",
            "【替代方案】继续观察同类样本、先做低成本修炼或暂缓购买",
            "【回本逻辑】通过效率、继续产出和未来账号出售价值形成定性回报",
        )
    )
    return "\n".join(lines)
