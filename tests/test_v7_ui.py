from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from mh_growth_assistant.app import AccountGrowthApp


def _button_texts(widget) -> set[str]:
    result: set[str] = set()
    for child in widget.winfo_children():
        try:
            if child.winfo_class() in {"TButton", "Button"}:
                result.add(str(child.cget("text")))
        except Exception:
            pass
        result.update(_button_texts(child))
    return result


def _frame_texts(widget) -> set[str]:
    result: set[str] = set()
    for child in widget.winfo_children():
        try:
            if child.winfo_class() == "TLabelframe":
                result.add(str(child.cget("text")))
        except Exception:
            pass
        result.update(_frame_texts(child))
    return result


class V7UIIntegrationTests(unittest.TestCase):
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
        self.app.geometry("1280x900+40+40")
        self.app.update_idletasks()
        self.app.update()

    def tearDown(self) -> None:
        try:
            self.app.destroy()
        finally:
            self.temp.cleanup()

    def test_home_has_v7_active_operations_entries(self) -> None:
        self.app._select_navigation_group("首页")
        self.app.update_idletasks()
        buttons = _button_texts(self.app.home_tab)
        self.assertTrue(
            {
                "今日经营汇报", "打开执行计划", "资产调配",
                "资料提醒", "投资模拟", "阶段路线", "模型/项目健康",
            }.issubset(buttons)
        )
        self.assertIn("V8 智能经营中心", _frame_texts(self.app.home_tab))

    def test_v7_services_are_singletons_across_navigation(self) -> None:
        before = (
            id(self.app.daily_operating_v7_service),
            id(self.app.active_operations_v7_service),
            id(self.app.model_scheduling_v2_service),
        )
        for page in ("AI助手", "账号", "设置", "首页"):
            self.app._select_navigation_group(page)
            self.app.update_idletasks()
        self.assertEqual(
            before,
            (
                id(self.app.daily_operating_v7_service),
                id(self.app.active_operations_v7_service),
                id(self.app.model_scheduling_v2_service),
            ),
        )

    def test_navigation_only_switches_ui_and_finishes_under_one_second(self) -> None:
        started = time.monotonic()
        for page in ("AI助手", "账号", "设置", "首页"):
            self.app._select_navigation_group(page)
            self.app.update_idletasks()
        self.assertLess(time.monotonic() - started, 1.0)

    def test_background_home_refresh_builds_v7_without_blocking_ui(self) -> None:
        group_id = self.app.repository.create_group(
            {"group_name": "V7界面测试", "server_name": "威海卫"}
        )
        account_id = self.app.repository.upsert_account(
            group_id, 1,
            {
                "character_name": "执念", "sect": "普陀山",
                "role_position": "参战", "account_type": "参战账号", "status": "ACTIVE",
            },
        )
        self.app.repository.save_sections_snapshot(
            account_id,
            {
                "character": {"level": 109, "hp": 4200, "defense": 1050, "speed": 620},
                "cultivation": {"attack_cultivation": 5},
                "equipment": [{"slot": "武器", "damage_stat": 380}],
                "pets": [{"pet_name": "测试宝宝", "skill_count": 5}],
            },
        )
        self.app.current_group_id = group_id
        started = time.monotonic()
        self.app._schedule_home_payload(group_id, force=True)
        self.assertLess(time.monotonic() - started, 0.5)
        deadline = time.monotonic() + 12
        while group_id not in self.app._home_payload_cache and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.03)
        self.assertIn(group_id, self.app._home_payload_cache)
        payload = self.app._home_payload_cache[group_id][1]
        self.assertEqual("V7_ACTIVE_OPERATIONS_1", payload["v7_advisor"]["version"])
        self.assertFalse(payload["v7_advisor"]["safety"]["facts_mutated"])


if __name__ == "__main__":
    unittest.main()
