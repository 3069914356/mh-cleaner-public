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

from mh_growth_assistant.activity_recommendation import (
    ActivityRecommendationEngine,
    sync_default_activity_rules,
)
from mh_growth_assistant.activity_schedule import ActivityRuleStore
from mh_growth_assistant.activity_update import (
    ActivityReminderService,
    DailyActivityUpdateService,
    OfficialActivitySearchAdapter,
)
from mh_growth_assistant.analysis_database import connect_analysis_database
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.daily_activity import ActivityFactStore
from mh_growth_assistant.repository import GrowthRepository
from tests.test_third_stage import FakeKnowledgeRepository, create_complete_group


class FixtureSearchAdapter(OfficialActivitySearchAdapter):
    def __init__(self, html: str):
        super().__init__(timeout_seconds=3)
        self.html = html
        self.calls = 0

    def fetch(self, source):
        self.calls += 1
        return {
            "ok": True,
            "source": dict(source),
            "http_status": 200,
            "resolved_url": str(source["source_url"]),
            "html": self.html,
            "content_hash": "fixture-hash",
            "checked_at": "2026-08-15T09:00:00+08:00",
            "error": "",
        }


class DailyActivityV15V2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.group_id, _account_ids, _snapshots = create_complete_group(self.accounts)
        sync_default_activity_rules(self.analysis, FakeKnowledgeRepository())
        self.fact_store = ActivityFactStore(self.analysis)
        self.fact_store.sync_seed_facts()
        self.rule_store = ActivityRuleStore(self.analysis)
        self.rule_report = self.rule_store.sync_default_rules()

    def tearDown(self):
        self.temp.cleanup()

    def test_rule_store_has_full_user_confirmed_calendar(self):
        rules = self.rule_store.list_rules()
        self.assertEqual(33, len(rules))
        self.assertTrue(all(row["source_url"].startswith("user-confirmed://") for row in rules))
        self.assertTrue(all(row["source_trust_level"] == "A" for row in rules))
        self.assertEqual(
            9,
            sum(row["activity_type"] == "DAILY_RESIDENT" for row in rules),
        )

    def test_monday_calendar_and_known_times(self):
        result = self.rule_store.rules_for_date(date(2026, 8, 17))
        names = {row["activity_name"] for row in result["rules"]}
        self.assertTrue(
            {"皇宫飞贼", "妙手仁心", "天下美食", "天降辰星", "帮派迷宫"}
            <= names
        )
        palace = next(row for row in result["rules"] if row["activity_name"] == "皇宫飞贼")
        self.assertEqual([{"start": "12:00", "end": "14:00"}], palace["time_windows"])

    def test_friday_guild_and_non_guild_are_explicit(self):
        target = date(2026, 8, 21)
        unknown = self.rule_store.rules_for_date(target)
        self.assertNotIn("帮派竞赛建设", {row["activity_name"] for row in unknown["rules"]})
        self.assertNotIn("帮派迷宫", {row["activity_name"] for row in unknown["rules"]})
        self.assertEqual(2, len(unknown["unresolved_guild_rules"]))

        guild = self.rule_store.rules_for_date(target, guild_battle_week=True)
        guild_names = {row["activity_name"] for row in guild["rules"]}
        self.assertIn("帮派竞赛建设", guild_names)
        self.assertNotIn("帮派迷宫", guild_names)

        non_guild = self.rule_store.rules_for_date(target, guild_battle_week=False)
        non_guild_names = {row["activity_name"] for row in non_guild["rules"]}
        self.assertIn("帮派迷宫", non_guild_names)
        self.assertNotIn("帮派竞赛建设", non_guild_names)

    def test_second_and_fifth_sunday(self):
        second = {
            row["activity_name"]
            for row in self.rule_store.rules_for_date(date(2026, 8, 9))["rules"]
        }
        fifth = {
            row["activity_name"]
            for row in self.rule_store.rules_for_date(date(2026, 8, 30))["rules"]
        }
        self.assertTrue({"科举大赛", "文韵墨香"} <= second)
        self.assertNotIn("长安保卫战", second)
        self.assertIn("长安保卫战", fifth)
        self.assertNotIn("科举大赛", fifth)

    def test_first_start_search_then_same_day_cache_and_date_change(self):
        html = (
            "<html><body><span>2026年8月15日</span>"
            "<a href='/official/cixin-20260815.html'>慈心渡鬼活动公告</a>"
            "</body></html>"
        )
        adapter = FixtureSearchAdapter(html)
        sources = ({
            "source_id": "FIXTURE_OFFICIAL",
            "source_name": "隔离官方来源",
            "source_url": "https://xyq.163.com/news/",
            "source_type": "OFFICIAL_ANNOUNCEMENT",
            "trust_level": "S",
        },)
        service = DailyActivityUpdateService(
            self.fact_store, self.rule_store, search_adapter=adapter, sources=sources
        )
        first = service.ensure_updated(date(2026, 8, 15))
        self.assertFalse(first["cache_hit"])
        self.assertEqual(1, adapter.calls)
        self.assertEqual(1, first["verified_count"])
        facts = self.fact_store.day_view(date(2026, 8, 15))["special_events"]
        cixin = next(row for row in facts if row["activity_code"] == "WEEKEND_CIXIN")
        self.assertEqual("S", cixin["source_trust_level"])
        self.assertTrue(cixin["source_url"].endswith("cixin-20260815.html"))

        cached = service.ensure_updated(date(2026, 8, 15))
        self.assertTrue(cached["cache_hit"])
        self.assertEqual(1, adapter.calls)

        changed = service.ensure_updated(date(2026, 8, 16))
        self.assertFalse(changed["cache_hit"])
        self.assertEqual(2, adapter.calls)
        with connect_analysis_database(self.analysis.database_path) as connection:
            value = connection.execute(
                "SELECT value FROM analysis_meta WHERE key='last_activity_update_date'"
            ).fetchone()["value"]
        self.assertEqual("2026-08-16", value)

    def test_tomorrow_high_reward_reminder_and_account_scope(self):
        adapter = FixtureSearchAdapter("<html><body>无明确活动日期</body></html>")
        service = DailyActivityUpdateService(
            self.fact_store,
            self.rule_store,
            search_adapter=adapter,
            sources=({
                "source_id": "FIXTURE_OFFICIAL",
                "source_name": "隔离官方来源",
                "source_url": "https://xyq.163.com/news/",
                "source_type": "OFFICIAL_ANNOUNCEMENT",
                "trust_level": "S",
            },),
        )
        service.ensure_updated(date(2026, 8, 15))
        reminder = ActivityReminderService(
            self.fact_store,
            self.rule_store,
            ActivityRecommendationEngine(self.accounts, self.analysis),
        ).build(self.group_id, date(2026, 8, 15))
        high_names = {row["activity_name"] for row in reminder["tomorrow_high_reward"]}
        self.assertEqual({"彩虹争霸赛"}, high_names)
        self.assertTrue(all(row["reward_level"] == "S" for row in reminder["tomorrow_high_reward"]))
        self.assertIn("1、2、3、4、6", reminder["tomorrow_high_reward"][0]["account_scope"])
        self.assertIn("5号仅", reminder["tomorrow_high_reward"][0]["account_scope"])

    def test_no_source_match_never_creates_unknown_activity(self):
        adapter = FixtureSearchAdapter(
            "<html><body><span>2026年8月15日</span>测试活动XXX</body></html>"
        )
        service = DailyActivityUpdateService(
            self.fact_store,
            self.rule_store,
            search_adapter=adapter,
            sources=({
                "source_id": "FIXTURE_OFFICIAL",
                "source_name": "隔离官方来源",
                "source_url": "https://xyq.163.com/news/",
                "source_type": "OFFICIAL_ANNOUNCEMENT",
                "trust_level": "S",
            },),
        )
        result = service.ensure_updated(date(2026, 8, 15))
        self.assertEqual(0, result["verified_count"])
        self.assertIsNone(self.fact_store.find_exact("测试活动XXX"))


if __name__ == "__main__":
    unittest.main()
