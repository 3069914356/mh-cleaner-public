from __future__ import annotations

import sys
import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.knowledge_gap_search import (
    KnowledgeGapSearchService,
    PublicKnowledgeSearchAdapter,
)
from mh_growth_assistant.knowledge_repository import KnowledgeRepository


RSS = """<?xml version='1.0' encoding='utf-8'?><rss><channel>
<item><title>高级必杀官方资料</title><link>https://xyq.163.com/introduce/skill.html</link><description>官方召唤兽技能资料</description></item>
<item><title>玩家装备攻略</title><link>https://example.com/guide</link><description>玩家经验资料</description></item>
</channel></rss>""".encode("utf-8")


class KnowledgeGapSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        adapter = PublicKnowledgeSearchAdapter(fetcher=lambda _url: RSS)
        self.service = KnowledgeGapSearchService(self.knowledge, search_adapter=adapter)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_gap_search_requires_explicit_search_and_detects_learning_mode(self) -> None:
        decision = self.service.assess("搜索梦幻西游所有装备资料")
        self.assertEqual("KNOWLEDGE_GAP_SEARCH", decision["route"])
        self.assertEqual("LEARNING", decision["mode"])
        self.assertIn("装备", decision["missing_topics"])
        self.assertEqual("KNOWLEDGE_GAP_SEARCH", QueryRouter().route("搜索装备大全").primary_type)

    def test_official_search_filters_players_and_preserves_trust(self) -> None:
        rows = self.service.search("高级必杀技能", scope="OFFICIAL")
        self.assertEqual(1, len(rows))
        self.assertEqual(("OFFICIAL", "S", "GAME_RULE"), (
            rows[0]["source_type"], rows[0]["trust_level"], rows[0]["target_library"],
        ))

    def test_guide_search_never_upgrades_player_to_official(self) -> None:
        rows = self.service.search("109五开攻略", scope="GUIDE")
        self.assertEqual(1, len(rows))
        self.assertEqual(("PLAYER_GUIDE", "B"), (rows[0]["source_type"], rows[0]["trust_level"]))

    def test_local_confirmed_knowledge_prevents_repeated_external_search(self) -> None:
        class LocalRepository:
            @staticmethod
            def search_knowledge(_query, limit=12):
                return [
                    {"document_title": "109五开攻略", "document_id": index}
                    for index in range(1, 4)
                ][:limit]

        service = KnowledgeGapSearchService(
            LocalRepository(),
            search_adapter=PublicKnowledgeSearchAdapter(fetcher=lambda _url: RSS),
        )
        decision = service.assess("搜索109五开攻略")
        self.assertEqual("LOCAL_KNOWLEDGE", decision["route"])
        self.assertEqual(3, decision["local_result_count"])

    def test_assessment_and_search_do_not_write_knowledge_database(self) -> None:
        def counts():
            with closing(sqlite3.connect(self.knowledge.database_path)) as connection:
                return tuple(
                    int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                    for table in ("knowledge_documents", "personal_documents")
                )

        before = counts()
        self.service.assess("搜索召唤兽大全")
        self.service.search("搜索召唤兽大全", scope="ALL")
        after = counts()
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
