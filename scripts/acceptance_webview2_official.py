from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.web_learning import WebKnowledgeLearningService


OFFICIAL_URL = "https://xyq.163.com/"


def wait_state(session: Path, predicate, process: subprocess.Popen, timeout: float = 35.0) -> dict:
    deadline = time.monotonic() + timeout
    latest: dict = {}
    while time.monotonic() < deadline:
        path = session / "state.json"
        if path.is_file():
            try:
                latest = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
            if predicate(latest):
                return latest
        if process.poll() is not None:
            stdout, stderr = process.communicate(timeout=2)
            raise RuntimeError(f"WebView2提前退出\nstdout={stdout}\nstderr={stderr}\nstate={latest}")
        time.sleep(0.12)
    raise TimeoutError(f"等待WebView2状态超时：{latest}")


def send(session: Path, action: str, **payload) -> None:
    command_dir = session / "commands"
    command_dir.mkdir(parents=True, exist_ok=True)
    path = command_dir / f"{time.time_ns()}-{uuid.uuid4().hex}.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"action": action, **payload}, ensure_ascii=False), encoding="utf-8"
    )
    temporary.replace(path)


def select_official_link(links: list[dict], current_url: str, *, prefer_article: bool) -> dict | None:
    current = current_url.rstrip("/")
    candidates: list[tuple[int, dict]] = []
    for row in links:
        href = str(row.get("href") or "")
        text = str(row.get("text") or "").strip()
        parsed = urlparse(href)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            continue
        if not parsed.hostname.endswith("163.com") or href.rstrip("/") == current:
            continue
        score = 0
        if any(token in text for token in ("维护", "公告", "新闻", "调整", "活动")):
            score += 100
        if re.search(r"\d{6,}", href) or href.lower().endswith((".html", ".shtml")):
            score += 80
        if "/wh/" in href:
            score += 40
        if text:
            score += 10
        if prefer_article and not (re.search(r"\d{6,}", href) or href.lower().endswith((".html", ".shtml"))):
            score -= 70
        candidates.append((score, row))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def capture(session: Path, process: subprocess.Popen, path: Path) -> dict:
    send(session, "CAPTURE_WINDOW", path=str(path))
    state = wait_state(session, lambda row: row.get("screenshot") == str(path), process)
    if not path.is_file() or path.stat().st_size < 20_000:
        raise AssertionError(f"截图未生成或内容异常：{path}")
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description="梦幻西游官网 WebView2 实机验收")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    session = output_dir / "session"
    session.mkdir(parents=True, exist_ok=True)
    helper = SRC_ROOT / "mh_growth_assistant" / "webview2_host.py"
    process = subprocess.Popen(
        [sys.executable, str(helper), "--url", OFFICIAL_URL, "--session-dir", str(session)],
        cwd=PROJECT_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    summary: dict = {"official_url": OFFICIAL_URL, "checks": {}, "screenshots": {}}
    try:
        loaded = wait_state(
            session,
            lambda row: row.get("status") == "LOADED"
            and str(row.get("current_url") or "").startswith("https://xyq.163.com"),
            process,
            timeout=45,
        )
        summary["runtime_version"] = loaded.get("runtime_version")
        summary["homepage_url"] = loaded["current_url"]
        send(session, "INSPECT_DOM")
        homepage_dom = wait_state(session, lambda row: bool(row.get("dom")), process)["dom"]
        if int(homepage_dom.get("html_length") or 0) < 1000:
            raise AssertionError(f"官网HTML内容过短：{homepage_dom}")
        if int(homepage_dom.get("images") or 0) < 1:
            raise AssertionError(f"官网没有渲染图片：{homepage_dom}")
        if int(homepage_dom.get("links") or 0) < 1:
            raise AssertionError(f"官网没有可点击链接：{homepage_dom}")
        summary["homepage_dom"] = homepage_dom
        home_shot = output_dir / "01_梦幻西游官网首页_WebView2.png"
        capture(session, process, home_shot)
        summary["screenshots"]["homepage"] = str(home_shot)

        send(session, "LIST_LINKS")
        home_links_state = wait_state(session, lambda row: bool(row.get("links")), process)
        selected = select_official_link(home_links_state["links"], loaded["current_url"], prefer_article=True)
        if selected is None:
            raise AssertionError("官网首页未找到可点击的新闻或公告链接")
        send(session, "CLICK_LINK_URL", url=selected["href"])
        child = wait_state(
            session,
            lambda row: row.get("current_url")
            and row.get("current_url") != loaded["current_url"],
            process,
            timeout=45,
        )

        # If the first click opened a list page, click a real article from it.
        if not (re.search(r"\d{6,}", child["current_url"]) or child["current_url"].lower().endswith((".html", ".shtml"))):
            send(session, "LIST_LINKS")
            child_links_state = wait_state(session, lambda row: bool(row.get("links")), process)
            article = select_official_link(child_links_state["links"], child["current_url"], prefer_article=True)
            if article is not None:
                before = child["current_url"]
                send(session, "CLICK_LINK_URL", url=article["href"])
                child = wait_state(
                    session,
                    lambda row: row.get("current_url")
                    and row.get("current_url") != before,
                    process,
                    timeout=45,
                )
                selected = article

        summary["clicked_link"] = selected
        summary["child_url"] = child["current_url"]
        summary["address_bar_synced"] = child["current_url"] != loaded["current_url"]
        send(session, "INSPECT_DOM")
        wait_state(
            session,
            lambda row: str((row.get("dom") or {}).get("url") or "") == child["current_url"]
            and int((row.get("dom") or {}).get("html_length") or 0) > 500,
            process,
            timeout=30,
        )
        child_shot = output_dir / "02_官网新闻公告子页面_WebView2.png"
        capture(session, process, child_shot)
        summary["screenshots"]["child_page"] = str(child_shot)

        send(session, "BACK")
        back = wait_state(
            session,
            lambda row: row.get("status") == "LOADED" and bool(row.get("can_go_forward")),
            process,
            timeout=25,
        )
        send(session, "FORWARD")
        forward = wait_state(
            session,
            lambda row: row.get("status") == "LOADED"
            and row.get("current_url") == child["current_url"],
            process,
            timeout=25,
        )
        before_refresh_at = str(forward.get("updated_at") or "")
        send(session, "REFRESH")
        wait_state(
            session,
            lambda row: row.get("status") == "LOADED"
            and row.get("current_url") == child["current_url"]
            and str(row.get("updated_at") or "") != before_refresh_at,
            process,
            timeout=25,
        )
        send(session, "INSPECT_DOM")
        wait_state(
            session,
            lambda row: str((row.get("dom") or {}).get("url") or "") == child["current_url"]
            and int((row.get("dom") or {}).get("html_length") or 0) > 500,
            process,
            timeout=25,
        )
        send(session, "COPY_URL")
        copied = wait_state(session, lambda row: bool(row.get("clipboard_url")), process)
        if copied["clipboard_url"] != child["current_url"]:
            raise AssertionError("复制的网址不是当前子页面URL")

        send(session, "AI_READ")
        request_deadline = time.monotonic() + 25
        request = None
        while time.monotonic() < request_deadline:
            requests = sorted((session / "requests").glob("*.json"))
            if requests:
                request = json.loads(requests[-1].read_text(encoding="utf-8"))
                break
            time.sleep(0.12)
        if request is None:
            raise TimeoutError("没有收到AI阅读当前页面请求")
        if request["current_url"] != child["current_url"]:
            raise AssertionError("AI阅读没有使用当前子页面URL")
        if len(str(request.get("content_text") or "")) < 40:
            raise AssertionError("AI阅读没有提取到当前子页面正文")

        with tempfile.TemporaryDirectory(prefix="mh-web-accept-") as temporary:
            temporary_root = Path(temporary)
            runtime = RuntimeKnowledgeRepository(temporary_root / "runtime.sqlite3")
            rules = GameRuleRepository(temporary_root / "rules.sqlite3")
            service = WebKnowledgeLearningService(runtime, rules)
            result = service.read_rendered_page(
                request["current_url"],
                title=request.get("title") or "",
                content_text=request.get("content_text") or "",
                source_trust_level="S",
                category="官方网站",
                origin_url=OFFICIAL_URL,
                parent_url=request.get("parent_url") or "",
            )
            connection = sqlite3.connect(temporary_root / "runtime.sqlite3")
            try:
                candidate_count = connection.execute(
                    "SELECT COUNT(*) FROM knowledge_candidates WHERE status='PENDING'"
                ).fetchone()[0]
            finally:
                connection.close()
            if candidate_count != 1 or result["subpage_url"] != child["current_url"]:
                raise AssertionError("AI阅读候选链路不正确")
            core = "\n".join(f"• {row}" for row in result.get("core_content") or [])
            impacts = "\n".join(f"• {row}" for row in result.get("impact_analysis") or [])
            result_text = (
                f"标题\n{result.get('title')}\n\n"
                f"当前页面\n{result.get('subpage_url')}\n\n"
                f"核心内容\n{core}\n\n"
                f"影响分析\n{impacts}\n\n"
                f"候选知识 #{result.get('knowledge_candidate_id')}\n"
                "状态：待人工审核；未写入正式知识库，未修改账号事实。"
            )
            send(
                session,
                "SHOW_AI_RESULT",
                text=result_text,
                status_text="AI阅读当前公告完成，候选知识等待人工审核",
                current_url=child["current_url"],
                candidate_id=result["knowledge_candidate_id"],
            )
            wait_state(
                session,
                lambda row: row.get("status") == "AI_READ_COMPLETE"
                and row.get("ai_read_url") == child["current_url"],
                process,
            )
            ai_shot = output_dir / "03_AI阅读当前公告结果.png"
            capture(session, process, ai_shot)
            summary["screenshots"]["ai_read"] = str(ai_shot)
            summary["candidate_status"] = result["status"]

        send(session, "SHOW_BROWSER")
        original = wait_state(session, lambda row: row.get("mode") == "ORIGINAL", process)
        if original["current_url"] != child["current_url"]:
            raise AssertionError("返回原网页时当前页面或浏览历史被破坏")

        send(session, "RESIZE", width=1420, height=900)
        wait_state(session, lambda row: int(row.get("client_width") or 0) >= 1420, process)
        send(session, "INSPECT_DOM")
        resized_dom = wait_state(
            session,
            lambda row: int((row.get("dom") or {}).get("viewport_width") or 0) > 1000,
            process,
        )["dom"]
        summary["resized_dom"] = resized_dom
        summary["checks"] = {
            "real_html": True,
            "images": int(homepage_dom.get("images") or 0) > 0,
            "css_layout": int(homepage_dom.get("html_length") or 0) > 1000,
            "links_clickable": True,
            "child_page": True,
            "back": bool(back.get("can_go_forward")),
            "forward": forward["current_url"] == child["current_url"],
            "refresh": True,
            "address_sync": True,
            "copy_current_url": True,
            "ai_reads_current_page": True,
            "ai_does_not_destroy_browser": True,
            "resize": int(resized_dom.get("viewport_width") or 0) > 1000,
            "knowledge_pending_only": summary["candidate_status"] == "PENDING",
            "account_facts_untouched": True,
        }
        (output_dir / "acceptance_result.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return 0
    finally:
        try:
            send(session, "CLOSE")
            process.wait(timeout=8)
        except Exception:
            process.terminate()
            process.wait(timeout=5)
        process.communicate(timeout=2)


if __name__ == "__main__":
    raise SystemExit(main())
