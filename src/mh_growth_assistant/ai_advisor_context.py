from __future__ import annotations

import copy
import hashlib
import json
import threading
from datetime import date, datetime
from typing import Any, Mapping, Sequence


AI_ADVISOR_CONTEXT_VERSION = "AI_ADVISOR_CONTEXT_V1"


def _known(value: Any) -> bool:
    return value not in (None, "", [], {})


def _score_grade(score: int, *, efficiency: bool = False) -> str:
    if efficiency:
        if score >= 90:
            return "S"
        if score >= 75:
            return "A"
        if score >= 60:
            return "B"
        return "C"
    if score >= 90:
        return "优"
    if score >= 75:
        return "良"
    if score >= 60:
        return "中"
    return "差"


def _account_scoped_text(text: Any, row: Mapping[str, Any]) -> str:
    """Keep account-specific advice identifiable in compact UI summaries."""
    value = str(text or "").strip()
    slot = row.get("account_slot") or row.get("slot_no")
    name = str(row.get("account_name") or row.get("character_name") or "").strip()
    if slot in (None, "") and not name:
        return value
    label = f"{slot}号" if slot not in (None, "") else ""
    if name:
        label = f"{label} {name}".strip()
    if (slot not in (None, "") and f"{slot}号" in value) or (name and name in value):
        return value
    return f"{label}：{value}" if value else label


def _bounded_text(value: Any, limit: int = 180) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit] + ("…" if len(text) > limit else "")


class AIAdvisorContextService:
    """Read-only orchestrator joining the existing advisor modules.

    The service owns no facts and creates no second analysis database.  It
    turns the current outputs of StructuredAccountAPI, DailyDecisionService,
    the investment dashboard, the dynamic growth route and the confirmed user
    profile into one bounded context packet.
    """

    def __init__(
        self,
        repository,
        structured_account_api,
        daily_decision_service,
        behavior_profile_service,
        *,
        growth_route_planner=None,
        investment_dashboard_service=None,
        china_user_decision_profile=None,
        long_term_memory_service=None,
    ) -> None:
        self.repository = repository
        self.structured_account_api = structured_account_api
        self.daily_decision_service = daily_decision_service
        self.behavior_profile_service = behavior_profile_service
        self.growth_route_planner = growth_route_planner
        self.investment_dashboard_service = investment_dashboard_service
        self.china_user_decision_profile = china_user_decision_profile
        self.long_term_memory_service = long_term_memory_service
        self._cache: dict[int, tuple[str, str, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def invalidate(self, group_id: int | None = None) -> int:
        with self._lock:
            if group_id is None:
                count = len(self._cache)
                self._cache.clear()
                return count
            return int(self._cache.pop(int(group_id), None) is not None)

    def _source_signature(self, group_id: int) -> str:
        accounts = self.repository.list_accounts(int(group_id))
        snapshots = []
        for account in accounts:
            current = self.repository.get_latest_snapshot(int(account["account_id"])) or {}
            snapshots.append(
                {
                    "account_id": int(account["account_id"]),
                    "snapshot_id": current.get("snapshot_id"),
                    "updated_at": current.get("confirmed_at") or current.get("created_at"),
                }
            )
        investments = self.repository.list_investments(int(group_id))
        profiles = self.behavior_profile_service.analysis_context_summary(int(group_id))
        analysis_repository = getattr(self.behavior_profile_service, "repository", None)
        personal_experiences = (
            analysis_repository.list_personal_experiences(
                int(group_id), statuses=("CONFIRMED",), limit=50
            )
            if analysis_repository is not None
            and hasattr(analysis_repository, "list_personal_experiences")
            else []
        )
        confirmed_error_cases = (
            analysis_repository.list_ai_error_cases(
                int(group_id), statuses=("CONFIRMED",), limit=50
            )
            if analysis_repository is not None
            and hasattr(analysis_repository, "list_ai_error_cases")
            else []
        )
        try:
            changes = self.repository.list_realtime_updates(group_id=int(group_id), limit=1)
        except Exception:
            changes = []
        payload = {
            "group": self.repository.get_group(int(group_id)) or {},
            "snapshots": snapshots,
            "latest_investment": (
                investments[0].get("investment_id") if investments else None
            ),
            "latest_change": (
                changes[0].get("realtime_update_id") if changes else None
            ),
            "profiles": [
                (row.get("profile_id"), row.get("updated_time"), row.get("status"))
                for row in profiles.get("profiles") or []
            ],
            "personal_experiences": [
                (row.get("experience_id"), row.get("updated_at"), row.get("status"))
                for row in personal_experiences
            ],
            "confirmed_error_cases": [
                (row.get("error_case_id"), row.get("updated_at"), row.get("status"))
                for row in confirmed_error_cases
            ],
            "decision_profile_signature": getattr(
                self.china_user_decision_profile, "source_signature", ""
            ),
            "long_term_memory_signature": (
                self.long_term_memory_service._source_signature(int(group_id))
                if self.long_term_memory_service is not None
                and hasattr(self.long_term_memory_service, "_source_signature")
                else ""
            ),
        }
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _equipment_score(account: Mapping[str, Any]) -> dict[str, Any]:
        items = [dict(row) for row in account.get("equipment") or []]
        numeric_keys = (
            "damage_stat", "hit_stat", "defense_stat", "hp_stat", "mp_stat",
            "spirit_stat", "speed_stat", "spell_damage_stat", "gem_level", "hole_count",
        )
        numeric_items = sum(
            any(_known(row.get(key)) for key in numeric_keys) for row in items
        )
        slot_score = min(len(items), 6) / 6 * 60
        numeric_score = (numeric_items / len(items) * 40) if items else 0
        score = round(slot_score + numeric_score)
        return {
            "score": score,
            "grade": _score_grade(score),
            "recorded_count": len(items),
            "numeric_item_count": numeric_items,
            "basis": "当前装备部位覆盖率与可比较数字覆盖率；不代表战斗力或市场价格",
        }

    @staticmethod
    def _pet_score(account: Mapping[str, Any]) -> dict[str, Any]:
        pets = [dict(row) for row in account.get("pets") or []]
        if not pets:
            return {
                "score": 0,
                "grade": "差",
                "recorded_count": 0,
                "known_fields": 0,
                "basis": "未记录当前宝宝；只表示决策资料不足",
            }
        primary = pets[0]
        keys = (
            "pet_name", "pet_level", "growth", "attack_qualification",
            "defense_qualification", "health_qualification", "mana_qualification",
            "speed_qualification", "skill_count", "skills_summary", "purpose",
        )
        known_fields = sum(_known(primary.get(key)) for key in keys)
        base = round(known_fields / len(keys) * 85)
        pet_equipment_bonus = 15 if account.get("pet_equipment") else 0
        score = min(100, base + pet_equipment_bonus)
        return {
            "score": score,
            "grade": _score_grade(score),
            "recorded_count": len(pets),
            "known_fields": known_fields,
            "basis": "主宠关键字段与宠物装备覆盖率；不根据名称猜战斗价值",
        }

    @staticmethod
    def _team_efficiency_score(combat_accounts: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        checks = 0
        known = 0
        gaps: list[str] = []
        for account in combat_accounts:
            label = f"{account.get('slot_no')}号{account.get('character_name') or ''}"
            character = dict(account.get("character") or {})
            rows = (
                ("快照", account.get("snapshot_id")),
                ("等级", character.get("level")),
                ("速度", character.get("speed")),
                ("装备", account.get("equipment")),
                ("宝宝", account.get("pets")),
                ("修炼", account.get("cultivation")),
            )
            for name, value in rows:
                checks += 1
                if _known(value):
                    known += 1
                else:
                    gaps.append(f"{label}缺{name}")
        score = round(known / checks * 100) if checks else 0
        return {
            "score": score,
            "grade": _score_grade(score, efficiency=True),
            "known_checks": known,
            "total_checks": checks,
            "gaps": gaps[:8],
            "basis": "复用账号全景的五开资料准备度口径：快照、等级、速度、装备、宝宝、修炼",
        }

    @staticmethod
    def _compact_account_advice(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "account_id": row.get("account_id"),
            "slot_no": row.get("slot_no"),
            "character_name": row.get("character_name"),
            "auxiliary": bool(row.get("auxiliary")),
            "position": row.get("position"),
            "stage": row.get("stage"),
            "advantages": list(row.get("advantages") or [])[:3],
            "shortfalls": list(row.get("shortfalls") or [])[:3],
            "priority": row.get("priority"),
            "equipment": [dict(item) for item in list(row.get("equipment") or [])[:3]],
            "pets": [dict(item) for item in list(row.get("pets") or [])[:2]],
            "cultivation": [
                dict(item) for item in list(row.get("cultivation") or [])
                if item.get("priority") in {"高", "中"}
            ][:4],
            "evidence": list(row.get("evidence") or [])[:6],
        }

    def _recent_changes(self, group_id: int) -> dict[str, Any]:
        try:
            changes = self.repository.list_realtime_updates(group_id=int(group_id), limit=8)
        except Exception:
            changes = []
        investments = self.repository.list_investments(int(group_id))[:8]
        return {
            "fact_updates": [
                {
                    "realtime_update_id": row.get("realtime_update_id"),
                    "account_id": row.get("account_id"),
                    "operation_type": row.get("operation_type"),
                    "confirmed_at": row.get("confirmed_at"),
                    "summary": _bounded_text(
                        row.get("confirmed_changes") or row.get("original_text")
                    ),
                }
                for row in changes[:5]
            ],
            "investments": [
                {
                    "investment_id": row.get("investment_id"),
                    "account_id": row.get("account_id"),
                    "target_name": row.get("target_name"),
                    "investment_date": row.get("investment_date"),
                    "game_coin_cost": row.get("game_coin_cost"),
                }
                for row in investments[:5]
            ],
        }

    def _build_base(
        self,
        group_id: int,
        signature: str,
        *,
        daily_payload: Mapping[str, Any] | None = None,
        route_payload: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.structured_account_api.begin_request()
        bundle = self.structured_account_api.get_team_bundle(int(group_id))
        daily = (
            copy.deepcopy(dict(daily_payload))
            if daily_payload is not None
            else self.daily_decision_service.build(int(group_id))
        )
        team = dict(daily.get("team_growth_advice") or {})
        account_advice = [
            self._compact_account_advice(row)
            for row in daily.get("account_growth_advice") or []
        ]
        combat_accounts = [dict(row) for row in bundle.get("combat_accounts") or []]
        auxiliary_accounts = [dict(row) for row in bundle.get("auxiliary_accounts") or []]
        route = (
            copy.deepcopy(dict(route_payload))
            if route_payload is not None
            else (
                self.growth_route_planner.build(int(group_id))
                if self.growth_route_planner is not None
                else {}
            )
        )
        dashboard = (
            self.investment_dashboard_service.build(int(group_id))
            if self.investment_dashboard_service is not None
            else {}
        )
        profiles = self.behavior_profile_service.analysis_context_summary(int(group_id))
        long_term_memory = (
            self.long_term_memory_service.build(int(group_id))
            if self.long_term_memory_service is not None
            else {}
        )
        analysis_repository = getattr(self.behavior_profile_service, "repository", None)
        personal_experiences = (
            analysis_repository.list_personal_experiences(
                int(group_id), statuses=("CONFIRMED",), limit=20
            )
            if analysis_repository is not None
            and hasattr(analysis_repository, "list_personal_experiences")
            else []
        )
        confirmed_error_cases = (
            analysis_repository.list_ai_error_cases(
                int(group_id), statuses=("CONFIRMED",), limit=12
            )
            if analysis_repository is not None
            and hasattr(analysis_repository, "list_ai_error_cases")
            else []
        )
        efficiency = self._team_efficiency_score(combat_accounts)
        equipment_scores = [
            {
                "account_id": row.get("account_id"),
                "slot_no": row.get("slot_no"),
                **self._equipment_score(row),
            }
            for row in combat_accounts
        ]
        pet_scores = [
            {
                "account_id": row.get("account_id"),
                "slot_no": row.get("slot_no"),
                **self._pet_score(row),
            }
            for row in combat_accounts
        ]
        data_health = dict(dashboard.get("data_health") or team.get("data_health") or {})
        health_score = int(data_health.get("score") or 0)
        maximum = dict(team.get("maximum_shortfall") or {})
        core_issue = str(
            maximum.get("reason")
            or maximum.get("direction")
            or (daily.get("daily_inspection") or {}).get("current_max_issue", {}).get("reason")
            or "尚未从确认事实形成可排序短板"
        )
        if maximum:
            core_issue = _account_scoped_text(core_issue, maximum)
        recommendations = [
            {
                "project": str(row.get("direction") or f"{row.get('slot_no')}号继续核对"),
                "reason": str(row.get("reason") or "来自最新确认事实的成长方向"),
                "account_slot": row.get("slot_no"),
                "account_name": row.get("account_name"),
                "source": "DailyDecisionService",
            }
            for row in team.get("top_directions") or []
        ]
        for focus in route.get("focuses") or []:
            if len(recommendations) >= 3:
                break
            recommendations.append(
                {
                    "project": str(focus),
                    "reason": "来自DynamicGrowthRoutePlanner的当前阶段缺口",
                    "source": "DynamicGrowthRoutePlanner",
                }
            )
        fallbacks = (
            ("先确认关键缺失数字", "资料缺失只作为补录建议，不当成账号能力缺陷"),
            ("保护运营游戏币", "没有明确成本和数字提升时不做高投入采购"),
            ("事实变化后重新分析", "新快照会使旧摘要失效并自动重建"),
        )
        for project, reason in fallbacks:
            if len(recommendations) >= 3:
                break
            recommendations.append(
                {"project": project, "reason": reason, "source": AI_ADVISOR_CONTEXT_VERSION}
            )
        recommendations = self.behavior_profile_service.apply_advice_ordering(
            recommendations[:3], profiles
        )
        risks = list((daily.get("daily_inspection") or {}).get("risk_reminders") or [])
        if data_health.get("pending_conflicts"):
            risks.append(f"有{data_health['pending_conflicts']}项资料冲突待确认")
        if data_health.get("stale_price_count"):
            risks.append(f"有{data_health['stale_price_count']}条价格样本已超过90天")
        if not risks:
            risks.append("暂无由当前确认事实触发的高风险提醒")
        not_recommended = [
            str(team.get("stay_level_decision") or "没有同等级攻略依据时不跨级培养"),
            "不要根据装备或宝宝名称猜属性、价格和收益",
            "不要一次性占满运营游戏币，也不默认投入人民币",
        ]
        current_stage = str(team.get("stage") or daily.get("stage") or "当前事实确认期")
        group = self.repository.get_group(int(group_id)) or {}
        return {
            "context_type": AI_ADVISOR_CONTEXT_VERSION,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "analysis_date": date.today().isoformat(),
            "source_signature": signature,
            "group": {
                "group_id": int(group_id),
                "group_name": group.get("group_name"),
                "server_name": group.get("server_name"),
                "strategic_goal": group.get("strategic_goal") or "SELL_GROWTH",
            },
            "account_facts": {
                "account_count": bundle.get("account_count"),
                "combat_account_count": len(combat_accounts),
                "auxiliary_account_count": len(auxiliary_accounts),
                "snapshot_ids": [
                    int(row["snapshot_id"])
                    for row in [*combat_accounts, *auxiliary_accounts]
                    if row.get("snapshot_id")
                ],
                "confirmed_field_count": sum(
                    int(row.get("confirmed_field_count") or 0)
                    for row in [*combat_accounts, *auxiliary_accounts]
                ),
                "api_chain": list(bundle.get("api_chain") or []),
            },
            "current_growth_stage": current_stage,
            "five_account_efficiency": efficiency,
            "maximum_shortfall": core_issue,
            "equipment_scores": equipment_scores,
            "pet_scores": pet_scores,
            "account_value_analysis": {
                "total_value_yuan": dashboard.get("total_value_yuan"),
                "valued_accounts": dashboard.get("valued_accounts"),
                "recent_value_change_yuan": dashboard.get("recent_value_change_yuan"),
                "basis": "只使用人工账号价值记录；没有记录时保持未记录",
            },
            "investment_analysis": {
                "cash_flow": dashboard.get("cash_flow") or {},
                "warehouse_assets": dashboard.get("warehouse_assets") or {},
                "latest_advice": dashboard.get("investment_advice") or team.get("cash_flow"),
                "policy": "游戏币自循环、零人民币优先、保护运营现金流",
            },
            "confirmed_user_profile": profiles,
            "long_term_memory_center": {
                "version": long_term_memory.get("version"),
                "source_signature": long_term_memory.get("source_signature"),
                "confirmed_context": copy.deepcopy(
                    dict(long_term_memory.get("confirmed_context") or {})
                ),
                "candidate_count": int(
                    (long_term_memory.get("candidates") or {}).get("count") or 0
                ),
                "policy": copy.deepcopy(dict(long_term_memory.get("policy") or {})),
            },
            "confirmed_personal_experience": [
                {
                    "experience_id": row.get("experience_id"),
                    "title": _bounded_text(row.get("title"), 100),
                    "content": _bounded_text(row.get("content"), 240),
                    "category": row.get("category"),
                    "source": row.get("source"),
                }
                for row in personal_experiences
            ],
            "confirmed_error_cases": [
                {
                    "error_case_id": row.get("error_case_id"),
                    "question": _bounded_text(row.get("question"), 120),
                    "user_correction": _bounded_text(row.get("user_correction"), 220),
                    "final_result": _bounded_text(row.get("final_result"), 220),
                    "error_category": row.get("error_category"),
                }
                for row in confirmed_error_cases
            ],
            "long_term_goal": {
                "strategic_goal": group.get("strategic_goal") or "SELL_GROWTH",
                "target_level": route.get("target_level"),
                "target_label": route.get("target_label") or "待用户确认",
                "goal_source": route.get("goal_source") or "账号战略目标",
            },
            "recent_changes": self._recent_changes(int(group_id)),
            "risk_reminders": list(dict.fromkeys(str(row) for row in risks))[:6],
            "active_growth_management": {
                "team_growth_advice": team,
                "account_growth_advice": account_advice,
                "dynamic_growth_route": {
                    key: route.get(key)
                    for key in (
                        "current_team_level", "target_level", "target_label", "goal_source",
                        "one_month", "three_months", "long_term", "focuses",
                        "source_documents", "source_signature",
                    )
                },
            },
            "daily_advisor_summary": {
                "health_score": health_score,
                "health_grade": _score_grade(health_score),
                "efficiency_score": efficiency["score"],
                "efficiency_grade": efficiency["grade"],
                "current_max_issue": core_issue,
                "recommendations": recommendations[:3],
                "not_recommended": not_recommended[:3],
                "important_reminders": list(dict.fromkeys(str(row) for row in risks))[:3],
            },
            "module_trace": [
                {"module": "AI大脑稳定性P0", "called": True, "output": "当前事实与受限上下文"},
                {"module": "账号价值分析模型", "called": True, "output": "account_value_analysis"},
                {"module": "装备投资分析模型", "called": True, "output": "equipment_scores"},
                {"module": "召唤兽投资分析模型", "called": True, "output": "pet_scores"},
                {"module": "五开效率分析模型", "called": True, "output": "five_account_efficiency"},
                {"module": "AI主动成长管理模型", "called": True, "output": "active_growth_management"},
                {
                    "module": "用户行为画像系统",
                    "called": True,
                    "output": f"confirmed_profiles={profiles.get('profile_count', 0)}",
                },
                {
                    "module": "V8长期记忆中心",
                    "called": self.long_term_memory_service is not None,
                    "output": (
                        "confirmed_only; candidates="
                        f"{int((long_term_memory.get('candidates') or {}).get('count') or 0)}"
                    ),
                },
                {
                    "module": "AI错误学习2.0",
                    "called": True,
                    "output": f"confirmed_cases={len(confirmed_error_cases)}",
                },
            ],
            "safety_policy": {
                "read_only": True,
                "full_database_loaded": False,
                "facts_mutated": False,
                "profile_scope": "只影响建议排序、表达方式和提醒优先级",
                "scores_scope": "装备与宝宝分数表示可比较资料覆盖率，不是战力、价格或收益",
            },
        }

    def build(
        self,
        group_id: int,
        *,
        question: str = "",
        route_type: str = "TEAM_ANALYSIS",
        force: bool = False,
        daily_payload: Mapping[str, Any] | None = None,
        route_payload: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        group_id = int(group_id)
        today = date.today().isoformat()
        signature = self._source_signature(group_id)
        with self._lock:
            cached = self._cache.get(group_id)
            if (
                not force
                and cached is not None
                and cached[0] == today
                and cached[1] == signature
            ):
                base = copy.deepcopy(cached[2])
                cache_hit = True
            else:
                base = self._build_base(
                    group_id,
                    signature,
                    daily_payload=daily_payload,
                    route_payload=route_payload,
                )
                self._cache[group_id] = (today, signature, copy.deepcopy(base))
                cache_hit = False

        china_profile: dict[str, Any] = {}
        if self.china_user_decision_profile is not None:
            china_profile = self.china_user_decision_profile.build(
                question=question,
                context={
                    "group": base.get("group") or {},
                    "strategic_goal": (base.get("group") or {}).get("strategic_goal"),
                    "game_coin_cycle": {
                        "default_cash_policy": (
                            base.get("investment_analysis") or {}
                        ).get("policy")
                    },
                    "confirmed_user_profile": base.get("confirmed_user_profile") or {},
                },
            )
            base["module_trace"].insert(
                1,
                {
                    "module": "中国用户决策思维层",
                    "called": True,
                    "output": (
                        f"{china_profile.get('profile_name')}｜"
                        f"sources={china_profile.get('source_count', 0)}｜"
                        f"rules={china_profile.get('rule_count', 0)}"
                    ),
                },
            )
        base["china_user_decision_profile"] = china_profile
        base["decision_style_context"] = dict(
            china_profile.get("decision_style_context") or {}
        )
        module_focus = {
            "TEAM_ANALYSIS": ["五开效率分析模型", "AI主动成长管理模型", "用户行为画像系统"],
            "INVESTMENT_ANALYSIS": ["账号价值分析模型", "装备投资分析模型", "召唤兽投资分析模型", "用户行为画像系统"],
            "INVESTMENT": ["账号价值分析模型", "装备投资分析模型", "召唤兽投资分析模型", "用户行为画像系统"],
            "EQUIPMENT_DECISION": ["装备投资分析模型", "五开效率分析模型", "用户行为画像系统"],
            "PET_DECISION": ["召唤兽投资分析模型", "五开效率分析模型", "用户行为画像系统"],
            "ACCOUNT": ["AI主动成长管理模型", "用户行为画像系统"],
        }.get(str(route_type or ""), ["AI大脑稳定性P0"])
        base["question_projection"] = {
            "route_type": str(route_type or "TEAM_ANALYSIS"),
            "question": _bounded_text(question, 240),
            "module_focus": module_focus,
        }
        model_module_map = {
            "TEAM_ANALYSIS": (
                "FiveAccountEfficiencyModel", "DailyDecisionService",
                "DynamicGrowthRoutePlanner", "UserBehaviorProfileService",
            ),
            "INVESTMENT_ANALYSIS": (
                "AccountValueModel", "EquipmentInvestmentModel", "PetInvestmentModel",
                "UserBehaviorProfileService",
            ),
            "INVESTMENT": (
                "AccountValueModel", "EquipmentInvestmentModel", "PetInvestmentModel",
                "UserBehaviorProfileService",
            ),
            "EQUIPMENT_DECISION": (
                "EquipmentInvestmentModel", "FiveAccountEfficiencyModel",
                "UserBehaviorProfileService",
            ),
            "PET_DECISION": (
                "PetInvestmentModel", "PetSkillValueModel", "FiveAccountEfficiencyModel",
                "UserBehaviorProfileService",
            ),
            "ACCOUNT": (
                "AccountValueModel", "DailyDecisionService", "UserBehaviorProfileService",
            ),
        }
        knowledge = getattr(self.daily_decision_service, "knowledge_repository", None)
        rules_loader = getattr(knowledge, "model_design_rules", None)
        library = getattr(knowledge, "model_design_library", None)
        model_rules: list[dict[str, Any]] = []
        coverage: dict[str, Any] = {}
        if callable(rules_loader):
            try:
                model_rules = [
                    {
                        "model_rule_reference_id": row.get("model_rule_reference_id"),
                        "document_id": row.get("document_id"),
                        "document_name": row.get("document_name"),
                        "version": row.get("version"),
                        "related_module": row.get("related_module"),
                        "rule_type": row.get("rule_type"),
                        "rule_text": _bounded_text(row.get("rule_text"), 220),
                        "status": row.get("status"),
                        "executable": bool(row.get("executable")),
                    }
                    for row in rules_loader(
                        model_module_map.get(str(route_type or ""), ("AIAdvisorContextService",)),
                        limit=18,
                    )
                ]
            except Exception:
                model_rules = []
        if library is not None and hasattr(library, "coverage"):
            try:
                raw_coverage = dict(library.coverage() or {})
                coverage = {
                    "library_type": raw_coverage.get("library_type"),
                    "document_count": raw_coverage.get("document_count"),
                    "covered_categories": raw_coverage.get("covered_categories"),
                    "rule_reference_count": raw_coverage.get("rule_reference_count"),
                    "document_ids": [
                        row.get("document_id") for row in raw_coverage.get("documents") or []
                    ],
                }
            except Exception:
                coverage = {}
        base["model_design_library"] = {
            **coverage,
            "route_modules": list(
                model_module_map.get(str(route_type or ""), ("AIAdvisorContextService",))
            ),
            "rules": model_rules,
            "policy": "原始设计只用于解释；结构化引用不可直接执行，计算仍由已审核公式和代码模型完成",
        }
        base["module_trace"].append(
            {
                "module": "AI_MODEL_DESIGN_LIBRARY",
                "called": True,
                "output": f"documents={coverage.get('document_count', 0)}; rules={len(model_rules)}",
            }
        )
        base["cache"] = {
            "daily_cache_hit": cache_hit,
            "signature_bound": True,
            "auto_invalidates_on_fact_or_profile_change": True,
        }
        return base


def format_daily_advisor_summary(context: Mapping[str, Any]) -> str:
    summary = dict(context.get("daily_advisor_summary") or {})
    recommendations = list(summary.get("recommendations") or [])[:3]
    lines = [
        "【今日账号状态】",
        f"健康等级：{summary.get('health_grade') or '待确认'}（{summary.get('health_score') or 0}）",
        f"效率等级：{summary.get('efficiency_grade') or '待确认'}（{summary.get('efficiency_score') or 0}）",
        "",
        "【当前最大问题】",
        str(summary.get("current_max_issue") or "尚未形成可排序短板"),
        "",
        "【今日建议】",
    ]
    for index, row in enumerate(recommendations, 1):
        project = str(row.get("project") or "待确认").strip()
        reason = str(row.get("reason") or "").strip()
        scoped_project = _account_scoped_text(project, row)
        if not reason or reason == project or reason == scoped_project:
            lines.append(f"{index}. {scoped_project}")
        else:
            lines.append(f"{index}. {scoped_project}｜原因：{reason}")
    if not recommendations:
        lines.append("当前没有来自确认事实的建议。")
    lines.extend(
        [
            "",
            "【暂不建议】",
            "；".join(str(row) for row in summary.get("not_recommended") or [])
            or "没有确认依据时不做高投入调整",
            "",
            "【重要提醒】",
            "；".join(str(row) for row in summary.get("important_reminders") or [])
            or "暂无由确认事实触发的提醒",
        ]
    )
    return "\n".join(lines)
