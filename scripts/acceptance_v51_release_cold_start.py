from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time


ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
DATA_ROOT = ROOT / "artifacts" / "v51_final_cold_start" / "data"
OUTPUT = ROOT / "artifacts" / "v51_final_cold_start" / "acceptance.json"
DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
)


def main() -> int:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["MH_ASSISTANT_DATA_ROOT"] = str(DATA_ROOT)
    runs = []
    for run_no in (1, 2):
        started = time.perf_counter()
        completed = subprocess.run(
            [str(EXE), "--ui-smoke-test", "--environment", "production"],
            env=env,
            capture_output=True,
            timeout=90,
        )
        runs.append(
            {
                "run": run_no,
                "exit_code": completed.returncode,
                "elapsed_seconds": round(time.perf_counter() - started, 3),
            }
        )

    production = DATA_ROOT / "production"
    databases = []
    for name in DATABASE_NAMES:
        path = production / name
        integrity = "missing"
        if path.is_file():
            with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as connection:
                integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        databases.append({"name": name, "exists": path.is_file(), "integrity": integrity})

    passed = all(item["exit_code"] == 0 for item in runs) and all(
        item["exists"] and item["integrity"] == "ok" for item in databases
    )
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pass": passed,
        "exe": str(EXE),
        "data_root": str(DATA_ROOT),
        "runs": runs,
        "database_count": len(databases),
        "databases": databases,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"pass": passed, "runs": runs, "database_count": len(databases)}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
