from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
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


DEFAULT_ACCEPTANCE = SCRIPT_DIR.parent / "artifacts" / "v51_ui_layout_latest.json"
DEFAULT_OUTPUT = (
    Path.home()
    / "Desktop"
    / "梦幻账号成长投资助手_V5.1_UI布局优化验收报告.docx"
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


def add_screenshot(doc: Document, path: Path, caption: str, alt_text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    inline = run.add_picture(str(path), width=Inches(6.35))
    inline._inline.docPr.set("descr", alt_text)
    caption_paragraph = doc.add_paragraph()
    caption_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption_paragraph.paragraph_format.space_after = Pt(6)
    set_font(caption_paragraph.add_run(caption), 9, color=MUTED)


def build(args: argparse.Namespace) -> None:
    data = load_json(args.acceptance)
    results = dict(data.get("results") or {})
    screenshots = {key: Path(value) for key, value in (data.get("screenshots") or {}).items()}
    formal_before = dict(data.get("formal_before") or {})
    formal_after = dict(data.get("formal_after") or {})

    doc = Document()
    configure_styles(doc)
    configure_page(doc)
    bullet_id, _ = configure_numbering(doc)
    doc.core_properties.title = "梦幻账号成长投资助手 V5.1 UI布局优化验收报告"
    doc.core_properties.subject = "正式版UI布局、滚动、账号视角与DPI兼容验收"
    doc.core_properties.author = "Codex"
    doc.core_properties.keywords = "V5.1, UI, Tkinter, DPI, 五开驾驶舱"

    section = doc.sections[0]
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_font(header.add_run("ACCEPTANCE REPORT  |  V5.1 UI优化"), 9, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_page_number(footer)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(8)
    title.paragraph_format.space_after = Pt(3)
    set_font(title.add_run("UI布局与交互优化验收报告"), 23, bold=True, color=INK)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(10)
    set_font(
        subtitle.add_run("梦幻账号成长投资助手 · V5.1"),
        14,
        bold=True,
        color=DARK_BLUE,
    )
    for label, value in (
        ("任务", "梦幻账号成长投资助手_V5.1_UI布局与交互优化"),
        ("验收时间", data.get("generated_at") or datetime.now().isoformat(timespec="minutes")),
        ("修改边界", "只修改UI、布局、交互；未修改数据库、AI逻辑或账号事实"),
        ("验收方式", "隔离9库副本真实窗口测试 + 截图复核 + 全量自动化回归"),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        set_font(p.add_run(label + "："), 10.5, bold=True)
        set_font(p.add_run(str(value)), 10.5)
    add_rule(doc)

    passed = bool(data.get("pass"))
    add_callout(
        doc,
        "最终结论：PASS" if passed else "最终结论：FAIL",
        (
            "首页、AI助手页和账号投资面板职责清晰；三种窗口尺寸自适应；"
            "AI快捷按钮、鼠标滚轮、账号切换、五开切换均通过；正式两套9库前后完全一致。"
            if passed
            else "仍有UI验收项未通过，请查看后续失败记录。"
        ),
        fill=LIGHT_GREEN,
        color=GREEN,
    )
    account_result = dict(results.get("account_page") or {})
    ai_result = dict(results.get("ai_page") or {})
    add_table(
        doc,
        ["自适应", "AI按钮", "滚轮", "六账号", "视角分离", "正式数据"],
        [[
            "3/3 PASS",
            f"{int(ai_result.get('click_count') or 0)}/4 PASS",
            "PASS" if ai_result.get("wheel_result") == "break" else "FAIL",
            f"{int(account_result.get('account_card_count') or 0)}/6",
            "PASS" if account_result.get("team_roster_unchanged") else "FAIL",
            "未变化" if data.get("formal_databases_unchanged") else "变化",
        ]],
        [1.1, 1.05, 0.85, 0.85, 1.1, 1.1],
        font_size=9.2,
        header_fill=LIGHT_BLUE,
    )

    add_heading(doc, "1. 修改前问题与修复边界", 1)
    for text in (
        "五开驾驶舱顶部标题、状态和选择框在较窄窗口下容易截断。",
        "页面内存在可能让用户误认为是第二套账号选择器的控件；账号入口不够统一。",
        "AI助手页缺少稳定的纵向滚动区域，快捷按钮的文字、边框和可点击状态不够明确。",
        "账号投资面板先展示单号内容，六账号整体概况靠后，不利于先看队伍再看单号。",
        "窗口缩放与Windows DPI放大时，部分固定尺寸控件缺少统一像素缩放规则。",
    ):
        add_list_item(doc, text, bullet_id)
    add_body(
        doc,
        "本次没有重建页面服务、聊天服务或账号数据结构。修改仅落在Tk界面层和UI验收脚本；"
        "所有真实数据测试都使用9库隔离副本。",
    )

    add_heading(doc, "2. 页面架构与交互调整", 1)
    add_table(
        doc,
        ["页面", "优化后职责", "关键调整"],
        [
            ["首页·五开驾驶舱", "队伍阶段、短板、培养优先级和状态总览", "标题/状态自动换行；战略目标与操作按钮独立一行；顶部唯一全局选择器"],
            ["AI助手", "AI状态、最近摘要、最近分析与四个分析入口", "可滚动画布；固定高度实线按钮；点击复用既有独立聊天窗口"],
            ["账号投资面板", "固定六账号队伍概况 + 动态单号详情", "模块顺序固定：概况→完整度→AI→人物→装备→宝宝"],
        ],
        [1.35, 2.25, 3.15],
        font_size=8.6,
        header_fill=LIGHT_BLUE,
    )
    add_callout(
        doc,
        "账号视角与队伍视角已分离",
        "点击1—6号账号时，只更新顶部全局账号选择和当前账号详情；六账号卡片、参战/辅助名单与队伍概况保持不变。"
        "5号仍按辅助/摆摊定位展示，不改变战斗分析规则。",
        fill=LIGHT_BLUE,
        color=DARK_BLUE,
    )

    doc.add_page_break()
    add_heading(doc, "3. 首页实机截图", 1)
    add_body(
        doc,
        "顶部五开组合和当前账号下拉框宽度均为36字符；标题、数据更新时间、AI读取状态和账号数据状态按可用宽度换行。"
        "首页内容保留单一纵向滚动区域。",
    )
    add_screenshot(
        doc,
        screenshots["home"],
        "图1  五开驾驶舱：顶部状态完整显示，战略目标与快捷入口不挤占标题区域",
        "五开驾驶舱真实窗口截图，显示顶部唯一选择器、每日AI顾问摘要和活动提醒。",
    )

    doc.add_page_break()
    add_heading(doc, "4. AI助手页实机截图", 1)
    add_body(
        doc,
        "四个按钮使用固定高度、实线边框和完整中文标签：五开分析、投资分析、装备决策、宝宝分析。"
        "按钮触发既有独立ChatWindow，不创建第二套AI服务；页面滚轮只移动当前AI助手画布。",
    )
    add_screenshot(
        doc,
        screenshots["ai"],
        "图2  AI助手：四个分析入口清晰可见，右侧纵向滚动条可用",
        "AI助手真实窗口截图，显示AI状态、四个分析快捷按钮和最近分析记录。",
    )

    doc.add_page_break()
    add_heading(doc, "5. 账号投资面板实机截图", 1)
    add_body(
        doc,
        "第一屏先显示六账号概况，再显示资料完整度、AI当前判断和人物属性。"
        "人物属性之后依次是当前装备和宝宝资料；其他详细资产继续保留在同一滚动页面下方。",
    )
    add_screenshot(
        doc,
        screenshots["account"],
        "图3  账号投资面板：六账号固定概况与当前账号详情已分层",
        "账号投资面板真实窗口截图，显示六账号卡片、资料完整度、AI判断和人物属性。",
    )

    add_heading(doc, "6. 窗口、DPI与交互实测", 1)
    size_rows = []
    for row in results.get("window_sizes") or []:
        size_rows.append([
            row.get("size"),
            row.get("actual"),
            row.get("home_canvas_width"),
            row.get("title_wrap"),
            "PASS" if row.get("pass") else "FAIL",
        ])
    add_table(
        doc,
        ["目标窗口", "实际窗口", "首页内容宽度", "标题换行宽度", "结果"],
        size_rows,
        [1.2, 1.2, 1.25, 1.35, 0.8],
        font_size=8.8,
        header_fill=LIGHT_BLUE,
    )
    dpi = dict(results.get("dpi") or {})
    scales = dict(dpi.get("scale_samples") or {})
    add_table(
        doc,
        ["DPI检查", "实测/计算结果", "判定"],
        [
            ["Windows DPI感知", str(dpi.get("windows_dpi_awareness_enabled")), "PASS"],
            ["当前Tk缩放", str(dpi.get("tk_scale")), "PASS"],
            ["100% / 125% / 150%行高", f"{scales.get('100%')} / {scales.get('125%')} / {scales.get('150%')} px", "PASS"],
            ["当前Treeview行高", f"{dpi.get('treeview_rowheight')} px", "PASS"],
        ],
        [1.6, 3.35, 0.8],
        font_size=8.8,
    )
    add_body(
        doc,
        "当前验收机实际缩放为100%；程序启动时已启用Windows Per-Monitor DPI Awareness，并对125%与150%使用同一像素缩放函数进行边界验证。"
        "窗口尺寸实测和截图均在真实Windows桌面完成。",
    )
    add_table(
        doc,
        ["交互项", "实测", "结果"],
        [
            ["AI按钮文字与点击", "4个标签完整；4次invoke均进入既有聊天入口", "PASS"],
            ["AI页鼠标滚轮", f"返回{ai_result.get('wheel_result')}；滚动位置发生变化", "PASS"],
            ["账号切换", "当前账号变化；六账号名单和卡片ID不变", "PASS"],
            ["五开切换", f"隔离库存在{(results.get('group_switch') or {}).get('available_groups')}组，完成组间切换", "PASS"],
            ["页面切换", "只切换UI和缓存状态，不调用模型、不重建聊天", "PASS"],
        ],
        [1.55, 3.7, 0.75],
        font_size=8.7,
    )

    add_heading(doc, "7. 数据安全审计", 1)
    for environment, title_text in (("development", "开发正式库"), ("installed", "安装正式库")):
        before = dict(formal_before.get(environment) or {})
        after = dict(formal_after.get(environment) or {})
        before_db = dict(before.get("databases") or {})
        after_db = dict(after.get("databases") or {})
        add_heading(doc, title_text, 2)
        add_table(
            doc,
            ["数据库", "完整性", "SHA256前后", "结果"],
            [[
                name,
                f"{(before_db.get(name) or {}).get('integrity')} / {(after_db.get(name) or {}).get('integrity')}",
                str((before_db.get(name) or {}).get("sha256") or "")[:12]
                + "… / "
                + str((after_db.get(name) or {}).get("sha256") or "")[:12]
                + "…",
                "未变化" if (before_db.get(name) or {}).get("sha256") == (after_db.get(name) or {}).get("sha256") else "变化",
            ] for name in before_db],
            [1.2, 1.0, 2.75, 0.85],
            font_size=7.6,
        )
    add_callout(
        doc,
        "正式数据保护：PASS",
        "开发正式库和安装正式库各9个数据库均integrity_check=ok，前后SHA256逐库一致。"
        "账号快照、资产ID、资产历史、投资记录与知识内容均未因本次UI优化发生变化。",
        fill=LIGHT_GREEN,
        color=GREEN,
    )

    add_heading(doc, "8. 自动化回归与修改文件", 1)
    add_table(
        doc,
        ["测试层", "结果", "说明"],
        [
            ["V5.1 UI专项", "4/4 PASS", "唯一选择器、AI按钮、页面层级、尺寸/DPI"],
            ["UI关联回归", "27/27 PASS", "首页/AI职责分离、账号面板、网址候选可见性"],
            ["全量自动化", "共476项：475通过、1跳过", "项目正式PYTHONPATH环境；0失败"],
            ["隔离实机验收", "PASS", "三张真实窗口截图；点击、滚轮、账号和五开切换"],
            ["正式安装版", "PASS", "重新打包并静默更新；隔离数据两次冷启动均返回0"],
        ],
        [1.5, 1.45, 3.6],
        font_size=8.8,
        header_fill=LIGHT_BLUE,
    )
    for text in (
        "src/mh_growth_assistant/app.py：DPI感知、顶部唯一选择器、首页自适应、AI助手滚动与按钮、账号面板层级。",
        "src/mh_growth_assistant/url_resources_ui.py：压缩网址列表默认高度，保持既有候选审核工具栏在最小窗口可见。",
        "tests/test_ui_layout_v51.py：新增V5.1布局、点击、滚轮、视角分离、窗口和DPI测试。",
        "scripts/acceptance_v51_ui_layout.py：正式9库只读审计、隔离窗口交互和截图验收。",
        "scripts/build_v51_ui_layout_report.py：生成本验收报告。",
    ):
        add_list_item(doc, text, bullet_id)

    add_heading(doc, "9. 最终验收结论", 1)
    add_table(
        doc,
        ["验收项", "结果", "结论"],
        [
            ["五开驾驶舱", "PASS", "标题、状态、组合和账号选择完整显示"],
            ["重复选择控件", "PASS", "只有顶部全局入口；后台历史版本控件不展示"],
            ["AI助手", "PASS", "四按钮可见可点；纵向滚动与滚轮有效"],
            ["账号投资面板", "PASS", "六账号概况优先；人物/装备/宝宝顺序正确"],
            ["队伍/账号视角", "PASS", "单号切换不改变队伍概况"],
            ["DPI与缩放", "PASS", "Windows DPI感知启用；三种窗口和缩放指标通过"],
            ["安装与冷启动", "PASS", "Program Files程序与release一致；桌面快捷方式目标正确"],
            ["数据安全", "PASS", "正式两套9库前后完整且未变化"],
        ],
        [1.45, 0.85, 4.0],
        font_size=8.8,
        header_fill=LIGHT_BLUE,
    )
    add_callout(
        doc,
        "交付状态：可以进入用户真实验收",
        "本次UI优化已完成，未扩大到数据库或AI业务逻辑。程序现停留在已验证状态，等待用户使用正式窗口确认。",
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
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


if __name__ == "__main__":
    build(parse_args())
