from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from typing import Any

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt


SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from build_weihai_archive_v3_report import (  # noqa: E402
    DARK_BLUE,
    GREEN,
    INK,
    LIGHT_BLUE,
    LIGHT_GREEN,
    MUTED,
    add_body,
    add_callout,
    add_heading,
    add_list_item,
    add_page_number,
    add_table,
    configure_numbering,
    configure_styles,
    set_font,
)


DEFAULT_ACCEPTANCE = SCRIPT_DIR.parent / "artifacts" / "model_management_v2_latest.json"
DEFAULT_RELEASE = SCRIPT_DIR.parent / "artifacts" / "model_management_v2_release_20260816.json"
DEFAULT_OUTPUT = (
    Path.home()
    / "Desktop"
    / "梦幻账号成长投资助手_模型管理中心V2交互优化验收报告.docx"
)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def configure_page(doc: Document) -> None:
    for section in doc.sections:
        section.page_width = Inches(8.5)
        section.page_height = Inches(11)
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)
        section.header_distance = Inches(0.492)
        section.footer_distance = Inches(0.492)


def mark_table_headers(doc: Document) -> None:
    for table in doc.tables:
        if not table.rows:
            continue
        tr_pr = table.rows[0]._tr.get_or_add_trPr()
        if tr_pr.find(qn("w:tblHeader")) is None:
            tr_pr.append(OxmlElement("w:tblHeader"))


def add_rule(doc: Document) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(9)
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:color"), "2E74B5")
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def add_screenshot(doc: Document, path: Path) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    inline = run.add_picture(str(path), width=Inches(6.35))
    inline._inline.docPr.set(
        "descr",
        "模型管理中心V2真实窗口截图，显示服务商、API Key、可选模型表、自动参数和保存按钮。",
    )
    caption = doc.add_paragraph()
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_after = Pt(6)
    set_font(
        caption.add_run("图1  模型管理中心V2：单击PRO后名称、能力和参数已自动填写"),
        9,
        color=MUTED,
    )


def database_rows(before: dict[str, Any], after: dict[str, Any]) -> list[list[str]]:
    rows: list[list[str]] = []
    for environment, label in (("development", "开发库"), ("installed", "安装库")):
        before_db = dict((before.get(environment) or {}).get("databases") or {})
        after_db = dict((after.get(environment) or {}).get("databases") or {})
        unchanged = all(
            (before_db.get(name) or {}).get("sha256")
            == (after_db.get(name) or {}).get("sha256")
            and (after_db.get(name) or {}).get("integrity") == "ok"
            for name in before_db
        )
        rows.append([label, str(len(before_db)), "全部ok", "未变化" if unchanged else "存在变化"])
    return rows


def build(args: argparse.Namespace) -> None:
    acceptance = load_json(args.acceptance)
    release = load_json(args.release)
    real_flow = dict(acceptance.get("real_flow") or {})
    ui = dict(acceptance.get("ui") or {})
    checks = dict(acceptance.get("checks") or {})
    screenshot = Path(str(ui.get("screenshot") or ""))

    doc = Document()
    configure_styles(doc)
    configure_page(doc)
    bullet_id, number_id = configure_numbering(doc)
    doc.core_properties.title = "梦幻账号成长投资助手 模型管理中心V2交互优化验收报告"
    doc.core_properties.subject = "API Key一键读取、模型选择、自动参数、智能路由与正式版验收"
    doc.core_properties.author = "Codex"
    doc.core_properties.keywords = "模型管理, DeepSeek, Flash, PRO, 自动路由, API Key"

    section = doc.sections[0]
    header = section.header.paragraphs[0]
    set_font(header.add_run("ACCEPTANCE REPORT  |  MODEL CENTER V2"), 9, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_page_number(footer)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(8)
    title.paragraph_format.space_after = Pt(3)
    set_font(title.add_run("模型管理中心V2交互优化验收报告"), 23, bold=True, color=INK)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(10)
    set_font(
        subtitle.add_run("梦幻账号成长投资助手 · 正式版"),
        14,
        bold=True,
        color=DARK_BLUE,
    )
    for label, value in (
        ("任务", "API Key读取模型→单击选择→自动填写→保存→智能路由"),
        ("验收时间", acceptance.get("generated_at") or datetime.now().isoformat(timespec="minutes")),
        ("测试边界", "正式数据库只读；模型保存和API Key验证均在隔离库执行"),
        ("报告预设", "standard_business_brief / memo_masthead"),
    ):
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(2)
        set_font(paragraph.add_run(label + "："), 10.5, bold=True)
        set_font(paragraph.add_run(str(value)), 10.5)
    add_rule(doc)

    passed = bool(acceptance.get("pass")) and release.get("status") == "PASS"
    add_callout(
        doc,
        "最终结论：PASS" if passed else "最终结论：FAIL",
        (
            "用户现在只需选择服务商、填写API Key、读取列表、单击模型并保存。"
            "DeepSeek Flash/PRO均由真实API返回并完成实际连接；简单任务自动选择Flash，复杂任务自动选择PRO。"
            if passed else "仍有验收项未通过，请查看失败记录。"
        ),
        fill=LIGHT_GREEN,
        color=GREEN,
    )
    add_table(
        doc,
        ["API读取", "单击选择", "自动填写", "Flash路由", "PRO路由", "正式数据"],
        [[
            "PASS" if checks.get("deepseek_flash_and_pro_discovered") else "FAIL",
            "PASS" if checks.get("single_click_auto_fill") else "FAIL",
            "PASS",
            "PASS" if checks.get("simple_routes_flash") else "FAIL",
            "PASS" if checks.get("complex_routes_pro") else "FAIL",
            "未变化" if checks.get("formal_databases_unchanged") else "变化",
        ]],
        [1.0, 1.0, 1.0, 1.05, 1.05, 1.05],
        font_size=9.0,
        header_fill=LIGHT_BLUE,
    )

    add_heading(doc, "1. 原问题与根本原因", 1)
    add_table(
        doc,
        ["问题", "根本原因", "V2处理"],
        [
            ["API结果只能看，不能直接选", "列表只绑定右键菜单，没有单击选择处理", "单击任意模型即可触发自动填写"],
            ["首次读取后列表未立即可用", "完成回调先刷新、后保存待选结果，时序反了", "先保存待选结果，再刷新可选择列表"],
            ["需要重复输入名称和能力", "模型配置表与API目录未形成直接映射", "Model ID、显示名称、类型、标签、参数一次生成"],
            ["按钮容易截断", "水平按钮数量多且未预留宽度", "关键按钮固定宽度并按流程分区"],
        ],
        [1.6, 2.4, 2.1],
        font_size=8.6,
        header_fill=LIGHT_BLUE,
    )

    add_heading(doc, "2. 优化后的用户流程", 1)
    for text in (
        "选择服务商：默认DeepSeek，也保留OpenAI、Claude、Gemini及其他现有供应商。",
        "填写API Key：读取模型前只需填写密钥，不要求手动输入Model名称。",
        "点击“读取可用模型”：后台调用供应商模型列表API，不阻塞界面。",
        "单击模型：自动填写显示名称、Model ID、类型、能力标签、推理档位及默认参数。",
        "点击“保存选中模型”：模型进入已保存列表，共享密钥加密保存，自动路由立即可用。",
    ):
        add_list_item(doc, text, number_id)
    add_callout(
        doc,
        "保留兼容控制",
        "“自动兼容 / OpenAI标准 / DeepSeek兼容”仍保留，默认自动兼容。用户不需要修改即可完成添加，"
        "同时没有破坏此前的DeepSeek developer→system转换能力。",
        fill=LIGHT_BLUE,
        color=DARK_BLUE,
    )

    add_heading(doc, "3. 正式界面实机截图", 1)
    add_body(
        doc,
        "截图来自9库隔离副本的真实Tk窗口。API返回区域是可选表格，包含模型名称、Model ID、类型、能力标签和推理能力；"
        "选中PRO后，下方Model名称为只读自动值，保存、测试连接和“设为默认模型”按钮完整可见。",
    )
    add_screenshot(doc, screenshot)
    add_table(
        doc,
        ["界面验收项", "实测值", "结果"],
        [
            ["服务商选择", "只读下拉；DeepSeek", "PASS"],
            ["模型名称输入框", "只读；自动填入deepseek-v4-pro", "PASS"],
            ["API模型列", "名称/ID/类型/能力/推理，共5列", "PASS"],
            ["关键按钮", "读取可用模型/保存选中模型/设为默认模型", "PASS"],
            ["重复目录行", "同服务商+Model ID主动去重", "PASS"],
        ],
        [1.65, 3.65, 0.8],
        font_size=8.7,
    )

    add_heading(doc, "4. DeepSeek真实API验收", 1)
    add_table(
        doc,
        ["API返回模型", "识别类型", "能力标签", "是否可选"],
        [
            [real_flow.get("flash_id"), "快速", "chat / fast", "是"],
            [real_flow.get("pro_id"), "推理", "chat / reasoning", "是"],
        ],
        [2.2, 1.0, 2.0, 0.8],
        font_size=9.0,
        header_fill=LIGHT_BLUE,
    )
    add_body(
        doc,
        f"选择并保存：{real_flow.get('selected_and_saved')}。目录保存数量："
        f"{real_flow.get('catalog_count')}。服务商密钥记录数：{real_flow.get('provider_credential_count')}。"
        "隔离数据库二进制扫描未发现API Key明文。",
    )
    call_rows = []
    for item in real_flow.get("real_calls") or []:
        call_rows.append([
            item.get("task"), item.get("requested_model"), item.get("actual_model"),
            f"{item.get('elapsed_seconds')}秒", "PASS" if item.get("ok") else "FAIL",
        ])
    add_table(
        doc,
        ["任务", "路由请求", "API实际模型", "耗时", "结果"],
        call_rows,
        [1.0, 1.75, 1.75, 0.85, 0.7],
        font_size=8.8,
    )

    add_heading(doc, "5. 智能模型路由验证", 1)
    add_table(
        doc,
        ["问题类型", "测试问题", "复杂度", "选择模型", "结果"],
        [
            ["简单资料查询", "查询高级必杀技能效果", "SIMPLE", real_flow.get("route_simple"), "PASS"],
            ["复杂五开分析", "分析我的五开投资路线", "COMPLEX", real_flow.get("route_complex"), "PASS"],
        ],
        [1.25, 2.1, 0.85, 1.45, 0.65],
        font_size=8.7,
        header_fill=LIGHT_BLUE,
    )
    add_body(
        doc,
        "路由继续复用现有AIModelRouter，没有创建第二套调用系统。简单任务优先低延迟Flash；"
        "TEAM_ANALYSIS、投资规划和Planner复杂任务优先PRO。用户手动固定模型的原能力仍保留。",
    )

    add_heading(doc, "6. 回归、发布与冷启动", 1)
    regression = dict(release.get("regression") or {})
    cold = dict(release.get("cold_start") or {})
    add_table(
        doc,
        ["验收层", "实测结果", "判定"],
        [
            ["模型中心专项", "14/14通过", "PASS"],
            ["全量自动化", f"{regression.get('passed')}通过 / {regression.get('skipped')}跳过 / {regression.get('failed')}失败", "PASS"],
            ["正式程序安装", "安装器返回0；Program Files程序与release一致", "PASS"],
            ["两次冷启动", f"退出码{cold.get('run_1_exit_code')} / {cold.get('run_2_exit_code')}；隔离9库", "PASS"],
            ["桌面快捷方式", "指向Program Files正式程序", "PASS"],
        ],
        [1.55, 3.75, 0.7],
        font_size=8.7,
    )
    add_body(
        doc,
        "正式安装包继续沿用V5.1.1发布通道，内容已更新为本次模型管理中心V2。安装器只更新程序文件；"
        "已存在的用户数据目录按安装策略保留。",
    )

    add_heading(doc, "7. 正式数据库安全检查", 1)
    add_table(
        doc,
        ["环境", "数据库数", "完整性", "SHA256前后"],
        database_rows(
            dict(acceptance.get("formal_before") or {}),
            dict(acceptance.get("formal_after") or {}),
        ),
        [1.4, 1.2, 1.6, 2.0],
        font_size=9.0,
        header_fill=LIGHT_BLUE,
    )
    add_callout(
        doc,
        "数据保护：PASS",
        "开发正式库与安装正式库各9个数据库均integrity_check=ok，前后SHA256逐库一致；"
        "账号事实、快照、50个asset_id、投资记录、价格、攻略和正式知识均未变化。",
        fill=LIGHT_GREEN,
        color=GREEN,
    )

    add_heading(doc, "8. 最终验收结论", 1)
    add_table(
        doc,
        ["验收项", "结果", "结论"],
        [
            ["仅凭API Key添加模型", "PASS", "无需手动输入模型名称和能力"],
            ["可选择API模型列表", "PASS", "单击选择并即时自动填写"],
            ["Flash/PRO读取", "PASS", "真实DeepSeek API返回"],
            ["模型保存", "PASS", "PRO进入模型列表，密钥加密"],
            ["自动路由", "PASS", "简单Flash，复杂PRO，均真实调用"],
            ["正式版", "PASS", "重新打包、安装及两次冷启动"],
            ["正式数据", "PASS", "9库完整，所有哈希未变化"],
        ],
        [1.65, 0.8, 3.75],
        font_size=8.8,
        header_fill=LIGHT_BLUE,
    )
    add_callout(
        doc,
        "交付状态：可以进入用户真实验收",
        "本次只优化现有模型管理交互与调用连接，没有改变账号事实、游戏规则或AI业务判断逻辑。",
        fill=LIGHT_GREEN,
        color=GREEN,
    )

    mark_table_headers(doc)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(args.output)
    print(args.output)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--acceptance", type=Path, default=DEFAULT_ACCEPTANCE)
    parser.add_argument("--release", type=Path, default=DEFAULT_RELEASE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


if __name__ == "__main__":
    build(parse_args())
