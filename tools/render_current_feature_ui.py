from __future__ import annotations

import io
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageGrab


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.chat_attachments import ChatAttachmentService


SCREENSHOT_DIR = PROJECT_ROOT / ".qa" / "screenshots"
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)


class DeterministicOCR:
    def __call__(self, _image):
        text = (
            "100级 武器\n伤害 380\n命中 450\n四孔\n"
            "特技：破血狂攻\n宝石：8锻红玛瑙\n价格：3000万游戏币"
        )
        return [([0, 0, 1, 1], line, 0.97) for line in text.splitlines()], 0.02


def sample_equipment_image() -> Image.Image:
    image = Image.new("RGB", (1040, 720), "#111827")
    draw = ImageDraw.Draw(image)
    font_path = Path(r"C:\Windows\Fonts\msyh.ttc")
    title_font = ImageFont.truetype(str(font_path), 44)
    body_font = ImageFont.truetype(str(font_path), 34)
    draw.rounded_rectangle((45, 35, 995, 685), radius=22, fill="#fbf4df", outline="#d7b65c", width=5)
    draw.text((90, 70), "青龙偃月刀", font=title_font, fill="#172033")
    rows = (
        "100级 武器", "伤害 380", "命中 450", "四孔",
        "特技：破血狂攻", "宝石：8锻红玛瑙", "价格：3000万游戏币",
    )
    for index, row in enumerate(rows):
        draw.text((100, 165 + index * 68), row, font=body_font, fill="#111827")
    return image


def set_windows_clipboard_image(image: Image.Image) -> None:
    import win32clipboard

    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "BMP")
    dib = buffer.getvalue()[14:]
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, dib)
    finally:
        win32clipboard.CloseClipboard()


def pump(app: AccountGrowthApp, seconds: float = 0.3) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.01)


def wait_for(app: AccountGrowthApp, predicate, timeout: float = 8.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        if predicate():
            return
        time.sleep(0.02)
    raise TimeoutError("等待界面异步状态超时")


def capture_window(app: AccountGrowthApp, path: Path, *, target=None) -> None:
    target = target or app
    host = target if hasattr(target, "attributes") else app
    host.lift()
    try:
        host.attributes("-topmost", True)
    except tk.TclError:
        pass
    target.update_idletasks()
    target.update()
    x, y = target.winfo_rootx(), target.winfo_rooty()
    width, height = target.winfo_width(), target.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + width, y + height), all_screens=True).save(path)
    try:
        host.attributes("-topmost", False)
    except tk.TclError:
        pass


def fake_upgrade_response(app: AccountGrowthApp):
    snapshot_ids = [
        app.repository.get_latest_snapshot(int(account["account_id"]))["snapshot_id"]
        for account in app.repository.list_accounts(int(app.current_group_id))
    ]
    return {
        "response": (
            "# 五开整体提升方案\n\n"
            "## 当前阶段\n当前阶段：109基础完善期。现有事实已经覆盖6个账号，但核心人物数字、装备属性和宝宝成长仍有缺口。\n\n"
            "## 最大短板与提升优先级排序\n"
            "1. 2号龙V攻修5→8，优先使用储备金，不占用流动游戏币。\n"
            "2. 1号、4号核对当前装备伤害、速度与宝石数字，再比较替换收益。\n"
            "3. 补齐参战主宠成长、资质与技能，资料不足时不购买。\n\n"
            "## 装备建议\n逐号比较当前装备数字与目标装备数字；缺少双方数字时不计算提升。\n\n"
            "## 宝宝建议\n优先补齐主宠用途、成长、资质和技能；数据不足不猜测。\n\n"
            "## 修炼建议\n先用储备金处理确定性的修炼缺口，再考虑装备和宝宝。\n\n"
            "## 游戏币预算\n方案A为零人民币、自循环；方案B为低成本游戏币；高投入方案默认暂缓，保护运营现金流。\n\n"
            "## 5号辅助账号\n只分析摆摊、库存和变现，不参与战斗培养。"
        ),
        "analysis_debug": {"snapshot_ids": snapshot_ids, "account_count": 6, "combat_slots": [1, 2, 3, 4, 6]},
    }


def build_app(root: Path) -> AccountGrowthApp:
    app = AccountGrowthApp(
        root / "accounts.sqlite3", root / "knowledge.sqlite3", root / "knowledge_text",
        root / "analysis.sqlite3", root / "batch.sqlite3",
    )
    app.geometry("1280x900+30+30")
    group_id = app.repository.create_group({
        "group_name": "威海卫109五开（隔离验收）", "server_name": "威海卫",
        "notes": "长期目标：129五开",
    })
    names = {
        1: "执念莫有情", 2: "龙V傲云0003", 3: "飞梦e",
        4: "海城苏娜美", 5: "曼歌引情ε", 6: "S礼VII佳人",
    }
    for slot, name in names.items():
        account_id = app.repository.upsert_account(
            group_id, slot,
            {
                "character_name": name, "sect": "天宫" if slot == 2 else "普陀山",
                "role_position": "摆摊/库存" if slot == 5 else "日常战斗",
                "account_type": "辅助账号" if slot == 5 else "参战账号", "status": "ACTIVE",
            },
        )
        app.repository.save_sections_snapshot(
            account_id,
            {
                "identity": {"character_name": name, "slot_no": slot, "server_name": "威海卫"},
                "character": {
                    "level": 109, "hp": 3200 + slot * 100, "mp": 1800,
                    "damage": 1280 if slot in {2, 3} else 980, "defense": 920,
                    "speed": 520 + slot * 8,
                },
                "equipment": [
                    {
                        "slot": "武器", "item_name": f"{slot}号100级武器", "item_level": 100,
                        "damage_stat": 320 + slot * 5, "hit": 420, "gem_type": "红玛瑙",
                        "gem_level": 7, "rune_socket_count": 4,
                    },
                    {"slot": "项链", "item_name": f"{slot}号项链", "item_level": 100, "spirit_stat": 104},
                ],
                "pets": [{
                    "pet_name": f"{slot}号主宠", "pet_level": 109, "pet_type": "任务法宠",
                    "growth": 1.25, "attack_qualification": 1420, "skill_count": 5,
                    "skill_names": "高级魔之心、高级法术暴击、须弥真言", "purpose": "日常任务",
                }],
                "cultivation": {"attack_cultivation": 5 if slot == 2 else 8, "defense_cultivation": 8},
                "resources": {"game_coin_wan": 3000 if slot == 5 else 500, "reserve_coin_wan": 1000},
            },
            source_type="MANUAL", source_priority=100,
        )
    app.advisor_chat_service.ask = lambda *_args, **_kwargs: fake_upgrade_response(app)
    app._refresh_groups(select_id=group_id)
    pump(app, 1.0)
    return app


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="mh_current_ui_qa_") as temporary:
        app = build_app(Path(temporary))
        try:
            app._run_home_ai_upgrade_analysis()
            wait_for(app, lambda: not app._ai_chat_busy and app.analysis_repository.latest_ai_upgrade_analysis(int(app.current_group_id)) is not None)
            app._select_navigation_group("首页")
            pump(app, 0.8)
            capture_window(app, SCREENSHOT_DIR / "qa_home_ai_growth.png")

            app._show_home_ai_upgrade_analysis()
            pump(app, 0.4)
            detail = next(widget for widget in app.winfo_children() if widget.winfo_class() == "Toplevel")
            capture_window(app, SCREENSHOT_DIR / "qa_ai_upgrade_detail.png", target=detail)
            detail.destroy()

            app._select_panorama_account(next(int(a["account_id"]) for a in app.repository.list_accounts(int(app.current_group_id)) if int(a["slot_no"]) == 2))
            app._select_navigation_group("账号")
            wait_for(app, lambda: "攻修" in app.panorama_growth_advice_var.get())
            app.panorama_canvas.yview_moveto(0.0)
            pump(app, 0.5)
            capture_window(app, SCREENSHOT_DIR / "qa_account_growth_route.png")

            app.chat_attachment_service = ChatAttachmentService(
                ocr_factory=lambda: DeterministicOCR(),
                temporary_directory=Path(temporary) / "clipboard",
            )
            app._open_ai_chat_window()
            pump(app, 0.4)
            set_windows_clipboard_image(sample_equipment_image())
            started = time.perf_counter()
            app.ai_chat_input.focus_set()
            app.ai_chat_input.event_generate("<Control-v>")
            pump(app, 0.1)
            clipboard_latency = time.perf_counter() - started
            wait_for(app, lambda: bool(app._ai_chat_attachments) and app._ai_chat_attachments[0].get("status") == "OCR_SUCCESS")
            capture_window(app, SCREENSHOT_DIR / "qa_clipboard_image_preview.png", target=app.home_chat_frame)
            for item in app._ai_chat_attachments:
                item["confirmed"] = True
            app._update_ai_attachment_display()
            app.ai_chat_input.insert("1.0", "这是1号刚买的武器，已经装备上了。")
            app._send_ai_chat()
            wait_for(app, lambda: app._pending_chat_fact_update is not None)
            capture_window(app, SCREENSHOT_DIR / "qa_clipboard_fact_confirmation.png", target=app.home_chat_frame)
            app._cancel_chat_fact_update(announce=False)

            app._ai_chat_attachments.clear()
            app._update_ai_attachment_display()
            app.ai_chat_input.delete("1.0", "end")
            app.ai_chat_input.insert("1.0", "搜索所有梦幻装备资料")
            app._send_ai_chat()
            wait_for(app, lambda: app._pending_knowledge_gap_search is not None)
            capture_window(app, SCREENSHOT_DIR / "qa_knowledge_gap_confirmation.png", target=app.home_chat_frame)
            app.knowledge_gap_search_service.search_adapter.fetcher = lambda _url: (
                b"<?xml version='1.0' encoding='utf-8'?><rss><channel>"
                b"<item><title>Dream Westward Journey equipment official guide</title>"
                b"<link>https://xyq.163.com/introduce/equipment.html</link>"
                b"<description>Official equipment, weapon and usage rules.</description></item>"
                b"<item><title>Player equipment guide</title>"
                b"<link>https://example.com/player-guide</link>"
                b"<description>Player experience only.</description></item>"
                b"</channel></rss>"
            )
            app._start_knowledge_gap_search("ALL")
            wait_for(app, lambda: bool((app._pending_knowledge_gap_search or {}).get("results")))
            capture_window(app, SCREENSHOT_DIR / "qa_knowledge_search_candidates.png", target=app.home_chat_frame)

            (SCREENSHOT_DIR / "qa_ui_metrics.txt").write_text(
                f"clipboard_preview_seconds={clipboard_latency:.4f}\n"
                f"attachment_status={app._ai_chat_attachments[0].get('status') if app._ai_chat_attachments else 'cleared_after_test'}\n"
                "formal_fact_write=not_executed\nknowledge_write=not_executed\n",
                encoding="utf-8",
            )
        finally:
            app.destroy()


if __name__ == "__main__":
    main()
