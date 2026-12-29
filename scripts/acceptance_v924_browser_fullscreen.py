from __future__ import annotations

import functools
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image, ImageChops


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.web_capture import stitch_viewport_images


OUT = ROOT / "artifacts" / "v924" / "region_long_capture"
FIXTURE_ROOT = ROOT / "tests" / "fixtures"
HOST_EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻助手WebView2.exe"


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format, *args):
        return


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(_QuietHandler, directory=str(FIXTURE_ROOT))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    temporary = tempfile.TemporaryDirectory()
    session = Path(temporary.name) / "session"
    url = f"http://127.0.0.1:{server.server_port}/web_capture_test.html"
    process = subprocess.Popen(
        [str(HOST_EXE), "--url", url, "--session-dir", str(session)],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    def command(action: str, **payload) -> None:
        folder = session / "commands"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{time.time_ns()}-{uuid.uuid4().hex}.json").write_text(
            json.dumps({"action": action, **payload}, ensure_ascii=False), encoding="utf-8"
        )

    def wait_state(expected: str, timeout: float = 45.0) -> dict:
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
                raise RuntimeError(f"WebView2提前退出：{stdout[-500:]!r} {stderr[-500:]!r}")
            time.sleep(0.1)
        raise TimeoutError(f"等待状态超时：{expected}，最后状态={latest}")

    def wait_request(action: str, timeout: float = 60.0) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for path in sorted((session / "requests").glob("*.json")):
                row = json.loads(path.read_text(encoding="utf-8"))
                if row.get("action") == action:
                    path.unlink()
                    return row
            time.sleep(0.1)
        raise TimeoutError(f"没有收到请求：{action}")

    try:
        loaded = wait_state("LOADED")
        selected_region = {"x": 28, "y": 160, "width": 760, "height": 300}
        command(
            "CAPTURE_BY_SELECTOR",
            capture_method="REGION_LONG_SCREENSHOT",
            content_scope="FULL",
            selector="#skill-list",
            selected_region=selected_region,
        )
        request = wait_request("CAPTURE_STITCH")
        capture_state = json.loads((session / "state.json").read_text(encoding="utf-8"))
        payload = request["payload"]
        paths = [Path(value) for value in payload["frame_paths"]]
        positions = [int(value) for value in payload["scroll_positions"]]
        geometry = payload["geometry"]
        crop = geometry["crop_rect"]
        outputs = stitch_viewport_images(
            paths,
            OUT / "指定区域长截图_最大化实机验收.png",
            scroll_positions=positions,
            crop_box={
                "left": int(crop["x"]),
                "top": int(crop["y"]),
                "width": int(crop["width"]),
                "height": int(crop["height"]),
            },
        )
        output = outputs[0]
        with Image.open(output) as image:
            stitched_size = [image.width, image.height]
        with Image.open(paths[0]) as first, Image.open(paths[-1]) as last:
            box = (
                int(crop["x"]),
                int(crop["y"]),
                int(crop["x"]) + int(crop["width"]),
                int(crop["y"]) + int(crop["height"]),
            )
            first_last_different = ImageChops.difference(
                first.convert("RGB").crop(box), last.convert("RGB").crop(box)
            ).getbbox() is not None
        passed = (
            loaded.get("window_state") == "MAXIMIZED"
            and capture_state.get("window_state") == "MAXIMIZED"
            and payload.get("capture_method") == "REGION_LONG_SCREENSHOT"
            and geometry.get("capture_strategy") == "REGION_SCROLL_WINDOW"
            and len(paths) >= 5
            and len(set(positions)) > 4
            and int(geometry["capture_end"]) - int(geometry["capture_start"]) > 300
            and stitched_size[0] == 760
            and stitched_size[1] > 1200
            and first_last_different
        )
        result = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "passed": passed,
            "host_exe": str(HOST_EXE),
            "initial_window_state": loaded.get("window_state"),
            "capture_window_state": capture_state.get("window_state"),
            "initial_window_size": [loaded.get("window_width"), loaded.get("window_height")],
            "capture_window_size": [capture_state.get("window_width"), capture_state.get("window_height")],
            "selected_region": selected_region,
            "geometry": geometry,
            "frame_count": len(paths),
            "unique_scroll_positions": len(set(positions)),
            "scroll_positions": positions,
            "stitched_size": stitched_size,
            "first_last_different": first_last_different,
            "output_image": str(output),
        }
        (OUT / "acceptance.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if passed else 1
    finally:
        try:
            command("CLOSE")
            process.wait(timeout=5)
        except Exception:
            process.terminate()
            process.wait(timeout=5)
        server.shutdown()
        server.server_close()
        temporary.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
