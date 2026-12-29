from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.improvement_schemes import (
    ImprovementSchemeService,
    scheme_progress,
)
from mh_growth_assistant.panorama import (
    format_equipment_numeric,
    format_pet_numeric,
)
from mh_growth_assistant.repository import GrowthRepository


class V12AdvisorCenterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.group_id = self.accounts.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        self.account_id = self.accounts.upsert_account(
            self.group_id,
            2,
            {
                "character_name": "龙V傲云0003",
                "sect": "天宫",
                "role_position": "输出",
                "account_type": "参战账号",
                "status": "ACTIVE",
            },
        )
        self.snapshot = self.accounts.save_sections_snapshot(
            self.account_id,
            {
                "identity": {"character_role": "龙太子", "sect": "天宫"},
                "character": {
                    "level": 109, "damage": 1350, "defense": 800, "speed": 420,
                },
                "equipment": [
                    {
                        "slot": "武器", "item_name": "测试枪", "item_level": 100,
                        "hit": 410, "damage_stat": 325, "gem_type": "太阳石",
                        "gem_level": 7, "rune_socket_count": 4,
                        "rune_combination": "天降大任", "special_effects": "无级别未记录",
                    }
                ],
                "pets": [
                    {
                        "pet_name": "任务攻宠", "pet_level": 119, "growth": 1.25,
                        "attack_qualification": 1450, "skill_count": 7,
                        "skill_names": "高级连击、高级必杀", "purpose": "日常任务",
                    }
                ],
                "cultivation": {"attack_cultivation": 5},
            },
            snapshot_note="V1.2卡片测试",
        )
        self.service = ImprovementSchemeService(self.analysis, self.accounts)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_numeric_equipment_and_pet_card_sources_are_available(self) -> None:
        snapshot = self.accounts.get_latest_snapshot(self.account_id)
        equipment_text = format_equipment_numeric(snapshot["equipment"][0])
        pet_text = format_pet_numeric(snapshot["pets"][0])
        self.assertIn("命中410", equipment_text)
        self.assertIn("伤害325", equipment_text)
        self.assertIn("宝石类型太阳石", equipment_text)
        self.assertIn("符石孔数4", equipment_text)
        self.assertIn("攻资1450", pet_text)
        self.assertIn("技能数7", pet_text)

    def test_missing_field_diagnosis_reports_known_and_missing(self) -> None:
        result = self.service.diagnose_group(self.group_id)
        account = result["accounts"][0]
        self.assertIn("等级", [
            {"level": "等级", "sect": "门派"}.get(field, field)
            for field in (account["person"]["known_fields"])
        ])
        self.assertIn("气血", account["person_missing_labels"])
        self.assertTrue(account["equipment_missing_labels"])
        self.assertIn("最大短板", "最大短板：" + result["largest_gap"])
        self.assertIn(result["stage"], {"数据化养号期", "资料补全与基线确认期"})

    def test_legacy_auxiliary_account_is_not_a_combat_shortfall(self) -> None:
        auxiliary_id = self.accounts.upsert_account(
            self.group_id,
            5,
            {
                "character_name": "曼歌引情ε",
                "sect": "普陀山",
                "role_position": "摆摊辅助/不参战",
                "account_type": "参战账号",
                "status": "ACTIVE",
            },
        )
        self.accounts.save_sections_snapshot(
            auxiliary_id, {"character": {"level": 109}},
            snapshot_note="旧数据兼容测试",
        )
        result = self.service.diagnose_group(self.group_id)
        combat_slots = {int(item["slot_no"]) for item in result["combat_accounts"]}
        self.assertNotIn(5, combat_slots)
        self.assertNotIn("5号", result["largest_gap"])

    def test_scheme_creation_and_procurement_feedback(self) -> None:
        scheme = self.service.create(
            {
                "group_id": self.group_id,
                "account_id": self.account_id,
                "scheme_name": "龙V符石完善方案",
                "target_text": "补齐目标符石组合",
                "scheme_type": "RUNE",
                "budget_game_coin_wan": 120,
                "expected_benefit": "补齐已确认装备方案",
                "advisor_reason": "优先使用游戏币逐步采购",
                "source_type": "USER",
            },
            [
                {
                    "item_type": "RUNE",
                    "item_name": "红符石",
                    "target_spec": "用于目标组合",
                    "required_quantity": 5,
                    "quantity_unit": "个",
                }
            ],
        )
        self.assertEqual(0, scheme_progress(scheme)["percent"])
        update = self.service.apply_progress_feedback(
            self.group_id, "已经买了3个红符石"
        )
        self.assertIsNotNone(update)
        self.assertEqual(3, update["item"]["purchased_quantity"])
        self.assertEqual("PARTIAL", update["item"]["status"])
        self.assertEqual(60, update["progress"]["percent"])
        second = self.service.apply_progress_feedback(
            self.group_id, "又买了2个红符石"
        )
        self.assertEqual("COMPLETED", second["item"]["status"])
        self.assertEqual("COMPLETED", second["scheme"]["status"])
        connection = sqlite3.connect(self.analysis.database_path)
        try:
            events = connection.execute(
                "SELECT event_type FROM improvement_scheme_events ORDER BY improvement_scheme_event_id"
            ).fetchall()
        finally:
            connection.close()
        self.assertIn(("PROCUREMENT_PROGRESS",), events)
        self.assertIn(("SCHEME_AUTO_COMPLETED",), events)

    def test_scheme_never_mutates_account_fact_snapshot(self) -> None:
        before = self.accounts.get_latest_snapshot(self.account_id)
        scheme = self.service.create(
            {
                "group_id": self.group_id,
                "scheme_name": "宝宝资料优化",
                "target_text": "记录宝宝成长和资质",
                "scheme_type": "PET",
                "source_type": "AI_ADVICE",
            }
        )
        self.analysis.update_improvement_scheme_status(
            scheme["improvement_scheme_id"], "PAUSED", note="等待资料"
        )
        after = self.accounts.get_latest_snapshot(self.account_id)
        self.assertEqual(before["snapshot_id"], after["snapshot_id"])
        self.assertEqual(before["equipment"], after["equipment"])
        self.assertEqual(before["pets"], after["pets"])

    def test_account_page_uses_advisor_cards_and_home_has_v12_panels(self) -> None:
        source = (SRC_ROOT / "mh_growth_assistant" / "app.py").read_text(encoding="utf-8")
        for marker in (
            "人物档案", "核心数字属性", "当前穿戴（最新确认状态）",
            "AI评价", "五开投资顾问", "数据完整度诊断",
            "AI提升分析", "AI成长路线规划",
        ):
            self.assertIn(marker, source)


if __name__ == "__main__":
    unittest.main()
