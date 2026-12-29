from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.daily_decision import DailyDecisionService
from mh_growth_assistant.growth_tasks import GrowthTaskService
from mh_growth_assistant.repository import GrowthRepository


class KnowledgeStub:
    def search_knowledge(self, _query: str, *, limit=8, **_kwargs):
        return [
            {
                "document_id": "DOC-V083-1",
                "document_title": "109五开修炼装备攻略",
                "category": "修炼技能",
                "tags": "109 五开 修炼 装备 宝宝",
                "location": "正文第20行",
                "snippet": "提升前先比较账号定位、修炼和装备短板。",
            }
        ][:limit]

    def search_personal(self, *_args, **_kwargs):
        return [
            {
                "personal_document_id": 7,
                "file_name": "DeepSeek旧方案.md",
                "source_type": "AI历史方案",
                "content_type": "历史AI分析方案",
                "reference_only": True,
                "reference_role": "reference_only",
                "source": "DeepSeek",
                "snippet": "历史建议先买装备。",
            }
        ]


class FakeModel:
    def __init__(self, content: str):
        self.content = content
        self.calls = []

    def chat(self, profile, api_key, messages):
        self.calls.append((profile, api_key, messages))
        return {"content": self.content, "usage": {"total_tokens": 88}}


def formal_answer(snapshot_id: int, *, with_plans: bool = True, prices: tuple[int, ...] = ()) -> str:
    price_text = "".join(f"、price_record_id:{value}" for value in prices)
    plans = (
        "方案A：零人民币方案，先用储备金。\n"
        "方案B：低成本游戏币投入方案，分阶段执行并保留运营资金。\n"
        "方案C：高投入方案，如涉及现金则标注现金投入方案（非优先）。\n"
        "【资金来源】当前游戏币或储备金。\n"
        "【游戏币成本】待核算。\n"
        "【提升效果】定性改善账号完整度。\n"
        "【周期】按当前产出分阶段。\n"
        "【替代方案】先用自产资源。\n"
        "【回本逻辑】通过效率与账号出售价值形成回报。"
        if with_plans else "只给一个方案。"
    )
    return (
        "【结论】\n先核对当前事实再投入。\n\n"
        f"【依据】\n【已知事实】\nsnapshot_id:{snapshot_id}、document_id:DOC-V083-1{price_text}\n\n"
        f"【分析】\n【分析推测】\n{plans}\n\n"
        "【风险】\n历史价格和历史AI方案都可能过时。\n\n"
        "【建议】\n【建议方案】\n先确认任务，再按用户选择执行。"
    )


class V083Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.knowledge = KnowledgeStub()
        self.group_id = self.accounts.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        self.account_ids = {}
        self.snapshot_ids = {}
        for slot in range(1, 7):
            auxiliary = slot == 5
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": "龙V傲云0003" if slot == 2 else f"真实角色{slot}",
                    "sect": "天宫" if slot in (2, 3) else "普陀山",
                    "account_type": "辅助账号" if auxiliary else "参战账号",
                    "role_position": "摆摊专用·不参战" if auxiliary else "参战",
                    "status": "ACTIVE",
                },
            )
            self.account_ids[slot] = account_id
            sections = {
                "character": {"level": 109, "speed": 500 + slot, "damage": 1000 + slot},
                "resources": {"inventory_summary": "仓库" if auxiliary else "日常资源"},
            }
            if not auxiliary:
                sections.update(
                    {
                        "equipment": [{"slot": "鞋子", "item_name": "任务鞋"}],
                        "pets": [{"pet_name": "任务宠", "skills_summary": "连击"}],
                        "cultivation": {
                            "attack_cultivation": 5 if slot == 2 else 10,
                            "spell_cultivation": 10,
                        },
                    }
                )
            saved = self.accounts.save_sections_snapshot(account_id, sections)
            self.snapshot_ids[slot] = int(saved["snapshot_id"])
        self.analysis.get_model_profile = lambda *_args, **_kwargs: {
            "current_version_id": 1,
            "model_name": "mock-v083",
            "api_base_url": "https://example.invalid/v1",
            "temperature": 0.1,
            "max_output_tokens": 2000,
            "timeout_seconds": 30,
            "retry_count": 0,
            "extra_parameters": {},
        }
        self.analysis.get_model_api_key = lambda *_args, **_kwargs: "sk-test"
        self.daily = DailyDecisionService(self.accounts, self.analysis, self.knowledge)
        self.tasks = GrowthTaskService(self.accounts, self.analysis)

    def tearDown(self):
        self.temp.cleanup()

    def _advisor(self, answer: str):
        model = FakeModel(answer)
        return (
            AdvisorChatService(
                self.accounts, self.analysis, self.knowledge,
                client_factory=lambda: model,
            ),
            model,
        )

    def _price(self, name: str, amount: float) -> int:
        return self.analysis.add_price_record(
            {
                "item_type": "装备", "standard_name": name,
                "attribute_spec": "109任务装备", "server_name": "威海卫",
                "price_amount": amount, "currency": "GAME_COIN_WAN", "quantity": 1,
                "price_unit": "件", "observed_date": "2026-08-10",
                "source": "用户历史记录", "user_note": "非实时行情",
                "raw_text": f"{name}{amount}万",
            }
        )

    def test_01_task_schema_and_append_only_events(self):
        task = self.tasks.create_user_task(
            self.group_id,
            {"task_name": "核对装备", "target_text": "完成核对", "reason": "用户要求"},
        )
        self.analysis.update_growth_task_status(task["growth_task_id"], "IN_PROGRESS")
        events = self.analysis.list_growth_task_events(task["growth_task_id"])
        self.assertEqual(["CREATED", "STATUS_CHANGED"], [item["event_type"] for item in events])

    def test_02_ai_tasks_are_generated_and_deduplicated(self):
        payload = self.daily.build(self.group_id)
        first = self.tasks.sync_ai_tasks(self.group_id, payload)
        second = self.tasks.sync_ai_tasks(self.group_id, payload)
        self.assertGreaterEqual(len(first["created"]), 1)
        self.assertEqual(0, len(second["created"]))
        self.assertGreaterEqual(len(second["reused"]), 1)

    def test_03_user_created_task_is_distinguished(self):
        task = self.tasks.create_user_task(
            self.group_id,
            {
                "account_id": self.account_ids[1], "task_name": "用户任务",
                "target_text": "完成", "reason": "手动安排",
            },
        )
        self.assertEqual("USER_CREATED", task["source_type"])
        self.assertEqual(self.snapshot_ids[1], task["baseline_snapshot_id"])

    def test_04_chat_does_not_update_or_complete_task_management(self):
        created = self.tasks.sync_ai_tasks(self.group_id, self.daily.build(self.group_id))
        task_ids = [item["growth_task_id"] for item in created["created"]]
        before = {
            task_id: self.analysis.get_growth_task(task_id)["status"]
            for task_id in task_ids
        }
        advisor, model = self._advisor(formal_answer(self.snapshot_ids[2], with_plans=False))
        result = advisor.ask(self.group_id, "龙V攻修已经8了")
        self.assertFalse(result["blocked"])
        self.assertIsNone(result["task_action"])
        self.assertFalse(result["task_sync"]["enabled"])
        after = {
            task_id: self.analysis.get_growth_task(task_id)["status"]
            for task_id in task_ids
        }
        self.assertEqual(before, after)
        self.assertEqual(1, len(model.calls))

    def test_05_user_defer_decision_becomes_long_term_memory(self):
        advisor, _model = self._advisor(formal_answer(self.snapshot_ids[1], with_plans=False))
        result = advisor.ask(
            self.group_id,
            "这个建议先不做，我想先攒钱。",
            conversation=[{"role": "assistant", "content": "建议购买120鞋。"}],
        )
        self.assertFalse(result["blocked"])
        decisions = self.analysis.list_user_decisions(self.group_id)
        self.assertEqual("先不", decisions[0]["user_choice"])
        self.assertIn("建议购买120鞋", decisions[0]["recommendation"])

    def test_06_deep_account_context_has_horizontal_and_vertical_evidence(self):
        self.accounts.save_sections_snapshot(
            self.account_ids[1],
            {"character": {"level": 109, "speed": 560, "damage": 1050}},
            snapshot_note="人物属性更新",
        )
        latest = self.accounts.get_latest_snapshot(self.account_ids[1])
        advisor, _model = self._advisor(formal_answer(latest["snapshot_id"], with_plans=False))
        result = advisor.ask(self.group_id, "比较1号和4号当前短板")
        self.assertFalse(result["blocked"])
        self.assertEqual(5, len(result["context"]["horizontal_account_comparison"]))
        self.assertFalse(result["context"]["vertical_snapshot_changes"])
        self.assertFalse(result["context"]["snapshot_history"])
        historical = advisor.ask(self.group_id, "比较1号和4号历史变化")
        self.assertTrue(historical["context"]["vertical_snapshot_changes"])
        self.assertEqual(2, len(historical["context"]["snapshot_history"]))

    def test_07_equipment_analysis_requires_three_alternatives(self):
        advisor, _model = self._advisor(formal_answer(self.snapshot_ids[1], with_plans=False))
        result = advisor.ask(self.group_id, "我的鞋子是否需要更换")
        self.assertFalse(result["blocked"])
        self.assertTrue(result["provider_blocked"])
        self.assertTrue(result["degraded"])
        self.assertIn("缺少游戏币自循环方案：方案A：零人民币方案", result["response"])
        self.assertIn("方案A：零人民币方案", result["response"])

    def test_08_price_analysis_uses_two_matching_user_samples(self):
        ids = (self._price("鞋子", 3000), self._price("鞋子", 3600))
        advisor, _model = self._advisor(
            formal_answer(self.snapshot_ids[1], with_plans=False, prices=ids)
        )
        result = advisor.ask(self.group_id, "109鞋子3000万贵不贵")
        self.assertFalse(result["blocked"])
        self.assertEqual(2, len(result["context"]["price_records"]))

    def test_09_historical_ai_plan_is_reference_only(self):
        advisor, model = self._advisor(formal_answer(self.snapshot_ids[1], with_plans=False))
        result = advisor.ask(self.group_id, "分析我的五开")
        self.assertFalse(result["blocked"])
        prompt = model.calls[0][2][-1]["content"]
        self.assertIn('"reference_only": true', prompt)
        self.assertIn("AI历史方案仅供参考", prompt)

    def test_10_missing_group_refuses_to_fabricate(self):
        advisor, model = self._advisor(formal_answer(self.snapshot_ids[1], with_plans=False))
        result = advisor.ask(None, "分析我的账号")
        self.assertTrue(result["blocked"])
        self.assertIn("当前资料不足，无法确定。", result["response"])
        self.assertEqual([], model.calls)


if __name__ == "__main__":
    unittest.main()
