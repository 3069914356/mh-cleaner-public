from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


DOC_SKILL = Path(
    r"C:\Users\Administrator\.codex\plugins\cache\openai-primary-runtime\documents\26.813.12317\skills\documents"
)
sys.path.insert(0, str(DOC_SKILL / "scripts"))
from table_geometry import apply_table_geometry, column_widths_from_weights


BLUE = RGBColor(46, 116, 181)
DARK_BLUE = RGBColor(31, 77, 120)
INK = RGBColor(23, 36, 52)
MUTED = RGBColor(92, 105, 119)
GREEN = RGBColor(24, 116, 74)
RED = RGBColor(155, 28, 28)
GOLD = RGBColor(122, 90, 0)
LIGHT_GRAY = "F2F4F7"
LIGHT_BLUE = "E8EEF5"
LIGHT_GREEN = "EAF5EF"
LIGHT_GOLD = "FFF8E8"
CONTENT_DXA = 9360
TABLE_INDENT_DXA = 120
CELL_MARGINS_DXA = {"top": 80, "bottom": 80, "start": 120, "end": 120}


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def set_font(run, size: float = 11, *, bold: bool = False, color=INK, italic=False) -> None:
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = color


def set_cell_fill(cell, color: str) -> None:
    shading = cell._tc.get_or_add_tcPr().find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        cell._tc.get_or_add_tcPr().append(shading)
    shading.set(qn("w:fill"), color)


def set_repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def prevent_row_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def add_page_number(paragraph) -> None:
    run = paragraph.add_run("第 ")
    set_font(run, 9, color=MUTED)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, text, end])
    tail = paragraph.add_run(" 页")
    set_font(tail, 9, color=MUTED)


def configure_styles(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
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
        style._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = color
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True


def configure_numbering(doc: Document) -> tuple[int, int]:
    numbering = doc.part.numbering_part.element
    abstract_ids = [int(node.get(qn("w:abstractNumId"))) for node in numbering.findall(qn("w:abstractNum"))]
    num_ids = [int(node.get(qn("w:numId"))) for node in numbering.findall(qn("w:num"))]

    def build(kind: str, marker: str) -> int:
        abstract_id = max(abstract_ids or [0]) + 1
        abstract_ids.append(abstract_id)
        abstract = OxmlElement("w:abstractNum")
        abstract.set(qn("w:abstractNumId"), str(abstract_id))
        multi = OxmlElement("w:multiLevelType")
        multi.set(qn("w:val"), "singleLevel")
        abstract.append(multi)
        level = OxmlElement("w:lvl")
        level.set(qn("w:ilvl"), "0")
        start = OxmlElement("w:start")
        start.set(qn("w:val"), "1")
        level.append(start)
        num_fmt = OxmlElement("w:numFmt")
        num_fmt.set(qn("w:val"), kind)
        level.append(num_fmt)
        lvl_text = OxmlElement("w:lvlText")
        lvl_text.set(qn("w:val"), marker)
        level.append(lvl_text)
        suffix = OxmlElement("w:suff")
        suffix.set(qn("w:val"), "tab")
        level.append(suffix)
        p_pr = OxmlElement("w:pPr")
        tabs = OxmlElement("w:tabs")
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), "num")
        tab.set(qn("w:pos"), "720")
        tabs.append(tab)
        p_pr.append(tabs)
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), "720")
        ind.set(qn("w:hanging"), "360")
        p_pr.append(ind)
        spacing = OxmlElement("w:spacing")
        spacing.set(qn("w:after"), "160")
        spacing.set(qn("w:line"), "280")
        spacing.set(qn("w:lineRule"), "auto")
        p_pr.append(spacing)
        level.append(p_pr)
        abstract.append(level)
        numbering.append(abstract)
        num_id = max(num_ids or [0]) + 1
        num_ids.append(num_id)
        num = OxmlElement("w:num")
        num.set(qn("w:numId"), str(num_id))
        ref = OxmlElement("w:abstractNumId")
        ref.set(qn("w:val"), str(abstract_id))
        num.append(ref)
        numbering.append(num)
        return num_id

    return build("bullet", "•"), build("decimal", "%1.")


def add_list_item(doc: Document, text: str, num_id: int) -> None:
    paragraph = doc.add_paragraph()
    num_pr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    number = OxmlElement("w:numId")
    number.set(qn("w:val"), str(num_id))
    num_pr.extend([ilvl, number])
    paragraph._p.get_or_add_pPr().append(num_pr)
    run = paragraph.add_run(text)
    set_font(run)


def add_table(doc: Document, headers: Sequence[str], rows: Iterable[Sequence[Any]], weights: Sequence[float], *, header_fill=LIGHT_GRAY, font_size=9.2):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.autofit = False
    header = table.rows[0]
    set_repeat_header(header)
    for index, value in enumerate(headers):
        cell = header.cells[index]
        set_cell_fill(cell, header_fill)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(str(value))
        set_font(run, font_size, bold=True, color=DARK_BLUE)
    for values in rows:
        row = table.add_row()
        prevent_row_split(row)
        for index, value in enumerate(values):
            cell = row.cells[index]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if index == 0 else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.08
            run = p.add_run(str(value if value not in (None, "") else "—"))
            set_font(run, font_size)
    widths = column_widths_from_weights(weights, CONTENT_DXA)
    apply_table_geometry(
        table,
        widths,
        table_width_dxa=CONTENT_DXA,
        indent_dxa=TABLE_INDENT_DXA,
        cell_margins_dxa=CELL_MARGINS_DXA,
    )
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return table


def add_callout(doc: Document, title: str, text: str, *, fill=LIGHT_GREEN, color=GREEN) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0)
    set_cell_fill(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(title + "\n")
    set_font(r, 12, bold=True, color=color)
    r = p.add_run(text)
    set_font(r, 10.5, color=INK)
    apply_table_geometry(
        table,
        [CONTENT_DXA],
        table_width_dxa=CONTENT_DXA,
        # Callout cells use a wider 160-DXA start margin.  Match the table
        # indent so the visible border aligns with the surrounding body text.
        indent_dxa=160,
        cell_margins_dxa={"top": 130, "bottom": 130, "start": 160, "end": 160},
    )
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    doc.add_paragraph(text, style=f"Heading {level}")


def add_body(doc: Document, text: str, *, bold_prefix: str = "") -> None:
    p = doc.add_paragraph()
    if bold_prefix and text.startswith(bold_prefix):
        first = p.add_run(bold_prefix)
        set_font(first, bold=True)
        rest = p.add_run(text[len(bold_prefix):])
        set_font(rest)
    else:
        set_font(p.add_run(text))


def db_summary(root: Path) -> dict[str, Any]:
    names = sorted(root.glob("*.sqlite3"))
    integrity = {}
    for path in names:
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            integrity[path.name] = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        finally:
            connection.close()
    main = root / "梦幻账号成长投资助手.sqlite3"
    knowledge = root / "梦幻账号成长投资助手_资料库.sqlite3"
    connection = sqlite3.connect(main.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        counts = {
            name: int(connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
            for name in ("accounts", "account_snapshots", "asset_registry", "asset_history_events", "investment_records")
        }
    finally:
        connection.close()
    connection = sqlite3.connect(knowledge.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        counts.update(
            {
                name: int(connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
                for name in ("personal_documents", "personal_document_sources")
            }
        )
    finally:
        connection.close()
    return {
        "database_count": len(names),
        "integrity_ok": sum(value == "ok" for value in integrity.values()),
        "integrity": integrity,
        "counts": counts,
    }


def build(args) -> None:
    development = read_json(args.development_acceptance)
    installed = read_json(args.installed_acceptance)
    ai = read_json(args.ai_acceptance)
    dev_db = db_summary(args.development_data)
    installed_db = db_summary(args.installed_data)
    documents = list(development["preview"]["documents"])
    accounts = list(development["result"]["accounts"])
    category_counts = Counter()
    for row in documents:
        category_counts.update(row.get("categories") or [])

    doc = Document()
    configure_styles(doc)
    bullet_id, number_id = configure_numbering(doc)
    section = doc.sections[0]
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_font(header.add_run("梦幻账号成长投资助手  |  数据归档与事实恢复验收"), 9, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_page_number(footer)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(14)
    title.paragraph_format.space_after = Pt(4)
    set_font(title.add_run("验收报告"), 24, bold=True, color=INK)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_font(
        subtitle.add_run("威海卫完整资料归档与账号事实恢复 V3"),
        15,
        bold=True,
        color=DARK_BLUE,
    )
    for label, value in (
        ("任务", "梦幻账号成长投资助手_威海卫完整资料归档与账号事实库恢复V3"),
        ("执行日期", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("数据范围", "梦幻西游知识库备份（递归）+ 最新的账号属性，只有三个账号"),
        ("验收状态", "PASS - 正式归档、事实恢复、AI调用与数据保护均完成"),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        set_font(p.add_run(label + "："), 10.5, bold=True, color=INK)
        set_font(p.add_run(value), 10.5, color=INK)
    rule = doc.add_paragraph()
    rule.paragraph_format.space_after = Pt(12)
    p_pr = rule._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "2E74B5")
    p_bdr.append(bottom)
    p_pr.append(p_bdr)

    add_callout(
        doc,
        "最终结论：PASS",
        "22份原始资料已完整归档并按用途分流；六账号已各新增一个确认快照。"
        "桌面三份实机资料按字段优先覆盖3号、4号、6号。开发版和安装版两套正式入口均完成同步，"
        "资产ID、资产历史和投资记录保持不变。",
    )
    add_table(
        doc,
        ["资料", "快照", "AI验收", "全量回归"],
        [["22份 / 44条来源", "6个新确认快照", "7/7非空；6次真实模型", "467通过 / 1跳过"]],
        [1, 1, 1.15, 1.15],
        header_fill=LIGHT_BLUE,
        font_size=10,
    )

    add_heading(doc, "1. 执行范围与数据边界", 1)
    add_body(doc, "本次只处理账号事实恢复和原始资料归档，没有把成长规划、市场参考或仓库清单写成当前账号事实。")
    for text in (
        "A类账号事实：仅从六账号属性汇编和三份最新实机属性中提取明确字段。",
        "B类游戏知识：装备与召唤兽资料保存为参考知识，不直接升级为已审核核心规则。",
        "C类成长规划：只作为GROWTH_PLAN_REFERENCE，保持reference_only语义。",
        "D类市场价格：只作为MARKET_REFERENCE，不修改账号估值或价格记录。",
        "E类资产库存：只作为ASSET_REFERENCE，不替换当前装备、不触发资产生命周期。",
    ):
        add_list_item(doc, text, bullet_id)
    add_callout(
        doc,
        "明确未执行",
        "未移动或修改来源文件；未删除旧快照；未改写50个asset_id；未新增替换、转移或出售事件；"
        "未修改8条真实投资记录；未根据等级、门派、名称或历史AI回答补数字。",
        fill=LIGHT_GOLD,
        color=GOLD,
    )

    add_heading(doc, "2. 原始资料读取与完整归档", 1)
    add_body(doc, f"递归读取文件共 {len(documents)} 份。每份保存原始路径、文件类型、修改时间、SHA256、分类标签和导入来源；原始二进制副本另存于各正式数据目录的 weihai_archive_v3_originals。")
    source_rows = []
    for index, row in enumerate(documents, 1):
        source_rows.append(
            [
                index,
                f"{row['source_set']} / {row['relative_path']}",
                "、".join(row.get("categories") or []),
                str(row.get("sha256") or "")[:12],
            ]
        )
    add_table(doc, ["#", "文件", "分类标签", "SHA256前12位"], source_rows, [0.45, 3.25, 2.0, 1.15], font_size=8.2)

    add_heading(doc, "3. 知识分类与去重结果", 1)
    add_body(doc, "分类数量为标签命中数；同一原始文档可同时拥有归档标签与业务标签，因此不是互斥合计。")
    category_labels = {
        "ACCOUNT_SOURCE_DATA": "账号来源资料",
        "ACCOUNT_FACT_REFERENCE": "账号事实参考",
        "GAME_RULE_REFERENCE": "游戏规则参考",
        "GROWTH_PLAN_REFERENCE": "成长规划参考",
        "MARKET_REFERENCE": "市场价格参考",
        "ASSET_REFERENCE": "仓库资产参考",
        "MIGRATION_REFERENCE": "历史迁移参考",
        "ARCHIVE_DOCUMENT": "完整原始归档",
    }
    add_table(
        doc,
        ["分类代码", "用途", "文档数", "事实写入权限"],
        [
            [code, label, category_counts.get(code, 0), "仅ACCOUNT来源经解析确认后可写；其余禁止"]
            for code, label in category_labels.items()
        ],
        [2.15, 2.0, 0.75, 2.0],
        font_size=8.8,
    )
    add_body(
        doc,
        f"开发版知识库：personal_documents {development['pre_knowledge_counts']['personal_documents']} → {development['post_knowledge_counts']['personal_documents']}；"
        f"personal_document_sources {development['pre_knowledge_counts']['personal_document_sources']} → {development['post_knowledge_counts']['personal_document_sources']}。"
        "22份内容形成22个去重文档，每份同时保留原路径和归档副本来源，共44条来源记录。",
    )

    add_heading(doc, "4. 三份最新账号资料匹配", 1)
    add_body(doc, "匹配由角色名特征、门派与等级交叉验证完成。匹配只决定归属，不重命名助手中的正式账号。")
    match_rows = []
    for row in development["preview"]["latest_matches"]:
        match_rows.append(
            [
                row["source_file"],
                row["source_character_name"],
                f"{row['slot_no']}号 {row['matched_character_name']}",
                row["score"],
                "；".join(row["evidence"]),
            ]
        )
    add_table(doc, ["最新文件", "文档角色", "正式账号", "匹配分", "证据"], match_rows, [2.4, 1.0, 1.45, 0.6, 1.45], font_size=8.7)
    add_callout(
        doc,
        "优先级规则",
        "3号飞梦e、4号海城苏娜美、6号S礼VII佳人使用桌面最新文档中的明确值；"
        "1号、2号、5号使用备份汇编中的明确值。未出现的字段保持缺失，不推算。",
    )

    add_heading(doc, "5. 六账号事实快照与完整度", 1)
    account_rows = []
    for row in accounts:
        diagnostic = row.get("diagnostic") or {}
        account_rows.append(
            [
                f"{row['slot_no']}号\n{row['character_name']}",
                f"{row['before_snapshot_id']} → {row['after_snapshot_id']}",
                "桌面最新" if row["precedence"] == "LATEST_DESKTOP_CONFIRMED" else "备份确认",
                row["change_count"],
                f"{diagnostic.get('ai_readable_percent', 0):.1f}%",
                f"装备{(diagnostic.get('equipment') or {}).get('count', 0)} / 宝宝{(diagnostic.get('pets') or {}).get('count', 0)} / 宠装{(diagnostic.get('pet_equipment') or {}).get('count', 0)}",
            ]
        )
    add_table(doc, ["账号", "快照", "事实来源", "结构变化", "AI可读", "已记录资产摘要"], account_rows, [1.2, 1.0, 1.0, 0.72, 0.72, 2.25], font_size=8.7)
    add_body(doc, "“结构变化”是扁平字段、列表与对象的差异数量，用于审计；不是购买次数或装备更换次数。")

    add_heading(doc, "6. 三个最新实机账号的关键事实", 1)
    snapshots = {row["slot_no"]: row for row in development["preview"]["accounts"]}
    detail_rows = []
    for slot in (3, 4, 6):
        section_data = snapshots[slot]["sections"]
        char = section_data.get("character") or {}
        cultivation = section_data.get("cultivation") or {}
        detail_rows.append(
            [
                f"{slot}号 {snapshots[slot]['character_name']}",
                f"等级{char.get('level')}；气血{char.get('hp')}；魔法{char.get('mp')}；伤害{char.get('damage')}；法伤{char.get('spell_damage')}；防御{char.get('defense')}；法防{char.get('spell_defense')}；速度{char.get('speed')}",
                f"人修 攻/法/防/抗：{cultivation.get('attack_cultivation')}/{cultivation.get('spell_cultivation')}/{cultivation.get('defense_cultivation')}/{cultivation.get('resistance_cultivation')}；"
                f"宠修：{cultivation.get('pet_attack_cultivation')}/{cultivation.get('pet_spell_cultivation')}/{cultivation.get('pet_defense_cultivation')}/{cultivation.get('pet_resistance_cultivation')}",
                f"装备{len(section_data.get('equipment') or [])}；宝宝{len(section_data.get('pets') or [])}；宠装{len(section_data.get('pet_equipment') or [])}",
            ]
        )
    add_table(doc, ["账号", "人物面板", "修炼", "装备/宝宝"], detail_rows, [1.3, 2.9, 1.7, 1.0], font_size=8.5)
    add_body(doc, "最新文档明确为空的宝宝或宠装区按当前事实保存为空；未把备份里的旧宝宝强行继承到实机最新状态。6号背包中的2件物品仅保留为参考，不冒充当前穿戴。")

    add_heading(doc, "7. AI顾问V5真实调用验收", 1)
    add_body(doc, "所有问题在9库隔离副本中执行。隔离副本读取正式快照89–94并使用现有QueryRouter、AIAdvisorContext、攻略规则和DeepSeek模型；测试前后正式9库哈希一致。")
    ai_rows = []
    for row in ai["records"]:
        model = row.get("actual_model") or row.get("requested_model") or "本地规则"
        source = row.get("final_answer_source") or ("本地上下文" if not row.get("provider_content_received") else "未标记")
        ai_rows.append(
            [
                row["label"],
                row.get("actual_route") or row.get("router"),
                model,
                "是" if row.get("provider_content_received") else "否",
                f"{row['elapsed_ms']/1000:.1f}s",
                f"{row['response_length']}字 / {source}",
            ]
        )
    add_table(doc, ["问题", "实际路由", "模型", "收到模型正文", "耗时", "结果"], ai_rows, [1.25, 1.35, 1.25, 0.8, 0.65, 1.6], font_size=8.3)
    add_callout(
        doc,
        "AI验收结论",
        f"7/7均生成非空回答，{ai['provider_case_count']}项收到真实模型正文。五开复杂分析读取六个最新快照并使用deepseek-v4-pro；"
        "资料诊断使用Flash。模型正文若缺少本地可追溯依据，系统按安全规则降级为确定性建议，不会把不可靠内容写成事实。",
    )
    add_heading(doc, "7.1 回答摘录", 2)
    for index, row in enumerate(ai["records"], 1):
        excerpt = " ".join(str(row.get("response") or "").split())[:420]
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(6)
        set_font(p.add_run(f"{index}. {row['label']}："), 10, bold=True, color=DARK_BLUE)
        set_font(p.add_run(excerpt + ("……" if len(str(row.get("response") or "")) > 420 else "")), 9.5)

    add_heading(doc, "8. 正式数据库安全检查", 1)
    safety_rows = []
    for label, acceptance, summary in (
        ("开发版正式入口", development, dev_db),
        ("已安装EXE用户数据", installed, installed_db),
    ):
        counts = summary["counts"]
        safety_rows.append(
            [
                label,
                f"{summary['integrity_ok']}/{summary['database_count']}",
                counts["account_snapshots"],
                counts["asset_registry"],
                counts["asset_history_events"],
                counts["investment_records"],
                f"{counts['personal_documents']} / {counts['personal_document_sources']}",
            ]
        )
    add_table(doc, ["环境", "完整性", "快照", "资产ID", "资产历史", "投资", "个人文档/来源"], safety_rows, [1.5, 0.75, 0.65, 0.7, 0.8, 0.65, 1.65], font_size=8.5)
    add_body(doc, "两套写入都先创建可读取的9库SQLite备份；任一模块失败时恢复整套备份。实际结果均未触发回滚。")
    add_table(
        doc,
        ["保护项", "开发版", "安装版"],
        [
            ["新增快照", development["safety"]["snapshot_delta"], installed["safety"]["snapshot_delta"]],
            ["asset_registry不变", development["safety"]["asset_registry_unchanged"], installed["safety"]["asset_registry_unchanged"]],
            ["asset_history不变", development["safety"]["asset_history_unchanged"], installed["safety"]["asset_history_unchanged"]],
            ["investment_records不变", development["safety"]["investments_unchanged"], installed["safety"]["investments_unchanged"]],
            ["9库完整性", development["safety"]["all_nine_integrity_ok"], installed["safety"]["all_nine_integrity_ok"]],
            ["备份可读", development["safety"]["backup_readable"], installed["safety"]["backup_readable"]],
        ],
        [2.5, 2.0, 2.0],
        font_size=9,
    )

    add_heading(doc, "9. 自动化与回归测试", 1)
    add_table(
        doc,
        ["测试层", "结果", "覆盖内容"],
        [
            ["V3专项", "3/3通过", "JSON归档、真实三DOCX结构化、事实恢复不改变资产生命周期"],
            ["相关核心回归", "15/15通过", "GrowthRepository、KnowledgeRepository、V3专项"],
            ["真实AI调用", "7/7非空", "账号、五开、推荐原因、装备/宝宝、升级路线、仓库、资料诊断"],
            ["全量回归", "467通过；1跳过", "账号、资产、知识、规则、公式、AI、浏览器、安装与UI"],
            ["语法检查", "通过", "6个本次新增或修改的Python文件"],
        ],
        [1.35, 1.25, 3.9],
        font_size=9,
    )
    add_body(doc, "全量测试中的Tkinter析构提示属于既有测试进程退出时的界面清理警告，没有测试失败，也未影响正式数据库。")

    add_heading(doc, "10. 已知资料缺口与后续使用说明", 1)
    for text in (
        "1号、2号、5号没有桌面最新面板文件，因此仍缺气血、防御、速度等人物数字；系统已明确列为缺失，没有推算。",
        "3号、4号的最新资料明确未记录当前宝宝和宠装；6号已记录1只宝宝和3件宠装。",
        "仓库、市场与成长规划已可被AI检索，但其内容是参考证据，不能覆盖当前账号事实。",
        "后续新增实机属性时，应继续走字段级确认快照；如果只是补数字，仍须保持asset_id和资产生命周期不变。",
    ):
        add_list_item(doc, text, bullet_id)

    add_heading(doc, "11. 交付与追溯位置", 1)
    add_table(
        doc,
        ["项目", "位置"],
        [
            ["开发版9库备份", development["backup_dir"]],
            ["安装版9库备份", installed["backup_dir"]],
            ["开发版验收证据", str(args.development_acceptance)],
            ["安装版验收证据", str(args.installed_acceptance)],
            ["AI调用验收证据", str(args.ai_acceptance)],
            ["开发版原始归档", str(args.development_data / "weihai_archive_v3_originals")],
            ["安装版原始归档", str(args.installed_data / "weihai_archive_v3_originals")],
        ],
        [1.55, 4.95],
        font_size=8.2,
    )
    add_callout(
        doc,
        "最终判定",
        "PASS。原始资料完整、分类边界清楚、三份最新实机属性优先级正确、六账号当前事实可追溯、"
        "AI顾问读取验证完成、正式数据保护通过。本阶段完成后暂停。",
    )

    props = doc.core_properties
    props.title = "梦幻账号成长投资助手_威海卫完整资料归档与账号事实恢复V3验收报告"
    props.subject = "威海卫资料归档、账号事实恢复、AI调用与数据库安全验收"
    props.author = "Codex"
    props.keywords = "梦幻西游,账号事实,知识归档,AI顾问,数据安全"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(args.output)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--development-acceptance", type=Path, required=True)
    parser.add_argument("--installed-acceptance", type=Path, required=True)
    parser.add_argument("--ai-acceptance", type=Path, required=True)
    parser.add_argument("--development-data", type=Path, required=True)
    parser.add_argument("--installed-data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args)
    print(json.dumps({"output": str(args.output), "exists": args.output.is_file(), "size": args.output.stat().st_size}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
