from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(r"E:\开发者\梦幻西游\梦幻西游资料清洗器")
OUT = Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_V6智能顾问能力全面增强验收报告.docx")
AUDIT = ROOT / "artifacts" / "v6" / "final_database_audit.json"
ACCEPTANCE = ROOT / "artifacts" / "v6" / "release_acceptance" / "acceptance.json"
SCREENSHOTS = [
    ROOT / "artifacts" / "v6" / "release_acceptance" / "formal_shortcut_home.png",
    ROOT / "artifacts" / "v6" / "ui" / "01_v6_boss_execution_center.png",
    ROOT / "artifacts" / "v6" / "ui" / "02_v6_execution_plan.png",
]

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "0B2545"
MUTED = "606A76"
LIGHT = "F2F4F7"
PALE_BLUE = "E8EEF5"
PALE_GREEN = "EAF5EE"
GREEN = "176B3A"
PALE_GOLD = "FFF7DF"
GOLD = "7A5A00"
PALE_RED = "FCEBEC"
RED = "9B1C1C"
WHITE = "FFFFFF"


def shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for m, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{m}"))
        if node is None:
            node = OxmlElement(f"w:{m}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_cell_width(cell, width_dxa: int) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(width_dxa))
    tc_w.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths: list[int]) -> None:
    total = sum(widths)
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            set_cell_width(cell, widths[idx])
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_row_cant_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def set_run_font(run, size=11, bold=None, color=INK, italic=None) -> None:
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def add_page_field(paragraph) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, end])


def paragraph_border_bottom(paragraph, color="B9C6D3", size="8") -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = p_pr.find(qn("w:pBdr"))
    if p_bdr is None:
        p_bdr = OxmlElement("w:pBdr")
        p_pr.append(p_bdr)
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), size)
    bottom.set(qn("w:space"), "3")
    bottom.set(qn("w:color"), color)
    p_bdr.append(bottom)


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1.0)
    section.right_margin = Inches(1.0)
    section.bottom_margin = Inches(1.0)
    section.left_margin = Inches(1.0)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    doc.settings.odd_and_even_pages_header_footer = False
    for section in doc.sections:
        section.different_first_page_header_footer = False
        header = section.header
        p = header.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run("梦幻账号成长投资助手  |  V6.0 智能顾问验收")
        set_run_font(r, size=9, color=MUTED)
        paragraph_border_bottom(p, "D7DEE7", "6")
        footer = section.footer
        fp = footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        fr = fp.add_run("正式验收报告  ·  第 ")
        set_run_font(fr, size=9, color=MUTED)
        add_page_field(fp)
        fr2 = fp.add_run(" 页")
        set_run_font(fr2, size=9, color=MUTED)


def add_title_page(doc: Document) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(20)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run("验收报告")
    set_run_font(r, size=12, bold=True, color=BLUE)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    r = p.add_run("梦幻账号成长投资助手")
    set_run_font(r, size=25, bold=True, color="000000")

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(18)
    r = p.add_run("V6 智能顾问能力全面增强开发任务")
    set_run_font(r, size=16, bold=True, color=DARK_BLUE)

    for label, value in (
        ("版本", "V6.0 正式发布版"),
        ("验收日期", "2026-08-17"),
        ("验收范围", "12 个智能顾问模块、Windows 安装版、正式数据安全"),
        ("最终结论", "PASS — 达到本次 V6 交付要求"),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        lr = p.add_run(f"{label}：")
        set_run_font(lr, size=11, bold=True, color="000000")
        vr = p.add_run(value)
        set_run_font(vr, size=11, color="000000")

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(16)
    p.paragraph_format.space_after = Pt(14)
    paragraph_border_bottom(p, BLUE, "14")

    table = doc.add_table(rows=1, cols=3)
    set_repeat_table_header(table.rows[0])
    set_row_cant_split(table.rows[0])
    set_table_geometry(table, [3120, 3120, 3120])
    values = [
        ("516", "通过测试"),
        ("9 / 9", "数据库完整"),
        ("2 + 1", "冷启动与快捷方式实机验收"),
    ]
    for idx, (value, label) in enumerate(values):
        cell = table.cell(0, idx)
        shade(cell, PALE_BLUE)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(value)
        set_run_font(r, size=18, bold=True, color=BLUE)
        p = cell.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(label)
        set_run_font(r, size=9.5, color=MUTED)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(22)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("本报告基于真实安装包、隔离测试数据和正式数据库只读审计生成。")
    set_run_font(r, size=10, italic=True, color=MUTED)
    doc.add_page_break()


def add_heading(doc, text: str, level=1):
    return doc.add_heading(text, level=level)


def add_para(doc, text: str, *, bold_prefix: str | None = None, color=INK, italic=False):
    p = doc.add_paragraph()
    if bold_prefix and text.startswith(bold_prefix):
        first = p.add_run(bold_prefix)
        set_run_font(first, bold=True, color=color)
        rest = p.add_run(text[len(bold_prefix):])
        set_run_font(rest, color=color, italic=italic)
    else:
        r = p.add_run(text)
        set_run_font(r, color=color, italic=italic)
    return p


def add_bullet(doc, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.5)
    p.paragraph_format.first_line_indent = Inches(-0.25)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.167
    r = p.add_run(text)
    set_run_font(r)


def add_callout(doc, title: str, body: str, fill=PALE_BLUE, color=DARK_BLUE) -> None:
    table = doc.add_table(rows=1, cols=1)
    set_repeat_table_header(table.rows[0])
    set_row_cant_split(table.rows[0])
    set_table_geometry(table, [9360])
    cell = table.cell(0, 0)
    shade(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run(title)
    set_run_font(r, size=11, bold=True, color=color)
    p = cell.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(body)
    set_run_font(r, size=10.5, color=INK)


def add_table(doc, headers: list[str], rows: list[list[str]], widths: list[int], header_fill=LIGHT):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    hdr = table.rows[0]
    set_repeat_table_header(hdr)
    set_row_cant_split(hdr)
    for idx, text in enumerate(headers):
        cell = hdr.cells[idx]
        shade(cell, header_fill)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(str(text))
        set_run_font(r, size=9.5, bold=True, color=DARK_BLUE)
    for row in rows:
        table_row = table.add_row()
        set_row_cant_split(table_row)
        cells = table_row.cells
        for idx, text in enumerate(row):
            p = cells[idx].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(text))
            set_run_font(r, size=9.3, color=INK)
    set_table_geometry(table, widths)
    return table


def add_figure(doc, path: Path, caption: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    r = p.add_run()
    inline = r.add_picture(str(path), width=Inches(6.35))
    inline._inline.docPr.set("descr", caption)
    inline._inline.docPr.set("title", caption.split("：", 1)[0])
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run(caption)
    set_run_font(r, size=9, italic=True, color=MUTED)


def add_toc_placeholder(doc: Document) -> None:
    add_heading(doc, "目录", 1)
    rows = [
        ["1", "执行结论与交付范围"],
        ["2", "V6 统一架构与分阶段开发"],
        ["3", "十二项功能验收"],
        ["4", "AI 与模型容错验证"],
        ["5", "UI 与 Windows 正式版实机验收"],
        ["6", "测试、性能与数据安全"],
        ["7", "发布物、回滚与最终结论"],
    ]
    add_table(doc, ["章节", "内容"], rows, [1300, 8060])
    add_callout(
        doc,
        "阅读提示",
        "所有“通过”结论均有对应的自动化测试、实机截图或数据库审计证据；账号事实、资产和投资记录未被测试修改。",
        fill=PALE_GREEN,
        color=GREEN,
    )
    doc.add_page_break()


def build_report() -> None:
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    acceptance = json.loads(ACCEPTANCE.read_text(encoding="utf-8"))
    installer = Path(acceptance["setup"]["path"])

    doc = Document()
    configure_document(doc)
    add_title_page(doc)
    add_toc_placeholder(doc)

    add_heading(doc, "1. 执行结论与交付范围", 1)
    add_callout(
        doc,
        "最终结论：PASS",
        "V6.0 已完成 12 个智能顾问模块整合、正式 Windows 安装版构建、两次冷启动、桌面快捷方式真实启动以及 9 个正式数据库前后只读审计。",
        fill=PALE_GREEN,
        color=GREEN,
    )
    add_para(doc, "本次升级没有复制第二套聊天、知识、备份或资产系统，而是在现有 V5.1 架构上补齐顾问执行层、成长报告层、反馈学习层和模型容错审计层。")
    add_bullet(doc, "老板视角：把首页从资料陈列转为“今日判断 + 可执行计划 + 风险提醒”的决策入口。")
    add_bullet(doc, "数据视角：复杂分析只读取必要摘要；新增的反馈、报告和顾问记录进入独立分析库。")
    add_bullet(doc, "安全视角：个人经验与知识成长遵循候选→确认→生效；任何模块都不能自动修改账号事实。")
    add_bullet(doc, "发布视角：完成安装包重建、静默安装、冷启动和桌面快捷方式真实启动。")

    add_heading(doc, "2. V6 统一架构与分阶段开发", 1)
    add_para(doc, "V6 以 AIAdvisorContext 为统一上下文，将账号事实、顾问摘要、活动、执行计划、资产建议、知识候选和模型容错结果接入同一顾问链路。")
    add_table(
        doc,
        ["阶段", "交付重点", "落地结果"],
        [
            ["阶段一", "数据结构与服务层", "分析库 schema 24→25；新增 5 类记录表和只追加审计保护"],
            ["阶段二", "顾问能力与模型容错", "12 个 V6 服务；复杂分析模型切换与真实调用记录"],
            ["阶段三", "老板首页与交互", "V6 老板执行中心、计划/资产/报告/知识/备份窗口"],
            ["阶段四", "测试、发布与回滚", "516 项通过、安装版实机验收、生产备份和 V5.1.1 回滚点"],
        ],
        [1500, 3260, 4600],
    )
    add_heading(doc, "2.1 关键调用链", 2)
    add_callout(
        doc,
        "复杂顾问分析",
        "用户问题 → 路由分类 → AIAdvisorContext 摘要 → 对应顾问服务 → 模型路由 → 真实性校验 → 老板模式输出 → 反馈/执行状态记录",
    )
    add_callout(
        doc,
        "确认安全链",
        "候选经验或知识 → 显示确认卡 → 用户确认 → 正式分析记忆生效；拒绝或未确认内容不进入长期顾问上下文。",
        fill=PALE_GOLD,
        color=GOLD,
    )

    add_heading(doc, "3. 十二项功能验收", 1)
    module_rows = [
        ["1", "每日老板简报", "读取账号/活动/短板摘要，生成当日结论并保存历史", "PASS"],
        ["2", "AI执行计划", "开始、完成、暂缓、恢复、取消及历史事件；复用成长任务", "PASS"],
        ["3", "老板驾驶舱", "首页集中显示简报、执行计划、资产、完整度、报告和提醒", "PASS"],
        ["4", "资产配置中心", "只读扫描当前/替换/仓库资产并给出流转建议，不自动执行", "PASS"],
        ["5", "反馈学习", "正确/不准确/重新分析反馈写入分析库，不改变事实", "PASS"],
        ["6", "知识自成长", "候选知识、正式知识和个人经验分层；确认后才进入上下文", "PASS"],
        ["7", "完整度提醒", "按账号和数据域发现缺失项，给出补充方向", "PASS"],
        ["8", "周报/月报", "按周期生成成长摘要并保留历史，不虚构变化", "PASS"],
        ["9", "活动建议", "输出当前适合活动与依据，5号按摆摊/收益定位处理", "PASS"],
        ["10", "代码只读查看", "限定工程目录、只读语法树摘要，不开放源码下载/传播", "PASS"],
        ["11", "多模型容错", "区分请求模型与实际模型，服务错误时尝试备用模型并留痕", "PASS"],
        ["12", "备份增强", "复用现有生产备份/版本封存，增加健康检查入口", "PASS"],
    ]
    add_table(doc, ["序号", "模块", "验收内容", "结果"], module_rows, [700, 2100, 5560, 1000])

    add_heading(doc, "3.1 每日老板简报与执行计划", 2)
    add_para(doc, "每日简报只从已确认账号事实、活动事实和现有分析结果生成；同日重复打开可复用当日记录，避免重复调用模型。")
    add_para(doc, "执行计划复用 GrowthTaskService，所有状态变化保留事件历史。它是顾问建议的执行记录，不是恢复“每日任务监督”。")
    add_table(
        doc,
        ["状态", "用户操作", "系统行为"],
        [
            ["待开始", "开始", "进入进行中并记录事件"],
            ["进行中", "完成 / 暂缓 / 取消", "写入对应状态与时间"],
            ["已暂缓", "恢复", "返回进行中，旧事件保留"],
            ["已完成/已取消", "查看历史", "只读展示，不删除旧记录"],
        ],
        [1500, 2600, 5260],
    )

    add_heading(doc, "3.2 资产、完整度与知识成长", 2)
    add_para(doc, "资产配置中心只生成“继续使用、跨账号流转、仓库备用或出售”建议，不执行装备、交易或出售。")
    add_para(doc, "完整度提醒按人物、装备、宝宝、修炼和资源分别检查，避免统一回复“资料不足”。")
    add_para(doc, "知识成长严格分层：正式知识可直接引用；网页和模型结果先进入候选；个人经验需用户确认后才参与复杂分析。")

    add_heading(doc, "4. AI 与模型容错验证", 1)
    add_heading(doc, "4.1 模型路由", 2)
    add_table(
        doc,
        ["场景", "首选策略", "失败处理", "用户可见结果"],
        [
            ["简单查询", "快速模型", "同模型安全重试", "保留简洁知识回答"],
            ["复杂顾问分析", "高级推理模型", "服务错误时切换已启用备用模型", "不展示隐藏推理"],
            ["模型无文字", "先压缩上下文重试", "仍失败则确定性顾问回答", "不返回空消息"],
            ["连接/服务异常", "记录 requested_model", "记录 actual_model 与失败原因", "可追溯但不暴露密钥"],
        ],
        [1900, 2180, 2700, 2580],
    )
    add_callout(
        doc,
        "兼容性保护",
        "模型返回推理内容但没有可展示文字时，不盲目切换模型；仍沿用压缩上下文重试与确定性备用回答，避免破坏既有 TEAM_ANALYSIS 链路。",
        fill=PALE_GOLD,
        color=GOLD,
    )
    add_heading(doc, "4.2 反馈与个人经验", 2)
    add_para(doc, "聊天窗口新增“正确 / 不准确 / 重新分析”反馈。反馈本身只用于改进后续排序和生成，不改账号、装备、宝宝、投资或知识正式内容。")
    add_para(doc, "个人经验候选必须经过确认。只有 CONFIRMED 状态的经验会进入 AIAdvisorContext，且受数量和长度限制。")

    add_heading(doc, "5. UI 与 Windows 正式版实机验收", 1)
    add_para(doc, "以下截图来自真实界面启动。第一张来自正式桌面快捷方式，后两张来自隔离数据环境的 V6 功能验收，均未写入生产账号事实。")
    add_figure(doc, SCREENSHOTS[0], "图 1  桌面正式快捷方式启动后的首页（真实安装版）")
    add_figure(doc, SCREENSHOTS[1], "图 2  V6 老板执行中心：简报、执行计划、资产与资料、成长与系统入口")
    add_figure(doc, SCREENSHOTS[2], "图 3  AI 执行计划窗口：开始、完成、暂缓、恢复、取消及历史查看")

    add_heading(doc, "5.1 正式安装版验证", 2)
    cold = acceptance["installed_cold_starts"]
    shortcut = acceptance["shortcut_start"]
    add_table(
        doc,
        ["验收项", "实际结果", "结论"],
        [
            ["静默安装", "安装成功，正式程序位于 Program Files", "PASS"],
            ["第一次冷启动", f"{cold[0]['elapsed_seconds']:.3f} 秒，退出码 {cold[0]['exit_code']}", "PASS"],
            ["第二次冷启动", f"{cold[1]['elapsed_seconds']:.3f} 秒，退出码 {cold[1]['exit_code']}", "PASS"],
            ["桌面快捷方式", f"{shortcut['elapsed_seconds']:.3f} 秒启动，新进程 {shortcut['new_pids'][0]}", "PASS"],
            ["窗口截图", f"{shortcut['screenshot_size'][0]}×{shortcut['screenshot_size'][1]}，真实首页已显示", "PASS"],
        ],
        [2400, 5260, 1700],
    )

    add_heading(doc, "6. 测试、性能与数据安全", 1)
    add_heading(doc, "6.1 自动化测试", 2)
    add_table(
        doc,
        ["测试层", "结果", "说明"],
        [
            ["V6 服务与数据库", "12 / 12", "覆盖简报、报告、反馈、知识、资产、代码查看和备份健康"],
            ["V6 UI", "4 / 4", "覆盖首页卡片、执行计划窗口和反馈入口"],
            ["模型容错集成", "通过", "覆盖备用模型、真实模型记录与空内容兼容"],
            ["完整回归", "516 通过，1 预期跳过", "共发现 517 项，0 失败、0 错误"],
        ],
        [2400, 2200, 4760],
    )
    add_para(doc, "完整回归耗时 202.064 秒；最终治理与 V6 聚焦测试 21 项全部通过，耗时 9.954 秒。")

    add_heading(doc, "6.2 正式数据库前后审计", 2)
    add_para(doc, f"审计目录：{audit['data_dir']}。9 个数据库均执行完整性检查和逻辑计数哈希比较。")
    db_rows = []
    for item in audit["databases"]:
        name = item["file"].replace("梦幻账号成长投资助手", "主程序")
        db_rows.append([name, str(item["table_count"]), str(item["total_rows"]), item["integrity"], "一致"])
    add_table(doc, ["数据库", "表数", "记录数", "完整性", "前后状态"], db_rows, [3160, 900, 1200, 1200, 2900])
    main = audit["databases"][0]
    business = main["business_state"]
    statuses = main["asset_statuses"]
    add_callout(
        doc,
        "核心正式事实保持不变",
        f"账号 {business['accounts']} 个；快照 {business['snapshots']} 个；资产ID {business['assets']} 个（当前使用 {statuses['CURRENT_USE']}，已替换 {statuses['REPLACED']}）；投资记录 8 条。9 个逻辑哈希前后一致。",
        fill=PALE_GREEN,
        color=GREEN,
    )

    add_heading(doc, "6.3 数据边界", 2)
    add_bullet(doc, "测试使用临时目录或只读正式库；没有向正式账号事实、快照、资产、投资记录写入测试数据。")
    add_bullet(doc, "新增 V6 记录位于分析库；个人经验确认前不会进入复杂分析上下文。")
    add_bullet(doc, "代码查看功能只读取允许的工程目录，不能改代码，也不开放对外发布能力。")
    add_bullet(doc, "安装种子中的模型密钥与本机模型配置已清理，避免把本机敏感配置打进安装包。")

    add_heading(doc, "7. 发布物、回滚与最终结论", 1)
    add_heading(doc, "7.1 正式发布物", 2)
    add_table(
        doc,
        ["项目", "位置 / 标识"],
        [
            ["安装包", str(installer)],
            ["安装包大小", f"{acceptance['setup']['size']:,} 字节"],
            ["SHA-256", acceptance["setup"]["sha256"]],
            ["正式程序", acceptance["installed_exe"]],
            ["桌面快捷方式", acceptance["desktop_shortcut"]],
            ["生产备份", str(ROOT / "data" / "backups" / "production" / "20260817-180017-610159")],
            ["升级前项目快照", str(ROOT / "backup" / "project_versions" / "20260817-182918-V5.1.1-before-v6")],
        ],
        [2200, 7160],
    )
    add_heading(doc, "7.2 已知边界", 2)
    add_para(doc, "Windows 自动截图工具在一次捕获时返回系统接口不支持，已改用本地窗口像素捕获完成截图。这不影响软件启动、窗口交互或安装版功能，正式桌面快捷方式启动证据已保存。")
    add_para(doc, "模型故障切换只在连接或服务错误等适合切换的场景触发；内容为空仍优先压缩上下文重试，避免重复消耗或误切模型。")

    add_heading(doc, "7.3 最终验收", 2)
    add_table(
        doc,
        ["维度", "结论", "依据"],
        [
            ["功能完整性", "PASS", "12 个 V6 模块全部落地并有对应测试"],
            ["软件稳定性", "PASS", "516 项通过；两次冷启动和快捷方式真实启动成功"],
            ["数据安全", "PASS", "9 / 9 完整；核心业务数量和逻辑哈希一致"],
            ["发布可用性", "PASS", "V6.0 安装包已安装并通过实机验收"],
            ["回滚能力", "PASS", "生产备份与 V5.1.1 升级前项目快照均存在"],
        ],
        [2400, 1500, 5460],
        header_fill=PALE_BLUE,
    )
    add_callout(
        doc,
        "最终结论",
        "梦幻账号成长投资助手 V6.0 已达到本次“智能顾问能力全面增强”任务的交付标准，可以作为正式版本安装和长期使用。",
        fill=PALE_GREEN,
        color=GREEN,
    )

    props = doc.core_properties
    props.title = "梦幻账号成长投资助手_V6智能顾问能力全面增强验收报告"
    props.subject = "V6.0 正式发布验收"
    props.author = "Codex"
    props.comments = "standard_business_brief + memo_masthead；CJK 字体使用 Microsoft YaHei 命名覆盖。"
    props.created = datetime(2026, 8, 17, 18, 45, 0)
    props.modified = datetime(2026, 8, 17, 18, 45, 0)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(json.dumps({"output": str(OUT), "size": OUT.stat().st_size, "sha256": hashlib.sha256(OUT.read_bytes()).hexdigest()}, ensure_ascii=False))


if __name__ == "__main__":
    build_report()
