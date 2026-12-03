"""Deterministic parser for standalone Shed Critic Markdown audit reports."""

from __future__ import annotations

import re

from .models import (
    CRITIC_MARKER,
    NARRATIVE_MARKER,
    STICKY_COMMENT_MARKER,
    CriticFinding,
    CriticReport,
    redact_secrets,
)

_NON_CRITIC_MARKERS = (
    NARRATIVE_MARKER,
    STICKY_COMMENT_MARKER,
    "<!-- shed-change-risk-report -->",
)

_VERDICT_RE = re.compile(
    r"(?im)^##\s+Critic\s+Verdict\s*:\s*[\[*`\s]*(PASS|FAIL)[\]*`\s]*$"
)
_HEADING_RE = re.compile(r"^###\s+(.+?)\s*$")
_KV_RE = re.compile(r"^\s*[-*]\s+\*\*(.+?)\*\*\s*:?\s*(.*)$")
_FINDING_RE = re.compile(
    r"^\s*(?:\d+\.|[-*])\s+(?:\*\*\[([^\]]+)\]\*\*\s*(.*)|(.+))$"
)


def is_critic_comment(body: str) -> bool:
    """Return True if a comment body looks like a standalone Shed Critic audit report."""
    if not body:
        return False
    if any(marker in body for marker in _NON_CRITIC_MARKERS):
        return False
    return CRITIC_MARKER in body or bool(_VERDICT_RE.search(body))


def _parse_finding_line(line: str) -> CriticFinding | None:
    stripped = line.strip()
    if not stripped:
        return None
    # Ignore placeholder / empty-section statements
    low = stripped.lower().strip("*_` ")
    if low in {"none", "none.", "n/a", "no blocking findings", "no blocking findings.", "no observations", "no observations."}:
        return None
    if low.startswith("(omit section"):
        return None

    m = _FINDING_RE.match(stripped)
    if not m:
        return None

    bracket_header = m.group(1)
    if bracket_header:
        desc = redact_secrets((m.group(2) or "").strip())
        # Split "Category — File:Line" (handles em-dash, en-dash, or spaced hyphen)
        parts = re.split(r"\s+[—–-]\s+", bracket_header.strip(), maxsplit=1)
        category = redact_secrets(parts[0].strip())
        location = redact_secrets(parts[1].strip()) if len(parts) > 1 else ""
        return CriticFinding(
            category=category or "Finding",
            location=location,
            description=desc,
            raw=redact_secrets(stripped),
        )

    plain = redact_secrets((m.group(3) or "").strip())
    low_plain = plain.lower().strip("*_` ")
    if low_plain in {"none", "none.", "n/a"}:
        return None
    return CriticFinding(
        category="Observation",
        location="",
        description=plain,
        raw=redact_secrets(stripped),
    )


def _extract_int(text: str, default: int = 0) -> int:
    m = re.search(r"\d+", text or "")
    return int(m.group(0)) if m else default


def parse_critic_report(
    markdown_text: str | None,
    *,
    author: str = "",
    comment_url: str = "",
    updated_at: str = "",
) -> CriticReport:
    """Parse `.agents/skills/critic-review/SKILL.md` formatted Markdown into a CriticReport."""
    if not markdown_text or not markdown_text.strip() or any(m in markdown_text for m in _NON_CRITIC_MARKERS):
        return CriticReport(
            verdict="PENDING",
            author=author,
            comment_url=comment_url,
            updated_at=updated_at,
            present=False,
        )

    verdict_match = _VERDICT_RE.search(markdown_text)
    if not verdict_match:
        return CriticReport(
            verdict="PENDING",
            author=author,
            comment_url=comment_url,
            updated_at=updated_at,
            present=False,
        )

    verdict = verdict_match.group(1).upper()
    section = ""
    kv: dict[str, str] = {}
    blocking: list[CriticFinding] = []
    non_blocking: list[CriticFinding] = []

    for raw_line in markdown_text.splitlines():
        line = raw_line.rstrip()
        hm = _HEADING_RE.match(line.strip())
        if hm:
            section = hm.group(1).strip().lower()
            continue

        if section.startswith("summary") or section.startswith("change risk"):
            kvm = _KV_RE.match(line)
            if kvm:
                key = kvm.group(1).strip().rstrip(":").lower()
                val = redact_secrets(kvm.group(2).strip().lstrip(":").strip())
                kv[key] = val
        elif section.startswith("blocking findings"):
            item = _parse_finding_line(line)
            if item is not None:
                blocking.append(item)
        elif section.startswith("non-blocking"):
            item = _parse_finding_line(line)
            if item is not None:
                non_blocking.append(item)

    blocking_count = _extract_int(kv.get("blocking issues", ""), default=len(blocking))
    if blocking and blocking_count == 0:
        blocking_count = len(blocking)

    non_blocking_count = _extract_int(kv.get("non-blocking suggestions", ""), default=len(non_blocking))
    if non_blocking and non_blocking_count == 0:
        non_blocking_count = len(non_blocking)

    return CriticReport(
        verdict=verdict,
        scope_assessed=kv.get("scope assessed", ""),
        blocking_count=blocking_count,
        non_blocking_count=non_blocking_count,
        deterministic_risk=kv.get("deterministic risk", ""),
        blast_radius_summary=kv.get("blast radius & verification scope", ""),
        elevated_waf_pillars=kv.get("elevated waf pillars (`>= 25`)", kv.get("elevated waf pillars (>= 25)", "")),
        qualitative_delta=kv.get("critic qualitative delta", ""),
        blocking_findings=tuple(blocking),
        non_blocking_observations=tuple(non_blocking),
        author=author,
        comment_url=comment_url,
        updated_at=updated_at,
        present=True,
    )
