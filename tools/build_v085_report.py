from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


DESKTOP = Path.home() / "Desktop"
OUTPUT = DESKTOP / "梦幻账号成长投资助手_V0.8.5开发测试报告_2026-08-11.docx"
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
MUTED = "5B6570"
LIGHT = "F2F4F7"
GREEN = "EAF4EE"
GOLD = "FFF3CD"
RED = "FCE8E6"
TABLE_WIDTH = 9360
TABLE_INDENT = 120


def set_run_font(run, size=11, bold=False, color="000000", name="Microsoft YaHei UI"):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def shade_cell(cell, fill):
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
    for tag, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths):
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(TABLE_INDENT))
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
        for idx, cell in enumerate(row.cells):
            tc_w = cell._tc.get_or_add_tcPr().find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                cell._tc.get_or_add_tcPr().append(tc_w)
            tc_w.set(qn("w:w"), str(widths[idx]))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_cell_text(cell, text, *, bold=False, color="000000", size=9.5):
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.05
    set_run_font(p.add_run(str(text)), size=size, bold=bold, color=color)


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = tr_pr.find(qn("w:tblHeader"))
    if tbl_header is None:
        tbl_header = OxmlElement("w:tblHeader")
        tr_pr.append(tbl_header)
    tbl_header.set(qn("w:val"), "true")


def add_table(doc, headers, rows, widths, *, status_col=None):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    set_table_geometry(table, widths)
    for idx, header in enumerate(headers):
        shade_cell(table.rows[0].cells[idx], LIGHT)
        set_cell_text(table.rows[0].cells[idx], header, bold=True, color=DARK_BLUE)
        table.rows[0].cells[idx].paragraphs[0].paragraph_format.keep_with_next = True
    set_repeat_table_header(table.rows[0])
    for row in rows:
        cells = table.add_row().cells
        for idx, value in enumerate(row):
            if status_col is not None and idx == status_col:
                fill = GREEN if "通过" in str(value) or "完成" in str(value) or "一致" in str(value) else GOLD
                shade_cell(cells[idx], fill)
            set_cell_text(cells[idx], value)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.add_run(text)
    return p


def add_body(doc, text, *, bold_prefix=None, color="000000"):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.10
    if bold_prefix and text.startswith(bold_prefix):
        set_run_font(p.add_run(bold_prefix), bold=True, color=color)
        set_run_font(p.add_run(text[len(bold_prefix):]), color=color)
    else:
        set_run_font(p.add_run(text), color=color)
    return p


def add_callout(doc, title, text, fill=GREEN):
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [TABLE_WIDTH])
    shade_cell(table.cell(0, 0), fill)
    cell = table.cell(0, 0)
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    set_run_font(p.add_run(title), size=11, bold=True, color=DARK_BLUE)
    p2 = cell.add_paragraph()
    p2.paragraph_format.space_after = Pt(0)
    p2.paragraph_format.line_spacing = 1.10
    set_run_font(p2.add_run(text), size=10.5)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    set_run_font(run, size=9, color=MUTED)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    paragraph._p.append(fld)
    run2 = paragraph.add_run(" 页")
    set_run_font(run2, size=9, color=MUTED)


def setup_styles(doc):
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei UI"
    normal._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    normal.font.size = Pt(11)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    heading_tokens = {
        "Heading 1": (16, BLUE, 16, 8),
        "Heading 2": (13, BLUE, 12, 6),
        "Heading 3": (12, DARK_BLUE, 8, 4),
    }
    for name, (size, color, before, after) in heading_tokens.items():
        style = styles[name]
        style.font.name = "Microsoft YaHei UI"
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run_font(header.add_run("梦幻账号成长投资助手  ·  V0.8.5 开发测试报告"), size=9, color=MUTED)
    p_pr = header._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), "D7DBE2")
    p_bdr.append(bottom)
    p_pr.append(p_bdr)
    add_page_number(section.footer.paragraphs[0])


def build():
    doc = Document()
    setup_styles(doc)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(16)
    p.paragraph_format.space_after = Pt(4)
    set_run_font(p.add_run("开发测试报告"), size=23, bold=True, color="000000")
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(14)
    set_run_font(p.add_run("梦幻账号成长投资助手 V0.8.5"), size=15, color=DARK_BLUE)

    metadata = [
        ("版本", "V0.8.5"),
        ("完成日期", "2026年8月11日"),
        ("开发路径", r"E:\开发者\梦幻西游\梦幻西游资料清洗器"),
        ("监控路径", r"E:\开发者\梦幻西游\威海卫"),
        ("验收结果", "通过；168项完整回归全部成功"),
    ]
    for label, value in metadata:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        set_run_font(p.add_run(f"{label}："), bold=True)
        set_run_font(p.add_run(value))
    rule = doc.add_paragraph()
    p_pr = rule._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "14")
    bottom.set(qn("w:color"), BLUE)
    p_bdr.append(bottom)
    p_pr.append(p_bdr)
    rule.paragraph_format.space_after = Pt(12)

    add_callout(
        doc,
        "最终结论",
        "V0.8.5 已完成开发并通过验收。AI在回答前会检查威海卫资料变化；装备替换可形成不可覆盖快照并把旧资产转入团队资产池；游戏规则、网页候选与账号事实分别存放；未经审核的网页资料不能进入正式AI上下文。",
    )

    add_heading(doc, "一、完成范围", 1)
    rows = [
        ("实时知识同步", "扫描时间与内容指纹；变化后解析、数字提取、去重、冲突检查、版本保存", "完成"),
        ("当前事实管理", "最新确认版本为当前；历史版本永久保留；AI回答前强制同步", "完成"),
        ("团队资产流转", "当前使用、闲置、推荐分配、待出售、已出售；保留事件历史", "完成"),
        ("游戏规则库", "角色、性别、武器类型、60—120级重点武器、男女装备限制", "完成"),
        ("知识学习管理", "待审核、已确认、已废弃；去重与多来源保存", "完成"),
        ("网页知识读取", "正文、标题、发布时间、网址、网站、读取时间、摘要和指纹", "完成"),
        ("AI安全联动", "规则优先、来源校验、资料不足拒绝、禁止旧缓存和未审核网页知识", "完成"),
        ("界面入口", "资料中心新增实时知识、网页学习、知识审核和团队资产页面", "完成"),
    ]
    add_table(doc, ("模块", "交付内容", "状态"), rows, (1800, 6260, 1300), status_col=2)

    add_heading(doc, "二、软件结构与数据隔离", 1)
    add_body(doc, "本次新增两个独立数据库，不把公共规则、网页候选或同步日志混入账号事实库。正式环境位于 data/production，测试环境位于 data/test，备份与测试清理会自动覆盖新增数据库。")
    db_rows = [
        ("账号事实库", "账号、快照、装备、宝宝、修炼、资源、投资", "用户事实；最高优先级"),
        ("实时知识库", "同步批次、文件版本、冲突、团队资产、网页来源、知识候选", "V0.8.5新增；独立"),
        ("游戏规则库", "角色、武器、装备限制、审核变更记录", "V0.8.5新增；独立"),
        ("攻略资料库", "866份攻略、个人资料、DeepSeek历史方案", "历史方案仅参考"),
        ("分析库", "价格、市场观察、模型配置、分析、任务", "既有结构继续使用"),
    ]
    add_table(doc, ("数据层", "主要内容", "保护规则"), db_rows, (1850, 5010, 2500))

    add_heading(doc, "三、实时知识同步设计", 1)
    sync_rows = [
        ("检测", "每30秒后台检查；AI对话和正式分析前再次强制检查"),
        ("识别", "支持威海卫目录内现有文档格式；按账号事实、价格、仓库、辅助资料分流"),
        ("事实更新", "高置信度账号匹配写入新的ACCOUNT_FACT快照；旧快照不修改"),
        ("价格分流", "摆摊观察记为B级、历史估值记为C级、预算记为D级；D级不参与购买判断"),
        ("异常处理", "解析失败保存错误与失败版本，下次可重试；同步失败会阻止AI使用旧缓存回答"),
        ("删除处理", "源文件缺失只标记MISSING，不删除历史快照和来源记录"),
    ]
    add_table(doc, ("步骤", "执行规则"), sync_rows, (1750, 7610))

    add_heading(doc, "四、团队资产智能流转", 1)
    add_body(doc, "用户确认更换装备或宝宝后，新物品成为当前使用资产，旧物品转入闲置资产池。系统只生成分配或出售建议，不自动执行分配、出售、投资或账号修改。")
    flow_rows = [
        ("合法使用", "先查游戏规则；不合法直接禁止推荐"),
        ("角色匹配", "只比较1、2、3、4、6号参战账号；辅助号不参与战斗适配"),
        ("数字提升", "候选与当前装备存在同名数字字段时才计算差值；缺失显示资料不足"),
        ("资金与价值", "比较游戏币成本、当前流动资金、自用提升与出售价值"),
        ("状态确认", "推荐分配、标记待出售、确认已出售均形成资产事件，需用户操作"),
    ]
    add_table(doc, ("判断层", "规则"), flow_rows, (1900, 7460))

    add_heading(doc, "五、游戏规则知识库", 1)
    add_callout(
        doc,
        "规则优先级",
        "游戏规则 > 当前账号事实 > 数字属性 > 攻略知识 > 历史AI方案 > 模型推理。角色造型、性别或规则缺失时，返回“当前资料不足，无法确定”。",
        fill=GOLD,
    )
    rule_rows = [
        ("角色规则", "18", "角色名称、种族、性别"),
        ("武器类型", "13", "含刀、剑、枪、扇、飘带、鞭、爪、环圈、法杖、魔棒、锤、斧钺、双短剑"),
        ("武器目录", "117", "覆盖60、70、80级和90—150级命名记录；重点支持60—120级判断"),
        ("装备限制", "9", "男衣、女衣、铠甲、头盔、发钗及通用装备"),
    ]
    add_table(doc, ("规则类别", "数量", "内容"), rule_rows, (1900, 1000, 6460))
    add_body(doc, "初始规则来源：梦幻西游电脑版官方网站“武器”资料页 https://xyq.163.com/introduce/dj004.html 。网页或AI收集的新规则不会直接覆盖核心规则，必须形成结构化候选并由用户确认。")

    add_heading(doc, "六、网页读取与知识审核", 1)
    web_rows = [
        ("允许", "公开HTTP/HTTPS网页；官方网站、攻略站、资料站"),
        ("安全限制", "拒绝本机、局域网、保留地址、带账号密码的网址；只读文字内容；最大2MB；15秒超时"),
        ("提取", "标题、正文、发布时间、最终网址、网站名、读取时间、摘要、内容指纹"),
        ("去重", "相同标题与正文归为一个候选；多次读取只增加来源/重复次数，不增加AI权重"),
        ("审核", "待审核内容不能被AI正式引用；确认后进入已审核上下文；废弃后不再使用"),
        ("禁止", "网页内容不能修改账号属性、装备、宝宝、投资记录或当前快照"),
    ]
    add_table(doc, ("环节", "规则"), web_rows, (1750, 7610))
    add_body(doc, "真实网页读取验证：官方页面返回HTTP 200，成功提取正文2918字，标题、网站名和内容哈希均生成正常。")

    add_heading(doc, "七、AI回答安全规则", 1)
    safety_rows = [
        ("回答前", "检查资料更新时间并同步；读取当前事实、规则、攻略、价格、投资与已审核公共知识"),
        ("装备适配", "先通过角色武器和性别限制；BLOCKED不得推荐，UNKNOWN不得给确定结论"),
        ("事实与推理", "事实必须有snapshot_id、document_id、price_record_id、investment_id或规则/候选来源"),
        ("价格", "游戏币优先；A级成交优先，B级观察次之，C级估值仅参考，D级预算排除"),
        ("输出", "强制包含【结论】【依据】【分析】【风险】【建议】"),
        ("不足", "缺关键数据时返回“当前资料不足，无法确定”，禁止猜数字、属性、价格和收益"),
    ]
    add_table(doc, ("检查点", "约束"), safety_rows, (1750, 7610))

    add_heading(doc, "八、12项专项验收结果", 1)
    test_rows = [
        ("1", "实时文件更新", "修改事实文件后生成新快照；旧快照保留", "通过"),
        ("2", "AI读取最新资料", "AI_PRE_ANSWER同步触发并读取最新速度数字", "通过"),
        ("3", "装备替换", "确认后生成新snapshot_id", "通过"),
        ("4", "旧装备资产流转", "旧鞋进入IDLE；新鞋进入CURRENT_USE", "通过"),
        ("5", "角色武器限制", "飞燕女使用剑被BLOCKED并返回规则来源", "通过"),
        ("6", "男女装备限制", "男性角色使用女衣被BLOCKED", "通过"),
        ("7", "网页读取", "公开网页生成PENDING候选，未直接进入AI上下文", "通过"),
        ("8", "知识审核", "人工确认后状态变为CONFIRMED", "通过"),
        ("9", "重复知识过滤", "同页重复读取只保留一个候选", "通过"),
        ("10", "AI回答来源检查", "规则与已确认候选进入允许来源集合", "通过"),
        ("11", "不覆盖账号事实", "审核网页知识前后snapshot_id保持一致", "通过"),
        ("12", "历史版本保护", "实时更新快照成为当前，事实基线仍可查看", "通过"),
    ]
    add_table(doc, ("序号", "项目", "验证结果", "状态"), test_rows, (600, 1900, 5560, 1300), status_col=3)

    add_heading(doc, "九、完整回归与界面验证", 1)
    qa_rows = [
        ("Python编译", "src和正式启动入口全部通过", "通过"),
        ("完整自动测试", "168项测试，0失败，耗时约34.6秒", "通过"),
        ("界面启动", "测试沙盒1280×900窗口成功创建并关闭", "通过"),
        ("启动检查", "Python、依赖、旧数据库、V0.8.5模块检查正常", "通过"),
        ("规则库初始化", "18角色、13武器类型、117武器、9装备限制", "通过"),
        ("正式数据保护", "5个既有正式数据库SHA-256与保护基线一致", "通过"),
    ]
    add_table(doc, ("检查", "结果", "状态"), qa_rows, (1900, 6160, 1300), status_col=2)

    add_heading(doc, "十、正式数据保护证据", 1)
    hash_rows = [
        ("账号库", "C9A72910…F671F51", "一致"),
        ("导入库", "5C7A0067…DE0C4", "一致"),
        ("分析库", "D4723369…C2980", "一致"),
        ("资料分析库", "7A00E077…8772A", "一致"),
        ("资料库", "EBDEE1ED…D0F99", "一致"),
    ]
    add_table(doc, ("正式数据库", "SHA-256摘要", "结果"), hash_rows, (2500, 4560, 2300), status_col=2)
    add_body(doc, "本轮真实文件同步测试写入的是 data/test 或临时数据库。正式版首次启动时会在 data/production 自动创建独立的实时知识库和游戏规则库；不会删除、移动或覆盖上述5个既有数据库。")

    add_heading(doc, "十一、关键修复记录", 1)
    fix_rows = [
        ("异常文件重试", "修复失败来源被误标为已同步、导致下次跳过的问题"),
        ("身份字段兼容", "旧数据缺少性别/角色造型时保存空值，不触发NOT NULL错误"),
        ("无效价格", "价格为0或无法解析的行跳过，不再中断整份文件同步"),
        ("冲突归属", "冲突状态按单文件计算，避免前一文件冲突污染后续文件"),
        ("数据库连接", "实时库与规则库连接显式提交、回滚并关闭，消除Windows文件占用"),
        ("市场适配", "非法或资料不完整的账号从购买推荐候选中排除"),
        ("资产审计", "推荐、待出售和已出售状态写入不可覆盖资产事件"),
    ]
    add_table(doc, ("修复项", "结果"), fix_rows, (2200, 7160))

    add_heading(doc, "十二、使用说明", 1)
    use_rows = [
        ("自动同步", "正常启动正式版；后台每30秒检查一次，AI回答前还会强制检查"),
        ("手动同步", "资料 → 实时知识与网页学习 → 立即检查并同步"),
        ("网页学习", "粘贴公开网址 → 选择目标库 → 读取并生成候选 → 核对来源 → 确认或废弃"),
        ("团队资产", "账号实时更新确认后查看资产池；可分析去向、标记待出售或确认已出售"),
        ("规则不足", "补充角色造型/性别或提交规则网址；未经确认的新规则不会参与判断"),
    ]
    add_table(doc, ("场景", "操作"), use_rows, (1800, 7560))

    add_heading(doc, "十三、边界与说明", 1)
    add_body(doc, "本版本不进行无人值守互联网爬取，只读取用户主动提供的网址；不读取游戏客户端，不执行OCR，不自动交易，不自动出售，不自动修改账号事实。")
    add_body(doc, "自动同步仅面向用户指定的本地威海卫资料目录。高置信度的账号事实变化会生成新快照；无法匹配或解析失败时保留冲突/错误记录，并阻止AI使用旧缓存给出正式回答。")
    add_body(doc, "本次未使用真实API Key，也未产生付费模型调用；模型接口、提示规则、来源校验和失败拦截由完整回归测试覆盖。")

    add_callout(
        doc,
        "交付状态：可用",
        "V0.8.5代码、界面、启动入口、数据环境、专项测试和完整回归均已完成。下一次从桌面启动正式版时，新独立数据库会自动初始化，并开始监控威海卫资料。",
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
