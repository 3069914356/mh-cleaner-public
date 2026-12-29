from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.data_environment import (
    CLEAR_TEST_CONFIRMATION,
    DATABASE_FILENAMES,
    PRODUCTION,
    TEST,
    DataEnvironmentManager,
    EnvironmentSafetyError,
)
from mh_growth_assistant.repository import GrowthRepository


class DataEnvironmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.data_root = Path(self.temp.name) / "data"
        self.manager = DataEnvironmentManager(self.data_root)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_legacy_unknown_data_is_copied_to_production_and_left_protected(self):
        legacy = self.data_root / DATABASE_FILENAMES["accounts"]
        legacy_repository = GrowthRepository(legacy)
        legacy_repository.create_group({"group_name": "旧数据按正式保护"})

        migrated = self.manager.ensure_layout()
        production = self.manager.paths_for(PRODUCTION).accounts
        self.assertTrue(legacy.exists())
        self.assertTrue(production.exists())
        self.assertEqual(1, len(migrated))
        self.assertEqual(
            "旧数据按正式保护",
            GrowthRepository(production).list_groups()[0]["group_name"],
        )
        self.assertEqual(
            "LEGACY_PROTECTED_COPY",
            self.manager.list_audit_events(limit=1)[0]["event_type"],
        )

    def test_cleanup_only_moves_test_database_and_never_changes_production(self):
        self.manager.ensure_layout(migrate_legacy=False)
        production_paths = self.manager.paths_for(PRODUCTION)
        test_paths = self.manager.paths_for(TEST)
        production_repository = GrowthRepository(production_paths.accounts)
        test_repository = GrowthRepository(test_paths.accounts)
        production_repository.create_group({"group_name": "真实五开"})
        test_repository.create_group({"group_name": "测试五开"})

        preview = self.manager.preview_test_cleanup()
        self.assertEqual(1, preview["database_count"])
        self.assertGreater(preview["total_records"], 0)
        with self.assertRaisesRegex(EnvironmentSafetyError, "正式数据环境"):
            self.manager.clear_test_data(
                preview_token=preview["preview_token"],
                confirmation_text=CLEAR_TEST_CONFIRMATION,
                active_environment=TEST,
            )
        with self.assertRaisesRegex(EnvironmentSafetyError, "二次确认"):
            self.manager.clear_test_data(
                preview_token=preview["preview_token"],
                confirmation_text="确认",
                active_environment=PRODUCTION,
            )

        result = self.manager.clear_test_data(
            preview_token=preview["preview_token"],
            confirmation_text=CLEAR_TEST_CONFIRMATION,
            active_environment=PRODUCTION,
        )
        self.assertFalse(test_paths.accounts.exists())
        self.assertTrue(Path(result["backup_path"]).joinpath(test_paths.accounts.name).exists())
        self.assertEqual(
            "真实五开",
            GrowthRepository(production_paths.accounts).list_groups()[0]["group_name"],
        )
        self.assertEqual("TEST_CLEANUP", self.manager.list_audit_events(limit=1)[0]["event_type"])

    def test_test_data_list_shows_type_time_source_and_test_marker(self):
        self.manager.ensure_layout(migrate_legacy=False)
        test_paths = self.manager.paths_for(TEST)
        repository = GrowthRepository(test_paths.accounts)
        repository.create_group({"group_name": "测试清单"})
        rows = self.manager.list_data_rows(TEST)
        groups = next(row for row in rows if row["data_type"] == "五开组合")
        self.assertEqual(1, groups["count"])
        self.assertNotEqual("无记录", groups["created_range"])
        self.assertIn("测试沙盒", groups["source_tag"])
        self.assertTrue(groups["is_test"])

    def test_status_and_backup_cover_only_selected_environment(self):
        self.manager.ensure_layout(migrate_legacy=False)
        production_paths = self.manager.paths_for(PRODUCTION)
        GrowthRepository(production_paths.accounts).create_group({"group_name": "备份正式数据"})
        status = self.manager.status_check(PRODUCTION)
        self.assertTrue(status["ok"])
        self.assertEqual(PRODUCTION, status["environment"])
        result = self.manager.backup_environment(PRODUCTION)
        backup_path = Path(result["backup_path"])
        self.assertEqual(1, result["database_count"])
        self.assertTrue((backup_path / production_paths.accounts.name).exists())
        self.assertFalse(self.manager.paths_for(TEST).accounts.exists())

    def test_suspected_production_test_data_is_read_only_report(self):
        self.manager.ensure_layout(migrate_legacy=False)
        production_paths = self.manager.paths_for(PRODUCTION)
        repository = GrowthRepository(production_paths.accounts)
        repository.create_group({"group_name": "真实五开", "server_name": "威海卫"})
        suspect_group = repository.create_group(
            {"group_name": "未命名五开-2026-08-09", "server_name": ""}
        )
        repository.upsert_account(
            suspect_group,
            5,
            {"character_name": "未命名角色-5号", "role_position": "示例摆摊"},
        )
        before = len(repository.list_groups())
        rows = self.manager.scan_suspected_production_test_data()
        self.assertEqual(1, len(rows))
        self.assertEqual(suspect_group, rows[0]["group_id"])
        self.assertIn("必须由用户二次确认", rows[0]["action"])
        self.assertEqual(before, len(repository.list_groups()))


if __name__ == "__main__":
    unittest.main()
