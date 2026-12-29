from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp


class HomeAIUpgradeAnalysisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.app = AccountGrowthApp(
            root / "accounts.sqlite3", root / "knowledge.sqlite3",
            root / "knowledge_text", root / "analysis.sqlite3", root / "batch.sqlite3",
        )
        self.group_id = self.app.repository.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        names = {
            1: "执念莫有情", 2: "龙V傲云0003", 3: "飞梦e",
            4: "海城苏娜美", 5: "曼歌引情ε", 6: "S礼VII佳人",
        }
        self.account_ids: dict[int, int] = {}
        for slot, name in names.items():
            account_id = self.app.repository.upsert_account(
                self.group_id, slot,
                {
                    "character_name": name, "sect": "天宫" if slot == 2 else "普陀山",
                    "role_position": "摆摊/库存" if slot == 5 else "日常战斗",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                    "status": "ACTIVE",
                },
            )
            self.account_ids[slot] = account_id
            self.app.repository.save_sections_snapshot(
                account_id,
                {
                    "identity": {
                        "character_name": name, "slot_no": slot,
                        "account_type": "辅助账号" if slot == 5 else "参战账号",
                    },
                    "character": {"level": 109, "hp": 3200, "speed": 520},
                    "equipment": [{"slot": "武器", "item_name": f"{slot}号武器", "damage_stat": 320}],
                    "pets": [{"pet_name": f"{slot}号主宠", "pet_level": 109, "skill_count": 4}],
                    "cultivation": {"attack_cultivation": 5 if slot == 2 else 8},
                    "resources": {"game_coin_wan": 3000 if slot == 5 else 500},
                },
                source_type="ACCOUNT_FACT", source_priority=100,
            )
        self.calls: list[str] = []

        def fake_ask(group_id, question, **_kwargs):
            self.calls.append(str(question))
            dragon = self.app.repository.get_latest_snapshot(self.account_ids[2])
            cultivation = int(dragon["cultivation"]["attack_cultivation"])
            first = "龙V攻修5→8" if cultivation < 8 else "核对1号装备数字缺口"
            snapshot_ids = [
                self.app.repository.get_latest_snapshot(account_id)["snapshot_id"]
                for account_id in self.account_ids.values()
            ]
            return {
                "response": (
                    "# 五开整体提升方案\n\n"
                    "## 当前阶段\n当前阶段：109基础完善期\n\n"
                    "## 最大短板与提升优先级排序\n"
                    f"1. {first}\n2. 核对宝宝成长和资质\n3. 低成本补齐宝石符石\n\n"
                    "## 装备建议\n1、2、3、4、6号逐号核对数字差值。\n\n"
                    "## 宝宝建议\n资料不足的字段标记未记录，不猜测。\n\n"
                    "## 修炼建议\n优先使用储备金和游戏币自循环。\n\n"
                    "## 游戏币预算\n比较修炼、装备、宝宝及现金流风险。\n\n"
                    "## 5号辅助账号\n仅分析摆摊、库存和变现，不参与战斗培养。"
                ),
                "analysis_debug": {
                    "snapshot_ids": snapshot_ids,
                    "account_count": 6,
                    "combat_slots": [1, 2, 3, 4, 6],
                },
            }

        self.app.advisor_chat_service.ask = fake_ask
        self.app._refresh_groups(select_id=self.group_id)
        self.app.update()

    def tearDown(self) -> None:
        try:
            self.app.destroy()
        finally:
            try:
                self.temp.cleanup()
            except PermissionError:
                pass

    def wait_for(self, predicate, timeout: float = 10.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.update_idletasks()
            self.app.update()
            if predicate():
                return
            time.sleep(0.02)
        self.fail("等待AI提升分析异步结果超时")

    @staticmethod
    def widget_texts(root) -> list[str]:
        texts: list[str] = []
        for widget in root.winfo_children():
            try:
                value = str(widget.cget("text"))
            except Exception:
                value = ""
            if value:
                texts.append(value)
            texts.extend(HomeAIUpgradeAnalysisTests.widget_texts(widget))
        return texts

    def test_home_has_ai_analysis_not_manual_scheme_buttons(self) -> None:
        texts = self.widget_texts(self.app.home_tab)
        self.assertIn("AI全面分析", texts)
        self.assertIn("查看详细分析", texts)
        self.assertIn("继续问AI", texts)
        self.assertNotIn("新建方案", texts)
        self.assertNotIn("方案管理", texts)

    def test_full_analysis_persists_report_and_excludes_auxiliary_combat(self) -> None:
        self.app._run_home_ai_upgrade_analysis()
        self.wait_for(
            lambda: self.app.analysis_repository.latest_ai_upgrade_analysis(self.group_id) is not None
            and not self.app._ai_chat_busy
            and "龙V攻修5→8" in self.app.home_improvement_scheme_var.get()
        )
        saved = self.app.analysis_repository.latest_ai_upgrade_analysis(self.group_id)
        self.assertEqual("109基础完善期", saved["stage"])
        self.assertEqual(3, len(saved["priorities"]))
        self.assertIn("5号辅助账号", saved["report_text"])
        self.assertIn("不参与战斗培养", saved["report_text"])
        prompt = self.calls[0]
        self.assertIn("1、2、3、4、6号", prompt)
        self.assertIn("5号只分析摆摊、库存和变现", prompt)
        self.assertIn("不是任务清单", prompt)
        self.assertIn("龙V攻修5→8", self.app.home_improvement_scheme_var.get())

    def test_fact_change_invalidates_and_regenerates_analysis(self) -> None:
        self.app._run_home_ai_upgrade_analysis()
        self.wait_for(lambda: len(self.calls) == 1 and not self.app._ai_chat_busy)
        self.app.ai_chat_input.insert("1.0", "2号龙V攻修已经8了。")
        self.app._send_ai_chat()
        self.app.update()
        self.assertIsNotNone(self.app._pending_chat_fact_update)
        self.app._confirm_chat_fact_update()
        self.wait_for(lambda: len(self.calls) >= 2 and not self.app._ai_chat_busy)
        saved = self.app.analysis_repository.latest_ai_upgrade_analysis(self.group_id)
        self.assertNotIn("龙V攻修5→8", saved["priorities"])
        self.assertIn("核对1号装备数字缺口", saved["priorities"])

    def test_switching_account_does_not_call_ai(self) -> None:
        self.app._run_home_ai_upgrade_analysis()
        self.wait_for(lambda: len(self.calls) == 1 and not self.app._ai_chat_busy)
        self.app._select_panorama_account(self.account_ids[3])
        self.app.update()
        time.sleep(0.1)
        self.app.update()
        self.assertEqual(1, len(self.calls))


if __name__ == "__main__":
    unittest.main()
