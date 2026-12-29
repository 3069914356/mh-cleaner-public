from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mh_growth_assistant.ai_provider import AIProviderManager, AnthropicProvider, GeminiProvider
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.installation import ensure_installed_layout
from mh_growth_assistant.model_router import AIModelRouter
from mh_growth_assistant.provider_catalog import provider_definition


class WindowsInstallLayoutTests(unittest.TestCase):
    def test_first_run_seeds_missing_database_and_upgrade_preserves_user_copy(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            seed = root / "program" / "seed_data" / "production"
            seed.mkdir(parents=True)
            file_name = DATABASE_FILENAMES["accounts"]
            with closing(sqlite3.connect(seed / file_name)) as connection:
                connection.execute("CREATE TABLE marker(value TEXT)")
                connection.execute("INSERT INTO marker VALUES ('seed')")
                connection.commit()
            reference = seed / "reference_libraries" / "expert_case_library.json"
            reference.parent.mkdir(parents=True)
            reference.write_text('{"library_name":"Expert_Case_Library"}', encoding="utf-8")
            data_root = root / "profile" / "data"
            with (
                patch("mh_growth_assistant.installation.is_frozen_app", return_value=True),
                patch("mh_growth_assistant.installation.user_app_root", return_value=root / "profile"),
                patch("mh_growth_assistant.installation.bundled_seed_root", return_value=seed),
            ):
                first = ensure_installed_layout(data_root)
                self.assertIn(file_name, first["seeded"])
                self.assertIn(
                    "reference_libraries/expert_case_library.json", first["seeded"]
                )
                self.assertTrue(
                    (data_root / "production" / "reference_libraries" / reference.name).is_file()
                )
                target = data_root / "production" / file_name
                with closing(sqlite3.connect(target)) as connection:
                    connection.execute("UPDATE marker SET value='user-updated'")
                    connection.commit()
                second = ensure_installed_layout(data_root)
                self.assertIn(file_name, second["preserved"])
                with closing(sqlite3.connect(target)) as connection:
                    self.assertEqual("user-updated", connection.execute("SELECT value FROM marker").fetchone()[0])


class ProviderCenterV2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "analysis.sqlite3"
        self.repository = AnalysisRepository(self.database)

    def tearDown(self):
        self.temp.cleanup()

    def test_provider_identity_auth_and_usage_provider_are_persisted_without_plaintext_key(self):
        payload = {
            "profile_name": "OpenAI GPT test",
            "provider_key": "openai",
            "provider_name": "OpenAI",
            "provider_kind": "OPENAI_COMPATIBLE",
            "auth_scheme": "BEARER",
            "api_base_url": "https://api.openai.com/v1",
            "model_name": "gpt-test",
            "is_default": True,
        }
        saved = self.repository.save_model_profile(payload, api_key="sk-secret-test")
        profile = self.repository.get_model_profile(saved["model_profile_id"])
        self.assertEqual("OPENAI_COMPATIBLE", profile["provider_kind"])
        self.assertEqual("BEARER", profile["auth_scheme"])
        raw = self.database.read_bytes()
        self.assertNotIn(b"sk-secret-test", raw)
        self.repository.record_model_usage({
            "task_type": "KNOWLEDGE_QUERY", "complexity": "SIMPLE",
            "model_profile_id": saved["model_profile_id"], "model_id": "gpt-test",
            "requested_provider": "OpenAI", "actual_provider": "OpenAI",
            "requested_model_id": "gpt-test", "actual_model_id": "gpt-test-2026",
            "selection_mode": "AUTO", "success": True,
        })
        usage = self.repository.list_model_usage(1)[0]
        self.assertEqual("OpenAI", usage["requested_provider"])
        self.assertEqual("OpenAI", usage["actual_provider"])

    def test_native_provider_selection(self):
        manager = AIProviderManager()
        self.assertIsInstance(
            manager.provider_for({"provider_kind": "ANTHROPIC_NATIVE", "provider_name": "Claude"}),
            AnthropicProvider,
        )
        self.assertIsInstance(
            manager.provider_for({"provider_kind": "GEMINI_NATIVE", "provider_name": "Gemini"}),
            GeminiProvider,
        )
        self.assertEqual("X_API_KEY", provider_definition("claude").auth_scheme)
        self.assertEqual("QUERY_API_KEY", provider_definition("gemini").auth_scheme)

    def test_manual_capability_tiers_and_provider_neutral_auto_routing(self):
        router = AIModelRouter()
        models = [
            {"model_profile_id": 1, "model_id": "fast-a", "model_name": "fast-a", "model_type": "FAST", "capability_tags": ["chat", "fast"], "is_available": True},
            {"model_profile_id": 2, "model_id": "reason-b", "model_name": "reason-b", "model_type": "REASONING", "capability_tags": ["chat", "reasoning"], "is_available": True},
        ]
        default = {"model_profile_id": 1, "model_name": "fast-a", "profile_name": "fast-a"}
        fast = router.select(question="查技能", route={"primary_type": "KNOWLEDGE"}, available_models=models, default_profile=default, preference="TIER:FAST")
        reasoning = router.select(question="五开投资", route={"primary_type": "TEAM_ANALYSIS", "planner_required": True}, available_models=models, default_profile=default, preference="TIER:REASONING")
        auto = router.select(question="五开投资", route={"primary_type": "TEAM_ANALYSIS", "planner_required": True}, available_models=models, default_profile=default)
        self.assertEqual("fast-a", fast.model_id)
        self.assertEqual("reason-b", reasoning.model_id)
        self.assertEqual("reason-b", auto.model_id)


if __name__ == "__main__":
    unittest.main()
