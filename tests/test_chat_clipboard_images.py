from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.chat_attachments import ChatAttachmentService


class _OCR:
    def __init__(self, text: str):
        self.text = text

    def __call__(self, _image):
        return [([0, 0, 1, 1], row, 0.96) for row in self.text.splitlines()], 0.01


class ClipboardImageTests(unittest.TestCase):
    def test_clipboard_capture_is_fast_named_and_defers_ocr(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            service = ChatAttachmentService(
                ocr_factory=lambda: _OCR("100级武器\n伤害380\n命中450\n四孔"),
                clipboard_reader=lambda: Image.new("RGB", (900, 600), "white"),
                temporary_directory=Path(temporary),
            )
            started = time.perf_counter()
            captured = service.capture_clipboard()
            elapsed = time.perf_counter() - started
            self.assertLess(elapsed, 0.5)
            self.assertEqual("PENDING_RECOGNITION", captured[0].status)
            self.assertRegex(captured[0].file_name, r"^clipboard_image_\d{8}_\d{6}_\d{3}\.png$")
            self.assertEqual("USER_CLIPBOARD", captured[0].source_type)
            self.assertTrue(Path(captured[0].file_path).is_file())
            recognized = service.recognize_attachment(captured[0])
            self.assertEqual("OCR_SUCCESS", recognized.status)
            self.assertEqual("EQUIPMENT_SCREENSHOT", recognized.structured_data["image_kind"])
            self.assertEqual((380, 450, 4), (
                recognized.structured_data["damage"],
                recognized.structured_data["hit"],
                recognized.structured_data["socket_count"],
            ))

    def test_pet_table_and_web_screenshot_classification(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            samples = (
                ("名称：吸血鬼\n等级：120\n攻击资质：1556\n成长：1.25\n5技能", "PET_SCREENSHOT"),
                ("账号 | 门派 | 等级\n1号 | 普陀 | 109", "TABLE_SCREENSHOT"),
                ("梦幻西游抓鬼攻略\n正文第一段\n正文第二段", "WEB_OR_TEXT_SCREENSHOT"),
            )
            recognized = []
            for index, (text, expected) in enumerate(samples):
                service = ChatAttachmentService(
                    ocr_factory=lambda value=text: _OCR(value),
                    temporary_directory=Path(temporary) / str(index),
                )
                item = service.load_image(
                    Image.new("RGB", (300, 180), "white"), file_name=f"{index}.png"
                )
                recognized.append(item)
                self.assertEqual(expected, item.structured_data["image_kind"])
            self.assertEqual(1556, recognized[0].structured_data["attack_qualification"])
            self.assertEqual(5, recognized[0].structured_data["skill_count"])
            self.assertEqual(2, recognized[1].structured_data["table_row_count"])

    def test_five_consecutive_clipboard_images_remain_distinct(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            service = ChatAttachmentService(
                clipboard_reader=lambda: Image.new("RGB", (320, 200), "white"),
                temporary_directory=Path(temporary),
            )
            images = [service.capture_clipboard()[0] for _ in range(5)]
            self.assertEqual(5, len({item.image_id for item in images}))
            self.assertEqual(5, len(images))


class ClipboardImageUITests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.app = AccountGrowthApp(
            root / "accounts.sqlite3", root / "knowledge.sqlite3",
            root / "knowledge_text", root / "analysis.sqlite3", root / "batch.sqlite3",
        )
        self.group_id = self.app.repository.create_group(
            {"group_name": "剪贴板测试五开", "server_name": "威海卫"}
        )
        self.account_id = self.app.repository.upsert_account(
            self.group_id, 1,
            {"character_name": "执念莫有情", "sect": "普陀山", "status": "ACTIVE"},
        )
        self.app.repository.save_sections_snapshot(
            self.account_id,
            {
                "character": {"level": 109},
                "equipment": [{"slot": "武器", "item_name": "旧武器", "damage_stat": 300}],
            },
        )
        self.app._refresh_groups(select_id=self.group_id)
        self.app.update()

    def tearDown(self) -> None:
        try:
            self.app.destroy()
        finally:
            # Tk/background startup services can briefly retain an SQLite file
            # handle on Windows after destroy; cleanup is retried by the OS at
            # process exit and must not turn a functional test into a false
            # negative.
            try:
                self.temp.cleanup()
            except PermissionError:
                pass

    def _pump(self, predicate, timeout: float = 8.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.update_idletasks()
            self.app.update()
            if predicate():
                return
            time.sleep(0.01)
        self.fail("等待异步结果超时")

    def test_ctrl_v_image_renders_preview_and_text_falls_through(self) -> None:
        service = ChatAttachmentService(
            ocr_factory=lambda: _OCR("100级武器\n伤害380\n命中450\n四孔"),
            clipboard_reader=lambda: Image.new("RGB", (640, 360), "white"),
            temporary_directory=Path(self.temp.name) / "clipboard",
        )
        self.app.chat_attachment_service = service
        self.app._open_ai_chat_window()
        self.app.update()
        started = time.perf_counter()
        result = self.app._handle_ai_paste()
        self.app.update()
        self.assertEqual("break", result)
        self.assertLess(time.perf_counter() - started, 0.5)
        self.assertEqual(1, len(self.app._ai_chat_attachments))
        self.assertTrue(self.app.ai_attachment_preview_host.winfo_ismapped())
        self._pump(lambda: self.app._ai_chat_attachments[0]["status"] == "OCR_SUCCESS")
        self.assertEqual(380, self.app._ai_chat_attachments[0]["structured_data"]["damage"])
        self.app.chat_attachment_service = ChatAttachmentService(clipboard_reader=lambda: None)
        self.assertIsNone(self.app._handle_ai_paste())

    def test_image_plus_text_generates_fact_confirmation_not_direct_write(self) -> None:
        before = self.app.repository.get_latest_snapshot(self.account_id)["snapshot_id"]
        item = ChatAttachmentService(
            ocr_factory=lambda: _OCR("100级武器\n伤害380\n命中450\n四孔"),
            temporary_directory=Path(self.temp.name) / "images",
        ).load_image(Image.new("RGB", (400, 240), "white"), file_name="weapon.png")
        payload = item.as_dict()
        payload["confirmed"] = True
        self.app._ai_chat_attachments = [payload]
        self.app.ai_chat_input.insert("1.0", "这是1号刚买的武器，已经装备上了")
        self.app._send_ai_chat()
        self.app.update()
        self.assertIsNotNone(self.app._pending_chat_fact_update)
        self.assertEqual(before, self.app.repository.get_latest_snapshot(self.account_id)["snapshot_id"])
        preview = self.app.ai_fact_update_text.get("1.0", "end-1c")
        self.assertIn("380", preview)
        self.assertIn("450", preview)
        self.assertIn("4", preview)
        self.app._cancel_chat_fact_update(announce=False)

    def test_confirmed_image_is_persisted_and_linked_to_message(self) -> None:
        service = ChatAttachmentService(
            ocr_factory=lambda: _OCR("抓鬼攻略\n效率阵容\n奖励说明"),
            temporary_directory=Path(self.temp.name) / "persist",
        )
        item = service.load_image(Image.new("RGB", (400, 240), "white"), file_name="guide.png")
        payload = item.as_dict()
        payload["confirmed"] = True
        self.app.chat_attachment_service = service
        message_id = self.app._remember_chat_message(
            "user", "帮我看看这张攻略截图", attachments=(payload,)
        )
        with sqlite3.connect(self.app.analysis_database_path) as connection:
            row = connection.execute("SELECT * FROM ai_chat_images WHERE message_id=?", (message_id,)).fetchone()
            attachments_json = connection.execute(
                "SELECT attachments_json FROM ai_chat_messages WHERE message_id=?", (message_id,)
            ).fetchone()[0]
        self.assertIsNotNone(row)
        saved = json.loads(attachments_json)[0]
        self.assertEqual("USER_CHAT_IMAGE", saved["source_type"])
        self.assertTrue(Path(saved["file_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
