from __future__ import annotations

import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.realtime_update import classify_chat_fact_update


class AIInteractionOptimizationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.app = AccountGrowthApp(
            root / "accounts.sqlite3",
            root / "knowledge.sqlite3",
            root / "knowledge_text",
            root / "analysis.sqlite3",
            root / "batch.sqlite3",
        )
        self.group_id = self.app.repository.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        self.account_ids: dict[int, int] = {}
        for slot in range(1, 7):
            account_id = self.app.repository.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": "龙V傲云0003" if slot == 2 else f"测试角色{slot}",
                    "sect": "天宫" if slot == 2 else "普陀山",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                    "role_position": "摆摊专用·不参战" if slot == 5 else "参战",
                    "status": "ACTIVE",
                },
            )
            self.account_ids[slot] = account_id
            sections = {
                "character": {"level": 109, "hp": 3000 + slot, "speed": 500 + slot},
                "resources": {"inventory_summary": "团队资源"},
            }
            if slot != 5:
                sections.update(
                    {
                        "equipment": [{"slot": "武器", "item_name": f"{slot}号武器", "damage_stat": 300 + slot}],
                        "pets": [{"pet_name": f"{slot}号任务宠", "pet_level": 109}],
                        "cultivation": {"attack_cultivation": 5 if slot == 2 else 10},
                    }
                )
            self.app.repository.save_sections_snapshot(account_id, sections)
        self.app._refresh_groups(select_id=self.group_id)
        self.app.update()

    def tearDown(self) -> None:
        try:
            self.app.destroy()
        finally:
            self.temp.cleanup()

    def _pump(self, predicate, timeout: float = 8.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.update_idletasks()
            self.app.update()
            if predicate():
                return
            time.sleep(0.01)
        self.fail("等待异步界面结果超时")

    def test_analysis_routing_has_priority_over_fact_update(self) -> None:
        question = (
            "请根据我的最新账号事实和109攻略，逐个分析1、2、3、4、6号账号，"
            "并说明五开整体阶段、最大短板和提升方向。"
        )
        self.assertEqual("ADVISOR", classify_chat_fact_update(question)["route"])
        route = QueryRouter().route(question)
        self.assertEqual("TEAM_ANALYSIS", route.primary_type)
        self.assertFalse(route.planner_required)
        self.assertEqual("TEAM_ANALYSIS", QueryRouter().route("当前宝宝是否适合继续使用？").primary_type)
        self.assertEqual("KNOWLEDGE", QueryRouter().route("109五开攻略").primary_type)

    def test_mixed_update_confirms_then_continues_analysis(self) -> None:
        routing = classify_chat_fact_update("龙V攻修已经8了，现在应该换装备还是宝宝？")
        self.assertEqual("CHAT_FACT_UPDATE", routing["route"])
        self.assertIn("攻修", routing["fact_text"])
        self.assertIn("换装备还是宝宝", routing["followup_question"])
        calls: list[str] = []

        def fake_ask(_group_id, question, **_kwargs):
            calls.append(question)
            return {
                "response": "【结论】\n已按新事实继续分析。",
                "analysis_debug": {"route": "TEAM_ANALYSIS"},
                "context": {},
            }

        self.app.advisor_chat_service.ask = fake_ask
        self.app.ai_chat_input.delete("1.0", "end")
        self.app.ai_chat_input.insert("1.0", "龙V攻修已经8了，现在应该换装备还是宝宝？")
        self.app._send_ai_chat()
        self.assertIsNotNone(self.app._pending_chat_fact_update)
        self.assertEqual(5, self.app.repository.get_latest_snapshot(self.account_ids[2])["cultivation"]["attack_cultivation"])
        self.app._confirm_chat_fact_update()
        self._pump(lambda: bool(calls))
        self.assertEqual(8, self.app.repository.get_latest_snapshot(self.account_ids[2])["cultivation"]["attack_cultivation"])
        self.assertIn("换装备还是宝宝", calls[0])

    def test_independent_chat_reopens_and_copies_complete_long_response(self) -> None:
        started = time.monotonic()
        self.app._open_ai_chat_window()
        self.app.update()
        self.assertTrue(self.app._ai_chat_window_managed)
        self.assertLess(time.monotonic() - started, 1.0)
        self.app._hide_ai_chat_window()
        self.app.update()
        self.app._open_ai_chat_window()
        self.app.update()
        long_text = "# 完整分析\n\n```python\nprint('ok')\n```\n\n" + ("结论段落\n" * 1100)
        self.assertGreater(len(long_text), 5000)
        self.app._last_ai_response_text = long_text
        self.app._copy_ai_response_markdown()
        copied = ""
        for _attempt in range(20):
            try:
                copied = self.app.clipboard_get()
                break
            except tk.TclError:
                time.sleep(0.02)
        self.assertTrue(copied, "系统剪贴板持续被外部程序占用，未能读取复制结果")
        # Windows/Tk may expose clipboard newlines as CRLF.  The content and
        # every logical line still have to be complete.
        expected = long_text.replace("\r", "")
        # Tk normalizes clipboard line endings to the platform convention.
        actual = copied.replace("\r\n", "\n").replace("\r", "\n")
        self.assertEqual(len(expected), len(actual))
        self.assertTrue(expected == actual)
        self.assertIn("```python", copied)
        self.assertIn("已复制", self.app.ai_copy_status_var.get())

    def test_twenty_account_switches_return_immediately(self) -> None:
        # The switch path may queue a background refresh, but it must never
        # execute AI, planner or full knowledge search on the Tk thread.
        slots = [1, 2, 3, 4, 6] * 4
        durations: list[float] = []
        for slot in slots:
            started = time.perf_counter()
            self.app._select_panorama_account(self.account_ids[slot])
            durations.append(time.perf_counter() - started)
        self.assertEqual(20, len(durations))
        self.assertLess(max(durations), 0.5)


if __name__ == "__main__":
    unittest.main()
