from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.daily_decision import (
    DailyDecisionService,
    format_account_growth_advice,
    format_team_growth_advice,
)
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository


QUESTIONS = (
    "请分析我的五开整体情况，指出当前阶段和最需要处理的问题。",
    "逐个账号告诉我当前装备应该提升什么属性。",
    "每个账号适合使用什么类型的宝宝？",
    "每个账号的人物修炼当前是多少，近期建议点到多少？",
    "我应该继续停109还是考虑129？",
    "如果只有500万游戏币，应该先提升谁、提升什么？",
    "只根据已有资料回答，缺少的字段列出来。",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def content_hash(path: Path) -> str:
    connection = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    digest = hashlib.sha256()
    for line in connection.iterdump():
        if line.startswith("BEGIN TRANSACTION") or line.startswith("COMMIT"):
            continue
        digest.update(line.encode("utf-8"))
        digest.update(b"\n")
    connection.close()
    return digest.hexdigest()


def locate(root: Path, table: str) -> Path:
    for path in root.glob("*.sqlite3"):
        try:
            connection = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()
            connection.close()
            if exists:
                return path
        except sqlite3.DatabaseError:
            continue
    raise RuntimeError(f"database with table {table} not found")


def main() -> None:
    root = Path("data/production")
    databases = sorted(root.glob("*.sqlite3"))
    before = {path.name: sha256(path) for path in databases}
    content_before = {path.name: content_hash(path) for path in databases}
    integrity = {}
    for path in databases:
        connection = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
        integrity[path.name] = connection.execute("PRAGMA integrity_check").fetchone()[0]
        connection.close()

    with tempfile.TemporaryDirectory(prefix="mh_growth_advice_audit_") as temp_name:
        copy_root = Path(temp_name)
        for source_path in databases:
            source = sqlite3.connect(
                f"file:{source_path.resolve().as_posix()}?mode=ro", uri=True
            )
            destination = sqlite3.connect(copy_root / source_path.name)
            source.backup(destination)
            destination.close()
            source.close()
        accounts_path = locate(copy_root, "account_snapshots")
        analysis_path = locate(copy_root, "price_records")
        knowledge_path = locate(copy_root, "knowledge_documents")
        repository = GrowthRepository(accounts_path)
        service = DailyDecisionService(
            repository, AnalysisRepository(analysis_path), KnowledgeRepository(knowledge_path)
        )
        payload = service.build(2)
        router = QueryRouter()
        account_outputs = {
            str(item["slot_no"]): {
                "character_name": item["character_name"],
                "auxiliary": item["auxiliary"],
                "stage": item["stage"],
                "priority": item["priority"],
                "confidence": item["confidence"],
                "missing": item["missing"],
                "display": format_account_growth_advice(item),
                "evidence": item["evidence"],
            }
            for item in payload["account_growth_advice"]
        }
        result = {
            "audit_mode": "PRODUCTION_READ_ONLY_BACKUP_COPY",
            "group_id": 2,
            "questions": [
                {"question": question, **router.route(question).as_dict()} for question in QUESTIONS
            ],
            "team_display": format_team_growth_advice(payload["team_growth_advice"]),
            "team": payload["team_growth_advice"],
            "accounts": account_outputs,
            "database_integrity": integrity,
            "database_hash_unchanged": before == {path.name: sha256(path) for path in databases},
            "database_content_unchanged": content_before == {
                path.name: content_hash(path) for path in databases
            },
            "database_hashes": before,
        }
    output = Path("reports") / "账号培养建议专项审计_正式只读结果.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output.resolve())
    print(json.dumps({
        "routes": [item["primary_type"] for item in result["questions"]],
        "combat_slots": result["team"]["combat_slots"],
        "auxiliary_slots": result["team"]["auxiliary_slots"],
        "integrity_ok": all(value == "ok" for value in integrity.values()),
        "hash_unchanged": result["database_hash_unchanged"],
        "content_unchanged": result["database_content_unchanged"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
