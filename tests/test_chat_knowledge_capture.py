from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from mh_growth_assistant.knowledge_capture import (
    build_shared_capture_payload,
    clean_shared_url,
    classify_knowledge_capture,
    extract_shared_urls,
    identify_shared_platform,
    merge_overlapping_text_segments,
    parse_shared_content,
)
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.web_capture import WebCaptureService
from mh_growth_assistant.web_capture import canonical_source_url


class ChatKnowledgeCaptureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repository = RuntimeKnowledgeRepository(self.root / "runtime.sqlite3")
        self.service = WebCaptureService(self.repository, self.root / "assets")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_explicit_capture_route_wins_for_shared_attachments(self) -> None:
        route = classify_knowledge_capture(
            "把这篇攻略记下来",
            ({"attachment_kind": "IMAGE", "content": "109五开攻略"},),
        )
        self.assertEqual("KNOWLEDGE_CAPTURE", route["route"])
        self.assertEqual("ATTACHMENTS", route["mode"])
        self.assertEqual(
            "ADVISOR", classify_knowledge_capture("请分析我的五开", ())["route"]
        )

    def test_continuous_screenshot_overlap_is_merged_once(self) -> None:
        merged = merge_overlapping_text_segments(
            ("第一段\n第二段\n第三段", "第二段\n第三段\n第四段", "第四段\n第五段")
        )
        self.assertEqual("第一段\n第二段\n第三段\n第四段\n第五段", merged)

    def test_screenshot_without_url_keeps_empty_source_and_visual_evidence(self) -> None:
        first = self.root / "part1.png"
        second = self.root / "part2.png"
        Image.new("RGB", (300, 600), "white").save(first)
        Image.new("RGB", (300, 600), "white").save(second)
        attachments = (
            {
                "file_name": first.name, "file_path": str(first),
                "attachment_kind": "IMAGE", "content_hash": "a",
                "content": "# 109五开装备心得\n第一段\n共同段", "confirmed": True,
            },
            {
                "file_name": second.name, "file_path": str(second),
                "attachment_kind": "IMAGE", "content_hash": "b",
                "content": "共同段\n第二段\n建议先补修炼", "confirmed": True,
            },
        )
        payload = build_shared_capture_payload("把这篇攻略记下来", attachments)
        self.assertEqual("", payload["current_url"])
        self.assertEqual("USER_SHARED_SCREENSHOT", payload["source_mode"])
        preview = self.service.ingest_capture(payload)
        self.assertEqual("", preview["current_url"])
        self.assertEqual("C", preview["source_level"])
        self.assertEqual(2, len([row for row in preview["artifacts"] if row["artifact_type"] == "USER_SHARED_SCREENSHOT"]))
        self.assertEqual(1, preview["knowledge_count"])
        text = preview["items"][0]["original_text"]
        self.assertEqual(1, text.count("共同段"))
        structured = preview["items"][0]["structured_payload"]
        self.assertEqual("USER_SHARED_SCREENSHOT", structured["content_source_adapter"])
        self.assertTrue(structured["reference_only"])
        self.assertFalse(structured["source_url"])
        submitted = self.service.submit_for_review(preview["capture_id"])
        self.assertFalse(submitted["account_facts_modified"])
        candidate = self.repository.list_knowledge_candidates(limit=10)[0]
        self.assertEqual("C", candidate["source_trust_level"])
        self.assertEqual(2, len(candidate["structured_payload"]["screenshot_refs"]))

    def test_url_capture_opens_only_explicit_first_link(self) -> None:
        route = classify_knowledge_capture(
            "把这篇攻略记下来 https://mp.weixin.qq.com/s/example", ()
        )
        self.assertEqual("URL", route["mode"])
        self.assertEqual("https://mp.weixin.qq.com/s/example", route["urls"][0])

    def test_wechat_link_only_is_detected_before_opening(self) -> None:
        url = "https://mp.weixin.qq.com/s/h4jNU6Nl3OYsbofEIrKZBw"
        route = classify_knowledge_capture(url, ())
        self.assertEqual("KNOWLEDGE_CAPTURE", route["route"])
        self.assertEqual("URL", route["mode"])
        self.assertEqual("WECHAT_ARTICLE", route["shared_content"]["platform"])
        self.assertEqual("ASK", route["intent"])

    def test_real_toutiao_share_text_extracts_only_clean_short_url_and_title(self) -> None:
        text = (
            "【梦幻西游电脑版抓鬼全攻略（高效 + 省钱 + 稳拿奖励）】\n"
            "点击链接打开👉 https://m.toutiao.com/is/w6iEf8yDrCo/ "
            "w6iEf8yDrCo` W@m.DH :0pm Axw:/\n"
            "复制此条消息，打开「今日头条APP」或「今日头条极速版APP」后直接查看~"
        )
        parsed = parse_shared_content(text)
        self.assertTrue(parsed["detected"])
        self.assertEqual(["https://m.toutiao.com/is/w6iEf8yDrCo/"], parsed["urls"])
        self.assertEqual("TOUTIAO_ARTICLE", parsed["platform"])
        self.assertEqual(
            "梦幻西游电脑版抓鬼全攻略（高效 + 省钱 + 稳拿奖励）",
            parsed["title_candidate"],
        )
        self.assertNotIn("w6iEf8yDrCo`", parsed["original_url"])

    def test_markdown_and_chinese_punctuation_url_cleaning(self) -> None:
        text = "请看[抓鬼攻略](https://example.com/guide?a=1)，再决定。"
        self.assertEqual(["https://example.com/guide?a=1"], extract_shared_urls(text))
        self.assertEqual("https://example.com/a", clean_shared_url("https://example.com/a）。"))
        self.assertEqual("GENERAL_WEB_ARTICLE", identify_shared_platform("https://example.com/a")["platform"])

    def test_original_and_resolved_url_are_kept_in_whole_document_payload(self) -> None:
        payload = {
            "capture_id": "redirected-share",
            "current_url": "https://www.toutiao.com/article/123/",
            "original_url": "https://m.toutiao.com/is/short/",
            "resolved_url": "https://www.toutiao.com/article/123/",
            "page_title": "抓鬼攻略",
            "capture_method": "PAGE_READ",
            "content_scope": "FULL",
            "dom": {
                "headings": [{"level": 1, "text": "抓鬼攻略"}],
                "paragraphs": ["抓鬼攻略正文内容，包含效率、奖励和省钱建议。" * 4],
                "images": [], "tables": [], "author": "作者甲",
            },
        }
        preview = self.service.ingest_capture(payload)
        self.assertEqual(1, preview["knowledge_count"])
        structured = preview["items"][0]["structured_payload"]
        self.assertEqual(payload["original_url"], structured["original_url"])
        self.assertEqual(payload["resolved_url"], structured["resolved_url"])
        submitted = self.service.submit_for_review(payload["capture_id"])
        candidate_id = int(submitted["items"][0]["knowledge_candidate_id"])
        candidate = next(
            row for row in self.repository.list_knowledge_candidates(limit=20)
            if int(row["knowledge_candidate_id"]) == candidate_id
        )
        self.assertEqual(payload["resolved_url"], candidate["sources"][0]["source_url"])
        self.assertEqual(1, preview["knowledge_count"])
        self.assertEqual("WHOLE_DOCUMENT", structured["review_unit"])

    def test_toutiao_tracking_parameters_do_not_change_article_identity(self) -> None:
        first = "https://www.toutiao.com/article/123/?share_token=a&utm_source=copy_link&wid=1"
        second = "https://www.toutiao.com/article/123/?share_token=b&utm_source=other&wid=2"
        self.assertEqual("https://www.toutiao.com/article/123/", canonical_source_url(first))
        self.assertEqual(canonical_source_url(first), canonical_source_url(second))

    def test_url_then_screenshot_merges_into_one_cross_modal_candidate(self) -> None:
        text = "109五开装备心得，建议先补修炼，再比较武器数字和游戏币成本。" * 3
        base = {
            "capture_id": "url-version",
            "current_url": "https://mp.weixin.qq.com/s/example",
            "page_title": "109五开装备心得",
            "capture_method": "PAGE_READ",
            "content_scope": "FULL",
            "dom": {"headings": [], "paragraphs": [text], "images": [], "tables": []},
        }
        self.service.ingest_capture(base)
        first = self.service.submit_for_review("url-version")
        first_id = first["items"][0]["knowledge_candidate_id"]

        shot = self.root / "same-article.png"
        Image.new("RGB", (320, 720), "white").save(shot)
        screenshot = dict(base)
        screenshot.update(
            capture_id="screenshot-version", current_url="",
            source_mode="USER_SHARED_SCREENSHOT",
            screenshots=[{"path": str(shot), "type": "USER_SHARED_SCREENSHOT"}],
        )
        self.service.ingest_capture(screenshot)
        second = self.service.submit_for_review("screenshot-version")
        self.assertEqual(1, second["duplicates"])
        self.assertEqual(first_id, second["items"][0]["knowledge_candidate_id"])
        rows = self.repository.list_knowledge_candidates(limit=10)
        self.assertEqual(1, len(rows))
        self.assertEqual(1, rows[0]["duplicate_count"])
        self.assertEqual(1, len(rows[0]["structured_payload"]["screenshot_refs"]))
        self.assertGreaterEqual(len(rows[0]["sources"]), 2)


if __name__ == "__main__":
    unittest.main()
