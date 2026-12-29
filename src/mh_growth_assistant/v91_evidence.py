from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
from typing import Any


SOURCE_WEIGHTS = {
    "OFFICIAL": 1.0,
    "AUDITED": 0.9,
    "REFERENCE": 0.7,
    "CANDIDATE": 0.45,
    "CONFLICTED": 0.25,
    "EXPIRED": 0.2,
}

OUTPUT_LABELS = {
    "OFFICIAL": "已确认事实",
    "AUDITED": "已审核规则",
    "REFERENCE": "参考资料",
    "CANDIDATE": "参考资料",
    "CONFLICTED": "冲突资料",
    "EXPIRED": "过期资料",
}


class EvidenceManagementService:
    """V9.1 evidence confidence and gap view over the append-only index."""

    def __init__(self, analysis_repository) -> None:
        self.repository = analysis_repository

    @staticmethod
    def calculate_confidence(payload: Mapping[str, Any]) -> dict[str, Any]:
        status = str(payload.get("status") or "REFERENCE").upper()
        score = SOURCE_WEIGHTS.get(status, 0.4)
        confirmed = bool(payload.get("confirmed") or status in {"OFFICIAL", "AUDITED"})
        conflict = str(payload.get("conflict_status") or "CLEAR").upper()
        completeness = max(0.0, min(float(payload.get("completeness") or 0), 1.0))
        has_original = bool(payload.get("has_original") or payload.get("source_path"))
        model_guess = bool(payload.get("model_prediction") or payload.get("evidence_type") == "AI_PREDICTION")
        expires_at = str(payload.get("expires_at") or "").strip()
        expired = status == "EXPIRED"
        if expires_at:
            try:
                expired = expired or date.fromisoformat(expires_at[:10]) < date.today()
            except ValueError:
                expired = True
        source_date = str(payload.get("source_date") or "").strip()
        age_penalty = 0.0
        if source_date:
            try:
                age_days = max(0, (date.today() - date.fromisoformat(source_date[:10])).days)
                age_penalty = min(age_days / 3650, 0.15)
            except ValueError:
                age_penalty = 0.08
        score += 0.05 if confirmed else -0.08
        score += (completeness - 0.5) * 0.2
        score += 0.05 if has_original else -0.05
        score -= age_penalty
        if conflict == "CONFLICTED" or status == "CONFLICTED":
            score -= 0.3
        if expired:
            score -= 0.3
        if model_guess:
            score = min(score - 0.15, 0.5)
        score = round(max(0.0, min(score, 1.0)), 3)
        grade = "A" if score >= 0.85 else "B" if score >= 0.7 else "C" if score >= 0.5 else "D"
        return {
            "score": score,
            "grade": grade,
            "label": OUTPUT_LABELS.get(status, "模型判断"),
            "confirmed": confirmed,
            "expired": expired,
            "conflicted": conflict == "CONFLICTED" or status == "CONFLICTED",
            "model_prediction": model_guess,
        }

    def register(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        quality = self.calculate_confidence(payload)
        return self.repository.save_evidence_record(
            {**dict(payload), "confidence_score": quality["score"]}
        )

    def list_center(
        self, *, evidence_type: str = "", statuses: Sequence[str] = (),
        latest_only: bool = True,
    ) -> list[dict[str, Any]]:
        records = self.repository.list_evidence_records(
            evidence_type=evidence_type, statuses=statuses, latest_only=latest_only
        )
        for record in records:
            record["display_label"] = OUTPUT_LABELS.get(str(record.get("status")), "模型判断")
        return records

    def gap_report(self, required: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        all_records = self.repository.list_evidence_records(latest_only=True, limit=10000)
        by_key = {str(record["evidence_key"]): record for record in all_records}
        missing: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []
        expired: list[dict[str, Any]] = []
        ready: list[dict[str, Any]] = []
        for requirement in required:
            key = str(requirement.get("evidence_key") or "")
            record = by_key.get(key)
            if record is None:
                missing.append({"evidence_key": key, "reason": "没有可靠资料", **dict(requirement)})
                continue
            status = str(record.get("status") or "")
            if status == "CONFLICTED" or record.get("conflict_status") == "CONFLICTED":
                conflicts.append(record)
            elif status == "EXPIRED":
                expired.append(record)
            elif status in set(requirement.get("allowed_statuses") or {"OFFICIAL", "AUDITED", "REFERENCE"}):
                ready.append(record)
            else:
                missing.append({"evidence_key": key, "reason": f"当前状态为{status}", **dict(requirement)})
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "ready": ready,
            "missing": missing,
            "conflicted": conflicts,
            "expired": expired,
            "precise_calculation_allowed": not missing and not conflicts and not expired,
            "policy": "缺证据时列明缺口；冲突资料不由AI自行择一；过期资料不能作为A级依据",
        }

