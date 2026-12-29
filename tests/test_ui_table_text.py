from __future__ import annotations

import unittest

from mh_growth_assistant.ui_table_text import wrap_table_cell, wrap_table_values
from mh_growth_assistant.structured_text_table import structured_text_rows


class UITableTextTests(unittest.TestCase):
    def test_long_cell_wraps_without_losing_content(self):
        source = "装备：武器伤害357；宝石：四级红玛瑙；符石：四孔组合；当前状态：已确认"
        wrapped = wrap_table_cell(source, 12)
        self.assertIn("\n", wrapped)
        self.assertEqual(source, wrapped.replace("\n", ""))

    def test_short_cell_remains_one_line(self):
        self.assertEqual("2号龙V", wrap_table_cell("2号龙V", 12))

    def test_row_reports_maximum_required_lines(self):
        wrapped, lines = wrap_table_values(
            ("账号", "这是一段需要自动换行并完整展示的较长表格内容"),
            (8, 8),
        )
        self.assertGreaterEqual(lines, 3)
        self.assertEqual(
            "这是一段需要自动换行并完整展示的较长表格内容",
            wrapped[1].replace("\n", ""),
        )

    def test_structured_report_becomes_lossless_table_rows(self):
        source = "【核心问题】\n2号龙V：攻修5，距离目标8还差3级\n- 不要清空未提及字段"
        rows = structured_text_rows(source)
        self.assertEqual("核心问题", rows[0][0])
        self.assertEqual("2号龙V", rows[0][1])
        rebuilt = "".join(cell for row in rows for cell in row)
        self.assertIn("攻修5，距离目标8还差3级", rebuilt)
        self.assertIn("不要清空未提及字段", rebuilt)

    def test_very_long_paragraph_splits_into_visible_continuation_rows(self):
        content = "装备与账号匹配说明" * 80
        rows = structured_text_rows("【完整报告】\n说明：" + content)
        self.assertGreater(len(rows), 1)
        self.assertTrue(any("续" in row[1] for row in rows[1:]))
        self.assertEqual(content, "".join(row[2] for row in rows))


if __name__ == "__main__":
    unittest.main()
