from __future__ import annotations

import sys
import time
from pathlib import Path

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import DATABASE_FILENAMES, TEST


DATA = ROOT / "artifacts" / "v91" / "acceptance" / "isolated_restore"
OUT = ROOT / "artifacts" / "v91" / "ui"


def pump(app: AccountGrowthApp, seconds: float = 0.6) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def capture(app: AccountGrowthApp, path: Path) -> None:
    app.update_idletasks()
    app.deiconify()
    app.lift()
    app.attributes("-topmost", True)
    app.update()
    app.attributes("-topmost", False)
    time.sleep(0.2)
    x, y = app.winfo_rootx(), app.winfo_rooty()
    ImageGrab.grab(
        bbox=(x, y, x + app.winfo_width(), y + app.winfo_height()), all_screens=True
    ).save(path)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    app = AccountGrowthApp(
        DATA / DATABASE_FILENAMES["accounts"],
        knowledge_database_path=DATA / DATABASE_FILENAMES["knowledge"],
        knowledge_text_dir=ROOT.parent / "清洗结果" / "knowledge" / "text",
        analysis_database_path=DATA / DATABASE_FILENAMES["analysis"],
        batch_import_database_path=DATA / DATABASE_FILENAMES["batch_import"],
        content_analysis_database_path=DATA / DATABASE_FILENAMES["content_analysis"],
        runtime_database_path=DATA / DATABASE_FILENAMES["runtime"],
        game_rule_database_path=DATA / DATABASE_FILENAMES["rules"],
        watch_root=ROOT.parent / "威海卫",
        data_environment=TEST,
        environment_manager=None,
    )
    try:
        app.title("梦幻账号成长投资助手 V9.1 界面验收（隔离数据）")
        app.geometry("1380x920+10+10")
        pump(app, 0.8)

        app._navigate_to_page(app.v8_advisor_ui.operations_frame)
        pump(app)
        capture(app, OUT / "01_经营数据中心.png")

        app._navigate_to_page(app.v9_decision_hub_ui.maintenance_frame)
        app.v9_decision_hub_ui._show_evidence_center()
        pump(app)
        capture(app, OUT / "02_项目健康与证据中心.png")

        app._navigate_to_page(app.third_stage_ui.model_tab)
        pump(app)
        capture(app, OUT / "03_模型设置与模板.png")
    finally:
        app.destroy()
    print(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
