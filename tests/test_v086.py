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

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.app import AccountGrowthApp


class _SlowAdvisor:
    def ask(self, group_id, question, *, conversation=()):
        time.sleep(0.25)
        return {
            "question_type": "装备分析",
            "response": "【结论】\n该装备需要比较当前数字后再判断。\n\n【依据】\nsnapshot_id:1",
            "context": {
                "combat_snapshot_ids": [1],
                "guides": [{"document_id": "DOC-1"}],
                "price_records": [],
                "market_observations": [],
            },
        }


class V086UITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.app = AccountGrowthApp(
            root / "accounts.sqlite3",
            root / "knowledge.sqlite3",
            root / "knowledge_text",
            root / "analysis.sqlite3",
            root / "batch.sqlite3",
        )
        self.app.advisor_chat_service = _SlowAdvisor()
        self.app.update()

    def tearDown(self):
        try:
            self.app.destroy()
        finally:
            self.temp.cleanup()

    def _wait_for(self, predicate, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.update_idletasks()
            self.app.update()
            if predicate():
                return
            time.sleep(0.01)
        self.fail("等待异步结果超时")

    def test_chat_runs_in_background_and_answer_is_visible(self):
        self.app.ai_chat_input.insert("1.0", "120鞋子，速度55，价格3000万，适合谁？")
        started = time.monotonic()
        self.app._send_ai_chat()
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.12)
        self.assertTrue(self.app._ai_chat_busy)
        self.assertEqual("disabled", str(self.app.ai_chat_send_button.cget("state")))

        # The navigation can still react while the model worker is sleeping.
        navigation_started = time.monotonic()
        self.app._select_navigation_group("市场")
        self.app.update()
        self.assertLess(time.monotonic() - navigation_started, 0.2)
        self.app._select_navigation_group("AI助手")

        self._wait_for(lambda: not self.app._ai_chat_busy)
        transcript = self.app.ai_chat_transcript.get("1.0", "end-1c")
        self.assertIn("120鞋子", transcript)
        self.assertIn("该装备需要比较当前数字后再判断", transcript)
        self.assertIn("分析完成", self.app.ai_chat_status_var.get())
        self.assertEqual(2, len(self.app.ai_chat_history))
        self.assertEqual("normal", str(self.app.ai_chat_send_button.cget("state")))

    def test_task_center_is_not_built(self):
        self.assertFalse(hasattr(self.app, "home_task_notebook"))
        self.assertFalse(hasattr(self.app, "home_tasks_text"))
        self.assertFalse(hasattr(self.app, "home_task_actions_frame"))
        self.assertEqual(6, len(self.app.home_advice_card_vars))

    def test_page_refresh_callback_is_cached(self):
        calls = []

        def callback():
            calls.append(time.monotonic())

        self.app._page_refresh_times.clear()
        self.app._navigate_to_page(self.app.settings_hub_tab, callback)
        self.app.update()
        self.assertEqual(1, len(calls))
        self.app._navigate_to_page(self.app.settings_hub_tab, callback)
        self.app.update()
        self.assertEqual(1, len(calls))


class V086KnowledgeCacheTests(unittest.TestCase):
    def test_repeated_guide_search_uses_memory_cache(self):
        service = object.__new__(AdvisorChatService)
        service._search_cache = {}
        import threading

        service._search_cache_lock = threading.Lock()
        calls = []

        def loader():
            calls.append(1)
            return [{"document_id": "DOC-1", "file_name": "109五开攻略"}]

        first = service._cached_search(("guide", "109五开", 8), loader)
        second = service._cached_search(("guide", "109五开", 8), loader)
        self.assertEqual(1, len(calls))
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
