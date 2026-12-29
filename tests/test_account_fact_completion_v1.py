from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sqlite3

from mh_growth_assistant.account_fact_completion import AccountFactCompletionService
from mh_growth_assistant.repository import GrowthRepository


class AccountFactCompletionV1Tests(unittest.TestCase):
    def test_only_missing_fields_are_added_and_history_assets_stay_stable(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            root = Path(temp)
            repository = GrowthRepository(root / "accounts.sqlite3")
            group_id = repository.create_group({"group_name": "测试五开", "server_name": "威海卫"})
            account_id = repository.upsert_account(
                group_id,
                2,
                {
                    "character_name": "龙V傲云0003",
                    "sect": "天宫",
                    "role_position": "副物理",
                    "account_type": "参战账号",
                    "status": "ACTIVE",
                },
            )
            repository.save_sections_snapshot(
                account_id,
                {
                    "identity": {
                        "character_name": "龙V傲云0003", "slot_no": 2,
                        "sect": "天宫", "gender": "", "role_position": "副物理",
                        "account_type": "参战账号",
                    },
                    "character": {"level": 110, "damage": 999},
                    "equipment": [{"slot": "武器", "item_level": 100, "damage_stat": 325}],
                    "pets": [{"pet_name": "巡游天神", "pet_level": 120}],
                    "cultivation": {"attack_cultivation": 5},
                },
            )
            before = repository.get_latest_snapshot(account_id)
            with sqlite3.connect(repository.database_path) as connection:
                before_asset_ids = {
                    row[0]
                    for row in connection.execute(
                        "SELECT asset_id FROM asset_registry WHERE group_id=?", (group_id,)
                    )
                }
                before_asset_events = connection.execute(
                    "SELECT COUNT(*) FROM asset_history_events"
                ).fetchone()[0]
            source = root / "source"
            source.mkdir()
            (source / "号2-龙V傲云0003-110TG.md").write_text(
                "# 号2·龙V傲云0003（110TG·副物理）\n"
                "## 基础属性\n- 角色名：龙V傲云0003\n"
                "- 门派：普陀山 | 等级：110 | 性别：男\n"
                "- 伤害：888\n## 修炼\n- 攻修：5\n",
                encoding="utf-8",
            )
            service = AccountFactCompletionService(repository)
            preview = service.preview(source_dir=source, group_id=group_id)
            self.assertEqual(1, preview["new_field_count"])
            self.assertEqual("gender", preview["accounts"][0]["additions"][0]["field"])
            result = service.apply(preview)
            after = repository.get_latest_snapshot(account_id)
            self.assertGreater(after["snapshot_id"], before["snapshot_id"])
            self.assertEqual("MALE", after["identity"]["gender"])
            self.assertEqual(999, after["character"]["damage"])
            self.assertEqual(325, after["equipment"][0]["damage_stat"])
            with sqlite3.connect(repository.database_path) as connection:
                after_asset_ids = {
                    row[0]
                    for row in connection.execute(
                        "SELECT asset_id FROM asset_registry WHERE group_id=?", (group_id,)
                    )
                }
                after_asset_events = connection.execute(
                    "SELECT COUNT(*) FROM asset_history_events"
                ).fetchone()[0]
            self.assertEqual(before_asset_ids, after_asset_ids)
            self.assertEqual(before_asset_events, after_asset_events)
            self.assertEqual("账号完整属性事实库V1", result["fact_version_label"])


if __name__ == "__main__":
    unittest.main()
