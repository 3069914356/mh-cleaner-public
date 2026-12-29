from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from typing import Any, Mapping

from .level_strategy import MAINSTREAM_LEVELS


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _status(current: float | None, target: float | None) -> str:
    if target is None:
        return "目标调整中"
    if current is None:
        return "未开始"
    if current > target:
        return "已超过目标"
    if current == target:
        return "已完成"
    return "进行中"


def _goal_number(text: str, patterns: tuple[str, ...]) -> float | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return _number(match.group(1))
    return None


class DynamicGrowthRoutePlanner:
    """Build a read-only route from current facts and reviewed guidance.

    Targets are never invented: cross-level targets come from the user's group
    notes, while equipment/pet/cultivation targets may additionally come from
    confirmed structured guides.  The returned plan is a projection, not a
    task list and never writes account facts.
    """

    def __init__(self, repository, level_strategy_repository=None, guide_adaptation_provider=None):
        self.repository = repository
        self.level_strategy_repository = level_strategy_repository
        self.guide_adaptation_provider = guide_adaptation_provider

    @staticmethod
    def _explicit_level_goal(group: Mapping[str, Any]) -> int | None:
        text = "\n".join(
            str(group.get(key) or "") for key in ("notes", "game_mode")
        )
        patterns = (
            r"(?:长期|等级|五开)?目标\s*[:：]?\s*(69|109|129|159|175)(?:级|五开)?",
            r"(?:升到|发展到|计划到)\s*(69|109|129|159|175)(?:级)?",
        )
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return int(match.group(1))
        return None

    @staticmethod
    def _guide_text(guides: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        for guide in guides:
            parts.extend(str(item) for item in guide.get("core_rules") or [])
            parts.extend(str(item) for item in guide.get("recommended_routes") or [])
            parts.append(str(guide.get("source_excerpt") or ""))
        return "\n".join(parts)

    @staticmethod
    def _current_level(snapshot: Mapping[str, Any]) -> int | None:
        value = _number((snapshot.get("character") or {}).get("level"))
        return int(value) if value is not None else None

    @staticmethod
    def _weapon_damage(snapshot: Mapping[str, Any]) -> float | None:
        weapon = next(
            (row for row in snapshot.get("equipment") or [] if str(row.get("slot") or "") == "武器"),
            None,
        )
        if not weapon:
            return None
        return _number(weapon.get("damage_stat") or weapon.get("damage"))

    @staticmethod
    def _rune_count(snapshot: Mapping[str, Any], combination: str) -> int:
        return sum(
            1 for row in snapshot.get("equipment") or []
            if combination and combination in str(row.get("rune_combination") or "")
        )

    def _history(self, account_id: int) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for header in reversed(self.repository.list_snapshots(int(account_id))[:12]):
            snapshot = self.repository.get_snapshot(int(account_id), int(header["snapshot_id"])) or {}
            rows.append(
                {
                    "snapshot_id": int(header["snapshot_id"]),
                    "date": str(header.get("confirmed_at") or header.get("created_at") or "")[:10],
                    "level": self._current_level(snapshot),
                    "attack_cultivation": _number(
                        (snapshot.get("cultivation") or {}).get("attack_cultivation")
                    ),
                    "weapon_damage": self._weapon_damage(snapshot),
                    "pet_count": len(snapshot.get("pets") or []),
                }
            )
        return rows

    def build(self, group_id: int) -> dict[str, Any]:
        group = self.repository.get_group(int(group_id)) or {}
        accounts = self.repository.list_accounts(int(group_id))
        snapshots = {
            int(account["account_id"]): self.repository.get_latest_snapshot(int(account["account_id"])) or {}
            for account in accounts
        }
        current_levels = [
            level for snapshot in snapshots.values()
            if (level := self._current_level(snapshot)) is not None
        ]
        current_team_level = Counter(current_levels).most_common(1)[0][0] if current_levels else None
        explicit_target = self._explicit_level_goal(group)
        target_level = explicit_target or (
            current_team_level if current_team_level in MAINSTREAM_LEVELS else None
        )
        guides: list[dict[str, Any]] = []
        if self.level_strategy_repository is not None:
            self.level_strategy_repository.synchronize()
            guide_level = target_level or current_team_level
            if guide_level in MAINSTREAM_LEVELS:
                guides = self.level_strategy_repository.relevant_guides(
                    int(guide_level), "成长路线 装备 宝宝 修炼 符石 宝石", limit=8
                )
        guide_text = self._guide_text(guides)
        user_text = "\n".join(
            str(group.get(key) or "") for key in ("notes", "game_mode")
        )
        target_text = user_text + "\n" + guide_text
        weapon_target = _goal_number(
            target_text,
            (r"(?:武器)?伤害(?:目标|达到|至少|不低于)?\s*[:：]?\s*(\d+(?:\.\d+)?)",),
        )
        attack_target = _goal_number(
            target_text,
            (r"攻(?:击)?修(?:炼)?(?:目标|达到|至少|提升到)?\s*[:：]?\s*(\d+(?:\.\d+)?)",),
        )
        rune_match = re.search(r"(行云流水|其他符石组合)\D{0,12}(\d+)\s*(?:件|个|套)", target_text)
        rune_name = rune_match.group(1) if rune_match else ""
        rune_target = float(rune_match.group(2)) if rune_match else None
        pet_match = re.search(r"目标\s*[:：]?\s*(?:109)?(任务法宠|任务攻宠|须弥|血宠|耐攻)", target_text)
        pet_target = pet_match.group(1) if pet_match else ""

        routes: list[dict[str, Any]] = []
        for account in sorted(accounts, key=lambda row: int(row.get("slot_no") or 0)):
            account_id = int(account["account_id"])
            snapshot = snapshots[account_id]
            auxiliary = str(account.get("account_type") or "") != "参战账号"
            current_level = self._current_level(snapshot)
            level_remaining = (
                max(0, int(target_level) - int(current_level))
                if target_level is not None and current_level is not None else None
            )
            attack_current = _number(
                (snapshot.get("cultivation") or {}).get("attack_cultivation")
            )
            damage_current = self._weapon_damage(snapshot)
            pets = list(snapshot.get("pets") or [])
            primary_pet = pets[0] if pets else {}
            purpose = " ".join(
                str(primary_pet.get(key) or "")
                for key in ("pet_name", "pet_type", "purpose", "skills_summary")
            )
            pet_status = (
                "目标调整中" if not pet_target
                else ("已完成" if pet_target in purpose else ("进行中" if pets else "未开始"))
            )
            rune_current = self._rune_count(snapshot, rune_name)
            priorities: list[str] = []
            if auxiliary:
                priorities.append("仅跟踪摆摊、仓库和变现，不生成战斗成长路线")
            else:
                if level_remaining:
                    priorities.append(f"等级距{target_level}还差{level_remaining}级")
                if attack_target is not None and (attack_current is None or attack_current < attack_target):
                    priorities.append(
                        f"攻修{attack_current:g}/{attack_target:g}" if attack_current is not None
                        else f"攻修当前未记录/目标{attack_target:g}"
                    )
                if weapon_target is not None and (damage_current is None or damage_current < weapon_target):
                    priorities.append(
                        f"武器伤害{damage_current:g}/{weapon_target:g}" if damage_current is not None
                        else f"武器伤害当前未记录/目标{weapon_target:g}"
                    )
                if pet_target and pet_status != "已完成":
                    priorities.append(f"宝宝目标{pet_target}尚未完成")
                if rune_target is not None and rune_current < rune_target:
                    priorities.append(f"{rune_name}{rune_current}/{int(rune_target)}")
                if not priorities:
                    priorities.append("当前没有具备依据的确定缺口，等待补充目标或已审核攻略")
            routes.append(
                {
                    "account_id": account_id, "slot_no": int(account.get("slot_no") or 0),
                    "character_name": str(account.get("character_name") or ""),
                    "auxiliary": auxiliary,
                    "level": {"current": current_level, "target": target_level,
                              "remaining": level_remaining, "status": _status(current_level, target_level)},
                    "cultivation": {"current": attack_current, "target": attack_target,
                                    "remaining": (max(0.0, attack_target - attack_current)
                                                  if attack_target is not None and attack_current is not None else None),
                                    "status": _status(attack_current, attack_target)},
                    "equipment": {"current_weapon_damage": damage_current, "target_weapon_damage": weapon_target,
                                  "remaining": (max(0.0, weapon_target - damage_current)
                                                if weapon_target is not None and damage_current is not None else None),
                                  "status": _status(damage_current, weapon_target)},
                    "pet": {"current": str(primary_pet.get("pet_name") or "未记录"),
                            "target": pet_target or "待确认", "status": pet_status},
                    "rune": {"name": rune_name or "待确认", "current": rune_current,
                             "target": rune_target, "status": _status(float(rune_current), rune_target)},
                    "priorities": priorities[:3], "history": self._history(account_id),
                }
            )

        current_text = str(current_team_level) if current_team_level is not None else "未记录"
        target_text_display = (
            f"{target_level}五开" if explicit_target else
            (f"维持{target_level}成熟生态" if target_level else "待用户确认")
        )
        team_remaining = (
            max(0, int(target_level) - int(current_team_level))
            if target_level is not None and current_team_level is not None else None
        )
        focuses = [
            f"{row['slot_no']}号：{item}"
            for row in routes if not row["auxiliary"]
            for item in row["priorities"][:1]
        ][:3]
        guide_fit_gaps: list[dict[str, Any]] = []
        if self.guide_adaptation_provider is not None:
            guide_fit_gaps = self.guide_adaptation_provider.cached_growth_gaps(
                int(group_id), limit=3
            )
            for row in guide_fit_gaps:
                item = f"攻略适配：{row.get('gap')}"
                if item not in focuses:
                    focuses.append(item)
            focuses = focuses[:3]
        source_documents = [
            {"document_id": row.get("document_id"), "title": row.get("title")}
            for row in guides
        ]
        signature_payload = {
            "snapshots": [snapshot.get("snapshot_id") for snapshot in snapshots.values()],
            "group_updated_at": group.get("updated_at"),
            "documents": source_documents,
        }
        return {
            "group_id": int(group_id), "current_team_level": current_team_level,
            "target_level": target_level, "target_label": target_text_display,
            "goal_source": "用户五开目标" if explicit_target else "当前成熟生态（未设置跨级目标）",
            "level_progress": f"{current_text}/{target_level}" if target_level else f"{current_text}/待确认",
            "level_remaining": team_remaining,
            "status": _status(_number(current_team_level), _number(target_level)),
            "one_month": focuses[0] if focuses else "先补充可验证目标，不生成无依据路线",
            "three_months": "、".join(focuses[1:3]) or "按最新事实持续重算装备、宝宝与修炼缺口",
            "long_term": f"围绕{target_text_display}控制游戏币现金流和账号出售完整度",
            "focuses": focuses, "account_routes": routes,
            "guide_fit_gaps": guide_fit_gaps,
            "source_documents": source_documents,
            "source_signature": hashlib.sha256(
                json.dumps(signature_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest(),
        }


def format_home_growth_route(payload: Mapping[str, Any]) -> str:
    remaining = payload.get("level_remaining")
    remaining_text = "目标待确认" if remaining is None else f"剩余{int(remaining)}级"
    focuses = list(payload.get("focuses") or [])
    return (
        f"当前目标：{payload.get('target_label') or '待确认'}\n"
        f"等级进度：{payload.get('level_progress') or '未记录'}（{remaining_text}｜{payload.get('status')}）\n"
        f"近1个月：{payload.get('one_month')}\n"
        f"未来3个月：{payload.get('three_months')}\n"
        "近期重点：\n" + ("\n".join(f"{i}. {item}" for i, item in enumerate(focuses, 1))
                           if focuses else "没有具备依据的确定缺口")
    )


def format_account_growth_route(payload: Mapping[str, Any]) -> str:
    level = payload.get("level") or {}
    cultivation = payload.get("cultivation") or {}
    equipment = payload.get("equipment") or {}
    pet = payload.get("pet") or {}
    rune = payload.get("rune") or {}
    if payload.get("auxiliary"):
        return "个人成长路线：辅助/摆摊账号\n仅跟踪仓库资产、摆摊和变现，不参与战斗培养。"
    return (
        "个人成长路线（动态）\n"
        f"等级：{level.get('current') or '未记录'}/{level.get('target') or '待确认'}｜{level.get('status')}\n"
        f"攻修：{cultivation.get('current') if cultivation.get('current') is not None else '未记录'}"
        f"/{cultivation.get('target') if cultivation.get('target') is not None else '待确认'}｜{cultivation.get('status')}\n"
        f"武器伤害：{equipment.get('current_weapon_damage') if equipment.get('current_weapon_damage') is not None else '未记录'}"
        f"/{equipment.get('target_weapon_damage') if equipment.get('target_weapon_damage') is not None else '待确认'}｜{equipment.get('status')}\n"
        f"宝宝：{pet.get('current')} → {pet.get('target')}｜{pet.get('status')}\n"
        f"符石：{rune.get('name')} {rune.get('current')}/{rune.get('target') if rune.get('target') is not None else '待确认'}｜{rune.get('status')}\n"
        "剩余缺口：" + "；".join(payload.get("priorities") or ["待确认"])
    )
