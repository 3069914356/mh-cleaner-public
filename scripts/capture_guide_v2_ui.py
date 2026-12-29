from __future__ import annotations

import tempfile
import time
from pathlib import Path

from PIL import ImageGrab

from mh_growth_assistant.app import AccountGrowthApp


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = PROJECT_ROOT / ".qa" / "guide_understanding_v2_20260814"


def _pump(app: AccountGrowthApp, seconds: float = 1.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def _capture(app: AccountGrowthApp, name: str) -> Path:
    app.update_idletasks()
    path = OUTPUT_ROOT / name
    ImageGrab.grab(
        bbox=(
            app.winfo_rootx(), app.winfo_rooty(),
            app.winfo_rootx() + app.winfo_width(),
            app.winfo_rooty() + app.winfo_height(),
        ),
        all_screens=True,
    ).save(path)
    return path


def _write_guide(path: Path, document_id: str, body: str) -> None:
    path.write_text(
        "【来源信息】\n"
        f"document_id：{document_id}\n"
        f"原始文件路径：E:\\攻略\\{path.name}\n"
        "文件类型：MD\n"
        "修改时间：2026-08-14T12:00:00+08:00\n"
        "来源信息：攻略理解2.0隔离验收\n"
        "【正文】\n"
        f"# {path.stem}\n{body}\n",
        encoding="utf-8",
    )


def main() -> None:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="guide_v2_ui_") as raw_root:
        root = Path(raw_root)
        app = AccountGrowthApp(
            root / "accounts.sqlite3", root / "knowledge.sqlite3",
            root / "knowledge_text", root / "analysis.sqlite3", root / "batch.sqlite3",
            content_analysis_database_path=root / "content.sqlite3",
            runtime_database_path=root / "runtime.sqlite3",
            game_rule_database_path=root / "rules.sqlite3",
        )
        try:
            app.title("梦幻账号成长投资助手 - 攻略理解2.0验收")
            app.geometry("1280x900+22+22")
            guides = root / "guides"
            guides.mkdir()
            _write_guide(
                guides / "000军火攻略大纲.md", "GUIDE-V2-ECONOMY",
                "## 经营逻辑\n摆摊收货后记录成交价、利润和库存周转，价格样本不足时不估算收益。",
            )
            _write_guide(
                guides / "2025-01-007工匠清体流程.md", "GUIDE-V2-RESOURCE",
                "## 清体流程\n由5号摆摊账号管理体力、活力、仓库和材料，不参与战斗评分。",
            )
            _write_guide(
                guides / "2025-07-全新天罡星攻略.md", "GUIDE-V2-COMBAT",
                "## 战斗准备\n天罡挑战需要核对五个参战账号的装备、主宠和修炼。",
            )
            _write_guide(
                guides / "015召唤兽成长表.md", "GUIDE-V2-REFERENCE",
                "## 数据表\n记录召唤兽成长、资质和技能规则，仅提供资料查询。",
            )
            _write_guide(
                guides / "109五开修炼提升路线.md", "GUIDE-V2-GROWTH",
                "## 养成方向\n结合当前阶段、资源和现金流比较修炼、装备与宝宝投入。",
            )
            app.knowledge_repository.sync_knowledge_directory(guides)
            group_id = app.repository.create_group({"group_name": "威海卫109五开", "server_name": "威海卫"})
            for slot in range(1, 7):
                account_id = app.repository.upsert_account(
                    group_id, slot,
                    {
                        "character_name": f"验收角色{slot}", "sect": "普陀山",
                        "account_type": "辅助账号" if slot == 5 else "参战账号",
                    },
                )
                app.repository.save_sections_snapshot(
                    account_id,
                    {
                        "character": {"level": 109, "health": 4200, "defense": 1050, "speed": 620},
                        "equipment": [{"slot": "武器", "item_name": "100级武器", "damage_stat": 380}],
                        "pets": [] if slot == 5 else [{"pet_name": "任务宠", "growth": 1.24}],
                        "cultivation": {"attack_cultivation": 8, "defense_cultivation": 8},
                        "resources": {"game_coin_wan": 3000, "reserve_coin_wan": 800, "warehouse": "已记录"},
                    },
                    snapshot_note="攻略理解2.0隔离验收",
                )
            app._refresh_groups(select_id=group_id)
            app.guide_center_service.refresh_understandings()
            app._select_navigation_group("攻略")
            app.guide_center_ui.refresh()
            _pump(app, 1.2)
            print(_capture(app, "guide_v2_catalog.png"))

            military = next(
                row for row in app.guide_center_service.list_guides(limit=100)
                if "军火" in row["title"]
            )
            app.guide_center_ui.open_guide(military)
            deadline = time.monotonic() + 8
            while "正在" in app.guide_center_ui.fit_var.get() and time.monotonic() < deadline:
                _pump(app, 0.1)
            _pump(app, 0.5)
            print(_capture(app, "guide_v2_economy_analysis.png"))
        finally:
            app.destroy()


if __name__ == "__main__":
    main()
