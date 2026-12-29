from __future__ import annotations

from typing import Any


# Reviewed, source-bound entity records used only when the large V4 guide
# corpus does not contain an explanatory passage.  These records never write
# account facts or approved game-rule tables.
OFFICIAL_ENTITY_REFERENCES: tuple[dict[str, Any], ...] = (
    {
        "entity": "须弥真言",
        "aliases": ("须弥真言", "须弥"),
        "document_id": "OFFICIAL-XYQ-202404-SUMMON-SKILL-XUMI",
        "document_title": "2024年4月门派调整（外测版）",
        "entity_excerpt": (
            "须弥真言：增加法力×0.4的法术伤害力。"
            "该公告说明此处属于技能描述规范调整，实际效果不变。"
        ),
        "source_type": "网易官方论坛版本公告",
        "trust_level": "S",
        "source_url": "https://xyq.netease.com/thread-7645588-1-1.html",
        "published_at": "2024-04",
        "game_version": "2024年4月外测版",
    },
)


def search_official_entity(entity: str, *, limit: int = 4) -> list[dict[str, Any]]:
    query = str(entity or "").strip()
    if not query:
        return []
    rows: list[dict[str, Any]] = []
    for item in OFFICIAL_ENTITY_REFERENCES:
        aliases = tuple(str(alias) for alias in item.get("aliases") or ())
        if not any(query == alias or query in alias or alias in query for alias in aliases):
            continue
        rows.append(
            {
                "document_id": item["document_id"],
                "document_title": item["document_title"],
                "file_name": item["document_title"],
                "entity_excerpt": item["entity_excerpt"],
                "snippet": item["entity_excerpt"],
                "matched_entity": query,
                "source_position": "官方版本公告技能描述",
                "match_type": "官方实体优先索引",
                "source_type": item["source_type"],
                "trust_level": item["trust_level"],
                "source_info": item["source_url"],
                "source_url": item["source_url"],
                "published_at": item["published_at"],
                "game_version": item["game_version"],
                "official_entity": True,
                "v4_knowledge": True,
            }
        )
        if len(rows) >= max(1, int(limit)):
            break
    return rows
