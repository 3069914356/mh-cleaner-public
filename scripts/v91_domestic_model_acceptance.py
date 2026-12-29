from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.ai_provider import AIProviderManager
from mh_growth_assistant.analysis_repository import AnalysisRepository


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    source = PROJECT_ROOT / "data" / "production" / "梦幻账号成长投资助手_分析库.sqlite3"
    output_dir = PROJECT_ROOT / "artifacts" / "v91" / "domestic_model_acceptance"
    output_dir.mkdir(parents=True, exist_ok=True)
    isolated = output_dir / "analysis_isolated.sqlite3"
    before_hash = sha256(source)
    source_connection = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    target_connection = sqlite3.connect(isolated)
    source_connection.backup(target_connection)
    source_connection.close()
    target_connection.close()

    repository = AnalysisRepository(isolated)
    manager = AIProviderManager()
    profiles = repository.list_model_profiles()
    results = []
    advertised_models = []
    for index, profile in enumerate(profiles):
        api_key = repository.get_model_api_key(int(profile["current_version_id"]))
        if index == 0:
            started = time.perf_counter()
            models = manager.list_models(profile, api_key)
            advertised_models = [
                {
                    "model_id": item.get("model_id"),
                    "model_name": item.get("model_name"),
                    "owned_by": item.get("owned_by"),
                }
                for item in models
            ]
            model_list_latency_ms = round((time.perf_counter() - started) * 1000, 1)
        else:
            model_list_latency_ms = None
        started = time.perf_counter()
        connection_result = manager.test_connection(profile, api_key)
        connection_latency_ms = round((time.perf_counter() - started) * 1000, 1)
        started = time.perf_counter()
        chat_result = manager.chat(
            profile,
            api_key,
            (
                {"role": "developer", "content": "只输出一句中文结论，不展示推理过程。"},
                {"role": "user", "content": "说明长期养号为什么要保留现金流。"},
            ),
            max_output_tokens=256,
            temperature=0,
        )
        chat_latency_ms = round((time.perf_counter() - started) * 1000, 1)
        results.append(
            {
                "profile_name": profile.get("profile_name"),
                "provider_name": profile.get("provider_name"),
                "provider_kind": profile.get("provider_kind"),
                "api_base_url": profile.get("api_base_url"),
                "requested_model": profile.get("model_name"),
                "actual_model": chat_result.get("response_model"),
                "connection_ok": bool(connection_result.get("ok")),
                "connection_response_model": connection_result.get("response_model"),
                "connection_latency_ms": connection_latency_ms,
                "chat_latency_ms": chat_latency_ms,
                "finish_reason": chat_result.get("finish_reason"),
                "usage": chat_result.get("usage"),
                "content_available": bool(str(chat_result.get("content") or "").strip()),
                "content_preview": str(chat_result.get("content") or "").strip()[:300],
                "reasoning_hidden": True,
            }
        )
    after_hash = sha256(source)
    report = {
        "test_name": "V9.1国内API与模型兼容验收",
        "source_database_opened_read_only": True,
        "source_database_hash_before": before_hash,
        "source_database_hash_after": after_hash,
        "source_database_unchanged": before_hash == after_hash,
        "proxy_configuration_changed": False,
        "proxy_environment_present": {
            key: bool(os.environ.get(key))
            for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")
        },
        "network_mode": "国内网络可调用国内在线API；完全断网时使用本地确定性能力",
        "advertised_models": advertised_models,
        "model_list_latency_ms": model_list_latency_ms,
        "calls": results,
        "passed": bool(results) and all(
            item["connection_ok"] and item["content_available"] for item in results
        ) and before_hash == after_hash,
        "contains_api_key": False,
    }
    (output_dir / "domestic_model_acceptance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({
        "passed": report["passed"],
        "advertised_model_count": len(advertised_models),
        "calls": [
            {
                "requested": item["requested_model"], "actual": item["actual_model"],
                "ok": item["connection_ok"] and item["content_available"],
                "latency_ms": item["chat_latency_ms"],
            } for item in results
        ],
        "source_database_unchanged": report["source_database_unchanged"],
    }, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

