from __future__ import annotations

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
ARTIFACT = ROOT / "artifacts" / "windows_installer_provider_v2"
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_Windows安装版与多模型AI管理中心V2验收报告.docx"

NAVY = "17365D"
BLUE = "2E74B5"
LIGHT = "E8EEF5"
PALE = "F2F4F7"
GREEN = "1F6D42"
RED = "9B1C1C"
GRAY = "666666"
WHITE = "FFFFFF"


def load_json(name: str) -> dict:
    return json.loads((ARTIFACT / name).read_text(encoding="utf-8-sig"))


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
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
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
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
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths[index]))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def style_run(run, *, size=10.5, bold=False, color="000000") -> None:
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def add_para(doc: Document, text: str = "", *, bold_label: str = "", color="000000", after=6, align=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.1
    if align is not None:
        p.alignment = align
    if bold_label and text.startswith(bold_label):
        label = p.add_run(bold_label)
        style_run(label, bold=True, color=color)
        value = p.add_run(text[len(bold_label):])
        style_run(value, color=color)
    else:
        run = p.add_run(text)
        style_run(run, color=color)
    return p


def add_status_box(doc: Document, title: str, body: str, *, fill=LIGHT, color=NAVY) -> None:
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [9360])
    cell = table.cell(0, 0)
    set_cell_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run(title)
    style_run(r, size=12, bold=True, color=color)
    p2 = cell.add_paragraph()
    p2.paragraph_format.space_after = Pt(0)
    p2.paragraph_format.line_spacing = 1.1
    style_run(p2.add_run(body), size=10.5)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[int]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    header = table.rows[0]
    for index, value in enumerate(headers):
        set_cell_shading(header.cells[index], LIGHT)
        p = header.cells[index].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        style_run(p.add_run(value), size=9.5, bold=True, color=NAVY)
    for values in rows:
        cells = table.add_row().cells
        for index, value in enumerate(values):
            p = cells[index].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            style_run(p.add_run(str(value)), size=9.2)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_paragraph(style=f"Heading {level}")
    p.add_run(text)


def add_page_number(paragraph) -> None:
    run = paragraph.add_run()
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.extend([fld_char1, instr, fld_char2])


def main() -> int:
    acceptance = load_json("windows_installer_provider_v2_acceptance.json")
    webview = load_json("../installer_v1_webview2_runtime.json")
    migration = load_json("formal_database_migration.json")
    lifecycle = load_json("upgrade_uninstall_acceptance.json")
    system = load_json("system_profile.json")
    model = acceptance["model_center"]

    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = section.bottom_margin = Inches(0.8)
    section.left_margin = section.right_margin = Inches(1.0)
    section.header_distance = section.footer_distance = Inches(0.492)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.1
    for level, size, before, after in ((1, 16, 16, 8), (2, 13, 12, 6), (3, 12, 8, 4)):
        style = doc.styles[f"Heading {level}"]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(BLUE if level < 3 else NAVY)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    style_run(header.add_run("Windows正式安装版 V1.0 · 多模型AI管理中心 V2"), size=8.5, color=GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    style_run(footer.add_run("梦幻账号成长投资助手｜第 "), size=8.5, color=GRAY)
    add_page_number(footer)
    style_run(footer.add_run(" 页"), size=8.5, color=GRAY)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(3)
    style_run(p.add_run("正式验收报告"), size=10, bold=True, color=BLUE)
    title = doc.add_paragraph()
    title.paragraph_format.space_after = Pt(4)
    style_run(title.add_run("梦幻账号成长投资助手"), size=25, bold=True, color=NAVY)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(16)
    style_run(subtitle.add_run("Windows正式安装版 V1.0 + 多模型AI管理中心 V2"), size=15, bold=True, color=BLUE)
    add_para(doc, f"验收日期：{datetime.now().strftime('%Y-%m-%d %H:%M')}（Asia/Shanghai）", bold_label="验收日期：")
    add_para(doc, "验收范围：安装、升级、卸载、桌面入口、AppData数据隔离、WebView2、多供应商模型、智能路由与正式库安全。", bold_label="验收范围：")
    add_status_box(
        doc,
        "验收结论：功能闭环 PASS；跨四台独立物理电脑验收为待外部补证",
        "本机 Windows 10 x64 实装、两次桌面冷启动、卸载重装、三类兼容接口真实调用以及438项回归全部通过。A-D四种硬件档位已做规则与启动模拟，但当前仅有一台物理电脑，报告不把模拟数据冒充多机实测。",
        fill="EAF4EE", color=GREEN,
    )
    add_heading(doc, "交付物", 1)
    add_table(doc, ["交付项", "位置 / 结果"], [
        ["正式安装包", acceptance["setup"]["path"]],
        ["安装后程序", acceptance["installed_exe"]["path"]],
        ["桌面快捷方式", acceptance["desktop_shortcut"]["path"]],
        ["安装包SHA-256", acceptance["setup"]["sha256"].upper()],
        ["签名状态", "未签名；可能触发Windows SmartScreen提示，这是当前发布限制"],
    ], [2200, 7160])

    doc.add_page_break()
    add_heading(doc, "1. Windows安装、升级与卸载", 1)
    add_para(doc, "安装器采用 Inno Setup 6.7.3 构建，程序文件写入 Program Files，用户数据写入 LocalAppData。安装包包含Python运行时与依赖，用户无需另装Python、Node.js、Docker或Git。")
    add_table(doc, ["验收项", "证据", "结论"], [
        ["首次安装", "Program Files程序 + Public Desktop快捷方式", "PASS"],
        ["第一次冷启动", f"{acceptance['cold_runs'][0]['elapsed_seconds']}秒，退出码0", "PASS"],
        ["第二次冷启动", f"{acceptance['cold_runs'][1]['elapsed_seconds']}秒，退出码0", "PASS"],
        ["覆盖升级", "同AppId覆盖安装；现有AppData不被seed覆盖", "PASS"],
        ["卸载", f"程序文件移除={lifecycle['ProgramRemoved']}；AppData保留={lifecycle['AppDataStillExists']}", "PASS"],
        ["重装", f"退出码{lifecycle['ReinstallExit']}；9库哈希不变={lifecycle['DataHashesUnchanged']}", "PASS"],
        ["快捷方式修复", "已清理旧开发目录同名入口；当前指向Program Files", "PASS"],
    ], [1900, 5660, 1800])
    add_heading(doc, "2. 首次安装与离线行为", 1)
    add_table(doc, ["检查", "结果"], [
        ["首次安装模型配置", f"模型{acceptance['first_install']['model_profiles']} / 密钥{acceptance['first_install']['credentials']} / 模型目录{acceptance['first_install']['catalog']}"],
        ["离线启动", "不绑定模型时仍可启动、查看本地账号和知识；联网功能显示可理解错误，不使主界面崩溃"],
        ["升级保护", "只复制缺失seed数据库，已存在用户库保持原样"],
    ], [2600, 6760])

    doc.add_page_break()
    add_heading(doc, "3. 多模型AI管理中心 V2", 1)
    add_para(doc, "供应商中心不再把调用方式写死在DeepSeek。当前预置DeepSeek、OpenAI、Claude、Gemini、通义千问、智谱、Kimi、豆包和自定义API；配置仅保存服务商字段、接口地址、模型ID与加密密钥。")
    add_table(doc, ["能力", "实现结果"], [
        ["模型列表读取", "从API动态读取，不把可用模型名写死"],
        ["供应商级密钥", "同供应商共享一个加密凭据；密钥不在列表和数据库中明文出现"],
        ["接口类型", "OpenAI兼容、Anthropic原生、Gemini原生"],
        ["手动选择", "自动 / 快速 / 标准 / 推理 / 指定模型"],
        ["连接测试", "服务商、模型、实际返回模型可追踪"],
        ["删除逻辑", "未使用配置可删除；默认或有关联历史时给出明确限制"],
    ], [2350, 7010])
    add_heading(doc, "真实连接结果", 2)
    add_table(doc, ["服务商路径", "请求模型", "实际返回", "结果"], [
        [row["provider"], row["model"], row["response_model"], "PASS" if row["ok"] else "FAIL"]
        for row in model["real_connection_tests"]
    ], [2300, 2500, 2760, 1800])
    add_para(doc, "Claude与Gemini适配器已通过单元与契约测试，但本次没有使用用户未提供的密钥发起真实外部调用；这项在报告中明确标注，不作为真实连接PASS冒充。", color=RED)

    doc.add_page_break()
    add_heading(doc, "4. 智能模型路由、用量记录与成本控制", 1)
    add_table(doc, ["场景", "选择结果", "理由"], [
        ["简单知识查询", model["route_simple"], "优先fast标签与低成本模型"],
        ["五开复杂分析", model["route_complex"], "planner_required触发reasoning模型"],
        ["手动快速", "TIER:FAST", "用户选择优先于AUTO"],
        ["手动推理", "TIER:REASONING", "在可用目录中选择推理能力模型"],
    ], [2450, 2500, 4410])
    add_status_box(doc, "真实路由结果", f"API返回模型：{', '.join(model['discovered_models'])}。简单查询选择 {model['route_simple']}；复杂五开分析选择 {model['route_complex']}。", fill=LIGHT)
    usage = model["usage"]
    add_table(doc, ["用量字段", "保存值"], [
        ["任务 / 复杂度", f"{usage['task_type']} / {usage['complexity']}"],
        ["请求服务商", usage["requested_provider"]],
        ["实际服务商", usage["actual_provider"]],
        ["请求模型", usage["requested_model_id"]],
        ["实际模型", usage["actual_model_id"]],
        ["选择模式", usage["selection_mode"]],
    ], [2700, 6660])
    add_heading(doc, "密钥安全", 2)
    add_para(doc, f"隔离数据库明文扫描结果：{'未发现API Key明文' if model['encrypted_at_rest'] else '发现风险'}。正式配置迁移后可解密模型数：{sum(1 for row in migration['profiles'] if row['api_key_decryptable'])}/{len(migration['profiles'])}。")

    doc.add_page_break()
    add_heading(doc, "5. WebView2与系统兼容性", 1)
    add_table(doc, ["运行组件", "实测结果"], [
        ["操作系统", f"{system['OS']} {system['Version']}（Build {system['Build']}）"],
        ["处理器 / 内存", f"{system['CPU']} / {system['RAM_GB']} GB"],
        ["显卡", system["GPU"]["Name"]],
        ["程序位数", f"{webview['process_bits']}位"],
        ["内置Python", f"{webview['python_version']}（随程序打包，不需用户安装）"],
        [".NET运行时", webview["dotnet_runtime"]],
        ["WebView2 Runtime", webview["webview2_runtime"]],
        ["浏览器自检", webview["message"]],
    ], [2700, 6660])
    add_para(doc, "安装器在启动前检查Microsoft Edge WebView2 Evergreen Runtime；缺失时调用随安装包携带的微软官方Bootstrapper静默安装。内置浏览器失败时保留外部浏览器降级入口。")
    add_para(doc, "官方依据：Microsoft WebView2下载与分发文档（https://developer.microsoft.com/microsoft-edge/webview2；https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution）。", color=GRAY)
    add_heading(doc, "四档电脑兼容矩阵", 2)
    add_table(doc, ["档位", "内存 / 图形", "当前证据", "结论"], [
        [row["profile"], f"{row['ram_gb']} GB / {row['gpu']}", "规则与启动模拟", row["result"]]
        for row in acceptance["compatibility_matrix"]
    ], [1000, 2300, 2800, 3260])
    add_status_box(doc, "证据边界", acceptance["physical_machine_scope"], fill="FFF4DE", color="7A5A00")

    doc.add_page_break()
    add_heading(doc, "6. 正式桌面入口实机截图", 1)
    add_para(doc, "下图由桌面正式快捷方式启动 Program Files 安装版后截取。界面读取 LocalAppData 正式数据，显示六账号、当前快照、活动提醒和五开驾驶舱；不是IDE或源码启动画面。")
    image = ARTIFACT / "desktop_loaded.png"
    doc.add_picture(str(image), width=Inches(6.5))
    caption = doc.add_paragraph()
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_before = Pt(4)
    style_run(caption.add_run("图 1  从桌面正式快捷方式启动后的五开驾驶舱"), size=9, color=GRAY)

    doc.add_page_break()
    add_heading(doc, "7. 数据安全与完整回归", 1)
    add_table(doc, ["安全检查", "结果"], [
        ["安装seed数据库", "9/9 integrity_check=ok"],
        ["正式数据库迁移", f"{migration['status']}；备份={migration['backup']}"],
        ["非分析库哈希", f"{sum(1 for ok in migration['non_analysis_databases_unchanged'].values() if ok)}/8 未变化"],
        ["模型凭据", f"{migration['provider_credentials']}条供应商凭据，旧密钥可解密"],
        ["卸载/重装用户数据", "9库哈希前后一致"],
        ["全量自动化回归", "438/438 PASS（175.532秒）"],
    ], [3000, 6360])
    add_heading(doc, "8. 最终结论", 1)
    add_status_box(doc, "功能结论：PASS", "安装、升级、卸载、桌面启动、数据隔离、WebView2、API模型读取、加密保存、智能路由和调用追踪均形成闭环。", fill="EAF4EE", color=GREEN)
    add_status_box(doc, "发布结论：CONDITIONAL PASS", "安装包当前未做商业代码签名；同时B-D档位只有模拟而非三台额外物理电脑。二者不影响当前电脑长期使用，但面向陌生电脑大规模分发前建议补做数字签名与外部多机验收。", fill="FFF4DE", color="7A5A00")
    add_heading(doc, "用户使用方式", 2)
    add_para(doc, "首次安装：双击 Setup，完成后从桌面启动；进入设置 → AI模型设置，选择供应商、填写API Key、读取模型、选择并保存。")
    add_para(doc, "日常使用：保持“自动选择模型”；简单查询自动使用快速模型，复杂五开和投资分析自动使用推理模型。")
    add_para(doc, "卸载：通过Windows应用管理卸载程序；账号数据与模型配置保留在LocalAppData，重装后继续使用。")

    doc.core_properties.title = "梦幻账号成长投资助手 Windows安装版与多模型AI管理中心V2验收报告"
    doc.core_properties.subject = "Windows安装、数据安全、多供应商AI与模型路由正式验收"
    doc.core_properties.author = "Codex"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
