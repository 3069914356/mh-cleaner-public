from __future__ import annotations

"""Trusted Tk controller for the isolated native WebView2 browser window."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

from .web_learning import WebKnowledgeLearningService
from .web_capture import WebCaptureService, format_capture_preview, stitch_viewport_images


CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200


def check_browser_runtime(helper_path: Path, executable: Path | None = None) -> dict[str, Any]:
    """Run WebView2 preflight with the exact Python used by the formal app."""

    python_executable = Path(executable or sys.executable)
    if os.name == "nt" and python_executable.name.lower() == "pythonw.exe":
        console_python = python_executable.with_name("python.exe")
        if console_python.is_file():
            python_executable = console_python
    helper_path = Path(helper_path).resolve()
    packaged_helper = helper_path.suffix.lower() == ".exe"
    result_file: Path | None = None
    if packaged_helper:
        result_file = helper_path.parent / f".runtime-check-{uuid.uuid4().hex}.json"
        command = [str(helper_path), "--runtime-check", "--result-file", str(result_file)]
    else:
        command = [str(python_executable), str(helper_path), "--runtime-check"]
    try:
        completed = subprocess.run(
            command,
            cwd=helper_path.parent if packaged_helper else helper_path.parents[2],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
        if result_file is not None and result_file.is_file():
            result = json.loads(result_file.read_text(encoding="utf-8"))
            result_file.unlink(missing_ok=True)
            if isinstance(result, dict):
                return result
        if lines:
            result = json.loads(lines[-1])
            if isinstance(result, dict):
                return result
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        technical_error = f"{type(exc).__name__}: {exc}"
    else:
        technical_error = (completed.stderr or completed.stdout or "runtime check failed").strip()
    return {
        "ok": False,
        "python_executable": str(python_executable),
        "message": "内置浏览器运行组件检查失败，暂时无法启动原网页浏览。",
        "technical_error": technical_error,
    }


class InternalWebBrowser(tk.Toplevel):
    """Launch and supervise one complete native WebView2 browser window.

    This Toplevel is intentionally hidden: the visible window is the native
    WinForms browser containing the toolbar, address bar, real WebView2 surface,
    and AI-reading side panel.  There is no fake text-mode browser fallback.
    """

    def __init__(
        self,
        parent: tk.Misc,
        *,
        initial_url: str,
        learning_service: WebKnowledgeLearningService,
        runtime_repository,
        submit_background: Callable[..., None],
        trust_level: str = "C",
        category: str = "",
        source_name: str = "",
        on_candidate_created: Callable[[], None] | None = None,
        auto_capture_page: bool = False,
    ):
        super().__init__(parent)
        self.withdraw()
        self.parent_app = parent
        self.learning_service = learning_service
        self.runtime_repository = runtime_repository
        self.submit_background = submit_background
        self.trust_level = str(trust_level or "C").upper()
        self.category = str(category or "")
        self.source_name = str(source_name or "")
        self.on_candidate_created = on_candidate_created
        self.auto_capture_page = bool(auto_capture_page)
        self._auto_capture_started = False
        self.original_url = str(initial_url or "").strip()
        self.current_url = self.original_url
        self.parent_url = ""
        self.browser_process: subprocess.Popen | None = None
        self.session_dir = Path(tempfile.mkdtemp(prefix="mh-webview2-"))
        self.command_dir = self.session_dir / "commands"
        self.request_dir = self.session_dir / "requests"
        self.command_dir.mkdir(parents=True, exist_ok=True)
        self.request_dir.mkdir(parents=True, exist_ok=True)
        self._closing = False
        self._runtime_ready = False
        self._ai_read_running = False
        self._capture_running = False
        self._capture_service = WebCaptureService(runtime_repository)
        self._reported_failure = ""
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._begin_browser_startup()

    @property
    def helper_path(self) -> Path:
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().with_name("梦幻助手WebView2.exe")
        return Path(__file__).resolve().with_name("webview2_host.py")

    def _begin_browser_startup(self) -> None:
        def done(result: Mapping[str, Any]) -> None:
            if self._closing or not self.winfo_exists():
                return
            if not bool(result.get("ok")):
                self._show_browser_unavailable(
                    str(result.get("message") or "内置浏览器运行组件缺失。")
                )
                return
            self._runtime_ready = True
            self._start_browser_process()
            self.after(150, self._poll_browser)

        def failed(_error: Exception) -> None:
            if not self._closing and self.winfo_exists():
                self._show_browser_unavailable(
                    "内置浏览器运行组件检查失败，暂时无法启动原网页浏览。"
                )

        self.submit_background(lambda: check_browser_runtime(self.helper_path), done, failed)

    def _show_browser_unavailable(self, message: str) -> None:
        use_external = messagebox.askyesno(
            "内置浏览器暂时不可用",
            f"{message}\n\n是否使用系统浏览器打开当前网址？",
            parent=self.parent_app,
        )
        if use_external:
            try:
                os.startfile(self.current_url)  # type: ignore[attr-defined]
            except Exception as exc:
                messagebox.showerror("外部浏览器打开失败", str(exc), parent=self.parent_app)
        self.close()

    def _start_browser_process(self) -> None:
        if not self._runtime_ready:
            return
        if self.browser_process is not None and self.browser_process.poll() is None:
            return
        packaged_helper = self.helper_path.suffix.lower() == ".exe"
        executable = self.helper_path if packaged_helper else Path(sys.executable)
        pythonw = executable.with_name("pythonw.exe")
        if not packaged_helper and os.name == "nt" and pythonw.is_file():
            executable = pythonw
        creationflags = CREATE_NEW_PROCESS_GROUP
        if os.name == "nt":
            creationflags |= CREATE_NO_WINDOW
        command = [str(executable)]
        if not packaged_helper:
            command.append(str(self.helper_path))
        command.extend([
            "--url", self.original_url,
            "--session-dir", str(self.session_dir),
        ])
        self.browser_process = subprocess.Popen(
            command,
            cwd=self.helper_path.parent if packaged_helper else Path(__file__).resolve().parents[2],
            close_fds=True,
            creationflags=creationflags,
        )

    def _write_command(self, payload: Mapping[str, Any]) -> None:
        path = self.command_dir / f"{time.time_ns()}-{uuid.uuid4().hex}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(dict(payload), ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, path)

    def _send_command(self, action: str, **payload: Any) -> None:
        if not self._runtime_ready:
            return
        self._start_browser_process()
        self._write_command({"action": action, **payload})

    def show_original_mode(self) -> None:
        self._send_command("SHOW_BROWSER")

    def navigate(self, url: str) -> None:
        value = str(url or "").strip()
        if value:
            self._send_command("NAVIGATE", url=value)

    def refresh(self) -> None:
        self._send_command("REFRESH")

    def copy_current_url(self) -> None:
        self._send_command("COPY_URL")

    def ai_analyze(self) -> None:
        self._send_command("AI_READ")

    def start_smart_capture(self, capture_method: str, content_scope: str = "FULL") -> None:
        """Start one of the five WebView2 capture modes without blocking Tk."""

        self._send_command(
            "START_CAPTURE",
            capture_method=str(capture_method or "PAGE_READ").upper(),
            content_scope=str(content_scope or "FULL").upper(),
        )

    @staticmethod
    def _format_ai_result(result: Mapping[str, Any]) -> str:
        core = "\n".join(f"• {row}" for row in result.get("core_content") or [])
        impacts = "\n".join(f"• {row}" for row in result.get("impact_analysis") or [])
        return (
            f"标题\n{result.get('title') or '未命名网页'}\n\n"
            f"当前页面\n{result.get('subpage_url') or ''}\n\n"
            f"来源等级\n{result.get('source_trust_level') or 'C'}\n\n"
            f"核心内容\n{core or '• 未提取到可确认要点'}\n\n"
            f"影响分析\n{impacts or '• 需要人工判断'}\n\n"
            f"候选知识 #{result.get('knowledge_candidate_id')}\n"
            "状态：待人工审核，不会自动进入正式知识库，也不会修改账号事实。"
        )

    def _handle_ai_request(self, request: Mapping[str, Any]) -> None:
        if self._ai_read_running:
            return
        self._ai_read_running = True
        self.current_url = str(request.get("current_url") or self.current_url)
        self.parent_url = str(request.get("parent_url") or self.parent_url)
        title = str(request.get("title") or "")
        content_text = str(request.get("content_text") or "")

        def done(result: Mapping[str, Any]) -> None:
            self._ai_read_running = False
            self._send_command(
                "SHOW_AI_RESULT",
                text=self._format_ai_result(result),
                status_text=f"AI阅读完成，候选知识 #{result.get('knowledge_candidate_id')} 等待人工审核",
                current_url=str(result.get("subpage_url") or self.current_url),
                candidate_id=result.get("knowledge_candidate_id"),
            )
            if self.on_candidate_created is not None:
                self.on_candidate_created()

        def failed(error: Exception) -> None:
            self._ai_read_running = False
            self._send_command(
                "SHOW_AI_RESULT",
                text=(
                    "AI阅读当前页面失败\n\n"
                    f"当前页面：{self.current_url}\n"
                    f"原因：{error}\n\n"
                    "原网页及其浏览历史没有受到影响；没有写入任何候选知识。"
                ),
                status_text=f"AI阅读失败：{error}",
                current_url=self.current_url,
            )

        self.submit_background(
            lambda: self.learning_service.read_rendered_page(
                self.current_url,
                title=title,
                content_text=content_text,
                target_library="GUIDE",
                source_trust_level=self.trust_level,
                category=self.category,
                origin_url=self.original_url,
                parent_url=self.parent_url,
            ),
            done,
            failed,
        )

    @staticmethod
    def _format_submit_result(result: Mapping[str, Any]) -> str:
        return (
            "网页采集已提交知识审核\n\n"
            f"新增待审核：{int(result.get('submitted') or 0)} 条\n"
            f"完全重复：{int(result.get('duplicates') or 0)} 条\n"
            f"发现冲突：{int(result.get('conflicts') or 0)} 条\n\n"
            "当前仍只是候选知识。请到“网址/知识审核”确认后，AI才会把它作为正式长期记忆。\n"
            "本次操作没有修改任何账号事实、资产、投资或价格数据。"
        )

    @staticmethod
    def _apply_ocr_fallback(payload: dict[str, Any]) -> dict[str, Any]:
        """Use OCR only when the DOM has no reliable readable text.

        DOM remains the primary source.  OCR output is marked explicitly and
        stays inside the same temporary capture/review path.
        """

        dom = dict(payload.get("dom") or {})
        text = "\n".join(str(value or "") for value in (dom.get("paragraphs") or []))
        text += "\n" + "\n".join(
            str(row.get("text") or "") if isinstance(row, Mapping) else str(row or "")
            for row in (dom.get("headings") or [])
        )
        canvas_like = bool(dom.get("canvas_count")) and len(text.strip()) < 80
        if (
            str(payload.get("capture_method") or "").upper() == "REGION_READ"
            and str(dom.get("extraction_strategy") or "") == "REGION_DOM_EXACT"
            and str(dom.get("raw_selected_text") or "").strip()
        ):
            # A short selected label/table cell is still a valid exact DOM
            # result.  Do not dilute it with OCR or surrounding page pixels.
            payload["dom"] = dom
            return payload
        if len(text.strip()) >= 40 and not canvas_like:
            dom.setdefault("extraction_strategy", "DOM_PRIMARY")
            payload["dom"] = dom
            return payload
        screenshot_paths = [
            Path(str(row.get("path") or ""))
            for row in (payload.get("screenshots") or [])
            if Path(str(row.get("path") or "")).is_file()
        ]
        if not screenshot_paths:
            dom.setdefault("extraction_strategy", "DOM_PRIMARY_NO_SCREENSHOT_FALLBACK")
            payload["dom"] = dom
            return payload
        try:
            from .chat_attachments import ChatAttachmentService

            reader = ChatAttachmentService()
            ocr_rows, confidences, warnings = [], [], []
            for path in screenshot_paths[:3]:
                result = reader.load_path(path)
                if result.content:
                    ocr_rows.append(result.content)
                if result.confidence is not None:
                    confidences.append(float(result.confidence))
                warnings.extend(result.warnings)
            if ocr_rows:
                dom["paragraphs"] = list(dom.get("paragraphs") or []) + ocr_rows
                if str(payload.get("capture_method") or "").upper() == "REGION_READ":
                    existing = str(dom.get("raw_selected_text") or "").strip()
                    dom["raw_selected_text"] = "\n".join(
                        value for value in (existing, *ocr_rows) if value
                    )
                    diagnostics = dict(dom.get("selection_diagnostics") or {})
                    diagnostics["ocr_region_only"] = True
                    diagnostics["actual_read_chars"] = len(dom["raw_selected_text"])
                    diagnostics["ai_input_text"] = dom["raw_selected_text"][:20000]
                    dom["selection_diagnostics"] = diagnostics
                    dom["region_notice"] = "未能定位网页区域，已切换图片识别模式。"
                dom["ocr_fallback"] = {
                    "used": True,
                    "confidence": sum(confidences) / len(confidences) if confidences else None,
                    "warnings": warnings,
                    "requires_review": True,
                }
                dom["extraction_strategy"] = "DOM_WITH_OCR_FALLBACK"
            else:
                dom["extraction_strategy"] = "OCR_FALLBACK_NO_TEXT"
                dom["ocr_fallback"] = {"used": True, "warnings": warnings, "requires_review": True}
        except Exception as exc:
            dom["extraction_strategy"] = "OCR_FALLBACK_FAILED"
            dom["ocr_fallback"] = {"used": False, "error": f"{type(exc).__name__}: {exc}"}
        payload["dom"] = dom
        return payload

    def _handle_capture_process(self, request: Mapping[str, Any]) -> None:
        if self._capture_running:
            self._send_command(
                "SHOW_CAPTURE_MESSAGE",
                status_text="已有网页采集正在后台处理，请稍候。",
                state="CAPTURE_PROCESSING",
            )
            return
        self._capture_running = True
        payload = dict(request.get("payload") or {})
        payload.setdefault("source_level", self.trust_level)
        payload.setdefault("source_name", self.source_name or self.category or "网页智能采集")
        payload.setdefault("original_url", self.original_url)
        payload.setdefault("resolved_url", str(payload.get("current_url") or self.current_url))

        def done(preview: Mapping[str, Any]) -> None:
            self._capture_running = False
            self._send_command(
                "SHOW_CAPTURE_RESULT",
                capture_id=str(preview.get("capture_id") or ""),
                text=format_capture_preview(preview),
                artifacts=list(preview.get("artifacts") or []),
                images=list(preview.get("images") or []),
                related_links=list((payload.get("dom") or {}).get("related_links") or []),
            )

        def failed(error: Exception) -> None:
            self._capture_running = False
            self._send_command(
                "SHOW_CAPTURE_MESSAGE",
                text=f"网页采集处理失败\n\n原因：{error}\n\n未写入知识库，也没有修改账号事实。",
                status_text=f"网页采集处理失败：{error}",
                state="FAILED",
            )

        self.submit_background(
            lambda: self._capture_service.ingest_capture(self._apply_ocr_fallback(payload)), done, failed
        )

    def _handle_capture_stitch(self, request: Mapping[str, Any]) -> None:
        if self._capture_running:
            self._send_command("SHOW_CAPTURE_MESSAGE", status_text="已有采集正在处理，请稍候。")
            return
        self._capture_running = True
        payload = dict(request.get("payload") or {})
        payload.setdefault("source_level", self.trust_level)
        payload.setdefault("source_name", self.source_name or self.category or "网页智能采集")
        payload.setdefault("original_url", self.original_url)
        payload.setdefault("resolved_url", str(payload.get("current_url") or self.current_url))

        def work() -> Mapping[str, Any]:
            capture_id = str(payload.get("capture_id") or uuid.uuid4().hex)
            frame_paths = [Path(str(value)) for value in (payload.get("frame_paths") or [])]
            if not frame_paths or any(not path.is_file() for path in frame_paths):
                raise ValueError("长截图临时分屏不完整")
            geometry = dict(payload.get("geometry") or {})
            method = str(payload.get("capture_method") or "")
            crop_box = None
            if method == "REGION_LONG_SCREENSHOT":
                crop = dict(geometry.get("crop_rect") or {})
                if int(crop.get("width") or 0) > 0 and int(crop.get("height") or 0) > 0:
                    # The host calculates this rectangle after mapping the
                    # user's page coordinates to the actual window or nested
                    # scroll container. Every frame is cropped to exactly the
                    # same visible band before scroll-delta stitching.
                    crop_box = {
                        "left": max(0, int(crop.get("x") or 0)),
                        "top": max(0, int(crop.get("y") or 0)),
                        "width": max(1, int(crop.get("width") or 1)),
                        "height": max(1, int(crop.get("height") or 1)),
                    }
            output = frame_paths[0].parent / "long-capture.png"
            parts = stitch_viewport_images(
                frame_paths,
                output,
                scroll_positions=[int(value) for value in (payload.get("scroll_positions") or [])],
                crop_box=crop_box,
            )
            payload["screenshots"] = [
                {
                    "path": str(path),
                    "type": "LONG_SCREENSHOT",
                    "part": index + 1,
                    "parts": len(parts),
                    "source_frames": len(frame_paths),
                    "stitch_strategy": "SCROLL_DELTA_WITH_VISUAL_OVERLAP",
                }
                for index, path in enumerate(parts)
            ]
            payload["scroll_positions"] = list(payload.get("scroll_positions") or [])
            return self._capture_service.ingest_capture(self._apply_ocr_fallback(payload))

        def done(preview: Mapping[str, Any]) -> None:
            self._capture_running = False
            self._send_command(
                "SHOW_CAPTURE_RESULT",
                capture_id=str(preview.get("capture_id") or ""),
                text=format_capture_preview(preview),
                artifacts=list(preview.get("artifacts") or []),
                images=list(preview.get("images") or []),
                related_links=list((payload.get("dom") or {}).get("related_links") or []),
            )

        def failed(error: Exception) -> None:
            self._capture_running = False
            self._send_command(
                "SHOW_CAPTURE_MESSAGE",
                text=f"长截图拼接失败\n\n原因：{error}\n\n临时内容没有进入知识库。",
                status_text=f"长截图拼接失败：{error}",
                state="FAILED",
            )

        self.submit_background(work, done, failed)

    def _handle_capture_submit(self, request: Mapping[str, Any]) -> None:
        capture_id = str(request.get("capture_id") or "")
        if not capture_id:
            return

        def done(result: Mapping[str, Any]) -> None:
            self._send_command(
                "SHOW_CAPTURE_MESSAGE",
                text=self._format_submit_result(result),
                status_text="网页采集已提交候选知识审核；尚未进入正式AI记忆。",
                state="CAPTURE_PENDING_REVIEW",
            )
            if self.on_candidate_created is not None:
                self.on_candidate_created()

        self.submit_background(
            lambda: self._capture_service.submit_for_review(capture_id),
            done,
            lambda error: self._send_command(
                "SHOW_CAPTURE_MESSAGE",
                text=f"提交审核失败\n\n原因：{error}",
                status_text=f"提交审核失败：{error}",
                state="FAILED",
            ),
        )

    def _handle_capture_ai(self, request: Mapping[str, Any]) -> None:
        capture_id = str(request.get("capture_id") or "")

        def work() -> str:
            preview = self._capture_service.preview(capture_id)
            rows = []
            for item in preview.get("items") or []:
                rows.append(
                    f"- {item.get('title') or '未命名'}：{item.get('structured_summary') or '无摘要'}"
                )
            return (
                "采集内容交叉核对\n\n"
                f"共整理 {preview.get('knowledge_count') or 0} 篇主知识文档；用户按整篇审核。\n"
                f"DOM文字段 {preview.get('text_count') or 0}，图片 {preview.get('image_count') or 0}，表格 {preview.get('table_count') or 0}。\n\n"
                + "\n".join(rows[:30])
                + "\n\n当前为临时分析，不会自动写入正式知识或账号事实。"
            )

        self.submit_background(
            work,
            lambda text: self._send_command(
                "SHOW_CAPTURE_MESSAGE", text=text, status_text="采集内容交叉核对完成", state="CAPTURE_PREVIEW"
            ),
            lambda error: self._send_command(
                "SHOW_CAPTURE_MESSAGE", text=f"AI识别失败：{error}", status_text=f"AI识别失败：{error}", state="FAILED"
            ),
        )

    def _handle_capture_split_sections(self, request: Mapping[str, Any]) -> None:
        capture_id = str(request.get("capture_id") or "")

        def done(preview: Mapping[str, Any]) -> None:
            self._send_command(
                "SHOW_CAPTURE_RESULT",
                capture_id=str(preview.get("capture_id") or capture_id),
                text=format_capture_preview(preview),
                artifacts=list(preview.get("artifacts") or []),
                images=list(preview.get("images") or []),
                related_links=[],
            )

        self.submit_background(
            lambda: self._capture_service.split_preview_by_sections(capture_id),
            done,
            lambda error: self._send_command(
                "SHOW_CAPTURE_MESSAGE", text=f"按章节拆分失败：{error}",
                status_text=f"按章节拆分失败：{error}", state="FAILED",
            ),
        )

    def _handle_capture_template(self, request: Mapping[str, Any]) -> None:
        capture_id = str(request.get("capture_id") or "")
        name = str(request.get("name") or "网页采集模板")
        self.submit_background(
            lambda: self._capture_service.save_template(capture_id, name),
            lambda template_id: self._send_command(
                "SHOW_CAPTURE_MESSAGE",
                status_text=f"采集模板已保存（#{template_id}）",
                state="CAPTURE_PREVIEW",
            ),
            lambda error: self._send_command(
                "SHOW_CAPTURE_MESSAGE", status_text=f"模板保存失败：{error}", state="FAILED"
            ),
        )

    def _domain_capture_templates(self, current_url: str) -> tuple[str, list[dict[str, Any]]]:
        """Return only exact-domain templates; never cross-apply selectors."""

        domain = str(urlparse(str(current_url or "")).hostname or "").casefold()
        if not domain:
            return "", []
        rows = self.runtime_repository.list_web_capture_templates(domain)
        return domain, [
            dict(row)
            for row in rows
            if str(row.get("source_domain") or "").casefold() == domain
            and str(row.get("dom_selector") or "").strip()
        ]

    def _handle_capture_list_templates(self, request: Mapping[str, Any]) -> None:
        current_url = str(request.get("current_url") or self.current_url)

        def work() -> tuple[str, list[dict[str, Any]]]:
            return self._domain_capture_templates(current_url)

        self.submit_background(
            work,
            lambda result: self._send_command(
                "SHOW_CAPTURE_TEMPLATES",
                source_domain=result[0],
                templates=result[1],
            ),
            lambda error: self._send_command(
                "SHOW_CAPTURE_MESSAGE",
                status_text=f"读取采集模板失败：{error}",
                state="FAILED",
            ),
        )

    def _poll_browser(self) -> None:
        if self._closing or not self.winfo_exists():
            return
        state_path = self.session_dir / "state.json"
        state: dict[str, Any] = {}
        if state_path.is_file():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if state.get("current_url"):
                    self.current_url = str(state["current_url"])
                    self.parent_url = str(state.get("parent_url") or self.parent_url)
                if (
                    self.auto_capture_page and not self._auto_capture_started
                    and state.get("status") == "LOADED" and self.current_url
                ):
                    self._auto_capture_started = True
                    self.after(1200, lambda: self.start_smart_capture("PAGE_READ", "FULL"))
                if state.get("status") == "FAILED" and state.get("error"):
                    error = str(state["error"])
                    if error != self._reported_failure:
                        self._reported_failure = error
                        self._show_browser_unavailable(error)
                        return
            except (OSError, json.JSONDecodeError):
                pass
        for request_path in sorted(self.request_dir.glob("*.json")):
            try:
                request = json.loads(request_path.read_text(encoding="utf-8"))
                action = str(request.get("action") or "").upper()
                if action == "AI_READ":
                    self._handle_ai_request(request)
                elif action == "CAPTURE_PROCESS":
                    self._handle_capture_process(request)
                elif action == "CAPTURE_STITCH":
                    self._handle_capture_stitch(request)
                elif action == "CAPTURE_SUBMIT":
                    self._handle_capture_submit(request)
                elif action == "CAPTURE_AI":
                    self._handle_capture_ai(request)
                elif action == "CAPTURE_SPLIT_SECTIONS":
                    self._handle_capture_split_sections(request)
                elif action == "CAPTURE_SAVE_TEMPLATE":
                    self._handle_capture_template(request)
                elif action == "CAPTURE_LIST_TEMPLATES":
                    self._handle_capture_list_templates(request)
            finally:
                try:
                    request_path.unlink()
                except OSError:
                    pass
        if self.browser_process is not None and self.browser_process.poll() is not None:
            if state.get("status") == "CLOSED":
                self.close()
                return
            if state.get("status") not in {"CLOSED", "FAILED"} and not self._reported_failure:
                self._reported_failure = "内置浏览器进程意外结束"
                messagebox.showerror("内置浏览器错误", self._reported_failure, parent=self.parent_app)
        self.after(200, self._poll_browser)

    def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            if self.browser_process is not None and self.browser_process.poll() is None:
                self._write_command({"action": "CLOSE"})
                try:
                    self.browser_process.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    self.browser_process.terminate()
        finally:
            shutil.rmtree(self.session_dir, ignore_errors=True)
            if self.winfo_exists():
                self.destroy()

    def _on_destroy(self, event) -> None:
        if event.widget is self and not self._closing:
            self.close()
