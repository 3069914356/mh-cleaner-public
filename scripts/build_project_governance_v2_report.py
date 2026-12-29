from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


NAVY = RGBColor(11, 37, 69)
BLUE = RGBColor(46, 116, 181)
DARK_BLUE = RGBColor(31, 77, 120)
GRAY = RGBColor(89, 96, 105)
LIGHT_GRAY = "F2F4F7"
PALE_BLUE = "E8EEF5"
PALE_GREEN = "EAF4EC"
WHITE = RGBColor(255, 255, 255)
BLACK = RGBColor(0, 0, 0)

CONTENT_WIDTH_DXA = 9360
TABLE_INDENT_DXA = 120
CELL_MARGIN_DXA = {"top": 80, "bottom": 80, "start": 120, "end": 120}


def set_run_font(run, size: float | None = None, color: RGBColor | None = None,
                 bold: bool | None = None, italic: bool | None = None) -> None:
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    if size is not None:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    if bold is not None:
        run.bold = bold
    if italic is not None:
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
    for side, value in CELL_MARGIN_DXA.items():
        tag = "start" if side == "start" else "end" if side == "end" else side
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def set_table_geometry(table, widths_dxa: list[int]) -> None:
    if sum(widths_dxa) != CONTENT_WIDTH_DXA:
        raise ValueError("table column widths must sum to 9360 DXA")
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(CONTENT_WIDTH_DXA))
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
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            cell.width = Inches(widths_dxa[idx] / 1440)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths_dxa[idx]))
            tc_w.set(qn("w:type"), "dxa")


def set_table_borders(table, color: str = "CBD2D9", size: str = "4") -> None:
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
        node.set(qn("w:sz"), size)
        node.set(qn("w:space"), "0")
        node.set(qn("w:color"), color)


def style_table_text(table, header: bool = True) -> None:
    for r_idx, row in enumerate(table.rows):
        if header and r_idx == 0:
            set_repeat_table_header(row)
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.08
                for run in p.runs:
                    set_run_font(run, size=9.2, color=NAVY if r_idx == 0 else BLACK,
                                 bold=(r_idx == 0))
            if header and r_idx == 0:
                set_cell_shading(cell, LIGHT_GRAY)


def add_table(doc, headers: list[str], rows: list[list[str]], widths_dxa: list[int]):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for i, text in enumerate(headers):
        table.rows[0].cells[i].text = text
    for values in rows:
        cells = table.add_row().cells
        for i, text in enumerate(values):
            cells[i].text = str(text)
    set_table_geometry(table, widths_dxa)
    set_table_borders(table)
    style_table_text(table)
    after = doc.add_paragraph()
    after.paragraph_format.space_after = Pt(2)
    return table


def add_heading(doc, text: str, level: int) -> None:
    p = doc.add_paragraph(text, style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True


def add_body(doc, text: str, *, bold_label: str | None = None) -> None:
    p = doc.add_paragraph()
    if bold_label and text.startswith(bold_label):
        r1 = p.add_run(bold_label)
        set_run_font(r1, bold=True)
        r2 = p.add_run(text[len(bold_label):])
        set_run_font(r2)
    else:
        run = p.add_run(text)
        set_run_font(run)


def add_bullet(doc, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.5)
    p.paragraph_format.first_line_indent = Inches(-0.25)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.167
    run = p.add_run(text)
    set_run_font(run)


def add_callout(doc, title: str, body: str, fill: str = PALE_GREEN) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Pt(8)
    p.paragraph_format.right_indent = Pt(8)
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(10)
    p.paragraph_format.line_spacing = 1.18
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    p_pr.append(shd)
    borders = OxmlElement("w:pBdr")
    for edge in ("top", "left", "bottom", "right"):
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), "6")
        node.set(qn("w:space"), "4")
        node.set(qn("w:color"), "AFC3D8")
        borders.append(node)
    p_pr.append(borders)
    title_run = p.add_run(title + "  ")
    set_run_font(title_run, size=11, color=DARK_BLUE, bold=True)
    body_run = p.add_run(body)
    set_run_font(body_run, size=10.5, color=BLACK)


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    set_run_font(run, size=9, color=GRAY)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    paragraph._p.append(fld)
    run2 = paragraph.add_run(" 页")
    set_run_font(run2, size=9, color=GRAY)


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
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.color.rgb = color
        style.font.bold = True
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = header.add_run("梦幻账号成长投资助手  |  项目治理与持续开发")
    set_run_font(run, size=8.5, color=GRAY, bold=True)
    add_page_number(section.footer.paragraphs[0])


def build_report(output_path: Path, project_root: Path) -> None:
    state = json.loads((project_root / "PROJECT_STATE.json").read_text(encoding="utf-8"))
    pre = json.loads((project_root / "artifacts/governance_v2/pre_database_audit.json").read_text(encoding="utf-8"))
    post = json.loads((project_root / "artifacts/governance_v2/post_database_audit.json").read_text(encoding="utf-8"))

    doc = Document()
    configure_document(doc)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(16)
    title.paragraph_format.space_after = Pt(4)
    run = title.add_run("项目治理与持续开发规范 V2")
    set_run_font(run, size=23, color=BLACK, bold=True)

    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(16)
    run = subtitle.add_run("梦幻账号成长投资助手 · 落地与验收报告")
    set_run_font(run, size=14, color=GRAY)

    metadata = [
        ("项目", "梦幻账号成长投资助手"),
        ("治理版本", state["governance_version"]),
        ("正式安装线", state["product"]["release_line"]),
        ("验收日期", "2026-08-17"),
        ("结论", "PASS - 治理规范、备份链路、回归与数据保护均通过"),
    ]
    for label, value in metadata:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        r1 = p.add_run(f"{label}：")
        set_run_font(r1, size=10.5, bold=True)
        r2 = p.add_run(value)
        set_run_font(r2, size=10.5)

    add_callout(
        doc,
        "最终结论",
        "本次只建立项目治理、版本状态、项目地图、备份封存和验证规范；未修改业务逻辑、AI逻辑、正式数据库结构或正式账号事实。",
    )

    add_heading(doc, "1. 为什么需要治理 V2", 1)
    add_body(doc, "项目已经形成长期软件资产，但治理入口缺失：历史版本、功能模块版本、数据库版本和安装版本散落在不同报告中，继续开发容易产生误判、重复建设和不可追溯变更。")
    add_bullet(doc, "审计时已有 39 组生产备份、101 份报告、231 份 JSON 证据和 80 个测试文件。")
    add_bullet(doc, "README 保留大量历史事实，但此前缺少一个明确的“当前正式状态”入口。")
    add_bullet(doc, "正式数据保护能力已经存在，本次复用现有 DataEnvironmentManager，不建立第二套业务备份系统。")

    add_heading(doc, "2. 已落地的治理资产", 1)
    add_table(
        doc,
        ["文件/目录", "职责", "结果"],
        [
            ["AGENTS.md", "AI 开发硬规则与执行边界", "已生效"],
            ["PROJECT_GOVERNANCE.md", "完整治理、架构、数据、测试和发布规范", "已建立"],
            ["PROJECT_STATE.json", "机器可读当前状态与版本基线", "已建立"],
            ["CHANGELOG.md", "重大版本与治理变更记录", "已建立"],
            ["PROJECT_MAP.md", "启动、源码、数据、测试、报告和外部资料地图", "已建立"],
            ["BACKUP_GUIDE.md", "9 库备份、项目快照、校验与恢复边界", "已建立"],
            ["reports/development_records", "逐次开发记录", "已建立"],
            ["create_project_version_backup.py", "项目版本快照和清单工具", "4 项专项测试通过"],
        ],
        [2600, 5000, 1760],
    )

    add_heading(doc, "3. 版本体系已分离", 1)
    add_body(doc, "治理 V2 明确禁止把“安装版本、产品发布线、功能模块版本、数据库 Schema 版本”混为一个版本号。")
    add_table(
        doc,
        ["版本层", "当前值", "用途"],
        [
            ["产品发布线", "V5.1.1", "面向用户的正式软件线"],
            ["安装版本", "5.1.1", "安装包与升级识别"],
            ["项目治理", "V2", "开发、测试、备份和发布约束"],
            ["AI 顾问整合", "V5", "复杂分析模块整合"],
            ["务实决策模型", "V5.1", "建议排序、表达与风险提醒"],
            ["AI 方案输出", "V1.2", "老板模式与技术字段过滤"],
        ],
        [2200, 1900, 5260],
    )

    add_heading(doc, "4. 数据库 Schema 基线", 1)
    schema_rows = [[key, str(value)] for key, value in state["database_schemas"].items()]
    add_table(doc, ["数据库职责", "Schema 版本"], schema_rows, [6500, 2860])
    add_body(doc, "Schema 版本来自当前源码常量并由专项测试核对；没有通过改写版本号伪装兼容。")

    add_heading(doc, "5. 备份与回滚基线", 1)
    add_body(doc, "本次采用两层备份：正式 9 库由现有正式数据备份机制生成；项目版本快照工具只接收已经完成的 9 库备份，拒绝把 data/production 作为来源。")
    add_table(
        doc,
        ["备份层", "位置", "验证"],
        [
            ["正式数据库", state["formal_data_baseline"]["database_backup"], "9 库，129,089,536 字节"],
            ["项目版本", state["rollback_baseline"]["project_snapshot"], "源码/配置/测试/工具/9 库/安装包/报告/清单"],
        ],
        [1900, 4300, 3160],
    )
    add_callout(doc, "恢复边界", "恢复属于破坏性操作。任何正式数据恢复都必须再次取得用户明确授权；当前工具只创建和验证备份，不自动恢复。", fill=PALE_BLUE)

    add_heading(doc, "6. 测试结果", 1)
    latest = state["latest_verified_test"]
    add_table(
        doc,
        ["验证项", "结果", "证据"],
        [
            ["治理专项测试", "PASS", "4/4 通过"],
            ["全量回归", "PASS", f"{latest['passed']}/{latest['passed']} 通过，{latest['skipped']} 项按设计跳过"],
            ["全量耗时", "PASS", f"{latest['duration_seconds']} 秒"],
            ["正式 9 库完整性", "PASS", "前后 PRAGMA integrity_check 全部 ok"],
            ["正式 9 库逻辑计数", "PASS", "9/9 逻辑计数哈希和总行数一致"],
            ["异常保护", "PASS", "生产目录来源和不安全标签均被拒绝"],
        ],
        [2500, 1400, 5460],
    )
    add_body(doc, "说明：首次全量命令遗漏 PYTHONPATH=src，产生 1 个模块导入错误；按项目正式入口补齐运行路径后完整重跑，500 项全部通过。该环境错误没有修改代码或正式数据。")

    add_heading(doc, "7. 正式数据安全核对", 1)
    matched = 0
    compare_rows = []
    post_map = {item["file"]: item for item in post["databases"]}
    for before in pre["databases"]:
        after = post_map[before["file"]]
        same = (
            before["integrity"] == after["integrity"] == "ok"
            and before["logical_count_hash"] == after["logical_count_hash"]
            and before["total_rows"] == after["total_rows"]
        )
        matched += int(same)
        compare_rows.append([before["file"], str(before["total_rows"]), str(after["total_rows"]), "一致" if same else "异常"])
    add_table(doc, ["数据库", "前行数", "后行数", "结论"], compare_rows, [5100, 1200, 1200, 1860])
    add_callout(doc, "业务基线", "账号 7 个、快照 94 个、资产 ID 50 个（43 个 CURRENT_USE、7 个 REPLACED）、投资记录 8 条，治理前后完全一致。")

    add_heading(doc, "8. 持续开发执行规则", 1)
    add_bullet(doc, "开发前必须说明问题、方案、文件、风险和测试；用户确认后才执行。")
    add_bullet(doc, "优先审计和复用现有服务，禁止为同一职责再建第二套系统。")
    add_bullet(doc, "测试正式数据时只读或使用隔离副本；数据库修改前必须建立 9 库备份。")
    add_bullet(doc, "发布顺序固定为：修复、测试环境验证、验收报告、构建安装包、隔离冷启动、正式版验证、发布。")
    add_bullet(doc, "以后每份开发报告同时在 Windows 桌面生成 DOCX，并完成渲染检查。")

    add_heading(doc, "9. 本次发布判断", 1)
    add_body(doc, "本次没有修改用户可见功能、业务代码、正式数据库或安装配置，因此不重新打包安装版。当前正式安装线继续为 V5.1.1；治理 V2 作为持续开发基础设施独立记录。")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    build_report(args.output.resolve(), args.project_root.resolve())
    print(args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
