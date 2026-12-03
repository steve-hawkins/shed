"""Narrative JSON extraction, schema validation, staleness detection, and file reconciliation."""

from __future__ import annotations

import json
import re
from typing import Any

from .models import (
    CRITIC_MARKER,
    LAYER_ORDER,
    MAX_NARRATIVE_BYTES,
    NARRATIVE_MARKER,
    STICKY_COMMENT_MARKER,
    NarrativeResult,
    find_secret_matches,
    normalize_posix,
    safe_url,
    sha_matches,
)

ALLOWED_TOP_LEVEL_KEYS = frozenset(
    {
        "schema_version",
        "head_sha",
        "generated_at",
        "author_agent",
        "model",
        "executive_summary",
        "issue_traceability",
        "walkthrough_groups",
        "diagrams",
        "reviewer_notes",
    }
)

FORBIDDEN_SEPARATION_KEYS = frozenset(
    {
        "critic",
        "critic_verdict",
        "critic_report",
        "verdict",
        "change_risk",
        "overall_score",
        "risk_tier",
    }
)

VALID_LAYERS = frozenset(LAYER_ORDER)
VALID_RISK_FOCUS = frozenset({"low", "medium", "high", "critical"})
VALID_CRITERION_STATUS = frozenset({"met", "partial", "unverified", "not-applicable"})

_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*\r?\n(.*?)\r?\n```", re.DOTALL | re.IGNORECASE)
_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
_GROUP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_UNSAFE_MERMAID_RE = re.compile(
    r"(?i)<\s*(?:script|iframe|object|embed|svg|img|a|style|link|meta)\b|javascript:|on(?:click|load|error|mouseover)\s*="
)
_SPOOFED_VERDICT_RE = re.compile(
    r"(?im)(?:^|\n)\s*##\s+Critic\s+Verdict\s*:"
)
_DISALLOWED_MARKERS = (
    CRITIC_MARKER,
    STICKY_COMMENT_MARKER,
    "<!-- shed-change-risk-report -->",
)


def extract_narrative_json_from_comment(comment_body: str) -> str | None:
    """Extract the fenced JSON payload following the Shed narrative marker in a PR comment."""
    if not comment_body or NARRATIVE_MARKER not in comment_body:
        return None
    idx = comment_body.find(NARRATIVE_MARKER)
    after = comment_body[idx + len(NARRATIVE_MARKER) :]
    match = _FENCED_JSON_RE.search(after)
    if not match:
        return None
    return match.group(1).strip()


def format_narrative_comment(narrative_data: dict[str, Any]) -> str:
    """Wrap validated narrative JSON in the standard collapsible PR comment marker block."""
    raw_headline = str(narrative_data.get("executive_summary", {}).get("headline", "PR Dossier Narrative"))
    headline = " ".join(raw_headline.split())
    head_sha = str(narrative_data.get("head_sha", ""))[:12]
    pretty_json = json.dumps(narrative_data, indent=2)
    return "\n".join(
        [
            NARRATIVE_MARKER,
            f"### Shed PR Dossier Narrative (`{head_sha}`)",
            "",
            f"**Headline:** {headline}",
            "",
            "<details>",
            "<summary>View structured narrative JSON (consumed by `.github/pr-dossier/`)</summary>",
            "",
            "```json",
            pretty_json,
            "```",
            "",
            "</details>",
            "",
        ]
    )


def _scan_secrets_recursive(obj: Any, path: str, errors: list[str]) -> None:
    if isinstance(obj, str):
        hits = find_secret_matches(obj)
        if hits:
            errors.append(f"{path}: potential secret pattern detected ({', '.join(sorted(set(hits)))})")
        for marker in _DISALLOWED_MARKERS:
            if marker in obj:
                errors.append(f"{path}: disallowed control marker '{marker}' (separation of duties)")
        if _SPOOFED_VERDICT_RE.search(obj):
            errors.append(f"{path}: disallowed Critic verdict heading inside narrative (separation of duties)")
    elif isinstance(obj, dict):
        for key, value in obj.items():
            _scan_secrets_recursive(value, f"{path}.{key}", errors)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _scan_secrets_recursive(item, f"{path}[{idx}]", errors)


def _check_str(
    obj: dict[str, Any],
    key: str,
    path: str,
    errors: list[str],
    *,
    required: bool = False,
    min_len: int = 0,
    max_len: int = 2000,
) -> str | None:
    if key not in obj:
        if required:
            errors.append(f"{path}.{key}: required field is missing")
        return None
    val = obj[key]
    if not isinstance(val, str):
        errors.append(f"{path}.{key}: must be a string")
        return None
    if len(val.strip()) < min_len:
        errors.append(f"{path}.{key}: must be at least {min_len} character(s)")
    if len(val) > max_len:
        errors.append(f"{path}.{key}: exceeds max length {max_len} (got {len(val)})")
    return val


def validate_narrative(data: Any) -> list[str]:
    """Validate a parsed narrative object against Shed's v1.0 contract and security guards."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["root: narrative payload must be a JSON object"]

    # Enforce strict separation of duties and additionalProperties: false
    for key in data:
        if key in FORBIDDEN_SEPARATION_KEYS:
            errors.append(
                f"root.{key}: disallowed field (separation of duties forbids narrative from asserting Critic verdicts or Change Risk overrides)"
            )
        elif key not in ALLOWED_TOP_LEVEL_KEYS:
            errors.append(f"root.{key}: unknown top-level field")

    if data.get("schema_version") != "1.0":
        errors.append("root.schema_version: must equal '1.0'")

    head_sha = _check_str(data, "head_sha", "root", errors, required=True, min_len=7, max_len=40)
    if head_sha is not None and not _SHA_RE.fullmatch(head_sha.strip()):
        errors.append("root.head_sha: must be a 7-40 character hexadecimal git SHA")

    _check_str(data, "generated_at", "root", errors, required=True, min_len=10, max_len=64)
    _check_str(data, "author_agent", "root", errors, required=True, min_len=1, max_len=64)
    _check_str(data, "model", "root", errors, required=False, min_len=0, max_len=128)

    # executive_summary
    exec_sum = data.get("executive_summary")
    if not isinstance(exec_sum, dict):
        errors.append("root.executive_summary: required object is missing or invalid")
    else:
        allowed_es = {"headline", "problem", "approach", "breaking_changes", "follow_ups"}
        for k in exec_sum:
            if k not in allowed_es:
                errors.append(f"root.executive_summary.{k}: unknown field")
        headline_val = _check_str(
            exec_sum, "headline", "root.executive_summary", errors, required=True, min_len=5, max_len=240
        )
        if headline_val is not None and ("\n" in headline_val or "\r" in headline_val):
            errors.append("root.executive_summary.headline: must be a single line without newline characters")
        _check_str(exec_sum, "problem", "root.executive_summary", errors, required=True, min_len=5, max_len=2000)
        _check_str(exec_sum, "approach", "root.executive_summary", errors, required=True, min_len=5, max_len=2500)
        for arr_key in ("breaking_changes", "follow_ups"):
            if arr_key in exec_sum:
                arr = exec_sum[arr_key]
                if not isinstance(arr, list) or len(arr) > 20:
                    errors.append(f"root.executive_summary.{arr_key}: must be a list of at most 20 strings")
                else:
                    for idx, item in enumerate(arr):
                        if not isinstance(item, str) or not (1 <= len(item.strip()) <= 500):
                            errors.append(f"root.executive_summary.{arr_key}[{idx}]: must be a non-empty string (<= 500 chars)")

    # issue_traceability (optional)
    if "issue_traceability" in data and data["issue_traceability"] is not None:
        it = data["issue_traceability"]
        if not isinstance(it, dict):
            errors.append("root.issue_traceability: must be an object")
        else:
            allowed_it = {"issue_number", "issue_title", "issue_url", "acceptance_criteria"}
            for k in it:
                if k not in allowed_it:
                    errors.append(f"root.issue_traceability.{k}: unknown field")
            if "issue_number" in it and it["issue_number"] is not None:
                if isinstance(it["issue_number"], bool) or not isinstance(it["issue_number"], int) or it["issue_number"] < 1:
                    errors.append("root.issue_traceability.issue_number: must be a positive integer or null")
            _check_str(it, "issue_title", "root.issue_traceability", errors, max_len=240)
            url_val = _check_str(it, "issue_url", "root.issue_traceability", errors, max_len=500)
            if url_val and not safe_url(url_val):
                errors.append("root.issue_traceability.issue_url: must be a valid http(s) URL")
            if "acceptance_criteria" in it:
                ac_list = it["acceptance_criteria"]
                if not isinstance(ac_list, list) or len(ac_list) > 30:
                    errors.append("root.issue_traceability.acceptance_criteria: must be a list of at most 30 items")
                else:
                    allowed_ac = {"criterion", "status", "evidence_files", "notes"}
                    for idx, ac in enumerate(ac_list):
                        ac_path = f"root.issue_traceability.acceptance_criteria[{idx}]"
                        if not isinstance(ac, dict):
                            errors.append(f"{ac_path}: must be an object")
                            continue
                        for k in ac:
                            if k not in allowed_ac:
                                errors.append(f"{ac_path}.{k}: unknown field")
                        _check_str(ac, "criterion", ac_path, errors, required=True, min_len=1, max_len=500)
                        status = _check_str(ac, "status", ac_path, errors, required=True, min_len=1, max_len=32)
                        if status is not None and status not in VALID_CRITERION_STATUS:
                            errors.append(f"{ac_path}.status: invalid value '{status}'")
                        _check_str(ac, "notes", ac_path, errors, max_len=600)
                        if "evidence_files" in ac:
                            ef = ac["evidence_files"]
                            if not isinstance(ef, list) or len(ef) > 30:
                                errors.append(f"{ac_path}.evidence_files: must be a list of at most 30 file paths")
                            else:
                                for fidx, fp in enumerate(ef):
                                    if not isinstance(fp, str) or not (1 <= len(fp.strip()) <= 300):
                                        errors.append(f"{ac_path}.evidence_files[{fidx}]: must be a valid path string")

    # walkthrough_groups
    groups = data.get("walkthrough_groups")
    if not isinstance(groups, list) or not (1 <= len(groups) <= 24):
        errors.append("root.walkthrough_groups: must be a non-empty list of 1..24 groups")
    else:
        seen_ids: set[str] = set()
        allowed_grp = {"id", "title", "layer", "risk_focus", "summary", "scrutinize", "files"}
        allowed_file = {"path", "role", "anchor_hint"}
        for idx, grp in enumerate(groups):
            g_path = f"root.walkthrough_groups[{idx}]"
            if not isinstance(grp, dict):
                errors.append(f"{g_path}: must be an object")
                continue
            for k in grp:
                if k not in allowed_grp:
                    errors.append(f"{g_path}.{k}: unknown field")
            gid = _check_str(grp, "id", g_path, errors, required=True, min_len=1, max_len=64)
            if gid is not None:
                if not _GROUP_ID_RE.fullmatch(gid):
                    errors.append(f"{g_path}.id: must be lowercase kebab-case matching ^[a-z0-9][a-z0-9-]{{0,63}}$")
                elif gid in seen_ids:
                    errors.append(f"{g_path}.id: duplicate group id '{gid}'")
                seen_ids.add(gid)
            _check_str(grp, "title", g_path, errors, required=True, min_len=2, max_len=160)
            layer = _check_str(grp, "layer", g_path, errors, required=True, min_len=1, max_len=32)
            if layer is not None and layer not in VALID_LAYERS:
                errors.append(f"{g_path}.layer: invalid layer '{layer}'")
            rf = _check_str(grp, "risk_focus", g_path, errors, required=False, max_len=16)
            if rf is not None and rf not in VALID_RISK_FOCUS:
                errors.append(f"{g_path}.risk_focus: invalid risk_focus '{rf}'")
            _check_str(grp, "summary", g_path, errors, required=True, min_len=5, max_len=2000)

            scr = grp.get("scrutinize")
            if not isinstance(scr, list) or len(scr) > 12:
                errors.append(f"{g_path}.scrutinize: must be a list of at most 12 strings")
            else:
                for sidx, item in enumerate(scr):
                    if not isinstance(item, str) or not (1 <= len(item.strip()) <= 500):
                        errors.append(f"{g_path}.scrutinize[{sidx}]: must be a non-empty string (<= 500 chars)")

            gfiles = grp.get("files")
            if not isinstance(gfiles, list) or not (1 <= len(gfiles) <= 100):
                errors.append(f"{g_path}.files: must be a non-empty list of 1..100 file entries")
            else:
                for fidx, fitem in enumerate(gfiles):
                    f_path = f"{g_path}.files[{fidx}]"
                    if not isinstance(fitem, dict):
                        errors.append(f"{f_path}: must be an object")
                        continue
                    for k in fitem:
                        if k not in allowed_file:
                            errors.append(f"{f_path}.{k}: unknown field")
                    _check_str(fitem, "path", f_path, errors, required=True, min_len=1, max_len=300)
                    _check_str(fitem, "role", f_path, errors, required=True, min_len=1, max_len=400)
                    _check_str(fitem, "anchor_hint", f_path, errors, max_len=120)

    # diagrams (optional)
    if "diagrams" in data and data["diagrams"] is not None:
        diagrams = data["diagrams"]
        if not isinstance(diagrams, list) or len(diagrams) > 4:
            errors.append("root.diagrams: must be a list of at most 4 diagrams")
        else:
            allowed_diag = {"title", "caption", "mermaid"}
            for idx, diag in enumerate(diagrams):
                d_path = f"root.diagrams[{idx}]"
                if not isinstance(diag, dict):
                    errors.append(f"{d_path}: must be an object")
                    continue
                for k in diag:
                    if k not in allowed_diag:
                        errors.append(f"{d_path}.{k}: unknown field")
                _check_str(diag, "title", d_path, errors, required=True, min_len=2, max_len=160)
                _check_str(diag, "caption", d_path, errors, max_len=400)
                mermaid_src = _check_str(diag, "mermaid", d_path, errors, required=True, min_len=5, max_len=4000)
                if mermaid_src and _UNSAFE_MERMAID_RE.search(mermaid_src):
                    errors.append(f"{d_path}.mermaid: disallowed raw HTML or script directive detected")

    # reviewer_notes (optional)
    if "reviewer_notes" in data and data["reviewer_notes"] is not None:
        notes = data["reviewer_notes"]
        if not isinstance(notes, list) or len(notes) > 15:
            errors.append("root.reviewer_notes: must be a list of at most 15 strings")
        else:
            for idx, note in enumerate(notes):
                if not isinstance(note, str) or not (1 <= len(note.strip()) <= 500):
                    errors.append(f"root.reviewer_notes[{idx}]: must be a non-empty string (<= 500 chars)")

    # Secret scanner across entire payload
    _scan_secrets_recursive(data, "root", errors)
    return errors


def load_and_validate_narrative(
    raw_text: str,
    *,
    current_head_sha: str | None = None,
    changed_files: list[str] | tuple[str, ...] | None = None,
    source_author: str = "",
    source_url: str = "",
) -> NarrativeResult:
    """Parse, validate, check staleness, and reconcile diff coverage for a narrative payload."""
    result = NarrativeResult(
        present=bool(raw_text and raw_text.strip()),
        current_sha=(current_head_sha or "").strip(),
        source_author=source_author,
        source_url=source_url,
    )
    raw_bytes = (raw_text or "").encode("utf-8", errors="replace")
    if len(raw_bytes) > MAX_NARRATIVE_BYTES:
        result.present = True
        result.errors.append(
            f"Narrative payload exceeds maximum allowed size of {MAX_NARRATIVE_BYTES} bytes (got {len(raw_bytes)})."
        )
        return result

    if not result.present:
        return result

    json_text = raw_text.strip()
    if NARRATIVE_MARKER in json_text:
        extracted = extract_narrative_json_from_comment(json_text)
        if extracted is None:
            result.errors.append(
                f"Found {NARRATIVE_MARKER} marker but no fenced ```json ... ``` block followed it."
            )
            return result
        json_text = extracted

    try:
        parsed = json.loads(json_text)
    except json.JSONDecodeError as exc:
        result.errors.append(f"Invalid narrative JSON: {exc}")
        return result

    validation_errors = validate_narrative(parsed)
    if validation_errors:
        result.errors.extend(validation_errors)
        return result

    result.valid = True
    result.data = parsed
    result.narrative_sha = str(parsed.get("head_sha", "")).strip()

    if result.current_sha and result.narrative_sha:
        result.is_stale = not sha_matches(result.narrative_sha, result.current_sha)

    if changed_files is not None:
        actual_set = {normalize_posix(p) for p in changed_files if normalize_posix(p)}
        referenced_set: set[str] = set()
        for grp in parsed.get("walkthrough_groups", []):
            for fitem in grp.get("files", []):
                norm = normalize_posix(str(fitem.get("path", "")))
                if norm:
                    referenced_set.add(norm)
        result.uncovered_files = sorted(actual_set - referenced_set)
        result.phantom_files = sorted(referenced_set - actual_set)

    return result
