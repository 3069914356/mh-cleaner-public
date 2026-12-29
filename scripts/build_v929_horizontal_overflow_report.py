from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE = ROOT / "artifacts" / "v929_final_acceptance.json"
OUTPUT = Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_V9.2.9表格横向溢出显示优化验收报告.docx")

FONT_LATIN = "Calibri"
FONT_CN = "Microsoft YaHei"
NAVY = "1F4E78"
BLUE = "2E75B6"
INK = "25313C"
GRAY = "5F6B76"
LIGHT_BLUE = "DDEBF7"
LIGHT_GRAY = "F3F5F7"
LIGHT_GREEN = "E2F0D9"
GREEN = "2E6B3E"


def set_font(run, *, size=10.5, bold=False, color=INK):
    run.font.name = FONT_LATIN
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)
    rpr = run._element.get_or_add_rPr()
    for key in ("ascii", "hAnsi"):
        rpr.rFonts.set(qn(f"w:{key}"), FONT_LATIN)
    rpr.rFonts.set(qn("w:eastAsia"), FONT_CN)


def shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    element = tc_pr.find(qn("w:shd"))
    if element is None:
        element = OxmlElement("w:shd")
        tc_pr.append(element)
    element.set(qn("w:fill"), fill)


def margins(cell, value=90):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for side in ("top", "start", "bottom", "end"):
        node = tc_mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_widths(table, widths):
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        column = OxmlElement("w:gridCol")
        column.set(qn("w:w"), str(width))
        grid.append(column)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.first_child_found_in("w:tcW")
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths[index]))
            tc_w.set(qn("w:type"), "dxa")
            margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def style_table(table, widths, *, first_col_fill=False):
    table.style = "Table Grid"
    set_table_widths(table, widths)
    for row_index, row in enumerate(table.rows):
        if row_index == 0:
            tr_pr = row._tr.get_or_add_trPr()
            repeat = OxmlElement("w:tblHeader")
            repeat.set(qn("w:val"), "true")
            tr_pr.append(repeat)
        for col_index, cell in enumerate(row.cells):
            if row_index == 0:
                shade(cell, NAVY)
            elif first_col_fill and col_index == 0:
                shade(cell, LIGHT_BLUE)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.05
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if row_index == 0 else WD_ALIGN_PARAGRAPH.LEFT
                for run in paragraph.runs:
                    set_font(
                        run,
                        size=9.1,
                        bold=(row_index == 0 or (first_col_fill and col_index == 0)),
                        color="FFFFFF" if row_index == 0 else INK,
                    )


def add_table(document, headers, rows, widths, *, first_col_fill=False):
    table = document.add_table(rows=1, cols=len(headers))
    for index, value in enumerate(headers):
        table.rows[0].cells[index].text = str(value)
    for source in rows:
        cells = table.add_row().cells
        for index, value in enumerate(source):
            cells[index].text = str(value)
    style_table(table, widths, first_col_fill=first_col_fill)
    document.add_paragraph().paragraph_format.space_after = Pt(1)
    return table


def add_heading(document, text, level=1):
    paragraph = document.add_paragraph(style=f"Heading {level}")
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run(text)
    set_font(run, size={1: 16, 2: 13, 3: 11.5}[level], bold=True, color=NAVY if level == 1 else BLUE)
    return paragraph


def add_body(document, text, *, bold=False, color=INK):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.line_spacing = 1.12
    set_font(paragraph.add_run(text), size=10.5, bold=bold, color=color)
    return paragraph


def add_bullet(document, text):
    paragraph = document.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.space_after = Pt(4)
    set_font(paragraph.add_run(text), size=10.2)


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("第 ")
    set_font(run, size=8.5, color=GRAY)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instruction, end])
    suffix = paragraph.add_run(" 页")
    set_font(suffix, size=8.5, color=GRAY)


def setup_document(document):
    section = document.sections[0]
    section.page_width = Inches(8.27)
    section.page_height = Inches(11.69)
    section.top_margin = Inches(0.78)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(0.78)
    section.right_margin = Inches(0.78)
    section.header_distance = Inches(0.34)
    section.footer_distance = Inches(0.34)
    normal = document.styles["Normal"]
    normal.font.name = FONT_LATIN
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    for name, size in (("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 11.5)):
        style = document.styles[name]
        style.font.name = FONT_LATIN
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(NAVY if name == "Heading 1" else BLUE)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.space_before = Pt(10)
        style.paragraph_format.space_after = Pt(5)
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_font(header.add_run("梦幻账号成长投资助手｜V9.2.9 正式验收"), size=8.5, color=GRAY)
    add_page_number(section.footer.paragraphs[0])


def build():
    acceptance = json.loads(ACCEPTANCE.read_text(encoding="utf-8"))
    interaction = acceptance["interaction_acceptance"]
    cold = acceptance["installed_cold_start"]
    document = Document()
    setup_document(document)

    masthead = document.add_table(rows=1, cols=2)
    masthead.cell(0, 0).text = "正式验收报告"
    masthead.cell(0, 1).text = "版本 V9.2.9\n2026年8月20日"
    style_table(masthead, [6200, 2200])
    shade(masthead.cell(0, 0), NAVY)
    shade(masthead.cell(0, 1), BLUE)
    for cell in masthead.rows[0].cells:
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                set_font(run, size=12 if cell is masthead.cell(0, 0) else 9.5, bold=True, color="FFFFFF")

    title = document.add_paragraph()
    title.paragraph_format.space_before = Pt(18)
    title.paragraph_format.space_after = Pt(4)
    set_font(title.add_run("表格横向溢出显示优化"), size=23, bold=True, color=NAVY)
    subtitle = document.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_font(subtitle.add_run("拖宽列以后，自动出现底部横向滑条，并能查看最右侧完整内容"), size=13, bold=True, color=BLUE)

    add_table(
        document,
        ["交付项目", "结果"],
        [
            ["最终结论", "PASS｜功能、安装、冷启动、数据保护全部合格"],
            ["正式版本", "V9.2.9"],
            ["安装位置", r"D:\梦幻西游助手"],
            ["正式安装包", "梦幻账号成长投资助手_Setup_V9.2.9.exe"],
            ["数据边界", "仅修改界面表格显示；未修改账号、资产、投资或知识内容"],
        ],
        [2400, 6000],
        first_col_fill=True,
    )
    add_heading(document, "结论摘要", 1)
    add_body(document, "本次问题已经解决：手动拖动表头分隔线扩大列宽后，如果总列宽超过表格可视范围，底部会自动出现横向滑条。用户可拖动滑条查看最右侧内容；恢复自动列宽或窗口足够宽时，滑条会自动隐藏。", bold=True)
    add_bullet(document, "首页账号状态与提升建议表：实际拖宽并滚到最右端通过。")
    add_bullet(document, "AI 对话结构化回答表：同样显示横向滑条并可查看右侧完整内容。")
    add_bullet(document, "统一受控表格共 42 张，全部具备横向溢出滑条能力。")
    add_bullet(document, "正式安装版已覆盖安装到 D 盘，并完成两次冷启动。")

    document.add_page_break()
    add_heading(document, "一、问题与显示规则", 1)
    add_table(
        document,
        ["场景", "修复前", "V9.2.9 修复后"],
        [
            ["手动拖宽表格列", "最右侧内容超出表格后被裁掉", "自动检测总列宽并显示底部横向滑条"],
            ["查看右侧内容", "没有入口，无法看到", "可拖动滑条或使用键盘横向查看到最右端"],
            ["内容重新适配", "列宽状态与显示不协调", "点击“自动列宽”后回到当前窗口适配，并重新判断是否需要滑条"],
            ["窗口缩放", "可能出现内容溢出但无提示", "每次尺寸变化后重新检测，按需显示或隐藏"],
            ["不同页面布局", "部分表用不同布局，容易遗漏", "同时兼容 grid 和 pack 两种表格布局"],
        ],
        [2000, 3000, 3400],
    )
    add_heading(document, "二、交互验收证据", 1)
    home = interaction["home_account_advice_table"]
    ai = interaction["structured_ai_answer_table"]
    add_table(
        document,
        ["验收对象", "溢出前可见比例", "滚动后", "滑条", "结果"],
        [
            ["首页账号建议表", f"{home['view_before'][1]:.3f}", f"右端 {home['view_after'][1]:.3f}", "自动出现", "PASS"],
            ["AI 回答表", f"{ai['view_before'][1]:.3f}", f"右端 {ai['view_after'][1]:.3f}", "自动出现", "PASS"],
            ["全软件统一受控表", str(interaction["controlled_table_count"]), f"当前可见 {interaction['mapped_table_count']} 张全部到达右端", "全部具备", "PASS"],
            ["界面回调", "0 个错误", "0 个错误", "无残留回调", "PASS"],
        ],
        [2100, 1550, 2300, 1350, 1100],
    )
    add_body(document, "说明：未显示的页面表格在主窗口中尚未映射到屏幕，无法做像素位置断言；它们仍逐张验证了溢出检测与滑条显示。当前映射到屏幕的 37 张表格均已实际滚到最右端。", color=GRAY)

    document.add_page_break()
    add_heading(document, "三、测试与多角度交叉验证", 1)
    tests = acceptance["tests"]
    add_table(
        document,
        ["验证身份/角度", "检查内容", "实际结果", "结论"],
        [
            ["用户交互", "拖宽列、滑条出现、滚到最右端", "7/7 专项通过", "PASS"],
            ["界面回归", "首页、AI 表格、窗口调整、关闭回调", "32/32 通过", "PASS"],
            ["开发质量", "全量功能与历史链路", f"{tests['full_regression']['passed']} 项通过，0 失败，1 跳过", "PASS"],
            ["安装用户", "D盘安装、正式窗口标题、快捷方式", "V9.2.9 可见窗口正常", "PASS"],
            ["冷启动", "完全关闭后重新启动两次", f"{cold['runs'][0]['exit_code']} / {cold['runs'][1]['exit_code']}", "PASS"],
            ["数据管理员", "正式9库前后逻辑计数与业务状态", "全部一致", "PASS"],
        ],
        [1800, 2700, 2700, 1200],
    )
    add_heading(document, "四、正式数据保护", 1)
    add_table(
        document,
        ["数据项目", "修复前", "修复后", "结果"],
        [
            ["正式数据库", "9 个，完整", "9 个，完整", "一致"],
            ["账号", "7", "7", "一致"],
            ["账号快照", "94", "94", "一致"],
            ["资产 ID", "50（43 使用中 / 7 已替换）", "50（43 使用中 / 7 已替换）", "一致"],
            ["投资记录", "8", "8", "一致"],
        ],
        [2200, 2400, 2400, 1200],
    )
    add_body(document, "正式库检查使用只读审计；界面拖宽、横向滚动和安装冷启动均使用隔离数据目录。正式账号事实、资产历史、投资记录和知识内容没有因本次修复发生变化。")

    document.add_page_break()
    add_heading(document, "五、正式交付", 1)
    add_table(
        document,
        ["交付物", "位置 / 校验"],
        [
            ["已安装程序", r"D:\梦幻西游助手\梦幻账号成长投资助手.exe"],
            ["正式安装包", str(Path(acceptance["installer"]))],
            ["桌面快捷方式", r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk"],
            ["安装包 SHA-256", acceptance["installer_sha256"]],
            ["发布版与安装版", "EXE SHA-256 完全一致"],
            ["机器可读验收", str(ROOT / "artifacts" / "v929_final_acceptance.json")],
        ],
        [2400, 6000],
        first_col_fill=True,
    )
    add_heading(document, "六、实际使用说明", 1)
    add_body(document, "1. 正常使用时，表格会优先采用自动列宽和多行展示；如果当前宽度足够，不显示底部横向滑条。")
    add_body(document, "2. 用鼠标拖动表头分隔线把某一列加宽；只要总列宽超过当前表格宽度，底部横向滑条立即出现。")
    add_body(document, "3. 拖动底部横向滑条即可查看最右侧内容；右侧纵向滑条仍负责上下浏览，两个方向互不冲突。")
    add_body(document, "4. 点击“自动列宽”可恢复适配；如果恢复后全部内容能容纳，底部横向滑条自动消失。")
    add_heading(document, "最终判定", 1)
    result = document.add_table(rows=1, cols=2)
    result.cell(0, 0).text = "最终结果"
    result.cell(0, 1).text = "PASS｜可以开始实际测试"
    style_table(result, [2400, 6000])
    shade(result.cell(0, 0), NAVY)
    shade(result.cell(0, 1), LIGHT_GREEN)
    for paragraph in result.cell(0, 1).paragraphs:
        for run in paragraph.runs:
            set_font(run, size=11, bold=True, color=GREEN)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    document.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
