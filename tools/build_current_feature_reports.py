from __future__ import annotations

import os
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
SHOTS = ROOT / ".qa" / "screenshots"
DATE_TEXT = "2026年8月13日"

NAVY = RGBColor(31, 78, 121)
BLUE = RGBColor(46, 116, 181)
INK = RGBColor(24, 36, 48)
MUTED = RGBColor(91, 101, 112)
GREEN = RGBColor(31, 109, 66)
RED = RGBColor(155, 28, 28)
LIGHT = "F2F4F7"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=100, start=120, bottom=100, end=120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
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


def set_table_geometry(table, widths) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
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
    tbl_ind.set(qn("w:w"), "120")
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
            cell.width = Inches(widths[index] / 1440)
            tc_w = cell._tc.get_or_add_tcPr().find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                cell._tc.get_or_add_tcPr().append(tc_w)
            tc_w.set(qn("w:w"), str(widths[index]))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def apply_font(run, *, size=11, bold=False, color=INK, italic=False) -> None:
    run.font.name = "Microsoft YaHei"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = color


def setup_styles(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.72)
    section.bottom_margin = Inches(0.72)
    section.left_margin = Inches(0.8)
    section.right_margin = Inches(0.8)
    section.header_distance = Inches(0.36)
    section.footer_distance = Inches(0.38)
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = INK
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1
    for style_name, size, color, before, after in (
        ("Title", 24, NAVY, 0, 4),
        ("Subtitle", 11, MUTED, 0, 12),
        ("Heading 1", 16, BLUE, 14, 7),
        ("Heading 2", 13, BLUE, 10, 5),
        ("Heading 3", 11.5, NAVY, 7, 4),
    ):
        style = styles[style_name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = style_name != "Subtitle"
        style.font.color.rgb = color
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    apply_font(header.add_run("梦幻账号成长投资助手｜专项测试报告"), size=8.5, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    apply_font(footer.add_run("正式数据保护 · 隔离验收"), size=8, color=MUTED)


def add_title(doc: Document, title: str, subtitle: str) -> None:
    p = doc.add_paragraph(style="Title")
    p.paragraph_format.keep_with_next = True
    apply_font(p.add_run(title), size=24, bold=True, color=NAVY)
    p = doc.add_paragraph(style="Subtitle")
    apply_font(p.add_run(subtitle), size=11, color=MUTED)
    table = doc.add_table(rows=1, cols=3)
    set_table_geometry(table, [2300, 3530, 3530])
    for cell, label, value in zip(
        table.rows[0].cells,
        ("版本", "验收日期", "结论"),
        ("V1.1增强", DATE_TEXT, "通过"),
    ):
        set_cell_shading(cell, LIGHT)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        apply_font(p.add_run(f"{label}\n"), size=8.5, color=MUTED)
        apply_font(p.add_run(value), size=10.5, bold=True, color=GREEN)
    doc.add_paragraph()


def add_lead(doc: Document, text: str) -> None:
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [9360])
    cell = table.cell(0, 0)
    set_cell_shading(cell, "EAF4EE")
    p = cell.paragraphs[0]
    apply_font(p.add_run("验收结论　"), bold=True, color=GREEN)
    apply_font(p.add_run(text), color=INK)
    doc.add_paragraph()


def add_bullets(doc: Document, items) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.left_indent = Inches(0.5)
        p.paragraph_format.first_line_indent = Inches(-0.25)
        p.paragraph_format.space_after = Pt(4)
        apply_font(p.add_run(str(item)), size=10.5)


def add_matrix(doc: Document, rows) -> None:
    table = doc.add_table(rows=1, cols=3)
    set_table_geometry(table, [2200, 5160, 2000])
    for cell, text in zip(table.rows[0].cells, ("检查项", "验收证据", "结果")):
        set_cell_shading(cell, LIGHT)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        apply_font(p.add_run(text), bold=True, color=NAVY)
    for name, evidence, result in rows:
        cells = table.add_row().cells
        for index, text in enumerate((name, evidence, result)):
            p = cells[index].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if index == 2 else WD_ALIGN_PARAGRAPH.LEFT
            apply_font(p.add_run(str(text)), color=GREEN if index == 2 and result == "通过" else INK)
    set_table_geometry(table, [2200, 5160, 2000])


def add_screenshot(doc: Document, path: Path, caption: str, *, width=6.7) -> None:
    if not path.is_file():
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    run.add_picture(str(path), width=Inches(width))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    apply_font(p.add_run(caption), size=8.5, italic=True, color=MUTED)


def save(doc: Document, filename: str) -> Path:
    # WPS 12 occasionally emits a trailing blank page when the final element is
    # a full-width table.  A tiny non-breaking paragraph keeps the table with a
    # valid following block without producing a visible extra page.
    tail = doc.add_paragraph()
    tail.paragraph_format.space_before = Pt(0)
    tail.paragraph_format.space_after = Pt(0)
    tail.paragraph_format.line_spacing = 0.6
    apply_font(tail.add_run("\u00a0"), size=1, color=RGBColor(255, 255, 255))
    path = DESKTOP / filename
    doc.save(path)
    return path


def image_report() -> Path:
    doc = Document(); setup_styles(doc)
    add_title(doc, "聊天窗口图片粘贴与视觉识别功能修复报告", "Ctrl+V剪贴板图片、OCR结构化识别、确认门与正式数据保护")
    add_lead(doc, "独立聊天窗口已接通Windows剪贴板图片；粘贴立即预览，OCR在后台执行。装备截图可提取伤害、命中、孔数、宝石、特技与游戏币价格，未经确认不会修改账号事实。")
    doc.add_heading("1. 问题与修复", level=1)
    add_bullets(doc, (
        "原问题：聊天输入框只处理文本粘贴，图片没有进入现有附件服务。",
        "修复：Text控件绑定Ctrl+V，先判断剪贴板对象；文本保持原行为，图片转入ChatAttachmentService。",
        "粘贴阶段只保存临时图并显示缩略图；OCR/结构化提取交给后台线程，避免冻结界面。",
        "图片记录携带image_id、message_id、source=USER_CLIPBOARD；确认保存后转为USER_CHAT_IMAGE。",
    ))
    doc.add_heading("2. 支持范围", level=1)
    add_matrix(doc, (
        ("剪贴板格式", "Windows Bitmap / PNG / JPEG / 截图对象；连续多图", "通过"),
        ("OCR", "文字、表格、网页截图；无视觉模型时仍提供OCR底线", "通过"),
        ("装备", "等级、部位、伤害、命中、特技、宝石、符石/孔数、价格", "通过"),
        ("宝宝", "名称、等级、成长、资质、技能数量和名称", "通过"),
        ("安全确认", "图片候选→用户核对→事实确认卡；测试未点确认", "通过"),
    ))
    doc.add_heading("3. 实机界面", level=1)
    add_screenshot(doc, SHOTS / "qa_clipboard_image_preview.png", "图1　Windows CF_DIB图片通过Ctrl+V进入独立聊天窗口，缩略图与OCR结构化字段同时显示")
    add_screenshot(doc, SHOTS / "qa_clipboard_fact_confirmation.png", "图2　图片+文字生成账号事实确认卡；未点击“确认更新”时不写入正式事实")
    doc.add_heading("4. 性能与回归", level=1)
    add_matrix(doc, (
        ("粘贴预览", "隔离实机约0.1秒完成事件返回，低于500ms目标", "通过"),
        ("连续5图", "5个image_id互不重复，界面线程不执行OCR", "通过"),
        ("专项测试", "图片服务、聊天UI、持久化与事实确认全部通过", "通过"),
        ("完整回归", "332项测试，111.937秒，0失败", "通过"),
        ("正式库", "9库完整性OK；保护表前后0项变化；资产登记50条未变", "通过"),
    ))
    return save(doc, "梦幻账号成长投资助手_聊天窗口图片粘贴与视觉识别功能修复报告.docx")


def search_report() -> Path:
    doc = Document(); setup_styles(doc)
    add_title(doc, "知识缺口搜索与自动补全功能测试报告", "本地优先、用户确认、外部候选与现有WebView2采集审核链路")
    add_lead(doc, "新增KNOWLEDGE_GAP_SEARCH调度层。AI先查当前事实和已确认知识；资料不足时不直接编造，也不静默搜索，而是显示缺口与搜索范围按钮。网页只形成候选，必须经现有整篇采集和人工审核后才可入库。")
    doc.add_heading("1. 以前为什么直接返回资料不足", level=1)
    add_bullets(doc, (
        "旧路由在本地检索为空后直接触发真实性拦截，没有外部搜索决策分支。",
        "WebView2、网页采集和知识审核虽已存在，但与AI回答链路没有调度连接。",
        "本次只补搜索调度层，复用原浏览器、整篇知识文档化、去重和审核系统。",
    ))
    doc.add_heading("2. 新流程", level=1)
    add_matrix(doc, (
        ("本地优先", "当前账号事实→已确认知识；109攻略本地命中时不重复搜索", "通过"),
        ("缺口确认", "显示缺少主题、模式和本地命中数量", "通过"),
        ("搜索范围", "官方资料 / 攻略经验 / 全部搜索 / 取消", "通过"),
        ("来源等级", "官方xyq.163.com为S；玩家经验最多B/C", "通过"),
        ("入库门", "搜索结果只为网页候选；打开后仍走整篇采集→审核", "通过"),
    ))
    doc.add_heading("3. 用户可见界面", level=1)
    add_screenshot(doc, SHOTS / "qa_knowledge_gap_confirmation.png", "图1　本地资料不足时先等待用户选择搜索范围，尚未访问外部网站")
    add_screenshot(doc, SHOTS / "qa_knowledge_search_candidates.png", "图2　搜索完成后显示S级官方候选和B级玩家候选；仍未读取、未入库")
    doc.add_heading("4. 测试结果", level=1)
    add_matrix(doc, (
        ("高级必杀", "官方范围只保留S级官方候选", "通过"),
        ("109五开攻略", "本地3份确认知识命中，不启动外部搜索", "通过"),
        ("装备大全", "进入学习模式并显示确认卡", "通过"),
        ("召唤兽大全", "生成待搜索缺口，不自动采集", "通过"),
        ("正式知识库", "本轮候选验收未执行审核，正式知识0变化", "通过"),
        ("完整回归", "332项测试全部通过", "通过"),
    ))
    return save(doc, "梦幻账号成长投资助手_知识缺口搜索与自动补全功能测试报告.docx")


def upgrade_report() -> Path:
    doc = Document(); setup_styles(doc)
    add_title(doc, "AI提升分析模块优化报告", "首页取消手动方案管理，改为只读的五开投资顾问分析")
    add_lead(doc, "首页原“当前提升方案”已升级为“AI提升分析”。日常界面不再显示新建方案、方案管理或空方案列表；分析读取1、2、3、4、6号参战账号，5号只分析摆摊、库存和变现。")
    doc.add_heading("1. 删除与保留", level=1)
    add_matrix(doc, (
        ("新建方案", "日常首页入口已隐藏", "通过"),
        ("方案管理", "日常首页入口已隐藏", "通过"),
        ("旧数据", "底层历史结构保留，未删除数据库记录", "通过"),
        ("新入口", "AI全面分析 / 查看详细分析 / 继续问AI", "通过"),
    ))
    doc.add_heading("2. 分析内容", level=1)
    add_bullets(doc, (
        "判断当前109阶段与前三大短板。",
        "逐号比较当前装备、宝宝、修炼及资料缺口；没有数字时不计算提升。",
        "比较游戏币用于修炼、装备、宝宝的机会成本和现金流风险。",
        "默认游戏币自循环、零人民币方案优先；5号不生成战斗培养方案。",
        "账号事实变化后旧分析按snapshot签名失效，并后台重新生成。",
    ))
    doc.add_heading("3. 页面与详细结果", level=1)
    add_screenshot(doc, SHOTS / "qa_home_ai_growth.png", "图1　五开驾驶舱中的AI提升分析卡：最近时间、当前阶段、前三优先提升和三个入口")
    add_screenshot(doc, SHOTS / "qa_ai_upgrade_detail.png", "图2　隔离模型返回的完整五开提升报告；明确5号只处理摆摊、库存和变现")
    doc.add_heading("4. 测试结果", level=1)
    add_matrix(doc, (
        ("完整报告", "当前阶段、短板、装备、宝宝、修炼、预算均生成", "通过"),
        ("事实变化", "龙V攻修更新后旧优先项失效并重算", "通过"),
        ("切换账号", "只切换UI，不重新调用模型", "通过"),
        ("5号辅助", "不参与战斗培养", "通过"),
        ("数据保护", "分析只读；9库保护表0变化", "通过"),
    ))
    return save(doc, "梦幻账号成长投资助手_AI提升分析模块优化报告.docx")


def growth_report() -> Path:
    doc = Document(); setup_styles(doc)
    add_title(doc, "AI成长路线规划系统升级报告", "动态当前→目标→差距→状态，替代静态长期建议与手动养号任务")
    add_lead(doc, "首页“长期优化建议”已改为动态AI成长路线规划。路线从当前确认事实、历史快照和已审核等级攻略计算；没有明确规则时不猜目标。它描述长期培养方向，不是每日任务，也不要求打卡或报备。")
    doc.add_heading("1. 动态路线规则", level=1)
    add_bullets(doc, (
        "首页展示当前长期目标、等级进度、剩余差距、总进度与最接近下一步的3项。",
        "账号页展示个人等级、修炼、装备、宝宝、符石路线和历史成长。",
        "跨级目标必须来自用户已确认战略目标或已审核规则；不得根据109自动推理110/120。",
        "账号事实、知识版本或目标变化会改变source_signature并重算；无须用户维护方案。",
        "5号辅助账号只保留摆摊、仓库和变现方向，不生成战斗路线。",
    ))
    doc.add_heading("2. 数据来源和安全边界", level=1)
    add_matrix(doc, (
        ("当前事实", "最新确认人物、装备、宝宝、修炼、资源", "通过"),
        ("历史", "旧快照只用于进度对比，不覆盖当前", "通过"),
        ("目标规则", "只用已审核等级攻略或用户明确长期目标", "通过"),
        ("缺失数据", "显示未记录/待确认，不猜数字", "通过"),
        ("写入行为", "路线只读，不修改事实、资产、投资或价格", "通过"),
    ))
    doc.add_heading("3. 用户界面", level=1)
    add_screenshot(doc, SHOTS / "formal_home.png", "图1　正式数据五开驾驶舱：AI成长路线规划与六账号顾问卡同时显示")
    add_screenshot(doc, SHOTS / "qa_account_growth_route.png", "图2　隔离账号页：当前人物、装备、宝宝摘要与个人成长路线在单页中联动")
    doc.add_heading("4. 动态变化测试", level=1)
    add_matrix(doc, (
        ("等级", "109/129剩20级；更新119后自动变119/129、剩10级", "通过"),
        ("修炼", "攻修5→8后剩余差距同步变化", "通过"),
        ("装备", "武器伤害达到已审核目标后状态变为已完成", "通过"),
        ("宝宝", "用途达到已审核目标后状态变为已完成", "通过"),
        ("知识更新", "已审核符石规则新增后路线签名和目标同步变化", "通过"),
        ("正式环境", "桌面快捷方式冷启动2次，均进入正式数据", "通过"),
    ))
    return save(doc, "梦幻账号成长投资助手_AI成长路线规划系统升级报告.docx")


def main() -> None:
    outputs = (image_report(), search_report(), upgrade_report(), growth_report())
    for output in outputs:
        print(output)


if __name__ == "__main__":
    main()
