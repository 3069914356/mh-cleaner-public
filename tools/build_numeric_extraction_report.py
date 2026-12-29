from __future__ import annotations

import json
import sys
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from build_v082_ai_chat_report import (  # noqa: E402
    BLUE,
    DARK_BLUE,
    GREEN,
    INK,
    LIGHT_BLUE,
    LIGHT_GRAY,
    MUTED,
    add_body,
    add_callout,
    add_heading,
    add_page_number,
    add_table,
    set_cell_shading,
    set_run_font,
    set_table_geometry,
)


PREVIEW = ROOT / "data" / "import_previews" / "20260810-numeric-readonly-final" / "numeric_extraction_preview.json"
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_账号资料数字化读取升级测试报告_20260810.docx"


def _prevent_table_row_splits(doc: Document) -> None:
    """Keep each report row intact so a continuation page never loses its identifiers."""
    for table in doc.tables:
        for row in table.rows:
            tr_pr = row._tr.get_or_add_trPr()
            if tr_pr.find(qn("w:cantSplit")) is None:
                tr_pr.append(OxmlElement("w:cantSplit"))


def _value(value) -> str:
    return "未记录" if value in (None, "") else str(value)


def _account_label(account: dict) -> str:
    return f"{account['slot_no']}号 {account['character_name']}"


def _cultivation(account: dict) -> str:
    values = account.get("cultivation") or {}
    parts = []
    for field, label in (
        ("attack_cultivation", "攻修"), ("spell_cultivation", "法修"),
        ("defense_cultivation", "防修"), ("resistance_cultivation", "抗法"),
        ("pet_attack_cultivation", "宝宝攻修"), ("pet_spell_cultivation", "宝宝法修"),
        ("pet_defense_cultivation", "宝宝防修"), ("pet_resistance_cultivation", "宝宝抗法"),
    ):
        if values.get(field) not in (None, ""):
            parts.append(f"{label}{values[field]}")
    return "、".join(parts) or "未记录"


def _account_overview_rows(report: dict) -> list[tuple[str, ...]]:
    rows = []
    for account in report["accounts"]:
        character = account.get("character") or {}
        skill = character.get("skill_levels_json") or "未记录"
        counts = account["numeric_counts"]
        rows.append(
            (
                str(account["slot_no"]),
                f"{account['character_name']}\n{account['sect']}｜{account['account_type']}",
                f"等级{_value(character.get('level'))}\n技能等级{skill}\n修炼：{_cultivation(account)}",
                f"{len(account['equipment'])}件\n{counts['equipment']}个数字",
                f"宝宝{len(account['pets'])}只 / 数字{counts['pets']}项\n"
                f"宠装数字{counts['pet_equipment']}项",
            )
        )
    return rows


def build() -> Path:
    report = json.loads(PREVIEW.read_text(encoding="utf-8"))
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
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25
    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 18, 10),
        ("Heading 2", 13, BLUE, 14, 7),
        ("Heading 3", 12, DARK_BLUE, 10, 5),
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
    header.text = "梦幻账号成长投资助手｜账号资料数字化读取升级"
    for run in header.runs:
        set_run_font(run, size=9, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run_font(footer.add_run("第 "), size=9, color=MUTED)
    add_page_number(footer)
    set_run_font(footer.add_run(" 页"), size=9, color=MUTED)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(0)
    title.paragraph_format.space_after = Pt(4)
    set_run_font(title.add_run("账号资料数字化读取升级测试报告"), size=23, color="000000", bold=True)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_run_font(
        subtitle.add_run("真实资料只读重提取｜结构化数字存储｜账号页面展示｜AI数字优先"),
        size=13,
        color=MUTED,
    )

    metadata = doc.add_table(rows=6, cols=2)
    metadata.style = "Table Grid"
    metadata_rows = (
        ("项目", "梦幻账号成长投资助手"),
        ("完成日期", "2026年8月10日"),
        ("真实资料范围", "威海卫目录 + DeepSeek目录中的历史价格/历史方案，共9个来源文件"),
        ("运行模式", "READ_ONLY_PREVIEW（只读预览）"),
        ("正式数据保护", "正式目录5个数据库文件哈希前后完全一致，变更0个"),
        ("回归结果", "135项自动化测试全部通过；真实资料断言14/14通过"),
    )
    for row, values in zip(metadata.rows, metadata_rows):
        row.cells[0].text, row.cells[1].text = values
        set_cell_shading(row.cells[0], LIGHT_BLUE)
    set_table_geometry(metadata, [1800, 7560])
    for row in metadata.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(0)
                for run in paragraph.runs:
                    set_run_font(run, size=9.5, color=INK, bold=cell is row.cells[0])

    add_callout(
        doc,
        "最终结论",
        "解析、存储、展示和AI读取链路已完成升级。真实资料识别6个账号、装备结构化数字108项、"
        "宝宝数字13项、修炼数字9项、唯一价格样本163条。原始资料没有人物面板气血/伤害等数字，"
        "也没有逐件宠物装备数字，因此这些字段保持“未记录”，系统没有猜测。",
        fill="E8F5EE",
    )

    add_heading(doc, "一、完成内容", 1)
    add_table(
        doc,
        ("模块", "本次升级", "状态"),
        (
            ("结构化存储", "账号库新增技能等级、装备数字、宝石/符石、宝宝资质/属性/技能数、宠装数字字段；价格库新增物品等级", "完成"),
            ("解析器", "按人物、装备、宝宝、宠装、修炼、价格区块提取显式数字；保留原摘要与来源", "完成"),
            ("账号展示", "人物法防/技能等级、装备数字、宝宝资质/属性/技能数、宠装数字直接显示；缺失统一为未记录", "完成"),
            ("AI规则", "结构化数字优先；当前值和目标值都存在时才计算差值；禁止按名称、等级或套装猜数字", "完成"),
            ("历史保护", "迁移仅新增可空字段；旧快照不覆盖；真实资料本轮只进入隔离预览库", "完成"),
        ),
        [1800, 6460, 1100],
    )

    add_heading(doc, "二、真实资料提取总览", 1)
    add_table(
        doc,
        ("指标", "结果", "说明"),
        (
            ("来源文件", str(len(report["source_files"])), "威海卫5个文件；DeepSeek目录4个文件"),
            ("识别账号", "6", "1、2、3、4、6号参战；5号辅助账号保留"),
            ("人物显式数字", str(report["numeric_totals"]["character"]), "6个等级；原文没有人物面板气血、魔法、伤害、防御、速度等数字"),
            ("装备显式数字", str(report["numeric_totals"]["equipment"]), "等级、命中、伤害、防御、气血、魔法、灵力、速度、五维、宝石、符石"),
            ("宝宝显式数字", str(report["numeric_totals"]["pets"]), "等级、攻击/法伤、技能数量；原文未提供成长和五项资质"),
            ("宠装显式数字", str(report["numeric_totals"]["pet_equipment"]), "原文只有套装/件数描述，没有逐件属性，保持未记录"),
            ("修炼显式数字", str(report["numeric_totals"]["cultivation"]), "攻修、法修、双抗等当前值"),
            ("价格样本", str(report["price_preview"]["unique_count"]), "164条原始记录去重为163条；全部生成游戏币与人民币辅助换算"),
        ),
        [2200, 1400, 5760],
    )

    add_heading(doc, "三、六账号数字化结果", 1)
    add_table(
        doc,
        ("号位", "账号", "人物与修炼", "装备", "宝宝与宠装"),
        _account_overview_rows(report),
        [600, 1700, 2700, 1300, 3060],
    )
    add_body(doc, "说明：人物数字只统计当前人物面板字段，不把装备、灵饰或计划数字误算为人物属性。技能等级单独保存为结构化数据。")

    add_heading(doc, "四、装备数字明细", 1)
    equipment_rows: list[tuple[str, ...]] = []
    for account in report["accounts"]:
        for item in account["equipment"]:
            equipment_rows.append(
                (
                    f"{account['slot_no']}号",
                    str(item.get("slot") or "未分部位"),
                    _value(item.get("item_level")),
                    item.get("numeric_display") or "数字属性未记录",
                    item.get("primary_stats") or "未记录",
                )
            )
    add_table(
        doc,
        ("账号", "部位", "等级", "结构化数字", "原始属性摘要"),
        equipment_rows,
        [750, 1300, 700, 4010, 2600],
    )
    add_callout(
        doc,
        "误识别修复",
        "人物属性解析现在只读取人物/基础属性区块。执念灵饰中的“伤害17”不会再被写成人物伤害；"
        "破血狂攻也不会被误判为符石组合。",
        fill="FFF4E5",
    )

    add_heading(doc, "五、宝宝与宠物装备数字明细", 1)
    pet_rows: list[tuple[str, ...]] = []
    for account in report["accounts"]:
        for pet in account["pets"]:
            pet_rows.append(
                (
                    f"{account['slot_no']}号",
                    str(pet.get("pet_name") or "未命名"),
                    _value(pet.get("pet_level")),
                    pet.get("numeric_display") or "数字属性未记录",
                    pet.get("skill_names") or pet.get("skills_summary") or "未记录",
                )
            )
    add_table(
        doc,
        ("账号", "宝宝", "等级", "结构化数字", "技能"),
        pet_rows,
        [750, 1500, 700, 3000, 3410],
    )
    add_body(
        doc,
        "宠物装备结果：0项逐件数字。原文中的“连击套3件”“吸血套3件”“仓库85宠装3件”属于摘要证据，"
        "没有等级、伤害、防御、气血、速度的逐件明确值，因此没有自动拆成虚构宠装。",
    )

    add_heading(doc, "六、价格资料数字化", 1)
    price = report["price_preview"]
    add_table(
        doc,
        ("字段", "结果"),
        (
            ("原始/唯一记录", f"{price['raw_count']} / {price['unique_count']}"),
            ("含独立物品等级", f"{price['with_item_level']}条"),
            ("含人民币辅助换算", f"{price['with_cny_equivalent']}条"),
            ("价格区间记录", f"{price['price_range_count']}条（同时保留下限和上限）"),
            ("默认预览汇率", "100万游戏币=7元人民币；游戏币仍是第一价格单位"),
            ("正式写入", "否；本次只读预览，不把历史价格当实时行情"),
        ),
        [2600, 6760],
    )

    add_heading(doc, "七、数据不足与显示规则", 1)
    add_table(
        doc,
        ("资料类型", "当前真实资料情况", "系统处理"),
        (
            ("人物面板", "只有等级、门派、加点和部分修炼/技能；没有气血、魔法、伤害、法伤、防御、法防、速度、五维面板值", "全部显示未记录；不从装备反推"),
            ("装备", "大部分有等级与短格式属性；部分备用装备缺等级或只写状态", "有数字则拆字段；无数字保留摘要并显示未记录"),
            ("宝宝", "有等级、少量攻击/法伤和技能；没有成长、五项资质的当前号数据", "只保存显式数字；不按宝宝名称推资质"),
            ("宠装", "只有套装名、件数和仓库描述，没有逐件数字", "不创建虚构宠装明细"),
            ("价格", "包含单价、区间、预算与估值", "保存来源类别；区间保留上下限；不标记实时行情"),
        ),
        [1700, 4420, 3240],
    )

    add_heading(doc, "八、AI数字优先规则", 1)
    add_body(doc, "账号、装备、宝宝和宠装分析先读取最新确认快照中的结构化数字字段，原始摘要只作补充。")
    add_body(doc, "比较当前装备与目标装备时，只有两边同一字段都有数字才计算提升差值。例如当前速度40、目标速度55可计算+15；任一侧缺失则写“未记录”。")
    add_body(doc, "禁止根据装备名称、等级、套装、宝宝名称或DeepSeek历史方案猜测属性。历史AI方案仍为reference_only，不覆盖当前账号事实。")
    add_body(doc, "所有账号数字继续要求引用snapshot_id；本轮没有运行正式AI分析，也没有调用真实模型。")

    add_heading(doc, "九、测试结果", 1)
    add_table(
        doc,
        ("测试", "结果", "关键验证"),
        (
            ("结构化解析专项", "4/4通过", "人物、装备、宝宝、宠装、价格等级/区间/换算、存储往返、AI规则"),
            ("真实资料断言", "14/14通过", "六账号、关键装备、宝宝、修炼、辅助号、缺失保护、163条价格"),
            ("完整回归", "135/135通过", "导入、快照、全景档案、市场、AI、任务、实时更新与UI既有功能"),
            ("正式数据哈希", "5/5未变化", "只读预览前后ChangedFiles=0"),
        ),
        [2000, 1600, 5760],
    )

    add_heading(doc, "十、正式数据保护与后续使用", 1)
    add_callout(
        doc,
        "本轮没有正式写入",
        "新增解析结果位于 data/import_previews/20260810-numeric-readonly-final。正式账号数据库、历史快照、"
        "价格库和个人资料库均未修改。代码已具备兼容升级能力，但正式数据只有在用户以后明确确认导入时才会生成新快照。",
        fill=LIGHT_GRAY,
    )
    add_body(doc, "要让正式账号页面出现这些数字，需要后续在导入预览中人工确认冲突并明确授权生成新快照；不能直接覆盖现有快照。")
    add_body(doc, "要补齐人物面板、宝宝资质/成长和逐件宠装数字，需要提供包含这些明确字段的原始文档。当前资料不足时系统会继续显示未记录。")

    add_heading(doc, "十一、主要代码变更", 1)
    add_table(
        doc,
        ("文件", "作用"),
        (
            ("database.py / repository.py", "账号库V7新增数字字段并保持快照追加式保存"),
            ("analysis_database.py / analysis_repository.py", "价格库V8新增物品等级并保留游戏币/CNY、时间和来源"),
            ("batch_import.py", "区块化数字提取、装备/宝宝/宠装映射、宝石符石、价格区间与换算"),
            ("panorama.py / app.py", "账号页面和全景文本同时显示摘要与结构化数字，缺失统一显示未记录"),
            ("advisor_chat.py / ai_analysis.py", "AI数字优先、双方有值才算差值、禁止猜测"),
            ("tools/run_numeric_preview.py", "真实资料只读预览与JSON证据输出"),
            ("tests/test_numeric_extraction.py", "数字解析、存储、展示和AI规则专项测试"),
        ),
        [3500, 5860],
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    _prevent_table_row_splits(doc)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
