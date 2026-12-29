from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
QA = ROOT / ".qa"

REGION_REPORT = REPORTS / "网页区域读取真实范围修复测试报告.docx"
GUIDE_CENTER_REPORT = REPORTS / "梦幻账号成长投资助手_智能攻略中心与账号适配分析系统开发测试报告.docx"
CANDIDATE_REPORT = REPORTS / "梦幻账号成长投资助手_网页知识候选管理与布局优化报告.docx"
DECISION_REPORT = REPORTS / "梦幻账号成长投资助手_攻略智能理解与AI决策分析引擎开发测试报告.docx"

NAVY = "183B56"
BLUE = "2E74B5"
MUTED = "5D6873"
LIGHT_BLUE = "EAF2F8"
LIGHT_GRAY = "F2F4F7"
LIGHT_GREEN = "EAF6EE"
GREEN = "1B6E3C"
AMBER = "8A5A00"
LIGHT_AMBER = "FFF5D6"
BLACK = "111111"


def set_font(run, *, size=None, bold=None, color=None, italic=None):
    run.font.name = "Calibri"
    rpr = run._element.get_or_add_rPr()
    rpr.rFonts.set(qn("w:ascii"), "Calibri")
    rpr.rFonts.set(qn("w:hAnsi"), "Calibri")
    rpr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)
    if italic is not None:
        run.italic = italic


def set_cell_margins(cell, top=90, start=120, bottom=90, end=120):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.find(qn("w:tcMar"))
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


def set_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    node = tc_pr.find(qn("w:shd"))
    if node is None:
        node = OxmlElement("w:shd")
        tc_pr.append(node)
    node.set(qn("w:fill"), fill)


def set_table_geometry(table, widths, indent=120):
    total = sum(widths)
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    for tag, value in (("tblW", total), ("tblInd", indent)):
        node = tbl_pr.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tbl_pr.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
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
            width = widths[min(index, len(widths) - 1)]
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    node = OxmlElement("w:tblHeader")
    node.set(qn("w:val"), "true")
    tr_pr.append(node)


def configure(doc: Document, running_label: str):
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
    normal.font.color.rgb = RGBColor.from_string(BLACK)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, NAVY, 8, 4),
    ):
        style = doc.styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
    header = section.header.paragraphs[0]
    header.text = running_label
    for run in header.runs:
        set_font(run, size=8.5, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = footer.add_run("梦幻账号成长投资助手 · 2026-08-14")
    set_font(run, size=8.5, color=MUTED)


def add_title(doc: Document, title: str, subtitle: str, *, title_size: float = 23):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(18)
    p.paragraph_format.space_after = Pt(5)
    run = p.add_run("开发与测试报告")
    set_font(run, size=11, bold=True, color=BLUE)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    run = p.add_run(title)
    set_font(run, size=title_size, bold=True, color=NAVY)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(16)
    run = p.add_run(subtitle)
    set_font(run, size=11.5, color=MUTED)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(10)
    run = p.add_run("版本：V1.1 / V1.2增量优化    日期：2026-08-14    环境：Windows 10 / Python 3.12 / WebView2 150")
    set_font(run, size=9.5, color=MUTED)


def add_callout(doc: Document, title: str, body: str, *, fill=LIGHT_GREEN, color=GREEN):
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0)
    set_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(title + "\n")
    set_font(r, size=11.5, bold=True, color=color)
    r = p.add_run(body)
    set_font(r, size=10.2, color=BLACK)
    set_table_geometry(table, [9360])
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_bullet(doc: Document, text: str):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.10
    set_font(p.add_run(text), size=10.5, color=BLACK)


def add_labeled(doc: Document, label: str, value: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(5)
    r = p.add_run(label)
    set_font(r, size=10.5, bold=True, color=NAVY)
    set_font(p.add_run(value), size=10.5, color=BLACK)


def add_table(doc: Document, headers, rows, widths, center_cols=()):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    repeat_header(table.rows[0])
    for index, value in enumerate(headers):
        cell = table.rows[0].cells[index]
        set_shading(cell, LIGHT_GRAY)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        set_font(p.add_run(str(value)), size=9.5, bold=True, color=NAVY)
    for values in rows:
        cells = table.add_row().cells
        for index, value in enumerate(values):
            p = cells[index].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if index in center_cols else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            set_font(p.add_run(str(value)), size=9.2, color=BLACK)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)
    return table


def add_figure(doc: Document, path: Path, caption: str):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Inches(6.3))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    set_font(p.add_run(caption), size=9, italic=True, color=MUTED)


def build_region_report():
    doc = Document()
    configure(doc, "网页区域读取真实范围修复测试报告")
    add_title(doc, "网页区域读取真实范围修复测试报告", "区域读取只处理用户框选范围，不再静默退化为整页正文")
    add_callout(
        doc,
        "验收结论：通过",
        "区域坐标、命中DOM节点、原始采集内容与最终AI输入已建立一一对应。DOM定位失败时只对框选截图执行OCR；任何区域读取都禁止回退到document.body全文。",
    )
    doc.add_heading("1. 原问题与根因", level=1)
    add_bullet(doc, "旧流程在共同父节点过宽或DOM定位不足时，可能继续使用页面body文本，导致区域读取与整页读取相同。")
    add_bullet(doc, "右侧预览过去缺少原始选择文本和定位诊断，无法判断真正送入AI的是区域还是全文。")
    add_bullet(doc, "iframe与动态内容缺少明确的同源DOM路径和跨源OCR降级标记。")

    doc.add_heading("2. 修复后的真实调用链", level=1)
    add_table(
        doc,
        ["阶段", "现在的处理", "保护规则"],
        [
            ["框选", "保存x、y、width、height页面坐标", "坐标缺失即拒绝区域采集"],
            ["DOM定位", "枚举与框选矩形实际相交的节点", "不以body/宽泛祖先全文替代"],
            ["文本提取", "形成raw_selected_text", "REGION_DOM_EXACT才可直接进入AI"],
            ["iframe", "同源进入frame读取；跨源记录错误", "跨源只允许框选截图OCR"],
            ["OCR兜底", "裁剪框选矩形后识别", "不得读取框外像素和页面全文"],
            ["AI整理", "输入与原始区域文本一致", "预览同时显示原文、AI整理和诊断"],
        ],
        [1300, 4260, 3800],
    )

    doc.add_heading("3. 梦幻官网实机验证", level=1)
    add_labeled(doc, "召唤兽资料页：", "https://xyq.163.com/introduce/zhs006.html；整页1224字，资质框选区域106字、命中11个节点。")
    add_labeled(doc, "召唤兽技能页：", "https://xyq.163.com/zhs006_2.html；整页3093字，技能框选区域149字、命中6个节点。")
    add_labeled(doc, "关键结果：", "框选技能区域的AI输入与raw_selected_text完全一致，且不包含框外全文；两次区域结果与整页结果均不同。")
    add_figure(
        doc,
        QA / "region_official_20260814" / "official_region_result.png",
        "实机截图：左侧为真实梦幻官网，右侧显示框选坐标、REGION_DOM_EXACT、命中节点、原始区域内容和AI输入",
    )

    doc.add_heading("4. 自动化与回归", level=1)
    add_table(
        doc,
        ["测试范围", "结果", "说明"],
        [
            ["区域/宿主/兼容专项", "18/18通过", "精确区域、同源iframe、跨源OCR、整页与区域差异"],
            ["全项目回归", "351/351通过", "包含浏览器、采集、知识、账号、AI、资产与UI"],
            ["发布版测试沙盒", "2/2通过", "数据烟雾测试与UI冷启动退出码均为0"],
            ["正式数据库完整性", "9/9正常", "只读integrity_check全部为ok"],
        ],
        [3000, 1700, 4660],
        center_cols=(1,),
    )
    doc.add_heading("5. 修改文件", level=1)
    for name in (
        "web_capture_scripts.py：区域DOM节点、iframe与精确选择文本",
        "webview2_host.py：坐标传递、区域截图与无全文降级",
        "web_browser_ui.py：后台OCR、预览诊断与失败提示",
        "web_capture.py：范围验证、AI输入约束和持久截图绑定",
    ):
        add_bullet(doc, name)
    add_callout(doc, "数据安全", "本修复仅涉及浏览器采集与候选预览。未修改账号事实、资产ID、投资、价格、正式知识内容或业务数据库结构。", fill=LIGHT_BLUE, color=BLUE)
    doc.save(REGION_REPORT)


def build_guide_center_report():
    doc = Document()
    configure(doc, "智能攻略中心与账号适配分析系统开发测试报告")
    add_title(
        doc,
        "智能攻略中心与账号适配分析系统开发测试报告",
        "攻略从“全文堆叠”升级为可检索、可收藏、按账号动态适配的智能中心",
        title_size=20.5,
    )
    add_callout(doc, "交付结论：完成", "攻略一级入口、标题/正文/标签/分类检索、元数据快速列表、详情懒加载、收藏、账号适配度、差距和成长路线联动均已接入现有数据库与导航。")
    doc.add_heading("1. 页面与使用体验", level=1)
    add_bullet(doc, "顶部提供搜索、我的常用攻略和全部分类；目录卡片只加载标题、分类、等级和来源，不加载正文。")
    add_bullet(doc, "打开详情时才读取正文、标题层级、来源和document_id，避免866+攻略在切换导航时全部载入。")
    add_bullet(doc, "收藏状态保存在现有实时知识库中；不复制攻略正文，不制造重复知识。")
    add_figure(doc, QA / "guide_center_20260814" / "guide_center.png", "隔离测试环境中的智能攻略中心：三篇109攻略按分类展示，页面一次打开即可看清")

    doc.add_heading("2. 动态账号适配", level=1)
    add_table(
        doc,
        ["输入", "判断内容", "输出"],
        [
            ["当前五开最新快照", "等级、角色、装备、宝宝、修炼、完整度", "账号事实摘要与数据缺口"],
            ["攻略元数据与正文", "适用等级、玩法、难度、条件和限制", "适配分数、适配等级和不适用原因"],
            ["事实与攻略差距", "当前值和攻略要求", "装备/宝宝/修炼的培养方向"],
            ["缓存签名", "snapshot、攻略hash、规则版本", "事实或攻略变化后自动失效"],
        ],
        [2200, 3900, 3260],
    )
    add_labeled(doc, "5号辅助账号：", "保留仓库、摆摊、价格与变现分析，不生成战斗装备、宝宝和修炼建议。")
    add_labeled(doc, "等级边界：", "109账号只优先匹配109生态攻略；不自动推理到110、120等非成熟目标阶段。")

    doc.add_heading("3. 性能与测试", level=1)
    add_table(
        doc,
        ["检查项", "结果", "说明"],
        [
            ["列表不加载正文", "通过", "搜索只读元数据，详情按需加载"],
            ["简单/挑战攻略适配差异", "通过", "挑战攻略在资料不足时明确列出缺口"],
            ["账号更新刷新适配", "通过", "snapshot签名变化后重算"],
            ["攻略更新刷新适配", "通过", "文档hash变化后重算"],
            ["收藏持久化", "通过", "重启服务后收藏仍存在"],
            ["攻略中心+决策引擎专项", "11/11通过", "含动态差距和多攻略融合"],
            ["全项目回归", "351/351通过", "无旧功能回归失败"],
        ],
        [3300, 1500, 4560],
        center_cols=(1,),
    )
    doc.add_heading("4. 数据安全", level=1)
    add_bullet(doc, "不修改攻略原文件；同步只更新索引与来源关系。")
    add_bullet(doc, "攻略只能作为分析依据，不能覆盖当前账号人物、装备、宝宝、修炼和资源事实。")
    add_bullet(doc, "适配结果属于派生缓存；账号事实变化后重新计算，不反向写入正式事实。")
    add_callout(doc, "最终效果", "普通用户进入攻略页即可搜索、收藏和查看适配结果；AI可读取同一份结构化攻略依据，不再要求用户手动整理攻略或逐页查找。", fill=LIGHT_BLUE, color=BLUE)
    doc.save(GUIDE_CENTER_REPORT)


def build_candidate_report():
    doc = Document()
    configure(doc, "网页知识候选管理与布局优化报告")
    add_title(doc, "网页知识候选管理与布局优化报告", "审核按钮全部进入顶部工具栏；历史一句话碎片可软删除或整篇合并")
    add_callout(doc, "交付结论：完成", "候选页已支持搜索、状态筛选、分页、全选、批量审核、仅保存参考、拒绝、软删除和合并主文档；操作始终可见，不再被窗口高度截断。")
    doc.add_heading("1. 布局修改", level=1)
    add_figure(doc, QA / "guide_center_20260814" / "candidate_management.png", "隔离测试环境中的网址与网页知识候选页：审核、删除、合并、查看与编辑按钮均位于列表顶部")
    add_bullet(doc, "取消右侧纵向按钮栏；操作按钮按功能分组横向排列。")
    add_bullet(doc, "候选列表采用单一滚动区域，并提供上一页、下一页和总数显示。")
    add_bullet(doc, "窗口缩放不再依赖固定高度，候选按钮不随数据量增加而被截断。")

    doc.add_heading("2. 删除、合并与状态", level=1)
    add_table(
        doc,
        ["能力", "实现", "审计保护"],
        [
            ["单条/批量/全选删除", "状态改为DELETED", "保存删除时间、原因和操作用户"],
            ["同文章碎片识别", "按URL、capture_id、来源与文章聚类", "跨来源内容禁止误合并"],
            ["合并为主文档", "生成1个WHOLE_DOCUMENT和内部Chunks", "原碎片转MIGRATED，不物理删除"],
            ["整篇审核", "主文档一次确认", "内部Chunk继承主文档状态"],
            ["仅保存参考", "保留为参考候选", "不升级为正式规则或账号事实"],
        ],
        [2200, 3300, 3860],
    )
    add_labeled(doc, "候选状态：", "PENDING、CONFIRMED、REJECTED、DELETED、MIGRATED、MERGED_PREVIEW。")
    add_labeled(doc, "知识粒度：", "用户审核的是整篇主知识文档；检索时使用内部Chunk，不再把每句话当作一条候选。")

    doc.add_heading("3. 测试结果", level=1)
    add_table(
        doc,
        ["测试", "结果", "验证点"],
        [
            ["11条碎片软删除", "通过", "数据库仍保留11条，管理事件写入11条SOFT_DELETE"],
            ["11条碎片合并", "通过", "生成1篇主文档、11个内部Chunk、碎片转MIGRATED"],
            ["整篇审核", "通过", "主文档CONFIRMED，所有Chunk继承确认状态"],
            ["跨来源误合并", "已拦截", "不同capture_id/来源不能合并"],
            ["搜索筛选分页", "通过", "分页无重叠，状态与关键词均生效"],
            ["候选专项", "4/4通过", "软删除、合并、保护与分页"],
            ["全项目回归", "351/351通过", "正式功能未受影响"],
        ],
        [3100, 1600, 4660],
        center_cols=(1,),
    )
    doc.add_heading("4. 数据安全", level=1)
    add_bullet(doc, "所有删除均为软删除，审计记录永久保留。")
    add_bullet(doc, "候选管理只作用于实时知识库中的网页候选与知识文档。")
    add_bullet(doc, "不修改账号事实、装备、宝宝、资产、投资、价格或数据血缘。")
    add_callout(doc, "最终效果", "用户可以在一个页面完成整篇审核、参考保留、拒绝、删除和碎片合并；历史碎片得到治理，新采集继续按主文档+Chunk结构保存。", fill=LIGHT_BLUE, color=BLUE)
    doc.save(CANDIDATE_REPORT)


def build_decision_report():
    doc = Document()
    configure(doc, "攻略智能理解与AI决策分析引擎开发测试报告")
    add_title(doc, "攻略智能理解与AI决策分析引擎开发测试报告", "多篇同等级攻略融合为可追溯的决策依据，再结合最新账号事实生成个性化建议")
    add_callout(
        doc,
        "交付结论：完成",
        "AI不再依赖单篇攻略原文作答。系统会选择多篇同等级相关攻略，提取共识、分歧、条件、成本与禁忌，结合五开最新快照后，按“事实→知识→分析→建议”输出。",
    )

    doc.add_heading("1. 新增派生知识层", level=1)
    add_table(
        doc,
        ["表/组件", "用途", "是否修改事实"],
        [
            ["guide_understandings", "保存单篇攻略结构化理解和来源签名", "否"],
            ["guide_knowledge_relations", "保存攻略间主题、共识和冲突关系", "否"],
            ["guide_topic_summaries", "保存按等级/主题生成的紧凑摘要缓存", "否"],
            ["GuideDecisionEngine", "多攻略选择、融合、差距与建议编排", "只读账号事实"],
        ],
        [2700, 4160, 2500],
        center_cols=(2,),
    )
    add_labeled(doc, "数据库边界：", "三个表位于现有实时知识库，属于可重建的派生分析层；runtime schema由10升级为11，不改变账号核心数据库结构。")

    doc.add_heading("2. 单篇攻略智能理解", level=1)
    for item in (
        "主题、适用等级、适用门派、适用玩法和玩家类型。",
        "核心观点、推荐动作、理由、前置条件、例外和禁止事项。",
        "成本描述、适用场景、不适用场景、来源可信度、版本时间和概念关系。",
        "document_id、来源文件、正文位置与内容hash，确保建议可追溯并能自动失效。",
    ):
        add_bullet(doc, item)

    doc.add_heading("3. 多攻略融合与决策流程", level=1)
    add_table(
        doc,
        ["步骤", "处理", "安全条件"],
        [
            ["1. 问题识别", "账号、装备、宝宝、价格、投资、培养或任务规划", "分析型问题必须先读账号结构化事实"],
            ["2. 等级过滤", "识别109/129/159/175成熟生态", "跨等级攻略不进入主证据"],
            ["3. 多攻略选择", "按主题、标题、标签、正文和可信度选择多篇", "不把复制的同文档增加权重"],
            ["4. 共识与分歧", "生成共同观点、冲突观点和适用条件", "分歧显式保留，不自动猜谁正确"],
            ["5. 账号差距", "对比人物、装备、宝宝、修炼、资源和定位", "缺少数字时列出已有/缺失，不编造"],
            ["6. 投资建议", "比较游戏币来源、成本、提升、替代和现金流", "默认零人民币与低成本方案优先"],
            ["7. 输出与引用", "结论、依据、分析、风险、建议", "document_id与snapshot_id进入查看依据"],
        ],
        [1500, 4300, 3560],
    )

    doc.add_heading("4. 缓存与成本控制", level=1)
    add_bullet(doc, "单篇理解按文档hash缓存；攻略正文变化时自动重新提取。")
    add_bullet(doc, "主题摘要按等级、主题、相关document_id和内容hash缓存；同类连续问题直接复用。")
    add_bullet(doc, "发送给模型的是紧凑的结构化共识、分歧、差距和来源列表，不发送全部攻略正文。")
    add_bullet(doc, "账号快照、攻略或已审核规则变化会改变签名并清除陈旧结果。")

    doc.add_heading("5. AI上下文示例", level=1)
    add_callout(
        doc,
        "事实 → 知识 → 分析 → 建议",
        "事实：2号龙V最新快照显示攻修5、当前装备与主宠已读取。\n"
        "知识：多篇109五开攻略共同认为应先补低成本修炼；部分攻略对装备投入顺序存在分歧。\n"
        "分析：攻修缺口明确且可使用储备金，现金流压力低；高价装备样本不足。\n"
        "建议：优先完成攻修阶段目标，装备先观察样本；同时列出低成本替代与风险。",
        fill=LIGHT_AMBER,
        color=AMBER,
    )

    doc.add_heading("6. 测试与发布验收", level=1)
    add_table(
        doc,
        ["测试范围", "结果", "验证点"],
        [
            ["多攻略融合", "通过", "同等级过滤、共识、分歧、来源和差距"],
            ["理解与主题缓存", "通过", "重复问题命中缓存"],
            ["攻略变更失效", "通过", "文档hash变化后刷新签名"],
            ["紧凑上下文", "通过", "不发送完整攻略正文"],
            ["Advisor集成", "通过", "模型提示包含guide_decision和来源列表"],
            ["专项测试", "11/11通过", "GuideDecisionEngine与智能攻略中心"],
            ["全项目回归", "351/351通过", "139.832秒，无失败"],
            ["Windows发布版", "通过", "主EXE与WebView2宿主重建；测试沙盒冷启动正常"],
            ["正式9库完整性", "9/9正常", "只读integrity_check全部为ok"],
        ],
        [3000, 1600, 4760],
        center_cols=(1,),
    )

    doc.add_heading("7. 修改文件", level=1)
    for name in (
        "guide_decision.py：攻略理解、多文档融合、账号差距与紧凑决策上下文。",
        "runtime_database.py：派生攻略理解/关系/主题摘要表和存取接口。",
        "advisor_chat.py：正式分析接入guide_decision，并把来源加入真实性校验。",
        "app.py：首页显示本次分析读取的攻略数量与快照数量。",
        "test_guide_decision.py / test_advisor_chat.py：多攻略、缓存、失效、紧凑上下文与聊天接入测试。",
    ):
        add_bullet(doc, name)
    add_callout(doc, "数据保护", "该引擎只读取当前确认账号事实，写入的是可重建的攻略理解与摘要缓存。历史AI方案仍为reference_only，攻略和模型推理均不能覆盖正式人物、装备、宝宝、修炼、资源或资产事实。", fill=LIGHT_BLUE, color=BLUE)
    doc.save(DECISION_REPORT)


def main():
    REPORTS.mkdir(parents=True, exist_ok=True)
    build_region_report()
    build_guide_center_report()
    build_candidate_report()
    build_decision_report()
    for path in (REGION_REPORT, GUIDE_CENTER_REPORT, CANDIDATE_REPORT, DECISION_REPORT):
        print(path)


if __name__ == "__main__":
    main()
