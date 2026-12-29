from __future__ import annotations

from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_AI有效回答与指定区域长截图全量修复验收报告.docx"

BLUE = RGBColor(0x2E, 0x74, 0xB5)
DARK_BLUE = RGBColor(0x1F, 0x4D, 0x78)
INK = RGBColor(0x0B, 0x25, 0x45)
MUTED = RGBColor(0x5B, 0x65, 0x73)
GREEN = RGBColor(0x1F, 0x6B, 0x45)
RED = RGBColor(0x9B, 0x1C, 0x1C)
LIGHT_GRAY = "F2F4F7"
LIGHT_BLUE = "E8EEF5"
CALLOUT = "F4F6F9"
TABLE_WIDTH_DXA = 9360
TABLE_INDENT_DXA = 120


def set_run_font(run, *, size=11, bold=False, color=None, italic=False):
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color


def set_paragraph_spacing(paragraph, *, before=0, after=6, line=1.10):
    paragraph.paragraph_format.space_before = Pt(before)
    paragraph.paragraph_format.space_after = Pt(after)
    paragraph.paragraph_format.line_spacing = line


def shade_cell(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.find(qn("w:tcMar"))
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


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_table_geometry(table, widths):
    if sum(widths) != TABLE_WIDTH_DXA:
        raise ValueError(f"表格列宽之和必须为{TABLE_WIDTH_DXA}，当前为{sum(widths)}")
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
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


def format_cell(cell, text, *, bold=False, color=None, align=WD_ALIGN_PARAGRAPH.LEFT, size=9.5):
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = align
    set_paragraph_spacing(p, before=0, after=0, line=1.10)
    set_run_font(p.add_run(str(text)), size=size, bold=bold, color=color)


def add_table(doc, headers, rows, widths, *, header_fill=LIGHT_GRAY):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    set_table_geometry(table, widths)
    for index, header in enumerate(headers):
        shade_cell(table.rows[0].cells[index], header_fill)
        format_cell(table.rows[0].cells[index], header, bold=True, color=INK, align=WD_ALIGN_PARAGRAPH.CENTER, size=9.3)
    set_repeat_table_header(table.rows[0])
    for row_values in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row_values):
            align = WD_ALIGN_PARAGRAPH.CENTER if index == 0 and len(headers) > 2 else WD_ALIGN_PARAGRAPH.LEFT
            format_cell(cells[index], value, align=align)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_body(doc, text, *, bold_lead=None, color=None, after=6):
    p = doc.add_paragraph()
    set_paragraph_spacing(p, after=after, line=1.10)
    if bold_lead and text.startswith(bold_lead):
        set_run_font(p.add_run(bold_lead), bold=True, color=color or INK)
        set_run_font(p.add_run(text[len(bold_lead):]), color=color)
    else:
        set_run_font(p.add_run(text), color=color)
    return p


def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    set_run_font(p.add_run(text), size={1: 16, 2: 13, 3: 12}[level], bold=True, color=BLUE if level < 3 else DARK_BLUE)
    return p


def add_callout(doc, title, text, *, fill=CALLOUT, accent=BLUE):
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    set_table_geometry(table, [TABLE_WIDTH_DXA])
    cell = table.cell(0, 0)
    shade_cell(cell, fill)
    cell.text = ""
    p = cell.paragraphs[0]
    set_paragraph_spacing(p, after=3, line=1.10)
    set_run_font(p.add_run(title), size=11, bold=True, color=accent)
    p2 = cell.add_paragraph()
    set_paragraph_spacing(p2, after=0, line=1.10)
    set_run_font(p2.add_run(text), size=10.3, color=INK)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def configure_styles(doc):
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for level, size, before, after, color in (
        (1, 16, 16, 8, BLUE),
        (2, 13, 12, 6, BLUE),
        (3, 12, 8, 4, DARK_BLUE),
    ):
        style = styles[f"Heading {level}"]
        style.font.name = "Calibri"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = color
        style._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.line_spacing = 1.10
        style.paragraph_format.keep_with_next = True


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run()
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
    set_run_font(run, size=9, color=MUTED)


def build():
    doc = Document()
    configure_styles(doc)
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    header = section.header.paragraphs[0]
    header.text = ""
    set_paragraph_spacing(header, after=0, line=1.0)
    set_run_font(header.add_run("梦幻账号成长投资助手 | V9.2.1 正式验收"), size=9, color=MUTED)
    footer = section.footer.paragraphs[0]
    add_page_number(footer)

    title = doc.add_paragraph()
    set_paragraph_spacing(title, before=16, after=4, line=1.0)
    set_run_font(title.add_run("AI有效回答与指定区域长截图"), size=23, bold=True, color=INK)
    subtitle = doc.add_paragraph()
    set_paragraph_spacing(subtitle, after=16, line=1.0)
    set_run_font(subtitle.add_run("全量修复验收报告"), size=14, color=MUTED)
    for label, value in (
        ("产品版本", "V9.2.1"),
        ("验收日期", date(2026, 8, 18).isoformat()),
        ("验收范围", "AI回答有效性、指定区域长截图、正式打包、冷启动、数据安全"),
        ("最终状态", "PASS - 可正式交付"),
    ):
        p = doc.add_paragraph()
        set_paragraph_spacing(p, after=2, line=1.0)
        set_run_font(p.add_run(f"{label}："), bold=True, color=INK)
        set_run_font(p.add_run(value), color=GREEN if label == "最终状态" else None)

    add_callout(
        doc,
        "执行结论",
        "简单账号问题已改为本地确定性直答，不再浪费模型调用；短板已绑定具体账号并排除5号战斗分析。指定区域长截图已改为固定框选窗口、自动滚动、连续采集和智能拼接，正式打包宿主实测得到760×4773长图。",
        fill=LIGHT_BLUE,
        accent=GREEN,
    )

    add_heading(doc, "1. 问题与根因", 1)
    add_table(
        doc,
        ["问题", "根本原因", "造成的实际影响"],
        [
            ("简单问题长篇回答", "缺少专用意图，误入完整顾问模板。", "重复账号名称、预算、风险等无关内容，增加API消耗。"),
            ("短板不显示账号", "优先项只保存字段和值，未绑定账号身份。", "用户看到“攻修5→8”，但不知道该处理哪个号。"),
            ("辅助定位误排名", "固伤、治疗、辅助被统一套用法修核对线。", "生成看似有数字、实际上不可靠的短板排序。"),
            ("区域长截图不长", "框高被误作最终采集高度，滚动步长又按整个浏览器视口计算。", "采集在初始方框附近结束，没有体现长截图。"),
        ],
        [1900, 3400, 4060],
    )

    add_heading(doc, "2. AI回答链路修复", 1)
    add_table(
        doc,
        ["用户意图", "路由/模式", "模型调用", "最终输出"],
        [
            ("哪些号未补充属性", "ACCOUNT_DIAGNOSTIC / MISSING_ACCOUNT_SUMMARY", "0", "只列未补齐账号、具体字段、已补齐账号。"),
            ("根据最新快照看短板", "TEAM_ANALYSIS / CONCISE_TEAM_SHORTFALL", "0", "按确认差值排序，显示账号，不强行猜测。"),
            ("完整规划或投资分析", "原复杂顾问链路", "按路由", "保留顾问分析，但去除重复账号名单和无关模板。"),
        ],
        [2100, 3200, 1100, 2960],
    )

    add_heading(doc, "2.1 隔离正式副本实测", 2)
    add_body(doc, "问题一：现在我还有哪些号没有补充属性？", bold_lead="问题一：")
    add_body(doc, "结果：1号执念、2号龙V、5号曼歌未补齐人物面板；3号飞梦、4号海城、6号佳人已补齐。路由为ACCOUNT_DIAGNOSTIC，模型调用0次，回答238字。", bold_lead="结果：")
    add_body(doc, "问题二：请根据最新快照查看当前五开短板，不分析辅助号战斗能力。", bold_lead="问题二：")
    add_body(doc, "结果：2号龙V攻修5→8，差3级；3号飞梦攻修7→8，差1级。1号、4号、6号因固伤、治疗、辅助或定位未确认而不强行排名；5号明确排除。路由为TEAM_ANALYSIS，模型调用0次，回答242字。", bold_lead="结果：")

    add_callout(
        doc,
        "有效性变化",
        "旧回答依靠字数和模板制造“看起来完整”；新回答只给能核对的结论。简单问题不再调用Flash或PRO，因此这两类问题的模型成本为0。",
        accent=BLUE,
    )

    add_heading(doc, "3. 指定区域长截图修复", 1)
    add_body(doc, "框选区域现在只负责确定固定裁剪窗口的横向范围和单帧高度，不再决定最终截图总高度。系统会定位选中DOM及其滚动根，计算完整采集终点，按框高减重叠量持续滚动；每帧只保留框内窗口，最后根据真实滚动差去重拼接。")
    add_table(
        doc,
        ["阶段", "系统行为", "验收要点"],
        [
            ("范围确认", "保存x、y、宽、高，并定位选中DOM。", "框选宽度决定最终长图宽度。"),
            ("滚动定位", "识别页面或嵌套滚动容器，计算DOM完整高度。", "不再退化为整页全文，也不止首屏。"),
            ("连续采集", "按框高减重叠量滚动，隐藏fixed/sticky遮挡层。", "滚动位置真实变化，首尾帧不同。"),
            ("智能拼接", "根据实际滚动差计算重叠，去重并拼接。", "保留框宽，输出高度远大于框高。"),
            ("结束恢复", "恢复原滚动位置和临时隐藏元素。", "不破坏用户当前网页状态。"),
        ],
        [1500, 4660, 3200],
        header_fill=LIGHT_BLUE,
    )

    add_heading(doc, "3.1 正式打包宿主实机证据", 2)
    add_table(
        doc,
        ["验收项", "实测值"],
        [
            ("初始框选区域", "760 × 300"),
            ("纵向采集范围", "Y=160 至 Y=4756.875"),
            ("采集帧数", "20帧"),
            ("不同滚动位置", "19个"),
            ("最终拼接尺寸", "760 × 4773"),
            ("首尾区域内容", "不同"),
            ("采集策略", "REGION_SCROLL_WINDOW"),
            ("验收结果", "PASS"),
        ],
        [3100, 6260],
    )
    add_body(doc, "实机长图连续包含高级连击、高级必杀、高级偷袭、高级神佑复生、高级法术暴击、高级魔之心、高级敏捷等多段内容，证明页面发生了真实滚动，输出不是初始方框的重复帧。")

    add_heading(doc, "4. 多角度交叉验证", 1)
    add_table(
        doc,
        ["验证身份/视角", "验证内容", "结果"],
        [
            ("普通用户", "两个原始问题能否直接得到有用答案。", "PASS"),
            ("五开顾问", "短板是否绑定账号、按差值排序、排除5号战斗能力。", "PASS"),
            ("真实性审计", "固伤/治疗/辅助是否避免无依据强行排名。", "PASS"),
            ("成本审计", "两类简单问题是否0次模型调用。", "PASS"),
            ("浏览器工程", "区域框是否变为固定窗口并持续滚动。", "PASS"),
            ("图像验收", "20帧、19个不同位置、首尾不同、长图高度4773。", "PASS"),
            ("发布工程", "目录版、安装版、快捷方式目标各2次冷启动。", "PASS"),
            ("数据安全", "9库完整性、逻辑计数、快照、资产、投资不变。", "PASS"),
        ],
        [1900, 5660, 1800],
    )

    add_heading(doc, "5. 测试结果", 1)
    add_table(
        doc,
        ["测试范围", "通过情况", "说明"],
        [
            ("AI回答专项", "25/25", "路由、输出过滤、确定性回答全部通过。"),
            ("网页采集专项", "18/18", "区域DOM、截图持久化、真实WebView2长截图全部通过。"),
            ("全量回归", "运行581 / 0失败", "580项通过，另1项按环境条件跳过。"),
            ("正式冷启动", "6/6", "目录版、安装版、桌面快捷方式目标各2次。"),
            ("WebView2环境", "2/2", "目录版和安装版均通过。"),
            ("正式区域长截图", "1/1", "打包后的浏览器宿主真实采集。"),
        ],
        [2500, 2200, 4660],
    )
    add_body(doc, "运行环境：Python 3.12.13 64位；pythonnet正常；.NET Framework 4.8.9310.0；Microsoft Edge WebView2 Runtime 150.0.4078.83。")

    add_heading(doc, "6. 正式数据安全", 1)
    add_table(
        doc,
        ["数据项目", "修复后状态", "与V9.2基线比较"],
        [
            ("正式数据库", "9个，integrity_check全部ok", "9/9逻辑计数哈希一致"),
            ("账号", "7个", "不变"),
            ("账号快照", "94个", "不变"),
            ("asset_id", "50个", "不变"),
            ("投资记录", "8条", "不变"),
        ],
        [2600, 3600, 3160],
    )
    add_body(doc, "本次只修改回答路由、摘要生成、短板排序、网页长截图几何与拼接控制、测试和发布配置；未写入正式账号事实、装备、宝宝、资产、投资或知识内容。")

    add_heading(doc, "7. 正式交付", 1)
    add_table(
        doc,
        ["交付项", "位置/标识"],
        [
            ("正式程序", r"release\梦幻账号成长投资助手\梦幻账号成长投资助手.exe"),
            ("安装包", r"release\installer\梦幻账号成长投资助手_Setup_V9.2.1.exe"),
            ("安装包SHA256", "B84628FF7A739B333B6B97C86EFA3612FD818BAB19EB26AFD17BCF3F7E995BA8"),
            ("冷启动验收", r"artifacts\v921\release_acceptance\acceptance.json"),
            ("长截图验收", r"artifacts\v921\region_long_capture\acceptance.json"),
            ("实机长图", r"artifacts\v921\region_long_capture\指定区域长截图_实机验收.png"),
            ("数据库审计", r"artifacts\v921\final_formal_audit.json"),
        ],
        [2500, 6860],
    )
    add_callout(
        doc,
        "最终判定：PASS",
        "AI简单问题已从“说很多但没答案”改为“直接告诉用户哪个号、差什么”；指定区域长截图已具备真实自动滚动和连续拼接能力。V9.2.1满足正式使用和交付条件。",
        fill=LIGHT_BLUE,
        accent=GREEN,
    )

    doc.core_properties.title = "梦幻账号成长投资助手_AI有效回答与指定区域长截图全量修复验收报告"
    doc.core_properties.subject = "V9.2.1正式验收"
    doc.core_properties.author = "Codex"
    doc.core_properties.keywords = "梦幻西游, AI顾问, 指定区域长截图, V9.2.1, 验收"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
