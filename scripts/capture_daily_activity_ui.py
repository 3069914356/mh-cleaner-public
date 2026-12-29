from __future__ import annotations

import sys
import time
import sqlite3
import tempfile
from pathlib import Path

from PIL import ImageGrab


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import PRODUCTION, DataEnvironmentManager


OUTPUT_ROOT = PROJECT_ROOT / ".qa" / "daily_activity_v2_20260815"


def _pump(app: AccountGrowthApp, seconds: float = 1.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def _capture(widget, output: Path) -> None:
    widget.update_idletasks()
    widget.lift()
    try:
        widget.attributes("-topmost", True)
        widget.update()
    finally:
        widget.attributes("-topmost", False)
    time.sleep(0.15)
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    width, height = widget.winfo_width(), widget.winfo_height()
    ImageGrab.grab(
        bbox=(x, y, x + width, y + height), all_screens=True
    ).save(output)


def _wait_for_activity_buttons(app: AccountGrowthApp, timeout: float = 8.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _pump(app, 0.1)
        if len(app.daily_activity_ui._activity_by_id) >= 3:
            return
    raise TimeoutError("每日活动列表没有在规定时间内完成刷新")


def _wait_for_home_reminder(app: AccountGrowthApp, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _pump(app, 0.1)
        text = str(app.home_activity_reminder_var.get())
        if "今日活动" in text and "正在" not in text:
            return
    raise TimeoutError("首页活动提醒没有在规定时间内完成刷新")


def _wait_for_detail(app: AccountGrowthApp, timeout: float = 15.0):
    deadline = time.monotonic() + timeout
    window = None
    while time.monotonic() < deadline:
        _pump(app, 0.1)
        children = [child for child in app.winfo_children() if child.winfo_class() == "Toplevel"]
        if children:
            window = children[-1]
            contents = []
            stack = [window]
            while stack:
                current = stack.pop()
                stack.extend(current.winfo_children())
                if current.winfo_class() == "Text":
                    try:
                        contents.append(str(current.get("1.0", "end-1c")))
                    except Exception:
                        pass
            if contents and any(value and "正在读取" not in value for value in contents):
                return window
    if window is not None:
        return window
    raise TimeoutError("活动详情窗口没有在规定时间内出现")


def main() -> None:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    paths = DataEnvironmentManager(PROJECT_ROOT / "data").paths_for(PRODUCTION)
    with tempfile.TemporaryDirectory(prefix="daily-activity-ui-") as temporary:
        temp_root = Path(temporary)

        def copy_database(source: Path) -> Path:
            target = temp_root / source.name
            source_connection = sqlite3.connect(source)
            target_connection = sqlite3.connect(target)
            try:
                source_connection.backup(target_connection)
            finally:
                target_connection.close()
                source_connection.close()
            return target

        copied = {
            "accounts": copy_database(paths.accounts),
            "knowledge": copy_database(paths.knowledge),
            "analysis": copy_database(paths.analysis),
            "batch": copy_database(paths.batch_import),
            "content": copy_database(paths.content_analysis),
            "runtime": copy_database(paths.runtime),
            "rules": copy_database(paths.rules),
        }
        app = AccountGrowthApp(
            copied["accounts"],
            knowledge_database_path=copied["knowledge"],
            knowledge_text_dir=PROJECT_ROOT.parent / "清洗结果" / "knowledge" / "text",
            analysis_database_path=copied["analysis"],
            batch_import_database_path=copied["batch"],
            content_analysis_database_path=copied["content"],
            runtime_database_path=copied["runtime"],
            game_rule_database_path=copied["rules"],
            watch_root=PROJECT_ROOT.parent / "威海卫",
            data_environment=PRODUCTION,
            environment_manager=None,
        )
        try:
            # The screenshot acceptance must not run the unrelated trusted-folder importer.
            app._start_trusted_folder_sync = lambda *, auto=False: None
            app.title("梦幻账号成长投资助手 · 正式数据 · 每日活动智能中心V2验收")
            app.geometry("1280x900+18+18")
            groups = sorted(
                app.repository.list_groups(),
                key=lambda row: int(row.get("account_count") or 0),
            )
            group_id = int(groups[-1]["group_id"])
            app._refresh_groups(select_id=group_id)
            app.activity_auto_update_enabled = True
            app._start_daily_activity_update(force=False)
            _wait_for_home_reminder(app)
            app._select_navigation_group("首页")
            app.home_canvas.yview_moveto(0.0)
            _pump(app, 0.4)
            _capture(app, OUTPUT_ROOT / "home_activity_reminder.png")

            app._select_navigation_group("每日活动")
            app.daily_activity_ui.refresh()
            _wait_for_activity_buttons(app)
            _capture(app, OUTPUT_ROOT / "daily_activity_home.png")

            cixin = next(
                row for row in app.daily_activity_ui._activity_by_id.values()
                if str(row.get("activity_code") or "") == "WEEKEND_CIXIN"
            )
            app.daily_activity_ui.open_detail(str(cixin["activity_id"]))
            cixin_window = _wait_for_detail(app)
            _capture(cixin_window, OUTPUT_ROOT / "daily_activity_cixin_detail.png")
            cixin_window.destroy()

            tiangang = app.activity_fact_store.find_exact("CHALLENGE_TIANGANG_DISHA")
            app.daily_activity_ui.open_detail(str(tiangang["activity_id"]))
            tiangang_window = _wait_for_detail(app)
            _capture(tiangang_window, OUTPUT_ROOT / "daily_activity_tiangang_detail.png")
            tiangang_window.destroy()
        finally:
            app.destroy()

    for path in sorted(OUTPUT_ROOT.glob("*.png")):
        print(path)


if __name__ == "__main__":
    main()
