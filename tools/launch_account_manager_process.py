from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


def resolve_gui_python(project_root: Path | None = None) -> Path:
    """Return the GUI interpreter from the project environment.

    ``sys.base_prefix`` must not be used here.  Inside a virtual environment it
    points at the base interpreter, which may not contain project dependencies
    such as pythonnet/clr.
    """

    if project_root is not None:
        root = Path(project_root).resolve()
        candidates = (
            root / ".venv" / "Scripts" / "pythonw.exe",
            Path(sys.executable).with_name("pythonw.exe"),
        )
    else:
        candidates = (Path(sys.executable).with_name("pythonw.exe"),)
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError("没有找到可用的pythonw.exe图形运行时")


def launch_account_manager(project_root: Path, environment: str) -> int:
    if environment != "production":
        raise ValueError("桌面正式入口只允许启动production环境")
    root = project_root.resolve()
    bootstrap = root / "tools" / "run_account_manager_gui.pyw"
    if not bootstrap.is_file():
        raise FileNotFoundError(f"没有找到图形启动程序：{bootstrap}")
    gui_python = resolve_gui_python(root)
    process = subprocess.Popen(
        [str(gui_python), str(bootstrap), "--project-root", str(root)],
        cwd=root,
        close_fds=True,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
    )
    return int(process.pid)


def main() -> int:
    parser = argparse.ArgumentParser(description="启动梦幻账号成长投资助手图形进程")
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--environment", default="production")
    args = parser.parse_args()
    try:
        process_id = launch_account_manager(args.project_root, args.environment)
    except Exception as exc:
        print(f"图形程序启动失败：{exc}")
        return 1
    print(f"ACCOUNT_MANAGER_PROCESS_STARTED：PID={process_id}，环境=production")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
