from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


class CandidateManagementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "runtime.sqlite3"
        self.repository = RuntimeKnowledgeRepository(self.path)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def fragments(self, count: int = 11, capture_id: str = "capture-one") -> list[int]:
        ids = []
        for index in range(count):
            row = self.repository.add_knowledge_candidate({
                "candidate_kind": "GUIDE", "target_library": "GUIDE",
                "title": f"{capture_id}抓鬼攻略片段{index + 1}", "content": f"这是{capture_id}完整文章的第{index + 1}段攻略内容。",
                "source_type": "网页智能采集", "source_url": "https://example.com/guide-one",
                "source_name": "测试网站", "content_hash": f"hash-{index}",
                "structured_payload": {"capture_id": capture_id, "page_title": "抓鬼完整攻略"},
            })
            ids.append(int(row["knowledge_candidate_id"]))
        return ids

    def test_soft_delete_keeps_rows_and_audit(self) -> None:
        ids = self.fragments()
        result = self.repository.soft_delete_knowledge_candidates(
            ids, reason="历史一句话碎片", operated_by="TEST_USER"
        )
        self.assertEqual(11, result["deleted"])
        deleted = self.repository.list_knowledge_candidates(statuses=("DELETED",), limit=30)
        self.assertEqual(11, len(deleted))
        connection = sqlite3.connect(self.path)
        try:
            self.assertEqual(11, connection.execute("SELECT COUNT(*) FROM knowledge_candidates").fetchone()[0])
            self.assertEqual(11, connection.execute(
                "SELECT COUNT(*) FROM knowledge_candidate_management_events WHERE event_type='SOFT_DELETE'"
            ).fetchone()[0])
        finally:
            connection.close()

    def test_merge_fragments_creates_one_parent_and_internal_chunks(self) -> None:
        ids = self.fragments()
        result = self.repository.merge_fragment_candidates(ids, title="抓鬼完整攻略")
        self.assertEqual((11, 11, "MERGED_PREVIEW"), (
            result["fragment_count"], result["chunk_count"], result["status"],
        ))
        migrated = self.repository.list_knowledge_candidates(statuses=("MIGRATED",), limit=30)
        preview = self.repository.list_knowledge_candidates(statuses=("MERGED_PREVIEW",), limit=10)
        self.assertEqual(11, len(migrated))
        self.assertEqual(1, len(preview))
        document = self.repository.get_knowledge_document(result["document_id"])
        self.assertEqual("WHOLE_DOCUMENT", document["granularity"])
        self.assertEqual(11, len(document["chunks"]))

        reviewed = self.repository.review_knowledge_candidate(
            result["knowledge_candidate_id"], decision="CONFIRM", note="用户整篇审核"
        )
        self.assertEqual("CONFIRMED", reviewed["status"])
        document = self.repository.get_knowledge_document(result["document_id"])
        self.assertEqual("CONFIRMED", document["review_status"])
        self.assertTrue(all(row["parent_document_status"] == "CONFIRMED" for row in document["chunks"]))

    def test_merge_rejects_cross_source_fragments(self) -> None:
        first = self.fragments(2, "capture-a")
        second = self.fragments(2, "capture-b")
        with self.assertRaisesRegex(ValueError, "不属于同一来源"):
            self.repository.merge_fragment_candidates((first[0], second[0]))

    def test_search_filter_and_pagination(self) -> None:
        self.fragments(11)
        self.assertEqual(11, self.repository.count_knowledge_candidates(search="抓鬼"))
        page1 = self.repository.list_knowledge_candidates(search="抓鬼", limit=5, offset=0)
        page2 = self.repository.list_knowledge_candidates(search="抓鬼", limit=5, offset=5)
        self.assertEqual((5, 5), (len(page1), len(page2)))
        self.assertFalse({row["knowledge_candidate_id"] for row in page1} & {row["knowledge_candidate_id"] for row in page2})


if __name__ == "__main__":
    unittest.main()
