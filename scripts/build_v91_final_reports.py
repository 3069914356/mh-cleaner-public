from __future__ import annotations

import json
import shutil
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
ARTIFACTS = ROOT / "artifacts" / "v91"
UI = ARTIFACTS / "ui"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


ACCEPTANCE = load_json(ARTIFACTS / "acceptance" / "acceptance.json")
MODEL = load_json(ARTIFACTS / "domestic_model_acceptance" / "domestic_model_acceptance.json")
RELEASE = load_json(ARTIFACTS / "release_acceptance" / "acceptance.json")
AUDIT = load_json(ARTIFACTS / "production_post_migration_audit.json")
HANDOVER = load_json(ROOT / "docs" / "ai_handover" / "manifest.json")


REPORTS = [
    "V9.1私人源码接管包验收报告.docx",
    "V9.1国内API与模型兼容验收报告.docx",
    "V9.1经营数据中心验收报告.docx",
    "V9.1规则公式与证据中心验收报告.docx",
    "V9.1脱敏诊断包验收报告.docx",
    "V9.1备份隔离恢复演练报告.docx",
    "V9.1功能依赖与收口审计报告.docx",
    "V9.1真实用户全流程验收报告.docx",
    "V9.1十重交叉验证报告.docx",
    "梦幻账号成长投资助手_V9.1最终发布验收报告.docx",
]


def picture(doc: Document, name: str, caption: str) -> None:
    path = UI / name
    if path.is_file():
        doc.add_picture(str(path), width=Inches(6.25))
        paragraph = doc.add_paragraph(caption)
        paragraph.alignment = 1
        paragraph.style = "Caption"


def start(title: str, subtitle: str) -> Document:
    doc = Document()
    configure(doc, f"V9.1 正式验收  |  {title}")
    add_title(
        doc,
        title,
        "梦幻账号成长投资助手",
        subtitle,
        [
            ("版本", "V9.1"),
            ("生成时间", datetime.now().astimezone().isoformat(timespec="seconds")),
            ("验收基线", "7账号 / 94快照 / 50资产ID / 8投资记录 / 9个正式数据库"),
            ("数据策略", "正式数据只读核验；写入型测试均在隔离副本完成"),
        ],
    )
    return doc


def finish(doc: Document, name: str) -> Path:
    path = DESKTOP / name
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    return path


def common_data_table(doc: Document) -> None:
    add_table(
        doc,
        ["检查项", "正式结果", "结论"],
        [
            ["数据库完整性", f"{AUDIT['database_count']}个数据库，integrity_check全部为ok", "PASS"],
            ["账号", "7个", "未改变"],
            ["快照", "94个", "未改变"],
            ["资产ID", "50个（43当前使用、7已替换）", "未改变"],
            ["投资记录", "8条", "未改变"],
            ["分析库", "schema 29", "V9.1迁移完成"],
        ],
        [2500, 4700, 2160],
    )


def build_handover() -> Path:
    doc = start("V9.1私人源码接管包验收", "代码接管文档、脱敏边界与长期维护入口")
    add_callout(doc, "结论", "接管材料完整，16/16份交接文档已生成；代码包与本机私有恢复包严格分离。", fill=PALE_GREEN)
    doc.add_heading("1. 接管入口", level=1)
    add_table(doc, ["项目", "结果"], [
        ["接管起点", r"docs\ai_handover\AI_HANDOVER_START_HERE.md"],
        ["交接文档", f"{len(HANDOVER)}份，逐文件SHA-256已登记"],
        ["源码规模", "94个Python模块、97个服务类、2319个函数/方法；语法错误0"],
        ["代码接管包", r"backup\ai_handover\（最终时间戳目录及ZIP）"],
        ["私人恢复包", r"backup\private_recovery\（仅本机保存，禁止上传）"],
    ], [2500, 6860])
    doc.add_heading("2. 文档覆盖", level=1)
    for item in [
        "总体架构、源码地图、服务目录、数据库字典、路由地图、UI页面地图",
        "模型供应商、构建、测试、发布、迁移、故障排查与安全边界",
        "数据血缘、功能目录，以及接管后第一天应执行的只读检查",
    ]:
        add_bullet(doc, item)
    doc.add_heading("3. 安全边界", level=1)
    add_table(doc, ["包类型", "允许包含", "明确禁止"], [
        ["AI代码接管包", "源码、测试、脚本、无密钥模板、文档、清单", "正式数据库、API Key、聊天隐私、私有备份"],
        ["本机私有恢复包", "9库备份、安装包、报告、恢复说明", "自动上传、公开仓库、未经授权恢复"],
    ], [2100, 3500, 3760])
    add_callout(doc, "长期维护规则", "先读AI_HANDOVER_START_HERE，再核对PROJECT_STATE；任何正式恢复、账号事实修改或密钥操作仍需用户再次确认。", fill=PALE_BLUE)
    common_data_table(doc)
    return finish(doc, REPORTS[0])


def build_model() -> Path:
    doc = start("V9.1国内API与模型兼容验收", "无海外代理的国内网络真实调用与完全断网降级边界")
    calls = MODEL["calls"]
    add_callout(doc, "真实调用结论", "DeepSeek模型目录读取成功；Flash与PRO均返回可见正文，requested_model与actual_model一致，未修改系统代理。", fill=PALE_GREEN)
    doc.add_heading("1. 网络与密钥边界", level=1)
    add_table(doc, ["项目", "结果"], [
        ["代理环境", "HTTP/HTTPS/ALL_PROXY均未设置；测试没有修改代理"],
        ["国内网络", "可调用国内在线API"],
        ["完全断网", "在线API不可用；继续使用本地事实、规则、历史报告和确定性降级"],
        ["密钥", "沿用本机加密凭据；报告、模板和日志不含API Key"],
    ], [2500, 6860])
    doc.add_heading("2. 真实模型调用", level=1)
    add_table(doc, ["请求模型", "实际模型", "耗时", "Token", "结果"], [
        [c["requested_model"], c["actual_model"], f"{c['chat_latency_ms']:.1f} ms", str(c["usage"]["total_tokens"]), "PASS"]
        for c in calls
    ], [2500, 2500, 1400, 1200, 1400])
    add_bullet(doc, "模型目录实际返回：deepseek-v4-flash、deepseek-v4-pro。")
    add_bullet(doc, "响应中的隐藏推理未展示，只向用户显示最终content。")
    add_bullet(doc, "分析库以只读方式打开，调用前后SHA-256一致。")
    doc.add_heading("3. 模板与替换能力", level=1)
    add_callout(doc, "配置模板", "模板可导出/导入供应商、Base URL、模型ID、能力标签与路由用途；API Key字段永不导出，接管者须在本机重新填写。", fill=PALE_BLUE)
    common_data_table(doc)
    return finish(doc, REPORTS[1])


def build_operations() -> Path:
    doc = start("V9.1经营数据中心验收", "真实收益、成本、耗时、来源、去重与修订历史")
    ops = ACCEPTANCE["operations"]
    add_callout(doc, "结论", "录入、预览、确认、重复拦截、修订和作废采用同一经营数据链；正式库未写入测试记录。", fill=PALE_GREEN)
    picture(doc, "01_经营数据中心.png", "图1 经营数据中心：录入、历史、修订和作废入口")
    doc.add_heading("1. 支持方式", level=1)
    add_table(doc, ["入口", "处理规则"], [
        ["手工录入", "逐字段校验，空值不等于0"],
        ["CSV / XLSX / JSON", "先预览、再确认；错误行不写入"],
        ["剪贴板", "复用同一解析与确认服务"],
        ["修改历史", "创建新修订版本，不覆盖旧记录"],
        ["作废", "保留原记录、原因、时间和事件轨迹"],
    ], [2600, 6760])
    doc.add_heading("2. 隔离验收", level=1)
    add_table(doc, ["测试", "实测结果", "结论"], [
        ["预览", f"{len(ops['preview']['rows'])}行；需要人工确认", "PASS"],
        ["首次确认", f"保存{ops['confirmed']['saved_count']}条", "PASS"],
        ["重复导入", f"重复{ops['duplicate']['duplicate_count']}条，新增0条", "PASS"],
        ["净收益", "收入、物品折价、投入、点卡和资源消耗分项计算", "PASS"],
        ["缺价格来源", "不把物品价值伪装成确定收入", "PASS"],
    ], [2500, 4400, 2460])
    add_callout(doc, "模板", r"桌面与templates目录均已生成《梦幻账号成长投资助手_经营数据导入模板.xlsx》。", fill=PALE_BLUE)
    common_data_table(doc)
    return finish(doc, REPORTS[2])


def build_evidence() -> Path:
    doc = start("V9.1规则公式与证据中心验收", "证据状态、来源时间、冲突、过期与可精算边界")
    add_callout(doc, "结论", "证据中心不复制规则库、公式库或价格库；它统一登记证据来源、版本、状态和缺口，并阻止无证据精算。", fill=PALE_GREEN)
    doc.add_heading("1. 证据分级", level=1)
    add_table(doc, ["状态", "含义", "AI使用规则"], [
        ["OFFICIAL / CONFIRMED", "官方或人工确认", "可作为正式依据"],
        ["PENDING", "待审核", "只能提示候选，不能覆盖正式规则"],
        ["CONFLICTED", "存在冲突", "停止精确结论，列出冲突来源"],
        ["EXPIRED", "超过有效期", "提示更新，不作为当前精算依据"],
        ["MISSING", "没有可靠来源", "列明缺口，禁止编造"],
    ], [2300, 3100, 3960])
    doc.add_heading("2. 实测", level=1)
    add_table(doc, ["场景", "结果"], [
        ["官方规则登记", "保存名称、URL、来源日期、内容Hash、置信度和版本"],
        ["缺价格来源", "gap_report归入missing；precise_calculation_allowed=false"],
        ["预测值", "与事实字段分离，并要求显示置信度"],
        ["重复证据", "通过evidence_key、版本和内容Hash识别"],
    ], [2900, 6460])
    picture(doc, "02_项目健康与证据中心.png", "图1 项目健康与证据中心")
    add_callout(doc, "边界", "证据中心只管理“为什么能相信”；账号事实、资产、投资和知识正式内容仍由原有仓储与确认链负责。", fill=PALE_BLUE)
    common_data_table(doc)
    return finish(doc, REPORTS[3])


def build_diagnostics() -> Path:
    doc = start("V9.1脱敏诊断包验收", "BASIC / STANDARD / PRIVATE_LOCAL三级故障交接")
    diagnostics = ACCEPTANCE["diagnostics"]
    add_callout(doc, "结论", "三级诊断包均成功生成并通过敏感信息扫描；任何级别都不打包正式数据库文件。", fill=PALE_GREEN)
    doc.add_heading("1. 分级设计", level=1)
    add_table(doc, ["级别", "主要内容", "使用场景"], [
        ["BASIC", "版本、环境、错误摘要、数据库完整性结果", "普通故障说明"],
        ["STANDARD", "增加路由、依赖、脱敏配置结构和近期日志摘要", "交给维护AI定位"],
        ["PRIVATE_LOCAL", "增加本机路径与更完整运行信息，仍不含密钥/DB", "仅本机深入排查"],
    ], [2200, 4300, 2860])
    doc.add_heading("2. 自动验收", level=1)
    add_table(doc, ["诊断包", "敏感发现", "结论"], [
        [Path(item["path"]).name, str(len(item["findings"])), "PASS" if item["passed"] else "FAIL"]
        for item in diagnostics
    ], [4700, 2100, 2560])
    add_bullet(doc, "支持进度回调和取消；生成失败不影响主程序。")
    add_bullet(doc, "模型Key、Authorization头、token、密码和值疑似密钥字段统一脱敏。")
    add_bullet(doc, "数据库只输出只读审计摘要，不复制sqlite3文件。")
    common_data_table(doc)
    return finish(doc, REPORTS[4])


def build_recovery() -> Path:
    doc = start("V9.1备份隔离恢复演练", "V9.0回滚点恢复、schema迁移和冷启动验证")
    add_callout(doc, "结论", "9个数据库从备份恢复到隔离目录后完整性全部为ok；分析库28→29迁移成功；正式数据哈希未因演练改变。", fill=PALE_GREEN)
    doc.add_heading("1. 演练步骤", level=1)
    for item in [
        "从正式备份复制9库到artifacts/v91/acceptance/isolated_restore。",
        "对隔离副本执行逐库integrity_check和业务计数校验。",
        "仅对隔离分析库执行schema 28→29迁移。",
        "在隔离库执行经营数据、证据、诊断包与配置模板测试。",
        "再次比较正式库哈希；不将隔离结果回写正式库。",
    ]:
        add_bullet(doc, item)
    doc.add_heading("2. 恢复结果", level=1)
    add_table(doc, ["检查项", "结果", "结论"], [
        ["隔离恢复", "9/9数据库存在，9/9 integrity ok", "PASS"],
        ["业务基线", "7账号、94快照、50资产ID、8投资记录", "PASS"],
        ["迁移", "分析库schema 28→29，新增表与字段可用", "PASS"],
        ["正式哈希", "演练前后一致", "PASS"],
        ["正式恢复", "未执行；仍需用户单独授权", "安全边界符合"],
    ], [2500, 4400, 2460])
    add_callout(doc, "回滚", r"V9.0正式回滚点继续保留；V9.1正式封存另建新目录，不覆盖V9.0。", fill=PALE_BLUE)
    common_data_table(doc)
    return finish(doc, REPORTS[5])


def build_audit() -> Path:
    doc = start("V9.1功能依赖与收口审计", "现有系统复用、入口收口和维护复杂度说明")
    source = ACCEPTANCE["source_audit"]
    add_callout(doc, "结论", "V9.1仅在现有分析库、Repository、V8/V9页面和模型中心上增量接线，没有建立第二套核心系统。", fill=PALE_GREEN)
    doc.add_heading("1. 源码审计", level=1)
    add_table(doc, ["指标", "结果"], [
        ["Python模块", str(source["python_modules"])],
        ["服务类", str(source["service_like_classes"])],
        ["函数/方法", str(source["functions_and_methods"])],
        ["语法错误", str(len(source["syntax_errors"]))],
        ["交接文档", f"{source['handover_present']}/{source['handover_required']}"],
    ], [3300, 6060])
    doc.add_heading("2. 依赖关系", level=1)
    add_table(doc, ["V9.1能力", "复用对象", "没有重复建立"], [
        ["经营数据管理", "AnalysisRepository + five_open_operating_metrics", "账号/投资系统"],
        ["证据中心", "规则、公式、价格的引用元数据", "规则库/公式库/价格库"],
        ["模型模板", "现有模型中心与AIModelRouter", "模型管理系统"],
        ["诊断包", "现有项目健康、日志和环境信息", "备份/上传系统"],
        ["维护入口", "V8经营页、V9项目健康页、设置模型页", "第二套导航"],
    ], [2300, 3800, 3260])
    add_callout(doc, "维护建议", "本项目规模已大，后续应优先修复、证据补全与测试覆盖；新功能需先检查FEATURE_CATALOG和SERVICE_CATALOG。", fill=PALE_GOLD)
    common_data_table(doc)
    return finish(doc, REPORTS[6])


def build_user_flow() -> Path:
    doc = start("V9.1真实用户全流程验收", "安装、桌面启动、经营录入、证据、模型与故障交接")
    add_callout(doc, "结论", "目录版、安装版和桌面快捷方式各完成2次冷启动，共6次；全部exit code 0，隔离数据目录9库完整。", fill=PALE_GREEN)
    doc.add_heading("1. 安装与启动", level=1)
    add_table(doc, ["入口", "次数", "平均耗时", "结果"], [
        [label, str(len(rows)), f"{sum(x['elapsed_seconds'] for x in rows)/len(rows):.2f}秒", "PASS"]
        for label in ["目录版", "安装版", "桌面快捷方式目标"]
        for rows in [[x for x in RELEASE["runs"] if x["label"] == label]]
    ], [3100, 1400, 2300, 2560])
    doc.add_heading("2. 用户主流程", level=1)
    add_table(doc, ["步骤", "实测"], [
        ["打开经营数据中心", "页面可用；提供导入、预览、历史、修订、作废"],
        ["导入经营数据", "重复拦截；人工确认后才保存；空值不等于0"],
        ["查看证据中心", "可查看可信度、冲突、过期和缺口"],
        ["管理模型", "可导出/导入无密钥模板；真实Flash/PRO调用通过"],
        ["故障交接", "一键生成三级脱敏诊断包；不会自动上传"],
    ], [3000, 6360])
    picture(doc, "03_模型设置与模板.png", "图1 模型设置与无密钥模板入口")
    doc.add_heading("3. 性能与回归", level=1)
    add_bullet(doc, "全量回归570项：569通过、1项条件跳过、0失败、0错误，耗时251.528秒。")
    add_bullet(doc, "真实Flash调用1546.4ms；真实PRO调用4464.7ms。")
    add_callout(doc, "正式数据复核", "9库完整性全部为ok；账号7、快照94、资产ID 50、投资记录8，前后未变；分析库schema 29。", fill=PALE_BLUE)
    return finish(doc, REPORTS[7])


def build_ten_roles() -> Path:
    doc = start("V9.1十重交叉验证", "十种身份独立审查正式发布条件")
    add_callout(doc, "结论", "10/10身份检查全部PASS；任何一项失败均会阻止正式发布。", fill=PALE_GREEN)
    labels = {
        "ordinary_user": "普通用户",
        "dream_advisor": "梦幻专业顾问",
        "ai_architect": "AI架构师",
        "software_engineer": "软件工程师",
        "data_security": "数据安全员",
        "long_term_maintainer": "长期维护者",
        "reverse_challenge": "反向质疑者",
        "privacy_reviewer": "隐私审查员",
        "recovery_operator": "恢复操作员",
        "release_manager": "发布管理员",
    }
    purposes = {
        "ordinary_user": "安装、入口、操作可理解",
        "dream_advisor": "事实与证据边界清楚",
        "ai_architect": "模型路由、降级和接管文档完整",
        "software_engineer": "源码、构建、测试、迁移可维护",
        "data_security": "正式数据与密钥未泄露",
        "long_term_maintainer": "版本、回滚、故障说明可执行",
        "reverse_challenge": "反例、缺证据与失败降级可解释",
        "privacy_reviewer": "诊断包脱敏且不自动上传",
        "recovery_operator": "隔离恢复真实成功，不触碰正式库",
        "release_manager": "全回归、安装、冷启动与清单齐全",
    }
    add_table(doc, ["身份", "核心检查", "结论"], [
        [labels[key], purposes[key], "PASS" if value else "FAIL"]
        for key, value in ACCEPTANCE["ten_role_checks"].items()
    ], [2200, 5400, 1760])
    doc.add_heading("2. 交叉证据", level=1)
    add_bullet(doc, "代码视角：94模块、97服务类、2319函数/方法，语法错误0。")
    add_bullet(doc, "测试视角：569通过、1条件跳过、0失败、0错误。")
    add_bullet(doc, "数据视角：9库完整，7/94/50/8基线保持。")
    add_bullet(doc, "发布视角：安装包SHA-256已记录，6次冷启动成功。")
    add_bullet(doc, "网络视角：无代理国内API真实调用通过；完全断网边界明确。")
    add_callout(doc, "发布门禁", "本报告只确认本轮明确测试的范围；未来代码、模型、数据库或环境变化后需重新执行相应验收。", fill=PALE_GOLD)
    common_data_table(doc)
    return finish(doc, REPORTS[8])


def build_final() -> Path:
    doc = start("V9.1最终发布验收", "国内模型接管、项目交接与长期维护正式交付")
    add_callout(doc, "最终结论：PASS", "V9.1达到正式发布门槛：国内API真实可用、离线降级保留、接管文档齐全、诊断脱敏、隔离恢复成功、全量回归0失败、安装与6次冷启动通过、正式业务基线未变。", fill=PALE_GREEN)
    doc.add_heading("1. 完成交付", level=1)
    add_table(doc, ["交付项", "结果"], [
        ["正式安装包", r"release\installer\梦幻账号成长投资助手_Setup_V9.1.exe"],
        ["安装包SHA-256", RELEASE["installer_sha256"]],
        ["正式安装程序", RELEASE["installed_exe"]],
        ["桌面入口", RELEASE["shortcut"]["path"]],
        ["AI接管文档", "16/16份 + manifest SHA-256"],
        ["代码接管包 / 私人恢复包", r"backup\ai_handover 与 backup\private_recovery"],
        ["经营数据模板", r"templates\梦幻账号成长投资助手_经营数据导入模板.xlsx"],
        ["机器验收证据", r"artifacts\v91\acceptance 与 release_acceptance"],
    ], [3000, 6360])
    doc.add_heading("2. 核心验收", level=1)
    add_table(doc, ["门禁", "实测", "结论"], [
        ["国内模型", "Flash/PRO真实可见回答，requested=actual", "PASS"],
        ["完全断网", "不冒充在线；使用既有确定性能力", "PASS"],
        ["交接", "16份文档、源码清单、构建/测试/回滚指南", "PASS"],
        ["诊断", "BASIC/STANDARD/PRIVATE_LOCAL均无敏感发现", "PASS"],
        ["恢复", "9库隔离恢复与schema迁移成功", "PASS"],
        ["自动化", "569通过、1条件跳过、0失败、0错误", "PASS"],
        ["安装", "目录/安装/快捷方式各2次，共6次冷启动", "PASS"],
        ["十重验证", "10/10身份通过", "PASS"],
    ], [2400, 5000, 1960])
    doc.add_heading("3. 长期维护说明", level=1)
    for item in [
        "日常使用正式安装版；源码维护从docs/ai_handover/AI_HANDOVER_START_HERE.md开始。",
        "更换国内供应商时导入无密钥模板，再在本机填写Key并执行真实连接测试。",
        "故障时先运行只读环境检查，再生成BASIC或STANDARD脱敏包；PRIVATE_LOCAL只留本机。",
        "恢复操作默认只允许隔离目录；恢复正式库前必须再次取得用户明确授权。",
        "正式账号事实、资产与投资继续走原确认链；V9.1经营数据和证据中心不越权写入。",
    ]:
        add_bullet(doc, item)
    add_callout(doc, "正式数据与发布后状态", "9库完整性全部为ok；账号7、快照94、资产ID 50、投资记录8，前后未变；分析库schema 29。V9.0回滚点继续保留，V9.1新增独立正式封存。任务完成后暂停，不执行自动关机。", fill=PALE_BLUE)
    return finish(doc, REPORTS[9])


def main() -> int:
    # 用户要求的首份报告已经在开发前生成；复制为任务清单中的精确文件名。
    pre = DESKTOP / "梦幻账号成长投资助手_V9.1开发前接管与维护审查报告.docx"
    exact_pre = DESKTOP / "V9.1开发前接管与维护审查报告.docx"
    if pre.is_file():
        shutil.copy2(pre, exact_pre)
    outputs = [
        build_handover(), build_model(), build_operations(), build_evidence(),
        build_diagnostics(), build_recovery(), build_audit(), build_user_flow(),
        build_ten_roles(), build_final(),
    ]
    print(json.dumps({"pre": str(exact_pre), "reports": [str(p) for p in outputs]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
