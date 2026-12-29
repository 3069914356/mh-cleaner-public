from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp


def main() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        app = AccountGrowthApp(
            root / "accounts.sqlite3",
            root / "knowledge.sqlite3",
            root / "knowledge_text",
            root / "analysis.sqlite3",
            root / "batch.sqlite3",
        )
        group_id = app.repository.create_group(
            {"group_name": "性能验收五开", "server_name": "隔离测试服"}
        )
        account_ids: list[int] = []
        for slot in range(1, 7):
            account_id = app.repository.upsert_account(
                group_id,
                slot,
                {
                    "character_name": f"性能角色{slot}",
                    "sect": "普陀山",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                    "role_position": "摆摊专用" if slot == 5 else "参战",
                    "status": "ACTIVE",
                },
            )
            account_ids.append(account_id)
            app.repository.save_sections_snapshot(
                account_id,
                {
                    "character": {"level": 109, "hp": 3000 + slot, "speed": 500 + slot},
                    "equipment": [{"slot": "武器", "item_name": f"武器{slot}", "damage_stat": 300 + slot}],
                    "pets": [{"pet_name": f"任务宠{slot}", "pet_level": 109}],
                    "cultivation": {"attack_cultivation": 10},
                },
            )
        app._refresh_groups(select_id=group_id)
        app.update()
        started = time.perf_counter()
        app._open_ai_chat_window()
        app.update()
        chat_open_ms = (time.perf_counter() - started) * 1000
        sequence = [account_ids[index] for index in (0, 1, 2, 3, 5)] * 4
        durations_ms: list[float] = []
        for account_id in sequence:
            started = time.perf_counter()
            app._select_panorama_account(account_id)
            durations_ms.append((time.perf_counter() - started) * 1000)
        result = {
            "chat_open_ms": round(chat_open_ms, 3),
            "switch_count": len(durations_ms),
            "switch_average_ms": round(sum(durations_ms) / len(durations_ms), 3),
            "switch_max_ms": round(max(durations_ms), 3),
            "all_under_500ms": all(value < 500 for value in durations_ms),
        }
        app.destroy()
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
