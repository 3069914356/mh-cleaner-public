from __future__ import annotations

import json
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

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


def pump(app: AccountGrowthApp, seconds: float = 0.5) -> None:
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
    time.sleep(0.15)
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    ImageGrab.grab(
        bbox=(x, y, x + widget.winfo_width(), y + widget.winfo_height()),
        all_screens=True,
    ).save(output)


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact = ROOT / "artifacts" / f"v926_readability_{stamp}"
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
    results: dict[str, object] = {}
    try:
        app._start_trusted_folder_sync = lambda *, auto=False: None
        groups = sorted(
            app.repository.list_groups(), key=lambda row: int(row.get("account_count") or 0)
        )
        app._refresh_groups(select_id=int(groups[-1]["group_id"]))
        app.geometry("1280x900+10+10")
        pump(app, 1.0)

        app._open_ai_chat_window()
        pump(app, 0.4)
        sample = """【结论】
先补齐1号执念莫有情缺少的气血、防御和速度，再比较装备。
【当前优先事项】
资料补充1：1号执念莫有情缺少气血、防御、速度。
提升建议1：2号龙V傲云0003人物攻修现在是5级，建议升到8级。
【活动与副本规划】
周一20点：活动开放时间已确认；满足账号条件后参加。
【风险提醒】
缺少可靠价格时，暂不购买高价装备。"""
        app._last_ai_response_text = sample
        app.ai_chat_answer_table.set_text(sample)
        pump(app, 0.5)
        chat_rows = [
            tuple(app.ai_chat_answer_table.tree.item(item, "values"))
            for item in app.ai_chat_answer_table.tree.get_children()
        ]
        chat_png = screenshot_root / "01_ai_chat_table.png"
        capture(app.home_chat_frame, chat_png)
        screenshots["ai_chat"] = str(chat_png)
        visible_chat = "\n".join(" | ".join(row) for row in chat_rows)
        results["ai_chat"] = {
            "row_count": len(chat_rows),
            "has_table_headings": tuple(app.ai_chat_answer_table.tree["columns"])
            == ("section", "item", "content"),
            "plain_language": "建议升到8级" in visible_chat,
            "semantic_split": "资料补充" in visible_chat and "提升建议" in visible_chat,
            "old_plan_label_absent": "方案1" not in visible_chat,
        }
        app._hide_ai_chat_window()

        app._select_navigation_group("每日活动")
        app.daily_activity_ui.refresh()
        pump(app, 1.5)
        daily_png = screenshot_root / "02_daily_activity_plan.png"
        capture(app, daily_png)
        screenshots["daily_activity"] = str(daily_png)
        group_rows: list[str] = []
        for tree in app.daily_activity_ui.activity_trees.values():
            group_rows.extend(
                " | ".join(str(value) for value in tree.item(item, "values"))
                for item in tree.get_children()
            )
        rendered = "\n".join(group_rows)
        results["daily_activity"] = {
            "table_count": len(app.daily_activity_ui.activity_trees),
            "status_is_chinese": "CONFIRMED" not in rendered,
            "schedule_is_human_readable": "{'" not in rendered and "\\'" not in rendered,
            "has_week_plan": hasattr(app.daily_activity_ui, "week_plan_tree"),
        }
    finally:
        app.destroy()

    passed = all(
        bool(value)
        for section in results.values()
        for key, value in section.items()
        if key not in {"row_count", "table_count"}
    )
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": "V9.2.6",
        "scope": "隔离数据库；AI回答表格、白话语义、每日活动中文显示",
        "screenshots": screenshots,
        "results": results,
        "pass": passed,
    }
    artifact.mkdir(parents=True, exist_ok=True)
    output = artifact / "acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"pass": passed, "artifact": str(output), **payload}, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
