from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from docx import Document

from mh_growth_assistant.guide_fusion_v4 import (
    DocumentExtractor,
    GuideKnowledgeFusionV4,
    assess_detail_preservation,
    build_document,
    classify,
    generate_decision_rules,
    infer_platform,
    run_priority_tests,
)


class GuideFusionV4Test(unittest.TestCase):
    def test_summary_detail_guard_detects_and_repairs_numbers_steps_conditions(self) -> None:
        source = (
            "如果队伍达到109级，第一步准备5面合成旗；第二步连续抓10轮鬼，"
            "当攻修低于8级时不要挑战高难度目标。"
        )
        incomplete = assess_detail_preservation(source, "这是抓鬼攻略摘要。")
        self.assertFalse(incomplete["passed"])
        self.assertLess(incomplete["number_coverage"], 1.0)
        complete = assess_detail_preservation(source, source)
        self.assertTrue(complete["passed"])
        self.assertEqual(1.0, complete["step_coverage"])
        self.assertEqual(1.0, complete["condition_coverage"])

    def test_plain_and_docx_read_body_and_tables(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plain = root / "抓鬼.txt"
            plain.write_text("109五开抓鬼，建议优先准备合成旗。", encoding="utf-8")
            docx = root / "装备.docx"
            document = Document()
            document.add_heading("109装备提升", level=1)
            document.add_paragraph("低投入五开建议先补宝石。")
            table = document.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "宝石"
            table.cell(0, 1).text = "7锻"
            document.save(docx)
            extractor = DocumentExtractor(root / "cache", ocr_mode="off")
            try:
                plain_result = extractor.extract(plain)
                docx_result = extractor.extract(docx)
            finally:
                extractor.close()
            self.assertIn("合成旗", plain_result.text)
            self.assertIn("低投入五开", docx_result.text)
            self.assertIn("宝石 | 7锻", docx_result.text)
            self.assertIn("109装备提升", docx_result.headings)

    def test_classification_uses_body_not_only_title(self) -> None:
        category, _, scores = classify("这是军火摆摊经营攻略，重点是成本、售价和利润。", "日常任务")
        self.assertEqual(category, "经济攻略")
        self.assertGreater(scores["经济攻略"], scores["战斗攻略"])

    def test_mobile_content_is_not_used_for_pc_rules(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "手游召唤灵.txt"
            path.write_text("梦幻西游手游召唤灵攻略，建议优先升级星印。", encoding="utf-8")
            extractor = DocumentExtractor(Path(td) / "cache", ocr_mode="off")
            result = extractor.extract(path)
            doc = build_document(path, path.name, [str(path)], result, doc_no=1)
            self.assertEqual(infer_platform(path.name, result.text), "手游")
            self.assertEqual(generate_decision_rules([doc]), [])

    def test_full_build_creates_three_layers_and_traceable_rules(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            da = base / "豆包结果"
            ma = base / "马维斯结果"
            dr = base / "豆包原文"
            mr = base / "马维斯原文"
            out = base / "最终"
            for directory in (da, ma, dr, mr):
                directory.mkdir()
            (da / "report.md").write_text("豆包分析", encoding="utf-8")
            (ma / "report.md").write_text("马维斯分析", encoding="utf-8")
            fixtures = {
                "抓鬼.txt": "109五开抓鬼。低投入玩家建议优先使用合成旗，注意防疲劳。",
                "乌鸡国.txt": "乌鸡国副本。109五开建议优先清小怪，再完成副本流程。",
                "通天河.txt": "通天河副本。队伍修炼不足不要挑战，建议先提升修炼。",
                "天罡地煞.txt": "天罡地煞挑战至少需要达标修炼，建议量力而行。",
                "摆摊.txt": "摆摊经营需要记录成本和售价，建议先小额测试。",
                "军火.txt": "军火商人存在库存风险，低投入玩家不要大量囤货。",
                "宝宝.txt": "宝宝培养建议优先买成品，避免无依据炼妖。",
                "装备.txt": "装备提升建议先比较数字属性和游戏币成本。",
                "109五开.txt": "109五开养号建议优先修炼，再考虑高价装备。",
            }
            for name, text in fixtures.items():
                (dr / name).write_text(text, encoding="utf-8")
                (mr / name).write_text(text, encoding="utf-8")
            summary = GuideKnowledgeFusionV4(
                doubao_analysis=da,
                marvis_analysis=ma,
                doubao_raw=dr,
                marvis_raw=mr,
                output_root=out,
                ocr_mode="off",
            ).build()
            self.assertEqual(summary["documents"], 9)
            self.assertTrue(summary["input_unchanged"])
            self.assertTrue((out / "01_原始资料层" / "文档索引.jsonl").exists())
            self.assertTrue((out / "02_AI综合攻略层" / "主题索引.json").exists())
            rules = json.loads((out / "03_AI决策规则层" / "AI决策规则.json").read_text(encoding="utf-8"))
            self.assertTrue(rules)
            for rule in rules:
                self.assertTrue(rule["evidence"][0]["document_id"])
                self.assertTrue(rule["evidence"][0]["quote"])
            tests = json.loads((out / "07_质量验证" / "九个重点主题验收.json").read_text(encoding="utf-8"))
            self.assertEqual(len(tests), 9)
            detail_quality = json.loads(
                (out / "07_质量验证" / "攻略完整性保护.json").read_text(encoding="utf-8")
            )
            self.assertEqual(9, detail_quality["passed"])
            self.assertEqual([], detail_quality["failed_document_ids"])


if __name__ == "__main__":
    unittest.main()
