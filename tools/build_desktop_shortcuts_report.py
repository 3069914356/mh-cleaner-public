from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from build_ai_home_ui_report import (  # noqa: E402
    BLUE,
    DARK_BLUE,
    MUTED,
    add_heading,
    add_label_paragraph,
    add_page_field,
)
from build_v084_report import add_callout, add_matrix  # noqa: E402


OUTPUT = (
    Path.home()
    / "Desktop"
    / "梦幻账号成长投资助手_桌面快捷方式部署测试报告_2026-08-11.docx"
)


def _configure_document(doc: Document) -> None:
    # Preset: standard_business_brief. Header pattern: memo_masthead.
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
    header.text = "梦幻账号成长投资助手｜桌面快捷方式部署测试报告"
    for run in header.runs:
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor.from_string(MUTED)
        run._element.get_or_add_rPr().get_or_add_rFonts().set(
            qn("w:eastAsia"), "Microsoft YaHei"
        )
    add_page_field(section.footer.paragraphs[0])


def build() -> Path:
    doc = Document()
    _configure_document(doc)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(8)
    title.paragraph_format.space_after = Pt(4)
    run = title.add_run("桌面快捷方式部署测试报告")
    run.bold = True
    run.font.size = Pt(23)
    run.font.color.rgb = RGBColor(0, 0, 0)
    run._element.get_or_add_rPr().get_or_add_rFonts().set(
        qn("w:eastAsia"), "Microsoft YaHei"
    )
    subtitle = doc.add_paragraph("Windows正式入口｜启动检查｜ChatGPT官方网页")
    subtitle.paragraph_format.space_after = Pt(14)
    subtitle.runs[0].font.size = Pt(13)
    subtitle.runs[0].font.color.rgb = RGBColor.from_string(MUTED)

    add_matrix(
        doc,
        ("项目", "结果"),
        (
            ("完成日期", "2026年8月11日"),
            ("梦幻助手快捷方式", r"桌面\梦幻账号成长投资助手.lnk"),
            ("ChatGPT快捷方式", r"桌面\ChatGPT.lnk"),
            ("梦幻助手环境", "显式 production；窗口显示绿色“正式数据”"),
            ("自动化回归", "148项全部通过，耗时31.619秒"),
            ("数据库检查", "5个正式数据库 integrity_check 全部为 ok"),
        ),
        [2450, 6910],
    )
    add_callout(
        doc,
        "验收结论：两个快捷方式均已部署到当前Windows用户桌面。梦幻助手通过真实快捷方式成功启动正式数据环境，默认显示AI助手首页；ChatGPT通过默认浏览器成功打开官方网页。",
    )

    add_heading(doc, "一、部署结果", 1)
    add_matrix(
        doc,
        ("快捷方式", "目标与参数", "实际结果"),
        (
            (
                "梦幻账号成长投资助手",
                "cmd.exe调用项目 start_account_manager.cmd；工作目录由部署脚本按自身位置解析",
                "启动成功",
            ),
            (
                "ChatGPT",
                "explorer.exe https://chatgpt.com/；交给Windows默认浏览器处理",
                "打开成功",
            ),
        ),
        [2150, 5450, 1760],
    )
    add_label_paragraph(doc, "路径策略", "部署脚本使用PSScriptRoot识别项目当前位置，并通过WScript.Shell SpecialFolders读取当前用户桌面，不包含固定的用户目录。项目移动后重新运行部署脚本即可更新目标。")
    add_label_paragraph(doc, "图标", "项目原来没有可用ICO，因此自动生成蓝色“梦”图标和绿色“AI”网页图标，统一保存到项目assets/icons目录。")
    add_label_paragraph(doc, "隐私", "ChatGPT快捷方式只保存官方网址，不保存账号、密码、Cookie或API Key，也不修改浏览器设置。")

    add_heading(doc, "二、梦幻助手启动链", 1)
    add_matrix(
        doc,
        ("步骤", "动作", "失败时行为"),
        (
            ("1", "快捷方式调用项目正式CMD入口", "入口缺失时Windows提示目标不可用"),
            ("2", "检查项目.venv Python、程序入口和图形启动器", "控制台保留具体路径和原因"),
            ("3", "导入tkinter、Office/PDF/Excel和OpenAI兼容依赖", "列出缺失依赖，不直接闪退"),
            ("4", "以只读方式检查5个正式数据库能够打开", "列出损坏、缺失或空文件"),
            ("5", "自动解析基础Python的pythonw.exe并启动GUI", "启动异常写入logs并弹出错误位置"),
            ("6", "强制向应用传入environment=production", "test环境请求被启动检查直接拒绝"),
        ),
        [750, 4930, 3680],
    )

    add_heading(doc, "三、真实启动验证", 1)
    add_matrix(
        doc,
        ("验证项", "观察证据", "结果"),
        (
            ("桌面文件", "两个.lnk均存在，目标、参数、工作目录和图标可重新读取", "通过"),
            ("梦幻助手进程", "真实基础pythonw.exe进程启动并持续响应", "通过"),
            ("正式环境", "命令链固定production；窗口标题为“梦幻账号成长投资助手 · 正式数据”", "通过"),
            ("默认首页", "窗口首屏选中AI助手，显示今日结论、养成任务和六账号入口", "通过"),
            ("窗口规格", "应用主界面1280×900，正常响应", "通过"),
            ("ChatGPT网页", "Chrome窗口标题显示ChatGPT官方页面，使用系统默认浏览器", "通过"),
        ),
        [2000, 6140, 1220],
    )

    doc.add_page_break()
    add_heading(doc, "四、开发中发现并修复的问题", 1)
    add_matrix(
        doc,
        ("问题", "原因", "修复"),
        (
            ("PowerShell中文脚本解析失败", "Windows PowerShell 5.1将无BOM UTF-8误读为系统编码", "部署脚本固定UTF-8 BOM并完成二次验证"),
            ("旧正式库首次启动失败", "V8索引早于新增字段迁移执行", "先补加兼容字段，再执行完整DDL；增加V7→V8回归测试"),
            ("项目pythonw无界面", "虚拟环境pythonw启动器在中文路径下停在基础解释器加载前", "由虚拟环境自动发现基础pythonw，使用GUI包装器启动并记录异常"),
            (".lnk直接指向CMD未拉起", "Windows快捷方式对脚本目标处理不稳定", "改为cmd.exe /d /c调用项目正式入口"),
        ),
        [2400, 3480, 3480],
    )

    add_heading(doc, "五、数据库与回归测试", 1)
    add_label_paragraph(doc, "业务数据", "快捷方式部署脚本和启动前检查均不执行账号、价格、投资或AI分析写入。真实启动前后，账号、快照、装备、宝宝、价格、投资、攻略和导入等核心业务表记录数量未因快捷方式测试改变。")
    add_label_paragraph(doc, "兼容迁移", "首次真实启动触发项目既有的V0.8.4加法式数据库兼容迁移，并把旧模型配置转换到新模型配置表；这是版本升级兼容，不是快捷方式新增业务数据。历史账号数据和加密Key内容得到保留。")
    add_label_paragraph(doc, "完整性", "5个正式数据库分别包含48、35、7、3、16个表，PRAGMA integrity_check均返回ok。")
    add_label_paragraph(doc, "自动化", "新增6项桌面部署专项测试和1项旧库迁移顺序测试；全套148项unittest全部通过。")
    add_heading(doc, "六、日常使用", 1)
    add_label_paragraph(doc, "启动梦幻助手", "双击桌面的“梦幻账号成长投资助手”。启动窗口完成检查后会自动关闭，随后显示正式数据界面；检查失败时窗口保留原因。")
    add_label_paragraph(doc, "打开ChatGPT", "双击桌面的“ChatGPT”，系统使用当前默认浏览器打开ChatGPT官方网页。登录仍由用户在浏览器中自行完成。")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
