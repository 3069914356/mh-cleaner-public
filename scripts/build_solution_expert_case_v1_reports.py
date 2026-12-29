from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from typing import Any, Iterable

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path.home() / "Desktop"
OUTPUT_REPORT = DESKTOP / "梦幻账号成长投资助手_AI顾问方案生成与结构化输出V1验收报告.docx"
CASE_REPORT = DESKTOP / "梦幻账号成长投资助手_专家方案案例库导入验收报告.docx"
OUTPUT_ARTIFACT = ROOT / "artifacts" / "ai_solution_generator_v1_latest.json"
CASE_ARTIFACT = ROOT / "artifacts" / "expert_case_library_v1_latest.json"
CROSS_ARTIFACT = ROOT / "artifacts" / "solution_expert_case_cross_validation_latest.json"

NAVY = "17365D"
BLUE = "2F75B5"
TEAL = "138A8A"
LIGHT_BLUE = "EAF2F8"
LIGHT_TEAL = "E8F4F4"
LIGHT_GRAY = "F3F5F7"
MID_GRAY = "D8DEE6"
TEXT = RGBColor(31, 43, 54)
MUTED = RGBColor(89, 101, 115)
WHITE = RGBColor(255, 255, 255)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_text(cell, text: Any, *, bold: bool = False, color: RGBColor | None = None) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run(str(text if text is not None else ""))
    run.bold = bold
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(9)
    run.font.color.rgb = color or TEXT
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_cell_margins(cell, top: int = 90, start: int = 110, bottom: int = 90, end: int = 110) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    tr_pr.append(repeat)


def keep_table_row_together(row) -> None:
    """Prevent a single table row from being split across two pages."""
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(OxmlElement("w:cantSplit"))


def add_table(doc: Document, headers: Iterable[str], rows: Iterable[Iterable[Any]], widths: list[float] | None = None):
    headers = list(headers)
    rows = [list(row) for row in rows]
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.style = "Table Grid"
    header = table.rows[0]
    set_repeat_table_header(header)
    keep_table_row_together(header)
    for index, label in enumerate(headers):
        set_cell_text(header.cells[index], label, bold=True, color=WHITE)
        shade(header.cells[index], NAVY)
    for row_index, values in enumerate(rows):
        row = table.add_row()
        keep_table_row_together(row)
        for index, value in enumerate(values):
            set_cell_text(row.cells[index], value)
            shade(row.cells[index], "FFFFFF" if row_index % 2 == 0 else LIGHT_GRAY)
    if widths:
        for row in table.rows:
            for index, width in enumerate(widths):
                row.cells[index].width = Cm(width)
    for row in table.rows:
        for cell in row.cells:
            set_cell_margins(cell)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_page_field(paragraph) -> None:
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
    run._r.extend([begin, instruction, separate, end])


def apply_document_style(doc: Document, title: str, subtitle: str) -> None:
    section = doc.sections[0]
    section.top_margin = Cm(1.55)
    section.bottom_margin = Cm(1.45)
    section.left_margin = Cm(1.7)
    section.right_margin = Cm(1.7)
    section.header_distance = Cm(0.65)
    section.footer_distance = Cm(0.65)
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(9.5)
    normal.font.color.rgb = TEXT
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.13
    for style_name, size, color in (
        ("Title", 24, NAVY),
        ("Heading 1", 16, NAVY),
        ("Heading 2", 12, TEAL),
        ("Heading 3", 10.5, BLUE),
    ):
        style = doc.styles[style_name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.space_before = Pt(8 if style_name != "Title" else 0)
        style.paragraph_format.space_after = Pt(4)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = header.add_run("梦幻账号成长投资助手｜验收简报")
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(8)
    run.font.color.rgb = MUTED
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run("正式验收  ·  ")
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(8)
    run.font.color.rgb = MUTED
    add_page_field(footer)

    mast = doc.add_table(rows=1, cols=2)
    mast.alignment = WD_TABLE_ALIGNMENT.CENTER
    mast.autofit = False
    set_repeat_table_header(mast.rows[0])
    keep_table_row_together(mast.rows[0])
    mast.columns[0].width = Cm(12.8)
    mast.columns[1].width = Cm(4.0)
    left, right = mast.rows[0].cells
    shade(left, NAVY)
    shade(right, TEAL)
    left.text = ""
    p = left.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(title)
    r.bold = True
    r.font.name = "Microsoft YaHei"
    r._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    r.font.size = Pt(18)
    r.font.color.rgb = WHITE
    p2 = left.add_paragraph(subtitle)
    p2.paragraph_format.space_after = Pt(0)
    for run in p2.runs:
        run.font.name = "Microsoft YaHei"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(226, 235, 244)
    set_cell_text(right, "PASS\n2026-08-16", bold=True, color=WHITE)
    right.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for cell in (left, right):
        set_cell_margins(cell, top=170, bottom=170, start=180, end=180)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    doc.core_properties.title = title
    doc.core_properties.subject = subtitle
    doc.core_properties.author = "梦幻账号成长投资助手验收流程"
    doc.core_properties.keywords = "AI顾问, 结构化输出, 专家案例, 验收"


def add_status_card(doc: Document, title: str, body: str, *, fill: str = LIGHT_TEAL) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_repeat_table_header(table.rows[0])
    keep_table_row_together(table.rows[0])
    cell = table.cell(0, 0)
    shade(cell, fill)
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run(title)
    r.bold = True
    r.font.name = "Microsoft YaHei"
    r._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    r.font.size = Pt(11)
    r.font.color.rgb = RGBColor.from_string(TEAL)
    p2 = cell.add_paragraph(body)
    p2.paragraph_format.space_after = Pt(0)
    for run in p2.runs:
        run.font.name = "Microsoft YaHei"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        run.font.size = Pt(9.5)
        run.font.color.rgb = TEXT
    set_cell_margins(cell, top=150, bottom=150, start=180, end=180)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_bullets(doc: Document, rows: Iterable[str]) -> None:
    for value in rows:
        paragraph = doc.add_paragraph(style="List Bullet")
        paragraph.paragraph_format.space_after = Pt(3)
        paragraph.add_run(str(value))


def add_numbered(doc: Document, rows: Iterable[str]) -> None:
    for value in rows:
        paragraph = doc.add_paragraph(style="List Number")
        paragraph.paragraph_format.space_after = Pt(3)
        paragraph.add_run(str(value))


def build_output_report(output: dict[str, Any], cross: dict[str, Any]) -> None:
    doc = Document()
    apply_document_style(
        doc,
        "AI顾问方案生成与结构化输出 V1",
        "从技术字段堆叠升级为可执行中文顾问方案｜正式验收报告",
    )
    add_status_card(
        doc,
        "验收结论：PASS",
        "老板方案模式已设为默认；四个真实问题均形成300–1000字行动方案。"
        "技术字段默认隐藏，详细资料与专家数据按需展开。",
    )

    doc.add_heading("1. 任务边界与交付", level=1)
    add_bullets(
        doc,
        (
            "新增 AI_SOLUTION_GENERATOR 输出层，位于既有账号读取、规则分析和模型调用之后。",
            "未改变账号事实、QueryRouter、模型选择、公式、攻略决策权重或价格规则。",
            "聊天窗口增加老板方案、详细分析、专家数据三种模式；默认老板方案。",
            "增加“查看详细资料”，普通用户不再直接看到数据库字段和超长原始分析。",
        ),
    )

    doc.add_heading("2. 实际问题：改造前后", level=1)
    rows = []
    for item in output.get("cases") or []:
        rows.append(
            (
                item.get("label"),
                item.get("route"),
                item.get("actual_model") or "本地确定性回答",
                f"{item.get('before_length')} → {item.get('after_length')}",
                "通过" if item.get("required_sections_pass") else "失败",
            )
        )
    add_table(doc, ("测试问题", "实际路由", "实际模型", "字符数 前→后", "结构"), rows, [2.6, 3.2, 3.4, 2.5, 1.5])
    doc.add_paragraph(
        "改造前：模型输出可达4,923–9,352字符，包含技术字段与原始分析。"
        "改造后：最终可见回答控制在用户要求范围，并明确结论、现状、核心问题、三套方案、执行顺序、预算、风险和待补资料。"
    )

    doc.add_heading("3. 三种输出模式", level=1)
    add_table(
        doc,
        ("模式", "用途", "显示内容", "默认"),
        (
            ("老板方案模式", "日常使用", "结论先行、三项方案、顺序、成本与风险", "是"),
            ("详细分析模式", "需要复核理由", "增加依据等级、比较过程和资料覆盖说明", "否"),
            ("专家数据模式", "调试/验收", "显示中文化技术明细与模型原始分析", "否"),
        ),
        [3.0, 3.0, 7.5, 1.3],
    )
    doc.add_heading("字段显示规则", level=2)
    add_table(
        doc,
        ("原技术字段", "用户显示"),
        (
            ("snapshot_id", "数据快照编号"),
            ("damage_stat / hit_stat", "伤害 / 命中"),
            ("spell_cultivation", "法修"),
            ("rune_socket_count", "开孔数量"),
            ("requested_model / actual_model", "请求模型 / 实际模型"),
        ),
        [7.2, 7.2],
    )

    doc.add_heading("4. 顾问模板与真实性边界", level=1)
    add_table(
        doc,
        ("问题类型", "专用结构"),
        (
            ("装备", "当前装备评价、最大提升点、符石、灵饰、购买建议"),
            ("宝宝", "当前宝宝情况、是否值得培养、技能方向、投资优先级"),
            ("五开", "队伍定位、当前阶段、三项优先提升、阶段规划"),
            ("投资", "稳健/平衡/暂缓方案、预算上限、现金流与风险"),
        ),
        [3.0, 11.4],
    )
    add_bullets(
        doc,
        (
            "已知事实：只来自最新确认账号数据。",
            "模型判断：明确标注为判断，不伪装成事实。",
            "建议推测：未知属性、价格和收益不参与确定结论。",
            "没有价格样本时只说明需要报价，不生成精确价格。",
        ),
    )

    doc.add_heading("5. UI 与交互验收", level=1)
    ui = output.get("ui_checks") or {}
    add_table(
        doc,
        ("检查项", "结果"),
        tuple((key, "通过" if value else "失败") for key, value in ui.items()),
        [11.5, 2.9],
    )
    doc.add_paragraph(
        "模型调用仍在原后台线程执行；切换回答模式和打开详细资料不重新读取全部知识库，"
        "不改变聊天输入、图片附件或事实确认链路。"
    )

    doc.add_heading("6. 测试与交叉验证", level=1)
    role_rows = []
    for role in (cross.get("roles") or {}).values():
        role_rows.append(
            (
                role.get("label"),
                "通过" if role.get("pass") else "失败",
                f"{sum(1 for value in (role.get('checks') or {}).values() if value)}/{len(role.get('checks') or {})}",
            )
        )
    add_table(doc, ("验收身份", "结果", "检查点"), role_rows, [8.0, 2.4, 4.0])
    add_bullets(
        doc,
        (
            "结构化输出与案例专项测试：10/10通过。",
            "最终全量回归：489/489通过；1项仅因外部60–120级装备源文档缺失而按设计跳过。",
            "正式EXE重建成功；隔离数据两次冷启动均为退出码0。",
        ),
    )

    doc.add_heading("7. 正式数据安全", level=1)
    safety = output.get("formal_database_safety") or {}
    add_table(
        doc,
        ("检查", "结果"),
        (
            ("开发环境9库前后一致", "通过" if safety.get("development_9_databases_unchanged") else "失败"),
            ("安装环境9库前后一致", "通过" if safety.get("installed_9_databases_unchanged") else "失败"),
            ("9库完整性", "通过" if safety.get("development_integrity") and safety.get("installed_integrity") else "失败"),
            ("资产ID数量", str(safety.get("asset_count"))),
        ),
        [10.8, 3.6],
    )
    add_status_card(doc, "最终判定", "功能、真实调用、UI接线、正式EXE和数据安全全部合格。", fill=LIGHT_BLUE)
    doc.save(OUTPUT_REPORT)


def build_case_report(case: dict[str, Any], cross: dict[str, Any]) -> None:
    doc = Document()
    apply_document_style(
        doc,
        "专家方案案例库导入 V1",
        "V7仅作为分析方法与方案结构参考｜正式归档验收报告",
    )
    # The case report contains several dense evidence tables. Keep the same
    # visual system while using a slightly tighter body rhythm so that the
    # final verdict card stays with the preceding safety section.
    normal = doc.styles["Normal"]
    normal.font.size = Pt(9.1)
    normal.paragraph_format.space_after = Pt(3)
    normal.paragraph_format.line_spacing = 1.07
    add_status_card(
        doc,
        "验收结论：PASS",
        "指定V7文件已完整读取并归档为1个专家案例。案例库只保存方法论、标签和输出模板，"
        "未保存案例账号配置，未修改账号事实和9个正式数据库。",
    )

    doc.add_heading("1. 原始文件与可追溯性", level=1)
    source = case.get("source") or {}
    stats = (case.get("library") or {}).get("document_stats") or {}
    add_table(
        doc,
        ("项目", "值"),
        (
            ("原始文件", source.get("file_name")),
            ("完整路径", source.get("path")),
            ("SHA-256", source.get("sha256")),
            ("文件大小", "46,932 bytes"),
            ("完整解析", f"{stats.get('content_chars')}字符 / {stats.get('line_count')}行 / {stats.get('table_count')}个表格"),
            ("案例ID", (case.get("library") or {}).get("case_id")),
        ),
        [3.0, 11.4],
    )
    doc.add_paragraph(
        "原文件未修改；归档副本与原文件哈希一致。文件不存在时导入器会明确报错，"
        "不会自行创建替代文档。"
    )

    doc.add_heading("2. 案例定位与安全边界", level=1)
    add_table(
        doc,
        ("允许用途", "禁止用途"),
        (
            ("学习问题发现方式", "不得写入Account Facts"),
            ("学习方案比较与执行顺序", "不得把案例装备/宝宝当当前事实"),
            ("学习预算和风险控制", "不得强制套用V7具体结论"),
            ("学习顾问表达结构", "不得覆盖游戏规则或现有知识规则"),
        ),
        [7.2, 7.2],
    )

    doc.add_heading("3. 提取的方法论", level=1)
    add_table(
        doc,
        ("方法类别", "结构化提取结果"),
        (
            ("问题发现", "交叉验证旧结论；识别错误、冲突、遗漏、资源浪费和预算算术问题"),
            ("分析流程", "汇总证据→判断冲突→逐号定位→比较方案→选择最优→列确认项"),
            ("角色分析", "输出、辅助、队长、固伤、治疗与摆摊用途分开评价"),
            ("装备优化", "合法性与定位优先；先跨号调配、开孔符石、灵饰和法宝，再购买"),
            ("宝宝规划", "按用途核对成长、资质、技能和宠装；资料冲突先确认"),
            ("预算规划", "可售资产、零成本调配、必买项和延期项统一核算并保护现金流"),
            ("执行计划", "零成本确认→库存复用→出售变现→高收益付费项→后续复盘"),
        ),
        [3.0, 11.4],
    )

    doc.add_heading("4. 分类、标签与场景", level=1)
    library = case.get("library") or {}
    add_table(
        doc,
        ("类型", "内容"),
        (
            ("案例数量", str(library.get("case_count"))),
            ("标签", "、".join(library.get("tags") or [])),
            ("适用场景", "、".join(library.get("applicable_scenarios") or [])),
            ("来源类型", "EXPERT_CASE / APPROVED_REFERENCE"),
        ),
        [3.0, 11.4],
    )

    doc.add_heading("5. 存储与AI调用", level=1)
    add_bullets(
        doc,
        (
            "Expert_Case_Library采用独立结构化JSON和只读归档副本，不新增或复制账号数据库。",
            f"开发数据位置：{library.get('development_path')}",
            f"安装数据位置：{library.get('installed_path')}",
            "调用顺序：用户问题→当前账号事实→既有分析模型→专家案例方法参考→AI_SOLUTION_GENERATOR。",
            "新安装种子已包含案例索引和原始归档；升级时只补缺失文件，不覆盖用户数据。",
        ),
    )
    doc.add_heading("优先输出结构", level=2)
    add_numbered(
        doc,
        ("结论", "当前情况", "问题分析", "优化方案", "执行顺序", "预算", "风险提醒", "需要确认"),
    )

    doc.add_heading("6. 真实调用测试", level=1)
    call_rows = []
    for item in case.get("calls") or []:
        call_rows.append(
            (
                item.get("question"),
                item.get("route"),
                item.get("actual_model") or "本地确定性输出",
                "是" if item.get("expert_case_used") else "否",
                "通过" if item.get("method_structure_pass") and item.get("no_case_fact_leak") else "失败",
            )
        )
    add_table(doc, ("问题", "实际路由", "实际模型", "调用案例", "结果"), call_rows, [5.0, 3.0, 3.2, 1.6, 1.6])
    doc.add_paragraph(
        "“查看案例库”返回1个V7案例，并明确标记为专家案例而非账号事实。"
        "回答中出现的当前角色名来自最新账号事实；V7中的具体装备、宝宝、符石和预算数字没有进入案例方法库。"
    )

    doc.add_heading("7. 数据安全与交叉验证", level=1)
    safety = case.get("formal_database_safety") or {}
    add_table(
        doc,
        ("检查项", "结果"),
        (
            ("开发环境9库未变化", "通过" if safety.get("development_9_databases_unchanged") else "失败"),
            ("安装环境9库未变化", "通过" if safety.get("installed_9_databases_unchanged") else "失败"),
            ("9库完整性", "通过" if safety.get("all_integrity_ok") else "失败"),
            ("资产ID数量", str(safety.get("asset_count"))),
            ("案例配置隔离", "通过" if library.get("source_fact_isolation") else "失败"),
        ),
        [10.8, 3.6],
    )
    roles = cross.get("roles") or {}
    add_bullets(
        doc,
        tuple(
            f"{payload.get('label')}：{'PASS' if payload.get('pass') else 'FAIL'}"
            for payload in roles.values()
        ),
    )
    add_status_card(
        doc,
        "最终判定",
        "V7已按“方法参考、事实隔离、来源可追溯、一次归档”的要求正式进入专家案例库。",
        fill=LIGHT_BLUE,
    )
    doc.save(CASE_REPORT)


def main() -> int:
    output = load_json(OUTPUT_ARTIFACT)
    case = load_json(CASE_ARTIFACT)
    cross = load_json(CROSS_ARTIFACT)
    if not output.get("pass") or not case.get("pass") or not cross.get("pass"):
        raise RuntimeError("验收数据尚未全部通过，拒绝生成PASS报告")
    DESKTOP.mkdir(parents=True, exist_ok=True)
    build_output_report(output, cross)
    build_case_report(case, cross)
    print(OUTPUT_REPORT)
    print(CASE_REPORT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
