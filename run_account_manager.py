from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def _detect_project_root() -> Path:
    configured = str(os.environ.get("MH_ASSISTANT_PROJECT_ROOT") or "").strip()
    if configured:
        return Path(configured).resolve()
    if getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
        for candidate in (executable_dir, *executable_dir.parents):
            if (candidate / "data" / "production").is_dir() and (candidate / "src").is_dir():
                return candidate
    return Path(__file__).resolve().parent


PROJECT_ROOT = _detect_project_root()
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp, run_app
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.batch_import import BatchImportService
from mh_growth_assistant.data_environment import (
    PRODUCTION,
    TEST,
    DataEnvironmentManager,
)
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.installation import (
    default_import_root,
    default_knowledge_text_root,
    ensure_installed_layout,
    runtime_data_root,
)


DEFAULT_DATA_ROOT = runtime_data_root(PROJECT_ROOT)
DEFAULT_PRODUCTION_ROOT = DEFAULT_DATA_ROOT / PRODUCTION
DEFAULT_DATABASE = DEFAULT_PRODUCTION_ROOT / "梦幻账号成长投资助手.sqlite3"
DEFAULT_KNOWLEDGE_DATABASE = (
    DEFAULT_PRODUCTION_ROOT / "梦幻账号成长投资助手_资料库.sqlite3"
)
DEFAULT_ANALYSIS_DATABASE = DEFAULT_PRODUCTION_ROOT / "梦幻账号成长投资助手_分析库.sqlite3"
DEFAULT_BATCH_IMPORT_DATABASE = DEFAULT_PRODUCTION_ROOT / "梦幻账号成长投资助手_导入库.sqlite3"
DEFAULT_CONTENT_ANALYSIS_DATABASE = DEFAULT_PRODUCTION_ROOT / "梦幻账号成长投资助手_资料分析库.sqlite3"
DEFAULT_KNOWLEDGE_TEXT_DIR = default_knowledge_text_root(PROJECT_ROOT)


DEFAULT_WATCH_ROOT = default_import_root(PROJECT_ROOT)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="梦幻账号成长投资助手档案与资料检索")
    parser.add_argument(
        "--environment",
        choices=(PRODUCTION, TEST),
        default=PRODUCTION,
        help="数据环境：production正式数据，test测试沙盒",
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=None,
        help="SQLite数据库位置",
    )
    parser.add_argument(
        "--knowledge-database",
        type=Path,
        default=None,
        help="攻略索引与个人资料库SQLite位置",
    )
    parser.add_argument(
        "--knowledge-text-dir",
        type=Path,
        default=DEFAULT_KNOWLEDGE_TEXT_DIR,
        help="第一阶段生成的攻略TXT目录",
    )
    parser.add_argument(
        "--analysis-database",
        type=Path,
        default=None,
        help="价格、活动规则、模型配置与分析历史SQLite位置",
    )
    parser.add_argument(
        "--batch-import-database",
        type=Path,
        default=None,
        help="批量智能导入预览与确认审计SQLite位置",
    )
    parser.add_argument(
        "--content-analysis-database",
        type=Path,
        default=None,
        help="全资料指纹、去重、版本与冲突分析SQLite位置",
    )
    parser.add_argument("--runtime-database", type=Path, default=None, help="实时同步、团队资产与知识候选数据库")
    parser.add_argument("--game-rule-database", type=Path, default=None, help="独立游戏规则数据库")
    parser.add_argument("--watch-root", type=Path, default=DEFAULT_WATCH_ROOT, help="实时监控资料目录")
    parser.add_argument(
        "--sync-knowledge",
        action="store_true",
        help="同步攻略TXT到全文索引并输出结果后退出",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="初始化数据库并输出状态后退出",
    )
    parser.add_argument(
        "--ui-smoke-test",
        action="store_true",
        help="创建真实窗口并自动关闭，用于开发验证",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    ensure_installed_layout(DEFAULT_DATA_ROOT)
    if getattr(sys, "frozen", False):
        DEFAULT_WATCH_ROOT.mkdir(parents=True, exist_ok=True)
    environment_manager = DataEnvironmentManager(DEFAULT_DATA_ROOT)
    migrated = environment_manager.ensure_layout()
    environment_paths = environment_manager.paths_for(args.environment)
    custom_paths = any(
        value is not None
        for value in (
            args.database,
            args.knowledge_database,
            args.analysis_database,
            args.batch_import_database,
            args.content_analysis_database,
            args.runtime_database,
            args.game_rule_database,
        )
    )
    database_path = (args.database or environment_paths.accounts).resolve()
    knowledge_database_path = (
        args.knowledge_database or environment_paths.knowledge
    ).resolve()
    analysis_database_path = (args.analysis_database or environment_paths.analysis).resolve()
    batch_import_database_path = (
        args.batch_import_database or environment_paths.batch_import
    ).resolve()
    content_analysis_database_path = (
        args.content_analysis_database or environment_paths.content_analysis
    ).resolve()
    runtime_database_path = (args.runtime_database or environment_paths.runtime).resolve()
    game_rule_database_path = (args.game_rule_database or environment_paths.rules).resolve()
    watch_root = args.watch_root.resolve()
    knowledge_text_dir = args.knowledge_text_dir.resolve()
    app_environment_manager = None if custom_paths else environment_manager
    if args.sync_knowledge:
        repository = KnowledgeRepository(
            knowledge_database_path,
            content_analysis_database_path=content_analysis_database_path,
        )
        report = repository.sync_knowledge_directory(knowledge_text_dir)
        print(f"KNOWLEDGE_DATABASE_OK: {knowledge_database_path}")
        print(repository.export_sync_report(report))
        return 0 if report.failed == 0 else 1
    if args.smoke_test:
        repository = GrowthRepository(database_path)
        knowledge_repository = KnowledgeRepository(
            knowledge_database_path,
            content_analysis_database_path=content_analysis_database_path,
        )
        analysis_repository = AnalysisRepository(analysis_database_path)
        batch_import_service = BatchImportService(
            batch_import_database_path, repository, knowledge_repository,
            content_analysis_database_path=content_analysis_database_path,
        )
        print(f"DATABASE_OK: {database_path}")
        print(repository.database_counts())
        print(f"KNOWLEDGE_DATABASE_OK: {knowledge_database_path}")
        print(knowledge_repository.knowledge_counts())
        print(f"ANALYSIS_DATABASE_OK: {analysis_database_path}")
        print(analysis_repository.database_counts())
        print(f"BATCH_IMPORT_DATABASE_OK: {batch_import_database_path}")
        print(batch_import_service.database_counts())
        print(f"CONTENT_ANALYSIS_DATABASE_OK: {content_analysis_database_path}")
        print(batch_import_service.content_analysis_repository.counts())
        print(f"RUNTIME_DATABASE_OK: {runtime_database_path}")
        print(RuntimeKnowledgeRepository(runtime_database_path).counts())
        print(f"GAME_RULE_DATABASE_OK: {game_rule_database_path}")
        print(GameRuleRepository(game_rule_database_path).counts())
        print(f"DATA_ENVIRONMENT_OK: {args.environment}")
        print(f"LEGACY_PROTECTED_COPIES: {len(migrated)}")
        return 0
    if args.ui_smoke_test:
        app = AccountGrowthApp(
            database_path,
            knowledge_database_path=knowledge_database_path,
            knowledge_text_dir=knowledge_text_dir,
            analysis_database_path=analysis_database_path,
            batch_import_database_path=batch_import_database_path,
            content_analysis_database_path=content_analysis_database_path,
            runtime_database_path=runtime_database_path,
            game_rule_database_path=game_rule_database_path,
            watch_root=watch_root,
            data_environment=args.environment,
            environment_manager=app_environment_manager,
        )
        app.update_idletasks()
        print(f"UI_OK: {app.title()} {app.winfo_width()}x{app.winfo_height()}")
        app.after(300, app.destroy)
        app.mainloop()
        return 0
    run_app(
        database_path,
        knowledge_database_path=knowledge_database_path,
        knowledge_text_dir=knowledge_text_dir,
        analysis_database_path=analysis_database_path,
        batch_import_database_path=batch_import_database_path,
        content_analysis_database_path=content_analysis_database_path,
        runtime_database_path=runtime_database_path,
        game_rule_database_path=game_rule_database_path,
        watch_root=watch_root,
        data_environment=args.environment,
        environment_manager=app_environment_manager,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
