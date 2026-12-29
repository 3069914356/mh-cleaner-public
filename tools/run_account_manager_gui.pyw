from __future__ import annotations

import argparse
import sys
import traceback
from datetime import datetime
from pathlib import Path


def _show_startup_error(project_root: Path, detail: str) -> None:
    log_directory = project_root / "logs"
    log_directory.mkdir(parents=True, exist_ok=True)
    log_path = log_directory / (
        "account_manager_startup_error_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".log"
    )
    log_path.write_text(detail, encoding="utf-8")
    try:
        from tkinter import messagebox

        messagebox.showerror(
            "梦幻账号成长投资助手启动失败",
            "程序启动时遇到错误，未进入正式数据界面。\n\n"
            f"错误记录：{log_path}\n\n请将该文件交给维护人员。",
        )
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--project-root", type=Path, required=True)
    args = parser.parse_args()
    project_root = args.project_root.resolve()
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    try:
        import run_account_manager

        sys.argv = [str(project_root / "run_account_manager.py"), "--environment", "production"]
        return int(run_account_manager.main())
    except BaseException:
        _show_startup_error(project_root, traceback.format_exc())
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
