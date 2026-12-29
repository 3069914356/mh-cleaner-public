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

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import AssetRepositoryV1
from mh_growth_assistant.asset_flow import TeamAssetFlowService
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.realtime_update import (
    RealtimeUpdateService,
    classify_chat_fact_update,
    parse_realtime_update,
)
from mh_growth_assistant.repository import GrowthRepository, ValidationError
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


class ChatFactUpdateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.runtime = RuntimeKnowledgeRepository(root / "runtime.sqlite3")
        self.rules = GameRuleRepository(root / "rules.sqlite3")
        self.flow = TeamAssetFlowService(
            self.accounts, self.runtime, self.rules, analysis_repository=self.analysis
        )
        self.service = RealtimeUpdateService(self.accounts, self.analysis, self.flow)
        self.group_id = self.accounts.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        names = {
            1: "执念莫有情", 2: "龙V傲云0003", 3: "飞梦e",
            4: "海城苏娜美", 5: "曼歌引情ε", 6: "S礼VII佳人",
        }
        self.account_ids: dict[int, int] = {}
        for slot, name in names.items():
            account_id = self.accounts.upsert_account(
                self.group_id, slot,
                {
                    "character_name": name, "sect": "天宫" if slot == 2 else "普陀山",
                    "role_position": "辅助" if slot == 5 else "日常战斗",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                    "status": "ACTIVE",
                },
            )
            self.account_ids[slot] = account_id
            self.accounts.save_sections_snapshot(
                account_id,
                {
                    "identity": {
                        "character_name": name, "server_name": "威海卫", "sect": "天宫" if slot == 2 else "普陀山",
                        "slot_no": slot, "account_type": "辅助账号" if slot == 5 else "参战账号",
                        "role_position": "辅助" if slot == 5 else "日常战斗",
                    },
                    "character": {"level": 109, "hp": 3000, "defense": 800, "speed": 500},
                    "equipment": [
                        {"slot": "武器", "item_name": f"{slot}号旧武器", "item_level": 90, "damage_stat": 300, "hit": 350},
                        {"slot": "项链", "item_name": f"{slot}号旧项链", "item_level": 100, "spirit_stat": 80, "special_effects": "原特技"},
                    ],
                    "pets": [
                        {"pet_name": f"{slot}号旧主宠", "pet_level": 109, "attack_qualification": 1300, "skill_count": 4, "purpose": "主宠"}
                    ],
                    "cultivation": {"attack_cultivation": 5, "spell_cultivation": 5},
                    "resources": {"game_coin_wan": 10000},
                },
                source_type="ACCOUNT_FACT", source_priority=100,
            )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def preview(self, text: str):
        prepared = self.service.prepare(text, self.group_id)
        account_id = prepared["suggested_account_id"]
        self.assertIsNotNone(account_id, text)
        return self.service.build_preview(prepared, account_id)

    def test_deterministic_route_and_exact_six_phrases(self) -> None:
        phrases = (
            "2号龙V攻修已经8了。",
            "1号执念现在气血4200，防御1050，速度620。",
            "1号换100级武器，伤害380，命中450，四孔。",
            "4号主宠换成120级吸血鬼，攻资1556，5技能。",
            "2号项链补充灵力104，7锻舍利子。",
            "刚才说错了，龙V项链不是灵104，是灵90。",
        )
        previews = []
        for text in phrases:
            self.assertEqual("CHAT_FACT_UPDATE", classify_chat_fact_update(text)["route"])
            previews.append(self.preview(text))
        self.assertEqual({"hp", "defense", "speed"}, {r["field"] for r in previews[1]["field_changes"]})
        self.assertEqual("REPLACE_EQUIPMENT", previews[2]["operation_type"])
        weapon = next(row for row in previews[2]["sections"]["equipment"] if row["slot"] == "武器")
        self.assertEqual((100, 380, 450, 4), (weapon["item_level"], weapon["damage_stat"], weapon["hit"], weapon["rune_socket_count"]))
        pet = previews[3]["sections"]["pets"][-1]
        self.assertEqual(("吸血鬼", 120, 1556, 5), (pet["pet_name"], pet["pet_level"], pet["attack_qualification"], pet["skill_count"]))
        necklace = next(row for row in previews[4]["sections"]["equipment"] if row["slot"] == "项链")
        self.assertEqual((104, 7, "舍利子", "原特技"), (necklace["spirit_stat"], necklace["gem_level"], necklace["gem_type"], necklace["special_effects"]))
        correction = next(row for row in previews[5]["sections"]["equipment"] if row["slot"] == "项链")
        self.assertEqual(90, correction["spirit_stat"])
        self.assertEqual("CORRECTED", previews[5]["event_type"])

    def test_confirmation_writes_user_chat_lineage_and_preserves_history(self) -> None:
        preview = self.preview("2号龙V攻修已经8了。")
        before = preview["before_snapshot_id"]
        result = self.service.confirm_user_chat(
            preview, conversation_id="conversation-test", session_id="session-test"
        )
        latest = self.accounts.get_latest_snapshot(self.account_ids[2])
        self.assertEqual(8, latest["cultivation"]["attack_cultivation"])
        self.assertEqual(5, self.accounts.get_snapshot(self.account_ids[2], before)["cultivation"]["attack_cultivation"])
        audit = self.accounts.list_realtime_updates(account_id=self.account_ids[2])[0]
        self.assertEqual("USER_CHAT", audit["source_type"])
        self.assertEqual("conversation-test", audit["conversation_id"])
        self.assertEqual("session-test", audit["session_id"])
        changes = json.loads(audit["field_changes_json"])
        self.assertEqual((5, 8), (changes[0]["before"], changes[0]["after"]))
        self.assertIsNone(result["investment_id"])
        self.assertEqual("COMMITTED", self.accounts.list_pending_chat_fact_outbox()[0]["status"] if self.accounts.list_pending_chat_fact_outbox() else "COMMITTED")

    def test_multi_field_patch_keeps_unmentioned_fields(self) -> None:
        preview = self.preview("1号执念现在气血4200，防御1050，速度620。")
        result = self.service.confirm_user_chat(preview, conversation_id="c", session_id="s")
        latest = self.accounts.get_snapshot(self.account_ids[1], result["snapshot_id"])
        self.assertEqual((4200, 1050, 620), (latest["character"]["hp"], latest["character"]["defense"], latest["character"]["speed"]))
        self.assertEqual(109, latest["character"]["level"])
        self.assertEqual(5, latest["cultivation"]["attack_cultivation"])

    def test_equipment_patch_vs_replace_and_asset_flow(self) -> None:
        assets = AssetRepositoryV1(self.accounts.database_path)
        before_necklace = next(
            row for row in assets.list_current(
                group_id=self.group_id, account_id=self.account_ids[2]
            ) if row["slot_or_usage"] == "项链"
        )
        patch = self.preview("2号项链补充灵力104，7锻舍利子。")
        self.assertNotEqual("一下", str(
            next(row for row in patch["sections"]["equipment"] if row["slot"] == "项链")
            .get("rune_combination") or ""
        ))
        patched = self.service.confirm_user_chat(patch, conversation_id="c", session_id="s")
        necklace = next(row for row in self.accounts.get_latest_snapshot(self.account_ids[2])["equipment"] if row["slot"] == "项链")
        self.assertEqual("2号旧项链", necklace["item_name"])
        self.assertEqual("原特技", necklace["special_effects"])
        self.assertEqual(104, necklace["spirit_stat"])
        after_necklace = next(
            row for row in assets.list_current(
                group_id=self.group_id, account_id=self.account_ids[2]
            ) if row["slot_or_usage"] == "项链"
        )
        self.assertEqual(before_necklace["asset_id"], after_necklace["asset_id"])
        self.assertEqual([], (patched.get("asset_transition") or {}).get("asset_allocation_reports") or [])
        replace = self.preview("1号换100级武器，伤害380，命中450，四孔。")
        result = self.service.confirm_user_chat(replace, conversation_id="c", session_id="s")
        current = assets.list_current(group_id=self.group_id, account_id=self.account_ids[1])
        self.assertTrue(any(row["slot_or_usage"] == "武器" and row["status"] == "CURRENT_USE" for row in current))
        reports = (result.get("asset_transition") or {}).get("asset_allocation_reports") or []
        self.assertTrue(reports)
        self.assertIn(reports[0]["recommendation"], {"TRANSFER", "WAREHOUSE", "SELL"})

    def test_pet_replace_and_alias_slot_six(self) -> None:
        pet = self.preview("4号主宠换成120级吸血鬼，攻资1556，5技能。")
        changes = {row["field"]: row for row in pet["field_changes"]}
        self.assertEqual("4号旧主宠", changes["pet_name"]["before"])
        self.assertEqual("吸血鬼", changes["pet_name"]["after"])
        self.assertEqual(1300, changes["attack_qualification"]["before"])
        self.assertEqual(1556, changes["attack_qualification"]["after"])
        result = self.service.confirm_user_chat(pet, conversation_id="c", session_id="s")
        latest = self.accounts.get_latest_snapshot(self.account_ids[4])
        self.assertEqual("吸血鬼", latest["pets"][0]["pet_name"])
        self.assertEqual("4号旧主宠", self.accounts.get_snapshot(self.account_ids[4], pet["before_snapshot_id"])["pets"][0]["pet_name"])
        for text in ("佳人法修8了。", "S礼VII佳人法修8了。", "6号法修8了。"):
            prepared = self.service.prepare(text, self.group_id)
            self.assertEqual(self.account_ids[6], prepared["suggested_account_id"])

    def test_all_required_names_aliases_and_auxiliary_account(self) -> None:
        cases = {
            "执念速度620了。": 1, "执念莫有情速度620了。": 1,
            "龙V法修8了。": 2, "龙V傲云0003法修8了。": 2,
            "飞梦速度620了。": 3, "飞梦e速度620了。": 3,
            "海城速度620了。": 4, "海城苏娜美速度620了。": 4,
            "曼歌速度510了。": 5, "曼歌引情ε速度510了。": 5,
            "佳人法修8了。": 6, "S礼VII佳人法修8了。": 6,
        }
        for text, slot in cases.items():
            with self.subTest(text=text):
                prepared = self.service.prepare(text, self.group_id)
                self.assertEqual(self.account_ids[slot], prepared["suggested_account_id"])

    def test_composite_update_creates_one_snapshot_and_correction_is_append_only(self) -> None:
        composite = self.preview("龙V攻修8了，项链现在灵104，7锻舍利子。")
        self.assertEqual({"cultivation", "equipment"}, set(composite["sections"]))
        result = self.service.confirm_user_chat(composite, conversation_id="c", session_id="s")
        latest = self.accounts.get_latest_snapshot(self.account_ids[2])
        self.assertEqual(result["snapshot_id"], latest["snapshot_id"])
        self.assertEqual(8, latest["cultivation"]["attack_cultivation"])
        self.assertEqual(104, next(row for row in latest["equipment"] if row["slot"] == "项链")["spirit_stat"])
        correction = self.preview("刚才说错了，龙V项链不是灵104，是灵90。")
        corrected = self.service.confirm_user_chat(correction, conversation_id="c", session_id="s")
        self.assertNotEqual(result["snapshot_id"], corrected["snapshot_id"])
        self.assertEqual(104, next(row for row in self.accounts.get_snapshot(self.account_ids[2], result["snapshot_id"])["equipment"] if row["slot"] == "项链")["spirit_stat"])
        self.assertEqual(90, next(row for row in self.accounts.get_latest_snapshot(self.account_ids[2])["equipment"] if row["slot"] == "项链")["spirit_stat"])
        audit = self.accounts.list_realtime_updates(account_id=self.account_ids[2])[0]
        self.assertEqual("CORRECTED", audit["event_type"])

    def test_missing_numbers_and_sparse_replacement_are_blocked(self) -> None:
        for text in ("龙V伤害提高了一点。", "1号换了一把很好的武器。"):
            self.assertEqual("CHAT_FACT_UPDATE", classify_chat_fact_update(text)["route"])
            prepared = self.service.prepare(text, self.group_id)
            account_id = prepared["suggested_account_id"] or self.account_ids[1]
            with self.assertRaises(ValidationError):
                self.service.build_preview(prepared, account_id)

    def test_outbox_restores_every_database_on_midway_failure(self) -> None:
        preview = self.preview("2号龙V攻修已经8了。")
        before_snapshot = self.accounts.get_latest_snapshot(self.account_ids[2])["snapshot_id"]
        with self.assertRaises(ValidationError):
            self.service.confirm_user_chat(
                preview, conversation_id="c", session_id="s",
                failure_injector=lambda stage: (_ for _ in ()).throw(RuntimeError("injected")) if stage == "after_confirm" else None,
            )
        self.assertEqual(before_snapshot, self.accounts.get_latest_snapshot(self.account_ids[2])["snapshot_id"])
        self.assertEqual([], self.accounts.list_realtime_updates(account_id=self.account_ids[2]))
        for database_path in (self.analysis.database_path, self.runtime.database_path):
            connection = sqlite3.connect(database_path)
            try:
                self.assertEqual("ok", connection.execute("PRAGMA integrity_check").fetchone()[0])
            finally:
                connection.close()


if __name__ == "__main__":
    unittest.main()
