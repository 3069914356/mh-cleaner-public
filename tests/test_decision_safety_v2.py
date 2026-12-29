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
from mh_growth_assistant.decision_policy import DECISION_RULE_VERSION, SELF_CHECK_ITEMS
from mh_growth_assistant.repository import GrowthRepository


class KnowledgeWithHistory:
    def search_knowledge(self, _query: str, *, limit=8, **_kwargs):
        return [
            {
                "document_id": "DOC-SAFETY-V2",
                "document_title": "109五开低成本养号攻略",
                "category": "五开攻略",
                "tags": "109 五开 游戏币 养号",
                "location": "正文第12行",
                "snippet": "优先使用游戏币和自产资源，并保留运营资金。",
            }
        ][:limit]

    def search_personal(self, *_args, **_kwargs):
        return [
            {
                "personal_document_id": 88,
                "file_name": "DeepSeek旧方案.md",
                "source_type": "AI历史方案",
                "content_type": "历史AI分析方案",
                "reference_only": True,
                "reference_role": "reference_only",
                "source": "DeepSeek",
                "snippet": "旧方案曾推测速度9999，仅供参考。",
            }
        ]


class SequenceModel:
    def __init__(self, *responses: str):
        self.responses = list(responses)
        self.calls = []

    def chat(self, profile, api_key, messages):
        self.calls.append(messages)
        index = min(len(self.calls) - 1, len(self.responses) - 1)
        return {"content": self.responses[index], "usage": {"total_tokens": 1}}


def account_answer(snapshot_id: int) -> str:
    return (
        "【结论】\n先按当前确认快照核对短板。\n\n"
        f"【依据】\n【已知事实】\nsnapshot_id:{snapshot_id}、document_id:DOC-SAFETY-V2\n\n"
        "【分析】\n【分析推测】\n攻略与当前资料支持先做低成本核对，但改善结果仍需复盘。\n\n"
        "【风险】\n历史AI方案仅供参考，不能覆盖当前事实。\n\n"
        "【建议】\n【建议方案】\n先补齐缺失资料，再由用户确认执行。"
    )


def investment_answer(snapshot_id: int, *, warehouse: bool = False) -> str:
    warehouse_text = (
        "仓库物品先比较自用价值与出售价值，再决定使用或变现。"
        if warehouse else "不把未核价物品当作免费资源。"
    )
    return (
        "【结论】\n优先执行零人民币、低占用的游戏币自循环方案。\n\n"
        f"【依据】\n【已知事实】\nsnapshot_id:{snapshot_id}、document_id:DOC-SAFETY-V2\n\n"
        "【分析】\n【分析推测】\n当前建议以确认快照和攻略为依据，提升效果与回报只作定性推测。\n"
        f"{warehouse_text}\n\n"
        "【风险】\n需要保留运营资金；资料或价格变化会影响结论。\n\n"
        "【建议】\n【建议方案】\n"
        "方案A：零人民币方案，优先当前游戏币、储备金和自产资源。\n"
        "方案B：低成本游戏币投入方案，分阶段投入并保留流动资金。\n"
        "方案C：高投入方案，如确需人民币则属于现金投入方案（非优先）。\n"
        "【资金来源】当前游戏币、储备金、仓库资产变现或日常游戏产出。\n"
        "【游戏币成本】资料有证据后再核算，不只显示人民币。\n"
        "【提升效果】兼顾运营效率、账号完整度和账号出售价值。\n"
        "【周期】按日常产出分阶段执行。\n"
        "【替代方案】先使用自产资源或暂缓购买。\n"
        "【回本逻辑】通过效率改善、继续产出和未来出售价值形成回报，不承诺收益。"
    )


class DecisionSafetyV2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.knowledge = KnowledgeWithHistory()
        self.group_id = self.accounts.create_group(
            {"group_name": "安全规则测试五开", "server_name": "威海卫"}
        )
        self.account_ids = {}
        self.snapshot_ids = {}
        for slot in range(1, 7):
            auxiliary = slot == 5
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": f"规则测试{slot}",
                    "sect": "普陀山",
                    "account_type": "辅助账号" if auxiliary else "参战账号",
                    "role_position": "摆摊专用·不参战" if auxiliary else "参战",
                    "status": "ACTIVE",
                },
            )
            self.account_ids[slot] = account_id
            sections = {
                "character": {"level": 109, "speed": 620 + slot},
                "resources": {
                    "game_coin_wan": 1200 + slot,
                    "reserve_coin_wan": 500,
                    "inventory_summary": "仓库宝宝装备" if auxiliary else "日常自产资源",
                },
            }
            if not auxiliary:
                sections.update(
                    {
                        "equipment": [
                            {
                                "slot": "鞋子",
                                "item_name": "当前速度鞋",
                                "speed_stat": 55,
                                "agility_stat": 40,
                            }
                        ],
                        "pets": [
                            {
                                "pet_name": "当前任务宠",
                                "growth": 1.25,
                                "skill_count": 7,
                                "skills": ["连击", "必杀"],
                            }
                        ],
                        "cultivation": {"spell_cultivation": 10},
                    }
                )
            saved = self.accounts.save_sections_snapshot(account_id, sections)
            self.snapshot_ids[slot] = int(saved["snapshot_id"])
        self.analysis.get_model_profile = lambda *_args, **_kwargs: {
            "current_version_id": 1,
            "model_name": "mock-v2",
            "api_base_url": "https://example.invalid/v1",
            "temperature": 0.1,
            "max_output_tokens": 2000,
            "timeout_seconds": 30,
            "retry_count": 0,
            "extra_parameters": {},
        }
        self.analysis.get_model_api_key = lambda *_args, **_kwargs: "sk-test"

    def tearDown(self):
        self.temp.cleanup()

    def _service(self, *responses: str):
        model = SequenceModel(*responses)
        service = AdvisorChatService(
            self.accounts,
            self.analysis,
            self.knowledge,
            client_factory=lambda: model,
        )
        return service, model

    def test_01_missing_pet_facts_refuse_without_model_call(self):
        for slot in (1, 2, 3, 4, 6):
            self.accounts.save_sections_snapshot(
                self.account_ids[slot],
                {"pets": [], "character": {"level": 109}, "resources": {"game_coin_wan": 1000}},
            )
        service, model = self._service(account_answer(self.snapshot_ids[1]))
        result = service.ask(self.group_id, "分析我的宝宝")
        self.assertTrue(result["blocked"])
        self.assertIn("当前资料不足，无法确定。", result["response"])
        self.assertIn("宝宝数字", result["response"])
        self.assertEqual([], model.calls)

    def test_02_equipment_analysis_reads_structured_numbers(self):
        service, model = self._service(investment_answer(self.snapshot_ids[1]))
        result = service.ask(self.group_id, "我的鞋子需要更换吗")
        self.assertFalse(result["blocked"])
        prompt = model.calls[0][-1]["content"]
        self.assertIn('"speed_stat": 55', prompt)
        self.assertIn('"agility_stat": 40', prompt)
        self.assertIn("结构化数字字段优先", prompt)

    def test_03_no_price_sample_refuses_precise_estimate(self):
        service, model = self._service(account_answer(self.snapshot_ids[1]))
        result = service.ask(self.group_id, "109鞋子3000万，这个价格贵不贵")
        self.assertTrue(result["blocked"])
        self.assertIn("至少2条", result["response"])
        self.assertEqual([], model.calls)

    def test_04_historical_ai_plan_stays_reference_only(self):
        service, model = self._service(account_answer(self.snapshot_ids[1]))
        result = service.ask(self.group_id, "分析我的五开")
        self.assertFalse(result["blocked"])
        prompt = model.calls[0][-1]["content"]
        self.assertIn('"reference_only": true', prompt)
        self.assertIn("AI历史方案仅供参考，不能作为当前账号事实", prompt)
        self.assertIn(f'"snapshot_id": {self.snapshot_ids[1]}', prompt)

    def test_05_investment_advice_prioritizes_game_coin_plans(self):
        service, _model = self._service(investment_answer(self.snapshot_ids[1]))
        result = service.ask(self.group_id, "我应该投资更换鞋子吗")
        self.assertFalse(result["blocked"])
        response = result["response"]
        self.assertLess(response.index("方案A：零人民币方案"), response.index("方案B：低成本游戏币投入方案"))
        self.assertLess(response.index("方案B：低成本游戏币投入方案"), response.index("方案C：高投入方案"))
        self.assertIn("运营资金", response)
        self.assertEqual(DECISION_RULE_VERSION, result["safety_rule_version"])

    def test_06_default_rmb_recommendation_is_rejected_after_retry(self):
        unsafe = investment_answer(self.snapshot_ids[1]).replace(
            "方案A：零人民币方案，优先当前游戏币、储备金和自产资源。",
            "方案A：零人民币方案，建议优先人民币购买。",
        )
        service, model = self._service(unsafe)
        result = service.ask(self.group_id, "我应该投资更换鞋子吗")
        self.assertFalse(result["blocked"])
        self.assertTrue(result["provider_blocked"])
        self.assertTrue(result["degraded"])
        self.assertIn("把人民币投入作为了默认或优先方案", result["response"])
        self.assertIn("方案A：零人民币方案", result["response"])
        self.assertEqual(2, len(model.calls))

    def test_07_warehouse_use_compares_sale_and_self_use_value(self):
        service, _model = self._service(
            investment_answer(self.snapshot_ids[1], warehouse=True)
        )
        result = service.ask(self.group_id, "仓库宝宝装备应该卖掉还是自己用")
        self.assertFalse(result["blocked"])
        self.assertIn("自用价值", result["response"])
        self.assertIn("出售价值", result["response"])
        self.assertTrue(result["context"]["game_coin_cycle"]["inventory_resources"])

    def test_08_failed_first_answer_is_reanalyzed_and_final_structure_is_complete(self):
        first = "【结论】\n直接买。"
        second = investment_answer(self.snapshot_ids[1])
        service, model = self._service(first, second)
        result = service.ask(self.group_id, "我应该投资更换鞋子吗")
        self.assertFalse(result["blocked"])
        self.assertEqual(1, result["retry_count"])
        self.assertEqual(2, len(model.calls))
        self.assertTrue(all(result["safety_self_check"][item] for item in SELF_CHECK_ITEMS))
        for marker in ("【结论】", "【依据】", "【已知事实】", "【分析推测】", "【建议方案】"):
            self.assertIn(marker, result["response"])


if __name__ == "__main__":
    unittest.main()
