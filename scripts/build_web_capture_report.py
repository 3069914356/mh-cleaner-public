from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image, ImageOps

from build_fact_update_audit_report import (
    AMBER,
    BLUE,
    GRAY,
    GREEN,
    LIGHT,
    NAVY,
    PALE,
    RED,
    add_bullet,
    add_callout,
    add_heading,
    add_para,
    add_table,
    set_run,
)


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_网页智能采集与长截图知识记忆系统开发测试报告.docx"
OFFICIAL_HOME = ROOT / "artifacts" / "clr_fix_20260812" / "official_acceptance" / "01_梦幻西游官网首页_WebView2.png"
LOCAL_FRAME = ROOT / "artifacts" / "web_capture_evidence" / "webview-real-page-frame-1.png"
LONG_SCREENSHOT = ROOT / "artifacts" / "web_capture_evidence" / "region-long-screenshot.png"
LONG_MONTAGE = ROOT / "artifacts" / "web_capture_evidence" / "region-long-screenshot-montage.png"


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = " PAGE "
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.append(fld_char1)
    run._r.append(instr_text)
    run._r.append(fld_char2)


def add_picture(doc: Document, path: Path, caption: str, width: float) -> None:
    if not path.is_file():
        add_callout(doc, "图片证据缺失", str(path), fill="FDECEC", color=RED)
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)
    p.add_run().add_picture(str(path), width=Inches(width))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    set_run(p.add_run(caption), size=8.7, color=GRAY)


def make_long_montage() -> Path:
    image = Image.open(LONG_SCREENSHOT).convert("RGB")
    parts = []
    count = 4
    for index in range(count):
        top = round(image.height * index / count)
        bottom = round(image.height * (index + 1) / count)
        part = image.crop((0, top, image.width, bottom))
        part.thumbnail((410, 1150))
        parts.append(ImageOps.expand(part, border=2, fill="#BAC4D0"))
    height = max(part.height for part in parts)
    width = sum(part.width for part in parts) + 18 * (len(parts) - 1)
    canvas = Image.new("RGB", (width, height), "white")
    x = 0
    for part in parts:
        canvas.paste(part, (x, 0))
        x += part.width + 18
    LONG_MONTAGE.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(LONG_MONTAGE)
    return LONG_MONTAGE


def build() -> Path:
    make_long_montage()
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.72)
    section.left_margin = Inches(0.82)
    section.right_margin = Inches(0.82)
    section.header_distance = Inches(0.30)
    section.footer_distance = Inches(0.32)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.2)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.15
    for level, size in ((1, 16), (2, 13), (3, 11.5)):
        style = doc.styles[f"Heading {level}"]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(BLUE if level < 3 else NAVY)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run(header.add_run("梦幻账号成长投资助手 · 网页智能采集"), size=8.4, color=GRAY)
    footer = section.footer.paragraphs[0]
    set_run(footer.add_run("开发与回归测试报告｜2026-08-12｜第 "), size=8.4, color=GRAY)
    add_page_number(footer)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(5)
    set_run(p.add_run("开发测试报告"), size=12, bold=True, color=BLUE)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(8)
    set_run(p.add_run("网页智能采集、指定区域读取、自动长截图与知识记忆一体化系统"), size=22, bold=True, color=NAVY)
    add_para(doc, "项目：梦幻账号成长投资助手 V1.1 增强", color=GRAY, after=2)
    add_para(doc, "完成日期：2026年8月12日    数据环境：正式数据受保护 / 测试使用隔离库", color=GRAY, after=13)

    add_callout(
        doc,
        "交付结论",
        "统一采集链路已完成：可选择整页、DOM元素或鼠标区域；可读取结构化文字、图片和表格；可执行整页或指定区域自动滚动长截图；采集结果只进入临时预览，提交后仍须人工审核，审核通过才成为AI可检索的长期知识。正式账号事实、投资、资产ID和快照未被网页采集修改。",
        fill="EAF5EF",
        color=GREEN,
    )
    add_table(
        doc,
        ["关键验收项", "状态", "验证结果"],
        [
            ["五种采集方式", "通过", "统一入口、统一capture_id、统一预览。"],
            ["DOM/区域选择", "通过", "高亮、确认、重选、取消；区域映射共同DOM祖先。"],
            ["自动长截图", "通过", "8屏实测，DOM滚动、动态高度、恢复原位置。"],
            ["知识拆分与图片绑定", "通过", "7个技能卡片拆为7条；图片保存并绑定条目。"],
            ["去重/冲突/版本", "通过", "完全重复不新增；冲突待审核；新版本替代旧版本但保留历史。"],
            ["AI长期记忆", "通过", "仅CONFIRMED进入approved_knowledge_context，重启后仍可读取。"],
            ["回归测试", "53/53", "网页采集20项 + 既有核心架构33项，全部通过。"],
        ],
        [2350, 1050, 5960],
    )

    add_heading(doc, "1. 开发范围与边界", 1)
    add_para(doc, "本次没有重建浏览器、网址资源库或知识库，而是在已有WebView2、AI知识管理中心和人工审核链路上增加统一网页采集能力。")
    for text in (
        "新增运行时采集表只服务网页证据与候选知识，不写人物、装备、宝宝、修炼、投资或价格事实。",
        "网页读取与知识记忆严格分离：读取是TEMPORARY；提交是PENDING；人工确认后才是CONFIRMED。",
        "相关子页面只展示给用户选择，不自动导航、不自动读取、不做整站爬取。",
        "图片、长截图、DOM结构、来源URL和capture_id组成可追溯证据链。",
    ):
        add_bullet(doc, text)

    add_heading(doc, "2. 五种采集方式", 1)
    add_table(
        doc,
        ["方式", "操作", "采集结果"],
        [
            ["整页读取", "智能采集 → 整页读取", "标题层级、正文、列表、表格、图片、链接、发布时间、来源。"],
            ["选择元素读取", "鼠标高亮DOM元素后确认", "所选节点及子节点；适合文章、表格、技能列表。"],
            ["框选区域读取", "鼠标拖框后确认", "按坐标寻找共同DOM祖先，尽量取得完整结构。"],
            ["整页长截图", "智能采集 → 整页长截图", "自动滚动、分屏、重叠拼接、恢复原位置。"],
            ["指定区域长截图", "选择DOM/区域后长截图", "识别滚动容器，只采集目标横向区域并保留DOM证据。"],
        ],
        [1800, 2550, 5010],
    )
    add_para(doc, "采集范围可选：仅文字、文字+图片、文字+图片+表格、完整内容；默认完整内容。")

    add_heading(doc, "3. DOM元素与鼠标区域选择", 1)
    add_para(doc, "元素选择通过注入选择覆盖层实现：鼠标移动时读取elementFromPoint并显示边框；点击后锁定节点，显示“确认读取 / 重新选择 / 取消”。最终保存CSS selector、标签、边界矩形和节点结构。")
    add_para(doc, "框选模式记录拖动矩形，获取矩形内元素，计算共同DOM祖先。若页面含内部滚动DIV、SECTION或表格容器，优先选择实际可滚动祖先，而不是假定window是唯一滚动对象。")

    add_heading(doc, "4. 自动滚动与长图拼接", 1)
    add_table(
        doc,
        ["环节", "实现"],
        [
            ["滚动控制", "使用WebView2内JavaScript修改scrollTop/scrollTo，不发送Windows全局鼠标滚轮。"],
            ["重叠", "按可视高度动态计算步长，保留约100px重叠，实测记录每屏真实scrollTop。"],
            ["动态页面", "每次滚动后等待页面稳定并重新读取scrollHeight；高度增长时继续采集。"],
            ["固定元素", "临时隐藏fixed/sticky和明显悬浮层；完成、取消或失败后恢复页面。"],
            ["智能拼接", "先按实际滚动距离裁剪；距离不可靠时再用像素重叠匹配辅助校正。"],
            ["安全上限", "单图最高30000px，超出自动分段；提供暂停、继续、取消和进度状态。"],
        ],
        [1950, 7410],
    )
    add_callout(doc, "实测结果", "选择技能列表区域后自动滚动8屏，滚动位置为206、792、1378、1964、2550、3136、3722、4071；生成1张完整长图，未出现整屏重复。", fill="EEF4FB", color=NAVY)

    add_heading(doc, "5. 图片、DOM和双证据", 1)
    add_para(doc, "网页图片按原始URL下载并保存image_id、SHA-256、本地路径、说明、上下文和来源URL；候选知识提交时再把图片与knowledge_candidate_id绑定，避免图片与技能说明失联。")
    add_para(doc, "同一个capture_id可先保存DOM读取，再追加长截图证据。AI识别优先使用DOM数据；只有DOM不足时才启用OCR/视觉兜底，长图主要用于补充与交叉核对。")
    add_table(
        doc,
        ["证据类型", "保存内容", "用途"],
        [
            ["DOM", "标题、段落、列表、表格、重复卡片、selector", "高精度结构化知识"],
            ["网页图片", "URL、本地文件、Hash、说明、条目绑定", "技能图标/装备图等原图证据"],
            ["长截图", "分屏数、滚动位置、拼接策略、尺寸、文件", "视觉核对和DOM缺失兜底"],
        ],
        [1700, 4240, 3420],
    )

    add_heading(doc, "6. 批量知识拆分", 1)
    add_para(doc, "采集器识别重复DOM结构。技能列表不再作为一整篇长文本保存，而是把每个卡片拆成独立条目：技能名称、说明、字段、图标、来源、capture_id和Hash分别保存。隔离实测7个卡片自动拆成7条；单选一个卡片时只生成1条。")

    add_heading(doc, "7. 分类、标签、去重、冲突和版本", 1)
    add_table(
        doc,
        ["能力", "处理规则"],
        [
            ["自动分类", "从网页事实推断GAME_RULE、GUIDE、VERSION_UPDATE、SKILL、PET、EQUIPMENT、CHARACTER、MARKET_REFERENCE等；不补造网页没有的事实。"],
            ["自动标签", "使用标题、正文、来源等级和已知类型生成；S级来源标记OFFICIAL/S。"],
            ["完全重复", "比较内容Hash、标题和核心正文；命中后复用原候选，不重复创建。"],
            ["事实冲突", "相同主题的关键数字不同时生成PENDING_CONFLICT，禁止自动覆盖。"],
            ["内容更新", "新候选保存supersedes关系；审核新版本后旧知识改为OBSOLETE，历史仍保留。"],
        ],
        [1900, 7460],
    )

    add_heading(doc, "8. 采集模板与相关子页", 1)
    add_para(doc, "用户可将确认过的selector、字段映射、图片规则和文本范围保存为模板。下次点击“按模板采集”时，只显示与当前URL hostname完全相同的模板，禁止跨域套用。")
    add_para(doc, "预览会显示“发现N个相关子页面”。只有用户打开“相关子页”、选中某一链接并确认后，当前内置WebView2才导航；发现链接本身不会触发读取或后台爬取。")

    add_heading(doc, "9. 审核与AI长期记忆", 1)
    add_callout(
        doc,
        "安全链路",
        "WebView2当前页/区域 → TEMPORARY采集预览 → 用户提交知识审核 → PENDING/PENDING_CONFLICT → 人工确认 → CONFIRMED → approved_knowledge_context → AI按来源和可信等级检索。",
        fill="EEF4FB",
        color=NAVY,
    )
    add_para(doc, "CONFIRMED候选会立即进入现有AI知识上下文；关闭并重新打开Repository后仍可读取。候选和已拒绝内容不会被AI当成正式依据。账号事实库没有接收任何网页采集写入。")

    add_heading(doc, "10. 界面与异步性能", 1)
    for text in (
        "浏览器顶部保留原网页、AI阅读、复制网址、刷新、返回、前进，并新增统一“智能采集▼”。",
        "采集预览侧栏提供：提交知识审核、保存图片、复制图片、AI识别、保存模板、按模板采集、相关子页和重新采集。",
        "DOM处理、图片下载、拼接、OCR兜底和候选提交均在后台执行；WebView2负责页面选择和逐屏渲染，主程序不会同步等待长任务。",
    ):
        add_bullet(doc, text)

    add_heading(doc, "11. 实机与图像证据", 1)
    add_para(doc, "浏览器基础能力已在同日正式WebView2中打开梦幻西游官网进行验收；网页采集功能使用本地HTTP真实页面做确定性测试，以保证卡片数量、内部链接、动态滚动距离和长图结果可重复核对。")
    add_picture(doc, OFFICIAL_HOME, "图1  同日WebView2实机：梦幻西游官网真实HTML/CSS/图片在助手内部显示", 6.55)
    add_picture(doc, LOCAL_FRAME, "图2  真实WebView2采集帧：技能名称、说明、表格与图像在页面中渲染", 6.55)

    add_heading(doc, "12. 区域长截图验收证据", 1)
    add_picture(doc, LONG_MONTAGE, "图3  技能列表区域自动滚动8屏后的完整长图，按4段并排便于文档验收（原始长图另行保存）", 6.60)

    add_heading(doc, "13. 完整测试结果", 1)
    add_table(
        doc,
        ["测试组", "数量", "结果", "主要覆盖"],
        [
            ["网页采集服务与WebView2", "20", "20通过", "五模式、元素/区域、8屏长图、模板、子页、图片、去重、冲突、版本、记忆。"],
            ["实时更新/V1核心/AI顾问/V1.1", "33", "33通过", "现有快照、血缘、资产ID、公式、投资、AI真实性、角色兼容和资产流转。"],
            ["编译检查", "6文件", "通过", "运行时数据库、采集服务、脚本、宿主、控制器、网址界面。"],
        ],
        [2150, 900, 1350, 4960],
    )
    add_para(doc, "测试总计：53项自动化回归全部通过；另外执行8屏实机长截图证据生成与目视检查。")

    add_heading(doc, "14. 正式数据保护复核", 1)
    add_table(
        doc,
        ["项目", "结果"],
        [
            ["正式9库完整性", "9/9 PRAGMA integrity_check = ok。"],
            ["主账号库", "冷启动触发SQLite文件级检查点/重写，文件Hash由6d4f0a…变为e0824c…；业务记录级复核为82快照、50资产、8投资，数量及最新事实未变化。"],
            ["asset_id", "当前50个：43个CURRENT_USE、7个REPLACED；本次没有增删或改写。"],
            ["网页采集运行时表", "已安全迁移；sessions/artifacts/images/items/templates当前均为0，不含测试数据。"],
            ["测试隔离", "所有采集、审核、图片和长截图测试写入TemporaryDirectory或artifacts，不写正式账号事实。"],
        ],
        [2480, 6880],
    )
    add_callout(
        doc,
        "最终验收判断",
        "“能选区域 → 能读取 → 能长截图 → 能识别/拆分 → 能提交审核 → 人工确认后能记住 → AI能从本地CONFIRMED知识调用”链路已通过。正式账号事实保持不变。",
        fill="EAF5EF",
        color=GREEN,
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    print(build())
