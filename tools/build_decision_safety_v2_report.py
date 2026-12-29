from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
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
    set_cell_shading,
    set_table_geometry,
    style_table,
)


OUTPUT = (
    Path.home()
    / "Desktop"
    / "梦幻账号成长投资助手_AI决策安全V2与游戏币自循环开发测试报告_2026-08-11.docx"
)


def _repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def _keep_row_together(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def add_matrix(
    doc: Document,
    headers: tuple[str, ...],
    rows: tuple[tuple[str, ...], ...],
    widths: list[int],
) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    _repeat_header(table.rows[0])
    for cell, value in zip(table.rows[0].cells, headers):
        cell.text = value
        set_cell_shading(cell, LIGHT_BLUE)
    for values in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, values):
            cell.text = value
    for row in table.rows:
        _keep_row_together(row)
    set_table_geometry(table, widths)
    style_table(table)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_callout(doc: Document, text: str, *, positive: bool = True) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0)
    cell.text = text
    set_cell_shading(cell, GREEN if positive else LIGHT_GRAY)
    set_table_geometry(table, [9360])
    style_table(table)
    run = cell.paragraphs[0].runs[0]
    run.bold = True
    run.font.color.rgb = RGBColor.from_string(GREEN_TEXT if positive else INK)


def build() -> Path:
    # Preset: standard_business_brief. Header pattern: memo_masthead.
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
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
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
        style._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.text = "梦幻账号成长投资助手｜AI决策安全V2开发测试报告"
    for run in header.runs:
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor.from_string(MUTED)
        run._element.get_or_add_rPr().get_or_add_rFonts().set(
            qn("w:eastAsia"), "Microsoft YaHei"
        )
    add_page_field(section.footer.paragraphs[0])

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(8)
    title.paragraph_format.space_after = Pt(4)
    run = title.add_run("AI决策安全V2与游戏币自循环")
    run.bold = True
    run.font.size = Pt(23)
    run.font.color.rgb = RGBColor(0, 0, 0)
    run._element.get_or_add_rPr().get_or_add_rFonts().set(
        qn("w:eastAsia"), "Microsoft YaHei"
    )
    subtitle = doc.add_paragraph("梦幻账号成长投资助手｜核心决策规则升级开发测试报告")
    subtitle.paragraph_format.space_after = Pt(14)
    subtitle.runs[0].font.size = Pt(13)
    subtitle.runs[0].font.color.rgb = RGBColor.from_string(MUTED)

    metadata = doc.add_table(rows=7, cols=2)
    metadata.style = "Table Grid"
    for row, values in zip(
        metadata.rows,
        (
            ("项目", "梦幻账号成长投资助手"),
            ("规则版本", "AI_DECISION_SAFETY_V2_GAME_COIN_CYCLE"),
            ("完成日期", "2026年8月11日"),
            ("开发范围", "AI对话、正式分析、装备投资比较、市场购买判断"),
            ("测试方式", "隔离临时数据库 + 模拟模型 + 全量自动化回归"),
            ("回归结果", "156项全部通过，失败0项"),
            ("正式数据保护", "5个正式数据库哈希与开发前一致，完整性均为ok"),
        ),
    ):
        row.cells[0].text, row.cells[1].text = values
        set_cell_shading(row.cells[0], LIGHT_BLUE)
    set_table_geometry(metadata, [2100, 7260])
    style_table(metadata)

    add_callout(
        doc,
        "最终结论：本次核心规则升级已完成。AI会先读取真实账号和本地证据，资料不足时拒绝猜测；"
        "投资建议以游戏币自循环为默认，人民币只能作为非优先辅助方案；第一次输出不合规会自动重新分析，"
        "第二次仍失败则不显示正式建议。156项测试全部通过，正式数据没有被改动。",
    )

    add_heading(doc, "一、本次完成内容", 1)
    add_matrix(
        doc,
        ("模块", "升级结果", "状态"),
        (
            ("统一规则层", "新增一套共享决策规则，统一问题分类、资料完整性、游戏币资金链、回答结构和最终自检", "通过"),
            ("AI对话", "先识别七类问题，再读取当前事实、攻略、价格、投资、任务和历史方案；缺资料时模型不被调用", "通过"),
            ("正式AI分析", "A/B/C改为零人民币、低成本游戏币、高投入；新增资金来源、周期、回本与运营资金字段", "通过"),
            ("数字真实性", "对话数字必须能在所引本地证据或用户原问题中核对；正式JSON继续逐项核对数字", "通过"),
            ("价格可信度", "A成交、B摆摊、C估值可作为分级证据；D预算完全排除购买建议", "通过"),
            ("仓库资产", "仓库资源不再视为免费，使用前必须比较自用价值与出售价值", "通过"),
            ("市场购买判断", "显示当前游戏币、购买后余额、运营资金风险和零人民币三方案", "通过"),
            ("安全重试", "第一次回答校验失败后，从原始证据重新分析一次；再次失败只显示安全拒绝", "通过"),
        ),
        [1900, 6060, 1400],
    )

    add_heading(doc, "二、AI回答安全约束V2", 1)
    add_heading(doc, "2.1 回答前强制流程", 2)
    add_matrix(
        doc,
        ("顺序", "动作", "系统保证"),
        (
            ("1", "识别账号、装备、宝宝、价格、投资、培养路线或任务规划", "问题先分流，不用一套泛化回答处理所有场景"),
            ("2", "读取最新确认账号属性、最新快照、人物/装备/宝宝/修炼/仓库", "当前真实账号事实优先"),
            ("3", "读取攻略、A/B/C级价格、投资记录和历史AI方案", "辅助证据可追溯；历史方案仅供参考"),
            ("4", "检查当前问题所需关键字段", "缺少装备、宝宝、修炼、价格样本或资金来源时提前拦截"),
            ("5", "生成回答并执行真实性校验", "来源编号、数字、回答结构和投资规则均需通过"),
            ("6", "失败后自动重新分析一次", "不是简单补字，而是要求模型从原始证据重做"),
            ("7", "第二次仍失败则安全拒绝", "不把不合规内容显示为正式建议"),
        ),
        [800, 3560, 5000],
    )

    add_heading(doc, "2.2 事实、推测和建议分离", 2)
    add_label_paragraph(doc, "固定主结构", "【结论】【依据】【分析】【风险】【建议】五段缺一不可。")
    add_label_paragraph(doc, "事实标识", "【已知事实】只能放当前上下文中可追溯的数据，并引用真实来源编号。")
    add_label_paragraph(doc, "推测标识", "【分析推测】用于从事实进行推理，不能把预测或可能性写成确定事实。")
    add_label_paragraph(doc, "行动标识", "【建议方案】说明下一步做什么；不会未经用户确认修改账号、价格或投资数据。")
    add_label_paragraph(doc, "资料不足", "统一返回“当前资料不足，无法确定。”并明确列出需要补充的字段或样本。")

    add_heading(doc, "2.3 来源和数字校验", 2)
    add_matrix(
        doc,
        ("数据", "允许的来源", "校验规则"),
        (
            ("账号事实", "snapshot_id", "账号判断必须引用当前确认快照；辅助号不参与战斗投入排序"),
            ("攻略", "document_id", "检索到攻略后，正式建议必须引用对应攻略"),
            ("价格", "price_record_id / market_observation_id", "至少2条明确可比样本才可形成价格区间"),
            ("投资", "investment_id", "引用历史投入、资源来源或实际效果时必须可追溯"),
            ("回答数字", "以上证据或用户原问题", "出现的阿拉伯数字必须能够在已引用内容中核对"),
        ),
        [1700, 2700, 4960],
    )

    add_heading(doc, "三、游戏币自循环投资模式", 1)
    add_heading(doc, "3.1 默认运营路径", 2)
    add_callout(
        doc,
        "五开产出游戏币 → 出售物品获得游戏币 → 使用游戏币购买装备、宝宝或资源 → "
        "提升效率与账号完整度 → 积累可追溯价值 → 支持未来出售账号。",
        positive=False,
    )
    add_label_paragraph(doc, "资金优先顺序", "当前游戏币、储备金、仓库资产变现、日常游戏产出。")
    add_label_paragraph(doc, "人民币规则", "当前默认不投入人民币。人民币只用于括号辅助换算；如确需现金，只能放在单独的“现金投入方案（非优先）”中。")
    add_label_paragraph(doc, "现金流保护", "任何购买都必须说明对日常运营和继续产出的影响，不能只看属性提升。")
    add_label_paragraph(doc, "出售目标", "建议同时考虑效率、账号完整度和未来可出售价值，禁止只追求战斗力。")

    add_heading(doc, "3.2 三方案固定顺序", 2)
    add_matrix(
        doc,
        ("方案", "定位", "核心要求"),
        (
            ("A 零人民币方案", "默认优先", "使用现有游戏币、储备金、已核价仓库资源或自产资源；不得含人民币购买"),
            ("B 低成本游戏币投入", "近期优化", "分阶段投入，保留运营资金，先做低成本替代，再考虑完整购买"),
            ("C 高投入方案", "非默认", "只有数字与价格证据充分时讨论；包含人民币时必须标注为现金投入方案且非优先"),
        ),
        [1900, 1800, 5660],
    )

    add_heading(doc, "3.3 每条投资建议的必备内容", 2)
    add_matrix(
        doc,
        ("字段", "必须回答的问题"),
        (
            ("资金来源", "钱从当前游戏币、储备金、仓库变现还是日常产出来？"),
            ("游戏币成本", "实际需要多少万游戏币？没有证据时必须写待核算。"),
            ("提升效果", "提升属性、效率、完整度或账号价值中的哪一项？"),
            ("周期", "一次完成还是按产出分阶段？没有时间证据时只做定性说明。"),
            ("替代方案", "是否可先修炼、宝石、符石、自产资源或暂缓？"),
            ("回本逻辑", "如何通过继续产出、效率或未来出售价值形成回报？不得承诺收益。"),
            ("风险", "是否占用运营资金、价格波动、资料过期或提升不达预期？"),
        ),
        [1850, 7510],
    )

    add_heading(doc, "3.4 仓库与价格规则", 2)
    add_label_paragraph(doc, "仓库资产", "不是免费资源。每次使用前必须同时说明自用价值和出售价值；未核价时不得直接判定使用更划算。")
    add_label_paragraph(doc, "A级", "真实成交，最高优先级。")
    add_label_paragraph(doc, "B级", "摆摊观察，可作为市场观察证据。")
    add_label_paragraph(doc, "C级", "历史估值，只能低可信参考。")
    add_label_paragraph(doc, "D级", "预算，只保留历史，不能参与购买建议或市场价判断。")

    doc.add_page_break()
    add_heading(doc, "四、核心实现与影响范围", 1)
    add_matrix(
        doc,
        ("文件", "作用", "影响"),
        (
            ("decision_policy.py", "统一问题分类、资料缺口、游戏币上下文、回答校验、七项自检和重试提示", "新增共享规则层"),
            ("advisor_chat.py", "接入安全V2、资金上下文、数字核验、资料提前拦截和一次自动重分析", "所有日常AI对话"),
            ("ai_analysis.py", "正式JSON增加事实/推测、自检、资金、周期、回本和运营风险；A/B/C语义升级", "正式成长方案"),
            ("investment_analysis.py", "装备投资三方案改为零人民币、低成本游戏币和高投入，并增加现金流与出售目标", "装备投资底层比较"),
            ("market_analysis.py", "购买分析增加当前游戏币、购买后余额、运营资金风险和游戏币方案", "市场装备/宝宝判断"),
            ("README.md", "记录新规则、资金顺序、安全重试和价格等级", "使用说明"),
        ),
        [2450, 4420, 2490],
    )
    add_label_paragraph(doc, "数据库", "本次没有新增表、没有修改核心数据库结构、没有迁移正式数据。")
    add_label_paragraph(doc, "已有功能", "账号、导入、实时更新、市场、资料、任务、模型配置和历史分析功能均保留。")
    add_label_paragraph(doc, "模型接口", "没有写死某个服务商；仍通过现有统一AI Provider和当前默认模型调用。")

    add_heading(doc, "五、专项测试结果", 1)
    add_matrix(
        doc,
        ("序号", "测试场景", "验证结果"),
        (
            ("1", "资料不足时拒绝回答", "删除宝宝事实后，回答原样显示资料不足，模型调用次数为0"),
            ("2", "装备分析读取数字", "提示上下文包含当前鞋子的速度55、敏捷40，并声明结构化数字优先"),
            ("3", "价格无样本拒绝估价", "没有2条可比A/B/C样本时提前拦截，不调用模型"),
            ("4", "历史方案不覆盖事实", "DeepSeek资料保持reference_only，当前snapshot_id仍为事实来源"),
            ("5", "投资建议优先游戏币", "A零人民币、B低成本游戏币、C高投入按固定顺序输出"),
            ("6", "人民币不作默认推荐", "检测到“优先人民币购买”后自动重试；两次均不合规则安全拒绝"),
            ("7", "仓库出售/自用比较", "仓库问题必须同时出现自用价值和出售价值，否则校验失败"),
            ("8", "回答结构与自动重分析", "第一次缺结构、第二次合规；最终七项自检全部通过"),
        ),
        [700, 3550, 5110],
    )

    add_heading(doc, "六、完整回归与数据保护", 1)
    add_heading(doc, "6.1 自动化回归", 2)
    add_callout(doc, "完整测试：156项通过，0项失败；运行时间约40秒。")
    add_label_paragraph(doc, "覆盖范围", "账号档案、导入、去重、实时更新、价格、市场、AI对话、正式分析、任务、知识库、Markdown、文件提取、UI布局、数据环境和桌面启动。")
    add_label_paragraph(doc, "编译检查", "全部源代码完成编译扫描，没有语法错误。")
    add_label_paragraph(doc, "模型测试", "使用本地模拟模型验证提示、重试和校验，不发送真实API请求，不消耗正式模型额度。")

    add_heading(doc, "6.2 正式数据库只读核验", 2)
    add_matrix(
        doc,
        ("数据库", "大小", "开发前后", "完整性"),
        (
            ("账号主库", "446,464字节", "SHA-256一致", "ok"),
            ("分析库", "380,928字节", "SHA-256一致", "ok"),
            ("导入库", "393,216字节", "SHA-256一致", "ok"),
            ("资料分析库", "22,843,392字节", "SHA-256一致", "ok"),
            ("资料库", "77,926,400字节", "SHA-256一致", "ok"),
        ),
        [3300, 1800, 2600, 1660],
    )
    add_label_paragraph(doc, "账号主库SHA-256", "C9A72910C27CF7DB6167BD989CD2E858E4C4765ACB254BCBCA2FAFC97F671F51")
    add_label_paragraph(doc, "分析库SHA-256", "D4723369F8D4181AD579B9000BE735A0C680BDB64955D21A0BE98E52019C2980")
    add_label_paragraph(doc, "导入库SHA-256", "5C7A0067DAFF725094100F31411F26DC6CAFBC5858D6F954830A070C367DE0C4")
    add_label_paragraph(doc, "资料分析库SHA-256", "7A00E077D8FBF3E0E41CEB693C882DD5EEF52B2154670C10447A0868E0A8772A")
    add_label_paragraph(doc, "资料库SHA-256", "EBDEE1ED396745D9BE9D7D0BDA137CB568C924A9D7139811143EA2E0267D0F99")
    add_label_paragraph(doc, "结论", "5个正式数据库的文件大小和SHA-256与开发前完全相同，PRAGMA integrity_check全部返回ok。")

    add_heading(doc, "七、当前使用效果", 1)
    add_label_paragraph(doc, "普通账号问题", "AI会引用当前快照和攻略，明确区分事实、推测和下一步建议。")
    add_label_paragraph(doc, "装备或宝宝问题", "必须读取现有数字；双方数据不完整时不计算提升差值。")
    add_label_paragraph(doc, "价格问题", "没有至少2条可比样本时只说明样本不足，不给精准估价。")
    add_label_paragraph(doc, "投资问题", "先显示零人民币方案，再显示低成本游戏币方案；高投入和现金方案永远不是默认。")
    add_label_paragraph(doc, "仓库问题", "必须比较卖掉换游戏币与自己使用的价值，不能直接当作已有免费材料。")
    add_label_paragraph(doc, "异常回答", "系统自动重做一次；仍不合规则阻止正式输出，并显示具体失败原因。")

    add_heading(doc, "八、边界与说明", 1)
    add_label_paragraph(doc, "未运行正式AI分析", "本次只使用隔离测试数据库和模拟模型验证，没有对威海卫正式账号执行新的AI分析。")
    add_label_paragraph(doc, "不自动交易", "系统不会购买、出售、充值、修改游戏客户端或执行任何交易。")
    add_label_paragraph(doc, "不自动修改事实", "AI建议和用户对话不会直接改账号快照、价格或投资记录，仍需用户确认。")
    add_label_paragraph(doc, "不承诺收益", "回本逻辑用于解释因果路径；没有真实产出和成交数据时不会给确定收益。")
    add_label_paragraph(doc, "价格时效", "历史价格只代表当时样本，不等于实时行情；服务器和时间变化会降低可信度。")

    add_callout(
        doc,
        "交付状态：开发完成、8项专项测试通过、156项完整回归通过、正式数据库未改变。"
        "重新启动软件后，新规则将自动用于AI对话、正式分析和购买判断。",
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
