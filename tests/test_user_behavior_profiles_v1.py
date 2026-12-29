from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from mh_growth_assistant.activity_update import ActivityReminderService
from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.analysis_database import connect_analysis_database
from mh_growth_assistant.behavior_profiles import UserBehaviorProfileService
from mh_growth_assistant.app import AccountGrowthApp


class _FactStore:
    def __init__(self, database_path: Path):
        self.database_path = database_path

    @staticmethod
    def day_view(target: date):
        rows = [
            {
                "activity_code": "NORMAL",
                "activity_name": "普通活动",
                "activity_date": target.isoformat(),
                "source_url": "https://xyq.163.com/normal",
            },
            {
                "activity_code": "WEEKEND",
                "activity_name": "周末高奖励活动",
                "activity_date": target.isoformat(),
                "source_url": "https://xyq.163.com/weekend",
            },
        ]
        return {
            "fact_signature": target.isoformat(),
            "special_events": rows,
            "daily_routines": [],
        }


class _RuleStore:
    @staticmethod
    def list_rules():
        return [
            {"activity_code": "NORMAL", "reward_level": "A", "reward_summary": "普通收益"},
            {"activity_code": "WEEKEND", "reward_level": "A", "reward_summary": "高奖励"},
        ]


class _ActivityEngine:
    @staticmethod
    def recommend(group_id: int, question: str):
        return {
            "results": [
                {"activity_code": "NORMAL", "status_label": "适合", "reason": "规则已确认"},
                {"activity_code": "WEEKEND", "status_label": "适合", "reason": "规则已确认"},
            ]
        }


class UserBehaviorProfilesV1Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "analysis.sqlite3"
        self.repository = AnalysisRepository(self.db)
        self.service = UserBehaviorProfileService(self.repository)

    def tearDown(self):
        self.temp.cleanup()

    def _repeat(self, group_id: int, text: str, start_id: int = 1):
        candidates = []
        for offset in range(3):
            candidates = self.service.observe_message(
                group_id,
                text,
                conversation_id=f"conversation-{group_id}",
                message_id=start_id + offset,
            )
        return candidates

    def test_three_equipment_questions_create_unconfirmed_candidate(self):
        candidates = self._repeat(1, "请详细分析这个装备适合买给哪个号")
        equipment = [row for row in candidates if row["category"] == "EQUIPMENT_PREFERENCE"]
        self.assertEqual(1, len(equipment))
        self.assertEqual("PENDING", equipment[0]["status"])
        self.assertFalse(equipment[0]["confirmed"])
        self.assertEqual([], self.service.active_profiles(1))

    def test_confirmed_profile_enters_analysis_context_and_changes_ordering(self):
        candidates = self._repeat(2, "我希望低成本性价比方案，不投入人民币", 10)
        profile = next(row for row in candidates if row["category"] == "INVESTMENT_STYLE")
        confirmed = self.service.confirm(profile["profile_id"])
        self.assertEqual("ACTIVE", confirmed["status"])
        summary = self.service.analysis_context_summary(2)
        self.assertEqual(1, summary["profile_count"])
        ordered = self.service.apply_advice_ordering(
            [
                {"project": "购买高价装备", "reason": "提升属性"},
                {"project": "使用储备金点修", "reason": "低成本并保护现金流"},
            ],
            summary,
        )
        self.assertEqual("使用储备金点修", ordered[0]["project"])
        context = AdvisorChatService._build_team_analysis_context(
            {
                "question": "500万游戏币怎么投入",
                "query_route": {"primary_type": "TEAM_ANALYSIS"},
                "confirmed_user_behavior_profile": summary,
                "accounts": [],
                "auxiliary_accounts": [],
            }
        )
        self.assertEqual(
            "USER_BEHAVIOR_PROFILE_V1",
            context["confirmed_user_behavior_profile"]["context_type"],
        )

    def test_reject_never_enters_long_term_context(self):
        candidates = self._repeat(3, "请给我完整报告并详细分析", 20)
        profile = next(row for row in candidates if row["category"] == "OUTPUT_PREFERENCE")
        rejected = self.service.reject(profile["profile_id"])
        self.assertEqual("REJECTED", rejected["status"])
        self.assertEqual(0, self.service.analysis_context_summary(3)["profile_count"])

    def test_revoke_immediately_stops_influence(self):
        candidates = self._repeat(4, "我经常关注周末活动和高奖励活动", 30)
        profile = next(row for row in candidates if row["category"] == "ACTIVITY_INTEREST")
        self.service.confirm(profile["profile_id"])
        self.assertGreater(
            self.service.activity_interest(4, {"activity_name": "周末高奖励活动"})["weight"],
            0,
        )
        revoked = self.service.revoke(profile["profile_id"])
        self.assertEqual("REVOKED", revoked["status"])
        self.assertEqual(
            0,
            self.service.activity_interest(4, {"activity_name": "周末高奖励活动"})["weight"],
        )

    def test_confirmed_activity_interest_affects_reminder_priority_only(self):
        candidates = self._repeat(5, "请关注周末活动和高奖励活动", 40)
        profile = next(row for row in candidates if row["category"] == "ACTIVITY_INTEREST")
        self.service.confirm(profile["profile_id"])
        reminder = ActivityReminderService(
            _FactStore(self.db), _RuleStore(), _ActivityEngine(), self.service
        ).build(5, date(2026, 8, 15))
        self.assertEqual("周末高奖励活动", reminder["today"][0]["activity_name"])
        self.assertGreater(reminder["today"][0]["interest_weight"], 0)
        self.assertEqual(
            "https://xyq.163.com/weekend", reminder["today"][0]["source_url"]
        )

    def test_duplicate_message_is_idempotent(self):
        for _ in range(4):
            self.service.observe_message(
                6, "分析这个装备", conversation_id="same", message_id=99
            )
        observations = self.repository.list_user_behavior_observations(
            6, category="EQUIPMENT_PREFERENCE"
        )
        self.assertEqual(1, len(observations))
        self.assertEqual([], self.repository.list_user_behavior_profiles(6))

    def test_unused_confirmed_profile_confidence_decays(self):
        profile_id = self.repository.create_user_behavior_profile_candidate(
            {
                "group_id": 7,
                "category": "RISK_PREFERENCE",
                "preference_key": "CAUTIOUS_INVESTMENT",
                "preference": "偏好谨慎投入",
                "confidence": 0.9,
                "source": "ISOLATED_TEST",
                "support_count": 3,
            }
        )
        self.service.confirm(profile_id)
        with connect_analysis_database(self.db) as connection:
            connection.execute(
                "UPDATE user_behavior_profiles SET confirmed_time='2025-01-01T00:00:00Z' "
                "WHERE profile_id=?",
                (profile_id,),
            )
        active = self.service.active_profiles(7)
        self.assertEqual(1, len(active))
        self.assertLess(active[0]["effective_confidence"], active[0]["confidence"])


class UserBehaviorProfileConfirmationCardTests(unittest.TestCase):
    def test_ui_confirmation_card_is_the_only_activation_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            app = AccountGrowthApp(
                root / "accounts.sqlite3",
                root / "knowledge.sqlite3",
                root / "knowledge_text",
                root / "analysis.sqlite3",
                root / "batch.sqlite3",
            )
            try:
                group_id = app.repository.create_group(
                    {"group_name": "隔离画像测试", "server_name": "威海卫"}
                )
                app._refresh_groups(select_id=group_id)
                candidates = []
                for message_id in (101, 102, 103):
                    candidates = app.behavior_profile_service.observe_message(
                        group_id,
                        "请详细分析并给我完整报告",
                        conversation_id="ui-confirmation",
                        message_id=message_id,
                    )
                profile = next(
                    row for row in candidates if row["category"] == "OUTPUT_PREFERENCE"
                )
                self.assertEqual([], app.behavior_profile_service.active_profiles(group_id))
                app._show_behavior_profile_candidate(profile)
                app.update_idletasks()
                self.assertTrue(app.ai_behavior_profile_frame.winfo_manager())
                self.assertIn("长期偏好", app.ai_behavior_profile_frame.cget("text"))
                app._confirm_behavior_profile()
                active = app.behavior_profile_service.active_profiles(group_id)
                self.assertEqual([profile["profile_id"]], [row["profile_id"] for row in active])
                self.assertFalse(app.ai_behavior_profile_frame.winfo_manager())
            finally:
                app.destroy()


if __name__ == "__main__":
    unittest.main()
