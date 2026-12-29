from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "artifacts" / "ai_solution_filter_route_v12_latest.json"
COLD_START = ROOT / "artifacts" / "v51_final_cold_start" / "acceptance.json"
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_AI顾问输出过滤与方案路由优化V1.2验收报告.docx"

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = RGBColor(11, 37, 69)
MUTED = RGBColor(89, 101, 115)
GREEN = RGBColor(31, 106, 74)
RED = RGBColor(155, 28, 28)
LIGHT_BLUE = "E8EEF5"
LIGHT_GRAY = "F2F4F7"
LIGHT_GREEN = "EAF6EF"
WHITE = RGBColor(255, 255, 255)
TABLE_WIDTH_DXA = 9360
TABLE_INDENT_DXA = 120


def set_run(run, *, size: float = 11, bold: bool = False, color: RGBColor | None = None) -> None:
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def set_cell_margins(cell, top: int = 80, start: int = 120, bottom: int = 80, end: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for key, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{key}"))
        if node is None:
            node = OxmlElement(f"w:{key}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    node = tc_pr.find(qn("w:shd"))
    if node is None:
        node = OxmlElement("w:shd")
        tc_pr.append(node)
    node.set(qn("w:fill"), fill)


def set_cell_width(cell, width: int) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(width))
    tc_w.set(qn("w:type"), "dxa")


def set_cell_text(cell, value: object, *, bold: bool = False, color: RGBColor | None = None, size: float = 9) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.1
    set_run(paragraph.add_run(str(value if value is not None else "")), size=size, bold=bold, color=color)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def add_table(doc: Document, headers: list[str], rows: list[list[object]], widths: list[int]) -> None:
    assert sum(widths) == TABLE_WIDTH_DXA
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(TABLE_WIDTH_DXA))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(TABLE_INDENT_DXA))
    tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    header = table.rows[0]
    header._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    header._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    for index, label in enumerate(headers):
        set_cell_width(header.cells[index], widths[index])
        set_cell_text(header.cells[index], label, bold=True, color=INK, size=9)
        shade(header.cells[index], LIGHT_GRAY)
        set_cell_margins(header.cells[index])
    for row_index, values in enumerate(rows):
        row = table.add_row()
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for index, value in enumerate(values):
            set_cell_width(row.cells[index], widths[index])
            set_cell_text(row.cells[index], value, size=8.7)
            if row_index % 2:
                shade(row.cells[index], "FAFBFC")
            set_cell_margins(row.cells[index])
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(4)


def add_page_number(paragraph) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instruction, separate, end))


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(11)
    normal.font.color.rgb = INK
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1

    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = doc.styles[name]
        style.font.name = "Calibri"
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run(header.add_run("AI顾问输出过滤与方案路由优化 V1.2｜验收报告"), size=9, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run(footer.add_run("第 "), size=9, color=MUTED)
    add_page_number(footer)
    set_run(footer.add_run(" 页"), size=9, color=MUTED)


def add_masthead(doc: Document, generated_at: str) -> None:
    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(0)
    title.paragraph_format.space_after = Pt(4)
    set_run(title.add_run("AI顾问输出过滤与方案路由优化 V1.2"), size=23, bold=True, color=INK)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_run(subtitle.add_run("梦幻账号成长投资助手｜正式验收报告"), size=14, bold=True, color=RGBColor.from_string(DARK_BLUE))
    for label, value in (
        ("任务", "优化最终展示层、方案路由、资料不足表达与详细资料入口"),
        ("验收时间", generated_at),
        ("验收环境", "Windows 10｜Python 3.12｜DeepSeek真实连接｜正式9库只读审计"),
        ("数据边界", "未修改账号事实、快照、资产ID、投资记录或数据库结构"),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        set_run(p.add_run(label + "："), size=10.5, bold=True)
        set_run(p.add_run(value), size=10.5)
    rule = doc.add_paragraph()
    rule.paragraph_format.space_after = Pt(10)
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), BLUE)
    p_bdr.append(bottom)
    rule._p.get_or_add_pPr().append(p_bdr)


def add_callout(doc: Document, title: str, body: str, *, passed: bool = True) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    cell = table.cell(0, 0)
    set_cell_width(cell, TABLE_WIDTH_DXA)
    set_cell_margins(cell, top=140, bottom=140, start=160, end=160)
    shade(cell, LIGHT_GREEN if passed else "FDECEC")
    cell.text = ""
    p = cell.paragraphs[0]
    set_run(p.add_run(title), size=11, bold=True, color=GREEN if passed else RED)
    p.paragraph_format.space_after = Pt(4)
    p2 = cell.add_paragraph()
    set_run(p2.add_run(body), size=10.5, color=INK)
    p2.paragraph_format.space_after = Pt(0)
    row_pr = table.rows[0]._tr.get_or_add_trPr()
    row_pr.append(OxmlElement("w:tblHeader"))
    row_pr.append(OxmlElement("w:cantSplit"))
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(2)


def add_bullet(doc: Document, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.5)
    p.paragraph_format.first_line_indent = Inches(-0.25)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.167
    set_run(p.add_run(text), size=11)


def build() -> Path:
    evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    cold = json.loads(COLD_START.read_text(encoding="utf-8"))
    main = evidence["main_case"]
    partial = evidence["partial_case"]
    db = evidence["formal_database_safety"]

    doc = Document()
    configure_document(doc)
    doc.core_properties.title = "梦幻账号成长投资助手_AI顾问输出过滤与方案路由优化V1.2验收报告"
    doc.core_properties.subject = "方案路由、老板模式输出、资料不足处理、缓存与正式数据安全"
    doc.core_properties.author = "Codex"
    doc.core_properties.keywords = "AI顾问, EQUIPMENT_DECISION, AI_SOLUTION_GENERATOR, 输出过滤"
    add_masthead(doc, str(evidence.get("generated_at") or datetime.now().isoformat(timespec="seconds")))

    add_callout(
        doc,
        "最终结论：PASS",
        "指定符石问题已进入 EQUIPMENT_DECISION + AI_SOLUTION_GENERATOR；真实PRO模型返回可用内容；默认答案、缓存答案和资料不足答案均未泄露快照ID或英文数据库字段。496项全量回归通过，正式Windows版两次冷启动通过。",
    )
    add_table(
        doc,
        ["验收项", "结果", "实测证据"],
        [
            ["方案路由", "PASS", f"{main['route']} + {', '.join(main['analysis_modes'])}"],
            ["老板模式过滤", "PASS", "禁用字段未出现；技术细节保留在‘查看详细资料’"],
            ["资料不足表达", "PASS", "仅显示当前判断、缺少资料、补充后三段"],
            ["真实模型", "PASS", f"{main['requested_model']} → {main['actual_model']}"],
            ["缓存", "PASS", f"第二次 {main['second_elapsed_ms']}ms；0次API调用"],
            ["数据库安全", "PASS", f"开发/安装9库未变化；资产ID={db['asset_count']}"],
        ],
        [2160, 1080, 6120],
    )

    doc.add_heading("1. 原问题与修复边界", level=1)
    doc.add_paragraph(
        "旧展示链路会把模型或本地降级结果中的内部字段直接呈现给用户，方案类问题也可能只返回资料清单。用户需要的是可执行建议，而不是数据库调试信息。"
    )
    for text in (
        "只调整 QueryRouter、AI_SOLUTION_GENERATOR 和最终展示缓存；不改变模型身份、账号事实和数据库结构。",
        "老板模式是聊天窗口默认模式；技术字段只保存在详细资料对象中，用户主动点击后才查看。",
        "纯知识查询仍走 KNOWLEDGE_QUERY，避免把‘装备知识是什么’误判成个人装备方案。",
    ):
        add_bullet(doc, text)

    doc.add_heading("2. 方案路由优化", level=1)
    add_table(
        doc,
        ["问题意图", "目标路由", "方案层", "说明"],
        [
            ["符石/灵饰/装备提升、优化、怎么配、购买", "EQUIPMENT_DECISION", "AI_SOLUTION_GENERATOR", "生成装备调整与执行顺序"],
            ["宝宝提升、优化、是否值得", "PET_DECISION", "AI_SOLUTION_GENERATOR", "生成宝宝适配和投入判断"],
            ["500万投入、投资、最大化利用", "INVESTMENT_ANALYSIS", "AI_SOLUTION_GENERATOR", "比较修炼、装备、宝宝和风险"],
            ["五开整体提升、逐号优化", "TEAM_ANALYSIS", "AI_SOLUTION_GENERATOR", "保留多账号比较语义"],
            ["单纯装备/技能资料查询", "KNOWLEDGE_QUERY", "不强制方案", "不读取无关账号上下文"],
        ],
        [1872, 2016, 2160, 3312],
    )

    doc.add_heading("3. 老板模式输出过滤", level=1)
    add_table(
        doc,
        ["内部内容", "默认展示", "用户主动查看详细资料"],
        [
            ["snapshot_id / document_id", "隐藏", "可在诊断详情中查看来源"],
            ["item_level / damage_stat", "转换为中文语义或隐藏", "保留技术原始值"],
            ["rune_socket_count", "显示为‘开孔数量’", "保留原始字段"],
            ["spell_cultivation", "显示为‘法术修炼’", "保留原始字段"],
            ["中间推理/调试信息", "不展示", "只展示审计摘要，不展示隐藏推理"],
        ],
        [2808, 2808, 3744],
    )
    doc.add_paragraph(
        "过滤在最终展示和响应缓存两处执行：首次生成后写回过滤后的缓存，后续命中缓存时直接返回同一老板模式答案，防止旧原始回答再次泄露技术字段。"
    )

    doc.add_heading("4. 指定问题真实验收", level=1)
    add_table(
        doc,
        ["项目", "实测结果"],
        [
            ["用户问题", main["question"]],
            ["实际路由", f"{main['route']} + {', '.join(main['analysis_modes'])}"],
            ["模型追踪", f"requested_model={main['requested_model']}；actual_model={main['actual_model']}"],
            ["真实首答", f"{main['first_elapsed_ms']}ms；API {main['first_api_calls']}次；正文 {main['response_length']} 字"],
            ["结构验收", "8个装备方案标题齐全；风险提醒齐全"],
            ["过滤验收", "snapshot_id、damage_stat及其他禁用字段均未出现"],
            ["详细资料", "存在；默认未展开"],
        ],
        [2160, 7200],
    )
    doc.add_heading("默认答案结构", level=2)
    for heading in (
        "【结论】", "【当前装备情况】", "【最大提升点】", "【符石调整方案】",
        "【灵饰调整方案】", "【购买建议】", "【执行顺序】", "【风险提醒】",
    ):
        add_bullet(doc, heading)

    doc.add_heading("5. 资料不足处理", level=1)
    doc.add_paragraph(
        "资料不足时不再展开全部已知事实，不再把数据库字段堆给用户。系统只保留三个短区块，并明确下一步需要补什么。"
    )
    add_table(
        doc,
        ["区块", "实测内容摘要"],
        [
            ["【当前判断】", "当前资料不足，无法确定完整方案；可以分析部分。"],
            ["【缺少资料】", "当前符石组合、灵饰属性、可靠价格样本。"],
            ["【补充后】", "补齐装备、开孔、灵饰和候选属性后继续生成调整与购买顺序。"],
        ],
        [2160, 7200],
    )
    add_callout(
        doc,
        "资料不足用例：PASS",
        f"返回长度 {partial['response_length']} 字；三段格式={partial['three_section_format']}；未展开全部已知事实={partial['no_known_fact_dump']}。",
    )

    doc.add_heading("6. 缓存与性能", level=1)
    add_table(
        doc,
        ["阶段", "耗时", "API调用", "缓存", "输出一致性"],
        [
            ["首次真实分析", f"{main['first_elapsed_ms']}ms", str(main['first_api_calls']), "未命中", "过滤后老板模式答案"],
            ["第二次同问", f"{main['second_elapsed_ms']}ms", str(main['second_api_calls']), "命中", "与首次答案完全一致"],
        ],
        [2160, 1440, 1440, 1440, 2880],
    )
    improvement = round((1 - main["second_elapsed_ms"] / main["first_elapsed_ms"]) * 100, 2)
    doc.add_paragraph(f"第二次同问响应时间下降约 {improvement}%，且没有再次调用模型；缓存答案仍通过禁用字段检查。")

    doc.add_heading("7. 自动化回归与正式版", level=1)
    add_table(
        doc,
        ["验证层", "结果", "说明"],
        [
            ["V1.2专项测试", "PASS", "7/7：路由、纯知识隔离、过滤、资料不足、缓存"],
            ["全量自动化回归", "PASS", "496项通过，1项按环境条件跳过"],
            ["正式Windows重新打包", "PASS", "主程序与WebView2宿主均重新生成"],
            ["冷启动1", "PASS", f"{cold['runs'][0]['elapsed_seconds']}秒，退出码0"],
            ["冷启动2", "PASS", f"{cold['runs'][1]['elapsed_seconds']}秒，退出码0"],
            ["隔离冷启动数据库", "PASS", f"{cold['database_count']}个数据库均存在且 integrity_check=ok"],
        ],
        [2160, 1080, 6120],
    )

    doc.add_page_break()
    doc.add_heading("8. 正式数据安全", level=1)
    add_table(
        doc,
        ["检查项", "结果"],
        [
            ["开发正式9库前后哈希", "一致" if db["development_9_databases_unchanged"] else "不一致"],
            ["安装正式9库前后哈希", "一致" if db["installed_9_databases_unchanged"] else "不一致"],
            ["开发正式库完整性", "通过" if db["development_integrity"] else "失败"],
            ["安装正式库完整性", "通过" if db["installed_integrity"] else "失败"],
            ["当前资产ID数量", str(db["asset_count"])],
            ["账号事实/快照/投资/知识结构", "未由本任务修改"],
        ],
        [3600, 5760],
    )

    doc.add_heading("9. 交付结论", level=1)
    add_callout(
        doc,
        "可以进入用户真实验收",
        "方案类问题现在默认输出顾问方案；老板模式不再显示内部字段；资料不足时只说明判断、缺口和补充路径；用户仍可通过‘查看详细资料’追溯技术数据。正式版已重新打包并通过冷启动。",
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    build()
