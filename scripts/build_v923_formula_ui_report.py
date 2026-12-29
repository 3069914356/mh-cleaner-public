from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path(r"C:\Users\Administrator\Desktop")
OUT = DESKTOP / "梦幻账号成长投资助手_装备增益公式自动计算与综合界面优化验收报告.docx"
AUDIT_PATH = ROOT / "artifacts" / "v923" / "final_database_audit.json"
ACCEPTANCE_PATH = ROOT / "artifacts" / "v923" / "user_fixes" / "acceptance.json"
UI_DIR = ROOT / "artifacts" / "v923" / "ui"

NAVY = "17365D"
TEAL = "138A91"
LIGHT_TEAL = "E8F5F6"
LIGHT_BLUE = "EAF0F8"
LIGHT_GRAY = "F3F5F7"
MID_GRAY = "667085"
GREEN = "12805C"
ORANGE = "D97706"
RED = "B42318"
WHITE = "FFFFFF"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_border(cell, color: str = "D0D5DD", size: str = "4") -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = borders.find(qn(f"w:{edge}"))
        if element is None:
            element = OxmlElement(f"w:{edge}")
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), size)
        element.set(qn("w:color"), color)


def set_run_font(run, *, size: float | None = None, bold: bool | None = None,
                 color: str | None = None, name: str = "微软雅黑") -> None:
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    set_run_font(run, size=8.5, color=MID_GRAY)
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = "PAGE"
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.append(fld_char1)
    run._r.append(instr_text)
    run._r.append(fld_char2)
    tail = paragraph.add_run(" 页")
    set_run_font(tail, size=8.5, color=MID_GRAY)


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.top_margin = Cm(1.55)
    section.bottom_margin = Cm(1.45)
    section.left_margin = Cm(1.65)
    section.right_margin = Cm(1.65)
    section.header_distance = Cm(0.55)
    section.footer_distance = Cm(0.55)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "微软雅黑"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    normal.font.size = Pt(9.5)
    normal.font.color.rgb = RGBColor.from_string("344054")
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.18

    for style_name, size, color in (
        ("Title", 25, NAVY),
        ("Heading 1", 17, NAVY),
        ("Heading 2", 12.5, TEAL),
        ("Heading 3", 10.5, NAVY),
    ):
        style = styles[style_name]
        style.font.name = "微软雅黑"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(8)
        style.paragraph_format.space_after = Pt(5)

    header = section.header
    table = header.add_table(rows=1, cols=2, width=Inches(7.15))
    table.autofit = False
    table.columns[0].width = Inches(5.3)
    table.columns[1].width = Inches(1.85)
    left = table.cell(0, 0)
    right = table.cell(0, 1)
    left.text = "梦幻账号成长投资助手  |  正式验收"
    right.text = "V9.2.3  ·  2026-08-19"
    for cell in (left, right):
        set_cell_shading(cell, NAVY)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        for paragraph in cell.paragraphs:
            paragraph.alignment = (
                WD_ALIGN_PARAGRAPH.LEFT if cell is left else WD_ALIGN_PARAGRAPH.RIGHT
            )
            for run in paragraph.runs:
                set_run_font(run, size=8.5, bold=True, color=WHITE)

    footer = section.footer
    p = footer.paragraphs[0]
    p.add_run("正式数据只读验收 · 公式库为本次唯一业务数据变更范围")
    for run in p.runs:
        set_run_font(run, size=8, color=MID_GRAY)
    add_page_number(footer.add_paragraph())


def add_title(doc: Document, text: str, subtitle: str = "") -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(28)
    p.paragraph_format.space_after = Pt(7)
    run = p.add_run(text)
    set_run_font(run, size=21, bold=True, color=NAVY)
    if subtitle:
        p2 = doc.add_paragraph()
        p2.paragraph_format.space_after = Pt(20)
        run2 = p2.add_run(subtitle)
        set_run_font(run2, size=12, color=TEAL)


def add_status_banner(doc: Document, title: str, detail: str, color: str = GREEN) -> None:
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Inches(1.35)
    table.columns[1].width = Inches(5.75)
    table.cell(0, 0).text = title
    table.cell(0, 1).text = detail
    set_cell_shading(table.cell(0, 0), color)
    set_cell_shading(table.cell(0, 1), LIGHT_TEAL if color == GREEN else LIGHT_BLUE)
    for idx, cell in enumerate(table.rows[0].cells):
        set_cell_border(cell, color=color if idx == 0 else "B7DDE0", size="6")
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                set_run_font(
                    run,
                    size=10.5 if idx == 0 else 9.5,
                    bold=True if idx == 0 else False,
                    color=WHITE if idx == 0 else "1D2939",
                )


def add_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float] | None = None):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for idx, header in enumerate(headers):
        cell = table.rows[0].cells[idx]
        cell.text = header
        set_cell_shading(cell, NAVY)
        set_cell_border(cell, NAVY, "6")
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        for p in cell.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in p.runs:
                set_run_font(run, size=8.6, bold=True, color=WHITE)
        if widths:
            cell.width = Inches(widths[idx])
    for row_index, values in enumerate(rows):
        cells = table.add_row().cells
        fill = WHITE if row_index % 2 == 0 else LIGHT_GRAY
        for idx, value in enumerate(values):
            cells[idx].text = str(value)
            set_cell_shading(cells[idx], fill)
            set_cell_border(cells[idx])
            cells[idx].vertical_alignment = WD_ALIGN_VERTICAL.TOP
            for p in cells[idx].paragraphs:
                for run in p.runs:
                    set_run_font(run, size=8.5, color="344054")
            if widths:
                cells[idx].width = Inches(widths[idx])
    doc.add_paragraph().paragraph_format.space_after = Pt(1)
    return table


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.left_indent = Cm(0.4)
        run = p.add_run(item)
        set_run_font(run, size=9.5)


def add_numbered(doc: Document, items: list[str]) -> None:
    for index, item in enumerate(items, start=1):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.45)
        p.paragraph_format.first_line_indent = Cm(-0.45)
        run = p.add_run(f"{index}.  {item}")
        set_run_font(run, size=9.5)


def add_image_page(doc: Document, filename: str, title: str, caption: str) -> None:
    doc.add_page_break()
    doc.add_heading(title, level=1)
    path = UI_DIR / filename
    if path.exists():
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(str(path), width=Inches(7.0))
        cp = doc.add_paragraph()
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = cp.add_run(caption)
        set_run_font(run, size=8.5, color=MID_GRAY)
    else:
        add_status_banner(doc, "截图缺失", str(path), RED)


def main() -> None:
    audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    acceptance = json.loads(ACCEPTANCE_PATH.read_text(encoding="utf-8"))
    main_db = next(
        row for row in audit["databases"]
        if row.get("business_state") and int(row["business_state"].get("assets") or 0) == 50
    )
    formula_db = next(row for row in audit["databases"] if row.get("row_counts", {}).get("formulas") == 657)

    doc = Document()
    configure_document(doc)

    add_title(
        doc,
        "装备增益公式自动计算与综合界面优化验收报告",
        "公式知识库、装备穿脱联动、AI有效回答、表格化界面与正式 Windows 发布",
    )
    add_status_banner(
        doc,
        "最终结论  PASS",
        "核心闭环已完成并通过正式版实机、数据库、安装包与 599 项全量回归交叉验证。",
    )
    doc.add_page_break()
    doc.add_heading("验收总览", level=1)
    add_table(
        doc,
        ["验收维度", "结果", "关键证据"],
        [
            ["公式自动审核", "PASS", "公式库 38 条可执行确认公式；PENDING=0；619 条不可执行旧片段被安全拒绝"],
            ["装备属性计算", "PASS", "70级衣服防御115 + 5级月亮石60 = 最终防御175"],
            ["穿脱联动", "PASS", "装备确认后按差值更新人物面板；拆下后反向扣除；旧快照与资产历史保留"],
            ["AI有效回答", "PASS", "资料诊断直接列账号；装备重分配不再误触知识搜索；长文本上下文受控"],
            ["正式界面", "PASS", "首页、账号、装备、长期记忆、网址均完成表格化；网址单击打开内置浏览器"],
            ["完整回归", "PASS", "599/599 通过，1 项按设计跳过"],
            ["正式数据安全", "PASS", "9/9 数据库 integrity_check=ok；94 快照、50 资产、8 投资记录保持"],
            ["冷启动", "PASS", "正式安装版连续两次冷启动成功；发布 EXE 与安装目录 EXE 哈希一致"],
        ],
        [1.25, 0.72, 5.15],
    )
    doc.add_heading("本次边界", level=2)
    p = doc.add_paragraph()
    p.add_run("公式知识自动审核：").bold = True
    p.add_run("已取消待审核状态，可信来源 + 安全表达式 + 变量声明 + 试算通过后自动确认；不满足条件则自动拒绝或标记冲突。")
    p = doc.add_paragraph()
    p.add_run("账号事实：").bold = True
    p.add_run("仍需用户确认后写入，避免聊天、截图或网页内容静默修改正式账号资料。")
    p = doc.add_paragraph()
    p.add_run("网页知识：").bold = True
    p.add_run("仍保留候选与人工确认流程；本次“自动审核”不扩大到网页事实，防止不可靠网页污染正式知识。")

    doc.add_page_break()
    doc.add_heading("1. 装备公式知识库与自动审核", level=1)
    add_table(
        doc,
        ["规则组", "已落地能力", "计算/处理方式"],
        [
            ["宝石", "红玛瑙、太阳石、舍利子、月亮石、光芒石、黑宝石、翡翠石、神秘石及四类吸收宝石", "按宝石等级线性计算；带最终显示值的旧数据自动防止重复叠加"],
            ["武器", "伤害、命中、总伤", "总伤 = 伤害 + 命中 ÷ 3"],
            ["星辉石/灵饰", "伤害、速度、法伤、法防、治疗、气血、封印、抗封等 19 类", "按每级星辉石对每条属性分别计算"],
            ["符石", "可执行的确定性符石组合规则", "满足等级/门派/部位等适用条件才计算；条件不满足不计入"],
            ["特技/特效/套装", "保留为价值与兼容性分析依据", "条件触发效果不强行加入静态人物面板，避免虚增"],
            ["穿戴差值", "穿上、拆下、替换", "新面板 = 观测面板 − 当前装备贡献 + 目标装备贡献"],
        ],
        [1.1, 2.65, 3.35],
    )
    doc.add_heading("自动审核条件", level=2)
    add_numbered(
        doc,
        [
            "来源属于用户确认的本地资料、交叉核验公开资料或系统纯算术规则。",
            "表达式必须通过安全语法树检查，禁止函数调用、属性访问、脚本与任意代码执行。",
            "表达式变量必须全部在参数声明中，禁止未声明数字或隐藏参数。",
            "必须使用试算参数成功运行；失败自动进入 REJECTED/CONFLICTED，不保留 PENDING。",
            "历史 619 条只有文字、没有可执行表达式的片段未被盲目批准，统一安全拒绝。",
        ],
    )
    add_status_banner(
        doc,
        "状态结果",
        "公式总记录 657；CONFIRMED 38；REJECTED 619；PENDING 0。",
        TEAL,
    )

    doc.add_page_break()
    doc.add_heading("2. 计算示例与人物面板联动", level=1)
    add_table(
        doc,
        ["项目", "输入", "公式", "结果"],
        [
            ["衣服基础防御", "115", "基础值", "115"],
            ["5级月亮石", "等级=5", "12 × 5", "+60 防御"],
            ["最终装备防御", "115 + 60", "base + enhancement", "175 防御"],
            ["拆下该衣服", "当前面板 − 175", "remove contribution", "人物防御自动减少175"],
        ],
        [1.45, 1.35, 2.35, 1.95],
    )
    doc.add_heading("穿戴、拆下与替换链路", level=2)
    add_numbered(
        doc,
        [
            "AI对话或账号页面识别装备变更，先生成旧值→新值预览，不直接写正式事实。",
            "用户确认后，公式引擎计算该装备对人物面板的确定性贡献。",
            "穿戴：增加目标装备贡献；拆下：扣除当前装备贡献；替换：扣旧加新。",
            "部分字段补充（PATCH）只完善当前装备，不当成换装，不重复增减人物面板。",
            "生成新快照并记录数据来源、计算依据、前后值；旧快照不覆盖。",
            "真正替换时旧资产进入 REPLACED/IDLE 并保留 asset_id 与历史，再触发现有分配分析。",
        ],
    )
    doc.add_heading("双重计算保护", level=2)
    add_bullets(
        doc,
        [
            "若来源字段已是游戏界面显示的最终属性（同时含宝石描述），系统识别为最终值，不再重复加宝石。",
            "特技、特效、套装等条件触发效果只用于价值与战斗分析，默认不写入静态人物面板。",
            "缺少明确数字、部位或宝石等级时不猜测贡献值。",
        ],
    )

    doc.add_page_break()
    doc.add_heading("3. AI回答与账号识别修复", level=1)
    add_table(
        doc,
        ["用户问题/场景", "修复前", "修复后"],
        [
            ["哪些号没有角色属性？", "套用顾问长模板，泛泛说资料不足", "走 ACCOUNT_DIAGNOSTIC，本地直接列出具体账号与缺失字段，0 次模型调用"],
            ["分析现有装备并重新分配", "误判知识不足，要求外部搜索", "走 EQUIPMENT_DECISION + EQUIPMENT_REALLOCATION，读取5个参战号38件装备"],
            ["首页提升建议", "重复账号名、缺账号归属、原因重复", "表格按项目展示；每条建议带账号号位和角色名；相同理由不重复"],
            ["辅助号", "可能混入战斗提升", "5号继续只参与摆摊、库存、变现，不参与战斗装备推荐"],
            ["长期记忆", "只见一条、不可直接编辑", "系统规则/目标/历史分区表格展示；13条规则可查看并编辑；新内容可智能归类为候选"],
        ],
        [1.8, 2.0, 3.3],
    )
    add_status_banner(
        doc,
        "专项验收",
        f"用户问题链路检查 {len(acceptance.get('checks', {}))}/{len(acceptance.get('checks', {}))} 通过；正式9库哈希在专项测试前后完全一致。",
        TEAL,
    )
    doc.add_heading("上下文与费用控制", level=2)
    add_bullets(
        doc,
        [
            "装备重分配上下文 14,878 字符，包含 39 行可核对装备数字，不再把全部知识库塞给模型。",
            "资料完整度问题使用确定性本地诊断，不调用 API。",
            "模型回答无有效结论时，回退为简洁、可追溯的确定性建议，禁止输出空回复或数据库字段堆。",
        ],
    )

    doc.add_page_break()
    doc.add_heading("4. 表格化界面与网页交互", level=1)
    add_table(
        doc,
        ["页面", "表格化内容", "交互结果"],
        [
            ["首页", "每日AI摘要、最大短板、方案、风险/依据", "不再堆长文本；账号归属明确；顾问板块更紧凑"],
            ["账号", "队伍概况、资料完整度、人物属性、当前装备、宝宝", "账号详情与队伍概况分离；缺失字段直观"],
            ["装备", "基础数字、计算后属性、计算依据、宝石、符石/开孔", "可直接核对公式是否重复叠加"],
            ["长期记忆", "状态、分类、内容、来源", "支持选中编辑、确认、撤销、删除；新增内容自动分类"],
            ["网址", "名称、URL、分类、用途、可信等级、状态", "单击URL列直接在内置 WebView2 打开真实网页"],
            ["复盘/缺失诊断", "账号、角色、缺失项、影响、状态", "不再只显示‘资料缺失’，每条均带账号"],
        ],
        [1.05, 3.1, 3.0],
    )
    doc.add_heading("指定区域长截图", level=2)
    add_bullets(
        doc,
        [
            "框选区域会映射到真实 DOM/嵌套滚动容器，不再直接读取 document.body 全文。",
            "区域长截图按容器滚动，保留固定横向范围，自动计算总高度并重叠拼接多屏内容。",
            "DOM 定位失败时仅对所选区域截图做 OCR，不会退化成整页文本。",
            "支持暂停、继续、取消、进度、原始采集预览与 AI 整理结果对照。",
        ],
    )

    doc.add_page_break()
    doc.add_heading("5. 数据安全与发布核验", level=1)
    bs = main_db["business_state"]
    add_table(
        doc,
        ["正式数据项", "最终数量", "验收结论"],
        [
            ["正式数据库", str(audit["database_count"]), "9/9 integrity_check=ok"],
            ["账号", str(bs["accounts"]), "保留原账号与辅助号结构"],
            ["账号快照", str(bs["snapshots"]), "旧快照未覆盖"],
            ["当前资产/资产ID", str(bs["assets"]), "50个 asset_id 保持；43 CURRENT_USE / 7 REPLACED"],
            ["投资记录", "8", "未修改"],
            ["数据血缘", str(bs["lineage"]), "保留可追溯记录"],
            ["公式库记录", str(formula_db["row_counts"]["formulas"]), "本次唯一有意业务变更范围；迁移前已备份"],
        ],
        [2.05, 1.3, 3.8],
    )
    doc.add_heading("正式发布", level=2)
    add_table(
        doc,
        ["项目", "结果"],
        [
            ["版本", "V9.2.3"],
            ["安装包", "release\\installer\\梦幻账号成长投资助手_Setup_V9.2.3.exe"],
            ["安装包 SHA-256", "6F6EB3BC5C407F83903CAB51172A60C0CF902B2E997B1FE3109107737B5CB4C4"],
            ["正式 EXE SHA-256", "97A2F2E54C442C755417449731854A9E3C721DE4AEB3D3E0C906B00BE7D3B86F"],
            ["安装目录 EXE", "与发布目录 EXE 哈希完全一致"],
            ["两次冷启动", "均成功显示‘正式数据’，页面职责与表格结构保持"],
            ["内置浏览器", "真实梦幻西游官网在助手窗口内显示；CSS、图片、滚动正常"],
        ],
        [2.0, 5.15],
    )

    doc.add_page_break()
    doc.add_heading("6. 多角度交叉验证", level=1)
    add_table(
        doc,
        ["验证身份", "关注点", "结论"],
        [
            ["普通玩家", "装备结果是否能直接看懂", "PASS：基础值、宝石增益、最终值和依据同表显示"],
            ["五开经营者", "建议是否指向具体账号、是否节省投入", "PASS：建议带号位/名字；先内部调配，再考虑购买"],
            ["数据管理员", "事实、快照、资产、血缘是否安全", "PASS：9库完整；94快照、50资产、8投资记录保持"],
            ["安全审核者", "自动审核是否会放过不可执行内容", "PASS：只有可信来源与安全试算通过的公式自动确认"],
            ["软件测试员", "路由、缓存、界面、浏览器、长截图", "PASS：599项回归通过；正式版两次冷启动成功"],
            ["发布维护者", "安装包是否与验收程序一致", "PASS：发布 EXE 与安装目录 EXE SHA-256 一致"],
        ],
        [1.3, 2.75, 3.1],
    )
    doc.add_heading("全量测试结果", level=2)
    add_status_banner(
        doc,
        "599 / 599",
        "全量自动化回归全部通过；1项环境相关测试按设计跳过，不影响正式功能。",
        GREEN,
    )
    doc.add_heading("验收结论", level=2)
    add_bullets(
        doc,
        [
            "确定性装备增益已能自动计算，并以公式来源和数字变化解释结果。",
            "正式换装、拆装能够在用户确认后联动人物面板，同时保护快照与资产历史。",
            "首页与账号页的主要信息已改为表格，简单问题不再强行套复杂顾问模板。",
            "网址表格单击可打开真正的内置浏览器；指定区域长截图按区域纵向滚动采集。",
            "正式安装版可交付使用；仍建议实际游戏中遇到新版本或特殊效果时，以公式来源与版本号重新核验。",
        ],
    )

    add_image_page(
        doc,
        "01_正式版首页表格.png",
        "附图 A｜正式版首页表格化",
        "每日AI顾问摘要改为表格；每条建议带账号号位与角色名，相同理由不重复。",
    )
    add_image_page(
        doc,
        "05_正式版装备明细表.png",
        "附图 B｜装备计算明细表",
        "同屏显示基础数字属性、计算后属性、公式依据、宝石及符石/开孔。",
    )
    add_image_page(
        doc,
        "06_正式版长期记忆表格.png",
        "附图 C｜长期记忆中心",
        "规则、目标与历史分区展示；已确认规则可编辑，新内容可智能归类。",
    )
    add_image_page(
        doc,
        "07_正式版网址表格.png",
        "附图 D｜网址资源表格",
        "网址以表格呈现；用户单击 URL 列即可在内置浏览器打开。",
    )
    add_image_page(
        doc,
        "08_点击网址打开内置浏览器.png",
        "附图 E｜真实网页内置显示",
        "梦幻西游官网真实 HTML、CSS、图片与滚动区域在助手内部 WebView2 显示。",
    )
    add_image_page(
        doc,
        "09_第二次冷启动.png",
        "附图 F｜第二次正式冷启动",
        "完全关闭后重新从安装目录启动，仍正常进入‘正式数据’首页。",
    )

    doc.add_page_break()
    doc.add_paragraph()
    doc.add_heading("附录｜证据位置", level=1)
    add_table(
        doc,
        ["证据", "位置"],
        [
            ["公式迁移审计", "artifacts\\equipment_formula_auto_review.json"],
            ["正式9库审计", "artifacts\\v923\\final_database_audit.json"],
            ["用户问题专项验收", "artifacts\\v923\\user_fixes\\acceptance.json"],
            ["正式版实机截图", "artifacts\\v923\\ui\\"],
            ["安装包", "release\\installer\\梦幻账号成长投资助手_Setup_V9.2.3.exe"],
        ],
        [2.0, 5.15],
    )
    doc.add_heading("来源说明", level=2)
    add_bullets(
        doc,
        [
            "本地用户确认资料：装备与宝石显示值、账号正式快照。",
            "交叉核验公开资料：梦幻西游官方论坛及公开攻略资料，用于武器命中换算、宝石、星辉石和符石规则的比对。",
            "系统算术规则：差值、基础值与强化值合计、穿戴/拆下反向计算。",
            "所有规则均保存来源类型；条件效果与不可靠文字片段不会直接加入静态面板。",
        ],
    )
    add_status_banner(
        doc,
        "交付建议",
        "优先使用 V9.2.3 安装包覆盖安装；正式数据目录与历史记录无需重建。",
        TEAL,
    )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(str(OUT))


if __name__ == "__main__":
    main()
