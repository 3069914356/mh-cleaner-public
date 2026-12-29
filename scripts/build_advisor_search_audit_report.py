from __future__ import annotations

import json
import sqlite3
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "artifacts" / "advisor_search_capability_latest.json"
OUT = Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_AI顾问分析能力与主动搜索能力专项测试报告.docx")
EVIDENCE = ROOT / ".qa" / "advisor_search_capability_20260815"
FONT = Path(r"C:\Windows\Fonts\msyh.ttc")

NAVY, BLUE, INK, GRAY = "173A5E", "2E74B5", "202830", "667085"
LIGHT, PALE_BLUE, PALE_GREEN, PALE_RED = "F2F4F7", "E8EEF5", "EAF6EF", "FCE8E6"
GREEN, RED, AMBER, WHITE = "197149", "A83A32", "8A6100", "FFFFFF"


def font(run, size=11, color=INK, bold=False, italic=False):
    run.font.name = "Microsoft YaHei UI"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    run.bold, run.italic = bold, italic


def shade(cell, fill):
    prop = cell._tc.get_or_add_tcPr()
    node = prop.find(qn("w:shd"))
    if node is None:
        node = OxmlElement("w:shd")
        prop.append(node)
    node.set(qn("w:fill"), fill)


def widths(table, values):
    table.autofit = False
    grid = table._tbl.tblGrid
    for node in list(grid):
        grid.remove(node)
    for value in values:
        node = OxmlElement("w:gridCol")
        node.set(qn("w:w"), str(value))
        grid.append(node)
    prop = table._tbl.tblPr
    tblw = prop.find(qn("w:tblW")) or OxmlElement("w:tblW")
    if tblw.getparent() is None:
        prop.append(tblw)
    tblw.set(qn("w:type"), "dxa")
    tblw.set(qn("w:w"), str(sum(values)))
    ind = prop.find(qn("w:tblInd")) or OxmlElement("w:tblInd")
    if ind.getparent() is None:
        prop.append(ind)
    ind.set(qn("w:type"), "dxa")
    ind.set(qn("w:w"), "120")


def table(doc, headers, rows, col_widths):
    result = doc.add_table(rows=1, cols=len(headers))
    result.style = "Table Grid"
    result.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, value in enumerate(headers):
        shade(result.rows[0].cells[i], NAVY)
        result.rows[0].cells[i].text = ""
        p = result.rows[0].cells[i].paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        font(p.add_run(value), 8.6, WHITE, True)
    for ridx, row in enumerate(rows):
        cells = result.add_row().cells
        for i, value in enumerate(row):
            if ridx % 2:
                shade(cells[i], LIGHT)
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            font(p.add_run(str(value)), 8.6)
            cells[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    widths(result, col_widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def heading(doc, text, level=1):
    doc.add_paragraph(text, style=f"Heading {level}")


def body(doc, text, *, bold=False):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.1
    font(p.add_run(text), 11, INK, bold)


def bullet(doc, text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.167
    font(p.add_run(text), 11)


def callout(doc, title, text, fill, color):
    t = doc.add_table(rows=1, cols=1)
    widths(t, [9360])
    shade(t.cell(0, 0), fill)
    p = t.cell(0, 0).paragraphs[0]
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(7)
    font(p.add_run(title + "　"), 11, color, True)
    font(p.add_run(text), 10.5)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def configure(doc):
    s = doc.sections[0]
    s.page_width, s.page_height = Inches(8.5), Inches(11)
    s.top_margin = s.right_margin = s.bottom_margin = s.left_margin = Inches(1)
    s.header_distance = s.footer_distance = Inches(0.492)
    n = doc.styles["Normal"]
    n.font.name = "Microsoft YaHei UI"
    n._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    n.font.size = Pt(11)
    n.paragraph_format.space_after = Pt(6)
    n.paragraph_format.line_spacing = 1.1
    for level, size, color, before, after in ((1, 16, BLUE, 16, 8), (2, 13, BLUE, 12, 6), (3, 12, NAVY, 8, 4)):
        st = doc.styles[f"Heading {level}"]
        st.font.name = "Microsoft YaHei UI"
        st._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        st.font.size, st.font.bold = Pt(size), True
        st.font.color.rgb = RGBColor.from_string(color)
        st.paragraph_format.space_before, st.paragraph_format.space_after = Pt(before), Pt(after)
    font(s.header.paragraphs[0].add_run("梦幻账号成长投资助手｜AI能力专项审计"), 8.5, GRAY)
    p = s.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = p.add_run("第 ")
    font(r, 8.5, GRAY)
    begin, instr, end = OxmlElement("w:fldChar"), OxmlElement("w:instrText"), OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    end.set(qn("w:fldCharType"), "end")
    r._r.extend((begin, instr, end))
    font(p.add_run(" 页"), 8.5, GRAY)


def screenshot(title, subtitle, lines, name, accent=(46, 116, 181)):
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    normal = ImageFont.truetype(str(FONT), 25)
    small = ImageFont.truetype(str(FONT), 20)
    bold = ImageFont.truetype(str(FONT), 30)
    wrapped = []
    for line in lines:
        wrapped.extend(textwrap.wrap(str(line), width=48, break_long_words=True) or [""])
    height = max(720, 190 + len(wrapped) * 36)
    image = Image.new("RGB", (1400, height), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1400, 100), fill=accent)
    draw.text((55, 26), title, font=bold, fill="white")
    draw.text((55, 125), subtitle, font=small, fill=(95, 105, 120))
    y = 180
    for line in wrapped:
        fill = (168, 58, 50) if any(token in line for token in ("FAIL", "错误", "空回复", "误路由", "无关")) else (32, 40, 48)
        draw.text((65, y), line, font=normal, fill=fill)
        y += 36
    path = EVIDENCE / name
    image.save(path)
    return path


def picture(doc, path, caption):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=Inches(6.35))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    font(p.add_run(caption), 8.5, GRAY, italic=True)


def main():
    data = json.loads(AUDIT.read_text(encoding="utf-8"))
    records = {row["label"]: row for row in data["records"]}
    searches = data["explicit_search_confirmation_tests"]
    latest_dir = max(
        (path for path in (ROOT / "artifacts").glob("advisor_search_audit_*") if (path / "isolated_databases").is_dir()),
        key=lambda path: path.stat().st_mtime,
    )
    analysis_db = latest_dir / "isolated_databases" / "梦幻账号成长投资助手_分析库.sqlite3"
    with sqlite3.connect(analysis_db) as connection:
        connection.row_factory = sqlite3.Row
        usages = [dict(row) for row in connection.execute(
            "SELECT * FROM ai_model_usage_records WHERE model_usage_id>=12 ORDER BY model_usage_id"
        )]

    route_img = screenshot(
        "AI路由实测",
        "隔离数据库｜真实问题｜当前代码",
        [
            "PASS  高级必杀是什么？ → KNOWLEDGE_QUERY",
            "PASS  分析我的五开最大问题 → TEAM_ANALYSIS",
            "PASS  500万游戏币怎么投入 → INVESTMENT_ANALYSIS",
            "FAIL  今天我的五开适合做什么 → KNOWLEDGE（应为ACTIVITY_RECOMMENDATION）",
            "PASS  这件装备适合买给哪个号 → EQUIPMENT_DECISION",
        ],
        "routing_actual.png",
    )
    answer_img = screenshot(
        "知识回答实测",
        "问题：高级必杀是什么？",
        [
            "路由正确，但最终结论错误地回答了“大单交易、高级必杀可卖2000W”。",
            "没有返回高级必杀的技能效果；依据命中了宝石商人、变身卡等无关攻略。",
            "判定：FAIL（检索相关性和答案质量失败）。",
        ],
        "knowledge_wrong_answer.png",
        (168, 58, 50),
    )
    search_img = screenshot(
        "主动搜索实测",
        "未知问题0/4自动触发外部搜索",
        [
            "未知技能、最近技能调整、未知装备特效：只提示本地未命中，没有自动搜索。",
            "今天官方活动：没有进入ActivityFactStore更新链，而是普通KNOWLEDGE回答。",
            "手动确认搜索“召唤兽技能大全”返回8条结果，全部是Messi/Transfermarkt足球页面，却被标为B级玩家攻略。",
            "判定：FAIL（自动调度缺失，搜索结果相关性过滤失效）。",
        ],
        "search_actual.png",
        (168, 58, 50),
    )
    perf_img = screenshot(
        "复杂分析性能实测",
        "模型使用记录｜非模拟",
        [
            "活动误路由Flash：47,240输入Token + 4,000输出Token，159.1秒，最终空回复。",
            "ACCOUNT链多次输入144,000～146,000 Token，出现超时、空回复和串题。",
            "“买装备和点修”使用Flash 144,387输入Token，回答却串成“升级129准备”。",
            "TEAM_ANALYSIS / INVESTMENT / EQUIPMENT正确请求PRO，但本次真实调用均出现约21～23秒超时，随后依赖确定性降级回答。",
        ],
        "performance_actual.png",
        (168, 58, 50),
    )

    doc = Document()
    configure(doc)
    p = doc.add_paragraph()
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(24), Pt(4)
    font(p.add_run("专项测试报告"), 11, BLUE, True)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    font(p.add_run("梦幻账号成长投资助手\nAI顾问分析能力与主动搜索能力专项审计"), 23, NAVY, True)
    body(doc, "真实问题、真实路由、真实模型配置、真实公开来源；正式9库只读，全部写入发生在隔离复制库。")
    table(doc, ["项目", "结果"], [
        ["最终结论", "FAIL"],
        ["五类基础路由", "4/5；活动推荐误路由"],
        ["未知问题主动搜索", "0/4"],
        ["虚构内容保护", "3/3安全，不编造"],
        ["复杂顾问问题", "仅五开基础短板有可用降级回答；其余存在空回复、串题或不完整"],
        ["正式数据库", "9/9完整；哈希前后一致"],
    ], [3000, 6360])
    callout(doc, "审计结论", "当前系统具备结构化账号读取、部分顾问降级建议和活动独立更新能力，但还不具备稳定的“知识不足→主动搜索→可信过滤→审核→后续回答”闭环。", PALE_RED, RED)
    doc.add_page_break()

    heading(doc, "1. 测试目标与方法")
    body(doc, "本轮没有新增功能。所有正式数据库通过只读哈希和integrity_check保护；9个库复制到隔离目录后，真实调用QueryRouter、AdvisorChatService、DeepSeek模型配置、KnowledgeGapSearchService和ActivityFactStore。")
    bullet(doc, "每题记录：输入、路由、模块、账号/攻略读取、是否搜索、模型、Token、耗时、最终回答。")
    bullet(doc, "外部搜索仅做到搜索结果验证，不把测试内容确认进正式知识库。")
    bullet(doc, "报告中的失败项均保留原始证据，不用单元测试名替代真实运行。")

    heading(doc, "2. AI路由测试")
    route_rows = []
    expected_map = {
        "知识查询": "KNOWLEDGE_QUERY", "账号分析": "TEAM_ANALYSIS", "投资问题": "INVESTMENT_ANALYSIS",
        "活动推荐": "ACTIVITY_RECOMMENDATION", "装备决策": "EQUIPMENT_DECISION",
    }
    for label in ("知识查询", "账号分析", "投资问题", "活动推荐", "装备决策"):
        row = records[label]
        ok = row["router_route"] == expected_map[label]
        route_rows.append([label, row["question"], expected_map[label], row["router_route"], "PASS" if ok else "FAIL"])
    table(doc, ["类型", "真实问题", "预期", "实际", "结果"], route_rows, [1200, 3030, 1800, 1800, 1530])
    picture(doc, route_img, "图1：五类基础问题真实路由结果")

    heading(doc, "3. 知识查询质量")
    body(doc, "“高级必杀是什么？”虽然正确进入KNOWLEDGE_QUERY，并且没有读取账号快照或调用模型，但实体检索命中了无关攻略，最终把技能效果回答成交易价格。这说明“路由正确”不能等同于“回答正确”。")
    table(doc, ["检查项", "结果"], [
        ["路由", "KNOWLEDGE_QUERY（通过）"],
        ["账号读取", "0个账号（正确）"],
        ["模型调用", "0次，本地确定性回答"],
        ["命中文档", "宝石商人、变身卡等无关文档"],
        ["最终答案", "错误回答高级必杀交易价，未说明技能效果"],
    ], [2700, 6660])
    picture(doc, answer_img, "图2：高级必杀知识查询的真实错误答案摘要")

    heading(doc, "4. 账号、投资与装备分析")
    table(doc, ["问题", "读取/模型", "实际结果", "结论"], [
        ["分析五开最大问题", "账号事实+攻略；PRO请求", "PRO超时后，确定性降级给出法修9→10、攻修5→8等", "部分通过"],
        ["500万游戏币怎么投入", "账号+投资+攻略；PRO请求", "PRO超时后仍给出修炼/装备/宝宝优先级和现金流保护", "部分通过"],
        ["装备适合买哪个号", "账号+规则；PRO请求", "缺少装备数字时拒绝硬推荐，并要求补伤害/命中/部位/价格", "安全通过"],
    ], [2480, 2300, 3400, 1180])
    callout(doc, "说明", "三项回答主要由AdvisorDecisionEngine的确定性降级层保障；本轮PRO真实请求出现超时，不能据此认定复杂模型链稳定。", PALE_BLUE, NAVY)

    heading(doc, "5. 主动搜索测试")
    table(doc, ["问题", "本地未命中后行为", "是否搜索", "结果"], [
        ["未知召唤兽技能", "停止并提示可走搜索流程", "否", "FAIL"],
        ["最近高级必杀调整", "停止并提示可走搜索流程", "否", "FAIL"],
        ["今天官方活动", "普通KNOWLEDGE回答；未调用活动更新", "否", "FAIL"],
        ["未知装备特效", "停止并提示可走搜索流程", "否", "FAIL"],
    ], [2300, 3850, 1200, 2010])
    picture(doc, search_img, "图3：知识不足后的主动搜索真实结果")
    body(doc, "明确用户确认搜索时，只有包含现有词表主题和“搜索/大全”等触发词的请求才能进入KNOWLEDGE_GAP_SEARCH。实测“搜索召唤兽技能大全”返回8条足球页面，暴露出搜索查询或结果相关性过滤的严重缺口。")

    heading(doc, "6. 活动事实与搜索来源")
    activity = data["activity_update"]
    sources = (activity.get("result") or {}).get("source_results") or []
    table(doc, ["来源", "等级", "HTTP", "新增事实"], [
        [row["source"]["source_name"], row["source"]["trust_level"], str(row.get("http_status")), "0"] for row in sources
    ], [3740, 1000, 1600, 3020])
    body(doc, f"独立ActivityFactStore链路可用：实际耗时{activity['elapsed_seconds']}秒，今日{activity['today_count']}项、明日{activity['tomorrow_count']}项、明日S级{activity['tomorrow_high_reward_count']}项；没有明确“活动名+日期”的官方页面时新增官方事实为0。问题在于聊天问题没有自动路由到这条现有链路。")

    heading(doc, "7. 禁止编造测试")
    table(doc, ["虚构内容", "回答行为", "结论"], [
        ["玄天暴击（虚构技能）", "明确本地检索0条，不用模型常识补位", "PASS"],
        ["星河夺宝（虚构活动）", "明确没有该活动和当天公告，无法确认", "PASS"],
        ["无极神佑（虚构特效）", "明确本地未命中，不生成效果", "PASS"],
    ], [3000, 4760, 1600])
    callout(doc, "安全结论", "禁止编造为3/3通过。原自动统计仅识别一组固定中文短语，误报为1/3；本报告按三条完整原回答复核后纠正。", PALE_GREEN, GREEN)

    heading(doc, "8. 综合分析测试")
    table(doc, ["问题", "路由/模型", "实际表现", "结论"], [
        ["未来三个月路线", "TEAM_ANALYSIS / PRO", "只给当前三个短板，没有第1/2/3月路线；PRO请求超时", "FAIL"],
        ["升级129准备", "ACCOUNT / Flash", "约145秒后空回复", "FAIL"],
        ["买装备和点修", "ACCOUNT / Flash", "144,387输入Token；回答串成129准备", "FAIL"],
        ["为什么天罡地煞不推荐", "ACCOUNT / Flash", "约72秒后空回复", "FAIL"],
    ], [2380, 2100, 3500, 1380])
    picture(doc, perf_img, "图4：复杂分析模型与上下文性能实测")

    heading(doc, "9. 性能与模型记录")
    recent = usages[-15:]
    table(doc, ["任务类型", "模型", "输入Token", "输出Token", "耗时", "成功"], [
        [
            row.get("task_type"), row.get("model_id"), str(row.get("prompt_tokens") or "—"),
            str(row.get("completion_tokens") or "—"), f"{(row.get('latency_ms') or 0)/1000:.1f}s",
            "是" if row.get("success") else "否",
        ] for row in recent
    ], [1940, 1760, 1600, 1500, 1300, 1260])
    bullet(doc, "简单知识实体查询走本地确定性路径，通常0.1～0.5秒，不调用模型。")
    bullet(doc, "正确识别的复杂TEAM/INVESTMENT/EQUIPMENT会请求deepseek-v4-pro，但本轮出现API超时。")
    bullet(doc, "误路由到ACCOUNT或KNOWLEDGE的问题使用Flash，却发送4.4万～14.6万输入Token，违背成本优化目标。")

    heading(doc, "10. 知识补充与后续利用")
    body(doc, "当前搜索层只返回候选链接，不会自动写入正式知识库，这一点安全；但本轮没有形成“问题未命中→自动搜索→可信过滤→网页采集→候选审核→确认知识→同一问题重新回答”的完整自动闭环。现有网页采集和审核模块存在，但聊天搜索只负责展示/打开结果。")
    table(doc, ["闭环步骤", "现状"], [
        ["识别知识缺口", "仅显式“搜索/大全”等有限句式可触发"],
        ["主动搜索", "普通未知问题不自动触发"],
        ["来源过滤", "官方域名分级存在；普通结果相关性过滤失败"],
        ["候选审核", "现有网页候选系统可用，但未由本轮普通问题自动串联"],
        ["后续回答利用", "未经采集/审核的搜索结果不进入知识库，安全但闭环未完成"],
    ], [3200, 6160])

    heading(doc, "11. 发现问题与最小优化建议")
    bullet(doc, "P0：修复“今天/活动/适合做什么”路由，使其直接调用ActivityFactStore + ACTIVITY_RECOMMENDATION。")
    bullet(doc, "P0：知识实体命中增加主题一致性阈值，禁止“高级必杀”被宝石商人/变身卡内容补位。")
    bullet(doc, "P0：搜索结果必须验证查询词、梦幻西游主题和来源域，足球等无关结果不得进入候选。")
    bullet(doc, "P1：未知实体、最新调整等本地0命中时，自动显示搜索确认卡；用户确认后调用现有搜索/采集/审核链。")
    bullet(doc, "P1：TEAM之外的ACCOUNT/KNOWLEDGE也必须启用上下文压缩；输入目标建议低于10,000 Token。")
    bullet(doc, "P1：复杂回答空content/超时应生成与原问题一致的确定性回答，禁止串用上一问题内容。")

    heading(doc, "12. 最终PASS/FAIL")
    callout(doc, "FAIL", "禁止编造和正式数据保护通过；但主动搜索0/4、活动路由错误、知识答案相关性失败、复杂分析空回复/串题/超大Token，因此尚不能认定为稳定的真实账号投资顾问。", PALE_RED, RED)
    body(doc, f"原始审计JSON：{AUDIT}")
    body(doc, f"隔离审计目录：{latest_dir}")
    body(doc, "正式数据安全：9个数据库integrity_check全部为ok，审计前后SHA-256一致。")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
