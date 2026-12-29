from __future__ import annotations

import csv
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from mh_growth_assistant.analysis_database import (
    ANALYSIS_SCHEMA_VERSION,
    initialize_analysis_database,
)
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.repository import ValidationError
from mh_growth_assistant.v91_evidence import EvidenceManagementService
from mh_growth_assistant.v91_maintenance import (
    DiagnosticPackageService,
    EnvironmentCheckService,
    ModelConfigurationTemplateService,
)
from mh_growth_assistant.v91_operations import OperatingDataManagementService


class V91MaintenanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "analysis.sqlite3"
        self.repository = AnalysisRepository(self.db)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_schema_29_and_future_database_rejected(self) -> None:
        self.assertEqual(ANALYSIS_SCHEMA_VERSION, 29)
        connection = sqlite3.connect(self.db)
        self.assertEqual(
            int(connection.execute(
                "SELECT value FROM analysis_meta WHERE key='schema_version'"
            ).fetchone()[0]), 29,
        )
        self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        connection.execute(
            "UPDATE analysis_meta SET value='30' WHERE key='schema_version'"
        )
        connection.commit()
        connection.close()
        with self.assertRaises(RuntimeError):
            initialize_analysis_database(self.db)

    def test_operations_preview_confirmation_dedupe_revision_and_void(self) -> None:
        service = OperatingDataManagementService(self.repository)
        payload = {
            "日期": "2026-08-18", "五开组合ID": 1, "活动名称": "抓鬼",
            "游戏币收入（万）": 120, "物品折算收入（万）": 50,
            "价格来源": "用户当天成交记录", "游戏币投入（万）": 10,
            "点卡或时间成本（万）": 20, "资源消耗（万）": 5,
            "实际用时（分钟）": 120, "是否确认": "是",
        }
        preview = service.record_manual(payload, confirmed=False)
        self.assertTrue(preview["requires_confirmation"])
        self.assertEqual(self.repository.list_managed_operating_metrics(1), [])
        saved = service.record_manual(payload, confirmed=True)
        self.assertEqual(saved["saved_count"], 1)
        self.assertEqual(saved["records"][0]["data_status"], "CONFIRMED")
        repeated = service.record_manual(payload, confirmed=True)
        self.assertEqual(repeated["duplicate_count"], 1)
        metric_id = int(saved["records"][0]["operating_metric_id"])
        revised = service.revise(metric_id, {"group_id": 1, "daily_income_game_coin_wan": 150})
        self.assertEqual(revised["revision_no"], 2)
        self.assertEqual(
            self.repository.list_five_open_operating_metrics(1)[0]["daily_income_game_coin_wan"],
            150,
        )
        voided = service.void(
            int(revised["operating_metric_id"]), group_id=1, reason="用户确认录入错误"
        )
        self.assertEqual(voided["data_status"], "VOID")
        self.assertEqual(self.repository.list_five_open_operating_metrics(1), [])
        self.assertEqual(
            len(self.repository.list_operating_metric_events(metric_id)), 1
        )

    def test_operations_empty_is_not_zero_and_missing_price_source_stays_blank(self) -> None:
        service = OperatingDataManagementService(self.repository)
        row = service.normalize(
            {
                "metric_date": "2026-08-18", "group_id": 1,
                "daily_income_game_coin_wan": 0, "item_income_game_coin_wan": 88,
                "time_minutes": "", "confirmed": True,
            }
        )
        self.assertEqual(row["daily_income_game_coin_wan"], 0)
        self.assertIsNone(row["time_minutes"])
        self.assertIsNone(row["item_income_game_coin_wan"])
        self.assertIsNone(row["derived"]["net_income_game_coin_wan"])

    def test_csv_clipboard_and_json_import(self) -> None:
        service = OperatingDataManagementService(self.repository)
        clipboard = "日期\t五开组合ID\t游戏币收入（万）\t是否确认\n2026-08-18\t1\t100\t是\n"
        rows = service.read_clipboard_text(clipboard)
        self.assertEqual(rows[0]["日期"], "2026-08-18")
        json_path = self.root / "rows.json"
        json_path.write_text(json.dumps({"rows": rows}, ensure_ascii=False), encoding="utf-8")
        preview = service.preview_file(json_path)
        self.assertEqual(len(preview["rows"]), 1)

    def test_evidence_versions_conflict_and_gap(self) -> None:
        service = EvidenceManagementService(self.repository)
        first = service.register(
            {
                "evidence_key": "formula:weapon-damage", "name": "武器伤害公式",
                "evidence_type": "FORMULA", "status": "AUDITED",
                "content": "总伤害=伤害+命中/3", "confirmed": True,
                "completeness": 1, "has_original": True,
                "source_path": "official-rule.docx", "input_fields": ["伤害", "命中"],
                "output_fields": ["总伤害"],
            }
        )
        second = service.register(
            {
                "evidence_key": "formula:weapon-damage", "name": "武器伤害公式修订",
                "evidence_type": "FORMULA", "status": "CONFLICTED",
                "content": "候选冲突公式", "conflict_status": "CONFLICTED",
                "supersedes_record_id": first["evidence_record_id"],
            }
        )
        self.assertEqual(second["version_no"], 2)
        report = service.gap_report(
            [
                {"evidence_key": "formula:weapon-damage"},
                {"evidence_key": "rule:129-ecosystem"},
            ]
        )
        self.assertEqual(len(report["conflicted"]), 1)
        self.assertEqual(len(report["missing"]), 1)
        self.assertFalse(report["precise_calculation_allowed"])

    def test_diagnostic_package_redaction_levels_and_cancel(self) -> None:
        log_dir = self.root / "logs"
        log_dir.mkdir()
        (log_dir / "app.log").write_text(
            "Authorization: Bearer abcdefghijk\napi_key=sk-secret123456\nnormal=ok",
            encoding="utf-8",
        )
        environment = EnvironmentCheckService(self.root, [self.db])
        service = DiagnosticPackageService(
            self.root, environment, self.repository, [self.root / "backups"]
        )
        path = service.generate(self.root / "standard.zip", level="STANDARD")
        with zipfile.ZipFile(path) as archive:
            self.assertFalse(any(name.endswith(".sqlite3") for name in archive.namelist()))
            content = archive.read("diagnostic_report.json").decode("utf-8")
        self.assertNotIn("sk-secret123456", content)
        self.assertNotIn("abcdefghijk", content)
        self.assertIn("已脱敏", content)
        with self.assertRaises(InterruptedError):
            service.generate(
                self.root / "cancelled.zip", cancel_check=lambda: True
            )
        self.assertFalse((self.root / "cancelled.zip").exists())

    def test_model_template_contains_no_key_and_requires_confirmation(self) -> None:
        self.repository.save_model_profile(
            {
                "profile_name": "DeepSeek Flash", "provider_key": "deepseek",
                "provider_name": "DeepSeek", "provider_kind": "OPENAI_COMPATIBLE",
                "auth_scheme": "BEARER", "api_base_url": "https://api.deepseek.com",
                "model_name": "deepseek-v4-flash", "is_default": True,
            },
            api_key="sk-test-secret",
        )
        service = ModelConfigurationTemplateService(self.repository)
        path = service.export(self.root / "model_template.json")
        text = path.read_text(encoding="utf-8")
        self.assertNotIn("sk-test-secret", text)
        self.assertNotIn("api_key_cipher", text)
        preview = service.preview_import(path)
        self.assertTrue(preview["requires_api_key"])
        self.assertTrue(preview["requires_confirmation"])
        self.assertFalse(preview["saved"])

    def test_environment_checker_is_read_only(self) -> None:
        before = self.db.stat().st_mtime_ns
        result = EnvironmentCheckService(self.root, [self.db]).run()
        after = self.db.stat().st_mtime_ns
        self.assertTrue(result["read_only"])
        self.assertEqual(result["databases"][0]["integrity"], "ok")
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()

