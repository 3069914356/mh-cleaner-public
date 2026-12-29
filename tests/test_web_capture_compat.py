from __future__ import annotations

import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from PIL import Image

from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.web_capture import WebCaptureService, content_source_profile
from mh_growth_assistant.url_resources_ui import candidate_visual_evidence_paths


class WebCaptureCompatibilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.repository = RuntimeKnowledgeRepository(self.root / "runtime.sqlite3")
        self.service = WebCaptureService(self.repository, self.root / "capture-assets")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    @staticmethod
    def _sha256(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_creator_article_is_never_elevated_to_official_source(self) -> None:
        payload = {
            "capture_id": "wechat-article",
            "capture_method": "PAGE_READ",
            "content_scope": "TEXT",
            "current_url": "https://mp.weixin.qq.com/s/example",
            "page_title": "109五开召唤兽实测",
            "source_name": "玩家攻略",
            "source_level": "S",  # unsafe caller input must be clamped
            "dom": {
                "author": "测试作者",
                "headings": [{"level": 1, "text": "109五开召唤兽实测"}],
                "paragraphs": ["经过20次副本测试，我认为这个技能适合日常任务。"],
                "lists": [],
                "tables": [],
                "images": [],
                "repeated_groups": [],
            },
        }
        preview = self.service.ingest_capture(payload)
        self.assertEqual("B", preview["source_level"])
        submitted = self.service.submit_for_review("wechat-article")
        candidate_id = submitted["items"][0]["knowledge_candidate_id"]
        candidate = next(
            row for row in self.repository.list_knowledge_candidates(limit=20)
            if row["knowledge_candidate_id"] == candidate_id
        )
        self.assertEqual("自媒体攻略采集", candidate["source_type"])
        self.assertEqual("B", candidate["source_trust_level"])
        self.assertEqual("PENDING", candidate["status"])

    def test_anonymous_creator_stays_c_level(self) -> None:
        profile = content_source_profile("https://mp.weixin.qq.com/s/no-author", {})
        self.assertEqual("CREATOR_EXPERIENCE", profile["source_type"])
        self.assertEqual("C", profile["default_trust_level"])

    def test_screenshot_without_image_url_is_persisted_and_bound_as_evidence(self) -> None:
        screenshot = self.root / "screen-only.png"
        Image.new("RGB", (640, 960), "white").save(screenshot)
        payload = {
            "capture_id": "screen-no-image-url",
            "capture_method": "REGION_LONG_SCREENSHOT",
            "content_scope": "FULL",
            "selected_region": {"x": 10, "y": 20, "width": 620, "height": 900},
            "current_url": "https://xyq.163.com/introduce/",
            "page_title": "画布渲染的召唤兽技能",
            "source_level": "S",
            "dom_node": {"selector": "#canvas-skill-list"},
            "dom": {
                "headings": [{"level": 2, "text": "高级连击"}],
                "paragraphs": ["OCR确认文字：高级连击用于攻宠。"],
                "lists": [],
                "tables": [],
                "images": [],  # screenshot has no standalone image URL
                "repeated_groups": [],
                "extraction_strategy": "DOM_WITH_OCR_FALLBACK",
            },
            "screenshots": [{"path": str(screenshot), "type": "LONG_SCREENSHOT"}],
        }
        preview = self.service.ingest_capture(payload)
        self.assertEqual(0, preview["image_count"])
        screenshots = [row for row in preview["artifacts"] if row["artifact_type"] == "LONG_SCREENSHOT"]
        self.assertEqual(1, len(screenshots))
        persisted = Path(screenshots[0]["local_path"])
        self.assertTrue(persisted.is_file())
        self.assertNotEqual(screenshot.resolve(), persisted.resolve())
        self.assertIn(str(persisted), preview["items"][0]["structured_payload"]["screenshot_refs"])
        self.assertEqual(
            [str(persisted)],
            candidate_visual_evidence_paths(preview["items"][0], []),
            "没有独立图片URL时，审核页仍应能打开长截图证据",
        )

    def test_candidate_pipeline_cannot_modify_separate_fact_database(self) -> None:
        fact_database = self.root / "account_facts.sqlite3"
        with closing(sqlite3.connect(fact_database)) as connection:
            with connection:
                connection.execute("CREATE TABLE account_current_states(account_id INTEGER, hp INTEGER)")
                connection.execute("INSERT INTO account_current_states VALUES(2, 4200)")
        before = self._sha256(fact_database)
        payload = {
            "capture_id": "isolation-check",
            "capture_method": "PAGE_READ",
            "content_scope": "TEXT",
            "current_url": "https://xyq.163.com/introduce/",
            "page_title": "官方技能规则",
            "source_level": "S",
            "dom": {
                "headings": [{"level": 1, "text": "官方技能规则"}],
                "paragraphs": ["该页面只进入待审核知识候选，不是账号事实。"],
                "lists": [], "tables": [], "images": [], "repeated_groups": [],
            },
        }
        self.service.ingest_capture(payload)
        result = self.service.submit_for_review("isolation-check")
        self.assertFalse(result["account_facts_modified"])
        self.assertEqual(before, self._sha256(fact_database))
        with closing(sqlite3.connect(fact_database)) as connection:
            self.assertEqual((2, 4200), connection.execute("SELECT * FROM account_current_states").fetchone())


if __name__ == "__main__":
    unittest.main()
