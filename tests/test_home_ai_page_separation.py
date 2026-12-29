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


class HomeAIPageSeparationTests(unittest.TestCase):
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
        self.app.update()

    def tearDown(self) -> None:
        try:
            self.app.destroy()
        finally:
            self.temp.cleanup()

    def test_home_and_ai_page_have_distinct_frames_and_responsibilities(self) -> None:
        home_frame, home_callback = self.app.navigation_targets["首页"]
        ai_frame, ai_callback = self.app.navigation_targets["AI助手"]
        self.assertIs(self.app.home_tab, home_frame)
        self.assertIs(self.app.overview_tab, ai_frame)
        self.assertIsNot(home_frame, ai_frame)
        self.assertEqual(self.app._refresh_home, home_callback)
        self.assertEqual(self.app._refresh_overview, ai_callback)

        self.app._select_navigation_group("首页")
        self.app.update()
        self.assertIs(
            self.app.home_tab,
            self.app.notebook.nametowidget(self.app.notebook.select()),
        )
        self.assertTrue(self.app.home_conclusion_frame.winfo_ismapped())
        self.assertEqual(0, self.app.home_chat_frame.winfo_viewable())

        self.app._select_navigation_group("AI助手")
        self.app.update()
        self.assertIs(
            self.app.overview_tab,
            self.app.notebook.nametowidget(self.app.notebook.select()),
        )
        self.assertTrue(self.app.overview_open_chat_button.winfo_ismapped())
        self.assertEqual(0, self.app.home_chat_frame.winfo_viewable())

    def test_navigation_does_not_open_or_rebuild_chat(self) -> None:
        chat_widget = self.app.home_chat_frame
        opened_at = self.app._ai_chat_window_opened_at
        history_loads: list[bool] = []
        original_loader = self.app._load_ai_chat_history
        self.app._load_ai_chat_history = lambda: history_loads.append(True)
        started = time.perf_counter()
        try:
            for page in ("首页", "AI助手", "首页", "AI助手"):
                self.app._select_navigation_group(page)
                self.app.update()
            self.assertLess(time.perf_counter() - started, 0.5)
            self.assertIs(chat_widget, self.app.home_chat_frame)
            self.assertFalse(self.app._ai_chat_window_managed)
            self.assertEqual(opened_at, self.app._ai_chat_window_opened_at)
            self.assertEqual([], history_loads)
        finally:
            self.app._load_ai_chat_history = original_loader

    def test_chat_opens_independently_and_closing_keeps_pages(self) -> None:
        self.app._select_navigation_group("AI助手")
        self.app._open_ai_chat_window()
        self.app.update()
        self.assertTrue(self.app._ai_chat_window_managed)
        self.app._hide_ai_chat_window()
        self.app.update()
        self.app._select_navigation_group("首页")
        self.app.update()
        self.assertIs(
            self.app.home_tab,
            self.app.notebook.nametowidget(self.app.notebook.select()),
        )
        self.app._select_navigation_group("AI助手")
        self.app.update()
        self.assertIs(
            self.app.overview_tab,
            self.app.notebook.nametowidget(self.app.notebook.select()),
        )

    def test_chat_result_only_updates_compact_ai_summary(self) -> None:
        self.app._last_ai_response_text = "【结论】这是独立聊天窗口中的完整长回答。" + "详细内容" * 100
        self.app._last_ai_response_at = "2026-08-13 18:00:00"
        self.app._sync_ai_summary_views()
        summary = self.app.overview_ai_summary_var.get()
        self.assertIn("最近AI结论", summary)
        self.assertLessEqual(len(summary), 170)
        self.assertEqual(
            "最近分析时间：2026-08-13 18:00:00",
            self.app.overview_ai_time_var.get(),
        )
        self.assertNotIn("完整长回答", self.app.home_conclusion_var.get())


if __name__ == "__main__":
    unittest.main()
