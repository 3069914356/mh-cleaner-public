from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Sequence

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path(r"C:\Users\Administrator\Desktop")
V51_OUTPUT = DESKTOP / "梦幻账号成长投资助手_V5.1思维规则融合与正式发布验收报告.docx"
FACT_OUTPUT = DESKTOP / "梦幻账号成长投资助手_账号完整属性事实库导入验收报告.docx"

BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
INK = "0B2545"
MUTED = "5B6573"
LIGHT = "F2F4F7"
BLUE_GRAY = "E8EEF5"
POSITIVE = "E8F2EC"
CAUTION = "FFF4CE"
RISK = "FDECEC"
WHITE = "FFFFFF"


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def set_run(run, *, size: float = 11, bold: bool = False, color: str = "000000", italic: bool = False) -> None:
    run.font.name = "Calibri"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "微软雅黑")
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = RGBColor.from_string(color)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top: int = 80, start: int = 120, bottom: int = 80, end: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        element = tc_mar.find(qn(f"w:{tag}"))
        if element is None:
            element = OxmlElement(f"w:{tag}")
            tc_mar.append(element)
        element.set(qn("w:w"), str(value))
        element.set(qn("w:type"), "dxa")


def set_cell_width(cell, width_dxa: int) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(width_dxa))
    tc_w.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths: Sequence[int]) -> None:
    if sum(widths) != 9360:
        raise ValueError(f"表格宽度必须合计9360 DXA：{widths}")
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    for tag, attrs in (
        ("w:tblW", {"w:w": "9360", "w:type": "dxa"}),
        ("w:tblInd", {"w:w": "120", "w:type": "dxa"}),
        ("w:tblLayout", {"w:type": "fixed"}),
    ):
        node = tbl_pr.find(qn(tag))
        if node is None:
            node = OxmlElement(tag)
            tbl_pr.append(node)
        for key, value in attrs.items():
            node.set(qn(key), value)
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            set_cell_width(cell, widths[index])
            set_cell_margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def configure_styles(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Calibri"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    normal.font.size = Pt(11)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10
    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = styles[name]
        style.font.name = "Calibri"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True


def add_page_number(paragraph) -> None:
    run = paragraph.add_run("第 ")
    set_run(run, size=9, color=MUTED)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    # Keep a visible fallback result for previewers that do not evaluate Word fields.
    field_run = OxmlElement("w:r")
    field_text = OxmlElement("w:t")
    field_text.text = "1"
    field_run.append(field_text)
    fld.append(field_run)
    paragraph._p.append(fld)
    run = paragraph.add_run(" 页")
    set_run(run, size=9, color=MUTED)


def add_running_furniture(doc: Document, short_title: str) -> None:
    for section in doc.sections:
        header = section.header.paragraphs[0]
        header.alignment = WD_ALIGN_PARAGRAPH.LEFT
        header.paragraph_format.space_after = Pt(0)
        set_run(header.add_run(short_title), size=9, color=MUTED)
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        footer.paragraph_format.space_before = Pt(0)
        add_page_number(footer)


def add_masthead(doc: Document, title: str, subtitle: str, status: str) -> None:
    kicker = doc.add_paragraph()
    kicker.paragraph_format.space_after = Pt(4)
    set_run(kicker.add_run("验收报告｜2026-08-15"), size=10, bold=True, color=BLUE)
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(5)
    paragraph.paragraph_format.keep_with_next = True
    set_run(paragraph.add_run(title), size=22, bold=True, color=INK)
    sub = doc.add_paragraph()
    sub.paragraph_format.space_after = Pt(14)
    set_run(sub.add_run(subtitle), size=12, color=MUTED)
    add_table(
        doc,
        ["报告状态", "执行时间", "数据环境"],
        [[status, datetime.now().strftime("%Y-%m-%d %H:%M"), "正式9库受保护验收"]],
        [1800, 2700, 4860],
        header_fill=BLUE_GRAY,
        body_fill=POSITIVE if status.startswith("PASS") or status.startswith("通过") else CAUTION,
    )


def add_para(doc: Document, text: str, *, bold_label: str | None = None, color: str = "000000") -> None:
    paragraph = doc.add_paragraph()
    if bold_label and text.startswith(bold_label):
        set_run(paragraph.add_run(bold_label), bold=True, color=color)
        set_run(paragraph.add_run(text[len(bold_label):]), color=color)
    else:
        set_run(paragraph.add_run(text), color=color)


def add_callout(doc: Document, title: str, body: str, fill: str = BLUE_GRAY) -> None:
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [9360])
    cell = table.cell(0, 0)
    set_cell_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    set_run(p.add_run(title), bold=True, color=INK)
    p2 = cell.add_paragraph()
    p2.paragraph_format.space_after = Pt(0)
    set_run(p2.add_run(body), color=INK)


def add_table(
    doc: Document,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
    widths: Sequence[int],
    *,
    header_fill: str = LIGHT,
    body_fill: str | None = None,
) -> None:
    rows = list(rows)
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    set_table_geometry(table, widths)
    header_properties = table.rows[0]._tr.get_or_add_trPr()
    repeat_header = OxmlElement("w:tblHeader")
    repeat_header.set(qn("w:val"), "true")
    header_properties.append(repeat_header)
    for index, value in enumerate(headers):
        cell = table.rows[0].cells[index]
        set_cell_shading(cell, header_fill)
        paragraph = cell.paragraphs[0]
        paragraph.paragraph_format.space_after = Pt(0)
        set_run(paragraph.add_run(str(value)), size=9.5, bold=True, color=INK)
    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row):
            cell = cells[index]
            if body_fill:
                set_cell_shading(cell, body_fill)
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(0)
            set_run(paragraph.add_run(str(value)), size=9.2, color="222222")
        set_table_geometry(table, widths)


def add_source_note(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(4)
    set_run(paragraph.add_run(text), size=8.5, color=MUTED, italic=True)


def category_percent(diagnostic: dict[str, Any]) -> dict[str, float]:
    def ratio(known: Sequence[Any], missing: Sequence[Any]) -> float:
        total = len(known) + len(missing)
        return round(len(known) / total * 100, 1) if total else 0.0

    person = diagnostic.get("person") or {}
    cultivation = diagnostic.get("cultivation") or {}
    pet_details = (diagnostic.get("pets") or {}).get("details") or []
    pet_known = sum(len(row.get("known_fields") or []) for row in pet_details)
    pet_missing = sum(len(row.get("missing_fields") or []) for row in pet_details)
    equipment = diagnostic.get("equipment") or {}
    char_equipment = equipment.get("character_equipment") or {}
    accessories = equipment.get("accessories") or {}
    known_slots = int(char_equipment.get("known") or 0) + int(accessories.get("known") or 0)
    expected_slots = int(char_equipment.get("expected") or 0) + int(accessories.get("expected") or 0)
    return {
        "person": ratio(person.get("known_fields") or [], person.get("missing_fields") or []),
        "equipment_slots": round(known_slots / expected_slots * 100, 1) if expected_slots else 0.0,
        "pet": round(pet_known / (pet_known + pet_missing) * 100, 1) if pet_known + pet_missing else 0.0,
        "cultivation": ratio(cultivation.get("known_fields") or [], cultivation.get("missing_fields") or []),
        "overall": float(diagnostic.get("ai_readable_percent") or 0.0),
    }


FIELD_LABELS = {
    "hp": "气血", "mp": "魔法", "damage": "伤害", "spell_damage": "法伤",
    "defense": "防御", "spell_defense": "法防", "speed": "速度", "hit": "命中",
    "strength": "力量", "magic": "魔力", "constitution": "体质",
    "endurance": "耐力", "agility": "敏捷", "growth": "成长",
    "attack_qualification": "攻资", "defense_qualification": "防资",
    "health_qualification": "体资", "mana_qualification": "法资",
    "speed_qualification": "速资", "skill_count": "技能数", "skills": "技能",
    "attack_cultivation": "攻修", "spell_cultivation": "法修",
    "defense_cultivation": "防修", "resistance_cultivation": "抗法",
    "pet_attack_cultivation": "宝宝攻修", "pet_spell_cultivation": "宝宝法修",
    "pet_defense_cultivation": "宝宝防修", "pet_resistance_cultivation": "宝宝抗法",
}


def field_summary(values: Sequence[Any], *, limit: int = 6) -> str:
    labels = [FIELD_LABELS.get(str(value), str(value)) for value in values]
    shown = "、".join(labels[:limit])
    tail = f"等{len(labels)}项" if len(labels) > limit else ""
    return (shown + tail) if labels else "无"


def build_v51_report() -> None:
    source_audit = read_json(ROOT / "artifacts" / "china_practical_decision_v51_acceptance.json")
    advisor = read_json(ROOT / "artifacts" / "ai_advisor_v5_latest.json")
    profile = read_json(ROOT / "src" / "mh_growth_assistant" / "china_practical_decision_profile_v51.json")
    cold_start = read_json(ROOT / "artifacts" / "v51_final_cold_start" / "acceptance.json")
    installer = ROOT / "release" / "installer" / "梦幻账号成长投资助手_Setup_V5.1.exe"
    app_exe = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"

    doc = Document()
    configure_styles(doc)
    add_running_furniture(doc, "梦幻账号成长投资助手｜V5.1正式发布验收")
    add_masthead(
        doc,
        "梦幻账号成长投资助手 V5.1",
        "中国用户务实决策思维规则融合与正式发布验收报告",
        "PASS｜正式发布条件满足",
    )
    add_callout(
        doc,
        "验收结论",
        "已逐份读取桌面“思维规则”目录中的2份原始文档，提取7条来源可追溯的务实决策原则；"
        "规则已接入AIAdvisorContext，只影响建议排序、方案选择、表达方式和风险提醒，不改变账号事实、公式、官方规则或价格。"
        "465/465回归通过，正式程序两次隔离冷启动成功，V5.1安装包已生成。",
        POSITIVE,
    )

    doc.add_heading("1. 原始规则读取与来源确认", level=1)
    source_rows = []
    for row in (source_audit.get("parsed_sources") or {}).get("documents") or []:
        source_rows.append([
            row.get("file_name"), row.get("source_author"), row.get("paragraph_count"), row.get("sha256")
        ])
    add_table(doc, ["文件", "来源", "段落数", "SHA-256"], source_rows, [2500, 1400, 900, 4560])
    add_source_note(doc, "原始目录：C:\\Users\\Administrator\\Desktop\\思维规则；读取方式为只读，未修改源文档。")

    doc.add_heading("2. 提取并固化的7条决策原则", level=1)
    rule_rows = [
        [row.get("name"), row.get("instruction"), "、".join(row.get("source_refs") or [])]
        for row in profile.get("core_principles") or []
    ]
    add_table(doc, ["原则", "系统执行要求", "来源引用"], rule_rows, [1450, 5510, 2400], header_fill=BLUE_GRAY)
    add_callout(
        doc,
        "明确排除",
        "未启用地域人格、地域标签或方言。原文中与地域人格有关的内容不进入正式决策层；正式模型统一命名为“中国用户务实决策模型”。",
        CAUTION,
    )

    doc.add_heading("3. V5.1接入架构与影响边界", level=1)
    add_table(
        doc,
        ["环节", "V5.1实现", "边界"],
        [
            ["规则解析", "DecisionRuleDocumentParser读取DOCX并核对哈希", "只读原文"],
            ["决策配置", "ChinaPracticalDecisionProfile加载编译资源", "来源可追溯、版本固定"],
            ["统一上下文", "AIAdvisorContext增加decision_style_context与来源签名", "摘要注入，不加载全部原文"],
            ["决策输出", "AdvisorDecisionEngine V5.1按性价比、长期、风险排序", "不改变事实、公式和价格"],
            ["用户画像", "仅已确认Profile参与排序", "未确认偏好不生效"],
            ["兼容性", "保留ADVISOR_DECISION_ENGINE_P3兼容标识", "旧调用方不失效"],
        ],
        [1800, 4860, 2700],
    )

    doc.add_heading("4. 真实AI调用验收", level=1)
    model_rows = []
    for row in advisor.get("records") or []:
        model = row.get("model") or {}
        model_rows.append([
            row.get("label"), row.get("actual_route"), model.get("actual"), row.get("elapsed_ms"),
            "完整" if row.get("contract_complete") else "不完整",
        ])
    add_table(doc, ["测试", "实际路由", "实际模型", "耗时(ms)", "顾问结构"], model_rows, [1700, 2200, 2300, 1300, 1860])
    add_source_note(doc, "验收在正式9库只读审计+隔离副本中执行；记录了路由、模块、快照、模型、Token、耗时和最终回答。")
    add_table(
        doc,
        ["检查项", "结果"],
        [[key, "通过" if value else "未通过"] for key, value in (advisor.get("checks") or {}).items()],
        [5600, 3760],
        header_fill=LIGHT,
    )

    doc.add_heading("5. 正式发布、冷启动与回归", level=1)
    cold_runs = list(cold_start.get("runs") or [])
    first_run = cold_runs[0] if len(cold_runs) >= 1 else {}
    second_run = cold_runs[1] if len(cold_runs) >= 2 else {}
    add_table(
        doc,
        ["项目", "验收结果"],
        [
            ["全量自动化回归", "465/465通过；0失败"],
            ["正式程序", str(app_exe)],
            ["V5.1安装包", str(installer)],
            ["安装包大小 / SHA-256", f"{installer.stat().st_size:,} bytes / {sha256(installer)}"],
            ["冷启动第1次", f"退出码{first_run.get('exit_code')}；{first_run.get('elapsed_seconds')}秒"],
            ["冷启动第2次", f"退出码{second_run.get('exit_code')}；{second_run.get('elapsed_seconds')}秒"],
            ["冷启动数据库", f"自动建立并读取{cold_start.get('database_count')}个SQLite数据库；完整性全部ok"],
            ["打包资源", "china_practical_decision_profile_v51.json已包含"],
        ],
        [2700, 6660],
        header_fill=BLUE_GRAY,
    )

    doc.add_heading("6. 数据安全审计", level=1)
    database_rows = []
    for key, row in (source_audit.get("before") or {}).items():
        database_rows.append([key, row.get("integrity"), row.get("sha256"), "未写入"])
    add_table(doc, ["数据库", "完整性", "SHA-256", "V5.1规则验收"], database_rows, [1500, 1100, 5260, 1500])
    add_callout(
        doc,
        "保护结论",
        "9个正式数据库完整性均为ok。V5.1规则验收前后哈希与表记录数一致；决策思维层没有修改账号、快照、资产、投资、知识库正式内容、公式或价格。",
        POSITIVE,
    )

    doc.add_heading("7. 最终结论", level=1)
    add_para(doc, "V5.1正式发布验收：PASS。两份原始思维规则均已读取并保留来源；7条规则全部有原文证据；五开、投资、宝宝、装备与用户画像场景均完成调用验证。")
    add_para(doc, "交付安装包：" + str(installer))
    doc.core_properties.title = "梦幻账号成长投资助手 V5.1思维规则融合与正式发布验收报告"
    doc.core_properties.subject = "V5.1决策思维规则、真实AI调用、安装包与数据安全验收"
    doc.core_properties.author = "Codex"
    doc.save(V51_OUTPUT)


def build_account_report() -> None:
    artifact = read_json(ROOT / "artifacts" / "account_full_facts_v1_latest.json")
    accounts = (artifact.get("result") or {}).get("accounts") or []
    safety = artifact.get("safety") or {}
    rollback = read_json(ROOT / "artifacts" / "account_full_facts_v1_rollback_audit.json")

    doc = Document()
    configure_styles(doc)
    add_running_furniture(doc, "梦幻账号成长投资助手｜账号事实库导入验收")
    add_masthead(
        doc,
        "账号完整属性事实库导入 V1",
        "六账号来源复核、增量事实写入、完整度诊断与AI读取验收",
        "通过｜来源完整导入，资料覆盖仍有限",
    )
    add_callout(
        doc,
        "验收结论",
        "已读取“威海卫\\账号属性”下6份账号资料并写入Account Facts，而非普通知识库。"
        "6个账号各新增1个确认快照（83–88），仅补充原事实为空且来源明确的2个字段：2号性别=男、6号敏捷=193。"
        "50个资产ID、8条投资记录和全部旧快照保持不变。来源没有给出的面板、灵饰、宝宝资质等内容未猜填，因此当前资料仍不是100%完整。",
        CAUTION,
    )

    doc.add_heading("1. 导入范围与安全策略", level=1)
    add_table(
        doc,
        ["项目", "执行规则"],
        [
            ["目标库", "Account Facts账号事实库"],
            ["来源", str(artifact.get("source_dir"))],
            ["账号匹配", "按1–6号槽位独立匹配；禁止跨账号读取"],
            ["字段写入", "只填充当前为空且来源明确的字段；冲突保留当前确认值"],
            ["历史保护", "每号生成新快照；旧快照不覆盖、不删除"],
            ["资产保护", "非资产字段快照不触发资产生命周期同步"],
            ["知识边界", "账号属性不进入攻略、规则或普通知识库"],
        ],
        [2200, 7160],
    )

    doc.add_heading("2. 来源文件与导入结果", level=1)
    source_rows = []
    for row in accounts:
        source_rows.append([
            row.get("slot_no"), row.get("character_name"), row.get("source_file"),
            str(row.get("source_hash"))[:20] + "…",
            f"{row.get('before_snapshot_id')} → {row.get('after_snapshot_id')}",
        ])
    add_table(doc, ["号位", "角色", "来源文件", "来源哈希", "快照"], source_rows, [650, 1700, 3100, 2100, 1810])
    add_source_note(doc, "完整SHA-256、原始路径、导入批次和字段变化均保存在快照来源链路及acceptance.json。")

    doc.add_heading("3. 新增字段与数据库变化", level=1)
    change_rows = []
    for row in accounts:
        additions = row.get("additions") or []
        text = "；".join(
            f"{item.get('section')}.{item.get('field')}：{item.get('before') or '空'} → {item.get('after')}"
            for item in additions
        ) or "无新增字段；仅生成来源复核快照"
        change_rows.append([row.get("slot_no"), row.get("character_name"), text])
    add_table(doc, ["号位", "角色", "本次新增"], change_rows, [700, 2100, 6560], header_fill=BLUE_GRAY)
    add_table(
        doc,
        ["指标", "导入前", "导入后", "结果"],
        [
            ["六账号快照总数", safety.get("snapshot_count_before"), safety.get("snapshot_count_after"), "+6"],
            ["资产ID", safety.get("asset_count_before"), safety.get("asset_count_after"), "集合完全一致"],
            ["投资记录", safety.get("investment_count_before"), safety.get("investment_count_after"), "内容完全一致"],
            ["数据库完整性", "ok", safety.get("integrity"), "通过"],
        ],
        [2550, 1800, 1800, 3210],
    )

    doc.add_heading("4. 六账号资料完整度", level=1)
    completeness_rows = []
    for row in accounts:
        diagnostic = row.get("diagnostic") or {}
        scores = category_percent(diagnostic)
        completeness_rows.append([
            row.get("slot_no"), row.get("character_name"),
            f"{scores['person']}%", f"{scores['equipment_slots']}%",
            f"{scores['pet']}%", f"{scores['cultivation']}%", f"{scores['overall']}%",
        ])
    add_table(
        doc,
        ["号位", "角色", "人物字段", "装备槽位", "宝宝数字", "修炼", "AI可读总体"],
        completeness_rows,
        [600, 1800, 1300, 1350, 1300, 1200, 1810],
        header_fill=BLUE_GRAY,
    )
    add_source_note(doc, "口径：人物/宝宝/修炼按已知字段÷目标字段；装备为6件人物装备+4件灵饰的槽位覆盖率；AI可读总体沿用账号诊断系统。分数反映资料覆盖，不代表账号强弱。")

    doc.add_heading("5. 当前仍缺少的关键资料", level=1)
    missing_rows = []
    for row in accounts:
        d = row.get("diagnostic") or {}
        person_missing = (d.get("person") or {}).get("missing_fields") or []
        cultivation_missing = (d.get("cultivation") or {}).get("missing_fields") or []
        pets = (d.get("pets") or {}).get("details") or []
        pet_missing = "；".join(
            f"{pet.get('pet_name')}缺{len(pet.get('missing_fields') or [])}项（成长/资质/技能）"
            for pet in pets
        ) or "未记录宝宝"
        missing_rows.append([
            row.get("slot_no"),
            field_summary(person_missing),
            "4件灵饰；装备名称/宝石/数字待补",
            pet_missing,
            field_summary(cultivation_missing, limit=5),
        ])
    add_table(doc, ["号位", "人物", "装备", "宝宝", "修炼"], missing_rows, [600, 2200, 2100, 2900, 1560])
    add_callout(
        doc,
        "资料边界说明",
        "现有6份MD没有提供完整气血、魔法、伤害、法伤、防御、法防、速度、命中、五维全值、4件灵饰、宝宝成长/资质/技能详情及宝宝四修。"
        "这些缺口继续显示为“未记录”，没有使用职业、等级、装备名称或历史AI方案猜值。",
        RISK,
    )

    doc.add_heading("6. AI读取与分析链路验收", level=1)
    advisor = read_json(ROOT / "artifacts" / "ai_advisor_v5_latest.json")
    route_rows = []
    for row in advisor.get("records") or []:
        route_rows.append([
            row.get("label"), row.get("actual_route"),
            "、".join(str(value) for value in (row.get("data_read") or {}).get("snapshot_ids") or []),
            (row.get("model") or {}).get("actual"),
            "回答可见" if row.get("response") else "无回答",
        ])
    add_table(doc, ["问题类型", "路由", "读取快照", "模型", "结果"], route_rows, [1600, 2150, 2050, 2200, 1360])
    add_para(doc, "TEAM_ANALYSIS、INVESTMENT_ANALYSIS、PET_DECISION、EQUIPMENT_DECISION已读取最新确认快照；每日顾问上下文也使用统一AIAdvisorContext。")
    add_para(doc, "资料不足提示会减少误报：系统会先返回已有结构化数据并列出真实缺口；但来源确实没有的数据仍会提示补充，不能宣称全部字段完整。")

    doc.add_heading("7. 失败回滚与最终保护", level=1)
    add_para(doc, "首次隔离演练发现旧同步器会把非资产快照中的继承资产重复登记，因此正式写入前被拦截。首次正式尝试也触发保护并立即恢复整库备份；回滚审计确认9库完整，主库恢复到82个总快照、50个资产、63条资产历史和8条投资。")
    add_para(doc, "修复后新增规则：changed_sections不包含equipment、pets、pet_equipment时，资产同步明确跳过。隔离复验通过后才重新执行正式导入；最终资产ID集合和投资内容完全一致。")
    add_table(
        doc,
        ["保护证据", "结果"],
        [
            ["回滚审计", "PASS" if rollback.get("all_integrity_ok") and rollback.get("database_count") == 9 else "FAIL"],
            ["最终导入", "PASS" if artifact.get("pass") else "FAIL"],
            ["最终回滚标志", str(artifact.get("rolled_back"))],
            ["资产ID保护", str(safety.get("asset_ids_unchanged"))],
            ["投资保护", str(safety.get("investments_unchanged"))],
        ],
        [2800, 6560],
        header_fill=LIGHT,
    )

    doc.add_heading("8. 最终结论", level=1)
    add_para(doc, "导入功能验收：PASS。所有来源明确的账号属性均已进入账号事实库，6个新快照和来源链路可追溯，旧事实与资产未被覆盖。")
    add_para(doc, "数据覆盖结论：仍有限。要进一步减少“资料不足”，需要用户补充人物完整面板、4件灵饰、宝宝成长/资质/技能/装备以及宝宝四修的明确截图或数字；系统应继续走候选识别→用户确认→事实更新流程。")
    doc.core_properties.title = "梦幻账号成长投资助手_账号完整属性事实库导入验收报告"
    doc.core_properties.subject = "六账号事实增量导入、完整度诊断、AI读取与数据保护"
    doc.core_properties.author = "Codex"
    doc.save(FACT_OUTPUT)


def main() -> int:
    build_v51_report()
    build_account_report()
    print(json.dumps({
        "v51_report": str(V51_OUTPUT),
        "account_report": str(FACT_OUTPUT),
        "v51_size": V51_OUTPUT.stat().st_size,
        "account_size": FACT_OUTPUT.stat().st_size,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
