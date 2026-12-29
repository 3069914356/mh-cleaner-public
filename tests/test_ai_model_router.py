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

from mh_growth_assistant.ai_provider import AIProviderManager, DEEPSEEK_PROFILE_TEMPLATE
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.model_router import AIModelRouter


class _ModelsEndpoint:
    @staticmethod
    def list():
        return SimpleNamespace(
            data=[
                SimpleNamespace(id="deepseek-chat", owned_by="deepseek", created=1),
                SimpleNamespace(id="deepseek-v4-pro", owned_by="deepseek", created=2),
            ]
        )


class _ListClient:
    def __init__(self):
        self.models = _ModelsEndpoint()


class AIModelRouterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repository = AnalysisRepository(Path(self.temp.name) / "analysis.sqlite3")
        self.saved = self.repository.save_model_profile(
            {**DEEPSEEK_PROFILE_TEMPLATE, "is_default": True},
            api_key="sk-test-only",
        )
        self.repository.save_available_models(
            self.saved["model_profile_id"],
            [
                {"model_id": "deepseek-v4-flash", "model_name": "DeepSeek V4 Flash"},
                {"model_id": "deepseek-v4-pro", "model_name": "DeepSeek V4 PRO"},
            ],
        )
        self.profile = self.repository.get_model_profile()
        self.router = AIModelRouter()

    def tearDown(self):
        self.temp.cleanup()

    def _select(self, question: str, primary: str, *, planner=False, preference="AUTO"):
        return self.router.select(
            question=question,
            route={"primary_type": primary, "planner_required": planner},
            available_models=self.repository.list_available_models(),
            default_profile=self.profile,
            preference=preference,
        )

    def test_simple_query_avoids_v4_pro(self):
        selected = self._select("查询高级必杀资料", "KNOWLEDGE")
        self.assertEqual("SIMPLE", selected.complexity)
        self.assertEqual("deepseek-v4-flash", selected.model_id)

    def test_team_investment_uses_reasoning_model(self):
        selected = self._select("分析五开整体投资方向", "TEAM_ANALYSIS", planner=True)
        self.assertEqual("COMPLEX", selected.complexity)
        self.assertEqual("deepseek-v4-pro", selected.model_id)

    def test_manual_model_overrides_automatic_routing(self):
        profile_id = self.saved["model_profile_id"]
        selected = self._select(
            "查询简单资料",
            "KNOWLEDGE",
            preference=f"{profile_id}:deepseek-v4-pro",
        )
        self.assertEqual("MANUAL", selected.selection_mode)
        self.assertEqual("deepseek-v4-pro", selected.model_id)

    def test_repository_persists_mode_and_usage_without_api_key(self):
        profile_id = self.saved["model_profile_id"]
        setting = self.repository.save_model_routing_settings(
            selection_mode="MANUAL",
            manual_model_profile_id=profile_id,
            manual_model_id="deepseek-v4-flash",
        )
        self.assertEqual("MANUAL", setting["selection_mode"])
        self.repository.record_model_usage(
            {
                "conversation_id": "conversation-test",
                "group_id": 1,
                "task_type": "KNOWLEDGE",
                "complexity": "SIMPLE",
                "model_profile_id": profile_id,
                "model_id": "deepseek-v4-flash",
                "selection_mode": "AUTO",
                "usage": {
                    "prompt_tokens": 50,
                    "completion_tokens": 20,
                    "total_tokens": 70,
                },
                "latency_ms": 120,
            }
        )
        stats = self.repository.model_usage_statistics()
        self.assertEqual(1, stats["call_count"])
        self.assertEqual(70, stats["total_tokens"])
        self.assertEqual(1, stats["simple_calls"])
        self.assertNotIn(b"sk-test-only", self.repository.database_path.read_bytes())

    def test_provider_credential_is_shared_and_identity_is_upserted(self):
        original = self.repository.get_model_profile()
        flash = self.repository.save_model_profile(
            {
                **DEEPSEEK_PROFILE_TEMPLATE,
                "profile_name": "DeepSeek V4 Flash",
                "model_name": "deepseek-v4-flash",
                "reasoning_effort": "low",
                "thinking_mode": "disabled",
                "is_default": False,
            },
            api_key="",
        )
        flash_profile = self.repository.get_model_profile(flash["model_profile_id"])
        self.assertEqual(original["credential_id"], flash_profile["credential_id"])
        self.assertEqual(
            "sk-test-only",
            self.repository.get_model_api_key(flash_profile["current_version_id"]),
        )
        repeated = self.repository.save_model_profile(
            {
                **DEEPSEEK_PROFILE_TEMPLATE,
                "profile_name": "DeepSeek V4 Flash",
                "model_name": "deepseek-v4-flash",
                "reasoning_effort": "low",
                "thinking_mode": "disabled",
                "is_default": False,
            },
            api_key="",
        )
        self.assertEqual(flash["model_profile_id"], repeated["model_profile_id"])
        self.assertEqual(2, repeated["version_no"])
        self.assertEqual(1, len(self.repository.list_provider_credentials()))

    def test_displayed_pro_profile_keeps_actual_pro_model_id(self):
        profile = self.repository.get_model_profile()
        self.assertEqual("DeepSeek V4 PRO", profile["profile_name"])
        self.assertEqual("deepseek-v4-pro", profile["model_id"])
        self.assertEqual(profile["model_id"], profile["model_name"])

    def test_provider_reads_real_api_shape_without_hardcoded_names(self):
        manager = AIProviderManager(openai_factory=lambda **_kwargs: _ListClient())
        models = manager.list_models(dict(DEEPSEEK_PROFILE_TEMPLATE), "sk-test")
        self.assertEqual(
            ["deepseek-chat", "deepseek-v4-pro"],
            [item["model_id"] for item in models],
        )


if __name__ == "__main__":
    unittest.main()
