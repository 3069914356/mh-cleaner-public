from __future__ import annotations

import tempfile
import unittest
import sqlite3
from pathlib import Path

from mh_growth_assistant.database import SCHEMA_VERSION, initialize_database
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.batch_import import BatchImportService
from mh_growth_assistant.daily_decision import DailyDecisionService
from mh_growth_assistant.growth_tasks import GrowthTaskService
from mh_growth_assistant.investment_analysis import (
    build_equipment_investment_analysis,
    compare_equipment_numeric,
)
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository, ValidationError


class EmptyKnowledge:
    def search_knowledge(self, *_args, **_kwargs):
        return []


class V084DeepUpgradeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.accounts = GrowthRepository(self.root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(self.root / "analysis.sqlite3")
        self.knowledge = KnowledgeRepository(self.root / "knowledge.sqlite3")

    def tearDown(self) -> None:
        self.temp.cleanup()

    @staticmethod
    def _price(amount: float, grade: str) -> dict:
        return {
            "item_type": "装备",
            "standard_name": "120鞋子",
            "attribute_spec": "速度55敏捷40",
            "server_name": "威海卫",
            "price_amount": amount,
            "currency": "GAME_COIN_WAN",
            "quantity": 1,
            "price_unit": "件",
            "observed_date": "2026-08-11",
            "source": {"A": "真实成交", "B": "摆摊观察", "C": "历史估值", "D": "预算"}[grade],
            "credibility_grade": grade,
            "raw_text": f"120鞋子{amount}万",
        }

    def test_price_credibility_prefers_a_and_excludes_budget(self) -> None:
        a1 = self.analysis.add_price_record(self._price(3000, "A"))
        a2 = self.analysis.add_price_record(self._price(3200, "A"))
        c1 = self.analysis.add_price_record(self._price(5000, "C"))
        d1 = self.analysis.add_price_record(self._price(1000, "D"))
        result = self.analysis.calculate_reference(a1, save_snapshot=False)
        self.assertEqual("A", result["selected_grade"])
        self.assertEqual(3100, result["median_price"])
        self.assertEqual([a1, a2], result["sample_record_ids"])
        self.assertIn(c1, result["excluded_record_ids"])
        self.assertIn(d1, result["excluded_record_ids"])
        self.assertEqual(1, result["budget_excluded_count"])

        only_budget = AnalysisRepository(self.root / "budget-only.sqlite3")
        budget_id = only_budget.add_price_record(self._price(2500, "D"))
        with self.assertRaisesRegex(ValidationError, "预算不能作为市场成交依据"):
            only_budget.calculate_reference(budget_id, save_snapshot=False)

    def test_v7_database_migrates_before_v8_indexes_are_created(self) -> None:
        database_path = self.root / "legacy-v7.sqlite3"
        connection = sqlite3.connect(database_path)
        try:
            connection.executescript(
                """
                CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                INSERT INTO schema_meta(key, value) VALUES('schema_version', '7');
                CREATE TABLE account_snapshots (
                    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_id INTEGER NOT NULL,
                    version_no INTEGER NOT NULL,
                    changed_sections TEXT NOT NULL,
                    snapshot_note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '2026-08-10T00:00:00Z'
                );
                INSERT INTO account_snapshots(account_id, version_no, changed_sections)
                VALUES(1, 1, 'character');
                """
            )
            connection.commit()
        finally:
            connection.close()

        initialize_database(database_path)
        connection = sqlite3.connect(database_path)
        try:
            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(account_snapshots)"
                ).fetchall()
            }
            version = connection.execute(
                "SELECT value FROM schema_meta WHERE key = 'schema_version'"
            ).fetchone()[0]
            preserved = connection.execute(
                "SELECT source_type, confirmation_status, confirmed_at "
                "FROM account_snapshots WHERE snapshot_id = 1"
            ).fetchone()
        finally:
            connection.close()
            self.assertEqual(str(SCHEMA_VERSION), version)
        self.assertIn("confirmation_status", columns)
        self.assertEqual(("LEGACY", "CONFIRMED", "2026-08-10T00:00:00Z"), preserved)

    def test_equipment_compare_never_guesses_missing_number(self) -> None:
        comparison = compare_equipment_numeric(
            {"speed_stat": 40, "damage_stat": None, "item_name": "旧鞋"},
            {"speed_stat": 55, "damage_stat": 100, "item_name": "新鞋"},
        )
        self.assertEqual("COMPARABLE", comparison["comparison_status"])
        self.assertEqual(15, comparison["comparable_fields"][0]["delta"])
        damage = next(item for item in comparison["missing_fields"] if item["field"] == "damage_stat")
        self.assertEqual("未记录", damage["current"])

        framework = build_equipment_investment_analysis(
            {"speed_stat": 40},
            {"speed_stat": 55},
            [
                {"price_record_id": 1, "status": "ACTIVE", "credibility_grade": "B", "game_coin_amount_wan": 3000},
                {"price_record_id": 2, "status": "ACTIVE", "credibility_grade": "D", "game_coin_amount_wan": 1000},
            ],
        )
        self.assertEqual("NEEDS_MORE_DATA", framework["decision_status"])
        self.assertEqual(1, framework["price_reference"]["sample_count"])

    def test_strategy_changes_task_score_and_completion_creates_review(self) -> None:
        group_id = self.accounts.create_group({"group_name": "威海卫109五开"})
        account_id = self.accounts.upsert_account(
            group_id, 1,
            {"character_name": "执念", "sect": "普陀山", "account_type": "参战账号"},
        )
        snapshot = self.accounts.save_sections_snapshot(
            account_id,
            {"character": {"level": 109}, "cultivation": {"spell_cultivation": 7}},
        )
        service = GrowthTaskService(self.accounts, self.analysis)
        decision = {
            "tasks": [{
                "account_id": account_id,
                "category": "CULTIVATION",
                "task": "执念法修提升",
                "current_status": "法修7",
                "target": "法修10",
                "cost": "优先储备金",
                "impact": "提高参战效率",
                "source": f"snapshot_id:{snapshot['snapshot_id']}",
            }]
        }
        created = service.sync_ai_tasks(group_id, decision)["created"][0]
        self.assertEqual("RED", created["priority"])
        self.assertGreaterEqual(created["priority_score"], 70)
        self.assertEqual("SELL_GROWTH", created["scoring_basis"]["strategic_goal"])
        completed = service.complete_task(
            int(created["growth_task_id"]), note="用户确认已完成"
        )
        self.assertEqual("COMPLETED", completed["task"]["status"])
        self.assertEqual("NOT_VERIFIED", completed["review"]["result_status"])

    def test_daily_inspection_and_auxiliary_exclusion(self) -> None:
        group_id = self.accounts.create_group({"group_name": "巡检五开"})
        for slot in (1, 2, 3, 4, 6):
            account_id = self.accounts.upsert_account(
                group_id, slot,
                {"character_name": f"参战{slot}", "sect": "普陀山", "account_type": "参战账号"},
            )
            self.accounts.save_sections_snapshot(
                account_id,
                {"character": {"level": 109}, "cultivation": {"spell_cultivation": 10}},
            )
        auxiliary_id = self.accounts.upsert_account(
            group_id, 5,
            {"character_name": "曼歌", "sect": "普陀山", "account_type": "辅助账号"},
        )
        self.accounts.save_sections_snapshot(auxiliary_id, {"character": {"level": 120}})
        payload = DailyDecisionService(
            self.accounts, self.analysis, EmptyKnowledge()
        ).build(group_id)
        self.assertEqual(5, len(payload["combat_account_ids"]))
        self.assertEqual([auxiliary_id], payload["auxiliary_account_ids"])
        self.assertEqual("SELL_GROWTH", payload["daily_inspection"]["strategic_goal"])
        self.assertIn("yesterday_changes", payload["daily_inspection"])

    def test_account_fact_import_creates_versions_and_preserves_old_snapshot(self) -> None:
        group_id = self.accounts.create_group({"group_name": "事实版本测试"})
        account_id = self.accounts.upsert_account(
            group_id, 1,
            {"character_name": "执念莫有情", "sect": "普陀山", "account_type": "参战账号"},
        )
        fact_dir = self.root / "账号属性"
        fact_dir.mkdir()
        source = fact_dir / "号1-执念莫有情.md"
        service = BatchImportService(
            self.root / "imports.sqlite3", self.accounts, self.knowledge,
            analysis_repository=self.analysis,
        )

        def import_version(level: int, damage: int) -> int:
            source.write_text(
                "\n".join((
                    "# 1号角色",
                    "角色名称：执念莫有情",
                    "服务器：威海卫",
                    "五开位置：1号",
                    f"等级：{level}",
                    "门派：普陀山",
                    f"伤害：{damage}",
                    "## 装备详情",
                    "### 武器",
                    "武器·伤害407·4孔",
                    "## 修炼",
                    "法修：10",
                )),
                encoding="utf-8",
            )
            preview = service.create_preview(
                [source], group_id, import_mode="EXISTING_UPDATE"
            )
            account_preview = service.get_account_preview(preview.batch_id)
            self.assertEqual(1, account_preview["account_count"])
            service.confirm_preview_account(
                preview.batch_id, account_preview["accounts"][0]["account_key"]
            )
            final = service.get_final_confirmation_preview(preview.batch_id)
            self.assertTrue(final["account_fact_source"])
            self.assertTrue(final["confirmation_allowed"])
            result = service.confirm_batch(preview.batch_id)
            return int(result.snapshot_ids[0])

        first_id = import_version(109, 1500)
        second_id = import_version(110, 1520)
        versions = self.accounts.list_account_fact_versions(group_id)
        self.assertEqual([2, 1], [item["fact_version_no"] for item in versions])
        latest = self.accounts.get_latest_snapshot(account_id)
        old = self.accounts.get_snapshot(account_id, first_id)
        self.assertEqual(second_id, latest["snapshot_id"])
        self.assertEqual("账号属性V2", latest["fact_version_label"])
        self.assertEqual(1520, latest["character"]["damage"])
        self.assertEqual(1500, old["character"]["damage"])

    def test_strategy_goal_is_version_compatible_and_editable(self) -> None:
        group_id = self.accounts.create_group({"group_name": "战略目标测试"})
        self.assertEqual("SELL_GROWTH", self.accounts.get_group(group_id)["strategic_goal"])
        self.accounts.update_group_strategy(group_id, "PROFIT_OPERATION")
        self.assertEqual("PROFIT_OPERATION", self.accounts.get_group(group_id)["strategic_goal"])
        with self.assertRaisesRegex(ValidationError, "战略目标"):
            self.accounts.update_group_strategy(group_id, "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
