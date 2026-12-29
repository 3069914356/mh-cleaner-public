from __future__ import annotations

import functools
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
OUTPUT_ROOT = PROJECT_ROOT / "artifacts" / "web_capture_evidence"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *args: object) -> None:
        return


def main() -> int:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    fixture_root = PROJECT_ROOT / "tests" / "fixtures"
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(fixture_root))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    temporary = tempfile.TemporaryDirectory()
    session = Path(temporary.name) / "session"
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

    def command(action: str, **payload: object) -> None:
        folder = session / "commands"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{time.time_ns()}-{uuid.uuid4().hex}.json").write_text(
            json.dumps({"action": action, **payload}, ensure_ascii=False), encoding="utf-8"
        )

    def wait_state(expected: str, timeout: float = 25.0) -> dict:
        deadline = time.monotonic() + timeout
        latest: dict = {}
        while time.monotonic() < deadline:
            state_path = session / "state.json"
            if state_path.is_file():
                try:
                    latest = json.loads(state_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    pass
                if latest.get("status") == expected:
                    return latest
            if process.poll() is not None:
                stdout, stderr = process.communicate(timeout=2)
                raise RuntimeError(f"WebView2提前退出：{stdout}\n{stderr}\n{latest}")
            time.sleep(0.1)
        raise TimeoutError(f"等待状态超时：{expected}，最后状态={latest}")

    def wait_request(action: str, timeout: float = 45.0) -> dict:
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
        wait_state("LOADED")
        command(
            "CAPTURE_BY_SELECTOR",
            capture_method="REGION_LONG_SCREENSHOT",
            content_scope="FULL",
            selector="#skill-list",
        )
        request = wait_request("CAPTURE_STITCH")
        payload = request["payload"]
        frames = [Path(value) for value in payload["frame_paths"]]
        for index, frame in enumerate(frames[:2], start=1):
            shutil.copy2(frame, OUTPUT_ROOT / f"webview-real-page-frame-{index}.png")

        sys.path.insert(0, str(SRC_ROOT))
        from mh_growth_assistant.web_capture import stitch_viewport_images

        outputs = stitch_viewport_images(
            frames,
            OUTPUT_ROOT / "region-long-screenshot.png",
            scroll_positions=payload.get("scroll_positions") or [],
        )
        summary = {
            "url": url,
            "capture_method": payload.get("capture_method"),
            "frame_count": len(frames),
            "scroll_positions": payload.get("scroll_positions") or [],
            "outputs": [str(path) for path in outputs],
            "dom_repeated_groups": len((payload.get("dom") or {}).get("repeated_groups") or []),
            "dom_images": len((payload.get("dom") or {}).get("images") or []),
            "dom_tables": len((payload.get("dom") or {}).get("tables") or []),
        }
        (OUTPUT_ROOT / "evidence.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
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
    raise SystemExit(main())
