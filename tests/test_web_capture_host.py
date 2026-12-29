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
from types import SimpleNamespace

from PIL import Image, ImageChops


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.web_browser_ui import InternalWebBrowser
from mh_growth_assistant.web_capture import stitch_viewport_images


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format, *args):
        return


class WebCaptureTemplateTests(unittest.TestCase):
    def test_only_current_domain_templates_are_offered(self):
        with tempfile.TemporaryDirectory() as temporary:
            repository = RuntimeKnowledgeRepository(Path(temporary) / "runtime.sqlite3")
            for name, domain in (
                ("梦幻官网召唤兽技能", "xyq.163.com"),
                ("其他站模板", "example.com"),
                ("全局模板不得跨域自动套用", ""),
            ):
                repository.save_web_capture_template(
                    {
                        "name": name,
                        "source_domain": domain,
                        "dom_selector": "#skill-list",
                        "field_mapping": {},
                        "image_rules": {},
                        "text_rules": {"scope": "FULL"},
                    }
                )
            domain, rows = InternalWebBrowser._domain_capture_templates(
                SimpleNamespace(runtime_repository=repository),
                "https://xyq.163.com/introduce/skill.html",
            )
            self.assertEqual("xyq.163.com", domain)
            self.assertEqual(["梦幻官网召唤兽技能"], [row["name"] for row in rows])


@unittest.skipUnless(sys.platform == "win32", "真实WebView2采集仅在Windows验证")
class WebCaptureHostTests(unittest.TestCase):
    def test_full_page_dom_and_long_capture_requests(self):
        try:
            import clr  # noqa: F401
            import webview  # noqa: F401
        except ImportError as exc:
            self.skipTest(str(exc))
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        fixture_root = PROJECT_ROOT / "tests" / "fixtures"
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(_QuietHandler, directory=str(fixture_root))
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        session = root / "session"
        url = f"http://127.0.0.1:{server.server_port}/web_capture_test.html"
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

        def command(action: str, **payload):
            folder = session / "commands"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{time.time_ns()}-{uuid.uuid4().hex}.json").write_text(
                json.dumps({"action": action, **payload}, ensure_ascii=False), encoding="utf-8"
            )

        def wait_state(expected: str, timeout: float = 25.0):
            deadline = time.monotonic() + timeout
            latest = {}
            while time.monotonic() < deadline:
                path = session / "state.json"
                if path.is_file():
                    try:
                        latest = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        pass
                    if latest.get("status") == expected:
                        return latest
                if process.poll() is not None:
                    stdout, stderr = process.communicate(timeout=2)
                    self.fail(f"WebView2提前退出：{stdout}\n{stderr}\n{latest}")
                time.sleep(0.1)
            self.fail(f"等待状态超时：{expected}，最后状态={latest}")

        def wait_request(action: str, timeout: float = 35.0):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                for path in sorted((session / "requests").glob("*.json")):
                    row = json.loads(path.read_text(encoding="utf-8"))
                    if row.get("action") == action:
                        path.unlink()
                        return row
                time.sleep(0.1)
            self.fail(f"没有收到父进程请求：{action}")

        try:
            initial_state = wait_state("LOADED")
            self.assertEqual(
                "MAXIMIZED",
                initial_state.get("window_state"),
                "内置浏览器必须默认最大化打开",
            )
            command("START_CAPTURE", capture_method="PAGE_READ", content_scope="TEXT_IMAGES_TABLES")
            read_request = wait_request("CAPTURE_PROCESS")
            read_payload = read_request["payload"]
            self.assertEqual("PAGE_READ", read_payload["capture_method"])
            self.assertGreaterEqual(len(read_payload["dom"]["repeated_groups"]), 7)
            self.assertGreaterEqual(len(read_payload["dom"]["images"]), 7)
            self.assertGreaterEqual(len(read_payload["dom"]["tables"]), 1)
            self.assertEqual("梦幻测试作者", read_payload["dom"]["author"])
            related_urls = [row["url"] for row in read_payload["dom"]["related_links"]]
            child_url = next(value for value in related_urls if value.endswith("webview2_child_test.html"))
            unchanged = wait_state("CAPTURE_PROCESSING")
            self.assertEqual(url, unchanged["current_url"], "发现子页后不得自动导航或爬取")

            command(
                "CAPTURE_BY_SELECTOR",
                capture_method="ELEMENT_READ",
                content_scope="TEXT_IMAGES_TABLES",
                selector="#skill-list .skill-card:first-child",
            )
            element_request = wait_request("CAPTURE_PROCESS")
            element_payload = element_request["payload"]
            self.assertEqual("ELEMENT_READ", element_payload["capture_method"])
            self.assertIn("高级连击", str(element_payload["dom"]["headings"]))
            self.assertEqual(1, len(element_payload["dom"]["images"]))

            command(
                "CAPTURE_BY_SELECTOR",
                capture_method="REGION_READ",
                content_scope="TEXT_IMAGES_TABLES",
                selector="body",
                selected_region={"x": 20, "y": 130, "width": 1050, "height": 610},
            )
            region_request = wait_request("CAPTURE_PROCESS")
            region_payload = region_request["payload"]
            region_dom = region_payload["dom"]
            self.assertEqual("REGION_READ", region_payload["capture_method"])
            self.assertEqual("REGION_DOM_EXACT", region_dom["extraction_strategy"])
            self.assertEqual(
                {"x": 20, "y": 130, "width": 1050, "height": 610},
                region_payload["selected_region"],
            )
            self.assertIn("高级连击", region_dom["raw_selected_text"])
            self.assertNotIn("高级法术暴击", region_dom["raw_selected_text"])
            self.assertLess(
                len(region_dom["raw_selected_text"]),
                int(read_payload["dom"]["text_length"]),
            )
            self.assertEqual(
                region_dom["raw_selected_text"][:20000],
                region_dom["selection_diagnostics"]["ai_input_text"],
            )

            command(
                "CAPTURE_BY_SELECTOR",
                capture_method="REGION_READ",
                content_scope="TEXT_IMAGES_TABLES",
                selector="#qa-frame",
                selected_region={"x": 20, "y": 4500, "width": 900, "height": 700},
            )
            iframe_request = wait_request("CAPTURE_PROCESS")
            iframe_dom = iframe_request["payload"]["dom"]
            self.assertEqual("REGION_DOM_EXACT", iframe_dom["extraction_strategy"])
            self.assertEqual("#qa-frame", iframe_dom["selection_diagnostics"]["frame_selector"])
            self.assertEqual("", iframe_dom["selection_diagnostics"]["frame_access_error"])
            self.assertIn("链接可点击的子页面", iframe_dom["raw_selected_text"])
            self.assertNotIn("高级连击", iframe_dom["raw_selected_text"])

            command(
                "CAPTURE_BY_SELECTOR",
                capture_method="REGION_LONG_SCREENSHOT",
                content_scope="FULL",
                selector="#skill-list",
                selected_region={"x": 28, "y": 160, "width": 760, "height": 300},
            )
            long_request = wait_request("CAPTURE_STITCH", timeout=45.0)
            long_payload = long_request["payload"]
            post_capture_state = wait_state("CAPTURE_STITCHING")
            self.assertEqual(
                "MAXIMIZED",
                post_capture_state.get("window_state"),
                "指定区域长截图结束后不得缩回普通小窗口",
            )
            self.assertEqual("REGION_LONG_SCREENSHOT", long_payload["capture_method"])
            self.assertGreaterEqual(len(long_payload["frame_paths"]), 5)
            self.assertEqual(len(long_payload["frame_paths"]), len(long_payload["scroll_positions"]))
            self.assertTrue(all(Path(path).is_file() for path in long_payload["frame_paths"]))
            geometry = long_payload["geometry"]
            self.assertEqual("REGION_SCROLL_WINDOW", geometry["capture_strategy"])
            self.assertEqual(300, int(geometry["frame_height"]))
            self.assertGreater(
                int(geometry["capture_end"]) - int(geometry["capture_start"]),
                int(geometry["frame_height"]),
                "指定区域长截图必须超过最初框选的一屏",
            )
            self.assertGreater(
                len(set(int(value) for value in long_payload["scroll_positions"])),
                4,
                "指定区域长截图必须真实滚动，而不是重复截取初始方框",
            )
            self.assertEqual(760, int((geometry.get("crop_rect") or {})["width"]))
            self.assertEqual(300, int((geometry.get("crop_rect") or {})["height"]))
            crop = geometry["crop_rect"]
            stitched = stitch_viewport_images(
                [Path(path) for path in long_payload["frame_paths"]],
                root / "selected-region-long.png",
                scroll_positions=[int(value) for value in long_payload["scroll_positions"]],
                crop_box={
                    "left": int(crop["x"]), "top": int(crop["y"]),
                    "width": int(crop["width"]), "height": int(crop["height"]),
                },
            )
            self.assertTrue(stitched)
            with Image.open(stitched[0]) as long_image:
                self.assertEqual(760, long_image.width)
                self.assertGreater(long_image.height, 1200)
            with Image.open(long_payload["frame_paths"][0]) as first_full, Image.open(
                long_payload["frame_paths"][-1]
            ) as last_full:
                box = (
                    int(crop["x"]), int(crop["y"]),
                    int(crop["x"]) + int(crop["width"]),
                    int(crop["y"]) + int(crop["height"]),
                )
                first = first_full.convert("RGB").crop(box)
                last = last_full.convert("RGB").crop(box)
                self.assertIsNotNone(
                    ImageChops.difference(first, last).getbbox(),
                    "首尾区域截图必须不同，证明页面内容确实滚动",
                )

            command("OPEN_RELATED_SUBPAGE", url=child_url)
            deadline = time.monotonic() + 15
            selected = None
            while time.monotonic() < deadline:
                state_path = session / "state.json"
                if state_path.is_file():
                    selected = json.loads(state_path.read_text(encoding="utf-8"))
                    if str(selected.get("current_url") or "").endswith("webview2_child_test.html"):
                        break
                time.sleep(0.1)
            self.assertIsNotNone(selected)
            self.assertTrue(str(selected["current_url"]).endswith("webview2_child_test.html"))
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
            temporary.cleanup()


if __name__ == "__main__":
    unittest.main()
