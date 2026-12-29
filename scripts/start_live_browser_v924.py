from __future__ import annotations

import functools
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
SESSION = ROOT / "artifacts" / "v924" / "browser_live_session"
HOST = Path(r"C:\Program Files\梦幻账号成长投资助手\梦幻助手WebView2.exe")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format, *args):
        return


def main() -> int:
    SESSION.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(FIXTURES))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/web_capture_test.html"
    process = subprocess.Popen([str(HOST), "--url", url, "--session-dir", str(SESSION)])
    print(f"BROWSER_PID={process.pid}", flush=True)
    print(f"URL={url}", flush=True)
    try:
        return process.wait(timeout=300)
    except subprocess.TimeoutExpired:
        process.terminate()
        return process.wait(timeout=10)
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
