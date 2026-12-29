from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

from .analysis_database import connect_analysis_database
from .architecture_v1 import SessionSummaryBuilder


USER_RULES_VERSION = "AI_MEMORY_RULES_V1"
USER_RULES = {
    "advisor_identity": "梦幻账号成长投资顾问",
    "investment_mode": "不投入人民币；五开产出游戏币后循环养号",
    "funding_priority": ["当前游戏币", "储备金", "仓库资产变现", "日常产出"],
    "analysis_goal": "低成本提升效率、账号完整度和未来出售价值",
    "safety": [
        "不编造数字、价格和收益",
        "历史AI方案只能参考",
        "未经确认不修改账号和投资记录",
        "辅助账号不参与战斗能力分析",
    ],
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _loads(value: str, default: Any) -> Any:
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _clean(value: Any) -> Any:
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            cleaned = _clean(item)
            if cleaned not in (None, "", [], {}):
                result[str(key)] = cleaned
        return result
    if isinstance(value, (list, tuple)):
        return [item for item in (_clean(item) for item in value) if item not in (None, "", [], {})]
    return value


def _selected(source: Mapping[str, Any], keys: Sequence[str]) -> dict[str, Any]:
    return _clean({key: source.get(key) for key in keys})


def _skill_levels(character: Mapping[str, Any]) -> dict[str, Any]:
    value = character.get("skill_levels_json")
    if isinstance(value, Mapping):
        return _clean(value)
    if isinstance(value, str) and value.strip():
        parsed = _loads(value, {})
        if isinstance(parsed, Mapping):
            return _clean(parsed)
    return {}


def _account_memory(account: Mapping[str, Any], snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    snapshot = dict(snapshot or {})
    character = dict(snapshot.get("character") or {})
    equipment_keys = (
        "slot", "item_name", "item_level", "primary_stats", "hit", "damage_stat",
        "defense_stat", "hp_stat", "mp_stat", "spirit_stat", "speed_stat",
        "spell_damage_stat", "strength_stat", "magic_stat", "constitution_stat",
        "endurance_stat", "agility_stat", "special_attributes", "special_effects",
        "set_effect", "gem_level", "gem_type", "rune_socket_count",
        "rune_combination", "rune_level", "notes",
    )
    pet_keys = (
        "pet_name", "pet_type", "pet_level", "growth", "attack_qualification",
        "defense_qualification", "health_qualification", "mana_qualification",
        "speed_qualification", "skill_count", "skill_names", "skills_summary",
        "attack_stat", "defense_stat", "hp_stat", "mp_stat", "spell_damage_stat",
        "speed_stat", "purpose", "attribute_summary",
    )
    pet_equipment_keys = (
        "pet_name", "equipment_type", "item_name", "item_level", "damage_stat",
        "defense_stat", "hp_stat", "speed_stat", "other_attributes", "skills_summary",
    )
    return _clean(
        {
            "account_id": account.get("account_id"),
            "slot_no": account.get("slot_no"),
            "character_name": account.get("character_name"),
            "sect": account.get("sect"),
            "role_position": account.get("role_position"),
            "team_duty": account.get("team_duty"),
            "account_type": account.get("account_type"),
            "status": account.get("status"),
            "snapshot_id": snapshot.get("snapshot_id"),
            "snapshot_version": snapshot.get("version_no"),
            "fact_version_label": snapshot.get("fact_version_label"),
            "identity": _selected(
                snapshot.get("identity") or {},
                (
                    "character_role", "gender", "race", "weapon_type",
                    "team_duty", "server_name", "account_type",
                ),
            ),
            "character": {
                **_selected(
                    character,
                    (
                        "level", "hp", "mp", "damage", "spell_damage", "fixed_damage",
                        "healing", "defense", "spell_defense", "speed", "strength",
                        "magic", "constitution", "endurance", "agility", "other_attributes",
                    ),
                ),
                "skills": _skill_levels(character),
            },
            "equipment": [
                _selected(item, equipment_keys) for item in snapshot.get("equipment") or []
            ],
            "pets": [_selected(item, pet_keys) for item in snapshot.get("pets") or []],
            "pet_equipment": [
                _selected(item, pet_equipment_keys)
                for item in snapshot.get("pet_equipment") or []
            ],
            "cultivation": _clean(snapshot.get("cultivation") or {}),
            "resources": _clean(snapshot.get("resources") or {}),
        }
    )


class AIMemoryManager:
    """Persistent long-term memory, conversation memory and response cache."""

    def __init__(self, repository, analysis_repository):
        self.repository = repository
        self.analysis_repository = analysis_repository
        self.database_path = analysis_repository.database_path
        self._l3_cache: dict[int, tuple[str, dict[str, Any]]] = {}
        self._l3_lock = __import__("threading").RLock()
        self.summary_builder = SessionSummaryBuilder()

    def _memory_row(self, group_id: int, memory_key: str) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM ai_long_term_memory WHERE group_id=? AND memory_key=?",
                (int(group_id), memory_key),
            ).fetchone()
        return dict(row) if row else None

    def _upsert_memory(
        self,
        group_id: int,
        memory_key: str,
        memory_type: str,
        content: Mapping[str, Any],
        source_signature: str,
    ) -> None:
        with connect_analysis_database(self.database_path) as connection:
            existing = connection.execute(
                "SELECT version_no, source_signature FROM ai_long_term_memory "
                "WHERE group_id=? AND memory_key=?",
                (int(group_id), memory_key),
            ).fetchone()
            version = int(existing["version_no"]) if existing else 0
            if existing and str(existing["source_signature"]) == source_signature:
                return
            connection.execute(
                """
                INSERT INTO ai_long_term_memory(
                    group_id, memory_key, memory_type, content_json,
                    source_signature, version_no
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(group_id, memory_key) DO UPDATE SET
                    memory_type=excluded.memory_type,
                    content_json=excluded.content_json,
                    source_signature=excluded.source_signature,
                    version_no=excluded.version_no,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    int(group_id), memory_key, memory_type, _json(content),
                    source_signature, version + 1,
                ),
            )

    def current_signature(self, group_id: int) -> tuple[str, list[dict[str, Any]]]:
        headers = self.repository.list_latest_snapshot_headers(int(group_id))
        material = [
            {
                "account_id": item.get("account_id"),
                "slot_no": item.get("slot_no"),
                "snapshot_id": item.get("snapshot_id"),
                "role_position": item.get("role_position"),
                "team_duty": item.get("team_duty"),
                "account_type": item.get("account_type"),
            }
            for item in headers
        ]
        return hashlib.sha256(_json(material).encode("utf-8")).hexdigest(), headers

    def ensure_long_term_memory(self, group_id: int) -> dict[str, Any]:
        group_id = int(group_id)
        signature, headers = self.current_signature(group_id)
        with self._l3_lock:
            process_cached = self._l3_cache.get(group_id)
        if process_cached and process_cached[0] == signature:
            cached_bundle = dict(process_cached[1])
            cached_bundle["memory_hit"] = True
            cached_bundle["process_cache_hit"] = True
            return cached_bundle
        existing = self._memory_row(group_id, "account_facts")
        memory_hit = bool(existing and existing.get("source_signature") == signature)
        if memory_hit:
            account_facts = _loads(str(existing["content_json"]), {})
        else:
            group = self.repository.get_group(group_id) or {}
            accounts = self.repository.list_accounts(group_id)
            account_facts = {
                "group": _selected(
                    group,
                    (
                        "group_id", "group_name", "server_name", "game_mode",
                        "strategic_goal", "daily_minutes", "sale_horizon_months",
                    ),
                ),
                "accounts": [
                    _account_memory(
                        account,
                        self.repository.get_latest_snapshot(int(account["account_id"])),
                    )
                    for account in accounts
                ],
                "snapshot_ids": [item.get("snapshot_id") for item in headers if item.get("snapshot_id")],
            }
            self._upsert_memory(
                group_id, "account_facts", "ACCOUNT_FACTS", account_facts, signature
            )

        group_data = account_facts.get("group") or self.repository.get_group(group_id) or {}
        goal = {
            "strategic_goal": group_data.get("strategic_goal") or "SELL_GROWTH",
            "goal_meaning": "低成本补齐可感知短板、提高运营效率和未来出售价值",
        }
        self._upsert_memory(
            group_id,
            "user_rules",
            "USER_RULES",
            USER_RULES,
            USER_RULES_VERSION,
        )
        self._upsert_memory(
            group_id,
            "long_term_goal",
            "LONG_TERM_GOAL",
            goal,
            hashlib.sha256(_json(goal).encode("utf-8")).hexdigest(),
        )
        bundle = {
            "user_rules": USER_RULES,
            "long_term_goal": goal,
            "account_facts": account_facts,
            "source_signature": signature,
            "memory_hit": memory_hit,
            "process_cache_hit": False,
        }
        with self._l3_lock:
            self._l3_cache[group_id] = (signature, dict(bundle))
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO ai_core_context_cache(
                    group_id, source_signature, core_context_json, load_count
                ) VALUES (?, ?, ?, 1)
                ON CONFLICT(group_id) DO UPDATE SET
                    source_signature=excluded.source_signature,
                    core_context_json=excluded.core_context_json,
                    load_count=CASE
                        WHEN ai_core_context_cache.source_signature=excluded.source_signature
                        THEN ai_core_context_cache.load_count
                        ELSE ai_core_context_cache.load_count+1 END,
                    refreshed_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (group_id, signature, _json(bundle)),
            )
        return bundle

    def invalidate_group(self, group_id: int) -> None:
        with self._l3_lock:
            self._l3_cache.pop(int(group_id), None)

    def invalidate_all_layers(self, group_id: int) -> dict[str, int]:
        """Clear derived L2/L3/response caches without deleting chat history or facts."""
        group_id = int(group_id)
        with self._l3_lock:
            l3_removed = int(self._l3_cache.pop(group_id, None) is not None)
        with connect_analysis_database(self.database_path) as connection:
            working = connection.execute(
                "DELETE FROM ai_working_memory WHERE group_id=?", (group_id,)
            ).rowcount
            responses = connection.execute(
                "DELETE FROM ai_response_cache WHERE group_id=?", (group_id,)
            ).rowcount
            core = connection.execute(
                "DELETE FROM ai_core_context_cache WHERE group_id=?", (group_id,)
            ).rowcount
            long_term = connection.execute(
                "DELETE FROM ai_long_term_memory WHERE group_id=? AND memory_key='account_facts'",
                (group_id,),
            ).rowcount
        return {
            "l1_request_cache": 0,
            "l2_working_memory": int(working or 0),
            "response_cache": int(responses or 0),
            "l3_process_cache": l3_removed,
            "l3_persistent_account_cache": int(core or 0) + int(long_term or 0),
        }

    def latest_or_create_conversation(self, group_id: int) -> str:
        group_id = int(group_id)
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT conversation_id FROM ai_conversations WHERE group_id=? "
                "ORDER BY updated_at DESC LIMIT 1",
                (group_id,),
            ).fetchone()
            if row:
                return str(row["conversation_id"])
            conversation_id = uuid.uuid4().hex
            connection.execute(
                "INSERT INTO ai_conversations(conversation_id, group_id) VALUES (?, ?)",
                (conversation_id, group_id),
            )
            return conversation_id

    def append_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        *,
        question_type: str = "",
        evidence: Sequence[Any] = (),
        attachments: Sequence[Mapping[str, Any]] = (),
    ) -> int:
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO ai_chat_messages(
                    conversation_id, role, content, question_type,
                    evidence_json, attachments_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    str(conversation_id), str(role), str(content), str(question_type),
                    _json(list(evidence)), _json(list(attachments)),
                ),
            )
            connection.execute(
                "UPDATE ai_conversations SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                "WHERE conversation_id=?",
                (str(conversation_id),),
            )
            return int(cursor.lastrowid)

    def load_messages(self, conversation_id: str, limit: int = 40) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM (
                    SELECT * FROM ai_chat_messages WHERE conversation_id=?
                    ORDER BY message_id DESC LIMIT ?
                ) ORDER BY message_id
                """,
                (str(conversation_id), max(1, min(int(limit), 200))),
            ).fetchall()
        return [dict(row) for row in rows]

    def latest_message_id(self, conversation_id: str, *, role: str = "user") -> int | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT message_id FROM ai_chat_messages "
                "WHERE conversation_id=? AND role=? ORDER BY message_id DESC LIMIT 1",
                (str(conversation_id), str(role)),
            ).fetchone()
        return int(row["message_id"]) if row is not None else None

    def replace_latest_message_content(
        self,
        conversation_id: str,
        *,
        role: str,
        content: str,
    ) -> bool:
        """Replace only the latest rendered chat text for one role.

        This is used by the presentation layer after the verified advisor
        result has been saved.  It does not touch account facts, evidence,
        assets or knowledge records.
        """

        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT message_id FROM ai_chat_messages "
                "WHERE conversation_id=? AND role=? ORDER BY message_id DESC LIMIT 1",
                (str(conversation_id), str(role)),
            ).fetchone()
            if row is None:
                return False
            connection.execute(
                "UPDATE ai_chat_messages SET content=? WHERE message_id=?",
                (str(content), int(row["message_id"])),
            )
            connection.execute(
                "UPDATE ai_conversations SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                "WHERE conversation_id=?",
                (str(conversation_id),),
            )
            return True

    def record_chat_images(
        self,
        message_id: int,
        conversation_id: str,
        items: Sequence[Mapping[str, Any]],
    ) -> int:
        """Record persistent USER_CHAT_IMAGE evidence for one existing message."""

        normalized = [dict(item) for item in items]
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT conversation_id FROM ai_chat_messages WHERE message_id=?",
                (int(message_id),),
            ).fetchone()
            if row is None or str(row["conversation_id"]) != str(conversation_id):
                raise ValueError("图片关联的聊天消息不存在或会话不匹配")
            connection.execute(
                "UPDATE ai_chat_messages SET attachments_json=? WHERE message_id=?",
                (_json(normalized), int(message_id)),
            )
            count = 0
            for item in normalized:
                if str(item.get("attachment_kind") or "").upper() != "IMAGE":
                    continue
                image_id = str(item.get("image_id") or "").strip()
                if not image_id or not item.get("confirmed"):
                    continue
                connection.execute(
                    """
                    INSERT INTO ai_chat_images(
                        image_id, message_id, conversation_id, source_type,
                        original_file_name, local_path, content_hash, mime_type,
                        width, height, recognition_status, confidence, ocr_text,
                        structured_json, linkage_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(image_id) DO UPDATE SET
                        message_id=excluded.message_id,
                        conversation_id=excluded.conversation_id,
                        source_type=excluded.source_type,
                        local_path=excluded.local_path,
                        recognition_status=excluded.recognition_status,
                        confidence=excluded.confidence,
                        ocr_text=excluded.ocr_text,
                        structured_json=excluded.structured_json,
                        linkage_json=excluded.linkage_json
                    """,
                    (
                        image_id, int(message_id), str(conversation_id),
                        str(item.get("source_type") or "USER_CHAT_IMAGE"),
                        str(item.get("file_name") or "clipboard_image.png"),
                        str(item.get("file_path") or ""),
                        str(item.get("content_hash") or ""),
                        str(item.get("mime_type") or "image/png"),
                        item.get("width"), item.get("height"),
                        str(item.get("status") or ""), item.get("confidence"),
                        str(item.get("content") or ""),
                        _json(dict(item.get("structured_data") or {})),
                        _json(dict(item.get("linkage") or {})),
                    ),
                )
                count += 1
        return count

    def update_chat_image_linkage(
        self,
        image_ids: Sequence[str],
        linkage: Mapping[str, Any],
    ) -> int:
        values = [str(value) for value in image_ids if str(value).strip()]
        if not values:
            return 0
        updated = 0
        with connect_analysis_database(self.database_path) as connection:
            for image_id in values:
                row = connection.execute(
                    "SELECT linkage_json FROM ai_chat_images WHERE image_id=?", (image_id,)
                ).fetchone()
                if row is None:
                    continue
                try:
                    current = json.loads(str(row["linkage_json"] or "{}"))
                except json.JSONDecodeError:
                    current = {}
                current.update(dict(linkage))
                connection.execute(
                    "UPDATE ai_chat_images SET linkage_json=? WHERE image_id=?",
                    (_json(current), image_id),
                )
                updated += 1
        return updated

    def build_session_context(
        self,
        conversation_id: str,
        source_signature: str,
        *,
        window: int = 8,
    ) -> dict[str, Any]:
        messages = self.load_messages(conversation_id, limit=200)
        summary = self.summary_builder.build(messages, window=window)
        covered = max(
            (int(item.get("message_id") or 0) for item in messages[:-max(1, int(window))]),
            default=0,
        )
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO ai_session_summaries(
                    conversation_id, summary_json, covered_through_message_id, source_signature
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(conversation_id) DO UPDATE SET
                    summary_json=excluded.summary_json,
                    covered_through_message_id=excluded.covered_through_message_id,
                    source_signature=excluded.source_signature,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (str(conversation_id), _json(summary), covered, str(source_signature)),
            )
        return summary

    def load_working_memory(
        self, conversation_id: str, source_signature: str
    ) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM ai_working_memory WHERE conversation_id=?",
                (str(conversation_id),),
            ).fetchone()
        if not row or str(row["source_signature"]) != source_signature:
            return None
        try:
            if datetime.fromisoformat(str(row["expires_at"])) <= _now():
                return None
        except ValueError:
            return None
        return {
            "focus_account_ids": _loads(str(row["focus_account_ids_json"]), []),
            "context": _loads(str(row["context_json"]), {}),
        }

    def save_working_memory(
        self,
        conversation_id: str,
        group_id: int,
        focus_account_ids: Sequence[int],
        context: Mapping[str, Any],
        source_signature: str,
    ) -> None:
        expires_at = _iso(_now() + timedelta(hours=4))
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO ai_working_memory(
                    conversation_id, group_id, focus_account_ids_json,
                    context_json, source_signature, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(conversation_id) DO UPDATE SET
                    group_id=excluded.group_id,
                    focus_account_ids_json=excluded.focus_account_ids_json,
                    context_json=excluded.context_json,
                    source_signature=excluded.source_signature,
                    expires_at=excluded.expires_at,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                """,
                (
                    str(conversation_id), int(group_id), _json(list(focus_account_ids)),
                    _json(context), str(source_signature), expires_at,
                ),
            )

    @staticmethod
    def normalize_question(question: str) -> str:
        return re.sub(r"\s+", "", str(question or "")).casefold()

    def response_cache_key(
        self,
        group_id: int,
        question_type: str,
        question: str,
        source_signature: str,
        attachment_hashes: Sequence[str] = (),
    ) -> str:
        material = "|".join(
            (
                str(int(group_id)), str(question_type), self.normalize_question(question),
                str(source_signature), ",".join(sorted(str(item) for item in attachment_hashes)),
            )
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def get_cached_response(self, cache_key: str) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM ai_response_cache WHERE cache_key=?",
                (str(cache_key),),
            ).fetchone()
            if not row:
                return None
            try:
                expired = datetime.fromisoformat(str(row["expires_at"])) <= _now()
            except ValueError:
                expired = True
            if expired:
                return None
            connection.execute(
                "UPDATE ai_response_cache SET hit_count=hit_count+1, "
                "last_used_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE cache_key=?",
                (str(cache_key),),
            )
            result = dict(row)
            result["context_summary"] = _loads(str(row["context_summary_json"]), {})
            return result

    def save_cached_response(
        self,
        cache_key: str,
        group_id: int,
        question_type: str,
        question: str,
        source_signature: str,
        response: str,
        context_summary: Mapping[str, Any],
        prompt_chars: int,
    ) -> None:
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO ai_response_cache(
                    cache_key, group_id, question_type, normalized_question,
                    source_signature, response_text, context_summary_json,
                    prompt_chars, completion_chars, hit_count, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    str(cache_key), int(group_id), str(question_type),
                    self.normalize_question(question), str(source_signature), str(response),
                    _json(context_summary), int(prompt_chars), len(str(response)),
                    _iso(_now() + timedelta(hours=24)),
                ),
            )

    def record_metric(self, payload: Mapping[str, Any]) -> int:
        columns = (
            "conversation_id", "group_id", "question_type", "cache_hit",
            "long_term_memory_hit", "working_memory_hit", "knowledge_search_count",
            "database_query_count", "raw_context_chars", "prompt_chars",
            "completion_chars", "elapsed_ms",
        )
        values = [payload.get(column, "" if column == "conversation_id" else 0) for column in columns]
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                f"INSERT INTO ai_context_metrics({', '.join(columns)}) "
                f"VALUES ({', '.join('?' for _ in columns)})",
                values,
            )
            return int(cursor.lastrowid)

    def latest_metrics(self, group_id: int, limit: int = 20) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM ai_context_metrics WHERE group_id=? "
                "ORDER BY context_metric_id DESC LIMIT ?",
                (int(group_id), max(1, min(int(limit), 200))),
            ).fetchall()
        return [dict(row) for row in rows]
