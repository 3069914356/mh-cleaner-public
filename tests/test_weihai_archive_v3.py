from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.personal_loader import load_personal_document
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.weihai_archive_v3 import parse_latest_account_docx


LATEST_SOURCE = Path(r"C:\Users\Administrator\Desktop\最新的账号属性，只有三个账号")


class WeihaiArchiveV3Tests(unittest.TestCase):
    def test_json_source_is_loaded_as_read_only_text(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            path = Path(temporary) / "scan_result.json"
            path.write_text(
                json.dumps({"character": "飞梦e", "level": 109}, ensure_ascii=False),
                encoding="utf-8",
            )
            loaded = load_personal_document(path)
        self.assertEqual("JSON", loaded.file_type)
        self.assertIn("飞梦e", loaded.content)
        self.assertIn("109", loaded.content)

    def test_fact_restore_does_not_change_asset_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            database = Path(temporary) / "account.sqlite3"
            repository = GrowthRepository(database)
            group_id = repository.create_group({"group_name": "威海卫测试"})
            account_id = repository.upsert_account(
                group_id,
                1,
                {"character_name": "测试角色", "sect": "普陀山", "status": "ACTIVE"},
            )
            repository.save_sections_snapshot(
                account_id,
                {
                    "identity": {"character_name": "测试角色", "level": 109},
                    "equipment": [
                        {
                            "slot": "武器",
                            "item_name": "旧武器",
                            "item_level": 100,
                            "damage_stat": 300,
                        }
                    ],
                },
            )
            with sqlite3.connect(database) as connection:
                before_assets = connection.execute(
                    "SELECT asset_id, asset_type, origin_key FROM asset_registry ORDER BY asset_id"
                ).fetchall()
                before_events = connection.execute(
                    "SELECT asset_event_id, asset_id, event_type FROM asset_history_events ORDER BY asset_event_id"
                ).fetchall()

            saved = repository.save_sections_snapshot(
                account_id,
                {
                    "identity": {"character_name": "测试角色", "level": 109},
                    "equipment": [
                        {
                            "slot": "武器",
                            "item_name": "实机资料中的当前武器",
                            "item_level": 100,
                            "damage_stat": 380,
                        }
                    ],
                },
                source_type="ACCOUNT_FACT",
                confirmation_status="CONFIRMED",
                preserve_asset_lifecycle=True,
            )
            with sqlite3.connect(database) as connection:
                after_assets = connection.execute(
                    "SELECT asset_id, asset_type, origin_key FROM asset_registry ORDER BY asset_id"
                ).fetchall()
                after_events = connection.execute(
                    "SELECT asset_event_id, asset_id, event_type FROM asset_history_events ORDER BY asset_event_id"
                ).fetchall()

            latest = repository.get_latest_snapshot(account_id)
            self.assertEqual(380, latest["equipment"][0]["damage_stat"])
            self.assertEqual(before_assets, after_assets)
            self.assertEqual(before_events, after_events)
            self.assertEqual(
                "PRESERVE_ASSET_LIFECYCLE",
                saved["v1_architecture"]["asset_sync_reason"],
            )

    @unittest.skipUnless(LATEST_SOURCE.is_dir(), "本机没有用户提供的最新三账号资料")
    def test_real_latest_three_docs_are_structured_without_guessing(self) -> None:
        parsed = {
            path.name: parse_latest_account_docx(path)
            for path in sorted(LATEST_SOURCE.glob("*.docx"))
        }
        self.assertEqual(3, len(parsed))
        dream = next(value for name, value in parsed.items() if "梦e" in name)
        beauty = next(value for name, value in parsed.items() if "佳人" in name)
        nami = next(value for name, value in parsed.items() if "娜美" in name)
        self.assertEqual(109, dream["character"]["level"])
        self.assertEqual(1432, dream["character"]["damage"])
        self.assertEqual(10, len(dream["equipment"]))
        self.assertEqual(2923, beauty["character"]["hp"])
        self.assertEqual(1, len(beauty["pets"]))
        self.assertEqual(3, len(beauty["pet_equipment"]))
        self.assertEqual(114, nami["character"]["level"])
        self.assertEqual(634, nami["character"]["speed"])


if __name__ == "__main__":
    unittest.main()
