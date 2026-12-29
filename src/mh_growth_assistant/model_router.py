from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any, Mapping, Sequence


MODEL_COMPLEXITIES = frozenset({"SIMPLE", "MEDIUM", "COMPLEX"})


def infer_model_metadata(model_id: str) -> dict[str, Any]:
    """Infer display-only capabilities from an API model id.

    OpenAI-compatible ``/models`` responses normally expose an id and owner,
    but not a portable capability schema.  The inference is deliberately
    conservative and remains labelled ``API_INFERRED`` in storage.
    """

    clean_id = str(model_id or "").strip()
    lowered = clean_id.casefold()
    tags = {"chat"}
    reasoning_tokens = ("reasoner", "reasoning", "thinking", "-r1", "_r1", "v4", "pro")
    fast_tokens = ("fast", "lite", "turbo", "flash", "mini")
    # A model explicitly advertised as flash/fast remains the fast tier even
    # when its family name also contains a version such as ``v4``.
    if any(token in lowered for token in fast_tokens):
        tags.add("fast")
        model_type = "FAST"
    elif any(token in lowered for token in reasoning_tokens):
        tags.add("reasoning")
        model_type = "REASONING"
    else:
        model_type = "CHAT"
    if any(token in lowered for token in fast_tokens):
        tags.add("fast")
    if "coder" in lowered or "code" in lowered:
        tags.add("code")
    if any(token in lowered for token in ("vision", "vl", "image", "multimodal")):
        tags.add("vision")
    if any(token in lowered for token in ("long", "128k", "200k", "1m")):
        tags.add("long_context")
    if model_type == "CHAT":
        # A normal chat model is the preferred low-cost/low-latency tier when
        # the API does not publish a dedicated fast model.
        tags.add("fast")
    return {
        "model_id": clean_id,
        "model_name": clean_id,
        "model_type": model_type,
        "capability_tags": sorted(tags),
        "capability_source": "API_INFERRED",
    }


@dataclass(frozen=True)
class ModelSelection:
    model_profile_id: int | None
    model_id: str
    model_name: str
    complexity: str
    selection_mode: str
    capability_tags: tuple[str, ...]
    reason: str

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["capability_tags"] = list(self.capability_tags)
        return payload


class AIModelRouter:
    """Choose one configured model after QueryRouter has classified evidence.

    The router never reads account facts and never invokes a model.  It only
    uses the deterministic QueryRoute plus the API model catalog.
    """

    _simple_terms = (
        "查询", "查找", "标题", "搜索", "简单摘要", "摘要一下", "整理文字",
        "改写", "提取", "列出", "资料查询",
    )
    _medium_terms = (
        "装备分析", "基础分析", "价格比较", "攻略总结", "宝宝分析", "对比价格",
    )
    _complex_terms = (
        "五开整体", "投资方案", "购买决策", "成长路线", "培养路线", "多攻略融合",
        "机会成本", "三个月", "整体情况", "最值得投入", "全面分析",
    )

    def classify_complexity(
        self,
        question: str,
        route: Mapping[str, Any],
    ) -> tuple[str, str]:
        text = re.sub(r"\s+", "", str(question or ""))
        primary = str(route.get("primary_type") or "ACCOUNT").upper()
        planner_required = bool(route.get("planner_required"))
        if planner_required or primary in {
            "TEAM_ANALYSIS", "INVESTMENT", "INVESTMENT_ANALYSIS",
            "EQUIPMENT_DECISION", "DOCUMENT_ADAPTATION_ANALYSIS",
        }:
            return "COMPLEX", "QueryRouter要求团队/投资规划或Planner多工具比较"
        if any(token in text for token in self._complex_terms):
            return "COMPLEX", "问题包含整体投资、成长路线或多资料融合"
        if primary in {"PRICE", "ACTIVITY_RECOMMENDATION"} or any(
            token in text for token in self._medium_terms
        ):
            return "MEDIUM", "问题需要装备、价格或攻略的基础比较"
        if primary in {"KNOWLEDGE", "KNOWLEDGE_GAP_SEARCH"}:
            return "SIMPLE", "资料检索与文字整理优先低成本模型"
        if any(token in text for token in self._simple_terms):
            return "SIMPLE", "问题属于查询、摘要或文字整理"
        if primary in {"CALCULATION"}:
            return "MEDIUM", "公式计算结果需要普通推理模型解释"
        return "MEDIUM", "未命中高复杂规划，使用普通分析模型"

    @staticmethod
    def _preference_parts(preference: str) -> tuple[int | None, str]:
        text = str(preference or "AUTO").strip()
        if not text or text.upper() == "AUTO":
            return None, ""
        if ":" in text:
            prefix, model_id = text.split(":", 1)
            if prefix.isdigit():
                return int(prefix), model_id.strip()
        return None, text

    @staticmethod
    def _score(item: Mapping[str, Any], complexity: str) -> tuple[int, str]:
        tags = {str(tag).casefold() for tag in item.get("capability_tags") or []}
        model_id = str(item.get("model_id") or "").casefold()
        model_type = str(item.get("model_type") or "CHAT").upper()
        reasoning = "reasoning" in tags or model_type == "REASONING"
        fast = "fast" in tags or model_type == "FAST"
        premium = any(token in model_id for token in ("v4", "pro", "reasoner", "r1"))
        score = 0
        if complexity == "SIMPLE":
            score += 10 if fast else 0
            score += 5 if model_type == "CHAT" else 0
            score -= 15 if reasoning else 0
            score -= 8 if premium else 0
            reason = "简单任务优先快速/普通聊天模型，避免占用高级推理模型"
        elif complexity == "COMPLEX":
            score += 20 if reasoning else 0
            score += 8 if premium else 0
            score -= 4 if model_type == "FAST" and not reasoning else 0
            reason = "复杂任务优先高级推理能力"
        else:
            score += 8 if model_type == "CHAT" else 0
            score += 4 if reasoning else 0
            score += 8 if fast else 0
            score -= 3 if premium else 0
            reason = "中等任务优先普通分析模型，保留必要推理能力"
        return score, reason

    def select(
        self,
        *,
        question: str,
        route: Mapping[str, Any],
        available_models: Sequence[Mapping[str, Any]],
        default_profile: Mapping[str, Any],
        preference: str = "AUTO",
    ) -> ModelSelection:
        complexity, complexity_reason = self.classify_complexity(question, route)
        candidates = [
            dict(item) for item in available_models
            if bool(item.get("is_available", True)) and str(item.get("model_id") or "").strip()
        ]
        tier_request = str(preference or "").strip().upper()
        if tier_request.startswith("TIER:"):
            tier_request = tier_request.split(":", 1)[1]
        if tier_request in {"FAST", "STANDARD", "REASONING"}:
            tier_candidates: list[dict[str, Any]] = []
            for item in candidates:
                tags = {str(tag).casefold() for tag in item.get("capability_tags") or []}
                model_type = str(item.get("model_type") or "CHAT").upper()
                if tier_request == "FAST" and ("fast" in tags or model_type == "FAST"):
                    tier_candidates.append(item)
                elif tier_request == "REASONING" and (
                    "reasoning" in tags or model_type == "REASONING"
                ):
                    tier_candidates.append(item)
                elif tier_request == "STANDARD" and model_type == "CHAT" and "reasoning" not in tags:
                    tier_candidates.append(item)
            if not tier_candidates:
                raise ValueError("所选能力档位当前没有可用模型，请先在模型中心读取并添加模型")
            selected = sorted(
                tier_candidates,
                key=lambda item: (
                    int(bool(item.get("is_profile_default"))),
                    str(item.get("model_id") or ""),
                ),
                reverse=True,
            )[0]
            labels = {"FAST": "快速", "STANDARD": "标准", "REASONING": "推理"}
            return ModelSelection(
                int(selected.get("model_profile_id") or 0) or None,
                str(selected["model_id"]),
                str(selected.get("model_name") or selected["model_id"]),
                complexity,
                "MANUAL_TIER",
                tuple(str(tag) for tag in selected.get("capability_tags") or []),
                f"用户手动选择{labels[tier_request]}能力档位",
            )
        requested_profile_id, requested_model_id = self._preference_parts(preference)
        if requested_model_id:
            match = next(
                (
                    item for item in candidates
                    if str(item.get("model_id")) == requested_model_id
                    and (
                        requested_profile_id is None
                        or int(item.get("model_profile_id") or 0) == requested_profile_id
                    )
                ),
                None,
            )
            if match is None and requested_model_id == str(
                default_profile.get("model_name") or ""
            ) and (
                requested_profile_id is None
                or requested_profile_id == int(default_profile.get("model_profile_id") or 0)
            ):
                match = {
                    **infer_model_metadata(requested_model_id),
                    "model_profile_id": default_profile.get("model_profile_id"),
                    "model_name": default_profile.get("profile_name") or requested_model_id,
                }
            if match is None:
                raise ValueError("手动选择的模型当前不可用，请刷新模型列表后重试")
            tags = tuple(str(tag) for tag in match.get("capability_tags") or [])
            return ModelSelection(
                int(match.get("model_profile_id") or 0) or None,
                str(match["model_id"]),
                str(match.get("model_name") or match["model_id"]),
                complexity,
                "MANUAL",
                tags,
                "用户在聊天窗口手动指定模型",
            )

        if not candidates:
            fallback_id = str(default_profile.get("model_name") or "").strip()
            metadata = infer_model_metadata(fallback_id)
            return ModelSelection(
                int(default_profile.get("model_profile_id") or 0) or None,
                fallback_id,
                str(default_profile.get("profile_name") or fallback_id),
                complexity,
                "AUTO_FALLBACK",
                tuple(metadata["capability_tags"]),
                f"{complexity_reason}；API模型目录为空，安全回退到默认配置",
            )

        ranked = sorted(
            candidates,
            key=lambda item: (
                self._score(item, complexity)[0],
                int(bool(item.get("is_profile_default"))),
                str(item.get("model_id") or ""),
            ),
            reverse=True,
        )
        selected = ranked[0]
        _score_value, selection_reason = self._score(selected, complexity)
        return ModelSelection(
            int(selected.get("model_profile_id") or 0) or None,
            str(selected["model_id"]),
            str(selected.get("model_name") or selected["model_id"]),
            complexity,
            "AUTO",
            tuple(str(tag) for tag in selected.get("capability_tags") or []),
            f"{complexity_reason}；{selection_reason}",
        )

    def select_fallback(
        self,
        *,
        question: str,
        route: Mapping[str, Any],
        available_models: Sequence[Mapping[str, Any]],
        default_profile: Mapping[str, Any],
        failed_model_id: str,
    ) -> ModelSelection | None:
        """Select one available backup model and never retry the failed ID."""

        candidates = [
            dict(item) for item in available_models
            if bool(item.get("is_available", True))
            and str(item.get("model_id") or "").strip()
            and str(item.get("model_id") or "") != str(failed_model_id or "")
        ]
        if not candidates:
            return None
        complexity, complexity_reason = self.classify_complexity(question, route)
        ranked = sorted(
            candidates,
            key=lambda item: (
                self._score(item, complexity)[0],
                int(bool(item.get("is_profile_default"))),
                str(item.get("model_id") or ""),
            ),
            reverse=True,
        )
        selected = ranked[0]
        _score_value, selection_reason = self._score(selected, complexity)
        return ModelSelection(
            int(selected.get("model_profile_id") or 0) or None,
            str(selected["model_id"]),
            str(selected.get("model_name") or selected["model_id"]),
            complexity,
            "AUTO_FAILOVER",
            tuple(str(tag) for tag in selected.get("capability_tags") or []),
            f"主模型调用失败；{complexity_reason}；备用选择：{selection_reason}",
        )
