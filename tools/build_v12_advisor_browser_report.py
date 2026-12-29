from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.shared import Pt

from build_workbuddy_migration_preview_report import (
    DARK_BLUE,
    GOLD,
    GREEN,
    LIGHT,
    MUTED,
    add_body,
    add_callout,
    add_heading,
    add_table,
    set_run_font,
    setup_styles,
)


PROJECT = Path(r"E:\开发者\梦幻西游\梦幻西游资料清洗器")
OUTPUT = Path.home() / "Desktop" / "梦幻账号成长投资助手_V1.2账号展示与投资顾问中心_开发测试报告_2026-08-12.docx"
BACKUP = PROJECT / "data" / "backups" / "production" / "20260812-140133-507310"


def replace_running_header(doc: Document) -> None:
    header = doc.sections[0].header.paragraphs[0]
    for run in list(header.runs):
        header._p.remove(run._r)
    set_run_font(
        header.add_run("梦幻账号成长投资助手  ·  V1.2开发测试报告"),
        size=9,
        color=MUTED,
    )


def add_bullet(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.paragraph_format.line_spacing = 1.10
    set_run_font(paragraph.add_run(text), size=10.5)


def build() -> Path:
    doc = Document()
    setup_styles(doc)
    replace_running_header(doc)

    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(14)
    title.paragraph_format.space_after = Pt(3)
    set_run_font(
        title.add_run("V1.2 账号展示与投资顾问中心"),
        size=24,
        bold=True,
        color=DARK_BLUE,
    )
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    set_run_font(
        subtitle.add_run("账号顾问卡片、提升方案进度与双模式内置浏览器"),
        size=12.5,
        color=MUTED,
    )
    add_table(
        doc,
        ("项目", "结果"),
        (
            ("报告日期", "2026年8月12日"),
            ("正式版本", "V1.2.0"),
            ("开发范围", "账号投资顾问页面、数据缺失诊断、五开综合分析、提升方案与采购进度、原网页/AI阅读双模式"),
            ("运行环境", "Windows本地正式数据环境 production"),
            ("最终结论", "开发完成；231项完整回归全部通过；9库完整；50个asset_id保持不变"),
        ),
        [1900, 7460],
    )
    add_callout(
        doc,
        "验收结论：通过",
        "账号页面已由文本堆叠升级为顾问卡片；首页可直接看到五开阶段、具体数据缺失和当前提升方案。提升方案与采购进度独立保存，不复用每日任务系统，也不修改账号事实。内置浏览器可以显示真实网页布局并保留安全的AI阅读候选流程。",
        fill=GREEN,
    )

    add_heading(doc, "一、V1.2账号投资顾问页面", 1)
    add_body(
        doc,
        "账号页面保持已有单页全景结构和唯一主滚动区域，但把最难阅读的人物、装备与宝宝资料改成结构化卡片。所有数字来自最新确认状态；没有记录的字段明确显示“未记录”，不根据名称、等级或门派猜测。",
    )
    add_table(
        doc,
        ("区域", "新展示内容", "顾问边界"),
        (
            ("人物档案卡", "等级、门派、角色造型、完整度、已知字段、缺失字段", "只反映确认资料覆盖，不代表账号价值或战斗力"),
            ("核心数字卡", "气血、魔法、伤害、法伤、防御、法防、速度、五维", "缺失数字不推测"),
            ("技能修炼卡", "门派技能、攻修、法修、防修、抗法修", "AI评价只基于现有数字"),
            ("装备卡", "名称、等级、部位、基础数字、宝石、符石、开孔、特技、套装、当前状态", "数字足够才允许进入差值和投资比较"),
            ("宝宝卡", "等级、类型、成长、资质、技能、宠装、用途", "不根据宝宝名称猜成长、资质或技能"),
        ),
        [1800, 4890, 2670],
    )
    add_body(
        doc,
        "正式威海卫数据检查中，当前选中账号页面成功生成3张人物顾问卡、6张装备卡和1张宝宝卡；页面创建与后台读取保持异步，不需要等待全部资料读取后才能切换导航。",
    )

    add_heading(doc, "二、首页数据完整度与五开投资顾问", 1)
    add_table(
        doc,
        ("模块", "显示内容", "实际规则"),
        (
            ("数据完整度诊断", "六账号逐号显示AI可读取比例和具体缺失字段", "辅助/摆摊号仍显示资料状态，但不计入战斗短板"),
            ("五开投资顾问", "当前阶段、最大短板、提升优先级、预计收益", "预计收益没有已确认差值和价格证据时不量化"),
            ("当前提升方案", "方案目标、完成进度、待补缺口、游戏币预算、投资建议", "这是长期顾问方案，不是每日任务提醒"),
        ),
        [2200, 4300, 2860],
    )
    add_callout(
        doc,
        "真实账号兼容修复",
        "旧数据中5号曼歌引情ε可能仍保留“参战账号”文字，但定位明确为辅助/摆摊/不参战。V1.2沿用现有兼容识别规则，最终战斗分析账号固定为1、2、3、4、6号；5号不再成为战斗短板。正式数据未被改写。",
        fill=GOLD,
        title_color="7A5A00",
    )
    add_body(
        doc,
        "真实威海卫结果：当前五开阶段被识别为“资料补全与基线确认期”；最大数据短板落在2号龙V傲云0003的未记录人物数字，而不是5号辅助账号。系统明确写出缺少气血、魔法、伤害等字段，不把缺失资料当作已证实的战斗缺陷。",
    )

    add_heading(doc, "三、提升方案与采购进度", 1)
    add_body(
        doc,
        "提升方案是独立的顾问执行记录，解决“知道要提升什么，但缺少预算和采购缺口视图”的问题。它与已取消前台展示的养成任务完全分开，不会产生今日任务、进行中任务、已完成任务或历史任务提醒。",
    )
    add_table(
        doc,
        ("能力", "实现内容", "安全规则"),
        (
            ("方案建立", "目标、类型、关联账号、预算、预计改善、顾问理由", "没有确定收益时允许写定性改善"),
            ("采购清单", "物品、目标规格、需要数量、已购买数量、剩余数量、单位", "采购清单不是装备事实"),
            ("进度计算", "按已购买/需要数量计算百分比，全部补齐后自动完成方案", "方案事件追加保存，不删除历史"),
            ("聊天反馈", "识别“已经买了3个红符石”等表达并匹配进行中的采购项", "只更新方案进度，明确提示未修改账号事实"),
            ("状态管理", "草稿、进行中、已完成、暂停、取消", "取消代替删除，保留来源和变化记录"),
        ),
        [1700, 4650, 3010],
    )
    add_body(
        doc,
        "测试示例：建立“龙V符石完善方案”，采购目标为5个红符石；输入“已经买了3个红符石”后进度变为60%，再输入“又买了2个红符石”后采购项与方案均变为已完成。前后账号snapshot_id、装备和宝宝数据完全一致。",
    )

    add_heading(doc, "四、双模式内置浏览器", 1)
    add_body(
        doc,
        "网址中心新增真正的原网页浏览能力，同时保留原有安全的AI阅读模式。原网页由独立Edge WebView2窗口显示真实HTML布局、图片、表格和链接；主程序继续提供地址栏、返回、前进、刷新、复制网址、原网页和AI阅读控制。",
    )
    add_table(
        doc,
        ("模式", "用户能力", "数据边界"),
        (
            ("原网页", "查看真实布局、图片、表格，点击站内链接和子页面", "远程网页不暴露Python API或数据库对象；禁用下载"),
            ("AI阅读", "提取正文、生成摘要、形成待审核知识候选", "不直接进入正式知识库，不修改账号事实"),
            ("来源血缘", "保存原始URL、当前子页面URL、父页面URL", "审核前保持PENDING"),
        ),
        [1800, 4420, 3140],
    )
    add_body(
        doc,
        "真实WebView2自动测试已加载本地HTML页面，确认图片、表格和链接均存在，随后点击子页面链接并验证父页面URL正确保留。非HTTP/HTTPS地址（file、javascript和自定义写库协议）被拒绝。",
    )
    add_body(
        doc,
        "实现依据：pywebview使用Windows原生网页引擎并支持URL加载、脚本执行与窗口事件；WebView2本身遵循单线程单元UI线程模型。程序让WebView2在独立进程中运行，主程序只通过受控的本地状态文件交换导航状态和AI阅读请求。",
    )

    add_heading(doc, "五、正式数据安全与数据库变化", 1)
    add_table(
        doc,
        ("检查", "结果"),
        (
            ("升级前备份", f"9个正式数据库完整备份到：{BACKUP}"),
            ("备份可读性", "9库PRAGMA integrity_check全部为ok"),
            ("正式库完整性", "升级后9库PRAGMA integrity_check全部为ok"),
            ("旧表记录数量", "备份与升级后所有共同业务表记录数一致，无数量差异"),
            ("新增表", "仅分析库新增improvement_schemes、improvement_procurement_items、improvement_scheme_events"),
            ("资产ID", "asset_current_states共50个asset_id，升级前后集合完全一致"),
            ("资产ID校验摘要", "SHA-256：726cc4838bdff641fae30b60d7eabf9caf6534e6f06263e47e02cc5d43109668"),
            ("账号事实", "未新增或覆盖正式快照；未修改人物、装备、宝宝、修炼、资源"),
        ),
        [2400, 6960],
    )
    add_callout(
        doc,
        "底层架构保持",
        "V1.0/V1.1的资产生命周期、asset_id、账号事实、知识库、数据血缘、历史快照和AI路由均未重构。V1.2只新增独立顾问方案记录与显示层。",
        fill=LIGHT,
    )

    add_heading(doc, "六、测试汇总", 1)
    add_table(
        doc,
        ("测试层级", "数量/结果", "覆盖"),
        (
            ("V1.2针对性测试", "6项全部通过", "卡片数字、缺失字段、辅助号排除、方案创建、采购进度、事实保护"),
            ("网页双模式测试", "3项全部通过", "来源血缘、URL安全、真实WebView2布局/图片/表格/链接"),
            ("最终完整回归", "231项全部通过，0失败", "资料清洗、导入、账号、市场、AI、资产、规则、公式、网页和V1.2"),
            ("测试沙盒窗口", "1280×900创建成功", "V1.2控件初始化与导航结构"),
            ("正式窗口", "1280×900创建成功", "正式数据加载、顾问面板与账号卡片"),
            ("正式启动检查", "通过", "Python、依赖、程序文件、正式数据库"),
            ("真实账号深度检查", "通过", "参战1/2/3/4/6号，5号辅助排除；账号卡片实际生成"),
        ),
        [2200, 2400, 4760],
    )
    add_body(
        doc,
        "Windows自动截图接口在本机返回“不支持此接口（0x80004002）”，因此没有用截图结果作为验收证据。为避免采用不安全的替代控制方式，界面验收改用真实窗口创建、Tk控件结构读取、正式数据后台加载和真实WebView2交互测试；这些测试均通过。",
    )

    add_heading(doc, "七、日常使用方式", 1)
    add_bullet(doc, "查看账号：进入“账号”，选择1至6号；人物、装备和宝宝卡片会自动读取最新确认状态。")
    add_bullet(doc, "看数据缺口：打开首页，在“数据完整度诊断”中按账号查看缺少的具体数字。")
    add_bullet(doc, "建立提升方案：首页点击“新建方案”，填写目标、游戏币预算和采购清单；这不会产生每日任务提醒。")
    add_bullet(doc, "更新采购：在AI聊天输入“已经买了3个红符石”等句子；匹配到唯一采购项后会更新进度并给出明确回执。")
    add_bullet(doc, "看真实网页：进入“网址”，点击“原网页”；可浏览链接和子页面。需要提取知识时再点“AI阅读”。")
    add_bullet(doc, "知识入库：AI阅读只生成待审核候选，仍需人工确认后才能进入正式知识库。")

    add_heading(doc, "八、主要修改文件", 1)
    add_table(
        doc,
        ("文件", "用途"),
        (
            ("app.py", "账号卡片、首页顾问与诊断、提升方案界面、聊天采购反馈"),
            ("improvement_schemes.py", "提升方案服务、进度计算、自然语言采购反馈、五开诊断"),
            ("analysis_database.py / analysis_repository.py", "独立方案表、采购项、追加事件和存取接口"),
            ("web_browser_ui.py / webview2_host.py", "双模式浏览器、独立WebView2进程和安全导航"),
            ("web_learning.py / runtime_database.py", "原始URL、子页面URL、父页面URL血缘"),
            ("tests/test_v12_advisor_center.py", "V1.2顾问中心测试"),
            ("tests/test_webview2_browser.py", "真实WebView2与网页安全测试"),
            ("README.md / pyproject.toml", "V1.2说明、版本和依赖"),
        ),
        [3200, 6160],
    )

    add_callout(
        doc,
        "最终状态",
        "V1.2已落地正式环境。软件可以继续通过桌面“梦幻账号成长投资助手”快捷方式进入production正式数据；不需要重新导入账号资料。",
        fill=GREEN,
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    build()

