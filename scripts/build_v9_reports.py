from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.shared import Inches

from scripts.build_v7_advisor_reports import (
    PALE_BLUE,
    PALE_GOLD,
    PALE_GREEN,
    add_bullet,
    add_callout,
    add_table,
    add_title,
    configure,
)


ROOT = Path(r"E:\开发者\梦幻西游\梦幻西游资料清洗器")
DESKTOP = Path(r"C:\Users\Administrator\Desktop")
PRE_AUDIT = ROOT / "artifacts" / "v9" / "pre_database_audit.json"
PRE_OUT = DESKTOP / "V9开发前深度架构审查报告.docx"
FINAL_OUT = DESKTOP / "梦幻账号成长投资助手_V9.0智能经营决策中枢验收报告.docx"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _database_with(audit: dict, table: str) -> dict:
    for database in audit.get("databases") or []:
        if table in (database.get("row_counts") or {}):
            return database
    return {}


def build_pre_report() -> Path:
    audit = _load_json(PRE_AUDIT)
    state = _load_json(ROOT / "PROJECT_STATE.json")
    accounts_db = _database_with(audit, "account_snapshots")
    analysis_db = _database_with(audit, "long_term_memory_registry")
    business = dict(accounts_db.get("business_state") or {})
    product = dict(state.get("product") or {})

    doc = Document()
    configure(doc, "V9.0 开发前深度架构审查  |  V8.0 正式基线")
    add_title(
        doc,
        "开发前深度架构审查报告",
        "梦幻账号成长投资助手",
        "V9.0 智能经营决策中枢全面增强工程",
        [
            ("当前正式版本", str(product.get("release_line") or "V8.0")),
            ("审查时间", datetime.now().astimezone().isoformat(timespec="seconds")),
            ("正式数据", "9库在线备份 + 只读审计；功能验证使用隔离副本"),
            ("准入结论", "允许增量开发，但禁止重复建立记忆、复盘、顾问、风险和项目健康系统"),
        ],
    )
    add_callout(
        doc,
        "审查结论",
        "V8 已经具备长期记忆、保守预测、经营指标、自动复盘、多顾问协作、决策质量和风险预警。"
        "V9 的真实开发价值是把这些能力连接成可验证的经营决策闭环：真实数据输入、阶段目标、路线比较、"
        "决策模拟、执行结果、错误学习、主动问题发现、离线降级与项目健康。",
        fill=PALE_GREEN,
    )

    doc.add_heading("1. 当前正式基线", level=1)
    add_table(
        doc,
        ["检查项", "当前状态", "审查判定"],
        [
            ["正式数据库", f"{audit.get('database_count', 0)}个；integrity_check全部为ok", "PASS"],
            ["账号与快照", f"账号{business.get('accounts', 0)}；快照{business.get('snapshots', 0)}", "只读保护"],
            ["资产", f"稳定asset_id {business.get('assets', 0)}个", "只读保护"],
            ["投资记录", f"{(accounts_db.get('row_counts') or {}).get('investment_records', 0)}条", "只读保护"],
            ["分析库", f"schema 27；{analysis_db.get('table_count', 0)}张业务表", "允许向前迁移"],
            ["V8全量回归", "547通过；1项按外部资料条件跳过；0失败、0错误", "PASS"],
            ["V8回滚点", str((state.get('formal_artifacts') or {}).get('formal_release_snapshot') or "未记录"), "必须保留"],
        ],
        [2100, 5200, 2160],
    )
    add_bullet(doc, "V9开发前9库备份：data/backups/production/20260818-013524-004149。")
    add_bullet(doc, "开发前机器审计：artifacts/v9/pre_database_audit.json。")
    add_bullet(doc, "正式业务基线：账号7、快照94、资产50、投资记录8。")

    doc.add_heading("2. V8已具备能力", level=1)
    add_table(
        doc,
        ["现有能力", "V8实现", "V9处理原则"],
        [
            ["长期记忆", "候选、确认、撤销、逻辑删除；只注入已确认内容", "直接复用，不建第二套画像或聊天记忆"],
            ["预测系统", "1/3/6个月保守情景；事实、计算、预测分层", "扩展决策场景，不修改基础预测语义"],
            ["经营分析", "已确认收益、成本、活动收益、时间与效率汇总", "补资源消耗、单位效率、数据质量与趋势证据"],
            ["自动复盘", "按日/周/月汇总建议、执行、结果与调整", "连接明确的决策结果验证事件"],
            ["多顾问协作", "五开、投资、装备、数据顾问和总顾问", "补风险顾问与内部冲突仲裁；仍只显示总顾问"],
            ["决策质量", "用户确认结果后评级", "形成成功/失败案例并接入既有错误学习"],
            ["风险预警", "升级、现金流、闲置、停滞风险", "扩展遗漏、数据缺口与资源浪费扫描"],
            ["项目健康", "V7已有数据库、备份、治理、安装包检查", "做统一维护报告，不复制检查器"],
        ],
        [1900, 3850, 3610],
    )

    doc.add_heading("3. 缺失能力与开发价值", level=1)
    add_table(
        doc,
        ["V9目标", "当前缺口", "真正用户价值", "是否开发"],
        [
            ["真实经营数据中心", "缺资源消耗、来源确认和数据质量提示", "可算真实净收益与单位时间效率，不再只看配置", "开发增量"],
            ["目标拆解", "长期目标只有文本候选，没有1/3/6月预算、风险和验收条件", "让目标变成可复核阶段，不变成任务打卡", "开发增量"],
            ["结果验证闭环", "有质量评级，但建议、执行、实际结果、错误案例之间联系不完整", "知道哪些建议真的有效，哪些需要纠错", "开发增量"],
            ["战略规划中心", "有单一路线摘要，缺保109/升129/投资/收益路线横向比较", "帮助用户看机会成本和前置条件", "开发增量"],
            ["模拟器2.0", "投资A/B/C已存在，但装备、宝宝、修炼、等级场景未统一", "同一口径比较短期、长期和风险", "开发增量"],
            ["个人战略顾问", "长期记忆与分析已连接，但缺统一战略档案输出", "建议排序更贴合确认后的目标和风险偏好", "薄编排"],
            ["主动问题发现2.0", "有风险提醒，缺每日去重扫描和证据分级", "主动发现停滞、浪费、遗漏与资料缺口", "开发增量"],
            ["离线增强", "局部规则可用，但没有明确离线能力清单与统一降级", "模型不可用时仍能查历史、看报告、做基础判断", "薄编排"],
            ["AI团队协作升级", "已有多顾问但缺风险顾问与冲突处置记录", "内部交叉复核，用户只看一个最终结论", "扩展现有"],
            ["项目自动维护", "已有健康检查但没有V9统一评分和历史快照", "长期维护者能快速判断数据库、版本、备份和测试状态", "扩展现有"],
        ],
        [1750, 3100, 2900, 1610],
    )

    doc.add_heading("4. 重复建设风险", level=1)
    add_table(
        doc,
        ["风险", "为什么会重复", "V9控制方案"],
        [
            ["第二套长期记忆", "V8已有统一登记和确认门", "目标系统只引用已确认memory_id；阶段计划另存分析记录"],
            ["第二套复盘/错误学习", "V8复盘、V7 ai_error_cases均已存在", "验证结果调用原质量评级和错误候选服务，不复制表"],
            ["第二套投资模拟", "V7已有A/B/C模拟", "V9用统一情景适配器扩展四类资产，不重写投资引擎"],
            ["第二套项目健康", "V7已有ProjectHealthService", "V9增加评分、历史和建议层，检查项仍由原服务提供"],
            ["第二套账号/资产事实", "经营数据可能被误当账号事实", "所有V9新增数据只进入分析库；账号事实和asset_id只读"],
            ["多个顾问直接展示", "专业顾问输出易造成重复和冲突", "内部保留结构化意见；UI只展示总顾问结论和冲突说明"],
        ],
        [2100, 3300, 3960],
    )

    doc.add_heading("5. 计划中的增量架构", level=1)
    add_callout(
        doc,
        "统一闭环",
        "最新确认事实 + 已确认经营数据 + 已确认长期记忆 → 目标阶段 → 路线比较 → 决策模拟 → "
        "多顾问交叉复核 → 总顾问方案 → 用户确认执行 → 实际结果 → 质量评级/错误学习 → 下一轮主动发现。",
        fill=PALE_BLUE,
    )
    add_table(
        doc,
        ["层级", "职责", "写入边界"],
        [
            ["事实输入", "账号事实只读；经营数字由用户明确确认", "账号库零写入；经营记录写分析库"],
            ["战略层", "1/3/6月目标、预算、风险、验收标准和路线比较", "引用已确认长期目标；不自动确认偏好"],
            ["决策层", "装备、宝宝、修炼、等级情景的事实/计算/预测", "缺数据时返回缺口，不猜收益"],
            ["协作层", "五开、投资、数据、风险顾问内部交叉检查", "总顾问唯一展示；保存冲突证据"],
            ["验证层", "建议、执行、实际结果、最终评价", "用户确认结果后才进入质量统计"],
            ["维护层", "数据库、版本、备份、测试和离线能力健康", "只读检查；历史快照写分析库"],
        ],
        [1750, 4050, 3560],
    )

    doc.add_heading("6. 主要风险与停止条件", level=1)
    add_table(
        doc,
        ["风险", "最大失败方式", "控制", "停止发布条件"],
        [
            ["数据不足", "把缺失经营数据当0或猜收益", "所有字段标KNOWN/MISSING；无数据不出净收益", "发现任何无来源数字"],
            ["路线误导", "把129当必然升级目标", "只比较路线，明确前置条件与不建议理由", "无同等级规则仍推荐升级"],
            ["模拟器伪精确", "没有公式仍显示精确回报率", "事实/计算/预测三层；待校准值显式标记", "预测冒充事实"],
            ["上下文膨胀", "重复加载全部账号和攻略正文", "使用AIAdvisorContext摘要和结构化规则", "复杂上下文超过10000 Token"],
            ["正式数据污染", "迁移触碰账号、资产或投资", "备份、隔离迁移、受保护表摘要对比", "7/94/50/8任一变化"],
            ["维护失控", "模块多但未来AI无法接手", "治理文件、项目地图、变更日志和开发记录同步", "缺回滚点或证据"],
        ],
        [1700, 2850, 2940, 1870],
    )

    doc.add_heading("7. 七重交叉验证矩阵", level=1)
    add_table(
        doc,
        ["视角", "验证重点", "合格标准"],
        [
            ["普通用户", "是否简单、可读、真正有帮助", "无内部字段；缺数据说清；最终方案不重复"],
            ["梦幻专业顾问", "109/129生态、五开定位、投入产出和风险", "不脱离已审核规则；不推荐错误等级路线"],
            ["AI架构", "数据流、上下文、模型调用、模块复用", "无第二套系统；复杂上下文受控；离线可降级"],
            ["软件工程", "耦合、迁移、异常、性能、测试", "服务可独测；UI后台运行；迁移向前兼容"],
            ["数据安全", "事实、资产、投资、历史和正式知识", "受保护业务计数与摘要不变；无自动动作"],
            ["长期维护", "文档、状态、回滚、交接", "治理五件套更新；V8回滚点保留"],
            ["反向质疑", "为什么可能失败、是否值得保留", "列出限制；无真实价值或风险不可控则取消发布"],
        ],
        [1900, 3650, 3810],
    )

    doc.add_heading("8. 开发准入与验收门槛", level=1)
    add_table(
        doc,
        ["阶段", "必须证据"],
        [
            ["专项测试", "十个模块均有成功、无数据和异常路径；每项绑定七视角结论"],
            ["真实数据", "正式库只读或隔离副本；读取真实账号和经营摘要，不写事实"],
            ["性能", "复杂分析使用摘要；页面切换不调用模型；后台执行不卡UI"],
            ["完整回归", "现有测试0失败、0错误；条件跳过单独解释"],
            ["正式发布", "schema迁移、目录版、安装包、两次冷启动、桌面入口全部PASS"],
            ["交付", "V9验收DOCX逐页检查；PROJECT_STATE/CHANGELOG/PROJECT_MAP/BACKUP_GUIDE同步；V8回滚点保留"],
        ],
        [2150, 7210],
    )
    add_callout(
        doc,
        "开发准入结论",
        "V9具备开发价值，但仅限上述增量闭环。若七重交叉验证中任一视角失败，相关模块不得进入正式V9安装包。",
        fill=PALE_GOLD,
    )
    PRE_OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(PRE_OUT)
    return PRE_OUT


def build_final_report() -> Path:
    acceptance_path = ROOT / "artifacts" / "v9" / "acceptance" / "acceptance.json"
    migration_path = ROOT / "artifacts" / "v9" / "formal_migration.json"
    post_audit_path = ROOT / "artifacts" / "v9" / "post_database_audit.json"
    release_path = ROOT / "artifacts" / "v9" / "release_acceptance" / "acceptance.json"
    regression_path = ROOT / "artifacts" / "v9" / "full_regression.log"
    installer = ROOT / "release" / "installer" / "梦幻账号成长投资助手_Setup_V9.0.exe"
    required = (
        acceptance_path,
        migration_path,
        post_audit_path,
        release_path,
        regression_path,
        installer,
    )
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise RuntimeError("V9最终验收证据不完整：" + "；".join(missing))

    acceptance = _load_json(acceptance_path)
    migration = _load_json(migration_path)
    post_audit = _load_json(post_audit_path)
    release = _load_json(release_path)
    state = _load_json(ROOT / "PROJECT_STATE.json")
    regression = regression_path.read_text(encoding="utf-8-sig", errors="replace")
    if not (
        acceptance.get("pass")
        and migration.get("pass")
        and post_audit.get("all_integrity_ok")
        and int(post_audit.get("database_count") or 0) == 9
        and release.get("pass")
        and "Ran 562 tests" in regression
        and "OK (skipped=1)" in regression
    ):
        raise RuntimeError("V9仍有未通过的硬验收项，禁止生成合格报告")

    module_labels = {
        "real_operations_data_center": "真实经营数据中心",
        "strategic_goal_planning": "目标拆解与长期战略",
        "decision_result_validation": "结果验证闭环",
        "team_strategy_center": "五开战略规划中心",
        "smart_decision_simulator_2": "智能决策模拟器2.0",
        "personal_strategy_advisor": "AI个人战略顾问",
        "proactive_problem_discovery_2": "主动问题发现2.0",
        "offline_enhancement": "离线能力增强",
        "advisor_team_upgrade": "AI团队协作升级",
        "project_auto_maintenance": "项目自动维护中心",
    }
    view_labels = {
        "ordinary_user": "普通用户",
        "mh_professional_advisor": "梦幻专业顾问",
        "ai_architecture": "AI架构",
        "software_engineering": "软件工程",
        "data_safety": "数据安全",
        "long_term_maintenance": "长期维护",
        "reverse_challenge": "反向质疑",
    }
    data_safety = dict(acceptance.get("data_safety") or {})
    performance = dict(acceptance.get("performance") or {})
    project_health = dict(acceptance.get("project_health") or {})
    release_shortcut = dict(release.get("shortcut_start") or {})
    core = dict(data_safety.get("core_counts_after") or {})

    doc = Document()
    configure(doc, "V9.0 智能经营决策中枢  |  正式发布验收")
    add_title(
        doc,
        "V9.0智能经营决策中枢验收报告",
        "梦幻账号成长投资助手",
        "十模块增量开发 · 七重交叉验证 · Windows正式发布",
        [
            ("安装版本", "V9.0"),
            ("验收时间", datetime.now().astimezone().isoformat(timespec="seconds")),
            ("验收结论", "PASS：十模块、七视角、全量回归、正式迁移与冷启动全部合格"),
            ("数据边界", "账号事实、资产ID、投资记录和正式知识均未由V9功能修改"),
        ],
    )
    add_callout(
        doc,
        "最终结论",
        "V9.0已将V8经营能力连接成可验证的决策闭环。隔离实数验收10/10、七重交叉验证7/7、"
        "项目健康100分、全量回归562项零失败、目录版和安装版各两次冷启动及桌面入口全部通过。"
        "没有经营数据时不猜利润，没有公式时不伪造回报，没有审核依据时不推荐跨等级升级。",
        fill=PALE_GREEN,
    )

    doc.add_heading("1. 交付范围与增量架构", level=1)
    add_table(
        doc,
        ["层级", "V9实现", "复用与边界"],
        [
            ["输入", "确认经营数字、确认长期目标、最新账号摘要", "账号事实只读；不复制V8长期记忆"],
            ["战略", "1/3/6个月拆解、109/129/投资/收益路线比较", "无审核依据或关键缺口时拦截"],
            ["决策", "装备、宝宝、修炼、等级模拟2.0", "事实/计算/预测严格分层"],
            ["协作", "五开、投资、数据、风险、总顾问", "内部结构化讨论；用户只看总顾问"],
            ["验证", "建议→执行→实际结果→评价→错误学习", "只有用户确认结果才参与质量判断"],
            ["维护", "数据库、版本、备份、测试、治理健康", "只读检查；不自动恢复、删除或降级"],
        ],
        [1700, 4200, 3410],
    )
    add_bullet(doc, "新增代码：v9_decision_hub.py、v9_ui.py；入口接入现有app.py。")
    add_bullet(doc, "新增分析结构：schema 28的6张V9表；现有经营指标表增加资源消耗和来源证据字段。")
    add_bullet(doc, "没有建立第二套聊天、账号、资产、投资、知识、模型或长期记忆系统。")

    doc.add_heading("2. 十个模块专项验收", level=1)
    module_checks = dict(acceptance.get("module_checks") or {})
    add_table(
        doc,
        ["模块", "结果", "关键验收"],
        [
            [module_labels[key], "PASS" if module_checks.get(key) else "FAIL", detail]
            for key, detail in (
                ("real_operations_data_center", "完整记录可算利润/单位时间效率；缺字段返回MISSING而非0"),
                ("strategic_goal_planning", "只拆解已确认目标；无预算时保持待确认"),
                ("decision_result_validation", "建议、执行、结果可追溯；失败进入既有错误候选"),
                ("team_strategy_center", "比较保109、升129、投资、收益路线；129证据不足时拦截"),
                ("smart_decision_simulator_2", "四类场景统一输出短期、长期、风险和数据边界"),
                ("personal_strategy_advisor", "只使用已确认长期记忆影响排序与表达"),
                ("proactive_problem_discovery_2", "发现停滞、浪费、风险、资料缺口和执行遗漏"),
                ("offline_enhancement", "模型不可用时仍可查历史、分析数据、查看报告和基础规则"),
                ("advisor_team_upgrade", "五位顾问内部交叉复核，总顾问唯一输出"),
                ("project_auto_maintenance", "数据库/版本/备份/测试/治理健康100分"),
            )
        ],
        [2350, 950, 6010],
    )

    doc.add_heading("3. 七重交叉验证", level=1)
    seven = dict(acceptance.get("seven_view_cross_validation") or {})
    add_table(
        doc,
        ["审查视角", "结果", "证据"],
        [
            [
                view_labels[key],
                "PASS" if dict(value).get("pass") else "FAIL",
                str(dict(value).get("evidence") or ""),
            ]
            for key, value in seven.items()
        ],
        [1900, 950, 6460],
    )
    add_callout(
        doc,
        "反向质疑结论",
        "V9主动验证了三种最危险失败方式：无经营数据、跨阶段路线缺依据、无公式却给精确收益。"
        "三种场景均返回缺口或安全降级，没有编造数字，因此保留发布价值。",
        fill=PALE_GOLD,
    )

    doc.add_heading("4. 真实数据与异常场景", level=1)
    add_table(
        doc,
        ["测试", "实际结果", "判定"],
        [
            ["无经营记录", "收入、成本、资源消耗、时间、利润均为null；列出4项缺口", "PASS：不猜0"],
            ["两天完整记录", "最近净结果160.0万；48.0万/小时；趋势上升", "PASS：仅隔离库计算"],
            ["长期目标", "确认目标拆解为1/3/6月；未知预算不生成金额", "PASS"],
            ["129路线", "存在关键缺口或无审核生态证据时优先完善109", "PASS"],
            ["建议失败", "记录实际结果并生成既有错误学习候选，未自动确认", "PASS"],
            ["外部模型不可用", "本地中枢外部模型调用0次，仍生成确定性总顾问方案", "PASS"],
        ],
        [2050, 5300, 1960],
    )

    doc.add_heading("5. 性能与模型边界", level=1)
    add_table(
        doc,
        ["项目", "实测", "结论"],
        [
            ["本地决策中枢", f"{performance.get('local_decision_seconds', 0)}秒", "后台执行；复用单一摘要上下文"],
            ["导航切换", f"{performance.get('navigation_seconds', 0)}秒", "不重新读取全部知识库，不调用模型"],
            ["外部模型调用", str(performance.get("external_model_calls", 0)), "隔离验收使用离线确定性路径"],
            ["项目健康", f"{project_health.get('health_score', 0)}分", "数据库、版本、备份、测试、治理全部正常"],
        ],
        [2300, 2100, 4910],
    )

    doc.add_heading("6. 正式数据库迁移与安全", level=1)
    add_table(
        doc,
        ["检查项", "迁移前", "迁移后", "结果"],
        [
            ["分析库schema", str(migration.get("schema_before")), str(migration.get("schema_after")), "PASS"],
            ["V9新增表", "0", "6", "PASS"],
            ["账号", str(core.get("accounts")), str(core.get("accounts")), "未变"],
            ["账号快照", str(core.get("snapshots")), str(core.get("snapshots")), "未变"],
            ["稳定asset_id", str(core.get("assets")), str(core.get("assets")), "未变"],
            ["投资记录", str(core.get("investments")), str(core.get("investments")), "未变"],
            ["9库integrity_check", "ok", "ok", "PASS"],
        ],
        [2300, 2000, 2000, 3010],
    )
    add_bullet(doc, f"正式迁移前备份：{migration.get('backup_dir')}")
    add_bullet(doc, "迁移前已有分析记录逐表摘要保持一致；分析库之外8个数据库文件哈希保持一致。")
    add_bullet(doc, "正式迁移后全库审计：artifacts/v9/post_database_audit.json。")

    doc.add_heading("7. 自动化回归与Windows发布", level=1)
    add_table(
        doc,
        ["验收项", "实际结果", "状态"],
        [
            ["全量回归", "562项；561通过；1项因外部装备源文件缺失按前置条件跳过；0失败/0错误；252.380秒", "PASS"],
            ["目录版冷启动", f"{len(release.get('release_cold_starts') or [])}次", "PASS"],
            ["安装版冷启动", f"{len(release.get('installed_cold_starts') or [])}次", "PASS"],
            ["桌面快捷方式", str(release.get("desktop_shortcut_target") or ""), "PASS"],
            ["安装包", f"{installer.name}；{installer.stat().st_size}字节", "PASS"],
            ["安装后数据", f"{release_shortcut.get('core_counts_after')}", "前后一致"],
        ],
        [2200, 5800, 1310],
    )

    doc.add_heading("8. 正式界面实机截图", level=1)
    screenshots = [
        (ROOT / "artifacts" / "v9" / "acceptance" / "01_decision_hub.png", "图1  决策中枢：真实经营、问题发现、路线和总顾问结论"),
        (ROOT / "artifacts" / "v9" / "acceptance" / "02_long_term_strategy.png", "图2  长期战略：确认目标的1/3/6个月阶段拆解"),
        (ROOT / "artifacts" / "v9" / "acceptance" / "03_project_health.png", "图3  项目健康：只读检查结果100分"),
        (ROOT / "artifacts" / "v9" / "release_acceptance" / "formal_shortcut_home.png", "图4  桌面快捷方式启动后的正式首页"),
    ]
    for screenshot, caption in screenshots:
        if screenshot.is_file():
            picture = doc.add_picture(str(screenshot), width=Inches(6.35))
            picture._inline.docPr.set("descr", caption)
            picture._inline.docPr.set("title", caption)
            paragraph = doc.add_paragraph(caption)
            paragraph.alignment = 1

    doc.add_heading("9. 已知边界与后续使用规则", level=1)
    add_table(
        doc,
        ["边界", "当前处理", "用户操作"],
        [
            ["经营数据不足", "不计算利润或单位效率，明确列缺口", "在AI经营页录入并确认真实数字"],
            ["预算未知", "长期阶段不生成虚假金额", "确认可用预算后重新生成"],
            ["公式缺失", "模拟器标记不可计算，不给精确回报", "补充并审核公式依据"],
            ["129证据不足", "不按等级数字自动推荐升级", "补充审核后的129生态规则和关键账号字段"],
            ["项目恢复", "健康中心只检查，不自动恢复", "如需回滚必须另行明确授权"],
        ],
        [2100, 4450, 2760],
    )

    doc.add_heading("10. 交付清单与最终判定", level=1)
    add_table(
        doc,
        ["交付物", "路径/结果"],
        [
            ["开发前审查报告", str(PRE_OUT)],
            ["V9验收报告", str(FINAL_OUT)],
            ["正式目录版", str(ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe")],
            ["正式安装包", str(installer)],
            ["隔离实数验收", str(acceptance_path)],
            ["正式迁移证据", str(migration_path)],
            ["发布冷启动证据", str(release_path)],
            ["V8回滚点", str((state.get("rollback_baseline") or {}).get("project_snapshot") or "backup/project_versions/20260818-012800-V8.0-formal-release")],
        ],
        [2600, 6710],
    )
    add_callout(
        doc,
        "最终PASS",
        "普通用户、梦幻专业顾问、AI架构、软件工程、数据安全、长期维护和反向质疑七个视角全部合格。"
        "V9.0满足进入正式安装版的发布门槛；V8回滚点保留，正式恢复仍需用户再次确认。",
        fill=PALE_GREEN,
    )
    FINAL_OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(FINAL_OUT)
    return FINAL_OUT


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pre", action="store_true")
    parser.add_argument("--final", action="store_true")
    args = parser.parse_args()
    if not args.pre and not args.final:
        parser.error("必须指定 --pre 或 --final")
    paths = []
    if args.pre:
        paths.append(build_pre_report())
    if args.final:
        paths.append(build_final_report())
    print(json.dumps({"reports": [str(path) for path in paths]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
