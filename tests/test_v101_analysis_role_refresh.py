from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter, StructuredAccountAPI
from mh_growth_assistant.database import connect_database
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.live_sync import LiveKnowledgeSyncService
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


class V101AnalysisRoleRefreshTests(unittest.TestCase):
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
        roles = {1: "舞天姬", 2: "龙太子", 3: "飞燕女", 4: "玄彩娥", 6: "羽灵神"}
        for slot in (1, 2, 3, 4, 6):
            role = roles[slot]
            profile = self.rules.character_equipment_profile(role) or {}
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": f"角色{slot}",
                    "sect": "普陀山" if slot != 2 else "天宫",
                    "account_type": "参战账号",
                },
            )
            self.account_ids[slot] = account_id
            self.accounts.save_sections_snapshot(
                account_id,
                {
                    "identity": {
                        "character_name": f"角色{slot}",
                        "server_name": "威海卫",
                        "slot_no": slot,
                        "character_role": role,
                        "gender": profile.get("gender"),
                        "race": profile.get("race"),
                        "account_type": "参战账号",
                    },
                    "character": {"level": 109, "speed": 500 + slot},
                    "equipment": [
                        {"slot": "鞋子", "item_name": "当前鞋子", "speed_stat": 40 + slot}
                    ],
                    "pets": [{"pet_name": "任务宠", "growth": 1.2}],
                    "cultivation": {"spell_cultivation": 10},
                    "resources": {"game_coin_wan": 1000},
                },
                source_type="ACCOUNT_FACT",
                source_priority=100,
                confirmation_status="CONFIRMED",
            )
        self.watch_root = self.root / "威海卫"
        (self.watch_root / "账号属性").mkdir(parents=True)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_team_analysis_route_and_guide_override(self) -> None:
        router = QueryRouter()
        self.assertEqual(
            "TEAM_ANALYSIS",
            router.route("请分析我的五开整体情况和最大短板").primary_type,
        )
        self.assertEqual("KNOWLEDGE", router.route("109五开攻略").primary_type)

    def test_team_bundle_uses_all_structured_fact_apis(self) -> None:
        bundle = StructuredAccountAPI(self.accounts).get_team_bundle(self.group_id)
        self.assertEqual(5, bundle["account_count"])
        self.assertEqual(
            ("get_current_bundle", "get_character", "get_equipment", "get_pet", "get_xiulian"),
            bundle["api_chain"],
        )
        self.assertEqual({1, 2, 3, 4, 6}, {item["slot_no"] for item in bundle["accounts"]})
        self.assertTrue(all(item["snapshot_id"] for item in bundle["accounts"]))

    def test_character_profiles_cover_role_gender_race_and_weapons(self) -> None:
        dancer = self.rules.character_equipment_profile("舞天姬")
        prince = self.rules.character_equipment_profile("龙太子")
        monkey = self.rules.character_equipment_profile("孙小圣")
        self.assertEqual(("FEMALE", "仙族"), (dancer["gender"], dancer["race"]))
        self.assertEqual({"飘带", "环圈"}, set(dancer["allowed_weapon_types"]))
        self.assertEqual({"枪", "扇"}, set(prince["allowed_weapon_types"]))
        self.assertEqual({"法杖", "棍"}, set(monkey["allowed_weapon_types"]))

    def test_illegal_weapon_and_gender_equipment_are_blocked(self) -> None:
        dancer_sword = self.rules.check_equipment_compatibility(
            {"character_role": "舞天姬", "gender": "FEMALE"},
            {"slot": "武器", "weapon_type": "剑", "item_name": "测试剑"},
        )
        prince_fan = self.rules.check_equipment_compatibility(
            {"character_role": "龙太子", "gender": "MALE"},
            {"slot": "武器", "weapon_type": "扇", "item_name": "测试扇"},
        )
        male_clothes = self.rules.check_equipment_compatibility(
            {"character_role": "龙太子", "gender": "MALE"},
            {"slot": "女衣", "item_name": "120女衣"},
        )
        self.assertEqual("BLOCKED", dancer_sword["status"])
        self.assertEqual("ALLOWED", prince_fan["status"])
        self.assertEqual("BLOCKED", male_clothes["status"])

    def _write_fact(self, speed: int) -> Path:
        path = self.watch_root / "账号属性" / "号1-角色1-109PT.md"
        path.write_text(
            "# 1号 角色1\n\n"
            "角色名称：角色1\n\n"
            "门派：普陀山\n\n"
            "等级：109\n\n"
            f"速度：{speed}\n",
            encoding="utf-8",
        )
        return path

    def test_full_refresh_preview_is_read_only_and_same_input_is_idempotent(self) -> None:
        self._write_fact(501)
        service = LiveKnowledgeSyncService(
            self.watch_root, self.accounts, self.analysis, self.runtime
        )
        before = len(self.accounts.list_snapshots(self.account_ids[1]))
        preview = service.preview_full_refresh(self.group_id)
        self.assertTrue(preview["read_only"])
        self.assertEqual(before, len(self.accounts.list_snapshots(self.account_ids[1])))
        first = service.sync(self.group_id, trigger_type="FULL_ANALYSIS_REFRESH", force_reparse=True)
        second = service.sync(self.group_id, trigger_type="FULL_ANALYSIS_REFRESH", force_reparse=True)
        self.assertEqual("COMPLETED", first.status)
        self.assertEqual("COMPLETED", second.status)
        self.assertEqual(0, second.snapshots_created)

    def test_full_refresh_detects_change_and_updates_current_fact(self) -> None:
        self._write_fact(501)
        service = LiveKnowledgeSyncService(
            self.watch_root, self.accounts, self.analysis, self.runtime
        )
        service.sync(self.group_id, trigger_type="FULL_ANALYSIS_REFRESH", force_reparse=True)
        self._write_fact(588)
        preview = service.preview_full_refresh(self.group_id)
        self.assertGreaterEqual(preview["modified_count"], 1)
        result = service.sync(
            self.group_id, trigger_type="FULL_ANALYSIS_REFRESH", force_reparse=True
        )
        self.assertEqual("COMPLETED", result.status)
        latest = self.accounts.get_latest_snapshot(self.account_ids[1])
        self.assertEqual(588, latest["character"]["speed"])

    def test_full_refresh_midway_failure_restores_all_three_databases(self) -> None:
        self._write_fact(588)
        (self.watch_root / "账号属性" / "号2-角色2-109TG.md").write_text(
            "# 2号 角色2\n\n角色名称：角色2\n\n门派：天宫\n\n等级：109\n\n速度：699\n",
            encoding="utf-8",
        )
        service = LiveKnowledgeSyncService(
            self.watch_root, self.accounts, self.analysis, self.runtime
        )
        before_snapshots = {
            slot: len(self.accounts.list_snapshots(account_id))
            for slot, account_id in self.account_ids.items()
        }
        before_prices = len(self.analysis.list_price_records(limit=10000))
        before_sources = len(self.runtime.list_sources(self.watch_root))
        injected = {"raised": False}

        def fail_after_first_file(stage: str) -> None:
            if stage.startswith("after_file:") and not injected["raised"]:
                injected["raised"] = True
                raise RuntimeError("模拟第二阶段写入失败")

        result = service.sync(
            self.group_id,
            trigger_type="FULL_ANALYSIS_REFRESH",
            force_reparse=True,
            failure_injector=fail_after_first_file,
        )
        self.assertEqual("FAILED", result.status)
        self.assertTrue(any("三库已恢复" in item for item in result.errors))
        self.assertEqual(
            before_snapshots,
            {
                slot: len(self.accounts.list_snapshots(account_id))
                for slot, account_id in self.account_ids.items()
            },
        )
        self.assertEqual(before_prices, len(self.analysis.list_price_records(limit=10000)))
        self.assertEqual(before_sources, len(self.runtime.list_sources(self.watch_root)))
        self.assertEqual(
            502,
            self.accounts.get_latest_snapshot(self.account_ids[2])["character"]["speed"],
        )
        with connect_database(self.accounts.database_path) as connection:
            row = connection.execute(
                "SELECT status FROM live_sync_outbox ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
        self.assertEqual("ROLLED_BACK", row["status"])

    def test_pending_full_refresh_is_recovered_on_startup(self) -> None:
        service = LiveKnowledgeSyncService(
            self.watch_root, self.accounts, self.analysis, self.runtime
        )
        outbox_id = "pending-sync-test"
        backup_root = self.root / "recovery" / outbox_id
        manifest = {
            name: {
                "database": str(database),
                "backup": str(backup_root / f"{name}.sqlite3"),
            }
            for name, database in service._atomic_database_paths().items()
        }
        self.accounts.create_live_sync_outbox(
            {
                "outbox_id": outbox_id,
                "group_id": self.group_id,
                "trigger_type": "FULL_ANALYSIS_REFRESH",
                "root_path": str(self.watch_root),
                "backup_manifest": manifest,
            }
        )
        for name, database in service._atomic_database_paths().items():
            backup = backup_root / f"{name}.sqlite3"
            service._backup_database(database, backup)
        self.accounts.save_sections_snapshot(
            self.account_ids[1],
            {"character": {"speed": 999}},
            source_type="MANUAL",
            confirmation_status="CONFIRMED",
        )
        recovered = service.recover_pending_atomic_syncs()
        self.assertEqual("ROLLED_BACK", recovered[0]["status"])
        self.assertEqual(
            501,
            self.accounts.get_latest_snapshot(self.account_ids[1])["character"]["speed"],
        )


if __name__ == "__main__":
    unittest.main()
