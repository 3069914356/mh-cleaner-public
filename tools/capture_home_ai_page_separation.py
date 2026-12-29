from __future__ import annotations

import ctypes
import sys
import tempfile
import time
from pathlib import Path

from PIL import ImageGrab


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp


OUTPUT_DIR = PROJECT_ROOT / ".qa" / "home_ai_page_separation"


def pump(app: AccountGrowthApp, seconds: float = 1.5) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update()
        time.sleep(0.03)


def find_window(title: str) -> int:
    hwnd = int(ctypes.windll.user32.FindWindowW(None, title))
    if not hwnd:
        raise RuntimeError(f"未找到窗口：{title}")
    return hwnd


def capture_window(title: str, output: Path) -> None:
    hwnd = find_window(title)
    user32 = ctypes.windll.user32
    user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.25)
    left = ctypes.c_long()
    top = ctypes.c_long()
    right = ctypes.c_long()
    bottom = ctypes.c_long()

    class Rect(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    rect = Rect()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise RuntimeError(f"读取窗口位置失败：{title}")
    image = ImageGrab.grab(
        bbox=(rect.left, rect.top, rect.right, rect.bottom),
        include_layered_windows=True,
        all_screens=True,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)


def seed_data(app: AccountGrowthApp) -> int:
    group_id = app.repository.create_group(
        {
            "group_name": "威海卫109五开（隔离UI验收）",
            "server_name": "山东五区·威海卫",
            "game_mode": "游戏币循环养号",
        }
    )
    names = (
        (1, "执念莫有情", "普陀山", "晶清辅助", "参战账号"),
        (2, "龙V傲云0003", "天宫", "主输出", "参战账号"),
        (3, "飞梦e", "女儿村", "速度输出", "参战账号"),
        (4, "海城苏娜美", "普陀山", "固伤输出", "参战账号"),
        (5, "曼歌引情ε", "大唐官府", "摆摊与仓库", "辅助账号"),
        (6, "S礼VII佳人", "无底洞", "恢复与保障", "参战账号"),
    )
    for slot, name, sect, position, account_type in names:
        account_id = app.repository.upsert_account(
            group_id,
            slot,
            {
                "character_name": name,
                "sect": sect,
                "role_position": position,
                "account_type": account_type,
                "status": "ACTIVE",
            },
        )
        app.repository.save_sections_snapshot(
            account_id,
            {
                "character": {
                    "level": 109,
                    "hp": 4200 + slot * 90,
                    "defense": 980 + slot * 35,
                    "speed": 560 + slot * 18,
                },
                "equipment": [
                    {
                        "slot": "武器",
                        "item_name": f"{slot}号当前武器",
                        "item_level": 100,
                        "primary_stats": f"伤害{330 + slot * 9}",
                    }
                ],
                "pets": [
                    {
                        "pet_name": "日常主宠",
                        "pet_type": "任务宠",
                        "pet_level": 119,
                        "growth": 1.24,
                        "skills_summary": "5技能",
                    }
                ],
                "cultivation": {
                    "attack_cultivation": 7 + slot,
                    "defense_cultivation": 8 + slot,
                },
                "resources": {"game_coin_wan": 1800 + slot * 120},
            },
            snapshot_note="页面职责分离隔离验收数据",
        )
    for goal in ("分析五开当前阶段", "比较账号培养优先级", "检查装备提升方向"):
        run_id = app.analysis_repository.create_analysis_run(
            {
                "group_id": group_id,
                "user_goal": goal,
                "prompt_rule_version": "UI-QA-1",
                "model_parameters": {},
                "snapshot_ids": [],
                "personal_document_ids": [],
                "guide_document_ids": [],
                "price_record_ids": [],
                "investment_ids": [],
                "account_value_record_ids": [],
                "completeness": {},
                "shortfalls": [],
                "evidence_registry": {},
            }
        )
        app.analysis_repository.complete_analysis_run(
            run_id,
            status="COMPLETED",
            raw_output="隔离UI验收分析",
            validation={"passed": True},
            final_output={"summary": goal},
        )
    return group_id


def main() -> int:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mh_home_ai_ui_") as temp_dir:
        root = Path(temp_dir)
        app = AccountGrowthApp(
            root / "accounts.sqlite3",
            root / "knowledge.sqlite3",
            root / "knowledge_text",
            root / "analysis.sqlite3",
            root / "batch.sqlite3",
            root / "dedup.sqlite3",
            root / "runtime.sqlite3",
            root / "rules.sqlite3",
            watch_root=root / "source",
        )
        try:
            app.title("梦幻账号成长投资助手 · 页面职责分离验收")
            app.geometry("1280x900+20+20")
            group_id = seed_data(app)
            app._refresh_groups(select_id=group_id)
            app._refresh_accounts()
            app._last_ai_response_text = (
                "【结论】当前处于数据化养号阶段。优先补齐2号修炼差距，再核对3号速度装备；"
                "保持游戏币现金流，不建议立即进行高投入替换。"
            )
            app._last_ai_response_at = "2026-08-13 20:30:00"
            app._sync_ai_summary_views()

            app._select_navigation_group("首页")
            app._refresh_home(force=True)
            pump(app, 2.2)
            capture_window(app.title(), OUTPUT_DIR / "01_home.png")

            app._select_navigation_group("AI助手")
            app._page_refresh_times.pop("AI助手", None)
            app._refresh_overview()
            pump(app, 1.5)
            capture_window(app.title(), OUTPUT_DIR / "02_ai_page.png")

            app._open_ai_chat_window()
            pump(app, 0.8)
            capture_window("梦幻账号成长投资顾问 · AI聊天", OUTPUT_DIR / "03_chat_window.png")
            app._hide_ai_chat_window()
            pump(app, 0.2)
        finally:
            app.destroy()
    print(OUTPUT_DIR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
