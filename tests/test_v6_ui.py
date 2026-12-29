from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mh_growth_assistant.app import AccountGrowthApp


def _button_texts(widget) -> set[str]:
    values: set[str] = set()
    for child in widget.winfo_children():
        try:
            if child.winfo_class() in {"TButton", "Button"}:
                values.add(str(child.cget("text")))
        except Exception:
            pass
        values.update(_button_texts(child))
    return values


class V6UIIntegrationTests(unittest.TestCase):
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
        self.app.geometry("1280x900+30+30")
        self.app.update_idletasks()
        self.app.update()

    def tearDown(self) -> None:
        try:
            self.app.destroy()
        finally:
            self.temp.cleanup()

    def test_home_has_boss_execution_asset_and_report_entries(self) -> None:
        self.app._select_navigation_group("首页")
        self.app.update_idletasks()
        texts = _button_texts(self.app.home_tab)
        self.assertTrue(
            {"打开执行计划", "资产调配", "资料提醒", "周报/月报", "知识成长"}.issubset(texts)
        )
        self.assertTrue(hasattr(self.app, "home_v6_execution_var"))
        self.assertTrue(hasattr(self.app, "home_v6_asset_var"))
        self.assertTrue(hasattr(self.app, "home_v6_report_var"))

    def test_chat_has_quality_feedback_buttons(self) -> None:
        texts = _button_texts(self.app.home_tab)
        self.assertTrue({"正确", "不准确", "重新分析"}.issubset(texts))

    def test_settings_has_code_and_backup_helpers(self) -> None:
        self.app._select_navigation_group("设置")
        self.app.update_idletasks()
        texts = _button_texts(self.app.settings_hub_tab)
        self.assertIn("AI代码查看助手", texts)
        self.assertIn("备份健康与恢复检查", texts)

    def test_navigation_does_not_recreate_v6_services(self) -> None:
        service_ids = (
            id(self.app.daily_boss_briefing_service),
            id(self.app.execution_plan_service),
            id(self.app.asset_allocation_center_service),
        )
        for page in ("AI助手", "账号", "设置", "首页"):
            self.app._select_navigation_group(page)
            self.app.update_idletasks()
        self.assertEqual(
            service_ids,
            (
                id(self.app.daily_boss_briefing_service),
                id(self.app.execution_plan_service),
                id(self.app.asset_allocation_center_service),
            ),
        )


if __name__ == "__main__":
    unittest.main()
