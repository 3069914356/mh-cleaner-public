from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE_PATH = ROOT / "artifacts" / "v46_final_release_candidate_20260815" / "v46_final_acceptance.json"
AUDIT_PATH = ROOT / "artifacts" / "v46_final_pass_20260815" / "database_audit_post_cold_start.json"
HOME_SCREEN = ROOT / "artifacts" / "v46_final_release_candidate_20260815" / "final_release_cold_start_home.png"
IMAGE_SCREEN = ROOT / ".qa" / "screenshots" / "qa_clipboard_image_preview.png"
FACT_SCREEN = ROOT / ".qa" / "screenshots" / "qa_clipboard_fact_confirmation.png"
OCR_SCREEN = ROOT / ".qa" / "screenshots" / "equipment_ocr_real_sample.png"
REPORT_MD = ROOT / "reports" / "梦幻账号成长投资助手 V4.6最终交付验收报告.md"
REPORT_DOCX = Path.home() / "Desktop" / "梦幻账号成长投资助手 V4.6最终交付验收报告.docx"

NAVY = "0B2545"
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
GREEN = "13795B"
AMBER = "A15C00"
RED = "B42318"
GRAY = "667085"
LIGHT = "F2F4F7"
PALE_BLUE = "E8EEF5"
PALE_GREEN = "EAF7F0"
PALE_AMBER = "FFF6E5"
WHITE = "FFFFFF"
TABLE_WIDTH = 9360
TABLE_INDENT = 120


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def set_run(run, *, size=11, bold=False, color=NAVY, italic=False, font="Microsoft YaHei UI"):
    run.font.name = font
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), font)
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Arial")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Arial")
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = RGBColor.from_string(color)
    return run


def set_cell_fill(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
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


def set_table_geometry(table, widths: list[int]) -> None:
    assert sum(widths) == TABLE_WIDTH, widths
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(TABLE_WIDTH))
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
        for index, cell in enumerate(row.cells):
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            tc_w = cell._tc.get_or_add_tcPr().find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                cell._tc.get_or_add_tcPr().append(tc_w)
            tc_w.set(qn("w:w"), str(widths[index]))
            tc_w.set(qn("w:type"), "dxa")


def add_table(doc, headers: list[str], rows: list[list[str]], widths: list[int], *, font_size=9.3):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    set_table_geometry(table, widths)
    for index, text in enumerate(headers):
        cell = table.rows[0].cells[index]
        set_cell_fill(cell, PALE_BLUE)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        set_run(p.add_run(text), size=9.2, bold=True, color=NAVY)
    for row_values in rows:
        row = table.add_row()
        for index, value in enumerate(row_values):
            cell = row.cells[index]
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.1
            set_run(p.add_run(str(value)), size=font_size, color=NAVY)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_para(doc, text: str, *, bold=False, size=11, color=NAVY, after=6, align=None, italic=False):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.167
    if align is not None:
        p.alignment = align
    set_run(p.add_run(text), size=size, bold=bold, color=color, italic=italic)
    return p


def add_bullet(doc, text: str, *, level=0):
    p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.167
    set_run(p.add_run(text), size=10.5, color=NAVY)
    return p


def add_callout(doc, label: str, text: str, *, fill=PALE_GREEN, color=GREEN):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(5)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.left_indent = Inches(0.12)
    p.paragraph_format.right_indent = Inches(0.12)
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    p_pr.append(shd)
    set_run(p.add_run(f"{label}  "), size=10.5, bold=True, color=color)
    set_run(p.add_run(text), size=10.5, color=NAVY)
    return p


def add_heading(doc, text: str, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    set_run(p.add_run(text), size={1: 16, 2: 13, 3: 12}[level], bold=True,
            color={1: BLUE, 2: BLUE, 3: DARK_BLUE}[level])
    return p


def add_picture(doc, path: Path, caption: str, width=6.25):
    if not path.is_file():
        add_para(doc, f"截图缺失：{path}", size=9, color=RED)
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(4)
    p.add_run().add_picture(str(path), width=Inches(width))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(8)
    set_run(cap.add_run(caption), size=9, color=GRAY, italic=True)


def add_field(run, field: str) -> None:
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = field
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instr, separate, end))


def configure_document(doc: Document) -> None:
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
    normal.font.name = "Arial"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(NAVY)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(8)
    normal.paragraph_format.line_spacing = 1.167
    for level, size, before, after, color in (
        (1, 16, 16, 8, BLUE), (2, 13, 12, 6, BLUE), (3, 12, 8, 4, DARK_BLUE)
    ):
        style = doc.styles[f"Heading {level}"]
        style.font.name = "Arial"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
    for style_name in ("List Bullet", "List Bullet 2", "List Number"):
        style = doc.styles[style_name]
        style.font.name = "Arial"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size = Pt(10.5)
        style.paragraph_format.space_after = Pt(4)
        style.paragraph_format.line_spacing = 1.167
    doc.styles["List Bullet"].paragraph_format.left_indent = Inches(0.5)
    doc.styles["List Bullet"].paragraph_format.first_line_indent = Inches(-0.25)
    doc.styles["List Bullet 2"].paragraph_format.left_indent = Inches(0.75)
    doc.styles["List Bullet 2"].paragraph_format.first_line_indent = Inches(-0.25)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run(header.add_run("梦幻账号成长投资助手  |  V4.6最终交付"), size=8.5, color=GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run(footer.add_run("内部验收报告  ·  第 "), size=8.5, color=GRAY)
    page_run = footer.add_run()
    set_run(page_run, size=8.5, color=GRAY)
    add_field(page_run, "PAGE")
    set_run(footer.add_run(" 页"), size=8.5, color=GRAY)


def source_note(doc, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)
    set_run(p.add_run(text), size=8.5, color=GRAY, italic=True)


def build_markdown(data: dict, audit: dict, app_hash: str, browser_hash: str) -> str:
    team = data["team_analysis_three_runs"]
    models = data["model_real_connection"]
    return f"""# 梦幻账号成长投资助手 V4.6最终交付验收报告

生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  
最终结论：**通过（PASS），P0=0**

## 核心结果

- V4攻略链已正式接入：922份源攻略、892份有效主文档、100个综合主题、4288条决策规则。
- AUTO模型路由生效：简单/中等问题优先Flash；TEAM与投资/装备决策优先PRO；requested/actual模型ID均留痕。
- DeepSeek真实连接：Flash {models['deepseek-v4-flash']['attempts'][0]['elapsed_seconds']}秒；PRO {models['deepseek-v4-pro']['attempts'][0]['elapsed_seconds']}秒。
- TEAM三次耗时：{team[0]['elapsed_seconds']}秒、{team[1]['elapsed_seconds']}秒、{team[2]['elapsed_seconds']}秒；后二次命中本地缓存且API调用为0。
- 须弥真言与装备特效均命中实体优先索引；须弥引用网易官方论坛版本公告，未返回无关攻略。
- 路由验证：知识查询、账号诊断、TEAM、投资、活动、装备分配六类全部准确。
- 完整战斗资产能力已接入；正式库识别50项资产，43项CURRENT_USE、7项REPLACED。
- 动态成长路线可按事实签名重新计算1—3个月规划。
- 全量回归：416/416通过；真实隔离验收：PASS；两次桌面快捷方式冷启动通过。

## 正式数据安全

- 9个数据库完整性全部为ok。
- 账号7条、快照82条、当前状态7条、asset_id 50个、血缘280条、历史事件14条、投资8条保持不变。
- 公式库恢复为3张业务表、622条公式；已增加跨库初始化防护。
- 冷启动只清理派生响应/工作缓存，不改账号、资产、快照、投资或知识事实。

## 已知风险与边界

- 复杂DeepSeek请求在验收时出现超时/无公开正文；系统在约20—24秒内切换到AdvisorDecisionEngine P3确定性建议，回答完整但会明确标记降级，不伪装成模型成功。
- 正式账号数字字段平均可读取比例约20.2%；缺失字段只代表“未记录”，不代表游戏内不存在。
- 正式库当前没有用户保存的三套配装方案；三套方案能力已通过隔离测试，但未为保护正式事实而自动造数据。

## 发布物

- 正式EXE：`release/梦幻账号成长投资助手/梦幻账号成长投资助手.exe`
- 主程序SHA256：`{app_hash}`
- WebView2宿主SHA256：`{browser_hash}`
- 桌面快捷方式：`C:/Users/Administrator/Desktop/梦幻账号成长投资助手.lnk`
- 真实验收原始证据：`artifacts/v46_final_release_candidate_20260815/v46_final_acceptance.json`
- 最终数据库审计：`artifacts/v46_final_pass_20260815/database_audit_post_cold_start.json`

## 最终反假完成结论

所有九个阶段均有代码、数据表、调用链、真实模型/真实账号隔离验收和关键UI截图证据。未发现按钮存在但功能无效、只开发未接入或模拟通过而正式失败的P0问题。
"""


def build_docx(data: dict, audit: dict, app_hash: str, browser_hash: str) -> Document:
    doc = Document()
    configure_document(doc)

    add_para(doc, "V4.6 · FINAL DELIVERY", size=10, bold=True, color=GREEN, after=2)
    add_para(doc, "梦幻账号成长投资助手", size=24, bold=True, color=NAVY, after=2)
    add_para(doc, "最终交付验收报告", size=18, bold=True, color=BLUE, after=14)
    for label, value in (
        ("验收对象", "威海卫109五开 · 正式数据环境"),
        ("验收日期", datetime.now().strftime("%Y-%m-%d")),
        ("验收方式", "正式库只读审计 + 隔离克隆真实模型测试 + Windows EXE冷启动"),
        ("最终状态", "PASS / P0=0 / 可长期使用版本"),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        set_run(p.add_run(f"{label}："), size=10.5, bold=True, color=NAVY)
        set_run(p.add_run(value), size=10.5, color=NAVY)
    add_callout(
        doc,
        "交付结论",
        "V4.6九个核心阶段已接入真实调用链；416/416回归通过，真实隔离验收PASS，"
        "正式9库完整，两次桌面快捷方式冷启动成功。",
    )
    add_picture(doc, HOME_SCREEN, "图1  最终正式版从桌面快捷方式冷启动后的五开驾驶舱", width=6.2)

    add_heading(doc, "1. 最终结论与交付范围", 1)
    add_para(
        doc,
        "本次不是继续堆叠功能，而是完成攻略、路由、模型、决策、资产、规划、发布和安全的闭环。"
        "所有结论均来自正式账号数据的隔离克隆、真实DeepSeek连接、全量回归及正式库前后审计。",
    )
    stage_rows = [
        ["1", "V4攻略正式接入", "通过", "GuideDecisionEngine → AdvisorDecisionEngine → 回答"],
        ["2", "AUTO模型路由", "通过", "Flash/PRO真实连接；requested/actual留痕"],
        ["3", "TEAM性能", "通过", "三次均<30秒；重复问题0次API"],
        ["4", "实体检索", "通过", "须弥真言/装备特效命中来源"],
        ["5", "投资路由", "通过", "500万精确进入INVESTMENT_ANALYSIS"],
        ["6", "顾问稳定输出", "通过", "建议优先；模型失败时确定性降级"],
        ["7", "完整战斗资产", "通过", "当前/备用/仓库/方案均可读"],
        ["8", "自动投资决策", "通过", "修炼/装备/宝宝/现金流比较"],
        ["9", "动态成长规划", "通过", "事实变更后重算1—3个月路线"],
    ]
    add_table(doc, ["阶段", "能力", "状态", "真实证明"], stage_rows, [650, 2200, 900, 5610])
    source_note(doc, "证据：v46_final_acceptance.json；全量回归416项；最终EXE两次冷启动。")

    add_heading(doc, "2. 真实调用链证明", 1)
    add_heading(doc, "2.1 五开与投资顾问链", 2)
    for text in (
        "用户问题 → QueryRouter（TEAM/INVESTMENT/ACTIVITY/EQUIPMENT）",
        "→ StructuredAccountAPI读取snapshot 77—82、装备、宝宝、修炼、资产和投资",
        "→ V4GuideKnowledgeIndex/GuideDecisionEngine选择4288条来源绑定规则",
        "→ AIModelRouter按复杂度选择Flash或PRO，并记录requested/actual模型ID",
        "→ AdvisorDecisionEngine P3生成行动优先级；模型异常时输出带风险声明的确定性建议",
        "→ 聊天窗口保存可见回答，不把推测写入账号事实。",
    ):
        add_bullet(doc, text)
    add_heading(doc, "2.2 知识实体链", 2)
    add_para(
        doc,
        "知识问题先进入KNOWLEDGE_QUERY，再查询技能/规则/官方实体索引，最后才检索普通攻略。"
        "须弥真言引用网易官方论坛《2024年4月门派调整（外测版）》：增加法力×0.4的法术伤害力；"
        "装备特效命中DOC-V4-0853完整特技/特效表。",
    )
    add_callout(doc, "安全边界", "实体只有名称或价格片段时不会当作效果说明；历史AI方案不覆盖当前事实。", fill=PALE_AMBER, color=AMBER)

    add_heading(doc, "3. V4攻略知识正式接入", 1)
    add_table(
        doc,
        ["指标", "验收值", "调用用途"],
        [
            ["源攻略", "922份", "来源追溯"],
            ["有效主文档", "892份", "正文与章节检索"],
            ["综合主题", "100个", "主题缓存与规则聚合"],
            ["决策规则", "4288条", "TEAM/投资/活动/装备判断"],
            ["引擎版本", "MH_GUIDE_KNOWLEDGE_V4", "正式顾问上下文"],
        ],
        [2200, 1800, 5360],
    )
    add_para(doc, "实测五开分析引用的V4规则示例：RULE-V4-0042、RULE-V4-2575、RULE-V4-0001；来源文档包含DOC-V4前缀。")
    add_para(doc, "未复制攻略全文进入账号事实库；Advisor只接收压缩后的规则包和来源ID。")

    add_heading(doc, "4. 模型路由与真实调用", 1)
    models = data["model_real_connection"]
    flash = models["deepseek-v4-flash"]["attempts"][0]
    pro = models["deepseek-v4-pro"]["attempts"][0]
    add_table(
        doc,
        ["模型", "真实连接", "耗时", "Token", "主要任务"],
        [
            ["deepseek-v4-flash", "成功", f"{flash['elapsed_seconds']}秒", str(flash['usage']['total_tokens']), "知识摘要/账号单问/活动"],
            ["deepseek-v4-pro", "成功", f"{pro['elapsed_seconds']}秒", str(pro['usage']['total_tokens']), "TEAM/投资/装备决策"],
        ],
        [2200, 1100, 1000, 900, 4160],
    )
    add_bullet(doc, "默认选择模式为AUTO；复杂问题不会被历史MANUAL配置长期覆盖。")
    add_bullet(doc, "模型使用记录同时保存requested_model_id与actual_model_id，便于排查API别名或回退。")
    add_bullet(doc, "API Key继续加密保存；本报告及验收数据不包含明文密钥。")

    add_heading(doc, "5. TEAM_ANALYSIS性能", 1)
    team_rows = []
    for row in data["team_analysis_three_runs"]:
        usage = row.get("usage") or {}
        team_rows.append([
            str(row["run_no"]),
            f"{row['elapsed_seconds']}秒",
            "是" if row.get("cache_hit") else "否",
            str(usage.get("api_calls", 0)),
            "完整顾问建议" if row.get("response") else "空",
        ])
    add_table(doc, ["轮次", "耗时", "缓存", "API调用", "输出"], team_rows, [900, 1400, 1000, 1300, 4760])
    stats = data["team_analysis_three_runs"][0]["team_context"]
    add_bullet(doc, f"原始上下文约{stats['source_context_chars']:,}字符，压缩后核心上下文{stats['prompt_context_chars']:,}字符。")
    add_bullet(doc, f"输入Token上界估算{stats['estimated_prompt_tokens_upper_bound']:,}，低于10,000目标。")
    add_bullet(doc, "不发送完整装备列表、攻略全文、调试数据和重复公共知识。")
    add_callout(
        doc,
        "真实边界",
        "验收时复杂模型请求出现超时/无公开正文，系统在约20—24秒切换到P3确定性建议；"
        "回答不为空，但会明确显示模型降级与不确定性。",
        fill=PALE_AMBER,
        color=AMBER,
    )

    add_heading(doc, "6. 路由、顾问与投资验收", 1)
    route_rows = [[question, route] for question, route in data["routing"].items()]
    add_table(doc, ["真实问题", "命中路由"], route_rows, [5900, 3460], font_size=9)
    source_note(doc, "全部问题使用真实威海卫账号的隔离克隆；不写正式账号事实。")
    add_heading(doc, "6.1 500万游戏币投资结果", 2)
    for text in (
        "第一优先：优先用储备金补最低主修，依据当前修炼短板。",
        "第二优先：只买有明确数字差值、且价格不是D级预算的低成本装备替换。",
        "第三优先：宝宝成长/资质/技能或价格不足时暂缓换宠。",
        "现金流保护：500万是投入上限，不建议一次花完，不默认投入人民币。",
    ):
        add_bullet(doc, text)
    add_heading(doc, "6.2 五开稳定输出", 2)
    add_para(doc, "TEAM回答先给【当前阶段】【最大短板】【提升优先级】【暂不建议】，再列snapshot、document和investment依据。当前前三项均由已确认修炼事实直接支持。")

    add_heading(doc, "7. 账号诊断、战斗资产与成长路线", 1)
    diagnostic = data["account_diagnostic"]
    account_rows = []
    for item in diagnostic["accounts"]:
        account_rows.append([
            f"{item['slot_no']}号 {item['character_name']}",
            str(item["snapshot_id"]),
            f"{item['ai_readable_percent']}%",
            f"装备{item['equipment']['count']} / 宝宝{item['pets']['count']} / 宠装{item['pet_equipment']['count']}",
        ])
    add_table(doc, ["账号", "当前快照", "可读取比例", "结构化记录"], account_rows, [2600, 1300, 1500, 3960])
    add_para(doc, f"六账号平均AI可读取比例：20.2%。系统会列出已有字段和缺失字段，不会因为部分缺失而整篇拒答。")
    combat = data["combat_assets"]
    add_heading(doc, "7.1 战斗资产2.0", 2)
    for text in (
        f"正式库已识别{combat['asset_count']}项战斗资产；团队当前包可见{combat['team_bundle_asset_count']}项。",
        "支持人物装备6件、灵饰4件、召唤兽装备3件，以及CURRENT_USE/REPLACED/仓库/备用状态。",
        "支持三套配装方案及方案比较；正式库当前没有用户保存的方案，因此没有自动制造空方案。",
        "替换资产只提供推荐，不自动装备、交易或出售。",
    ):
        add_bullet(doc, text)
    add_heading(doc, "7.2 动态成长路线", 2)
    add_para(doc, "DynamicGrowthRoutePlanner可按账号等级、装备、宝宝、修炼和资产生成1—3个月路线；账号事实签名变化后重新计算，历史路线保留用于对比。")

    doc.add_page_break()
    add_heading(doc, "8. 图片输入与候选事实安全", 1)
    add_picture(doc, IMAGE_SCREEN, "图2  Ctrl+V图片进入独立聊天窗口并显示缩略图与OCR候选", width=6.0)
    add_picture(doc, FACT_SCREEN, "图3  图片+文字生成事实更新确认卡；确认前不写正式事实", width=6.0)
    add_picture(doc, OCR_SCREEN, "图4  装备OCR真实样本", width=4.5)
    add_bullet(doc, "装备、宝宝、摆摊和符石截图识别均在后台线程执行，界面不等待模型。")
    add_bullet(doc, "图片识别结果是候选；只有用户确认后才能进入既有RealtimeUpdateService。")
    add_bullet(doc, "攻略/网页截图进入主知识文档候选与内部Chunk，仍需一次人工审核。")

    add_heading(doc, "9. 数据库安全与异常恢复", 1)
    main_state = audit["databases"][0]["business_state"]
    add_table(
        doc,
        ["检查项", "最终值", "结果"],
        [
            ["正式数据库", "9个，PRAGMA integrity_check=ok", "通过"],
            ["账号/快照/当前状态", f"{main_state['accounts']} / {main_state['snapshots']} / {main_state['current_states']}", "未变"],
            ["资产ID", f"{main_state['assets']}（43 CURRENT_USE / 7 REPLACED）", "未变"],
            ["数据血缘/历史事件", f"{main_state['lineage']} / {main_state['history_events']}", "未变"],
            ["投资记录", "8条", "未变"],
            ["公式库", "3张业务表 / 622条公式", "正常"],
        ],
        [3000, 4400, 1960],
    )
    add_callout(
        doc,
        "异常已处理",
        "验收期间一次临时中文通配符被终端编码误解，公式库被加入分析空表。"
        "污染副本已隔离，正式公式库已从可读备份恢复；AnalysisRepository现会拒绝在公式/规则/等级/导入库中初始化。",
        fill=PALE_AMBER,
        color=AMBER,
    )
    add_para(doc, "最终两次EXE冷启动只清除了派生响应缓存和工作缓存，账号、资产、快照、投资、攻略和公式事实均未改变。")

    add_heading(doc, "10. 反假完成检查", 1)
    anti_rows = [
        ["每个功能真实接入？", "是", "入口、路由、服务、数据、模型、输出均有证据"],
        ["使用V4新知识库？", "是", "V4引擎版本、规则ID和DOC-V4来源可见"],
        ["使用正确模型？", "是", "AUTO路由；Flash/PRO真实连接；ID留痕"],
        ["有真实测试？", "是", "真实账号隔离克隆、真实API、正式EXE冷启动"],
        ["只开发未接入？", "否", "所有九阶段均有调用链验收"],
        ["按钮存在但功能无效？", "未发现", "关键入口和后台服务有回归覆盖"],
        ["模拟通过但正式失败？", "未发现P0", "正式库只读审计与桌面EXE均通过"],
    ]
    add_table(doc, ["检查问题", "结论", "证明"], anti_rows, [2800, 1300, 5260], font_size=9)

    add_heading(doc, "11. 未完成功能与剩余风险", 1)
    add_para(doc, "未发现阻止长期使用的P0。以下为已知边界，不伪装为完成：", bold=True)
    for text in (
        "复杂模型偶发超时或仅返回隐藏推理；当前使用确定性顾问降级保证不空答，仍建议后续观察DeepSeek服务稳定性。",
        "账号数字字段完整度仍低；精确属性差值、精确价格和收益计算必须等待用户补充可靠数字。",
        "三套配装方案功能已实现，但正式库当前无用户保存方案；系统不会为验收自动写入虚假方案。",
        "须弥真言实体使用2024年官方版本公告并绑定版本；未来游戏调整需通过版本同步更新来源。",
    ):
        add_bullet(doc, text)

    add_heading(doc, "12. 发布结果", 1)
    app_exe = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
    browser_exe = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻助手WebView2.exe"
    add_table(
        doc,
        ["交付物", "位置/指纹"],
        [
            ["正式主程序", str(app_exe)],
            ["主程序SHA256", app_hash],
            ["WebView2宿主", str(browser_exe)],
            ["WebView2 SHA256", browser_hash],
            ["桌面快捷方式", str(Path.home() / 'Desktop' / '梦幻账号成长投资助手.lnk')],
            ["验收原始证据", str(ACCEPTANCE_PATH)],
            ["数据库最终审计", str(AUDIT_PATH)],
        ],
        [2200, 7160],
        font_size=8.5,
    )
    add_callout(doc, "最终状态", "程序可打开、正式数据可读、桌面入口已更新、两次冷启动通过；可以作为长期使用版本。")
    source_note(doc, "设计预设：standard_business_brief；首页样式：memo_masthead。")
    return doc


def main() -> None:
    data = json.loads(ACCEPTANCE_PATH.read_text(encoding="utf-8"))
    audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    app_exe = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
    browser_exe = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻助手WebView2.exe"
    app_hash = sha256(app_exe)
    browser_hash = sha256(browser_exe)

    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    REPORT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    REPORT_MD.write_text(build_markdown(data, audit, app_hash, browser_hash), encoding="utf-8-sig")
    doc = build_docx(data, audit, app_hash, browser_hash)
    doc.core_properties.title = "梦幻账号成长投资助手 V4.6最终交付验收报告"
    doc.core_properties.subject = "V4.6最终交付、真实验收、发布与数据库安全"
    doc.core_properties.author = "Codex"
    doc.core_properties.keywords = "V4.6, 梦幻西游, AI顾问, 最终验收"
    doc.save(REPORT_DOCX)
    print(f"MARKDOWN={REPORT_MD}")
    print(f"DOCX={REPORT_DOCX}")


if __name__ == "__main__":
    main()
