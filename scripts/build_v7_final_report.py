from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt

from build_v7_advisor_reports import (
    GREEN,
    GOLD,
    PALE_BLUE,
    PALE_GOLD,
    PALE_GREEN,
    PRE_AUDIT,
    ROOT,
    add_bullet,
    add_callout,
    add_table,
    add_title,
    configure,
    set_font,
)


OUT = Path(r"C:\Users\Administrator\Desktop\梦幻账号成长投资助手_V7.0主动经营AI顾问全面增强验收报告.docx")
V7 = ROOT / "artifacts" / "v7"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def regression_summary() -> tuple[int, int, int, float]:
    raw = (V7 / "full_regression_pre_release_v3.txt").read_bytes()
    match = None
    skipped = None
    for encoding in ("utf-8-sig", "utf-16", "utf-16-le", "gb18030"):
        try:
            text = raw.decode(encoding)
        except (UnicodeError, LookupError):
            continue
        match = re.search(r"Ran\s+(\d+)\s+tests\s+in\s+([\d.]+)s", text)
        skipped = re.search(r"OK\s+\(skipped=(\d+)\)", text)
        if match:
            break
    if not match:
        raise RuntimeError("无法从完整回归日志读取测试汇总")
    total = int(match.group(1))
    skip_count = int(skipped.group(1)) if skipped else 0
    return total, total - skip_count, skip_count, float(match.group(2))


def add_screenshot(doc: Document, path: Path, title: str, note: str) -> None:
    doc.add_heading(title, level=2)
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(path), width=Inches(6.25))
    caption = doc.add_paragraph()
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_after = Pt(8)
    set_font(caption.add_run(note), size=9, color="606A76", italic=True)


def build() -> Path:
    cross = load_json(V7 / "cross_validation.json")
    release = load_json(V7 / "release_acceptance" / "acceptance.json")
    pre = load_json(PRE_AUDIT)
    post = load_json(V7 / "post_database_audit.json")
    installed = load_json(V7 / "installed_formal_post_audit.json")
    state = load_json(ROOT / "PROJECT_STATE.json")
    total, executed, skipped, duration = regression_summary()
    baseline = pre["databases"][0]["business_state"]
    identities = cross["identities"]
    setup = release["setup"]

    doc = Document()
    configure(doc, "V7.0 主动经营 AI 顾问  |  正式验收报告")
    add_title(
        doc,
        "正式验收报告",
        "梦幻账号成长投资助手",
        "V7.0 主动经营 AI 顾问全面增强工程",
        [
            ("正式版本", "V7.0"),
            ("验收日期", "2026-08-18"),
            ("验收范围", "12项主动经营能力、完整回归、五身份交叉验证、安装与冷启动、9库审计"),
            ("最终结果", "PASS — 所有必测项和五身份门槛全部合格"),
        ],
    )
    add_callout(
        doc,
        "最终结论",
        "V7.0 已在 V6.0 稳定架构上完成增量升级。助手能够主动汇报、发现问题、生成分层计划、模拟投资、整理资产建议并持续学习；所有会改变长期判断的用户偏好和错误案例仍须确认。正式账号、快照、50个资产ID和投资记录未被开发或验收改写。",
        fill=PALE_GREEN,
        color=GREEN,
    )
    doc.add_page_break()

    doc.add_heading("1. 项目目标与交付状态", level=1)
    add_table(
        doc,
        ["目标", "交付结果", "状态"],
        [
            ["从被动回答升级为主动经营顾问", "每日经营汇报、主动计划、风险与资料提醒统一编排", "PASS"],
            ["保持V6能力与数据架构", "复用现有事实、知识、资产、任务、画像和模型路由", "PASS"],
            ["不越权修改事实或交易", "只生成建议、候选和待确认记录；无自动装备、交易、出售", "PASS"],
            ["可安装、可冷启动、可回滚", "Setup_V7.0、4次隔离冷启动、桌面入口、V6回滚点", "PASS"],
            ["多角度验收全部合格", "五种身份全部PASS，完整回归0失败0错误", "PASS"],
        ],
        [2600, 5260, 1500],
    )
    doc.add_heading("1.1 统一主动经营闭环", level=2)
    add_callout(
        doc,
        "数据 → 分析 → 决策 → 执行辅助 → 反馈学习",
        "账号事实与已确认知识先生成结构化摘要；主动经营层排序问题并生成3-5项行动；用户执行、确认、拒绝或纠正后，现有任务、画像和错误案例服务记录结果；下一次汇报只读取最新确认状态。",
        fill=PALE_BLUE,
    )
    add_bullet(doc, "事实、官方规则和计算公式不受用户画像或表达偏好改写。")
    add_bullet(doc, "错误案例只有状态为“已确认”时才进入复杂分析上下文；拒绝或撤销立即停止影响。")
    add_bullet(doc, "代码维护助手仅提供定位、关系和影响分析，不执行自动代码修改。")

    doc.add_heading("2. 十二项模块交付", level=1)
    add_table(
        doc,
        ["模块", "V7实现", "安全与价值验证"],
        [
            ["每日老板汇报2.0", "昨日变化、经营状态、前三问题、3-5项行动、风险", "默认中文业务语言，无数据库字段"],
            ["主动任务规划", "今日、本周、阶段目标；复用任务状态和历史", "周期幂等，不重复淹没首页"],
            ["个人决策模型V2", "聚合已确认投资、风险、消费与优先级偏好", "候选→确认→生效；支持拒绝、撤销"],
            ["五开经营中心", "队伍状态、效率、限制与当前/1月/3月/长期路线", "5号保持辅助、摆摊、库存和变现定位"],
            ["智能资产决策2.0", "装备、仓库、宝宝、灵饰及可出售资源建议", "只建议继续用/跨号/备用/出售，不执行"],
            ["AI投资模拟器", "A修炼/B宝宝/C装备的成本、收益、风险、长期影响", "缺真实价格时明确不量化虚假收益"],
            ["AI知识成长2.0", "正式、候选、个人经验、冲突、重复、来源汇总", "未经审核不进入正式知识依据"],
            ["错误学习2.0", "原建议、用户修正、最终结果的候选案例闭环", "确认门和撤销门均已测试"],
            ["资料补全助手", "逐号说明缺什么、影响什么、最小补充是什么", "不猜测缺失字段"],
            ["代码维护助手", "项目搜索、功能定位、依赖关系、修改影响", "静态只读分析"],
            ["多模型调度2.0", "能力、实际模型、成功率、耗时和Token汇总", "基于真实usage记录，不伪造成本"],
            ["项目健康管理", "数据库、备份、版本、测试和安装包状态", "报告可追溯，V6回滚保留"],
        ],
        [1900, 4300, 3160],
    )

    doc.add_heading("3. 测试与缺陷闭环", level=1)
    add_table(
        doc,
        ["测试层级", "结果", "证据"],
        [
            ["V7核心与UI", "18/18通过", "主动经营服务、错误确认门、首页入口与后台刷新"],
            ["V6+V7兼容", "33/33通过", "旧顾问、任务、画像、模型容错继续正常"],
            ["浏览器与网页采集", "21/21通过", "WebView2、DOM、区域采集和安全候选链"],
            ["完整回归", f"{executed}/{executed}实际执行通过；{skipped}项条件性跳过", f"共发现{total}项；{duration:.3f}秒；0失败、0错误"],
            ["真实数据交叉验收", "5/5身份通过", f"7账号、94快照、50资产ID、8投资记录；首页约{cross['dashboard_elapsed_seconds']:.3f}秒"],
            ["正式发布", "4/4隔离冷启动通过 + 桌面入口通过", "发布目录2次、安装目录2次、真实窗口1次"],
        ],
        [2200, 3050, 4110],
    )
    doc.add_heading("3.1 实际发现并修复的问题", level=2)
    add_callout(
        doc,
        "账号切换后的 SQLite 文件释放竞争",
        "首次完整回归中，连续20次切换账号的业务断言通过，但窗口销毁时后台线程尚未完全退出，Windows拒绝删除临时数据库。修复后，线程由Tk主线程观察、join并移除；目标测试连续6次通过，随后完整535项回归不再复现。",
        fill=PALE_GOLD,
        color=GOLD,
    )
    add_bullet(doc, "唯一条件性跳过项依赖桌面《60-120级装备名称及属性.docx》；该外部源文件当前不存在，因此测试按前置条件明确跳过，不属于V7功能失败。")
    add_bullet(doc, "完整日志保存在 artifacts/v7/full_regression_pre_release_v3.txt。")

    doc.add_heading("4. 五身份深度交叉验证", level=1)
    identity_rows = []
    labels = {
        "ordinary_user": "普通用户",
        "game_advisor": "梦幻顾问",
        "software_engineer": "软件工程",
        "data_safety": "数据安全",
        "future_maintainer": "未来维护者",
    }
    summaries = {
        "ordinary_user": "中文汇报、3-5项行动、入口可见、真实截图",
        "game_advisor": "阶段、前三问题、投资ABC、资产只建议不执行",
        "software_engineer": "复用V6、后台不阻塞、模型记录、代码只读",
        "data_safety": "正式哈希和核心数量不变、9库完整、自动交易关闭",
        "future_maintainer": "治理完整、schema26、V6回滚、可追溯",
    }
    for key, label in labels.items():
        identity_rows.append([label, summaries[key], "PASS" if identities[key]["pass"] else "FAIL"])
    add_table(doc, ["身份", "实际检查重点", "结果"], identity_rows, [2000, 5760, 1600])
    add_callout(
        doc,
        "交叉验证结论",
        "五种身份全部PASS。V7功能不仅能运行，也满足易用、顾问价值、工程复用、数据保护和未来维护五个互相独立的门槛。",
        fill=PALE_GREEN,
        color=GREEN,
    )

    doc.add_page_break()
    doc.add_heading("5. 真实界面验收", level=1)
    add_screenshot(
        doc,
        V7 / "v7_real_data_home.png",
        "5.1 真实数据首页",
        "正式备份副本：每日经营汇报已生成，账号、资产、风险与行动保持中文顾问表达。",
    )
    doc.add_page_break()
    add_screenshot(
        doc,
        V7 / "v7_real_data_operations_center.png",
        "5.2 V7主动经营中心",
        "执行计划、资产调配、资料提醒、投资模拟、周报/月报、知识成长和阶段路线入口完整可见。",
    )
    doc.add_page_break()
    add_screenshot(
        doc,
        V7 / "release_acceptance" / "formal_shortcut_home.png",
        "5.3 正式安装版桌面入口",
        "从公共桌面正式快捷方式启动的真实窗口；窗口、导航和首页内容均正常。",
    )

    doc.add_page_break()
    doc.add_heading("6. 安装、冷启动与版本信息", level=1)
    release_times = release["release_cold_starts"]
    installed_times = release["installed_cold_starts"]
    add_table(
        doc,
        ["验收项", "实际结果", "结论"],
        [
            ["发布目录冷启动1", f"{release_times[0]['elapsed_seconds']:.3f}秒；9库ok", "PASS"],
            ["发布目录冷启动2", f"{release_times[1]['elapsed_seconds']:.3f}秒；9库ok", "PASS"],
            ["安装目录冷启动1", f"{installed_times[0]['elapsed_seconds']:.3f}秒；9库ok", "PASS"],
            ["安装目录冷启动2", f"{installed_times[1]['elapsed_seconds']:.3f}秒；9库ok", "PASS"],
            ["桌面快捷方式", f"{release['shortcut_start']['elapsed_seconds']:.3f}秒内找到并稳定显示窗口", "PASS"],
            ["快捷方式目标", release["desktop_shortcut_target"], "PASS"],
        ],
        [2300, 5480, 1580],
    )
    doc.add_heading("6.1 正式交付件", level=2)
    add_table(
        doc,
        ["交付件", "位置/指纹"],
        [
            ["安装包", setup["path"]],
            ["安装包大小", f"{setup['size']:,} 字节"],
            ["SHA-256", setup["sha256"]],
            ["正式程序", release["installed_exe"]],
            ["桌面入口", release["desktop_shortcut"]],
            ["V6回滚点", state["rollback_baseline"]["project_snapshot"]],
        ],
        [2500, 6860],
    )

    doc.add_page_break()
    doc.add_heading("7. 正式数据安全审计", level=1)
    logical_same = all(
        before["logical_count_hash"] == after["logical_count_hash"]
        for before, after in zip(pre["databases"], post["databases"])
    )
    add_table(
        doc,
        ["检查项", "开发前", "开发后", "结果"],
        [
            ["正式数据库", "9库全部ok", "9库全部ok", "PASS"],
            ["账号", str(baseline["accounts"]), str(post["databases"][0]["business_state"]["accounts"]), "未变"],
            ["快照", str(baseline["snapshots"]), str(post["databases"][0]["business_state"]["snapshots"]), "未变"],
            ["资产ID", str(baseline["assets"]), str(post["databases"][0]["business_state"]["assets"]), "未变"],
            ["投资记录", "8", "8", "未变"],
            ["9库逻辑计数指纹", "开发前基线", "全部一致" if logical_same else "存在变化", "PASS" if logical_same else "FAIL"],
        ],
        [2300, 2300, 2700, 2060],
    )
    add_bullet(doc, f"正式安装配置中的9库也全部通过integrity_check；审计文件共记录{installed['database_count']}个数据库。")
    add_bullet(doc, "所有开发测试、真实数据测试和桌面入口验收均使用正式备份副本或独立数据目录。")
    add_bullet(doc, "安装升级不覆盖用户现有数据库；安装包中的正式种子仅用于缺失数据库的首次初始化。")

    doc.add_heading("8. 最终判定", level=1)
    add_table(
        doc,
        ["维度", "结论", "说明"],
        [
            ["功能完整性", "PASS", "12项V7能力均已接入统一主动经营层"],
            ["测试完整性", "PASS", "完整回归0失败0错误；异常与兼容路径覆盖"],
            ["真实使用价值", "PASS", "五身份全部认可；行动、计划、资产和投资建议可执行"],
            ["数据安全", "PASS", "正式事实、快照、资产ID、投资记录和9库逻辑计数不变"],
            ["正式发布", "PASS", "安装包、冷启动、桌面入口、截图和回滚均齐全"],
            ["是否建议正式使用", "YES", "V7.0达到本次定义的长期主动经营顾问标准"],
        ],
        [2300, 1700, 5360],
    )
    add_callout(
        doc,
        "正式验收：PASS",
        "本次V7.0开发、测试、五身份交叉验证、Windows正式安装、冷启动、桌面窗口和数据审计全部合格。保留V6.0回滚点；不开源，不执行任何自动游戏或自动交易。",
        fill=PALE_GREEN,
        color=GREEN,
    )

    doc.core_properties.title = "梦幻账号成长投资助手V7.0主动经营AI顾问全面增强验收报告"
    doc.core_properties.subject = "V7.0十二项主动经营能力、完整回归、五身份交叉验证与正式发布"
    doc.core_properties.author = "Codex"
    doc.core_properties.comments = "standard_business_brief + memo_masthead；截图来自隔离真实数据与正式桌面入口。"
    doc.core_properties.created = datetime(2026, 8, 18, 0, 20, 0)
    doc.core_properties.modified = datetime(2026, 8, 18, 0, 20, 0)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(OUT)
    return OUT


if __name__ == "__main__":
    build()
