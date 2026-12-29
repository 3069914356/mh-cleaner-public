from __future__ import annotations

import sys
import time
import shutil
from pathlib import Path

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import (
    DATABASE_FILENAMES,
    DataEnvironmentManager,
    TEST,
)


DATA = ROOT / "artifacts" / "core_knowledge_advisor_v92_acceptance" / "isolated_databases"
OUT = ROOT / "artifacts" / "v92" / "ui"
UI_DATA = ROOT / "artifacts" / "v92" / "ui_data"


def pump(app: AccountGrowthApp, seconds: float = 0.8) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def pump_until(app: AccountGrowthApp, predicate, timeout: float = 12.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        if predicate():
            return
        time.sleep(0.03)
    raise TimeoutError("界面后台刷新未在限定时间完成")


def capture(app: AccountGrowthApp, path: Path) -> None:
    app.update_idletasks()
    app.deiconify()
    app.lift()
    app.attributes("-topmost", True)
    app.update()
    app.attributes("-topmost", False)
    time.sleep(0.25)
    x, y = app.winfo_rootx(), app.winfo_rooty()
    ImageGrab.grab(
        bbox=(x, y, x + app.winfo_width(), y + app.winfo_height()), all_screens=True
    ).save(path)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    manager = DataEnvironmentManager(UI_DATA)
    manager.ensure_layout(migrate_legacy=False)
    test_paths = manager.paths_for(TEST)
    for filename in DATABASE_FILENAMES.values():
        shutil.copy2(DATA / filename, test_paths.root / filename)
    manager.backup_environment(TEST, reason="V9.2界面验收隔离备份")
    app = AccountGrowthApp(
        test_paths.accounts,
        knowledge_database_path=test_paths.knowledge,
        knowledge_text_dir=ROOT.parent / "清洗结果" / "knowledge" / "text",
        analysis_database_path=test_paths.analysis,
        batch_import_database_path=test_paths.batch_import,
        content_analysis_database_path=test_paths.content_analysis,
        runtime_database_path=test_paths.runtime,
        game_rule_database_path=test_paths.rules,
        watch_root=ROOT.parent / "威海卫",
        data_environment=TEST,
        environment_manager=manager,
    )
    try:
        app.title("梦幻账号成长投资助手 V9.2 最终界面验收（隔离数据）")
        app.geometry("1380x920+10+10")
        pump(app, 1.2)

        app._select_navigation_group("首页")
        pump(app, 1.2)
        capture(app, OUT / "01_五开驾驶舱.png")

        app._select_navigation_group("AI助手")
        pump(app, 1.0)
        capture(app, OUT / "02_AI助手入口.png")

        app._select_navigation_group("账号")
        pump(app, 1.2)
        capture(app, OUT / "03_账号投资面板.png")

        app._select_navigation_group("每日活动")
        pump(app, 1.0)
        capture(app, OUT / "04_每日活动中心.png")

        app._select_navigation_group("项目健康")
        pump_until(
            app,
            lambda: "maintenance" not in app.v9_decision_hub_ui._busy,
        )
        pump(app, 0.3)
        capture(app, OUT / "05_项目健康中心.png")
    finally:
        app.destroy()
    print(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
