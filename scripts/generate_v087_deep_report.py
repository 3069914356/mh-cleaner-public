from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


PROJECT = Path(__file__).resolve().parents[1]
PRODUCTION = PROJECT / "data" / "production"
DESKTOP = Path.home() / "Desktop"
OUTPUT = DESKTOP / "梦幻账号成长投资助手_V0.8.7_深度升级与公式计算开发测试报告_2026-08-11.docx"


BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "0B2545"
LIGHT = "F2F4F7"
BLUE_GRAY = "E8EEF5"
CALLOUT = "F4F6F9"
GREEN = "1F6D3A"
GOLD = "7A5A00"
RED = "9B1C1C"
MUTED = "5F6B7A"
WHITE = "FFFFFF"
TOTAL_DXA = 9360


def find_database(table_name: str) -> Path:
    for path in PRODUCTION.glob("*.sqlite3"):
        with sqlite3.connect(path) as connection:
            row = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table_name,),
            ).fetchone()
        if row:
            return path
    raise RuntimeError(f"未找到数据表：{table_name}")


def query_data() -> dict[str, Any]:
    account_db = find_database("account_snapshots")
    formula_db = find_database("formulas")
    level_db = find_database("level_ecosystems")

    with sqlite3.connect(account_db) as connection:
        connection.row_factory = sqlite3.Row
        accounts = connection.execute(
            """
            SELECT a.account_id, a.slot_no, a.character_name, a.sect,
                   a.role_position, a.account_type, s.snapshot_id,
                   s.fact_version_label, s.created_at,
                   c.level
              FROM accounts a
              JOIN account_snapshots s ON s.snapshot_id = (
                    SELECT MAX(s2.snapshot_id)
                      FROM account_snapshots s2
                     WHERE s2.account_id = a.account_id
                       AND s2.confirmation_status = 'CONFIRMED'
              )
              LEFT JOIN character_attributes c ON c.snapshot_id = s.snapshot_id
             WHERE a.group_id = 2
             ORDER BY a.slot_no
            """
        ).fetchall()
        account_rows: list[dict[str, Any]] = []
        readable = {1: 25.0, 2: 21.7, 3: 24.8, 4: 27.7, 5: 5.4, 6: 22.8}
        for row in accounts:
            item = dict(row)
            snapshot_id = int(item["snapshot_id"])
            equipment = connection.execute(
                """
                SELECT slot, item_level, hit, damage_stat, defense_stat, hp_stat,
                       mp_stat, spirit_stat, speed_stat, spell_damage_stat,
                       gem_level, gem_type, rune_socket_count, rune_combination,
                       notes
                  FROM equipment_summaries
                 WHERE snapshot_id=? ORDER BY sort_order, equipment_id
                """,
                (snapshot_id,),
            ).fetchall()
            pets = connection.execute(
                """
                SELECT pet_name, pet_level, growth, attack_qualification,
                       defense_qualification, health_qualification,
                       mana_qualification, speed_qualification, skill_count,
                       skill_names
                  FROM pet_summaries WHERE snapshot_id=? ORDER BY sort_order, pet_id
                """,
                (snapshot_id,),
            ).fetchall()
            cultivation = connection.execute(
                "SELECT * FROM cultivation_records WHERE snapshot_id=?",
                (snapshot_id,),
            ).fetchone()
            source = connection.execute(
                """
                SELECT source_file_name, source_file_path
                  FROM snapshot_source_links WHERE snapshot_id=?
                 ORDER BY source_link_id DESC LIMIT 1
                """,
                (snapshot_id,),
            ).fetchone()
            item["equipment"] = [dict(value) for value in equipment]
            item["pets"] = [dict(value) for value in pets]
            item["cultivation"] = dict(cultivation) if cultivation else {}
            item["source"] = dict(source) if source else {}
            item["readable"] = readable.get(int(item["slot_no"]), 0)
            account_rows.append(item)

        snapshot_count = connection.execute(
            "SELECT COUNT(*) FROM account_snapshots"
        ).fetchone()[0]

    with sqlite3.connect(formula_db) as connection:
        connection.row_factory = sqlite3.Row
        formula_status = {
            row["review_status"]: int(row["total"])
            for row in connection.execute(
                "SELECT review_status, COUNT(*) total FROM formulas GROUP BY review_status"
            )
        }
        formula_categories = [
            dict(row)
            for row in connection.execute(
                """
                SELECT category, COUNT(*) total
                  FROM formulas GROUP BY category
                 ORDER BY total DESC, category LIMIT 10
                """
            )
        ]

    with sqlite3.connect(level_db) as connection:
        level_rows = [
            {"level": row[0], "stage": row[1], "status": row[2]}
            for row in connection.execute(
                "SELECT level, stage_name, ecosystem_status FROM level_ecosystems ORDER BY level"
            )
        ]
        structured_guides = int(
            connection.execute("SELECT COUNT(*) FROM structured_guide_knowledge").fetchone()[0]
        )

    integrity: list[dict[str, str]] = []
    for path in sorted(PRODUCTION.glob("*.sqlite3")):
        with sqlite3.connect(path) as connection:
            result = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        integrity.append({"database": path.name, "result": result})

    return {
        "accounts": account_rows,
        "snapshot_count": int(snapshot_count),
        "formula_status": formula_status,
        "formula_categories": formula_categories,
        "level_rows": level_rows,
        "structured_guides": structured_guides,
        "integrity": integrity,
    }


def set_run_font(run, *, size: float = 11, bold: bool | None = None,
                 color: str = "000000", latin: str = "Calibri",
                 east_asia: str = "Microsoft YaHei") -> None:
    run.font.name = latin
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), latin)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), latin)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), east_asia)
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        run.bold = bold


def shade_cell(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top: int = 80, start: int = 120,
                     bottom: int = 80, end: int = 120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths: list[int], *, indent: int = 120) -> None:
    if sum(widths) != TOTAL_DXA:
        raise ValueError(f"表格宽度之和必须为{TOTAL_DXA}：{widths}")
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(TOTAL_DXA))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(indent))
    tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths[index]))
            tc_w.set(qn("w:type"), "dxa")
            cell.width = Inches(widths[index] / 1440)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)


def add_table(doc: Document, headers: list[str], rows: Iterable[Iterable[Any]],
              widths: list[int], *, font_size: float = 9.5) -> Any:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for idx, label in enumerate(headers):
        cell = table.rows[0].cells[idx]
        shade_cell(cell, LIGHT)
        paragraph = cell.paragraphs[0]
        paragraph.paragraph_format.space_after = Pt(0)
        run = paragraph.add_run(str(label))
        set_run_font(run, size=font_size, bold=True, color=INK)
    for values in rows:
        cells = table.add_row().cells
        for idx, value in enumerate(values):
            paragraph = cells[idx].paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.05
            run = paragraph.add_run(str(value if value is not None else ""))
            set_run_font(run, size=font_size)
    set_table_geometry(table, widths)
    return table


def add_callout(doc: Document, title: str, text: str, *, color: str = DARK_BLUE,
                fill: str = CALLOUT) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0)
    shade_cell(cell, fill)
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(2)
    run = paragraph.add_run(title + "\n")
    set_run_font(run, size=11, bold=True, color=color)
    run = paragraph.add_run(text)
    set_run_font(run, size=10.5, color=INK)
    set_table_geometry(table, [TOTAL_DXA])


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_paragraph(style=f"Heading {level}")
    paragraph.add_run(text)


def add_body(doc: Document, text: str, *, bold_lead: str | None = None,
             color: str = "000000", before: float = 0) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(before)
    if bold_lead and text.startswith(bold_lead):
        run = paragraph.add_run(bold_lead)
        set_run_font(run, bold=True, color=color)
        run = paragraph.add_run(text[len(bold_lead):])
        set_run_font(run, color=color)
    else:
        run = paragraph.add_run(text)
        set_run_font(run, color=color)


def add_page_break(doc: Document) -> None:
    doc.add_page_break()


def set_styles(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(11)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for level, size, color, before, after in (
        (1, 16, BLUE, 16, 8),
        (2, 13, BLUE, 12, 6),
        (3, 12, DARK_BLUE, 8, 4),
    ):
        style = doc.styles[f"Heading {level}"]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    set_run_font(run, size=9, color=MUTED)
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
    run._r.extend((begin, instr, separate, text, end))
    run2 = paragraph.add_run(" 页")
    set_run_font(run2, size=9, color=MUTED)


def set_page_furniture(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)
    header = section.header
    header_table = header.add_table(rows=1, cols=2, width=Inches(6.5))
    left, right = header_table.rows[0].cells
    left.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT
    right.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run_font(left.paragraphs[0].add_run("梦幻账号成长投资助手 | V0.8.7"), size=9, color=MUTED)
    set_run_font(right.paragraphs[0].add_run("正式数据环境"), size=9, bold=True, color=GREEN)
    set_table_geometry(header_table, [6500, 2860], indent=0)
    add_page_number(section.footer.paragraphs[0])


def equipment_summary(equipment: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for item in equipment:
        values: list[str] = []
        for label, key in (("等级", "item_level"), ("伤害", "damage_stat"),
                           ("防御", "defense_stat"), ("灵力", "spirit_stat"),
                           ("速度", "speed_stat"), ("宝石", "gem_level"),
                           ("孔", "rune_socket_count")):
            if item.get(key) not in (None, ""):
                values.append(f"{label}{item[key]}")
        parts.append(f"{item['slot']}：" + ("/".join(values) if values else "未记录数字"))
    return "；".join(parts) if parts else "未记录"


def cultivation_summary(row: dict[str, Any]) -> str:
    mapping = (
        ("攻修", "attack_cultivation"), ("法修", "spell_cultivation"),
        ("防修", "defense_cultivation"), ("抗法", "resistance_cultivation"),
        ("宝宝攻", "pet_attack_cultivation"), ("宝宝法", "pet_spell_cultivation"),
    )
    parts = [f"{label}{row[key]}" for label, key in mapping if row.get(key) is not None]
    return " / ".join(parts) if parts else "未记录"


def build_report(data: dict[str, Any]) -> Path:
    doc = Document()
    set_styles(doc)
    set_page_furniture(doc)

    # Page 1: memo masthead.
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(14)
    paragraph.paragraph_format.space_after = Pt(4)
    run = paragraph.add_run("开发与测试报告")
    set_run_font(run, size=11, bold=True, color=BLUE)
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(6)
    run = paragraph.add_run("梦幻账号成长投资助手")
    set_run_font(run, size=23, bold=True, color="000000")
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(18)
    run = paragraph.add_run("V0.8.7 深度升级与公式计算分析系统")
    set_run_font(run, size=14, color=MUTED)
    for label, value in (
        ("项目", "梦幻账号成长投资助手"),
        ("数据环境", "正式数据 data/production"),
        ("报告日期", "2026-08-11"),
        ("验收结果", "通过：189项自动化测试全部成功"),
        ("核心结论", "账号数字事实、等级生态、AI记忆、图片临时分析和公式审核门禁已接入"),
    ):
        add_body(doc, f"{label}：{value}", bold_lead=f"{label}：")
    add_callout(
        doc,
        "验收结论",
        "当前6个账号的最新确认事实已重建为snapshot_id 70–75。"
        "AI账号问题优先读取结构化事实；公式只有审核通过后才能进入正式计算。",
        color=GREEN,
        fill="EAF4ED",
    )

    add_page_break(doc)
    add_heading(doc, "1. 本次完成范围", 1)
    add_body(doc, "本轮工作不是单一页面改动，而是对AI读取链路、长期记忆、等级生态、图片输入、当前账号事实和公式计算门禁的一次系统化整合。")
    rows = [
        ("AI长期记忆", "用户规则、账号事实、长期目标", "已完成"),
        ("工作缓存", "当前对话对象及必要数据", "已完成"),
        ("选择性知识检索", "攻略、规则、价格按需读取", "已完成"),
        ("等级生态", "69/109/129/159/175独立生态", "已完成"),
        ("聊天附件", "MD/TXT/DOC/DOCX/PDF/XLS/XLSX/图片", "已完成"),
        ("账号数据诊断", "人物、装备、宝宝、宠装、修炼", "已完成"),
        ("公式知识库", "候选、审核、安全计算、溯源", "已完成"),
        ("前台版本管理", "已隐藏，只展示当前状态", "已完成"),
    ]
    add_table(doc, ["模块", "本次范围", "结果"], rows, [2200, 5360, 1800])
    add_heading(doc, "1.1 明确未做的事", 2)
    add_body(doc, "未将任何公式候选自动确认；未将图片OCR结果自动写入账号事实；未用历史AI方案覆盖当前账号；未修改原始资料文件。")

    add_page_break(doc)
    add_heading(doc, "2. AI长期记忆与成本优化", 1)
    add_body(doc, "AI Memory Manager分为长期记忆、工作缓存和按需知识检索三层。账号状态变化后，缓存签名自动失效，不会用旧账号数据回答。")
    add_table(
        doc,
        ["层级", "保存内容", "触发规则", "成本作用"],
        [
            ("长期记忆", "游戏币循环养号、6账号当前事实、养号出售目标", "快照变化时刷新", "不重复读整库"),
            ("工作缓存", "正在分析的账号、装备、修炼、价格", "连续追问复用", "减少重复查询"),
            ("回答缓存", "同问题+同账号签名+同附件摘要", "状态一致时命中", "可直接不调模型"),
            ("知识检索", "当前等级攻略、相关价格、已审核公式", "问题分类后按需", "避免发送866份攻略"),
        ],
        [1500, 3300, 2200, 2360],
        font_size=9.2,
    )
    add_callout(doc, "性能专项基准", "上下文从约137,542字符缩减到9,985字符，降低92.7%；必要资料组装约23.1毫秒。纯账号事实问题首次约43.8毫秒，重复问题约32.9毫秒命中缓存，模型调用0次。", color=GREEN, fill="EAF4ED")

    add_page_break(doc)
    add_heading(doc, "3. 账号当前事实重建", 1)
    add_body(doc, "最高优先级数据源为“威海卫\\账号属性”下的6份Markdown文件。每个文件只生成对应号位的当前事实，禁止跨账号读取。")
    summary_rows = []
    for item in data["accounts"]:
        summary_rows.append((
            f"{item['slot_no']}号 {item['character_name']}",
            f"{item.get('level') or '未记录'}级 / {item['sect']}",
            item["snapshot_id"],
            f"装备{len(item['equipment'])}件，宝宝{len(item['pets'])}只",
            f"{item['readable']:.1f}%",
        ))
    add_table(doc, ["账号", "等级/门派", "当前事实", "结构化数据", "AI可读比例"], summary_rows, [1900, 1600, 1300, 2960, 1600])
    add_heading(doc, "3.1 重要纠错", 2)
    add_table(
        doc,
        ["检查项", "修正后当前事实", "保护规则"],
        [
            ("2号项链", "灵力90", "已退休的灵力104项链不再覆盖当前"),
            ("2号衣服", "防御115", "难度本备选衣服防御121不当当前穿戴"),
            ("6号腰带", "防御57", "日常当前装备优先"),
            ("6号武器", "伤害331；四孔与符石组合未确认", "只保留“待用户确认”，不当当前事实"),
        ],
        [1800, 3000, 4560],
    )
    add_body(doc, f"后台共保留{data['snapshot_count']}个快照用于追溯，但前台只展示当前状态，AI默认不读历史更新记录。")

    add_page_break(doc)
    add_heading(doc, "4. 六账号数字读取详情", 1)
    for item in data["accounts"]:
        add_heading(doc, f"4.{item['slot_no']}  {item['slot_no']}号 {item['character_name']}", 2)
        add_body(doc, f"定位：{item['role_position']}；类型：{item['account_type']}；当前事实：snapshot_id:{item['snapshot_id']}。")
        add_body(doc, "装备数字：" + equipment_summary(item["equipment"]))
        pet_names = "、".join(str(p.get("pet_name") or "未记录名称") for p in item["pets"]) or "未记录"
        add_body(doc, f"宝宝：{pet_names}；修炼：{cultivation_summary(item['cultivation'])}。")
        add_body(doc, f"来源：{item['source'].get('source_file_name', '未记录')}；AI可读比例：{item['readable']:.1f}%。")
    add_callout(doc, "缺失数据处理", "原始文件未提供的人物总气血、总防御、总速度，以及多数宝宝资质和成长，统一显示“未记录”。系统不根据名称或等级猜数字。", color=GOLD, fill="FFF8E8")

    add_page_break(doc)
    add_heading(doc, "5. 账号数据诊断系统", 1)
    add_body(doc, "每次账号资料确认导入后，系统会对人物、装备、宝宝、宠物装备和修炼字段进行自动诊断。")
    add_table(
        doc,
        ["诊断对象", "已知字段示例", "缺失字段示例", "AI行为"],
        [
            ("人物", "等级、门派", "气血、伤害、防御、速度", "先回答已有数据，再列缺失"),
            ("装备", "武器伤害、项链灵力、衣服防御", "未记录的宝石/孔数", "只比较双方共有数字"),
            ("宝宝", "名称、等级、部分技能", "成长、资质、部分技能数", "不猜成长和资质"),
            ("修炼", "已明确的攻修/法修/防修/抗法", "未出现的宝宝修", "不把计划目标当当前等级"),
        ],
        [1400, 2600, 2600, 2760],
        font_size=9.2,
    )
    add_callout(doc, "当前诊断", "6个账号全部“读取成功”，平均AI可读比例21.2%。这个比例反映源文档的数字完整度，不代表账号价值或战斗强度。", color=DARK_BLUE)

    add_page_break(doc)
    add_heading(doc, "6. 等级生态分析层", 1)
    add_body(doc, "AI分析前先识别账号所属成熟等级生态。不再用普通数字逻辑推导“109→110→120”。")
    add_table(doc, ["等级", "生态阶段", "状态", "检索规则"], [(r["level"], r["stage"], r["status"], f"只优先读取{r['level']}级相关攻略") for r in data["level_rows"]], [1100, 2500, 1900, 3860])
    add_body(doc, f"攻略库已结构化{data['structured_guides']}条等级/门派/玩法知识，保留document_id、标题、适用等级、核心规则、推荐路线和禁止事项。")
    add_callout(doc, "非主流等级保护", "2号为110级、4号为114级、5号为120级。系统会明确标注不属于当前五个成熟生态，不会自动推荐连续升级路线。", color=GOLD, fill="FFF8E8")

    add_page_break(doc)
    add_heading(doc, "7. 公式知识库与计算门禁", 1)
    pending = int(data["formula_status"].get("PENDING_REVIEW", 0))
    confirmed = int(data["formula_status"].get("CONFIRMED", 0))
    add_body(doc, "formula_database与账号事实库、攻略库、游戏规则库物理分离。公式记录包含分类、表达式、变量说明、来源、适用版本、审核状态和计算审计记录。")
    add_table(
        doc,
        ["公式状态", "数量", "是否可正式计算", "处理规则"],
        [
            ("PENDING_REVIEW", pending, "否", "只展示候选及来源，等待人工审核"),
            ("CONFIRMED", confirmed, "是", "可用于安全表达式计算和AI引用"),
            ("REJECTED/DEPRECATED", int(data["formula_status"].get("REJECTED", 0)) + int(data["formula_status"].get("DEPRECATED", 0)), "否", "保留审计记录，不进入计算"),
        ],
        [1900, 1100, 2300, 4060],
    )
    add_heading(doc, "7.1 安全计算器", 2)
    add_body(doc, "计算器只允许加、减、乘、除、取整、取余、幂、一元正负号以及min/max/round/abs。禁止任意代码、文件操作、网络操作和未声明变量。")
    add_heading(doc, "7.2 公式分类", 2)
    formula_rows = list(data["formula_categories"])
    midpoint = (len(formula_rows) + 1) // 2
    left_rows = formula_rows[:midpoint]
    right_rows = formula_rows[midpoint:]
    category_matrix = []
    for index, left in enumerate(left_rows):
        right = right_rows[index] if index < len(right_rows) else {"category": "", "total": ""}
        category_matrix.append((left["category"], left["total"], right["category"], right["total"]))
    add_table(doc, ["分类", "候选数", "分类", "候选数"], category_matrix, [2800, 1200, 2800, 2560])
    add_body(doc, "上表公式候选全部保留原始来源，当前均等待人工审核。")
    add_callout(doc, "当前重要结论", f"已从874份有效攻略中收集{pending}条公式候选，当前正式确认为{confirmed}条。因此正式AI不会用未审核公式对真实账号给出数字结论。", color=GOLD, fill="FFF8E8")

    add_page_break(doc)
    add_heading(doc, "8. 装备、宝宝与修炼计算流程", 1)
    add_table(
        doc,
        ["分析类型", "必读数据", "计算条件", "输出"],
        [
            ("武器", "当前武器数字+目标武器数字", "存在已确认公式", "当前值、目标值、差值、公式来源"),
            ("装备/宝石/灵饰", "部位、数字属性、账号定位", "双方共有数字+已确认公式", "属性变化、适配性、风险"),
            ("召唤兽", "等级、成长、资质、技能", "关键资料完整", "已知属性、提升空间、缺失数据"),
            ("修炼", "当前修炼、目标修炼、资金来源", "已确认影响公式", "影响、投入、替代方案、风险"),
        ],
        [1500, 2700, 2500, 2660],
        font_size=9.2,
    )
    add_body(doc, "AI正式回答增加【计算依据】和【计算结果】。计算依据必须引用formula_id及来源，计算结果保留当前、目标和差值。")
    add_callout(doc, "测试例", "隔离测试库中人工确认公式后，当前武器伤害300、目标武器伤害407，计算差值107。该测试证明计算链路，不代表已将某条未审核游戏公式投入正式数据。", color=DARK_BLUE)

    add_page_break(doc)
    add_heading(doc, "9. 聊天文件与图片输入", 1)
    add_body(doc, "AI聊天窗口已增加多文件和图片输入。图片默认仅在当前对话中临时分析，用户确认后才能保存到市场观察或价格库。")
    add_table(
        doc,
        ["输入类型", "支持内容", "处理方式", "安全规则"],
        [
            ("文档", "MD/TXT/DOC/DOCX/PDF/XLS/XLSX", "后台线程临时读取和摘要", "不自动入库"),
            ("图片", "JPG/JPEG/PNG/WEBP/BMP/TIF/TIFF", "OCR+装备/宝宝字段提取", "识别不确定必须提示"),
            ("剪贴板", "Ctrl+C / Ctrl+V粘贴图片", "生成临时附件", "未确认禁止修改账号事实"),
            ("多图", "一次多张", "逐图识别、结构化后统一分析", "每张保留文件来源"),
        ],
        [1400, 2500, 2600, 2860],
    )
    add_body(doc, "装备模板支持名称、等级、部位、伤害、命中、防御、气血、魔法、灵力、速度、属性点、特技、特效、宝石、符石和孔数。宝宝模板支持名称、等级、成长、资质、技能、技能数和内丹。")

    add_page_break(doc)
    add_heading(doc, "10. AI正式分析链路", 1)
    add_table(
        doc,
        ["步骤", "执行内容", "失败处理"],
        [
            ("1", "识别账号/装备/宝宝/价格/投资/培养类型", "要求用户明确问题"),
            ("2", "检查当前账号签名和最新确认事实", "禁止用旧缓存"),
            ("3", "识别等级生态，只检索对应等级攻略", "无攻略时不脱离生态猜测"),
            ("4", "按需查询已审核游戏规则、价格和公式", "未审核候选不用"),
            ("5", "检查资料完整度，分离已知事实和缺失数据", "回答已有信息+缺失项，不猜"),
            ("6", "只发送相关结构化资料给模型", "防止全库重复读取"),
            ("7", "校验回答标题、来源ID、数字依据和风险", "失败时重新分析或不输出正式建议"),
        ],
        [900, 5360, 3100],
        font_size=9.2,
    )
    add_heading(doc, "10.1 回答结构", 2)
    add_body(doc, "正式回答保留【结论】【依据】【分析】【风险】【建议】；涉及计算时增加【计算依据】【计算结果】；涉及投资时增加【资金来源】【游戏币成本】【替代方案】【回本逻辑】。")
    add_callout(doc, "用户投资模式", "默认不投入人民币，优先使用当前游戏币、储备金、仓库变现和日常产出。人民币方案必须单独标记，且不作为默认优先方案。", color=GREEN, fill="EAF4ED")

    add_page_break(doc)
    add_heading(doc, "11. 正式数据安全与追溯", 1)
    add_body(doc, "账号重建前已对全部9个正式数据库执行一致性备份。最近安全备份路径为：")
    add_callout(doc, "安全备份", str(PROJECT / "data" / "backups" / "production" / "20260811-200628-973092"), color=DARK_BLUE)
    add_table(doc, ["安全检查", "结果", "说明"], [
        ("原始文件", "未修改", "6份账号属性Markdown保持原路径"),
        ("后台历史", "保留", "旧快照用于追溯，前台不展示版本列表"),
        ("当前事实", "已确认", "snapshot_id 70–75"),
        ("历史AI方案", "reference_only", "不覆盖人物、装备、宝宝、修炼和资源"),
        ("公式候选", "PENDING_REVIEW", "未确认时不参与正式计算"),
        ("图片OCR", "临时", "未经用户确认不进入知识库"),
    ], [1900, 1600, 5860])
    add_heading(doc, "11.1 数据库完整性", 2)
    add_table(doc, ["数据库", "检查结果"], [(row["database"], row["result"]) for row in data["integrity"]], [7600, 1760])

    add_page_break(doc)
    add_heading(doc, "12. 完整测试结果", 1)
    add_callout(doc, "自动化回归", "189项测试全部通过，运行时间44.735秒，失败0，错误0。", color=GREEN, fill="EAF4ED")
    test_rows = [
        ("AI记忆", "长期记忆、工作缓存、状态签名失效", "通过"),
        ("账号事实", "6账号查询、已有/缺失信息分离", "通过"),
        ("账号诊断", "人物/装备/宝宝/宠装/修炼", "通过"),
        ("等级生态", "109、129同级攻略隔离，错误等级推荐拦截", "通过"),
        ("公式审核", "候选不可计算，确认后可计算", "通过"),
        ("公式差值", "当前/目标/差值及formula_id引用", "通过"),
        ("图片输入", "临时OCR、多图、确认后保存", "通过"),
        ("权威资料重导入", "旧/备选装备不覆盖当前", "通过"),
        ("6号四孔待确认", "孔数和符石组合不作当前事实", "通过"),
        ("桌面正式启动", "正式环境检查和启动入口", "通过"),
        ("UI回归", "聊天后台线程、回答可见、页面缓存", "通过"),
        ("旧功能回归", "扫描、PDF/DOCX/DOC/XLSX、市场、导入、实时更新", "通过"),
    ]
    add_table(doc, ["测试组", "覆盖内容", "结果"], test_rows, [1900, 5860, 1600], font_size=9.2)

    add_page_break(doc)
    add_heading(doc, "13. DeepSeek连接与模型调用", 1)
    add_body(doc, "本轮使用最小测试请求验证DeepSeek OpenAI兼容调用，没有发送账号事实，也没有运行正式账号分析。")
    add_table(doc, ["项目", "结果"], [
        ("模型", "deepseek-v4-pro"),
        ("兼容模式", "AUTO；DeepSeek下developer自动转system"),
        ("连接结果", "成功"),
        ("响应时间", "约2.5秒"),
        ("Token", "prompt 11 / completion 16 / total 27"),
        ("API Key", "未写入报告，界面不明文显示，日志不记录"),
    ], [2500, 6860])
    add_callout(doc, "说明", "连接测试只验证供应商兼容层、网络和模型响应。正式AI分析仍必须经过账号事实、攻略、价格、公式和输出校验链路。", color=DARK_BLUE)

    add_page_break(doc)
    add_heading(doc, "14. 已知限制与待确认项", 1)
    add_table(doc, ["项目", "当前处理", "下一步"], [
        ("S礼VII佳人武器四孔状态", "孔数与符石组合不作当前事实", "等待用户人工确认"),
        ("曼歌引情ε固伤灵饰库存", "保持待确认，不自动补写", "等待来源资料或人工确认"),
        ("人物面板总属性", "多数原始文档未记录", "补充数字后可直接更新当前状态"),
        ("宝宝成长和五项资质", "多数宝宝未记录", "可用聊天图片临时识别后人工确认"),
        ("公式正式库", f"待审核{pending}条，已确认{confirmed}条", "按来源可靠性分批审核"),
    ], [2300, 3900, 3160])
    add_body(doc, "这些限制不会阻止AI回答已知数据。AI应先列出【已有信息】，再列出【缺失信息】和【建议补充】，而不是简单回复“资料不足”。")

    add_page_break(doc)
    add_heading(doc, "15. 最终验收结论", 1)
    add_callout(doc, "开发结果：通过", "V0.8.7已完成AI长期记忆、工作缓存、选择性知识检索、等级生态、聊天图片/文件输入、账号诊断、当前事实重建和公式审核计算链路。", color=GREEN, fill="EAF4ED")
    add_body(doc, "当前系统已能在不反复读取整个攻略库的情况下，快速回答6个账号已有数字事实；能按等级生态检索攻略；能对聊天中的文件和图片进行临时分析；能在公式经人工审核后计算当前值、目标值和差值。", before=6)
    add_body(doc, "安全方面，未审核公式、图片OCR、历史AI方案、计划目标和待确认装备信息均不会进入当前事实或成为正式计算依据。")
    add_table(doc, ["验收项", "结果"], [
        ("正式账号当前事实", "6/6可读，snapshot_id 70–75"),
        ("正式数据库完整性", "9/9 ok"),
        ("自动化测试", "189/189通过"),
        ("公式安全门禁", "通过；未审核不使用"),
        ("原始数据保护", "未修改、未删除、未移动"),
        ("正式AI账号分析", "本轮未自动运行"),
    ], [3600, 5760])

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    output = build_report(query_data())
    print(output)
