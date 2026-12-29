from __future__ import annotations

import base64
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.web_capture import WebCaptureService, stitch_viewport_images


def _data_image(color: str) -> str:
    image = Image.new("RGB", (80, 60), color)
    stream = BytesIO()
    image.save(stream, format="PNG")
    return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode("ascii")


class WebCaptureServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.repository = RuntimeKnowledgeRepository(root / "runtime.sqlite3")
        self.service = WebCaptureService(self.repository, root / "assets")

    def tearDown(self) -> None:
        self.temp.cleanup()

    @staticmethod
    def _payload(capture_id: str = "capture-one") -> dict:
        red = _data_image("#d82424")
        blue = _data_image("#2468d8")
        return {
            "capture_id": capture_id,
            "current_url": "https://xyq.163.com/introduce/pet-skill.html",
            "page_title": "召唤兽技能大全",
            "source_name": "梦幻西游电脑版官网",
            "source_level": "S",
            "capture_method": "ELEMENT_READ",
            "content_scope": "TEXT_IMAGES_TABLES",
            "selected_region": {"x": 100, "y": 120, "width": 800, "height": 600},
            "dom_node": {"selector": "#skill-list", "tag": "DIV"},
            "dom": {
                "published_at": "2026-08-12",
                "selector": "#skill-list",
                "headings": [{"level": 1, "text": "召唤兽技能大全"}],
                "paragraphs": ["技能效果以官方当前页面为准。"],
                "lists": [],
                "tables": [{"rows": [["技能", "效果"], ["连击", "连续攻击"]]}],
                "images": [
                    {"src": red, "alt": "连击", "context": "连击技能说明"},
                    {"src": blue, "alt": "必杀", "context": "必杀技能说明"},
                ],
                "repeated_groups": [
                    {
                        "title": "连击",
                        "description": "连击：连续攻击，具体效果以官方说明为准。",
                        "fields": {"技能类型": "物理"},
                        "image_urls": [red],
                    },
                    {
                        "title": "必杀",
                        "description": "必杀：提高物理攻击暴击概率。",
                        "fields": {"技能类型": "物理"},
                        "image_urls": [blue],
                    },
                ],
            },
        }

    def test_element_capture_builds_one_catalog_and_binds_images(self) -> None:
        preview = self.service.ingest_capture(self._payload())
        self.assertEqual(1, preview["knowledge_count"])
        self.assertEqual(2, preview["image_count"])
        self.assertEqual("召唤兽技能大全", preview["items"][0]["title"])
        self.assertEqual(2, len(preview["items"][0]["structured_payload"]["children"]))
        self.assertTrue(all(row["review_status"] == "TEMPORARY" for row in preview["items"]))
        self.assertIn("未提交审核", preview["safety"])

        submitted = self.service.submit_for_review("capture-one")
        self.assertEqual(1, submitted["submitted"])
        self.assertFalse(submitted["account_facts_modified"])
        for row in submitted["items"]:
            images = self.repository.list_candidate_capture_images(row["knowledge_candidate_id"])
            self.assertEqual(2, len(images))
            self.assertTrue(Path(images[0]["local_path"]).is_file())

    def test_region_capture_uses_only_exact_selected_text(self) -> None:
        payload = self._payload("capture-region-exact")
        payload["capture_method"] = "REGION_READ"
        payload["dom"].update(
            {
                "extraction_strategy": "REGION_DOM_EXACT",
                "raw_selected_text": "召唤兽资质\n攻击资质 1556\n防御资质 1320\n成长 1.25",
                "selection_diagnostics": {
                    "requested_region": payload["selected_region"],
                    "selector": "body",
                    "matched_nodes": 4,
                    "actual_read_chars": 38,
                    "ai_input_text": "召唤兽资质 攻击资质1556 防御资质1320 成长1.25",
                },
                # Simulate an accidentally broad ancestor.  Region mode must
                # not let these whole-page values reach the knowledge item.
                "paragraphs": ["整页导航", "召唤兽技能高级必杀", "网页页脚"],
                "headings": [{"level": 1, "text": "召唤兽资料整页"}],
                "lists": [],
                "tables": [],
                "images": [],
                "repeated_groups": [],
            }
        )
        preview = self.service.ingest_capture(payload)
        self.assertIn("攻击资质 1556", preview["raw_capture_text"])
        self.assertIn("攻击资质 1556", preview["items"][0]["original_text"])
        self.assertNotIn("高级必杀", preview["items"][0]["original_text"])
        self.assertEqual(
            payload["selected_region"],
            preview["selection_diagnostics"]["requested_region"],
        )

    def test_region_capture_rejects_silent_whole_page_fallback(self) -> None:
        payload = self._payload("capture-region-invalid")
        payload["capture_method"] = "REGION_READ"
        payload["dom"]["extraction_strategy"] = "DOM_PRIMARY"
        with self.assertRaisesRegex(ValueError, "整页"):
            self.service.ingest_capture(payload)

    def test_one_selected_skill_is_one_knowledge_item(self) -> None:
        payload = self._payload("capture-single")
        payload["dom"]["repeated_groups"] = payload["dom"]["repeated_groups"][:1]
        payload["dom"]["images"] = payload["dom"]["images"][:1]
        preview = self.service.ingest_capture(payload)
        self.assertEqual(1, preview["knowledge_count"])
        self.assertEqual("召唤兽技能大全", preview["items"][0]["title"])
        self.assertEqual(1, len(preview["items"][0]["structured_payload"]["children"]))

    def test_duplicate_capture_does_not_create_duplicate_candidate(self) -> None:
        self.service.ingest_capture(self._payload("capture-a"))
        first = self.service.submit_for_review("capture-a")
        self.service.ingest_capture(self._payload("capture-b"))
        second = self.service.submit_for_review("capture-b")
        self.assertEqual(1, first["submitted"])
        self.assertEqual(0, second["submitted"])
        self.assertEqual(1, second["duplicates"])
        self.assertEqual(1, len(self.repository.list_knowledge_candidates(limit=20)))

    def test_confirmed_candidate_enters_ai_context_with_lineage(self) -> None:
        self.service.ingest_capture(self._payload("capture-review"))
        submitted = self.service.submit_for_review("capture-review")
        candidate_id = submitted["items"][0]["knowledge_candidate_id"]
        self.repository.review_knowledge_candidate(candidate_id, decision="CONFIRM", note="隔离测试确认")
        approved = self.repository.approved_knowledge_context(limit=20)
        row = next(item for item in approved if item["knowledge_candidate_id"] == candidate_id)
        self.assertEqual("CONFIRMED", row["status"])
        self.assertEqual("capture-review", row["structured_payload"]["capture_id"])
        self.assertTrue(row["sources"])
        self.assertEqual("https://xyq.163.com/introduce/pet-skill.html", row["sources"][0]["source_url"])

    def test_same_capture_can_hold_dom_and_long_screenshot_evidence(self) -> None:
        payload = self._payload("capture-dual")
        first = self.service.ingest_capture(payload)
        self.assertFalse(any(row["artifact_type"] == "LONG_SCREENSHOT" for row in first["artifacts"]))
        shot = Path(self.temp.name) / "long.png"
        Image.new("RGB", (600, 1600), "white").save(shot)
        payload["capture_method"] = "REGION_LONG_SCREENSHOT"
        payload["screenshots"] = [{"path": str(shot), "type": "LONG_SCREENSHOT"}]
        second = self.service.ingest_capture(payload)
        self.assertIn("ELEMENT_READ", second["capture_method"])
        self.assertIn("REGION_LONG_SCREENSHOT", second["capture_method"])
        long_rows = [row for row in second["artifacts"] if row["artifact_type"] == "LONG_SCREENSHOT"]
        self.assertEqual(1, len(long_rows))
        self.assertTrue(Path(long_rows[0]["local_path"]).is_file())
        self.assertNotEqual(shot.resolve(), Path(long_rows[0]["local_path"]).resolve())

    def test_stitch_uses_scroll_delta_without_duplicate_overlap(self) -> None:
        root = Path(self.temp.name)
        full = Image.new("RGB", (320, 1300), "white")
        draw = ImageDraw.Draw(full)
        for y in range(0, 1300, 50):
            draw.rectangle((0, y, 319, min(1299, y + 24)), fill=(y % 255, 80, 160))
            draw.text((8, y + 4), str(y), fill="black")
        positions = [0, 220, 440, 660, 880, 1000]
        paths = []
        for index, y in enumerate(positions):
            frame = full.crop((0, y, 320, min(1300, y + 300)))
            path = root / f"frame-{index}.png"
            frame.save(path)
            paths.append(path)
        outputs = stitch_viewport_images(paths, root / "stitched.png", scroll_positions=positions)
        self.assertEqual(1, len(outputs))
        with Image.open(outputs[0]) as result:
            self.assertEqual((320, 1300), result.size)

    def test_template_is_saved_from_confirmed_selection_metadata(self) -> None:
        self.service.ingest_capture(self._payload("capture-template"))
        template_id = self.service.save_template("capture-template", "官方召唤兽技能卡片")
        rows = self.repository.list_web_capture_templates("xyq.163.com")
        self.assertEqual(template_id, rows[0]["capture_template_id"])
        self.assertEqual("#skill-list", rows[0]["dom_selector"])

    def test_changed_official_content_is_reviewed_as_new_version(self) -> None:
        original = self._payload("capture-v1")
        original["dom"]["repeated_groups"] = original["dom"]["repeated_groups"][:1]
        original["dom"]["images"] = original["dom"]["images"][:1]
        self.service.ingest_capture(original)
        first = self.service.submit_for_review("capture-v1")
        old_id = first["items"][0]["knowledge_candidate_id"]
        self.repository.review_knowledge_candidate(old_id, decision="CONFIRM", note="确认旧版本")

        changed = self._payload("capture-v2")
        changed["dom"]["repeated_groups"] = changed["dom"]["repeated_groups"][:1]
        changed["dom"]["images"] = changed["dom"]["images"][:1]
        changed["dom"]["repeated_groups"][0]["description"] = "连击：官方新版本调整后的技能说明。"
        self.service.ingest_capture(changed)
        second = self.service.submit_for_review("capture-v2")
        new_id = second["items"][0]["knowledge_candidate_id"]
        self.assertNotEqual(old_id, new_id)
        self.assertEqual(old_id, second["items"][0]["supersedes_candidate_id"])
        self.repository.review_knowledge_candidate(new_id, decision="CONFIRM", note="确认新版本")

        statuses = {
            row["knowledge_candidate_id"]: row["status"]
            for row in self.repository.list_knowledge_candidates(limit=20)
        }
        self.assertEqual("OBSOLETE", statuses[old_id])
        self.assertEqual("CONFIRMED", statuses[new_id])

    def test_capture_and_confirmed_memory_survive_repository_reopen(self) -> None:
        self.service.ingest_capture(self._payload("capture-reopen"))
        submitted = self.service.submit_for_review("capture-reopen")
        candidate_id = submitted["items"][0]["knowledge_candidate_id"]
        self.repository.review_knowledge_candidate(candidate_id, decision="CONFIRM", note="持久化测试")

        reopened = RuntimeKnowledgeRepository(Path(self.temp.name) / "runtime.sqlite3")
        session = reopened.get_web_capture_session("capture-reopen")
        approved = reopened.approved_knowledge_context(limit=20)
        self.assertIsNotNone(session)
        self.assertEqual("CONFIRMED", session["final_status"])
        self.assertTrue(any(row["knowledge_candidate_id"] == candidate_id for row in approved))

    def test_numeric_claim_conflict_requires_review_instead_of_overwrite(self) -> None:
        first_payload = self._payload("capture-conflict-a")
        first_payload["dom"]["repeated_groups"] = [{
            "title": "连击规则", "description": "攻击加成为：10。", "fields": {}, "image_urls": []
        }]
        first_payload["dom"]["images"] = []
        self.service.ingest_capture(first_payload)
        first = self.service.submit_for_review("capture-conflict-a")
        self.repository.review_knowledge_candidate(
            first["items"][0]["knowledge_candidate_id"], decision="CONFIRM", note="确认第一来源"
        )

        second_payload = self._payload("capture-conflict-b")
        second_payload["dom"]["repeated_groups"] = [{
            "title": "连击规则", "description": "攻击加成为：20。", "fields": {}, "image_urls": []
        }]
        second_payload["dom"]["images"] = []
        self.service.ingest_capture(second_payload)
        second = self.service.submit_for_review("capture-conflict-b")
        self.assertEqual(1, second["conflicts"])
        self.assertEqual("PENDING_CONFLICT", second["items"][0]["status"])


if __name__ == "__main__":
    unittest.main()
