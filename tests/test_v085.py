from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.asset_flow import TeamAssetFlowService
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.live_sync import LiveKnowledgeSyncService
from mh_growth_assistant.realtime_update import RealtimeUpdateService
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.web_learning import WebKnowledgeLearningService


class V085DeepUpgradeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.accounts = GrowthRepository(self.root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(self.root / "analysis.sqlite3")
        self.runtime = RuntimeKnowledgeRepository(self.root / "runtime.sqlite3")
        self.rules = GameRuleRepository(self.root / "rules.sqlite3")
        self.group_id = self.accounts.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        self.account_ids: dict[int, int] = {}
        for slot in (1, 2, 3, 4, 6):
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": f"测试角色{slot}",
                    "sect": "普陀山",
                    "account_type": "参战账号",
                },
            )
            self.account_ids[slot] = account_id
            self.accounts.save_sections_snapshot(
                account_id,
                {
                    "identity": {
                        "character_name": f"测试角色{slot}",
                        "server_name": "威海卫",
                        "sect": "普陀山",
                        "slot_no": slot,
                        "gender": "FEMALE",
                        "character_role": "飞燕女",
                        "account_type": "参战账号",
                    },
                    "character": {"level": 109, "speed": 500 + slot},
                    "equipment": [
                        {
                            "slot": "鞋子",
                            "item_name": "旧鞋子",
                            "item_level": 100,
                            "speed_stat": 40,
                        }
                    ],
                    "resources": {"game_coin_wan": 10000},
                },
                source_type="ACCOUNT_FACT",
                source_priority=100,
                confirmation_status="CONFIRMED",
                fact_version_no=1,
                fact_version_label="账号属性V1",
            )
        self.watch_root = self.root / "威海卫"
        (self.watch_root / "账号属性").mkdir(parents=True)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _sync_service(self) -> LiveKnowledgeSyncService:
        return LiveKnowledgeSyncService(
            self.watch_root, self.accounts, self.analysis, self.runtime
        )

    def _write_fact(self, speed: int) -> Path:
        path = self.watch_root / "账号属性" / "号1-测试角色1-109PT.md"
        path.write_text(
            "# 1号 测试角色1\n\n"
            "角色名称：测试角色1\n\n"
            "门派：普陀山\n\n"
            "等级：109\n\n"
            f"速度：{speed}\n",
            encoding="utf-8",
        )
        return path

    def test_01_realtime_file_update_and_history_protection(self) -> None:
        path = self._write_fact(610)
        first = self._sync_service().sync(self.group_id, trigger_type="TEST")
        self.assertEqual("COMPLETED", first.status)
        self.assertEqual(1, first.snapshots_created)
        first_snapshot = self.accounts.get_latest_snapshot(self.account_ids[1])
        self.assertEqual(610, first_snapshot["character"]["speed"])

        time.sleep(0.01)
        path.write_text(path.read_text(encoding="utf-8").replace("610", "630"), encoding="utf-8")
        second = self._sync_service().ensure_current(self.group_id)
        self.assertEqual("COMPLETED", second.status)
        self.assertEqual(1, second.snapshots_created)
        latest = self.accounts.get_latest_snapshot(self.account_ids[1])
        historical = self.accounts.get_snapshot(self.account_ids[1], first_snapshot["snapshot_id"])
        self.assertEqual(630, latest["character"]["speed"])
        self.assertEqual(610, historical["character"]["speed"])
        self.assertNotEqual(latest["snapshot_id"], historical["snapshot_id"])

    def test_02_ai_pre_answer_sync_uses_current_fact(self) -> None:
        self._write_fact(640)
        report = self._sync_service().ensure_current(self.group_id)
        self.assertEqual("AI_PRE_ANSWER", self.runtime.list_sync_runs(1)[0]["trigger_type"])
        self.assertEqual(640, self.accounts.get_latest_snapshot(self.account_ids[1])["character"]["speed"])
        self.assertTrue(report.snapshot_ids)

    def _replace_equipment(self):
        asset_service = TeamAssetFlowService(self.accounts, self.runtime, self.rules)
        service = RealtimeUpdateService(self.accounts, self.analysis, asset_service)
        prepared = service.prepare(
            "1号测试角色1买了一双120鞋子，敏捷40，速度55，花费3000万游戏币，已经穿上。",
            self.group_id,
        )
        preview = service.build_preview(prepared, self.account_ids[1])
        result = service.confirm(preview)
        return preview, result, self.runtime.list_team_assets(group_id=self.group_id, limit=20)

    def test_03_equipment_replace_creates_new_snapshot(self) -> None:
        preview, result, assets = self._replace_equipment()
        self.assertGreater(result["snapshot_id"], preview["before_snapshot_id"])
        self.assertTrue([item for item in assets if item["status"] == "CURRENT_USE"])

    def test_04_old_equipment_moves_to_idle_asset_pool(self) -> None:
        _preview, result, assets = self._replace_equipment()
        idle = [item for item in assets if item["status"] == "IDLE"]
        current = [item for item in assets if item["status"] == "CURRENT_USE"]
        self.assertEqual("旧鞋子", idle[0]["item_name"])
        self.assertTrue(current)
        self.assertIsNotNone(result["asset_transition"])

    def test_05_character_weapon_rule_blocks_illegal_weapon(self) -> None:
        result = self.rules.check_equipment_compatibility(
            {"character_role": "飞燕女", "gender": "FEMALE"},
            {"slot": "武器", "weapon_type": "剑", "item_name": "测试剑"},
        )
        self.assertEqual("BLOCKED", result["status"])
        self.assertTrue(result["evidence"])

    def test_06_gender_rule_blocks_wrong_clothing(self) -> None:
        result = self.rules.check_equipment_compatibility(
            {"character_role": "剑侠客", "gender": "MALE"},
            {"slot": "女衣", "item_name": "120女衣"},
        )
        self.assertEqual("BLOCKED", result["status"])

    @staticmethod
    def _fake_page(_url: str) -> dict[str, object]:
        content = "这是网页攻略正文，说明五开装备搭配和安全规则。" * 5
        return {
            "requested_url": "https://example.com/guide",
            "final_url": "https://example.com/guide",
            "site_name": "example.com",
            "title": "109五开装备攻略",
            "published_at": "2026-08-01",
            "fetched_at": "2026-08-11T10:00:00+00:00",
            "content_hash": "ABC123",
            "content_text": content,
            "summary": content[:80],
            "http_status": 200,
            "status": "FETCHED",
            "error_text": "",
        }

    def test_07_web_read_creates_pending_candidate(self) -> None:
        service = WebKnowledgeLearningService(self.runtime, self.rules, fetcher=self._fake_page)
        result = service.read_url("https://example.com/guide", target_library="GUIDE")
        self.assertEqual("PENDING", result["status"])
        self.assertEqual([], self.runtime.approved_knowledge_context())

    def test_08_review_flow_requires_human_confirmation(self) -> None:
        service = WebKnowledgeLearningService(self.runtime, self.rules, fetcher=self._fake_page)
        candidate = service.read_url("https://example.com/guide", target_library="PUBLIC")
        reviewed = service.review(candidate["knowledge_candidate_id"], approve=True, note="人工确认")
        self.assertEqual("CONFIRMED", reviewed["status"])
        self.assertEqual(1, len(self.runtime.approved_knowledge_context()))

    def test_09_duplicate_web_knowledge_is_one_candidate(self) -> None:
        service = WebKnowledgeLearningService(self.runtime, self.rules, fetcher=self._fake_page)
        first = service.read_url("https://example.com/guide", target_library="GUIDE")
        second = service.read_url("https://example.com/guide", target_library="GUIDE")
        self.assertEqual(first["knowledge_candidate_id"], second["knowledge_candidate_id"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(1, self.runtime.counts()["knowledge_candidates"])

    def test_10_ai_evidence_context_contains_rules_and_confirmed_only(self) -> None:
        service = WebKnowledgeLearningService(self.runtime, self.rules, fetcher=self._fake_page)
        candidate = service.read_url("https://example.com/guide", target_library="PUBLIC")
        self.assertEqual([], self.runtime.approved_knowledge_context())
        service.review(candidate["knowledge_candidate_id"], approve=True)
        context = self.rules.ai_context()
        context["relevant_rules"] = self.rules.relevant_rules("飞燕女使用剑")
        self.assertEqual("game_rule_database", context["database"])
        self.assertTrue(context["official_source"].startswith("https://"))
        self.assertEqual(candidate["knowledge_candidate_id"], self.runtime.approved_knowledge_context()[0]["knowledge_candidate_id"])

    def test_11_web_learning_never_overwrites_account_facts(self) -> None:
        before = self.accounts.get_latest_snapshot(self.account_ids[1])
        service = WebKnowledgeLearningService(self.runtime, self.rules, fetcher=self._fake_page)
        candidate = service.read_url("https://example.com/guide", target_library="PUBLIC")
        result = service.review(candidate["knowledge_candidate_id"], approve=True)
        after = self.accounts.get_latest_snapshot(self.account_ids[1])
        self.assertFalse(result["account_facts_modified"])
        self.assertEqual(before["snapshot_id"], after["snapshot_id"])

    def test_12_realtime_snapshot_remains_current_after_fact_base(self) -> None:
        fact = self.accounts.get_latest_snapshot(self.account_ids[1])
        realtime = self.accounts.save_sections_snapshot(
            self.account_ids[1],
            {"character": {"level": 109, "speed": 700}},
            source_type="REALTIME",
            source_priority=100,
            confirmation_status="CONFIRMED",
        )
        current = self.accounts.get_latest_snapshot(self.account_ids[1])
        self.assertEqual(realtime["snapshot_id"], current["snapshot_id"])
        self.assertEqual(700, current["character"]["speed"])
        self.assertIsNotNone(self.accounts.get_snapshot(self.account_ids[1], fact["snapshot_id"]))


if __name__ == "__main__":
    unittest.main()
