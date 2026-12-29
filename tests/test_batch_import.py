from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from docx import Document
from openpyxl import Workbook
from reportlab.pdfgen import canvas

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.batch_import import (
    BatchImportService,
    _parse_segment_payload,
    _split_document,
)
from mh_growth_assistant.batch_import_database import connect_batch_import_database
from mh_growth_assistant.database import connect_database
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.personal_loader import LoadedPersonalDocument
from mh_growth_assistant.repository import GrowthRepository, ValidationError


class BatchImportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        root = Path(self.temp_directory.name)
        self.account_repository = GrowthRepository(root / "accounts.sqlite3")
        self.knowledge_repository = KnowledgeRepository(root / "knowledge.sqlite3")
        self.service = BatchImportService(
            root / "imports.sqlite3", self.account_repository, self.knowledge_repository
        )
        self.group_id = self.account_repository.create_group(
            {"group_name": "109五开导入测试组"}
        )
        self.account_ids: list[int] = []
        for slot in range(1, 6):
            self.account_ids.append(
                self.account_repository.upsert_account(
                    self.group_id,
                    slot,
                    {
                        "character_name": f"测试{slot}号",
                        "status": "ACTIVE",
                    },
                )
            )
        self.fixture_dir = root / "fixtures"
        self.fixture_dir.mkdir()

    def tearDown(self) -> None:
        self.temp_directory.cleanup()

    def _confirm_detected_accounts(
        self, service: BatchImportService, batch_id: int
    ) -> dict:
        preview = service.get_account_preview(batch_id)
        for account in preview["accounts"]:
            if account["review_status"] == "SKIPPED":
                continue
            self.assertIsNotNone(account["matched_account_id"])
            service.confirm_preview_account(batch_id, account["account_key"])
        return service.get_account_preview(batch_id)

    def _text_file(self, name: str, content: str) -> Path:
        path = self.fixture_dir / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_single_account_markdown_does_not_split_on_other_account_source_mentions(self) -> None:
        accounts = [
            {"account_id": 1, "slot_no": 1, "character_name": "执念莫有情"},
            {"account_id": 2, "slot_no": 2, "character_name": "龙V傲云0003"},
            {"account_id": 5, "slot_no": 5, "character_name": "曼歌引情ε"},
        ]
        content = """# 号2·龙V傲云0003（110TG·副物理）

## 基础属性
- 角色名：龙V傲云0003
- 门派：天宫 | 等级：110

## 装备详情
### 衣服
- 来源：【曼歌仓库】
### 腰带
- 来源：【执念背包】
"""

        segments = _split_document("号2-龙V傲云0003-110TG.md", content, accounts)

        self.assertEqual(1, len(segments))
        self.assertEqual(content, segments[0][1])

    def test_pet_position_and_secondary_pet_labels_do_not_create_fake_pets(self) -> None:
        content = """# 号6·S礼VII佳人（109PT）

## 基础属性
- 角色名称：S礼VII佳人
- 门派：普陀山 | 等级：109

## 宝宝

### 神鼎龟（法宠）
- 等级：115
- 定位：法宠清小怪

### 古代瑞兽
- 等级：115
- 副宠
"""
        payload, _, _ = _parse_segment_payload(
            "号6-S礼VII佳人-109PT.md",
            content,
            source_path="号6-S礼VII佳人-109PT.md",
            default_server="山东五区·威海卫",
        )

        pets = payload["pets"]
        self.assertEqual([item["pet_name"] for item in pets], ["神鼎龟", "古代瑞兽"])
        self.assertEqual(pets[0]["purpose"], "法宠清小怪")
        self.assertEqual(pets[1]["purpose"], "副宠")

    def test_multiple_files_for_one_account_merge_into_one_traceable_snapshot(self) -> None:
        files = [
            self._text_file(
                "测试1号_总览.txt",
                "账号名称：测试1号\n服务器：测试区\n五开位置：1号\n等级：109\n门派：无底洞",
            ),
            self._text_file(
                "测试1号_人物.txt",
                "气血：5200\n魔法：2100\n伤害：1650\n防御：1250\n速度：880\n属性点：全敏",
            ),
            self._text_file(
                "测试1号_装备.txt",
                "装备部位：武器 | 装备名称：100级敏捷武器 | 等级：100 | 属性：敏捷+32 | 特技：水清诀 | 宝石：太阳石8段 | 成本：380\n"
                "装备部位：鞋子 | 装备名称：100级鞋子 | 属性：速度+42 | 套装：敏捷套",
            ),
            self._text_file(
                "测试1号_宝宝与修炼.txt",
                "宝宝名称：日常须弥 | 类型：法宠 | 等级：119 | 成长：1.24 | 资质：法资2800 | 技能：须弥/高魔心\n"
                "宝宝装备：项圈，宝宝装备名称：疾风项圈，装备等级：105，关联宝宝：日常须弥，属性：速度+28，技能：灵法，成本：120\n"
                "人物攻修：10，人物法修：17，人物防修：15，人物抗修：15，宝宝法修：15\n"
                "门派技能：主技能119\n游戏币：3200万，储备金：8000万，可投入现金：500元，可投入资源：强化石和宝石",
            ),
        ]

        preview = self.service.create_preview(files, self.group_id)
        self.assertEqual(4, preview.parsed_files)
        self.assertEqual(4, preview.segments)
        self.assertEqual(4, preview.pending_segments)
        self.assertIsNone(self.account_repository.get_latest_snapshot(self.account_ids[0]))

        self._confirm_detected_accounts(self.service, preview.batch_id)
        result = self.service.confirm_batch(preview.batch_id)
        self.assertEqual("CONFIRMED", result.status)
        self.assertEqual(1, len(result.snapshot_ids))
        latest = self.account_repository.get_latest_snapshot(self.account_ids[0])
        self.assertEqual(109, latest["character"]["level"])
        self.assertEqual(5200, latest["character"]["hp"])
        self.assertEqual(2, len(latest["equipment"]))
        self.assertEqual("日常须弥", latest["pets"][0]["pet_name"])
        self.assertEqual("项圈", latest["pet_equipment"][0]["equipment_type"])
        self.assertEqual("疾风项圈", latest["pet_equipment"][0]["item_name"])
        self.assertEqual(120, latest["pet_equipment"][0]["acquisition_cost_yuan"])
        self.assertEqual(17, latest["cultivation"]["spell_cultivation"])
        self.assertEqual(3200, latest["resources"]["game_coin_wan"])
        self.assertEqual(4, len(latest["source_links"]))
        self.assertEqual("无底洞", self.account_repository.get_account(self.account_ids[0])["sect"])
        self.assertEqual(4, len(result.personal_document_ids))

    def test_five_accounts_in_one_mixed_file_are_split_into_five_snapshots(self) -> None:
        sections = []
        sects = ("无底洞", "女儿村", "普陀山", "龙宫", "神木林")
        for slot, sect in enumerate(sects, start=1):
            sections.append(
                f"账号名称：测试{slot}号\n五开位置：{slot}号\n等级：109\n"
                f"门派：{sect}\n气血：{5000 + slot}\n速度：{800 + slot}\n"
                f"人物攻修：{10 + slot}\n"
            )
        path = self._text_file("五个账号混合总览.txt", "\n".join(sections))

        preview = self.service.create_preview([path], self.group_id)
        self.assertEqual(5, preview.segments)
        self.assertEqual(5, preview.pending_segments)
        account_preview = self.service.get_account_preview(preview.batch_id)
        self.assertEqual(5, account_preview["account_count"])
        self.assertEqual([1, 2, 3, 4, 5], [row["slot_no"] for row in account_preview["accounts"]])
        self._confirm_detected_accounts(self.service, preview.batch_id)
        result = self.service.confirm_batch(preview.batch_id)
        self.assertEqual(5, len(result.snapshot_ids))
        for slot, account_id in enumerate(self.account_ids, start=1):
            latest = self.account_repository.get_latest_snapshot(account_id)
            self.assertEqual(109, latest["character"]["level"])
            self.assertEqual(5000 + slot, latest["character"]["hp"])
            self.assertEqual(slot, latest["identity"]["slot_no"])

    def test_ambiguous_match_is_pending_and_confirmation_is_blocked(self) -> None:
        path = self._text_file(
            "无法确定归属.txt",
            "角色名称：测试1号和测试2号\n等级：109\n气血：5100",
        )
        preview = self.service.create_preview([path], self.group_id)
        self.assertEqual(1, preview.pending_segments)
        with self.assertRaisesRegex(ValidationError, "待确认"):
            self.service.confirm_batch(preview.batch_id)
        self.assertTrue(
            all(self.account_repository.get_latest_snapshot(account_id) is None for account_id in self.account_ids)
        )

        row = self.service.get_preview(preview.batch_id)["segments"][0]
        self.service.set_segment_decision(
            row["import_segment_id"], decision="INCLUDE", account_id=self.account_ids[0]
        )
        result = self.service.confirm_batch(preview.batch_id)
        self.assertEqual(1, len(result.snapshot_ids))
        self.assertEqual(109, self.account_repository.get_latest_snapshot(self.account_ids[0])["character"]["level"])

    def test_auto_matched_account_still_requires_explicit_account_preview_confirmation(self) -> None:
        path = self._text_file(
            "测试2号_显式确认.txt",
            "角色名称：测试2号\n五开位置：2号\n等级：109\n门派：无底洞\n速度：420",
        )
        preview = self.service.create_preview([path], self.group_id)
        account_preview = self.service.get_account_preview(preview.batch_id)
        self.assertEqual(1, account_preview["account_count"])
        self.assertEqual("PENDING", account_preview["accounts"][0]["review_status"])
        self.assertFalse(account_preview["ready_for_snapshot"])
        with self.assertRaisesRegex(ValidationError, "逐个确认"):
            self.service.confirm_batch(preview.batch_id)

        self.service.confirm_preview_account(
            preview.batch_id, account_preview["accounts"][0]["account_key"]
        )
        confirmed = self.service.get_account_preview(preview.batch_id)
        self.assertTrue(confirmed["ready_for_snapshot"])
        result = self.service.confirm_batch(preview.batch_id)
        self.assertEqual(1, len(result.snapshot_ids))

    def test_unmatched_account_can_be_reassigned_then_confirmed(self) -> None:
        path = self._text_file(
            "无法确定归属.txt", "等级：109\n气血：4800\n速度：390"
        )
        preview = self.service.create_preview([path], self.group_id)
        account_preview = self.service.get_account_preview(preview.batch_id)
        self.assertEqual(1, account_preview["unmatched_accounts"])
        account_key = account_preview["accounts"][0]["account_key"]

        self.service.reassign_preview_account(
            preview.batch_id, account_key, self.account_ids[2]
        )
        reassigned = self.service.get_account_preview(preview.batch_id)
        self.assertEqual(self.account_ids[2], reassigned["accounts"][0]["matched_account_id"])
        self.assertEqual("PENDING", reassigned["accounts"][0]["review_status"])
        self.service.confirm_preview_account(
            preview.batch_id, reassigned["accounts"][0]["account_key"]
        )
        result = self.service.confirm_batch(preview.batch_id)
        self.assertEqual((self.account_ids[2],), result.account_ids)

    def test_conflicts_block_import_until_latest_source_and_manual_choices_are_saved(self) -> None:
        source_a = self._text_file(
            "测试1号_来源A.txt",
            "角色名称：测试1号\n气血：5000\n"
            "装备部位：武器 | 装备名称：敏捷武器 | 属性：敏捷+20\n"
            "宝宝名称：日常须弥 | 类型：法宠 | 技能：须弥/高魔心",
        )
        source_b = self._text_file(
            "测试1号_来源B.txt",
            "角色名称：测试1号\n气血：5200\n"
            "装备部位：武器 | 装备名称：敏捷武器 | 属性：敏捷+30\n"
            "宝宝名称：日常须弥 | 类型：法宠 | 技能：须弥/高法暴",
        )
        preview = self.service.create_preview([source_a, source_b], self.group_id)
        self.assertEqual(3, preview.unresolved_conflicts)
        self._confirm_detected_accounts(self.service, preview.batch_id)
        with self.assertRaisesRegex(ValidationError, "来源冲突"):
            self.service.confirm_batch(preview.batch_id)

        conflicts = self.service.get_preview(preview.batch_id)["conflicts"]
        hp_conflict = next(item for item in conflicts if item["field_name"] == "hp")
        equipment_conflict = next(
            item for item in conflicts
            if item["section_name"] == "equipment" and item["field_name"] == "primary_stats"
        )
        pet_conflict = next(
            item for item in conflicts
            if item["section_name"] == "pets" and item["field_name"] == "skills_summary"
        )
        self.service.resolve_conflict(hp_conflict["conflict_id"], resolution="USE_LATEST")
        self.service.resolve_conflict(
            pet_conflict["conflict_id"],
            resolution="USE_SOURCE",
            selected_source_segment_id=pet_conflict["source_a_segment_id"],
        )
        self.service.resolve_conflict(
            equipment_conflict["conflict_id"],
            resolution="MANUAL",
            manual_value="敏捷+26（人工核对）",
        )
        self._confirm_detected_accounts(self.service, preview.batch_id)
        result = self.service.confirm_batch(preview.batch_id)
        self.assertEqual(1, len(result.snapshot_ids))
        latest = self.account_repository.get_latest_snapshot(self.account_ids[0])
        self.assertEqual(5200, latest["character"]["hp"])
        self.assertEqual("须弥/高魔心", latest["pets"][0]["skills_summary"])
        self.assertEqual("敏捷+26（人工核对）", latest["equipment"][0]["primary_stats"])

    def test_ai_history_stays_reference_only_and_creates_no_snapshot(self) -> None:
        path = self._text_file(
            "测试1号_AI培养方案.txt",
            "角色名称：测试1号\nAI分析\n方案A：先换装备\n方案B：先点修\n风险：价格波动\n可信度：中",
        )
        preview = self.service.create_preview([path], self.group_id)
        result = self.service.confirm_batch(preview.batch_id)
        self.assertEqual(0, len(result.snapshot_ids))
        self.assertEqual(1, len(result.personal_document_ids))
        self.assertIsNone(self.account_repository.get_latest_snapshot(self.account_ids[0]))
        records = self.knowledge_repository.search_personal("先换装备")
        self.assertEqual(1, len(records))
        self.assertTrue(records[0]["reference_only"])
        self.assertEqual("历史AI分析方案", records[0]["content_type"])

    def test_supported_extensions_can_be_selected_in_one_batch(self) -> None:
        paths = []
        for extension in (".txt", ".md", ".doc", ".docx", ".pdf", ".xls", ".xlsx"):
            path = self.fixture_dir / f"测试1号_资料{extension}"
            path.write_bytes(b"fixture")
            paths.append(path)

        def fake_loader(path: Path) -> LoadedPersonalDocument:
            return LoadedPersonalDocument(
                file_name=path.name,
                file_path=str(path),
                file_type=path.suffix.lstrip(".").upper(),
                modified_time="2026-08-09T00:00:00+08:00",
                content="角色名称：测试1号\n等级：109\n气血：5000",
            )

        service = BatchImportService(
            Path(self.temp_directory.name) / "all_formats.sqlite3",
            self.account_repository,
            self.knowledge_repository,
            loader=fake_loader,
        )
        preview = service.create_preview(paths, self.group_id)
        self.assertEqual(7, preview.selected_files)
        self.assertEqual(7, preview.parsed_files)
        self.assertEqual(7, preview.segments)
        self.assertEqual(0, preview.failed_files)

    def test_real_txt_docx_pdf_and_xlsx_are_batch_parsed(self) -> None:
        txt_path = self._text_file("测试1号_文本.txt", "角色名称：测试1号\n等级：109")

        docx_path = self.fixture_dir / "测试1号_属性.docx"
        document = Document()
        document.add_paragraph("角色名称：测试1号")
        document.add_paragraph("气血：5100")
        document.save(docx_path)

        pdf_path = self.fixture_dir / "测试1号_魔法.pdf"
        pdf = canvas.Canvas(str(pdf_path))
        pdf.drawString(72, 760, "MP:2300")
        pdf.save()

        xlsx_path = self.fixture_dir / "测试1号_防御.xlsx"
        workbook = Workbook()
        sheet = workbook.active
        sheet["A1"] = "角色名称"
        sheet["B1"] = "测试1号"
        sheet["A2"] = "防御"
        sheet["B2"] = 1280
        workbook.save(xlsx_path)

        preview = self.service.create_preview(
            [txt_path, docx_path, pdf_path, xlsx_path], self.group_id
        )
        self.assertEqual(4, preview.parsed_files)
        self.assertEqual(0, preview.failed_files)
        self._confirm_detected_accounts(self.service, preview.batch_id)
        result = self.service.confirm_batch(preview.batch_id)
        latest = self.account_repository.get_latest_snapshot(self.account_ids[0])
        self.assertEqual(109, latest["character"]["level"])
        self.assertEqual(5100, latest["character"]["hp"])
        self.assertEqual(2300, latest["character"]["mp"])
        self.assertEqual(1280, latest["character"]["defense"])
        self.assertEqual(4, len(latest["source_links"]))
        self.assertEqual(1, len(result.snapshot_ids))

    def test_new_import_creates_new_version_without_mutating_old_snapshot(self) -> None:
        first_path = self._text_file("测试1号_第一次.txt", "角色名称：测试1号\n等级：109\n气血：5000")
        first = self.service.create_preview([first_path], self.group_id)
        self._confirm_detected_accounts(self.service, first.batch_id)
        first_result = self.service.confirm_batch(first.batch_id)
        second_path = self._text_file("测试1号_第二次.txt", "角色名称：测试1号\n气血：5500")
        second = self.service.create_preview([second_path], self.group_id)
        self._confirm_detected_accounts(self.service, second.batch_id)
        second_result = self.service.confirm_batch(second.batch_id)

        snapshots = self.account_repository.list_snapshots(self.account_ids[0])
        self.assertEqual([2, 1], [row["version_no"] for row in snapshots])
        self.assertNotEqual(first_result.snapshot_ids, second_result.snapshot_ids)
        with connect_database(self.account_repository.database_path) as connection:
            old_hp = connection.execute(
                "SELECT hp FROM character_attributes WHERE snapshot_id = ?",
                (first_result.snapshot_ids[0],),
            ).fetchone()[0]
        self.assertEqual(5000, old_hp)
        self.assertEqual(5500, self.account_repository.get_latest_snapshot(self.account_ids[0])["character"]["hp"])

    def test_first_import_into_empty_database_creates_group_accounts_and_initial_snapshots(self) -> None:
        root = Path(self.temp_directory.name) / "first-import"
        repository = GrowthRepository(root / "accounts.sqlite3")
        knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        service = BatchImportService(root / "imports.sqlite3", repository, knowledge)
        sections = ["五开组合名称：威海卫109养号组\n服务器：威海卫"]
        sects = ("无底洞", "女儿村", "普陀山", "龙宫", "神木林")
        for slot, sect in enumerate(sects, start=1):
            sections.append(
                f"角色名称：首次角色{slot}\n五开位置：{slot}号\n等级：109\n"
                f"门派：{sect}\n气血：{5000 + slot}\n速度：{800 + slot}\n"
                f"人物攻修：{10 + slot}\n游戏币：{1000 * slot}万"
            )
        path = self._text_file("首次五开总览.txt", "\n".join(sections))

        preview = service.create_preview([path], import_mode="FIRST_IMPORT")
        self.assertEqual([], repository.list_groups())
        preview_data = service.get_preview(preview.batch_id)
        self.assertEqual("FIRST_IMPORT", preview_data["batch"]["import_mode"])
        self.assertEqual("威海卫109养号组", preview_data["batch"]["group_label"])
        self.assertEqual(5, preview_data["batch"]["proposed_account_count"])
        self.assertEqual(5, preview.segments)
        self.assertEqual(5, preview.pending_segments)

        self._confirm_detected_accounts(service, preview.batch_id)
        result = service.confirm_batch(preview.batch_id)
        self.assertEqual(1, len(repository.list_groups()))
        self.assertEqual("威海卫109养号组", repository.get_group(result.group_id)["group_name"])
        accounts = repository.list_accounts(result.group_id)
        self.assertEqual(5, len(accounts))
        self.assertEqual(5, len(result.snapshot_ids))
        self.assertEqual([1, 2, 3, 4, 5], [row["slot_no"] for row in accounts])
        self.assertTrue(
            all(repository.get_latest_snapshot(row["account_id"])["version_no"] == 1 for row in accounts)
        )

    def test_five_accounts_from_multiple_files_are_previewed_and_created_together(self) -> None:
        root = Path(self.temp_directory.name) / "multi-file-first-import"
        repository = GrowthRepository(root / "accounts.sqlite3")
        knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        service = BatchImportService(root / "imports.sqlite3", repository, knowledge)
        sects = ("无底洞", "女儿村", "普陀山", "龙宫", "神木林")
        paths = [
            self._text_file(
                f"多文件角色{slot}.txt",
                f"角色名称：多文件角色{slot}\n五开位置：{slot}号\n"
                f"等级：109\n门派：{sect}\n气血：{5100 + slot}\n"
                f"装备：{slot}号武器\n宝宝名称：多文件宝宝{slot}",
            )
            for slot, sect in enumerate(sects, start=1)
        ]
        preview = service.create_preview(
            paths,
            import_mode="FIRST_IMPORT",
            proposed_group_name="多文件五开",
            proposed_server_name="威海卫",
        )
        account_preview = service.get_account_preview(preview.batch_id)
        self.assertEqual(5, account_preview["account_count"])
        self.assertEqual(5, account_preview["pending_accounts"])
        self.assertEqual(
            [f"多文件角色{slot}" for slot in range(1, 6)],
            [row["character_name"] for row in account_preview["accounts"]],
        )
        self._confirm_detected_accounts(service, preview.batch_id)
        result = service.confirm_batch(preview.batch_id)
        self.assertEqual(5, len(result.account_ids))
        self.assertEqual(5, len(result.snapshot_ids))
        self.assertEqual(5, len(repository.list_accounts(result.group_id)))

    def test_first_import_generates_unnamed_group_but_confirmation_can_rename_it(self) -> None:
        root = Path(self.temp_directory.name) / "unnamed-import"
        repository = GrowthRepository(root / "accounts.sqlite3")
        knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        service = BatchImportService(root / "imports.sqlite3", repository, knowledge)
        path = self._text_file(
            "没有组合名.txt",
            "服务器：威海卫\n角色名称：首号无底洞\n五开位置：1号\n等级：109\n门派：无底洞",
        )
        preview = service.create_preview([path], import_mode="FIRST_IMPORT")
        preview_data = service.get_preview(preview.batch_id)
        self.assertTrue(preview_data["batch"]["group_label"].startswith("未命名五开-"))
        self.assertEqual([], repository.list_groups())
        self._confirm_detected_accounts(service, preview.batch_id)
        result = service.confirm_batch(
            preview.batch_id, proposed_group_name="用户确认后的五开名称"
        )
        self.assertEqual(
            "用户确认后的五开名称", repository.get_group(result.group_id)["group_name"]
        )

    def test_first_import_then_existing_update_creates_version_two_and_preserves_version_one(self) -> None:
        root = Path(self.temp_directory.name) / "first-then-update"
        repository = GrowthRepository(root / "accounts.sqlite3")
        knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        service = BatchImportService(root / "imports.sqlite3", repository, knowledge)
        first_path = self._text_file(
            "首次角色.txt",
            "五开组合名称：更新测试组\n服务器：威海卫\n角色名称：更新角色1\n"
            "五开位置：1号\n门派：无底洞\n等级：109\n气血：5000",
        )
        first = service.create_preview([first_path], import_mode="FIRST_IMPORT")
        self._confirm_detected_accounts(service, first.batch_id)
        first_result = service.confirm_batch(first.batch_id)
        account_id = first_result.account_ids[0]
        old_snapshot_id = first_result.snapshot_ids[0]

        update_path = self._text_file(
            "更新角色1_新资料.txt",
            "服务器：威海卫\n角色名称：更新角色1\n五开位置：1号\n气血：5600",
        )
        update = service.create_preview(
            [update_path], import_mode="EXISTING_UPDATE"
        )
        self.assertEqual(first_result.group_id, service.get_preview(update.batch_id)["batch"]["group_id"])
        self._confirm_detected_accounts(service, update.batch_id)
        update_result = service.confirm_batch(update.batch_id)
        self.assertEqual(2, repository.get_latest_snapshot(account_id)["version_no"])
        self.assertEqual(5600, repository.get_latest_snapshot(account_id)["character"]["hp"])
        self.assertEqual(5000, repository.get_snapshot(account_id, old_snapshot_id)["character"]["hp"])
        self.assertNotEqual(old_snapshot_id, update_result.snapshot_ids[0])

    def test_first_import_conflict_still_requires_manual_resolution(self) -> None:
        root = Path(self.temp_directory.name) / "first-conflict"
        repository = GrowthRepository(root / "accounts.sqlite3")
        knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        service = BatchImportService(root / "imports.sqlite3", repository, knowledge)
        a = self._text_file(
            "首次冲突A.txt", "角色名称：冲突角色\n五开位置：1号\n气血：5000"
        )
        b = self._text_file(
            "首次冲突B.txt", "角色名称：冲突角色\n五开位置：1号\n气血：5300"
        )
        preview = service.create_preview([a, b], import_mode="FIRST_IMPORT")
        self.assertEqual(1, preview.unresolved_conflicts)
        self.assertEqual([], repository.list_groups())
        self._confirm_detected_accounts(service, preview.batch_id)
        with self.assertRaisesRegex(ValidationError, "来源冲突"):
            service.confirm_batch(preview.batch_id)
        conflict = service.get_preview(preview.batch_id)["conflicts"][0]
        service.resolve_conflict(conflict["conflict_id"], resolution="USE_LATEST")
        result = service.confirm_batch(preview.batch_id)
        latest = repository.get_latest_snapshot(result.account_ids[0])
        self.assertEqual(5300, latest["character"]["hp"])

    def test_import_audit_rows_cannot_be_deleted(self) -> None:
        path = self._text_file("测试1号_审计.txt", "角色名称：测试1号\n等级：109")
        preview = self.service.create_preview([path], self.group_id)
        self._confirm_detected_accounts(self.service, preview.batch_id)
        self.service.confirm_batch(preview.batch_id)
        with connect_batch_import_database(self.service.database_path) as connection:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "不可删除"):
                connection.execute("DELETE FROM import_batches WHERE batch_id = ?", (preview.batch_id,))


if __name__ == "__main__":
    unittest.main()
