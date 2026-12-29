from __future__ import annotations

import tempfile
import unittest
import sys
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.ai_provider import (
    AIProviderManager,
    COMPATIBILITY_MODE_DEEPSEEK,
    COMPATIBILITY_MODE_OPENAI,
    DEEPSEEK_PROFILE_TEMPLATE,
    ModelCallError,
    ModelContentUnavailableError,
)
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.repository import ValidationError


class _FakeCompletions:
    def __init__(self, recorder: dict):
        self.recorder = recorder

    def create(self, **kwargs):
        self.recorder["request"] = kwargs
        return SimpleNamespace(
            model=kwargs["model"],
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="连接成功"),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=5,
                completion_tokens=2,
                total_tokens=7,
            ),
        )


class _FakeOpenAIClient:
    def __init__(self, recorder: dict):
        self.chat = SimpleNamespace(completions=_FakeCompletions(recorder))


class _FakeStreamCompletions:
    def __init__(self, recorder: dict, chunks: list[SimpleNamespace]):
        self.recorder = recorder
        self.chunks = chunks

    def create(self, **kwargs):
        self.recorder["request"] = kwargs
        return iter(self.chunks)


class _FakeStreamOpenAIClient:
    def __init__(self, recorder: dict, chunks: list[SimpleNamespace]):
        self.chat = SimpleNamespace(
            completions=_FakeStreamCompletions(recorder, chunks)
        )


class ModelProviderTests(unittest.TestCase):
    def setUp(self):
        self.recorder: dict = {}

        def factory(**kwargs):
            self.recorder["client"] = kwargs
            return _FakeOpenAIClient(self.recorder)

        self.manager = AIProviderManager(openai_factory=factory)

    def test_deepseek_template_uses_official_openai_sdk_shape(self):
        profile = dict(DEEPSEEK_PROFILE_TEMPLATE)
        result = self.manager.test_connection(profile, "sk-deepseek-secret")
        self.assertTrue(result["ok"])
        self.assertEqual("https://api.deepseek.com", self.recorder["client"]["base_url"])
        request = self.recorder["request"]
        self.assertEqual("deepseek-v4-pro", request["model"])
        self.assertEqual("high", request["reasoning_effort"])
        self.assertEqual({"thinking": {"type": "enabled"}}, request["extra_body"])
        self.assertNotIn("temperature", request)
        self.assertEqual(128, request["max_tokens"])
        self.assertEqual(["system", "user"], [item["role"] for item in request["messages"]])

    def test_deepseek_auto_mode_converts_developer_and_preserves_content(self):
        profile = dict(DEEPSEEK_PROFILE_TEMPLATE)
        messages = [
            {"role": "developer", "content": "必须读取账号事实"},
            {"role": "system", "content": "遵守真实性规则"},
            {"role": "user", "content": "分析我的五开"},
            {"role": "assistant", "content": "准备读取资料"},
        ]
        original = [dict(item) for item in messages]
        result = self.manager.chat(profile, "sk-deepseek-secret", messages)
        self.assertEqual("连接成功", result["content"])
        request_messages = self.recorder["request"]["messages"]
        self.assertEqual(
            ["system", "system", "user", "assistant"],
            [item["role"] for item in request_messages],
        )
        self.assertEqual("必须读取账号事实", request_messages[0]["content"])
        self.assertEqual(original, messages)

    def test_deepseek_disabled_thinking_removes_saved_extra_body_flag(self):
        profile = {
            **DEEPSEEK_PROFILE_TEMPLATE,
            "thinking_mode": "disabled",
            "reasoning_effort": "",
            "extra_parameters": {
                "extra_body": {
                    "thinking": {"type": "enabled"},
                }
            },
        }
        self.manager.chat(
            profile,
            "sk-deepseek-secret",
            [{"role": "user", "content": "只输出公开答案"}],
        )
        request = self.recorder["request"]
        self.assertNotIn("reasoning_effort", request)
        self.assertEqual(
            {"thinking": {"type": "disabled"}},
            request["extra_body"],
        )

    def test_generic_openai_compatible_profile_keeps_temperature(self):
        profile = {
            **DEEPSEEK_PROFILE_TEMPLATE,
            "provider_name": "其他OpenAI兼容",
            "api_base_url": "https://example.com/v1",
            "model_name": "compatible-model",
            "reasoning_effort": "",
            "thinking_mode": "disabled",
        }
        self.manager.chat(
            profile,
            "sk-generic",
            [
                {"role": "developer", "content": "OpenAI开发者规则"},
                {"role": "user", "content": "测试"},
            ],
        )
        self.assertEqual(0.2, self.recorder["request"]["temperature"])
        self.assertNotIn("reasoning_effort", self.recorder["request"])
        self.assertNotIn("extra_body", self.recorder["request"])
        self.assertEqual(
            ["developer", "user"],
            [item["role"] for item in self.recorder["request"]["messages"]],
        )

    def test_explicit_compatibility_mode_overrides_provider_auto_detection(self):
        deepseek_standard = {
            **DEEPSEEK_PROFILE_TEMPLATE,
            "compatibility_mode": COMPATIBILITY_MODE_OPENAI,
        }
        self.manager.chat(
            deepseek_standard,
            "sk-deepseek-standard",
            [{"role": "developer", "content": "保持developer"}],
        )
        self.assertEqual("developer", self.recorder["request"]["messages"][0]["role"])

        generic_deepseek_mode = {
            **DEEPSEEK_PROFILE_TEMPLATE,
            "provider_name": "其他OpenAI兼容",
            "reasoning_effort": "",
            "thinking_mode": "disabled",
            "compatibility_mode": COMPATIBILITY_MODE_DEEPSEEK,
        }
        self.manager.chat(
            generic_deepseek_mode,
            "sk-generic-deepseek-mode",
            [{"role": "developer", "content": "转为system"}],
        )
        self.assertEqual("system", self.recorder["request"]["messages"][0]["role"])

    def test_api_key_is_removed_from_provider_errors(self):
        secret = "sk-never-show-this"

        def failing_factory(**_kwargs):
            raise RuntimeError(f"connection rejected for {secret}")

        manager = AIProviderManager(openai_factory=failing_factory)
        with self.assertRaises(ModelCallError) as caught:
            manager.chat(
                dict(DEEPSEEK_PROFILE_TEMPLATE),
                secret,
                [{"role": "user", "content": "测试"}],
            )
        self.assertNotIn(secret, str(caught.exception))
        self.assertIn("[API_KEY_REDACTED]", str(caught.exception))

    def test_reasoning_only_stream_reports_metadata_without_exposing_reasoning(self):
        secret_reasoning = "这段隐藏推理绝不能显示给用户"
        chunks = [
            SimpleNamespace(
                model="deepseek-v4-pro",
                choices=[SimpleNamespace(
                    delta=SimpleNamespace(
                        content=None, reasoning_content=secret_reasoning
                    ),
                    finish_reason=None,
                )],
                usage=None,
            ),
            SimpleNamespace(
                model="deepseek-v4-pro",
                choices=[SimpleNamespace(
                    delta=SimpleNamespace(content=None, reasoning_content="继续推理"),
                    finish_reason="length",
                )],
                usage=SimpleNamespace(
                    prompt_tokens=8120,
                    completion_tokens=4000,
                    total_tokens=12120,
                ),
            ),
        ]
        recorder: dict = {}
        manager = AIProviderManager(
            openai_factory=lambda **_kwargs: _FakeStreamOpenAIClient(recorder, chunks)
        )
        visible_deltas: list[str] = []
        with self.assertRaises(ModelContentUnavailableError) as caught:
            manager.chat(
                dict(DEEPSEEK_PROFILE_TEMPLATE),
                "sk-test",
                [{"role": "user", "content": "分析我的五开"}],
                on_delta=visible_deltas.append,
            )
        error = caught.exception
        self.assertEqual("length", error.finish_reason)
        self.assertEqual(8120, error.usage["prompt_tokens"])
        self.assertEqual(4000, error.usage["completion_tokens"])
        self.assertEqual(len(secret_reasoning) + len("继续推理"), error.reasoning_chars)
        self.assertTrue(error.streamed)
        self.assertEqual([], visible_deltas)
        self.assertNotIn(secret_reasoning, str(error))

    def test_stream_keeps_public_content_and_never_emits_hidden_reasoning(self):
        chunks = [
            SimpleNamespace(
                model="deepseek-v4-pro",
                choices=[SimpleNamespace(
                    delta=SimpleNamespace(content=None, reasoning_content="隐藏推理"),
                    finish_reason=None,
                )],
                usage=None,
            ),
            SimpleNamespace(
                model="deepseek-v4-pro",
                choices=[SimpleNamespace(
                    delta=SimpleNamespace(content="【结论】可以继续分析。", reasoning_content=None),
                    finish_reason="stop",
                )],
                usage=SimpleNamespace(
                    prompt_tokens=3200,
                    completion_tokens=120,
                    total_tokens=3320,
                ),
            ),
        ]
        manager = AIProviderManager(
            openai_factory=lambda **_kwargs: _FakeStreamOpenAIClient({}, chunks)
        )
        visible_deltas: list[str] = []
        result = manager.chat(
            dict(DEEPSEEK_PROFILE_TEMPLATE),
            "sk-test",
            [{"role": "user", "content": "分析我的五开"}],
            on_delta=visible_deltas.append,
        )
        self.assertEqual("【结论】可以继续分析。", result["content"])
        self.assertEqual(len("隐藏推理"), result["reasoning_chars"])
        self.assertEqual(["【结论】可以继续分析。"], visible_deltas)
        self.assertNotIn("隐藏推理", "".join(visible_deltas))


class ModelRepositoryLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "analysis.sqlite3"
        self.repository = AnalysisRepository(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def _save(self, name: str, key: str, *, is_default: bool = False) -> dict:
        return self.repository.save_model_profile(
            {
                **DEEPSEEK_PROFILE_TEMPLATE,
                "profile_name": name,
                "is_default": is_default,
            },
            api_key=key,
        )

    def test_deepseek_profile_fields_status_and_encrypted_key(self):
        secret = "sk-test-secret"
        saved = self._save("DeepSeek V4 PRO", secret, is_default=True)
        profile = self.repository.get_model_profile(saved["model_profile_id"])
        self.assertEqual("high", profile["reasoning_effort"])
        self.assertEqual("enabled", profile["thinking_mode"])
        self.assertEqual("UNTESTED", profile["connection_status"])
        self.repository.record_model_connection_test(
            saved["model_profile_id"], connected=True
        )
        connected = self.repository.get_model_profile(saved["model_profile_id"])
        self.assertEqual("CONNECTED", connected["connection_status"])
        self.assertIsNotNone(connected["last_connection_test_at"])
        self.assertNotIn(secret.encode("utf-8"), self.path.read_bytes())

    def test_compatibility_change_reuses_existing_encrypted_key_bytes(self):
        secret = "sk-keep-existing-secret"
        saved = self._save("DeepSeek兼容测试", secret, is_default=True)
        with closing(sqlite3.connect(self.path)) as connection:
            first_cipher = bytes(
                connection.execute(
                    "SELECT api_key_cipher FROM model_profile_versions "
                    "WHERE model_version_id = ?",
                    (saved["model_version_id"],),
                ).fetchone()[0]
            )
        profile = self.repository.get_model_profile(saved["model_profile_id"])
        profile["compatibility_mode"] = COMPATIBILITY_MODE_DEEPSEEK
        updated = self.repository.save_model_profile(
            profile,
            model_profile_id=saved["model_profile_id"],
        )
        with closing(sqlite3.connect(self.path)) as connection:
            second_cipher = bytes(
                connection.execute(
                    "SELECT api_key_cipher FROM model_profile_versions "
                    "WHERE model_version_id = ?",
                    (updated["model_version_id"],),
                ).fetchone()[0]
            )
        current = self.repository.get_model_profile(saved["model_profile_id"])
        self.assertEqual(COMPATIBILITY_MODE_DEEPSEEK, current["compatibility_mode"])
        self.assertEqual(first_cipher, second_cipher)
        self.assertEqual(secret, self.repository.get_model_api_key(updated["model_version_id"]))

    def test_delete_default_model_clears_default_and_erases_versions(self):
        saved = self._save("待删除默认模型", "sk-delete-secret", is_default=True)
        result = self.repository.delete_model_profile(saved["model_profile_id"])
        self.assertTrue(result["was_default"])
        self.assertIsNone(self.repository.get_model_profile())
        self.assertEqual([], self.repository.list_model_profiles())

    def test_used_model_delete_returns_specific_error(self):
        saved = self._save("已使用模型", "sk-used-secret", is_default=True)
        self.repository.create_analysis_run(
            {
                "group_id": 1,
                "user_goal": "测试",
                "model_profile_id": saved["model_profile_id"],
                "model_version_id": saved["model_version_id"],
                "prompt_rule_version": "TEST",
            }
        )
        with self.assertRaisesRegex(ValidationError, "分析历史引用"):
            self.repository.delete_model_profile(saved["model_profile_id"])
        self.assertIsNotNone(self.repository.get_model_profile(saved["model_profile_id"]))


if __name__ == "__main__":
    unittest.main()
