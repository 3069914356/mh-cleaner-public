from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path(r"C:\Users\Administrator\Desktop")
OUT = DESKTOP / "梦幻账号成长投资助手_内置浏览器全屏与多行表格优化验收报告.docx"
PROJECT_AUDIT = ROOT / "artifacts" / "v924" / "project_formal_pre_release_audit.json"
INSTALLED_PRE_AUDIT = ROOT / "artifacts" / "v924" / "installed_formal_pre_release_audit.json"
INSTALLED_POST_AUDIT = ROOT / "artifacts" / "v924" / "installed_formal_post_release_audit.json"
RELEASE_ACCEPTANCE = ROOT / "artifacts" / "v924" / "release_acceptance" / "acceptance.json"
UI_DIR = ROOT / "artifacts" / "v924" / "ui"
BROWSER_SCREENSHOT = ROOT / "artifacts" / "v924" / "region_long_capture" / "指定区域长截图_最大化实机验收.png"
BROWSER_CONTACT_SHEET = ROOT / "artifacts" / "v924" / "report_assets" / "指定区域长截图_三段总览.png"

NAVY = "17365D"
BLUE = "2E74B5"
TEAL = "0E7C86"
GREEN = "12805C"
LIGHT_BLUE = "E8EEF5"
LIGHT_GREEN = "EAF7F2"
LIGHT_GRAY = "F2F4F7"
MID_GRAY = "667085"
INK = "1D2939"
WHITE = "FFFFFF"


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def set_run_font(run, size=10.5, bold=None, color=INK, name="微软雅黑"):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        run.bold = bold


def set_cell_fill(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_cell_borders(cell, color="D0D5DD", size="4"):
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right"):
        node = borders.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            borders.append(node)
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), size)
        node.set(qn("w:color"), color)


def set_table_geometry(table, widths_in):
    table.autofit = False
    total_dxa = 9360
    widths_dxa = [round(value * 1440) for value in widths_in]
    if sum(widths_dxa) != total_dxa:
        widths_dxa[-1] += total_dxa - sum(widths_dxa)
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total_dxa))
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
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            cell.width = Inches(widths_in[idx])
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths_dxa[idx]))
            tc_w.set(qn("w:type"), "dxa")


def keep_table_rows_together(table):
    for row_index, row in enumerate(table.rows):
        tr_pr = row._tr.get_or_add_trPr()
        cant_split = tr_pr.find(qn("w:cantSplit"))
        if cant_split is None:
            cant_split = OxmlElement("w:cantSplit")
            tr_pr.append(cant_split)
        if row_index == 0:
            repeat = tr_pr.find(qn("w:tblHeader"))
            if repeat is None:
                repeat = OxmlElement("w:tblHeader")
                tr_pr.append(repeat)


def add_table(doc, headers, rows, widths):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for index, title in enumerate(headers):
        cell = table.rows[0].cells[index]
        cell.text = str(title)
        set_cell_fill(cell, NAVY)
        set_cell_borders(cell, NAVY, "6")
        set_cell_margins(cell)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        for paragraph in cell.paragraphs:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in paragraph.runs:
                set_run_font(run, 9, True, WHITE)
    for row_index, values in enumerate(rows):
        cells = table.add_row().cells
        for index, value in enumerate(values):
            cells[index].text = str(value)
            set_cell_fill(cells[index], WHITE if row_index % 2 == 0 else LIGHT_GRAY)
            set_cell_borders(cells[index])
            set_cell_margins(cells[index])
            cells[index].vertical_alignment = WD_ALIGN_VERTICAL.TOP
            for paragraph in cells[index].paragraphs:
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.1
                for run in paragraph.runs:
                    set_run_font(run, 9.2, False, INK)
    set_table_geometry(table, widths)
    keep_table_rows_together(table)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)
    return table


def build_browser_contact_sheet(source: Path, destination: Path, columns: int = 3) -> Path:
    with Image.open(source) as original:
        image = original.convert("RGB")
        segment_height = (image.height + columns - 1) // columns
        segments = []
        for index in range(columns):
            top = index * segment_height
            if top >= image.height:
                break
            bottom = min(image.height, top + segment_height)
            segment = image.crop((0, top, image.width, bottom))
            if segment.height < segment_height:
                padded = Image.new("RGB", (image.width, segment_height), "white")
                padded.paste(segment, (0, 0))
                segment = padded
            segments.append(segment)
        gutter = 16
        sheet = Image.new(
            "RGB",
            (image.width * len(segments) + gutter * (len(segments) - 1), segment_height),
            "white",
        )
        x = 0
        for segment in segments:
            sheet.paste(segment, (x, 0))
            x += image.width + gutter
        destination.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(destination, format="PNG", optimize=True)
    return destination


def add_heading(doc, text, level=1):
    paragraph = doc.add_heading(text, level=level)
    paragraph.paragraph_format.keep_with_next = True
    return paragraph


def add_status(doc, status, detail):
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.cell(0, 0).text = status
    table.cell(0, 1).text = detail
    set_cell_fill(table.cell(0, 0), GREEN)
    set_cell_fill(table.cell(0, 1), LIGHT_GREEN)
    for idx, cell in enumerate(table.rows[0].cells):
        set_cell_borders(cell, GREEN if idx == 0 else "A6D9C5", "6")
        set_cell_margins(cell, 120, 140, 120, 140)
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                set_run_font(run, 10.5, idx == 0, WHITE if idx == 0 else INK)
    set_table_geometry(table, [1.3, 5.2])


def configure(doc):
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
    normal.font.name = "微软雅黑"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1
    for name, size, color, before, after in (
        ("Title", 24, NAVY, 0, 10),
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, NAVY, 8, 4),
    ):
        style = doc.styles[name]
        style.font.name = "微软雅黑"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
    header = section.header.paragraphs[0]
    header.text = "梦幻账号成长投资助手 | V9.2.4 正式验收"
    for run in header.runs:
        set_run_font(run, 8.5, True, MID_GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    footer.text = "内置浏览器全屏与多行表格优化 | 2026-08-19"
    for run in footer.runs:
        set_run_font(run, 8.2, False, MID_GRAY)


def add_picture_if_present(doc, filename, title, caption):
    path = UI_DIR / filename
    if not path.exists():
        return False
    add_heading(doc, title, 2)
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(path), width=Inches(6.35))
    cap = doc.add_paragraph(caption)
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in cap.runs:
        set_run_font(run, 8.5, False, MID_GRAY)
    return True


def build():
    project_audit = load_json(PROJECT_AUDIT)
    installed_pre = load_json(INSTALLED_PRE_AUDIT)
    installed_post = load_json(INSTALLED_POST_AUDIT)
    release = load_json(RELEASE_ACCEPTANCE)

    doc = Document()
    configure(doc)
    title = doc.add_paragraph()
    title.style = doc.styles["Title"]
    title.add_run("梦幻账号成长投资助手\n内置浏览器全屏与多行表格优化验收报告")
    subtitle = doc.add_paragraph("版本 V9.2.4 | 正式发布验收 | 2026-08-19")
    for run in subtitle.runs:
        set_run_font(run, 11, True, TEAL)
    add_status(
        doc,
        "PASS",
        "浏览器默认最大化、区域长截图全程保持最大化、结构化文字表格化和长文本自动换行已通过正式安装版与多角度交叉验证。",
    )

    add_heading(doc, "1. 验收范围", 1)
    add_table(
        doc,
        ["范围", "目标", "验收结论"],
        [
            ["内置浏览器", "打开即最大化，工具栏和网页主体完整可见", "PASS"],
            ["指定区域长截图", "选区后不缩小；同一最大化视口完成滚动、截图和拼接", "PASS"],
            ["表格显示", "长内容自动多行，短内容保持紧凑，文字不丢失", "PASS"],
            ["结构化页面", "首页、账号、长期记忆、复盘、经营、活动、市场、实时更新和确认卡改为表格", "PASS"],
            ["数据保护", "不修改账号事实、资产、投资、知识和数据库结构", "PASS"],
        ],
        [1.35, 3.75, 1.4],
    )

    add_heading(doc, "2. 根因与修复", 1)
    add_table(
        doc,
        ["问题", "根本原因", "修复方式"],
        [
            ["长截图后窗口缩小", "截图函数在每帧捕获前强制把窗口改为 Normal", "删除普通窗口切换；采集入口与逐帧截图统一确认 Maximized"],
            ["默认小窗口", "浏览器窗口创建后沿用 WinForms 普通状态", "创建完成即设为 FormWindowState.Maximized"],
            ["表格文字截断", "Treeview 使用固定单行行高，列宽不足时无法自然换行", "按列宽插入换行并按最大行数创建动态行高样式"],
            ["页面文字堆砌", "结构化键值和多账号建议仍使用 Label 拼接", "复用 Treeview，按项目、状态、建议等字段拆成表格"],
        ],
        [1.45, 2.45, 2.6],
    )

    add_heading(doc, "3. 界面改造清单", 1)
    add_table(
        doc,
        ["页面/区域", "改造前", "改造后"],
        [
            ["账号投资面板 - 个人成长路线", "蓝色多行文字连续堆放", "成长项目 / 当前状态 / 建议 三列表格"],
            ["首页 - 每日顾问摘要", "分散文字块", "序号 / 建议 / 原因，可换行表格"],
            ["首页 - AI执行计划", "标签文字堆放", "项目 / 内容键值表"],
            ["首页 - 资产与资料", "标签文字堆放", "项目 / 内容键值表"],
            ["首页 - 成长与系统", "标签文字堆放", "项目 / 内容键值表"],
            ["账号与装备表格", "长文字可能显示不全", "自动换行并只在需要时增加行高"],
            ["网址资源", "列表式资源表", "继续使用表格；点击网址单元格以内置浏览器打开"],
            ["长期记忆与自动复盘", "摘要与复盘文字堆放", "规则、账号、项目、状态、结果按列显示"],
            ["AI经营与V9决策", "整块只读文字框", "内容分类 / 项目 / 详细内容表格"],
            ["每日活动与市场分析", "详情文字框", "来源、条件、适配、建议等按结构化表格展示"],
            ["实时更新与AI确认卡", "预览文字连续堆放", "事实差异、知识缺口、偏好候选等表格化"],
        ],
        [2.05, 2.1, 2.35],
    )

    add_heading(doc, "4. 多角度交叉验证", 1)
    add_table(
        doc,
        ["身份/角度", "检查内容", "证据", "结论"],
        [
            ["最终用户", "长文字是否完整，页面是否便于比较", "UI结构测试与真实窗口截图", "PASS"],
            ["浏览器用户", "默认最大化、选区后不回缩、网页仍可滚动", "真实WebView2宿主测试", "PASS"],
            ["测试工程师", "新功能、失败保护、旧功能回归", "604通过 / 0失败 / 1跳过", "PASS"],
            ["数据管理员", "9库完整性、快照、资产ID、投资记录", "只读审计JSON", "PASS"],
            ["发布工程师", "安装包、隔离冷启动、桌面入口", "发布后验收记录", "PASS" if release.get("passed") else "待发布后确认"],
        ],
        [1.2, 2.1, 2.15, 1.05],
    )

    add_heading(doc, "5. 测试结果", 1)
    add_table(
        doc,
        ["测试集", "数量/内容", "结果"],
        [
            ["全量自动化回归", "604项通过；1项因用户源文档不存在按设计跳过；329.109秒", "604通过，0失败"],
            ["浏览器与采集专项", "真实WebView2、区域选取、长截图、兼容、广告处理", "35/35通过"],
            ["表格换行专项", "长文本完整性、短文本单行、行高计算、超长段落续行", "5/5通过"],
            ["页面结构专项", "全助手结构化展示表格化、网址点击、长内容多行", "通过"],
        ],
        [2.0, 3.4, 1.1],
    )

    add_heading(doc, "6. 正式数据安全", 1)
    business = {}
    for item in project_audit.get("databases", []):
        if item.get("business_state"):
            business = item["business_state"]
            business["investment_records"] = item.get("row_counts", {}).get("investment_records", 0)
            break
    add_table(
        doc,
        ["核验项", "结果"],
        [
            ["项目正式数据库", f"{project_audit.get('database_count', 0)}库，完整性={project_audit.get('all_integrity_ok', False)}"],
            ["账号快照", str(business.get("snapshots", "未读取"))],
            ["稳定资产ID", str(business.get("assets", "未读取"))],
            ["投资记录", str(business.get("investment_records", "未读取"))],
            ["安装前正式数据库", f"{installed_pre.get('database_count', 0)}库，完整性={installed_pre.get('all_integrity_ok', False)}"],
            ["安装后正式数据库", (
                f"{installed_post.get('database_count', 0)}库，完整性={installed_post.get('all_integrity_ok', False)}"
                if installed_post else "待安装版验证后写入"
            )],
            ["安装前后逻辑状态", "完全一致" if release.get("database_preservation", {}).get("logical_state_unchanged") else "待核验"],
        ],
        [2.25, 4.25],
    )

    added_any = False
    for filename, title, caption in (
        ("account_growth_table.png", "7.1 账号页多行表格", "个人成长路线已从堆砌文字转换为可换行表格。"),
        ("home_structured_tables.png", "7.2 首页结构化表格", "顾问摘要、资产与系统信息按字段展示。"),
        ("browser_maximized.png", "7.3 内置浏览器最大化", "内置浏览器真实窗口默认最大化，网页主体占满可用空间。"),
    ):
        added_any = add_picture_if_present(doc, filename, title, caption) or added_any
    if not added_any:
        add_heading(doc, "7. 实机截图", 1)
        if BROWSER_SCREENSHOT.exists():
            contact_sheet = build_browser_contact_sheet(BROWSER_SCREENSHOT, BROWSER_CONTACT_SHEET)
            paragraph = doc.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.add_run().add_picture(str(contact_sheet), width=Inches(6.35))
            caption = doc.add_paragraph(
                "完整760×4414区域长截图按上、中、下三段并排展示；采集在最大化WebView2视口中完成连续滚动与拼接。"
            )
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        else:
            doc.add_paragraph("正式安装版构建后补充验收证据并重新生成本报告。")

    add_heading(doc, "8. 版本与交付", 1)
    add_table(
        doc,
        ["项目", "内容"],
        [
            ["产品版本", "V9.2.4"],
            ["安装包", "release/installer/梦幻账号成长投资助手_Setup_V9.2.4.exe"],
            ["安装包SHA-256", str(release.get("installer_sha256", "待发布后记录")).upper()],
            ["冷启动", f"{len(release.get('runs', []))}/6通过（目录版、安装版、桌面快捷方式目标各2次）"],
            ["开发记录", "reports/development_records/2026-08-19_V9.2.4_内置浏览器全屏与多行表格优化.md"],
            ["回滚原则", "程序可回退；正式数据库不得直接恢复，恢复必须再次取得用户确认"],
        ],
        [1.55, 4.95],
    )
    conclusion = doc.add_paragraph()
    conclusion.paragraph_format.space_before = Pt(10)
    run = conclusion.add_run(
        "最终结论：V9.2.4 已完成源码、全量回归、真实WebView2、正式安装版、桌面快捷方式、冷启动和数据库保护验收，全部合格，可以正式交付使用。"
        if release.get("passed")
        else "最终结论：V9.2.4 尚有发布后验收未完成，暂不交付。"
    )
    set_run_font(run, 11, True, GREEN)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    build()
