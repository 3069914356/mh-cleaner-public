from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from .account_diagnostics import diagnose_account
from .analysis_repository import AnalysisRepository
from .daily_decision import is_combat_account
from .repository import GrowthRepository, ValidationError


FIELD_LABELS = {
    "level": "等级", "sect": "门派", "hp": "气血", "mp": "魔法",
    "damage": "伤害", "spell_damage": "法伤", "defense": "防御",
    "spell_defense": "法防", "speed": "速度", "item_level": "装备等级",
    "hit": "命中", "damage_stat": "装备伤害", "defense_stat": "装备防御",
    "hp_stat": "装备气血", "mp_stat": "装备魔法", "spirit_stat": "灵力",
    "speed_stat": "装备速度", "spell_damage_stat": "装备法伤",
    "gem_level": "宝石等级", "rune_socket_count": "开孔数",
    "pet_level": "宝宝等级", "growth": "成长", "attack_qualification": "攻击资质",
    "defense_qualification": "防御资质", "health_qualification": "体力资质",
    "mana_qualification": "法力资质", "speed_qualification": "速度资质",
    "skill_count": "技能数量", "skills": "技能名称",
    "attack_cultivation": "攻修", "spell_cultivation": "法修",
    "defense_cultivation": "防修", "resistance_cultivation": "抗法修",
    "pet_attack_cultivation": "宝宝攻修", "pet_spell_cultivation": "宝宝法修",
    "pet_defense_cultivation": "宝宝防修", "pet_resistance_cultivation": "宝宝抗法修",
}


def _compact(text: Any) -> str:
    return re.sub(r"[\s，。；、：:（）()]+", "", str(text or "")).lower()


def scheme_progress(scheme: Mapping[str, Any]) -> dict[str, Any]:
    items = list(scheme.get("procurement_items") or [])
    required = sum(float(item.get("required_quantity") or 0) for item in items)
    purchased = sum(
        min(
            float(item.get("purchased_quantity") or 0),
            float(item.get("required_quantity") or 0),
        )
        for item in items
        if str(item.get("status") or "") != "CANCELLED"
    )
    remaining_items = []
    for item in items:
        if str(item.get("status") or "") == "CANCELLED":
            continue
        remaining = max(
            0.0,
            float(item.get("required_quantity") or 0)
            - float(item.get("purchased_quantity") or 0),
        )
        if remaining:
            remaining_items.append({**dict(item), "remaining_quantity": remaining})
    percent = 100 if not items and scheme.get("status") == "COMPLETED" else (
        round(purchased * 100 / required) if required else 0
    )
    return {
        "percent": max(0, min(100, percent)),
        "required_quantity": required,
        "purchased_quantity": purchased,
        "remaining_items": remaining_items,
        "completed_items": sum(
            str(item.get("status") or "") == "COMPLETED" for item in items
        ),
        "item_count": len(items),
    }


class ImprovementSchemeService:
    """Advisory plan tracking that never mutates account facts or assets."""

    FEEDBACK_PATTERN = re.compile(
        r"(?:已经|已|又)?(?:买|购买|补|入手)(?:了)?\s*"
        r"(?P<quantity>\d+(?:\.\d+)?)\s*"
        r"(?:个|颗|件|只|本|块|套)?\s*"
        r"(?P<item>[^，。；\n]+)",
        re.IGNORECASE,
    )

    def __init__(
        self,
        analysis_repository: AnalysisRepository,
        account_repository: GrowthRepository | None = None,
    ):
        self.analysis_repository = analysis_repository
        self.account_repository = account_repository

    def create(
        self,
        payload: Mapping[str, Any],
        procurement_items: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        return self.analysis_repository.add_improvement_scheme(
            payload, procurement_items
        )

    def list_current(self, group_id: int) -> list[dict[str, Any]]:
        return self.analysis_repository.list_improvement_schemes(
            int(group_id), statuses=("ACTIVE", "DRAFT", "PAUSED"), limit=100
        )

    def current_summary(self, group_id: int) -> dict[str, Any]:
        schemes = self.list_current(int(group_id))
        current = next(
            (item for item in schemes if item.get("status") == "ACTIVE"),
            schemes[0] if schemes else None,
        )
        return {
            "current": current,
            "progress": scheme_progress(current or {}),
            "active_count": sum(item.get("status") == "ACTIVE" for item in schemes),
            "open_count": len(schemes),
        }

    def parse_feedback(self, text: str) -> dict[str, Any] | None:
        match = self.FEEDBACK_PATTERN.search(str(text or ""))
        if not match:
            return None
        item_text = re.sub(
            r"(?:已经|已)?(?:买|购买|补|入手|到手|完成|了)+$",
            "",
            match.group("item").strip(),
        ).strip()
        if not item_text:
            return None
        return {
            "quantity": float(match.group("quantity")),
            "item_text": item_text,
        }

    def apply_progress_feedback(
        self, group_id: int | None, text: str
    ) -> dict[str, Any] | None:
        if group_id is None:
            return None
        parsed = self.parse_feedback(text)
        if parsed is None:
            return None
        needle = _compact(parsed["item_text"])
        candidates: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
        for scheme in self.list_current(int(group_id)):
            for item in scheme.get("procurement_items") or []:
                if item.get("status") in {"COMPLETED", "CANCELLED"}:
                    continue
                name = _compact(item.get("item_name"))
                spec = _compact(item.get("target_spec"))
                if not name:
                    continue
                if name in needle or needle in name:
                    score = 100 + len(name)
                elif name in spec + needle or any(
                    token and token in needle for token in (name, spec)
                ):
                    score = 50 + len(name)
                else:
                    continue
                candidates.append((score, scheme, dict(item)))
        if not candidates:
            return None
        _, scheme, item = max(candidates, key=lambda row: row[0])
        updated = self.analysis_repository.update_improvement_procurement(
            int(item["procurement_item_id"]),
            quantity_delta=float(parsed["quantity"]),
            note=f"用户反馈：{text.strip()}",
        )
        updated_item = next(
            row for row in updated.get("procurement_items") or []
            if int(row["procurement_item_id"]) == int(item["procurement_item_id"])
        )
        return {
            "scheme": updated,
            "item": updated_item,
            "progress": scheme_progress(updated),
            "quantity_delta": float(parsed["quantity"]),
        }

    def diagnose_group(self, group_id: int) -> dict[str, Any]:
        if self.account_repository is None:
            raise ValidationError("账号资料服务尚未连接")
        accounts = self.account_repository.list_accounts(int(group_id))
        details: list[dict[str, Any]] = []
        combat_details: list[dict[str, Any]] = []
        for account in accounts:
            snapshot = self.account_repository.get_latest_snapshot(
                int(account["account_id"])
            )
            diagnostic = diagnose_account(account, snapshot)
            person_missing = [
                FIELD_LABELS.get(field, field)
                for field in (diagnostic.get("person") or {}).get("missing_fields") or []
            ]
            equipment_missing = []
            for item in (diagnostic.get("equipment") or {}).get("details") or []:
                labels = [
                    FIELD_LABELS.get(field, field)
                    for field in item.get("missing_fields") or []
                ]
                if labels:
                    equipment_missing.append(
                        f"{item.get('slot') or '装备'}缺{'/'.join(labels[:3])}"
                    )
            pet_missing = []
            for item in (diagnostic.get("pets") or {}).get("details") or []:
                labels = [
                    FIELD_LABELS.get(field, field)
                    for field in item.get("missing_fields") or []
                ]
                if labels:
                    pet_missing.append(
                        f"{item.get('pet_name') or '宝宝'}缺{'/'.join(labels[:3])}"
                    )
            cultivation_missing = [
                FIELD_LABELS.get(field, field)
                for field in (diagnostic.get("cultivation") or {}).get("missing_fields") or []
            ]
            row = {
                **diagnostic,
                "account_type": account.get("account_type") or "参战账号",
                "person_missing_labels": person_missing,
                "equipment_missing_labels": equipment_missing,
                "pet_missing_labels": pet_missing,
                "cultivation_missing_labels": cultivation_missing,
            }
            details.append(row)
            # Reuse the established compatibility rule: legacy rows may still
            # say 参战账号 while their position clearly says 辅助/摆摊/仓库.
            if is_combat_account(account):
                combat_details.append(row)
        ranked = sorted(
            combat_details,
            key=lambda item: (float(item.get("ai_readable_percent") or 0), item.get("slot_no") or 99),
        )
        if not combat_details:
            stage = "尚无参战账号资料"
        elif all(item.get("snapshot_id") for item in combat_details):
            average = sum(float(item.get("ai_readable_percent") or 0) for item in combat_details) / len(combat_details)
            stage = "数据化养号期" if average >= 60 else "资料补全与基线确认期"
        else:
            stage = "账号事实建立期"
        weakest = ranked[0] if ranked else None
        largest_gap = "当前没有可诊断的参战账号"
        if weakest:
            missing_groups = (
                weakest["person_missing_labels"]
                + weakest["equipment_missing_labels"]
                + weakest["pet_missing_labels"]
                + weakest["cultivation_missing_labels"]
            )
            largest_gap = (
                f"{weakest.get('slot_no')}号 {weakest.get('character_name')}："
                + ("、".join(missing_groups[:3]) or "已知字段仍需顾问横向比较")
            )
        return {
            "stage": stage,
            "largest_gap": largest_gap,
            "priority": (
                "先补齐影响装备、宝宝和修炼比较的数字，再确定投入顺序"
                if weakest and float(weakest.get("ai_readable_percent") or 0) < 75
                else "对参战账号做横向投入产出比较"
            ),
            "expected_benefit": "没有已确认差值和价格样本，暂不量化收益",
            "accounts": details,
            "combat_accounts": combat_details,
        }
