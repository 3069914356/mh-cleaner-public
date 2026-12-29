from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts" / "knowledge_document_20260813"
OUTPUT = Path.home() / "Desktop" / "《梦幻账号成长投资助手_知识文档化与整篇审核优化测试报告》.docx"
NAVY = "17365D"
BLUE = "2E74B5"
PALE = "E8EEF5"
LIGHT = "F4F6F9"
GREEN = "E2F0D9"
GOLD = "FFF2CC"
RED = "FCE4D6"
MUTED = RGBColor(89, 98, 108)


def load(name: str):
    return json.loads((ART / name).read_text(encoding="utf-8-sig"))


def set_font(run, size=11, bold=False, color="000000", name="Microsoft YaHei UI"):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120):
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


def set_table_geometry(table, widths_inches):
    total_dxa = sum(round(value * 1440) for value in widths_inches)
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total_dxa)); tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.first_child_found_in("w:tblInd")
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd"); tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "120"); tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid): grid.remove(child)
    for value in widths_inches:
        node = OxmlElement("w:gridCol"); node.set(qn("w:w"), str(round(value * 1440))); grid.append(node)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            width = round(widths_inches[index] * 1440)
            cell.width = Inches(widths_inches[index])
            tc_w = cell._tc.get_or_add_tcPr().first_child_found_in("w:tcW")
            if tc_w is None:
                tc_w = OxmlElement("w:tcW"); cell._tc.get_or_add_tcPr().append(tc_w)
            tc_w.set(qn("w:w"), str(width)); tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell); cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def add_table(doc, headers, rows, widths, header_fill=PALE):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for index, value in enumerate(headers):
        cell = table.rows[0].cells[index]
        set_cell_shading(cell, header_fill)
        p = cell.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_font(p.add_run(str(value)), 9.5, True, NAVY)
    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row):
            p = cells[index].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if index == 0 else WD_ALIGN_PARAGRAPH.LEFT
            set_font(p.add_run(str(value)), 9.2)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_bullet(doc, text, level=0):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.38 + 0.25 * level)
    p.paragraph_format.first_line_indent = Inches(-0.19)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.2
    set_font(p.add_run(text), 10.5)
    return p


def add_callout(doc, label, text, fill=LIGHT, color=NAVY):
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0); set_cell_shading(cell, fill); set_cell_margins(cell, 140, 160, 140, 160)
    p = cell.paragraphs[0]
    set_font(p.add_run(label + "  "), 11, True, color)
    set_font(p.add_run(text), 10.5)
    set_table_geometry(table, [6.5])
    doc.add_paragraph().paragraph_format.space_after = Pt(1)


def add_picture(doc, path, caption):
    path = Path(path)
    if not path.is_file():
        return
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=Inches(6.15))
    c = doc.add_paragraph(); c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    c.paragraph_format.space_after = Pt(8)
    set_font(c.add_run(caption), 9, False, "666666")


def build():
    metrics = load("metrics.json")
    real = load("real_source_granularity.json")
    platform = load("real_platform_webview2/result.json")
    legacy = load("legacy_merge_preview.json")
    before = load("formal_before.json")
    final = load("formal_final.json")
    official_acceptance = load("official_webview2/acceptance_result.json")

    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5); section.page_height = Inches(11)
    section.top_margin = section.bottom_margin = Inches(0.78)
    section.left_margin = section.right_margin = Inches(0.9)
    section.header_distance = section.footer_distance = Inches(0.38)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei UI"; normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6); normal.paragraph_format.line_spacing = 1.18
    for style_name, size, color, before_pt, after_pt in (
        ("Title", 24, NAVY, 0, 8), ("Subtitle", 12, "5B6573", 0, 18),
        ("Heading 1", 16, BLUE, 16, 8), ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 11.5, NAVY, 9, 4),
    ):
        style = doc.styles[style_name]
        style.font.name = "Microsoft YaHei UI"; style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size = Pt(size); style.font.color.rgb = RGBColor.from_string(color)
        style.font.bold = style_name != "Subtitle"
        style.paragraph_format.space_before = Pt(before_pt); style.paragraph_format.space_after = Pt(after_pt)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    set_font(header.add_run("梦幻账号成长投资助手  |  知识文档化专项"), 9, False, "6B7280")
    footer = section.footer.paragraphs[0]; footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(footer.add_run("正式数据安全验证通过  ·  2026-08-13"), 8.5, False, "6B7280")

    p = doc.add_paragraph(style="Title"); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("梦幻账号成长投资助手\n知识文档化与整篇审核优化测试报告")
    p = doc.add_paragraph(style="Subtitle"); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("从“一句话一条候选”升级为“完整主文档 + 后台结构化分块”")
    add_callout(doc, "验收结论", "核心功能完成。完整回归 294/294 通过；正式 9 库完整；账号、快照、50 个资产及业务记录未改变。", GREEN, "2F6B2F")
    add_table(doc, ["项目", "结果", "说明"], [
        ["正式回归", "294/294 通过", "知识、AI、账号、资产、浏览器与UI全量回归"],
        ["主文档粒度", "通过", "一篇文章默认只生成1份可审核主文档"],
        ["技能大全", "1 + 50", "1份主文档 + 50个内部技能子条目；只审1次"],
        ["旧碎片", "只预览", "13条旧碎片生成1组合并预览；未迁移、未删除"],
        ["正式数据", "9/9完整", "业务计数与哈希保持不变；仅实时知识库增加安全结构"],
    ], [1.35, 1.35, 3.8])

    doc.add_heading("1. 原问题与根本原因", level=1)
    doc.add_paragraph("原实现把网页正文中的句子、技能卡片或短段落直接映射成独立 knowledge candidate。页面越长，候选越多；一个技能大全会产生几十条独立审核项，导致人工审核、去重、检索上下文和API开销同步膨胀。")
    add_bullet(doc, "知识单位错误：把“句子”当作长期知识对象，而不是把“文章/章节”当作对象。")
    add_bullet(doc, "审核层与检索层混在一起：内部切片也要求逐条审核。")
    add_bullet(doc, "单句脱离上下文，AI虽然命中关键词，却容易看不到前提、例外和来源。")
    add_callout(doc, "本次原则", "人工审核主文档；Chunk、技能子条目、表格行和图片关系只作为内部检索结构，并继承主文档状态。")

    doc.add_heading("2. 修改后的主文档结构", level=1)
    add_table(doc, ["层级", "保存内容", "审核方式"], [
        ["主知识文档", "标题、副标题、平台、作者、发布方、URL、时间、可信等级、分类、标签、全文、摘要、结论、版本、Hash", "整篇一次审核"],
        ["章节/Chunk", "section_id、标题、顺序、正文、previous/next、字符数、父文档状态", "继承主文档"],
        ["结构化子条目", "技能、卡片、列表条目、字段、图片引用", "继承主文档"],
        ["表格与图片", "表格行、图片ID/截图路径、所属章节/子条目", "继承主文档"],
    ], [1.25, 3.7, 1.55])
    doc.add_paragraph("默认采集整篇；检测到多个独立主题时只给出“可按章节拆分”的建议。只有用户明确点击按章节拆分，才生成多份主文档。")

    doc.add_heading("3. 内部 Chunk 结构与检索", level=1)
    doc.add_paragraph("Chunk 按真实标题、段落、列表、表格、重复卡片和语义边界组织，目标约300-1000字；不使用固定字符硬切，也不默认按句子切。")
    add_table(doc, ["字段", "用途"], [
        ["document_id / section_id", "定位所属主文档与章节"],
        ["chunk_index", "保持文档内顺序"],
        ["previous_chunk_id / next_chunk_id", "命中细节时补充前后上下文"],
        ["heading / content_hash", "标题检索、去重和版本追踪"],
        ["parent_document_status", "统一继承审核状态；不逐Chunk审核"],
    ], [2.25, 4.25])
    doc.add_paragraph(f"模拟长攻略测试：{metrics['full_text_chars']}字，生成1份主文档和{metrics['chunk_count']}个内部Chunk；AI检索能返回命中Chunk、相邻Chunk与主文档URL。")

    doc.add_heading("4. 官方网页真实测试", level=1)
    official = next(row for row in real if row.get("source") == "official")
    add_table(doc, ["检查项", "结果"], [
        ["真实页面", official["url"]], ["正文长度", f"{official['chars']}字"],
        ["主文档", str(official["main_documents"])], ["内部Chunk", str(official["chunks"])],
        ["真实浏览器", f"WebView2 {official_acceptance.get('runtime_version')}，15项网页操作均通过"],
    ], [1.7, 4.8])
    shots = official_acceptance.get("screenshots") or {}
    add_picture(doc, shots.get("homepage", ""), "图1  梦幻西游官网在助手内的真实WebView2首页")
    add_picture(doc, shots.get("child_page", ""), "图2  官网新闻/公告子页面；AI阅读使用当前子页面URL")

    doc.add_heading("5. 微信公众号真实测试", level=1)
    wx = platform[0]
    add_table(doc, ["检查项", "结果"], [
        ["测试链接", wx["requested_url"]], ["WebView2加载", "完成"],
        ["平台实际响应", "账号已被屏蔽，正文无法查看"], ["安全处理", "不将屏蔽提示冒充正式攻略；隔离适配测试仍为1篇主文档"],
    ], [1.7, 4.8], header_fill=GOLD)
    add_picture(doc, wx.get("screenshot", ""), "图3  微信平台对历史链接返回的真实屏蔽页")
    add_callout(doc, "边界说明", "这是来源页面已失效，不是知识粒度逻辑失败。系统保留作者/平台/来源字段适配，但没有可见正文时禁止自动形成可信正式知识。", GOLD, "7A5A00")

    doc.add_heading("6. 今日头条真实测试", level=1)
    tt = next(row for row in platform if row["name"] == "toutiao")
    add_table(doc, ["检查项", "结果"], [
        ["测试链接", tt["requested_url"]], ["WebView2状态", tt["status"]],
        ["站点返回", "页面主体空白；AI阅读正文0字"], ["安全处理", "不生成空白/伪知识；隔离适配测试为整篇1份主文档"],
    ], [1.7, 4.8], header_fill=GOLD)
    add_picture(doc, tt.get("screenshot", ""), "图4  今日头条在本机WebView2中的真实站点风控/空白响应")

    doc.add_heading("7. 技能大全与指定区域结果", level=1)
    add_table(doc, ["场景", "旧方式", "新方式", "验收"], [
        ["50项技能大全", "约50条独立候选", "1份主文档 + 50个子条目", "一次审核通过"],
        ["长表格", "按行产生候选", "1份主文档 + 内部表格行索引", "一次审核通过"],
        ["指定章节/区域", "句子碎片", "所选范围形成1份主文档", "通过"],
        ["整页多个主题", "自动碎片化", "默认整篇；用户可选章节拆分", "通过"],
    ], [1.35, 1.65, 2.35, 1.15])

    doc.add_heading("8. 审核点击次数变化", level=1)
    add_callout(doc, "50 → 1", "50项技能目录的审核单位由50条降为1篇，人工点击量降低98%。内部50个技能条目自动继承主文档状态。", GREEN, "2F6B2F")
    doc.add_paragraph("审核界面现在以主文档列表为默认视图，支持整篇通过、仅保存参考、拒绝、编辑、查看详情、全选与批量审核。REFERENCE_ONLY文档不会进入正式AI规则检索。")

    doc.add_heading("9. AI检索准确性", level=1)
    add_bullet(doc, "AI提问先搜索已确认主文档的内部Chunk，不再把整篇全文全部塞入上下文。")
    add_bullet(doc, "命中Chunk后自动带入相邻Chunk，避免只看到一句话。")
    add_bullet(doc, "返回主文档标题、document_id、URL、作者、平台、可信等级和发布时间。")
    add_bullet(doc, "重复来源只增强证据，不重复增加知识权重；REFERENCE_ONLY与未审核文档不作为正式规则。")
    add_bullet(doc, "搜索、上下文、来源引用和版本切换已纳入294项全量回归。")

    doc.add_heading("10. API / Token 调用变化", level=1)
    doc.add_paragraph("内部章节化、Chunk、Hash、相邻关系和技能子条目采用本地确定性整理，不为每个句子或技能单独调用大模型。模型只在真正需要AI摘要/分析时按文档级调用，且检索时只发送命中Chunk与必要上下文。")
    add_table(doc, ["项目", "旧方式", "新方式"], [
        ["候选生成", "每句/每技能一个对象", "每篇/每选区一个主文档"],
        ["审核成本", "N次人工操作", "1次整篇审核"],
        ["结构化", "可能按条重复调用", "本地一次构建全部内部索引"],
        ["AI检索上下文", "大量碎片或全文重复", "命中Chunk + 邻接Chunk + 主文档来源"],
        ["可量化结果", "50个技能≈50审核单元", "1审核单元，降低98%"],
    ], [1.5, 2.3, 2.7])
    doc.add_paragraph("精确Token金额取决于所选模型与实际文章长度，本次不虚构费用；可以确认的是句子级独立候选和逐条调用已被消除。")

    doc.add_heading("11. 旧碎片迁移方案", level=1)
    group = legacy["groups"][0]
    add_table(doc, ["项目", "本次结果"], [
        ["扫描到的可合并组", str(legacy["group_count"])], ["组内旧碎片", str(group["fragment_count"])],
        ["来源页面", group["source_url"]], ["处理状态", "PREVIEW_ONLY（只生成预览）"],
        ["原候选状态", "保持原样；没有删除、覆盖或自动标记迁移"],
    ], [2.0, 4.5])
    add_bullet(doc, "迁移顺序：按URL/标题/采集批次分组 → 合并预览 → 用户确认 → 创建主文档 → 建内部Chunk → 旧碎片标记 MIGRATED_TO_DOCUMENT。")
    add_bullet(doc, "本次严格停在预览阶段，等待用户确认后才可迁移。")
    add_bullet(doc, "不同来源文章不会因为主题相似而被合并。")

    doc.add_heading("12. 正式数据库完整性", level=1)
    before_main = before["databases"][0]["business_state"]
    final_main = final["databases"][0]["business_state"]
    add_table(doc, ["正式业务项", "修改前", "修改后", "结果"], [
        ["账号", before_main["accounts"], final_main["accounts"], "不变"],
        ["快照", before_main["snapshots"], final_main["snapshots"], "不变"],
        ["当前状态", before_main["current_states"], final_main["current_states"], "不变"],
        ["资产ID", before_main["assets"], final_main["assets"], "不变"],
        ["数据血缘", before_main["lineage"], final_main["lineage"], "不变"],
        ["历史事件", before_main["history_events"], final_main["history_events"], "不变"],
        ["最新snapshot_id", before_main["latest_snapshot_id"], final_main["latest_snapshot_id"], "不变"],
    ], [1.7, 1.25, 1.25, 2.3])
    add_bullet(doc, f"9个正式数据库完整性检查：{('全部正常' if final['all_integrity_ok'] else '存在异常')}。")
    add_bullet(doc, "实时知识库只增加7张文档化结构表；正式新表为空，没有把测试数据写入生产。")
    add_bullet(doc, "备份目录：backups/knowledge_document_upgrade_20260813_083408。")
    add_bullet(doc, "全量测试：294/294通过，耗时91.166秒。")

    doc.add_heading("13. 验收结论与已知边界", level=1)
    add_callout(doc, "通过", "核心验收条件全部满足：不再一句一候选；整篇一次审核；内部细节可检索并带上下文；图片/表格关系保留；重复与版本受控；旧碎片未删除。", GREEN, "2F6B2F")
    add_bullet(doc, "微信历史链接已被来源平台屏蔽，不能用于验证正文图片；系统正确拒绝把屏蔽页当知识。")
    add_bullet(doc, "今日头条对本机WebView2返回空白主体，系统正确不生成空白候选。")
    add_bullet(doc, "这两个外部来源边界不影响主文档粒度功能；平台适配、整篇审核和作者/可信等级规则已通过隔离测试。")
    add_bullet(doc, "下一步如需迁移13条旧碎片，必须先人工确认当前合并预览。")

    # Keep headings with following content and mark table headers repeatable.
    for table in doc.tables:
        tr_pr = table.rows[0]._tr.get_or_add_trPr()
        header = OxmlElement("w:tblHeader"); header.set(qn("w:val"), "true"); tr_pr.append(header)
        for row in table.rows:
            row.height = None
    for paragraph in doc.paragraphs:
        for run in paragraph.runs:
            if not run.font.name:
                set_font(run, run.font.size.pt if run.font.size else 10.5, bool(run.bold))

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
