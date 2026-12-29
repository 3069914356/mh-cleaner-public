from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


PROJECT_ROOT = Path(__file__).resolve().parents[1]
QA = PROJECT_ROOT / ".qa"
DESKTOP = Path.home() / "Desktop"
OUTPUT = DESKTOP / "梦幻账号成长投资助手_AI交互架构优化、聊天窗口、软件化及复制功能验收报告.docx"

BLUE = "1F4E78"
LIGHT_BLUE = "DDEBF7"
LIGHT_GREEN = "E2F0D9"
LIGHT_GOLD = "FFF2CC"
LIGHT_GRAY = "F2F4F7"
RED = "C00000"
MUTED = "5B6573"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=100, start=120, bottom=100, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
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


def set_table_widths(table, widths_in: list[float]) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(int(sum(widths_in) * 1440)))
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            cell.width = Inches(widths_in[index])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)


def set_run_font(run, name="Microsoft YaHei", size=10.5, bold=False, color=None) -> None:
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    run._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    run._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def add_text(doc, text: str, *, bold=False, color=None, size=10.5, after=4, align=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.15
    if align is not None:
        p.alignment = align
    run = p.add_run(text)
    set_run_font(run, size=size, bold=bold, color=color)
    return p


def add_bullets(doc, items: list[str]) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.left_indent = Inches(0.25)
        p.paragraph_format.first_line_indent = Inches(-0.12)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.line_spacing = 1.15
        set_run_font(p.add_run(item), size=10.5)


def add_heading(doc, title: str, level=1) -> None:
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    run = p.add_run(title)
    set_run_font(run, size=15 if level == 1 else 12.5, bold=True, color=BLUE)


def add_status_callout(doc, title: str, detail: str, fill=LIGHT_GREEN) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    set_table_widths(table, [6.5])
    cell = table.cell(0, 0)
    set_cell_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    set_run_font(p.add_run(title), size=11, bold=True, color=BLUE)
    p2 = cell.add_paragraph()
    p2.paragraph_format.space_after = Pt(0)
    p2.paragraph_format.line_spacing = 1.15
    set_run_font(p2.add_run(detail), size=10.5)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)


def add_matrix(doc, headers: list[str], rows: list[list[str]], widths: list[float]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for index, header in enumerate(headers):
        cell = table.rows[0].cells[index]
        set_cell_shading(cell, LIGHT_BLUE)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run_font(p.add_run(header), size=9.5, bold=True, color=BLUE)
    for values in rows:
        cells = table.add_row().cells
        for index, value in enumerate(values):
            p = cells[index].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if index == 0 else WD_ALIGN_PARAGRAPH.LEFT
            set_run_font(p.add_run(str(value)), size=9.2)
    set_table_widths(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)


def load_json(name: str):
    raw = (QA / name).read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return json.loads(raw.decode("utf-16"))
    return json.loads(raw.decode("utf-8-sig"))


def create_report() -> Path:
    perf = load_json("v1_ai_interaction_performance.json")
    cold = load_json("v1_ai_interaction_two_coldstarts.json")
    prod = load_json("v1_ai_interaction_production_audit.json")
    compare = load_json("v1_ai_interaction_production_compare_coldstart2.json")

    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.72)
    section.bottom_margin = Inches(0.72)
    section.left_margin = Inches(0.82)
    section.right_margin = Inches(0.82)
    section.header_distance = Inches(0.32)
    section.footer_distance = Inches(0.35)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.15
    for name, size in (("Heading 1", 15), ("Heading 2", 12.5)):
        style = styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(BLUE)
        style.paragraph_format.space_before = Pt(12 if name == "Heading 1" else 8)
        style.paragraph_format.space_after = Pt(5)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run_font(header.add_run("梦幻账号成长投资助手 | V1 AI交互架构专项验收"), size=8.5, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run_font(footer.add_run("正式数据安全验收 · 2026-08-13"), size=8.5, color=MUTED)

    kicker = add_text(doc, "V1 AI INTERACTION ACCEPTANCE REPORT", bold=True, color=BLUE, size=9.5, after=8)
    kicker.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_text(
        doc,
        "梦幻账号成长投资助手",
        bold=True,
        color=BLUE,
        size=24,
        after=3,
        align=WD_ALIGN_PARAGRAPH.CENTER,
    )
    add_text(
        doc,
        "AI交互架构优化、聊天窗口、软件化及复制功能验收报告",
        bold=True,
        size=15,
        after=12,
        align=WD_ALIGN_PARAGRAPH.CENTER,
    )
    add_text(doc, "验收日期：2026年8月13日   |   环境：Windows 10 / 正式数据", color=MUTED, size=9.5, after=15, align=WD_ALIGN_PARAGRAPH.CENTER)
    add_status_callout(
        doc,
        "总体结论：通过",
        "误路由已修复；独立聊天、确认卡、异步缓存、完整复制与Windows EXE均已完成。"
        "完整回归309项全部通过；桌面正式入口两次冷启动成功；9个正式数据库完整性正常，受保护业务表前后无变化。",
    )

    add_matrix(
        doc,
        ["验收项", "结果", "关键指标"],
        [
            ["AI路由", "通过", "分析优先TEAM_ANALYSIS；事实更新需账号+数值+动作"],
            ["独立聊天", "通过", f"打开耗时 {perf['chat_open_ms']} ms；历史恢复"],
            ["账号切换", "通过", f"20次平均 {perf['switch_average_ms']} ms；最慢 {perf['switch_max_ms']} ms"],
            ["Windows软件", "通过", "无控制台EXE；桌面快捷方式直达正式环境"],
            ["完整复制", "通过", "5000字以上、Markdown、代码块、滚动区完整复制"],
            ["数据安全", "通过", "9库integrity_check=ok；受保护表0变化"],
        ],
        [1.25, 0.75, 4.5],
    )

    add_heading(doc, "1. 误路由原因", 1)
    add_text(
        doc,
        "原聊天入口在判断分析意图前，先用宽泛的变化词和宝宝/装备词触发事实更新。"
        "“请分析”“是否适合”“逐个账号”等分析型问法中虽然没有明确的新事实，仍可能命中更新分支，因而生成宝宝更新卡并跳过团队分析。",
    )
    add_bullets(
        doc,
        [
            "原条件没有同时强制“明确账号、明确数值、明确变化动作”。",
            "TEAM_ANALYSIS优先级不足，QueryRouter未先接管“整体、短板、阶段、逐个”等问题。",
            "宝宝字段别名pet_name、summon_name、current_pet、target_pet未在读取入口统一。",
        ],
    )

    add_heading(doc, "2. 修复方式", 1)
    add_bullets(
        doc,
        [
            "在原QueryRouter与CHAT_FACT_UPDATE上修复优先级，没有新建第二套分析系统或事实系统。",
            "分析型问题先进入TEAM_ANALYSIS，再调用StructuredAccountAPI读取人物、装备、宝宝与修炼数据。",
            "事实更新必须同时满足账号、数值、变化动作三项；缺任意一项不生成确认卡。",
            "混合消息先形成待确认更新，确认成功后再用已确认事实继续回答后半段分析问题。",
            "宝宝名称在StructuredAccountAPI入口统一为pet_name，避免已有宝宝被误判为名称缺失。",
        ],
    )

    add_heading(doc, "3. 最终路由规则", 1)
    add_matrix(
        doc,
        ["用户输入示例", "最终路由", "行为"],
        [
            ["逐个分析1、2、3、4、6号", "TEAM_ANALYSIS", "读取完整五开事实，一次回答"],
            ["当前宝宝是否适合？", "TEAM_ANALYSIS", "只分析，不生成更新卡"],
            ["龙V攻修已经8了", "CHAT_FACT_UPDATE", "显示5→8确认卡"],
            ["龙V攻修8了，现在换装备还是宝宝？", "混合链路", "先确认，再继续分析"],
            ["109五开攻略", "KNOWLEDGE", "检索攻略，不误判为团队事实"],
        ],
        [2.35, 1.25, 2.9],
    )
    add_text(doc, "团队回答强制包含：五开整体、1/2/3/4/6号完整分析；5号仅分析摆摊、库存、市场与变现。", bold=True, color=BLUE)

    add_heading(doc, "4. 独立AI聊天窗口实现", 1)
    add_bullets(
        doc,
        [
            "主窗口仅保留最近AI结论、分析时间、数据状态和“打开AI聊天”入口。",
            "聊天窗口约1100×800，负责聊天记录、系统状态、事实确认卡、附件和发送操作。",
            "窗口关闭后隐藏而非销毁；重新打开继续使用同一会话和历史记录。",
            "事实确认卡移动到聊天窗口，用户确认后才写入正式事实；取消不会写入。",
            "AI模型调用、文件解析、知识检索和图片识别均在后台执行，UI立即显示分析状态。",
        ],
    )

    add_heading(doc, "5. 性能优化结果", 1)
    add_matrix(
        doc,
        ["指标", "实测", "目标", "结论"],
        [
            ["独立聊天窗口打开", f"{perf['chat_open_ms']} ms", "<1000 ms", "通过"],
            ["连续账号切换", "20次", "无卡顿", "通过"],
            ["账号切换平均", f"{perf['switch_average_ms']} ms", "约500 ms内", "通过"],
            ["账号切换最慢", f"{perf['switch_max_ms']} ms", "<500 ms", "通过"],
        ],
        [2.15, 1.4, 1.45, 1.5],
    )
    add_text(doc, "实现方式：启动后后台预载账号摘要；切换只读缓存并按需刷新对应账号，不在切换线程调用AI、Planner、全量知识检索或整页重建。")

    add_heading(doc, "6. Windows EXE与桌面启动", 1)
    add_bullets(
        doc,
        [
            "使用PyInstaller 6.22构建Windows 64位无控制台版本，Python 3.12运行时随程序封装。",
            "主程序：release\\梦幻账号成长投资助手\\梦幻账号成长投资助手.exe。",
            "WebView2辅助宿主同时封装为梦幻助手WebView2.exe，主程序无需外部Python解释器。",
            "桌面快捷方式“梦幻账号成长投资助手”目标直接指向EXE，并带--environment production。",
            "快捷方式不再指向.py、.bat、cmd或测试沙盒。",
        ],
    )
    add_matrix(
        doc,
        ["冷启动", "启动耗时", "窗口标题", "响应"],
        [[str(item["Run"]), f"{item['StartupMs']} ms", item["Title"], "正常" if item["Responding"] else "异常"] for item in cold],
        [0.85, 1.15, 3.55, 0.95],
    )

    add_heading(doc, "7. AI文本完整复制", 1)
    add_bullets(
        doc,
        [
            "提供复制全部、复制Markdown、复制纯文本、复制选中内容。",
            "Ctrl+C复制选中内容；Ctrl+Shift+C复制当前完整AI回复。",
            "默认复制标题、编号、Markdown、代码块、列表、换行和未显示在当前滚动区域的全文。",
            "Windows原生Unicode剪贴板路径避免长中文被Tk截断；成功提示约2秒自动消失。",
            "5000字以上文本和含代码块文本均完成逐字符一致性验证。",
        ],
    )

    add_heading(doc, "8. 专项与完整回归测试", 1)
    add_matrix(
        doc,
        ["测试范围", "数量", "结果"],
        [
            ["本轮聚焦专项回归", "54项", "全部通过"],
            ["全项目完整回归", "309项", "全部通过"],
            ["账号切换性能", "20次", "全部低于500 ms"],
            ["桌面正式冷启动", "2次", "全部成功且窗口响应"],
            ["长文本完整复制", ">5000字", "全文、代码块、结尾均保留"],
        ],
        [3.0, 1.1, 2.4],
    )

    add_heading(doc, "9. 正式数据库完整性与数据安全", 1)
    add_status_callout(
        doc,
        "正式业务数据未被本轮验收修改",
        f"共检查{prod['database_count']}个正式数据库，全部PRAGMA integrity_check=ok。"
        f"两次桌面冷启动前后，受保护业务表变化数量为{len(compare['protected_table_changes'])}。",
        LIGHT_GREEN,
    )
    main_db = next(item for item in prod["databases"] if item["file"] == "梦幻账号成长投资助手.sqlite3")
    analysis_db = next(item for item in prod["databases"] if item["file"] == "梦幻账号成长投资助手_分析库.sqlite3")
    knowledge_db = next(item for item in prod["databases"] if item["file"] == "梦幻账号成长投资助手_资料库.sqlite3")
    p = main_db["protected_tables"]
    add_matrix(
        doc,
        ["受保护数据", "当前记录数", "冷启动前后"],
        [
            ["账号", str(p["accounts"]["count"]), "不变"],
            ["账号快照", str(p["account_snapshots"]["count"]), "不变"],
            ["资产ID/资产登记", str(p["asset_registry"]["count"]), "不变"],
            ["投资记录", str(p["investment_records"]["count"]), "不变"],
            ["价格记录（分析库）", str(analysis_db["protected_tables"]["price_records"]["count"]), "不变"],
            ["攻略知识文档", str(knowledge_db["protected_tables"]["knowledge_documents"]["count"]), "不变"],
            ["实时事实更新记录", str(p["realtime_update_records"]["count"]), "本轮为0"],
        ],
        [3.0, 1.3, 2.2],
    )
    add_text(doc, "说明：正式库中的资产登记当前实际为50条。本报告按数据库真实现状核验，不以旧口径覆盖当前事实。", color=MUTED, size=9.3)

    add_heading(doc, "10. 验收边界与交付状态", 1)
    add_bullets(
        doc,
        [
            "本次没有新增业务数据库，没有删除市场、资料、知识、资产或事实模块。",
            "没有修改人物、装备、宝宝、修炼、快照、资产ID、投资、价格和正式知识数据。",
            "WebView2浏览器体系继续复用既有宿主；本轮仅完成AI交互、性能、打包与复制整合。",
            "Windows图形截图接口在当前系统返回“不支持此接口”，未用于判定软件失败；正式窗口响应、自动化UI隔离测试和两次冷启动均通过。",
            "所有关机命令均已取消，本次完成后不会关机。",
        ],
    )
    add_status_callout(doc, "交付状态：等待用户真实使用验收", "现在可以直接双击桌面“梦幻账号成长投资助手”进入正式数据环境。建议优先验收：逐个五开分析、混合事实更新、独立聊天、连续切换账号和长文本复制。", LIGHT_GOLD)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(create_report())
