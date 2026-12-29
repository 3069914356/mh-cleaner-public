from __future__ import annotations

import tempfile
import time
from pathlib import Path

from PIL import ImageGrab

from mh_growth_assistant.app import AccountGrowthApp


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = PROJECT_ROOT / ".qa" / "guide_center_20260814"


def _pump(app: AccountGrowthApp, seconds: float = 1.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def _capture(app: AccountGrowthApp, output: Path) -> None:
    app.update_idletasks()
    x = app.winfo_rootx()
    y = app.winfo_rooty()
    width = app.winfo_width()
    height = app.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + width, y + height), all_screens=True).save(output)


def _write_guide(path: Path, document_id: str, title: str, body: str) -> None:
    path.write_text(
        "【来源信息】\n"
        f"document_id：{document_id}\n"
        f"原始文件路径：E:\\攻略\\{title}.md\n"
        "文件类型：MD\n"
        "修改时间：2026-08-14T08:00:00+08:00\n"
        "来源信息：隔离验收数据\n"
        "【正文】\n"
        f"# {title}\n{body}\n",
        encoding="utf-8",
    )


def main() -> None:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mh_guide_ui_") as raw_root:
        root = Path(raw_root)
        app = AccountGrowthApp(
            root / "accounts.sqlite3",
            root / "knowledge.sqlite3",
            root / "knowledge_text",
            root / "analysis.sqlite3",
            root / "batch.sqlite3",
            content_analysis_database_path=root / "content.sqlite3",
            runtime_database_path=root / "runtime.sqlite3",
            game_rule_database_path=root / "rules.sqlite3",
        )
        try:
            app.title("梦幻账号成长投资助手 - 攻略中心验收")
            app.geometry("1280x900+24+24")
            guides = root / "guides"
            guides.mkdir()
            _write_guide(
                guides / "109五开抓鬼效率攻略.md",
                "GUIDE-109-GHOST",
                "109五开抓鬼效率攻略",
                "## 核心要求\n适合109五开日常抓鬼，优先补齐修炼、主宠和速度配合。",
            )
            _write_guide(
                guides / "109装备符石提升攻略.md",
                "GUIDE-109-EQUIP",
                "109装备符石提升攻略",
                "## 装备方向\n检查装备、宝石、符石和开孔缺口，按游戏币投入产出排序。",
            )
            _write_guide(
                guides / "109召唤兽培养攻略.md",
                "GUIDE-109-PET",
                "109召唤兽培养攻略",
                "## 召唤兽方向\n结合技能、资质、成长和宠装判断是否继续投入。",
            )
            app.knowledge_repository.sync_knowledge_directory(guides)

            group_id = app.repository.create_group(
                {"group_name": "威海卫109五开（隔离验收）", "server_name": "威海卫"}
            )
            for slot, name in enumerate(("执念莫有情", "龙V傲云0003", "飞梦e", "海城苏娜美", "曼歌引情ε", "S礼VII佳人"), 1):
                account_id = app.repository.upsert_account(
                    group_id,
                    slot,
                    {
                        "character_name": name,
                        "sect": "普陀山" if slot in (1, 4) else "天宫",
                        "account_type": "辅助账号" if slot == 5 else "参战账号",
                        "status": "ACTIVE",
                    },
                )
                app.repository.save_sections_snapshot(
                    account_id,
                    {
                        "character": {"level": 109, "hp": 4000 + slot * 100, "speed": 600 + slot * 10},
                        "equipment": [{"slot": "武器", "item_name": "100级武器", "damage_stat": 330 + slot * 5}],
                        "pets": [] if slot == 5 else [{"pet_name": "任务须弥", "growth": 1.24, "skill_count": 5}],
                        "cultivation": {"attack_cultivation": 5 + slot},
                    },
                    snapshot_note="隔离UI验收",
                )
            app._refresh_groups(select_id=group_id)
            app._select_navigation_group("攻略")
            app.guide_center_ui.refresh()
            _pump(app, 1.8)
            _capture(app, OUTPUT_ROOT / "guide_center.png")

            for index in range(1, 12):
                app.runtime_repository.add_knowledge_candidate(
                    {
                        "candidate_kind": "GUIDE",
                        "target_library": "GUIDE",
                        "title": f"抓鬼攻略历史碎片{index}",
                        "content": f"同一篇抓鬼攻略的第{index}段旧式碎片内容。",
                        "source_type": "网页智能采集",
                        "source_url": "https://example.com/109-guide",
                        "source_name": "隔离验收站点",
                        "content_hash": f"qa-fragment-{index}",
                        "structured_payload": {
                            "capture_id": "qa-capture-one",
                            "page_title": "109五开抓鬼完整攻略",
                        },
                    }
                )
            app._select_navigation_group("网址")
            app.url_resources_ui.refresh()
            _pump(app, 1.8)
            _capture(app, OUTPUT_ROOT / "candidate_management.png")
        finally:
            app.destroy()
    print(OUTPUT_ROOT / "guide_center.png")
    print(OUTPUT_ROOT / "candidate_management.png")


if __name__ == "__main__":
    main()
