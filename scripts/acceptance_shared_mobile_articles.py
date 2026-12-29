from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.knowledge_capture import parse_shared_content
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.web_capture import WebCaptureService


WECHAT_TEXT = "https://mp.weixin.qq.com/s/h4jNU6Nl3OYsbofEIrKZBw"
TOUTIAO_TEXT = (
    "【梦幻西游电脑版抓鬼全攻略（高效 + 省钱 + 稳拿奖励）】\n"
    "点击链接打开👉 https://m.toutiao.com/is/w6iEf8yDrCo/ "
    "w6iEf8yDrCo` W@m.DH :0pm Axw:/\n"
    "复制此条消息，打开「今日头条APP」或「今日头条极速版APP」后直接查看~"
)


def wait_state(session: Path, process: subprocess.Popen, predicate, timeout: float = 50.0) -> dict:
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
    folder = session / "commands"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{time.time_ns()}-{uuid.uuid4().hex}.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps({"action": action, **payload}, ensure_ascii=False), encoding="utf-8")
    temporary.replace(target)


def wait_request(session: Path, process: subprocess.Popen, action: str, timeout: float = 40.0) -> tuple[Path, dict]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for path in sorted((session / "requests").glob("*.json")):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if str(row.get("action") or "").upper() == action.upper():
                return path, row
        if process.poll() is not None:
            raise RuntimeError("WebView2在返回采集结果前退出")
        time.sleep(0.12)
    raise TimeoutError(f"未收到{action}请求")


def run_sample(name: str, shared_text: str, output: Path, repository: RuntimeKnowledgeRepository) -> dict:
    parsed = parse_shared_content(shared_text)
    if not parsed.get("detected"):
        raise AssertionError(f"{name}分享文本未识别")
    url = str(parsed["original_url"])
    sample_dir = output / name
    sample_dir.mkdir(parents=True, exist_ok=True)
    session = sample_dir / "webview_session"
    session.mkdir(parents=True, exist_ok=True)
    helper = SRC_ROOT / "mh_growth_assistant" / "webview2_host.py"
    process = subprocess.Popen(
        [sys.executable, str(helper), "--url", url, "--session-dir", str(session)],
        cwd=PROJECT_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    result = {
        "sample": name,
        "shared_text": shared_text,
        "parsed": parsed,
        "original_url": url,
        "resolved_url": "",
        "open_success": False,
        "dom_success": False,
        "capture_preview_success": False,
        "fallback_required": "",
    }
    try:
        loaded = wait_state(
            session, process,
            lambda row: row.get("status") in {"LOADED", "FAILED"},
            timeout=55,
        )
        result["runtime_version"] = loaded.get("runtime_version")
        result["load_state"] = loaded
        result["resolved_url"] = str(loaded.get("current_url") or url)
        if loaded.get("status") == "FAILED":
            result["failure_reason"] = str(loaded.get("error") or "网页加载失败")
            result["fallback_required"] = "请使用外部浏览器或上传手机长截图"
            return result
        result["open_success"] = True
        send(session, "SHOW_BROWSER")
        send(session, "RESIZE", width=1080, height=790)
        wait_state(
            session, process,
            lambda row: row.get("mode") == "ORIGINAL" and int(row.get("client_width") or 0) >= 1000,
            timeout=20,
        )
        # Give script-rendered article pages time to settle and redirect.
        time.sleep(4.0)
        inspected_before = Path(session / "state.json").stat().st_mtime_ns
        send(session, "INSPECT_DOM")
        inspected = wait_state(
            session, process,
            lambda row: bool(row.get("dom"))
            and (session / "state.json").stat().st_mtime_ns > inspected_before,
            timeout=25,
        )
        dom_info = dict(inspected.get("dom") or {})
        result["resolved_url"] = str(dom_info.get("url") or inspected.get("current_url") or result["resolved_url"])
        result["dom"] = dom_info
        result["dom_success"] = int(dom_info.get("html_length") or 0) >= 500

        screenshot = sample_dir / f"{name}_真实网页.png"
        send(session, "CAPTURE_WINDOW", path=str(screenshot))
        wait_state(session, process, lambda row: row.get("screenshot") == str(screenshot), timeout=25)
        result["screenshot"] = str(screenshot) if screenshot.is_file() else ""

        send(session, "START_CAPTURE", capture_method="PAGE_READ", content_scope="FULL")
        request_path, request = wait_request(session, process, "CAPTURE_PROCESS", timeout=45)
        payload = dict(request.get("payload") or {})
        payload["original_url"] = url
        payload["resolved_url"] = str(payload.get("current_url") or result["resolved_url"])
        payload["source_name"] = str(parsed.get("platform_name") or name)
        payload["source_level"] = "C"
        result["capture_payload_metrics"] = {
            "title": payload.get("page_title") or "",
            "paragraph_count": len((payload.get("dom") or {}).get("paragraphs") or []),
            "image_count": len((payload.get("dom") or {}).get("images") or []),
            "table_count": len((payload.get("dom") or {}).get("tables") or []),
            "author": (payload.get("dom") or {}).get("author") or "",
            "publisher": (payload.get("dom") or {}).get("publisher") or "",
            "published_at": (payload.get("dom") or {}).get("published_at") or "",
            "text_length": int((payload.get("dom") or {}).get("text_length") or 0),
        }
        service = WebCaptureService(repository, output / "isolated_capture_assets")
        try:
            preview = service.ingest_capture(payload)
        except Exception as exc:
            result["failure_reason"] = f"DOM整篇预览失败：{exc}"
            result["fallback_required"] = "指定正文区域 → 区域长截图 → AI视觉识别 → 用户手机长截图"
            return result
        finally:
            try:
                request_path.unlink()
            except OSError:
                pass
        item = preview["items"][0] if preview.get("items") else {}
        structured = dict(item.get("structured_payload") or {})
        result.update(
            capture_preview_success=bool(item),
            main_document_count=int(preview.get("knowledge_count") or 0),
            chunk_count=len(structured.get("chunks") or []),
            section_count=len(structured.get("sections") or []),
            image_count=int(preview.get("image_count") or 0),
            screenshot_exists=bool(preview.get("screenshot_exists")),
            review_unit=structured.get("review_unit") or "",
            preview_title=item.get("title") or "",
            content_length=len(str(item.get("original_text") or "")),
            preview_original_url=structured.get("original_url") or "",
            preview_resolved_url=structured.get("resolved_url") or "",
            source_adapter=structured.get("content_source_adapter") or "",
            source_level=preview.get("source_level") or "",
            review_clicks_required=1,
            formal_knowledge_written=False,
        )
        submitted = service.submit_for_review(str(preview["capture_id"]))
        candidate_id = int(submitted["items"][0]["knowledge_candidate_id"])
        repository.review_knowledge_candidate(
            candidate_id,
            decision="CONFIRM",
            note="隔离验收环境：模拟用户一次点击整篇审核",
        )
        reopened = RuntimeKnowledgeRepository(repository.database_path)
        query = "抓鬼 攻略"
        hits = reopened.search_knowledge_documents(query, limit=5)
        result.update(
            isolated_candidate_id=candidate_id,
            isolated_review_status="CONFIRMED",
            isolated_reopen_search_query=query,
            isolated_reopen_search_hits=len(hits),
            isolated_reopen_search_documents=[
                {
                    "document_id": row.get("document_id"),
                    "title": row.get("document_title"),
                    "source_url": row.get("source_url"),
                }
                for row in hits
            ],
            formal_knowledge_written=False,
        )
        return result
    except Exception as exc:
        result["failure_reason"] = f"{type(exc).__name__}: {exc}"
        result["fallback_required"] = "WebView2 → DOM → 指定区域 → 长截图 → 用户手机截图"
        return result
    finally:
        if process.poll() is None:
            try:
                send(session, "CLOSE")
                process.wait(timeout=5)
            except Exception:
                process.terminate()
        stdout, stderr = process.communicate(timeout=3)
        result["process_stdout"] = stdout[-2000:]
        result["process_stderr"] = stderr[-4000:]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    isolated = output / "isolated_test_environment"
    isolated.mkdir(parents=True, exist_ok=True)
    repository = RuntimeKnowledgeRepository(isolated / "runtime.sqlite3")
    results = [
        run_sample("微信公众号", WECHAT_TEXT, output, repository),
        run_sample("今日头条", TOUTIAO_TEXT, output, repository),
    ]
    report = {
        "environment": "ISOLATED_TEST_ONLY",
        "formal_knowledge_written": False,
        "results": results,
    }
    (output / "shared_article_acceptance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    sys.stdout.write(json.dumps(report, ensure_ascii=True, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
