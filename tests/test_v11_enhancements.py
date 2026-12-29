from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import AssetRepositoryV1, QueryRouter
from mh_growth_assistant.asset_classification import classify_asset_liquidity
from mh_growth_assistant.asset_flow import TeamAssetFlowService
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.investment_planner import ComplexInvestmentPlanner
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import OFFICIAL_WEBSITE_SEEDS, RuntimeKnowledgeRepository
from mh_growth_assistant.v11_services import InvestmentDashboardService
from mh_growth_assistant.web_learning import WebKnowledgeLearningService


class V11EnhancementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.runtime = RuntimeKnowledgeRepository(root / "runtime.sqlite3")
        self.rules = GameRuleRepository(root / "rules.sqlite3")
        self.group_id = self.accounts.create_group(
            {"group_name": "109测试五开", "server_name": "威海卫"}
        )
        self.account_ids: dict[int, int] = {}
        roles = {1: "舞天姬", 2: "龙太子", 3: "剑侠客", 4: "玄彩娥", 6: "羽灵神"}
        duties = {1: "治疗", 2: "输出", 3: "输出", 4: "辅助", 6: "队长"}
        for slot, role in roles.items():
            profile = self.rules.character_equipment_profile(role)
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": f"角色{slot}",
                    "sect": "普陀山" if slot != 2 else "天宫",
                    "role_position": duties[slot],
                    "team_duty": duties[slot],
                    "account_type": "参战账号",
                },
            )
            self.account_ids[slot] = account_id
            self.accounts.save_sections_snapshot(
                account_id,
                {
                    "identity": {
                        "character_name": f"角色{slot}", "server_name": "威海卫",
                        "sect": "普陀山" if slot != 2 else "天宫", "slot_no": slot,
                        "character_role": role, "gender": profile["gender"], "race": profile["race"],
                        "weapon_type": profile["allowed_weapon_types"][0],
                        "team_duty": duties[slot], "account_type": "参战账号",
                    },
                    "character": {"level": 109, "speed": 450 + slot, "defense": 800},
                    "equipment": [
                        {"slot": "鞋子", "item_name": f"{slot}号鞋", "speed_stat": 30 + slot}
                    ],
                    "pets": [{"pet_name": "任务宠", "growth": 1.2, "skill_count": 5}],
                    "cultivation": {"spell_cultivation": 10},
                    "resources": {"game_coin_wan": 1000, "reserve_coin_wan": 200},
                },
                source_type="ACCOUNT_FACT", source_priority=100,
                confirmation_status="CONFIRMED",
            )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_game_version_history_is_not_overwritten(self) -> None:
        original = self.rules.current_game_version()
        next_id = self.rules.add_game_version(
            {
                "version_code": "TEST-NEW", "version_name": "测试新版本",
                "released_at": "2026-08-12", "impact": {"sect": "待审核"},
                "source": "测试来源",
            }
        )
        self.assertEqual("PENDING", [row for row in self.rules.list_game_versions() if row["game_version_id"] == next_id][0]["status"])
        self.rules.activate_game_version(next_id)
        self.assertEqual("TEST-NEW", self.rules.current_game_version()["version_code"])
        old = [row for row in self.rules.list_game_versions() if row["game_version_id"] == original["game_version_id"]][0]
        self.assertEqual("HISTORICAL", old["status"])

    def test_role_weapon_and_team_duty_are_current_facts(self) -> None:
        account = self.accounts.get_account(self.account_ids[2])
        snapshot = self.accounts.get_latest_snapshot(self.account_ids[2])
        self.assertEqual("输出", account["team_duty"])
        self.assertEqual("输出", snapshot["identity"]["team_duty"])
        self.assertIn(snapshot["identity"]["weapon_type"], {"枪", "扇"})
        blocked = self.rules.check_equipment_compatibility(
            snapshot["identity"], {"slot": "武器", "weapon_type": "剑", "item_name": "测试剑"}
        )
        self.assertEqual("BLOCKED", blocked["status"])

    def test_complex_planner_and_opportunity_cost_route(self) -> None:
        route = QueryRouter().route("5000万买装备还是5000万点修更划算")
        self.assertEqual("INVESTMENT", route.primary_type)
        self.assertTrue(route.planner_required)
        accounts = [
            {
                "snapshot_id": self.accounts.get_latest_snapshot(account_id)["snapshot_id"],
                "account_id": account_id,
            }
            for account_id in self.account_ids.values()
        ]
        result = ComplexInvestmentPlanner().build(
            "5000万买装备还是5000万点修更划算",
            accounts=accounts, investments=[], price_records=[], team_assets=[],
            game_version=self.rules.current_game_version(),
        )
        self.assertEqual("READY", result["result_status"])
        self.assertEqual([5000.0, 5000.0], result["explicit_game_coin_values_wan"])
        self.assertTrue(all(row["expected_improvement"] is None for row in result["option_comparison"]))

    def test_warehouse_classification_and_dashboard_health(self) -> None:
        self.assertEqual("CONSUMABLE", classify_asset_liquidity("ITEM", "五彩符石"))
        self.assertEqual("LIQUID", classify_asset_liquidity("ITEM", "高级魔兽要诀"))
        self.runtime.add_team_asset(
            {
                "group_id": self.group_id, "asset_type": "ITEM", "item_name": "高级魔兽要诀",
                "status": "IDLE", "estimated_sale_value_wan": 500,
            }
        )
        payload = InvestmentDashboardService(
            self.accounts, self.analysis, self.runtime
        ).build(self.group_id)
        self.assertEqual(500, payload["cash_flow"]["liquid_assets_wan"])
        self.assertGreater(payload["data_health"]["score"], 0)
        self.assertIn("basis", payload["data_health"])

    def _price(self, amount: float, observed_date: str, grade: str, source: str) -> int:
        return self.analysis.add_price_record(
            {
                "item_type": "装备", "standard_name": "120鞋子", "attribute_spec": "速度55",
                "server_name": "威海卫", "price_amount": amount,
                "currency": "GAME_COIN_WAN", "quantity": 1, "price_unit": "件",
                "observed_date": observed_date, "source": source,
                "credibility_grade": grade,
            }
        )

    def test_price_time_weight_and_price_kinds(self) -> None:
        anchor = self._price(3000, "2026-01-01", "A", "真实成交")
        self._price(5000, "2026-08-10", "A", "真实成交")
        self._price(4500, "2026-08-11", "B", "摆摊挂牌")
        self._price(4000, "2026-08-11", "B", "快速出售观察")
        self._price(9999, "2026-08-11", "D", "预算")
        result = self.analysis.calculate_reference(anchor, save_snapshot=False)
        self.assertEqual(4000, result["median_price"])
        self.assertGreaterEqual(result["time_weighted_reference_price"], result["median_price"])
        self.assertEqual(4000, result["quick_sale_price"])
        self.assertEqual(1, result["budget_excluded_count"])

    @staticmethod
    def _fake_page(_url: str):
        content = "官方维护公告：门派技能调整，装备规则变化。" * 10
        return {
            "requested_url": "https://xyq.163.com/wh/test.html",
            "final_url": "https://xyq.163.com/wh/test.html",
            "site_name": "xyq.163.com", "title": "维护公告",
            "published_at": "2026-08-11", "fetched_at": "2026-08-11T12:00:00+00:00",
            "content_hash": "same-official", "content_text": content, "summary": content[:80],
            "http_status": 200, "status": "FETCHED", "error_text": "",
        }

    def test_official_urls_and_reviewed_web_knowledge(self) -> None:
        resources = self.runtime.list_website_resources()
        self.assertEqual(len(OFFICIAL_WEBSITE_SEEDS), len(resources))
        self.assertEqual({"S", "A"}, {row["trust_level"] for row in resources})
        service = WebKnowledgeLearningService(self.runtime, self.rules, fetcher=self._fake_page)
        first = service.read_url(
            "https://xyq.163.com/wh/test.html", target_library="GUIDE",
            source_trust_level="S", category="版本更新",
        )
        second = service.read_url(
            "https://xyq.163.com/wh/test.html", target_library="GUIDE",
            source_trust_level="C", category="普通文章",
        )
        self.assertEqual(first["knowledge_candidate_id"], second["knowledge_candidate_id"])
        candidate = self.runtime.list_knowledge_candidates()[0]
        self.assertEqual("S", candidate["source_trust_level"])
        self.assertEqual([], self.runtime.approved_knowledge_context())
        service.review(first["knowledge_candidate_id"], approve=True)
        self.assertEqual(1, len(self.runtime.approved_knowledge_context()))
        # Web review never touches the current account snapshot.
        self.assertIsNotNone(self.accounts.get_latest_snapshot(self.account_ids[1]))

    def test_replaced_asset_allocation_filters_illegal_roles_and_saves_choice(self) -> None:
        # Save a new snapshot on account 1 so the existing V1 asset lifecycle
        # marks the old shoes REPLACED.
        before = self.accounts.get_latest_snapshot(self.account_ids[1])
        after = self.accounts.save_sections_snapshot(
            self.account_ids[1],
            {
                "equipment": [
                    {"slot": "鞋子", "item_name": "新鞋子", "speed_stat": 80}
                ]
            },
            source_type="REALTIME", source_priority=90, confirmation_status="CONFIRMED",
        )
        service = TeamAssetFlowService(
            self.accounts, self.runtime, self.rules, analysis_repository=self.analysis
        )
        reports = service.analyze_replaced_assets(
            group_id=self.group_id, snapshot_id=after["snapshot_id"]
        )
        self.assertTrue(reports)
        report = reports[0]
        self.assertNotEqual(self.account_ids[1], (report.get("recommended_account") or {}).get("account_id"))
        self.assertIn(report["recommendation"], {"TRANSFER", "WAREHOUSE", "SELL"})
        self.runtime.record_asset_allocation_choice(
            report["asset_allocation_decision_id"], choice="REJECTED", reason="保留备用"
        )
        saved = self.runtime.list_asset_allocation_decisions(self.group_id)[0]
        self.assertEqual("REJECTED", saved["user_choice"])
        self.assertEqual(
            "REPLACED",
            AssetRepositoryV1(self.accounts.database_path).history(report["asset_id"])[-1]["event_type"],
        )


if __name__ == "__main__":
    unittest.main()
