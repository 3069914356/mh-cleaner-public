from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.batch_import import BatchImportService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.personal_loader import LoadedPersonalDocument
from mh_growth_assistant.repository import GrowthRepository


class RealImportRuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.accounts = GrowthRepository(self.root / "accounts.sqlite3")
        self.knowledge = KnowledgeRepository(self.root / "knowledge.sqlite3")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_six_account_markdown_is_split_with_source_positions_and_non_combat_flag(self):
        source = self.root / "账号属性全表.md"
        blocks = [
            "# 梦幻西游109五开\n\n> 区服：山东五区·威海卫\n",
        ]
        for slot in range(1, 7):
            role = "·摆摊专用·不参战" if slot == 6 else ""
            blocks.append(
                f"## 号{slot}·角色{slot}（109PT{role}）\n\n"
                "| 项目 | 数据 |\n|---|---|\n"
                "| 等级 | 109 |\n| 门派 | 普陀山 |\n| 法修 | 9 |\n\n"
                "### 装备\n\n| 部位 | 等级 | 属性 |\n|---|---|---|\n"
                "| 鞋子 | 80 | 速度16 |\n\n"
                "### 宝宝\n\n鬼将115级·连击·必杀\n"
                "- 穿仓库85宠装3件\n- 进阶第2优先\n"
            )
        blocks.append(
            "# B. 物价表（2026-08-09）\n\n"
            "| 物品 | 价格 |\n|---|---|\n| 试剑石 | 80W |\n"
        )
        source.write_text("\n".join(blocks), encoding="utf-8")
        service = BatchImportService(
            self.root / "imports.sqlite3", self.accounts, self.knowledge
        )

        preview = service.create_preview([source], import_mode="FIRST_IMPORT")
        accounts = service.get_account_preview(preview.batch_id)
        prices = service.get_price_preview(preview.batch_id)

        self.assertEqual("威海卫109五开", accounts["batch"]["group_label"])
        self.assertEqual(6, accounts["account_count"])
        self.assertEqual([1, 2, 3, 4, 5, 6], [row["slot_no"] for row in accounts["accounts"]])
        self.assertEqual("辅助账号", accounts["accounts"][-1]["account_type"])
        self.assertTrue(all(row["source_positions"] for row in accounts["accounts"]))
        self.assertTrue(
            all("原文第" in row["source_positions"][0]["source_position"] for row in accounts["accounts"])
        )
        self.assertTrue(all(row["pet_count"] == 1 for row in accounts["accounts"]))
        self.assertEqual(1, prices["unique_count"])
        self.assertEqual(0, prices["formal_write"])

    def test_short_and_full_character_names_merge_by_slot_without_extra_accounts(self):
        full = self.root / "全量.md"
        short = self.root / "属性表.md"
        full.write_text(
            "# 109五开\n## 号1·执念莫有情（109PT）\n等级：109\n门派：普陀山\n"
            "## 号2·龙V傲云0003（110TG）\n等级：110\n门派：天宫\n",
            encoding="utf-8",
        )
        short.write_text(
            "# 属性\n## 号1·执念（109PT）\n法修：9\n"
            "## 号2·龙V傲云0003（110TG）\n攻修：5\n",
            encoding="utf-8",
        )
        service = BatchImportService(
            self.root / "aliases.sqlite3", self.accounts, self.knowledge
        )
        result = service.create_preview([full, short], import_mode="FIRST_IMPORT")
        accounts = service.get_account_preview(result.batch_id)["accounts"]
        self.assertEqual(2, len(accounts))
        self.assertEqual("执念莫有情", accounts[0]["character_name"])

    def test_deepseek_plans_and_raw_prices_are_separated_from_accounts(self):
        sources = {
            "符石属性推荐方案.docx": "分析方案。装备建议：调整符石。五开规划：先核对角色。",
            "终极方案V7.docx": "培养路线。宝宝建议：更换主宠。投资建议：控制预算。",
            "养号流循环变现模式.docx": "五开规划与投资建议。培养路线分为三个阶段。",
            "[原始资料]法宝价格参考_2026-08-07.md": (
                "# 法宝价格参考\n| 物品 | 价格 |\n|---|---|\n| 金甲仙衣 | 65W |"
            ),
        }
        paths: list[Path] = []
        for name in sources:
            path = self.root / "deepseek分析" / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"fixture")
            paths.append(path)

        def loader(path: Path) -> LoadedPersonalDocument:
            return LoadedPersonalDocument(
                file_name=path.name,
                file_path=str(path),
                file_type=path.suffix.lstrip(".").upper(),
                modified_time="2026-08-09T10:00:00+08:00",
                content=sources[path.name],
            )

        service = BatchImportService(
            self.root / "deepseek.sqlite3",
            self.accounts,
            self.knowledge,
            loader=loader,
        )
        preview = service.create_preview(paths, import_mode="FIRST_IMPORT")
        account_preview = service.get_account_preview(preview.batch_id)
        ai_preview = service.get_ai_history_preview(preview.batch_id)
        price_preview = service.get_price_preview(preview.batch_id)

        self.assertEqual(0, account_preview["account_count"])
        self.assertEqual(3, ai_preview["plan_count"])
        self.assertTrue(all(row["source_type"] == "AI历史方案" for row in ai_preview["plans"]))
        self.assertTrue(all(row["reference_only"] for row in ai_preview["plans"]))
        self.assertEqual(1, price_preview["unique_count"])
        self.assertEqual("price_records", price_preview["destination_after_confirmation"])
        self.assertFalse(price_preview["formal_write"])

    def test_aliases_do_not_create_false_conflicts_and_supplements_do_not_block(self):
        full = self.root / "全量汇编.md"
        short = self.root / "账号属性全表.md"
        full.write_text(
            "# 威海卫109五开\n> 区服：山东五区·威海卫（14年老区）\n"
            "## 号1·执念莫有情（109PT·队长·主固伤）\n"
            "等级：109\n门派：普陀山\n### 宝宝\n宝宝名称：鬼将\n技能：—\n",
            encoding="utf-8",
        )
        short.write_text(
            "# 属性表\n> 区服：山东五区·威海卫\n"
            "## 号1·执念（109PT·队长）\n"
            "等级：109\n门派：普陀山\n### 宝宝\n宝宝名称：鬼将\n技能：连击·必杀\n",
            encoding="utf-8",
        )
        service = BatchImportService(
            self.root / "supplements.sqlite3", self.accounts, self.knowledge
        )
        result = service.create_preview([full, short], import_mode="FIRST_IMPORT")
        preview = service.get_preview(result.batch_id)
        conflicts = preview["conflicts"]

        self.assertFalse(any(row["field_name"] in {"character_name", "server_name"} for row in conflicts))
        self.assertTrue(conflicts)
        self.assertTrue(all(row["conflict_category"] == "C" for row in conflicts))
        self.assertTrue(all(not row["blocking"] for row in conflicts))
        account = service.get_account_preview(result.batch_id)["accounts"][0]
        service.confirm_preview_account(result.batch_id, account["account_key"])
        confirmed = service.confirm_batch(result.batch_id)
        self.assertEqual(1, len(confirmed.snapshot_ids))

    def test_final_confirmation_preview_keeps_auxiliary_account_prices_and_ai_plans(self):
        account_source = self.root / "威海卫最终资料.md"
        blocks = ["# 威海卫109五开\n\n> 区服：山东五区·威海卫\n"]
        for slot in range(1, 7):
            role = "·摆摊专用·不参战" if slot == 5 else ""
            blocks.append(
                f"## 号{slot}·最终角色{slot}（109PT{role}）\n"
                "等级：109\n门派：普陀山\n### 装备\n| 部位 | 属性 |\n|---|---|\n"
                "| 鞋子 | 速度40 |\n### 宝宝\n鬼将115级·连击\n"
            )
        blocks.append(
            "# B. 物价表（2026-08-09）\n| 物品 | 价格 |\n|---|---|\n| 试剑石 | 80W |\n"
        )
        account_source.write_text("\n".join(blocks), encoding="utf-8")
        ai_paths = []
        for index in range(1, 4):
            path = self.root / f"DeepSeek历史方案{index}.docx"
            path.write_text(
                "分析方案。装备建议、宝宝建议、五开规划、投资建议。",
                encoding="utf-8",
            )
            ai_paths.append(path)

        def loader(path: Path) -> LoadedPersonalDocument:
            return LoadedPersonalDocument(
                file_name=path.name,
                file_path=str(path),
                file_type=path.suffix.lstrip(".").upper(),
                modified_time="2026-08-09T10:00:00+08:00",
                content=path.read_text(encoding="utf-8"),
            )

        service = BatchImportService(
            self.root / "final-preview.sqlite3",
            self.accounts,
            self.knowledge,
            loader=loader,
        )
        result = service.create_preview(
            [account_source, *ai_paths], import_mode="FIRST_IMPORT"
        )
        final = service.get_final_confirmation_preview(result.batch_id)

        self.assertEqual("威海卫109五开", final["group_name"])
        self.assertEqual(6, final["account_count"])
        self.assertEqual([1, 2, 3, 4, 6], [row["slot_no"] for row in final["combat_accounts"]])
        self.assertEqual([5], [row["slot_no"] for row in final["auxiliary_accounts"]])
        self.assertEqual(1, final["price_count"])
        self.assertEqual("price_records", final["price_destination"])
        self.assertEqual(3, final["historical_ai_plan_count"])
        self.assertEqual("AI历史方案", final["historical_ai_source_type"])
        self.assertTrue(final["historical_ai_reference_only"])
        self.assertEqual(6, final["will_create"]["account_count"])
        self.assertFalse(final["confirmation_allowed"])
        self.assertFalse(final["formal_write"])
        self.assertFalse(final["formal_ai_analysis"])
        self.assertTrue(any("价格写入服务未连接" in item for item in final["blocking_reasons"]))

    def test_confirmed_final_import_writes_six_accounts_163_historical_prices_and_three_plans(self):
        source = self.root / "威海卫正式导入.md"
        blocks = ["# 威海卫109五开\n\n> 区服：山东五区·威海卫\n"]
        for slot in range(1, 7):
            role = "·辅助账号·摆摊专用·不参战" if slot == 5 else ""
            blocks.append(
                f"## 号{slot}·正式角色{slot}（109PT{role}）\n"
                "等级：109\n门派：普陀山\n### 装备\n"
                "| 部位 | 属性 |\n|---|---|\n| 鞋子 | 速度40 |\n"
                "### 宝宝\n鬼将115级·连击\n"
            )
        price_rows = "\n".join(f"| 历史物品{i} | {i}W |" for i in range(1, 164))
        blocks.append(
            "# B. 物价表（2026-08-09）\n| 物品 | 价格 |\n|---|---|\n" + price_rows
        )
        source.write_text("\n".join(blocks), encoding="utf-8")
        ai_paths = []
        for index in range(1, 4):
            path = self.root / f"DeepSeek正式方案{index}.md"
            path.write_text(
                f"# 分析方案{index}\n装备建议、宝宝建议、五开规划、投资建议。",
                encoding="utf-8",
            )
            ai_paths.append(path)

        analysis = AnalysisRepository(self.root / "analysis.sqlite3")
        service = BatchImportService(
            self.root / "formal-import.sqlite3",
            self.accounts,
            self.knowledge,
            analysis_repository=analysis,
        )
        preview = service.create_preview([source, *ai_paths], import_mode="FIRST_IMPORT")
        account_preview = service.get_account_preview(preview.batch_id)
        self.assertEqual(6, account_preview["account_count"])
        for row in account_preview["accounts"]:
            service.confirm_preview_account(preview.batch_id, row["account_key"])

        final = service.get_final_confirmation_preview(preview.batch_id)
        self.assertEqual((6, 163, 3), (
            final["account_count"], final["price_count"], final["historical_ai_plan_count"]
        ))
        self.assertTrue(final["confirmation_allowed"])
        result = service.confirm_final_import(
            preview.batch_id,
            expected_account_count=6,
            expected_price_count=163,
            expected_ai_plan_count=3,
            proposed_group_name="威海卫109五开",
            proposed_server_name="威海卫",
        )

        accounts = self.accounts.list_accounts(result.confirmation.group_id)
        self.assertEqual([1, 2, 3, 4, 5, 6], [row["slot_no"] for row in accounts])
        self.assertEqual(
            [1, 2, 3, 4, 6],
            [row["slot_no"] for row in accounts if row["account_type"] == "参战账号"],
        )
        self.assertEqual("辅助账号", accounts[4]["account_type"])
        self.assertEqual(6, len(result.confirmation.snapshot_ids))
        self.assertEqual(163, len(result.price_record_ids))
        self.assertTrue(all(row["is_realtime"] == 0 for row in analysis.list_price_records(limit=500)))
        plans = self.knowledge.search_personal(
            "", linked_group_id=result.confirmation.group_id, limit=100
        )
        ai_plans = [row for row in plans if row["source_type"] == "AI历史方案"]
        self.assertEqual(3, len(ai_plans))
        self.assertTrue(all(row["reference_only"] for row in ai_plans))


if __name__ == "__main__":
    unittest.main()
