from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_每日活动智能攻略与实时活动事实系统V1开发测试报告.docx")
ACCEPTANCE = ROOT / "artifacts" / "daily_activity_v1_acceptance_20260815-094346.json"
AUDIT = ROOT / "artifacts" / "daily_activity_v1_post_release_audit_20260815.json"
SCREEN_ROOT = ROOT / ".qa" / "daily_activity_v1_20260815"
EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"


NAVY = "173A5E"
BLUE = "1F6F8B"
LIGHT_BLUE = "EAF4F8"
GREEN = "197149"
LIGHT_GREEN = "EAF6EF"
AMBER = "9A6400"
LIGHT_AMBER = "FFF6DF"
RED = "A83A32"
LIGHT_GRAY = "F4F6F8"
MID_GRAY = "6B7280"
WHITE = "FFFFFF"


def _shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def _set_cell_text(cell, text: str, *, bold: bool = False, color: str = "202830") -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run(str(text))
    run.bold = bold
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor.from_string(color)
    run.font.name = "Microsoft YaHei UI"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def _table(doc: Document, headers: list[str], rows: list[list[str]], widths=None):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    for index, header in enumerate(headers):
        _shade(table.rows[0].cells[index], NAVY)
        _set_cell_text(table.rows[0].cells[index], header, bold=True, color=WHITE)
    for row_index, row in enumerate(rows):
        cells = table.add_row().cells
        for index, value in enumerate(row):
            if row_index % 2 == 1:
                _shade(cells[index], LIGHT_GRAY)
            _set_cell_text(cells[index], value)
    if widths:
        for row in table.rows:
            for index, width in enumerate(widths):
                row.cells[index].width = Cm(width)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def _heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_paragraph(style=f"Heading {level}")
    paragraph.add_run(text)


def _body(doc: Document, text: str, *, bold_prefix: str = "") -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.line_spacing = 1.2
    if bold_prefix and text.startswith(bold_prefix):
        paragraph.add_run(bold_prefix).bold = True
        paragraph.add_run(text[len(bold_prefix):])
    else:
        paragraph.add_run(text)


def _bullet(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.space_after = Pt(3)
    paragraph.add_run(text)


def _callout(doc: Document, title: str, body: str, fill: str, color: str) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.cell(0, 0)
    _shade(cell, fill)
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_before = Pt(7)
    paragraph.paragraph_format.space_after = Pt(7)
    run = paragraph.add_run(f"{title}　")
    run.bold = True
    run.font.color.rgb = RGBColor.from_string(color)
    paragraph.add_run(body)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def _picture(doc: Document, path: Path, caption: str, width: float = 6.65) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(path), width=Inches(width))
    caption_p = doc.add_paragraph(caption)
    caption_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption_p.paragraph_format.space_after = Pt(8)
    for run in caption_p.runs:
        run.italic = True
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor.from_string(MID_GRAY)


def _add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("第 ")
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instruction, end))
    paragraph.add_run(" 页")


def _configure(doc: Document) -> None:
    section = doc.sections[0]
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.7)
    section.left_margin = Cm(1.9)
    section.right_margin = Cm(1.9)
    section.header_distance = Cm(0.8)
    section.footer_distance = Cm(0.8)
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Microsoft YaHei UI"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    normal.font.size = Pt(10)
    normal.font.color.rgb = RGBColor(32, 40, 48)
    for level, size, color in ((1, 17, NAVY), (2, 13, BLUE), (3, 11, NAVY)):
        style = styles[f"Heading {level}"]
        style.font.name = "Microsoft YaHei UI"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(10)
        style.paragraph_format.space_after = Pt(5)
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = header.add_run("梦幻账号成长投资助手｜每日活动事实系统 V1")
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor.from_string(MID_GRAY)
    _add_page_number(section.footer.paragraphs[0])


def build() -> Path:
    acceptance = json.loads(ACCEPTANCE.read_text(encoding="utf-8"))
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    doc = Document()
    _configure(doc)

    cover = doc.add_paragraph()
    cover.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cover.paragraph_format.space_before = Pt(44)
    title = cover.add_run("梦幻账号成长投资助手\n每日活动智能攻略与实时活动事实系统 V1")
    title.bold = True
    title.font.size = Pt(25)
    title.font.color.rgb = RGBColor.from_string(NAVY)
    subtitle = doc.add_paragraph("开发测试报告")
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.runs[0].font.size = Pt(18)
    subtitle.runs[0].font.color.rgb = RGBColor.from_string(BLUE)
    doc.add_paragraph()
    _callout(
        doc,
        "交付结论",
        "功能已完成；实时活动只接受有来源、已确认的事实，找不到可靠当天活动时明确显示“暂无已确认活动”，不让 AI 推测。",
        LIGHT_GREEN,
        GREEN,
    )
    metadata = doc.add_paragraph()
    metadata.alignment = WD_ALIGN_PARAGRAPH.CENTER
    metadata.add_run(
        "验收日期：2026-08-15（星期六）\n"
        "验收对象：威海卫109五开（6个账号）\n"
        "正式版：Windows EXE / production"
    )
    doc.add_page_break()

    _heading(doc, "1. 执行摘要")
    _table(
        doc,
        ["验收项", "结果", "证据"],
        [
            ["每日活动一级导航", "通过", "首页真实截图显示“每日活动”入口"],
            ["当前日期", "2026-08-15 星期六", "读取 Windows 系统日期"],
            ["当天特殊活动", "0项", "无已确认事实时不生成假活动"],
            ["固定日常", "2项", "钟馗捉鬼、乌鸡国副本（固定玩法）"],
            ["历史攻略", "1项", "天罡地煞：未确认今日开放"],
            ["V4攻略精确联动", "3/3", "activity_code → document_id → GuideDecisionEngine"],
            ["不存在活动保护", "通过", "测试活动XXX返回“未找到对应活动”"],
            ["全量回归", "422/422", "最终全量 unittest 通过"],
            ["正式数据库", "9/9完整", "PRAGMA integrity_check=ok"],
        ],
        widths=[4.2, 3.2, 9.0],
    )
    _callout(
        doc,
        "重要边界",
        "页面中“今日推荐”仅表示已确认的固定日常在当天可作为入口查看，不表示限时活动开放；副本能否进入仍受玩家自己的副本周期与进度限制。",
        LIGHT_AMBER,
        AMBER,
    )

    _heading(doc, "2. 实现架构")
    _body(
        doc,
        "本次没有建立第二套攻略库。每日活动页只负责活动事实与日期判断，攻略内容继续复用现有V4攻略中心和决策规则。",
    )
    _table(
        doc,
        ["层级", "职责", "关键安全规则"],
        [
            ["ActivityFactStore", "保存活动ID、日期、来源、可信等级、状态", "仅CONFIRMED且S/A来源可进入当天列表"],
            ["DailyActivityService", "按精确活动ID读取详情并联动账号适配", "不存在ID不做模糊替代"],
            ["GuideDecisionEngine", "读取V4攻略文档和决策规则", "攻略不能反推活动开放日期"],
            ["ActivityRecommendationEngine", "对1、2、3、4、6号参战账号做适配", "5号辅助/摆摊号不参与战斗评分"],
            ["DailyActivityUI", "展示当天、固定日常、历史攻略与详情页", "无证据时显示暂无，不调用模型补猜"],
        ],
        widths=[3.6, 7.0, 6.0],
    )
    _body(
        doc,
        "调用链：Windows日期 → ActivityFactStore → 精确activity_code → 已有关联document_id → GuideDecisionEngine(V4) → 账号适配 → 页面展示。",
    )

    _heading(doc, "3. 活动事实与来源")
    details = acceptance["details"]
    _table(
        doc,
        ["活动ID / 代码", "页面名称", "来源与等级", "当天状态", "V4文档ID"],
        [
            [
                f"{row['activity_id']}\n{code}",
                row["activity_name"],
                f"{row['source_title']}\nA 级",
                "今天开放" if row["open_today"] else "未确认今天开放",
                str(row["guide_document_id"]),
            ]
            for code, row in details.items()
        ],
        widths=[4.0, 3.4, 6.1, 2.7, 4.2],
    )
    _bullet(doc, "钟馗捉鬼来源：https://xyq.netease.com/portal.php?aid=11118&mod=view")
    _bullet(doc, "乌鸡国副本来源：https://xyq.netease.com/forum.php?mod=viewthread&tid=7428707")
    _bullet(doc, "天罡地煞来源：https://xyq.netease.com/thread-7501528-1-1.html")
    _body(
        doc,
        "2026-08-15 的活动事实库中没有可核验的限时特殊活动记录，所以“今日已确认特殊活动”显示为空；这是正确的拒绝编造行为。",
    )

    _heading(doc, "4. 正式界面验收")
    _picture(doc, SCREEN_ROOT / "daily_activity_home.png", "图1  正式数据环境的“每日活动”首页：真实日期、固定日常、历史攻略与安全说明")
    _picture(doc, SCREEN_ROOT / "daily_activity_ghost_detail.png", "图2  钟馗捉鬼详情：活动ID、来源、可信等级及开放状态完整显示")
    _picture(doc, SCREEN_ROOT / "daily_activity_tiangang_detail.png", "图3  天罡地煞显示为历史攻略，明确“今天开放：否/未确认”")

    _heading(doc, "5. 关键真实场景结果")
    _table(
        doc,
        ["测试场景", "预期", "实际结果"],
        [
            ["打开每日活动", "读取当前日期", "2026-08-15，星期六"],
            ["点击钟馗捉鬼", "进入精确攻略与账号分析", "DOC-8EC4EB194ED4AC57；V4已调用；结论CONDITIONAL"],
            ["点击乌鸡国副本", "读取副本攻略", "DOC-A46C08DBD6B77FFC；V4已调用；注明副本周期限制"],
            ["点击天罡地煞", "不把历史攻略当今日开放", "open_today=false；显示历史攻略；结论CONDITIONAL"],
            ["测试活动XXX", "不得找相似攻略代替", "返回“未找到对应活动”"],
            ["切换日期", "日期缓存按天隔离", "2026-08-14/15/16分别生成日期缓存；均无虚构特殊活动"],
            ["5号辅助账号", "不参与战斗评分", "账号适配规则继续排除5号战斗建议"],
        ],
        widths=[4.3, 5.7, 7.3],
    )

    _heading(doc, "6. 数据库与正式数据保护")
    protected = acceptance["protected_account_tables_after"]
    _table(
        doc,
        ["正式对象", "记录数", "验收前后"],
        [
            ["账号档案", str(protected["accounts"]["count"]), "内容哈希一致"],
            ["账号快照", str(protected["account_snapshots"]["count"]), "内容哈希一致"],
            ["资产注册表", str(protected["asset_registry"]["count"]), "50个asset_id保持不变"],
            ["资产当前状态", str(protected["asset_current_states"]["count"]), "内容哈希一致"],
            ["投资记录", str(protected["investment_records"]["count"]), "8条保持不变"],
            ["数据血缘", str(protected["data_lineage_records"]["count"]), "280条保持不变"],
        ],
        widths=[5.0, 3.0, 9.0],
    )
    activity_counts = audit["databases"]["analysis"]["activity_counts"]
    _body(
        doc,
        "本次正式新增/更新仅位于分析库的活动事实、精确攻略关联、按日缓存、审计记录和既有活动推荐数据。最终活动数据："
        f"规则{activity_counts['activity_rules']}条、事实{activity_counts['activity_facts']}条、"
        f"精确关联{activity_counts['activity_guide_links']}条、日期缓存{activity_counts['activity_daily_cache']}条、"
        f"事实审计{activity_counts['activity_fact_audit']}条。",
    )
    _callout(
        doc,
        "数据安全结论",
        "9个正式SQLite数据库完整性全部正常；除分析库允许的活动数据与缓存外，其余正式业务表语义内容未变化。账号、装备、宝宝、资产、投资、价格和知识正文均未被本功能改写。",
        LIGHT_GREEN,
        GREEN,
    )

    _heading(doc, "7. 测试与发布")
    _table(
        doc,
        ["测试层", "数量", "结果"],
        [
            ["每日活动专项", "6", "6/6通过"],
            ["V4.6 + 每日活动 + UI定向回归", "46", "46/46通过"],
            ["全量自动化回归", "422", "422/422通过"],
            ["正式数据库完整性", "9", "9/9为ok"],
            ["桌面快捷方式冷启动", "2", "3.47秒、3.11秒；窗口标题均为正式数据"],
        ],
        widths=[6.1, 3.0, 8.0],
    )
    _body(doc, f"正式程序：{EXE}")
    _body(doc, "桌面快捷方式：C:\\Users\\Administrator\\Desktop\\梦幻账号成长投资助手.lnk")
    _body(doc, "快捷方式参数：--environment production")
    _body(doc, "发布包已包含 activity_facts_v1.json，冷启动后活动事实与页面均可正常加载。")

    _heading(doc, "8. 结论与使用说明")
    _bullet(doc, "点击左侧“每日活动”即可查看当前日期下的已确认活动事实。")
    _bullet(doc, "点击活动名称进入四个详情页签：基本信息、AI账号适配、完整攻略、我的账号建议。")
    _bullet(doc, "“固定日常”不代表限时活动；“历史攻略”不代表今天开放。")
    _bullet(doc, "当活动资料或开放时间没有可靠来源时，系统会明确显示未确认，不生成猜测。")
    _bullet(doc, "后续若要增加新活动，应先补充来源、日期和审核状态，再进入当天列表。")
    _callout(
        doc,
        "最终判定",
        "《每日活动智能攻略与实时活动事实系统V1》已完成开发、真实账号联动、日期与来源验收、全量回归、Windows重新打包和双冷启动验证。",
        LIGHT_BLUE,
        BLUE,
    )

    _heading(doc, "附录：交付证据路径")
    _bullet(doc, str(ACCEPTANCE))
    _bullet(doc, str(AUDIT))
    _bullet(doc, str(SCREEN_ROOT))
    _bullet(doc, str(EXE))
    _bullet(doc, str(OUTPUT))

    core = doc.core_properties
    core.title = "梦幻账号成长投资助手_每日活动智能攻略与实时活动事实系统V1开发测试报告"
    core.subject = "每日活动事实、V4攻略联动、正式数据安全与Windows发布验收"
    core.author = "Codex"
    core.keywords = "梦幻西游,每日活动,ActivityFactStore,V4攻略,正式数据"
    core.comments = f"生成时间：{datetime.now().astimezone().isoformat(timespec='seconds')}"

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    build()
