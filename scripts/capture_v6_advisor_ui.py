from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import DATABASE_FILENAMES, PRODUCTION


def pump(app: AccountGrowthApp, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def capture(window, output: Path) -> None:
    window.update_idletasks()
    window.lift()
    window.attributes("-topmost", True)
    window.update()
    window.attributes("-topmost", False)
    time.sleep(0.3)
    x, y = window.winfo_rootx(), window.winfo_rooty()
    ImageGrab.grab(
        bbox=(x, y, x + window.winfo_width(), y + window.winfo_height()),
        all_screens=True,
    ).save(output)


def find_labeled_frame(widget, text: str):
    for child in widget.winfo_children():
        try:
            if str(child.cget("text")) == text:
                return child
        except Exception:
            pass
        found = find_labeled_frame(child, text)
        if found is not None:
            return found
    return None


def main() -> int:
    data_root = ROOT / "artifacts" / "v6" / "release_acceptance" / "shortcut_data" / "production"
    output_root = ROOT / "artifacts" / "v6" / "ui"
    output_root.mkdir(parents=True, exist_ok=True)
    app = AccountGrowthApp(
        data_root / DATABASE_FILENAMES["accounts"],
        knowledge_database_path=data_root / DATABASE_FILENAMES["knowledge"],
        knowledge_text_dir=ROOT.parent / "清洗结果" / "knowledge" / "text",
        analysis_database_path=data_root / DATABASE_FILENAMES["analysis"],
        batch_import_database_path=data_root / DATABASE_FILENAMES["batch_import"],
        content_analysis_database_path=data_root / DATABASE_FILENAMES["content_analysis"],
        runtime_database_path=data_root / DATABASE_FILENAMES["runtime"],
        game_rule_database_path=data_root / DATABASE_FILENAMES["rules"],
        watch_root=ROOT.parent / "威海卫",
        data_environment=PRODUCTION,
        environment_manager=None,
    )
    try:
        app.title("梦幻账号成长投资助手 · V6智能顾问验收")
        app.geometry("1280x900+20+20")
        groups = sorted(app.repository.list_groups(), key=lambda row: int(row.get("account_count") or 0))
        if not groups:
            raise RuntimeError("隔离副本没有五开组合")
        app._refresh_groups(select_id=int(groups[-1]["group_id"]))
        app._select_navigation_group("首页")
        pump(app, 5.0)
        v6_center = find_labeled_frame(app.home_content, "V6 老板执行中心")
        if v6_center is None:
            raise RuntimeError("未找到V6老板执行中心")
        content_height = max(1, app.home_content.winfo_reqheight())
        app.home_canvas.yview_moveto(max(0.0, (v6_center.winfo_y() - 80) / content_height))
        pump(app, 0.5)
        home = output_root / "01_v6_boss_execution_center.png"
        capture(app, home)

        app._open_v6_execution_center()
        pump(app, 0.5)
        children = [item for item in app.winfo_children() if item.winfo_class() == "Toplevel"]
        if not children:
            raise RuntimeError("AI执行计划中心未打开")
        execution = output_root / "02_v6_execution_plan.png"
        capture(children[-1], execution)
        result = {
            "home": str(home),
            "execution": str(execution),
            "execution_summary": app.home_v6_execution_var.get(),
            "asset_summary": app.home_v6_asset_var.get(),
            "report_summary": app.home_v6_report_var.get(),
            "pass": all(
                value and "正在" not in value
                for value in (
                    app.home_v6_execution_var.get(),
                    app.home_v6_asset_var.get(),
                    app.home_v6_report_var.get(),
                )
            ),
        }
        (output_root / "acceptance.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["pass"] else 1
    finally:
        app.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
