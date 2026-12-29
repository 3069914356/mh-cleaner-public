from __future__ import annotations

import importlib.util
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "create_project_version_backup.py"


def load_backup_module():
    spec = importlib.util.spec_from_file_location("project_version_backup", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class ProjectGovernanceTests(unittest.TestCase):
    def test_required_governance_files_and_rules_exist(self):
        expected = (
            "AGENTS.md",
            "PROJECT_GOVERNANCE.md",
            "PROJECT_STATE.json",
            "CHANGELOG.md",
            "PROJECT_MAP.md",
            "BACKUP_GUIDE.md",
        )
        for relative in expected:
            self.assertTrue((ROOT / relative).is_file(), relative)
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        for phrase in (
            "【问题分析】",
            "禁止删除、初始化、降级或整库覆盖正式数据库",
            "报告同时在Windows桌面生成DOCX",
            "修复 → 测试环境验证 → 验收报告 → 构建安装包",
        ):
            self.assertIn(phrase, agents)

    def test_project_state_separates_versions_and_matches_code(self):
        state = json.loads((ROOT / "PROJECT_STATE.json").read_text(encoding="utf-8"))
        self.assertEqual("9.3.0", state["product"]["installation_version"])
        self.assertEqual("V2", state["governance_version"])
        self.assertNotEqual(
            state["product"]["installation_version"],
            state["feature_modules"]["ai_solution_generator"],
        )
        self.assertEqual(
            {
                "accounts": 13,
                "knowledge": 3,
                "analysis": 29,
                "batch_import": 3,
                "content_analysis": 1,
                "runtime": 11,
                "rules": 4,
                "level_strategy": 1,
                "formulas": 3,
            },
            state["database_schemas"],
        )
        installer = (ROOT / "installer" / "assistant_setup.iss").read_text(encoding="utf-8-sig")
        self.assertIn('#define MyAppVersion "9.3.0"', installer)

    def test_complete_project_backup_and_manifest(self):
        module = load_backup_module()
        with tempfile.TemporaryDirectory() as temp:
            temp_root = Path(temp)
            backup = temp_root / "data" / "backups" / "production" / "baseline"
            backup.mkdir(parents=True)
            for name in module.DATABASE_NAMES:
                with closing(sqlite3.connect(backup / name)) as connection:
                    connection.execute("CREATE TABLE sample(value TEXT)")
                    connection.execute("INSERT INTO sample VALUES('ok')")
                    connection.commit()
            (temp_root / "src").mkdir()
            (temp_root / "src" / "sample.py").write_text("VALUE = 1\n", encoding="utf-8")
            (temp_root / "PROJECT_STATE.json").write_text(
                json.dumps({"product": {"installation_version": "5.1.1"}}), encoding="utf-8"
            )
            installer = temp_root / "setup.exe"
            report = temp_root / "report.docx"
            installer.write_bytes(b"installer")
            report.write_bytes(b"report")
            with patch.object(module, "ROOT", temp_root), patch.object(
                module, "SOURCE_DIRECTORIES", ("src",)
            ):
                destination = module.create_backup(
                    label="governance-v2",
                    database_backup=backup,
                    installer=installer,
                    report=report,
                    timestamp="20260817-000000",
                )
            manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(9, len(manifest["databases"]))
            self.assertTrue(all(item["integrity"] == "ok" for item in manifest["databases"]))
            self.assertGreaterEqual(manifest["source_bundle"]["file_count"], 1)
            self.assertTrue(
                any(item["path"] == "src/sample.py" for item in manifest["source_bundle"]["source_index"])
            )
            self.assertTrue((destination / "source_bundle.zip").is_file())
            self.assertTrue((destination / "installer" / installer.name).is_file())
            self.assertTrue((destination / "reports" / report.name).is_file())
            self.assertTrue(manifest["restore_requires_user_confirmation"])

    def test_backup_rejects_production_source_and_unsafe_label(self):
        module = load_backup_module()
        with tempfile.TemporaryDirectory() as temp:
            temp_root = Path(temp)
            production = temp_root / "data" / "production"
            production.mkdir(parents=True)
            with patch.object(module, "ROOT", temp_root):
                with self.assertRaisesRegex(ValueError, "不能直接读取正式生产目录"):
                    module.validate_database_backup(production)
                with self.assertRaisesRegex(ValueError, "保留字符"):
                    module.validate_label("bad/path")


if __name__ == "__main__":
    unittest.main()
