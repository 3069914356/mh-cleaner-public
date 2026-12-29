from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository


PRODUCTION = ROOT / "data" / "production"
OUT = ROOT / "artifacts" / "v922" / "missing_attribute_semantics"
DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def clone(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    isolated = OUT / "isolated"
    if isolated.exists():
        shutil.rmtree(isolated)
    isolated.mkdir(parents=True)
    formal_before = {name: sha256(PRODUCTION / name) for name in DATABASE_NAMES}

    accounts_name = "梦幻账号成长投资助手.sqlite3"
    analysis_name = "梦幻账号成长投资助手_分析库.sqlite3"
    knowledge_name = "梦幻账号成长投资助手_资料库.sqlite3"
    content_name = "梦幻账号成长投资助手_资料分析库.sqlite3"
    for name in (accounts_name, analysis_name, knowledge_name, content_name):
        clone(PRODUCTION / name, isolated / name)

    repository = GrowthRepository(isolated / accounts_name)
    analysis = AnalysisRepository(isolated / analysis_name)
    knowledge = KnowledgeRepository(
        isolated / knowledge_name,
        content_analysis_database_path=isolated / content_name,
    )
    advisor = AdvisorChatService(repository, analysis, knowledge)
    group = max(repository.list_groups(), key=lambda row: int(row.get("account_count") or 0))
    group_id = int(group["group_id"])
    questions = (
        "现在我的五开账号还有哪些账号没有角色的属性？",
        "我的哪些号缺人物属性？",
        "目前哪几个账号的人物面板还不全？",
        "还有谁没有录入角色面板属性？",
        "哪些账号还缺人物面板数据？",
        "六个号里谁的人物属性不完整？",
        "我还有几个号的角色属性没填？",
        "哪些账号的人物信息还没录入？",
        "还有谁缺角色资料？",
    )
    results = []
    for question in questions:
        started = time.perf_counter()
        result = advisor.ask(group_id, question, output_mode="BOSS")
        response = str(result.get("response") or "")
        results.append(
            {
                "question": question,
                "route": (result.get("analysis_debug") or {}).get("route"),
                "analysis_modes": (result.get("analysis_debug") or {}).get("analysis_modes"),
                "api_calls": int((result.get("usage") or {}).get("api_calls") or 0),
                "elapsed_seconds": round(time.perf_counter() - started, 4),
                "response_chars": len(response),
                "response": response,
                "has_solution_template": any(
                    token in response
                    for token in ("【推荐方案】", "【预算/成本】", "【执行顺序】")
                ),
            }
        )

    formal_after = {name: sha256(PRODUCTION / name) for name in DATABASE_NAMES}
    expected_accounts = ("1号执念莫有情", "2号龙V傲云0003", "5号曼歌引情ε")
    passed = all(
        row["route"] == "ACCOUNT_DIAGNOSTIC"
        and "MISSING_ACCOUNT_SUMMARY" in (row["analysis_modes"] or [])
        and row["api_calls"] == 0
        and not row["has_solution_template"]
        and all(account in row["response"] for account in expected_accounts)
        for row in results
    ) and formal_before == formal_after
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "group_id": group_id,
        "questions": results,
        "formal_database_hashes_unchanged": formal_before == formal_after,
        "formal_database_count": len(formal_before),
    }
    (OUT / "acceptance.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
