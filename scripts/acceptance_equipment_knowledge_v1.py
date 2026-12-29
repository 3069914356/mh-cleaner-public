from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.ai_provider import AIProviderManager
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.equipment_knowledge import EquipmentKnowledgeService
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository


PRODUCTION = ROOT / "data" / "production"
DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
)


def backup_sqlite(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
        dst.commit()
    finally:
        dst.close()
        src.close()


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    run_dir = ROOT / "artifacts" / f"equipment_knowledge_v1_acceptance_{stamp}"
    isolated = run_dir / "isolated_databases"
    for name in DATABASE_NAMES:
        backup_sqlite(PRODUCTION / name, isolated / name)

    accounts = GrowthRepository(isolated / "梦幻账号成长投资助手.sqlite3")
    analysis = AnalysisRepository(isolated / "梦幻账号成长投资助手_分析库.sqlite3")
    knowledge = KnowledgeRepository(isolated / "梦幻账号成长投资助手_资料库.sqlite3")
    rules = GameRuleRepository(isolated / "梦幻账号成长投资助手_游戏规则库.sqlite3")
    equipment = EquipmentKnowledgeService(isolated / "梦幻账号成长投资助手_游戏规则库.sqlite3")
    groups = accounts.list_groups()
    if not groups:
        raise RuntimeError("隔离账号库没有五开组合")
    group_id = int(groups[0]["group_id"])

    query_100 = equipment.answer_query("查询100级武器属性范围")
    query_120 = equipment.answer_query("查询120级装备属性范围")
    candidate = {
        "item_name": "刑天之逆",
        "item_level": 100,
        "slot": "武器",
        "production_method": "强化",
        "damage_stat": 410,
        "hit_stat": 480,
        "game_coin_price_wan": 500,
    }
    evaluation = equipment.evaluate(candidate)

    advisor = AdvisorChatService(
        accounts,
        analysis,
        knowledge,
        game_rule_repository=rules,
        equipment_knowledge_service=equipment,
    )
    advisor_started = time.perf_counter()
    advisor_result = advisor.ask(group_id, "查询100级武器属性范围")
    advisor_elapsed = round(time.perf_counter() - advisor_started, 3)

    profile = next(
        (
            dict(row) for row in analysis.list_model_profiles()
            if str(row.get("model_id") or row.get("model_name") or "") == "deepseek-v4-flash"
        ),
        None,
    )
    model_smoke: dict[str, object]
    if profile is None:
        model_smoke = {"ok": False, "error": "隔离分析库没有可用快速模型配置"}
    else:
        model_profile = dict(profile)
        model_profile.update({
            "timeout_seconds": 45,
            "retry_count": 0,
            "thinking_mode": "disabled",
            "reasoning_effort": "",
        })
        key = analysis.get_model_api_key(int(profile["current_version_id"]))
        prompt = (
            "请根据以下已审核装备基础属性库结果，只用两句话给出购买前判断；"
            "不得编造价格或账号收益。\n" + json.dumps(
                {
                    "candidate": candidate,
                    "baseline_conclusion": evaluation.get("conclusion"),
                    "comparisons": evaluation.get("comparisons"),
                    "equipment_knowledge_ids": evaluation.get("equipment_knowledge_ids"),
                }, ensure_ascii=False,
            )
        )
        started = time.perf_counter()
        try:
            answer = AIProviderManager().chat(
                model_profile,
                key,
                (
                    {"role": "system", "content": "你是装备购买分析器，只输出最终结论，不显示推理。"},
                    {"role": "user", "content": prompt},
                ),
                max_output_tokens=800,
                temperature=0,
            )
            model_smoke = {
                "ok": bool(str(answer.get("content") or "").strip()),
                "requested_model": model_profile.get("model_id") or model_profile.get("model_name"),
                "response_model": answer.get("response_model"),
                "usage": answer.get("usage"),
                "elapsed_seconds": round(time.perf_counter() - started, 3),
                "content": str(answer.get("content") or "").strip(),
            }
        except Exception as exc:
            model_smoke = {
                "ok": False,
                "requested_model": model_profile.get("model_id") or model_profile.get("model_name"),
                "elapsed_seconds": round(time.perf_counter() - started, 3),
                "error": f"{type(exc).__name__}: {exc}",
            }

    result = {
        "task": "装备基础属性知识库V1隔离验收",
        "executed_at": datetime.now().isoformat(timespec="seconds"),
        "isolated_database_dir": str(isolated),
        "query_route": QueryRouter().route("查询100级武器属性范围").as_dict(),
        "purchase_route": QueryRouter().route("这个100级武器伤害410命中480适合买给哪个号").as_dict(),
        "query_100": {
            "ok": bool(query_100),
            "matched_count": len((query_100 or {}).get("matches") or []),
            "response": (query_100 or {}).get("response"),
        },
        "query_120": {
            "ok": bool(query_120),
            "matched_count": len((query_120 or {}).get("matches") or []),
            "response": (query_120 or {}).get("response"),
        },
        "evaluation": evaluation,
        "advisor_chat": {
            "ok": not bool(advisor_result.get("blocked")),
            "elapsed_seconds": advisor_elapsed,
            "route": (advisor_result.get("context") or {}).get("query_route"),
            "equipment_knowledge": (advisor_result.get("context") or {}).get("equipment_knowledge"),
            "snapshot_ids": (advisor_result.get("context") or {}).get("all_snapshot_ids"),
            "response": advisor_result.get("response"),
        },
        "real_model_call": model_smoke,
        "formal_databases_written": False,
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    artifact = run_dir / "acceptance.json"
    artifact.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copy2(artifact, ROOT / "artifacts" / "equipment_knowledge_v1_latest_acceptance.json")
    print(json.dumps({
        "artifact": str(artifact),
        "query_route": result["query_route"]["primary_type"],
        "purchase_route": result["purchase_route"]["primary_type"],
        "advisor_ok": result["advisor_chat"]["ok"],
        "advisor_snapshot_ids": result["advisor_chat"]["snapshot_ids"],
        "evaluation": evaluation.get("conclusion"),
        "real_model_call": model_smoke,
    }, ensure_ascii=False, indent=2))
    return 0 if result["advisor_chat"]["ok"] and model_smoke.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())

