from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
import sqlite3


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.panorama import AccountPanoramaService, format_account_panorama
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.database import connect_database
from mh_growth_assistant.knowledge_repository import KnowledgeRepository


def _write_cleaned_guide(path: Path, document_id: str, title: str, content: str) -> None:
    path.write_text(
        "【来源信息】\n"
        f"document_id：{document_id}\n"
        f"原始文件路径：E:\\攻略\\{title}\n"
        "文件类型：DOCX\n"
        "修改时间：2026-08-09T00:00:00+08:00\n"
        f"来源信息：测试攻略；原文件={title}\n"
        "【正文】\n"
        f"{content}\n",
        encoding="utf-8",
    )


class AccountPanoramaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        root = Path(self.temp_directory.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.group_id = self.accounts.create_group(
            {"group_name": "全景测试五开", "server_name": "威海卫"}
        )
        self.account_id = self.accounts.upsert_account(
            self.group_id,
            1,
            {
                "character_name": "109无底洞1号",
                "sect": "无底洞",
                "role_position": "队长/固伤",
                "status": "ACTIVE",
            },
        )
        self.service = AccountPanoramaService(self.accounts, self.analysis)

    def tearDown(self) -> None:
        self.temp_directory.cleanup()

    def _create_full_snapshot(self, hp: int) -> dict:
        return self.accounts.save_sections_snapshot(
            self.account_id,
            {
                "identity": {
                    "account_name": "109无底洞1号",
                    "character_name": "109无底洞1号",
                    "server_name": "威海卫",
                    "sect": "无底洞",
                    "slot_no": 1,
                    "role_position": "队长/固伤",
                },
                "character": {
                    "level": 109,
                    "hp": hp,
                    "mp": 2200,
                    "damage": 1600,
                    "spell_damage": 900,
                    "defense": 1250,
                    "speed": 880,
                    "strength": 100,
                    "magic": 100,
                    "constitution": 100,
                    "endurance": 100,
                    "agility": 600,
                },
                "equipment": [
                    {
                        "slot": "武器",
                        "item_name": "100级敏捷武器",
                        "item_level": 100,
                        "primary_stats": "敏捷+32",
                        "special_effects": "水清诀",
                        "set_effect": "敏捷套",
                        "gem_summary": "太阳石8段",
                        "acquisition_cost_yuan": 380,
                    }
                ],
                "pets": [
                    {
                        "pet_name": "日常须弥",
                        "pet_type": "法宠",
                        "pet_level": 119,
                        "growth": 1.24,
                        "qualification_summary": "法资2800",
                        "skills_summary": "须弥/高魔心",
                        "attribute_summary": "灵力980",
                        "purpose": "日常任务",
                    }
                ],
                "pet_equipment": [
                    {
                        "equipment_type": "项圈",
                        "item_name": "疾风项圈",
                        "item_level": 105,
                        "linked_pet_name": "日常须弥",
                        "primary_stats": "速度+28",
                        "skills_summary": "灵法",
                        "acquisition_cost_yuan": 120,
                    }
                ],
                "cultivation": {
                    "attack_cultivation": 10,
                    "spell_cultivation": 17,
                    "defense_cultivation": 15,
                    "resistance_cultivation": 15,
                    "pet_spell_cultivation": 15,
                    "school_skill_summary": "主技能119",
                },
                "resources": {
                    "game_coin_wan": 3200,
                    "reserve_coin_wan": 8000,
                    "available_cash_yuan": 500,
                    "inventory_summary": "强化石和宝石",
                },
            },
            snapshot_note="用户确认导入",
            source_links=(
                {
                    "import_batch_id": 1,
                    "import_segment_id": 1,
                    "source_file_name": "账号详情.docx",
                    "source_file_path": "E:/资料/账号详情.docx",
                    "source_file_type": "DOCX",
                    "source_file_hash": "abc",
                    "parsed_content_types": "人物属性,装备,宝宝",
                },
            ),
        )

    def _save_completed_analysis(self, snapshot_id: int) -> int:
        run_id = self.analysis.create_analysis_run(
            {
                "group_id": self.group_id,
                "user_goal": "最低成本提升账号价值",
                "prompt_rule_version": "test-v1",
                "model_parameters": {},
                "snapshot_ids": [snapshot_id],
                "personal_document_ids": [],
                "guide_document_ids": ["DOC-1"],
                "price_record_ids": [],
                "investment_ids": [],
                "completeness": {"complete": True},
                "shortfalls": ["灵饰资料仍需补充"],
                "evidence_registry": {
                    "document_id:DOC-1": {
                        "document_id": "DOC-1",
                        "file_name": "109五开装备提升攻略.docx",
                        "source_position": "正文第1行附近",
                        "snippet": "先核对灵饰属性和市场价格。",
                        "category": "装备提升",
                        "tags": "109,五开,灵饰",
                    }
                },
            }
        )
        final_output = {
            "plans": [
                {
                    "plan_code": "A",
                    "title": "最低现金投入",
                    "summary": "优先使用自产资源补齐灵饰",
                    "confidence": "中",
                    "risk_summary": "价格会波动",
                    "steps": [
                        {
                            "current_problem": "灵饰资料仍需补充",
                            "action": "先记录灵饰属性并核对价格",
                            "reason": "当前档案缺少灵饰",
                            "cash_cost": "待询价",
                            "game_coin_cost": "待询价",
                            "time_cost": "1小时",
                            "expected_improvement": "补齐决策依据",
                            "risk": "资料可能过期",
                            "confidence": "中",
                            "source_ids": [
                                f"snapshot_id:{snapshot_id}",
                                "document_id:DOC-1",
                            ],
                        }
                    ],
                }
            ]
        }
        self.analysis.complete_analysis_run(
            run_id,
            status="COMPLETED",
            raw_output="{}",
            validation={"passed": True},
            final_output=final_output,
        )
        return run_id

    def test_full_panorama_contains_all_sections_sources_investment_and_ai_summary(self) -> None:
        snapshot = self._create_full_snapshot(5200)
        investment_id = self.accounts.add_investment(
            {
                "group_id": self.group_id,
                "account_id": self.account_id,
                "investment_date": "2026-08-09",
                "category": "EQUIPMENT",
                "target_name": "敏捷武器",
                "cash_cost_yuan": 380,
                "game_coin_cost_wan": 0,
                "status": "COMPLETED",
            }
        )
        run_id = self._save_completed_analysis(snapshot["snapshot_id"])

        data = self.service.build(self.account_id)
        rendered = format_account_panorama(data)
        for heading in (
            "【基础信息】", "【人物属性】", "【人物装备】", "【宠物列表】",
            "【宠物装备】", "【修炼与资源】", "【投资记录】", "【AI分析摘要】",
            "【原始文件来源】",
        ):
            self.assertIn(heading, rendered)
        self.assertIn("疾风项圈", rendered)
        self.assertIn(f"analysis_run_id:{run_id}", rendered)
        self.assertIn("账号详情.docx", rendered)
        self.assertIn("先记录灵饰属性并核对价格", rendered)
        self.assertIn("【成长路线攻略依据】", rendered)
        self.assertIn("109五开装备提升攻略.docx", rendered)
        self.assertEqual(investment_id, data["investments"][0]["investment_id"])
        self.assertTrue(data["ai_summary"]["uses_selected_snapshot"])

    def test_historical_snapshot_can_be_viewed_and_is_not_overwritten(self) -> None:
        first = self._create_full_snapshot(5000)
        second = self.accounts.save_sections_snapshot(
            self.account_id,
            {"character": {"hp": 5600}},
            snapshot_note="第二次确认",
        )
        old = self.service.build(self.account_id, first["snapshot_id"])
        latest = self.service.build(self.account_id, second["snapshot_id"])
        self.assertEqual(5000, old["snapshot"]["character"]["hp"])
        self.assertEqual(5600, latest["snapshot"]["character"]["hp"])
        self.assertEqual([2, 1], [item["version_no"] for item in latest["versions"]])

    def test_completeness_health_score_and_growth_changes_are_evidence_based(self) -> None:
        first = self._create_full_snapshot(5000)
        second = self.accounts.save_sections_snapshot(
            self.account_id,
            {
                "character": {"hp": 5600, "speed": 900},
                "equipment": [
                    {
                        "slot": "鞋子",
                        "item_name": "120级速度鞋",
                        "item_level": 120,
                        "primary_stats": "速度+55",
                    }
                ],
            },
            snapshot_note="成长评分复核",
        )
        data = self.service.build(self.account_id, second["snapshot_id"])
        # 第二个快照只确认了气血和速度，因此不能把未提供字段误判为完整。
        self.assertEqual(17, data["completeness"]["sections"]["人物"]["percent"])
        self.assertEqual(10, data["completeness"]["sections"]["装备"]["percent"])
        self.assertIn("宠装", data["completeness"]["sections"])
        self.assertGreaterEqual(data["health_score"]["score"], 0)
        self.assertLessEqual(data["health_score"]["score"], 100)
        self.assertIn("不代表战斗力", data["health_score"]["basis_note"])
        self.assertIn("气血+600", "；".join(data["growth_changes"]["attribute_changes"]))
        self.assertIn("速度+20", "；".join(data["growth_changes"]["attribute_changes"]))
        self.assertIn("移除武器", "；".join(data["growth_changes"]["equipment_changes"]))
        rendered = format_account_panorama(data)
        for heading in ("【账号成长评分】", "【资料完整度】", "【成长变化】"):
            self.assertIn(heading, rendered)
        self.assertEqual(5000, self.accounts.get_snapshot(
            self.account_id, first["snapshot_id"]
        )["character"]["hp"])

    def test_value_and_investment_effect_histories_are_append_only(self) -> None:
        self._create_full_snapshot(5200)
        first_value = self.accounts.add_account_value(
            {
                "account_id": self.account_id,
                "total_value_yuan": 5000,
                "valuation_source": "人工盘点",
                "valuation_time": "2026-08-01",
            }
        )
        second_value = self.accounts.add_account_value(
            {
                "account_id": self.account_id,
                "total_value_yuan": 5600,
                "valuation_source": "复核记录",
                "valuation_time": "2026-08-09",
                "equipment_value_yuan": 2000,
                "pet_value_yuan": 1600,
            }
        )
        investment_id = self.accounts.add_investment(
            {
                "group_id": self.group_id,
                "account_id": self.account_id,
                "investment_date": "2026-08-09",
                "category": "EQUIPMENT",
                "target_name": "购买150武器",
                "cash_cost_yuan": 800,
                "game_coin_cost_wan": 0,
                "status": "COMPLETED",
            }
        )
        first_effect = self.accounts.add_investment_effect(
            {
                "investment_id": investment_id,
                "account_id": self.account_id,
                "before_damage": 1600,
                "after_damage": 1750,
                "before_speed": 880,
                "after_speed": 880,
                "before_efficiency": "抓鬼25对/小时",
                "after_efficiency": "抓鬼27对/小时",
                "attribute_change": "伤害+150",
                "before_account_value_yuan": 5000,
                "after_account_value_yuan": 5600,
                "user_review": "提升有效",
            }
        )
        second_effect = self.accounts.add_investment_effect(
            {
                "investment_id": investment_id,
                "account_id": self.account_id,
                "before_damage": 1600,
                "after_damage": 1760,
                "user_review": "一周后复核",
            }
        )
        self.assertEqual(
            [second_value, first_value],
            [item["value_record_id"] for item in self.accounts.list_account_values(self.account_id)],
        )
        self.assertEqual(
            [second_effect, first_effect],
            [item["effect_record_id"] for item in self.accounts.list_investment_effects(self.account_id)],
        )
        data = self.service.build(self.account_id)
        self.assertEqual(5600, data["current_status"]["current_value_yuan"])
        with connect_database(self.accounts.database_path) as connection:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "不可覆盖"):
                connection.execute(
                    "UPDATE account_value_records SET total_value_yuan = 1 "
                    "WHERE value_record_id = ?",
                    (first_value,),
                )
        with connect_database(self.accounts.database_path) as connection:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "不可删除"):
                connection.execute(
                    "DELETE FROM investment_effect_records WHERE effect_record_id = ?",
                    (first_effect,),
                )

    def test_account_page_auto_associates_relevant_guides_with_provenance(self) -> None:
        root = Path(self.temp_directory.name)
        guide_dir = root / "guides"
        guide_dir.mkdir()
        _write_cleaned_guide(
            guide_dir / "DOC-109.txt",
            "DOC-109",
            "109无底洞五开提升攻略.docx",
            "109无底洞五开应先核对装备、宝宝和副本能力。",
        )
        _write_cleaned_guide(
            guide_dir / "DOC-EQUIP.txt",
            "DOC-EQUIP",
            "装备提升攻略.docx",
            "装备提升需要记录宝石、特技和投入成本。",
        )
        knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        knowledge.sync_knowledge_directory(guide_dir)
        self._create_full_snapshot(5200)
        panorama = AccountPanoramaService(self.accounts, self.analysis, knowledge)
        data = panorama.build(self.account_id)
        self.assertTrue(data["recommended_reading"])
        self.assertTrue(
            all(item["document_id"] and item["source_position"] for item in data["recommended_reading"])
        )
        rendered = format_account_panorama(data)
        self.assertIn("【推荐阅读】", rendered)
        self.assertIn("document_id:DOC-", rendered)


if __name__ == "__main__":
    unittest.main()
