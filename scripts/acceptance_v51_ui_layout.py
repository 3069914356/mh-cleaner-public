from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.app import AccountGrowthApp, _scaled_ui_metric
from mh_growth_assistant.data_environment import DATABASE_FILENAMES, PRODUCTION

from acceptance_v51_final_user_v7 import (
    DEVELOPMENT_PRODUCTION,
    INSTALLED_PRODUCTION,
    _database_audit,
)


def clone_database(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as source_connection:
        with sqlite3.connect(target) as target_connection:
            source_connection.backup(target_connection)


def pump(app: AccountGrowthApp, seconds: float = 0.3) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def capture(app: AccountGrowthApp, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    app.update_idletasks()
    app.lift()
    app.attributes("-topmost", True)
    app.update()
    app.attributes("-topmost", False)
    time.sleep(0.2)
    x, y = app.winfo_rootx(), app.winfo_rooty()
    ImageGrab.grab(
        bbox=(x, y, x + app.winfo_width(), y + app.winfo_height()),
        all_screens=True,
    ).save(output)


def frame_order_pass(app: AccountGrowthApp) -> bool:
    frames = app.panorama_content.pack_slaves()
    expected = [
        app.panorama_group_overview_frame,
        app.panorama_health_frame,
        app.panorama_ai_frame,
        app.panorama_section_frames["character"],
        app.panorama_section_frames["equipment"],
        app.panorama_section_frames["pets"],
    ]
    return frames[:6] == expected


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact_root = ROOT / "artifacts" / f"v51_ui_layout_{stamp}"
    screenshot_root = artifact_root / "screenshots"
    clone_root = artifact_root / "isolated_databases"
    artifact_root.mkdir(parents=True, exist_ok=True)
    formal_before = {
        "development": _database_audit(DEVELOPMENT_PRODUCTION),
        "installed": _database_audit(INSTALLED_PRODUCTION),
    }
    if not all(row["all_integrity_ok"] for row in formal_before.values()):
        raise RuntimeError("正式9库完整性检查失败，停止UI验收")

    for key, file_name in DATABASE_FILENAMES.items():
        clone_database(
            DEVELOPMENT_PRODUCTION / file_name,
            clone_root / file_name,
        )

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
    results: dict[str, Any] = {}
    try:
        app._start_trusted_folder_sync = lambda *, auto=False: None
        app.title("梦幻账号成长投资助手 · V5.1 UI布局验收")
        groups = sorted(
            app.repository.list_groups(),
            key=lambda row: int(row.get("account_count") or 0),
        )
        if not groups:
            raise RuntimeError("隔离副本没有可用于界面验收的五开组合")
        selected_group = groups[-1]
        app._refresh_groups(select_id=int(selected_group["group_id"]))
        pump(app, 1.0)

        size_results = []
        for width, height in ((1120, 760), (1280, 800), (1440, 900)):
            app.geometry(f"{width}x{height}+20+20")
            app._select_navigation_group("首页")
            pump(app, 0.25)
            size_results.append(
                {
                    "size": f"{width}x{height}",
                    "actual": f"{app.winfo_width()}x{app.winfo_height()}",
                    "home_canvas_width": app.home_canvas.winfo_width(),
                    "title_wrap": int(app.home_ai_hint_label.cget("wraplength")),
                    "pass": app.home_canvas.winfo_width() > 700,
                }
            )
        results["window_sizes"] = size_results

        app.geometry("1280x900+20+20")
        app._select_navigation_group("首页")
        pump(app, 1.5)
        app.home_canvas.yview_moveto(0.0)
        pump(app, 0.3)
        home_png = screenshot_root / "01_home_cockpit.png"
        capture(app, home_png)
        screenshots["home"] = str(home_png)

        app._select_navigation_group("AI助手")
        pump(app, 0.6)
        button_labels = tuple(app.overview_analysis_buttons)
        opened_questions: list[str] = []
        original_open = app._open_ai_chat_window
        app._open_ai_chat_window = lambda: opened_questions.append(
            app._pending_ai_quick_question
        )
        try:
            for button in app.overview_analysis_buttons.values():
                button.invoke()
        finally:
            app._open_ai_chat_window = original_open
        app.overview_canvas.yview_moveto(0.0)
        before_wheel = app.overview_canvas.yview()[0]
        wheel_result = app._on_overview_mousewheel(SimpleNamespace(delta=-120))
        after_wheel = app.overview_canvas.yview()[0]
        app.overview_canvas.yview_moveto(0.0)
        pump(app, 0.3)
        ai_png = screenshot_root / "02_ai_page.png"
        capture(app, ai_png)
        screenshots["ai"] = str(ai_png)
        results["ai_page"] = {
            "buttons": list(button_labels),
            "visible": all(
                button.winfo_viewable()
                for button in app.overview_analysis_buttons.values()
            ),
            "click_count": len(opened_questions),
            "wheel_result": wheel_result,
            "wheel_changed": after_wheel > before_wheel,
            "vertical_scrollbar": bool(app.overview_scrollbar.winfo_ismapped()),
        }

        app._select_navigation_group("账号")
        app._refresh_panorama_versions()
        pump(app, 1.4)
        account_count = len(app.panorama_account_card_buttons)
        roster_before = app.panorama_roster_var.get()
        card_ids_before = set(app.panorama_account_card_buttons)
        current_before = app.current_account_id
        alternative = next(
            (value for value in card_ids_before if value != current_before),
            current_before,
        )
        if alternative is not None:
            app.panorama_account_card_buttons[int(alternative)].invoke()
            pump(app, 0.5)
        app.panorama_canvas.yview_moveto(0.0)
        pump(app, 0.3)
        account_png = screenshot_root / "03_account_investment_panel.png"
        capture(app, account_png)
        screenshots["account"] = str(account_png)
        results["account_page"] = {
            "account_card_count": account_count,
            "frame_order_pass": frame_order_pass(app),
            "selected_account_changed": (
                alternative is None or app.current_account_id == alternative
            ),
            "team_roster_unchanged": roster_before == app.panorama_roster_var.get(),
            "team_card_ids_unchanged": card_ids_before
            == set(app.panorama_account_card_buttons),
            "single_global_selector": (
                "全局唯一选择入口" in app.global_selector_frame.cget("text")
                and not app.panorama_version_combo.winfo_ismapped()
            ),
            "group_combo_width": int(app.group_combo.cget("width")),
            "account_combo_width": int(app.account_combo.cget("width")),
        }

        group_switch_pass = True
        if len(groups) > 1:
            alternate_group = groups[-2]
            display = next(
                (
                    label
                    for label, value in app.group_display_to_id.items()
                    if int(value) == int(alternate_group["group_id"])
                ),
                None,
            )
            if display:
                app.group_combo.set(display)
                app._on_group_combo(None)
                pump(app, 0.5)
                group_switch_pass = int(app.current_group_id or 0) == int(
                    alternate_group["group_id"]
                )
        results["group_switch"] = {
            "available_groups": len(groups),
            "pass": group_switch_pass,
        }
        results["dpi"] = {
            "windows_dpi_awareness_enabled": bool(app._dpi_awareness_enabled),
            "tk_scale": float(app._ui_dpi_scale),
            "treeview_rowheight": int(app.ui_style.lookup("Treeview", "rowheight")),
            "scale_samples": {
                "100%": _scaled_ui_metric(27, 1.0),
                "125%": _scaled_ui_metric(27, 1.25),
                "150%": _scaled_ui_metric(27, 1.5),
            },
            "pass": float(app._ui_dpi_scale) >= 1.0,
        }
    finally:
        app.destroy()

    formal_after = {
        "development": _database_audit(DEVELOPMENT_PRODUCTION),
        "installed": _database_audit(INSTALLED_PRODUCTION),
    }
    formal_unchanged = formal_before == formal_after
    all_pass = bool(
        all(row["pass"] for row in results["window_sizes"])
        and results["ai_page"]["visible"]
        and results["ai_page"]["click_count"] == 4
        and results["ai_page"]["wheel_result"] == "break"
        and results["ai_page"]["vertical_scrollbar"]
        and results["account_page"]["account_card_count"] == 6
        and results["account_page"]["frame_order_pass"]
        and results["account_page"]["selected_account_changed"]
        and results["account_page"]["team_roster_unchanged"]
        and results["account_page"]["team_card_ids_unchanged"]
        and results["account_page"]["single_global_selector"]
        and results["account_page"]["group_combo_width"] >= 36
        and results["account_page"]["account_combo_width"] >= 36
        and results["group_switch"]["pass"]
        and results["dpi"]["pass"]
        and formal_unchanged
    )
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": "V5.1_UI_LAYOUT_INTERACTION",
        "scope": "仅UI、布局、交互；正式9库只读",
        "screenshots": screenshots,
        "results": results,
        "formal_before": formal_before,
        "formal_after": formal_after,
        "formal_databases_unchanged": formal_unchanged,
        "pass": all_pass,
    }
    output = artifact_root / "acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    latest = ROOT / "artifacts" / "v51_ui_layout_latest.json"
    shutil.copy2(output, latest)
    print(
        json.dumps(
            {
                "pass": all_pass,
                "artifact": str(output),
                "screenshots": screenshots,
                "formal_databases_unchanged": formal_unchanged,
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
