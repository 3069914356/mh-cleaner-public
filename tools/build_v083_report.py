from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from build_ai_home_ui_report import (  # noqa: E402
    BLUE,
    DARK_BLUE,
    GREEN,
    GREEN_TEXT,
    INK,
    LIGHT_BLUE,
    LIGHT_GRAY,
    MUTED,
    add_heading,
    add_label_paragraph,
    add_page_field,
    add_status_table,
    set_cell_shading,
    set_table_geometry,
    style_table,
)


OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_V0.8.3完整开发测试报告_2026-08-10.docx"
SCREENSHOT = ROOT / ".qa" / "v083_ai_task_center_1280x900_final.png"


def add_matrix(doc: Document, headers: tuple[str, ...], rows: tuple[tuple[str, ...], ...], widths: list[int]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for cell, value in zip(table.rows[0].cells, headers):
        cell.text = value
        set_cell_shading(cell, LIGHT_BLUE)
    for row_values in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, row_values):
            cell.text = value
    set_table_geometry(table, widths)
    style_table(table)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def build() -> Path:
    doc = Document()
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
    normal.font.size = Pt(11)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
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
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.text = "梦幻账号成长投资助手｜V0.8.3开发测试报告"
    for run in header.runs:
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor.from_string(MUTED)
    add_page_field(section.footer.paragraphs[0])

    title = doc.add_paragraph()
    title.paragraph_format.space_after = Pt(4)
    run = title.add_run("V0.8.3 完整开发测试报告")
    run.bold = True
    run.font.size = Pt(23)
    run.font.color.rgb = RGBColor(0, 0, 0)
    run._element.get_or_add_rPr().get_or_add_rFonts().set(
        qn("w:eastAsia"), "Microsoft YaHei"
    )
    subtitle = doc.add_paragraph("AI深度分析强化与AI养成任务管理系统")
    subtitle.paragraph_format.space_after = Pt(14)
    subtitle.runs[0].font.size = Pt(13)
    subtitle.runs[0].font.color.rgb = RGBColor.from_string(MUTED)

    metadata = doc.add_table(rows=5, cols=2)
    metadata.style = "Table Grid"
    for row, values in zip(
        metadata.rows,
        (
            ("项目", "梦幻账号成长投资助手"),
            ("版本", "V0.8.3"),
            ("完成日期", "2026年8月10日"),
            ("开发边界", "强化AI分析、任务管理、长期决策记忆和AI助手任务中心"),
            ("数据安全", "未修改账号核心结构；UI实测使用独立测试沙盒"),
        ),
    ):
        row.cells[0].text, row.cells[1].text = values
        set_cell_shading(row.cells[0], LIGHT_BLUE)
    set_table_geometry(metadata, [1800, 7560])
    style_table(metadata)

    callout = doc.add_table(rows=1, cols=1)
    callout.style = "Table Grid"
    callout.cell(0, 0).text = (
        "最终结论：V0.8.3全部开发项已完成。新增证据驱动的七类深度分析、A/B/C方案强校验、"
        "可追踪养成任务、自然语言完成反馈、任务复盘和用户决策记忆；全项目131项自动化测试全部通过。"
    )
    set_cell_shading(callout.cell(0, 0), GREEN)
    set_table_geometry(callout, [9360])
    style_table(callout)
    callout.cell(0, 0).paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(GREEN_TEXT)
    callout.cell(0, 0).paragraphs[0].runs[0].bold = True

    add_heading(doc, "一、交付范围与结果", 1)
    add_matrix(
        doc,
        ("模块", "完成内容", "结果"),
        (
            ("AI深度分析", "七类问题识别；账号、攻略、价格、历史方案、投资、快照、任务和仓库证据综合读取", "通过"),
            ("真实性校验", "强制五段回答、证据ID校验、资料不足拒答、价格样本门槛、历史方案只读", "通过"),
            ("多方案分析", "装备、宝宝、培养路线和投资判断强制方案A最低成本、B平衡提升、C暂缓投入", "通过"),
            ("养成任务", "AI建议与用户任务、五状态流转、优先级、成本、目标、原因和证据保存", "通过"),
            ("完成与复盘", "自然语言匹配任务、完成时间、快照前后比较、效果未验证保护", "通过"),
            ("长期记忆", "保存用户采纳、暂缓、拒绝及原因；以后分析读取但不覆盖事实", "通过"),
            ("AI助手界面", "任务中心、今日/进行中/已完成/历史任务、新建和管理入口；聊天仍为主入口", "通过"),
        ),
        [1800, 6460, 1100],
    )

    add_heading(doc, "二、AI深度分析能力", 1)
    add_heading(doc, "2.1 问题识别与读取范围", 2)
    add_label_paragraph(doc, "问题类型", "账号分析、装备分析、宝宝分析、价格分析、培养路线、任务推荐、投资判断。")
    add_label_paragraph(doc, "账号事实", "读取当前五开组合、六账号最新确认快照、人物、装备、宝宝、宠装、修炼、资源、仓库、投资和历史快照。辅助账号仍不参与战斗能力分析。")
    add_label_paragraph(doc, "外部证据", "攻略检索保留标题、正文片段、分类、标签和document_id；价格读取历史记录与市场观察；DeepSeek历史方案保持reference_only。")
    add_label_paragraph(doc, "比较能力", "横向生成参战账号对比数据；纵向比较最新与上一快照；投资问题同时检查资源、替代方案、历史投资和用户偏好。")

    add_heading(doc, "2.2 正式回答校验", 2)
    add_matrix(
        doc,
        ("校验项", "执行规则", "失败处理"),
        (
            ("回答结构", "必须包含【结论】【依据】【分析】【风险】【建议】", "不显示为正式建议"),
            ("账号依据", "账号判断必须引用当前上下文中的snapshot_id", "返回资料不足提示"),
            ("攻略依据", "已检索到攻略时必须引用document_id", "拒绝无来源结论"),
            ("价格依据", "至少2条明确同类样本；引用price_record_id或market_observation_id", "0/1条不生成精准价格"),
            ("投资依据", "已有投资数字必须引用investment_id", "不允许无编号数字冒充事实"),
            ("方案对比", "装备、宝宝、培养、投资必须同时出现方案A/B/C", "缺任一方案即校验失败"),
        ),
        [1800, 5160, 2400],
    )

    add_heading(doc, "三、AI养成任务管理系统", 1)
    add_heading(doc, "3.1 数据与状态", 2)
    add_label_paragraph(doc, "任务字段", "任务名称、来源、关联账号、关联对象、优先级、当前状态、目标、预计/实际成本、原因、预期效果、证据、基线/完成快照与完成时间。")
    add_label_paragraph(doc, "任务状态", "未开始、进行中、已完成、暂停、取消。任务不可删除，只能取消；每次状态变化形成独立事件。")
    add_label_paragraph(doc, "防重复", "AI任务按账号、类别、任务名和目标生成去重键；同一确认快照下已完成的任务不会立即重复创建。")
    add_label_paragraph(doc, "来源区分", "AI_SUGGESTION与USER_CREATED明确区分，任务保留来源证据和分析关联。")

    add_heading(doc, "3.2 自然语言完成与复盘", 2)
    add_label_paragraph(doc, "示例", "用户输入“龙V攻修已经8了”，系统按角色名/号位、任务关键词和目标进行匹配。")
    add_label_paragraph(doc, "确认结果", "唯一匹配后更新任务为已完成、记录完成时间和用户原话；多任务并列时拒绝自动选择，要求补充账号或任务名。")
    add_label_paragraph(doc, "安全边界", "任务完成不会直接改写账号快照。若尚无新的确认快照，复盘显示“实际变化尚未验证”；新快照出现后才能比较实际属性变化。")

    add_heading(doc, "四、长期决策记忆", 1)
    add_label_paragraph(doc, "保存内容", "AI建议、用户选择、原因、偏好标签、关联账号、分析记录和证据。")
    add_label_paragraph(doc, "典型场景", "用户说“这个建议先不做，我想先攒钱”，系统保存“暂缓投入”偏好；后续方案排序可参考。")
    add_label_paragraph(doc, "事实隔离", "用户偏好只影响建议优先级，不会覆盖人物属性、装备、宝宝、价格或投资事实。")

    add_heading(doc, "五、界面完成情况", 1)
    add_label_paragraph(doc, "主入口", "AI助手仍为默认首页，紧凑聊天区前置到今日结论上方，1280×900首屏可直接提问。")
    add_label_paragraph(doc, "任务中心", "新增“今日任务、进行中、已完成、历史任务”四个标签，并提供新建任务、管理任务、完整账号检查。")
    add_label_paragraph(doc, "显示规则", "红色表示影响效率，黄色表示建议优化，绿色表示长期规划；每项展示当前、目标、成本和原因。")
    add_label_paragraph(doc, "兼容性", "原账号、市场、资料、设置、正式分析、活动推荐和分析历史入口全部保留。")

    if SCREENSHOT.exists():
        doc.add_page_break()
        add_heading(doc, "六、1280×900实机界面验收", 1)
        paragraph = doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = paragraph.add_run()
        run.add_picture(str(SCREENSHOT), width=Inches(6.35))
        caption = doc.add_paragraph(
            "图1  V0.8.3 AI助手：聊天入口、今日结论、任务中心四标签、任务操作按钮和六账号入口同时可见"
        )
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption.paragraph_format.space_after = Pt(8)
        caption.runs[0].italic = True
        caption.runs[0].font.size = Pt(9)
        caption.runs[0].font.color.rgb = RGBColor.from_string(MUTED)
        add_label_paragraph(doc, "实测环境", "Windows本地测试沙盒；窗口客户区设为1280×900，截图像素含系统边框为1296×939。")
        add_label_paragraph(doc, "实测结果", "聊天输入与发送按钮可见；任务标签和新建/管理按钮可见；六个账号入口完整；测试沙盒标识明确。")

    add_heading(doc, "七、自动化测试结果", 1)
    add_status_table(
        doc,
        (
            ("1", "账号问题深度分析", "通过", "读取5个参战账号横向对比、6账号快照历史和最新事实"),
            ("2", "装备购买分析", "通过", "强制当前定位、装备、短板、资源、替代方案及A/B/C"),
            ("3", "价格分析", "通过", "2条同类样本后才调用模型；0/1条拒绝精准估价"),
            ("4", "宝宝培养分析", "通过", "强制宝宝资料、定位、方案对比和证据校验"),
            ("5", "生成AI任务", "通过", "日常决策转任务并按确认快照去重"),
            ("6", "完成任务更新", "通过", "“龙V攻修已经8了”唯一匹配并记录完成"),
            ("7", "任务重新分析", "通过", "完成后生成复盘；无新快照标记未验证"),
            ("8", "资料不足拒绝编造", "通过", "无五开、无快照或价格样本不足均不调用模型"),
            ("9", "历史AI方案事实隔离", "通过", "DeepSeek方案仅reference_only，不覆盖账号"),
            ("10", "模型调用链", "通过", "统一AI Provider接口、OpenAI兼容连接与模拟模型调用通过"),
        ),
    )
    add_label_paragraph(doc, "专项测试", "V0.8.3新增10项验收测试全部通过。")
    add_label_paragraph(doc, "完整回归", "unittest discover共运行131项，耗时30.744秒，结果OK。")
    add_label_paragraph(doc, "模型说明", "测试使用本地模拟OpenAI兼容服务和FakeModel验证完整调用、提示词与返回校验；未读取或消耗用户真实API Key，也未发起正式AI分析。")

    add_heading(doc, "八、数据安全与兼容性", 1)
    add_matrix(
        doc,
        ("检查项", "结果"),
        (
            ("数据库版本", "分析库schema_version由6升级为7；旧分析库启动时自动创建新任务表"),
            ("账号核心结构", "未修改账号数据库核心表，不覆盖任何历史快照"),
            ("历史保护", "任务事件、任务复盘和用户决策均禁止更新与删除"),
            ("API Key", "未写入报告、日志或测试数据；模型配置逻辑未改变"),
            ("正式数据", "界面截图使用.qa独立测试数据库；没有用正式账号执行UI写入测试"),
            ("原有功能", "131项回归覆盖导入、去重、知识库、市场、实时更新、模型、全景档案与UI"),
        ),
        [2300, 7060],
    )

    add_heading(doc, "九、主要代码变更", 1)
    add_matrix(
        doc,
        ("文件", "作用"),
        (
            ("analysis_database.py", "新增V7任务、事件、复盘和用户决策表及历史保护触发器"),
            ("analysis_repository.py", "新增任务CRUD（不含删除）、状态流转、复盘和决策记忆接口"),
            ("growth_tasks.py", "AI任务同步去重、用户任务、自然语言完成匹配、复盘和首页适配"),
            ("advisor_chat.py", "七类深度分析、综合证据上下文、A/B/C和真实性校验、任务/决策联动"),
            ("app.py", "AI助手任务中心四标签、任务操作、聊天前置和首页持久任务显示"),
            ("test_v083.py", "10项V0.8.3专项验收测试"),
            ("test_advisor_chat.py / test_ui_layout.py", "更新问题类型、三方案和1280×900任务中心验收"),
        ),
        [3100, 6260],
    )

    add_heading(doc, "十、日常使用方式", 1)
    add_heading(doc, "步骤1｜直接提问", 3)
    doc.add_paragraph("打开软件默认进入AI助手，在快速提问输入账号、装备、宝宝、价格、培养或投资问题。")
    add_heading(doc, "步骤2｜检查证据与三方案", 3)
    doc.add_paragraph("正式回答查看【依据】中的快照、攻略、价格和投资编号；涉及投入时比较方案A、B、C。")
    add_heading(doc, "步骤3｜管理养成任务", 3)
    doc.add_paragraph("在任务中心查看今日、进行中、已完成和历史任务；可新建用户任务或修改任务状态。")
    add_heading(doc, "步骤4｜完成后反馈", 3)
    doc.add_paragraph("例如输入“龙V攻修已经8了”。系统完成匹配和复盘；随后用实时更新或资料导入生成新的确认快照，复盘才会显示可验证的实际变化。")

    add_heading(doc, "十一、最终验收结论", 1)
    final_box = doc.add_table(rows=1, cols=1)
    final_box.style = "Table Grid"
    final_box.cell(0, 0).text = (
        "V0.8.3满足本阶段完整开发要求。AI助手已经从单次回答升级为“证据读取—深度分析—"
        "多方案比较—任务落地—完成反馈—效果复盘—偏好记忆”的闭环，同时保持真实账号快照、"
        "价格历史和历史AI方案之间的安全边界。"
    )
    set_cell_shading(final_box.cell(0, 0), LIGHT_GRAY)
    set_table_geometry(final_box, [9360])
    style_table(final_box)
    final_box.cell(0, 0).paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(INK)
    final_box.cell(0, 0).paragraphs[0].runs[0].bold = True

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
