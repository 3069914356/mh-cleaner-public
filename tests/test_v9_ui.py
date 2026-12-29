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


class V9UIIntegrationTests(unittest.TestCase):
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
        self.app.geometry("1280x900+50+50")
        self.app.update_idletasks()
        self.app.update()

    def tearDown(self) -> None:
        try:
            self.app.destroy()
        finally:
            self.temp.cleanup()

    def _create_group(self) -> int:
        group_id = self.app.repository.create_group(
            {"group_name": "V9界面测试", "server_name": "威海卫"}
        )
        account_id = self.app.repository.upsert_account(
            group_id, 1,
            {
                "character_name": "执念", "sect": "普陀山",
                "role_position": "参战", "account_type": "参战账号",
                "status": "ACTIVE",
            },
        )
        self.app.repository.save_sections_snapshot(
            account_id,
            {
                "character": {"level": 109, "hp": 4200},
                "equipment": [{"slot": "武器", "damage_stat": 380}],
                "pets": [{"pet_name": "测试宝宝", "skill_count": 5}],
                "cultivation": {"attack_cultivation": 5},
            },
        )
        self.app.current_group_id = group_id
        return group_id

    def test_three_v9_pages_are_distinct_and_readable(self) -> None:
        self.assertTrue({"决策中枢", "长期战略", "项目健康"}.issubset(self.app.navigation_targets))
        decision_buttons = _button_texts(self.app.v9_decision_hub_ui.decision_frame)
        goal_buttons = _button_texts(self.app.v9_decision_hub_ui.goal_frame)
        health_buttons = _button_texts(self.app.v9_decision_hub_ui.maintenance_frame)
        self.assertTrue(
            {"重新决策", "决策模拟", "跟踪当前建议", "记录执行结果"}.issubset(decision_buttons)
        )
        self.assertTrue({"刷新", "设为当前战略"}.issubset(goal_buttons))
        self.assertIn("重新检查", health_buttons)
        self.assertFalse({"发送", "添加文件"}.intersection(decision_buttons))

    def test_navigation_is_fast_and_services_remain_singletons(self) -> None:
        service_ids = (
            id(self.app.decision_hub_v9_service),
            id(self.app.strategic_goal_v9_service),
            id(self.app.project_maintenance_v9_service),
        )
        started = time.perf_counter()
        for page in ("决策中枢", "长期战略", "项目健康", "首页"):
            self.app._select_navigation_group(page)
            self.app.update_idletasks()
        self.assertLess(time.perf_counter() - started, 1.0)
        self.assertEqual(
            service_ids,
            (
                id(self.app.decision_hub_v9_service),
                id(self.app.strategic_goal_v9_service),
                id(self.app.project_maintenance_v9_service),
            ),
        )

    def test_decision_refresh_runs_in_background_and_preserves_facts(self) -> None:
        group_id = self._create_group()
        account_id = int(self.app.repository.list_accounts(group_id)[0]["account_id"])
        before = self.app.repository.get_latest_snapshot(account_id)
        started = time.perf_counter()
        self.app.v9_decision_hub_ui.refresh_decision(force=True)
        self.assertLess(time.perf_counter() - started, 0.5)
        deadline = time.monotonic() + 20
        while "decision" in self.app.v9_decision_hub_ui._busy and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.03)
        self.assertNotIn("decision", self.app.v9_decision_hub_ui._busy)
        text = self.app.v9_decision_hub_ui.decision_text.get("1.0", "end")
        self.assertIn("总顾问结论", text)
        self.assertIn("不修改账号、资产或投资", text)
        after = self.app.repository.get_latest_snapshot(account_id)
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
