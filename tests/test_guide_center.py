from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from mh_growth_assistant.guide_center import (
    GuideCenterService,
    classify_guide_content,
    clean_display_title,
    format_fit_analysis,
)
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


def _write_guide(path: Path, *, document_id: str, original_name: str, content: str) -> None:
    path.write_text(
        "【来源信息】\n"
        f"document_id：{document_id}\n"
        f"原始文件路径：E:\\攻略\\{original_name}\n"
        "文件类型：MD\n"
        "修改时间：2026-08-14T08:00:00+08:00\n"
        f"来源信息：隔离测试；原文件={original_name}\n"
        "【正文】\n"
        f"# {Path(original_name).stem}\n{content}\n",
        encoding="utf-8",
    )


class GuideCenterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        self.runtime = RuntimeKnowledgeRepository(root / "runtime.sqlite3")
        self.guides = root / "guides"
        self.guides.mkdir()
        _write_guide(
            self.guides / "109五开抓鬼效率攻略.md", document_id="GUIDE-EASY",
            original_name="109五开抓鬼效率攻略.md", content="## 队伍要求\n适用于日常抓鬼和大小鬼。",
        )
        _write_guide(
            self.guides / "109五开地煞挑战攻略.md", document_id="GUIDE-HARD",
            original_name="109五开地煞挑战攻略.md", content="## 挑战准备\n地煞挑战需要完整装备、主宠和修炼资料。",
        )
        _write_guide(
            self.guides / "109装备符石养成攻略.md", document_id="GUIDE-EQUIP",
            original_name="109装备符石养成攻略.md", content="## 装备\n检查装备、符石和修炼缺口。",
        )
        _write_guide(
            self.guides / "001军火装备选择.md", document_id="GUIDE-ECONOMY",
            original_name="001军火装备选择.md",
            content="## 经营思路\n记录摆摊收货价、成交价、利润和库存周转，不讨论战斗属性。",
        )
        _write_guide(
            self.guides / "2025-01-007工匠清体流程.md", document_id="GUIDE-RESOURCE",
            original_name="2025-01-007工匠清体流程.md",
            content="## 清体流程\n5号摆摊账号负责体力、活力、仓库和材料管理。",
        )
        _write_guide(
            self.guides / "2026-03-015召唤兽技能数据大全.md", document_id="GUIDE-REFERENCE",
            original_name="2026-03-015召唤兽技能数据大全.md",
            content="## 查询表\n本文记录召唤兽技能规则、属性数据表和查询说明。",
        )
        self.knowledge.sync_knowledge_directory(self.guides)
        self.group_id = self.accounts.create_group({"group_name": "109测试五开", "server_name": "威海卫"})
        self.account_ids = []
        for slot in range(1, 7):
            account_id = self.accounts.upsert_account(
                self.group_id, slot,
                {
                    "character_name": f"测试角色{slot}", "sect": "普陀山",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                },
            )
            self.account_ids.append(account_id)
            self._save(account_id, complete=False)
        self.service = GuideCenterService(self.accounts, self.knowledge, self.runtime)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _save(self, account_id: int, *, complete: bool) -> None:
        character = {"level": 109, "health": 4000, "defense": 1000}
        cultivation = {"attack_cultivation": 5}
        equipment = [{"slot": "武器", "item_name": "测试武器", "damage_stat": 350}]
        pets = []
        if complete:
            character.update({"magic": 1800, "damage": 1200, "spell_damage": 800, "speed": 620})
            cultivation.update({"spell_cultivation": 10, "defense_cultivation": 10, "spell_defense_cultivation": 10})
            equipment = [
                {"slot": slot, "item_name": f"测试{slot}", "defense": 100}
                for slot in ("武器", "头盔/发钗", "项链", "衣服", "腰带", "鞋子")
            ]
            pets = [{"pet_name": "任务须弥", "growth": 1.25, "attack_aptitude": 1400, "skill_count": 5}]
        self.accounts.save_sections_snapshot(
            account_id,
            {"character": character, "cultivation": cultivation, "equipment": equipment, "pets": pets},
        )

    def card(self, title_token: str) -> dict:
        return next(row for row in self.service.list_guides() if title_token in row["title"])

    def test_home_cards_use_metadata_and_do_not_load_full_body(self) -> None:
        original = self.knowledge.get_guide_document
        self.knowledge.get_guide_document = lambda _key: (_ for _ in ()).throw(AssertionError("不应加载正文"))
        started = time.perf_counter()
        rows = self.service.list_guides(query="抓鬼")
        elapsed = time.perf_counter() - started
        self.knowledge.get_guide_document = original
        self.assertEqual(1, len(rows))
        self.assertIn("抓鬼", rows[0]["title"])
        self.assertLess(elapsed, 0.5)
        self.assertEqual("战斗攻略", rows[0]["guide_category"])

    def test_detail_is_lazy_and_contains_headings_and_source(self) -> None:
        detail = self.service.get_guide_detail(self.card("装备符石")["document_key"])
        self.assertIn("装备、符石和修炼", detail["content"])
        self.assertTrue(detail["headings"])
        self.assertTrue(detail["document_id"])

    def test_easy_and_hard_guides_receive_different_dynamic_fit(self) -> None:
        easy = self.service.analyze_fit(self.group_id, self.card("抓鬼")["document_key"])
        hard = self.service.analyze_fit(self.group_id, self.card("地煞")["document_key"])
        self.assertGreater(easy["score"], hard["score"])
        self.assertIn("日常", easy["difficulty"])
        self.assertEqual("挑战", hard["difficulty"])
        self.assertIn("修炼", " ".join(hard["gaps"]))
        self.assertIn("评价模型：战斗适配", format_fit_analysis(hard))

    def test_body_driven_guide_types_and_type_specific_models(self) -> None:
        military = self.service.analyze_fit(self.group_id, self.card("军火")["document_key"])
        resource = self.service.analyze_fit(self.group_id, self.card("清体")["document_key"])
        reference = self.service.analyze_fit(self.group_id, self.card("数据大全")["document_key"])
        self.assertEqual("经济攻略", military["guide_type"])
        self.assertEqual("经济适配", military["evaluation_model"])
        self.assertIn("辅助/摆摊账号", " ".join(military["advantages"]))
        self.assertEqual("资源管理攻略", resource["guide_type"])
        self.assertEqual("资源适配", resource["evaluation_model"])
        self.assertEqual("资料查询攻略", reference["guide_type"])
        self.assertEqual("资料价值", reference["evaluation_model"])
        self.assertIsNone(reference["score"])
        self.assertNotIn("战斗适配", format_fit_analysis(reference))

    def test_title_cleaning_preserves_original_and_removes_import_prefix(self) -> None:
        card = self.card("工匠清体")
        self.assertEqual("2025-01-007工匠清体流程", card["title"])
        self.assertEqual("工匠清体流程", card["display_title"])
        self.assertEqual("109五开抓鬼效率攻略", clean_display_title("109五开抓鬼效率攻略.md"))
        self.assertEqual("个人方案7.狂刷攻略", clean_display_title("个人方案7.狂刷攻略"))

    def test_classification_reads_body_not_only_title(self) -> None:
        result = classify_guide_content(
            "装备选择指南",
            "本文讲军火摆摊、收货、成交价、利润和库存周转，不涉及战斗。",
            "副本任务",
            "装备",
        )
        self.assertEqual("经济攻略", result["guide_type"])
        self.assertIn("正文", result["classification_sources"])

        cases = (
            ("乌鸡国流程", "副本怪物机制、击杀顺序和通关要求。", "战斗攻略"),
            ("摆摊方案", "记录收货、出货、利润和成交价。", "经济攻略"),
            ("修炼路线", "当前阶段优先补攻修和防修。", "养成攻略"),
            ("仓库清体", "管理体力、活力、库存与材料。", "资源管理攻略"),
            ("技能查询", "技能规则说明和属性数据表。", "资料查询攻略"),
        )
        for title, body, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(expected, classify_guide_content(title, body)["guide_type"])

    def test_account_update_changes_signature_and_fit(self) -> None:
        key = self.card("地煞")["document_key"]
        before = self.service.analyze_fit(self.group_id, key)
        for account_id in self.account_ids:
            self._save(account_id, complete=True)
        after = self.service.analyze_fit(self.group_id, key)
        self.assertNotEqual(before["source_signature"], after["source_signature"])
        self.assertGreater(after["score"], before["score"])

    def test_guide_update_invalidates_metadata_and_fit(self) -> None:
        key = self.card("抓鬼")["document_key"]
        before = self.service.analyze_fit(self.group_id, key)
        _write_guide(
            self.guides / "109五开抓鬼效率攻略.md", document_id="GUIDE-EASY",
            original_name="109五开抓鬼效率攻略.md", content="## 新版要求\n日常抓鬼新版补充装备检查。",
        )
        self.knowledge.sync_knowledge_directory(self.guides)
        refreshed = self.card("抓鬼")
        after = self.service.analyze_fit(self.group_id, refreshed["document_key"])
        self.assertNotEqual(before["source_signature"], after["source_signature"])

    def test_favorite_persists_in_existing_runtime_database(self) -> None:
        card = self.card("装备符石")
        self.assertTrue(self.service.toggle_favorite(card["document_key"]))
        again = GuideCenterService(self.accounts, self.knowledge, self.runtime)
        favorite = next(row for row in again.list_guides() if "装备符石" in row["title"])
        self.assertTrue(favorite["favorite"])

    def test_cached_fit_gap_can_enter_growth_route_without_hidden_reads(self) -> None:
        card = self.card("地煞")
        key = card["document_key"]
        self.service.analyze_fit(self.group_id, key)
        gaps = self.service.cached_growth_gaps(self.group_id)
        self.assertTrue(gaps)
        self.assertEqual(card["document_id"], gaps[0]["document_id"])


if __name__ == "__main__":
    unittest.main()
