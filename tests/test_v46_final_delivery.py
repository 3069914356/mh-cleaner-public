from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.guide_decision import (
    V4_ENGINE_VERSION,
    GuideDecisionEngine,
)
from mh_growth_assistant.repository import GrowthRepository


class _GuideCenter:
    def attach_decision_engine(self, engine):
        self.engine = engine


class V46FinalDeliveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.accounts = GrowthRepository(self.root / "accounts.sqlite3")
        self.group_id = self.accounts.create_group(
            {"group_name": "V4.6隔离五开", "server_name": "威海卫"}
        )
        for slot in range(1, 7):
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": f"角色{slot}",
                    "sect": "普陀山",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                },
            )
            self.accounts.save_sections_snapshot(
                account_id,
                {
                    "character": {"level": 109},
                    "equipment": [{"slot": "武器", "damage_stat": 350}],
                    "pets": [{"pet_name": "任务宠", "skill_count": 5}],
                    "cultivation": {"attack_cultivation": 5},
                },
            )
        self.v4 = self.root / "最终AI攻略知识库"
        (self.v4 / "03_AI决策规则层").mkdir(parents=True)
        (self.v4 / "01_原始资料层").mkdir(parents=True)
        (self.v4 / "assistant_import_manifest.json").write_text(
            json.dumps(
                {
                    "schema": "mh_guide_knowledge_v4",
                    "generated_at": "2026-08-14T00:00:00Z",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        rules = [
            {
                "rule_id": "RULE-V4-TEST-1",
                "condition": "109级 + 五开 + 修炼偏低",
                "judgement": "先补底板再追求高投入装备",
                "advice": "优先使用储备金核对并提升最低主修",
                "category": "养成攻略",
                "topic": "109五开成长",
                "applicable_levels": ["109"],
                "priority": "high",
                "confidence": 0.98,
                "evidence": [
                    {"document_id": "DOC-V4-TEST-1", "quote": "109五开先补修炼"}
                ],
            },
            {
                "rule_id": "RULE-V4-TEST-2",
                "condition": "109级 + 游戏币预算",
                "judgement": "保护运营现金流",
                "advice": "游戏币分段投入修炼、装备和宝宝，不一次花完",
                "category": "经济攻略",
                "topic": "游戏币投资",
                "applicable_levels": ["109"],
                "priority": "high",
                "confidence": 0.95,
                "evidence": [
                    {"document_id": "DOC-V4-TEST-2", "quote": "保护现金流"}
                ],
            },
        ]
        (self.v4 / "03_AI决策规则层" / "AI决策规则.json").write_text(
            json.dumps(rules, ensure_ascii=False), encoding="utf-8"
        )
        documents = [
            {
                "document_id": "DOC-V4-EFFECT",
                "title": "装备特技列表",
                "display_title": "装备特技列表",
                "source_type": "普通玩家经验",
                "trust_grade": "C",
                "trust_score": 0.56,
                "preserved_details": [
                    "附加特效：神佑在气血为0时有20%几率复活；必中使物理攻击命中率100%。"
                ],
            },
            {
                "document_id": "DOC-V4-NAME-ONLY",
                "title": "打书列表",
                "display_title": "打书列表",
                "source_type": "普通玩家经验",
                "trust_grade": "C",
                "trust_score": 0.4,
                "preserved_details": ["须弥真言 再生 招架 水攻"],
            },
        ]
        (self.v4 / "01_原始资料层" / "文档索引.jsonl").write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in documents),
            encoding="utf-8",
        )
        self.engine = GuideDecisionEngine(
            _GuideCenter(), self.accounts, object(), v4_root=self.v4
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_v4_rules_reach_formal_guide_decision_packet(self) -> None:
        result = self.engine.analyze_question(
            self.group_id, "分析我的109五开下一步提升什么"
        )
        self.assertEqual(V4_ENGINE_VERSION, result["engine_version"])
        self.assertIn("RULE-V4-TEST-1", result["knowledge_layer"]["selected_rule_ids"])
        self.assertTrue(
            any(str(row.get("document_id", "")).startswith("DOC-V4-") for row in result["source_documents"])
        )
        self.assertTrue(result["recommendation_layer"])
        cached = self.engine.analyze_question(
            self.group_id, "分析我的109五开下一步提升什么"
        )
        self.assertTrue(cached["cache_hit"])

    def test_v4_entity_index_rejects_name_only_hits(self) -> None:
        effects = self.engine.search_knowledge_entity("装备特效")
        self.assertEqual("DOC-V4-EFFECT", effects[0]["document_id"])
        self.assertIn("20%", effects[0]["entity_excerpt"])
        xumi = self.engine.search_knowledge_entity("须弥真言")
        self.assertTrue(str(xumi[0]["document_id"]).startswith("OFFICIAL-XYQ-"))
        self.assertIn("法力×0.4", xumi[0]["entity_excerpt"])
        self.assertEqual("S", xumi[0]["trust_level"])

    def test_equipment_effect_question_normalizes_to_entity(self) -> None:
        from mh_growth_assistant.knowledge_repository import knowledge_query_entities

        self.assertEqual(
            ["装备特效", "装备规则"],
            knowledge_query_entities("梦幻西游装备特效有哪些效果？"),
        )

    def test_budget_with_should_routes_to_investment_analysis(self) -> None:
        route = QueryRouter().route("500万游戏币应该怎么投入")
        self.assertEqual("INVESTMENT_ANALYSIS", route.primary_type)
        self.assertTrue(route.planner_required)

    def test_model_usage_records_requested_and_actual_ids(self) -> None:
        repository = AnalysisRepository(self.root / "analysis.sqlite3")
        repository.record_model_usage(
            {
                "task_type": "TEAM_ANALYSIS",
                "complexity": "COMPLEX",
                "model_id": "deepseek-v4-pro",
                "requested_model_id": "deepseek-v4-pro",
                "actual_model_id": "deepseek-v4-pro-202608",
                "selection_mode": "AUTO",
                "success": True,
            }
        )
        row = repository.list_model_usage(limit=1)[0]
        self.assertEqual("deepseek-v4-pro", row["requested_model_id"])
        self.assertEqual("deepseek-v4-pro-202608", row["actual_model_id"])
        with closing(sqlite3.connect(repository.database_path)) as connection:
            version = connection.execute(
                "SELECT value FROM analysis_meta WHERE key='schema_version'"
            ).fetchone()[0]
        self.assertEqual("29", version)

    def test_analysis_repository_refuses_formula_database(self) -> None:
        formula_path = self.root / "formula.sqlite3"
        with closing(sqlite3.connect(formula_path)) as connection:
            connection.execute(
                "CREATE TABLE formula_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO formula_meta(key, value) VALUES ('schema_version', '2')"
            )
        with self.assertRaisesRegex(Exception, "拒绝在其他业务数据库中初始化分析库"):
            AnalysisRepository(formula_path)
        with closing(sqlite3.connect(formula_path)) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
        self.assertNotIn("analysis_meta", tables)


    def test_xumi_uses_reviewed_official_entity_reference(self) -> None:
        rows = self.engine.search_knowledge_entity("须弥真言")
        self.assertTrue(rows)
        self.assertTrue(str(rows[0]["document_id"]).startswith("OFFICIAL-XYQ-"))
        self.assertIn("法力×0.4", rows[0]["entity_excerpt"])
        self.assertEqual("S", rows[0]["trust_level"])


if __name__ == "__main__":
    unittest.main()
