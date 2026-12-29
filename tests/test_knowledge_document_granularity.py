from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.web_capture import WebCaptureService


class KnowledgeDocumentGranularityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.repository = RuntimeKnowledgeRepository(root / "runtime.sqlite3")
        self.service = WebCaptureService(self.repository, root / "assets")

    def tearDown(self) -> None:
        self.temp.cleanup()

    @staticmethod
    def article(capture_id: str, *, url: str = "https://xyq.163.com/news/long.html", title: str = "109五开完整攻略") -> dict:
        paragraphs = [
            f"第{index}段完整主题说明。这里保留装备、宝宝、修炼和玩法的上下文，不应拆成一句话候选。"
            * 5
            for index in range(1, 26)
        ]
        return {
            "capture_id": capture_id,
            "current_url": url,
            "page_title": title,
            "source_name": "测试来源",
            "source_level": "S" if "xyq.163.com" in url else "B",
            "capture_method": "PAGE_READ",
            "content_scope": "FULL",
            "dom": {
                "published_at": "2026-08-13",
                "author": "测试作者",
                "publisher": "测试平台",
                "headings": [
                    {"level": 1, "text": title},
                    {"level": 2, "text": "装备提升"},
                    {"level": 2, "text": "宝宝提升"},
                ],
                "paragraphs": paragraphs,
                "lists": [{"items": ["优先补修炼", "不要盲目升级"]}],
                "tables": [{"rows": [["账号", "门派"], ["1号", "普陀"]]}],
                "images": [],
                "repeated_groups": [],
            },
        }

    def test_long_article_is_one_document_with_reasonable_chunks(self) -> None:
        preview = self.service.ingest_capture(self.article("official-long"))
        self.assertEqual(1, preview["knowledge_count"])
        item = preview["items"][0]
        payload = item["structured_payload"]
        self.assertEqual("WHOLE_DOCUMENT", payload["review_unit"])
        self.assertGreaterEqual(len(payload["chunks"]), 5)
        self.assertLessEqual(len(payload["chunks"]), 20)
        self.assertEqual(1, len(self.repository.list_knowledge_documents(limit=10)))

    def test_skill_catalog_is_one_parent_with_children_and_one_review(self) -> None:
        payload = self.article(
            "skill-catalog", url="https://xyq.163.com/introduce/pet-skill.html",
            title="召唤兽技能大全",
        )
        payload["dom"]["repeated_groups"] = [
            {"title": f"技能{index}", "description": f"技能{index}的完整说明。", "fields": {"类型": "物理"}}
            for index in range(1, 51)
        ]
        preview = self.service.ingest_capture(payload)
        self.assertEqual(1, preview["knowledge_count"])
        self.assertEqual(50, len(preview["items"][0]["structured_payload"]["children"]))
        submitted = self.service.submit_for_review("skill-catalog")
        self.assertEqual(1, submitted["submitted"])
        candidate_id = submitted["items"][0]["knowledge_candidate_id"]
        self.repository.review_knowledge_candidate(candidate_id, decision="CONFIRM", note="整篇确认")
        document = self.repository.get_knowledge_document(
            preview["items"][0]["structured_payload"]["document_id"]
        )
        self.assertEqual("CONFIRMED", document["review_status"])
        self.assertTrue(all(row["parent_document_status"] == "CONFIRMED" for row in document["children"]))

    def test_wechat_toutiao_and_selected_region_remain_one_document(self) -> None:
        for capture_id, url in (
            ("wechat", "https://mp.weixin.qq.com/s/example"),
            ("toutiao", "https://www.toutiao.com/article/123456"),
        ):
            preview = self.service.ingest_capture(self.article(capture_id, url=url))
            self.assertEqual(1, preview["knowledge_count"])
            self.assertEqual("测试作者", preview["items"][0]["structured_payload"]["author"])
        region = self.article("region")
        region["capture_method"] = "REGION_READ"
        region["selected_region"] = {"x": 10, "y": 20, "width": 500, "height": 400}
        region["dom"]["extraction_strategy"] = "REGION_DOM_EXACT"
        region["dom"]["raw_selected_text"] = "框选区域正文：只保存这一篇完整知识文档。"
        region["dom"]["selection_diagnostics"] = {
            "requested_region": region["selected_region"],
            "matched_nodes": 1,
            "actual_read_chars": len(region["dom"]["raw_selected_text"]),
            "ai_input_text": region["dom"]["raw_selected_text"],
        }
        preview = self.service.ingest_capture(region)
        document = self.repository.get_knowledge_document(
            preview["items"][0]["structured_payload"]["document_id"]
        )
        self.assertEqual("SELECTED_REGION", document["granularity"])

    def test_duplicate_article_does_not_duplicate_parent_candidate(self) -> None:
        first = self.article("duplicate-a")
        second = self.article("duplicate-b")
        self.service.ingest_capture(first)
        result_a = self.service.submit_for_review("duplicate-a")
        self.service.ingest_capture(second)
        result_b = self.service.submit_for_review("duplicate-b")
        self.assertEqual(1, result_a["submitted"])
        self.assertEqual(1, result_b["duplicates"])
        self.assertEqual(1, len(self.repository.list_knowledge_candidates(limit=20)))

    def test_section_split_is_optional_and_never_default(self) -> None:
        preview = self.service.ingest_capture(self.article("optional-split"))
        suggestion = self.service.suggest_topic_split("optional-split")
        self.assertEqual("WHOLE", suggestion["default_action"])
        self.assertEqual(1, preview["knowledge_count"])
        split = self.service.split_preview_by_sections("optional-split")
        self.assertEqual(3, split["knowledge_count"])
        self.assertTrue(all(
            (row["structured_payload"] or {}).get("split_mode") == "BY_SECTION"
            for row in split["items"]
        ))

    def test_search_returns_matching_chunk_neighbors_and_parent_source(self) -> None:
        preview = self.service.ingest_capture(self.article("search-context"))
        submitted = self.service.submit_for_review("search-context")
        self.repository.review_knowledge_candidate(
            submitted["items"][0]["knowledge_candidate_id"], decision="CONFIRM", note="确认"
        )
        results = self.repository.search_knowledge_documents("宝宝 修炼", limit=5)
        self.assertTrue(results)
        self.assertEqual(preview["items"][0]["structured_payload"]["document_id"], results[0]["document_id"])
        self.assertTrue(results[0]["context_chunks"])
        self.assertIn("xyq.163.com", results[0]["source_url"])

    def test_reference_only_parent_is_not_used_as_formal_ai_context(self) -> None:
        self.service.ingest_capture(self.article("reference-only"))
        submitted = self.service.submit_for_review("reference-only")
        candidate_id = submitted["items"][0]["knowledge_candidate_id"]
        result = self.repository.keep_knowledge_candidate_as_reference(candidate_id)
        document = self.repository.get_knowledge_document(result["document_id"])
        self.assertEqual("REFERENCE_ONLY", document["review_status"])
        self.assertTrue(all(
            row["parent_document_status"] == "REFERENCE_ONLY"
            for row in document["chunks"]
        ))
        self.assertFalse(self.repository.search_knowledge_documents("宝宝 修炼", limit=5))

    def test_new_confirmed_version_obsoletes_old_parent_only_after_review(self) -> None:
        first = self.article("version-one")
        self.service.ingest_capture(first)
        submitted_one = self.service.submit_for_review("version-one")
        first_candidate = submitted_one["items"][0]["knowledge_candidate_id"]
        self.repository.review_knowledge_candidate(first_candidate, decision="CONFIRM")
        first_document_id = self.repository.list_knowledge_documents(limit=10)[0]["document_id"]

        second = self.article("version-two")
        second["dom"]["paragraphs"].append("本次更新新增一条装备规则。")
        self.service.ingest_capture(second)
        submitted_two = self.service.submit_for_review("version-two")
        second_candidate = submitted_two["items"][0]["knowledge_candidate_id"]
        documents = self.repository.list_knowledge_documents(limit=10)
        newer = next(row for row in documents if row["document_id"] != first_document_id)
        self.assertEqual(2, newer["version_no"])
        self.assertEqual("CONFIRMED", self.repository.get_knowledge_document(first_document_id)["review_status"])

        self.repository.review_knowledge_candidate(second_candidate, decision="CONFIRM")
        self.assertEqual("OBSOLETE", self.repository.get_knowledge_document(first_document_id)["review_status"])

    def test_legacy_fragments_only_generate_merge_preview(self) -> None:
        ids = []
        for index in range(3):
            row = self.repository.add_knowledge_candidate({
                "candidate_kind": "GUIDE", "target_library": "GUIDE",
                "title": f"旧碎片{index}", "content": f"同一篇文章的第{index}段。",
                "source_type": "网页智能采集", "source_url": "https://example.com/article",
                "source_name": "旧来源", "content_hash": f"hash-{index}",
                "structured_payload": {"capture_id": "old-capture", "page_title": "旧文章"},
            })
            ids.append(row["knowledge_candidate_id"])
        previews = self.repository.preview_fragment_merges()
        self.assertEqual(1, len(previews))
        self.assertEqual(3, previews[0]["fragment_count"])
        statuses = {row["status"] for row in self.repository.list_knowledge_candidates(limit=10)}
        self.assertEqual({"PENDING"}, statuses)


if __name__ == "__main__":
    unittest.main()
