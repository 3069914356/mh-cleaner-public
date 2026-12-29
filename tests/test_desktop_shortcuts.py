from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHECK_SCRIPT = PROJECT_ROOT / "tools" / "check_account_manager_startup.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("startup_checker", CHECK_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载启动检查模块")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DesktopShortcutDeploymentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.checker = _load_checker()

    def test_current_project_passes_production_startup_check(self) -> None:
        self.assertEqual(
            self.checker.collect_startup_issues(PROJECT_ROOT, "production"),
            [],
        )

    def test_test_environment_is_rejected_by_desktop_startup_check(self) -> None:
        issues = self.checker.collect_startup_issues(PROJECT_ROOT, "test")
        self.assertTrue(any("只允许启动 production" in item for item in issues))

    def test_missing_project_keeps_actionable_errors(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            issues = self.checker.collect_startup_issues(Path(directory), "production")
        self.assertTrue(any("缺少必要文件" in item for item in issues))
        self.assertTrue(any("缺少正式数据目录" in item for item in issues))

    def test_launcher_explicitly_uses_production(self) -> None:
        launcher = (PROJECT_ROOT / "start_account_manager.cmd").read_text(
            encoding="utf-8"
        )
        self.assertIn("--environment production", launcher)
        self.assertNotIn("--environment test", launcher)
        self.assertIn("check_account_manager_startup.py", launcher)
        self.assertIn("launch_account_manager_process.py", launcher)

    def test_process_launcher_uses_project_virtual_environment(self) -> None:
        launcher_path = PROJECT_ROOT / "tools" / "launch_account_manager_process.py"
        spec = importlib.util.spec_from_file_location("process_launcher", launcher_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        gui_python = module.resolve_gui_python(PROJECT_ROOT)
        self.assertTrue(gui_python.is_file())
        self.assertEqual("pythonw.exe", gui_python.name.lower())
        self.assertEqual(
            (PROJECT_ROOT / ".venv" / "Scripts").resolve(),
            gui_python.parent.resolve(),
        )

    def test_deployment_script_uses_dynamic_paths_and_official_url(self) -> None:
        script = (PROJECT_ROOT / "install_desktop_shortcuts.ps1").read_text(
            encoding="utf-8-sig"
        )
        self.assertIn("$PSScriptRoot", script)
        self.assertIn("SpecialFolders.Item('Desktop')", script)
        self.assertIn("$ExecutablePath", script)
        self.assertIn("--environment production", script)
        self.assertNotIn("$env:ComSpec", script)
        self.assertNotIn("start_account_manager.cmd", script)
        self.assertIn("https://chatgpt.com/", script)
        self.assertNotIn("C:\\Users\\Administrator", script)


if __name__ == "__main__":
    unittest.main()
