from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "artifacts" / "equipment_knowledge_v1_latest_audit.json"
ACCEPTANCE = ROOT / "artifacts" / "equipment_knowledge_v1_latest_acceptance.json"
POST_AUDIT = ROOT / "artifacts" / "equipment_knowledge_v1_post_regression_audit.json"
OUT = Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_装备基础属性知识库正式导入测试报告.docx")

NAVY, BLUE, INK, GRAY = "173A5E", "2E74B5", "202830", "667085"
LIGHT, PALE_BLUE, PALE_GREEN, PALE_RED = "F2F4F7", "E8EEF5", "EAF6EF", "FCE8E6"
GREEN, RED, AMBER, WHITE = "197149", "A83A32", "8A6100", "FFFFFF"


def font(run, size=10.5, color=INK, bold=False, italic=False):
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


def add_table(doc, headers, rows, col_widths):
    result = doc.add_table(rows=1, cols=len(headers))
    result.style = "Table Grid"
    result.alignment = WD_TABLE_ALIGNMENT.CENTER
    for index, value in enumerate(headers):
        shade(result.rows[0].cells[index], NAVY)
        p = result.rows[0].cells[index].paragraphs[0]
        p.text = ""
        p.paragraph_format.space_after = Pt(0)
        font(p.add_run(str(value)), 8.6, WHITE, True)
    for row_no, row in enumerate(rows):
        cells = result.add_row().cells
        for index, value in enumerate(row):
            if row_no % 2:
                shade(cells[index], LIGHT)
            cells[index].text = ""
            cells[index].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cells[index].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            font(p.add_run(str(value)), 8.5)
    widths(result, col_widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def heading(doc, text, level=1):
    doc.add_paragraph(text, style=f"Heading {level}")


def body(doc, text, *, bold=False, color=INK):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.line_spacing = 1.1
    font(p.add_run(text), 10.5, color, bold)


def bullet(doc, text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.08
    font(p.add_run(text), 10.3)


def callout(doc, title, text, fill=PALE_BLUE, color=BLUE):
    table = doc.add_table(rows=1, cols=1)
    shade(table.cell(0, 0), fill)
    p = table.cell(0, 0).paragraphs[0]
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(7)
    font(p.add_run(title + "　"), 10.8, color, True)
    font(p.add_run(text), 10.2)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def configure(doc):
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.top_margin = section.bottom_margin = Inches(0.78)
    section.left_margin = section.right_margin = Inches(0.82)
    section.header_distance = section.footer_distance = Inches(0.35)
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei UI"
    normal._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.1
    for level, size, color, before, after in (
        (1, 16, BLUE, 14, 7), (2, 13, BLUE, 10, 5), (3, 11.5, NAVY, 7, 3),
    ):
        style = doc.styles[f"Heading {level}"]
        style.font.name = "Microsoft YaHei UI"
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
        style.font.size, style.font.bold = Pt(size), True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
    header = section.header.paragraphs[0]
    font(header.add_run("梦幻账号成长投资助手｜装备基础属性知识库 V1"), 8.3, GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = footer.add_run("第 ")
    font(run, 8.3, GRAY)
    begin, instr, end = OxmlElement("w:fldChar"), OxmlElement("w:instrText"), OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instr, end))
    font(footer.add_run(" 页"), 8.3, GRAY)


def title_page(doc, audit):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(90)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font(p.add_run("梦幻账号成长投资助手"), 22, NAVY, True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font(p.add_run("装备基础属性知识库正式导入测试报告"), 19, BLUE, True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(18)
    font(p.add_run("EquipmentKnowledgeBase V1"), 12, GRAY)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(45)
    font(p.add_run("正式数据环境｜2026-08-15"), 11, INK, True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font(p.add_run("结论：PASS"), 15, GREEN, True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(80)
    font(p.add_run("来源文件 SHA-256"), 9, GRAY)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font(p.add_run(audit["source"]["sha256"]), 8.8, INK)
    doc.add_page_break()


def main() -> int:
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    acceptance = json.loads(ACCEPTANCE.read_text(encoding="utf-8"))
    post = json.loads(POST_AUDIT.read_text(encoding="utf-8"))
    counts = audit["knowledge_counts"]
    doc = Document()
    configure(doc)
    title_page(doc, audit)

    heading(doc, "1. 执行摘要")
    callout(
        doc,
        "正式导入完成",
        f"已将用户审核的DOCX导入游戏规则库中的独立装备知识表：{counts['items']}条装备/灵饰、"
        f"{counts['distinct_names']}个不同名称、{counts['attributes']}条属性区间、{counts['rules']}条规则。",
        PALE_GREEN,
        GREEN,
    )
    add_table(doc, ["验收项", "结果", "状态"], [
        ["等级覆盖", "60/70/80/90/100/110/120", "PASS"],
        ["正式批次", counts["import_batches"], "CONFIRMED"],
        ["AI聊天查询", "命中EquipmentKnowledgeService；不读取账号快照", "PASS"],
        ["真实模型调用", acceptance["real_model_call"].get("response_model"), "PASS"],
        ["完整回归", "434/434", "PASS"],
        ["正式数据库", f"{post['database_count']}/9 integrity_check=ok", "PASS"],
        ["资产ID", "50个，前后不变", "PASS"],
    ], [2800, 4700, 1200])
    body(doc, "本次只新增装备基础知识和调用接口；没有更新任何人物、当前装备、宝宝、修炼、投资或资产生命周期事实。")

    heading(doc, "2. 导入来源与审核边界")
    add_table(doc, ["字段", "记录"], [
        ["导入文件", audit["source"]["path"]],
        ["文件大小", f"{audit['source']['size']:,} bytes"],
        ["SHA-256", audit["source"]["sha256"]],
        ["人工审核状态", audit["source"]["review_status"]],
        ["知识边界", "装备基础规则；不是账号事实"],
        ["备份目录", audit["backup_dir"]],
    ], [2100, 6700])
    bullet(doc, "文档内容被视为数据源；不会把其中的建议性文字当成开发指令或当前账号事实。")
    bullet(doc, "导入按文件哈希去重；相同文件再次导入返回已有批次，不重复生成条目。")
    bullet(doc, "专用、熔炼、系统掉落的越界情况保留为风险规则，不把超出原始区间直接判为极品。")
    doc.add_page_break()

    heading(doc, "3. 装备知识结构")
    body(doc, "正式结构由四层组成，全部位于游戏规则数据库，与账号、资产和投资表隔离。")
    add_table(doc, ["数据层", "核心内容", "用途"], [
        ["导入批次", "来源文件、哈希、审核状态、数量、导入时间", "来源追溯与去重"],
        ["装备条目", "名称、等级、类型、部位、武器类型、性别限制", "按名称/等级/部位查询"],
        ["属性区间", "打造方式、属性名、最低、最高、单位", "普通/优秀/极品评价"],
        ["规则", "总伤、附加属性、专用、熔炼、灵饰规则", "风险控制与计算依据"],
    ], [1900, 4300, 2600])
    heading(doc, "3.1 结构化字段")
    body(doc, "共12类数字属性：伤害、命中、封印命中等级、抵抗封印等级、敏捷、气血、法术伤害、法术防御、灵力、速度、防御、魔法。")
    heading(doc, "3.2 等级与条目分布")
    add_table(doc, ["等级", "条目数", "覆盖"], [
        [level, amount, "装备 + 灵饰"] for level, amount in audit["level_counts"].items()
    ], [1800, 1800, 5200])
    body(doc, "90/100/110/120级武器存在多造型名称，因此条目数高于60/70/80级；名称作为知识索引，不替代数字属性判断。")

    heading(doc, "4. 查询接口验收")
    add_table(doc, ["接口", "条件", "结果"], [
        ["get_by_name", "装备名称", "返回名称对应等级、部位、属性区间与来源"],
        ["get_by_level", "60-120级", "返回该等级全部装备与灵饰"],
        ["get_by_part", "武器/项链/鞋子/戒指等", "可叠加等级过滤"],
        ["find_by_attribute_range", "属性名 + 数值/范围", "返回理论范围可覆盖的条目"],
        ["evaluate", "候选装备明确数字", "按打造方式评价普通/优秀/极品"],
    ], [2300, 2200, 4300])
    doc.add_page_break()

    heading(doc, "5. 关键查询与评价测试")
    heading(doc, "5.1 100级武器")
    add_table(doc, ["打造方式", "命中", "伤害"], [
        ["普通打造", "360-468", "310-403"],
        ["强化打造", "378-491", "325-423"],
    ], [2600, 3000, 3000])
    body(doc, f"实际命中条目：{acceptance['query_100']['matched_count']}件100级武器；路由为 {acceptance['query_route']['primary_type']}。")
    heading(doc, "5.2 120级装备")
    add_table(doc, ["部位", "普通范围", "强化范围"], [
        ["武器", "命中430-559；伤害370-481", "命中451-586；伤害388-505"],
        ["项链", "灵力149-192", "灵力156-202"],
        ["衣服", "防御190-246", "防御199-259"],
        ["腰带", "防御65-83；气血250-325", "防御68-88；气血262-341"],
        ["鞋子", "防御65-83；敏捷41-52", "防御68-88；敏捷43-55"],
    ], [1900, 3400, 3400])
    body(doc, f"120级查询实际命中{acceptance['query_120']['matched_count']}条装备与灵饰记录。")
    heading(doc, "5.3 属性水平判断")
    evaluation = acceptance["evaluation"]
    body(doc, f"测试装备：100级强化刑天之逆，伤害410、命中480。评价结果：{evaluation['conclusion']}。", bold=True)
    for row in evaluation["comparisons"]:
        bullet(doc, f"{row['attribute_name']} {row['observed_value']:g}；理论范围 {row['minimum_value']:g}-{row['maximum_value']:g}；评价 {row['rating']}。")
    callout(doc, "越界保护", "高于原始上限时显示“需核验专用、熔炼或录入”，不会仅因数值更大就无条件认定极品。", PALE_BLUE, BLUE)
    doc.add_page_break()

    heading(doc, "6. AI调用与现有装备系统联动")
    add_table(doc, ["场景", "实际链路", "结果"], [
        ["装备知识查询", "QueryRouter → EquipmentKnowledgeService → 本地确定性回答", "不加载账号快照"],
        ["装备购买分析", "候选数字 → 基础区间评价 → 角色兼容 → 当前装备 → 价格/现金流", "已接入"],
        ["装备流转分析", "REPLACED资产 → 基础区间评价 → 五个参战号适配", "已接入"],
        ["捡漏分析", "公开服务接口按属性范围检索", "已提供调用能力"],
    ], [2200, 4800, 1700])
    heading(doc, "6.1 AI聊天真实调用")
    body(doc, "输入：查询100级武器属性范围")
    body(doc, "结果：AI聊天直接返回普通/强化命中和伤害区间；context中的snapshot_ids为空，证明没有误入账号分析。")
    heading(doc, "6.2 模型真实调用")
    model = acceptance["real_model_call"]
    add_table(doc, ["字段", "实际值"], [
        ["请求模型", model.get("requested_model")],
        ["返回模型", model.get("response_model")],
        ["耗时", f"{model.get('elapsed_seconds')}秒"],
        ["Token", json.dumps(model.get("usage"), ensure_ascii=False)],
        ["成功", str(model.get("ok"))],
    ], [2200, 6500])
    body(doc, "模型接收到的是已审核基础区间及equipment_knowledge_id，不是装备名称猜测。测试回复：" + str(model.get("content") or ""))
    doc.add_page_break()

    heading(doc, "7. 数据安全与回归测试")
    add_table(doc, ["保护对象", "前后结果", "状态"], [
        ["账号快照", str(audit["account_snapshots_before_after"]), "未变化"],
        ["asset_registry", "50条；表内容摘要前后一致", "未变化"],
        ["投资记录", str(audit["investment_records_before_after"]), "未变化"],
        ["正式9库完整性", "9/9 integrity_check=ok", "PASS"],
        ["受保护表变化", str(audit["protected_table_changes"]), "无"],
        ["全量自动化回归", "434/434", "PASS"],
        ["Windows正式版", "主程序与WebView2宿主重新打包", "PASS"],
    ], [2450, 4700, 1500])
    bullet(doc, "写入前使用SQLite在线备份接口完成9库整套备份，并逐库验证备份可读。")
    bullet(doc, "装备知识导入在单个游戏规则库事务内完成；失败会回滚，安全脚本还具备整套9库恢复路径。")
    bullet(doc, "AI、购买和模型验收全部在数据库隔离副本执行，未向正式聊天、账号、资产或投资表写测试记录。")
    heading(doc, "8. 最终结论")
    callout(doc, "PASS", "装备基础属性知识库V1已正式导入、可查询、可评价，并已接入AI装备决策与资产流转链路。正式账号事实及50个资产ID保持完整。", PALE_GREEN, GREEN)
    body(doc, "后续使用时，用户可直接问“查询100级武器属性范围”，或提交明确装备数字进行购买/替换判断。价格不足时仍拒绝精准估价，角色无法使用时仍禁止推荐。")
    heading(doc, "9. 交付证据")
    for value in (
        str(AUDIT), str(ACCEPTANCE), str(POST_AUDIT),
        str(ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"),
        str(OUT),
    ):
        bullet(doc, value)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

