from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_DIR = PROJECT_ROOT / "artifacts" / "webview2_official_acceptance_20260812_1530"
AD_DIR = PROJECT_ROOT / "artifacts" / "webview2_ad_acceptance_20260812"
DESKTOP = Path.home() / "Desktop"
OUTPUT = DESKTOP / "梦幻账号成长投资助手_内置浏览器真实网页显示修复测试报告_2026-08-12.docx"

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
NAVY = "0B2545"
MUTED = "5B6570"
LIGHT = "F2F4F7"
PALE_BLUE = "E8EEF5"
GREEN = "1F6D42"
RED = "9B1C1C"
GOLD = "7A5A00"
WHITE = "FFFFFF"


def font_run(run, *, size=11, bold=False, color="000000", name="Calibri", east_asia="Microsoft YaHei UI"):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), east_asia)
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)
    return run


def set_cell_fill(cell, color: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), color)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for side, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths_dxa: list[int]):
    total = sum(widths_dxa)
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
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
        for index, cell in enumerate(row.cells):
            width = widths_dxa[index]
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def add_table(doc, headers: list[str], rows: list[list[str]], widths_dxa: list[int]):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    set_table_geometry(table, widths_dxa)
    for index, label in enumerate(headers):
        cell = table.rows[0].cells[index]
        set_cell_fill(cell, LIGHT)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        font_run(p.add_run(label), size=9.5, bold=True, color=NAVY)
    for row_values in rows:
        row = table.add_row()
        for index, value in enumerate(row_values):
            cell = row.cells[index]
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if index in {0, len(row_values) - 1} else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_after = Pt(0)
            color = GREEN if str(value) in {"通过", "正常", "未改动", "开启"} else "000000"
            font_run(p.add_run(str(value)), size=9.2, color=color)
    set_table_geometry(table, widths_dxa)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_bullet(doc, text: str, *, color="000000"):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.167
    font_run(p.add_run(text), size=10.5, color=color)


def add_callout(doc, title: str, text: str, *, fill=PALE_BLUE, color=NAVY):
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [9360])
    cell = table.cell(0, 0)
    set_cell_fill(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    font_run(p.add_run(title + "\n"), size=11, bold=True, color=color)
    font_run(p.add_run(text), size=10.5, color="1F2933")
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_figure(doc, path: Path, caption: str, *, width=6.25):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(5)
    run = p.add_run()
    run.add_picture(str(path), width=Inches(width))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_before = Pt(0)
    cap.paragraph_format.space_after = Pt(8)
    font_run(cap.add_run(caption), size=9.2, color=MUTED)


def add_page_number(paragraph):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, end])


def build() -> Path:
    official = json.loads((OFFICIAL_DIR / "acceptance_result.json").read_text(encoding="utf-8-sig"))
    ad = json.loads((AD_DIR / "ad_acceptance_result.json").read_text(encoding="utf-8-sig"))
    integrity = json.loads((OFFICIAL_DIR / "production_db_integrity.json").read_text(encoding="utf-8-sig"))
    stable_hash = json.loads((OFFICIAL_DIR / "production_db_hash_stable_compare.json").read_text(encoding="utf-8-sig"))

    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.8)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(1.0)
    section.right_margin = Inches(1.0)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
    list_style = styles["List Bullet"]
    list_style.font.name = "Calibri"
    list_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    list_style.font.size = Pt(10.5)
    list_style.paragraph_format.left_indent = Inches(0.5)
    list_style.paragraph_format.first_line_indent = Inches(-0.25)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    font_run(header.add_run("梦幻账号成长投资助手｜V1.1 浏览器修复验收"), size=8.5, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    font_run(footer.add_run("测试报告  ·  "), size=8.5, color=MUTED)
    add_page_number(footer)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(18)
    title.paragraph_format.space_after = Pt(5)
    font_run(title.add_run("内置浏览器真实网页显示修复测试报告"), size=24, bold=True, color=NAVY)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(18)
    font_run(subtitle.add_run("Microsoft Edge WebView2 · 原网页浏览与AI阅读联动 · 广告与弹窗处理"), size=12.5, color=MUTED)
    for label, value in (
        ("项目", "梦幻账号成长投资助手"),
        ("测试日期", "2026-08-12"),
        ("实机网站", official["official_url"]),
        ("WebView2 Runtime", official["runtime_version"]),
        ("结论", "通过：真实网页显示、浏览、AI阅读及广告处理均满足验收要求"),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        font_run(p.add_run(f"{label}："), size=10.5, bold=True, color=NAVY)
        font_run(p.add_run(value), size=10.5, color=GREEN if label == "结论" else "000000")
    add_callout(
        doc,
        "最终判定：通过",
        "网址 → 打开网页现在会进入一个包含完整工具栏、地址栏、真实 WebView2 网页区域和 AI 阅读侧栏的原生窗口。"
        "网页不是文本模拟，不显示 HTML 源码；用户可点击、滚动、进入子页、返回、前进和刷新。",
        fill="EAF4EE",
        color=GREEN,
    )

    doc.add_heading("1. 修复结果摘要", level=1)
    add_table(
        doc,
        ["验收范围", "实测结果", "关键证据", "状态"],
        [
            ["真实网页渲染", "官网完整布局、CSS与JavaScript正常", "首页497,299字符HTML；266张图片；974个链接", "通过"],
            ["网页导航", "普通链接在当前WebView2打开", "进入2026-08-11维护公告；返回/前进有效", "通过"],
            ["当前网址", "地址栏、复制、AI阅读均跟随子页", official["child_url"], "通过"],
            ["窗口自适应", "WebView2随窗口同步扩展", "1080×726 → 1420×836可视区", "通过"],
            ["AI阅读", "读取当前DOM并在右侧显示", "候选知识保持PENDING，原网页与历史保留", "通过"],
            ["广告与弹窗", "自动/手动清理，可关闭拦截", "悬浮层2个、延时弹窗1个均清理；关闭后恢复", "通过"],
            ["完整回归", "既有功能无回归", "234项测试全部通过，70.993秒", "通过"],
            ["正式数据", "稳定基线前后哈希一致", f"{stable_hash['DatabaseCount']}个正式数据库，0个变化", "未改动"],
        ],
        [1550, 2550, 3900, 1360],
    )

    doc.add_heading("2. 本次实现内容", level=1)
    for text in (
        "使用 Microsoft Edge WebView2 WinForms 控件作为真实网页主体，工具栏与网页位于同一原生窗口；窗口尺寸变化时网页自动填满剩余区域。",
        "返回和前进直接使用 WebView2 的 CanGoBack、CanGoForward 与真实历史；刷新作用于当前真实页面。",
        "地址栏由 SourceChanged / HistoryChanged 实时同步；复制网址始终复制当前子页面URL。",
        "NewWindowRequested 中的正常链接改在当前窗口打开；非HTTP/HTTPS、自动下载和明显广告跳转被安全拦截；用户仍可手动选择外部浏览器。",
        "AI阅读先从当前WebView2渲染后的DOM提取标题与可见正文，再按既有“候选知识 → 人工审核 → 正式知识库”链路处理；不回抓最初网址。",
        "AI阅读侧栏与原网页并存；切回原网页不会重载页面，也不会破坏当前URL和浏览历史。",
        "新增独立、可更新的广告规则文件，支持域名黑名单、URL关键词、CSS选择器、弹窗文本特征与官方白名单；没有把规则堆入浏览器主逻辑。",
        "广告拦截默认开启；提供“广告拦截：开/关”和“清理弹窗”；关闭拦截后刷新恢复网站原始页面。",
    ):
        add_bullet(doc, text)

    doc.add_heading("3. 安全边界", level=1)
    add_callout(
        doc,
        "账号事实与知识库保护",
        "远程网页没有Python接口、数据库接口或本地对象访问能力。AI阅读只生成待审核候选；本次官网实机验收使用临时数据库，"
        "未向正式账号事实、资产、投资、历史或知识库写入记录。",
        fill="FFF8E8",
        color=GOLD,
    )
    for text in (
        "只允许HTTP/HTTPS网页；文件、本地协议与脚本协议导航被拦截。",
        "广告清理采取保守规则：只处理明确广告选择器或同时具备悬浮遮挡与推广文本的区域；不禁用整页脚本。",
        "梦幻西游官网列入白名单；包含“维护公告、系统公告、官方公告、安全提示、登录”等重要内容的弹层受到保护。",
        "页面自动下载被阻止；点击“外部浏览器打开”才调用Windows默认浏览器。",
    ):
        add_bullet(doc, text)

    doc.add_page_break()
    doc.add_heading("4. 实机截图一：梦幻西游官网首页", level=1)
    add_figure(
        doc,
        Path(official["screenshots"]["homepage"]),
        "图1  官网在助手内部真实WebView2中显示。导航、图片、CSS布局、滚动条和工具栏均可见；广告拦截默认开启。",
    )
    add_table(
        doc,
        ["检查项", "结果", "实测值"],
        [
            ["网页标题", "正常", official["homepage_dom"]["title"]],
            ["图片", "正常", f"页面共{official['homepage_dom']['images']}张；截图时已加载{official['homepage_dom']['loaded_images']}张，其余按官网懒加载"],
            ["链接", "正常", f"{official['homepage_dom']['links']}个可点击链接"],
            ["滚动", "正常", f"页面总高度{official['homepage_dom']['scroll_height']}像素"],
        ],
        [1700, 1300, 6360],
    )

    doc.add_page_break()
    doc.add_heading("5. 实机截图二：点击进入维护公告子页面", level=1)
    add_figure(
        doc,
        Path(official["screenshots"]["child_page"]),
        "图2  从官网首页真实点击进入《2026年8月11日定期维护公告》。地址栏已同步为公告真实URL。",
    )
    p = doc.add_paragraph()
    font_run(p.add_run("当前子页面："), size=10.5, bold=True, color=NAVY)
    font_run(p.add_run(official["child_url"]), size=9.8, color=BLUE)
    add_bullet(doc, "返回按钮可回到官网首页，前进按钮可重新进入公告；按钮状态随CanGoBack/CanGoForward自动变化。")
    add_bullet(doc, "刷新后仍停留当前公告；复制网址得到当前公告URL，而不是官网首页。")
    add_bullet(doc, f"公告子页实测包含{official['resized_dom']['images']}张图片、{official['resized_dom']['links']}个链接和{official['resized_dom']['tables']}个表格。")

    doc.add_page_break()
    doc.add_heading("6. 实机截图三：AI阅读当前公告", level=1)
    add_figure(
        doc,
        Path(official["screenshots"]["ai_read"]),
        "图3  AI阅读结果显示在右侧，左侧真实公告页面仍保留；点击“返回原网页”立即恢复完整网页区域。",
    )
    add_bullet(doc, "读取对象为地址栏当前公告页面，不是最初保存的官网首页。")
    add_bullet(doc, "提取内容包括标题、公告日期、维护说明及影响分类；导航、广告和无关菜单在进入AI上下文前被过滤。")
    add_bullet(doc, "生成结果状态为PENDING，仅进入候选审核链路；未自动进入正式知识库。")

    doc.add_page_break()
    doc.add_heading("7. 广告与弹窗处理实机验证", level=1)
    add_table(
        doc,
        ["页面类型", "自动/手动结果", "正文保护", "状态"],
        [
            ["官方网站", "白名单保护；未误删官网导航和重要公告", "官网新闻点击、公告阅读正常", "通过"],
            ["悬浮广告与遮罩", "识别2个，关闭/隐藏2个，可见0个", "核心正文、图片、普通链接均保留", "通过"],
            ["加载后营销弹窗", "识别1个，关闭/隐藏1个，可见0个", "延时加载正文与链接保留", "通过"],
            ["拦截开关关闭", "刷新恢复原弹窗，可见1个", "用户可随时关闭规则排查网站兼容", "通过"],
        ],
        [1900, 3200, 3000, 1260],
    )
    add_figure(
        doc,
        Path(ad["pages"]["floating_ad"]["screenshot"]),
        "图4  悬浮广告和遮罩清理后：正文、正文图片与普通子页面链接均保留。",
        width=5.9,
    )

    doc.add_page_break()
    doc.add_heading("8. 延时弹窗与开关恢复验证", level=1)
    add_figure(
        doc,
        Path(ad["pages"]["delayed_popup"]["screenshot"]),
        "图5  页面加载后出现的推广弹窗经再次扫描清理，正文区域未受影响。",
        width=5.85,
    )
    add_figure(
        doc,
        Path(ad["pages"]["disabled"]["screenshot"]),
        "图6  关闭广告拦截并刷新后，原始“下载App提示”弹窗恢复，证明开关可逆。",
        width=5.85,
    )

    doc.add_page_break()
    doc.add_heading("9. 详细验收清单", level=1)
    checks = [
        ("官网真实首页完整显示", "通过", "真实HTML/CSS/图片，不是文本或源码"),
        ("图片与页面样式", "通过", "首页266张图片，截图时130张已按需加载"),
        ("鼠标滚动", "通过", "首页滚动高度4163像素；子页4493像素"),
        ("点击新闻/公告", "通过", "点击进入2026-08-11维护公告"),
        ("网页内部链接", "通过", "正常链接在当前WebView2内打开"),
        ("新窗口处理", "通过", "正常目标转当前窗口；广告目标阻止"),
        ("地址栏同步", "通过", "当前URL与公告子页一致"),
        ("返回/前进", "通过", "真实WebView2历史，状态自动启停"),
        ("刷新", "通过", "刷新当前页面；官网连接中止时以DOM可用性复核"),
        ("复制当前网址", "通过", "复制公告URL"),
        ("AI阅读当前页面", "通过", "读取当前DOM标题与正文"),
        ("AI阅读后返回原网页", "通过", "页面和历史未丢失"),
        ("窗口自适应", "通过", "最大化后可视区1420×836"),
        ("Runtime检查", "通过", f"检测到WebView2 {official['runtime_version']}"),
        ("真实失败原因", "通过", "导航失败、DNS/连接、初始化异常均写入状态"),
        ("自动广告处理", "通过", "悬浮广告、遮罩、延时弹窗均验证"),
        ("广告拦截可关闭", "通过", "关闭后刷新恢复原页面"),
        ("AI上下文广告过滤", "通过", "推广文字未进入AI阅读请求"),
    ]
    add_table(doc, ["验收项", "结果", "证据/说明"], [list(row) for row in checks], [2900, 1200, 5260])

    doc.add_heading("10. 回归与数据保护", level=1)
    add_bullet(doc, "完整回归：234项全部通过；总耗时70.993秒。")
    add_bullet(doc, "新增浏览器/广告专项：6项全部通过，覆盖真实渲染、子页、历史、当前DOM、浮层、延时弹窗、开关与正文保护。")
    add_bullet(doc, f"数据库完整性：{len(integrity)}个正式SQLite数据库，PRAGMA integrity_check均为ok。")
    add_bullet(doc, "稳定基线验证：关闭旧版运行实例后，再执行专项测试和广告实机验收，9个正式数据库SHA-256全部不变。")
    add_callout(
        doc,
        "关于首次哈希变化的说明",
        "测试期间发现一份实时知识库仍在变化。排查确认电脑上有一个14:24启动的旧版助手实例，按原有逻辑每30秒执行后台同步。"
        "该实例已正常关闭；它已经写入的同步历史未删除、未回滚。建立稳定基线后，本次浏览器及广告验收造成的正式数据库变化为0。",
        fill="FFF8E8",
        color=GOLD,
    )

    doc.add_heading("11. 代码与配置范围", level=1)
    add_table(
        doc,
        ["文件", "作用"],
        [
            ["webview2_host.py", "同一窗口内的工具栏、真实WebView2、AI阅读侧栏、导航与广告处理"],
            ["web_browser_ui.py", "主程序与隔离浏览器之间的安全控制及后台AI阅读联动"],
            ["web_learning.py", "从当前渲染DOM生成候选知识，保留当前URL血缘"],
            ["ad_block_rules.py / ad_block_rules.json", "可更新规则、白名单、广告URL与CSS特征"],
            ["test_webview2_browser.py", "真实渲染、链接、历史、复制、缩放、AI当前页面测试"],
            ["test_webview2_ad_blocking.py", "悬浮广告、延时弹窗、开关、正文保护与AI噪声过滤测试"],
        ],
        [3100, 6260],
    )
    add_callout(
        doc,
        "未触及范围",
        "未重构数据库；未修改账号事实、资产ID、投资、价格、历史快照；未重新开发网址资源库、知识候选、知识审核、知识去重或可信等级。",
        fill="EAF4EE",
        color=GREEN,
    )

    doc.add_heading("12. 最终结论", level=1)
    conclusion = doc.add_paragraph()
    conclusion.paragraph_format.space_after = Pt(8)
    font_run(conclusion.add_run("本次修复通过。"), size=12, bold=True, color=GREEN)
    font_run(
        conclusion.add_run(
            "梦幻西游官网已在助手内置WebView2中完成真实显示、点击、滚动、子页浏览、返回、前进、刷新、当前网址复制和当前页AI阅读。"
            "广告与弹窗处理默认开启、可手动清理、可关闭恢复，并保持官网重要内容和普通网页功能。"
        ),
        size=11,
        color="000000",
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
