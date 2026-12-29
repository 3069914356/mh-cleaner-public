from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping


CHINA_PRACTICAL_DECISION_PROFILE_VERSION = "CHINA_PRACTICAL_DECISION_PROFILE_V5_1"
CHINA_USER_DECISION_PROFILE_VERSION = CHINA_PRACTICAL_DECISION_PROFILE_VERSION
_PROFILE_RESOURCE = Path(__file__).with_name("china_practical_decision_profile_v51.json")


def _load_compiled_profile(path: Path = _PROFILE_RESOURCE) -> dict[str, Any]:
    """Load the immutable, source-traceable decision profile resource."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if str(payload.get("version") or "") != CHINA_PRACTICAL_DECISION_PROFILE_VERSION:
        raise ValueError("中国用户务实决策模型版本不匹配")
    sources = list(payload.get("sources") or [])
    rules = list(payload.get("core_principles") or [])
    if len(sources) < 2 or len(rules) != 7:
        raise ValueError("中国用户务实决策模型来源或核心规则不完整")
    if bool((payload.get("scope") or {}).get("regional_persona_enabled")):
        raise ValueError("正式决策模型禁止启用地域人格")
    return payload


@dataclass(frozen=True)
class ChinaPracticalDecisionProfile:
    """Source-derived decision and expression policy, never a fact store."""

    version: str = CHINA_PRACTICAL_DECISION_PROFILE_VERSION
    resource_path: Path = field(default=_PROFILE_RESOURCE, repr=False, compare=False)

    def _profile(self) -> dict[str, Any]:
        return _load_compiled_profile(self.resource_path)

    @property
    def source_signature(self) -> str:
        payload = self._profile()
        material = {
            "version": payload.get("version"),
            "sources": [
                (row.get("file_name"), row.get("sha256"))
                for row in payload.get("sources") or []
            ],
            "rules": [row.get("rule_id") for row in payload.get("core_principles") or []],
        }
        return hashlib.sha256(
            json.dumps(material, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _objective(question: str, strategic_goal: str) -> str:
        text = str(question or "")
        if any(token in text for token in ("赚钱", "收益", "摆摊", "变现", "回本")):
            return "赚钱与现金流"
        if any(token in text for token in ("养老", "长期自用", "轻松", "稳定")):
            return "长期自用与稳定"
        if any(token in text for token in ("挑战", "天罡", "地煞", "难度", "PK")):
            return "挑战玩法"
        if str(strategic_goal or "").upper() == "SELL_GROWTH":
            return "效率提升与养号出售"
        return "效率提升"

    def build(
        self,
        *,
        question: str,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        current = dict(context or {})
        compiled = self._profile()
        goal = str(
            current.get("strategic_goal")
            or (current.get("group") or {}).get("strategic_goal")
            or ""
        )
        game_coin = dict(current.get("game_coin_cycle") or {})
        confirmed_profile = dict(current.get("confirmed_user_profile") or {})
        preferences = [
            {
                "category": row.get("category"),
                "preference": row.get("preference"),
                "confidence": row.get("confidence"),
            }
            for row in confirmed_profile.get("profiles") or []
            if str(row.get("status") or "ACTIVE") == "ACTIVE"
        ][:8]
        decision_style_context = {
            "profile_name": compiled.get("profile_name"),
            "version": compiled.get("version"),
            "source_signature": self.source_signature,
            "source_files": [
                {
                    "source_id": row.get("source_id"),
                    "file_name": row.get("file_name"),
                    "source_author": row.get("source_author"),
                    "sha256": row.get("sha256"),
                    "read_only": bool(row.get("read_only")),
                }
                for row in compiled.get("sources") or []
            ],
            "principles": [
                {
                    "rule_id": row.get("rule_id"),
                    "name": row.get("name"),
                    "instruction": row.get("instruction"),
                    "source_refs": list(row.get("source_refs") or []),
                }
                for row in compiled.get("core_principles") or []
            ],
            "expression_rules": list(
                (compiled.get("expression_style") or {}).get("rules") or []
            ),
            "scenario_rules": list(compiled.get("game_scenarios") or []),
            "confirmed_user_preferences": preferences,
            "preference_scope": "只影响建议排序、方案选择、表达方式和提醒优先级",
            "protected_facts": list(
                (compiled.get("scope") or {}).get("must_not_affect") or []
            ),
            "regional_persona_enabled": False,
        }
        return {
            "version": self.version,
            "profile_name": compiled.get("profile_name"),
            "source_count": len(compiled.get("sources") or []),
            "rule_count": len(compiled.get("core_principles") or []),
            "source_signature": self.source_signature,
            "recognized_objective": self._objective(question, goal),
            "execution_constraints": {
                "funding": game_coin.get("default_cash_policy")
                or "游戏币自循环，人民币方案非优先",
                "resources": "只使用已确认的游戏币、储备金、仓库可变现资产与日常产出",
                "time_and_difficulty": "明确时间、操作难度和资料缺口；不只给理论最优解",
            },
            "decision_order": [
                "现实可执行",
                "性价比",
                "当前与一个月",
                "三个月与长期",
                "风险和机会成本",
                "备用方案",
            ],
            "required_priority": ["第一步", "第二步", "第三步", "暂不建议"],
            "fact_boundary": ["已知事实", "攻略经验", "分析推测"],
            "decision_style_context": decision_style_context,
            "no_fabrication": True,
        }

    def system_prompt(self, profile: Mapping[str, Any]) -> str:
        objective = str(profile.get("recognized_objective") or "效率提升")
        funding = str(
            (profile.get("execution_constraints") or {}).get("funding")
            or "游戏币自循环"
        )
        style = dict(profile.get("decision_style_context") or {})
        principles = "；".join(
            f"{row.get('name')}：{row.get('instruction')}"
            for row in style.get("principles") or []
        )
        user_preferences = "；".join(
            str(row.get("preference") or "")
            for row in style.get("confirmed_user_preferences") or []
            if row.get("preference")
        ) or "无已确认的额外偏好"
        return (
            f"\n\n【{self.version}｜与模型供应商无关】\n"
            "本层来自用户提供的马维斯、豆包思维规则文档，只影响建议排序、方案选择、"
            "表达方式和风险提醒；绝不修改账号事实、装备属性、公式、官方规则和价格数据。\n"
            f"本题先识别用户目标：{objective}。资金约束：{funding}。\n"
            f"务实决策原则：{principles}\n"
            f"已确认用户偏好：{user_preferences}。偏好只能调整排序，不能改变事实或计算。\n"
            "回答必须现实可执行，结合已有资源、预算、时间与操作难度；优先性价比，"
            "不得只给理论最佳方案。按当前、一个月、三个月、长期四个时间层说明，"
            "同时写明风险、机会成本和备用方案。必须明确第一步、第二步、第三步和暂不做什么。"
            "涉及购买、交易、投资或打书时必须先给风险和资金保留方案，禁止赌博式投入和梭哈。"
            "结论先行，语言直接、少空话、给实用建议；不使用地域人格或方言标签。"
            "把已知事实、已审核攻略经验、分析推测分开；资料不足就明确缺口，禁止编造。"
        )


ChinaUserDecisionProfile = ChinaPracticalDecisionProfile
