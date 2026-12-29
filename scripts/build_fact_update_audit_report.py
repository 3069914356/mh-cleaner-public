from __future__ import annotations

from pathlib import Path
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_AI对话事实更新链路专项审计报告.docx"
NAVY = "17365D"
BLUE = "2E74B5"
LIGHT = "E8EEF5"
PALE = "F4F6F9"
GREEN = "1B6B42"
AMBER = "8A5A00"
RED = "9B1C1C"
GRAY = "5B6570"


def shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=90, start=120, bottom=90, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_cell_width(cell, width_dxa: int) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(width_dxa))
    tc_w.set(qn("w:type"), "dxa")


def fix_table_geometry(table, widths: list[int]) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(sum(widths)))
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
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            set_cell_width(cell, widths[min(index, len(widths) - 1)])
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_run(run, *, size=10.5, bold=False, color="000000", font="Microsoft YaHei") -> None:
    run.font.name = font
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), font)
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def add_para(doc, text: str = "", *, bold=False, color="000000", size=10.5, after=6, before=0):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.18
    set_run(p.add_run(text), size=size, bold=bold, color=color)
    return p


def add_bullet(doc, text: str, *, color="000000"):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.375)
    p.paragraph_format.first_line_indent = Inches(-0.188)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.2
    set_run(p.add_run(text), size=10.3, color=color)
    return p


def add_heading(doc, text: str, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(16 if level == 1 else 11)
    p.paragraph_format.space_after = Pt(8 if level == 1 else 5)
    run = p.add_run(text)
    set_run(run, size=16 if level == 1 else 13, bold=True, color=BLUE if level == 1 else NAVY)
    return p


def add_callout(doc, label: str, text: str, *, fill=PALE, color=NAVY):
    table = doc.add_table(rows=1, cols=1)
    fix_table_geometry(table, [9360])
    shade(table.cell(0, 0), fill)
    p = table.cell(0, 0).paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.15
    set_run(p.add_run(label + "："), bold=True, color=color, size=10.5)
    set_run(p.add_run(text), color=color, size=10.5)
    add_para(doc, "", after=2)


def add_table(doc, headers: list[str], rows: list[list[str]], widths: list[int]):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    fix_table_geometry(table, widths)
    for index, header in enumerate(headers):
        shade(table.rows[0].cells[index], LIGHT)
        p = table.rows[0].cells[index].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run(p.add_run(header), bold=True, color=NAVY, size=9.5)
    tr_pr = table.rows[0]._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    tr_pr.append(repeat)
    for row_values in rows:
        cells = table.add_row().cells
        no_split = OxmlElement("w:cantSplit")
        table.rows[-1]._tr.get_or_add_trPr().append(no_split)
        for index, value in enumerate(row_values):
            set_cell_width(cells[index], widths[index])
            set_cell_margins(cells[index])
            cells[index].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cells[index].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.08
            set_run(p.add_run(str(value)), size=9.2)
    add_para(doc, "", after=2)
    return table


def build() -> Path:
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.82)
    section.bottom_margin = Inches(0.78)
    section.left_margin = Inches(0.88)
    section.right_margin = Inches(0.88)
    section.header_distance = Inches(0.35)
    section.footer_distance = Inches(0.35)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.18
    for level, size in ((1, 16), (2, 13), (3, 11.5)):
        style = doc.styles[f"Heading {level}"]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(BLUE if level < 3 else NAVY)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run(header.add_run("梦幻账号成长投资助手 · 专项审计"), size=8.5, color=GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run(footer.add_run("只读审计｜正式账号事实未修改｜2026-08-12"), size=8.5, color=GRAY)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(5)
    set_run(p.add_run("专项审计报告"), size=12, bold=True, color=BLUE)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    set_run(p.add_run("AI对话更新账号事实链路"), size=25, bold=True, color=NAVY)
    add_para(doc, "审计对象：《梦幻账号成长投资助手》当前正式代码与隔离测试环境", color=GRAY, size=10.5, after=3)
    add_para(doc, "审计日期：2026年8月12日    审计方式：只读正式库 + 临时隔离库", color=GRAY, size=10.5, after=14)

    add_callout(
        doc,
        "最终结论 B：部分实现",
        "独立“实时更新”页面已经具备识别、预览、确认、新快照、历史保护和资产流转链路；但AI聊天入口没有接入这条链路。用户在聊天框中说“龙V攻修已经8了”，当前只会生成聊天记录/分析回答，不会形成待确认事实更新，也不会写入正式账号事实。",
        fill="FFF4D9",
        color=AMBER,
    )
    add_table(
        doc,
        ["审计问题", "当前结论"],
        [
            ["AI对话能否更新正式事实", "不能。聊天入口未调用RealtimeUpdateService。"],
            ["独立实时更新页能否更新", "部分能。支持有限句式和有限字段。"],
            ["是否有用户确认门", "独立页有；AI聊天没有。"],
            ["是否保留历史", "独立页有新快照、事件和不可改实时更新记录。"],
            ["是否刷新全部AI缓存", "未显式完成L1/L2/L3全层失效。"],
            ["装备替换是否联动分配", "独立页确认后已联动；AI聊天无法触发。"],
        ],
        [2700, 6660],
    )

    add_heading(doc, "1. 审计边界与数据安全", 1)
    add_para(doc, "本轮没有开发或补写“AI对话事实更新器”，只追踪已有调用链并在临时数据库演示。正式9个数据库以只读方式检查。")
    for text in (
        "正式9库PRAGMA integrity_check均为ok。",
        "正式主账号库审计前后SHA-256一致，账号快照、当前事实和投资记录没有变化。",
        "当前正式库实际存在50个asset_id：43个CURRENT_USE、7个REPLACED。用户先前提到的40个与当前库事实不一致；审计没有删除、重建或改写任何asset_id。",
        "并行网页采集开发会调整实时知识库结构；它不接入账号事实库，最终仍需统一做9库完整性复核。",
    ):
        add_bullet(doc, text)

    add_heading(doc, "2. 真实调用链结论", 1)
    add_heading(doc, "2.1 AI聊天现有链路", 2)
    add_para(doc, "当前真实链路如下：")
    add_callout(
        doc,
        "AI聊天",
        "用户输入 → app._send_ai_chat → AdvisorChatService.ask → 读取事实/知识/价格 → LLM或本地安全回答 → 保存ai_chat_messages、会话摘要和回答缓存。链路到此结束，不进入RealtimeUpdateService。",
    )
    add_bullet(doc, "入口：src/mh_growth_assistant/app.py::_send_ai_chat（约1571—1690行）。")
    add_bullet(doc, "分析：src/mh_growth_assistant/advisor_chat.py::ask（约1592—1973行）。")
    add_bullet(doc, "ask会追加聊天消息和缓存回答，但没有调用prepare/build_preview/confirm，也没有正式事实Repository写入。")
    add_bullet(doc, "现有图片识别确认明确不写数据库；AI建议反馈进入用户决策记忆，也明确不修改账号事实。")

    add_heading(doc, "2.2 独立实时更新页现有链路", 2)
    add_callout(
        doc,
        "独立页面",
        "实时更新文字 → parse_realtime_update → prepare账号匹配 → build_preview读取当前快照并比较 → 用户点击确认 → confirm保存新快照 → V1当前状态/血缘/历史/资产同步 → 投资与价格记录 → append-only实时更新记录 → 资产流转分析。",
        fill="EAF5EF",
        color=GREEN,
    )
    add_table(
        doc,
        ["环节", "已有实现", "代码证据"],
        [
            ["识别与账号匹配", "有，但规则窄", "realtime_update.py:117—315"],
            ["当前值和差异预览", "有", "realtime_update.py:326—513"],
            ["用户确认门", "有", "realtime_update_ui.py:262—310"],
            ["新快照与当前事实", "有", "realtime_update.py:526—540；repository.py:632—851"],
            ["历史和数据血缘", "有基础能力", "architecture_v1.py:324—519"],
            ["投资/价格/审计记录", "有", "realtime_update.py:549—649"],
            ["旧资产流转建议", "有", "asset_flow.py:45—387"],
            ["AI聊天接入", "缺失", "app._send_ai_chat未调用上述服务"],
        ],
        [1550, 2500, 5310],
    )

    add_heading(doc, "3. 六个真实场景逐项检查", 1)
    scenarios = [
        ("场景1｜2号龙V攻修已经8了", "不支持", RED, "“攻修”不在修炼字段词典；“已经8了”不在允许句式中。AI聊天只记录消息，独立解析器直接失败，无法形成旧值→新值预览。"),
        ("场景2｜1号执念现在气血4200，防御1050，速度620", "不支持", RED, "解析对象只提供单个character_field/value，不支持同句多个字段；句式也不匹配。无法做多字段PATCH。"),
        ("场景3｜1号换100级武器，伤害380，命中450，四孔", "部分支持", AMBER, "可识别1号、替换武器、100级和伤害380，并找到旧武器；但命中450与四孔未提取。独立页确认后能标记旧武器REPLACED并触发资产流转。"),
        ("场景4｜4号主宠换成120级吸血鬼，攻资1556，5技能", "不支持", RED, "“主宠/吸血鬼/换成/攻资”不在现有宠物规则中，误判为人物属性更新；即使识别5技能，也无法生成宝宝替换预览。"),
        ("场景5｜2号项链补充灵力104，7锻舍利子", "高风险误判", RED, "被判为新增装备，发现同槽后转为整件替换；灵力、7锻舍利子均未正确解析。若确认会以稀疏记录替换整件项链，可能丢失未提及字段。"),
        ("场景6｜刚才说错了，龙V项链不是104，是90", "不支持", RED, "没有纠错意图、上一候选关联或单独名称匹配；不能定位当前候选/当前值，也不能生成CORRECTED事件。"),
    ]
    for title, status, color, detail in scenarios:
        add_para(doc, f"{title} — {status}", bold=True, color=color, size=11, before=5, after=3)
        add_para(doc, detail, after=7)

    add_heading(doc, "4. 账号识别能力", 1)
    add_table(
        doc,
        ["输入方式", "当前结果", "风险/说明"],
        [
            ["1号—5号", "可按槽位识别", "正则仅为[1-5]。"],
            ["6号", "不可按槽位识别", "6号佳人会落入人工选择。"],
            ["龙V/执念/飞梦/海城/佳人", "不能独立提取", "account_hint只从1—5号后方截取。"],
            ["5号曼歌辅助号", "可按5号更新", "账号存在；默认不参与战斗分析不影响资料更新。"],
            ["歧义名称", "独立页会要求人工选择", "这一安全门有效，没有静默猜测。"],
        ],
        [1800, 2200, 5360],
    )

    add_heading(doc, "5. 聊天记忆与正式事实的区别", 1)
    add_table(
        doc,
        ["层级", "当前AI聊天会写入", "当前AI聊天不会写入"],
        [
            ["会话", "ai_chat_messages、会话摘要、回答缓存", "—"],
            ["决策记忆", "用户对建议的已执行/暂缓/拒绝反馈", "账号人物/装备/宝宝事实"],
            ["当前事实", "无", "account_current_states、当前人物字段、修炼字段"],
            ["资产", "无", "asset_current_states、asset_history_events"],
            ["血缘", "无正式事实血缘", "USER_CHAT来源的data_lineage_records"],
        ],
        [1500, 3650, 4210],
    )
    add_callout(doc, "判断", "“AI记得这句话”不等于“正式账号事实已经更新”。当前聊天记录增加后，snapshot_id不会因此变化。", fill="FDECEC", color=RED)

    add_heading(doc, "6. 确认门、PATCH与失败保护", 1)
    add_heading(doc, "6.1 用户确认门", 2)
    add_para(doc, "独立实时更新页有明确的‘变更预览——尚未写入’和确认按钮；预览后若账号又产生新快照，confirm会拒绝旧预览，防止覆盖新数据。AI聊天页没有事实变更卡片、确认更新或取消按钮。")
    add_heading(doc, "6.2 字段级PATCH", 2)
    add_bullet(doc, "已支持：单个人物字段修改时，先复制完整character section，再只改一个字段；未提及人物字段不会清空。")
    add_bullet(doc, "缺失：同句多个人物字段PATCH。")
    add_bullet(doc, "高风险缺失：当前装备字段补充和宝宝字段补充。现有逻辑会把同槽装备或目标宝宝按整件/整只替换。")
    add_heading(doc, "6.3 无明确数字的失败处理", 2)
    add_bullet(doc, "“龙V伤害提高了一点”会因缺少明确字段/数字而拒绝，符合安全要求。", color=GREEN)
    add_bullet(doc, "“1号换了一把很好的武器”可被识别为更换武器且缺少严格数字警告，理论上可确认一件稀疏武器，属于安全缺口。", color=RED)

    add_heading(doc, "7. 历史保护与数据血缘", 1)
    add_para(doc, "独立实时更新采用新快照，不直接改旧快照；realtime_update_records保存原始文本、前后snapshot_id、预览内容、确认内容和确认时间，并由触发器禁止UPDATE/DELETE。V1同步会更新current state并保留account_history_events、asset_history_events。")
    add_para(doc, "仍缺少USER_CHAT完整血缘：", bold=True, color=AMBER)
    for text in (
        "默认来源是“用户实时文字更新/REALTIME”，不是USER_CHAT。",
        "没有conversation_id/session_id。",
        "data_lineage_records没有保存原始聊天文本和字段级before/after。",
        "realtime_update_records没有明确关联asset_id。",
    ):
        add_bullet(doc, text)

    add_heading(doc, "8. 缓存刷新与页面刷新", 1)
    add_table(
        doc,
        ["对象", "当前行为", "结论"],
        [
            ["首页/账号页面缓存", "独立页确认后刷新账号、投资、全景与首页本地缓存", "有"],
            ["L1结构化请求缓存", "未显式调用Advisor全层失效", "缺"],
            ["L2会话/回答缓存", "未显式删除；下一次问题通常因snapshot签名改变而避开旧键", "间接安全但不完整"],
            ["L3账号核心缓存", "签名含最新snapshot_id，下一次读取通常会重建", "可避免多数旧值，但未立即清理"],
        ],
        [2000, 4890, 2470],
    )
    add_para(doc, "结论：数据库更新后大多数下一次分析会因snapshot签名变化而读取新事实，但目前没有满足“确认成功立即清除L1/L2/L3全部相关缓存”的显式链路。", color=AMBER)

    add_heading(doc, "9. 资产替换与智能分配联动", 1)
    add_para(doc, "独立实时更新页在装备/宝宝替换确认后，会调用现有TeamAssetFlowService。旧资产通过V1架构进入REPLACED，然后扫描1、2、3、4、6号参战账号，进行角色兼容、定位、数字差值和价值判断；无适配对象时给出售或仓库建议。5号辅助账号默认不参加战斗装备推荐。")
    add_bullet(doc, "已实现：新资产CURRENT_USE、旧资产REPLACED、稳定asset_id、资产事件历史。", color=GREEN)
    add_bullet(doc, "已实现：接受、拒绝、出售、暂存仓库的用户选择记录。", color=GREEN)
    add_bullet(doc, "未实现：从AI聊天触发。聊天没有事实更新确认，自然也不能触发资产流转。", color=RED)

    add_heading(doc, "10. 隔离测试结果", 1)
    add_table(
        doc,
        ["验证项目", "结果", "证据"],
        [
            ["现有实时更新/V1架构/Advisor测试", "26项通过", "临时数据库，不接触正式库"],
            ["装备替换与资产分配", "3项通过", "旧资产REPLACED与分配决策可用"],
            ["AI聊天输入：龙V攻修已经8了", "不会更新事实", "聊天+2；snapshot 6→6；realtime 0→0；攻修仍5"],
            ["正式9库完整性", "全部ok", "PRAGMA integrity_check"],
            ["正式主账号库哈希", "前后一致", "未写正式事实"],
        ],
        [2600, 1700, 5060],
    )

    add_heading(doc, "11. 当前最大缺口", 1)
    add_callout(
        doc,
        "最大缺口",
        "缺少一个连接层，而不是缺少整套事实系统：AI聊天没有确定性地识别“用户正在补充/纠正事实”，也没有复用现有实时更新服务生成确认卡。其次是现有解析器语义和字段PATCH能力太窄。",
        fill="FDECEC",
        color=RED,
    )
    add_para(doc, "因此不能新建第二套账号事实库、第二套资产生命周期或第二套缓存；应复用现有RealtimeUpdateService、V1 current architecture和TeamAssetFlow。")

    add_heading(doc, "12. 最小补全方案（本轮未执行）", 1)
    steps = [
        "在app._send_ai_chat调用Advisor前增加确定性CHAT_FACT_UPDATE路由；分析问题仍走Advisor，事实更新/纠错语句转入现有RealtimeUpdateService。",
        "扩展现有parser：1—6号与角色简称、攻修/法修缩写、“已经/现在/补充/纠正/改成”、多字段、命中/灵力/孔数/宝石、主宠/攻资等；不另造解析系统。",
        "给现有服务增加人物多字段PATCH、当前装备PATCH、当前宝宝PATCH；严格区分PATCH和REPLACE，缺关键数字禁止确认。",
        "AI聊天显示复用format_realtime_preview的确认卡：【确认更新】【取消】；未确认时绝不写库。",
        "纠错优先修改尚未确认候选；若原事实已确认，则生成新的CORRECTED快照/事件，旧历史不可改。",
        "补充USER_CHAT、conversation_id、原始文本、字段级before/after、asset_id血缘；确认成功后调用现有Advisor全层缓存失效与页面刷新。",
        "复用现有V1资产同步和资产流转；不要再建asset表。",
        "用可恢复事务编排/outbox解决主库、分析库、实时知识库跨库中途失败。",
        "增加用户六句原话、1—6号/简称/歧义、PATCH、纠错、无数字拒绝、缓存和资产流转的隔离测试。",
    ]
    for index, text in enumerate(steps, 1):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.22)
        p.paragraph_format.first_line_indent = Inches(-0.22)
        p.paragraph_format.space_after = Pt(5)
        p.paragraph_format.line_spacing = 1.18
        set_run(p.add_run(f"{index}. "), bold=True, color=BLUE, size=10.3)
        set_run(p.add_run(text), size=10.3)

    add_heading(doc, "13. 最终回答清单", 1)
    add_table(
        doc,
        ["用户关心的问题", "审计回答"],
        [
            ["1. AI对话到底能不能更新正式事实", "不能。"],
            ["2. 哪些类型可以更新", "独立实时更新页可处理部分单人物字段、部分装备/宝宝更换、出售；聊天入口均不能。"],
            ["3. 哪些不能更新", "多字段、攻修缩写、6号/简称、装备字段补充、主宠数字、纠错等。"],
            ["4. 是否需要确认", "独立页需要；聊天没有事实确认门。"],
            ["5. 是否保存历史", "独立页保存；聊天不产生事实历史。"],
            ["6. 是否刷新AI缓存", "页面刷新有；全层缓存显式失效缺失。"],
            ["7. 装备替换是否联动资产分配", "独立页会；聊天不会。"],
            ["8. 最大缺口", "聊天入口未接入现有确认式事实更新服务，且解析/PATCH能力不足。"],
            ["9. 是否需要继续开发", "需要，但只需最小补全连接层、解析和PATCH，不重造底层。"],
            ["10. 本轮是否已开发", "没有。本轮仅审计，等待用户决定。"],
        ],
        [3300, 6060],
    )

    add_heading(doc, "附录：关键代码索引", 1)
    for text in (
        "AI聊天入口：src/mh_growth_assistant/app.py::_send_ai_chat",
        "AI分析服务：src/mh_growth_assistant/advisor_chat.py::ask",
        "实时更新解析/服务：src/mh_growth_assistant/realtime_update.py",
        "实时更新确认UI：src/mh_growth_assistant/realtime_update_ui.py",
        "快照与Repository：src/mh_growth_assistant/repository.py",
        "V1当前状态/血缘/资产：src/mh_growth_assistant/architecture_v1.py",
        "缓存：src/mh_growth_assistant/ai_memory.py",
        "资产流转：src/mh_growth_assistant/asset_flow.py",
        "数据库约束：src/mh_growth_assistant/database.py",
        "相关测试：tests/test_realtime_update.py、test_v100_core_architecture.py、test_advisor_chat.py、test_v11_enhancements.py",
    ):
        add_bullet(doc, text)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.core_properties.title = "梦幻账号成长投资助手_AI对话事实更新链路专项审计报告"
    doc.core_properties.subject = "只读专项审计"
    doc.core_properties.author = "Codex"
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
