from __future__ import annotations

from typing import Any, Mapping

from .daily_decision import is_combat_account
from .architecture_v1 import AssetRepositoryV1
from .game_rule_database import GameRuleRepository
from .repository import GrowthRepository
from .runtime_database import RuntimeKnowledgeRepository


NUMERIC_FIELDS = (
    "hit", "damage_stat", "defense_stat", "hp_stat", "mp_stat", "spirit_stat",
    "speed_stat", "spell_damage_stat", "strength_stat", "magic_stat",
    "constitution_stat", "endurance_stat", "agility_stat",
    "spell_defense_stat", "healing_stat", "fixed_damage_stat",
    "bonus_damage_stat", "bonus_spell_damage_stat", "bonus_fixed_damage_stat",
    "dual_defense_stat",
)


class TeamAssetFlowService:
    def __init__(
        self,
        account_repository: GrowthRepository,
        runtime_repository: RuntimeKnowledgeRepository,
        game_rule_repository: GameRuleRepository,
        analysis_repository=None,
        formula_repository=None,
        equipment_knowledge_service=None,
    ):
        self.account_repository = account_repository
        self.runtime_repository = runtime_repository
        self.game_rule_repository = game_rule_repository
        self.analysis_repository = analysis_repository
        self.formula_repository = formula_repository
        self.equipment_knowledge_service = equipment_knowledge_service
        self.asset_repository = AssetRepositoryV1(account_repository.database_path)

    @staticmethod
    def _asset_payload(item: Mapping[str, Any], asset_type: str) -> dict[str, Any]:
        return {
            "asset_type": asset_type,
            "item_name": item.get("item_name") or item.get("pet_name") or "未命名资产",
            "slot": item.get("slot") or "",
            "item_level": item.get("item_level") or item.get("pet_level"),
            "attributes": dict(item),
        }

    def record_realtime_transition(
        self,
        preview: Mapping[str, Any],
        result: Mapping[str, Any],
    ) -> dict[str, Any]:
        account = preview["account"]
        group_id = int(account["group_id"])
        account_id = int(account["account_id"])
        snapshot_id = int(result["snapshot_id"])
        operation = str(preview["operation_type"])
        retired = preview.get("retired_asset")
        created: list[int] = []
        if retired:
            asset_type = "EQUIPMENT" if preview["parsed"].get("item_kind") == "EQUIPMENT" else "PET"
            payload = self._asset_payload(retired, asset_type)
            status = "SOLD" if operation == "SELL_ITEM" else "IDLE"
            created.append(
                self.runtime_repository.add_team_asset(
                    {
                        **payload,
                        "group_id": group_id,
                        "source_account_id": account_id,
                        "source_snapshot_id": int(preview["before_snapshot_id"]),
                        "status": status,
                        "estimated_sale_value_wan": retired.get("estimated_sale_value_wan"),
                        "notes": "由实时更新从账号当前状态转入团队资产历史",
                        "source": "实时更新（用户确认）",
                        "event_details": {
                            "operation": operation,
                            "after_snapshot_id": snapshot_id,
                        },
                    }
                )
            )
        if operation in {"ADD_EQUIPMENT", "REPLACE_EQUIPMENT", "ADD_PET", "REPLACE_PET"}:
            latest = self.account_repository.get_latest_snapshot(account_id) or {}
            if preview["parsed"].get("item_kind") == "EQUIPMENT":
                slot = str(preview["parsed"].get("item_slot") or "")
                current = next(
                    (item for item in latest.get("equipment") or [] if str(item.get("slot") or "") == slot),
                    None,
                )
                asset_type = "EQUIPMENT"
            else:
                current = (latest.get("pets") or [])[-1] if latest.get("pets") else None
                asset_type = "PET"
            if current:
                payload = self._asset_payload(current, asset_type)
                rule = (
                    self.game_rule_repository.check_equipment_compatibility(
                        {**(latest.get("identity") or {}), **(latest.get("character") or {})}, current
                    )
                    if asset_type == "EQUIPMENT" else {"status": "ALLOWED", "evidence": []}
                )
                created.append(
                    self.runtime_repository.add_team_asset(
                        {
                            **payload,
                            "group_id": group_id,
                            "source_account_id": account_id,
                            "source_snapshot_id": snapshot_id,
                            "current_account_id": account_id,
                            "status": "CURRENT_USE",
                            "game_coin_cost_wan": preview.get("game_coin_wan"),
                            "rule_status": rule["status"],
                            "rule_evidence": rule.get("evidence") or [],
                            "notes": "实时更新确认后的当前使用资产",
                            "source": "实时更新（用户确认）",
                        }
                    )
                )
        allocation_reports = self.analyze_replaced_assets(
            group_id=group_id, snapshot_id=snapshot_id
        )
        return {
            "team_asset_ids": created,
            "asset_allocation_reports": allocation_reports,
        }

    @staticmethod
    def _team_role_score(
        team_duty: str, role_position: str, deltas: Mapping[str, float]
    ) -> tuple[float, list[str]]:
        text = f"{team_duty} {role_position}"
        reasons: list[str] = []
        score = 0.0
        groups = {
            "输出": ("damage_stat", "hit", "spell_damage_stat", "spirit_stat", "strength_stat", "magic_stat"),
            "辅助": ("speed_stat", "agility_stat", "defense_stat", "hp_stat"),
            "治疗": ("speed_stat", "defense_stat", "hp_stat", "constitution_stat", "agility_stat"),
            "封系": ("speed_stat", "agility_stat", "defense_stat", "hp_stat"),
            "队长": ("speed_stat", "defense_stat", "hp_stat"),
        }
        for duty, fields in groups.items():
            if duty in text:
                positive = [field for field in fields if float(deltas.get(field) or 0) > 0]
                score += len(positive) * 4
                reasons.append(
                    f"团队职责{duty}匹配{len(positive)}项正向数字"
                    if positive else f"团队职责{duty}暂无可确认的正向数字"
                )
                break
        if not reasons:
            reasons.append("团队职责未记录，仅保留合法性与数字比较分")
        return score, reasons

    @staticmethod
    def _pet_improvement(
        candidate: Mapping[str, Any], current_pets: list[Mapping[str, Any]]
    ) -> dict[str, Any]:
        fields = (
            "growth", "attack_qualification", "defense_qualification",
            "hp_qualification", "magic_qualification", "speed_qualification", "skill_count",
        )
        if not current_pets:
            return {
                "deltas": {}, "positive_count": 0,
                "missing": ["目标账号没有可比较的当前宝宝数字"],
            }
        comparisons = []
        for pet in current_pets:
            deltas = {
                field: float(candidate[field]) - float(pet[field])
                for field in fields
                if candidate.get(field) not in (None, "") and pet.get(field) not in (None, "")
            }
            comparisons.append(
                {
                    "current_pet": pet.get("pet_name") or "未命名宝宝",
                    "deltas": deltas,
                    "positive_count": sum(value > 0 for value in deltas.values()),
                }
            )
        best = max(comparisons, key=lambda item: item["positive_count"])
        return {
            **best,
            "missing": [] if best["deltas"] else ["双方宝宝缺少同名数字字段"],
        }

    @classmethod
    def _pet_equipment_improvement(
        cls, candidate: Mapping[str, Any], current_items: list[Mapping[str, Any]],
        pets: list[Mapping[str, Any]],
    ) -> dict[str, Any]:
        comparisons: list[dict[str, Any]] = []
        equipment_type = str(candidate.get("equipment_type") or "")
        for pet in pets:
            pet_name = str(pet.get("pet_name") or pet.get("summon_name") or "未命名宝宝")
            current = next(
                (
                    item for item in current_items
                    if str(item.get("linked_pet_name") or "") == pet_name
                    and (
                        not equipment_type
                        or str(item.get("equipment_type") or "") == equipment_type
                    )
                ),
                {},
            )
            comparison = cls._numeric_improvement(candidate, current)
            comparisons.append(
                {
                    **comparison,
                    "current_pet": pet_name,
                    "current_pet_equipment": current,
                }
            )
        if not comparisons:
            return {
                "deltas": {}, "positive_count": 0,
                "missing": ["目标账号没有可关联的当前宝宝"],
            }
        return max(
            comparisons,
            key=lambda item: (int(item.get("positive_count") or 0), len(item.get("deltas") or {})),
        )

    def analyze_replaced_assets(
        self, *, group_id: int, snapshot_id: int
    ) -> list[dict[str, Any]]:
        reports: list[dict[str, Any]] = []
        replaced_assets = self.asset_repository.list_replaced_by_snapshot(
            group_id=int(group_id), snapshot_id=int(snapshot_id)
        )
        for asset in replaced_assets:
            reports.append(self._analyze_replaced_asset(asset, int(group_id)))
        return reports

    def _analyze_replaced_asset(
        self, asset: Mapping[str, Any], group_id: int
    ) -> dict[str, Any]:
        state = dict(asset.get("state") or {})
        equipment_baseline = (
            self.equipment_knowledge_service.evaluate(state)
            if self.equipment_knowledge_service is not None
            and str(asset.get("asset_type") or "") == "EQUIPMENT"
            else {}
        )
        source_account_id = asset.get("from_account_id") or asset.get("first_account_id")
        formula_rows = (
            self.formula_repository.relevant_confirmed(
                f"{asset.get('asset_type')} {asset.get('canonical_name') or ''}", limit=8
            )
            if self.formula_repository is not None else []
        )
        candidates: list[dict[str, Any]] = []
        for account in self.account_repository.list_accounts(int(group_id)):
            if not is_combat_account(account) or int(account.get("slot_no") or 0) == 5:
                continue
            if source_account_id and int(account["account_id"]) == int(source_account_id):
                # The source account already replaced this asset. KEEP is not a
                # valid default unless the user later decides to undo the change.
                continue
            snapshot = self.account_repository.get_latest_snapshot(int(account["account_id"]))
            if snapshot is None:
                continue
            identity = {
                **dict(snapshot.get("identity") or {}),
                **dict(snapshot.get("character") or {}),
            }
            identity.setdefault("team_duty", account.get("team_duty"))
            if str(asset.get("asset_type")) == "EQUIPMENT":
                compatibility = self.game_rule_repository.check_equipment_compatibility(
                    identity, state
                )
                if compatibility["status"] != "ALLOWED":
                    candidates.append(
                        {
                            "account_id": account["account_id"],
                            "slot_no": account.get("slot_no"),
                            "character_name": account.get("character_name"),
                            "eligible": False,
                            "compatibility": compatibility,
                            "reason": "角色造型、性别、种族或武器规则未通过",
                        }
                    )
                    continue
                current = next(
                    (
                        row for row in snapshot.get("equipment") or []
                        if str(row.get("slot") or "") == str(state.get("slot") or asset.get("slot_or_usage") or "")
                    ),
                    {},
                )
                comparison = self._numeric_improvement(state, current)
            elif str(asset.get("asset_type")) == "PET":
                compatibility = {"status": "ALLOWED", "evidence": [], "missing": []}
                current = {}
                comparison = self._pet_improvement(state, list(snapshot.get("pets") or []))
            elif str(asset.get("asset_type")) == "PET_EQUIPMENT":
                compatibility = {"status": "ALLOWED", "evidence": [], "missing": []}
                comparison = self._pet_equipment_improvement(
                    state,
                    list(snapshot.get("pet_equipment") or []),
                    list(snapshot.get("pets") or []),
                )
                current = comparison.get("current_pet_equipment") or {}
            else:
                compatibility = {"status": "UNKNOWN", "evidence": [], "missing": ["暂不支持该资产类型自动适配"]}
                current = {}
                comparison = {"deltas": {}, "positive_count": 0, "missing": compatibility["missing"]}
            role_score, role_reasons = self._team_role_score(
                str(identity.get("team_duty") or ""),
                str(account.get("role_position") or ""),
                comparison.get("deltas") or {},
            )
            numeric_score = float(comparison.get("positive_count") or 0) * 10
            score = 40 + role_score + numeric_score
            candidates.append(
                {
                    "account_id": account["account_id"],
                    "slot_no": account.get("slot_no"),
                    "character_name": account.get("character_name"),
                    "character_role": identity.get("character_role"),
                    "team_duty": identity.get("team_duty") or account.get("team_duty") or "未记录",
                    "snapshot_id": snapshot.get("snapshot_id"),
                    "eligible": True,
                    "score": score,
                    "compatibility": compatibility,
                    "current_asset": current,
                    "comparison": comparison,
                    "role_match_reasons": role_reasons,
                    "estimated_value_gain_wan": None,
                "valuation_status": "缺少已审核属性转价值公式时不计算账号价值提升",
                    "formula_ids": [
                        row.get("formula_id") for row in formula_rows if row.get("formula_id")
                    ],
                }
            )
        eligible = sorted(
            (row for row in candidates if row.get("eligible")),
            key=lambda row: float(row.get("score") or 0),
            reverse=True,
        )
        price_evidence: list[dict[str, Any]] = []
        if self.analysis_repository is not None:
            item_name = str(asset.get("canonical_name") or state.get("item_name") or state.get("pet_name") or "")
            price_evidence = [
                dict(row) for row in self.analysis_repository.list_price_records(limit=5000)
                if str(row.get("credibility_grade") or "C") != "D"
                and item_name
                and item_name in str(row.get("standard_name") or "")
            ][:20]
        recommendation = "TRANSFER" if eligible else "SELL"
        recommended = eligible[0] if eligible else None
        if not eligible and not price_evidence:
            recommendation = "WAREHOUSE"
        report_lines = [
            "《资产流转分析报告》",
            "",
            "【原资产】",
            f"asset_id：{asset.get('asset_id')}",
            f"名称：{asset.get('canonical_name') or state.get('item_name') or state.get('pet_name') or '未命名资产'}",
            f"原持有人：account_id:{source_account_id or '未记录'}",
            f"原属性：{state}",
            (
                f"基础属性库评价：{equipment_baseline.get('conclusion')}｜"
                f"equipment_knowledge_id:{'、'.join(str(value) for value in equipment_baseline.get('equipment_knowledge_ids') or [])}"
                if equipment_baseline else "基础属性库评价：未匹配"
            ),
            "",
            "【候选账号】",
        ]
        for row in candidates:
            report_lines.append(
                f"{row.get('slot_no')}号 {row.get('character_name')}｜"
                + (
                    f"可用｜职责{row.get('team_duty')}｜数字差值{(row.get('comparison') or {}).get('deltas') or '未记录'}"
                    if row.get("eligible") else f"已过滤｜{row.get('reason')}"
                )
            )
        report_lines.extend(("", "【推荐排序】"))
        if eligible:
            for index, row in enumerate(eligible[:3], start=1):
                report_lines.append(
                    f"{index}. {row.get('slot_no')}号{row.get('character_name')}｜"
                    f"比较分{row.get('score'):.1f}｜账号价值提升：无法根据现有已审核公式确定"
                )
        else:
            report_lines.append("没有通过合法性和数字比较的参战账号。")
        report_lines.extend(
            (
                "", "【推荐理由】",
                "先过滤无法使用角色，再综合团队职责与多项结构化数字；不按名称猜属性。",
                "", "【最终建议】",
                (
                    f"建议转移给{recommended.get('slot_no')}号{recommended.get('character_name')}，等待用户确认。"
                    if recommended else (
                        "当前五开无适配角色；有非D级价格证据，可进入人工出售判断。"
                        if price_evidence else "当前五开无适配角色且价格证据不足，先进入仓库备用。"
                    )
                ),
            )
        )
        report_text = "\n".join(report_lines)
        decision_id = self.runtime_repository.add_asset_allocation_decision(
            {
                "asset_id": str(asset["asset_id"]),
                "group_id": int(group_id),
                "source_account_id": source_account_id,
                "recommended_account_id": recommended.get("account_id") if recommended else None,
                "recommendation": recommendation,
                "candidate_comparisons": candidates,
                "price_evidence": [
                    {
                        "price_record_id": row.get("price_record_id"),
                        "price_amount": row.get("price_amount"),
                        "credibility_grade": row.get("credibility_grade"),
                        "observed_date": row.get("observed_date"),
                    }
                    for row in price_evidence
                ],
                "evidence": [
                    f"asset_id:{asset['asset_id']}",
                    *[
                        f"snapshot_id:{row['snapshot_id']}"
                        for row in eligible if row.get("snapshot_id")
                    ],
                    *[
                        f"price_record_id:{row['price_record_id']}"
                        for row in price_evidence if row.get("price_record_id")
                    ],
                    *[
                        f"formula_id:{row['formula_id']}"
                        for row in formula_rows if row.get("formula_id")
                    ],
                    *[
                        f"equipment_knowledge_id:{value}"
                        for value in equipment_baseline.get("equipment_knowledge_ids") or []
                    ],
                ],
                "report_text": report_text,
            }
        )
        return {
            "asset_allocation_decision_id": decision_id,
            "asset_id": str(asset["asset_id"]),
            "recommendation": recommendation,
            "recommended_account": recommended,
            "candidates": candidates,
            "equipment_baseline": equipment_baseline,
            "price_evidence": price_evidence,
            "report_text": report_text,
            "automatic_action": False,
        }

    @staticmethod
    def _numeric_improvement(candidate: Mapping[str, Any], current: Mapping[str, Any]) -> dict[str, Any]:
        deltas: dict[str, float] = {}
        missing: list[str] = []
        for field in NUMERIC_FIELDS:
            candidate_value = candidate.get(field)
            current_value = current.get(field)
            if candidate_value in (None, "") or current_value in (None, ""):
                continue
            deltas[field] = float(candidate_value) - float(current_value)
        if not deltas:
            missing.append("候选资产与当前装备缺少可比较的同名数字属性")
        return {"deltas": deltas, "missing": missing, "positive_count": sum(value > 0 for value in deltas.values())}

    def recommend_asset(self, team_asset_id: int, group_id: int) -> dict[str, Any]:
        asset = self.runtime_repository.get_team_asset(int(team_asset_id))
        if asset is None:
            raise ValueError("团队资产不存在")
        if int(asset["group_id"]) != int(group_id):
            raise ValueError("团队资产不属于当前五开")
        candidates: list[dict[str, Any]] = []
        for account in self.account_repository.list_accounts(int(group_id)):
            if not is_combat_account(account):
                continue
            snapshot = self.account_repository.get_latest_snapshot(int(account["account_id"]))
            if snapshot is None:
                continue
            character = {**(snapshot.get("identity") or {}), **(snapshot.get("character") or {})}
            item = dict(asset["attributes"])
            item.setdefault("slot", asset.get("slot"))
            item.setdefault("item_name", asset.get("item_name"))
            compatibility = (
                self.game_rule_repository.check_equipment_compatibility(character, item)
                if asset["asset_type"] == "EQUIPMENT"
                else {"status": "ALLOWED", "conclusion": "宝宝资产无人物武器/性别限制", "evidence": [], "missing": [], "blockers": []}
            )
            if compatibility["status"] == "BLOCKED":
                candidates.append(
                    {"account": account, "snapshot_id": snapshot["snapshot_id"], "eligible": False,
                     "score": -100, "compatibility": compatibility, "comparison": {}}
                )
                continue
            current = next(
                (row for row in snapshot.get("equipment") or [] if row.get("slot") == asset.get("slot")),
                {},
            )
            comparison = self._numeric_improvement(item, current) if asset["asset_type"] == "EQUIPMENT" else {
                "deltas": {}, "missing": ["宝宝用途、技能、资质需逐项比较"], "positive_count": 0,
            }
            score = comparison["positive_count"] * 10
            if compatibility["status"] == "ALLOWED":
                score += 30
            candidates.append(
                {"account": account, "snapshot_id": snapshot["snapshot_id"], "eligible": compatibility["status"] == "ALLOWED",
                 "score": score, "compatibility": compatibility, "comparison": comparison}
            )
        eligible = [row for row in candidates if row["eligible"]]
        recommended = max(eligible, key=lambda row: row["score"]) if eligible else None
        sale_value = asset.get("estimated_sale_value_wan")
        if recommended is None:
            decision = "没有已通过规则且资料完整的推荐账号；保留闲置或核价出售。"
        elif recommended["comparison"].get("deltas"):
            decision = "存在规则允许且有数字提升的账号，可进入人工分配确认。"
        else:
            decision = "规则允许，但数字提升资料不足；当前资料不足，无法确定分配优于出售。"
        notes = decision + (
            f" 已记录出售估值{sale_value}万游戏币，必须与自用提升比较。"
            if sale_value is not None else " 尚无出售估值，不能把仓库资产当作免费资源。"
        )
        self.runtime_repository.update_asset_recommendation(
            int(team_asset_id),
            recommended_account_id=(int(recommended["account"]["account_id"]) if recommended else None),
            rule_status=(recommended["compatibility"]["status"] if recommended else "UNKNOWN"),
            rule_evidence=(recommended["compatibility"].get("evidence") if recommended else []),
            notes=notes,
        )
        return {
            "team_asset_id": int(team_asset_id),
            "item": asset,
            "current_status": asset["status"],
            "recommended_account": recommended["account"] if recommended else None,
            "reason": decision,
            "candidates": candidates,
            "other_option": "出售前先补充A级成交或B级摆摊样本；没有价格证据不得精确估值。",
            "sale_value_wan": sale_value,
        }
