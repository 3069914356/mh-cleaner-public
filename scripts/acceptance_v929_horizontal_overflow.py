from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from tkinter import ttk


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


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def force_overflow(tree: ttk.Treeview) -> dict[str, object]:
    if bool(getattr(tree, "_mh_table_locked", False)):
        tree._mh_toggle_column_lock()
    columns = tuple(str(column) for column in tree.cget("columns"))
    if not columns:
        return {"checked": False, "widget": str(tree)}
    setattr(tree, "_mh_table_manual_widths", True)
    for column in columns:
        tree.column(column, stretch=False)
    last_column = columns[-1]
    original_width = int(tree.column(last_column, "width"))
    tree.column(last_column, width=original_width + 900, stretch=False)
    tree._mh_update_horizontal_scrollbar()
    tree.update_idletasks()
    first_before, last_before = tree.xview()
    manager = tree._mh_horizontal_scrollbar.winfo_manager()
    tree.xview_moveto(1.0)
    tree.update_idletasks()
    first_after, last_after = tree.xview()
    return {
        "checked": True,
        "widget": str(tree),
        "mapped": bool(tree.winfo_ismapped()) and int(tree.winfo_width()) > 20,
        "column": last_column,
        "original_width": original_width,
        "expanded_width": int(tree.column(last_column, "width")),
        "scrollbar_manager": manager,
        "view_before": [first_before, last_before],
        "view_after": [first_after, last_after],
        "scrollbar_visible": manager in {"grid", "pack"},
        "right_edge_reached": first_after > 0.0 and last_after >= 0.999,
    }


def main() -> int:
    output = ROOT / "artifacts" / "v929_horizontal_overflow_acceptance.json"
    source_root = ROOT / "data" / "production"
    callback_errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="mh_v929_overflow_") as temp_dir:
        clone_root = Path(temp_dir) / "databases"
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
        try:
            app.report_callback_exception = (
                lambda exc_type, value, _traceback: callback_errors.append(
                    f"{exc_type.__name__}: {value}"
                )
            )
            app.geometry("1280x900+20+20")
            app.update_idletasks()
            app.update()
            app._select_navigation_group("首页")
            app.update_idletasks()
            app.update()

            home_result = force_overflow(app.home_account_advice_tree)

            app._open_ai_chat_window()
            app.update_idletasks()
            app.update()
            structured = app.ai_chat_answer_table
            structured._manual_column_widths = True
            for column in ("section", "item", "content"):
                structured.tree.column(column, stretch=False)
            original = int(structured.tree.column("content", "width"))
            structured.tree.column("content", width=original + 900, stretch=False)
            structured._update_horizontal_scrollbar()
            app.update_idletasks()
            app.update()
            structured_before = structured.tree.xview()
            structured.tree.xview_moveto(1.0)
            app.update_idletasks()
            structured_after = structured.tree.xview()
            structured_result = {
                "scrollbar_visible": structured._horizontal_scrollbar.winfo_manager() == "grid",
                "view_before": list(structured_before),
                "view_after": list(structured_after),
                "right_edge_reached": structured_after[0] > 0.0 and structured_after[1] >= 0.999,
            }

            controlled = [
                widget
                for widget in descendants(app)
                if isinstance(widget, ttk.Treeview)
                and hasattr(widget, "_mh_update_horizontal_scrollbar")
            ]
            all_results = [force_overflow(tree) for tree in controlled]
            app.update_idletasks()
            app.update()
            overflow_results = [row for row in all_results if row.get("checked")]
            all_visible = all(bool(row.get("scrollbar_visible")) for row in overflow_results)
            mapped_results = [row for row in overflow_results if bool(row.get("mapped"))]
            all_reach_right = all(bool(row.get("right_edge_reached")) for row in mapped_results)
        finally:
            app.destroy()

    passed = (
        bool(home_result.get("scrollbar_visible"))
        and bool(home_result.get("right_edge_reached"))
        and bool(structured_result.get("scrollbar_visible"))
        and bool(structured_result.get("right_edge_reached"))
        and len(overflow_results) >= 10
        and all_visible
        and all_reach_right
        and not callback_errors
    )
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": "V9.2.9",
        "scope": "隔离数据库；手动拖宽列后按需显示底部横向滑条并可滚到最右端",
        "home_account_advice_table": home_result,
        "structured_ai_answer_table": structured_result,
        "controlled_table_count": len(overflow_results),
        "all_controlled_tables_show_overflow_scrollbar": all_visible,
        "mapped_table_count": len(mapped_results),
        "all_mapped_tables_reach_right_edge": all_reach_right,
        "hidden_tables_excluded_from_pixel_scroll_assertion": [
            row["widget"] for row in overflow_results if not bool(row.get("mapped"))
        ],
        "mapped_tables_not_reaching_right_edge": [
            row for row in mapped_results if not bool(row.get("right_edge_reached"))
        ],
        "callback_errors": callback_errors,
        "passed": passed,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
