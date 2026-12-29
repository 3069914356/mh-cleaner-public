from __future__ import annotations

import json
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
from mh_growth_assistant.analysis_database import connect_analysis_database
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.daily_activity import ActivityFactStore, DailyActivityService
from mh_growth_assistant.repository import GrowthRepository, ValidationError
from tests.test_third_stage import FakeKnowledgeRepository, create_complete_group


class FakeGuideCenter:
    def __init__(self, document_id: str):
        self.document_id = document_id

    def list_guides(self, limit: int = 5000):
        return [
            {
                "document_key": "guide-ghost",
                "document_id": self.document_id,
                "title": "钟馗捉鬼完整攻略",
            }
        ]

    def get_guide_detail(self, document_key: str):
        if document_key != "guide-ghost":
            raise KeyError(document_key)
        return {
            "document_key": document_key,
            "document_id": self.document_id,
            "document_title": "钟馗捉鬼完整攻略",
            "content": (
                "任务介绍：钟馗请玩家协助捉鬼。\n"
                "领取条件：队伍平均等级达到40级，队伍人数不少于3人。\n"
                "玩法流程：首先前往地府领取任务，然后按坐标寻找目标并完成战斗。\n"
                "活动奖励：经验、金钱和第十环物品奖励。\n"
                "注意事项：任务限时40分钟，取消后10分钟内不可再次领取。"
            ),
        }


class FakeGuideDecisionEngine:
    def __init__(self, document_id: str):
        self.guide_center = FakeGuideCenter(document_id)
        self.calls: list[tuple[int, str]] = []

    def analyze_question(self, group_id: int, question: str, *, limit: int = 10):
        self.calls.append((group_id, question))
        return {
            "engine_version": "V4-GUIDE-DECISION-4.6",
            "decision_rules": [{"rule_id": "GUIDE-V4-GHOST"}],
            "knowledge_layer": {"v4": {"rule_count": 1}},
            "source_documents": [{"document_id": self.guide_center.document_id}],
        }


class DailyActivityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.group_id, _account_ids, _snapshots = create_complete_group(self.accounts)
        sync_default_activity_rules(self.analysis, FakeKnowledgeRepository())
        self.store = ActivityFactStore(self.analysis)
        self.seed_report = self.store.sync_seed_facts()

    def tearDown(self):
        self.temp.cleanup()

    def test_schema_and_seed_are_source_bound(self):
        self.assertEqual(3, self.seed_report["scanned"])
        with connect_analysis_database(self.analysis.database_path) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            self.assertTrue(
                {"activity_facts", "activity_guide_links", "activity_daily_cache"}
                <= tables
            )
        facts = self.store.list_facts()
        self.assertEqual(3, len(facts))
        self.assertTrue(all(row["source_url"] for row in facts))
        self.assertTrue(all(row["source_trust_level"] in {"S", "A"} for row in facts))

    def test_current_day_has_no_fabricated_special_event_and_labels_routines(self):
        payload = self.store.day_view(date(2026, 8, 15))
        self.assertEqual([], payload["special_events"])
        self.assertEqual(
            {"DAILY_GHOST", "NORMAL_WUJI"},
            {row["activity_code"] for row in payload["daily_routines"]},
        )
        self.assertEqual(
            {"CHALLENGE_TIANGANG_DISHA"},
            {row["activity_code"] for row in payload["historical_guides"]},
        )
        cached = self.store.day_view(date(2026, 8, 15))
        self.assertTrue(cached["cache_hit"])

    def test_date_change_refreshes_and_range_is_strict(self):
        path = Path(self.temp.name) / "dated.json"
        path.write_text(
            json.dumps(
                [
                    {
                        "activity_id": "special-one-day",
                        "activity_code": "SPECIAL_ONE_DAY",
                        "activity_name": "仅一天的已确认测试活动",
                        "activity_type": "SPECIAL",
                        "schedule_kind": "DATE_RANGE",
                        "start_date": "2026-08-15",
                        "end_date": "2026-08-15",
                        "weekdays": [],
                        "time_windows": [{"start": "12:00", "end": "18:00"}],
                        "is_limited_event": True,
                        "description": "隔离测试活动",
                        "source_type": "USER_CONFIRMED",
                        "source_url": "user-confirmed://activity/special-one-day",
                        "source_title": "隔离测试用户确认记录",
                        "source_published_at": "2026-08-15",
                        "source_trust_level": "A",
                        "status": "CONFIRMED",
                        "guide_activity_code": "",
                        "confirmed_by": "隔离测试",
                    }
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.store.sync_seed_facts(path)
        on_day = self.store.day_view(date(2026, 8, 15))
        next_day = self.store.day_view(date(2026, 8, 16))
        self.assertIn(
            "SPECIAL_ONE_DAY", {row["activity_code"] for row in on_day["special_events"]}
        )
        self.assertNotIn(
            "SPECIAL_ONE_DAY", {row["activity_code"] for row in next_day["special_events"]}
        )
        self.assertFalse(next_day["cache_hit"])

    def test_exact_activity_to_v4_guide_and_account_analysis_chain(self):
        fact = self.store.find_exact("DAILY_GHOST")
        self.assertIsNotNone(fact)
        links = self.store.list_guide_links(fact["activity_id"])
        self.assertEqual(1, len(links))
        engine = FakeGuideDecisionEngine(links[0]["guide_document_id"])
        service = DailyActivityService(
            self.store,
            ActivityRecommendationEngine(self.accounts, self.analysis),
            engine,
        )
        detail = service.get_activity_detail(
            fact["activity_id"], group_id=self.group_id, target_date=date(2026, 8, 15)
        )
        self.assertTrue(detail["open_today"])
        self.assertTrue(detail["guide_match_verified"])
        self.assertTrue(detail["v4_guide_called"])
        self.assertEqual("DAILY_GHOST", detail["account_recommendation"]["activity_code"])
        self.assertTrue(detail["guide_sections"]["entry_conditions"])
        self.assertTrue(engine.calls)

    def test_tiangang_is_not_claimed_open_and_can_be_not_recommended(self):
        fact = self.store.find_exact("CHALLENGE_TIANGANG_DISHA")
        self.assertIsNotNone(fact)
        self.assertFalse(self.store._matches_day(fact, date(2026, 8, 15)))
        links = self.store.list_guide_links(fact["activity_id"])
        engine = FakeGuideDecisionEngine(links[0]["guide_document_id"])
        detail = DailyActivityService(
            self.store,
            ActivityRecommendationEngine(self.accounts, self.analysis),
            engine,
        ).get_activity_detail(
            fact["activity_id"], group_id=self.group_id, target_date=date(2026, 8, 15)
        )
        self.assertFalse(detail["open_today"])
        self.assertIn(
            detail["account_recommendation"]["status"],
            {"CONDITIONAL", "NOT_RECOMMENDED"},
        )

    def test_nonexistent_activity_never_returns_similar_guide(self):
        self.assertIsNone(self.store.find_exact("测试活动XXX"))
        service = DailyActivityService(
            self.store,
            ActivityRecommendationEngine(self.accounts, self.analysis),
            FakeGuideDecisionEngine("DOC-NOPE"),
        )
        with self.assertRaisesRegex(ValidationError, "未找到对应活动"):
            service.get_activity_detail(
                "测试活动XXX", group_id=self.group_id, target_date=date(2026, 8, 15)
            )


if __name__ == "__main__":
    unittest.main()
