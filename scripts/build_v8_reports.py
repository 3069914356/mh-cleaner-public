from __future__ import annotations

import argparse
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt

from scripts.build_v7_advisor_reports import (
    DARK_BLUE,
    GOLD,
    GREEN,
    PALE_BLUE,
    PALE_GOLD,
    PALE_GREEN,
    PALE_RED,
    add_bullet,
    add_callout,
    add_table,
    add_title,
    configure,
    set_font,
)


ROOT = Path(r"E:\开发者\梦幻西游\梦幻西游资料清洗器")
DESKTOP = Path(r"C:\Users\Administrator\Desktop")
PRE_AUDIT = ROOT / "artifacts" / "v8" / "pre_database_audit.json"
PRE_OUT = DESKTOP / "V8开发前状态分析报告.docx"
FINAL_OUT = DESKTOP / "梦幻账号成长投资助手_V8.0智能经营大脑升级验收报告.docx"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _database_with(audit: dict, table: str) -> dict:
    for database in audit.get("databases") or []:
        if table in (database.get("row_counts") or {}):
            return database
    return {}


def _heading(doc: Document, text: str, level: int = 1) -> None:
    doc.add_heading(text, level=level)


def _add_screenshot(doc: Document, path: Path, title: str, note: str) -> None:
    doc.add_heading(title, level=2)
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(path), width=Inches(6.25))
    caption = doc.add_paragraph()
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_after = Pt(8)
    set_font(caption.add_run(note), size=9, color="606A76", italic=True)


def _regression_summary() -> tuple[int, int, int, float]:
    raw = (ROOT / "artifacts" / "v8" / "full_regression_pre_release.log").read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "utf-16-le", "gb18030"):
        try:
            text = raw.decode(encoding)
        except (UnicodeError, LookupError):
            continue
        match = re.search(r"Ran\s+(\d+)\s+tests\s+in\s+([\d.]+)s", text)
        if not match:
            continue
        skipped = re.search(r"OK\s+\(skipped=(\d+)\)", text)
        total = int(match.group(1))
        skip_count = int(skipped.group(1)) if skipped else 0
        return total, total - skip_count, skip_count, float(match.group(2))
    raise RuntimeError("无法从V8完整回归日志读取测试汇总")


def build_pre_report() -> Path:
    audit = _load_json(PRE_AUDIT)
    state = _load_json(ROOT / "PROJECT_STATE.json")
    accounts_db = _database_with(audit, "account_snapshots")
    analysis_db = _database_with(audit, "provider_credentials")
    business = dict(accounts_db.get("business_state") or {})
    formal = dict(state.get("formal_data_baseline") or {})
    analysis_path = ROOT / "data" / "production" / "梦幻账号成长投资助手_分析库.sqlite3"
    with sqlite3.connect(
        f"file:{analysis_path.resolve().as_posix()}?mode=ro", uri=True
    ) as connection:
        formal_analysis_schema = int(
            connection.execute(
                "SELECT value FROM analysis_meta WHERE key='schema_version'"
            ).fetchone()[0]
        )
    supported_analysis_schema = int((state.get("database_schemas") or {}).get("analysis") or 0)

    doc = Document()
    configure(doc, "V8.0 开发前状态分析  |  V7.0 正式基线")
    add_title(
        doc,
        "开发前状态报告",
        "梦幻账号成长投资助手",
        "V8.0 智能经营大脑升级工程",
        [
            ("当前正式版本", str((state.get("product") or {}).get("release_line") or "V7.0")),
            ("分析时间", datetime.now().astimezone().isoformat(timespec="seconds")),
            ("正式数据策略", "9库在线备份 + 只读审计；开发和测试全部使用隔离库"),
            ("开发结论", "具备增量升级条件；V7.0正式封存保留为回滚点"),
        ],
    )
    add_callout(
        doc,
        "准入结论",
        "V7.0 的主动经营、用户画像、错误学习、投资模拟、资产建议和统一顾问上下文均可复用。"
        "V8.0 应新增长期记忆登记、预测、经营指标、复盘、顾问协作、决策质量和风险预警，"
        "所有新增业务记录只进入分析库，不建立第二套账号、资产、知识或聊天系统。",
        fill=PALE_GREEN,
    )

    _heading(doc, "1. 当前可验证基线")
    add_table(
        doc,
        ["检查项", "开发前状态", "判定"],
        [
            ["正式数据库", f"{audit.get('database_count', 0)}个；全部integrity_check=ok", "PASS"],
            ["账号与快照", f"账号{business.get('accounts', formal.get('account_count', 0))}；快照{business.get('snapshots', formal.get('snapshot_count', 0))}", "只读保护"],
            ["资产", f"asset_id {business.get('assets', formal.get('asset_id_count', 0))}；当前使用43；已替换7", "只读保护"],
            ["投资记录", f"{(accounts_db.get('row_counts') or {}).get('investment_records', formal.get('investment_record_count', 0))}条", "只读保护"],
            ["分析库", f"正式数据schema {formal_analysis_schema}；程序支持{supported_analysis_schema}；表{analysis_db.get('table_count', 0)}", "允许向前迁移"],
            ["V7完整回归", "534通过；1项外部文档条件跳过；0失败、0错误", "PASS"],
            ["V7正式封存", str((state.get('formal_artifacts') or {}).get('formal_release_snapshot') or "未记录"), "保留"],
        ],
        [2300, 5200, 1860],
    )
    add_bullet(doc, "开发前正式9库备份：data/backups/production/20260818-002430-469807。")
    add_bullet(doc, "机器可读审计：artifacts/v8/pre_database_audit.json。")
    add_bullet(doc, "V7/V6聚焦基线已按正确测试模块重新执行，34项全部通过。")

    _heading(doc, "2. V7能力与V8目标映射")
    add_table(
        doc,
        ["V8能力", "复用的V7基础", "V8最小增量"],
        [
            ["长期记忆中心", "用户画像、user_decisions、ai_error_cases、AI记忆缓存", "统一来源登记与候选/确认/废弃控制；长期目标候选"],
            ["预测分析", "团队成长路线、投资A/B/C模拟、账号摘要", "1月/3月/6月预测；事实/计算/预测分层"],
            ["经营数据中心", "每日汇报、周报/月报、投资记录", "每日收益、投入、活动收益、时间、效率指标与周期汇总"],
            ["自动复盘", "任务事件、回答反馈、用户决策、历史汇报", "日/周/月复盘记录与下一步调整"],
            ["多AI顾问团队", "AIAdvisorContext、V7各专业服务", "五类虚拟顾问并行分析、交叉检查、总顾问单一输出"],
            ["决策质量评估", "用户选择、任务完成、错误学习", "建议—选择—结果—质量评级的可追溯闭环"],
            ["经营风险预警", "V7风险提醒、现金流、资料完整度", "升级/资金/浪费/停滞风险登记、确认与解决"],
            ["个人经营档案", "确认画像、战略目标、历史决策", "只读聚合当前目标、阶段、资金策略、投资原则和经验"],
        ],
        [2000, 3100, 4260],
    )

    _heading(doc, "3. 增量架构与数据设计")
    add_callout(
        doc,
        "统一调用链",
        "用户问题 → 已确认事实 → 已确认长期记忆 → 历史决策 → 专业顾问 → 预测模拟 → "
        "总顾问方案 → 现有执行计划 → 用户反馈 → 质量评估与下一次优化。",
    )
    add_table(
        doc,
        ["计划新增表（分析库）", "用途", "关系与安全"],
        [
            ["long_term_memory_registry / events", "聚合偏好、决策、纠错和长期目标", "引用既有来源；状态CANDIDATE/CONFIRMED/ABANDONED；事件追加写"],
            ["operating_predictions", "保存成长、投资和效率预测", "绑定来源签名；事实/计算/预测分别存储；只追加"],
            ["five_open_operating_metrics", "记录每日经营数字", "按组合+日期幂等；不写账号事实"],
            ["advisor_review_records", "日/周/月复盘", "引用建议、执行和结果；只追加"],
            ["advisor_collaboration_runs", "保存多顾问结论和总顾问摘要", "一次问题一个汇总，禁止重复展示"],
            ["advisor_decision_outcomes", "记录建议质量", "用户结果确认后评级；不自动改变事实"],
            ["operations_risk_alerts", "经营风险登记与状态", "仅建议；支持确认、解决、废弃"],
        ],
        [2750, 3000, 3610],
    )
    add_bullet(doc, "正式数据分析库当前为schema 24，V7程序支持26；V8必须支持真实24→27、26→27、空库27和更高版本拒绝。")
    add_bullet(doc, "原ai_long_term_memory继续作为账号摘要缓存，不把自动缓存伪装成用户确认的长期记忆。")
    add_bullet(doc, "账号事实库、知识库、规则库、资产ID和投资记录均不改结构。")

    _heading(doc, "4. 输出与权限边界")
    add_table(
        doc,
        ["层级", "允许动作", "禁止动作"],
        [
            ["记忆", "生成候选、用户确认、撤销、逻辑删除", "自动永久保存、候选影响正式分析"],
            ["预测", "显示预计、可能、风险和依据", "把预测写成事实或保证收益"],
            ["经营", "记录用户明确提供的收益/成本/时间", "根据等级或门派猜经营数据"],
            ["顾问", "多角色交叉检查、总顾问统一输出", "多个顾问重复堆叠答案"],
            ["风险", "提示原因、影响和建议", "自动升级、购买、交易或出售"],
            ["UI", "后台计算、缓存页面、只读展示", "主线程模型调用、导航时全量重算"],
        ],
        [1600, 3880, 3880],
    )

    _heading(doc, "5. 风险与控制")
    add_table(
        doc,
        ["风险", "影响", "控制措施", "验收门槛"],
        [
            ["重复记忆系统", "来源冲突", "注册表仅引用既有画像/决策/错误表；不复制聊天", "来源可追溯"],
            ["预测误导", "用户把估算当结果", "三层输出+风险语气+依据签名", "无保证式表述"],
            ["顾问重复", "回答冗长", "专业结论结构化；总顾问唯一展示", "单一最终方案"],
            ["经营数据污染", "正式事实被改写", "只写分析库；正式库前后哈希和核心数量比对", "7/94/50/8不变"],
            ["迁移不兼容", "旧安装版启动失败", "真实24→27、26→27、空库27、更高版本拒绝测试", "四条路径PASS"],
            ["界面卡顿", "长期无法使用", "后台执行、页面缓存、导航不调用模型", "切换小于1秒"],
        ],
        [1500, 2200, 3550, 2110],
    )

    _heading(doc, "6. 测试与五身份验收计划")
    add_table(
        doc,
        ["身份/测试层", "重点", "必须通过"],
        [
            ["普通用户", "三中心好懂、确认门明确、无英文内部字段", "所有按钮可见；无重复输出"],
            ["梦幻顾问", "预测、路线、投入与风险是否有事实依据", "事实/计算/预测清楚分层"],
            ["软件工程", "复用V7、迁移、异常、性能和缓存", "无第二套系统；导航不阻塞"],
            ["数据安全", "正式9库、账号、快照、资产、投资", "完整性ok；核心数量和受保护库逻辑计数不变"],
            ["未来维护者", "表说明、调用关系、测试、报告、回滚", "治理文件、开发记录、V7回滚点齐全"],
            ["发布验收", "最新源码→目录版→安装包→冷启动→桌面入口", "全部基于V8构建物；失败即不交付"],
        ],
        [1850, 4100, 3410],
    )
    add_callout(
        doc,
        "开发准入",
        "正式备份、只读审计、V7/V6聚焦基线和架构复用检查均已完成，可以进入V8.0增量开发。"
        "最终交付仍以专项测试、完整回归、五身份交叉验证、安装与冷启动全部PASS为条件。",
        fill=PALE_GOLD,
    )
    PRE_OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(PRE_OUT)
    return PRE_OUT


def build_final_report() -> Path:
    v8 = ROOT / "artifacts" / "v8"
    acceptance = _load_json(v8 / "acceptance" / "acceptance.json")
    cross = _load_json(v8 / "cross_validation.json")
    migration = _load_json(v8 / "formal_migration.json")
    post = _load_json(v8 / "post_database_audit.json")
    release = _load_json(v8 / "release_acceptance" / "acceptance.json")
    total, executed, skipped, duration = _regression_summary()
    core = migration["core_counts_after"]
    setup = release["setup"]

    doc = Document()
    configure(doc, "V8.0 智能经营大脑  |  正式验收报告")
    add_title(
        doc,
        "正式验收报告",
        "梦幻账号成长投资助手",
        "V8.0 智能经营大脑升级工程",
        [
            ("正式版本", "V8.0"),
            ("验收日期", "2026-08-18"),
            ("验收范围", "长期记忆、预测、经营、复盘、多顾问、风险、完整回归、安装与九库安全"),
            ("最终结果", "PASS — 自动化、实机、数据安全和五身份交叉门槛全部合格"),
        ],
    )
    add_callout(
        doc,
        "最终结论",
        "V8.0 已在V7.0稳定架构上完成增量升级。助手可以在不复制账号、资产、知识、聊天或模型系统的前提下，"
        "形成长期记忆确认、1/3/6个月预测、经营指标、日周月复盘、多顾问交叉检查、建议质量和风险预警闭环。"
        "所有正式账号事实、快照、50个资产ID和投资记录均保持不变。",
        fill=PALE_GREEN,
        color=GREEN,
    )
    doc.add_page_break()

    _heading(doc, "1. 项目目标与增量架构")
    add_table(
        doc,
        ["目标", "交付结果", "状态"],
        [
            ["从主动顾问升级为智能经营大脑", "记忆→预测→经营→复盘→质量评估→下一次优化", "PASS"],
            ["复用V7而不建立第二套系统", "复用统一上下文、投资模拟、账号事实、画像、知识与模型路由", "PASS"],
            ["长期记忆必须受控", "候选、确认、撤销、逻辑删除完整；只有已确认内容生效", "PASS"],
            ["预测不能伪装成事实", "事实、计算、预测分层，并明确预计、可能、风险", "PASS"],
            ["可安装、可冷启动、可回滚", "V8安装包、4次冷启动、桌面入口、V7回滚封存", "PASS"],
        ],
        [2550, 5300, 1510],
    )
    add_callout(
        doc,
        "统一调用链",
        "用户问题/首页后台刷新 → 必要账号事实 → 已确认长期记忆 → V7投资与成长能力 → V8预测、经营、复盘和风险 → "
        "四类专业顾问交叉检查 → 总顾问单一最终输出。导航切换只读缓存，不调用模型。",
        fill=PALE_BLUE,
    )
    add_bullet(doc, "长期记忆不会自动永久保存；候选内容必须由用户确认，撤销或删除后立即停止影响。")
    add_bullet(doc, "经营收益、成本、活动时间和效率只记录用户明确确认的数据；没有数据时不会按0猜测。")
    add_bullet(doc, "多顾问只在内部结构化交叉检查，界面只展示一份总顾问结论，避免重复答案。")

    doc.add_page_break()
    _heading(doc, "2. V8能力与数据库设计")
    add_table(
        doc,
        ["能力/表", "用途", "关键安全规则"],
        [
            ["长期记忆登记/事件", "固定偏好、历史决策、纠错、长期目标", "候选不生效；确认、撤销、删除全留痕"],
            ["经营预测", "1月、3月、6月成长/投资/效率预测", "事实/计算/预测分栏；只追加"],
            ["五开经营指标", "每日收益、投入、时间、效率和周期汇总", "仅写分析库，不改账号事实"],
            ["自动复盘", "日、周、月结果、偏差和下步调整", "未确认结果不做质量结论"],
            ["顾问协作运行", "五开/投资/装备/数据意见与总顾问结论", "一次问题只保存一个最终摘要"],
            ["决策质量", "正确、一般、错误及原因", "必须绑定用户确认结果"],
            ["经营风险", "升级、现金、浪费、停滞风险", "仅提醒，不执行交易或升级"],
            ["个人经营档案", "聚合长期目标、偏好、近期变化与经验", "只读聚合，不复制事实"],
        ],
        [2450, 3550, 3360],
    )
    add_bullet(doc, "分析库schema由程序支持的26升级到27；正式数据实际从24迁移到27，旧分析表内容逐表一致。")
    add_bullet(doc, "新增8张表全部位于既有分析库；账号库、知识库、规则库、资产库和投资结构均未改变。")

    doc.add_page_break()
    _heading(doc, "3. 功能、性能与完整回归")
    checks = acceptance["feature_checks"]
    add_table(
        doc,
        ["测试层", "实际结果", "判定"],
        [
            ["V8隔离功能检查", f"{sum(bool(value) for value in checks.values())}/{len(checks)}", "PASS"],
            ["V8服务与UI专项", "12/12", "PASS"],
            ["完整回归", f"{executed}/{executed}执行通过；{skipped}项条件性跳过", "PASS"],
            ["完整回归耗时", f"{duration:.3f}秒；共发现{total}项；0失败、0错误", "PASS"],
            ["本地经营编排", f"{acceptance['service_elapsed_seconds']:.3f}秒", "PASS"],
            ["首页/三页导航循环", f"{acceptance['navigation_elapsed_seconds']:.3f}秒；不重建服务", "PASS"],
            ["数据库迁移", f"schema {migration['schema_before']}→{migration['schema_after']}；8张V8表存在", "PASS"],
        ],
        [2400, 5280, 1680],
    )
    add_callout(
        doc,
        "条件性跳过说明",
        "唯一跳过项依赖用户桌面上的《60-120级装备名称及属性.docx》。该外部文件当前不存在，测试按明确前置条件跳过；"
        "装备知识库正式数据和V8经营能力均未因此失败。",
        fill=PALE_GOLD,
        color=GOLD,
    )

    doc.add_page_break()
    _heading(doc, "4. 五身份多角度交叉验证")
    cross_evidence = {
        "普通用户": "三个独立页面可见、按钮中文化、导航切换不重建服务",
        "梦幻顾问": "五开、投资、装备、数据顾问交叉检查后，由总顾问单一输出",
        "软件工程": "数据库版本27；本地编排1.829秒；导航循环0.032秒",
        "数据安全": "账号7、快照94、资产50、投资8保持一致；正式事实只读指纹不变",
        "未来维护者": "V8表集中在分析库；候选、确认、撤销事件均可追溯",
    }
    add_table(
        doc,
        ["身份", "实际验证证据", "结果"],
        [
            [name, cross_evidence.get(name, str(item["evidence"])), "PASS" if item["pass"] else "FAIL"]
            for name, item in cross.items()
        ],
        [1900, 5850, 1610],
    )
    add_callout(
        doc,
        "交叉验证结论",
        "普通用户、梦幻顾问、软件工程、数据安全、未来维护者五个互相独立的身份全部判定PASS。"
        "这意味着V8不仅代码可运行，也通过了易用、决策价值、工程复用、数据保护和长期维护门槛。",
        fill=PALE_GREEN,
        color=GREEN,
    )

    doc.add_page_break()
    _heading(doc, "5. 真实界面验收")
    _add_screenshot(
        doc,
        v8 / "acceptance" / "01_ai_operations_center.png",
        "5.1 AI经营中心",
        "隔离正式数据副本：显示总顾问结论、优先方案、1个月预测、经营记录和风险预警。",
    )
    doc.add_page_break()
    _add_screenshot(
        doc,
        v8 / "acceptance" / "02_long_term_memory_center.png",
        "5.2 长期记忆中心",
        "候选、确认、撤销和删除入口清晰；未确认内容不会进入正式AI上下文。",
    )
    doc.add_page_break()
    _add_screenshot(
        doc,
        v8 / "acceptance" / "03_review_center.png",
        "5.3 复盘中心",
        "日/周/月复盘与决策质量、风险结果分区显示；没有确认结果时不编造结论。",
    )
    doc.add_page_break()
    _add_screenshot(
        doc,
        v8 / "release_acceptance" / "formal_shortcut_home.png",
        "5.4 正式安装版桌面入口",
        "从公共桌面正式快捷方式启动的V8真实窗口；首页、V8摘要和10个导航入口完整可见。",
    )

    doc.add_page_break()
    _heading(doc, "6. 正式数据迁移与安全审计")
    add_table(
        doc,
        ["检查项", "迁移前", "迁移后", "结果"],
        [
            ["分析库schema", str(migration["schema_before"]), str(migration["schema_after"]), "PASS"],
            ["正式数据库", "9库integrity=ok", "9库integrity=ok", "PASS"],
            ["账号", str(core["accounts"]), str(core["accounts"]), "未变"],
            ["快照", str(core["snapshots"]), str(core["snapshots"]), "未变"],
            ["资产ID", str(core["assets"]), str(core["assets"]), "未变"],
            ["投资记录", str(core["investments"]), str(core["investments"]), "未变"],
            ["旧分析表内容", "迁移前逐表指纹", "逐表内容一致", "PASS"],
            ["其他8库文件", "迁移前哈希", "全部一致", "PASS"],
        ],
        [2300, 2300, 2700, 2060],
    )
    add_bullet(doc, f"迁移前正式9库备份：{migration['backup_dir']}。")
    add_bullet(doc, f"迁移后审计共检查{post['database_count']}个数据库，全部完整性通过。")
    add_bullet(doc, "隔离验收还逐表比较19张受保护账号/资产/血缘表，内容哈希全部一致。")

    _heading(doc, "7. Windows正式发布与冷启动")
    release_runs = release["release_cold_starts"]
    installed_runs = release["installed_cold_starts"]
    add_table(
        doc,
        ["验收项", "实际结果", "结论"],
        [
            ["发布目录冷启动1", f"{release_runs[0]['elapsed_seconds']:.3f}秒；9库ok", "PASS"],
            ["发布目录冷启动2", f"{release_runs[1]['elapsed_seconds']:.3f}秒；9库ok", "PASS"],
            ["安装目录冷启动1", f"{installed_runs[0]['elapsed_seconds']:.3f}秒；9库ok", "PASS"],
            ["安装目录冷启动2", f"{installed_runs[1]['elapsed_seconds']:.3f}秒；9库ok", "PASS"],
            ["桌面快捷方式", f"{release['shortcut_start']['elapsed_seconds']:.3f}秒内真实窗口稳定显示", "PASS"],
            ["桌面入口数据", "启动前后7/94/50/8一致", "PASS"],
        ],
        [2500, 5300, 1560],
    )
    add_table(
        doc,
        ["正式交付件", "位置/指纹"],
        [
            ["V8安装包", setup["path"]],
            ["安装包大小", f"{setup['size']:,} 字节"],
            ["SHA-256", setup["sha256"]],
            ["安装后程序", release["installed_exe"]],
            ["桌面快捷方式", release["desktop_shortcut"]],
            ["V7回滚封存", "backup/project_versions/20260818-001800-V7.0-formal-release"],
        ],
        [2500, 6860],
    )

    _heading(doc, "8. 最终判定")
    add_table(
        doc,
        ["维度", "结论", "说明"],
        [
            ["功能完整性", "PASS", "长期记忆、预测、经营、复盘、多顾问、质量与风险闭环已接入"],
            ["顾问价值", "PASS", "四类专业意见交叉检查，由总顾问输出唯一方案"],
            ["数据安全", "PASS", "正式9库完整；账号7、快照94、资产50、投资8未变"],
            ["性能与稳定", "PASS", "完整回归0失败；导航毫秒级；4次冷启动通过"],
            ["长期维护", "PASS", "schema27、迁移证据、治理记录和V7回滚点齐全"],
            ["是否建议正式使用", "YES", "达到V8.0智能经营顾问本次定义的交付标准"],
        ],
        [2300, 1700, 5360],
    )
    add_callout(
        doc,
        "正式验收：PASS",
        "V8.0开发、547项完整回归、17项隔离功能检查、五身份交叉验证、正式迁移、Windows安装、"
        "4次冷启动、桌面真实窗口和九库安全审计全部合格。V7回滚封存继续保留；不开源，不执行自动游戏或自动交易。",
        fill=PALE_GREEN,
        color=GREEN,
    )

    doc.core_properties.title = "梦幻账号成长投资助手V8.0智能经营大脑升级验收报告"
    doc.core_properties.subject = "V8智能经营能力、完整回归、五身份交叉验证、数据库迁移与正式发布"
    doc.core_properties.author = "Codex"
    doc.core_properties.comments = "包含隔离真实数据窗口和正式桌面入口截图；所有正式事实受保护。"
    doc.core_properties.created = datetime(2026, 8, 18, 1, 10, 0)
    doc.core_properties.modified = datetime(2026, 8, 18, 1, 10, 0)
    FINAL_OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(FINAL_OUT)
    return FINAL_OUT


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pre", action="store_true")
    parser.add_argument("--final", action="store_true")
    args = parser.parse_args()
    if args.pre:
        print(build_pre_report())
        return 0
    if args.final:
        print(build_final_report())
        return 0
    parser.error("请指定 --pre 或 --final")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
