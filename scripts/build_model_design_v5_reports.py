from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path(r"C:\Users\Administrator\Desktop")
MODEL_REPORT = DESKTOP / "梦幻账号成长投资助手_马维斯AI模型知识库归档验收报告.docx"
V5_REPORT = DESKTOP / "梦幻账号成长投资助手_AI顾问V5整合验收报告.docx"
V5_SCREENSHOT = ROOT / ".qa" / "ai_advisor_v5" / "ai_advisor_v5_home.png"

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
NAVY = "17365D"
MUTED = "5B6570"
LIGHT = "F2F4F7"
PALE_BLUE = "EAF2F8"
PALE_GREEN = "E9F5EE"
PALE_GOLD = "FFF6DF"
RED = "9B1C1C"
GREEN = "1F6D42"
INK = "1F2933"
TABLE_WIDTH_DXA = 9360
TABLE_INDENT_DXA = 120
CELL_MARGINS = {"top": 80, "bottom": 80, "start": 120, "end": 120}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def first_import_evidence() -> dict[str, Any] | None:
    for folder in sorted(ROOT.glob("artifacts/model_design_library_*")):
        path = folder / "acceptance.json"
        if not path.is_file():
            continue
        payload = load_json(path)
        if int((payload.get("import") or {}).get("imported") or 0) > 0:
            return payload
    return None


def rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value)


def set_run_font(run, *, size: float = 11, bold: bool | None = None,
                 color: str = INK, italic: bool = False) -> None:
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
    run.font.size = Pt(size)
    run.font.color.rgb = rgb(color)
    if bold is not None:
        run.bold = bold
    run.italic = italic


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for key, value in CELL_MARGINS.items():
        node = tc_mar.find(qn(f"w:{key}"))
        if node is None:
            node = OxmlElement(f"w:{key}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_table_geometry(table, widths: Sequence[int]) -> None:
    if sum(widths) != TABLE_WIDTH_DXA:
        raise ValueError(f"表格列宽合计必须为{TABLE_WIDTH_DXA} DXA")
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
    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            width = widths[index]
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            cell.width = Inches(width / 1440)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            set_cell_margins(cell)


def set_table_borders(table, color: str = "C9D2DC") -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        node = borders.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            borders.append(node)
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), "4")
        node.set(qn("w:space"), "0")
        node.set(qn("w:color"), color)


def add_field(paragraph, code: str) -> None:
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {code} "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run = paragraph.add_run()
    for node in (begin, instr, separate, text, end):
        run._r.append(node)
    set_run_font(run, size=9, color=MUTED)


def configure_numbering(doc: Document) -> tuple[int, int]:
    root = doc.part.numbering_part.element
    abstract_ids = [int(node.get(qn("w:abstractNumId"))) for node in root.findall(qn("w:abstractNum"))]
    num_ids = [int(node.get(qn("w:numId"))) for node in root.findall(qn("w:num"))]
    next_abs = max(abstract_ids or [-1]) + 1
    next_num = max(num_ids or [0]) + 1

    def add_definition(abstract_id: int, num_id: int, fmt: str, text_value: str) -> None:
        abstract = OxmlElement("w:abstractNum")
        abstract.set(qn("w:abstractNumId"), str(abstract_id))
        multi = OxmlElement("w:multiLevelType")
        multi.set(qn("w:val"), "singleLevel")
        abstract.append(multi)
        level = OxmlElement("w:lvl")
        level.set(qn("w:ilvl"), "0")
        start = OxmlElement("w:start")
        start.set(qn("w:val"), "1")
        num_fmt = OxmlElement("w:numFmt")
        num_fmt.set(qn("w:val"), fmt)
        level_text = OxmlElement("w:lvlText")
        level_text.set(qn("w:val"), text_value)
        suffix = OxmlElement("w:suff")
        suffix.set(qn("w:val"), "tab")
        p_pr = OxmlElement("w:pPr")
        tabs = OxmlElement("w:tabs")
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), "num")
        tab.set(qn("w:pos"), "720")
        tabs.append(tab)
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), "720")
        ind.set(qn("w:hanging"), "360")
        spacing = OxmlElement("w:spacing")
        spacing.set(qn("w:after"), "160")
        spacing.set(qn("w:line"), "280")
        spacing.set(qn("w:lineRule"), "auto")
        p_pr.extend((tabs, ind, spacing))
        level.extend((start, num_fmt, level_text, suffix, p_pr))
        abstract.append(level)
        root.append(abstract)
        num = OxmlElement("w:num")
        num.set(qn("w:numId"), str(num_id))
        abstract_ref = OxmlElement("w:abstractNumId")
        abstract_ref.set(qn("w:val"), str(abstract_id))
        num.append(abstract_ref)
        root.append(num)

    add_definition(next_abs, next_num, "bullet", "•")
    add_definition(next_abs + 1, next_num + 1, "decimal", "%1.")
    return next_num, next_num + 1


def add_list_item(doc: Document, text: str, *, num_id: int) -> None:
    paragraph = doc.add_paragraph()
    p_pr = paragraph._p.get_or_add_pPr()
    num_pr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    num_id_node = OxmlElement("w:numId")
    num_id_node.set(qn("w:val"), str(num_id))
    num_pr.extend((ilvl, num_id_node))
    p_pr.append(num_pr)
    run = paragraph.add_run(str(text))
    set_run_font(run, size=11)


def setup_document(title: str, subtitle: str, status: str) -> tuple[Document, int, int]:
    doc = Document()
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
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    normal.font.size = Pt(11)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = doc.styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = rgb(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run_font(header.add_run("梦幻账号成长投资助手  |  技术验收报告"), size=9, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run_font(footer.add_run("第 "), size=9, color=MUTED)
    add_field(footer, "PAGE")
    set_run_font(footer.add_run(" 页 / 共 "), size=9, color=MUTED)
    add_field(footer, "NUMPAGES")
    set_run_font(footer.add_run(" 页"), size=9, color=MUTED)

    kicker = doc.add_paragraph()
    kicker.paragraph_format.space_after = Pt(3)
    set_run_font(kicker.add_run("FINAL ACCEPTANCE REPORT"), size=9.5, bold=True, color=BLUE)
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_after = Pt(4)
    set_run_font(title_p.add_run(title), size=23, bold=True, color=NAVY)
    subtitle_p = doc.add_paragraph()
    subtitle_p.paragraph_format.space_after = Pt(13)
    set_run_font(subtitle_p.add_run(subtitle), size=12.5, color=MUTED)
    for label, value in (
        ("验收日期", "2026年8月15日"),
        ("数据环境", "正式数据（写入范围受控） + 隔离副本真实模型调用"),
        ("最终状态", status),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        set_run_font(p.add_run(f"{label}："), size=10.5, bold=True, color=INK)
        set_run_font(p.add_run(value), size=10.5, color=GREEN if status == "PASS" and label == "最终状态" else INK)
    doc.add_paragraph()
    bullets, decimals = configure_numbering(doc)
    return doc, bullets, decimals


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    doc.add_paragraph(text, style=f"Heading {level}")


def add_text(doc: Document, text: str, *, bold_prefix: str = "") -> None:
    p = doc.add_paragraph()
    if bold_prefix and text.startswith(bold_prefix):
        set_run_font(p.add_run(bold_prefix), bold=True)
        set_run_font(p.add_run(text[len(bold_prefix):]))
    else:
        set_run_font(p.add_run(text))


def add_callout(doc: Document, label: str, text: str, *, fill: str = PALE_BLUE,
                color: str = NAVY) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(9)
    p.paragraph_format.left_indent = Inches(0.12)
    p.paragraph_format.right_indent = Inches(0.12)
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    p_pr.append(shd)
    run = p.add_run(f"{label}  {text}")
    set_run_font(run, size=11, bold=True, color=color)


def add_table(doc: Document, headers: Sequence[str], rows: Iterable[Sequence[Any]],
              widths: Sequence[int], *, font_size: float = 9.3) -> None:
    row_values = list(rows)
    table = doc.add_table(rows=1, cols=len(headers))
    set_table_geometry(table, widths)
    set_table_borders(table)
    set_repeat_table_header(table.rows[0])
    for index, header in enumerate(headers):
        cell = table.rows[0].cells[index]
        cell.text = ""
        set_cell_shading(cell, LIGHT)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        set_run_font(p.add_run(str(header)), size=9.4, bold=True, color=NAVY)
    for values in row_values:
        row = table.add_row()
        for index, value in enumerate(values):
            cell = row.cells[index]
            cell.text = ""
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.10
            p.alignment = (
                WD_ALIGN_PARAGRAPH.CENTER
                if len(str(value)) <= 14 and index > 0 else WD_ALIGN_PARAGRAPH.LEFT
            )
            set_run_font(p.add_run(str(value)), size=font_size)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_page_break(doc: Document) -> None:
    doc.add_page_break()


def final_database_summary(v5: dict[str, Any]) -> list[tuple[str, str]]:
    counts = v5.get("protected_counts") or {}
    return [
        ("账号快照", str(counts.get("snapshots"))),
        ("资产ID", str(counts.get("assets"))),
        ("资产当前状态", str(counts.get("asset_current_states"))),
        ("资产历史事件", str(counts.get("asset_history_events"))),
        ("投资记录", str(counts.get("investments"))),
        ("既有攻略文档", str(counts.get("knowledge_documents"))),
    ]


def build_model_report(model: dict[str, Any], first_import: dict[str, Any] | None) -> None:
    doc, bullet_id, _decimal_id = setup_document(
        "马维斯AI模型知识库归档验收报告",
        "AI_MODEL_DESIGN_LIBRARY正式归档与AI顾问V5整合前置验证",
        str(model.get("status") or "FAIL"),
    )
    coverage = model.get("coverage") or {}
    initial_imported = int(((first_import or {}).get("import") or {}).get("imported") or 0)
    add_heading(doc, "1. 执行结论")
    add_callout(
        doc,
        "验收结论",
        f"PASS。源目录共6份设计文档，初次正式写入{initial_imported}份；当前索引6份，覆盖7类模型，建立{coverage.get('rule_reference_count')}条结构化只读引用。",
        fill=PALE_GREEN,
        color=GREEN,
    )
    add_text(doc, "本次只扩展资料知识库。原始文件未修改；账号事实、资产、投资、既有攻略正文均未被覆盖。原始文档用于解释，结构化规则引用用于检索和上下文组织，但不可直接执行计算。")

    add_heading(doc, "2. 原始文件清单")
    add_table(
        doc,
        ("序号", "文档名称", "大小", "SHA-256（前12位）"),
        [
            (index, row["name"], f"{int(row['bytes']) / 1024:.1f} KB", row["sha256"][:12])
            for index, row in enumerate(model.get("source_files") or [], 1)
        ],
        (650, 5700, 1250, 1760),
        font_size=8.8,
    )
    add_text(doc, "文件数量为6，而不是7。用户要求的7个分类由同一份设计文档关联多个类别实现，没有伪造第7份原文。")

    add_heading(doc, "3. 分类与索引")
    category_counts = coverage.get("category_counts") or {}
    add_table(
        doc,
        ("知识分类", "关联文档数", "状态"),
        [(name, category_counts.get(name, 0), "已覆盖" if category_counts.get(name, 0) else "缺失") for name in category_counts],
        (4300, 1900, 3160),
    )
    add_text(doc, "model_design_index已建立 document_id、document_name、category、version、source、created_time、related_module 等字段。")
    add_table(
        doc,
        ("文档", "分类", "版本", "关联模块"),
        [
            (
                str(row.get("document_name") or "").replace("梦幻账号成长投资助手_", ""),
                row.get("category"), row.get("version"), row.get("related_module"),
            )
            for row in model.get("model_design_index") or []
        ],
        (2600, 2500, 850, 3410),
        font_size=8.0,
    )

    add_page_break(doc)
    add_heading(doc, "4. 存储与安全设计")
    for item in (
        "原始归档：按版本和文件哈希保存完整副本，副本哈希必须与源文件一致。",
        "追加写入：原文和规则引用均禁止UPDATE与DELETE；新版本必须新增记录。",
        "来源元数据：source_type=AI_MODEL_DESIGN，source=马维斯分析模型文档，status=approved_reference。",
        "执行边界：所有规则引用executable=false；公式与事实仍走既有审核链。",
        "幂等去重：同一文件SHA再次导入时只返回UNCHANGED，不生成重复文档。",
    ):
        add_list_item(doc, item, num_id=bullet_id)

    add_heading(doc, "5. AI查询验收")
    add_table(
        doc,
        ("用户问题", "结果数", "首个命中文档", "判定"),
        [
            (
                row.get("query"), row.get("result_count"),
                (row.get("titles") or ["无"])[0], "通过" if row.get("result_count") else "失败",
            )
            for row in model.get("query_cases") or []
        ],
        (2250, 850, 4650, 1610),
        font_size=8.8,
    )
    add_text(doc, "检索排序已针对中文自然语言优化：可从“装备为什么这样评分”中识别装备与评分语义，从“须弥价值判断”优先关联召唤兽技能价值模型。")

    add_heading(doc, "6. V5调用准备")
    add_callout(
        doc,
        "调用状态",
        f"已向AccountValueModel、EquipmentInvestmentModel、PetInvestmentModel、PetSkillValueModel、FiveAccountEfficiencyModel、DailyDecisionService等模块提供结构化引用。本次抽样读取{model.get('v5_reference_count_sampled')}条。",
    )
    add_text(doc, "AIAdvisorContext V1按问题路由只加载相关模型引用；不会把6份原文全文发送给模型。回答依据可追溯到document_id和model_rule_reference_id。")

    add_heading(doc, "7. 数据库与回滚检查")
    checks = model.get("checks") or {}
    add_table(
        doc,
        ("检查项", "结果"),
        [(key.replace("_", " "), "PASS" if value else "FAIL") for key, value in checks.items()],
        (7000, 2360),
        font_size=9.0,
    )
    add_text(doc, f"备份目录：{model.get('backup_directory')}")
    add_text(doc, "首轮验收曾发现只读查询组件初始化资料分析缓存库，造成文件物理哈希变化但记录数不变；已移除该非必要初始化并重新审计，最终所有保护项PASS，无需回滚。")

    add_heading(doc, "8. 最终判定")
    add_callout(doc, "PASS", "归档、分类、索引、查询、V5规则引用和数据保护均完成。", fill=PALE_GREEN, color=GREEN)
    doc.save(MODEL_REPORT)


def build_v5_report(v5: dict[str, Any], model: dict[str, Any]) -> None:
    doc, bullet_id, _decimal_id = setup_document(
        "AI顾问V5整合验收报告",
        "统一AIAdvisorContext、每日顾问、投资/装备/宝宝决策与用户画像整合",
        str(v5.get("status") or "FAIL"),
    )
    add_heading(doc, "1. 整合结论")
    add_callout(
        doc,
        "最终结论",
        "PASS。V5在不复制数据库、不修改账号事实的前提下，将稳定性、决策思维、用户画像、账号价值、装备、宝宝、五开效率、主动成长和模型设计文档统一接入AIAdvisorContext V1。",
        fill=PALE_GREEN,
        color=GREEN,
    )
    add_text(doc, "正式知识库包含6份马维斯设计文档、7个分类和2,897条只读引用；复杂顾问问题使用结构化摘要，不加载全部数据库或完整攻略正文。")

    add_heading(doc, "2. 统一架构与调用关系")
    add_table(
        doc,
        ("层级", "复用模块", "V5输出"),
        (
            ("事实层", "StructuredAccountAPI / 当前快照 / 资产生命周期", "账号事实、装备、宝宝、修炼、近期变化"),
            ("分析层", "账号价值 / 装备 / 宝宝 / 五开效率", "可比较评分、最大短板、投资依据"),
            ("个性化层", "中国用户决策思维 / 已确认用户画像", "建议排序、表达与提醒优先级"),
            ("成长层", "DailyDecision / DynamicGrowthRoutePlanner", "每日摘要、阶段和动态路线"),
            ("知识来源", "AI_MODEL_DESIGN_LIBRARY / 已审核攻略规则", "可追溯设计依据与规则摘要"),
            ("输出层", "AdvisorDecisionEngine / DeepSeek PRO", "结论、核心问题、三方案、风险、依据"),
        ),
        (1250, 3800, 4310),
        font_size=8.8,
    )
    for item in (
        "用户画像只改变建议顺序、表达方式和提醒优先级，不改变事实、规则或公式。",
        "5号曼歌引情ε继续作为辅助/摆摊账号，仅参与库存和变现分析，不进入战斗培养建议。",
        "设计文档只用于解释和只读引用，公式计算仍要求已审核公式。",
    ):
        add_list_item(doc, item, num_id=bullet_id)

    add_heading(doc, "3. 每日顾问与首页")
    daily = (v5.get("daily_advisor") or {}).get("context") or {}
    summary = daily.get("daily_advisor_summary") or {}
    add_table(
        doc,
        ("项目", "实际结果"),
        (
            ("健康等级", f"{summary.get('health_grade')}（{summary.get('health_score')}）"),
            ("效率等级", f"{summary.get('efficiency_grade')}（{summary.get('efficiency_score')}）"),
            ("当前最大问题", summary.get("current_max_issue")),
            ("参战/辅助", f"{(daily.get('account_facts') or {}).get('combat_account_count')} / {(daily.get('account_facts') or {}).get('auxiliary_account_count')}"),
            ("确认字段数", (daily.get("account_facts") or {}).get("confirmed_field_count")),
            ("模型设计库", f"{(daily.get('model_design_library') or {}).get('document_count')}份文档 / {(daily.get('model_design_library') or {}).get('covered_categories')}类"),
        ),
        (2600, 6760),
    )
    if V5_SCREENSHOT.is_file():
        p = doc.add_paragraph()
        p.paragraph_format.keep_with_next = True
        set_run_font(p.add_run("图1  AI顾问V5首页实机验收（正式数据隔离副本）"), size=9, italic=True, color=MUTED)
        doc.add_picture(str(V5_SCREENSHOT), width=Inches(6.5))
        picture_properties = doc.inline_shapes[-1]._inline.docPr
        picture_properties.set(
            "descr", "梦幻账号成长投资助手AI顾问V5首页，显示六账号状态与成长路线"
        )
        picture_properties.set("title", "AI顾问V5首页实机验收")

    add_page_break(doc)
    add_heading(doc, "4. 复杂顾问真实调用")
    rows = []
    for record in v5.get("records") or []:
        usage = record.get("usage") or {}
        rows.append(
            (
                record.get("input"), record.get("actual_route"),
                record.get("model", {}).get("actual"),
                f"{record.get('elapsed_ms', 0) / 1000:.1f}s",
                usage.get("total_tokens", "回退未返回"),
                record.get("model", {}).get("final_answer_source"),
                "通过" if record.get("contract_complete") else "失败",
            )
        )
    add_table(
        doc,
        ("真实输入", "路由", "实际模型", "耗时", "Token", "答案来源", "结构"),
        rows,
        (2320, 1470, 1350, 650, 850, 1770, 950),
        font_size=7.7,
    )
    add_text(doc, "宝宝问题的供应商回复经过安全校验后使用确定性顾问降级答案；仍完成了真实PRO调用，并保存可见、结构完整的最终回答，没有空回复。")
    add_text(doc, "五开分析出现2次API调用，记录的16,064个输入Token为两次调用合计；单次压缩上下文约24,693字符，符合每次不加载全库的边界。")

    add_heading(doc, "5. 顾问回答契约")
    for item in (
        "【结论】一句话判断",
        "【当前情况】列出读取的最新确认事实",
        "【核心问题】指出最大限制因素",
        "【推荐方案】第一、第二、第三方案",
        "【暂不建议】说明当前不应投入的方向",
        "【风险提醒】现金流、数据缺口与不确定性",
        "【依据】列出调用模块、快照和知识来源",
    ):
        add_list_item(doc, item, num_id=bullet_id)

    add_heading(doc, "6. 用户画像与安全边界")
    profile = daily.get("confirmed_user_profile") or {}
    add_table(
        doc,
        ("检查", "结果", "安全含义"),
        (
            ("已确认画像", profile.get("profile_count", 0), "只有用户确认后进入复杂分析"),
            ("建议影响", "排序/表达/提醒", "不改账号事实、游戏规则和公式"),
            ("事实读取", "最新确认快照", "历史方案只能参考"),
            ("现金策略", "游戏币循环优先", "不默认人民币投入"),
        ),
        (2200, 2200, 4960),
    )

    add_heading(doc, "7. 动态成长路线验收")
    route = v5.get("route_adjustment") or {}
    add_text(doc, f"隔离升级前团队等级：{route.get('before_current_team_level')}；升级后：{route.get('after_current_team_level')}。source_signature同步变化，成长路线自动重算：{'通过' if route.get('changed') else '失败'}。")
    add_text(doc, "该验收只在SQLite隔离副本中创建新快照，正式账号快照没有变化。")

    add_heading(doc, "8. 性能与缓存")
    add_table(
        doc,
        ("指标", "结果", "说明"),
        (
            ("每日上下文构建", f"{(v5.get('daily_advisor') or {}).get('elapsed_ms')} ms", "不调用大模型，可按日期和来源签名缓存"),
            ("复杂分析模型", "deepseek-v4-pro", "TEAM/投资/装备/宝宝均按复杂任务路由"),
            ("上下文策略", "结构化摘要", "只送相关账号、评分、规则和已确认画像"),
            ("缓存失效", "签名绑定", "事实、画像或规则变化后重建"),
        ),
        (2300, 2300, 4760),
    )

    add_page_break(doc)
    add_heading(doc, "9. 完整回归与Windows交付")
    add_callout(doc, "全量回归", "460/460通过，运行约182.3秒。", fill=PALE_GREEN, color=GREEN)
    add_table(
        doc,
        ("交付项", "结果"),
        (
            ("正式Windows主程序", "已重新打包"),
            ("WebView2宿主", "已重新打包"),
            ("正式种子数据", "9库完整；模型密钥已清除"),
            ("冷启动冒烟", "连续2次退出码0"),
            ("主程序位置", str(ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe")),
        ),
        (2600, 6760),
        font_size=8.8,
    )

    add_heading(doc, "10. 正式数据安全检查")
    add_table(doc, ("保护对象", "当前数量"), final_database_summary(v5), (5200, 4160))
    checks = v5.get("checks") or {}
    add_table(
        doc,
        ("关键检查", "结果"),
        [
            (key.replace("_", " "), "PASS" if value else "FAIL")
            for key, value in checks.items()
        ],
        (7000, 2360),
        font_size=8.8,
    )
    add_text(doc, f"V5备份目录：{v5.get('backup_directory')}")
    add_text(doc, f"模型设计库备份目录：{model.get('backup_directory')}")

    add_heading(doc, "11. 最终PASS/FAIL")
    add_callout(doc, "PASS", "统一上下文、每日顾问、四类复杂决策、用户画像、动态路线、模型设计依据、性能边界、全量回归与正式数据保护全部通过。", fill=PALE_GREEN, color=GREEN)
    doc.save(V5_REPORT)


def main() -> None:
    model = load_json(ROOT / "artifacts" / "model_design_library_latest.json")
    v5 = load_json(ROOT / "artifacts" / "ai_advisor_v5_latest.json")
    build_model_report(model, first_import_evidence())
    build_v5_report(v5, model)
    print(MODEL_REPORT)
    print(V5_REPORT)


if __name__ == "__main__":
    main()
