from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from mh_growth_assistant.game_knowledge_catalog import (
    GameKnowledgeCatalogService,
    OFFICIAL_SUMMON_DATA_URL,
    OFFICIAL_SUMMON_KEYS_URL,
    OfficialSourceSpec,
)
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.equipment_knowledge import EquipmentKnowledgeService
from mh_growth_assistant.knowledge_gap_search import KnowledgeGapSearchService
from mh_growth_assistant.architecture_v1 import QueryRouter


SPECIAL_HTML = """<!doctype html><html><head><meta charset="utf-8">
<title>装备特技_《梦幻西游》电脑版官方网站</title></head><body>
<table><tr><th>名称</th><th>消耗愤怒值</th><th>使用效果</th></tr>
<tr><td>水清诀</td><td>50</td><td>解除各种异常状态</td></tr></table>
<table><tr><td>附加特效</td></tr></table>
<table><tr><th>名称</th><th>-</th><th>效果</th></tr>
<tr><td>简易</td><td>-</td><td>佩戴等级要求降低5级</td></tr></table>
</body></html>""".encode("utf-8")

GEM_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>宝石</title></head><body>
<table><tr><th>图片</th><th>宝石种类</th><th>可镶嵌装备</th><th>镶嵌效果</th></tr>
<tr><td></td><td>太阳石</td><td>武器、头盔</td><td>提高8点伤害力</td></tr>
</table></body></html>""".encode("utf-8")

ARTICLE_HTML = """<!doctype html><html><head><meta charset="utf-8">
<title>乌鸡国_《梦幻西游》电脑版官方网站</title></head><body>
<nav>首页 新闻中心 下载专区 新服礼包</nav>
<div id="NIE-art"><div class="artText">
<h2>领取条件</h2><p>角色等级≥50级，参与人数5-15人。</p>
<p><img src="official-guide.png"><img src="official-guide-2.png" /></p>
<h2>特别说明</h2><p>任务时限120分钟。</p>
</div></div><footer>扫码领礼 热门活动 MHBB-9999-9999</footer></body></html>""".encode("utf-8")


class GameKnowledgeCatalogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "rules.sqlite3"
        GameRuleRepository(self.database)
        self.service = GameKnowledgeCatalogService(self.database)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_official_structured_import_search_and_coverage(self) -> None:
        specs = (
            OfficialSourceSpec("https://xyq.163.com/introduce/jn002.html", "EQUIPMENT_SPECIAL", "装备"),
            OfficialSourceSpec("https://xyq.163.com/introduce/dj008.html", "GEM", "装备"),
        )
        pages = {specs[0].url: SPECIAL_HTML, specs[1].url: GEM_HTML}
        result = self.service.import_official_catalog(
            specs=specs, fetcher=lambda url: pages[url]
        )
        self.assertEqual(2, len(result["sources"]))
        self.assertEqual([], result["failures"])
        self.assertEqual("水清诀", self.service.search("水清诀效果")[0]["entity_name"])
        answer = self.service.answer_query("太阳石有什么效果？")
        self.assertIsNotNone(answer)
        self.assertIn("提高8点伤害力", answer["response"])
        coverage = {row["domain_key"]: row for row in result["coverage"]}
        self.assertEqual("PARTIAL", coverage["GEM"]["coverage_status"])
        self.assertEqual("BASELINE", coverage["CHARACTER"]["coverage_status"])

    def test_official_article_uses_article_body_not_navigation_noise(self) -> None:
        spec = OfficialSourceSpec(
            "https://xyq.163.com/introduce/fb/fixture.html", "DUNGEON_PAGE", "副本"
        )
        result = self.service.import_official_catalog(
            specs=(spec,), fetcher=lambda _url: ARTICLE_HTML
        )
        self.assertEqual([], result["failures"])
        match = self.service.search("乌鸡国怎么做", entity_types=("DUNGEON",))[0]
        self.assertIn("任务时限120分钟", match["effect_text"])
        self.assertNotIn("新闻中心", match["effect_text"])
        self.assertNotIn("扫码领礼", match["effect_text"])
        self.assertNotIn("MHBB-9999", match["effect_text"])
        route = QueryRouter().route("乌鸡国副本怎么做？")
        self.assertEqual("KNOWLEDGE_QUERY", route.primary_type)
        self.assertFalse(route.needs_model)

    def test_reimport_is_idempotent_and_changed_source_is_versioned(self) -> None:
        spec = OfficialSourceSpec(
            "https://xyq.163.com/introduce/jn002.html", "EQUIPMENT_SPECIAL", "装备"
        )
        self.service.import_official_catalog(specs=(spec,), fetcher=lambda _url: SPECIAL_HTML)
        self.service.import_official_catalog(specs=(spec,), fetcher=lambda _url: SPECIAL_HTML)
        changed = SPECIAL_HTML.replace("解除各种异常状态".encode(), "解除单个异常状态".encode())
        self.service.import_official_catalog(specs=(spec,), fetcher=lambda _url: changed)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(1, connection.execute("SELECT COUNT(*) FROM game_knowledge_sources").fetchone()[0])
            self.assertEqual(2, connection.execute("SELECT COUNT(*) FROM game_knowledge_source_versions").fetchone()[0])
            self.assertEqual(2, connection.execute(
                "SELECT version_no FROM game_knowledge_sources"
            ).fetchone()[0])
            self.assertEqual(2, connection.execute(
                "SELECT COUNT(*) FROM game_knowledge_entities WHERE rule_status='CONFIRMED'"
            ).fetchone()[0])

    def test_non_official_source_cannot_be_auto_confirmed(self) -> None:
        spec = OfficialSourceSpec("https://example.com/page", "GEM", "装备")
        result = self.service.import_official_catalog(
            specs=(spec,), fetcher=lambda _url: GEM_HTML
        )
        self.assertEqual(1, len(result["sources"]))
        self.assertEqual([], self.service.search("太阳石"))

    def test_official_summon_api_imports_summons_and_skills_with_version(self) -> None:
        spec = OfficialSourceSpec(OFFICIAL_SUMMON_KEYS_URL, "SUMMON_API", "召唤兽")
        pages = {
            OFFICIAL_SUMMON_KEYS_URL: b'cb({"status":true,"version":[2180]})',
            OFFICIAL_SUMMON_DATA_URL.format(version=2180): (
                'cb({"status":true,"data":[{"op_time":"2026-08-18 08:30:04",'
                '"json_data":{"skill_desc":{"1":{"name":"高级必杀",'
                '"desc":"物理攻击时暴击几率增加"}},"summon":{"100":{'
                '"name":"吸血鬼","carry_lv":"95","iType":"1",'
                '"scene":"无名鬼城","iStr":"1440,1556","iDef":"1320,1425",'
                '"iCor":"3600,3888","iMag":"2400,2592","iDex":"1320,1425",'
                '"iSpe":"1320,1425","grow":"1.205,1.254","iRes":"6000,8000",'
                '"skill1":"1","skill2":"","skill_base":"","guide":"1",'
                '"desc":"常见攻宠"}}}}]})'
            ).encode("utf-8"),
        }
        result = self.service.import_official_catalog(
            specs=(spec,), fetcher=lambda url: pages[url]
        )
        self.assertEqual([], result["failures"])
        self.assertEqual(2, result["sources"][0]["entities"])
        self.assertEqual(2180, result["sources"][0]["official_data_version"])
        skill = self.service.search("高级必杀是什么", entity_types=("SUMMON_SKILL",))[0]
        self.assertEqual("S", skill["trust_level"])
        summon = self.service.search("吸血鬼资质", entity_types=("SUMMON",))[0]
        self.assertEqual(1556, summon["attributes"]["attack_aptitude_maximum"])
        self.assertEqual(["高级必杀"], summon["attributes"]["skills"])
        skill_answer = self.service.answer_query("高级必杀技能效果是什么？")["response"]
        self.assertIn("高级必杀", skill_answer)
        self.assertNotIn("official_skill_id", skill_answer)
        summon_answer = self.service.answer_query("吸血鬼资质和技能")["response"]
        self.assertIn("攻击资质上限：1556", summon_answer)
        self.assertIn("技能：高级必杀", summon_answer)
        self.assertEqual(1, summon_answer.count("- 吸血鬼："))
        self.assertNotIn("official_summon_id", summon_answer)

        class EmptyKnowledge:
            @staticmethod
            def search_knowledge_query(_query, limit=12):
                return []

            @staticmethod
            def search_knowledge(_query, limit=12):
                return []

        decision = KnowledgeGapSearchService(
            EmptyKnowledge(),
            game_knowledge_catalog_service=self.service,
        ).assess("高级必杀是什么？")
        self.assertEqual("LOCAL_KNOWLEDGE", decision["route"])
        self.assertGreaterEqual(decision["local_result_count"], 1)

    def test_reviewed_local_summon_tables_are_b_level_and_skip_unknowns(self) -> None:
        markdown = Path(self.temp.name) / "召唤兽整理.md"
        markdown.write_text(
            """# 召唤兽资料
## 宠物装备名称（各等级）
| 等级 | 项圈名 | 铠甲名 | 护腕名 |
|---:|---|---|---|
| 95 | 嵌宝金环 | 嵌宝金甲 | 嵌宝金腕 |
## 95级参战
| 名称 | 攻资上限 | 防资上限 | 体资上限 | 法资上限 | 速资上限 | 成长上限 | 必带技能 |
|---|---:|---:|---:|---:|---:|---:|---|
| 吸血鬼 | 1440 | 1320 | 3600 | 2400 | 1320 | 1.254 | 偷袭·夜战 |
| 画魂 | — | — | — | — | — | 待官方数据 | — |
""",
            encoding="utf-8",
        )
        result = self.service.import_reviewed_local_markdown(markdown)
        self.assertEqual(4, result["entity_count"])
        summon = self.service.search("吸血鬼资质", entity_types=("SUMMON",))[0]
        self.assertEqual("B", summon["trust_level"])
        self.assertEqual(1440, summon["attributes"]["attack_aptitude_max"])
        self.assertEqual([], self.service.search("画魂资质", entity_types=("SUMMON",)))

    def test_equipment_quality_special_effect_and_bargain_require_price_evidence(self) -> None:
        spec = OfficialSourceSpec(
            "https://xyq.163.com/introduce/jn002.html", "EQUIPMENT_SPECIAL", "装备"
        )
        self.service.import_official_catalog(specs=(spec,), fetcher=lambda _url: SPECIAL_HTML)
        with closing(sqlite3.connect(self.database)) as connection:
            cursor = connection.execute(
                """INSERT INTO equipment_knowledge_imports(
                source_file,source_sha256,source_title,level_min,level_max,item_count,attribute_count
                ) VALUES('fixture','fixture-sha','审核装备表',100,100,1,1)"""
            )
            batch_id = int(cursor.lastrowid)
            cursor = connection.execute(
                """INSERT INTO equipment_knowledge_items(
                equipment_import_id,item_name,equipment_level,item_kind,equipment_type,equipment_part
                ) VALUES(?,?,100,'EQUIPMENT','项链','项链')""",
                (batch_id, "测试项链"),
            )
            item_id = int(cursor.lastrowid)
            connection.execute(
                """INSERT INTO equipment_knowledge_attributes(
                equipment_knowledge_id,production_method,attribute_name,minimum_value,maximum_value
                ) VALUES(?,'NORMAL','灵力',100,150)""",
                (item_id,),
            )
            connection.commit()
        evaluator = EquipmentKnowledgeService(
            self.database, game_knowledge_catalog_service=self.service
        )
        no_price = evaluator.evaluate({
            "item_name": "测试项链", "item_level": 100, "spirit": 145,
            "special_effect": "简易",
        })
        self.assertEqual(90.0, no_price["attribute_quality_score"])
        self.assertEqual("INSUFFICIENT_PRICE_EVIDENCE", no_price["bargain_evaluation"]["status"])
        self.assertEqual("简易", no_price["special_rules"][0]["name"])
        priced = evaluator.evaluate({
            "item_name": "测试项链", "item_level": 100, "spirit": 145,
            "price_wan": 80, "market_median_wan": 100,
        })
        self.assertEqual("POSSIBLE_BARGAIN", priced["bargain_evaluation"]["status"])


if __name__ == "__main__":
    unittest.main()
