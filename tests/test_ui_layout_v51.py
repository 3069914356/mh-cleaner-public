from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp, _scaled_ui_metric


class V51UILayoutInteractionTests(unittest.TestCase):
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
        self.app.geometry("1120x760+20+20")
        self.app.update_idletasks()
        self.app.update()

    def tearDown(self) -> None:
        try:
            self.app.destroy()
        finally:
            self.temp.cleanup()

    def _seed_six_accounts(self) -> tuple[int, list[int]]:
        group_id = self.app.repository.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        names = (
            "执念莫有情",
            "龙V傲云0003",
            "飞梦e",
            "海城苏娜美",
            "曼歌引情ε",
            "S礼VII佳人",
        )
        account_ids: list[int] = []
        for slot, name in enumerate(names, start=1):
            account_id = self.app.repository.upsert_account(
                group_id,
                slot,
                {
                    "character_name": name,
                    "sect": "天宫" if slot == 2 else "普陀山",
                    "role_position": "摆摊变现" if slot == 5 else "主力参战",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                    "status": "ACTIVE",
                },
            )
            self.app.repository.save_sections_snapshot(
                account_id,
                {
                    "character": {"level": 109, "hp": 3600 + slot * 100},
                    "equipment": [{"slot": "武器", "item_name": f"{slot}号武器"}],
                    "pets": [{"pet_name": f"{slot}号任务宠", "pet_level": 109}],
                },
                snapshot_note="V5.1 UI隔离测试",
            )
            account_ids.append(account_id)
        self.app._refresh_groups(select_id=group_id)
        self.app._refresh_panorama_versions()
        self.app.update_idletasks()
        self.app.update()
        return group_id, account_ids

    def test_global_selector_is_unique_wide_and_dpi_aware(self) -> None:
        self.assertIn("全局唯一选择入口", self.app.global_selector_frame.cget("text"))
        self.assertGreaterEqual(int(self.app.group_combo.cget("width")), 36)
        self.assertGreaterEqual(int(self.app.account_combo.cget("width")), 36)
        self.assertFalse(self.app.panorama_version_combo.winfo_ismapped())
        self.assertGreaterEqual(float(self.app._ui_dpi_scale), 1.0)
        self.assertIsInstance(self.app._dpi_awareness_enabled, bool)
        self.assertEqual(34, _scaled_ui_metric(27, 1.25))
        self.assertEqual(41, _scaled_ui_metric(27, 1.5))

    def test_ai_page_buttons_are_visible_clickable_and_scrollable(self) -> None:
        self.app._select_navigation_group("AI助手")
        self.app.update_idletasks()
        self.app.update()
        self.assertEqual(
            {"五开分析", "投资分析", "装备决策", "宝宝分析"},
            set(self.app.overview_analysis_buttons),
        )
        opened: list[str] = []
        original = self.app._open_ai_chat_window
        self.app._open_ai_chat_window = lambda: opened.append(
            self.app._pending_ai_quick_question
        )
        try:
            for button in self.app.overview_analysis_buttons.values():
                self.assertEqual(2, int(button.cget("height")))
                self.assertEqual("solid", str(button.cget("relief")))
                self.assertGreaterEqual(int(button.cget("borderwidth")), 1)
                self.assertEqual(1, button.winfo_viewable())
                button.invoke()
            self.assertEqual(4, len(opened))
            self.assertTrue(all(opened))
        finally:
            self.app._open_ai_chat_window = original
        self.app.overview_canvas.yview_moveto(0)
        result = self.app._on_overview_mousewheel(SimpleNamespace(delta=-120))
        self.assertEqual("break", result)
        self.assertTrue(self.app.overview_scrollbar.winfo_ismapped())

    def test_account_page_order_and_team_account_views_are_isolated(self) -> None:
        _group_id, account_ids = self._seed_six_accounts()
        self.app._select_navigation_group("账号")
        self.app.update_idletasks()
        self.app.update()
        frames = self.app.panorama_content.pack_slaves()
        required_order = (
            self.app.panorama_group_overview_frame,
            self.app.panorama_health_frame,
            self.app.panorama_ai_frame,
            self.app.panorama_section_frames["character"],
            self.app.panorama_section_frames["equipment"],
            self.app.panorama_section_frames["pets"],
        )
        self.assertEqual(list(required_order), frames[:6])
        self.assertEqual("五开账号概况", self.app.panorama_group_overview_frame.cget("text"))
        self.assertEqual(6, len(self.app.panorama_account_card_buttons))
        roster_before = self.app.panorama_roster_var.get()
        buttons_before = set(self.app.panorama_account_card_buttons)
        self.app.panorama_account_card_buttons[account_ids[-1]].invoke()
        self.app.update_idletasks()
        self.app.update()
        self.assertEqual(account_ids[-1], self.app.current_account_id)
        self.assertEqual(roster_before, self.app.panorama_roster_var.get())
        self.assertEqual(buttons_before, set(self.app.panorama_account_card_buttons))

    def test_supported_window_sizes_keep_adaptive_content(self) -> None:
        self._seed_six_accounts()
        for width, height in ((1120, 760), (1280, 800), (1440, 900)):
            self.app.geometry(f"{width}x{height}+20+20")
            self.app._select_navigation_group("首页")
            self.app.update_idletasks()
            self.app.update()
            self.assertEqual(width, self.app.winfo_width())
            self.assertEqual(height, self.app.winfo_height())
            self.assertGreater(self.app.home_canvas.winfo_width(), 700)
            self.app._select_navigation_group("AI助手")
            self.app.update_idletasks()
            self.app.update()
            self.assertGreater(self.app.overview_canvas.winfo_width(), 700)
            self.app._select_navigation_group("账号")
            self.app.update_idletasks()
            self.app.update()
            self.assertGreaterEqual(
                int(self.app.home_ai_hint_label.cget("wraplength")), 360
            )
            self.assertGreaterEqual(
                int(self.app.panorama_group_roster_label.cget("wraplength")), 600
            )


if __name__ == "__main__":
    unittest.main()
