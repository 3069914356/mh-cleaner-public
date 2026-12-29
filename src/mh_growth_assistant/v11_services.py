from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any


def _has_value(value: Any) -> bool:
    return value not in (None, "", [], {})


def _date_value(value: Any) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text[:10]).date()
    except ValueError:
        return None


class DataHealthService:
    """Explainable data quality score; it never represents account value."""

    def __init__(self, account_repository, analysis_repository, runtime_repository):
        self.account_repository = account_repository
        self.analysis_repository = analysis_repository
        self.runtime_repository = runtime_repository

    def evaluate(self, group_id: int, *, today: date | None = None) -> dict[str, Any]:
        today = today or date.today()
        accounts = self.account_repository.list_accounts(int(group_id))
        checked = present = 0
        missing: list[str] = []
        anomalies: list[str] = []
        snapshot_ids: list[int] = []
        for account in accounts:
            snapshot = self.account_repository.get_latest_snapshot(int(account["account_id"]))
            label = f"{account.get('slot_no')}号{account.get('character_name') or ''}"
            if snapshot is None:
                checked += 6
                missing.append(f"{label}缺少当前确认快照")
                continue
            snapshot_ids.append(int(snapshot["snapshot_id"]))
            identity = snapshot.get("identity") or {}
            character = snapshot.get("character") or {}
            is_auxiliary = "辅助" in str(account.get("account_type") or "")
            checks = [
                ("等级", character.get("level")),
                ("门派", identity.get("sect") or account.get("sect")),
                ("人物数字", next((character.get(k) for k in ("damage", "spell_damage", "fixed_damage", "speed", "defense") if _has_value(character.get(k))), None)),
                ("装备", snapshot.get("equipment")),
                ("宝宝", True if is_auxiliary else snapshot.get("pets")),
                ("修炼", True if is_auxiliary else snapshot.get("cultivation")),
            ]
            for field, value in checks:
                checked += 1
                if _has_value(value):
                    present += 1
                else:
                    missing.append(f"{label}缺{field}")
            for section in ("character", "resources"):
                for key, value in (snapshot.get(section) or {}).items():
                    if isinstance(value, (int, float)) and value < 0:
                        anomalies.append(f"{label}.{section}.{key}为负数")

        prices = self.analysis_repository.list_price_records(limit=5000)
        active_non_budget = [
            row for row in prices
            if row.get("status") == "ACTIVE" and str(row.get("credibility_grade") or "C") != "D"
        ]
        stale_before = today - timedelta(days=90)
        stale_price_count = sum(
            1 for row in active_non_budget
            if _date_value(row.get("observed_date")) is not None
            and _date_value(row.get("observed_date")) < stale_before
        )
        pending_conflicts = len(self.runtime_repository.list_sync_conflicts("PENDING"))
        base_score = round((present / checked) * 100) if checked else 0
        penalty = min(20, pending_conflicts * 2 + len(anomalies) * 5)
        score = max(0, base_score - penalty)
        return {
            "score": score,
            "completeness": base_score,
            "checked_fields": checked,
            "present_fields": present,
            "missing": missing,
            "anomalies": anomalies,
            "pending_conflicts": pending_conflicts,
            "stale_price_count": stale_price_count,
            "snapshot_ids": snapshot_ids,
            "basis": "账号当前快照字段完整度，扣除未确认冲突和异常数据；过期价格单独提示。",
        }


class InvestmentDashboardService:
    def __init__(self, account_repository, analysis_repository, runtime_repository):
        self.account_repository = account_repository
        self.analysis_repository = analysis_repository
        self.runtime_repository = runtime_repository
        self.health_service = DataHealthService(
            account_repository, analysis_repository, runtime_repository
        )

    def build(self, group_id: int) -> dict[str, Any]:
        accounts = self.account_repository.list_accounts(int(group_id))
        current_value_yuan = 0.0
        valued_accounts = 0
        value_change_yuan = 0.0
        changed_accounts = 0
        game_coin_wan = reserve_coin_wan = 0.0
        resource_accounts = 0
        for account in accounts:
            values = self.account_repository.list_account_values(int(account["account_id"]))
            if values:
                current_value_yuan += float(values[0].get("total_value_yuan") or 0)
                valued_accounts += 1
                if len(values) >= 2:
                    value_change_yuan += float(values[0].get("total_value_yuan") or 0) - float(
                        values[1].get("total_value_yuan") or 0
                    )
                    changed_accounts += 1
            snapshot = self.account_repository.get_latest_snapshot(int(account["account_id"]))
            resources = (snapshot or {}).get("resources") or {}
            if _has_value(resources.get("game_coin_wan")) or _has_value(resources.get("reserve_coin_wan")):
                resource_accounts += 1
                game_coin_wan += float(resources.get("game_coin_wan") or 0)
                reserve_coin_wan += float(resources.get("reserve_coin_wan") or 0)

        assets = self.runtime_repository.list_team_assets(int(group_id), limit=5000)
        asset_values = {"LIQUID": 0.0, "RESERVE": 0.0, "CONSUMABLE": 0.0}
        for asset in assets:
            asset_values.setdefault(str(asset.get("liquidity_class") or "RESERVE"), 0.0)
            asset_values[str(asset.get("liquidity_class") or "RESERVE")] += float(
                asset.get("estimated_sale_value_wan") or 0
            )
        advice = ""
        for run in self.analysis_repository.list_analysis_runs(int(group_id), limit=20):
            if str(run.get("status") or "") != "COMPLETED":
                continue
            detail = self.analysis_repository.get_analysis_run(int(run["analysis_run_id"])) or {}
            output = detail.get("final_output") or {}
            plans = output.get("plans") or []
            plan_a = next((row for row in plans if row.get("plan_code") == "A"), None)
            if plan_a:
                advice = str(plan_a.get("summary") or "")
                if not advice and plan_a.get("steps"):
                    advice = str(plan_a["steps"][0].get("action") or "")
            if advice:
                advice = f"{advice}（analysis_run_id:{run['analysis_run_id']}）"
                break
        if not advice:
            decisions = self.analysis_repository.list_user_decisions(int(group_id), limit=1)
            advice = (
                f"最近反馈：{decisions[0].get('user_choice')}｜{decisions[0].get('recommendation')}"
                if decisions else "尚无正式AI投资建议；请在AI助手进行分析。"
            )
        health = self.health_service.evaluate(int(group_id))
        return {
            "total_value_yuan": current_value_yuan if valued_accounts else None,
            "valued_accounts": valued_accounts,
            "recent_value_change_yuan": value_change_yuan if changed_accounts else None,
            "changed_accounts": changed_accounts,
            "cash_flow": {
                "game_coin_wan": game_coin_wan if resource_accounts else None,
                "reserve_coin_wan": reserve_coin_wan if resource_accounts else None,
                "resource_accounts": resource_accounts,
                "liquid_assets_wan": asset_values.get("LIQUID", 0.0),
            },
            "warehouse_assets": {
                "count": len(assets),
                "by_liquidity_value_wan": asset_values,
            },
            "investment_advice": advice,
            "data_health": health,
        }
