from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


PROJECT = Path(__file__).resolve().parents[1]
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_AI对话事实更新链路补全开发测试报告.docx"
SCREENSHOT = PROJECT / "artifacts" / "formal_ui_preview.png"

NAVY = "183B56"
BLUE = "2E74B5"
LIGHT_BLUE = "EAF2F8"
LIGHT_GRAY = "F2F4F7"
GREEN = "1B6E3C"
LIGHT_GREEN = "EAF6EE"
AMBER = "8A5A00"
LIGHT_AMBER = "FFF5D6"
RED = "9B1C1C"
WHITE = "FFFFFF"
BLACK = "111111"
MUTED = "5D6873"


def set_run_font(run, size: float | None = None, bold: bool | None = None, color: str | None = None, italic: bool | None = None):
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "微软雅黑")
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)
    if italic is not None:
        run.italic = italic


def set_cell_shading(cell, fill: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=90, start=120, bottom=90, end=120):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths_dxa: list[int], indent_dxa: int = 120):
    total = sum(widths_dxa)
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(indent_dxa))
    tbl_ind.set(qn("w:type"), "dxa")
    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")

    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            width = widths_dxa[min(idx, len(widths_dxa) - 1)]
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def add_table(doc, headers: list[str], rows: list[list[str]], widths_dxa: list[int], center_cols: set[int] | None = None):
    center_cols = center_cols or set()
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.autofit = False
    hdr = table.rows[0]
    set_repeat_table_header(hdr)
    for idx, text in enumerate(headers):
        cell = hdr.cells[idx]
        set_cell_shading(cell, LIGHT_GRAY)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(text)
        set_run_font(run, size=9.5, bold=True, color=NAVY)
    for row in rows:
        cells = table.add_row().cells
        for idx, value in enumerate(row):
            p = cells[idx].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if idx in center_cols else WD_ALIGN_PARAGRAPH.LEFT
            run = p.add_run(str(value))
            set_run_font(run, size=9.2, color=BLACK)
    set_table_geometry(table, widths_dxa)
    after = doc.add_paragraph()
    after.paragraph_format.space_after = Pt(2)
    return table


def add_callout(doc, title: str, body: str, fill: str = LIGHT_GREEN, title_color: str = GREEN):
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0)
    set_cell_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(title + "\n")
    set_run_font(r, size=11.5, bold=True, color=title_color)
    r = p.add_run(body)
    set_run_font(r, size=10.3, color=BLACK)
    set_table_geometry(table, [9360])
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_labeled_paragraph(doc, label: str, text: str, color: str = BLACK):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.line_spacing = 1.10
    r = p.add_run(label)
    set_run_font(r, size=10.5, bold=True, color=NAVY)
    r = p.add_run(text)
    set_run_font(r, size=10.5, color=color)
    return p


def add_step(doc, number: int, title: str, body: str):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.08)
    p.paragraph_format.first_line_indent = Inches(-0.08)
    p.paragraph_format.space_after = Pt(6)
    r = p.add_run(f"{number}. {title}  ")
    set_run_font(r, size=10.5, bold=True, color=BLUE)
    r = p.add_run(body)
    set_run_font(r, size=10.5, color=BLACK)


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    set_run_font(run, size=9, color=MUTED)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    paragraph._p.append(fld)
    run = paragraph.add_run(" 页")
    set_run_font(run, size=9, color=MUTED)


def configure_document(doc: Document):
    sec = doc.sections[0]
    sec.page_width = Inches(8.5)
    sec.page_height = Inches(11)
    sec.top_margin = Inches(0.82)
    sec.bottom_margin = Inches(0.82)
    sec.left_margin = Inches(0.9)
    sec.right_margin = Inches(0.9)
    sec.header_distance = Inches(0.38)
    sec.footer_distance = Inches(0.38)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor.from_string(BLACK)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 11.5, NAVY, 8, 4),
    ):
        style = doc.styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = sec.header.paragraphs[0]
    header.text = "梦幻账号成长投资助手  |  专项开发测试报告"
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    header.paragraph_format.space_after = Pt(0)
    for run in header.runs:
        set_run_font(run, size=8.5, color=MUTED)
    footer = sec.footer.paragraphs[0]
    add_page_number(footer)


def add_title_page(doc: Document):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(18)
    p.paragraph_format.space_after = Pt(6)
    r = p.add_run("开发测试报告")
    set_run_font(r, size=11, bold=True, color=BLUE)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run("梦幻账号成长投资助手\nAI对话事实更新链路补全")
    set_run_font(r, size=23, bold=True, color=NAVY)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(18)
    r = p.add_run("确定性识别 · 用户确认门 · 当前事实更新 · 历史与资产保护")
    set_run_font(r, size=12, color=MUTED)

    meta = [
        ("报告日期", "2026年8月12日"),
        ("开发范围", "仅补全AI聊天到既有实时更新服务的接线与安全能力"),
        ("正式环境", "data/production（业务事实只读验收）"),
        ("结论", "开发完成；自动化回归261/261通过；正式资产ID未变化"),
    ]
    for label, value in meta:
        add_labeled_paragraph(doc, f"{label}：", value)

    add_callout(
        doc,
        "最终结论：已完成专项补全",
        "AI聊天现在可以确定性识别账号事实变化，先展示旧值到新值的确认卡；只有用户点击“确认更新”后，才复用现有实时更新、当前事实、历史、血缘、资产状态和缓存刷新链路。正式桌面验收仅生成预览，未点击确认，因此没有修改任何正式账号事实。",
    )

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run("重要边界")
    set_run_font(r, size=11, bold=True, color=RED)
    add_labeled_paragraph(doc, "", "模型不具备直接写库权限；无明确数字、账号歧义、缺少关键字段时禁止生成可确认写入。未提及字段不会被清空。")


def build_report() -> Path:
    doc = Document()
    configure_document(doc)
    add_title_page(doc)

    doc.add_heading("1. 本次开发范围与复用原则", level=1)
    add_labeled_paragraph(doc, "原专项审计结论：", "B（部分实现）。独立“实时更新”页面已有主要写库链路，但AI聊天此前没有接线。")
    add_labeled_paragraph(doc, "本次策略：", "不新建第二套事实系统，不重复创建资产表、快照表或缓存系统；只新增CHAT_FACT_UPDATE路由、扩展既有解析器、复用确认预览和现有服务。")
    add_labeled_paragraph(doc, "未改变内容：", "正式账号事实体系、asset_id体系、历史快照、投资记录、价格记录、攻略知识库和AI分析优先级均保持兼容。")

    add_table(
        doc,
        ["模块", "复用/补全内容", "关键位置"],
        [
            ["AI聊天入口", "在普通顾问分析前增加确定性事实更新路由", "app.py：_handle_chat_fact_update"],
            ["事实解析", "扩展账号别名、多字段、装备/宝宝PATCH与REPLACE、纠错", "realtime_update.py：classify_chat_fact_update"],
            ["预览确认", "聊天内显示账号、当前快照、旧值→新值、确认/修改/取消", "app.py：聊天事实确认卡"],
            ["正式写入", "复用RealtimeUpdateService、Repository及V1同步", "realtime_update.py：confirm_user_chat"],
            ["血缘与恢复", "USER_CHAT审计字段、跨库备份、outbox、失败恢复", "database.py / repository.py"],
            ["缓存与界面", "确认后清理L1/L2/L3并刷新首页、账号、投资、市场", "advisor_chat.py / app.py"],
        ],
        [1700, 4560, 3100],
    )

    doc.add_heading("2. 完整调用链", level=1)
    steps = [
        ("问题路由", "用户输入先经过本地确定性CHAT_FACT_UPDATE分类；分析型问题继续进入原AI顾问。"),
        ("账号识别", "使用1至6号位、完整角色名和常用简称匹配；发生歧义时要求人工选择。"),
        ("字段提取", "仅解析白名单字段与明确数字，区分人物、修炼、装备、宝宝以及补充或替换。"),
        ("当前事实查询", "从当前确认快照读取人物、装备、宝宝、修炼，形成字段级差异。"),
        ("待确认对象", "在聊天页面生成确认卡；此阶段不写正式库。"),
        ("用户确认", "点击确认后才调用现有RealtimeUpdateService。取消则完全不写入。"),
        ("历史与资产同步", "生成新快照、current state、lineage、history；替换资产进入REPLACED并触发既有流转分析。"),
        ("缓存与界面刷新", "显式失效AI三层缓存并刷新首页与账号详情，下一次提问读取新事实。"),
    ]
    for idx, (title, body) in enumerate(steps, 1):
        add_step(doc, idx, title, body)

    doc.add_heading("3. 路由与账号识别", level=1)
    add_labeled_paragraph(doc, "路由优先级：", "CHAT_FACT_UPDATE位于普通AI分析之前；市场观察、分析提问和账号事实更新不会混用。")
    add_table(
        doc,
        ["识别方式", "已支持示例", "处理规则"],
        [
            ["号位", "1号、2号、3号、4号、5号、6号", "1至6号均可定位；5号允许更新但默认不参与战斗分析"],
            ["简称", "执念、龙V、飞梦、海城、曼歌、佳人", "与正式账号别名表匹配"],
            ["完整角色名", "执念莫有情、龙V傲云0003、飞梦e、海城苏娜美、曼歌引情ε、S礼VII佳人", "最高匹配权重"],
            ["歧义", "简称可能对应多个账号", "不猜测，显示账号下拉框让用户确认"],
        ],
        [1500, 3700, 4160],
    )

    doc.add_heading("4. 人物与修炼字段级PATCH", level=1)
    add_labeled_paragraph(doc, "多字段能力：", "同一句可以同时更新气血、防御、速度等多个字段；每个数字分别校验并形成差异。")
    add_labeled_paragraph(doc, "保留原则：", "只修改用户明确提供的字段。未提及的人物属性、修炼字段和其他资料原样保留。")
    add_labeled_paragraph(doc, "别名能力：", "攻修、法修、防修、抗法等常用表达映射到既有结构化字段。")

    doc.add_heading("5. 装备PATCH与REPLACE严格区分", level=1)
    add_table(
        doc,
        ["模式", "典型表达", "结果"],
        [
            ["PATCH/补充", "“2号项链补充灵力104，7锻舍利子”", "更新当前项链的灵力与宝石字段；名称、特技、套装等未提及字段保留"],
            ["REPLACE/替换", "“1号换100级武器，伤害380，命中450，四孔”", "新武器成为当前资产；旧武器进入REPLACED；保留全部旧历史"],
            ["安全拦截", "“换了一把很好的武器”", "缺少可验证数字，禁止生成可确认的正式装备替换"],
        ],
        [1700, 3600, 4060],
    )

    doc.add_heading("6. 宝宝PATCH与REPLACE", level=1)
    add_labeled_paragraph(doc, "替换主宠：", "支持等级、名称、攻击/防御/体力/法力/速度资质、成长、技能数量等明确数字。确认后新主宠成为当前，原主宠保留为历史或待分配资产。")
    add_labeled_paragraph(doc, "补充资料：", "仅补充当前宝宝字段时走PATCH，不创建重复宝宝，不清空已有技能和资质。")
    add_labeled_paragraph(doc, "资料不足：", "没有明确新值、宝宝名称或关键属性时，提示补充，不允许模型猜测。")

    doc.add_heading("7. 纠错机制", level=1)
    add_labeled_paragraph(doc, "未确认纠错：", "“刚才说错了”优先修正当前尚未确认候选，例如项链灵力104→90；最终只确认一次，不生成两个当前事实。")
    add_labeled_paragraph(doc, "已确认纠错：", "如果上一条已写入，则通过新的CORRECTION快照与历史事件修正，旧记录仍可追溯，禁止直接篡改历史。")

    doc.add_heading("8. USER_CHAT数据血缘与恢复", level=1)
    add_table(
        doc,
        ["记录项", "实现状态", "说明"],
        [
            ["来源类型", "已实现", "source_type=USER_CHAT"],
            ["原始文本", "已实现", "保存用户原话及内容哈希"],
            ["会话信息", "已实现", "conversation_id与session_id"],
            ["差异", "已实现", "字段级before/after与前后snapshot_id"],
            ["资产关联", "已实现", "涉及装备/宝宝时记录related_asset_ids"],
            ["恢复保护", "已实现", "outbox、跨库备份、异常自动恢复，防止半迁移状态"],
        ],
        [1800, 1500, 6060],
        {1},
    )

    doc.add_heading("9. 缓存刷新与立即可读", level=1)
    add_labeled_paragraph(doc, "L1：", "清理请求与检索结果缓存，旧账号摘要不再复用。")
    add_labeled_paragraph(doc, "L2：", "清理当前会话工作缓存和重复响应缓存。")
    add_labeled_paragraph(doc, "L3：", "清理账号长期摘要缓存；下一次AI上下文按新snapshot签名重建。")
    add_labeled_paragraph(doc, "界面刷新：", "首页、账号全景、投资、市场和分析状态同步刷新，避免数据库已更新但界面仍显示旧值。")

    doc.add_heading("10. 资产流转联动", level=1)
    add_labeled_paragraph(doc, "复用现有能力：", "没有新建资产生命周期系统。装备或宝宝替换确认后，既有asset_id继续使用；旧资产转为REPLACED并触发TeamAssetFlow分析。")
    add_labeled_paragraph(doc, "候选范围：", "扫描1、2、3、4、6号参战账号；5号辅助账号默认不进入战斗装备推荐。")
    add_labeled_paragraph(doc, "禁止行为：", "系统只生成转移、暂存或出售建议，不自动装备、不自动交易、不自动出售。")

    doc.add_heading("11. 六条原话专项验收", level=1)
    add_table(
        doc,
        ["序号", "用户原话", "识别结果", "验收"],
        [
            ["1", "2号龙V攻修已经8了。", "账号2号；攻修；旧值→8；PATCH", "通过"],
            ["2", "1号执念现在气血4200，防御1050，速度620。", "账号1号；3个人物字段；一次确认", "通过"],
            ["3", "1号换100级武器，伤害380，命中450，四孔。", "武器REPLACE；完整数字；旧资产流转", "通过"],
            ["4", "4号主宠换成120级吸血鬼，攻资1556，5技能。", "主宠REPLACE；等级/资质/技能数", "通过"],
            ["5", "2号项链补充灵力104，7锻舍利子。", "当前项链PATCH；未提及字段保留", "通过"],
            ["6", "刚才说错了，龙V项链不是灵104，是灵90。", "纠错104→90；未确认候选直接修正", "通过"],
        ],
        [650, 3650, 4110, 950],
        {0, 3},
    )

    doc.add_heading("12. 自动化测试结果", level=1)
    add_table(
        doc,
        ["测试范围", "数量", "结果", "覆盖重点"],
        [
            ["聊天事实服务专项", "9", "全部通过", "六原话、别名、多字段、PATCH/REPLACE、纠错、回滚"],
            ["聊天界面专项", "4", "全部通过", "预览/取消无写入、确认、缓存刷新、字段保留"],
            ["既有实时更新回归", "6", "全部通过", "原独立实时更新入口保持兼容"],
            ["全项目回归", "261", "261/261通过", "包含账号、AI、资产、WebView2、网页采集与广告处理"],
        ],
        [2500, 1000, 1500, 4360],
        {1, 2},
    )
    add_callout(doc, "回归结论", "最终完整测试运行：Ran 261 tests in 87.401s — OK。没有因本次接线破坏原有AI分析、资产生命周期、网页采集或正式数据读取能力。")

    doc.add_heading("13. 正式桌面入口验收", level=1)
    add_labeled_paragraph(doc, "快捷方式：", "C:\\Users\\Administrator\\Desktop\\梦幻账号成长投资助手.lnk")
    add_labeled_paragraph(doc, "启动链路：", "快捷方式调用start_account_manager.cmd，启动检查明确选择production正式数据环境。")
    add_labeled_paragraph(doc, "冷启动结果：", "从桌面正式入口启动成功，窗口标题显示“梦幻账号成长投资助手 · 正式数据”。")
    add_labeled_paragraph(doc, "只读验收：", "在AI助手输入“龙V攻修已经8了。”后，聊天窗口生成旧值→新值确认卡，显示“尚未写入”；未点击确认。")
    if SCREENSHOT.exists():
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(3)
        p.add_run().add_picture(str(SCREENSHOT), width=Inches(6.25))
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.paragraph_format.space_after = Pt(8)
        r = cap.add_run("图1  正式桌面入口：AI聊天已生成事实更新确认卡（尚未写入）")
        set_run_font(r, size=9, color=MUTED, italic=True)

    doc.add_heading("14. 正式9库完整性与业务数据保护", level=1)
    add_table(
        doc,
        ["数据库", "完整性", "业务表数量"],
        [
            ["主账号数据库", "ok", "58"],
            ["公式库", "ok", "3"],
            ["分析库", "ok", "52"],
            ["实时知识库", "ok", "19"],
            ["导入库", "ok", "6"],
            ["游戏规则库", "ok", "9"],
            ["等级生态库", "ok", "3"],
            ["资料分析库", "ok", "2"],
            ["资料库", "ok", "15"],
        ],
        [6200, 1300, 1860],
        {1, 2},
    )

    doc.add_heading("15. 正式主库开发前后关键记录对比", level=1)
    add_table(
        doc,
        ["检查项", "开发前", "开发后", "结论"],
        [
            ["账号档案", "7", "7", "不变"],
            ["快照", "82", "82", "正式验收未确认写入"],
            ["当前事实", "7", "7", "不变"],
            ["人物属性", "81", "81", "不变"],
            ["装备摘要", "320", "320", "不变"],
            ["宝宝摘要", "93", "93", "不变"],
            ["修炼记录", "77", "77", "不变"],
            ["投资记录", "8", "8", "不变"],
            ["实时更新审计", "0", "0", "预览未写入"],
            ["待恢复outbox", "0", "0", "无中断事务"],
            ["资产ID", "50", "50", "集合哈希完全一致"],
            ["资产状态", "43当前/7替换", "43当前/7替换", "完全一致"],
        ],
        [3100, 1900, 1900, 2460],
        {1, 2},
    )
    add_callout(
        doc,
        "资产ID专项核验通过",
        "当前50个asset_id与2026-08-12 14:01:33开发前整套备份逐项比较，排序集合SHA-256均为726cc4838bdff641fae30b60d7eabf9caf6534e6f06263e47e02cc5d43109668。没有新增、删除或改写正式资产ID。",
    )

    doc.add_heading("16. 安全结论与用户验收建议", level=1)
    add_labeled_paragraph(doc, "已完成：", "AI聊天到正式事实更新的入口、解析、差异预览、确认、写库、历史、血缘、资产、缓存和恢复链路已经接通。")
    add_labeled_paragraph(doc, "仍需用户真实验收：", "本次正式环境只验证到确认卡，不替用户点击确认。用户可在软件中选择一条真实且愿意更新的数据，核对预览后点击确认，再检查账号页与下一次AI回答。")
    add_labeled_paragraph(doc, "关机状态：", "全部关机命令已取消；本次没有执行关机。")
    add_labeled_paragraph(doc, "后续排队任务：", "“威海卫个人行情库与智能捡漏决策系统”已登记为QUEUED，本次未启动开发，不影响当前交付。")

    doc.add_heading("17. 交付清单", level=1)
    add_table(
        doc,
        ["交付项", "状态"],
        [
            ["AI聊天事实更新代码", "完成"],
            ["六原话与账号别名隔离测试", "完成"],
            ["字段级PATCH/REPLACE/纠错", "完成"],
            ["USER_CHAT血缘、outbox与失败恢复", "完成"],
            ["完整回归261项", "全部通过"],
            ["正式9库完整性", "全部ok"],
            ["正式50个资产ID保护", "逐项一致"],
            ["桌面正式入口只读验收", "成功"],
        ],
        [7000, 2360],
        {1},
    )

    doc.core_properties.title = "梦幻账号成长投资助手_AI对话事实更新链路补全开发测试报告"
    doc.core_properties.subject = "AI聊天账号事实更新链路专项开发与安全验收"
    doc.core_properties.author = "Codex"
    doc.core_properties.keywords = "梦幻西游, AI对话, 账号事实, USER_CHAT, 资产保护, 测试报告"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build_report())
