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
    / "梦幻账号成长投资助手_V0.8.4深度升级开发测试报告_2026-08-11.docx"
)


def _set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def add_matrix(
    doc: Document,
    headers: tuple[str, ...],
    rows: tuple[tuple[str, ...], ...],
    widths: list[int],
) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    _set_repeat_table_header(table.rows[0])
    for cell, value in zip(table.rows[0].cells, headers):
        cell.text = value
        set_cell_shading(cell, LIGHT_BLUE)
    for row_values in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, row_values):
            cell.text = value
    set_table_geometry(table, widths)
    style_table(table)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(0)


def add_callout(doc: Document, text: str, *, positive: bool = True) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    table.cell(0, 0).text = text
    set_cell_shading(table.cell(0, 0), GREEN if positive else LIGHT_GRAY)
    set_table_geometry(table, [9360])
    style_table(table)
    run = table.cell(0, 0).paragraphs[0].runs[0]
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
    header.text = "梦幻账号成长投资助手｜V0.8.4深度升级开发测试报告"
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
    run = title.add_run("V0.8.4 深度升级开发测试报告")
    run.bold = True
    run.font.size = Pt(23)
    run.font.color.rgb = RGBColor(0, 0, 0)
    run._element.get_or_add_rPr().get_or_add_rFonts().set(
        qn("w:eastAsia"), "Microsoft YaHei"
    )
    subtitle = doc.add_paragraph("长期账号投资顾问｜数字事实、可信价格、任务评分与每日巡检")
    subtitle.paragraph_format.space_after = Pt(14)
    subtitle.runs[0].font.size = Pt(13)
    subtitle.runs[0].font.color.rgb = RGBColor.from_string(MUTED)

    metadata = doc.add_table(rows=6, cols=2)
    metadata.style = "Table Grid"
    for row, values in zip(
        metadata.rows,
        (
            ("项目", "梦幻账号成长投资助手"),
            ("版本", "V0.8.4"),
            ("完成日期", "2026年8月11日"),
            ("最高优先级资料", r"E:\开发者\梦幻西游\威海卫\账号属性"),
            ("测试方式", "真实资料只读预览 + 隔离临时数据库 + 完整自动化回归"),
            ("正式数据保护", "未执行正式导入；5个正式数据库哈希、大小和修改时间保持不变"),
        ),
    ):
        row.cells[0].text, row.cells[1].text = values
        set_cell_shading(row.cells[0], LIGHT_BLUE)
    set_table_geometry(metadata, [2100, 7260])
    style_table(metadata)

    add_callout(
        doc,
        "最终结论：V0.8.4全部开发项已完成。真实账号属性目录可稳定识别6个账号，"
        "结构化数字提取、事实版本、价格可信等级、投资分析约束、任务评分、战略目标和每日巡检均已落地；"
        "141项自动化测试全部通过，正式数据库未被测试写入。",
    )

    add_heading(doc, "一、开发结果总览", 1)
    add_matrix(
        doc,
        ("模块", "本次完成内容", "验收"),
        (
            ("账号数字事实", "接入专用账号属性目录；修复装备区块、宠装短句和跨行覆盖；缺失数字保持未记录", "通过"),
            ("事实版本", "确认后生成账号属性V1/V2；旧快照保留；最新确认事实优先读取", "通过"),
            ("AI投资顾问", "读取账号、装备、宝宝、修炼、仓库、价格、投资、攻略和历史方案；强制五段回答", "通过"),
            ("装备投资", "只有当前与目标双方数字齐全才计算差值；强制购买、低成本替代、暂缓三案", "通过"),
            ("价格可信度", "A成交、B摆摊、C估值、D预算；优先高可信样本，D完全排除", "通过"),
            ("养成任务", "按收益、成本、风险、价值影响计算0—100优先评分；状态和复盘保持", "通过"),
            ("战略目标", "长期自用、赚钱运营、养号出售；默认养号出售并影响任务与方案排序", "通过"),
            ("每日巡检", "昨日变化、最大问题、今日任务、市场机会、风险提醒、待确认事项", "通过"),
        ),
        [1750, 6410, 1200],
    )

    add_heading(doc, "二、真实账号数字资料重新接入", 1)
    add_heading(doc, "2.1 数据优先级与确认边界", 2)
    add_label_paragraph(doc, "第一优先级", "最新确认的账号属性版本。专用目录中的资料在用户最终确认前只生成预览，不写正式账号库。")
    add_label_paragraph(doc, "后续优先级", "历史账号快照、其他账号资料、攻略知识库、历史AI方案。DeepSeek方案继续标记为仅供参考。")
    add_label_paragraph(doc, "版本规则", "同一批确认导入共享事实版本号，例如账号属性V1、账号属性V2。再次导入即使内容相同也形成新事实版本，原版本和来源链接永久保留。")
    add_label_paragraph(doc, "当前选择", "账号页面默认选择最高优先级的最新确认事实；历史版本下拉框同时显示事实版本标签、快照版本和时间。")

    add_heading(doc, "2.2 真实资料只读提取结果", 2)
    add_matrix(
        doc,
        ("号位 / 角色", "类型", "对象数量", "结构化数字字段"),
        (
            ("1号 执念莫有情", "参战", "装备6、宝宝1、宠装0", "人物1、装备18、宝宝2、修炼3"),
            ("2号 龙V傲云0003", "参战", "装备6、宝宝1、宠装0", "人物1、装备18、宝宝1、修炼1"),
            ("3号 飞梦e", "参战", "装备6、宝宝2、宠装1", "人物1、装备20、宝宝3、宠装1、修炼1"),
            ("4号 海城苏娜美", "参战", "装备6、宝宝2、宠装1", "人物1、装备21、宝宝4、宠装1、修炼3"),
            ("5号 曼歌引情ε", "辅助", "装备0、宝宝0、宠装0", "人物1；不执行战斗短板检查"),
            ("6号 S礼VII佳人", "参战", "装备6、宝宝4、宠装0", "人物1、装备18、宝宝2、修炼3"),
        ),
        [2300, 1050, 2700, 3310],
    )
    add_label_paragraph(doc, "合计", "人物数字6项、装备数字95项、宝宝数字12项、宠装数字2项、修炼数字11项；识别6个账号，冲突0项。")
    add_label_paragraph(doc, "宠装修复", "3号和4号的“穿仓库85宠装”现在进入宠装表，并记录等级85。解析在该行结束，不再被下一只115级宝宝覆盖。")
    add_label_paragraph(doc, "未记录规则", "原始资料没有完整人物面板气血、魔法、伤害、防御、速度时，仅保存明确存在的等级、技能和装备数字，不根据职业或装备名称补值。")
    add_label_paragraph(doc, "价格结果", "本次最高优先级目录未识别到可确认价格样本，价格记录为0；不会把装备备注中的预算或估算直接当成交价。")

    add_heading(doc, "三、事实版本与冲突处理", 1)
    add_matrix(
        doc,
        ("阶段", "系统行为", "安全结果"),
        (
            ("扫描与解析", "只读文件，形成账号、数字字段、来源位置和置信度", "正式库零写入"),
            ("预览", "显示账号归属、事实版本标签、将新增字段和冲突", "用户可修改、跳过或取消"),
            ("冲突确认", "A类当前事实必须确认；B类历史版本保留；C类补充资料可合并", "禁止自动覆盖"),
            ("最终确认", "生成新快照、来源关联和同批事实版本号", "旧快照永久保留"),
            ("AI读取", "只把最新确认事实作为当前；历史版本仅用于纵向变化", "历史方案不覆盖事实"),
        ),
        [1700, 4760, 2900],
    )
    add_label_paragraph(doc, "专项验证", "隔离测试连续导入V1和V2：V2成为当前事实，V1仍可读取；同一账号旧伤害1500和新伤害1520均保留在各自快照。")

    add_heading(doc, "四、AI深度投资分析升级", 1)
    add_heading(doc, "4.1 顾问目标", 2)
    add_label_paragraph(doc, "身份", "梦幻账号成长投资顾问，不是普通聊天机器人。")
    add_label_paragraph(doc, "优化目标", "低成本养号、提升五开效率、提高账号可出售价值，并为最终出售决策积累真实投入与效果证据。")
    add_label_paragraph(doc, "参战范围", "横向比较只包含1、2、3、4、6号。5号辅助账号仅分析仓库、摆摊、历史价格和物品变现。")

    add_heading(doc, "4.2 强制分析结构", 2)
    add_matrix(
        doc,
        ("要求", "实现规则"),
        (
            ("结论 / 依据 / 分析 / 风险 / 建议", "聊天与正式分析均强制校验；缺任一项不作为正式建议"),
            ("数字依据", "账号数字引用snapshot_id；价格引用price_record_id；攻略引用document_id；投资引用investment_id"),
            ("装备差值", "仅对双方均有明确数值的字段计算；任一侧缺失即显示未记录"),
            ("投资五维", "每项购买说明提升效果、投入成本、低成本替代、失败风险、账号价值影响"),
            ("三方案", "方案A购买、方案B低成本替代、方案C暂缓投入"),
            ("资料不足", "直接返回“当前资料不足，无法确定”，并列出需要补充的字段或样本"),
        ),
        [2750, 6610],
    )

    add_heading(doc, "五、价格系统可信等级", 1)
    add_matrix(
        doc,
        ("等级", "定义", "AI使用规则"),
        (
            ("A", "真实成交", "最高优先；两条及以上A样本时只使用A"),
            ("B", "摆摊观察", "A不足时补充；市场观察默认B"),
            ("C", "历史估值", "A/B不足时低可信补充，结论降级"),
            ("D", "预算", "只保留历史，完全排除在参考价与市场成交判断之外"),
        ),
        [1000, 2600, 5760],
    )
    add_label_paragraph(doc, "参考价算法", "相同名称、规格、服务器和单位内，按可信等级取样；样本1条只显示观察价；2条以上使用中位数和区间；5条以上继续使用IQR排除异常值。")
    add_label_paragraph(doc, "专项结果", "A样本3000万与3200万、C样本5000万、D预算1000万：系统只用两条A样本，中位数3100万，C和D均不进入参考区间。只有D预算时明确拒绝估价。")
    add_label_paragraph(doc, "购买联动", "用户确认的实时购买写为A级真实成交；普通市场观察默认B；历史导入按“成交、摆摊、估值、预算”自动分级。")

    add_heading(doc, "六、养成任务评分与战略目标", 1)
    add_heading(doc, "6.1 优先评分", 2)
    add_label_paragraph(doc, "公式", "优先评分 = 收益提升35% + 低成本25% + 低风险20% + 账号价值影响20%。成本和风险分数越高表示负担越大，因此以100减去原分后参与计算。")
    add_label_paragraph(doc, "颜色", "70分及以上为红色立即处理；40至69.99分为黄色近期优化；40分以下为绿色长期规划。")
    add_label_paragraph(doc, "可追溯", "任务保存四项分数、总分、公式、战略目标、证据和基线快照。首页和任务管理器均显示优先评分并按分数排序。")
    add_label_paragraph(doc, "完成复盘", "完成任务后记录时间、实际成本、完成快照和效果复盘；若没有新确认快照，结果标记为未验证，不把用户口述当属性事实。")

    add_heading(doc, "6.2 五开战略目标", 2)
    add_matrix(
        doc,
        ("目标", "建议侧重点", "状态"),
        (
            ("长期自用", "稳定体验、长期可用性、控制失败风险", "可选"),
            ("赚钱运营", "资源产出效率、现金占用、低成本周转", "可选"),
            ("养号出售", "可感知短板、账号完整度、未来可出售价值", "默认"),
        ),
        [1900, 5960, 1500],
    )
    add_label_paragraph(doc, "界面", "AI助手顶部可直接选择并保存战略目标；保存后刷新每日巡检和任务评分，已有历史任务不会删除。")

    add_heading(doc, "七、每日AI巡检", 1)
    add_matrix(
        doc,
        ("巡检项", "读取内容", "无数据时"),
        (
            ("昨日变化", "实时更新记录与投资记录", "显示未记录变化"),
            ("当前最大问题", "最高优先的确认任务或明确字段短板", "不制造问题"),
            ("今日任务", "最多5项参战账号任务，按优先评分排序", "允许显示暂不投入"),
            ("市场机会", "A/B级样本与市场观察数量", "显示暂无足够高可信样本"),
            ("风险提醒", "缺快照、低可信价格、资料不足", "显示暂无数据触发风险"),
            ("待确认事项", "暂停任务与账号事实版本数量", "显示0项"),
        ),
        [1900, 4960, 2500],
    )

    add_heading(doc, "八、测试与验收", 1)
    add_heading(doc, "8.1 V0.8.4专项测试", 2)
    add_matrix(
        doc,
        ("测试项", "验证内容", "结果"),
        (
            ("数字资料读取", "真实目录6账号、95项装备数字、2项宠装数字、冲突0", "通过"),
            ("版本管理", "账号属性V1/V2、当前选择、旧快照可读", "通过"),
            ("冲突保护", "已有A/B/C冲突回归；事实预览未确认不落库", "通过"),
            ("装备比较", "速度40对55计算+15；伤害一侧缺失显示未记录", "通过"),
            ("价格判断", "A优先、D排除、D-only拒绝估价", "通过"),
            ("投资分析", "双方数字和至少2条非D价格不足时返回需要更多资料", "通过"),
            ("任务生成", "四维评分、战略目标、自动颜色和排序", "通过"),
            ("任务完成", "状态完成、同快照效果标记未验证", "通过"),
            ("每日巡检", "5参战+1辅助，辅助号不进入战斗检查", "通过"),
            ("资料不足拒绝", "缺数字、缺样本、缺模型均不编造", "通过"),
        ),
        [2050, 6110, 1200],
    )
    add_label_paragraph(doc, "专项用例", "test_v084.py新增6个综合测试，覆盖价格、装备比较、任务评分、每日巡检、事实版本和战略目标。")
    add_label_paragraph(doc, "完整回归", "Python语法编译通过；unittest discover运行141项，耗时31.089秒，结果OK。")
    add_label_paragraph(doc, "模型测试", "统一OpenAI兼容Provider、提示词、模型返回和自动校验由本地模拟服务完成；未读取、显示或消耗用户真实API Key，未运行正式AI分析。")

    add_heading(doc, "8.2 正式数据保护", 2)
    add_matrix(
        doc,
        ("正式数据库", "大小", "SHA-256前后"),
        (
            ("梦幻账号成长投资助手.sqlite3", "446464", "E9A045F0…84B96FF｜一致"),
            ("梦幻账号成长投资助手_导入库.sqlite3", "393216", "5C7A0067…367DE0C4｜一致"),
            ("梦幻账号成长投资助手_分析库.sqlite3", "372736", "AAF4DC2B…61F3038｜一致"),
            ("梦幻账号成长投资助手_资料分析库.sqlite3", "22843392", "E3FDFF6E…CFAB2EF7｜一致"),
            ("梦幻账号成长投资助手_资料库.sqlite3", "77926400", "EBDEE1ED…26D0F99｜一致"),
        ),
        [4100, 1300, 3960],
    )
    add_label_paragraph(doc, "完整性", "上述5个正式数据库均以只读连接执行PRAGMA integrity_check，结果全部为ok。")
    add_label_paragraph(doc, "只读预览", "真实资料报告明确记录mode=READ_ONLY_PREVIEW、formal_database_write=false。")

    add_heading(doc, "九、主要代码变更", 1)
    add_matrix(
        doc,
        ("文件", "作用"),
        (
            ("database.py / repository.py", "核心库升级至schema 8：战略目标、快照来源优先级、确认状态和账号事实版本"),
            ("batch_import.py", "专用事实目录识别、Markdown装备/宠装数字修复、版本预览和确认写入"),
            ("analysis_database.py / analysis_repository.py", "分析库升级至schema 9：价格可信等级、参考价等级证据、任务四维评分"),
            ("investment_analysis.py", "装备数字差值、资料不足保护、三方案框架和参战账号投入排序"),
            ("advisor_chat.py / ai_analysis.py", "V0.8.4数据优先级、价格等级、投资五维、三方案和证据校验"),
            ("growth_tasks.py / daily_decision.py", "战略目标任务评分、完成复盘和每日六项巡检"),
            ("app.py / third_stage_ui.py", "战略目标入口、每日巡检卡、任务评分展示、价格等级录入和事实版本显示"),
            ("market_analysis.py / realtime_update.py", "市场分析排除D预算并优先高可信样本；真实购买记为A级"),
            ("test_v084.py", "V0.8.4专项自动化验收"),
        ),
        [3100, 6260],
    )

    add_heading(doc, "十、使用与正式导入说明", 1)
    add_heading(doc, "步骤1｜打开账号资料导入", 3)
    doc.add_paragraph("在资料页面进入批量智能导入，选择“账号属性事实库”。系统自动选取专用目录中的支持文件。")
    add_heading(doc, "步骤2｜检查预览", 3)
    doc.add_paragraph("查看6个账号归属、结构化数字、资料完整度、冲突和即将生成的账号属性版本。未确认前不会写正式数据库。")
    add_heading(doc, "步骤3｜逐个确认并最终确认", 3)
    doc.add_paragraph("逐个确认账号，处理A类冲突后，再点击最终确认。系统生成新事实版本、快照和来源关联，旧版本继续保留。")
    add_heading(doc, "步骤4｜检查账号页面和AI助手", 3)
    doc.add_paragraph("账号页面默认显示最新确认事实；AI助手按战略目标执行每日巡检。涉及购买时，检查价格等级、数字差值和A/B/C三方案。")

    add_heading(doc, "十一、已知资料限制", 1)
    add_label_paragraph(doc, "人物面板", "当前原始文件多数只明确记录等级、加点描述和强身，不包含完整气血、魔法、伤害、法伤、防御、法防与速度面板，因此相关页面显示未记录。")
    add_label_paragraph(doc, "宝宝详情", "部分宝宝只有名称、等级或技能摘要，成长与五项资质缺失；AI只能指出资料不足，不能判断真实强弱。")
    add_label_paragraph(doc, "宠装属性", "3号、4号只明确记录85级仓库宠装，未记录伤害、防御、气血和速度数值；系统保存等级和来源，但不补属性。")
    add_label_paragraph(doc, "市场价格", "专用事实目录本次没有可确认价格样本。后续需要用户将真实成交标为A、摆摊观察标为B，才能提高价格判断可信度。")
    add_label_paragraph(doc, "正式导入", "本次按安全要求只完成真实资料预览和验证，没有替用户点击最终确认。正式版本将在用户确认后写入。")

    add_heading(doc, "十二、最终验收结论", 1)
    add_callout(
        doc,
        "V0.8.4已形成“账号数字事实版本—可信价格—深度投资分析—任务评分—完成复盘—每日巡检”的长期顾问闭环。"
        "系统能够明确区分当前事实、历史快照、攻略和历史AI方案；能够在资料不足时拒绝编造；能够以养号出售为默认目标排序低成本、效率和价值提升任务。"
        "本次真实资料仍停留在只读预览，等待用户在软件中进行最终确认。",
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
