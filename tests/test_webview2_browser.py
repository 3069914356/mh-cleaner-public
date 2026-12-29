from __future__ import annotations

import functools
import json
import sqlite3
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

from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.web_browser_ui import check_browser_runtime
from mh_growth_assistant.web_learning import WebKnowledgeLearningService
from mh_growth_assistant.webview2_host import BrowserHost, _friendly_runtime_error


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format, *args):
        return


class WebView2DualModeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def _fake_page(url: str):
        text = "梦幻西游网页正文，装备规则与宝宝规则说明。" * 10
        return {
            "requested_url": url,
            "final_url": url,
            "site_name": "example.com",
            "title": "子页面知识",
            "published_at": "2026-08-12",
            "fetched_at": "2026-08-12T00:00:00+00:00",
            "content_hash": "webview2-lineage-test",
            "content_text": text,
            "summary": text[:80],
            "http_status": 200,
            "status": "FETCHED",
            "error_text": "",
        }

    def test_ai_read_saves_original_and_child_url_without_fact_write(self):
        runtime_path = self.root / "runtime.sqlite3"
        runtime = RuntimeKnowledgeRepository(runtime_path)
        rules = GameRuleRepository(self.root / "rules.sqlite3")
        service = WebKnowledgeLearningService(runtime, rules, fetcher=self._fake_page)
        result = service.read_url(
            "https://example.com/child",
            origin_url="https://example.com/",
            parent_url="https://example.com/list",
            source_trust_level="S",
        )
        connection = sqlite3.connect(runtime_path)
        try:
            saved = connection.execute(
                "SELECT origin_url,parent_url,requested_url FROM web_sources WHERE web_source_id=?",
                (result["web_source_id"],),
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(
            ("https://example.com/", "https://example.com/list", "https://example.com/child"),
            saved,
        )
        self.assertEqual("https://example.com/", result["origin_url"])
        self.assertEqual("https://example.com/child", result["subpage_url"])
        self.assertEqual("PENDING", result["status"])
        self.assertFalse(result.get("account_facts_modified", False))

    def test_ai_read_uses_rendered_current_page_content(self):
        runtime_path = self.root / "runtime-rendered.sqlite3"
        runtime = RuntimeKnowledgeRepository(runtime_path)
        rules = GameRuleRepository(self.root / "rules-rendered.sqlite3")
        service = WebKnowledgeLearningService(runtime, rules)
        child_url = "https://xyq.163.com/wh/20260812/example.html"
        rendered_text = "当前维护公告正文，包含门派调整、装备规则和活动说明。" * 8
        result = service.read_rendered_page(
            child_url,
            title="2026年维护公告",
            content_text=rendered_text,
            origin_url="https://xyq.163.com/",
            parent_url="https://xyq.163.com/wh/",
            source_trust_level="S",
        )
        self.assertEqual(child_url, result["subpage_url"])
        self.assertEqual("https://xyq.163.com/", result["origin_url"])
        self.assertEqual("https://xyq.163.com/wh/", result["parent_url"])
        self.assertEqual("2026年维护公告", result["title"])
        self.assertEqual("PENDING", result["status"])

    def test_original_mode_accepts_only_http_and_https(self):
        self.assertTrue(BrowserHost._allowed_url("https://xyq.163.com/"))
        self.assertTrue(BrowserHost._allowed_url("http://127.0.0.1/test"))
        self.assertFalse(BrowserHost._allowed_url("file:///C:/secret.txt"))
        self.assertFalse(BrowserHost._allowed_url("javascript:alert(1)"))
        self.assertFalse(BrowserHost._allowed_url("mh-assistant://write-fact"))

    def test_missing_clr_is_translated_to_user_friendly_message(self):
        error = ModuleNotFoundError("No module named 'clr'")
        message = _friendly_runtime_error(error)
        self.assertIn("pythonnet/clr", message)
        self.assertIn("暂时无法启动", message)
        self.assertNotIn("No module named", message)

    @unittest.skipUnless(sys.platform == "win32", "浏览器运行环境只在Windows验证")
    def test_runtime_preflight_uses_current_environment(self):
        result = check_browser_runtime(
            SRC_ROOT / "mh_growth_assistant" / "webview2_host.py",
            Path(sys.executable),
        )
        self.assertTrue(result.get("ok"), result)
        self.assertTrue(result.get("pythonnet"), result)
        self.assertTrue(result.get("webview2_runtime"), result)
        executable_text = str(result.get("python_executable") or "").lower()
        self.assertIn(".venv\\scripts\\python.exe", executable_text)

    @unittest.skipUnless(sys.platform == "win32", "真实WebView2控件只在Windows验证")
    def test_real_webview2_renders_layout_and_follows_link(self):
        try:
            import webview  # noqa: F401
        except ImportError as exc:
            self.skipTest(str(exc))
        fixture_root = PROJECT_ROOT / "tests" / "fixtures"
        handler = functools.partial(_QuietHandler, directory=str(fixture_root))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        session = self.root / "browser-session"
        url = f"http://127.0.0.1:{server.server_port}/webview2_layout_test.html"
        process = subprocess.Popen(
            [
                sys.executable,
                str(SRC_ROOT / "mh_growth_assistant" / "webview2_host.py"),
                "--url",
                url,
                "--session-dir",
                str(session),
            ],
            cwd=PROJECT_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        def state_until(predicate, timeout=20.0):
            deadline = time.monotonic() + timeout
            latest = {}
            while time.monotonic() < deadline:
                state_path = session / "state.json"
                if state_path.is_file():
                    try:
                        latest = json.loads(state_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        pass
                    if predicate(latest):
                        return latest
                if process.poll() is not None:
                    stdout, stderr = process.communicate(timeout=2)
                    self.fail(f"WebView2提前退出：{stdout}\n{stderr}\n{latest}")
                time.sleep(0.1)
            self.fail(f"等待WebView2状态超时：{latest}")

        def command(action: str, **payload):
            command_dir = session / "commands"
            command_dir.mkdir(parents=True, exist_ok=True)
            path = command_dir / f"{time.time_ns()}-{uuid.uuid4().hex}.json"
            path.write_text(
                json.dumps({"action": action, **payload}, ensure_ascii=False),
                encoding="utf-8",
            )

        try:
            loaded = state_until(lambda row: row.get("status") == "LOADED")
            self.assertEqual(url, loaded["current_url"])
            self.assertGreater(int(loaded.get("window_handle") or 0), 0)
            command("INSPECT_DOM")
            inspected = state_until(lambda row: bool(row.get("dom")))
            self.assertGreaterEqual(inspected["dom"]["images"], 1)
            self.assertGreaterEqual(inspected["dom"]["tables"], 1)
            self.assertGreaterEqual(inspected["dom"]["links"], 1)
            self.assertGreater(inspected["dom"]["html_length"], 200)
            command("CLICK_SELECTOR", selector="#child-link")
            child = state_until(
                lambda row: str(row.get("current_url") or "").endswith("webview2_child_test.html")
            )
            self.assertEqual(url, child["parent_url"])
            self.assertTrue(child["can_go_back"])

            command("AI_READ")
            request_deadline = time.monotonic() + 10
            request = None
            while time.monotonic() < request_deadline:
                rows = sorted((session / "requests").glob("*.json"))
                if rows:
                    request = json.loads(rows[-1].read_text(encoding="utf-8"))
                    break
                time.sleep(0.1)
            self.assertIsNotNone(request)
            self.assertTrue(str(request["current_url"]).endswith("webview2_child_test.html"))
            self.assertEqual("子页面", request["title"])
            self.assertIn("链接可点击的子页面", request["content_text"])

            command("BACK")
            back = state_until(lambda row: row.get("status") == "LOADED" and row.get("current_url") == url)
            self.assertTrue(back["can_go_forward"])
            command("FORWARD")
            forward = state_until(
                lambda row: row.get("status") == "LOADED"
                and str(row.get("current_url") or "").endswith("webview2_child_test.html")
            )
            self.assertTrue(forward["can_go_back"])

            command("COPY_URL")
            copied = state_until(lambda row: bool(row.get("clipboard_url")))
            self.assertEqual(forward["current_url"], copied["clipboard_url"])

            command("RESIZE", width=1320, height=860)
            resized = state_until(lambda row: int(row.get("client_width") or 0) >= 1320)
            self.assertGreaterEqual(resized["client_height"], 860)
            command("INSPECT_DOM")
            resized_dom = state_until(lambda row: int((row.get("dom") or {}).get("viewport_width") or 0) > 900)
            self.assertGreater(int(resized_dom["dom"]["viewport_height"]), 500)

            screenshot = self.root / "native-browser.png"
            command("CAPTURE_WINDOW", path=str(screenshot))
            state_until(lambda row: row.get("screenshot") == str(screenshot))
            self.assertGreater(screenshot.stat().st_size, 10_000)
        finally:
            try:
                command("CLOSE")
                process.wait(timeout=5)
            except Exception:
                process.terminate()
                process.wait(timeout=5)
            process.communicate(timeout=2)
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
