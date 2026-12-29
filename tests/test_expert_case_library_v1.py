from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from docx import Document

from mh_growth_assistant.ai_solution_generator import AISolutionGenerator
from mh_growth_assistant.expert_case_library import ExpertCaseLibrary


class ExpertCaseLibraryV1Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.source = root / "V7.docx"
        document = Document()
        for line in (
            "第一部分：旧文档错误与不足（交叉验证结论）",
            "上号确认清单",
            "第二部分：全队装备终极佩戴方案",
            "第五部分：宝宝最终方案",
            "第六部分：采购清单与预算",
            "第七部分：执行顺序",
            "【表格 1】",
            "飞梦e | 武器伤害407 | 仅作为案例事实",
        ):
            document.add_paragraph(line)
        document.save(self.source)
        self.library = ExpertCaseLibrary(
            root / "reference_libraries" / "expert_case_library.json"
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_import_is_method_only_and_idempotent(self) -> None:
        first = self.library.import_v7_case(self.source)
        second = self.library.import_v7_case(self.source)
        self.assertEqual(first["case_id"], second["case_id"])
        self.assertEqual(1, len(self.library.list_cases()))
        raw = self.library.library_path.read_text(encoding="utf-8")
        self.assertNotIn("飞梦e", raw)
        self.assertNotIn("伤害407", raw)
        self.assertIn("只复用分析方法", raw)
        archived = Path(first["archived_file"])
        self.assertTrue(archived.is_file())
        self.assertEqual(self.source.read_bytes(), archived.read_bytes())

    def test_search_and_solution_reference(self) -> None:
        self.library.import_v7_case(self.source)
        reference = self.library.method_reference("如何制定五开装备提升计划？")
        self.assertIsNotNone(reference)
        context = {
            "query_route": {"primary_type": "TEAM_ANALYSIS"},
            "advisor_decision_output_required": True,
            "accounts": [{"slot_no": 1, "character_name": "当前账号"}],
            "advisor_decision_seed": {
                "stage": "当前阶段",
                "core_issue": "先核对当前事实",
                "priorities": [
                    {"project": "内部调配", "reason": "先用现有资源"},
                    {"project": "补关键缺口", "reason": "确认后再投入"},
                    {"project": "复盘", "reason": "更新后重算"},
                ],
            },
            "expert_case_reference": reference,
        }
        packet = AISolutionGenerator().generate(
            question="如何制定五开装备提升计划？",
            context=context,
            model_response="",
            mode="BOSS",
        )
        for heading in (
            "【问题分析】", "【优化思路】", "【风险提醒】", "【需要确认】"
        ):
            self.assertIn(heading, packet.response)
        self.assertNotIn("飞梦e", packet.response)
        self.assertLessEqual(len(packet.response), 1000)

    def test_missing_source_is_reported(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self.library.import_v7_case(self.source.with_name("missing.docx"))


if __name__ == "__main__":
    unittest.main()
