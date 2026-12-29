from __future__ import annotations

import sys
import tempfile
import time
import unittest
from tkinter import ttk
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant import __version__
from mh_growth_assistant.structured_text_table import StructuredTextTable


class SimplifiedUILayoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.root = root
        self.app = AccountGrowthApp(
            root / "accounts.sqlite3",
            root / "knowledge.sqlite3",
            root / "knowledge_text",
            root / "analysis.sqlite3",
            root / "batch.sqlite3",
        )
        self.app.geometry("1120x760+10+10")
        self.app.update_idletasks()
        self.app.update()

    def tearDown(self):
        try:
            self.app.destroy()
        finally:
            self.temp.cleanup()

    def _wait_for(self, predicate, timeout: float = 8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.update_idletasks()
            self.app.update()
            if predicate():
                return
            time.sleep(0.02)
        self.fail("等待异步界面更新超时")

    def test_v9_primary_entries_have_no_secondary_menu_and_home_is_default(self):
        self.assertEqual(
            [
                "首页",
                "AI助手",
                "决策中枢",
                "长期战略",
                "AI经营",
                "长期记忆",
                "复盘",
                "账号",
                "每日活动",
                "攻略",
                "知识库",
                "网址",
                "项目健康",
                "设置",
            ],
            list(self.app.navigation_targets),
        )
        self.assertEqual(14, len(self.app.navigation_main_buttons))
        self.assertNotIn("市场", self.app.navigation_main_buttons)
        self.assertNotIn("资料", self.app.navigation_main_buttons)
        self.assertEqual(
            self.app.home_tab,
            self.app.notebook.nametowidget(self.app.notebook.select()),
        )
        self.assertNotEqual(
            self.app.navigation_targets["首页"][0],
            self.app.navigation_targets["AI助手"][0],
        )

    def test_synced_knowledge_is_visible_by_assistant_module(self):
        self.app.knowledge_repository.import_personal_text(
            title="符石系统同步资料",
            content="符石组合、孔位与装备适配参考。",
            content_type="用户个人备注",
            source_type="玩家攻略",
            source="其他AI知识库同步测试",
            linked_group_id=self.app.current_group_id,
            tags="其他AI知识库同步、模块=EQUIPMENT、装备、知识状态=CURRENT_REFERENCE",
        )
        self.app._open_knowledge_module("EQUIPMENT", "符石")
        self.app.update_idletasks()
        self.assertEqual(self.app.personal_tab, self.app.notebook.nametowidget(self.app.notebook.select()))
        self.assertEqual("装备、宝石与符石", self.app.module_knowledge_var.get())
        self.assertGreaterEqual(len(self.app.module_knowledge_tree.get_children()), 1)

    def test_url_resource_page_is_seeded_and_reachable(self):
        self.app._select_navigation_group("网址")
        self.app.update_idletasks()
        self.assertEqual(
            self.app.url_resources_ui.frame,
            self.app.notebook.nametowidget(self.app.notebook.select()),
        )
        self.assertGreaterEqual(
            len(self.app.runtime_repository.list_website_resources()), 4
        )
        self.assertTrue(self.app.url_resources_ui.resource_tree.get_children())
        self.assertEqual("Hidden.TNotebook", self.app.notebook.cget("style"))
        self.assertFalse(hasattr(self.app, "navigation_secondary_frame"))
        self.assertTrue(hasattr(self.app, "home_status_var"))
        self.assertTrue(hasattr(self.app, "home_value_var"))
        self.assertTrue(hasattr(self.app, "home_shortfall_var"))
        self.assertTrue(hasattr(self.app, "home_recent_var"))
        self.assertTrue(hasattr(self.app, "home_ai_var"))
        self.assertTrue(hasattr(self.app, "overview_open_chat_button"))
        self.assertIn("市场", self.app.navigation_hidden_targets)
        self.assertIn("资料", self.app.navigation_hidden_targets)
        for entry in self.app.navigation_targets:
            self.app._select_navigation_group(entry)
            self.app.update()
            self.assertEqual(1, self.app.navigation_main_buttons[entry].winfo_viewable())
        self.assertEqual(self.app.settings_hub_tab, self.app.notebook.nametowidget(self.app.notebook.select()))

    def test_guide_center_uses_understanding_v2_and_wheel_bindings(self):
        self.app._select_navigation_group("攻略")
        self.app.update()
        guide_ui = self.app.guide_center_ui
        labels = []
        frames = []

        def collect(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "TLabel":
                    labels.append(str(child.cget("text")))
                if child.winfo_class() == "TLabelframe":
                    frames.append(str(child.cget("text")))
                collect(child)

        collect(guide_ui.frame)
        self.assertTrue(any("攻略理解2.0" in text for text in labels))
        self.assertIn("AI攻略分析（按攻略类型与最新确认事实动态计算）", frames)
        self.assertTrue(guide_ui.canvas.bind("<MouseWheel>"))
        self.assertTrue(guide_ui.card_frame.bind("<MouseWheel>"))
        category_buttons = [
            child
            for frame in guide_ui.home.winfo_children()
            for child in frame.winfo_children()
            if child.winfo_class() == "TButton"
        ]
        self.assertTrue(category_buttons)
        self.assertTrue(all(button.bind("<MouseWheel>") for button in category_buttons))
        self.assertIn("headings", str(guide_ui.catalog_tree.cget("show")))
        self.assertIn("title", guide_ui.catalog_tree.cget("columns"))

    def test_repeated_structured_content_uses_tables_and_url_cell_opens_browser(self):
        def assert_headings(tree):
            self.assertIn("headings", str(tree.cget("show")))

        assert_headings(self.app.home_diagnosis_tree)
        assert_headings(self.app.home_account_advice_tree)
        assert_headings(self.app.home_team_advisor_tree)
        assert_headings(self.app.home_improvement_scheme_tree)
        assert_headings(self.app.home_decision_basis_tree)
        assert_headings(self.app.home_market_tree)
        assert_headings(self.app.home_inspection_tree)
        assert_headings(self.app.home_activity_reminder_tree)
        assert_headings(self.app.overview_ai_summary_tree)
        assert_headings(self.app.overview_ai_state_tree)
        assert_headings(self.app.panorama_account_tree)
        assert_headings(self.app.panorama_core_tree)
        assert_headings(self.app.panorama_ai_summary_tree)
        assert_headings(self.app.panorama_quick_tree)
        assert_headings(self.app.panorama_growth_advice_tree)
        assert_headings(self.app.home_daily_advisor_tree)
        assert_headings(self.app.home_v6_execution_tree)
        assert_headings(self.app.home_v6_asset_tree)
        assert_headings(self.app.home_v6_report_tree)
        assert_headings(self.app.v8_advisor_ui.memory_tree)
        assert_headings(self.app.v8_advisor_ui.review_tree)
        for report_table in (
            self.app.v8_advisor_ui.operations_text,
            self.app.v8_advisor_ui.memory_text,
            self.app.v9_decision_hub_ui.decision_text,
            self.app.v9_decision_hub_ui.goal_text,
            self.app.v9_decision_hub_ui.maintenance_text,
            self.app.market_ui.market_analysis_text,
            self.app.realtime_update_ui.preview_text,
            self.app.third_stage_ui.activity_detail,
            self.app.third_stage_ui.ai_result_text,
            self.app.third_stage_ui.analysis_detail,
            self.app.ai_market_observation_text,
            self.app.ai_knowledge_capture_text,
            self.app.ai_fact_update_text,
            self.app.ai_knowledge_gap_text,
            self.app.ai_behavior_profile_text,
        ):
            self.assertIsInstance(report_table, StructuredTextTable)
            assert_headings(report_table.tree)

        self.app.v8_advisor_ui.operations_text.set_text(
            "【建议】\n账号：2号龙V傲云0003\n原因："
            + "这是一段很长的内容，必须自动换成多行并完整展示，不能被单行表格截断。" * 4
        )
        operation_rows = self.app.v8_advisor_ui.operations_text.tree.get_children()
        operation_values = [
            self.app.v8_advisor_ui.operations_text.tree.item(item_id, "values")[2]
            for item_id in operation_rows
        ]
        self.assertTrue(
            len(operation_values) > 1 or any("\n" in value for value in operation_values),
            "长内容必须换行或拆为连续多行，不能在单行中截断",
        )
        self.assertIn("不能被单行表格截断", "".join(operation_values))

        self.app.panorama_growth_advice_var.set(
            "当前阶段：基础补缺与装备核对阶段，需要逐项确认现有配置是否合理，并结合修炼、宝宝、灵饰、法宝、现金流与仓库资产判断真实优先级\n"
            "下一步：先完成低成本内部调配，再比较需要购买的装备与宝宝"
        )
        self.app.update_idletasks()
        route_rows = self.app.panorama_growth_advice_tree.get_children()
        self.assertGreaterEqual(len(route_rows), 2)
        route_text = "".join(
            "".join(self.app.panorama_growth_advice_tree.item(row, "values"))
            for row in route_rows
        )
        self.assertIn("仓库资产判断真实优先级", route_text)
        self.assertFalse(
            self.app.panorama_group_roster_label.winfo_ismapped(),
            "六账号名称只应在账号概况表格显示，不能在表格上方重复堆放",
        )

        activity = self.app.daily_activity_ui
        activity._render_group(
            activity.special_frame,
            [{
                "activity_id": "UI-TABLE-1", "activity_name": "隔离活动",
                "time_windows": "20:00-22:00", "status": "CONFIRMED",
                "source_title": "隔离来源", "source_trust_level": "S",
            }],
            "暂无活动",
        )
        activity_tree = activity.activity_trees["今日已确认特殊活动"]
        assert_headings(activity_tree)
        self.assertTrue(activity_tree.get_children())

        self.app._select_navigation_group("网址")
        self.app.update_idletasks()
        self.app.update()
        tree = self.app.url_resources_ui.resource_tree
        row_id = tree.get_children()[0]
        tree.see(row_id)
        self.app.update_idletasks()
        bounds = tree.bbox(row_id, "#2")
        self.assertTrue(bounds)
        with (
            patch.object(tree, "identify_region", return_value="cell"),
            patch.object(tree, "identify_column", return_value="#2"),
            patch.object(tree, "identify_row", return_value=row_id),
            patch.object(self.app.url_resources_ui, "open_selected") as opener,
        ):
            self.app.url_resources_ui._open_clicked_url_column(SimpleNamespace(x=4, y=4))
            self.app.update()
            opener.assert_called_once()

    def test_candidate_actions_use_top_toolbar_and_remain_visible(self):
        self.app._select_navigation_group("网址")
        self.app.update_idletasks()
        self.app.update()

        def descendants(widget):
            rows = []
            for child in widget.winfo_children():
                rows.append(child)
                rows.extend(descendants(child))
            return rows

        candidate_box = self.app.url_resources_ui.candidate_tree.master
        buttons = {
            str(widget.cget("text")): widget
            for widget in descendants(candidate_box)
            if widget.winfo_class() in {"TButton", "Button"}
        }
        for text in ("整篇审核通过", "仅保存参考", "拒绝", "删除", "合并为主文档"):
            self.assertIn(text, buttons)
        # Both URL and candidate tables now guarantee at least eight visible
        # rows, so the page itself scrolls instead of shrinking either table.
        self.app.url_resources_ui.page_canvas.yview_moveto(1.0)
        self.app.update_idletasks()
        self.app.update()
        for text in ("整篇审核通过", "仅保存参考", "拒绝", "删除", "合并为主文档"):
            self.assertEqual(1, buttons[text].winfo_viewable())
            self.assertEqual("left", buttons[text].pack_info()["side"])
        self.assertEqual({}, self.app.url_resources_ui.candidate_tree.grid_info())
        self.assertEqual("both", self.app.url_resources_ui.candidate_tree.pack_info()["fill"])

    def test_environment_badge_and_data_management_are_visible(self):
        self.assertEqual(
            f"梦幻账号成长投资助手  V{__version__}",
            self.app.app_title_label.cget("text"),
        )
        self.assertIn(f"V{__version__}", self.app.title())
        self.assertEqual("● 正式数据", self.app.environment_badge.cget("text"))
        self.assertEqual("#1f6d42", self.app.environment_badge.cget("fg"))
        self.app._select_navigation_group("设置")
        self.app.update()
        self.assertEqual(
            ("type", "count", "created", "source", "is_test"),
            tuple(self.app.settings_test_tree.cget("columns")),
        )
        self.assertIn("数据状态检查", self.app.settings_data_status_var.get())

    def test_ai_knowledge_management_center_is_reachable_and_safe(self):
        self.app._navigate_to_page(
            self.app.knowledge_management_tab,
            self.app._refresh_knowledge_management,
        )
        self.app.update()
        self.assertEqual(
            self.app.knowledge_management_tab,
            self.app.notebook.nametowidget(self.app.notebook.select()),
        )
        self.assertEqual(
            ("id", "source", "type", "destination", "category", "tags", "trust", "status"),
            tuple(self.app.knowledge_management_tree.cget("columns")),
        )
        self.assertEqual(
            ("id", "left", "right", "type", "details"),
            tuple(self.app.knowledge_conflict_tree.cget("columns")),
        )
        button_texts = {
            str(widget.cget("text"))
            for widget in self.app.knowledge_management_tab.winfo_children()
            for widget in widget.winfo_children()
            if isinstance(widget, type(self.app.settings_environment_switch_button))
        }
        self.assertNotIn("写入账号事实", button_texts)

    def test_model_settings_show_provider_compatibility_mode(self):
        self.app._select_navigation_group("设置")
        self.app.update()
        model_ui = self.app.third_stage_ui
        self.assertTrue(hasattr(model_ui, "model_compatibility_combo"))
        self.assertEqual(
            ("自动兼容", "OpenAI标准", "DeepSeek兼容"),
            tuple(model_ui.model_compatibility_combo.cget("values")),
        )
        self.assertEqual("自动兼容", model_ui.model_vars["compatibility_mode"].get())

    def _create_panorama_account(self):
        group_id = self.app.repository.create_group(
            {"group_name": "V0.8体验五开", "server_name": "威海卫", "game_mode": "低成本成长"}
        )
        account_id = self.app.repository.upsert_account(
            group_id,
            1,
            {
                "character_name": "体验无底洞",
                "sect": "无底洞",
                "role_position": "辅助",
                "status": "ACTIVE",
                "current_estimated_value_yuan": 5000,
            },
        )
        first = self.app.repository.save_sections_snapshot(
            account_id,
            {
                "character": {
                    "level": 109, "hp": 5000, "mp": 2200, "damage": 1600,
                    "spell_damage": 1100, "defense": 1300, "speed": 850,
                    "strength": 100, "magic": 100, "constitution": 300,
                    "endurance": 250, "agility": 400,
                },
                "equipment": [
                    {"slot": "鞋子", "item_name": "120速度鞋", "item_level": 120, "primary_stats": "速度+55"}
                ],
                "pets": [
                    {"pet_name": "任务须弥", "pet_type": "法宠", "pet_level": 119, "growth": 1.25,
                     "qualification_summary": "法资2800", "skills_summary": "须弥等7技能",
                     "attribute_summary": "速度合格", "purpose": "日常任务"}
                ],
                "cultivation": {"attack_cultivation": 10, "defense_cultivation": 15},
                "resources": {"game_coin_wan": 3000, "reserve_coin_wan": 800},
            },
            snapshot_note="V0.8初始快照",
        )
        self.app._refresh_groups(select_id=group_id)
        self.app._refresh_accounts(select_id=account_id)
        self._wait_for(lambda: group_id in self.app._home_payload_cache)
        return group_id, account_id, first

    def test_home_is_action_first_and_hides_technical_ids(self):
        self._create_panorama_account()
        self.app._select_navigation_group("首页")
        self.app._refresh_home()
        self._wait_for(lambda: bool(self.app.home_growth_payload))
        self.assertIn("当前最大问题是", self.app.home_conclusion_var.get())
        self.assertIn("V0.8体验五开", self.app.home_status_var.get())
        advice = "\n".join(value.get() for value in self.app.home_advice_card_vars.values())
        self.assertIn("装备：", advice)
        self.assertFalse(hasattr(self.app, "home_task_notebook"))
        visible_text = "\n".join(
            variable.get()
            for variable in (
                self.app.home_conclusion_var,
                self.app.home_status_var,
                self.app.home_value_var,
                self.app.home_update_var,
                self.app.home_shortfall_var,
                self.app.home_recent_var,
                self.app.home_pending_var,
                self.app.home_ai_var,
            )
        ) + advice
        self.assertNotIn("snapshot_id", visible_text)
        self.assertTrue(self.app.home_evidence_payload["snapshot_ids"])

    def test_ai_home_prioritizes_chat_and_account_advice_at_1280_by_900(self):
        self.app.geometry("1280x900+10+10")
        group_id = self.app.repository.create_group(
            {"group_name": "AI首页布局测试五开", "server_name": "威海卫"}
        )
        for slot in range(1, 7):
            account_id = self.app.repository.upsert_account(
                group_id,
                slot,
                {
                    "character_name": f"布局测试{slot}号",
                    "sect": "无底洞" if slot != 5 else "大唐官府",
                    "role_position": "摆摊" if slot == 5 else "参战",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                    "status": "ACTIVE",
                },
            )
            self.app.repository.save_sections_snapshot(
                account_id,
                {"character": {"level": 109, "hp": 4000 + slot}},
                snapshot_note="AI首页布局测试",
            )
        self.app._refresh_groups(select_id=group_id)
        self.app._select_navigation_group("首页")
        self.app._refresh_home()
        self._wait_for(lambda: bool(self.app.home_growth_payload))

        self.assertEqual(1280, self.app.winfo_width())
        self.assertEqual(900, self.app.winfo_height())
        self.assertEqual(
            "集中查看五开阶段、最大短板、培养优先级、数据完整度和账号状态。",
            self.app.home_ai_hint_label.cget("text"),
        )
        self.assertGreaterEqual(int(self.app.ai_chat_transcript.cget("height")), 8)
        self.assertLessEqual(int(self.app.ai_chat_input.cget("height")), 2)
        self.assertLess(
            self.app.home_conclusion_frame.winfo_rooty(),
            self.app.home_advice_frame.winfo_rooty(),
        )
        self.assertEqual(0, self.app.home_chat_frame.winfo_viewable())
        self.assertTrue(self.app.home_conclusion_frame.winfo_ismapped())
        # The account-advice card row is intentionally below the first screen;
        # it remains available in the single home-page scroll region.
        self.assertTrue(self.app.home_decision_cards_frame.winfo_ismapped())
        self.assertEqual(
            ("category", "project", "detail"),
            tuple(self.app.home_daily_advisor_tree.cget("columns")),
        )
        self.app.home_daily_advisor_var.set(
            "【总顾问结论】\n当前先补修炼\n\n【优先方案】\n"
            "1. 2号 龙V傲云0003：人物攻修5→8｜当前低于阶段核对线"
        )
        self.app.update_idletasks()
        daily_rows = [
            self.app.home_daily_advisor_tree.item(item_id, "values")
            for item_id in self.app.home_daily_advisor_tree.get_children()
        ]
        self.assertIn(
            ("提升建议", "2号 龙V傲云0003：人物攻修5→8", "现在还没达到建议等级"),
            daily_rows,
        )
        self.assertTrue(
            any(row[0] == "活动与副本规划" for row in daily_rows),
            "只有带日期与开放依据的活动安排才能归类为规划",
        )
        self.assertEqual(6, len(self.app.home_advice_card_vars))
        self.assertEqual(6, len(self.app.home_advice_card_labels))
        self.assertTrue(self.app.home_page_scrollbar.winfo_exists())
        self.app.home_canvas.yview_moveto(1.0)
        self.app.update()
        for label in self.app.home_advice_card_labels.values():
            self.assertGreaterEqual(label.winfo_height(), label.winfo_reqheight())
        self.assertFalse(hasattr(self.app, "home_task_notebook"))
        self.assertFalse(hasattr(self.app, "home_task_actions_frame"))
        self.assertEqual(6, len(self.app.home_account_buttons))
        self.app.ai_chat_input.delete("1.0", "end")
        self.app.ai_chat_input.insert("1.0", "测试输入框")
        self.assertEqual("测试输入框", self.app.ai_chat_input.get("1.0", "end-1c"))

    def test_all_content_tables_have_at_least_eight_visible_rows(self):
        def descendants(widget):
            result = []
            for child in widget.winfo_children():
                result.append(child)
                result.extend(descendants(child))
            return result

        trees = [
            widget for widget in descendants(self.app)
            if widget.winfo_class() == "Treeview"
        ]
        self.assertTrue(trees)
        self.assertEqual([], [str(tree) for tree in trees if int(tree.cget("height")) < 8])
        self.assertGreaterEqual(int(self.app.overview_ai_summary_tree.cget("height")), 8)
        self.assertGreaterEqual(int(self.app.overview_ai_state_tree.cget("height")), 8)

    def test_every_auto_resizing_table_uses_manual_drag_safe_controller(self):
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        trees = [
            widget
            for widget in descendants(self.app)
            if widget.winfo_class() == "Treeview"
        ]
        unsafe = []
        for tree in trees:
            if not tree.bind("<Configure>"):
                # Native fixed-layout Treeviews do not contain any callback
                # that can reset a manually dragged separator.
                continue
            controlled = hasattr(tree, "_mh_table_layout_key")
            structured = isinstance(getattr(tree, "master", None), StructuredTextTable)
            if not (controlled or structured):
                unsafe.append(str(tree))
        self.assertTrue(trees)
        self.assertEqual([], unsafe)

    def test_table_row_height_is_numeric_and_lock_blocks_separator_drag(self):
        tree = self.app.overview_ai_summary_tree
        tree._mh_row_height_var.set("54")
        tree._mh_apply_row_height()
        self.assertEqual(54, int(getattr(tree, "_mh_table_row_height")))
        if not bool(getattr(tree, "_mh_table_locked")):
            tree._mh_toggle_column_lock()
        self.assertTrue(bool(getattr(tree, "_mh_table_locked")))
        self.assertTrue(
            all(not bool(tree.column(column, "stretch")) for column in tree.cget("columns"))
        )
        with patch.object(tree, "identify_region", return_value="separator"):
            self.assertEqual(
                "break", tree._mh_separator_guard(SimpleNamespace(x=10, y=4))
            )

    def test_ai_question_markers_click_locate_matching_answer(self):
        self.app._ai_chat_display_entries = [
            {"role": "user", "content": "第一个问题：装备怎么调整？"},
            {"role": "assistant", "content": "【结论】\n先核对第一件武器。"},
            {"role": "user", "content": "第二个问题：修炼怎么提升？"},
            {"role": "assistant", "content": "【结论】\n第二个问题建议先提升攻修。"},
        ]
        self.app._ai_chat_selected_question_entry = None
        self.app._sync_ai_chat_display()
        self.assertEqual(2, self.app.ai_chat_question_list.size())
        latest = " ".join(
            " ".join(map(str, self.app.ai_chat_answer_table.tree.item(item, "values")))
            for item in self.app.ai_chat_answer_table.tree.get_children()
        )
        self.assertIn("第二个问题建议", latest)
        self.assertNotIn("先核对第一件武器", latest)
        self.app.ai_chat_question_list.selection_clear(0, "end")
        self.app.ai_chat_question_list.selection_set(0)
        self.app._on_ai_chat_question_select()
        first = " ".join(
            " ".join(map(str, self.app.ai_chat_answer_table.tree.item(item, "values")))
            for item in self.app.ai_chat_answer_table.tree.get_children()
        )
        self.assertIn("先核对第一件武器", first)
        self.assertNotIn("第二个问题建议", first)
        self.assertIn("第一个问题", self.app.ai_chat_question_preview_var.get())

    def test_mouse_wheel_scrolls_table_under_pointer(self):
        tree = self.app.overview_analysis_tree
        with patch.object(tree, "yview", return_value=(0.0, 0.5)), patch.object(
            tree, "yview_scroll"
        ) as scroll:
            self.assertEqual(
                "break",
                self.app._on_scrollable_widget_mousewheel(
                    SimpleNamespace(widget=tree, delta=-120)
                ),
            )
            scroll.assert_called_once_with(3, "units")

    def test_nested_table_wheel_hands_off_to_outer_page_at_both_boundaries(self):
        self.app._select_navigation_group("AI助手")
        tree = self.app.overview_analysis_tree
        inner_event_down = SimpleNamespace(widget=tree, delta=-120)
        inner_event_up = SimpleNamespace(widget=tree, delta=120)

        # While the table can still move it owns the wheel.
        with patch.object(tree, "yview", return_value=(0.0, 0.6)), patch.object(
            tree, "yview_scroll"
        ) as inner_scroll:
            self.assertEqual(
                "break", self.app._on_scrollable_widget_mousewheel(inner_event_down)
            )
            inner_scroll.assert_called_once_with(3, "units")

        # At the bottom the table releases the event and the same wheel tick
        # is handled by the surrounding page.
        with patch.object(tree, "yview", return_value=(0.4, 1.0)), patch.object(
            self.app.overview_canvas, "yview", return_value=(0.0, 0.5)
        ), patch.object(self.app.overview_canvas, "yview_scroll") as outer_scroll:
            self.assertIsNone(
                self.app._on_scrollable_widget_mousewheel(inner_event_down)
            )
            self.assertEqual("break", self.app._on_overview_mousewheel(inner_event_down))
            outer_scroll.assert_called_once_with(3, "units")

        # The reverse direction follows the same rule at the top edge.
        with patch.object(tree, "yview", return_value=(0.0, 0.6)), patch.object(
            self.app.overview_canvas, "yview", return_value=(0.3, 0.8)
        ), patch.object(self.app.overview_canvas, "yview_scroll") as outer_scroll:
            self.assertIsNone(self.app._on_scrollable_widget_mousewheel(inner_event_up))
            self.assertEqual("break", self.app._on_overview_mousewheel(inner_event_up))
            outer_scroll.assert_called_once_with(-3, "units")

    def test_real_mousewheel_event_chains_from_account_table_to_page(self):
        self.app._select_navigation_group("账号")
        self.app.update_idletasks()
        self.app.update()
        tree = self.app.panorama_account_tree
        tree.delete(*tree.get_children())
        for index in range(30):
            tree.insert(
                "",
                "end",
                values=(f"{index + 1}号", "109/门派", "参战", "定位", "已读取", "—", "正常"),
            )
        self.app.update_idletasks()

        tree.yview_moveto(0.0)
        self.app.panorama_canvas.yview_moveto(0.0)
        outer_before = self.app.panorama_canvas.yview()[0]
        tree.event_generate("<MouseWheel>", delta=-120, x=20, y=80)
        self.app.update()
        self.assertGreater(tree.yview()[0], 0.0)
        self.assertEqual(outer_before, self.app.panorama_canvas.yview()[0])

        tree.yview_moveto(1.0)
        self.app.panorama_canvas.yview_moveto(0.0)
        outer_before = self.app.panorama_canvas.yview()[0]
        tree.event_generate("<MouseWheel>", delta=-120, x=20, y=80)
        self.app.update()
        self.assertGreater(self.app.panorama_canvas.yview()[0], outer_before)

    def test_manual_table_column_width_does_not_spring_back_and_is_saved(self):
        tree = self.app.overview_ai_summary_tree
        if bool(getattr(tree, "_mh_table_locked")):
            tree._mh_toggle_column_lock()
        first_column = str(tree.cget("columns")[0])
        original_width = int(tree.column(first_column, "width"))
        self.assertEqual("separator", tree.identify_region(original_width, 5))
        tree.event_generate("<ButtonPress-1>", x=original_width, y=5)
        tree.event_generate(
            "<B1-Motion>", x=original_width + 90, y=5, state=256
        )
        tree.event_generate("<ButtonRelease-1>", x=original_width + 90, y=5)
        self.app.update()
        dragged_width = int(tree.column(first_column, "width"))
        self.assertGreater(dragged_width, original_width + 50)

        # A later widget Configure event must not reactivate automatic fitting.
        tree.event_generate("<Configure>")
        self.app.update_idletasks()
        self.assertEqual(dragged_width, int(tree.column(first_column, "width")))
        saved = self.app._ui_preferences["table_layouts"][tree._mh_table_layout_key]
        self.assertTrue(saved["manual_widths"])
        self.assertEqual(dragged_width, int(saved["widths"][0]))

        tree._mh_toggle_column_lock()
        self.assertTrue(bool(getattr(tree, "_mh_table_locked")))
        with patch.object(tree, "identify_region", return_value="separator"):
            self.assertEqual(
                "break", tree._mh_separator_press(SimpleNamespace(x=10, y=4))
            )

    def test_structured_answer_table_manual_width_also_stays_in_place(self):
        table = self.app.ai_chat_answer_table
        tree = table.tree
        self.app._open_ai_chat_window()
        self.app.update()
        first_column = "section"
        original_width = int(tree.column(first_column, "width"))
        self.assertEqual("separator", tree.identify_region(original_width, 5))
        tree.event_generate("<ButtonPress-1>", x=original_width, y=5)
        tree.event_generate(
            "<B1-Motion>", x=original_width + 75, y=5, state=256
        )
        tree.event_generate("<ButtonRelease-1>", x=original_width + 75, y=5)
        self.app.update()
        dragged_width = int(tree.column(first_column, "width"))
        self.assertGreater(dragged_width, original_width + 40)
        tree.event_generate("<Configure>")
        self.app.update_idletasks()
        self.assertEqual(dragged_width, int(tree.column(first_column, "width")))
        self.assertTrue(table._manual_column_widths)

        table.toggle_column_lock()
        with patch.object(tree, "identify_region", return_value="separator"):
            self.assertEqual(
                "break", table._on_separator_press(SimpleNamespace(x=10, y=4))
            )

    def test_manual_column_overflow_shows_bottom_scrollbar_and_reaches_right_edge(self):
        self.app._select_navigation_group("首页")
        self.app.update()
        tree = self.app.home_account_advice_tree
        if bool(getattr(tree, "_mh_table_locked", False)):
            tree._mh_toggle_column_lock()
        columns = tuple(str(column) for column in tree.cget("columns"))
        setattr(tree, "_mh_table_manual_widths", True)
        for column in columns:
            tree.column(column, stretch=False)
        last_column = columns[-1]
        tree.column(
            last_column,
            width=int(tree.column(last_column, "width")) + 900,
            stretch=False,
        )
        tree._mh_update_horizontal_scrollbar()
        self.app.update_idletasks()
        self.app.update()

        scrollbar = tree._mh_horizontal_scrollbar
        self.assertIn(scrollbar.winfo_manager(), {"grid", "pack"})
        first, last = tree.xview()
        self.assertLess(last, 0.9999)
        tree.xview_moveto(1.0)
        self.app.update_idletasks()
        first, last = tree.xview()
        self.assertGreater(first, 0.0)
        self.assertGreaterEqual(last, 0.999)

        tree.xview_moveto(0.0)
        tree._mh_auto_column_width()
        self.app.update_idletasks()
        self.app.update()
        first, last = tree.xview()
        if first > 0.0001 or last < 0.9999:
            self.assertIn(scrollbar.winfo_manager(), {"grid", "pack"})
        else:
            self.assertEqual("", scrollbar.winfo_manager())

    def test_structured_answer_overflow_also_shows_bottom_scrollbar(self):
        self.app._open_ai_chat_window()
        self.app.update()
        table = self.app.ai_chat_answer_table
        tree = table.tree
        table._manual_column_widths = True
        for column in ("section", "item", "content"):
            tree.column(column, stretch=False)
        tree.column(
            "content",
            width=int(tree.column("content", "width")) + 900,
            stretch=False,
        )
        table._update_horizontal_scrollbar()
        self.app.update_idletasks()
        self.app.update()

        self.assertEqual("grid", table._horizontal_scrollbar.winfo_manager())
        first, last = tree.xview()
        self.assertLess(last, 0.9999)
        tree.xview_moveto(1.0)
        self.app.update_idletasks()
        first, last = tree.xview()
        self.assertGreater(first, 0.0)
        self.assertGreaterEqual(last, 0.999)

    def test_every_resizable_table_can_surface_horizontal_overflow_without_callback_errors(self):
        callback_errors = []

        def capture_callback_error(exc_type, value, traceback):
            callback_errors.append((exc_type, value, traceback))

        self.app.report_callback_exception = capture_callback_error
        controlled = []

        def collect(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Treeview) and hasattr(
                    child, "_mh_update_horizontal_scrollbar"
                ):
                    controlled.append(child)
                collect(child)

        collect(self.app)
        self.assertGreaterEqual(len(controlled), 10)
        for tree in controlled:
            columns = tuple(str(column) for column in tree.cget("columns"))
            if not columns:
                continue
            setattr(tree, "_mh_table_manual_widths", True)
            for column in columns:
                tree.column(column, stretch=False)
            target = columns[-1]
            tree.column(
                target,
                width=int(tree.column(target, "width")) + 900,
                stretch=False,
            )
            tree._mh_update_horizontal_scrollbar()
        self.app.update_idletasks()
        self.app.update()

        self.assertFalse(callback_errors)
        overflowed = 0
        for tree in controlled:
            first, last = tree.xview()
            if first > 0.0001 or last < 0.9999:
                overflowed += 1
                self.assertIn(
                    tree._mh_horizontal_scrollbar.winfo_manager(), {"grid", "pack"}
                )
        self.assertGreaterEqual(overflowed, 10)

    def test_single_page_panorama_shows_all_sections_history_and_inline_edit(self):
        _group_id, account_id, first = self._create_panorama_account()
        second = self.app.repository.save_sections_snapshot(
            account_id,
            {"character": {"hp": 5400, "speed": 880}},
            snapshot_note="第二个确认版本",
        )
        self.app._refresh_panorama_versions()
        self.app._select_navigation_group("账号")
        self.app.update()
        self.assertEqual(1, len(self.app.panorama_account_card_buttons))
        self.assertIn("综合评分", self.app.panorama_score_var.get())
        self.assertIn("总体", self.app.panorama_completeness_var.get())
        self.assertEqual(
            {
                "basic", "character", "equipment", "pets", "resources", "investment",
                "artifacts", "changes", "ai", "combat_assets", "loadouts",
                "shared_assets", "linked_materials",
            },
            set(self.app.panorama_section_vars),
        )
        values = tuple(self.app.panorama_version_combo.cget("values"))
        self.assertEqual(1, len(values))
        self.assertNotIn("snapshot_id", " ".join(values))
        self.app.panorama_version_var.set(values[0])
        self.app._refresh_panorama_content()
        deadline = time.monotonic() + 2.0
        while "气血 5400" not in self.app.panorama_section_vars["character"].get() and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.02)
        self.assertIn("气血 5400", self.app.panorama_section_vars["character"].get())
        self.app._toggle_panorama_editor()
        self.app.panorama_character_edit_vars["hp"].set("5600")
        with patch("mh_growth_assistant.app.messagebox.showinfo"):
            self.app._save_panorama_character()
        self.assertEqual(3, len(self.app.repository.list_snapshots(account_id)))
        self.assertEqual(5600, self.app.repository.get_latest_snapshot(account_id)["character"]["hp"])
        self.assertEqual(
            5000,
            self.app.repository.get_snapshot(account_id, first["snapshot_id"])["character"]["hp"],
        )
        self.assertEqual(5400, self.app.repository.get_snapshot(account_id, second["snapshot_id"])["character"]["hp"])

    def test_six_accounts_are_all_visible_and_missing_data_is_not_treated_as_missing_account(self):
        group_id = self.app.repository.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        names = (
            "执念莫有情", "龙V傲云0003", "飞梦e", "海城苏娜美", "曼歌引情ε", "S礼VII佳人",
        )
        for slot, name in enumerate(names, start=1):
            account_type = "辅助账号" if slot == 5 else "参战账号"
            account_id = self.app.repository.upsert_account(
                group_id,
                slot,
                {
                    "character_name": name,
                    "sect": "普陀山" if slot not in (2, 3) else "天宫",
                    "role_position": "摆摊" if slot == 5 else "参战",
                    "account_type": account_type,
                    "status": "ACTIVE",
                },
            )
            self.app.repository.save_sections_snapshot(
                account_id,
                {"character": {"level": 120 if slot == 5 else 109}},
                snapshot_note="账号存在但部分资料缺失",
            )
        self.app._refresh_groups(select_id=group_id)
        self.app._refresh_panorama_versions()
        self.app._refresh_home()
        self._wait_for(lambda: bool(self.app.home_growth_payload))

        self.assertEqual(6, len(self.app.panorama_account_card_buttons))
        self.assertEqual(6, len(self.app.home_account_buttons))
        self.assertIn("威海卫109五开", self.app.panorama_group_var.get())
        self.assertIn("5号 曼歌引情ε（辅助/摆摊账号（不参战））", self.app.panorama_roster_var.get())
        self.assertIn("6号 S礼VII佳人", self.app.panorama_roster_var.get())
        self.assertIn("账号类型：", self.app.panorama_section_vars["basic"].get())
        self.assertIn("资料缺失提醒", self.app.home_pending_var.get())
        self.assertNotIn("创建账号", self.app.home_pending_var.get())
        self.assertFalse(hasattr(self.app, "home_tasks_text"))
        self.assertEqual(5, len(self.app.home_growth_payload["combat_account_ids"]))
        self.assertEqual(1, len(self.app.home_growth_payload["auxiliary_account_ids"]))
        self.assertNotIn("5号账号资料缺失", self.app.home_pending_var.get())

    def test_account_investment_panel_shows_all_sections_and_uses_one_scroll_area(self):
        self.app.geometry("1280x900+10+10")
        group_id = self.app.repository.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        names = (
            "执念莫有情", "龙V傲云0003", "飞梦e", "海城苏娜美", "曼歌引情ε", "S礼VII佳人",
        )
        for slot, name in enumerate(names, start=1):
            account_id = self.app.repository.upsert_account(
                group_id,
                slot,
                {
                    "character_name": name,
                    "sect": "普陀山" if slot not in (2, 3) else "天宫",
                    "role_position": "摆摊变现" if slot == 5 else "主力参战",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                    "status": "ACTIVE",
                },
            )
            self.app.repository.save_sections_snapshot(
                account_id,
                {
                    "character": {"level": 120 if slot == 5 else 109, "hp": 4000 + slot},
                    "equipment": [{"slot": "武器", "item_name": f"{slot}号武器"}],
                    "resources": {"game_coin_wan": 100 * slot},
                },
                snapshot_note="账号卡片布局测试",
            )
        self.app._refresh_groups(select_id=group_id)
        self.app._select_navigation_group("账号")
        self.app._refresh_panorama_versions()
        self.app.update_idletasks()
        self.app.update()
        self._wait_for(
            lambda: "账号评分：" in self.app.panorama_header_vars["score"].get()
        )

        self.assertEqual(1280, self.app.winfo_width())
        self.assertEqual(900, self.app.winfo_height())
        self.assertEqual(6, len(self.app.panorama_account_card_buttons))
        positions = {
            (int(button.grid_info()["row"]), int(button.grid_info()["column"]))
            for button in self.app.panorama_account_card_buttons.values()
        }
        self.assertEqual(
            {(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)}, positions
        )
        fifth = next(
            button for button in self.app.panorama_account_card_buttons.values()
            if "5号" in button.cget("text")
        )
        sixth = next(
            button for button in self.app.panorama_account_card_buttons.values()
            if "6号" in button.cget("text")
        )
        self.assertIn("辅助/摆摊账号", fifth.cget("text"))
        self.assertIn("参战账号", sixth.cget("text"))
        self.assertIn("短板：", fifth.cget("text"))
        self.assertEqual("编辑当前账号", self.app.panorama_edit_button.cget("text"))
        self.assertIn("账号评分：", self.app.panorama_header_vars["score"].get())
        self.assertIn("最大问题：", self.app.panorama_header_vars["problem"].get())
        self.assertIn("下一步：", self.app.panorama_header_vars["next"].get())
        self.assertIn("气血", self.app.panorama_character_quick_var.get())
        self.assertIn("已记录", self.app.panorama_equipment_quick_var.get())
        self.assertIn("主宠", self.app.panorama_pet_quick_var.get())
        self.assertLess(
            self.app.panorama_group_overview_frame.winfo_rooty(),
            self.app.panorama_health_frame.winfo_rooty(),
        )
        self.assertLess(
            self.app.panorama_health_frame.winfo_rooty(),
            self.app.panorama_ai_frame.winfo_rooty(),
        )
        self.assertLess(
            self.app.panorama_ai_frame.winfo_rooty(),
            self.app.panorama_section_frames["character"].winfo_rooty(),
        )
        self.assertLess(
            self.app.panorama_section_frames["pets"].winfo_rooty(),
            self.app.panorama_core_frame.winfo_rooty(),
        )
        self.app.panorama_canvas.yview_moveto(0.28)
        self.app.update_idletasks()
        self.app.update()
        self.assertLessEqual(
            self.app.panorama_ai_frame.winfo_rooty()
            + self.app.panorama_ai_frame.winfo_height(),
            self.app.winfo_rooty() + self.app.winfo_height(),
        )
        expected_sections = {
            "basic", "character", "equipment", "pets", "pet_equipment",
            "cultivation", "resources", "artifacts", "investment", "changes", "ai",
            "combat_assets", "loadouts", "shared_assets", "linked_materials",
        }
        self.assertEqual(expected_sections, set(self.app.panorama_section_frames))
        self.assertTrue(all(self.app.panorama_section_expanded.values()))
        self.assertFalse(self.app.panorama_section_buttons)
        self.assertTrue(
            all(
                body.winfo_manager() == "pack" and body.winfo_viewable()
                for body in self.app.panorama_section_bodies.values()
            )
        )

        # 兼容旧内部调用，但页面不再允许任何模块被隐藏。
        self.app._toggle_panorama_section("character", False)
        self.app.update_idletasks()
        self.assertTrue(self.app.panorama_section_expanded["character"])
        self.assertEqual("pack", self.app.panorama_section_bodies["character"].winfo_manager())

        self.assertEqual(
            {"人物", "装备", "宝宝", "修炼", "资源"},
            set(self.app.panorama_health_cards),
        )
        self.assertIn("%", self.app.panorama_health_cards["人物"]["variable"].get())
        self.assertLess(
            self.app.panorama_ai_frame.winfo_rooty(),
            self.app.panorama_section_frames["character"].winfo_rooty(),
        )
        self.assertLess(
            self.app.panorama_section_frames["character"].winfo_rooty(),
            self.app.panorama_section_frames["equipment"].winfo_rooty(),
        )
        self.assertLess(
            self.app.panorama_section_frames["equipment"].winfo_rooty(),
            self.app.panorama_section_frames["pets"].winfo_rooty(),
        )

        # 六个账号无需离开当前页面即可切换，切换后模块仍保持全部展开。
        sixth_account_id = next(
            account_id
            for account_id, button in self.app.panorama_account_card_buttons.items()
            if "6号" in button.cget("text")
        )
        self.app.panorama_account_card_buttons[sixth_account_id].invoke()
        self.app.update_idletasks()
        self.assertEqual(sixth_account_id, self.app.current_account_id)
        self.assertTrue(all(self.app.panorama_section_expanded.values()))

        self.app.panorama_canvas.yview_moveto(0)
        before = self.app.panorama_canvas.yview()[0]
        result = self.app._on_panorama_mousewheel(SimpleNamespace(delta=-120))
        after = self.app.panorama_canvas.yview()[0]
        self.assertEqual("break", result)
        self.assertGreater(after, before)

    def test_batch_import_large_list_scroll_and_fixed_buttons_are_clickable(self):
        self.app._select_navigation_group("资料")
        self.app._navigate_to_page(self.app.personal_tab)
        self.app.personal_inner_notebook.select(1)
        self.app.batch_selected_files = [
            Path(f"C:/模拟资料/账号资料_{index:03d}.docx") for index in range(250)
        ]
        self.app._refresh_batch_file_list()
        self.app.update_idletasks()
        self.app.update()

        self.assertEqual(250, len(self.app.batch_file_tree.get_children()))
        self.assertEqual("已选择：250个文件", self.app.batch_selected_count_var.get())
        self.assertTrue(self.app.batch_content_canvas.cget("yscrollcommand"))
        self.assertEqual(1, self.app.batch_start_parse_button.winfo_viewable())
        self.assertEqual(1, self.app.batch_confirm_snapshot_button.winfo_viewable())
        self.assertNotEqual("disabled", str(self.app.batch_start_parse_button.cget("state")))
        self.assertEqual("disabled", str(self.app.batch_account_preview_button.cget("state")))
        self.assertEqual("disabled", str(self.app.batch_confirm_snapshot_button.cget("state")))

        calls = {"parse": 0}
        self.app._create_batch_preview = lambda: calls.__setitem__("parse", calls["parse"] + 1)
        self.app.batch_start_parse_button.invoke()
        self.assertEqual({"parse": 1}, calls)

    def test_realtime_update_confirm_is_disabled_until_preview(self):
        self.app._select_navigation_group("账号")
        self.app._navigate_to_page(self.app.realtime_update_ui.tab)
        self.app.update()
        self.assertEqual("disabled", str(self.app.realtime_update_ui.confirm_button.cget("state")))
        self.assertEqual(1, self.app.realtime_update_ui.raw_text.winfo_viewable())

    def test_first_batch_import_mode_does_not_require_precreated_group(self):
        self.assertIsNone(self.app.current_group_id)
        self.assertEqual("首次账号导入", self.app.batch_import_mode_var.get())
        self.app.batch_selected_files = [Path("C:/模拟资料/五开总览.txt")]
        captured = {}

        def fake_preview(paths, group_id, **kwargs):
            captured.update({"paths": paths, "group_id": group_id, **kwargs})
            return SimpleNamespace(
                batch_id=7,
                selected_files=1,
                parsed_files=1,
                failed_files=0,
                segments=5,
                pending_segments=0,
                unresolved_conflicts=0,
            )

        self.app.batch_import_service.create_preview = fake_preview
        self.app._refresh_batch_preview = lambda: None
        self.app._success = lambda _message: None
        self.app._create_batch_preview()
        self.assertIsNone(captured["group_id"])
        self.assertEqual("FIRST_IMPORT", captured["import_mode"])
        self.assertEqual(7, self.app.current_batch_id)

    def test_first_import_entry_and_chat_style_ai_entry_are_obvious(self):
        self.app._select_navigation_group("资料")
        self.assertEqual(1, self.app.data_hub_tab.winfo_viewable())
        self.app._open_first_account_import()
        self.app.update()
        self.assertEqual("首次账号导入", self.app.batch_import_mode_var.get())
        self.assertEqual(1, self.app.batch_select_files_button.winfo_viewable())

        self.app._select_navigation_group("AI助手")
        self.app.ai_hub_input.delete("1.0", "end")
        self.app.ai_hub_input.insert("1.0", "优先用自产资源提升五开")
        self.app._open_ai_chat_goal()
        self.app.update()
        self.app._send_ai_chat()
        self._wait_for(lambda: not self.app._ai_chat_busy)
        transcript = self.app.ai_chat_transcript.get("1.0", "end-1c")
        self.assertIn("优先用自产资源提升五开", transcript)
        self.assertIn("当前资料不足，无法确定", transcript)
        self.assertEqual(
            self.app.overview_tab,
            self.app.notebook.nametowidget(self.app.notebook.select()),
        )

    def test_five_account_preview_requires_each_account_confirmation(self):
        source = self.root / "五开完整资料.txt"
        source.write_text(
            "五开组合名称：预览测试五开\n服务器：威海卫\n"
            + "\n\n".join(
                f"账号{slot}\n角色名称：预览角色{slot}\n五开位置：{slot}号\n"
                f"等级：109\n门派：{'无底洞' if slot < 5 else '女儿村'}\n"
                f"气血：{5000 + slot}\n装备：{slot}号鞋子\n宝宝名称：宝宝{slot}"
                for slot in range(1, 6)
            ),
            encoding="utf-8",
        )
        self.app.batch_selected_files = [source]
        self.app._success = lambda _message: None
        self.app._create_batch_preview()
        self.assertEqual("normal", str(self.app.batch_account_preview_button.cget("state")))
        self.assertEqual("normal", str(self.app.batch_confirm_snapshot_button.cget("state")))

        self.app._open_batch_account_preview()
        self.app.batch_account_preview_window.geometry("1020x680+20+20")
        self.app.update()
        rows = self.app.batch_account_preview_tree.get_children()
        self.assertEqual(5, len(rows))
        for button in (
            self.app.batch_account_confirm_button,
            self.app.batch_account_reassign_button,
            self.app.batch_account_skip_button,
            self.app.batch_account_next_button,
        ):
            self.assertEqual(1, button.winfo_viewable())
            self.assertNotEqual("disabled", str(button.cget("state")))
        self.app.batch_account_confirm_button.invoke()
        self.assertEqual(
            "已确认",
            self.app.batch_account_preview_tree.item(rows[0], "values")[-1],
        )
        for row in self.app.batch_import_service.get_account_preview(
            self.app.current_batch_id
        )["accounts"]:
            self.app.batch_import_service.confirm_preview_account(
                self.app.current_batch_id, row["account_key"]
            )
        self.app._refresh_batch_preview()
        self.assertEqual("normal", str(self.app.batch_confirm_snapshot_button.cget("state")))
        with patch(
            "mh_growth_assistant.app.messagebox.askyesno",
            side_effect=(True, False),
        ):
            self.app._confirm_batch_import()
        groups = self.app.repository.list_groups()
        self.assertEqual(1, len(groups))
        accounts = self.app.repository.list_accounts(groups[0]["group_id"])
        self.assertEqual(5, len(accounts))
        self.assertTrue(
            all(
                self.app.repository.get_latest_snapshot(row["account_id"]) is not None
                for row in accounts
            )
        )

    def test_final_confirmation_page_shows_six_accounts_prices_and_ai_without_writing(self):
        source = self.root / "威海卫最终确认.md"
        blocks = ["# 威海卫109五开\n\n> 区服：山东五区·威海卫\n"]
        for slot in range(1, 7):
            role = "·摆摊专用·不参战" if slot == 5 else ""
            blocks.append(
                f"## 号{slot}·确认角色{slot}（109PT{role}）\n"
                "等级：109\n门派：普陀山\n### 装备\n"
                "| 部位 | 属性 |\n|---|---|\n| 鞋子 | 速度40 |\n"
                "### 宝宝\n鬼将115级·连击\n"
            )
        blocks.append(
            "# B. 物价表（2026-08-09）\n| 物品 | 价格 |\n|---|---|\n| 试剑石 | 80W |\n"
        )
        source.write_text("\n".join(blocks), encoding="utf-8")
        ai_files = []
        for index in range(1, 4):
            path = self.root / f"DeepSeek历史方案{index}.txt"
            path.write_text(
                "分析方案。装备建议、宝宝建议、五开规划、投资建议。",
                encoding="utf-8",
            )
            ai_files.append(path)
        self.app.batch_selected_files = [source, *ai_files]
        self.app._success = lambda _message: None
        self.app._create_batch_preview()

        before_groups = len(self.app.repository.list_groups())
        before_prices = len(self.app.analysis_repository.list_price_records())
        self.app._open_final_import_confirmation()
        self.app.batch_final_confirmation_window.geometry("1100x720+20+20")
        self.app.update()

        self.assertEqual(6, len(self.app.final_account_tree.get_children()))
        self.assertEqual(1, len(self.app.final_price_tree.get_children()))
        self.assertEqual(3, len(self.app.final_ai_tree.get_children()))
        self.assertIn("5号确认角色5", self.app.final_account_structure_var.get())
        self.assertIn("辅助账号", self.app.final_account_structure_var.get())
        self.assertIn("price_records", self.app.final_price_summary_var.get())
        self.assertIn("reference_only=true", self.app.final_ai_summary_var.get())
        self.assertIn("6个账号", self.app.final_write_plan_var.get())
        self.assertEqual("disabled", str(self.app.final_confirm_write_button.cget("state")))
        self.assertIn("尚未逐个确认", self.app.final_confirmation_gate_var.get())
        self.assertIn("确认6个账号结构", self.app.final_confirm_accounts_button.cget("text"))
        self.assertEqual(1, self.app.final_confirmation_actions.winfo_viewable())
        button_y_before = self.app.final_confirm_write_button.winfo_rooty()
        canvas_height = self.app.final_confirmation_canvas.winfo_height()
        scroll_height = int(
            float(self.app.final_confirmation_canvas.cget("scrollregion").split()[3])
        )
        self.assertGreater(scroll_height, canvas_height)
        self.app.final_confirmation_canvas.yview_moveto(1.0)
        self.app.update()
        self.assertEqual(1, self.app.final_confirmation_actions.winfo_viewable())
        self.assertEqual(
            button_y_before, self.app.final_confirm_write_button.winfo_rooty()
        )
        self.assertEqual(before_groups, len(self.app.repository.list_groups()))
        self.assertEqual(before_prices, len(self.app.analysis_repository.list_price_records()))

    def test_settings_backup_keeps_all_database_files(self):
        self.app._success = lambda _message: None
        self.app._backup_databases()
        backup_root = self.root / "backups"
        backups = [path for path in backup_root.glob("*/*") if path.is_file()]
        self.assertEqual(5, len(backups))


if __name__ == "__main__":
    unittest.main()
