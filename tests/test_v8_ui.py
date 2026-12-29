from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.v8_advisor import format_review_center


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


class V8UIIntegrationTests(unittest.TestCase):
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
            {"group_name": "V8界面测试", "server_name": "威海卫"}
        )
        account_id = self.app.repository.upsert_account(
            group_id,
            1,
            {
                "character_name": "执念",
                "sect": "普陀山",
                "role_position": "参战",
                "account_type": "参战账号",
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

    def test_three_v8_pages_have_distinct_responsibilities(self) -> None:
        self.assertTrue({"AI经营", "长期记忆", "复盘"}.issubset(self.app.navigation_targets))
        operations_buttons = _button_texts(self.app.v8_advisor_ui.operations_frame)
        memory_buttons = _button_texts(self.app.v8_advisor_ui.memory_frame)
        self.assertTrue({"重新分析", "记录经营数据"}.issubset(operations_buttons))
        self.assertTrue({"新增目标候选", "确认", "撤销", "删除", "刷新"}.issubset(memory_buttons))
        self.assertFalse({"发送", "添加文件"}.intersection(operations_buttons))

    def test_navigation_is_fast_and_keeps_singleton_services(self) -> None:
        service_ids = (
            id(self.app.intelligent_operations_v8_service),
            id(self.app.long_term_memory_v8_service),
            id(self.app.review_v8_service),
        )
        started = time.monotonic()
        for page in ("AI经营", "长期记忆", "复盘", "首页"):
            self.app._select_navigation_group(page)
            self.app.update_idletasks()
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(
            service_ids,
            (
                id(self.app.intelligent_operations_v8_service),
                id(self.app.long_term_memory_v8_service),
                id(self.app.review_v8_service),
            ),
        )

    def test_home_background_refresh_contains_v8_advisor(self) -> None:
        group_id = self._create_group()
        started = time.monotonic()
        self.app._schedule_home_payload(group_id, force=True)
        self.assertLess(time.monotonic() - started, 0.5)
        deadline = time.monotonic() + 15
        while group_id not in self.app._home_payload_cache and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.03)
        self.assertIn(group_id, self.app._home_payload_cache)
        payload = self.app._home_payload_cache[group_id][1]["v8_advisor"]
        self.assertEqual("V8_INTELLIGENT_OPERATIONS_1", payload["version"])
        self.assertTrue(payload["safety"]["analysis_database_only"])
        self.assertFalse(payload["safety"]["account_facts_mutated"])
        self.assertEqual(5, payload["advisor_collaboration"]["advisor_count"])

    def test_candidate_memory_is_not_in_context_until_confirmed(self) -> None:
        group_id = self._create_group()
        candidate = self.app.long_term_memory_v8_service.create_candidate(
            group_id,
            category="LONG_TERM_GOAL",
            title="测试长期目标",
            content={"goal": "条件满足后再评估129"},
            source_ref_id="v8-ui-test",
        )
        before = self.app.ai_advisor_context_service.build(group_id, force=True)
        self.assertEqual([], before["long_term_memory_center"]["confirmed_context"]["goals"])
        self.app.long_term_memory_v8_service.confirm(candidate["memory_id"])
        after = self.app.ai_advisor_context_service.build(group_id)
        self.assertEqual(1, len(after["long_term_memory_center"]["confirmed_context"]["goals"]))

    def test_review_center_translates_internal_task_status(self) -> None:
        text = format_review_center(
            {
                "period_start": "2026-08-18",
                "period_end": "2026-08-18",
                "actual_execution": [{"task": "补修炼", "status": "NOT_STARTED"}],
            }
        )
        self.assertIn("补修炼｜未开始", text)
        self.assertNotIn("NOT_STARTED", text)


if __name__ == "__main__":
    unittest.main()
