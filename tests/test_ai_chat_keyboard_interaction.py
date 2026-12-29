from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from mh_growth_assistant.app import (
    AI_CHAT_SEND_MODE_CTRL_ENTER,
    AI_CHAT_SEND_MODE_ENTER,
    AccountGrowthApp,
    resolve_ai_chat_key_action,
)


class _Input:
    def __init__(self, text: str) -> None:
        self.text = text

    def get(self, _start: str, _end: str) -> str:
        return self.text


class _Status:
    def __init__(self) -> None:
        self.value = ""

    def set(self, value: str) -> None:
        self.value = value


class AIChatKeyboardInteractionTests(unittest.TestCase):
    def test_default_enter_sends_and_shift_enter_inserts_newline(self) -> None:
        self.assertEqual(
            "SEND",
            resolve_ai_chat_key_action(
                AI_CHAT_SEND_MODE_ENTER,
                shift_pressed=False,
                control_pressed=False,
                input_text="分析我的五开",
            ),
        )
        self.assertEqual(
            "NEWLINE",
            resolve_ai_chat_key_action(
                AI_CHAT_SEND_MODE_ENTER,
                shift_pressed=True,
                control_pressed=False,
                input_text="第一行",
            ),
        )

    def test_ctrl_enter_mode_keeps_plain_enter_and_ctrl_sends(self) -> None:
        self.assertEqual(
            "NEWLINE",
            resolve_ai_chat_key_action(
                AI_CHAT_SEND_MODE_CTRL_ENTER,
                shift_pressed=False,
                control_pressed=False,
                input_text="多行内容",
            ),
        )
        self.assertEqual(
            "SEND",
            resolve_ai_chat_key_action(
                AI_CHAT_SEND_MODE_CTRL_ENTER,
                shift_pressed=False,
                control_pressed=True,
                input_text="多行内容",
            ),
        )

    def test_blank_keyboard_input_is_not_sent(self) -> None:
        sent: list[bool] = []
        dummy = SimpleNamespace(
            _ai_chat_send_mode=AI_CHAT_SEND_MODE_ENTER,
            ai_chat_input=_Input(" \n  \n"),
            ai_chat_status_var=_Status(),
            _send_ai_chat=lambda: sent.append(True),
        )
        result = AccountGrowthApp._handle_ai_chat_key(
            dummy, SimpleNamespace(state=0)
        )
        self.assertEqual("break", result)
        self.assertEqual([], sent)
        self.assertIn("空白内容不会发送", dummy.ai_chat_status_var.value)

    def test_text_and_existing_images_use_the_same_send_path(self) -> None:
        sent: list[list[dict[str, str]]] = []
        dummy = SimpleNamespace(
            _ai_chat_send_mode=AI_CHAT_SEND_MODE_ENTER,
            ai_chat_input=_Input("分析这个装备是否适合1号"),
            ai_chat_status_var=_Status(),
            _ai_chat_attachments=[{"attachment_kind": "IMAGE", "image_id": "IMG-1"}],
        )
        dummy._send_ai_chat = lambda: sent.append(list(dummy._ai_chat_attachments))
        result = AccountGrowthApp._handle_ai_chat_key(
            dummy, SimpleNamespace(state=0)
        )
        self.assertEqual("break", result)
        self.assertEqual("IMG-1", sent[0][0]["image_id"])

    def test_confirmed_image_without_text_uses_the_same_send_path(self) -> None:
        sent: list[list[dict[str, object]]] = []
        dummy = SimpleNamespace(
            _ai_chat_send_mode=AI_CHAT_SEND_MODE_ENTER,
            ai_chat_input=_Input(" \n "),
            ai_chat_status_var=_Status(),
            _ai_chat_attachments=[
                {
                    "attachment_kind": "IMAGE",
                    "image_id": "IMG-ONLY",
                    "confirmed": True,
                }
            ],
        )
        dummy._send_ai_chat = lambda: sent.append(list(dummy._ai_chat_attachments))
        result = AccountGrowthApp._handle_ai_chat_key(
            dummy, SimpleNamespace(state=0)
        )
        self.assertEqual("break", result)
        self.assertEqual("IMG-ONLY", sent[0][0]["image_id"])

    def test_ui_preference_is_saved_outside_business_database(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ui_preferences.json"
            dummy = SimpleNamespace(
                ui_preferences_path=path,
                _ui_preferences={"ai_chat_send_mode": AI_CHAT_SEND_MODE_CTRL_ENTER},
            )
            AccountGrowthApp._save_ui_preferences(dummy)
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(AI_CHAT_SEND_MODE_CTRL_ENTER, payload["ai_chat_send_mode"])
            self.assertFalse(path.with_suffix(".sqlite3").exists())


if __name__ == "__main__":
    unittest.main()
