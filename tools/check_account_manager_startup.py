from __future__ import annotations

import argparse
import importlib
import sqlite3
import sys
from pathlib import Path


MINIMUM_PYTHON = (3, 10)
REQUIRED_IMPORTS = (
    ("tkinter", "Python图形界面组件 tkinter"),
    ("charset_normalizer", "charset-normalizer"),
    ("docx", "python-docx"),
    ("pypdf", "pypdf"),
    ("openpyxl", "openpyxl"),
    ("xlrd", "xlrd"),
    ("openai", "openai"),
    ("webview", "pywebview（Windows WebView2内置浏览器）"),
)
REQUIRED_PROJECT_FILES = (
    "run_account_manager.py",
    "pyproject.toml",
    "src/mh_growth_assistant/app.py",
    "src/mh_growth_assistant/data_environment.py",
    "src/mh_growth_assistant/runtime_database.py",
    "src/mh_growth_assistant/game_rule_database.py",
    "src/mh_growth_assistant/live_sync.py",
    "src/mh_growth_assistant/asset_flow.py",
    "src/mh_growth_assistant/web_learning.py",
    "src/mh_growth_assistant/webview2_host.py",
    "tools/launch_account_manager_process.py",
    "tools/run_account_manager_gui.pyw",
)
PRODUCTION_DATABASES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
)


def collect_startup_issues(project_root: Path, environment: str) -> list[str]:
    root = project_root.resolve()
    issues: list[str] = []

    if environment != "production":
        issues.append("桌面正式入口只允许启动 production 正式数据环境")

    if sys.version_info < MINIMUM_PYTHON:
        current = ".".join(str(item) for item in sys.version_info[:3])
        issues.append(f"Python版本过低：当前{current}，至少需要3.10")

    for relative_path in REQUIRED_PROJECT_FILES:
        path = root / relative_path
        if not path.is_file():
            issues.append(f"缺少必要文件：{path}")

    production_root = root / "data" / "production"
    if not production_root.is_dir():
        issues.append(f"缺少正式数据目录：{production_root}")
    else:
        for file_name in PRODUCTION_DATABASES:
            database_path = production_root / file_name
            if not database_path.is_file():
                issues.append(f"缺少正式数据库：{database_path}")
                continue
            if database_path.stat().st_size <= 0:
                issues.append(f"正式数据库为空：{database_path}")
                continue
            try:
                uri = database_path.resolve().as_uri() + "?mode=ro"
                with sqlite3.connect(uri, uri=True, timeout=2.0) as connection:
                    connection.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
            except sqlite3.Error as exc:
                issues.append(f"正式数据库无法只读打开：{database_path}（{exc}）")

    for module_name, display_name in REQUIRED_IMPORTS:
        try:
            importlib.import_module(module_name)
        except Exception as exc:  # pragma: no cover - platform import details vary
            issues.append(f"缺少或无法加载依赖：{display_name}（{exc}）")

    return issues


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="梦幻账号成长投资助手启动前检查")
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--environment", default="production")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    project_root = args.project_root.resolve()
    print("正在检查梦幻账号成长投资助手……")
    print(f"项目目录：{project_root}")
    print(f"数据环境：{args.environment}（正式数据）")
    print(f"Python：{sys.executable}")

    issues = collect_startup_issues(project_root, args.environment)
    if issues:
        print("\n启动检查失败：")
        for index, issue in enumerate(issues, start=1):
            print(f"  {index}. {issue}")
        print("\n请根据上方原因修复后重试。")
        return 1

    print("STARTUP_CHECK_OK：Python、依赖、程序文件和正式数据库均可用。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
