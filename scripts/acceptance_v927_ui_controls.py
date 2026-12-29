from __future__ import annotations

import json
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import DATABASE_FILENAMES, PRODUCTION


def clone_database(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as source_connection:
        with sqlite3.connect(target) as target_connection:
            source_connection.backup(target_connection)


def pump(app: AccountGrowthApp, seconds: float = 0.6) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def capture(widget, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    widget.update_idletasks()
    widget.tk.call("raise", str(widget))
    widget.update()
    time.sleep(0.2)
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    ImageGrab.grab(
        bbox=(x, y, x + widget.winfo_width(), y + widget.winfo_height()),
        all_screens=True,
    ).save(output)


def descendants(widget):
    result = []
    for child in widget.winfo_children():
        result.append(child)
        result.extend(descendants(child))
    return result


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact = ROOT / "artifacts" / f"v927_ui_controls_{stamp}"
    clone_root = artifact / "isolated_databases"
    screenshot_root = artifact / "screenshots"
    source_root = ROOT / "data" / "production"
    for file_name in DATABASE_FILENAMES.values():
        clone_database(source_root / file_name, clone_root / file_name)

    app = AccountGrowthApp(
        clone_root / DATABASE_FILENAMES["accounts"],
        knowledge_database_path=clone_root / DATABASE_FILENAMES["knowledge"],
        knowledge_text_dir=ROOT.parent / "清洗结果" / "knowledge" / "text",
        analysis_database_path=clone_root / DATABASE_FILENAMES["analysis"],
        batch_import_database_path=clone_root / DATABASE_FILENAMES["batch_import"],
        content_analysis_database_path=clone_root / DATABASE_FILENAMES["content_analysis"],
        runtime_database_path=clone_root / DATABASE_FILENAMES["runtime"],
        game_rule_database_path=clone_root / DATABASE_FILENAMES["rules"],
        watch_root=ROOT.parent / "威海卫",
        data_environment=PRODUCTION,
        environment_manager=None,
    )
    screenshots: dict[str, str] = {}
    try:
        app._start_trusted_folder_sync = lambda *, auto=False: None
        groups = sorted(app.repository.list_groups(), key=lambda row: int(row.get("account_count") or 0))
        if groups:
            app._refresh_groups(select_id=int(groups[-1]["group_id"]))
        app.geometry("1280x900+10+10")
        pump(app, 1.0)

        app._select_navigation_group("AI助手")
        app.overview_canvas.yview_moveto(0.0)
        pump(app)
        overview_png = screenshot_root / "01_AI助手_八行摘要与状态.png"
        capture(app, overview_png)
        screenshots["ai_overview"] = str(overview_png)

        app._open_ai_chat_window()
        app._ai_chat_display_entries = [
            {"role": "user", "content": "分析我的装备分配，找出不合理的地方。"},
            {"role": "assistant", "content": "【结论】\n先核对各号武器类型，再按角色定位比较现有装备。"},
            {"role": "user", "content": "我的五开下一步先提升什么？"},
            {"role": "assistant", "content": "【提升建议】\n2号龙V傲云0003攻修现在5级，建议升到8级。"},
        ]
        app._ai_chat_selected_question_entry = None
        app._sync_ai_chat_display()
        pump(app)
        chat_png = screenshot_root / "02_AI聊天_问题定位与完整表格按钮.png"
        capture(app.home_chat_frame, chat_png)
        screenshots["ai_chat"] = str(chat_png)

        summary_tree = app.overview_ai_summary_tree
        summary_tree._mh_row_height_var.set("52")
        summary_tree._mh_apply_row_height()
        if not bool(getattr(summary_tree, "_mh_table_locked")):
            summary_tree._mh_toggle_column_lock()
        wheel_calls: list[tuple[int, str]] = []
        original_scroll = summary_tree.yview_scroll
        summary_tree.yview_scroll = lambda units, mode: wheel_calls.append((units, mode))
        try:
            wheel_result = app._on_scrollable_widget_mousewheel(
                SimpleNamespace(widget=summary_tree, delta=-120)
            )
        finally:
            summary_tree.yview_scroll = original_scroll

        app._hide_ai_chat_window()
        app._select_navigation_group("网址")
        app.url_resources_ui.page_canvas.yview_moveto(1.0)
        pump(app)
        url_png = screenshot_root / "03_网址页_八行候选与页面滚动.png"
        capture(app, url_png)
        screenshots["url_page"] = str(url_png)

        all_trees = [widget for widget in descendants(app) if widget.winfo_class() == "Treeview"]
        too_short = [str(tree) for tree in all_trees if int(tree.cget("height")) < 8]
        selected_rows = app.ai_chat_question_list.size()
        locked = bool(getattr(summary_tree, "_mh_table_locked"))
        locked_stretch = [bool(summary_tree.column(column, "stretch")) for column in summary_tree.cget("columns")]
        results = {
            "tree_count": len(all_trees),
            "all_content_tables_at_least_8_rows": not too_short,
            "tables_below_8_rows": too_short,
            "ai_summary_height": int(app.overview_ai_summary_tree.cget("height")),
            "ai_status_height": int(app.overview_ai_state_tree.cget("height")),
            "question_marker_count": selected_rows,
            "question_markers_present": selected_rows == 2,
            "numeric_row_height_applied": int(getattr(summary_tree, "_mh_table_row_height")) == 52,
            "column_width_locked": locked and not any(locked_stretch),
            "wheel_under_pointer": wheel_result == "break" and wheel_calls == [(3, "units")],
            "url_page_has_vertical_scroll": bool(app.url_resources_ui.page_canvas.cget("yscrollcommand")),
        }
    finally:
        app.destroy()

    passed = all(
        bool(value)
        for key, value in results.items()
        if key not in {"tree_count", "tables_below_8_rows", "ai_summary_height", "ai_status_height", "question_marker_count"}
    ) and not results["tables_below_8_rows"]
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": "V9.2.7",
        "scope": "隔离数据库；全局表格最低八行、滚轮、问题定位、数值行高、锁定列宽",
        "screenshots": screenshots,
        "results": results,
        "pass": passed,
    }
    artifact.mkdir(parents=True, exist_ok=True)
    output = artifact / "acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"artifact": str(output), **payload}, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
