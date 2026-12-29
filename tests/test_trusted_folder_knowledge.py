from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.trusted_folder_knowledge import TrustedFolderKnowledgeService


class TrustedFolderKnowledgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.source = root / "威海卫"
        (self.source / "账号属性").mkdir(parents=True)
        (self.source / "物价").mkdir()
        (self.source / "参考数据").mkdir()
        account_text = "# 号2·龙V傲云0003\n- 门派：天宫\n- 等级：110\n- 攻修：5\n"
        (self.source / "账号属性" / "号2-龙V傲云0003.md").write_text(account_text, encoding="utf-8")
        (self.source / "账号属性" / "号2-龙V副本.md").write_text(account_text, encoding="utf-8")
        (self.source / "物价" / "物价表.md").write_text(
            "# 威海卫物价数据库\n|物品|摆摊价|\n|---|---|\n|风袋|150W|", encoding="utf-8"
        )
        (self.source / "参考数据" / "装备规则.md").write_text(
            "# 装备限制\n## 武器对照\n龙太子可用枪、扇。", encoding="utf-8"
        )
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        group = self.accounts.create_group({"group_name": "威海卫109五开", "server_name": "威海卫"})
        self.account_id = self.accounts.upsert_account(
            group, 2, {"character_name": "龙V傲云0003", "sect": "天宫", "account_type": "参战账号"}
        )
        self.knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        self.service = TrustedFolderKnowledgeService(
            self.source, self.accounts, self.knowledge, report_dir=root / "reports"
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_all_files_are_classified_and_duplicate_sources_merge(self) -> None:
        report = self.service.sync()
        self.assertEqual((4, 0), (report.scanned, report.failed))
        self.assertEqual(1, report.merged_sources)
        self.assertEqual(2, report.classification_counts["账号当前资料"])
        rows = self.knowledge.search_personal("威海卫真实资料", limit=20)
        self.assertEqual(3, len(rows))
        account = next(row for row in rows if row["source_type"] == "账号资料")
        self.assertEqual(self.account_id, account["linked_account_id"])
        self.assertEqual(2, account["recorded_source_count"])
        rules = next(row for row in rows if "游戏规则参考" in row["tags"])
        self.assertTrue(rules["reference_only"])
        self.assertIn("EQUIPMENT", rules["module_keys"])
        self.assertEqual(1, self.knowledge.personal_module_counts()["MARKET"])
        self.assertEqual(
            1, len(self.knowledge.list_personal_by_module("EQUIPMENT", "装备"))
        )

    def test_second_sync_is_idempotent(self) -> None:
        self.service.sync()
        second = self.service.sync()
        self.assertEqual((0, 3, 1, 0), (
            second.imported, second.unchanged, second.merged_sources, second.failed
        ))
        self.assertEqual(3, len(self.knowledge.search_personal("威海卫真实资料", limit=20)))

    def test_historical_archive_never_enters_current_module_view(self) -> None:
        historical = self.source / "历史快照_20260816_资料清洗器导出"
        current = self.source / "分析总结"
        historical.mkdir()
        current.mkdir()
        (historical / "梦幻西游五开终极方案V7.md").write_text(
            "# 五开终极方案V7\n旧灵饰跨号互换方案。", encoding="utf-8"
        )
        (current / "梦幻西游109五开终极方案V8_灵饰绑定修正版.md").write_text(
            "# 五开终极方案V8\n灵饰绑定，禁止跨号互换。", encoding="utf-8"
        )
        report = self.service.sync()
        self.assertEqual(0, report.failed)
        current_rows = self.knowledge.list_personal_by_module("STRATEGY")
        self.assertTrue(any("V8" in row["file_name"] for row in current_rows))
        self.assertFalse(any("V7" in row["file_name"] for row in current_rows))
        archive_rows = self.knowledge.list_personal_by_module(
            "HISTORICAL_ARCHIVE", include_historical=True
        )
        self.assertTrue(any("V7" in row["file_name"] for row in archive_rows))


if __name__ == "__main__":
    unittest.main()
