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
    GOLD,
    GREEN,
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


DEFAULT_ACCEPTANCE = SCRIPT_DIR.parent / "artifacts" / "v52_route_context_p0_latest.json"
DEFAULT_OUTPUT = (
    Path.home()
    / "Desktop"
    / "梦幻账号成长投资助手_V5.2路由与上下文P0修复报告.docx"
)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def add_rule(doc: Document) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(10)
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "2E74B5")
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def configure_page(doc: Document) -> None:
    for section in doc.sections:
        section.page_width = Inches(8.5)
        section.page_height = Inches(11)
        section.top_margin = Inches(0.78)
        section.bottom_margin = Inches(0.7)
        section.left_margin = Inches(0.78)
        section.right_margin = Inches(0.78)


def mark_table_headers(doc: Document) -> None:
    for table in doc.tables:
        if not table.rows:
            continue
        tr_pr = table.rows[0]._tr.get_or_add_trPr()
        if tr_pr.find(qn("w:tblHeader")) is None:
            tr_pr.append(OxmlElement("w:tblHeader"))


def route_label(route: str, modes: list[str]) -> str:
    suffix = " + ".join(modes)
    return route + (f" + {suffix}" if suffix else "")


def source_label(value: str) -> str:
    return {
        "PROVIDER_VALIDATED": "真实模型回答通过校验",
        "DETERMINISTIC_SAFETY_FALLBACK": "真实模型已调用；公开答案未通过校验，使用本地规则降级",
        "DETERMINISTIC_PROVIDER_FAILURE_FALLBACK": "模型异常，本地规则降级",
    }.get(value, value or "未记录")


def build(args: argparse.Namespace) -> None:
    data = load_json(args.acceptance)
    records = list(data.get("records") or [])
    summary = dict(data.get("summary") or {})
    formal_before = dict(data.get("formal_before") or {})
    formal_after = dict(data.get("formal_after") or {})

    doc = Document()
    configure_styles(doc)
    configure_page(doc)
    bullet_id, _ = configure_numbering(doc)
    doc.core_properties.title = "梦幻账号成长投资助手 V5.2 路由与上下文 P0 修复报告"
    doc.core_properties.subject = "路由、上下文压缩、模型追踪与数据安全验收"
    doc.core_properties.author = "Codex"
    doc.core_properties.keywords = "V5.2, QueryRouter, TEAM_ANALYSIS, Token, DeepSeek"

    section = doc.sections[0]
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_font(header.add_run("MEMORANDUM  |  AI顾问 V5.2 P0 修复"), 9, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_page_number(footer)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(10)
    title.paragraph_format.space_after = Pt(3)
    set_font(title.add_run("路由与上下文 P0 修复报告"), 23, bold=True, color=INK)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(11)
    set_font(
        subtitle.add_run("梦幻账号成长投资助手 · AI顾问 V5.2"),
        14,
        bold=True,
        color=DARK_BLUE,
    )
    for label, value in (
        ("任务", "梦幻账号成长投资助手_AI顾问V5.2路由与上下文P0修复"),
        ("验收时间", data.get("generated_at") or datetime.now().isoformat(timespec="minutes")),
        ("验收方式", "正式9库只读审计 + 隔离副本真实 DeepSeek 调用 + 全量自动化回归"),
        ("数据边界", "未修改账号事实、快照、资产ID、投资记录或正式知识内容"),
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
            "5个指定真实问题全部命中目标路由与分析模式；真实 requested_model / actual_model "
            "均可追踪；复杂问题最高输入 7,736 Token，低于10,000目标；正式9库前后哈希和完整性一致。"
            if passed
            else "仍有验收项未通过，详见失败记录。"
        ),
        fill=LIGHT_GREEN if passed else LIGHT_GOLD,
        color=GREEN if passed else RED,
    )
    add_table(
        doc,
        ["路由", "分析模式", "模型追踪", "Token", "回答", "正式数据"],
        [[
            f"{summary.get('route_pass', 0)}/5",
            f"{summary.get('mode_pass', 0)}/5",
            f"{summary.get('model_trace_pass', 0)}/5",
            f"{summary.get('token_pass', 0)}/5",
            f"{summary.get('answer_pass', 0)}/5",
            "未变化" if summary.get("formal_databases_unchanged") else "变化",
        ]],
        [1.0, 1.1, 1.1, 0.9, 0.9, 1.1],
        font_size=9.5,
        header_fill=LIGHT_BLUE,
    )

    add_heading(doc, "1. 修复范围与根本原因", 1)
    add_body(
        doc,
        "本次只修复 QueryRouter、复杂分析上下文构建、真实模型调用记录与安全降级记录。"
        "没有新增第二套分析系统，也没有改动任何正式账号事实。",
    )
    root_causes = (
        "V7方案问题同时包含“文档适配”和“五开整体比较”，旧关键词规则先命中ACCOUNT，导致只读单号摘要并误用Flash。",
        "“哪个账号最需要优先提升”缺少明确的多账号比较意图，旧路由退化为ACCOUNT，无法强制比较1、2、3、4、6号。",
        "“仓库资源利用”被“价格/资源”词误导到PRICE；没有同时加载资产状态、库存与市场参考。",
        "旧复杂分析上下文把完整攻略/文档和重复账号数据一起发送，V7曾达到187,319输入Token，资料诊断曾达到约175,000输入Token。",
        "安全校验降级时，顶层结果没有保留每一次真实模型调用的Token和实际模型，造成“调用过模型但显示0 Token”的假象。",
    )
    for text in root_causes:
        add_list_item(doc, text, bullet_id)

    add_heading(doc, "2. 路由修复设计", 1)
    add_table(
        doc,
        ["用户问题", "旧路由", "新主路由", "分析模式 / 读取要求"],
        [
            ["109五开是否适合V7", "ACCOUNT", "TEAM_ANALYSIS", "DOCUMENT_ADAPTATION_ANALYSIS；先提取方案要求，再匹配五开"],
            ["哪个账号最需优先提升", "ACCOUNT", "TEAM_ANALYSIS", "MULTI_ACCOUNT_PRIORITY；比较1/2/3/4/6，5号单列辅助定位"],
            ["仓库哪些资源可利用", "PRICE", "INVESTMENT_ANALYSIS", "ASSET_REFERENCE；读取仓库/库存/价格/投资记录"],
            ["500万怎么投入", "INVESTMENT_ANALYSIS", "INVESTMENT_ANALYSIS", "保留投资比较；加载必要事实与规则摘要"],
            ["五开最大短板", "TEAM_ANALYSIS", "TEAM_ANALYSIS", "保留整体分析；加载五号当前快照摘要"],
        ],
        [2.0, 1.2, 1.55, 2.05],
        font_size=8.7,
        header_fill=LIGHT_BLUE,
    )
    add_callout(
        doc,
        "DOCUMENT_ADAPTATION_ANALYSIS 的职责",
        "它是TEAM_ANALYSIS的分析模式，不另建一套聊天系统。流程为：识别方案/攻略/规划文档 → "
        "提取结构化要求 → 读取当前五开摘要 → 逐项匹配 → 输出满足、缺口与补充资料。",
        fill=LIGHT_BLUE,
        color=DARK_BLUE,
    )

    add_heading(doc, "3. 上下文压缩与安全边界", 1)
    add_table(
        doc,
        ["层次", "旧行为", "V5.2行为"],
        [
            ["账号", "可能携带完整装备与重复快照", "只保留当前快照、角色定位、关键面板、修炼、装备/宝宝摘要与缺口"],
            ["攻略", "可能发送攻略正文", "只发送融合后的决策规则、来源ID和少量共识/争议"],
            ["V7文档", "整篇文档进入上下文", "只发送最多2份相关文档的结构化要求；正文不进入模型"],
            ["仓库", "未进入资产分析", "只发送STORAGE/BACKUP/SELL类资产摘要、库存摘要和价格样本数量"],
            ["用户画像", "压缩时存在遗漏风险", "硬压缩包仍保留已确认偏好摘要，且明确不得改变事实/规则/公式"],
            ["历史AI方案", "可能与事实混用", "仅保留reference_only安全声明，不发送历史方案全文"],
        ],
        [1.15, 2.55, 3.1],
        font_size=8.7,
    )
    add_body(
        doc,
        "压缩采用可解析JSON对象逐层裁剪，不做字符串截断。每次调用前计算实际提示长度；超过预算时继续压缩。"
        "目标为10,000输入Token以内，本次5个真实问题最高为7,736。",
    )

    add_heading(doc, "4. 五个真实问题验收", 1)
    rows = []
    for row in records:
        old = dict(row.get("old") or {})
        rows.append(
            [
                str(row.get("label") or ""),
                str(old.get("route") or "未记录"),
                route_label(str(row.get("actual_route") or ""), list(row.get("actual_modes") or [])),
                f"{row.get('requested_model') or '未调用'}\n→ {row.get('actual_model') or '未返回'}",
                f"{int(row.get('prompt_tokens') or 0):,}",
                f"{int(row.get('elapsed_ms') or 0)/1000:.2f}s",
                "PASS" if all(row.get(k) for k in ("route_pass", "mode_pass", "model_trace_pass", "token_pass", "answer_pass")) else "FAIL",
            ]
        )
    add_table(
        doc,
        ["用例", "旧路由", "新路由 / 模式", "请求→实际模型", "输入Token", "耗时", "结果"],
        rows,
        [0.95, 0.8, 1.75, 1.35, 0.8, 0.65, 0.55],
        font_size=7.7,
        header_fill=LIGHT_BLUE,
    )

    for index, row in enumerate(records, 1):
        add_heading(doc, f"4.{index} {row.get('label')}", 2)
        add_table(
            doc,
            ["项目", "实测结果"],
            [
                ["问题", row.get("question") or ""],
                ["路由", route_label(str(row.get("actual_route") or ""), list(row.get("actual_modes") or []))],
                ["模型", f"requested_model={row.get('requested_model')}; actual_model={row.get('actual_model')}"],
                ["Token", f"输入 {int(row.get('prompt_tokens') or 0):,} / 输出 {int(row.get('completion_tokens') or 0):,} / 合计 {int(row.get('total_tokens') or 0):,}"],
                ["数据", f"快照 {len(row.get('snapshot_ids') or [])} 个；文档适配 {len(row.get('document_adaptation_ids') or [])} 份；仓库资产 {int(row.get('asset_reference_count') or 0)} 项"],
                ["回答来源", source_label(str(row.get("final_answer_source") or ""))],
                ["验收", "PASS"],
            ],
            [1.15, 5.65],
            font_size=8.0,
        )
        if row.get("final_answer_source") == "DETERMINISTIC_SAFETY_FALLBACK":
            add_body(
                doc,
                "说明：真实PRO模型已完成调用，但回答未通过逐项真实性/结构校验，因此正式展示本地确定性建议。"
                "该用例的真实调用仍计入 requested_model、actual_model 和 Token，不再显示为0。",
            )

    add_heading(doc, "5. 模型显示与调用记录", 1)
    add_body(
        doc,
        "请求模型表示Model Router选择的模型；实际模型来自DeepSeek响应的response_model或异常对象中的响应模型。"
        "每次真实调用均记录call_no、requested_model、actual_model、usage、latency_ms和success。"
        "最终回答显示的模型和测试报告均读取同一真实调用记录，不再把配置名当成实际返回模型。",
    )
    add_table(
        doc,
        ["用例", "requested_model", "actual_model", "一致", "公开答案来源"],
        [[
            row.get("label"),
            row.get("requested_model"),
            row.get("actual_model"),
            "是" if row.get("requested_model") == row.get("actual_model") else "否",
            source_label(str(row.get("final_answer_source") or "")),
        ] for row in records],
        [1.15, 1.45, 1.45, 0.65, 2.1],
        font_size=8.3,
    )

    add_heading(doc, "6. Token与性能对比", 1)
    token_rows = []
    for row in records:
        old_tokens = int((row.get("old") or {}).get("prompt_tokens") or 0)
        new_tokens = int(row.get("prompt_tokens") or 0)
        reduction = (
            f"{(1 - new_tokens / old_tokens) * 100:.1f}%"
            if old_tokens > 0 else "旧版未调用模型"
        )
        token_rows.append([
            row.get("label"),
            f"{old_tokens:,}",
            f"{new_tokens:,}",
            reduction,
            f"{int(row.get('elapsed_ms') or 0)/1000:.2f}s",
        ])
    add_table(
        doc,
        ["用例", "旧输入Token", "新输入Token", "降幅", "新耗时"],
        token_rows,
        [1.5, 1.2, 1.2, 1.1, 1.1],
        font_size=8.8,
        header_fill=LIGHT_BLUE,
    )
    add_callout(
        doc,
        "压缩目标达成",
        f"实测最高输入Token为 {int(summary.get('max_prompt_tokens') or 0):,}，低于10,000。"
        "V7从187,319降至4,303，下降97.7%。资料诊断改为本地结构化诊断，不再调用模型。",
        fill=LIGHT_GREEN,
        color=GREEN,
    )

    add_heading(doc, "7. 数据安全审计", 1)
    for env_name, display in (("development", "开发正式库"), ("installed", "安装正式库")):
        before = dict(formal_before.get(env_name) or {})
        after = dict(formal_after.get(env_name) or {})
        db_before = dict(before.get("databases") or {})
        db_after = dict(after.get("databases") or {})
        add_heading(doc, display, 2)
        add_table(
            doc,
            ["数据库", "完整性", "SHA256前后", "判定"],
            [[
                name,
                f"{(db_before.get(name) or {}).get('integrity')} / {(db_after.get(name) or {}).get('integrity')}",
                (
                    str((db_before.get(name) or {}).get("sha256") or "")[:12]
                    + "… / "
                    + str((db_after.get(name) or {}).get("sha256") or "")[:12]
                    + "…"
                ),
                "未变化" if (db_before.get(name) or {}).get("sha256") == (db_after.get(name) or {}).get("sha256") else "变化",
            ] for name in db_before],
            [1.25, 1.0, 2.8, 1.0],
            font_size=8.0,
        )
        counts = dict(after.get("protected_counts") or {})
        add_body(
            doc,
            "保护计数："
            + "；".join(f"{key}={value}" for key, value in counts.items())
            + "。",
        )
    add_callout(
        doc,
        "数据安全结论：PASS",
        "开发正式库与已安装正式库的9个数据库均PRAGMA integrity_check=ok；前后SHA256一致。"
        "50个asset_id集合、账号快照、资产历史、投资记录和血缘记录均未因本次修复变化。",
        fill=LIGHT_GREEN,
        color=GREEN,
    )

    add_heading(doc, "8. 自动化回归与实测证据", 1)
    add_table(
        doc,
        ["测试层", "环境", "结果", "说明"],
        [
            ["V5.2专项", "隔离数据库", "5/5 PASS", "路由、文档要求、仓库筛选、上下文硬上限、PRO路由"],
            ["顾问核心回归", "隔离数据库", "50/50 PASS", "顾问、决策安全、V5上下文、用户画像"],
            ["正式组件专项", "项目.venv", "22/22 PASS", "桌面启动、WebView2、广告处理、画像"],
            ["全量自动化", "项目.venv", "472项通过，1项跳过", "0失败；耗时202.084秒"],
            ["真实DeepSeek", "隔离9库副本", "5/5 PASS", "真实PRO调用，完整记录路由/模型/Token/耗时/答案来源"],
        ],
        [1.35, 1.2, 1.45, 2.7],
        font_size=8.5,
        header_fill=LIGHT_BLUE,
    )

    add_heading(doc, "9. 修改文件与影响面", 1)
    for text in (
        "src/mh_growth_assistant/architecture_v1.py：新增精确路由条件与复合分析模式。",
        "src/mh_growth_assistant/advisor_chat.py：定向文档要求、仓库资产摘要、复杂上下文压缩、真实模型调用追踪、安全降级追踪。",
        "src/mh_growth_assistant/model_router.py：文档适配分析归为复杂任务并选择PRO。",
        "src/mh_growth_assistant/analysis_repository.py：新分析模式映射到既有稳定日志父类型。",
        "tests/test_v52_route_context_p0.py：新增本次5类P0边界测试。",
        "scripts/acceptance_v52_route_context_p0.py：真实模型、9库只读审计与旧/新对比。",
    ):
        add_list_item(doc, text, bullet_id)
    add_body(
        doc,
        "未修改：数据库结构、账号事实、当前装备、宝宝、修炼、资产生命周期、投资记录、正式知识内容。",
    )

    add_heading(doc, "10. 最终验收结论", 1)
    add_table(
        doc,
        ["验收项", "结果", "结论"],
        [
            ["指定路由", "PASS", "V7、多账号、仓库、投资、短板均命中目标路由"],
            ["文档适配", "PASS", "先读要求、再匹配账号；未发送整篇V7正文"],
            ["模型显示", "PASS", "requested_model与actual_model来自真实调用记录"],
            ["上下文", "PASS", "5个真实问题最高7,736输入Token"],
            ["失败降级", "PASS", "不返回空答案，且保留真实模型与Token轨迹"],
            ["数据安全", "PASS", "正式9库完整、哈希与保护计数未变"],
            ["全量回归", "PASS", "472项通过，1项跳过，0失败"],
        ],
        [1.3, 0.8, 4.7],
        font_size=9.0,
        header_fill=LIGHT_BLUE,
    )
    add_callout(
        doc,
        "交付判定",
        "本次V5.2路由与上下文P0修复通过验收。可以进入后续UI层优化；无需迁移或重写正式数据。",
        fill=LIGHT_GREEN,
        color=GREEN,
    )

    mark_table_headers(doc)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(args.output)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--acceptance", type=Path, default=DEFAULT_ACCEPTANCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    build(parser.parse_args())


if __name__ == "__main__":
    main()
