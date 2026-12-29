from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mh_growth_assistant.formula_database import FormulaRepository
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.public_formula_search import PublicFormulaSearchAdapter


RSS = '''<?xml version="1.0" encoding="utf-8"?>
<rss><channel>
<item><title>武器伤害公式资料</title><link>https://xyq.163.com/introduce/</link>
<description>武器总伤公式候选：伤害加命中除以三，仅供人工审核。</description></item>
<item><title>重复</title><link>https://xyq.163.com/introduce/</link><description>重复来源</description></item>
</channel></rss>'''.encode("utf-8")


class PublicFormulaSearchTests(unittest.TestCase):
    def test_user_triggered_search_is_bounded_and_automatically_reviewed(self) -> None:
        adapter = PublicFormulaSearchAdapter(fetcher=lambda _url: RSS)
        rows = adapter.search("武器总伤")
        self.assertEqual(1, len(rows))
        with tempfile.TemporaryDirectory() as temporary:
            KnowledgeRepository(Path(temporary) / "knowledge.sqlite3")
            formulas = FormulaRepository(
                Path(temporary) / "formula.sqlite3", Path(temporary) / "knowledge.sqlite3"
            )
            result = formulas.discover_candidates("武器总伤", public_search=adapter.search)
            self.assertTrue(result["searched_public"])
            self.assertEqual("AUTO_REVIEWED", result["status"])
            rejected = formulas.list_formulas(status="REJECTED", limit=20)
            self.assertEqual(1, len(rejected))
            self.assertEqual(0, formulas.count("PENDING_REVIEW"))
            self.assertFalse(formulas.relevant_confirmed("武器总伤"))


if __name__ == "__main__":
    unittest.main()
