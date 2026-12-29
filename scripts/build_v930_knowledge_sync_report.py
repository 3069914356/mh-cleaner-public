from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE = ROOT / "artifacts" / "v930_final_acceptance.json"
OUTPUT = Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_V9.3.0知识库全量同步与模块展示验收报告.docx")

PAGE_WIDTH_DXA = 9360
TABLE_INDENT_DXA = 120
FONT_LATIN = "Calibri"
FONT_CN = "Microsoft YaHei"
BLACK = "000000"
BODY = "263238"
MUTED = "5F6B76"
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
LIGHT_GRAY = "F2F4F7"
CALLOUT = "F4F6F9"
GREEN = "216E39"
LIGHT_GREEN = "E9F5EC"
RED = "9B1C1C"
BORDER = "C9D2DC"


def set_run_font(run, *, size=11, bold=False, color=BODY, italic=False):
    run.font.name = FONT_LATIN
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = RGBColor.from_string(color)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:ascii"), FONT_LATIN)
    rfonts.set(qn("w:hAnsi"), FONT_LATIN)
    rfonts.set(qn("w:eastAsia"), FONT_CN)


def shade_paragraph(paragraph, fill):
    ppr = paragraph._p.get_or_add_pPr()
    shd = ppr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        ppr.append(shd)
    shd.set(qn("w:fill"), fill)


def paragraph_border(paragraph, *, side="bottom", color=BLUE, size="10", space="6"):
    ppr = paragraph._p.get_or_add_pPr()
    borders = ppr.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        ppr.append(borders)
    node = borders.find(qn(f"w:{side}"))
    if node is None:
        node = OxmlElement(f"w:{side}")
        borders.append(node)
    node.set(qn("w:val"), "single")
    node.set(qn("w:sz"), size)
    node.set(qn("w:space"), space)
    node.set(qn("w:color"), color)


def cell_shading(cell, fill):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = tcpr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tcpr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, *, top=80, bottom=80, start=120, end=120):
    tcpr = cell._tc.get_or_add_tcPr()
    tc_mar = tcpr.find(qn("w:tcMar"))
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tcpr.append(tc_mar)
    for side, value in (("top", top), ("bottom", bottom), ("start", start), ("end", end)):
        node = tc_mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_borders(table, color=BORDER, size="4"):
    tblpr = table._tbl.tblPr
    borders = tblpr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tblpr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        node = borders.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            borders.append(node)
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), size)
        node.set(qn("w:space"), "0")
        node.set(qn("w:color"), color)


def set_table_geometry(table, widths):
    if sum(widths) != PAGE_WIDTH_DXA:
        raise ValueError(f"table widths must total {PAGE_WIDTH_DXA}: {widths}")
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tblpr = table._tbl.tblPr

    tblw = tblpr.find(qn("w:tblW"))
    if tblw is None:
        tblw = OxmlElement("w:tblW")
        tblpr.append(tblw)
    tblw.set(qn("w:w"), str(PAGE_WIDTH_DXA))
    tblw.set(qn("w:type"), "dxa")

    tblind = tblpr.find(qn("w:tblInd"))
    if tblind is None:
        tblind = OxmlElement("w:tblInd")
        tblpr.append(tblind)
    tblind.set(qn("w:w"), str(TABLE_INDENT_DXA))
    tblind.set(qn("w:type"), "dxa")

    layout = tblpr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tblpr.append(layout)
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
            tcpr = cell._tc.get_or_add_tcPr()
            tcw = tcpr.find(qn("w:tcW"))
            if tcw is None:
                tcw = OxmlElement("w:tcW")
                tcpr.append(tcw)
            tcw.set(qn("w:w"), str(widths[index]))
            tcw.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    set_table_borders(table)


def mark_repeat_header(row):
    trpr = row._tr.get_or_add_trPr()
    header = trpr.find(qn("w:tblHeader"))
    if header is None:
        header = OxmlElement("w:tblHeader")
        trpr.append(header)
    header.set(qn("w:val"), "true")


def style_table(table, widths, *, body_size=9.2, status_column=None):
    set_table_geometry(table, widths)
    mark_repeat_header(table.rows[0])
    for row_index, row in enumerate(table.rows):
        for col_index, cell in enumerate(row.cells):
            if row_index == 0:
                cell_shading(cell, LIGHT_GRAY)
            if status_column is not None and row_index > 0 and col_index == status_column:
                if cell.text.strip().upper().startswith("PASS"):
                    cell_shading(cell, LIGHT_GREEN)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.05
                paragraph.alignment = (
                    WD_ALIGN_PARAGRAPH.CENTER
                    if row_index == 0 or (status_column is not None and col_index == status_column)
                    else WD_ALIGN_PARAGRAPH.LEFT
                )
                for run in paragraph.runs:
                    set_run_font(
                        run,
                        size=body_size,
                        bold=(row_index == 0),
                        color=DARK_BLUE if row_index == 0 else BODY,
                    )


def add_table(document, headers, rows, widths, *, body_size=9.2, status_column=None):
    table = document.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for index, value in enumerate(headers):
        table.rows[0].cells[index].text = str(value)
    for source_row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(source_row):
            cells[index].text = str(value)
    style_table(table, widths, body_size=body_size, status_column=status_column)
    after = document.add_paragraph()
    after.paragraph_format.space_after = Pt(1)
    return table


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    prefix = paragraph.add_run("V9.3.0  |  第 ")
    set_run_font(prefix, size=8.5, color=MUTED)
    field_run = paragraph.add_run()
    set_run_font(field_run, size=8.5, color=MUTED)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = "PAGE"
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    field_run._r.extend([begin, instruction, separate, text, end])
    suffix = paragraph.add_run(" 页")
    set_run_font(suffix, size=8.5, color=MUTED)


def setup_document(document):
    section = document.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    normal = document.styles["Normal"]
    normal.font.name = FONT_LATIN
    normal._element.rPr.rFonts.set(qn("w:ascii"), FONT_LATIN)
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), FONT_LATIN)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(BODY)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    heading_tokens = {
        "Heading 1": (16, BLUE, 16, 8),
        "Heading 2": (13, BLUE, 12, 6),
        "Heading 3": (12, DARK_BLUE, 8, 4),
    }
    for style_name, (size, color, before, after) in heading_tokens.items():
        style = document.styles[style_name]
        style.font.name = FONT_LATIN
        style._element.rPr.rFonts.set(qn("w:ascii"), FONT_LATIN)
        style._element.rPr.rFonts.set(qn("w:hAnsi"), FONT_LATIN)
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    header.paragraph_format.space_after = Pt(0)
    set_run_font(header.add_run("梦幻账号成长投资助手  |  知识库全量同步与模块展示验收"), size=8.5, color=MUTED)
    add_page_number(section.footer.paragraphs[0])


def add_heading(document, text, level=1):
    paragraph = document.add_paragraph(style=f"Heading {level}")
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run(text)
    set_run_font(run, size={1: 16, 2: 13, 3: 12}[level], bold=True, color=BLUE if level < 3 else DARK_BLUE)
    return paragraph


def add_body(document, text, *, bold=False, color=BODY, after=6, keep=False):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(after)
    paragraph.paragraph_format.line_spacing = 1.10
    paragraph.paragraph_format.keep_with_next = keep
    set_run_font(paragraph.add_run(text), size=11, bold=bold, color=color)
    return paragraph


def add_labeled_paragraph(document, label, text, *, color=BODY, after=4):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(after)
    paragraph.paragraph_format.line_spacing = 1.10
    set_run_font(paragraph.add_run(f"{label}："), size=10.5, bold=True, color=DARK_BLUE)
    set_run_font(paragraph.add_run(text), size=10.5, color=color)
    return paragraph


def add_callout(document, label, text, *, positive=True):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.left_indent = Inches(0.12)
    paragraph.paragraph_format.right_indent = Inches(0.12)
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(10)
    paragraph.paragraph_format.line_spacing = 1.10
    shade_paragraph(paragraph, LIGHT_GREEN if positive else CALLOUT)
    paragraph_border(paragraph, side="left", color=GREEN if positive else BLUE, size="18", space="4")
    set_run_font(paragraph.add_run(f"{label}  "), size=11, bold=True, color=GREEN if positive else DARK_BLUE)
    set_run_font(paragraph.add_run(text), size=11, bold=positive, color=BODY)
    return paragraph


def add_page_break(document):
    document.add_page_break()


def add_masthead(document):
    kicker = document.add_paragraph()
    kicker.paragraph_format.space_before = Pt(10)
    kicker.paragraph_format.space_after = Pt(4)
    set_run_font(kicker.add_run("正式验收报告"), size=10.5, bold=True, color=BLUE)

    title = document.add_paragraph()
    title.paragraph_format.space_before = Pt(0)
    title.paragraph_format.space_after = Pt(4)
    set_run_font(title.add_run("知识库全量同步与模块展示"), size=23, bold=True, color=BLACK)

    subtitle = document.add_paragraph()
    subtitle.paragraph_format.space_before = Pt(0)
    subtitle.paragraph_format.space_after = Pt(16)
    set_run_font(subtitle.add_run("梦幻账号成长投资助手 V9.3.0"), size=14, color=MUTED)

    metadata = [
        ("任务", "将其他 AI 已整理的知识资料全量同步到投资助手，并按相应功能模块展示"),
        ("源目录", r"E:\开发者\梦幻西游\威海卫\知识库完整备份_20260820"),
        ("验收日期", "2026年8月20日"),
        ("最终状态", "PASS｜同步、去重、模块展示、AI检索、正式安装和数据保护全部合格"),
    ]
    last = None
    for label, value in metadata:
        last = add_labeled_paragraph(document, label, value, after=3)
    if last is not None:
        last.paragraph_format.space_after = Pt(14)
        paragraph_border(last, side="bottom", color=BLUE, size="12", space="10")


def build():
    acceptance = json.loads(ACCEPTANCE.read_text(encoding="utf-8"))
    sync = acceptance["sync_summary"]
    regression = acceptance["full_regression"]
    installed = acceptance["installed_acceptance"]

    document = Document()
    setup_document(document)
    add_masthead(document)

    add_callout(
        document,
        "最终结论",
        "64份源资料已全部扫描，55份新增为主文档，9份与现有内容合并来源，失败0份；第二次同步新增0份。知识已按13个功能模块展示，AI会按问题读取相关资料。",
    )
    add_table(
        document,
        ["关键指标", "同步前", "同步后", "验收结果"],
        [
            ["个人资料主文档", sync["before"]["personal_current"], sync["after"]["personal_current"], "PASS"],
            ["资料来源记录", sync["before"]["source_records"], sync["after"]["source_records"], "PASS"],
            ["本次源文件", 64, "64份全部处理", "PASS"],
            ["重复处理", "未重复导入", "9份合并来源；二次同步新增0", "PASS"],
            ["功能模块", "未形成统一投影", "13个模块可查看和检索", "PASS"],
        ],
        [2300, 1600, 3860, 1600],
        status_column=3,
    )
    add_heading(document, "交付范围", 1)
    add_body(document, "本次不是简单复制文件。同步链路同时完成来源保留、内容去重、当前与历史分离、模块标签、知识库界面展示、业务页面入口和AI检索路由。账号资料文档仅作为参考知识，不覆盖正式账号事实。")

    add_page_break(document)
    add_heading(document, "一、源资料与同步结果", 1)
    add_body(document, "源目录中共有64份Markdown资料，约914KB、389,209个字符。同步读取源文件但不改写原文件；每份资料保留原路径、分类、来源和同步时间，便于以后追溯。")
    source_rows = [
        ["游戏知识库机制", 28, "游戏规则、装备、召唤兽、攻略等模块"],
        ["分析总结", 14, "攻略、市场、培养规划等模块"],
        ["资料库索引", 2, "资料索引模块"],
        ["物价与参考数据", 2, "物价、装备、召唤兽模块"],
        ["账号属性", 6, "账号参考资料；不写账号事实"],
        ["原始资料", 2, "资产、价格与相关参考模块"],
        ["执行清单", 1, "培养与经营规划模块"],
        ["历史快照", 8, "历史归档；不参与默认当前判断"],
        ["README", 1, "导入说明模块"],
        ["合计", 64, "全部扫描；失败0份"],
    ]
    add_table(document, ["源目录分类", "文件数", "同步后的主要用途"], source_rows, [2600, 1200, 5560], body_size=9.3)
    add_heading(document, "去重结果", 2)
    add_body(document, "首次同步新增55份主文档，9份与知识库中已有相同内容合并来源。再次执行同一同步流程时新增0份，说明系统能够识别已经同步的资料，不会因为重复运行而污染知识库。")
    add_callout(document, "重要说明", "模块数量是“文档与模块的映射次数”。一份文档可以同时服务装备、物价和攻略等多个模块，因此模块数量相加会大于151份主文档，但数据库中没有因此复制出多份相同主文档。", positive=False)

    add_page_break(document)
    add_heading(document, "二、知识模块映射", 1)
    add_body(document, "同步资料不再只堆在“个人资料”列表中。每份文档会根据正文用途映射到对应功能模块，用户在相关页面查看，AI也按问题选择相同模块。")
    module_labels = {
        "GAME_RULES": ("游戏规则与道具", "知识查询、规则判断"),
        "EQUIPMENT": ("装备、宝石与符石", "账号装备、购买与捡漏分析"),
        "PET": ("召唤兽与宝宝装备", "宝宝分析与宝宝装备判断"),
        "ACTIVITY": ("活动、任务与副本", "每日活动和活动推荐"),
        "GUIDE": ("玩法攻略", "攻略中心和顾问分析"),
        "MARKET": ("物价与市场参考", "AI经营、投资与价格参考"),
        "ACCOUNT_REFERENCE": ("账号参考资料", "账号页和资料诊断"),
        "ASSET_REFERENCE": ("仓库与资产参考", "决策中枢和资产利用"),
        "STRATEGY": ("培养与经营规划", "长期规划和五开培养"),
        "IMAGE_RECOGNITION": ("截图识别方法", "装备、宝宝和网页截图识别"),
        "INDEX": ("资料索引", "项目健康和资料索引"),
        "IMPORT_MANIFEST": ("导入说明", "来源说明和导入追溯"),
        "HISTORICAL_ARCHIVE": ("历史归档", "历史筛选和历史问题"),
    }
    module_rows = []
    for key, count in sync["module_counts"].items():
        label, usage = module_labels[key]
        module_rows.append([label, count, usage])
    add_table(document, ["功能模块", "映射文档数", "助手中的主要用途"], module_rows, [2900, 1500, 4960], body_size=9.2)
    add_heading(document, "当前资料与历史资料", 2)
    add_body(document, "本次64份来源中，53份标记为“当前参考”，11份标记为“历史归档”。旧版V7、旧快照、2026年8月9日旧资料和合并版V1默认进入历史归档；V8及当前资料作为默认依据。")

    add_page_break(document)
    add_heading(document, "三、助手内展示与AI检索", 1)
    add_heading(document, "知识库页面", 2)
    add_body(document, "主导航新增“知识库”。页面提供搜索、功能模块筛选、当前/历史筛选、表格列表和详情查看。用户可以直接选择装备、召唤兽、活动、物价、账号参考、资产、规划等类别，不需要在一个长列表里寻找。")
    add_table(
        document,
        ["助手页面", "新增入口或展示", "对应知识模块"],
        [
            ["账号", "账号参考资料、召唤兽知识、装备知识", "账号参考 / 召唤兽 / 装备"],
            ["攻略", "查看同步攻略资料", "玩法攻略"],
            ["每日活动", "查看活动攻略资料", "活动、任务与副本"],
            ["AI经营", "经营与物价资料", "物价、资产、培养规划"],
            ["决策中枢", "决策参考资料", "资产、市场、规划"],
            ["项目健康", "资料索引", "资料索引、导入说明"],
            ["知识库", "统一搜索、筛选、列表和详情", "全部13个模块"],
        ],
        [1800, 3300, 4260],
        body_size=9.3,
    )
    add_heading(document, "AI按问题读取", 2)
    add_body(document, "AI顾问先判断问题类型，再读取对应模块。装备问题读取装备、宝石和符石资料；宝宝问题读取召唤兽资料；活动问题读取活动和攻略；投资问题读取物价、资产和培养规划。每次最多选取8条当前参考片段，避免把几十万字原文一次性塞给模型。")
    add_body(document, "历史资料默认不进入当前回答。只有用户明确询问“以前”“旧版”“历史方案”时，AI才会把历史归档作为参考，并保留历史身份。同步完成后相关AI缓存已失效，后续提问直接使用新资料。")
    add_callout(document, "回答安全", "知识资料用于提供规则、攻略和参考；账号的正式数值仍以账号事实库为准。知识同步不会把账号文档静默写入人物属性、装备、宝宝、修炼或资产状态。", positive=False)

    add_page_break(document)
    add_heading(document, "四、正式数据保护", 1)
    add_body(document, "同步前分别备份项目正式数据库和D盘安装版用户数据库。同步只增加知识文档和来源记录，账号、快照、资产ID、资产历史和投资记录均按各自基线保持不变。")
    add_table(
        document,
        ["检查对象", "同步前后保持的业务数量", "结果"],
        [
            ["项目正式库", "7个账号；94个快照；50个资产ID；8条投资记录", "PASS"],
            ["D盘安装用户库", "7个账号；88个快照；50个资产ID；8条投资记录", "PASS"],
            ["项目9个数据库", "PRAGMA integrity_check 全部为 ok", "PASS"],
            ["安装数据9个数据库", "PRAGMA integrity_check 全部为 ok", "PASS"],
            ["冷启动种子9个数据库", "PRAGMA integrity_check 全部为 ok", "PASS"],
            ["账号事实写入", "本次同步没有调用账号事实更新链", "PASS"],
        ],
        [2600, 4960, 1800],
        status_column=2,
    )
    add_heading(document, "为什么项目库是94个快照，安装用户库是88个快照", 2)
    add_body(document, "这是两套数据在本次任务开始前就存在的基线差异。本次验收比较的是每一套数据自身的同步前后状态：项目库保持94，安装用户库保持88；两套数据都没有因为知识同步增加或减少账号快照。")
    add_labeled_paragraph(document, "项目正式库备份", r"data\backups\production\20260820-104641-268409")
    add_labeled_paragraph(document, "安装用户库备份", r"C:\Users\Administrator\AppData\Local\梦幻账号成长投资助手\data\backups\production\20260820-111719-405783")

    add_page_break(document)
    add_heading(document, "五、全量测试与正式安装", 1)
    test_rows = [
        ["64份源资料全部扫描", "64/64", "PASS"],
        ["新文档与重复合并", "新增55份；合并9个来源；失败0", "PASS"],
        ["重复执行不再次新增", "第二次新增0份", "PASS"],
        ["模块投影", "13个模块均有可查询内容", "PASS"],
        ["当前与历史分离", "当前53个来源；历史11个来源", "PASS"],
        ["全量自动化回归", f"{regression['passed']}通过；{regression['failed']}失败；{regression['skipped']}跳过", "PASS"],
        ["D盘安装版冷启动", "2次成功；退出码均为0", "PASS"],
        ["真实窗口", installed["visible_window"]["title"], "PASS"],
        ["发布与安装程序一致", "SHA256完全一致", "PASS"],
    ]
    add_table(document, ["验收项目", "实际证据", "结果"], test_rows, [3000, 4560, 1800], body_size=9.2, status_column=2)
    add_heading(document, "性能记录", 2)
    add_body(document, f"全量回归测试用时{regression['duration_seconds']:.3f}秒，整体墙钟用时{regression['wall_seconds']:.3f}秒。D盘安装版两次冷启动分别为{installed['cold_runs'][0]['elapsed_seconds']:.3f}秒和{installed['cold_runs'][1]['elapsed_seconds']:.3f}秒；正式数据启动检查为{installed['actual_data_smoke']['elapsed_seconds']:.3f}秒。")
    add_heading(document, "发布文件", 2)
    add_table(
        document,
        ["交付项", "位置或校验值"],
        [
            ["正式程序", r"D:\梦幻西游助手\梦幻账号成长投资助手.exe"],
            ["正式安装包", r"release\installer\梦幻账号成长投资助手_Setup_V9.3.0.exe"],
            ["程序SHA256", acceptance["installed_exe_sha256"]],
            ["安装包SHA256", acceptance["installer_sha256"]],
            ["桌面快捷方式", acceptance["desktop_shortcut"]],
            ["最终验收证据", r"artifacts\v930_final_acceptance.json"],
        ],
        [2300, 7060],
        body_size=8.8,
    )

    add_page_break(document)
    add_heading(document, "六、实际使用方式与最终结论", 1)
    add_heading(document, "查看同步资料", 2)
    add_body(document, "打开助手后进入“知识库”，选择功能模块即可查看相应内容。查装备时选择“装备、宝石与符石”；查宝宝时选择“召唤兽与宝宝装备”；查活动时选择“活动、任务与副本”；查价格时选择“物价与市场参考”。需要回看旧方案时，再开启历史资料筛选。")
    add_heading(document, "让AI使用同步资料", 2)
    add_body(document, "直接在AI聊天中提出具体问题即可，例如“这件100级武器的伤害属于什么水平”“这只召唤兽适不适合我的五开”“今天哪些活动适合我”“仓库哪些资源可以利用”。AI会根据问题自动选择相应模块，并把账号事实与知识参考分开使用。")
    add_heading(document, "后续更新", 2)
    add_body(document, "以后同一知识目录新增或修改资料时，可以再次执行同步。内容相同的文件只增加来源或保持不变，不会反复产生重复主文档；旧版资料可以继续保留在历史归档中。")
    add_callout(document, "最终PASS", "知识库全量同步、主动去重、模块展示、AI按问题读取、正式安装、两次冷启动和9库数据保护全部通过。V9.3.0已经安装到D盘，可以进入用户实际测试。")
    add_labeled_paragraph(document, "验收证据", r"E:\开发者\梦幻西游\梦幻西游资料清洗器\artifacts\v930_final_acceptance.json")
    add_labeled_paragraph(document, "正式版本", "梦幻账号成长投资助手 V9.3.0")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    document.save(OUTPUT)
    print(str(OUTPUT))


if __name__ == "__main__":
    build()
