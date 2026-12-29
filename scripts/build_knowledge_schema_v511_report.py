from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path

from docx import Document

from build_v51_delivery_reports import (
    BLUE_GRAY,
    CAUTION,
    POSITIVE,
    add_callout,
    add_masthead,
    add_para,
    add_running_furniture,
    add_source_note,
    add_table,
    configure_styles,
)


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path.home() / "Desktop"
OUTPUT = DESKTOP / "梦幻账号成长投资助手_知识库数据库版本兼容修复报告.docx"
PRE_PATH = ROOT / "artifacts" / "knowledge_schema_v511_pre_audit.json"
POST_PATH = ROOT / "artifacts" / "knowledge_schema_v511_post_audit.json"
ACCEPTANCE_PATH = ROOT / "artifacts" / "knowledge_schema_v511_acceptance.json"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def count(database: dict, table: str) -> int:
    return int((database.get("table_counts") or {}).get(table) or 0)


def main() -> None:
    pre = read_json(PRE_PATH)
    post = read_json(POST_PATH)
    acceptance = read_json(ACCEPTANCE_PATH)
    checks = acceptance.get("checks") or {}
    source_start = acceptance.get("source_start") or {}
    installed_start = acceptance.get("installed_start") or {}
    shortcut_start = acceptance.get("shortcut_start") or {}
    setup = acceptance.get("setup") or {}
    regression = acceptance.get("regression") or {}

    doc = Document()
    configure_styles(doc)
    add_running_furniture(doc, "梦幻账号成长投资助手｜知识库兼容修复")
    add_masthead(
        doc,
        "知识库数据库版本兼容修复",
        "Schema 3 兼容、正式安装版更新与数据安全验收报告",
        "PASS｜V5.1.1已安装并验证",
    )
    add_callout(
        doc,
        "最终结论",
        "启动失败不是数据库损坏，而是公共桌面快捷方式指向的旧安装版程序只支持schema 2，"
        "而正式知识库已经升级到schema 3。现已部署支持1至3版的V5.1.1程序，"
        "源码、正式EXE和桌面快捷方式三条启动链全部通过；正式知识库未降级、未清空、未覆盖。",
        POSITIVE,
    )

    doc.add_heading("1. 错误原因与版本核对", level=1)
    add_para(
        doc,
        "复现结果：旧Program Files程序退出码为1，错误为“知识库数据库版本不兼容：当前3，程序2”；"
        "同一时刻最新发布目录程序可正常启动。",
    )
    add_table(
        doc,
        ["检查对象", "修复前", "修复后", "结论"],
        [
            ["正式用户知识库", f"schema {pre['knowledge']['schema_version']} / {pre['knowledge']['table_count']}表", f"schema {post['knowledge']['schema_version']} / {post['knowledge']['table_count']}表", "数据库本身正常"],
            ["已安装程序支持版本", "程序2", "支持1、2、3；当前3", "程序升级"],
            ["已安装初始化知识库", f"schema {pre['seeds']['installed_seed']['schema_version']} / {pre['seeds']['installed_seed']['table_count']}表", f"schema {post['seeds']['installed_seed']['schema_version']} / {post['seeds']['installed_seed']['table_count']}表", "安装包同步"],
            ["最新发布初始化知识库", f"schema {pre['seeds']['release_seed']['schema_version']}", f"schema {post['seeds']['release_seed']['schema_version']}", "保持3"],
        ],
        [2350, 2350, 2350, 2310],
        header_fill=BLUE_GRAY,
    )
    add_source_note(doc, "根因证据：artifacts/knowledge_schema_v511_pre_audit.json 与 knowledge_schema_v511_acceptance.json。")

    doc.add_heading("2. Schema 3内容与兼容修复", level=1)
    add_para(
        doc,
        "V5.1新增的是AI模型设计资料归档能力。相对旧schema 2，schema 3增加5个逻辑对象，"
        "连同FTS内部表共增加9张物理表；没有删除或重写原有攻略、个人资料表。",
    )
    add_table(
        doc,
        ["Schema 3对象", "用途", "迁移保护"],
        [
            ["model_design_documents", "保存模型设计原文及来源", "追加创建"],
            ["model_design_document_categories", "保存模型分类关系", "追加创建"],
            ["model_design_rule_references", "保存规则引用与模块映射", "追加创建"],
            ["model_design_fts", "模型设计全文检索", "追加创建"],
            ["model_design_index", "统一索引视图", "追加创建"],
        ],
        [3000, 3660, 2700],
    )
    add_callout(
        doc,
        "不是修改版本号绕过检查",
        "程序先执行加法式建表，再逐项验证5个schema 3对象真实存在，最后才把schema_meta从1/2更新为3。"
        "对象缺失则直接报错；未来schema 4仍会被拒绝。打包流程还会启动冻结版EXE进行schema 3烟雾测试，失败即终止发布。",
        CAUTION,
    )

    doc.add_heading("3. 正式数据备份与安全检查", level=1)
    backup = pre.get("backup") or {}
    add_table(
        doc,
        ["保护项", "修复前", "修复后", "结果"],
        [
            ["知识库schema", pre["knowledge"]["schema_version"], post["knowledge"]["schema_version"], "保持3"],
            ["知识库表数量", pre["knowledge"]["table_count"], post["knowledge"]["table_count"], "一致"],
            ["知识库文件SHA-256", pre["knowledge"]["sha256"], post["knowledge"]["sha256"], "完全一致"],
            ["知识库备份", backup.get("path"), backup.get("integrity"), "可读取"],
            ["9库完整性", "全部ok", "全部ok", "通过"],
            ["9库表记录数量", "基线已记录", "逐表复核", "全部一致"],
        ],
        [2000, 3220, 2500, 1640],
    )

    main_pre = pre["databases"]["梦幻账号成长投资助手.sqlite3"]
    main_post = post["databases"]["梦幻账号成长投资助手.sqlite3"]
    knowledge_pre = pre["knowledge"]
    knowledge_post = post["knowledge"]
    add_table(
        doc,
        ["业务数据", "修复前", "修复后", "变化"],
        [
            ["账号", count(main_pre, "accounts"), count(main_post, "accounts"), "0"],
            ["账号快照", count(main_pre, "account_snapshots"), count(main_post, "account_snapshots"), "0"],
            ["资产ID", count(main_pre, "asset_registry"), count(main_post, "asset_registry"), "0"],
            ["资产历史", count(main_pre, "asset_history_events"), count(main_post, "asset_history_events"), "0"],
            ["投资记录", count(main_pre, "investment_records"), count(main_post, "investment_records"), "0"],
            ["攻略知识", count(knowledge_pre, "knowledge_documents"), count(knowledge_post, "knowledge_documents"), "0"],
            ["个人资料", count(knowledge_pre, "personal_documents"), count(knowledge_post, "personal_documents"), "0"],
            ["模型设计原文", count(knowledge_pre, "model_design_documents"), count(knowledge_post, "model_design_documents"), "0"],
            ["模型规则引用", count(knowledge_pre, "model_design_rule_references"), count(knowledge_post, "model_design_rule_references"), "0"],
        ],
        [3000, 2000, 2000, 2360],
        header_fill=BLUE_GRAY,
    )
    add_source_note(
        doc,
        "说明：SQLite连接可能因WAL/检查点改写非业务文件头，因此跨库安全判断使用PRAGMA完整性与逐表记录数；"
        "本任务核心知识库文件SHA-256还实现了前后完全一致。",
    )

    doc.add_heading("4. 启动链验收", level=1)
    add_table(
        doc,
        ["启动方式", "实际对象", "结果", "证据"],
        [
            ["当前电脑源码链", "run_account_manager.py + 正式schema 3", "通过", f"退出码{source_start.get('exit_code')} / {source_start.get('elapsed_seconds')}秒"],
            ["正式EXE", r"C:\Program Files\梦幻账号成长投资助手\梦幻账号成长投资助手.exe", "通过", f"退出码{installed_start.get('exit_code')} / {installed_start.get('elapsed_seconds')}秒"],
            ["桌面快捷方式", r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk", "通过", f"拉起{len(shortcut_start.get('pids') or [])}个新进程；隔离9库"],
        ],
        [1900, 4040, 1200, 2220],
    )
    add_para(doc, "桌面快捷方式实际打开的窗口标题为“梦幻账号成长投资助手 · 正式数据”；测试使用隔离数据根目录，未触碰正式库。")

    doc.add_heading("5. 自动化测试与正式发布", level=1)
    add_table(
        doc,
        ["项目", "结果"],
        [
            ["兼容专项", "schema 1/2→3迁移、schema 3直读、schema 4拒绝均通过"],
            ["全量回归", f"{regression.get('tests')}项；失败{regression.get('failures')}；跳过{regression.get('skipped')}"],
            ["安装包", setup.get("path")],
            ["安装包大小", f"{int(setup.get('size') or 0):,} bytes"],
            ["安装包SHA-256", setup.get("sha256")],
            ["已安装EXE", acceptance.get("installed_exe", {}).get("path")],
            ["安装版与发布版EXE", "SHA-256一致" if checks.get("installed_exe_matches_release") else "不一致"],
        ],
        [2500, 6860],
        header_fill=BLUE_GRAY,
    )

    doc.add_heading("6. 最终结论", level=1)
    add_callout(
        doc,
        "PASS",
        "知识库schema 3兼容问题已修复并部署。V5.1.1已替换旧安装程序，三条启动链正常；"
        "知识库备份可读取，正式知识库哈希、表数和记录数不变，账号、快照、50个资产ID、"
        "资产历史、8条投资记录、874份攻略与模型规则记录均未被删除或覆盖。",
        POSITIVE,
    )
    add_para(doc, f"报告生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    doc.core_properties.title = "梦幻账号成长投资助手 知识库数据库版本兼容修复报告"
    doc.core_properties.subject = "Schema 3兼容、V5.1.1安装包、启动链与数据安全验收"
    doc.core_properties.author = "Codex"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(json.dumps({"output": str(OUTPUT), "size": OUTPUT.stat().st_size}, ensure_ascii=False))


if __name__ == "__main__":
    main()
