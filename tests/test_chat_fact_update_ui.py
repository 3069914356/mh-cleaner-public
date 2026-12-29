from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp


class ChatFactUpdateUITests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.app = AccountGrowthApp(
            root / "accounts.sqlite3", root / "knowledge.sqlite3",
            root / "knowledge_text", root / "analysis.sqlite3", root / "batch.sqlite3",
        )
        self.group_id = self.app.repository.create_group(
            {"group_name": "对话更新测试五开", "server_name": "威海卫"}
        )
        self.account_id = self.app.repository.upsert_account(
            self.group_id, 2,
            {"character_name": "龙V傲云0003", "sect": "天宫", "role_position": "输出", "status": "ACTIVE"},
        )
        self.app.repository.save_sections_snapshot(
            self.account_id,
            {
                "character": {"level": 109, "speed": 500},
                "cultivation": {"attack_cultivation": 5, "spell_cultivation": 5},
                "equipment": [{"slot": "项链", "item_name": "旧项链", "spirit_stat": 80, "special_effects": "保留特技"}],
            },
            source_type="ACCOUNT_FACT", source_priority=100,
        )
        self.app._refresh_groups(select_id=self.group_id)
        self.app.update()

    def tearDown(self) -> None:
        try:
            self.app.destroy()
        finally:
            self.temp.cleanup()

    def wait_for(self, predicate, timeout: float = 8.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.update_idletasks()
            self.app.update()
            if predicate():
                return
            time.sleep(0.02)
        self.fail("等待界面异步结果超时")

    def send(self, text: str) -> None:
        self.app.ai_chat_input.delete("1.0", "end")
        self.app.ai_chat_input.insert("1.0", text)
        self.app._send_ai_chat()
        self.app.update()

    def test_preview_requires_confirmation_and_cancel_writes_nothing(self) -> None:
        before = self.app.repository.get_latest_snapshot(self.account_id)["snapshot_id"]
        self.send("2号龙V攻修已经8了。")
        self.assertIsNotNone(self.app._pending_chat_fact_update)
        self.assertTrue(self.app.ai_fact_update_frame.winfo_ismapped())
        self.assertEqual("normal", str(self.app.ai_fact_confirm_button.cget("state")))
        preview = self.app.ai_fact_update_text.get("1.0", "end-1c")
        self.assertIn("5 → 8", preview)
        self.assertEqual(before, self.app.repository.get_latest_snapshot(self.account_id)["snapshot_id"])
        self.app._cancel_chat_fact_update()
        self.app.update()
        self.assertIsNone(self.app._pending_chat_fact_update)
        self.assertEqual(before, self.app.repository.get_latest_snapshot(self.account_id)["snapshot_id"])

    def test_confirm_updates_fact_and_next_preview_reads_new_value(self) -> None:
        invalidations: list[int] = []
        original = self.app.advisor_chat_service.invalidate_analysis_caches

        def tracked(group_id):
            invalidations.append(int(group_id))
            return original(group_id)

        self.app.advisor_chat_service.invalidate_analysis_caches = tracked
        self.send("2号龙V攻修已经8了。")
        self.app._confirm_chat_fact_update()
        self.wait_for(lambda: self.app._pending_chat_fact_update is None)
        latest = self.app.repository.get_latest_snapshot(self.account_id)
        self.assertEqual(8, latest["cultivation"]["attack_cultivation"])
        self.assertIn(self.group_id, invalidations)
        self.assertIn("L1/L2/L3", self.app.ai_chat_status_var.get())
        self.send("龙V攻修已经9了。")
        preview = self.app.ai_fact_update_text.get("1.0", "end-1c")
        self.assertIn("8 → 9", preview)
        self.app._cancel_chat_fact_update(announce=False)

    def test_equipment_patch_mode_preserves_confirmed_fields(self) -> None:
        self.send("2号项链补充灵力104，7锻舍利子。")
        text = self.app.ai_fact_update_text.get("1.0", "end-1c")
        self.assertIn("补充装备属性", text)
        self.app._confirm_chat_fact_update()
        self.wait_for(lambda: self.app._pending_chat_fact_update is None)
        item = next(row for row in self.app.repository.get_latest_snapshot(self.account_id)["equipment"] if row["slot"] == "项链")
        self.assertEqual("旧项链", item["item_name"])
        self.assertEqual("保留特技", item["special_effects"])
        self.assertEqual((104, 7, "舍利子"), (item["spirit_stat"], item["gem_level"], item["gem_type"]))

    def test_correction_replaces_pending_candidate_without_writing_first_value(self) -> None:
        before = self.app.repository.get_latest_snapshot(self.account_id)["snapshot_id"]
        self.send("2号项链补充灵力104。")
        self.assertEqual(before, self.app.repository.get_latest_snapshot(self.account_id)["snapshot_id"])
        self.send("刚才说错了，项链不是灵104，是灵90。")
        text = self.app.ai_fact_update_text.get("1.0", "end-1c")
        self.assertIn("未确认候选", text)
        self.assertIn("104 → 90", text)
        self.app._confirm_chat_fact_update()
        self.wait_for(lambda: self.app._pending_chat_fact_update is None)
        latest = self.app.repository.get_latest_snapshot(self.account_id)
        item = next(row for row in latest["equipment"] if row["slot"] == "项链")
        self.assertEqual(90, item["spirit_stat"])
        self.assertEqual(before + 1, latest["snapshot_id"])


if __name__ == "__main__":
    unittest.main()
