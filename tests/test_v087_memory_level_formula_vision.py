from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.account_diagnostics import AccountDataDiagnosticService
from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.ai_memory import AIMemoryManager
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.chat_attachments import ChatAttachmentService, unconfirmed_images
from mh_growth_assistant.batch_import import BatchImportService, _parse_equipment
from mh_growth_assistant.formula_database import FormulaRepository
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.level_strategy import LevelStrategyRepository
from mh_growth_assistant.repository import GrowthRepository


def _write_guide(path: Path, document_id: str, title: str, content: str) -> None:
    path.write_text(
        "【来源信息】\n"
        f"document_id：{document_id}\n"
        f"原始文件路径：E:\\资料\\{title}.md\n"
        "文件类型：MD\n"
        "修改时间：2026-08-11T12:00:00+08:00\n"
        f"来源信息：专项测试；原文件={title}.md\n"
        "【正文】\n"
        f"# {title}\n{content}\n",
        encoding="utf-8",
    )


class _FakeModel:
    def __init__(self, content: str):
        self.content = content
        self.calls: list[dict] = []

    def chat(self, profile, api_key, messages):
        self.calls.append({"profile": profile, "api_key": api_key, "messages": messages})
        return {"content": self.content, "usage": {"total_tokens": 88}}


class _FakeOCR:
    def __call__(self, _image):
        rows = []
        for text in (
            "装备名称：测试武器", "武器", "等级：120", "伤害：407",
            "命中：300", "敏捷：40", "价格3000万游戏币",
        ):
            rows.append(([[0, 0], [1, 0], [1, 1], [0, 1]], text, 0.96))
        return rows, 0.01


class V087MemoryLevelFormulaVisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.accounts = GrowthRepository(self.root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(self.root / "analysis.sqlite3")
        self.knowledge = KnowledgeRepository(self.root / "knowledge.sqlite3")
        self.guide_dir = self.root / "knowledge" / "text"
        self.guide_dir.mkdir(parents=True)
        _write_guide(
            self.guide_dir / "DOC-109.txt", "DOC-109", "109五开武器与修炼攻略",
            "109五开必须先核对当前武器数字，建议比较总伤后再决定投入。",
        )
        _write_guide(
            self.guide_dir / "DOC-129.txt", "DOC-129", "129五开宝宝攻略",
            "129五开宝宝需要结合成长和资质，禁止脱离当前资料猜技能。",
        )
        self.knowledge.sync_knowledge_directory(self.guide_dir)
        self.levels = LevelStrategyRepository(
            self.root / "levels.sqlite3", self.knowledge.database_path
        )
        self.levels.synchronize(force=True)
        self.formulas = FormulaRepository(
            self.root / "formulas.sqlite3", self.knowledge.database_path
        )
        self.group_id = self.accounts.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        self.account_ids: dict[int, int] = {}
        self.snapshot_ids: dict[int, int] = {}
        for slot in range(1, 7):
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": f"测试角色{slot}",
                    "sect": "天宫" if slot == 2 else "普陀山",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                    "role_position": "摆摊专用·不参战" if slot == 5 else "参战",
                    "status": "ACTIVE",
                },
            )
            self.account_ids[slot] = account_id
            sections = {
                "character": {"level": 109, "damage": 1000 + slot, "speed": 500 + slot},
                "resources": {"inventory_summary": "仓库" if slot == 5 else "日常资源"},
                "cultivation": {"attack_cultivation": 5, "spell_cultivation": 10},
            }
            if slot != 5:
                sections.update(
                    {
                        "equipment": [
                            {
                                "slot": "武器", "item_name": "当前武器", "item_level": 109,
                                "damage_stat": 325, "hit": 225,
                            }
                        ],
                        "pets": [
                            {
                                "pet_name": "任务宠", "pet_level": 109, "growth": 1.2,
                                "attack_qualification": 1400, "skill_count": 5,
                                "skill_names": "连击、必杀",
                            }
                        ],
                    }
                )
            saved = self.accounts.save_sections_snapshot(account_id, sections)
            self.snapshot_ids[slot] = int(saved["snapshot_id"])
        self.analysis.get_model_profile = lambda *_args, **_kwargs: {
            "current_version_id": 1,
            "model_name": "mock-v087",
            "api_base_url": "https://example.invalid/v1",
            "temperature": 0.1,
            "max_output_tokens": 1800,
            "timeout_seconds": 30,
            "retry_count": 0,
            "extra_parameters": {},
        }
        self.analysis.get_model_api_key = lambda *_args, **_kwargs: "sk-test"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_01_long_term_memory_and_response_cache_follow_current_state(self) -> None:
        memory = AIMemoryManager(self.accounts, self.analysis)
        first = memory.ensure_long_term_memory(self.group_id)
        second = memory.ensure_long_term_memory(self.group_id)
        self.assertFalse(first["memory_hit"])
        self.assertTrue(second["memory_hit"])
        self.accounts.save_sections_snapshot(
            self.account_ids[1], {"character": {"level": 109, "damage": 1200}},
            snapshot_note="当前状态更新",
        )
        third = memory.ensure_long_term_memory(self.group_id)
        self.assertFalse(third["memory_hit"])
        latest = next(item for item in third["account_facts"]["accounts"] if item["slot_no"] == 1)
        self.assertEqual(1200, latest["character"]["damage"])

    def test_02_generic_fact_query_reads_all_six_and_second_call_is_cached(self) -> None:
        model = _FakeModel("不会被调用")
        service = AdvisorChatService(
            self.accounts, self.analysis, self.knowledge,
            client_factory=lambda: model,
            level_strategy_repository=self.levels,
            formula_repository=self.formulas,
        )
        first = service.ask(self.group_id, "我的账号属性")
        second = service.ask(self.group_id, "我的账号属性")
        self.assertFalse(first["blocked"])
        self.assertEqual(0, first["usage"]["api_calls"])
        self.assertTrue(second["cache_hit"])
        self.assertEqual(0, second["usage"]["api_calls"])
        self.assertEqual([], model.calls)
        for slot in range(1, 7):
            self.assertIn(f"{slot}号 测试角色{slot}", first["response"])
        self.assertIn("【已有信息】", first["response"])
        self.assertIn("【缺失信息】", first["response"])
        self.assertEqual(0, first["context"]["memory_stats"]["knowledge_search_count"])

    def test_03_level_ecology_only_returns_same_level_guides(self) -> None:
        self.assertTrue(self.levels.classify_level(109)["is_mainstream"])
        self.assertFalse(self.levels.classify_level(110)["is_mainstream"])
        level_109 = self.levels.relevant_guides(109, "武器", limit=5)
        level_129 = self.levels.relevant_guides(129, "宝宝", limit=5)
        self.assertEqual(["DOC-109"], [item["document_id"] for item in level_109])
        self.assertEqual(["DOC-129"], [item["document_id"] for item in level_129])
        self.assertNotIn("DOC-129", [item["document_id"] for item in level_109])

    def test_04_formula_candidate_auto_reviews_then_calculates_weapon_difference(self) -> None:
        formula_id = self.formulas.add_candidate(
            category="武器伤害公式", formula_name="武器总伤测试公式",
            expression="damage + hit / 3", variables={"damage": "伤害", "hit": "命中"},
            result_unit="", source_type="本地攻略", source_reference="document_id:DOC-109",
        )
        row = next(item for item in self.formulas.list_formulas(limit=20) if item["formula_id"] == formula_id)
        self.assertEqual("CONFIRMED", row["review_status"])
        current = self.formulas.preview_calculate(formula_id, {"damage": 325, "hit": 225})
        target = self.formulas.preview_calculate(formula_id, {"damage": 407, "hit": 300})
        self.assertEqual(400.0, current["result_value"])
        self.assertEqual(507.0, target["result_value"])
        self.assertEqual(107.0, target["result_value"] - current["result_value"])

    def test_05_missing_formula_auto_rejects_unexecutable_public_prose(self) -> None:
        result = self.formulas.discover_candidates(
            "法宝效果公式",
            public_search=lambda _query: [
                {
                    "url": "https://example.test/formula",
                    "title": "公开法宝公式资料",
                    "excerpt": "法宝效果公式候选，仅供审核。",
                }
            ],
        )
        self.assertEqual("AUTO_REVIEWED", result["status"])
        self.assertTrue(result["searched_public"])
        rows = self.formulas.list_formulas(status="REJECTED", category="法宝公式")
        self.assertEqual(1, len(rows))
        self.assertEqual(0, self.formulas.count("CONFIRMED"))

    def test_06_image_ocr_is_temporary_multi_input_and_requires_confirmation(self) -> None:
        service = ChatAttachmentService(ocr_factory=lambda: _FakeOCR())
        image_path = self.root / "weapon.png"
        Image.new("RGB", (120, 80), "white").save(image_path)
        note_path = self.root / "note.md"
        note_path.write_text("# 临时说明\n仅用于当前对话。", encoding="utf-8")
        items = service.load_paths([image_path, note_path])
        self.assertEqual(2, len(items))
        image = items[0]
        self.assertEqual("OCR_SUCCESS", image.status)
        self.assertFalse(image.confirmed)
        self.assertEqual(407, image.structured_data["damage"])
        self.assertEqual(300, image.structured_data["hit"])
        self.assertEqual(3000.0, image.structured_data["game_coin_wan"])
        self.assertEqual(["weapon.png"], unconfirmed_images(item.as_dict() for item in items))
        compact = service.compact_context([item.as_dict() for item in items])
        self.assertIn("未经用户确认不得写入", compact[0]["source_rule"])

    def test_07_account_read_diagnostic_reports_known_and_missing_fields(self) -> None:
        report = AccountDataDiagnosticService(self.accounts).diagnose_group(self.group_id)
        self.assertEqual(6, report["account_count"])
        self.assertEqual(6, report["success_count"])
        second = next(item for item in report["accounts"] if item["slot_no"] == 2)
        self.assertIn("damage", second["person"]["known_fields"])
        self.assertIn("hp", second["person"]["missing_fields"])
        self.assertEqual(1, second["equipment"]["count"])
        self.assertEqual(1, second["pets"]["count"])

    def test_08_ai_formula_context_contains_current_target_and_difference(self) -> None:
        formula_id = self.formulas.add_candidate(
            category="武器伤害公式", formula_name="武器总伤测试公式",
            expression="damage + hit / 3", variables={"damage": "伤害", "hit": "命中"},
            source_type="本地攻略", source_reference="document_id:DOC-109",
        )
        self.formulas.review(formula_id, status="CONFIRMED", note="专项测试确认")
        answer = (
            "【结论】\n目标武器可继续比较。\n\n"
            f"【依据】\n【已知事实】\nsnapshot_id:{self.snapshot_ids[1]}、document_id:DOC-109、formula_id:{formula_id}\n\n"
            "【分析】\n【分析推测】\n只依据当前与目标数字。\n\n"
            "【风险】\n价格和角色适配仍需核对。\n\n"
            "【建议】\n【建议方案】\n"
            "方案A：零人民币方案，先核对现有资源。\n"
            "方案B：低成本游戏币投入方案，保留运营资金。\n"
            "方案C：高投入方案，现金投入方案（非优先）。\n"
            "【资金来源】游戏币。\n【游戏币成本】由已确认价格样本另算。\n"
            "【提升效果】总伤差值；未来出售价值只作定性观察，不预测收益。\n"
            "【周期】确认后执行，并保护运营资金。\n"
            "【替代方案】暂缓购买。\n【回本逻辑】本次没有收益数据，不预测回本。\n\n"
            f"【计算依据】\nformula_id:{formula_id}\n\n"
            "【计算结果】\n当前400，目标507，差值107。"
        )
        model = _FakeModel(answer)
        service = AdvisorChatService(
            self.accounts, self.analysis, self.knowledge,
            client_factory=lambda: model,
            level_strategy_repository=self.levels,
            formula_repository=self.formulas,
        )
        attachment = {
            "file_name": "目标武器.png", "file_type": "PNG", "attachment_kind": "IMAGE",
            "status": "OCR_SUCCESS", "confidence": 0.96, "confirmed": True,
            "content_hash": "target-weapon", "content": "武器 伤害407 命中300",
            "warnings": [],
            "structured_data": {
                "object_type": "装备", "slot": "武器", "damage": 407, "hit": 300,
            },
        }
        result = service.ask(
            self.group_id, "分析1号当前武器和图片中的目标武器", attachments=[attachment]
        )
        self.assertFalse(result["blocked"], result)
        previews = result["context"]["formula_database"]["calculation_previews"]
        self.assertEqual(107.0, previews[0]["difference"])
        self.assertIn(f"formula_id:{formula_id}", result["response"])
        self.assertEqual(1, len(model.calls))

    def test_09_authoritative_account_fact_replaces_stale_current_items(self) -> None:
        self.accounts.save_sections_snapshot(
            self.account_ids[2],
            {
                "equipment": [
                    {"slot": "项链", "item_name": "旧链", "spirit_stat": 104},
                    {"slot": "项链（新版·已换）", "item_name": "新链", "spirit_stat": 90},
                ]
            },
            snapshot_note="模拟旧版重复当前数据",
        )
        service = BatchImportService(
            self.root / "imports.sqlite3", self.accounts, self.knowledge
        )
        sections = service._combined_sections(
            self.account_ids[2],
            [
                {
                    "file_path": str(self.root / "威海卫" / "账号属性" / "号2.md"),
                    "parsed_payload": {
                        "identity": {"slot_no": 2, "character_name": "测试角色2"},
                        "character": {"level": 110},
                        "equipment": [
                            {"slot": "项链", "item_name": "当前链", "spirit_stat": 90}
                        ],
                    },
                }
            ],
        )
        self.assertEqual(1, len(sections["equipment"]))
        self.assertEqual("当前链", sections["equipment"][0]["item_name"])
        self.assertEqual([], sections["pets"])

    def test_10_current_equipment_ignores_retired_and_alternate_numbers(self) -> None:
        rows = _parse_equipment(
            (
                "装备详情\n"
                "项链（新版·已换）\n"
                "- 等级：70 | 灵力：90\n"
                "- 旧链：70·灵104 → 已退休\n"
                "衣服（力量套）\n"
                "- 防御：115 | 套装：夜罗刹\n"
                "- 难度本进场前换：防御121·体质+13\n"
            ).splitlines()
        )
        self.assertEqual(["项链", "衣服"], [item["slot"] for item in rows])
        self.assertEqual(90, rows[0]["spirit_stat"])
        self.assertEqual(115, rows[1]["defense_stat"])

        service = BatchImportService(
            self.root / "pending-imports.sqlite3", self.accounts, self.knowledge
        )
        pending = service._combined_sections(
            self.account_ids[6],
            [
                {
                    "file_path": str(self.root / "威海卫" / "账号属性" / "号6.md"),
                    "parsed_payload": {
                        "identity": {"character_name": "S礼VII佳人", "slot_no": 6},
                        "character": {"level": 109},
                        "equipment": [
                            {"slot": "武器（四孔空！）", "damage_stat": 331, "rune_socket_count": 4}
                        ],
                    },
                }
            ],
        )
        weapon = pending["equipment"][0]
        self.assertEqual("武器", weapon["slot"])
        self.assertNotIn("rune_socket_count", weapon)
        self.assertNotIn("rune_combination", weapon)
        self.assertNotIn("rune_level", weapon)
        self.assertIn("待用户确认", weapon["notes"])


if __name__ == "__main__":
    unittest.main()
