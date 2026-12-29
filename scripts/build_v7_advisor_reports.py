from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(r"E:\开发者\梦幻西游\梦幻西游资料清洗器")
PRE_AUDIT = ROOT / "artifacts" / "v7" / "pre_database_audit.json"
PRE_OUT = Path(r"C:\Users\Administrator\Desktop\V7开发前项目状态分析报告.docx")

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "0B2545"
MUTED = "606A76"
LIGHT = "F2F4F7"
PALE_BLUE = "E8EEF5"
PALE_GREEN = "EAF5EE"
GREEN = "176B3A"
PALE_GOLD = "FFF7DF"
GOLD = "7A5A00"
PALE_RED = "FCEBEC"
RED = "9B1C1C"


def set_font(run, *, size=11, bold=None, color=INK, italic=None):
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def shade(cell, fill: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell(cell, width: int):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(width))
    tc_w.set(qn("w:type"), "dxa")
    tc_mar = tc_pr.find(qn("w:tcMar"))
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", 80), ("start", 120), ("bottom", 80), ("end", 120)):
        node = OxmlElement(f"w:{name}")
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_geometry(table, widths: list[int]):
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW")) or OxmlElement("w:tblW")
    if tbl_w.getparent() is None:
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd")) or OxmlElement("w:tblInd")
    if tbl_ind.getparent() is None:
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")
    layout = tbl_pr.find(qn("w:tblLayout")) or OxmlElement("w:tblLayout")
    if layout.getparent() is None:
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
        tr_pr = row._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit")
        tr_pr.append(cant)
        for index, cell in enumerate(row.cells):
            set_cell(cell, widths[index])


def repeat_header(row):
    node = OxmlElement("w:tblHeader")
    node.set(qn("w:val"), "true")
    row._tr.get_or_add_trPr().append(node)


def border_bottom(paragraph, color="D7DEE7", size="6"):
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), size)
    bottom.set(qn("w:space"), "3")
    bottom.set(qn("w:color"), color)
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def add_page_field(paragraph):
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


def configure(doc: Document, running_title: str):
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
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
    header = section.header
    hp = header.paragraphs[0]
    hr = hp.add_run(running_title)
    set_font(hr, size=9, color=MUTED)
    border_bottom(hp)
    footer = section.footer
    fp = footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = fp.add_run("梦幻账号成长投资助手  ·  第 ")
    set_font(r, size=9, color=MUTED)
    add_page_field(fp)
    r = fp.add_run(" 页")
    set_font(r, size=9, color=MUTED)


def add_title(doc, kicker: str, title: str, subtitle: str, metadata: list[tuple[str, str]]):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(20)
    p.paragraph_format.space_after = Pt(4)
    set_font(p.add_run(kicker), size=12, bold=True, color=BLUE)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    set_font(p.add_run(title), size=24, bold=True, color="000000")
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(18)
    set_font(p.add_run(subtitle), size=15, bold=True, color=DARK_BLUE)
    for label, value in metadata:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        set_font(p.add_run(f"{label}："), bold=True, color="000000")
        set_font(p.add_run(value), color="000000")
    rule = doc.add_paragraph()
    rule.paragraph_format.space_before = Pt(12)
    rule.paragraph_format.space_after = Pt(12)
    border_bottom(rule, BLUE, "14")


def add_table(doc, headers: list[str], rows: list[list[str]], widths: list[int]):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    repeat_header(table.rows[0])
    for i, text in enumerate(headers):
        shade(table.cell(0, i), LIGHT)
        p = table.cell(0, i).paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        set_font(p.add_run(text), size=9.5, bold=True, color=DARK_BLUE)
    for row in rows:
        cells = table.add_row().cells
        for i, text in enumerate(row):
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            set_font(p.add_run(str(text)), size=9.3)
    set_geometry(table, widths)
    return table


def add_callout(doc, title: str, body: str, *, fill=PALE_BLUE, color=DARK_BLUE):
    table = doc.add_table(rows=1, cols=1)
    repeat_header(table.rows[0])
    set_geometry(table, [9360])
    cell = table.cell(0, 0)
    shade(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    set_font(p.add_run(title), bold=True, color=color)
    p = cell.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    set_font(p.add_run(body), size=10.5)


def add_bullet(doc, text: str):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.5)
    p.paragraph_format.first_line_indent = Inches(-0.25)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.167
    set_font(p.add_run(text))


def build_pre_report() -> Path:
    audit = json.loads(PRE_AUDIT.read_text(encoding="utf-8"))
    main = audit["databases"][0]
    state = json.loads((ROOT / "PROJECT_STATE.json").read_text(encoding="utf-8"))
    doc = Document()
    configure(doc, "V7.0 开发前状态分析  |  正式数据只读基线")
    add_title(
        doc,
        "开发前状态报告",
        "梦幻账号成长投资助手",
        "V7.0 主动经营 AI 顾问全面增强工程",
        [
            ("当前正式版本", state["product"]["release_line"]),
            ("分析日期", "2026-08-17"),
            ("正式数据策略", "只读审计 + 9库在线备份；开发与测试使用隔离环境"),
            ("开发结论", "具备增量升级条件，V6.0 保持稳定作为回滚基线"),
        ],
    )
    add_callout(
        doc,
        "状态结论",
        "V6.0 的十二项顾问基础能力和发布链路均正常。V7 应在现有服务上增加主动经营编排、决策风格聚合、投资模拟、错误案例闭环和项目健康汇总，不建立第二套系统。",
        fill=PALE_GREEN,
        color=GREEN,
    )
    doc.add_page_break()

    doc.add_heading("1. 当前可验证基线", level=1)
    add_table(
        doc,
        ["检查项", "实际状态", "结论"],
        [
            ["V6顾问专项", "20项聚焦基线测试全部通过", "PASS"],
            ["正式数据库", f"{audit['database_count']}个，全部 integrity_check=ok", "PASS"],
            ["账号事实", f"账号{main['business_state']['accounts']}；快照{main['business_state']['snapshots']}", "保持只读"],
            ["资产事实", f"资产ID {main['business_state']['assets']}；当前使用43；已替换7", "保持只读"],
            ["投资记录", "8条", "保持只读"],
            ["正式发布", "V6.0安装版与正式发布封存存在", "可回滚"],
        ],
        [2300, 5360, 1700],
    )
    doc.add_heading("1.1 开发前保护", level=2)
    add_bullet(doc, "已创建正式9库在线备份：data/backups/production/20260817-233035-733331。")
    add_bullet(doc, "已生成机器可读审计：artifacts/v7/pre_database_audit.json。")
    add_bullet(doc, "V6.0正式发布封存继续保留，不覆盖、不删除。")

    doc.add_heading("2. V6能力与V7目标映射", level=1)
    rows = [
        ["每日老板汇报", "V6已有日简报与历史", "升级昨日变化、经营评分、前三问题、3-5项行动与风险"],
        ["执行计划", "V6已有任务生命周期", "增加今日、本周、阶段目标及幂等规划"],
        ["决策风格", "已有确认画像与个人经验", "聚合为User Decision Model V2；仍需确认门"],
        ["五开经营", "已有团队分析和首页", "增加当前/1月/3月/长期成长路线"],
        ["资产决策", "已有只读流转建议", "扩展装备、仓库、宝宝、灵饰、可出售资源与价值说明"],
        ["投资模拟", "已有投资分析与方案比较", "统一生成A/B/C成本、收益、风险与长期影响"],
        ["知识成长", "正式/候选/个人经验已分层", "增加冲突、重复与来源汇总"],
        ["错误学习", "已有回答反馈与经验候选", "增加原建议、用户修正、最终结果的错误案例闭环"],
        ["资料补全", "已有完整度提醒", "增加影响说明与最小补充建议"],
        ["代码维护", "已有只读功能定位", "增加搜索、关系和修改影响分析"],
        ["模型调度", "已有自动路由与故障切换", "增加能力、成本、成功率、耗时统计"],
        ["项目健康", "已有备份健康检查", "汇总数据库、备份、版本、测试和安装包"],
    ]
    add_table(doc, ["模块", "现有基础", "V7最小增量"], rows, [2100, 2800, 4460])

    doc.add_heading("3. 架构与数据影响评估", level=1)
    add_callout(
        doc,
        "统一主动经营闭环",
        "账号事实与已确认知识 → 经营状态摘要 → 主动发现 → 计划分层 → 用户执行/反馈 → 状态与案例记录 → 下次简报和建议排序",
    )
    add_table(
        doc,
        ["层级", "V7动作", "安全边界"],
        [
            ["数据层", "只新增分析记录或读取现有事实", "禁止推测补写账号字段"],
            ["分析层", "经营评分、完整度、资产和模型统计", "所有评分说明来源与局限"],
            ["决策层", "投资模拟、成长路线、行动排序", "不得把经验当公式或官方规则"],
            ["执行层", "计划状态与用户确认", "不自动游戏、不自动交易"],
            ["反馈层", "错误案例和已确认决策风格", "未确认内容不永久生效"],
        ],
        [1700, 3750, 3910],
    )
    doc.add_heading("3.1 预期数据库变化", level=2)
    add_bullet(doc, "仅分析库需要向前迁移，预计新增经营计划、错误案例和经营评估记录；正式账号库不改结构。")
    add_bullet(doc, "迁移必须支持旧分析库升级、空库初始化和更高版本拒绝，禁止只改版本号。")
    add_bullet(doc, "所有新历史类记录优先采用追加写入；状态修改仅用于明确的用户确认或任务状态流转。")

    doc.add_heading("4. 风险与控制措施", level=1)
    add_table(
        doc,
        ["风险", "影响", "控制措施", "验收标准"],
        [
            ["任务重复", "首页被重复计划淹没", "周期+来源幂等键，复用GrowthTaskService", "重复运行数量不增长"],
            ["画像越权", "未经确认影响建议", "只读取CONFIRMED；支持撤销和衰减", "拒绝后不进入上下文"],
            ["主动提醒打扰", "降低长期使用价值", "最多3-5项，按风险和用户兴趣排序", "普通用户视角PASS"],
            ["模型统计不实", "错误路由", "基于真实usage记录计算，缺成本标未确认", "requested/actual可追溯"],
            ["资产建议误执行", "破坏正式资产", "只读输出，禁止自动装备/交易/出售", "资产ID前后一致"],
            ["发布回归", "V6能力受损", "完整回归+两次冷启动+桌面入口", "0失败、0错误"],
        ],
        [1900, 2100, 3460, 1900],
    )

    doc.add_heading("5. 五身份交叉验证门槛", level=1)
    add_table(
        doc,
        ["身份", "核心问题", "必须通过的判断"],
        [
            ["普通用户", "是否好懂、好用、不过度打扰", "默认不显示数据库字段；行动不超过5项"],
            ["梦幻顾问", "是否真正结合账号、资产、攻略和阶段", "结论有事实依据且能说明暂不建议"],
            ["软件工程", "是否复用、可测试、可维护", "无第二套系统；迁移和异常路径有测试"],
            ["数据安全", "是否可能污染正式事实", "9库哈希、资产ID、快照、投资前后一致"],
            ["未来维护者", "是否可追溯、可回滚", "治理、日志、报告、安装包和封存齐全"],
        ],
        [1700, 3500, 4160],
    )
    add_callout(
        doc,
        "开发准入结论",
        "当前基线与备份均合格，可以进入V7增量开发。发布条件仍是五身份、完整回归、安装、冷启动和数据审计全部PASS。",
        fill=PALE_GREEN,
        color=GREEN,
    )

    doc.core_properties.title = "V7开发前项目状态分析报告"
    doc.core_properties.subject = "梦幻账号成长投资助手V7.0开发前基线、影响与风险"
    doc.core_properties.author = "Codex"
    doc.core_properties.comments = "standard_business_brief + memo_masthead；CJK字体为Microsoft YaHei命名覆盖。"
    doc.core_properties.created = datetime(2026, 8, 17, 23, 31, 0)
    doc.core_properties.modified = datetime(2026, 8, 17, 23, 31, 0)
    PRE_OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(PRE_OUT)
    print(PRE_OUT)
    return PRE_OUT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pre", action="store_true")
    args = parser.parse_args()
    if args.pre:
        build_pre_report()
        return
    parser.error("当前必须指定 --pre；最终验收报告在开发完成后生成")


if __name__ == "__main__":
    main()
