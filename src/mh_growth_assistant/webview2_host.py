from __future__ import annotations

"""Native Microsoft Edge WebView2 browser window for the assistant.

The complete browser chrome and the real WebView2 control live in one native
WinForms window.  Remote pages receive no Python/database bridge.  AI reading
extracts only the title and visible text of the *current* rendered page and
passes that inert data to the trusted parent process through session files.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

SRC_ROOT = Path(__file__).resolve().parents[1]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.ad_block_rules import (
    is_blocked_ad_url,
    is_whitelisted_url,
    load_ad_block_rules,
)
from mh_growth_assistant.web_capture_scripts import (
    LONG_CAPTURE_RESTORE_SCRIPT,
    SELECTION_STATE_SCRIPT,
    extract_structure_script,
    long_capture_geometry_script,
    long_capture_scroll_script,
    selection_script,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    try:
        for attempt in range(8):
            try:
                os.replace(temporary, path)
                return
            except PermissionError:
                if attempt >= 7:
                    raise
                # A read-only controller poll can briefly hold state.json on
                # Windows. Retrying a bounded number of times prevents a benign
                # read/replace race from terminating the browser host.
                time.sleep(0.015 * (attempt + 1))
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _load_webview2():
    """Load the WebView2 SDK bundled with pywebview and verify the runtime."""

    import clr
    from webview.util import interop_dll_path

    clr.AddReference("System")
    clr.AddReference("System.Drawing")
    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Threading")
    clr.AddReference(interop_dll_path("Microsoft.Web.WebView2.Core.dll"))
    clr.AddReference(interop_dll_path("Microsoft.Web.WebView2.WinForms.dll"))
    for platform in ("win-arm64", "win-x64", "win-x86"):
        os.environ["PATH"] += os.pathsep + interop_dll_path(platform)

    import System.Windows.Forms as WinForms
    from Microsoft.Web.WebView2.Core import CoreWebView2Environment
    from Microsoft.Web.WebView2.WinForms import CoreWebView2CreationProperties, WebView2
    from System import Action, String, Uri
    from System.Drawing import Bitmap, Font, FontStyle, Graphics, Image, Point, Size
    from System.Drawing.Imaging import ImageFormat
    from System.Threading import ApartmentState, Thread, ThreadStart
    from System.Threading.Tasks import Task, TaskScheduler

    runtime_version = str(CoreWebView2Environment.GetAvailableBrowserVersionString() or "")
    if not runtime_version:
        raise RuntimeError("未检测到 Microsoft Edge WebView2 Runtime，暂时无法使用内置原网页浏览。")
    return {
        "WinForms": WinForms,
        "WebView2": WebView2,
        "CreationProperties": CoreWebView2CreationProperties,
        "Action": Action,
        "String": String,
        "Uri": Uri,
        "Bitmap": Bitmap,
        "Font": Font,
        "FontStyle": FontStyle,
        "Graphics": Graphics,
        "Point": Point,
        "Size": Size,
        "ImageFormat": ImageFormat,
        "Image": Image,
        "ApartmentState": ApartmentState,
        "Thread": Thread,
        "ThreadStart": ThreadStart,
        "Task": Task,
        "TaskScheduler": TaskScheduler,
        "runtime_version": runtime_version,
    }


def _friendly_runtime_error(exc: BaseException) -> str:
    """Translate browser dependency failures into an actionable Chinese error."""

    missing_name = str(getattr(exc, "name", "") or "").lower()
    detail = str(exc or "").lower()
    if missing_name == "clr" or "no module named 'clr'" in detail:
        return (
            "内置浏览器运行组件缺失（pythonnet/clr），暂时无法启动原网页浏览。"
            "请使用项目正式运行环境启动助手。"
        )
    if missing_name == "webview" or "no module named 'webview'" in detail:
        return "内置浏览器运行组件缺失（pywebview/WebView2 SDK），暂时无法启动原网页浏览。"
    if "webview2 runtime" in detail:
        return "未检测到 Microsoft Edge WebView2 Runtime，暂时无法使用内置原网页浏览。"
    if "coreclr" in detail or ".net" in detail or "system." in detail:
        return "内置浏览器所需的 .NET 运行环境无法加载，暂时无法启动原网页浏览。"
    return "内置浏览器运行组件初始化失败，暂时无法启动原网页浏览。"


def runtime_diagnostics() -> dict:
    """Check the exact Python/.NET/WebView2 environment used by the host."""

    payload = {
        "ok": False,
        "python_executable": str(Path(sys.executable).resolve()),
        "python_version": sys.version.split()[0],
        "process_bits": 64 if sys.maxsize > 2**32 else 32,
        "pythonnet": False,
        "dotnet_runtime": "",
        "webview2_runtime": "",
        "message": "",
        "technical_error": "",
    }
    try:
        dotnet = _load_webview2()
        import System

        payload.update(
            {
                "ok": True,
                "pythonnet": True,
                "dotnet_runtime": str(System.Runtime.InteropServices.RuntimeInformation.FrameworkDescription),
                "webview2_runtime": str(dotnet["runtime_version"]),
                "message": "内置浏览器运行环境检查通过。",
            }
        )
    except BaseException as exc:
        payload["message"] = _friendly_runtime_error(exc)
        payload["technical_error"] = f"{type(exc).__name__}: {exc}"
    return payload


class BrowserHost:
    def __init__(self, initial_url: str, session_dir: Path):
        self.initial_url = str(initial_url)
        self.session_dir = Path(session_dir).resolve()
        self.state_path = self.session_dir / "state.json"
        self.command_dir = self.session_dir / "commands"
        self.request_dir = self.session_dir / "requests"
        # Keep WebView2's own browser profile outside the controller's short-lived
        # IPC directory.  Edge background processes can retain metrics files for
        # a moment after the window closes; separating them prevents false cleanup
        # failures and also makes subsequent browser launches faster.
        local_app_data = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())
        self.user_data_dir = local_app_data / "MHAccountInvestmentAssistant" / "WebView2"
        self.current_url = self.initial_url
        self.previous_url = ""
        self.runtime_version = ""
        self.dotnet = None
        self.form = None
        self.webview = None
        self.address_box = None
        self.back_button = None
        self.forward_button = None
        self.original_button = None
        self.ai_button = None
        self.copy_button = None
        self.refresh_button = None
        self.go_button = None
        self.external_button = None
        self.ad_toggle_button = None
        self.clean_popup_button = None
        self.smart_capture_button = None
        self.status_label = None
        self.splitter = None
        self.ai_result_box = None
        self.copy_result_button = None
        self.result_title = None
        self.capture_action_panel = None
        self.capture_submit_button = None
        self.capture_split_button = None
        self.capture_save_image_button = None
        self.capture_copy_image_button = None
        self.capture_ai_button = None
        self.capture_template_button = None
        self.capture_use_template_button = None
        self.capture_subpages_button = None
        self.capture_retry_button = None
        self.capture_progress_panel = None
        self.capture_progress_label = None
        self.capture_progress_bar = None
        self.capture_pause_button = None
        self.capture_cancel_button = None
        self.command_timer = None
        self.scheduler = None
        self._ready = False
        self._closing = False
        self._navigation_started_at = 0.0
        self._navigation_watchdog_running = False
        self._last_links: list[dict] | None = None
        self._last_clipboard_url = ""
        self.ad_rules = load_ad_block_rules(Path(__file__).resolve().parents[2])
        self.ad_block_enabled = bool(self.ad_rules.get("enabled_by_default", True))
        self._ad_cleanup_running = False
        self._ad_cleanup_callbacks: list = []
        self._ad_scan_deadlines: list[float] = []
        self._ui_handlers: list = []
        self._capture_config: dict = {}
        self._capture_selection_polling = False
        self._capture_selection_last_poll = 0.0
        self._capture_dom: dict = {}
        self._capture_id = ""
        self._last_capture_id = ""
        self._last_capture_payload: dict = {}
        self._last_capture_artifacts: list[dict] = []
        self._last_related_links: list[dict] = []
        self._long_capture: dict | None = None
        self._last_screenshot_path = ""
        self._last_ai_read_url = ""
        self._current_mode = "ORIGINAL"

    @staticmethod
    def _allowed_url(url: str) -> bool:
        parsed = urlparse(str(url or ""))
        return parsed.scheme in {"http", "https"}

    def _save_state(self, *, status: str, error: str = "", **extra) -> None:
        if extra.get("screenshot"):
            self._last_screenshot_path = str(extra["screenshot"])
        if extra.get("ai_read_url"):
            self._last_ai_read_url = str(extra["ai_read_url"])
        if extra.get("mode"):
            self._current_mode = str(extra["mode"])
        payload = {
            "status": status,
            "original_url": self.initial_url,
            "current_url": self.current_url,
            "parent_url": self.previous_url,
            "window_handle": int(self.form.Handle.ToInt64()) if self.form is not None else 0,
            "runtime_version": self.runtime_version,
            "ad_block_enabled": self.ad_block_enabled,
            "can_go_back": bool(self.webview and self.webview.CanGoBack),
            "can_go_forward": bool(self.webview and self.webview.CanGoForward),
            "error": error,
            "mode": self._current_mode,
            "updated_at": _utc_now(),
        }
        if self.form is not None:
            try:
                window_state = str(self.form.WindowState).rsplit(".", 1)[-1].upper()
                payload.update(
                    {
                        "window_state": window_state,
                        "window_width": int(self.form.Width),
                        "window_height": int(self.form.Height),
                        "client_width": int(self.form.ClientSize.Width),
                        "client_height": int(self.form.ClientSize.Height),
                    }
                )
            except Exception:
                pass
        if self._last_screenshot_path:
            payload["screenshot"] = self._last_screenshot_path
        if self._last_ai_read_url:
            payload["ai_read_url"] = self._last_ai_read_url
        if self._last_links is not None:
            payload["links"] = self._last_links
        if self._last_clipboard_url:
            payload["clipboard_url"] = self._last_clipboard_url
        payload.update(extra)
        _atomic_json(self.state_path, payload)

    def _set_status(self, text: str, *, state: str = "LOADED", error: str = "", **extra) -> None:
        if self.status_label is not None:
            self.status_label.Text = str(text)
        self._save_state(status=state, error=error, message=str(text), **extra)

    def _create_button(self, text: str, width: int):
        wf = self.dotnet["WinForms"]
        button = wf.Button()
        button.Text = text
        button.Width = width
        button.Height = 30
        button.Margin = wf.Padding(2, 5, 2, 4)
        button.UseVisualStyleBackColor = True
        return button

    def _build_ui(self) -> None:
        wf = self.dotnet["WinForms"]
        Size = self.dotnet["Size"]
        Font = self.dotnet["Font"]
        FontStyle = self.dotnet["FontStyle"]

        self.form = wf.Form()
        self.form.Text = "梦幻账号成长投资助手 · 内置浏览器"
        self.form.StartPosition = wf.FormStartPosition.CenterScreen
        self.form.ClientSize = Size(1080, 790)
        self.form.MinimumSize = Size(860, 600)
        # The browser is a reading/capture workspace.  Open it maximized so a
        # region selected by the user and every later screenshot frame share
        # exactly the same viewport dimensions.
        self.form.WindowState = wf.FormWindowState.Maximized
        self.form.Font = Font("Microsoft YaHei UI", 9.0, FontStyle.Regular)
        self.form.FormClosing += self._on_form_closing

        toolbar = wf.TableLayoutPanel()
        toolbar.Dock = wf.DockStyle.Top
        toolbar.Height = 42
        toolbar.Padding = wf.Padding(5, 2, 5, 2)
        toolbar.ColumnCount = 12
        toolbar.RowCount = 1
        toolbar.BackColor = self.form.BackColor
        fixed_widths = [56, 56, 64, 64, 78, 56, 90, 76, 90]
        for index, width in enumerate(fixed_widths):
            toolbar.ColumnStyles.Add(wf.ColumnStyle(wf.SizeType.Absolute, width))
        toolbar.ColumnStyles.Add(wf.ColumnStyle(wf.SizeType.Percent, 100))
        for width in (56, 108):
            toolbar.ColumnStyles.Add(wf.ColumnStyle(wf.SizeType.Absolute, width))

        self.back_button = self._create_button("返回", 56)
        self.forward_button = self._create_button("前进", 56)
        self.original_button = self._create_button("原网页", 64)
        self.ai_button = self._create_button("AI阅读", 64)
        self.copy_button = self._create_button("复制网址", 78)
        self.refresh_button = self._create_button("刷新", 56)
        self.ad_toggle_button = self._create_button("广告拦截：开", 100)
        self.clean_popup_button = self._create_button("清理弹窗", 80)
        self.smart_capture_button = self._create_button("智能采集 ▼", 86)
        self.address_box = wf.TextBox()
        self.address_box.Dock = wf.DockStyle.Fill
        self.address_box.Margin = wf.Padding(4, 7, 4, 5)
        self.address_box.Text = self.initial_url
        self.go_button = self._create_button("前往", 56)
        self.external_button = self._create_button("外部浏览器打开", 104)

        controls = [
            self.back_button,
            self.forward_button,
            self.original_button,
            self.ai_button,
            self.copy_button,
            self.refresh_button,
            self.ad_toggle_button,
            self.clean_popup_button,
            self.smart_capture_button,
            self.address_box,
            self.go_button,
            self.external_button,
        ]
        for index, control in enumerate(controls):
            toolbar.Controls.Add(control, index, 0)

        self.splitter = wf.SplitContainer()
        self.splitter.Dock = wf.DockStyle.Fill
        self.splitter.Orientation = wf.Orientation.Vertical
        self.splitter.Panel2Collapsed = True
        self.splitter.FixedPanel = wf.FixedPanel.Panel2
        self.splitter.Panel2MinSize = 0
        self.splitter.SplitterWidth = 6

        self.webview = self.dotnet["WebView2"]()
        props = self.dotnet["CreationProperties"]()
        props.UserDataFolder = str(self.user_data_dir)
        props.AdditionalBrowserArguments = "--disable-features=ElasticOverscroll"
        self.webview.CreationProperties = props
        self.webview.Dock = wf.DockStyle.Fill
        self.splitter.Panel1.Controls.Add(self.webview)

        ai_panel = wf.Panel()
        ai_panel.Dock = wf.DockStyle.Fill
        ai_header = wf.Panel()
        ai_header.Dock = wf.DockStyle.Top
        ai_header.Height = 42
        self.result_title = wf.Label()
        self.result_title.Text = "AI阅读当前页面"
        self.result_title.AutoSize = True
        self.result_title.Font = Font("Microsoft YaHei UI", 10.0, FontStyle.Bold)
        self.result_title.Location = self.dotnet["Point"](10, 12)
        close_ai = self._create_button("返回原网页", 92)
        close_ai.Dock = wf.DockStyle.Right
        close_ai.Click += self._show_original
        self.copy_result_button = self._create_button("复制全部", 78)
        self.copy_result_button.Dock = wf.DockStyle.Right
        self.copy_result_button.Click += self._copy_ai_result
        ai_header.Controls.Add(self.result_title)
        ai_header.Controls.Add(close_ai)
        ai_header.Controls.Add(self.copy_result_button)
        self.capture_action_panel = wf.FlowLayoutPanel()
        self.capture_action_panel.Dock = wf.DockStyle.Bottom
        self.capture_action_panel.Height = 76
        self.capture_action_panel.Padding = wf.Padding(6, 5, 6, 4)
        self.capture_action_panel.WrapContents = True
        self.capture_submit_button = self._create_button("整篇提交审核", 100)
        self.capture_split_button = self._create_button("按章节拆分", 86)
        self.capture_save_image_button = self._create_button("保存图片", 76)
        self.capture_copy_image_button = self._create_button("复制图片", 76)
        self.capture_ai_button = self._create_button("AI识别", 70)
        self.capture_template_button = self._create_button("保存模板", 76)
        self.capture_use_template_button = self._create_button("按模板采集", 86)
        self.capture_subpages_button = self._create_button("相关子页", 76)
        self.capture_retry_button = self._create_button("重新采集", 76)
        for control in (
            self.capture_submit_button,
            self.capture_split_button,
            self.capture_save_image_button,
            self.capture_copy_image_button,
            self.capture_ai_button,
            self.capture_template_button,
            self.capture_use_template_button,
            self.capture_subpages_button,
            self.capture_retry_button,
        ):
            self.capture_action_panel.Controls.Add(control)
        self.capture_action_panel.Visible = False
        self.ai_result_box = wf.RichTextBox()
        self.ai_result_box.Dock = wf.DockStyle.Fill
        self.ai_result_box.ReadOnly = True
        self.ai_result_box.BorderStyle = getattr(wf.BorderStyle, "None")
        self.ai_result_box.BackColor = self.form.BackColor
        self.ai_result_box.Font = Font("Microsoft YaHei UI", 10.0, FontStyle.Regular)
        self.ai_result_box.Text = "AI阅读结果将在这里显示。"
        ai_panel.Controls.Add(self.ai_result_box)
        ai_panel.Controls.Add(self.capture_action_panel)
        ai_panel.Controls.Add(ai_header)
        self.splitter.Panel2.Controls.Add(ai_panel)

        status_strip = wf.StatusStrip()
        self.status_label = wf.ToolStripStatusLabel()
        self.status_label.Spring = True
        self.status_label.Text = "正在初始化 Microsoft Edge WebView2……"
        status_strip.Items.Add(self.status_label)

        self.capture_progress_panel = wf.Panel()
        self.capture_progress_panel.Dock = wf.DockStyle.Bottom
        self.capture_progress_panel.Height = 40
        self.capture_progress_panel.Padding = wf.Padding(8, 4, 8, 4)
        self.capture_progress_label = wf.Label()
        self.capture_progress_label.Text = "准备采集……"
        self.capture_progress_label.AutoSize = False
        self.capture_progress_label.Width = 230
        self.capture_progress_label.Dock = wf.DockStyle.Left
        self.capture_progress_label.TextAlign = self.dotnet["System.Drawing.ContentAlignment"].MiddleLeft if "System.Drawing.ContentAlignment" in self.dotnet else self.capture_progress_label.TextAlign
        self.capture_progress_bar = wf.ProgressBar()
        self.capture_progress_bar.Dock = wf.DockStyle.Fill
        self.capture_progress_bar.Minimum = 0
        self.capture_progress_bar.Maximum = 100
        self.capture_pause_button = self._create_button("暂停", 64)
        self.capture_pause_button.Dock = wf.DockStyle.Right
        self.capture_cancel_button = self._create_button("取消", 64)
        self.capture_cancel_button.Dock = wf.DockStyle.Right
        self.capture_progress_panel.Controls.Add(self.capture_progress_bar)
        self.capture_progress_panel.Controls.Add(self.capture_cancel_button)
        self.capture_progress_panel.Controls.Add(self.capture_pause_button)
        self.capture_progress_panel.Controls.Add(self.capture_progress_label)
        self.capture_progress_panel.Visible = False

        self.form.Controls.Add(self.splitter)
        self.form.Controls.Add(toolbar)
        self.form.Controls.Add(self.capture_progress_panel)
        self.form.Controls.Add(status_strip)

        self.back_button.Click += self._go_back
        self.forward_button.Click += self._go_forward
        self.original_button.Click += self._show_original
        self.ai_button.Click += self._request_ai_read
        self.copy_button.Click += self._copy_url
        self.refresh_button.Click += self._refresh
        self.ad_toggle_button.Click += self._toggle_ad_block
        self.clean_popup_button.Click += self._manual_clean_popups
        self.smart_capture_button.Click += self._show_capture_menu
        self.go_button.Click += self._go_from_address
        self.external_button.Click += self._open_external
        self.address_box.KeyDown += self._address_key_down
        self.capture_submit_button.Click += self._submit_capture_for_review
        self.capture_split_button.Click += self._split_capture_by_sections
        self.capture_save_image_button.Click += self._save_capture_image
        self.capture_copy_image_button.Click += self._copy_capture_image
        self.capture_ai_button.Click += self._analyze_capture
        self.capture_template_button.Click += self._save_capture_template
        self.capture_use_template_button.Click += self._request_capture_templates
        self.capture_subpages_button.Click += self._show_related_subpages
        self.capture_retry_button.Click += self._retry_capture
        self.capture_pause_button.Click += self._toggle_capture_pause
        self.capture_cancel_button.Click += self._cancel_capture
        self._build_capture_menu()

        self.webview.CoreWebView2InitializationCompleted += self._on_webview_ready
        self.webview.NavigationStarting += self._on_navigation_starting
        self.webview.NavigationCompleted += self._on_navigation_completed
        self.scheduler = self.dotnet["TaskScheduler"].FromCurrentSynchronizationContext()

        self.command_timer = wf.Timer()
        self.command_timer.Interval = 150
        self.command_timer.Tick += self._poll_commands
        self.command_timer.Start()
        self._update_navigation_buttons()
        self._save_state(status="STARTING", message="正在初始化 Microsoft Edge WebView2……")
        self.webview.EnsureCoreWebView2Async(None)

    def _build_capture_menu(self) -> None:
        """Build one unified entry containing the five supported capture modes."""

        wf = self.dotnet["WinForms"]
        menu = wf.ContextMenuStrip()
        self._capture_menu = menu

        def add_mode(label: str, method: str, *, scoped: bool) -> None:
            item = wf.ToolStripMenuItem(label)
            if scoped:
                for scope_label, scope in (
                    ("仅文字", "TEXT"),
                    ("文字+图片", "TEXT_IMAGES"),
                    ("文字+图片+表格", "TEXT_IMAGES_TABLES"),
                    ("完整内容", "FULL"),
                ):
                    child = wf.ToolStripMenuItem(scope_label)
                    handler = lambda _s, _e, m=method, c=scope: self._start_smart_capture(m, c)
                    child.Click += handler
                    self._ui_handlers.append(handler)
                    item.DropDownItems.Add(child)
            else:
                handler = lambda _s, _e, m=method: self._start_smart_capture(m, "FULL")
                item.Click += handler
                self._ui_handlers.append(handler)
            menu.Items.Add(item)

        add_mode("全页读取", "PAGE_READ", scoped=True)
        add_mode("指定元素读取", "ELEMENT_READ", scoped=True)
        add_mode("指定区域读取", "REGION_READ", scoped=True)
        menu.Items.Add(wf.ToolStripSeparator())
        add_mode("全页长截图", "PAGE_LONG_SCREENSHOT", scoped=False)
        add_mode("指定区域长截图", "REGION_LONG_SCREENSHOT", scoped=False)
        menu.Items.Add(wf.ToolStripSeparator())
        template_item = wf.ToolStripMenuItem("按当前网站模板采集")
        template_handler = lambda _s, _e: self._request_capture_templates()
        template_item.Click += template_handler
        self._ui_handlers.append(template_handler)
        menu.Items.Add(template_item)

    def _show_capture_menu(self, *_args) -> None:
        self._capture_menu.Show(self.smart_capture_button, self.dotnet["Point"](0, self.smart_capture_button.Height))

    def _set_capture_progress(self, text: str, percent: int | None = None, *, visible: bool = True) -> None:
        if self.capture_progress_panel is None:
            return
        self.capture_progress_panel.Visible = visible
        self.capture_progress_label.Text = str(text)
        if percent is not None:
            self.capture_progress_bar.Style = self.dotnet["WinForms"].ProgressBarStyle.Continuous
            self.capture_progress_bar.Value = max(0, min(100, int(percent)))
        else:
            self.capture_progress_bar.Style = self.dotnet["WinForms"].ProgressBarStyle.Marquee

    def _write_request(self, action: str, **payload) -> None:
        request_id = uuid.uuid4().hex
        _atomic_json(
            self.request_dir / f"{time.time_ns()}-{request_id}.json",
            {"request_id": request_id, "action": action, "created_at": _utc_now(), **payload},
        )

    def _start_smart_capture(self, method: str, scope: str, *_args) -> None:
        if not self._ready:
            self._set_status("网页尚未加载完成，暂时不能采集", state="FAILED", error="WebView2未就绪")
            return
        if self._long_capture is not None:
            self._set_status("当前长截图仍在进行，请先完成或取消", state="CAPTURE_RUNNING")
            return
        self._ensure_browser_maximized()
        self._sync_current_url()
        self._show_original()
        self._capture_id = uuid.uuid4().hex
        self._capture_config = {
            "capture_id": self._capture_id,
            "capture_method": str(method).upper(),
            "content_scope": str(scope).upper(),
            "started_at": _utc_now(),
            "selection": {},
        }
        self._capture_dom = {}
        self._set_capture_progress("正在清理页面噪声……", None)
        self._set_status("网页智能采集正在准备……", state="CAPTURE_PREPARING")
        self._clean_ads(automatic=True, callback=self._begin_capture_after_cleanup)

    def _start_capture_by_selector(
        self, method: str, scope: str, selector: str, selected_region: dict | None = None
    ) -> None:
        """Run a user-saved DOM template against the current page."""

        if not self._ready or not str(selector or "").strip():
            self._set_status("采集模板缺少有效DOM选择器", state="FAILED", error="选择器为空")
            return
        self._ensure_browser_maximized()
        self._sync_current_url()
        self._capture_id = uuid.uuid4().hex
        self._capture_config = {
            "capture_id": self._capture_id,
            "capture_method": str(method or "ELEMENT_READ").upper(),
            "content_scope": str(scope or "FULL").upper(),
            "started_at": _utc_now(),
            "selection": {
                "selector": str(selector), "selection_kind": "TEMPLATE",
                "page_rect": dict(selected_region or {}), "rect": dict(selected_region or {}),
            },
        }
        self._capture_dom = {}
        self._set_capture_progress("正在按已保存模板读取……", 10)
        self._clean_ads(automatic=True, callback=self._extract_capture_structure)

    def _begin_capture_after_cleanup(self) -> None:
        method = str(self._capture_config.get("capture_method") or "")
        if method in {"PAGE_READ", "PAGE_LONG_SCREENSHOT"}:
            self._capture_config["selection"] = {
                "selector": "body",
                "selection_kind": "PAGE",
                "rect": {},
                "page_rect": {},
            }
            self._extract_capture_structure()
            return
        mode = "REGION" if method in {"REGION_READ", "REGION_LONG_SCREENSHOT"} else "ELEMENT"
        self._set_capture_progress("请在网页中选择采集范围", 5)
        self._set_status("请在网页中选择范围，并点击浮动条中的“确认”", state="CAPTURE_SELECTING")
        self._execute_script(selection_script(mode), self._selection_started)

    def _selection_started(self, _result) -> None:
        self._capture_selection_polling = False
        self._capture_selection_last_poll = 0.0

    def _poll_capture_selection(self) -> None:
        if not self._capture_config or self._capture_selection_polling:
            return
        method = str(self._capture_config.get("capture_method") or "")
        if method not in {"ELEMENT_READ", "REGION_READ", "REGION_LONG_SCREENSHOT"}:
            return
        if self._capture_config.get("selection"):
            return
        now = time.monotonic()
        if now - self._capture_selection_last_poll < 0.30:
            return
        self._capture_selection_last_poll = now
        self._capture_selection_polling = True

        def received(result) -> None:
            self._capture_selection_polling = False
            status = str((result or {}).get("status") or "")
            if status == "CANCELLED":
                self._capture_config = {}
                self._set_capture_progress("已取消", 0, visible=False)
                self._set_status("网页智能采集已取消", state="LOADED")
            elif status == "SELECTED":
                self._set_capture_progress("范围已选择，等待确认", 10)
            elif status == "CONFIRMED":
                selection = dict((result or {}).get("selection") or {})
                self._capture_config["selection"] = selection
                self._set_capture_progress("正在读取所选网页结构……", 15)
                self._extract_capture_structure()

        self._execute_script(SELECTION_STATE_SCRIPT, received)

    def _extract_capture_structure(self) -> None:
        selection = dict(self._capture_config.get("selection") or {})
        selector = str(selection.get("selector") or "body")
        method = str(self._capture_config.get("capture_method") or "")
        if method in {"REGION_READ", "REGION_LONG_SCREENSHOT"}:
            region = dict(selection.get("page_rect") or selection.get("rect") or {})
        else:
            region = dict(selection.get("dom_bounds") or selection.get("page_rect") or selection.get("rect") or {})
        self._set_capture_progress("正在提取文字、图片、表格和结构……", 20)

        def extracted(result) -> None:
            dom = dict(result or {})
            scope = str(self._capture_config.get("content_scope") or "FULL")
            if scope == "TEXT":
                dom["images"], dom["tables"] = [], []
            elif scope == "TEXT_IMAGES":
                dom["tables"] = []
            self.current_url = str(dom.get("url") or self.current_url)
            self.address_box.Text = self.current_url
            self._capture_dom = dom
            if method in {"PAGE_LONG_SCREENSHOT", "REGION_LONG_SCREENSHOT"}:
                self._start_long_capture()
            else:
                screenshots = []
                if int(dom.get("text_length") or 0) < 40 or int(dom.get("canvas_count") or 0) > 0:
                    fallback = self.session_dir / "capture" / self._capture_id / "ocr-fallback.png"
                    try:
                        crop = dict(selection.get("rect") or {}) if method == "REGION_READ" else None
                        self._capture_webview_viewport(fallback, crop=crop)
                        screenshots.append(
                            {
                                "path": str(fallback), "type": "OCR_FALLBACK",
                                "reason": "REGION_DOM_UNLOCATABLE" if method == "REGION_READ" else "DOM_TEXT_UNRELIABLE",
                                "region_only": method == "REGION_READ",
                            }
                        )
                        if method == "REGION_READ":
                            dom["region_notice"] = "未能定位网页区域，已切换图片识别模式。"
                    except Exception:
                        pass
                self._send_capture_process(screenshots)

        self._execute_script(extract_structure_script(selector, region), extracted)

    def _base_capture_payload(self) -> dict:
        selection = dict(self._capture_config.get("selection") or {})
        return {
            "capture_id": self._capture_id,
            "capture_method": self._capture_config.get("capture_method"),
            "content_scope": self._capture_config.get("content_scope"),
            "started_at": self._capture_config.get("started_at"),
            "captured_at": _utc_now(),
            "current_url": self.current_url,
            "page_title": str(self._capture_dom.get("title") or ""),
            "selected_region": selection.get("page_rect") or selection.get("rect") or {},
            "dom_node": {
                "selector": selection.get("selector") or "body",
                "tag_name": selection.get("tag_name") or "body",
                "node_id": selection.get("node_id") or "",
                "class_name": selection.get("class_name") or "",
            },
            "dom": self._capture_dom,
            "capture_diagnostics": dict(self._capture_dom.get("selection_diagnostics") or {}),
        }

    def _send_capture_process(self, screenshots: list[dict]) -> None:
        payload = self._base_capture_payload()
        payload["screenshots"] = screenshots
        self._last_capture_payload = dict(payload)
        self._set_capture_progress("正在生成采集预览……", 85)
        self._write_request("CAPTURE_PROCESS", payload=payload)
        self._set_status("网页内容已读取，正在后台生成预览……", state="CAPTURE_PROCESSING")

    def _start_long_capture(self) -> None:
        selection = dict(self._capture_config.get("selection") or {})
        selector = str(selection.get("selector") or "body")
        region = dict(selection.get("page_rect") or selection.get("rect") or {})
        self._set_capture_progress("正在计算长截图范围……", 25)

        def geometry_ready(result) -> None:
            geometry = dict(result or {})
            if not geometry.get("viewport_height"):
                self._capture_failed("页面没有可滚动的截图区域")
                return
            folder = self.session_dir / "capture" / self._capture_id
            folder.mkdir(parents=True, exist_ok=True)
            viewport = max(100, int(geometry.get("viewport_height") or 700))
            frame_height = max(
                40,
                min(viewport, int(geometry.get("frame_height") or viewport)),
            )
            total = max(viewport, int(geometry.get("total_height") or viewport))
            start = max(0, int(geometry.get("capture_start") or 0))
            end = max(start + frame_height, int(geometry.get("capture_end") or total))
            self._long_capture = {
                "folder": folder,
                "geometry": geometry,
                "frames": [],
                "positions": [],
                "next_position": start,
                "capture_end": min(total, end),
                "capture_start": start,
                "frame_height": frame_height,
                "paused": False,
                "cancelled": False,
                "due": 0.0,
                "scrolling": False,
                "last_actual": -1,
            }
            self._set_capture_progress("正在滚动并截图……", 28)
            self._scroll_long_capture_next()

        self._execute_script(long_capture_geometry_script(selector, region), geometry_ready)

    def _scroll_long_capture_next(self) -> None:
        state = self._long_capture
        if not state or state.get("paused") or state.get("cancelled") or state.get("scrolling"):
            return
        position = int(state.get("next_position") or 0)
        state["scrolling"] = True

        def scrolled(result) -> None:
            current = self._long_capture
            if not current:
                return
            current["scrolling"] = False
            if not (result or {}).get("ok"):
                self._capture_failed("网页滚动状态失效")
                return
            current["pending_result"] = dict(result or {})
            current["due"] = time.monotonic() + 0.42

        self._execute_script(long_capture_scroll_script(position), scrolled)

    def _capture_webview_viewport(self, path: Path, crop: dict | None = None) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_browser_maximized()
        self.form.TopMost = True
        self.form.Activate()
        self.form.BringToFront()
        self.webview.Refresh()
        self.dotnet["WinForms"].Application.DoEvents()
        time.sleep(0.18)
        point = self.webview.PointToScreen(self.dotnet["Point"](0, 0))
        full_width, full_height = max(1, int(self.webview.Width)), max(1, int(self.webview.Height))
        crop = dict(crop or {})
        left = max(0, min(full_width - 1, int(crop.get("x") or 0)))
        top = max(0, min(full_height - 1, int(crop.get("y") or 0)))
        width = max(1, min(full_width - left, int(crop.get("width") or full_width)))
        height = max(1, min(full_height - top, int(crop.get("height") or full_height)))
        bitmap = self.dotnet["Bitmap"](width, height)
        graphics = self.dotnet["Graphics"].FromImage(bitmap)
        try:
            graphics.CopyFromScreen(
                self.dotnet["Point"](int(point.X) + left, int(point.Y) + top),
                self.dotnet["Point"](0, 0), self.dotnet["Size"](width, height)
            )
            bitmap.Save(str(path), self.dotnet["ImageFormat"].Png)
        finally:
            graphics.Dispose()
            bitmap.Dispose()
            self.form.TopMost = False

    def _ensure_browser_maximized(self) -> None:
        """Keep capture selection and every frame in one stable viewport."""

        if self.form is None:
            return
        self.form.Show()
        maximized = self.dotnet["WinForms"].FormWindowState.Maximized
        if self.form.WindowState != maximized:
            self.form.WindowState = maximized
        self.form.Activate()
        self.form.BringToFront()
        self.dotnet["WinForms"].Application.DoEvents()

    def _process_long_capture(self) -> None:
        state = self._long_capture
        if not state or state.get("paused") or state.get("cancelled"):
            return
        due = float(state.get("due") or 0)
        if not due or time.monotonic() < due:
            return
        state["due"] = 0.0
        result = dict(state.pop("pending_result", {}) or {})
        actual = int(result.get("actual_scroll") or 0)
        frame_path = Path(state["folder"]) / f"viewport-{len(state['frames']) + 1:04d}.png"
        try:
            self._capture_webview_viewport(frame_path)
        except Exception as exc:
            self._capture_failed(f"网页截图失败：{exc}")
            return
        state["frames"].append(str(frame_path))
        state["positions"].append(actual)
        viewport = max(100, int(result.get("viewport_height") or state["geometry"].get("viewport_height") or 700))
        frame_height = max(40, min(viewport, int(state.get("frame_height") or viewport)))
        dynamic_total = max(viewport, int(result.get("total_height") or state["geometry"].get("total_height") or viewport))
        if bool(state["geometry"].get("follows_total_end")):
            state["capture_end"] = dynamic_total
        else:
            state["capture_end"] = min(int(state["capture_end"]), dynamic_total)
        capture_end = int(state["capture_end"])
        capture_start = int(state.get("capture_start") or 0)
        progressed = max(0, actual - capture_start) + frame_height
        percent = 30 + int(
            min(1.0, progressed / max(1, capture_end - capture_start)) * 50
        )
        self._set_capture_progress(f"正在截图：第 {len(state['frames'])} 屏", percent)
        last_actual = int(state.get("last_actual") or -1)
        finished = actual + frame_height >= capture_end - 2 or (last_actual == actual and len(state["frames"]) > 1)
        state["last_actual"] = actual
        if finished:
            self._finish_long_capture()
            return
        overlap = min(100, max(20, frame_height // 5))
        state["next_position"] = min(capture_end - 1, actual + max(1, frame_height - overlap))
        self._scroll_long_capture_next()

    def _finish_long_capture(self) -> None:
        state = self._long_capture
        if not state:
            return
        payload = self._base_capture_payload()
        payload.update(
            {
                "frame_paths": list(state.get("frames") or []),
                "scroll_positions": list(state.get("positions") or []),
                "geometry": dict(state.get("geometry") or {}),
            }
        )
        self._execute_script(LONG_CAPTURE_RESTORE_SCRIPT, lambda _value: None)
        self._long_capture = None
        self._last_capture_payload = dict(payload)
        self._set_capture_progress("正在智能去重拼接长截图……", 82)
        self._write_request("CAPTURE_STITCH", payload=payload)
        self._set_status("长截图采集完成，正在后台拼接……", state="CAPTURE_STITCHING")

    def _toggle_capture_pause(self, *_args) -> None:
        state = self._long_capture
        if not state:
            return
        state["paused"] = not bool(state.get("paused"))
        self.capture_pause_button.Text = "继续" if state["paused"] else "暂停"
        if state["paused"]:
            self._set_capture_progress("长截图已暂停", self.capture_progress_bar.Value)
            self._set_status("长截图已暂停，可继续或取消", state="CAPTURE_PAUSED")
        else:
            self._set_status("长截图继续进行", state="CAPTURE_RUNNING")
            self._scroll_long_capture_next()

    def _cancel_capture(self, *_args) -> None:
        state = self._long_capture
        if state:
            state["cancelled"] = True
            folder = Path(state.get("folder") or self.session_dir)
            self._execute_script(LONG_CAPTURE_RESTORE_SCRIPT, lambda _value: None)
            if folder != self.session_dir:
                shutil.rmtree(folder, ignore_errors=True)
        self._long_capture = None
        self._capture_config = {}
        self.capture_pause_button.Text = "暂停"
        self._set_capture_progress("已取消", 0, visible=False)
        self._set_status("网页智能采集已取消，临时截图已清理", state="LOADED")

    def _capture_failed(self, message: str) -> None:
        if self._long_capture:
            self._execute_script(LONG_CAPTURE_RESTORE_SCRIPT, lambda _value: None)
        self._long_capture = None
        self._set_capture_progress("采集失败", 0, visible=False)
        self._set_status(str(message), state="FAILED", error=str(message))

    def _show_capture_result(self, payload: dict) -> None:
        self._last_capture_id = str(payload.get("capture_id") or self._capture_id)
        self._last_capture_artifacts = list(payload.get("artifacts") or [])
        self._last_related_links = []
        seen_urls: set[str] = set()
        for row in payload.get("related_links") or []:
            url = str((row or {}).get("url") or "").strip()
            if not self._allowed_url(url) or url == self.current_url or url in seen_urls:
                continue
            seen_urls.add(url)
            self._last_related_links.append(
                {"text": str((row or {}).get("text") or "").strip()[:300], "url": url}
            )
        self.splitter.Panel2Collapsed = False
        available = max(700, int(self.form.ClientSize.Width))
        self.splitter.SplitterDistance = max(360, available - 430)
        self.result_title.Text = "网页智能采集预览"
        preview_text = str(payload.get("text") or "采集完成，但没有可显示的预览。")
        if self._last_related_links:
            preview_text += (
                f"\n\n相关子页面：发现 {len(self._last_related_links)} 个。"
                "点击“相关子页”后由你选择一个打开；助手不会自动读取或爬取。"
            )
        else:
            preview_text += "\n\n相关子页面：当前采集范围未发现。"
        self.ai_result_box.Text = preview_text
        self.capture_action_panel.Visible = True
        has_image = any(str(row.get("local_path") or "") for row in self._last_capture_artifacts)
        self.capture_save_image_button.Enabled = has_image
        self.capture_copy_image_button.Enabled = has_image
        self.capture_subpages_button.Enabled = bool(self._last_related_links)
        self._set_capture_progress("采集预览已生成", 100, visible=False)
        self._set_status("主知识文档预览已生成；整篇审核一次，内部片段无需逐条确认", state="CAPTURE_PREVIEW")

    def _choose_row(self, *, title: str, prompt: str, rows: list[dict], formatter) -> dict | None:
        """Show a local, explicit user-choice dialog; no row is auto-selected/opened."""

        if not rows:
            return None
        wf = self.dotnet["WinForms"]
        dialog = wf.Form()
        dialog.Text = title
        dialog.StartPosition = wf.FormStartPosition.CenterParent
        dialog.ClientSize = self.dotnet["Size"](760, 430)
        dialog.MinimumSize = self.dotnet["Size"](620, 360)
        dialog.Font = self.form.Font
        label = wf.Label()
        label.Text = prompt
        label.Dock = wf.DockStyle.Top
        label.Height = 46
        label.Padding = wf.Padding(10, 10, 10, 5)
        listing = wf.ListBox()
        listing.Dock = wf.DockStyle.Fill
        listing.HorizontalScrollbar = True
        for row in rows:
            listing.Items.Add(str(formatter(row)))
        footer = wf.FlowLayoutPanel()
        footer.Dock = wf.DockStyle.Bottom
        footer.FlowDirection = wf.FlowDirection.RightToLeft
        footer.Height = 48
        footer.Padding = wf.Padding(8, 5, 8, 4)
        cancel = self._create_button("取消", 78)
        cancel.DialogResult = wf.DialogResult.Cancel
        confirm = self._create_button("打开所选", 92)
        confirm.DialogResult = wf.DialogResult.OK
        footer.Controls.Add(cancel)
        footer.Controls.Add(confirm)
        dialog.Controls.Add(listing)
        dialog.Controls.Add(footer)
        dialog.Controls.Add(label)
        dialog.AcceptButton = confirm
        dialog.CancelButton = cancel
        result = dialog.ShowDialog(self.form)
        index = int(listing.SelectedIndex)
        dialog.Dispose()
        if result == wf.DialogResult.OK and 0 <= index < len(rows):
            return dict(rows[index])
        return None

    def _show_related_subpages(self, *_args) -> None:
        if not self._last_related_links:
            self._set_status("当前采集区域没有发现可打开的相关子页面", state="CAPTURE_PREVIEW")
            return
        chosen = self._choose_row(
            title="选择相关子页面",
            prompt=(
                f"发现 {len(self._last_related_links)} 个相关子页面。请选择一个在当前内置浏览器打开；"
                "系统不会自动读取其他链接，也不会后台爬取网站。"
            ),
            rows=self._last_related_links,
            formatter=lambda row: f"{row.get('text') or '未命名链接'}  —  {row.get('url')}",
        )
        if chosen:
            self._open_related_subpage(str(chosen.get("url") or ""))

    def _open_related_subpage(self, url: str) -> None:
        value = str(url or "").strip()
        if not self._allowed_url(value):
            self._set_status("所选子页面地址不安全，已阻止打开", state="BLOCKED")
            return
        self._show_original()
        self._navigate(value)
        self._set_status("正在打开用户选择的相关子页面……", state="LOADING", user_selected_subpage=value)

    def _request_capture_templates(self, *_args) -> None:
        self._sync_current_url()
        self._write_request("CAPTURE_LIST_TEMPLATES", current_url=self.current_url)
        self._set_status("正在读取当前网站可用的采集模板……", state="CAPTURE_PREVIEW")

    def _show_capture_templates(self, payload: dict) -> None:
        rows = [dict(row) for row in (payload.get("templates") or [])]
        domain = str(payload.get("source_domain") or "")
        if not rows:
            self._set_status(f"当前网站（{domain or '未知域名'}）没有匹配的采集模板", state="CAPTURE_PREVIEW")
            return
        chosen = self._choose_row(
            title="按模板采集",
            prompt=f"以下模板只匹配当前网站 {domain}。请选择一个后再执行；不会自动采集其他页面。",
            rows=rows,
            formatter=lambda row: f"{row.get('name') or '未命名模板'}  —  {row.get('dom_selector') or ''}",
        )
        if not chosen:
            return
        text_rules = dict(chosen.get("text_rules") or {})
        self._start_capture_by_selector(
            str(chosen.get("capture_method") or "ELEMENT_READ"),
            str(text_rules.get("scope") or "FULL"),
            str(chosen.get("dom_selector") or ""),
        )

    def _submit_capture_for_review(self, *_args) -> None:
        if not self._last_capture_id:
            return
        self.capture_submit_button.Enabled = False
        self._set_capture_progress("正在提交整篇主知识文档……", None)
        self._write_request("CAPTURE_SUBMIT", capture_id=self._last_capture_id)

    def _split_capture_by_sections(self, *_args) -> None:
        if not self._last_capture_id:
            return
        wf = self.dotnet["WinForms"]
        answer = wf.MessageBox.Show(
            self.form,
            "默认建议整篇保存。只有当前页面包含多个完全独立主题时，才按章节拆成多篇主知识文档。\n\n确认按章节拆分当前预览？",
            "按章节拆分",
            wf.MessageBoxButtons.YesNo,
            wf.MessageBoxIcon.Question,
        )
        if answer == wf.DialogResult.Yes:
            self._set_capture_progress("正在按章节生成主知识文档……", None)
            self._write_request("CAPTURE_SPLIT_SECTIONS", capture_id=self._last_capture_id)

    def _analyze_capture(self, *_args) -> None:
        if self._last_capture_id:
            self._set_capture_progress("正在交叉核对采集内容……", None)
            self._write_request("CAPTURE_AI", capture_id=self._last_capture_id)

    def _save_capture_template(self, *_args) -> None:
        if self._last_capture_id:
            self._write_request(
                "CAPTURE_SAVE_TEMPLATE",
                capture_id=self._last_capture_id,
                name=str(self._capture_dom.get("title") or "网页采集模板")[:120],
            )

    def _retry_capture(self, *_args) -> None:
        if self._last_capture_payload:
            self._start_smart_capture(
                str(self._last_capture_payload.get("capture_method") or "PAGE_READ"),
                str(self._last_capture_payload.get("content_scope") or "FULL"),
            )

    def _primary_capture_image(self) -> Path | None:
        for artifact in self._last_capture_artifacts:
            path = Path(str(artifact.get("local_path") or artifact.get("path") or ""))
            if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                return path
        return None

    def _save_capture_image(self, *_args) -> None:
        source = self._primary_capture_image()
        if source is None:
            self._set_status("当前预览没有可保存的截图", state="LOADED")
            return
        dialog = self.dotnet["WinForms"].SaveFileDialog()
        dialog.Filter = "PNG 图片|*.png"
        dialog.FileName = source.name
        if dialog.ShowDialog(self.form) == self.dotnet["WinForms"].DialogResult.OK:
            shutil.copy2(source, str(dialog.FileName))
            self._set_status("网页截图已保存", state="LOADED", saved_image=str(dialog.FileName))

    def _copy_capture_image(self, *_args) -> None:
        source = self._primary_capture_image()
        if source is None:
            self._set_status("当前预览没有可复制的截图", state="LOADED")
            return
        image = self.dotnet["Image"].FromFile(str(source))
        try:
            self.dotnet["WinForms"].Clipboard.SetImage(image)
        finally:
            image.Dispose()
        self._set_status("网页截图已复制", state="LOADED")

    def _on_webview_ready(self, _sender, args) -> None:
        if not args.IsSuccess:
            error = str(args.InitializationException or "WebView2初始化失败")
            self._ready = False
            self._set_status(f"WebView2初始化失败：{error}", state="FAILED", error=error)
            self.dotnet["WinForms"].MessageBox.Show(
                self.form,
                "未检测到 Microsoft Edge WebView2 Runtime，暂时无法使用内置原网页浏览。\n\n"
                f"详细原因：{error}\n\n仍可使用“外部浏览器打开”。",
                "内置浏览器不可用",
                self.dotnet["WinForms"].MessageBoxButtons.OK,
                self.dotnet["WinForms"].MessageBoxIcon.Error,
            )
            return
        self._ready = True
        core = self.webview.CoreWebView2
        core.SourceChanged += self._on_source_changed
        core.HistoryChanged += self._on_history_changed
        core.NewWindowRequested += self._on_new_window_requested
        core.DownloadStarting += self._on_download_starting
        core.Settings.AreDevToolsEnabled = False
        core.Settings.AreHostObjectsAllowed = False
        core.Settings.IsStatusBarEnabled = True
        self._navigate(self.initial_url)

    def _on_navigation_starting(self, _sender, args) -> None:
        uri = str(args.Uri or "")
        if not self._allowed_url(uri):
            args.Cancel = True
            self._set_status("已阻止非HTTP/HTTPS页面", state="BLOCKED", error="仅允许打开HTTP/HTTPS网页")
            return
        if self.ad_block_enabled and is_blocked_ad_url(uri, self.ad_rules):
            args.Cancel = True
            self._set_status("已阻止广告跳转", state="BLOCKED", blocked_url=uri)
            return
        self.previous_url = self.current_url if uri != self.current_url else self.previous_url
        self._navigation_started_at = time.monotonic()
        self._navigation_watchdog_running = False
        self._ad_scan_deadlines = []
        self._set_status("正在加载网页……", state="LOADING")

    def _on_navigation_completed(self, _sender, args) -> None:
        self._sync_current_url()
        self._update_navigation_buttons()
        self._navigation_started_at = 0.0
        self._navigation_watchdog_running = False
        if args.IsSuccess:
            self._set_status("网页加载完成", state="LOADED")
            self._schedule_ad_scans()
            self._clean_ads(automatic=True)
        else:
            reason = str(args.WebErrorStatus)
            if reason in {"ConnectionAborted", "OperationCanceled"}:
                self._navigation_started_at = time.monotonic() - 15.0
                self._set_status("正在确认网页内容……", state="LOADING")
            else:
                self._set_status(f"网页加载失败：{reason}", state="FAILED", error=reason)

    def _on_source_changed(self, _sender, _args) -> None:
        self._sync_current_url()
        self._navigation_started_at = time.monotonic()
        self._navigation_watchdog_running = False
        self._save_state(status="LOADING", message="正在加载网页……")

    def _on_history_changed(self, _sender, _args) -> None:
        self._update_navigation_buttons()
        self._sync_current_url()

    def _on_new_window_requested(self, _sender, args) -> None:
        target = str(args.Uri or "")
        args.Handled = True
        if self.ad_block_enabled and is_blocked_ad_url(target, self.ad_rules):
            self._set_status("已阻止广告新窗口", state="BLOCKED", blocked_url=target)
        elif self._allowed_url(target):
            self._navigate(target)
        else:
            self._set_status("已阻止不安全的新窗口地址", state="BLOCKED")

    def _on_download_starting(self, _sender, args) -> None:
        args.Cancel = True
        self._set_status("内置浏览器已阻止自动下载；请使用外部浏览器手动处理", state="BLOCKED")

    def _sync_current_url(self) -> None:
        if not self.webview:
            return
        value = str(self.webview.Source or "")
        if value:
            if value != self.current_url:
                self.previous_url = self.current_url
            self.current_url = value
            self.address_box.Text = value

    def _update_navigation_buttons(self) -> None:
        can_back = bool(self.webview and self.webview.CanGoBack)
        can_forward = bool(self.webview and self.webview.CanGoForward)
        if self.back_button is not None:
            self.back_button.Enabled = can_back
        if self.forward_button is not None:
            self.forward_button.Enabled = can_forward

    def _navigate(self, url: str) -> None:
        value = str(url or "").strip()
        if not self._allowed_url(value):
            self._set_status("仅允许打开HTTP/HTTPS网页", state="BLOCKED", error="网址格式不支持")
            return
        if not self._ready:
            self.current_url = value
            self.address_box.Text = value
            return
        self.webview.Source = self.dotnet["Uri"](value)
        self.splitter.Panel2Collapsed = True

    def _go_from_address(self, *_args) -> None:
        self._navigate(str(self.address_box.Text or ""))

    def _address_key_down(self, _sender, args) -> None:
        if args.KeyCode == self.dotnet["WinForms"].Keys.Enter:
            self._go_from_address()
            args.SuppressKeyPress = True

    def _go_back(self, *_args) -> None:
        if self.webview and self.webview.CanGoBack:
            self.webview.GoBack()

    def _go_forward(self, *_args) -> None:
        if self.webview and self.webview.CanGoForward:
            self.webview.GoForward()

    def _refresh(self, *_args) -> None:
        if self._ready:
            self.webview.Reload()

    def _toggle_ad_block(self, *_args) -> None:
        self.ad_block_enabled = not self.ad_block_enabled
        self.ad_toggle_button.Text = f"广告拦截：{'开' if self.ad_block_enabled else '关'}"
        if self.ad_block_enabled:
            self._set_status("广告拦截已开启", state="LOADED", ad_block_enabled=True)
            self._clean_ads(automatic=False)
        else:
            self._set_status("广告拦截已关闭，正在刷新以恢复原始页面", state="LOADED", ad_block_enabled=False)
            self._ad_scan_deadlines = []
            self._refresh()

    def _manual_clean_popups(self, *_args) -> None:
        if not self.ad_block_enabled:
            self._set_status("广告拦截当前为关闭状态，请先开启", state="LOADED", ad_block_enabled=False)
            return
        self._clean_ads(automatic=False)

    def _schedule_ad_scans(self) -> None:
        if self.ad_block_enabled:
            now = time.monotonic()
            self._ad_scan_deadlines = [now + 1.2, now + 4.0, now + 8.0]

    def _run_due_ad_scan(self) -> None:
        if not self.ad_block_enabled or not self._ad_scan_deadlines:
            return
        now = time.monotonic()
        if self._ad_scan_deadlines[0] <= now:
            self._ad_scan_deadlines.pop(0)
            self._clean_ads(automatic=True)

    def _clean_ads(self, *, automatic: bool, callback=None) -> None:
        if callback is not None:
            self._ad_cleanup_callbacks.append(callback)
        if not self.ad_block_enabled:
            callbacks, self._ad_cleanup_callbacks = self._ad_cleanup_callbacks, []
            for item in callbacks:
                item()
            return
        if self._ad_cleanup_running or not self._ready:
            return
        self._ad_cleanup_running = True
        rules = {
            "selectors": list(self.ad_rules.get("explicit_ad_selectors") or []),
            "adTexts": list(self.ad_rules.get("ad_text_keywords") or []),
            "closeTexts": list(self.ad_rules.get("close_texts") or []),
            "importantTexts": list(self.ad_rules.get("important_text_keywords") or []),
            "strictWhitelist": is_whitelisted_url(self.current_url, self.ad_rules),
        }
        encoded = json.dumps(rules, ensure_ascii=False)
        script = fr"""
        (() => {{
          const cfg = {encoded};
          const normalized = value => (value || '').replace(/\s+/g, '').toLowerCase();
          const bodyText = node => normalized(node && (node.innerText || node.textContent || ''));
          const hasAny = (text, words) => words.some(word => text.includes(normalized(word)));
          const important = node => hasAny(bodyText(node), cfg.importantTexts);
          const adLike = node => hasAny(bodyText(node), cfg.adTexts);
          const explicit = new Set();
          cfg.selectors.forEach(selector => {{
            try {{ document.querySelectorAll(selector).forEach(node => explicit.add(node)); }} catch (_) {{}}
          }});
          const candidates = new Set(explicit);
          [...document.querySelectorAll('body *')].forEach(node => {{
            if (['HTML','BODY','MAIN','ARTICLE','NAV'].includes(node.tagName)) return;
            const style = getComputedStyle(node);
            const rect = node.getBoundingClientRect();
            const fixedLayer = style.position === 'fixed' || style.position === 'sticky';
            const area = Math.max(0, rect.width) * Math.max(0, rect.height);
            const substantial = area > innerWidth * innerHeight * 0.06;
            if (fixedLayer && substantial && adLike(node)) candidates.add(node);
          }});
          let clicked = 0, hidden = 0, protectedCount = 0;
          candidates.forEach(node => {{
            if (!node || !node.isConnected) return;
            if (cfg.strictWhitelist && important(node)) {{ protectedCount++; return; }}
            const controls = [...node.querySelectorAll('button,a,[role="button"],[aria-label],[title],span')];
            const close = controls.find(control => {{
              const label = normalized((control.innerText || control.textContent || '') + ' ' + (control.getAttribute('aria-label') || '') + ' ' + (control.getAttribute('title') || ''));
              return cfg.closeTexts.some(word => label === normalized(word) || label.includes(normalized(word)));
            }});
            if (close) {{ try {{ close.click(); clicked++; }} catch (_) {{}} }}
            if (node.isConnected && (explicit.has(node) || adLike(node))) {{
              node.setAttribute('data-mh-ad-hidden', 'true');
              node.style.setProperty('display', 'none', 'important');
              hidden++;
            }}
          }});
          if (hidden > 0) {{
            const bodyStyle = getComputedStyle(document.body);
            if (bodyStyle.overflow === 'hidden') document.body.style.setProperty('overflow', 'auto', 'important');
          }}
          return {{clicked, hidden, protected: protectedCount, whitelist: cfg.strictWhitelist}};
        }})()
        """

        def cleaned(result) -> None:
            self._ad_cleanup_running = False
            rows = dict(result or {})
            callbacks, self._ad_cleanup_callbacks = self._ad_cleanup_callbacks, []
            if not automatic:
                self._set_status(
                    f"弹窗清理完成：关闭 {int(rows.get('clicked') or 0)} 个，隐藏 {int(rows.get('hidden') or 0)} 个",
                    state="LOADED",
                    ad_cleanup=rows,
                    ad_block_enabled=True,
                )
            for item in callbacks:
                item()

        self._execute_script(script, cleaned)

    def _show_original(self, *_args) -> None:
        if self.splitter is not None:
            self.splitter.Panel2Collapsed = True
        self._set_status("原网页浏览模式", state="LOADED", mode="ORIGINAL")

    def _copy_url(self, *_args) -> None:
        self._sync_current_url()
        try:
            self.dotnet["WinForms"].Clipboard.SetText(self.current_url)
            self._last_clipboard_url = self.current_url
            self._set_status("当前网址已复制", state="LOADED", clipboard_url=self.current_url)
        except Exception as exc:
            self._set_status(f"复制网址失败：{exc}", state="FAILED", error=str(exc))

    def _copy_ai_result(self, *_args) -> None:
        text = str(self.ai_result_box.Text or "") if self.ai_result_box is not None else ""
        if not text.strip():
            self._set_status("当前没有可复制的AI阅读结果", state="LOADED")
            return
        try:
            self.dotnet["WinForms"].Clipboard.SetText(text)
            self._set_status("已复制全部AI阅读结果", state="LOADED")
        except BaseException as exc:
            self._set_status("复制失败，请重试", state="FAILED", error=str(exc))

    def _open_external(self, *_args) -> None:
        self._sync_current_url()
        try:
            os.startfile(self.current_url)  # type: ignore[attr-defined]
            self._set_status("已使用默认浏览器打开当前网址", state="LOADED")
        except Exception as exc:
            self._set_status(f"外部浏览器打开失败：{exc}", state="FAILED", error=str(exc))

    def _execute_script(self, script: str, callback) -> None:
        if not self._ready:
            self._set_status("WebView2尚未初始化完成", state="FAILED", error="WebView2未就绪")
            return
        Task = self.dotnet["Task"]
        String = self.dotnet["String"]
        Action = self.dotnet["Action"]

        def completed(task) -> None:
            try:
                callback(json.loads(str(task.Result)))
            except Exception as exc:
                self._set_status(f"网页内容读取失败：{exc}", state="FAILED", error=str(exc))

        self.webview.ExecuteScriptAsync(script).ContinueWith(
            Action[Task[String]](completed), self.scheduler
        )

    def _request_ai_read(self, *_args) -> None:
        self._clean_ads(automatic=True, callback=self._extract_current_page_for_ai)

    def _extract_current_page_for_ai(self) -> None:
        self._sync_current_url()
        self._set_status("正在读取当前页面……", state="AI_READING")
        script = r"""
        (() => {
          const hidden = new Set(['SCRIPT','STYLE','NOSCRIPT','SVG','CANVAS','IFRAME','NAV','ASIDE']);
          const copy = document.body ? document.body.cloneNode(true) : document.documentElement.cloneNode(true);
          copy.querySelectorAll('script,style,noscript,svg,canvas,iframe,nav,aside,[hidden],[aria-hidden="true"],[data-mh-ad-hidden="true"],[data-ad],[data-advertisement],.advertisement,.ads,.ad,.ad-popup,.popup-ad,.float-ad,.floating-ad,.download-app').forEach(n => n.remove());
          const text = (copy.innerText || copy.textContent || '').replace(/\n{3,}/g, '\n\n').trim();
          return { title: document.title || '', url: location.href, text: text.slice(0, 2000000) };
        })()
        """

        def extracted(data) -> None:
            current = str((data or {}).get("url") or self.current_url)
            self.current_url = current
            self.address_box.Text = current
            request_id = uuid.uuid4().hex
            _atomic_json(
                self.request_dir / f"{time.time_ns()}-{request_id}.json",
                {
                    "request_id": request_id,
                    "action": "AI_READ",
                    "original_url": self.initial_url,
                    "current_url": current,
                    "parent_url": self.previous_url,
                    "title": str((data or {}).get("title") or ""),
                    "content_text": str((data or {}).get("text") or ""),
                    "created_at": _utc_now(),
                },
            )
            self._set_status("正在分析当前页面……", state="AI_READING", ai_read_url=current)

        self._execute_script(script, extracted)

    def _show_ai_result(self, payload: dict) -> None:
        if self.splitter is None:
            return
        self.splitter.Panel2Collapsed = False
        available = max(700, int(self.form.ClientSize.Width))
        self.splitter.SplitterDistance = max(360, available - 390)
        self.result_title.Text = "AI阅读当前页面"
        self.capture_action_panel.Visible = False
        self.ai_result_box.Text = str(payload.get("text") or "AI阅读完成，但没有可显示的摘要。")
        self._set_status(
            str(payload.get("status_text") or "AI阅读完成，候选知识等待人工审核"),
            state="AI_READ_COMPLETE",
            mode="AI_READ",
            ai_read_url=str(payload.get("current_url") or self.current_url),
            candidate_id=payload.get("candidate_id"),
        )

    def _inspect_dom(self) -> None:
        script = r"""
        (() => ({
          title: document.title || '',
          url: location.href,
          images: document.images.length,
          loaded_images: [...document.images].filter(i => i.complete && i.naturalWidth > 0).length,
          tables: document.querySelectorAll('table').length,
          links: document.querySelectorAll('a[href]').length,
          html_length: document.documentElement ? document.documentElement.outerHTML.length : 0,
          viewport_width: innerWidth,
          viewport_height: innerHeight,
          scroll_height: document.documentElement.scrollHeight
        }))()
        """
        self._execute_script(script, lambda dom: self._save_state(status="LOADED", dom=dom or {}))

    def _inspect_ad_state(self) -> None:
        script = r"""
        (() => {
          const visible = node => {
            const style=getComputedStyle(node), rect=node.getBoundingClientRect();
            return style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
          };
          return {
            explicit_total: document.querySelectorAll('[data-ad],[data-advertisement],.ad-popup,.popup-ad,.float-ad,.floating-ad,.download-app').length,
            explicit_visible: [...document.querySelectorAll('[data-ad],[data-advertisement],.ad-popup,.popup-ad,.float-ad,.floating-ad,.download-app')].filter(visible).length,
            hidden_by_assistant: document.querySelectorAll('[data-mh-ad-hidden="true"]').length,
            core_visible: !!document.querySelector('#core-content') && visible(document.querySelector('#core-content')),
            body_text: (document.body.innerText || '').slice(0, 3000)
          };
        })()
        """
        self._execute_script(script, lambda state: self._save_state(status="LOADED", ad_state=state or {}))

    def _click_selector(self, selector: str) -> None:
        encoded = json.dumps(str(selector or ""), ensure_ascii=False)
        self._execute_script(
            f"(() => {{ const n=document.querySelector({encoded}); if(!n) return false; n.click(); return true; }})()",
            lambda clicked: self._save_state(status="LOADED", clicked=bool(clicked)),
        )

    def _click_link_match(self, pattern: str) -> None:
        encoded = json.dumps(str(pattern or ""), ensure_ascii=False)
        script = f"""
        (() => {{
          const wanted = {encoded}.toLowerCase();
          const links = [...document.querySelectorAll('a[href]')];
          const node = links.find(a => ((a.innerText || a.textContent || '') + ' ' + a.href).toLowerCase().includes(wanted));
          if (!node) return {{clicked:false}};
          const href = node.href; const text = (node.innerText || node.textContent || '').trim();
          node.click(); return {{clicked:true, href, text}};
        }})()
        """
        self._execute_script(script, lambda result: self._save_state(status="LOADED", click_result=result or {}))

    def _list_links(self) -> None:
        script = r"""
        (() => [...document.querySelectorAll('a[href]')].slice(0, 300).map(a => ({
          text: (a.innerText || a.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 160),
          href: a.href
        })).filter(row => row.href))()
        """
        def received(links) -> None:
            self._last_links = list(links or [])
            self._save_state(status="LOADED", links=self._last_links)

        self._execute_script(script, received)

    def _click_link_url(self, url: str) -> None:
        encoded = json.dumps(str(url or ""), ensure_ascii=False)
        script = f"""
        (() => {{
          const wanted = {encoded};
          const node = [...document.querySelectorAll('a[href]')].find(a => a.href === wanted);
          if (!node) return {{clicked:false}};
          const text = (node.innerText || node.textContent || '').trim();
          node.click(); return {{clicked:true, href:node.href, text}};
        }})()
        """
        self._execute_script(script, lambda result: self._save_state(status="LOADED", click_result=result or {}))

    def _capture_window(self, path: str) -> None:
        target = Path(path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_browser_maximized()
        self.form.TopMost = True
        self.form.Activate()
        self.form.BringToFront()
        self.form.Refresh()
        self.dotnet["WinForms"].Application.DoEvents()
        time.sleep(0.18)
        point = self.form.PointToScreen(self.dotnet["Point"](0, 0))
        bitmap = self.dotnet["Bitmap"](self.form.Width, self.form.Height)
        graphics = self.dotnet["Graphics"].FromImage(bitmap)
        try:
            graphics.CopyFromScreen(point, self.dotnet["Point"](0, 0), self.form.Size)
            bitmap.Save(str(target), self.dotnet["ImageFormat"].Png)
        finally:
            graphics.Dispose()
            bitmap.Dispose()
            self.form.TopMost = False
        self._save_state(status="LOADED", screenshot=str(target))

    def _resize(self, width: int, height: int) -> None:
        self.form.ClientSize = self.dotnet["Size"](max(860, int(width)), max(600, int(height)))
        self._save_state(
            status="LOADED",
            client_width=int(self.form.ClientSize.Width),
            client_height=int(self.form.ClientSize.Height),
        )

    def _check_navigation_watchdog(self) -> None:
        if not self._navigation_started_at or self._navigation_watchdog_running or not self._ready:
            return
        elapsed = time.monotonic() - self._navigation_started_at
        if elapsed < 15.0:
            return
        self._navigation_watchdog_running = True
        script = "(() => ({ready:document.readyState,html:document.documentElement ? document.documentElement.outerHTML.length : 0}))()"

        def checked(result) -> None:
            self._navigation_watchdog_running = False
            if not self._navigation_started_at:
                return
            ready = str((result or {}).get("ready") or "")
            html_length = int((result or {}).get("html") or 0)
            if ready in {"interactive", "complete"} and html_length >= 500:
                self._navigation_started_at = 0.0
                self._sync_current_url()
                self._update_navigation_buttons()
                self._set_status(
                    "网页加载完成（部分资源仍在后台加载）",
                    state="LOADED",
                    partial_resources=True,
                )
                self._schedule_ad_scans()
                self._clean_ads(automatic=True)
            elif elapsed >= 35.0:
                self._navigation_started_at = 0.0
                self._set_status(
                    "网页加载失败：网络连接超时或网站未响应",
                    state="FAILED",
                    error="网络连接超时或网站未响应",
                )

        self._execute_script(script, checked)

    def _poll_commands(self, *_args) -> None:
        self._check_navigation_watchdog()
        self._run_due_ad_scan()
        self._poll_capture_selection()
        self._process_long_capture()
        for path in sorted(self.command_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                action = str(payload.get("action") or "").upper()
                if action == "NAVIGATE":
                    self._navigate(str(payload.get("url") or ""))
                elif action == "REFRESH":
                    self._refresh()
                elif action == "BACK":
                    self._go_back()
                elif action == "FORWARD":
                    self._go_forward()
                elif action in {"SHOW", "SHOW_BROWSER"}:
                    self._show_original()
                    self.form.Show()
                    self.form.Activate()
                elif action == "SHOW_AI_RESULT":
                    self._show_ai_result(payload)
                elif action == "SHOW_CAPTURE_RESULT":
                    self._show_capture_result(payload)
                elif action == "SHOW_CAPTURE_TEMPLATES":
                    self._show_capture_templates(payload)
                elif action == "SHOW_CAPTURE_MESSAGE":
                    self.capture_submit_button.Enabled = True
                    self._set_capture_progress("处理完成", 100, visible=False)
                    self._set_status(str(payload.get("status_text") or "处理完成"), state=str(payload.get("state") or "LOADED"))
                    if payload.get("text"):
                        self.ai_result_box.Text = str(payload.get("text"))
                elif action == "START_CAPTURE":
                    self._start_smart_capture(
                        str(payload.get("capture_method") or "PAGE_READ"),
                        str(payload.get("content_scope") or "FULL"),
                    )
                elif action == "CAPTURE_BY_SELECTOR":
                    self._start_capture_by_selector(
                        str(payload.get("capture_method") or "ELEMENT_READ"),
                        str(payload.get("content_scope") or "FULL"),
                        str(payload.get("selector") or ""),
                        dict(payload.get("selected_region") or {}),
                    )
                elif action == "OPEN_RELATED_SUBPAGE":
                    self._open_related_subpage(str(payload.get("url") or ""))
                elif action == "AI_READ":
                    self._request_ai_read()
                elif action == "COPY_URL":
                    self._copy_url()
                elif action == "INSPECT_DOM":
                    self._inspect_dom()
                elif action == "INSPECT_AD_STATE":
                    self._inspect_ad_state()
                elif action == "CLICK_SELECTOR":
                    self._click_selector(str(payload.get("selector") or ""))
                elif action == "CLICK_LINK_MATCH":
                    self._click_link_match(str(payload.get("pattern") or ""))
                elif action == "CLICK_LINK_URL":
                    self._click_link_url(str(payload.get("url") or ""))
                elif action == "LIST_LINKS":
                    self._list_links()
                elif action == "CAPTURE_WINDOW":
                    self._capture_window(str(payload.get("path") or ""))
                elif action == "RESIZE":
                    self._resize(int(payload.get("width") or 1080), int(payload.get("height") or 790))
                elif action == "TOGGLE_AD_BLOCK":
                    self._toggle_ad_block()
                elif action == "CLEAN_POPUPS":
                    self._manual_clean_popups()
                elif action == "CLOSE":
                    self.form.Close()
            except Exception as exc:
                self._set_status(f"控制命令失败：{exc}", state="FAILED", error=str(exc))
            finally:
                try:
                    path.unlink()
                except OSError:
                    pass

    def _on_form_closing(self, *_args) -> None:
        self._closing = True
        if self._long_capture is not None and self._ready:
            try:
                self.webview.ExecuteScriptAsync(LONG_CAPTURE_RESTORE_SCRIPT)
            except Exception:
                pass
        if self.command_timer is not None:
            self.command_timer.Stop()
        self._save_state(status="CLOSED")

    def _run_ui(self) -> None:
        wf = self.dotnet["WinForms"]
        try:
            self._save_state(status="STARTING", stage="enable_visual_styles")
            wf.Application.EnableVisualStyles()
            wf.Application.SetCompatibleTextRenderingDefault(False)
            self._save_state(status="STARTING", stage="build_ui")
            self._build_ui()
            self._save_state(status="STARTING", stage="application_run")
            wf.Application.Run(self.form)
        except BaseException as exc:
            try:
                detail = str(exc)
            except BaseException:
                detail = type(exc).__name__
            self._save_state(
                status="FAILED",
                error=f"WebView2窗口初始化失败：{detail}",
                stage="ui_thread_exception",
                traceback=traceback.format_exc(),
            )

    def run(self) -> None:
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.command_dir.mkdir(parents=True, exist_ok=True)
        self.request_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.dotnet = _load_webview2()
            self.runtime_version = str(self.dotnet["runtime_version"])
        except BaseException as exc:
            self._save_state(
                status="FAILED",
                error=_friendly_runtime_error(exc),
                technical_error=f"{type(exc).__name__}: {exc}",
            )
            return
        thread = self.dotnet["Thread"](self.dotnet["ThreadStart"](self._run_ui))
        self._save_state(status="STARTING", stage="start_sta_thread")
        thread.SetApartmentState(self.dotnet["ApartmentState"].STA)
        thread.Start()
        thread.Join()


def main() -> int:
    parser = argparse.ArgumentParser(description="梦幻助手 Microsoft Edge WebView2 内置浏览器")
    parser.add_argument("--runtime-check", action="store_true")
    parser.add_argument("--result-file", type=Path)
    parser.add_argument("--url")
    parser.add_argument("--session-dir", type=Path)
    args = parser.parse_args()
    if args.runtime_check:
        result = runtime_diagnostics()
        if args.result_file is not None:
            _atomic_json(args.result_file.resolve(), result)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["ok"] else 1
    if not args.url or args.session_dir is None:
        parser.error("必须提供 --url 和 --session-dir")
    if not BrowserHost._allowed_url(args.url):
        parser.error("仅支持HTTP/HTTPS网址")
    BrowserHost(args.url, args.session_dir).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
