from __future__ import annotations

import json
import re
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class IntakeRecommendation(StrEnum):
    """Deterministic intake gate verdicts."""

    PROCEED = "PROCEED"
    HUMAN_CLARIFICATION_REQUIRED = "HUMAN_CLARIFICATION_REQUIRED"


class FindingSeverity(StrEnum):
    """Standardized review and security finding severities."""

    MUST_FIX = "MUST FIX"
    SHOULD_FIX = "SHOULD FIX"
    OPTIONAL = "OPTIONAL"


class IntakeReport(BaseModel):
    """Structured output contract produced by IntakeAgent."""

    model_config = ConfigDict(extra="ignore")

    change_id: str = Field(default="CR-000", min_length=3)
    summary: str = Field(min_length=1)
    impacted_requirements: list[str] = Field(default_factory=list)
    impacted_files: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    recommendation: IntakeRecommendation


class ReviewFinding(BaseModel):
    """Single actionable finding emitted by ReviewerAgent or SecurityAgent."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=2)
    severity: FindingSeverity
    file_line: str = Field(default="unknown")
    rule_or_ac: str = Field(default="NFR-01")
    evidence: str = Field(min_length=1)
    recommended_action: str = Field(min_length=1)


class ReviewReportPayload(BaseModel):
    """Structured summary parsed from ReviewerAgent or SecurityAgent output."""

    model_config = ConfigDict(extra="ignore")

    verdict: Literal["PASS", "MUST_FIX"]
    summary: str = Field(default="")
    findings: list[ReviewFinding] = Field(default_factory=list)


class FindingDispositionRecord(BaseModel):
    """Human Gate 2 per-finding triage record."""

    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(min_length=2)
    disposition: Literal["ACCEPTED", "MODIFIED", "REJECTED", "DEFERRED"]
    note: str = Field(default="")


RECOMMENDATION_LINE_RE = re.compile(
    r"(?im)^\s*(?:\*\*|#|\-|\s)*RECOMMENDATION\s*(?:\*\*)*\s*:\s*"
    r"`?(HUMAN_CLARIFICATION_REQUIRED|PROCEED)`?\b"
)
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
_VERDICT_LINE_RE = re.compile(
    r"(?im)^\s*(?:\*\*|#|\-|\s)*VERDICT\s*(?:\*\*)*\s*:\s*`?(MUST_FIX|MUST FIX|PASS)`?\b"
)
_MUST_FIX_FINDING_RE = re.compile(
    r"(?im)(?:\[\s*MUST\s+FIX\s*\]|severity\s*[:=]\s*['\"\*\s]*MUST[_\s]+FIX\b)"
)
_CLOSE_UNTRUSTED_TAG_RE = re.compile(
    r"<\s*/\s*untrusted_artifact\b[^>]*>", re.IGNORECASE
)
_OPEN_UNTRUSTED_TAG_RE = re.compile(
    r"<\s*untrusted_artifact\b", re.IGNORECASE
)
_FINDING_ID_TOKEN_RE = re.compile(r"\b((?:RF|SEC|EC)-[A-Za-z0-9_-]+)\b", re.IGNORECASE)


def wrap_untrusted_artifact(name: str, content: str) -> str:
    """Wrap repository or Change Request text inside breakout-proof untrusted delimiters."""
    safe_name = re.sub(r"[^A-Za-z0-9._/\-]", "_", name)
    escaped_close = _CLOSE_UNTRUSTED_TAG_RE.sub(r"<\\/untrusted_artifact>", content)
    escaped_both = _OPEN_UNTRUSTED_TAG_RE.sub(r"<\\untrusted_artifact", escaped_close)
    return (
        f'<untrusted_artifact name="{safe_name}">\n'
        f"{escaped_both.strip()}\n"
        f"</untrusted_artifact>"
    )


def _extract_json_candidates(raw_text: str) -> list[str]:
    candidates = [match.group(1) for match in _JSON_FENCE_RE.finditer(raw_text)]
    stripped = raw_text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        candidates.append(stripped)
    return candidates


def parse_intake_report(raw_text: str, default_change_id: str = "CR-000") -> IntakeReport:
    """Parse and validate IntakeAgent output, failing closed to clarification on ambiguity."""
    if not raw_text or not raw_text.strip():
        return IntakeReport(
            change_id=default_change_id,
            summary="Empty intake output; halting fail-closed.",
            ambiguities=["IntakeAgent produced empty output."],
            recommendation=IntakeRecommendation.HUMAN_CLARIFICATION_REQUIRED,
        )

    for block in reversed(_extract_json_candidates(raw_text)):
        try:
            data: dict[str, Any] = json.loads(block)
            if not isinstance(data, dict):
                continue
            data.setdefault("change_id", default_change_id)
            return IntakeReport.model_validate(data)
        except (json.JSONDecodeError, ValidationError):
            continue

    rec_matches = RECOMMENDATION_LINE_RE.findall(raw_text)
    if rec_matches and rec_matches[-1].upper() == "PROCEED":
        rec = IntakeRecommendation.PROCEED
    else:
        rec = IntakeRecommendation.HUMAN_CLARIFICATION_REQUIRED

    summary_line = next(
        (line.strip() for line in raw_text.splitlines() if line.strip()),
        "Intake analysis completed.",
    )
    ambiguities = (
        ["Ambiguous or underspecified policy requires Product Owner clarification."]
        if rec == IntakeRecommendation.HUMAN_CLARIFICATION_REQUIRED
        else []
    )
    return IntakeReport(
        change_id=default_change_id,
        summary=summary_line[:300],
        ambiguities=ambiguities,
        recommendation=rec,
    )


def _normalize_finding_dict(raw_item: Any) -> Any:
    if not isinstance(raw_item, dict):
        return raw_item
    normalized = dict(raw_item)
    sev = normalized.get("severity")
    if isinstance(sev, str):
        sev_clean = sev.strip().upper().replace("_", " ")
        if sev_clean in {"MUST FIX", "SHOULD FIX", "OPTIONAL"}:
            normalized["severity"] = sev_clean
    return normalized


def parse_review_verdict(raw_text: str) -> ReviewReportPayload:
    """Parse Reviewer/Security output, failing closed to MUST_FIX on empty or ambiguous text."""
    if not raw_text or not raw_text.strip():
        return ReviewReportPayload(
            verdict="MUST_FIX",
            summary="Empty review output; failing closed to MUST_FIX.",
            findings=[],
        )

    for block in reversed(_extract_json_candidates(raw_text)):
        try:
            raw_obj = json.loads(block)
            if not isinstance(raw_obj, dict):
                continue
            normalized_obj = dict(raw_obj)
            raw_verdict = normalized_obj.get("verdict")
            if isinstance(raw_verdict, str):
                normalized_obj["verdict"] = raw_verdict.strip().upper().replace(" ", "_")
            if isinstance(normalized_obj.get("findings"), list):
                normalized_obj["findings"] = [
                    _normalize_finding_dict(item) for item in normalized_obj["findings"]
                ]
            payload = ReviewReportPayload.model_validate(normalized_obj)
            has_must_fix = any(
                item.severity == FindingSeverity.MUST_FIX for item in payload.findings
            )
            if has_must_fix and payload.verdict != "MUST_FIX":
                return payload.model_copy(update={"verdict": "MUST_FIX"})
            return payload
        except (json.JSONDecodeError, ValidationError):
            continue

    first_line = next(
        (line.strip() for line in raw_text.splitlines() if line.strip()),
        "Review completed.",
    )
    if _MUST_FIX_FINDING_RE.search(raw_text):
        return ReviewReportPayload(verdict="MUST_FIX", summary=first_line[:300], findings=[])

    verdict_matches = _VERDICT_LINE_RE.findall(raw_text)
    if verdict_matches:
        normalized_verdict = verdict_matches[-1].strip().upper().replace(" ", "_")
        if normalized_verdict == "PASS":
            return ReviewReportPayload(verdict="PASS", summary=first_line[:300], findings=[])

    return ReviewReportPayload(verdict="MUST_FIX", summary=first_line[:300], findings=[])


def extract_must_fix_ids(raw_text: str) -> set[str]:
    """Extract structured MUST FIX finding IDs (e.g. RF-01, SEC-02) from review markdown/JSON."""
    ids: set[str] = set()
    if not raw_text:
        return ids

    parsed = parse_review_verdict(raw_text)
    for finding in parsed.findings:
        if finding.severity == FindingSeverity.MUST_FIX:
            ids.add(finding.id.strip().upper())

    lines = raw_text.splitlines()
    for idx, line in enumerate(lines):
        if _MUST_FIX_FINDING_RE.search(line):
            window = "\n".join(lines[max(0, idx - 2) : min(len(lines), idx + 3)])
            for match in _FINDING_ID_TOKEN_RE.finditer(window):
                ids.add(match.group(1).upper())
    return ids
