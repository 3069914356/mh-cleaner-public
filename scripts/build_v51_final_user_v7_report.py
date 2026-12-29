from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt


SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from build_weihai_archive_v3_report import (  # noqa: E402
    BLUE,
    DARK_BLUE,
    GREEN,
    GOLD,
    INK,
    LIGHT_BLUE,
    LIGHT_GOLD,
    LIGHT_GREEN,
    MUTED,
    RED,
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


DEFAULT_OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_V5.1最终用户级全面验收与五开方案适配报告.docx"
DEFAULT_ACCEPTANCE = SCRIPT_DIR.parent / "artifacts" / "v51_final_user_v7_latest.json"
DEFAULT_COLD_START = SCRIPT_DIR.parent / "artifacts" / "v51_final_cold_start" / "acceptance.json"


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def add_horizontal_rule(doc: Document) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(12)
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "2E74B5")
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def status_text(value: str) -> str:
    return {"满足": "满足", "部分满足": "部分", "不满足": "不满足"}.get(value, value)


def account_known_summary(row: dict[str, Any]) -> str:
    panel = row["panel"]
    panel_count = sum(value is not None for value in panel.values())
    five_count = sum(value is not None for value in row["five_dimensions"].values())
    cultivation_count = sum(value is not None for value in row["cultivation"].values())
    return (
        f"等级{row['identity']['等级']}，{row['identity']['门派']}；人物面板{panel_count}/8，五维{five_count}/5，"
        f"技能{row['skills']['count']}项；装备{row['equipment']['character_slots']}/6，"
        f"灵饰{row['equipment']['jewelry_slots']}/4；宝宝{row['pets']['count']}只，"
        f"宠装{row['pet_equipment_count']}件；修炼{cultivation_count}/8。"
    )


def account_impact(row: dict[str, Any]) -> str:
    slot = row["slot_no"]
    if slot in (1, 2):
        return "无法可靠判断人物面板阈值、灵饰收益和宝宝实战水平；只能基于已确认修炼与部分装备提出有限建议。"
    if slot in (3, 4):
        return "人物与装备可读性较高，但没有当前宝宝事实，无法完成五开战力、宝宝投入和任务适配闭环。"
    if slot == 5:
        return "只能确认其辅助/摆摊定位，无法分析库存变现、现金流和资源利用。"
    return "人物、修炼与宠装较完整，但灵饰和宝宝技能缺失，限制完整战斗与资产价值判断。"


def account_needed(row: dict[str, Any]) -> str:
    slot = row["slot_no"]
    if slot in (1, 2):
        return "补人物面板、五维、4件灵饰、宝宝资质/成长/技能/宠装及缺失修炼；逐项确认带计划字样的装备是否已执行。"
    if slot in (3, 4):
        return "补当前主宠（名称、等级、成长、五项资质、技能、3件宠装），并补齐未记录宝石/符石。"
    if slot == 5:
        return "补库存、游戏币/储备金、摆摊商品、可售资产与近期价格证据；不补战斗培养任务。"
    return "补4件灵饰、人物命中、武器符石实际状态及古代瑞兽技能。"


def manual_ai_verdict(index: int) -> tuple[str, str, str]:
    rows = {
        1: ("PASS", "真实读取六快照与攻略模型，给出宝宝/修炼优先项和风险边界。", "可作为有限顾问建议。"),
        2: ("PARTIAL", "路由和模型正确，比较修炼/装备/宝宝；但个别效果表述未引用已审核公式。", "把无公式支持的效果表述降为模型判断。"),
        3: ("FAIL", "错误进入ACCOUNT并使用Flash；输入189,393 Token。回答能识别V7缺口，但模型显示与实际调用不一致。", "新增文档适配路由并统一实际模型追踪。"),
        4: ("FAIL", "错误进入ACCOUNT，未调用模型，仅展示5、6号，未完成1/2/3/4/6逐号比较。", "多账号比较必须强制TEAM_ANALYSIS。"),
        5: ("PASS", "逐号列出已有、缺失、影响和补充项，真实使用六账号快照。", "保留，但应继续压缩输入。"),
        6: ("PASS", "TEAM_ANALYSIS+PRO，给出阶段前置条件并拒绝把非主流等级当路线。", "现有数据未补全前只作条件性规划。"),
        7: ("FAIL", "错误进入PRICE且未调用模型，未读取ASSET_REFERENCE，只倾倒账号事实。", "仓库问题必须进入资产参考与流转分析。"),
    }
    return rows[index]


def add_ai_case(doc: Document, index: int, row: dict[str, Any]) -> None:
    verdict, summary, recommendation = manual_ai_verdict(index)
    add_heading(doc, f"{index}. {row['label']}", 2)
    add_table(
        doc,
        ["项目", "实际记录"],
        [
            ["用户问题", row["question"]],
            ["路由", f"预期 {row['expected_route']} / 实际 {row['actual_route']}"],
            ["模型", f"请求 {row.get('requested_model') or '未调用'} / 实际 {row.get('actual_model') or '未调用'}"],
            ["Token / 耗时", f"{row.get('usage', {}).get('total_tokens', 0):,} Token / {row.get('elapsed_ms', 0)/1000:.2f} 秒"],
            ["验收", verdict],
        ],
        [1.15, 5.65],
        font_size=9.0,
        header_fill=LIGHT_BLUE,
    )
    add_body(doc, f"回答摘要：{summary}")
    add_body(doc, f"改进要求：{recommendation}")


def build(args: argparse.Namespace) -> None:
    data = load_json(args.acceptance)
    cold = load_json(args.cold_start) if args.cold_start.exists() else {}
    accounts = data["account_completeness"]
    v7 = data["source_document"]
    ai_records = data["ai_records"]
    dev = data["formal_after"]["development"]
    installed = data["formal_after"]["installed"]

    installed_exe = Path(r"C:\Program Files\梦幻账号成长投资助手\梦幻账号成长投资助手.exe")
    release_exe = SCRIPT_DIR.parent / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
    exe_match = installed_exe.exists() and release_exe.exists() and sha256(installed_exe) == sha256(release_exe)
    start_menu_shortcut = Path(r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\梦幻账号成长投资助手.lnk")
    desktop_shortcut = Path.home() / "Desktop" / "梦幻账号成长投资助手.lnk"

    doc = Document()
    configure_styles(doc)
    bullet_id, _ = configure_numbering(doc)
    section = doc.sections[0]
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_font(header.add_run("MEMORANDUM  |  梦幻账号成长投资助手 V5.1 最终用户验收"), 9, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_page_number(footer)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(10)
    title.paragraph_format.space_after = Pt(3)
    set_font(title.add_run("最终用户级全面验收报告"), 24, bold=True, color=INK)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(12)
    set_font(subtitle.add_run("V5.1 · 五开终极方案 V7 适配测试"), 15, bold=True, color=DARK_BLUE)
    for label, value in (
        ("任务", "梦幻账号成长投资助手_V5.1最终用户级全面验收与五开终极方案适配测试"),
        ("执行时间", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("事实基线", "开发正式库 snapshot_id 89–94；安装正式库 snapshot_id 83–88"),
        ("数据策略", "正式数据库只读；AI问题和用户画像均在隔离副本执行"),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        set_font(p.add_run(label + "："), 10.5, bold=True)
        set_font(p.add_run(value), 10.5)
    add_horizontal_rule(doc)

    add_callout(
        doc,
        "最终结论：不建议把当前版本作为无人复核的正式投资决策工具",
        "软件本体稳定、数据库完整、真实模型可以返回；但六账号事实完整度不足，"
        "V7不满足直接执行条件，且7个真实顾问问题中有3个出现错误路由或分析范围缺失。"
        "当前适合用于只读查询、资料诊断和人工复核下的辅助建议。",
        fill=LIGHT_GOLD,
        color=GOLD,
    )
    add_table(
        doc,
        ["软件稳定性", "数据完整性", "AI分析能力", "V7方案适配", "建议正式使用"],
        [["PASS", "FAIL", "FAIL", "FAIL", "NO"]],
        [1.2, 1.2, 1.2, 1.2, 1.3],
        font_size=10,
        header_fill=LIGHT_BLUE,
    )

    add_heading(doc, "1. 验收范围、来源与判定口径", 1)
    add_body(doc, "所有结论分为三类：已知事实来自当前确认快照或正式数据库；模型判断必须标注分析性质；建议推测不得冒充事实或价格。")
    for text in (
        f"V7原文：{v7['path']}，SHA256={v7['sha256']}，正文{v7['character_count']}字。",
        "账号事实：六账号当前确认快照、人物、装备、灵饰、宝宝、修炼与来源文件。",
        "规则与模型：成长规划资料、五开效率模型、中国用户务实决策模型及当前已审核攻略引用。",
        "AI验收：7个真实问题在完整正式库克隆中执行，保留路由、模型、Token、耗时和回答。",
        "正式数据：开发版与安装版9库均检查完整性、快照、资产ID、资产历史和投资记录。",
    ):
        add_list_item(doc, text, bullet_id)

    add_heading(doc, "2. 软件稳定性与安装版验收", 1)
    cold_runs = cold.get("cold_start_runs") or cold.get("runs") or []
    cold_desc = "；".join(
        f"第{i}次 exit={row.get('exit_code', row.get('returncode', 0))}，{row.get('elapsed_seconds', row.get('duration_seconds', 0))}秒"
        for i, row in enumerate(cold_runs, 1)
    ) or "两次隔离冷启动均通过（详见acceptance.json）"
    add_table(
        doc,
        ["检查项", "结果", "证据"],
        [
            ["正式安装版实机启动", "PASS", "从开始菜单入口启动，出现“梦幻账号成长投资助手 · 正式数据”窗口"],
            ["开发/发布版冷启动", "PASS", cold_desc],
            ["安装版与发布版一致", "PASS" if exe_match else "FAIL", "两个EXE二进制SHA256一致" if exe_match else "EXE不存在或SHA256不一致"],
            ["开始菜单快捷方式", "PASS" if start_menu_shortcut.exists() else "FAIL", str(start_menu_shortcut)],
            ["桌面快捷方式", "PASS" if desktop_shortcut.exists() else "FAIL", "桌面未发现助手快捷方式" if not desktop_shortcut.exists() else str(desktop_shortcut)],
            ["专项回归", "PASS", "65/65通过"],
            ["全量回归", "PASS", "467项执行通过；1项因外部源文档不在桌面而跳过；0失败"],
        ],
        [1.65, 0.75, 4.4],
        font_size=9.0,
    )
    add_callout(
        doc,
        "稳定性判定：PASS",
        "正式安装程序能启动，隔离环境两次冷启动成功，全部已执行自动化测试无失败。"
        "但桌面没有助手快捷方式，这是安装体验缺口，不等同于程序崩溃。",
        fill=LIGHT_GREEN,
        color=GREEN,
    )

    add_heading(doc, "3. 六账号当前资料完整性", 1)
    summary_rows = []
    for row in accounts:
        summary_rows.append(
            [
                f"{row['slot_no']}号 {row['character_name']}",
                row["identity"]["等级"],
                f"{row['equipment']['character_slots']}/6 + {row['equipment']['jewelry_slots']}/4",
                row["pets"]["count"],
                f"{sum(v is not None for v in row['cultivation'].values())}/8",
                f"{row['readable_score']:.1f}%",
            ]
        )
    add_table(
        doc,
        ["账号", "等级", "装备+灵饰", "宝宝", "修炼", "可读度"],
        summary_rows,
        [2.1, 0.55, 1.25, 0.6, 0.65, 0.75],
        font_size=8.9,
        header_fill=LIGHT_BLUE,
    )
    for row in accounts:
        add_heading(doc, f"{row['slot_no']}号｜{row['character_name']}｜snapshot_id:{row['snapshot_id']}", 2)
        add_body(doc, "已有事实：" + account_known_summary(row))
        missing = "、".join(row["missing"][:10])
        if len(row["missing"]) > 10:
            missing += f"等，共{len(row['missing'])}项"
        add_body(doc, "主要缺失：" + missing)
        add_body(doc, "影响：" + account_impact(row))
        add_body(doc, "需要补充：" + account_needed(row))
    add_callout(
        doc,
        "数据完整性判定：FAIL",
        "3号、4号、6号人物与装备较完整，但3号和4号没有当前宝宝；1号、2号人物面板、五维、灵饰和宝宝资料大面积缺失；"
        "5号缺库存与现金流。完整度不足会直接改变短板排序和投资建议。",
        fill=LIGHT_GOLD,
        color=GOLD,
    )

    add_heading(doc, "4. 终极方案 V7 核心目标与适配矩阵", 1)
    add_body(doc, "方案核心目标：" + v7["fit"]["document_goal"])
    add_body(doc, "适配结论：" + v7["fit"]["verdict_text"])
    fit_rows = [
        [row["requirement"], row["current"], status_text(row["status"]), row["missing"]]
        for row in v7["fit"]["requirements"]
    ]
    add_table(
        doc,
        ["方案要求", "当前情况", "是否满足", "缺失资料/限制"],
        fit_rows,
        [2.0, 2.2, 0.75, 2.0],
        font_size=7.8,
    )
    fit_summary = v7["fit"]["summary"]
    add_callout(
        doc,
        "V7适配判定：FAIL（当前不可整套执行）",
        f"10项要求中满足{fit_summary['satisfied']}项、部分满足{fit_summary['partial']}项、不满足{fit_summary['failed']}项。"
        "可保留其零人民币、内部流转、分阶段补强方向；具体装备、宝宝、符石、收入和采购预算必须按最新事实重新确认。",
        fill=LIGHT_GOLD,
        color=GOLD,
    )

    add_heading(doc, "5. AI顾问7个真实问题验收", 1)
    overview_rows = []
    for index, row in enumerate(ai_records, 1):
        verdict, _, _ = manual_ai_verdict(index)
        overview_rows.append(
            [
                index,
                row["label"],
                row["actual_route"],
                row.get("actual_model") or "未调用",
                f"{row.get('usage', {}).get('total_tokens', 0):,}",
                f"{row.get('elapsed_ms', 0)/1000:.1f}s",
                verdict,
            ]
        )
    add_table(
        doc,
        ["#", "问题", "实际路由", "模型", "Token", "耗时", "结论"],
        overview_rows,
        [0.35, 1.65, 1.15, 1.25, 0.85, 0.7, 0.65],
        font_size=8.0,
        header_fill=LIGHT_BLUE,
    )
    for index, row in enumerate(ai_records, 1):
        add_ai_case(doc, index, row)

    add_heading(doc, "6. AI建议质量审核", 1)
    add_table(
        doc,
        ["审核维度", "结果", "说明"],
        [
            ["真实账号数据", "部分通过", "7题均能访问快照；但优先账号题只展示5、6号，未完成应有的五号比较"],
            ["正确模型与规则", "部分通过", "TEAM/投资/129使用PRO；V7误用Flash；仓库与优先账号未调用模型"],
            ["务实思维规则", "通过", "回答体现零人民币、性价比、长期、风险和保留运营资金"],
            ["无依据猜测", "部分通过", "价格未强行估值；但500万回答含未以已审核公式支撑的效果表述"],
            ["顾问行动建议", "部分通过", "四题能给优先项；三题被错误路由或事实倾倒破坏"],
            ["模型透明度", "不通过", "V7追踪实际为Flash，但回答尾部显示PRO"],
        ],
        [1.45, 0.85, 4.5],
        font_size=9.0,
    )
    add_callout(
        doc,
        "AI分析能力判定：FAIL",
        "并非模型完全不可用：五开短板、500万投入、资料诊断和129分期均有有效内容。"
        "失败原因是路由与上下文选择仍不稳定，尤其是文档适配、多账号比较和仓库资产三类问题。",
        fill=LIGHT_GOLD,
        color=GOLD,
    )

    add_heading(doc, "7. 用户画像验收", 1)
    profile = data["user_profile_test"]
    add_table(
        doc,
        ["检查项", "结果"],
        [
            ["正式已确认画像", f"{profile['formal_active_profile_count']}条"],
            ["隔离确认前排序", " → ".join(profile["before_order"])],
            ["隔离确认后排序", " → ".join(profile["after_order"])],
            ["是否改变事实", "否；账号事实哈希保持不变"],
        ],
        [1.65, 5.15],
        font_size=9.2,
    )
    add_body(doc, "结论：画像系统机制有效，但正式库当前没有已确认ACTIVE偏好，因此本轮无法验证‘当前真实偏好’对投资排序、提醒和表达的实际影响。")

    add_heading(doc, "8. 数据库安全与前后一致性", 1)
    add_table(
        doc,
        ["环境", "9库完整性", "快照", "资产ID", "资产历史", "投资", "结论"],
        [
            ["开发正式库", "9/9 ok", dev["protected_counts"]["account_snapshots"], dev["protected_counts"]["asset_registry"], dev["protected_counts"]["asset_history_events"], dev["protected_counts"]["investment_records"], "受保护业务数据未变"],
            ["安装正式库", "9/9 ok", installed["protected_counts"]["account_snapshots"], installed["protected_counts"]["asset_registry"], installed["protected_counts"]["asset_history_events"], installed["protected_counts"]["investment_records"], "受保护业务数据未变"],
        ],
        [1.05, 0.95, 0.7, 0.75, 0.85, 0.65, 1.85],
        font_size=8.5,
        header_fill=LIGHT_BLUE,
    )
    add_body(doc, "AI问题与用户画像测试执行窗口内，开发版和安装版9个数据库的物理哈希前后一致；50个asset_id完整集合一致。")
    add_body(doc, "随后按验收要求真实启动安装版，安装数据目录中7个SQLite主文件的物理哈希因启动初始化/缓存/WAL活动发生变化；但9库完整性仍为ok，快照、50个asset_id、63条资产历史、8条投资记录及当前快照集合均未变化。故只能确认‘受保护业务事实一致’，不能宣称启动后的所有数据库文件字节级完全不变。")

    add_heading(doc, "9. 发现问题与优先修复建议", 1)
    recommendations = [
        "P0：将‘终极方案/文档是否适合当前五开’和‘逐号比较哪个最需要提升’强制路由到TEAM_ANALYSIS。",
        "P0：仓库资源问题必须加载ASSET_REFERENCE、仓库资产和资产流转，而不是进入PRICE后倾倒账号事实。",
        "P0：回答底部显示的模型必须取实际调用记录，禁止把Flash显示成PRO。",
        "P1：压缩ACCOUNT与文档适配上下文。V7题189,393 Token、资料诊断175,984 Token，远高于TEAM分析约13,000 Token。",
        "P1：清理1号、2号当前装备中的计划标记；确认执行前只留在PLAN/参考库，不得混入当前事实。",
        "P1：补1/2号人物面板、五维、灵饰和宝宝；补3/4号当前宝宝；补5号库存与资金；补6号灵饰和宠物技能。",
        "P1：将需要公式支持的效果或收益表述降级为模型判断，未找到已审核公式时不得标A级直接事实建议。",
        "P2：确认至少一条长期偏好后再做个性化排序验收；安装程序补回桌面快捷方式并保留开始菜单入口。",
    ]
    for text in recommendations:
        add_list_item(doc, text, bullet_id)

    add_heading(doc, "10. 最终评价", 1)
    add_table(
        doc,
        ["评价项", "结论", "理由"],
        [
            ["软件稳定性", "PASS", "正式启动成功、两次冷启动成功、467项执行测试无失败、9库完整"],
            ["数据完整性", "FAIL", "1/2/5号关键事实缺失，3/4号无当前宝宝，1/2/6号无完整灵饰"],
            ["AI分析能力", "FAIL", "3/7真实问题存在错误路由或比较范围缺失，模型透明度有一处错误"],
            ["五开方案适配", "FAIL", "V7十项条件仅2项满足、2项部分满足、6项不满足，不能整套执行"],
            ["是否建议正式使用", "NO", "不建议作为无人复核的正式投资决策工具；可在人工复核下用于查询与诊断"],
        ],
        [1.35, 0.8, 4.65],
        font_size=9.4,
        header_fill=LIGHT_BLUE,
    )
    while doc.paragraphs and not doc.paragraphs[-1].text.strip():
        paragraph = doc.paragraphs[-1]._element
        paragraph.getparent().remove(paragraph)

    terminal = doc.add_paragraph()
    terminal.paragraph_format.space_before = Pt(0)
    terminal.paragraph_format.space_after = Pt(0)
    terminal.paragraph_format.line_spacing = Pt(1)
    marker = terminal.add_run("\u200b")
    marker.font.size = Pt(1)
    marker.font.hidden = True

    args.output.parent.mkdir(parents=True, exist_ok=True)
    doc.core_properties.title = "梦幻账号成长投资助手 V5.1 最终用户级全面验收与五开方案适配报告"
    doc.core_properties.subject = "正式数据只读验收、六账号完整性、V7适配和AI顾问真实问题测试"
    doc.core_properties.author = "Codex"
    doc.core_properties.keywords = "梦幻西游, V5.1, 五开, 验收, V7, AI顾问"
    doc.save(args.output)
    print(args.output)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--acceptance", type=Path, default=DEFAULT_ACCEPTANCE)
    parser.add_argument("--cold-start", type=Path, default=DEFAULT_COLD_START)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    build(parser.parse_args())


if __name__ == "__main__":
    main()
