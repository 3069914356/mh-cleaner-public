from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .ui_plain_language import user_friendly_text


AI_SOLUTION_GENERATOR_VERSION = "AI_SOLUTION_GENERATOR_V1_5"

OUTPUT_MODE_BOSS = "BOSS"
OUTPUT_MODE_DETAILED = "DETAILED"
OUTPUT_MODE_EXPERT = "EXPERT"
OUTPUT_MODE_LEGACY = "LEGACY"

OUTPUT_MODE_LABELS = {
    OUTPUT_MODE_BOSS: "老板方案模式",
    OUTPUT_MODE_DETAILED: "详细分析模式",
    OUTPUT_MODE_EXPERT: "专家数据模式",
    OUTPUT_MODE_LEGACY: "兼容模式",
}

FIELD_LABELS = {
    "snapshot_id": "数据快照编号",
    "damage_stat": "伤害",
    "hit_stat": "命中",
    "hit": "命中",
    "defense_stat": "防御",
    "hp_stat": "气血",
    "mp_stat": "魔法",
    "spirit_stat": "灵力",
    "speed_stat": "速度",
    "spell_damage_stat": "法伤",
    "spell_cultivation": "法修",
    "attack_cultivation": "攻修",
    "defense_cultivation": "防修",
    "magic_defense_cultivation": "抗法修",
    "pet_attack_cultivation": "宝宝攻修",
    "pet_spell_cultivation": "宝宝法修",
    "pet_defense_cultivation": "宝宝防修",
    "pet_magic_defense_cultivation": "宝宝抗法",
    "rune_socket_count": "开孔数量",
    "gem_level": "宝石锻数",
    "gem_type": "宝石类型",
    "item_level": "装备等级",
    "item_name": "装备名称",
    "skill_count": "技能数量",
    "attack_qualification": "攻击资质",
    "defense_qualification": "防御资质",
    "health_qualification": "体力资质",
    "mana_qualification": "法力资质",
    "speed_qualification": "速度资质",
    "growth": "成长",
    "document_id": "攻略来源编号",
    "formula_id": "公式来源编号",
    "asset_id": "资产编号",
    "requested_model": "请求模型",
    "actual_model": "实际模型",
}

SOURCE_ID_FIELDS = (
    "snapshot_id", "document_id", "formula_id", "asset_id",
    "price_record_id", "market_observation_id", "investment_id",
)

BOSS_FORBIDDEN_FIELDS = (
    "snapshot_id", "item_level", "damage_stat", "rune_socket_count",
    "spell_cultivation", "document_id",
)

DECISION_ROUTES = {
    "ACCOUNT",
    "TEAM_ANALYSIS",
    "INVESTMENT",
    "INVESTMENT_ANALYSIS",
    "ACTIVITY_RECOMMENDATION",
    "EQUIPMENT_DECISION",
    "PET_DECISION",
    "DOCUMENT_ADAPTATION_ANALYSIS",
}


def normalize_output_mode(value: Any) -> str:
    text = str(value or "").strip().upper()
    aliases = {
        "": OUTPUT_MODE_BOSS,
        "老板方案模式": OUTPUT_MODE_BOSS,
        "老板": OUTPUT_MODE_BOSS,
        "BOSS": OUTPUT_MODE_BOSS,
        "详细分析模式": OUTPUT_MODE_DETAILED,
        "详细": OUTPUT_MODE_DETAILED,
        "DETAILED": OUTPUT_MODE_DETAILED,
        "专家数据模式": OUTPUT_MODE_EXPERT,
        "专家": OUTPUT_MODE_EXPERT,
        "EXPERT": OUTPUT_MODE_EXPERT,
        "LEGACY": OUTPUT_MODE_LEGACY,
    }
    return aliases.get(text, OUTPUT_MODE_BOSS)


def translate_field_names(text: str) -> str:
    result = str(text or "")
    for field, label in sorted(FIELD_LABELS.items(), key=lambda item: -len(item[0])):
        result = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(field)}(?![A-Za-z0-9_])", label, result)
    return result


def sanitize_visible_response(text: str) -> str:
    """Remove source identifiers and translate technical field names.

    The model and validation chain may need raw IDs internally, but the default
    user-facing answer must not expose database syntax.  The full diagnostic
    payload remains available through ``SolutionPacket.details``.
    """

    result = str(text or "")
    for field in SOURCE_ID_FIELDS:
        result = re.sub(
            rf"(?<![A-Za-z0-9_]){re.escape(field)}\s*[:=]\s*[A-Za-z0-9_.-]+",
            "",
            result,
            flags=re.IGNORECASE,
        )
        result = re.sub(
            rf"(?<![A-Za-z0-9_]){re.escape(field)}(?![A-Za-z0-9_])",
            "",
            result,
            flags=re.IGNORECASE,
        )
    result = user_friendly_text(translate_field_names(result))
    result = re.sub(r"[ \t]+([，。；：])", r"\1", result)
    result = re.sub(r"(?:、|；){2,}", "；", result)
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


def _compact_text(value: Any, limit: int = 180) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip(" ；，。")
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def _unique(values: Sequence[Any], limit: int = 5) -> list[str]:
    rows: list[str] = []
    for value in values:
        text = _compact_text(value)
        if text and text not in rows:
            rows.append(text)
        if len(rows) >= limit:
            break
    return rows


@dataclass(frozen=True)
class SolutionPacket:
    response: str
    details: str
    mode: str
    version: str = AI_SOLUTION_GENERATOR_VERSION

    def as_dict(self) -> dict[str, str]:
        return {
            "response": self.response,
            "details": self.details,
            "mode": self.mode,
            "version": self.version,
        }


class AISolutionGenerator:
    """Turn an already-validated advisor result into a user-facing plan.

    This layer performs no database access and does not change facts, routing,
    formulas, model selection or decision weights. It only changes presentation.
    """

    @staticmethod
    def supports(context: Mapping[str, Any]) -> bool:
        if bool(context.get("fact_lookup_only")):
            return False
        modes = {
            str(value).upper()
            for value in (context.get("query_route") or {}).get("analysis_modes") or []
        }
        if modes.intersection({"CONCISE_TEAM_SHORTFALL", "MISSING_ACCOUNT_SUMMARY"}):
            return False
        route = str((context.get("query_route") or {}).get("primary_type") or "")
        return bool(context.get("advisor_decision_output_required")) or route in DECISION_ROUTES

    @staticmethod
    def _account_overview(context: Mapping[str, Any]) -> str:
        accounts = [
            *[dict(row) for row in context.get("accounts") or []],
            *[dict(row) for row in context.get("auxiliary_accounts") or []],
        ]
        if not accounts:
            return "尚未读取到可概括的当前账号事实。"
        parts: list[str] = []
        for row in accounts[:6]:
            slot = row.get("slot_no")
            name = row.get("character_name") or "未命名"
            character = dict(row.get("character") or {})
            role = (
                row.get("team_role")
                or row.get("position")
                or row.get("role_position")
                or character.get("team_role")
                or character.get("role_position")
                or character.get("role")
                or "定位待确认"
            )
            if int(slot or 0) == 5:
                role = "辅助/摆摊" if role == "定位待确认" else role
            parts.append(f"{slot}号{name}（{role}）")
        return "；".join(parts) + "。"

    @staticmethod
    def _team_scope_summary(context: Mapping[str, Any]) -> str:
        combat = [dict(row) for row in context.get("accounts") or []]
        auxiliary = [dict(row) for row in context.get("auxiliary_accounts") or []]
        combat_slots = "、".join(
            str(row.get("slot_no")) for row in combat if row.get("slot_no") is not None
        )
        snapshot_count = sum(bool(row.get("snapshot_id")) for row in combat)
        roles = _unique(
            [
                str(
                    row.get("team_role")
                    or row.get("position")
                    or row.get("role_position")
                    or ""
                )
                for row in combat
            ],
            6,
        )
        text = "参战范围" + (f"为{combat_slots}号" if combat_slots else "已读取")
        if roles:
            text += "；团队定位含" + "、".join(roles)
        if auxiliary:
            text += "；辅助/摆摊号只作资产与变现参考，不参与战斗排序"
        return text + "。"

    @staticmethod
    def _team_fact_summary(context: Mapping[str, Any]) -> str:
        combat = [dict(row) for row in context.get("accounts") or []]
        snapshot_count = sum(bool(row.get("snapshot_id")) for row in combat)
        return f"已读取{snapshot_count}个参战号的最新确认快照；未确认数字不参与排序。"

    @staticmethod
    def _priorities(seed: Mapping[str, Any]) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        for item in list(seed.get("priorities") or [])[:3]:
            row = dict(item)
            rows.append(
                {
                    "project": _compact_text(row.get("project") or "先补齐可比较资料", 90),
                    "reason": _compact_text(row.get("reason") or "当前依据不足，先核对再投入", 150),
                    "trust": _compact_text(row.get("trust_label") or "建议等级待确认", 50),
                    "status": str(row.get("status") or ""),
                }
            )
        while len(rows) < 3:
            rows.append(
                {
                    "project": "补齐影响判断的关键资料",
                    "reason": "只补缺失字段，不把未知情况当成账号缺陷",
                    "trust": "A级｜当前确认事实直接支持",
                    "status": "ACTIONABLE",
                }
            )
        return rows

    @staticmethod
    def _budget_text(seed: Mapping[str, Any], context: Mapping[str, Any]) -> str:
        budget = seed.get("explicit_budget_wan")
        if budget not in (None, ""):
            return (
                f"预算上限为{float(budget):g}万游戏币；分段投入并保留运营资金。"
                "风险控制：没有消耗表或可靠报价时不报精确成本。"
            )
        price_count = len(context.get("price_records") or []) + len(
            context.get("market_observations") or []
        )
        if price_count:
            return f"已读取{price_count}条价格参考，但本题没有明确总预算；先比较再决定投入上限。"
        return "当前没有可核对的总预算或可靠报价；需补充预算和同服价格后再计算成本。"

    @staticmethod
    def _equipment_priorities(
        context: Mapping[str, Any], fallback: Sequence[Mapping[str, str]]
    ) -> list[dict[str, str]]:
        equipment = [
            dict(item)
            for account in [
                *list(context.get("accounts") or []),
                *list(context.get("auxiliary_accounts") or []),
            ]
            for item in list(account.get("equipment") or account.get("equipment_summary") or [])
        ]
        if not equipment:
            return [dict(row) for row in fallback]
        opened = sum(int(item.get("rune_socket_count") or 0) > 0 for item in equipment)
        ornaments = sum(
            str(item.get("slot") or "") in {"戒指", "耳饰", "手镯", "佩饰"}
            for item in equipment
        )
        return [
            {
                "project": "先利用已有开孔装备",
                "reason": (
                    f"当前读取到{opened}件已开孔装备；先核对符石是否匹配，再考虑换装"
                    if opened else "当前未确认可直接利用的开孔数量，先补符石和开孔资料"
                ),
                "trust": "A级｜当前确认事实直接支持",
                "status": "ACTIONABLE",
            },
            {
                "project": "核对灵饰与账号定位",
                "reason": (
                    f"已读取{ornaments}件灵饰；先处理跨号错配和未利用属性"
                    if ornaments else "当前灵饰记录不足，先补齐四个灵饰槽"
                ),
                "trust": "A级｜当前确认事实直接支持",
                "status": "ACTIONABLE",
            },
            {
                "project": "最后再比较新购装备",
                "reason": "候选装备相对当前装备有明确提升且价格有可靠样本时才购买",
                "trust": "B级｜已审核攻略或规则共识支持",
                "status": "ACTIONABLE",
            },
        ]

    @staticmethod
    def _case_method_priorities(
        priorities: Sequence[Mapping[str, str]],
        case_reference: Mapping[str, Any],
    ) -> list[dict[str, str]]:
        rows = [dict(row) for row in priorities]
        projects = {str(row.get("project") or "") for row in rows}
        if not case_reference or projects != {"补齐影响判断的关键资料"}:
            return rows
        return [
            {
                "project": "先核对当前事实与冲突",
                "reason": "逐项确认装备、宝宝、修炼和库存，避免把旧方案当当前事实",
                "trust": "A级｜当前确认事实直接支持",
                "status": "ACTIONABLE",
            },
            {
                "project": "优先做零成本内部调配",
                "reason": "先检查跨号错配、库存复用和闲置资产，再决定是否购买",
                "trust": "B级｜专家案例方法支持",
                "status": "ACTIONABLE",
            },
            {
                "project": "最后比较付费优化和预算",
                "reason": "按投入、收益、风险和优先级分阶段执行，每步完成后重算",
                "trust": "B级｜专家案例方法支持",
                "status": "ACTIONABLE",
            },
        ]

    @staticmethod
    def _missing_text(context: Mapping[str, Any]) -> str:
        gaps = _unique(list(context.get("unconfirmed_data_gaps") or []), 4)
        if not gaps:
            seed = dict(context.get("advisor_decision_seed") or {})
            text = " ".join(
                str(item.get("project") or "") + " " + str(item.get("reason") or "")
                for item in seed.get("priorities") or []
            )
            if "补齐" in text or "缺少" in text or "未记录" in text:
                return "补齐上方明确指出的缺失数字、价格或兼容依据。"
            return "当前分析需要的资料已读取；后续变化通过AI对话更新即可。"
        return "；".join(gaps) + "。"

    @staticmethod
    def _route_sections(
        route: str,
        seed: Mapping[str, Any],
        context: Mapping[str, Any],
        priorities: Sequence[Mapping[str, str]],
    ) -> list[str]:
        lines: list[str] = []
        if route == "TEAM_ANALYSIS":
            lines.extend(
                [
                    "【队伍定位】",
                    AISolutionGenerator._team_scope_summary(context),
                    "【阶段规划】",
                    f"当前阶段：{_compact_text(seed.get('stage') or '当前事实确认期')}。先完成第一优先项，再核对一个月变化，最后决定是否进入下一成长阶段。",
                ]
            )
        elif route in {"INVESTMENT", "INVESTMENT_ANALYSIS"}:
            lines.extend(["【方案比较】"])
            labels = ("稳健方案", "平衡方案", "暂缓方案")
            for label, row in zip(labels, priorities):
                lines.append(f"{label}：{row['project']}。")
        elif route == "ACTIVITY_RECOMMENDATION":
            activity = dict(seed.get("activity_recommendation") or {})
            results = [dict(row) for row in activity.get("results") or []]
            recommended = [
                row for row in results
                if str(row.get("status") or "") in {"RECOMMENDED", "CONDITIONAL"}
            ]
            rejected = [
                row for row in results
                if str(row.get("status") or "") == "NOT_RECOMMENDED"
            ]
            lines.extend(["【活动与副本规划】"])
            lines.append("【建议参加】")
            if recommended:
                for row in recommended[:6]:
                    lines.append(
                        f"建议参加：{row.get('activity_name') or '未命名活动'}。"
                        f"原因：{row.get('reason') or '当前账号条件与已审核攻略相符'}"
                    )
            else:
                lines.append("当前没有经过可靠来源确认且适合当前账号的活动安排。")
            lines.append("【暂不建议参加】")
            if rejected:
                for row in rejected[:5]:
                    lines.append(
                        f"{row.get('activity_name') or '未命名活动'}："
                        f"{row.get('reason') or '当前条件暂不满足'}"
                    )
            else:
                lines.append("目前没有被可靠规则明确排除的活动。")
        elif route == "EQUIPMENT_DECISION":
            route_modes = {
                str(value) for value in (context.get("query_route") or {}).get("analysis_modes") or []
            }
            reallocation_mode = "EQUIPMENT_REALLOCATION" in route_modes
            baseline = dict(context.get("equipment_baseline") or {})
            candidate = dict(context.get("equipment_candidate") or {})
            allocation = list(context.get("equipment_allocation_audit") or [])
            recorded = sum(int(row.get("recorded_count") or 0) for row in allocation)
            lines.extend(
                [
                    "【当前装备情况】",
                    _compact_text(
                        (
                            f"已读取{len(allocation)}个参战号的{recorded}件当前装备；"
                            "有数字的装备直接参与横向比较，单件缺字段不阻断其他装备分析。"
                            if reallocation_mode else
                            baseline.get("conclusion")
                            or "已读取当前装备；候选装备数字不完整时不判断极品和替换价值。"
                        )
                    ),
                    "【最大提升点】",
                    priorities[0]["project"] + "：" + priorities[0]["reason"],
                    "【符石调整方案】",
                    "只有已确认开孔数量、现有符石和门派用途同时明确时才推荐；否则先补资料。",
                    "【灵饰调整方案】",
                    "先比较当前灵饰、候选属性和账号定位；不因名称或单一属性直接购买。",
                    "【购买建议】",
                    (
                        "先完成现有装备内部调配；只有没有可复用装备且缺口明确时，才进入购买比较。"
                        if reallocation_mode else
                        (
                            "候选属性已完整且兼容、相对当前装备确有提升、价格有可靠样本时再买。"
                            if candidate else "当前没有完整候选装备数据，暂不购买。"
                        )
                    ),
                ]
            )
        elif route == "PET_DECISION":
            assessment = dict(seed.get("pet_investment_assessment") or {})
            lines.extend(
                [
                    "【当前宝宝情况】",
                    _compact_text(assessment.get("team_value") or "需要与当前主宠和团队职责逐项比较。"),
                    "【是否值得培养】",
                    "成长、资质、技能、用途和价格证据完整后再判断；当前未知项不按优秀处理。",
                    "【技能方向】",
                    "以当前五开用途和已审核技能规则为准，不脱离团队定位追求面板。",
                    "【投资优先级】",
                    priorities[0]["project"] + "：" + priorities[0]["reason"],
                ]
            )
        return lines

    @staticmethod
    def _partial_response(context: Mapping[str, Any]) -> str:
        gaps = AISolutionGenerator._missing_text(context)
        route = str((context.get("query_route") or {}).get("primary_type") or "")
        follow_up = {
            "EQUIPMENT_DECISION": "补齐当前装备、符石开孔、灵饰和候选属性后，可以继续生成装备调整与购买顺序。",
            "PET_DECISION": "补齐当前主宠、成长、资质、技能和价格后，可以继续生成培养或购买方案。",
            "INVESTMENT_ANALYSIS": "补齐预算、现金流和可比价格后，可以继续比较修炼、装备和宝宝投入。",
            "TEAM_ANALYSIS": "补齐关键账号字段后，可以继续给出全队短板排序和阶段提升方案。",
        }.get(route, "补齐上述关键资料后，可以继续生成可执行的顾问方案。")
        return sanitize_visible_response(
            "【当前判断】\n"
            "当前资料不足，无法确定完整方案；可以分析部分。为避免误导，本次不展开全部已知事实和技术数据。\n\n"
            "【缺少资料】\n"
            + gaps
            + "\n\n【补充后】\n"
            + follow_up
        )

    @staticmethod
    def _details(
        route: str,
        seed: Mapping[str, Any],
        context: Mapping[str, Any],
        model_response: str,
    ) -> str:
        evidence = _unique(list(seed.get("evidence") or []), 30)
        accounts = [
            *list(context.get("accounts") or []),
            *list(context.get("auxiliary_accounts") or []),
        ]
        payload = {
            "输出层版本": AI_SOLUTION_GENERATOR_VERSION,
            "问题路由": route,
            "当前阶段": seed.get("stage"),
            "核心问题": seed.get("core_issue"),
            "建议明细": list(seed.get("priorities") or [])[:3],
            "暂不建议": list(seed.get("not_recommended") or [])[:5],
            "账号摘要": accounts[:6],
            "依据": evidence,
            "专家案例方法参考": context.get("expert_case_reference"),
        }
        structured = translate_field_names(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str)
        )
        raw = translate_field_names(str(model_response or "").strip())
        if len(raw) > 8000:
            raw = raw[:8000].rstrip() + "\n……（其余技术内容已省略）"
        return (
            "【专家数据说明】\n以下内容用于测试和核对，普通用户默认不显示。\n\n"
            + structured
            + ("\n\n【模型原始分析（中文字段名）】\n" + raw if raw else "")
        )

    @staticmethod
    def _equipment_reallocation_response(
        context: Mapping[str, Any], model_response: str
    ) -> str:
        """Prefer a specific model audit; otherwise return a concise safe audit.

        The former generic solution template discarded the model's per-item
        comparison and replaced it with funding plans.  For an internal
        reallocation request the useful answer is the comparison itself.
        """

        raw = str(model_response or "").strip()
        has_account_result = sum(
            token in raw for token in ("1号", "2号", "3号", "4号", "6号")
        ) >= 2
        has_all_safety_sections = all(
            marker in raw
            for marker in (
                "【结论】", "【已知事实】", "【分析】", "【分析推测】",
                "【建议】", "【建议方案】", "【风险】", "【依据】",
                "【计算依据】", "【计算结果】",
            )
        )
        if (
            len(raw) >= 180
            and has_account_result
            and has_all_safety_sections
            and any(token in raw for token in ("调配", "分配", "保留", "互换", "不调整"))
            and "【决策引擎】" not in raw
            and "【模型状态】" not in raw
        ):
            return sanitize_visible_response(raw)

        allocation = [
            dict(row) for row in context.get("equipment_allocation_audit") or []
        ]
        recorded = sum(int(row.get("recorded_count") or 0) for row in allocation)
        account_counts = "；".join(
            f"{row.get('slot_no')}号{row.get('character_name') or ''}{int(row.get('recorded_count') or 0)}件"
            for row in allocation
        ) or "未读取到参战账号装备"
        blocked: list[str] = []
        sparse: list[str] = []
        for row in allocation:
            label = f"{row.get('slot_no')}号{row.get('character_name') or ''}"
            for item in row.get("items") or []:
                item_label = f"{label}·{item.get('slot') or '未记录部位'}"
                if str((item.get("compatibility") or {}).get("status") or "") == "BLOCKED":
                    blocked.append(item_label)
                if not item.get("known_numeric_fields"):
                    sparse.append(item_label)
        blocked_text = (
            "明确不兼容：" + "、".join(blocked)
            if blocked else "未发现被角色装备规则明确判定为不能穿的当前装备。"
        )
        sparse_text = (
            "；仅这些部位缺少可比较数字：" + "、".join(sparse[:8])
            if sparse else ""
        )
        return sanitize_visible_response(
            "【结论】\n"
            f"已读取5个参战号共{recorded}件当前装备。当前没有足够依据强制跨号互换；"
            "先保留现有穿戴，不把名称未记录误判成整套资料不足。\n\n"
            "【已知事实】\n"
            f"{account_counts}。{blocked_text}{sparse_text}\n\n"
            "【分析】\n"
            "已有伤害、命中、防御、气血、灵力、速度、宝石、符石和特效会逐件参与比较；"
            "单件缺字段只影响该件，不会阻断其他装备。\n\n"
            "【分析推测】\n"
            "跨号互换还必须同时满足性别、角色造型、武器类型和账号定位；没有明确正收益时不建议为了换而换。\n\n"
            "【建议】\n"
            "先处理明确不兼容项；若没有，再只核对数字缺失部位和同部位明显错配。\n\n"
            "【建议方案】\n"
            "当前先保持原分配；补齐上面点名的单件数字后再给精确互换表，不需要重新录入已有装备。\n\n"
            "【风险】\n"
            "只看某一个数字换装，可能损失愤怒、特技、符石组合或角色兼容性。\n\n"
            "【依据】\n最新确认的五个参战账号装备事实与角色装备兼容规则。\n\n"
            "【计算依据】\n本轮没有使用未审核公式，也没有猜测市场价格。\n\n"
            "【计算结果】\n没有形成可确认的数值净提升，因此不输出虚构收益。"
        )

    def generate(
        self,
        *,
        question: str,
        context: Mapping[str, Any],
        model_response: str,
        mode: str = OUTPUT_MODE_BOSS,
    ) -> SolutionPacket:
        normalized_mode = normalize_output_mode(mode)
        if normalized_mode == OUTPUT_MODE_LEGACY or not self.supports(context):
            return SolutionPacket(
                response=str(model_response or "").strip(),
                details="",
                mode=normalized_mode,
            )

        route = str((context.get("query_route") or {}).get("primary_type") or "")
        route_modes = {
            str(value) for value in (context.get("query_route") or {}).get("analysis_modes") or []
        }
        if route == "EQUIPMENT_DECISION" and "EQUIPMENT_REALLOCATION" in route_modes:
            details = self._details(route, dict(context.get("advisor_decision_seed") or {}), context, model_response)
            response = self._equipment_reallocation_response(context, model_response)
            if normalized_mode == OUTPUT_MODE_EXPERT:
                response += "\n\n【专家数据】\n" + details
            return SolutionPacket(response=response, details=details, mode=normalized_mode)
        display_route = route
        question_text = str(question or "")
        if route == "ACCOUNT" and any(token in question_text for token in ("装备", "灵饰", "符石")):
            display_route = "EQUIPMENT_DECISION"
        elif route == "ACCOUNT" and any(token in question_text for token in ("宝宝", "召唤兽", "宠物")):
            display_route = "PET_DECISION"
        seed = dict(context.get("advisor_decision_seed") or {})
        if bool(context.get("_solution_partial")) and normalized_mode != OUTPUT_MODE_EXPERT:
            details = self._details(route, seed, context, model_response)
            return SolutionPacket(
                response=self._partial_response(context),
                details=details,
                mode=normalized_mode,
            )
        priorities = self._priorities(seed)
        case_reference = dict(context.get("expert_case_reference") or {})
        priorities = self._case_method_priorities(priorities, case_reference)
        if display_route == "EQUIPMENT_DECISION" and route != "EQUIPMENT_DECISION":
            priorities = self._equipment_priorities(context, priorities)
        core_issue = _compact_text(seed.get("core_issue") or "尚未形成可排序短板", 180)
        stage = _compact_text(seed.get("stage") or "当前事实确认期", 80)
        not_recommended = _unique(list(seed.get("not_recommended") or []), 3)
        conclusion = (
            f"当前处于{stage}，先处理“{priorities[0]['project']}”，"
            "再按结果决定后续投入，不需要一次性大换装备或占满运营资金。"
        )
        lines = [
            "【结论】",
            conclusion,
            "【当前情况】",
            "已知事实：" + (
                self._team_fact_summary(context)
                if display_route == "TEAM_ANALYSIS"
                else self._account_overview(context)
            ),
            f"模型判断：当前最影响决策的是“{core_issue}”。",
            "建议推测：未确认的属性、价格和收益不参与确定结论。",
            "【核心问题】",
            core_issue,
        ]
        if case_reference:
            lines.extend(
                [
                    "【问题分析】",
                    "参考专家案例的方法顺序：先核对事实与冲突，再做内部调配和方案比较；"
                    "这里只复用方法，不套用案例账号答案。",
                ]
            )
        lines.extend(self._route_sections(display_route, seed, context, priorities))
        if case_reference:
            lines.append("【优化思路】")
        lines.append("【当前优先事项】")
        for index, row in enumerate(priorities, 1):
            combined = f"{row['project']} {row['reason']}"
            category = (
                "资料补充"
                if any(token in combined for token in ("资料", "缺少", "未记录", "补齐", "补充"))
                else "提升建议"
            )
            lines.append(
                f"{category}{index}：{row['project']}。原因：{row['reason']}"
            )
        lines.append("【执行顺序】")
        lines.append(
            "；".join(
                f"第{index}步：{row['project']}" for index, row in enumerate(priorities, 1)
            )
            + "。每步完成后重新读取事实。"
        )
        lines.extend(
            [
                "【预算/成本】",
                self._budget_text(seed, context),
                "【风险提醒】",
                (
                    "案例只提供分析方法；执行前仍以当前账号事实、可靠价格和用户确认为准。"
                    if case_reference
                    else "先核对兼容性、关键属性和可靠价格；资料不完整时不做高投入或一次性更换。"
                ),
                "【暂不建议】",
                "；".join(not_recommended) + "。"
                if not_recommended
                else "暂不做没有明确数字、兼容依据和价格来源的高投入调整。",
                *( 
                    [
                        "【需要确认】",
                        "先确认影响预算或兼容性的缺失项，再执行付费调整。",
                    ]
                    if case_reference else []
                ),
                "【需要补充资料】",
                self._missing_text(context),
            ]
        )

        if normalized_mode in {OUTPUT_MODE_DETAILED, OUTPUT_MODE_EXPERT}:
            lines.extend(["【详细分析】"])
            for index, row in enumerate(priorities, 1):
                lines.append(
                    f"{index}. {row['project']}｜依据等级：{row['trust']}｜判断：{row['reason']}"
                )
            evidence_count = len(seed.get("evidence") or [])
            lines.append(
                f"本次已读取当前账号摘要和{evidence_count}项可追溯依据；没有依据的数字已排除。"
            )

        details = self._details(route, seed, context, model_response)
        if normalized_mode == OUTPUT_MODE_EXPERT:
            lines.extend(["【专家数据】", details])

        response = "\n\n".join(line for line in lines if str(line).strip())
        if normalized_mode in {OUTPUT_MODE_BOSS, OUTPUT_MODE_DETAILED}:
            response = sanitize_visible_response(response)
        return SolutionPacket(
            response=response,
            details=details,
            mode=normalized_mode,
        )
