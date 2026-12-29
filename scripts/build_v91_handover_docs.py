from __future__ import annotations

import ast
import hashlib
import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "mh_growth_assistant"
TESTS = ROOT / "tests"
OUT = ROOT / "docs" / "ai_handover"
PRODUCTION = ROOT / "data" / "production"

DBS = [
    ("账号事实库", "梦幻账号成长投资助手.sqlite3", "账号、快照、资产、投资、事实血缘"),
    ("知识资料库", "梦幻账号成长投资助手_资料库.sqlite3", "正式知识文档、个人资料与检索"),
    ("分析库", "梦幻账号成长投资助手_分析库.sqlite3", "AI分析、模型、价格、经营、证据与审计"),
    ("导入库", "梦幻账号成长投资助手_导入库.sqlite3", "批次、文件、冲突与导入审计"),
    ("资料分析库", "梦幻账号成长投资助手_资料分析库.sqlite3", "原始资料解析和内容分析记录"),
    ("实时知识库", "梦幻账号成长投资助手_实时知识库.sqlite3", "候选知识、网页采集、同步、团队资产"),
    ("游戏规则库", "梦幻账号成长投资助手_游戏规则库.sqlite3", "角色装备限制、装备知识与规则"),
    ("等级生态库", "梦幻账号成长投资助手_等级生态库.sqlite3", "69/109/129/159/175生态和结构化攻略"),
    ("公式库", "梦幻账号成长投资助手_公式库.sqlite3", "正式公式、候选公式和计算记录"),
]

CORE_MODULES = {
    "app.py": "主窗口、导航、后台任务、AI聊天与各服务装配",
    "database.py": "账号事实库schema和连接",
    "repository.py": "账号、快照、投资与事实写入仓储",
    "architecture_v1.py": "当前状态、血缘、历史和稳定asset_id同步",
    "structured_account_api.py": "AI读取结构化账号事实的唯一高级接口",
    "advisor_chat.py": "聊天路由、上下文、模型调用、缓存和回答校验",
    "model_router.py": "复杂度与模型选择、requested/actual追踪",
    "ai_provider.py": "DeepSeek/兼容服务商API适配与安全错误处理",
    "analysis_database.py": "分析库schema与逐版本迁移",
    "analysis_repository.py": "分析、模型、经营、证据和审计仓储",
    "ai_memory.py": "L1/L2/L3缓存和长期记忆签名",
    "realtime_update.py": "聊天事实候选、确认门、字段PATCH和纠错",
    "asset_flow.py": "REPLACED资产的兼容、收益与流转建议",
    "daily_decision.py": "账号和五开确定性成长建议",
    "v8_advisor.py": "记忆、预测、经营、复盘与多顾问交叉检查",
    "v9_decision_hub.py": "战略、模拟、验证、主动发现与离线决策中枢",
    "v91_operations.py": "V9.1经营数据导入、去重、修订和作废",
    "v91_evidence.py": "V9.1证据状态、可信度与缺口",
    "v91_maintenance.py": "V9.1环境检查、脱敏诊断和模型模板",
    "knowledge_management.py": "知识分类、候选、冲突、审核与正式入库",
    "web_capture.py": "网页文档化采集、截图证据与候选知识",
    "webview2_host.py": "真实WebView2宿主、原网页和采集IPC",
    "combat_assets.py": "完整战斗资产2.0资料结构",
    "data_environment.py": "production/test隔离、9库审计、备份与恢复",
    "third_stage_ui.py": "价格、活动、AI分析和模型设置UI",
    "v8_ui.py": "经营、记忆和复盘UI",
    "v9_ui.py": "决策、战略、项目健康和V9.1维护入口",
}


def write(name: str, text: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(text.rstrip() + "\n", encoding="utf-8")


def source_inventory() -> list[dict]:
    rows = []
    for path in sorted(SRC.glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        classes = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
        functions = [node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
        rows.append({"file": path.name, "classes": classes, "functions": functions})
    return rows


def database_inventory() -> list[dict]:
    rows = []
    for label, filename, purpose in DBS:
        path = PRODUCTION / filename
        item = {"label": label, "filename": filename, "purpose": purpose, "exists": path.exists()}
        if path.exists():
            connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro&immutable=1", uri=True)
            item["integrity"] = connection.execute("PRAGMA integrity_check").fetchone()[0]
            item["tables"] = [
                row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            versions = []
            for table, key in (
                ("schema_meta", "schema_version"), ("analysis_meta", "schema_version"),
                ("knowledge_meta", "schema_version"), ("runtime_meta", "schema_version"),
                ("rule_meta", "schema_version"), ("level_strategy_meta", "schema_version"),
                ("formula_meta", "schema_version"), ("batch_import_meta", "schema_version"),
                ("content_analysis_meta", "schema_version"),
            ):
                try:
                    row = connection.execute(f"SELECT value FROM {table} WHERE key=?", (key,)).fetchone()
                except sqlite3.Error:
                    continue
                if row:
                    versions.append(str(row[0]))
            item["runtime_schema"] = versions[0] if versions else "未登记"
            connection.close()
        rows.append(item)
    return rows


def markdown_table(headers, rows) -> str:
    return "\n".join([
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
        *("| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |" for row in rows),
    ])


def build() -> None:
    inventory = source_inventory()
    dbs = database_inventory()
    state = json.loads((ROOT / "PROJECT_STATE.json").read_text(encoding="utf-8"))
    source_count = len(inventory)
    test_count = len(list(TESTS.glob("test_*.py")))

    write("AI_HANDOVER_START_HERE.md", rf"""# AI 接管从这里开始

## 项目身份

- 产品：梦幻账号成长投资助手，面向个人长期使用的梦幻西游账号投资顾问。
- 当前开发线：V9.1；V9.0正式基线保存在 `backup/project_versions/20260818-023600-V9.0-formal-release-final`。
- 项目根目录：`{ROOT}`。
- 源码：`{SRC}`；测试：`{TESTS}`；正式数据：`{PRODUCTION}`。
- 当前源码文件约 {source_count} 个，测试文件约 {test_count} 个。

## 第一次接管的固定阅读顺序

1. `AGENTS.md`：硬约束。
2. `PROJECT_GOVERNANCE.md`：数据、发布、删除和回滚规则。
3. `PROJECT_STATE.json`：当前可验证状态，不能把计划当完成。
4. `PROJECT_MAP.md`、`CHANGELOG.md`、`BACKUP_GUIDE.md`。
5. 本目录的 `ARCHITECTURE_OVERVIEW.md`、`DATABASE_DICTIONARY.md`、`SERVICE_CATALOG.md`。
6. 最近的 `reports/development_records` 与正式验收JSON。

## 开发版与正式版

```powershell
cd "{ROOT}"
.\.venv\Scripts\python.exe run_account_manager.py --environment test
```

正式目录版：`release\梦幻账号成长投资助手\梦幻账号成长投资助手.exe`。正式安装版只能在发布门通过后由桌面快捷方式验收。不要把开发数据库复制进安装目录；用户数据位于独立数据根目录。

## 建立环境和依赖

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
$env:PYTHONPATH=(Join-Path (Get-Location) 'src')
```

不得把API Key写入命令行、源码、日志或报告。密钥必须在软件设置页输入并由Windows账户加密。

## 测试

专项：`.\.venv\Scripts\python.exe -m unittest tests.test_v91_maintenance -v`

全量：`.\.venv\Scripts\python.exe -m unittest discover -s tests -v`

正式数据测试必须使用SQLite `mode=ro`、隔离副本或 `DataEnvironmentManager` 的test环境。禁止用正式事实做写入试验。

## 正式9库审计与备份

- 9库详见 `DATABASE_DICTIONARY.md`。
- 每库执行 `PRAGMA integrity_check`，同时核对账号7、快照94、稳定asset_id 50、投资8。
- 用现有 `DataEnvironmentManager.backup_environment` 或项目发布脚本创建备份；不要手工拼接删除/覆盖命令。
- 恢复必须进入隔离目录演练并取得用户确认，禁止原地覆盖正式库。

## 修改、删除与合并功能

修改前：查路由、服务、表、UI和测试，备份后在隔离环境补测试。删除或合并前必须证明入口、数据库、历史数据、依赖服务和降级方式均已处理，并取得用户明确确认。默认只隐藏入口，不物理删表、不删历史、不重置asset_id。

## 数据库迁移

只允许新增版本的显式迁移：旧版→新版、重复运行安全、未来版拒绝、迁移前后完整性检查。禁止只改版本号欺骗程序，禁止降级数据库。

## 构建、安装、冷启动与回滚

1. 运行全量回归。
2. `powershell -ExecutionPolicy Bypass -File .\build_windows_release.ps1`。
3. 使用Inno Setup编译 `installer\assistant_setup.iss`。
4. 静默安装到隔离目录，冷启动两次；再验证正式桌面入口。
5. 校验9库及业务数量不变，记录安装包SHA-256。
6. 回滚只使用已封存项目版本和9库备份；执行前必须经用户确认。

## 绝对禁止直接修改

账号当前事实、历史快照、asset_id、资产历史、投资记录、正式知识、公式审核状态、模型密钥。网页/OCR/聊天提取都先进入候选和确认门。

## 必须取得用户确认

事实更新、装备/宝宝替换、候选知识正式入库、公式审核、模型模板导入并保存、恢复正式数据库、删除/合并用户可见功能、发布覆盖现有正式安装。
""")

    write("ARCHITECTURE_OVERVIEW.md", r"""# 架构总览

## 分层

`Tkinter UI → QueryRouter/Planner → AIAdvisorContext → 结构化事实/知识/规则/价格/证据 → ModelRouter/Provider → 过滤后的顾问回答`。

账号事实、资产、投资、知识、分析、导入和运行时候选彼此分库。V9.1只在分析库增加经营数据审计和证据索引，不复制事实库。所有复杂分析先压缩为摘要；模型不是数据库扫描器。

## 在线、国内网络和完全断网

- 国内网络：允许调用用户配置的国内API；不要求海外代理。
- 完全断网：知识、账号、确定性规则、经营历史、备份和项目健康仍可用；实时搜索和在线模型明确降级。
- 不把“国内网络受限”误写成“所有AI离线可用”。

## 写入边界

事实写入只能通过确认式RealtimeUpdate/Repository事务；知识必须候选→审核；分析结果只写分析库；资产替换复用稳定asset_id/历史事件；V9.1诊断和环境检查不写正式库。
""")

    core_rows = []
    inv_by_name = {row["file"]: row for row in inventory}
    for filename, responsibility in CORE_MODULES.items():
        item = inv_by_name.get(filename, {"classes": [], "functions": []})
        core_rows.append((
            f"`src/mh_growth_assistant/{filename}`", responsibility,
            ", ".join(item["classes"][:5]) or "模块函数",
            ", ".join(item["functions"][:5]) or "类方法",
            "见同名test或全量回归", "中/高；先查写入边界与路由",
        ))
    write("SOURCE_CODE_MAP.md", "# 源码地图\n\n" + markdown_table(
        ["路径", "职责/输入输出", "主要类", "主要函数", "测试", "修改风险"], core_rows
    ) + "\n\n降级原则：UI失败不影响数据库；模型失败返回确定性建议；网络失败保留本地能力；任何降级不得绕过确认门。\n")

    service_rows = []
    for item in inventory:
        for class_name in item["classes"]:
            if re.search(r"(Service|Manager|Repository|Router|Engine|Orchestrator|Provider|Store|Center)$", class_name):
                write_scope = (
                    "分析库/审计" if item["file"] in {"analysis_repository.py", "v91_operations.py", "v91_evidence.py"}
                    else "按对应仓储；默认只读" if "repository" not in item["file"] else "对应独立数据库"
                )
                service_rows.append((class_name, f"`src/mh_growth_assistant/{item['file']}`", "公开方法见源码/AST索引", write_scope, "由app.py装配", "异常显式返回，不静默猜测"))
    write("SERVICE_CATALOG.md", "# 核心服务目录\n\n" + markdown_table(
        ["服务", "源码", "输入/输出", "写入范围", "页面/调用", "失败处理"], service_rows
    ) + "\n\n缓存：AdvisorChat与AI Memory按账号、五开、模型、回答模式和数据签名区分；事实确认后必须失效相关L1/L2/L3。\n")

    db_rows = []
    details = []
    target_versions = state.get("database_schemas", {}) | {"analysis": 29}
    for index, item in enumerate(dbs):
        key = list(target_versions)[index] if index < len(target_versions) else ""
        target = target_versions.get(key, item.get("runtime_schema", ""))
        db_rows.append((item["label"], item["filename"], item["purpose"], f"运行库{item.get('runtime_schema')} / 程序目标{target}", item.get("integrity")))
        details.append(
            f"## {item['label']}\n\n核心表：" + ", ".join(f"`{name}`" for name in item.get("tables", [])[:40])
            + "。\n\n迁移：只允许对应database.py中的显式版本迁移；回滚使用完整9库备份，禁止单库倒退。"
        )
    write("DATABASE_DICTIONARY.md", "# 正式9库数据字典\n\n" + markdown_table(
        ["数据库", "文件", "用途", "schema", "完整性"], db_rows
    ) + "\n\n## 保护规则\n\n账号快照、资产注册/历史、投资、实时更新审计和血缘为受保护追加历史；状态表只能经Service转换；禁止直接SQL修改。经营指标、证据和模型使用记录为分析库追加记录。\n\n" + "\n\n".join(details))

    write("ROUTING_MAP.md", """# 路由地图

| 问题 | 主路由 | 必要数据 | 模型/降级 |
|---|---|---|---|
| 普通知识/技能 | KNOWLEDGE_QUERY | 已审核知识、官方来源 | 简单模型；缺口时建议搜索 |
| 五开、最大短板、多账号比较 | TEAM_ANALYSIS | 当前账号摘要、109规则、投资摘要 | PRO；失败走AdvisorDecisionEngine |
| 金额投入 | INVESTMENT_ANALYSIS | 预算、修炼/装备/宝宝、价格、画像 | PRO，输出A/B/C |
| 今日活动 | ACTIVITY_RECOMMENDATION | 实时ActivityFactStore与来源 | Flash/本地规则 |
| 装备给谁 | EQUIPMENT_DECISION | 装备数字、角色兼容、当前装备、公式/价格 | 中/复杂模型；缺公式不精算 |
| 文档是否适配账号 | DOCUMENT_ADAPTATION_ANALYSIS + TEAM_ANALYSIS | 文档规则摘要、账号摘要 | PRO，禁止发全文 |
| 仓库资源 | ASSET_REFERENCE + INVESTMENT_ANALYSIS | 仓库资产、市场参考 | 按证据等级 |
| 聊天事实修改 | CHAT_FACT_UPDATE | 当前事实、字段映射 | 不先调模型；候选→确认 |

知识、账号分析、事实更新三种模式必须分离；真实性校验逐项删除无来源数字，不整篇误拦截。
""")

    write("MODEL_PROVIDER_GUIDE.md", """# 模型与服务商指南

复用 `AIProviderManager`、`ModelRouter`、`provider_credentials`、`model_profiles`、`ai_model_catalog` 和路由设置。服务商配置不是模型配置；同一服务商共享一份Windows加密API Key。

## 国内接管

设置→模型设置：选择服务商→输入Key→读取模型→选择API真实返回项→保存→测试连接→设主/备用。支持DeepSeek以及目录中已有的兼容服务商；不得硬编码只允许一个模型。

## 追踪

每次调用保存requested_provider/model与actual_provider/model、Token、耗时、缓存、成功/失败和脱敏错误。界面显示actual，不用请求名冒充实际名。

## 配置模板

V9.1模板只含服务商、Base URL、模型ID、能力、参数和路由，不含Key。导入先预览，再由用户逐服务商重新输入Key并确认保存。

## 降级

主模型超时/服务错误/空content时按现有failover尝试备用；全部不可用时返回本地确定性分析和明确原因，不暴露底层密钥或隐藏推理。
""")

    write("UI_PAGE_MAP.md", """# UI 页面地图

一级导航由 `app.py` 统一管理：主页/五开驾驶舱、AI助手、账号、攻略、网址、活动与设置类入口。完整聊天只在独立ChatWindow；首页仅显示摘要。

V8 UI：AI经营中心、长期记忆中心、复盘中心。V9 UI：决策中枢、长期战略、项目健康。V9.1在现有页面增量增加经营导入/历史、环境检查、诊断包、证据缺口和模型模板按钮，不创建第二套导航。

页面切换只切换已有Frame，不应调用模型、重读全库或重建聊天窗口。所有耗时导入、诊断、模型和AI请求必须走后台任务。
""")

    write("BUILD_GUIDE.md", rf"""# Windows构建指南

## 1. 开发环境

Windows 10 x64；Python 3.12 x64；Node用于报告/模板；Inno Setup用于安装包；WebView2 Runtime用于内置浏览器。

```powershell
cd "{ROOT}"
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e .
$env:PYTHONPATH=(Join-Path (Get-Location) 'src')
.\.venv\Scripts\python.exe run_account_manager.py --environment test
```

## 2. 测试

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_v91_maintenance -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 3. EXE

```powershell
powershell -ExecutionPolicy Bypass -File .\build_windows_release.ps1
```

脚本会用PyInstaller构建主程序和WebView2宿主、准备只读seed_data，并在唯一隔离数据根执行frozen schema smoke。确认 `release\梦幻账号成长投资助手` 中两个EXE均存在。

## 4. 安装包

用 Inno Setup Compiler 编译 `installer\assistant_setup.iss`，或调用已安装的 `ISCC.exe`。安装器必须保持AppId稳定、版本V9.1、WebView2检查和独立用户数据目录。

## 5. 静默安装与冷启动

```powershell
.\release\installer\梦幻账号成长投资助手_Setup_V9.1.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="install-v91.log"
```

从安装目录冷启动两次，再从桌面快捷方式冷启动两次；检查首页、AI、账号、经营、模型、诊断。最后核对用户数据根9库、7账号、94快照、50资产、8投资均未被覆盖。
""")

    write("TEST_GUIDE.md", r"""# 测试指南

测试分层：纯函数→仓储/schema→服务→UI结构→隔离真实流程→正式安装冷启动。新增功能必须先跑专项，再跑全量。

- `tests/test_v91_maintenance.py`：schema29、经营、证据、诊断、环境、模型模板。
- `tests/test_model_provider.py`、`test_ai_model_router.py`：供应商、模型、路由和故障切换。
- `tests/test_v8_intelligent_operations.py`、`test_v9_decision_hub.py`：经营大脑和决策中枢。
- `tests/test_ui_layout.py`：页面、按钮、滚动和主导航。
- `tests/test_data_environment.py`：production/test隔离、备份与恢复。

真实API、WebView2和安装版验收不能由mock结果替代。正式9库仅只读审计；写入测试使用TemporaryDirectory或隔离恢复副本。
""")

    write("RELEASE_GUIDE.md", """# 发布指南

发布门：代码完成→专项回归→全量回归→9库前审计→目录版构建→隔离冷启动→安装包构建→静默安装→安装目录/桌面冷启动→真实API/UI验收→9库后审计→SHA-256→项目封存→桌面报告。

版本必须同步：`PROJECT_STATE.json`、`CHANGELOG.md`、README、Inno Setup版本、安装包文件名和安装程序VersionInfo。禁止只改显示标题。

seed_data不能覆盖已有用户数据；密钥、Cookie、正式日志和正式个人数据库不得进入公开安装包或AI接管包。
""")

    write("MIGRATION_GUIDE.md", """# 数据库迁移指南

1. 在对应`*_database.py`提高常量版本。
2. 新安装用完整CREATE；旧安装用`if existing_version < N`显式ALTER/CREATE。
3. 先拒绝未来版本，再执行迁移；迁移事务完成后才更新meta版本。
4. 测试空库、上一版、跨多版、重复初始化、未来版拒绝和`integrity_check`。
5. 正式迁移前创建9库在线备份；在隔离副本先演练。

V9.1分析库目标schema29：扩展经营指标字段，增加经营事件和证据索引/事件。禁止降级、清空或仅修改meta版本。
""")

    write("TROUBLESHOOTING.md", """# 故障排查

| 症状 | 先查 | 安全降级 |
|---|---|---|
| 启动提示schema过新 | EXE版本与数据库meta | 使用匹配新程序；禁止降库 |
| 模型列表为空 | 服务商Base URL、Key状态、API返回 | 保留已有配置，不清空 |
| 空content | actual model、finish_reason、reasoning/content | 压缩重试→备用→本地确定性回答 |
| AI读不到账号 | current bundle/snapshot、结构化API、缓存签名 | 显示已有/缺失字段，不猜 |
| WebView2打不开 | Runtime、pythonnet、宿主日志 | 外部浏览器按钮；主程序不崩溃 |
| 导入卡住 | 后台线程、文件锁、行级错误 | 取消并保留预览；不写半批 |
| 诊断包失败 | 输出目录权限、脱敏门、取消状态 | 不生成不安全包 |
| 备份恢复失败 | manifest、9库、完整性 | 停在隔离目录，不覆盖正式库 |
""")

    write("SECURITY_BOUNDARIES.md", """# 安全边界

- 不在源码、日志、报告、诊断包、安装包、配置模板或AI接管包中存API Key明文。
- BASIC/STANDARD诊断包不含数据库；PRIVATE_LOCAL也禁止Key明文且仅本机保存。
- 公开AI接管包不含正式个人数据库、浏览器状态、Cookie、完整账号隐私。
- 网页、OCR、图片、聊天、模型输出都不能直接修改事实；必须候选→预览→用户确认。
- 不自动操作游戏、不自动交易、不自动出售、不绕过登录/验证码/平台风控。
- destructive操作前解析绝对目标并取得用户确认；备份恢复永不原地试验。
""")

    write("DATA_LINEAGE_GUIDE.md", """# 数据血缘指南

事实来源链：原始文件/USER_CHAT/图片候选→解析字段→当前事实比较→确认对象→新快照→account_current_states→account_history_events/data_lineage_records→asset_current_states/asset_history_events→缓存失效。

知识链：网页/文件/图片→整篇主文档候选→内部Chunk→冲突/去重→人工审核→正式知识。候选不能成为正式规则。

经营链：手工/CSV/XLSX/JSON/粘贴→行级校验→确认→five_open_operating_metrics追加版本→operating_metric_events；修改和作废不覆盖历史。

证据链：来源规则/公式/价格/经验→evidence_key+content_hash→状态/可信度→追加版本→evidence_record_events。证据索引不复制或覆盖来源库。
""")

    feature_rows = [
        (name, version, "ACTIVE", "见PROJECT_STATE和对应测试")
        for name, version in state.get("feature_modules", {}).items()
    ] + [
        ("v91_operations_management", "V9.1", "ACTIVE", "test_v91_maintenance"),
        ("v91_evidence_center", "V9.1", "ACTIVE", "test_v91_maintenance"),
        ("v91_maintenance_handover", "V9.1", "ACTIVE", "test_v91_maintenance"),
    ]
    write("FEATURE_CATALOG.md", "# 功能目录\n\n" + markdown_table(
        ["功能", "版本", "状态", "证据"], feature_rows
    ) + "\n\n功能状态只以自动化、真实流程、数据审计和正式安装证据共同确认；页面存在不等于功能完成。\n")

    manifest = {}
    for path in sorted(OUT.glob("*.md")):
        manifest[path.name] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(OUT), "documents": len(manifest)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    build()
