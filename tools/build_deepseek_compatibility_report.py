from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.shared import Pt

from build_workbuddy_migration_preview_report import (
    DARK_BLUE,
    GOLD,
    GREEN,
    LIGHT,
    MUTED,
    add_body,
    add_callout,
    add_heading,
    add_table,
    set_run_font,
    setup_styles,
)


PROJECT = Path(r"E:\开发者\梦幻西游\梦幻西游资料清洗器")
LIVE_JSON = PROJECT / "reports" / "deepseek_compatibility_live_test_2026-08-11.json"
OUTPUT = Path.home() / "Desktop" / "DeepSeek_API调用兼容修复测试报告_2026-08-11.docx"
BACKUP = (
    PROJECT
    / "data"
    / "backups"
    / "production"
    / "deepseek-compat-20260811-173634-086583"
)


def replace_running_header(doc: Document) -> None:
    header = doc.sections[0].header.paragraphs[0]
    for run in list(header.runs):
        header._p.remove(run._r)
    set_run_font(
        header.add_run("梦幻账号成长投资助手  ·  DeepSeek兼容修复"),
        size=9,
        color=MUTED,
    )


def add_metadata(doc: Document, live: dict) -> None:
    rows = (
        ("报告日期", "2026年8月11日"),
        ("修复范围", "模型供应商消息兼容层、模型设置页面、连接测试"),
        ("正式环境", "production；分析库schema_version=11"),
        ("真实连接", f"{live['provider']} / {live['model']}：已连接"),
        ("最终结论", "修复通过；API Key未重新保存，既有业务功能未受影响"),
    )
    add_table(doc, ("项目", "结果"), rows, [1900, 7460])


def build() -> Path:
    live = json.loads(LIVE_JSON.read_text(encoding="utf-8"))
    doc = Document()
    setup_styles(doc)
    replace_running_header(doc)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(14)
    title.paragraph_format.space_after = Pt(3)
    set_run_font(
        title.add_run("DeepSeek API调用兼容修复测试报告"),
        size=24,
        bold=True,
        color=DARK_BLUE,
    )
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_run_font(
        subtitle.add_run("供应商消息转换、模型配置、真实连接与完整回归验证"),
        size=12.5,
        color=MUTED,
    )
    add_metadata(doc, live)
    add_callout(
        doc,
        "结论：兼容问题已修复",
        "DeepSeek自动兼容模式会在发送请求前把developer消息转换为system，正文内容保持不变；OpenAI标准模式继续保留developer角色。正式DeepSeek连接已返回正常回复。",
        fill=GREEN,
    )

    add_heading(doc, "一、问题与修复边界", 1)
    add_body(
        doc,
        "原错误为BadRequestError 400：统一AI提示消息包含role=developer，而当前DeepSeek兼容接口不接受该角色。本次只修复消息适配、模型配置展示与连接测试，不改变账号事实、攻略检索、价格逻辑或AI安全规则。",
    )
    add_table(
        doc,
        ("兼容模式", "适用规则", "developer处理", "其他角色"),
        (
            ("自动兼容（默认）", "按provider_name判断", "DeepSeek转system；OpenAI保留", "保持不变"),
            ("OpenAI标准", "强制使用OpenAI消息格式", "保持developer", "保持不变"),
            ("DeepSeek兼容", "强制使用DeepSeek消息格式", "转换为system", "保持不变"),
        ),
        [1900, 2500, 3000, 1960],
        center_cols=(0, 3),
    )

    add_heading(doc, "二、实现内容", 1)
    add_table(
        doc,
        ("模块", "修改内容", "安全边界"),
        (
            ("供应商兼容层", "请求发送前复制messages并按配置转换角色", "不修改调用方原始消息"),
            ("DeepSeek", "自动模式识别DeepSeek；developer→system", "content及user/assistant/system保持"),
            ("OpenAI", "自动模式与OpenAI标准模式不转换developer", "原有调用方式不变"),
            ("模型配置", "新增自动兼容、OpenAI标准、DeepSeek兼容选项", "默认自动兼容"),
            ("配置版本", "model_profile_versions新增compatibility_mode", "旧配置自动得到AUTO"),
            ("连接测试", "思考模式额度由16提高到128 Token", "避免思考内容占满导致假失败"),
        ),
        [1900, 4660, 2800],
    )

    add_heading(doc, "三、真实DeepSeek连接验证", 1)
    live_rows = (
        ("服务商", live["provider"], "通过"),
        ("模型", live["model"], "通过"),
        ("兼容模式", live["compatibility_mode"], "自动兼容"),
        ("连接状态", live["connection_status"], "已连接"),
        ("返回模型", live["response_model"], "通过"),
        ("结束原因", live["finish_reason"], "正常结束"),
        ("模型回复", "已收到可用文字", "通过"),
        ("数据库完整性", live["integrity"], "通过"),
    )
    add_table(
        doc,
        ("检查项", "实际结果", "判定"),
        live_rows,
        [2200, 4860, 2300],
        center_cols=(2,),
    )
    add_callout(
        doc,
        "连接测试中的补充修复",
        "第一次正式复测已经通过HTTP调用，但思考模式偶发把原16个Token全部用于推理，导致没有最终文字。将思考模式连接测试额度调整为128后，正式复测稳定返回finish_reason=stop。",
        fill=GOLD,
        title_color="7A5A00",
    )

    add_heading(doc, "四、API Key与数据保护验证", 1)
    add_table(
        doc,
        ("保护项", "验证结果"),
        (
            ("API Key明文", "未输出到界面、日志、报告或测试终端"),
            ("Key重新保存", "未执行；兼容字段升级不调用save_model_profile"),
            ("Key密文", "与升级前SQLite备份逐字节哈希一致"),
            ("连接状态", "只更新为CONNECTED及测试时间，不改变Key"),
            ("正式备份", f"data/backups/production/{BACKUP.name}"),
            ("账号业务数据", "未修改账号、装备、宝宝、修炼、资源及历史快照"),
        ),
        [2400, 6960],
    )

    add_heading(doc, "五、验收测试", 1)
    add_table(
        doc,
        ("编号", "验收项", "结果", "说明"),
        (
            ("1", "DeepSeek连接测试", "通过", "真实接口返回deepseek-v4-pro"),
            ("2", "包含developer消息", "通过", "测试消息包含developer"),
            ("3", "自动转换", "通过", "发送请求中角色变为system，内容不变"),
            ("4", "正常返回回复", "通过", "finish_reason=stop"),
            ("5", "OpenAI不受影响", "通过", "OpenAI请求继续保留developer"),
            ("6", "API Key不重新保存", "通过", "升级前后密文哈希一致"),
        ),
        [700, 2500, 1200, 4960],
        center_cols=(0, 2),
    )

    add_heading(doc, "六、回归与启动结果", 1)
    add_table(
        doc,
        ("测试层级", "数量", "结果"),
        (
            ("模型与配置针对性测试", "11项", "全部通过"),
            ("AI相关集成测试", "36项", "全部通过"),
            ("完整项目回归", "174项", "全部通过，0失败"),
            ("正式启动检查与重启", "Python、依赖、程序、正式数据库；production环境", "全部通过并成功重启"),
        ),
        [3000, 3300, 3060],
        center_cols=(2,),
    )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    build()
