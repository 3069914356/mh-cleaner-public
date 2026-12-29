from __future__ import annotations

import sys
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import ttk
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.model_router import AIModelRouter, infer_model_metadata
from mh_growth_assistant.third_stage_ui import ThirdStageUI


class ModelManagementCenterV2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repository = AnalysisRepository(Path(self.temp.name) / "analysis.sqlite3")
        self.root = tk.Tk()
        self.root.withdraw()

    def tearDown(self):
        self.root.destroy()
        self.temp.cleanup()

    @staticmethod
    def _catalog_row(model_id: str) -> dict:
        return {
            **infer_model_metadata(model_id),
            "provider_key": "deepseek",
            "provider_name": "DeepSeek",
            "provider_kind": "OPENAI_COMPATIBLE",
            "auth_scheme": "BEARER",
            "api_base_url": "https://api.deepseek.com",
            "pending_discovery": True,
        }

    def _ui_stub(self) -> ThirdStageUI:
        ui = object.__new__(ThirdStageUI)
        ui.analysis_repository = self.repository
        keys = (
            "profile_name", "provider_key", "provider_name", "provider_kind",
            "auth_scheme", "api_base_url", "api_key", "model_name",
            "model_release", "temperature", "max_output_tokens",
            "timeout_seconds", "retry_count", "reasoning_effort",
            "thinking_mode", "compatibility_mode",
        )
        ui.model_vars = {key: tk.StringVar(self.root) for key in keys}
        for key, value in {
            "provider_key": "deepseek",
            "provider_name": "DeepSeek",
            "provider_kind": "OPENAI_COMPATIBLE",
            "auth_scheme": "BEARER",
            "api_base_url": "https://api.deepseek.com",
            "compatibility_mode": "自动兼容",
            "api_key": "sk-ui-v2-test",
        }.items():
            ui.model_vars[key].set(value)
        ui.model_default_var = tk.BooleanVar(self.root, value=False)
        ui.model_template_var = tk.StringVar(self.root)
        ui.model_selected_summary_var = tk.StringVar(self.root)
        ui.model_catalog_hint_var = tk.StringVar(self.root)
        ui.model_catalog_tree = ttk.Treeview(self.root)
        ui.model_catalog_rows = {}
        ui.model_rows = {}
        ui.selected_model_catalog_row = None
        ui.pending_model_catalog_rows = []
        ui.editing_model_profile_id = None
        ui._status = lambda _message: None
        ui._refresh_models = lambda select_id=None: None
        return ui

    def test_single_click_auto_fills_pro_name_capabilities_and_parameters(self):
        ui = self._ui_stub()
        row = self._catalog_row("deepseek-v4-pro")
        ui.model_catalog_rows["P1"] = row
        ui.model_catalog_tree.insert("", "end", iid="P1", text="PRO")
        ui.model_catalog_tree.selection_set("P1")

        ui._on_model_catalog_select()

        self.assertEqual("deepseek-v4-pro", ui.model_vars["model_name"].get())
        self.assertEqual("DeepSeek V4 PRO", ui.model_vars["profile_name"].get())
        self.assertEqual("high", ui.model_vars["reasoning_effort"].get())
        self.assertEqual("enabled", ui.model_vars["thinking_mode"].get())
        self.assertEqual("4000", ui.model_vars["max_output_tokens"].get())
        self.assertIn("reasoning", ui.model_selected_summary_var.get())
        self.assertIn("默认参数已填写", ui.model_selected_summary_var.get())

    def test_api_key_selection_save_and_auto_route_flash_pro(self):
        ui = self._ui_stub()
        flash = self._catalog_row("deepseek-v4-flash")
        pro = self._catalog_row("deepseek-v4-pro")
        ui.pending_model_catalog_rows = [flash, pro]
        ui.model_catalog_rows["P1"] = pro
        ui.model_catalog_tree.insert("", "end", iid="P1", text="PRO")
        ui.model_catalog_tree.selection_set("P1")
        ui._on_model_catalog_select()

        ui._save_model()

        profiles = self.repository.list_model_profiles()
        self.assertEqual(1, len(profiles))
        self.assertEqual("deepseek-v4-pro", profiles[0]["model_name"])
        self.assertTrue(profiles[0]["is_default"])
        self.assertEqual(2, len(self.repository.list_available_models()))
        self.assertNotIn(b"sk-ui-v2-test", self.repository.database_path.read_bytes())

        router = AIModelRouter()
        models = self.repository.list_available_models()
        simple = router.select(
            question="查询高级必杀",
            route={"primary_type": "KNOWLEDGE_QUERY"},
            available_models=models,
            default_profile=profiles[0],
        )
        complex_result = router.select(
            question="分析五开投资路线",
            route={"primary_type": "TEAM_ANALYSIS", "planner_required": True},
            available_models=models,
            default_profile=profiles[0],
        )
        self.assertEqual("deepseek-v4-flash", simple.model_id)
        self.assertEqual("deepseek-v4-pro", complex_result.model_id)

    def test_flash_selection_uses_fast_defaults_without_manual_capability_input(self):
        values = ThirdStageUI._catalog_model_form_values(
            self._catalog_row("deepseek-v4-flash")
        )
        self.assertEqual("DeepSeek V4 Flash", values["profile_name"])
        self.assertEqual("low", values["reasoning_effort"])
        self.assertEqual("disabled", values["thinking_mode"])


if __name__ == "__main__":
    unittest.main()
