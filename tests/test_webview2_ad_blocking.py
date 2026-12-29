from __future__ import annotations

import functools
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.ad_block_rules import (
    is_blocked_ad_url,
    is_whitelisted_url,
    load_ad_block_rules,
)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format, *args):
        return


class AdRuleTests(unittest.TestCase):
    def test_rules_are_updateable_and_conservative(self):
        rules = load_ad_block_rules(PROJECT_ROOT)
        self.assertTrue(is_whitelisted_url("https://xyq.163.com/wh/", rules))
        self.assertTrue(is_blocked_ad_url("https://ads.doubleclick.net/adclick?id=1", rules))
        self.assertFalse(is_blocked_ad_url("https://xyq.163.com/wh/2026.html", rules))
        self.assertIn("维护公告", rules["important_text_keywords"])


@unittest.skipUnless(sys.platform == "win32", "真实WebView2控件只在Windows验证")
class WebView2AdBlockingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        fixture_root = PROJECT_ROOT / "tests" / "fixtures"
        handler = functools.partial(_QuietHandler, directory=str(fixture_root))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.session = self.root / "session"
        self.url = f"http://127.0.0.1:{self.server.server_port}/webview2_ad_popup_test.html"
        self.process = subprocess.Popen(
            [
                sys.executable,
                str(SRC_ROOT / "mh_growth_assistant" / "webview2_host.py"),
                "--url",
                self.url,
                "--session-dir",
                str(self.session),
            ],
            cwd=PROJECT_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

    def tearDown(self):
        try:
            self.command("CLOSE")
            self.process.wait(timeout=5)
        except Exception:
            self.process.terminate()
            self.process.wait(timeout=5)
        self.process.communicate(timeout=2)
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def state_until(self, predicate, timeout=20.0):
        deadline = time.monotonic() + timeout
        latest = {}
        while time.monotonic() < deadline:
            state_path = self.session / "state.json"
            if state_path.is_file():
                try:
                    latest = json.loads(state_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    pass
                if predicate(latest):
                    return latest
            if self.process.poll() is not None:
                stdout, stderr = self.process.communicate(timeout=2)
                self.fail(f"WebView2提前退出：{stdout}\n{stderr}\n{latest}")
            time.sleep(0.1)
        self.fail(f"等待WebView2状态超时：{latest}")

    def command(self, action: str, **payload):
        command_dir = self.session / "commands"
        command_dir.mkdir(parents=True, exist_ok=True)
        path = command_dir / f"{time.time_ns()}-{uuid.uuid4().hex}.json"
        path.write_text(json.dumps({"action": action, **payload}, ensure_ascii=False), encoding="utf-8")

    def test_auto_clean_delayed_popup_toggle_and_ai_noise_filter(self):
        self.state_until(lambda row: row.get("status") == "LOADED")
        time.sleep(1.3)
        self.command("CLEAN_POPUPS")
        time.sleep(0.4)
        self.command("INSPECT_AD_STATE")
        cleaned = self.state_until(
            lambda row: "ad_state" in row and int(row["ad_state"].get("explicit_total") or 0) >= 2
        )["ad_state"]
        self.assertEqual(0, cleaned["explicit_visible"])
        self.assertTrue(cleaned["core_visible"])
        self.assertIn("正常攻略正文", cleaned["body_text"])

        self.command("AI_READ")
        deadline = time.monotonic() + 10
        request = None
        while time.monotonic() < deadline:
            rows = sorted((self.session / "requests").glob("*.json"))
            if rows:
                request = json.loads(rows[-1].read_text(encoding="utf-8"))
                break
            time.sleep(0.1)
        self.assertIsNotNone(request)
        self.assertIn("正常攻略正文", request["content_text"])
        self.assertNotIn("立即下载App", request["content_text"])
        self.assertNotIn("关注公众号", request["content_text"])

        self.command("TOGGLE_AD_BLOCK")
        self.state_until(
            lambda row: row.get("status") == "LOADED" and row.get("ad_block_enabled") is False
        )
        time.sleep(1.3)
        self.command("INSPECT_AD_STATE")
        restored = self.state_until(
            lambda row: row.get("ad_block_enabled") is False
            and int((row.get("ad_state") or {}).get("explicit_visible") or 0) >= 1
        )["ad_state"]
        self.assertTrue(restored["core_visible"])

        self.command("TOGGLE_AD_BLOCK")
        self.state_until(lambda row: row.get("ad_block_enabled") is True)
        self.command("CLEAN_POPUPS")
        time.sleep(0.3)
        self.command("INSPECT_AD_STATE")
        cleaned_again = self.state_until(
            lambda row: row.get("ad_block_enabled") is True and "ad_state" in row
        )["ad_state"]
        self.assertEqual(0, cleaned_again["explicit_visible"])

        self.command("CLICK_SELECTOR", selector="#normal-link")
        child = self.state_until(
            lambda row: row.get("status") == "LOADED"
            and str(row.get("current_url") or "").endswith("webview2_child_test.html")
        )
        self.assertTrue(child["can_go_back"])

        delayed_url = f"http://127.0.0.1:{self.server.server_port}/webview2_delayed_popup_test.html"
        self.command("NAVIGATE", url=delayed_url)
        self.state_until(
            lambda row: row.get("status") == "LOADED" and row.get("current_url") == delayed_url
        )
        time.sleep(1.5)
        self.command("CLEAN_POPUPS")
        time.sleep(0.3)
        self.command("INSPECT_AD_STATE")
        delayed_clean = self.state_until(
            lambda row: row.get("current_url") == delayed_url
            and int((row.get("ad_state") or {}).get("explicit_total") or 0) >= 1
        )["ad_state"]
        self.assertEqual(0, delayed_clean["explicit_visible"])
        self.assertTrue(delayed_clean["core_visible"])


if __name__ == "__main__":
    unittest.main()
