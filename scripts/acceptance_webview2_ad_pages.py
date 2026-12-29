from __future__ import annotations

import functools
import json
import subprocess
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from acceptance_webview2_official import capture, send, wait_state


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format, *args):
        return


def main() -> int:
    output_dir = (PROJECT_ROOT / "artifacts" / "webview2_ad_acceptance_20260812").resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    fixture_root = PROJECT_ROOT / "tests" / "fixtures"
    handler = functools.partial(_QuietHandler, directory=str(fixture_root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    session = output_dir / "session"
    float_url = f"http://127.0.0.1:{server.server_port}/webview2_ad_popup_test.html"
    delayed_url = f"http://127.0.0.1:{server.server_port}/webview2_delayed_popup_test.html"
    process = subprocess.Popen(
        [
            sys.executable,
            str(SRC_ROOT / "mh_growth_assistant" / "webview2_host.py"),
            "--url",
            float_url,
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
    result: dict = {"pages": {}, "checks": {}}
    try:
        wait_state(session, lambda row: row.get("status") == "LOADED", process)
        time.sleep(1.6)
        send(session, "CLEAN_POPUPS")
        time.sleep(0.4)
        send(session, "INSPECT_AD_STATE")
        floated = wait_state(
            session,
            lambda row: int((row.get("ad_state") or {}).get("explicit_total") or 0) >= 2,
            process,
        )["ad_state"]
        float_shot = output_dir / "04_悬浮广告与遮罩自动清理后.png"
        capture(session, process, float_shot)
        result["pages"]["floating_ad"] = {"url": float_url, "state": floated, "screenshot": str(float_shot)}

        send(session, "NAVIGATE", url=delayed_url)
        wait_state(session, lambda row: row.get("status") == "LOADED" and row.get("current_url") == delayed_url, process)
        time.sleep(1.6)
        send(session, "CLEAN_POPUPS")
        time.sleep(0.4)
        send(session, "INSPECT_AD_STATE")
        delayed = wait_state(
            session,
            lambda row: row.get("current_url") == delayed_url
            and int((row.get("ad_state") or {}).get("explicit_total") or 0) >= 1,
            process,
        )["ad_state"]
        delayed_shot = output_dir / "05_延时营销弹窗自动清理后.png"
        capture(session, process, delayed_shot)
        result["pages"]["delayed_popup"] = {"url": delayed_url, "state": delayed, "screenshot": str(delayed_shot)}

        send(session, "TOGGLE_AD_BLOCK")
        wait_state(session, lambda row: row.get("ad_block_enabled") is False, process)
        time.sleep(1.6)
        send(session, "INSPECT_AD_STATE")
        disabled = wait_state(
            session,
            lambda row: row.get("ad_block_enabled") is False
            and int((row.get("ad_state") or {}).get("explicit_visible") or 0) >= 1,
            process,
        )["ad_state"]
        disabled_shot = output_dir / "06_广告拦截关闭后原页面恢复.png"
        capture(session, process, disabled_shot)
        result["pages"]["disabled"] = {"url": delayed_url, "state": disabled, "screenshot": str(disabled_shot)}
        result["checks"] = {
            "floating_ad_hidden": floated.get("explicit_visible") == 0,
            "delayed_popup_hidden": delayed.get("explicit_visible") == 0,
            "core_content_preserved": bool(floated.get("core_visible") and delayed.get("core_visible")),
            "disable_restores_page": int(disabled.get("explicit_visible") or 0) >= 1,
        }
        (output_dir / "ad_acceptance_result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return 0
    finally:
        try:
            send(session, "CLOSE")
            process.wait(timeout=6)
        except Exception:
            process.terminate()
            process.wait(timeout=5)
        process.communicate(timeout=2)
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
