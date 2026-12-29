from __future__ import annotations

import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import DataEnvironmentManager, PRODUCTION


OUTPUT = ROOT / ".qa" / "ai_advisor_v5"


def clone_database(source: Path, target: Path) -> None:
    with sqlite3.connect(source) as source_connection:
        with sqlite3.connect(target) as target_connection:
            source_connection.backup(target_connection)


def pump(app: AccountGrowthApp, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def capture(app: AccountGrowthApp, output: Path) -> None:
    app.update_idletasks()
    app.lift()
    app.attributes("-topmost", True)
    app.update()
    app.attributes("-topmost", False)
    time.sleep(0.15)
    x, y = app.winfo_rootx(), app.winfo_rooty()
    ImageGrab.grab(
        bbox=(x, y, x + app.winfo_width(), y + app.winfo_height()),
        all_screens=True,
    ).save(output)


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    paths = DataEnvironmentManager(ROOT / "data").paths_for(PRODUCTION)
    with tempfile.TemporaryDirectory(prefix="ai-advisor-v5-ui-") as temporary:
        temp_root = Path(temporary)
        copied: dict[str, Path] = {}
        for name in (
            "accounts", "knowledge", "analysis", "batch_import",
            "content_analysis", "runtime", "rules",
        ):
            target = temp_root / getattr(paths, name).name
            clone_database(getattr(paths, name), target)
            copied[name] = target
        app = AccountGrowthApp(
            copied["accounts"],
            knowledge_database_path=copied["knowledge"],
            knowledge_text_dir=ROOT.parent / "清洗结果" / "knowledge" / "text",
            analysis_database_path=copied["analysis"],
            batch_import_database_path=copied["batch_import"],
            content_analysis_database_path=copied["content_analysis"],
            runtime_database_path=copied["runtime"],
            game_rule_database_path=copied["rules"],
            watch_root=ROOT.parent / "威海卫",
            data_environment=PRODUCTION,
            environment_manager=None,
        )
        try:
            app._start_trusted_folder_sync = lambda *, auto=False: None
            app.title("梦幻账号成长投资助手 · AI顾问V5验收")
            app.geometry("1280x900+20+20")
            groups = sorted(
                app.repository.list_groups(),
                key=lambda row: int(row.get("account_count") or 0),
            )
            app._refresh_groups(select_id=int(groups[-1]["group_id"]))
            app._select_navigation_group("首页")
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                pump(app, 0.1)
                status = str(app.home_daily_advisor_status_var.get())
                if "正在" not in status and "生成" not in status:
                    break
            app.home_canvas.yview_moveto(0.0)
            pump(app, 0.5)
            capture(app, OUTPUT / "ai_advisor_v5_home.png")
            print(OUTPUT / "ai_advisor_v5_home.png")
        finally:
            app.destroy()


if __name__ == "__main__":
    main()
