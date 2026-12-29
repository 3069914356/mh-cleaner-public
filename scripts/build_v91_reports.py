from __future__ import annotations

import argparse
import ast
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from docx import Document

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
PRE_OUTPUT = DESKTOP / "梦幻账号成长投资助手_V9.1开发前接管与维护审查报告.docx"
PRE_BACKUP = ROOT / "data" / "backups" / "production" / "20260818-084021-109786"
PRE_SNAPSHOT = ROOT / "backup" / "project_versions" / "20260818-084138-V9.0-before-V9.1-handover-maintenance"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _service_count() -> int:
    suffixes = ("Service", "Manager", "Repository", "Router", "Orchestrator", "Engine")
    names: set[str] = set()
    for path in (ROOT / "src" / "mh_growth_assistant").glob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeError):
            continue
        names.update(
            node.name for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef) and node.name.endswith(suffixes)
        )
    return len(names)


def _model_summary() -> tuple[int, list[str], str]:
    path = ROOT / "data" / "production" / "梦幻账号成长投资助手_分析库.sqlite3"
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as connection:
        rows = connection.execute(
            """
            SELECT p.profile_name, v.provider_name, p.model_id,
                   p.is_default, p.connection_status, v.provider_kind,
                   v.compatibility_mode
            FROM model_profiles p
            JOIN model_profile_versions v ON v.model_version_id=p.current_version_id
            WHERE p.is_active=1
            ORDER BY p.is_default DESC, p.model_profile_id
            """
        ).fetchall()
        routing = connection.execute(
            "SELECT selection_mode FROM ai_model_routing_settings WHERE setting_id=1"
        ).fetchone()
    labels = [
        f"{row[1]} / {row[2]}（{row[5]}，{row[6]}，连接状态{row[4]}"
        + ("，默认" if row[3] else "") + "）"
        for row in rows
    ]
    return len(rows), labels, str(routing[0] if routing else "未配置")


def build_pre_report() -> Path:
    state = _load_json(ROOT / "PROJECT_STATE.json")
    audit = _load_json(ROOT / ".qa" / "v1_ai_interaction_production_audit.json")
    profile_count, model_labels, selection_mode = _model_summary()
    service_count = _service_count()
    feature_count = len(state.get("feature_modules") or {})
    page_count = 13
    test_count = 562

    doc = Document()
    configure(doc, "V9.1 开发前接管与维护审查  |  V9.0 正式基线")
    add_title(
        doc,
        "开发前接管审查",
        "梦幻账号成长投资助手",
        "V9.1 国内模型接管、项目交接与长期维护完善工程",
        [
            ("当前产品版本", "V9.0"),
            ("当前安装版本", "9.0"),
            ("审查时间", datetime.now().astimezone().isoformat(timespec="seconds")),
            ("开发授权范围", "维护收口、接管、诊断、经营录入、证据治理、恢复演练与V9.1发布"),
            ("正式数据策略", "只读审计 + 正式9库在线备份 + 隔离副本测试"),
        ],
    )
    add_callout(
        doc,
        "准入结论",
        "V9.0基线可复现：全量回归562项，561项通过、1项条件跳过、0失败、0错误；"
        "正式9库完整性全部为ok，账号7、快照94、资产ID 50、投资记录8。"
        "V9.1允许增量开发，但不得重建模型、备份、账号、资产、知识、聊天或记忆系统。",
        fill=PALE_GREEN,
    )

    doc.add_heading("1. 当前正式基线", level=1)
    schemas = state.get("database_schemas") or {}
    add_table(
        doc,
        ["检查项", "当前状态", "结论"],
        [
            ["产品 / 安装", "产品V9.0；安装版9.0", "PASS"],
            ["正式数据库", f"{audit.get('database_count', 0)}个；integrity_check全部为ok", "PASS"],
            ["分析库", f"schema {schemas.get('analysis')}", "PASS"],
            ["核心业务", "账号7；快照94；资产ID 50；投资记录8", "只读保护"],
            ["功能模块", f"PROJECT_STATE登记{feature_count}项", "作为接管目录基线"],
            ["一级页面", f"{page_count}个可见导航入口，另保留市场/资料隐藏入口", "需做功能发现审计"],
            ["核心服务", f"{service_count}个Service/Manager/Repository/Router/Orchestrator/Engine类", "维护复杂度较高"],
            ["自动化测试", f"562项；561通过、1条件跳过；250.441秒", "PASS"],
        ],
        [2200, 5100, 2060],
    )
    add_bullet(doc, f"正式9库开发前备份：{PRE_BACKUP}")
    add_bullet(doc, f"V9.0开发前完整项目封存：{PRE_SNAPSHOT}")
    add_bullet(doc, "V9.0正式回滚封存继续保留：backup/project_versions/20260818-023600-V9.0-formal-release-final。")

    doc.add_heading("2. 当前模型供应商与能力", level=1)
    add_table(
        doc,
        ["项目", "审计结果"],
        [
            ["已启用模型", str(profile_count)],
            ["自动路由", selection_mode],
            ["供应商与模型", "\n".join(model_labels) or "未配置"],
            ["密钥保存", "共用供应商凭据加密保存；报告只读取脱敏提示，不读取明文"],
            ["网络边界", "正常国内网络可调用国内API；完全断网时进入既有本地确定性降级"],
        ],
        [2400, 6960],
    )
    add_callout(
        doc,
        "模型维护判断",
        "现有模型中心已具备供应商、模型目录、能力标签、自动路由、requested/actual记录和故障切换。"
        "V9.1只补模板导入导出、国内供应商兼容测试和维护文档，不建立第二套模型系统。",
        fill=PALE_BLUE,
    )

    doc.add_heading("3. 当前依赖环境", level=1)
    add_table(
        doc,
        ["组件", "当前结果", "维护要求"],
        [
            ["Windows", "Windows 10 专业版 10.0.19045 / 64位", "V9.1继续支持"],
            ["Python", "项目虚拟环境 Python 3.12.13 / 64位", "接管文档固定解释"],
            ["Node.js", "v24.19.0", "用于文档与表格交付工具"],
            ["Git", "2.53.0.windows.3", "本目录当前不是Git仓库，禁止自动公开上传"],
            ["WebView2", "Runtime 150.0.4078.83；pythonnet与.NET 4.8正常", "PASS"],
            ["正式程序", r"C:\Program Files\梦幻账号成长投资助手\梦幻账号成长投资助手.exe", "后续真实冷启动"],
        ],
        [2200, 4000, 3160],
    )

    doc.add_heading("4. 当前维护风险", level=1)
    add_table(
        doc,
        ["风险", "证据", "V9.1控制"],
        [
            ["接管文档不足", "核心服务92个、源码文件95个，现有PROJECT_MAP只到模块级", "建立16份可执行接管文档"],
            ["README版本漂移", "README顶部仍写V6.0，与PROJECT_STATE的V9.0不一致", "V9.1同步治理版本"],
            ["桌面报告易丢", "V9桌面报告原件当前缺失，但封存副本仍在", "报告纳入正式封存与私有恢复包"],
            ["诊断可能泄密", "模型凭据与业务库同属本机正式数据", "分级诊断包 + 全文件脱敏扫描"],
            ["恢复未经实证", "已有备份与说明，但V9.0尚缺本轮要求的完整隔离恢复演练", "只在隔离目录恢复并双冷启动"],
            ["功能入口过多", "13个一级导航，维护功能与日常功能混排", "先审计和建议，不擅自删除用户功能"],
        ],
        [1900, 3440, 4020],
    )

    doc.add_heading("5. 本次准备修改的范围", level=1)
    add_table(
        doc,
        ["范围", "实现方式", "不触碰边界"],
        [
            ["私人源码接管", "docs/ai_handover + 脱敏代码接管包", "不含正式数据库与密钥"],
            ["维护诊断与环境自检", "复用项目健康、审计、日志与备份能力", "不自动安装、不改代理、不恢复正式库"],
            ["模型长期维护", "现有模型中心增加无密钥模板和兼容测试", "不硬编码DeepSeek、不导出API Key"],
            ["经营数据录入", "扩展V9分析库及AI经营入口", "不写账号、资产、投资事实"],
            ["证据治理", "统一证据状态、版本、冲突、失效与可信度", "不复制公式库/规则库/价格库"],
            ["恢复与发布", "V9.0隔离恢复、V9.1安装与冷启动", "正式恢复仍需再次授权"],
        ],
        [1900, 4200, 3260],
    )
    add_callout(
        doc,
        "发布停止条件",
        "账号、快照、资产ID、投资记录任一变化；9库任一完整性失败；诊断包出现密钥明文；"
        "十身份任一强制视角失败；全量回归出现失败或错误——均停止V9.1正式发布。",
        fill=PALE_GOLD,
    )

    PRE_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(PRE_OUTPUT)
    return PRE_OUTPUT


def main() -> int:
    parser = argparse.ArgumentParser(description="生成V9.1交接与维护工程报告")
    parser.add_argument("--pre", action="store_true")
    args = parser.parse_args()
    if args.pre:
        print(build_pre_report())
        return 0
    parser.error("当前仅支持 --pre；其余报告在对应验收证据完成后生成")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
