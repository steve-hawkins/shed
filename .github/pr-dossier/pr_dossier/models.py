"""Core data structures, markers, escaping, URL validation, and secret guards."""

from __future__ import annotations

import base64
import hashlib
import html
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parent
PR_DOSSIER_DIR = PACKAGE_DIR.parent
DEFAULT_SCHEMA_PATH = PR_DOSSIER_DIR / "narrative-schema.json"

NARRATIVE_MARKER = "<!-- shed-pr-dossier-narrative:v1 -->"
CRITIC_MARKER = "<!-- shed-critic-report -->"
STICKY_COMMENT_MARKER = "<!-- shed-pr-dossier-comment -->"

# Pinned Mermaid CDN asset for progressive diagram rendering (offline falls back to <pre>)
MERMAID_VERSION = "11.4.1"
MERMAID_CDN_URL = f"https://cdn.jsdelivr.net/npm/mermaid@{MERMAID_VERSION}/dist/mermaid.min.js"
# SHA-384 integrity hash for mermaid@11.4.1/dist/mermaid.min.js
MERMAID_CDN_SRI = "sha384-rbtjAdnIQE/aQJGEgXrVUlMibdfTSa4PQju4HDhN3sR2PmaKFzhEafuePsl9H/9I"

PILLAR_ORDER = (
    "reliability",
    "security",
    "performance_efficiency",
    "operational_excellence",
    "cost_optimisation",
    "sustainability",
)

LAYER_ORDER = (
    "domain",
    "application",
    "infrastructure",
    "edge",
    "worker",
    "platform",
    "tests",
    "control-plane",
    "observability",
    "supply-chain",
    "docs",
    "other",
)

RISK_TIER_COLORS = {
    "Low": "#10b981",
    "Medium": "#f59e0b",
    "High": "#f97316",
    "Critical": "#ef4444",
}

MAX_NARRATIVE_BYTES = 128 * 1024

# Secret detection patterns (kept conservative to avoid false positives while catching real credentials)
_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,})\b")),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("private-key-block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("provider-api-key", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{35})\b")),
    ("bearer-token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{24,}={0,2}\b")),
    (
        "connection-string-password",
        re.compile(
            r"(?i)(?:Host=|Server=|Data Source=)[^\n;]{0,200};[^\n]{0,200}(?:Password|Pwd)\s*=\s*[^\s;\"']{4,}"
        ),
    ),
    (
        "inline-password-assignment",
        re.compile(
            r"(?i)\b(?:Password|Pwd)\s*=\s*(?!<|\$\{|your[-_]|placeholder|redacted|example|\*{3,})[A-Za-z0-9!@#$%^&*._-]{6,}"
        ),
    ),
)


class DossierError(Exception):
    """Raised when PR dossier input validation or rendering fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def normalize_posix(path: str) -> str:
    """Normalize a repository-relative path into clean POSIX form."""
    cleaned = path.replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned:
        return ""
    norm = posixpath.normpath(cleaned)
    return "" if norm == "." else norm


def github_diff_anchor(posix_path: str) -> str:
    """Return GitHub's PR Files Changed anchor (`#diff-<sha256>`) for a repo-relative path."""
    norm = normalize_posix(posix_path)
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()
    return f"#diff-{digest}"


def github_pr_file_url(pr_url: str, posix_path: str) -> str:
    """Build a clickable deep link to a specific file in GitHub's PR Files Changed view."""
    safe = safe_url(pr_url)
    if not safe:
        return ""
    base = safe.rstrip("/")
    return f"{base}/files{github_diff_anchor(posix_path)}"


def escape_html(value: Any) -> str:
    """Escape text for safe HTML body interpolation."""
    return html.escape("" if value is None else str(value), quote=True)


def escape_attr(value: Any) -> str:
    """Escape text for safe double-quoted HTML attribute interpolation."""
    return escape_html(value).replace("\n", " ").replace("\r", " ")


def safe_url(url: str | None, *, allow_relative: bool = False) -> str:
    """Validate URL scheme to prevent javascript:/data: XSS injection."""
    if not url or not isinstance(url, str):
        return ""
    trimmed = url.strip()
    if not trimmed:
        return ""
    lower = trimmed.lower()
    if lower.startswith("https://") or lower.startswith("http://"):
        return trimmed
    if allow_relative and not lower.startswith(("//", "javascript:", "data:", "vbscript:")):
        if re.match(r"^[A-Za-z0-9._/~#?&=+%-]+$", trimmed):
            return trimmed
    return ""


def find_secret_matches(text: str) -> list[str]:
    """Return list of secret rule names matched in `text` (never returns the secret value)."""
    if not text:
        return []
    hits: list[str] = []
    for name, pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            hits.append(name)
    return hits


def redact_secrets(text: str) -> str:
    """Replace any matched secret pattern with a deterministic redaction placeholder."""
    if not text:
        return ""
    out = text
    for name, pattern in _SECRET_PATTERNS:
        out = pattern.sub(f"[REDACTED:{name}]", out)
    return out


def compute_script_csp_hash(script_body: str) -> str:
    """Compute a CSP `sha256-...` source expression for an inline script block."""
    digest = hashlib.sha256(script_body.encode("utf-8")).digest()
    encoded = base64.b64encode(digest).decode("ascii")
    return f"'sha256-{encoded}'"


def build_csp_meta_tag(*, inline_script_hash: str | None = None, allow_mermaid_cdn: bool = True) -> str:
    """Build a strict Content-Security-Policy meta tag for single-file HTML dossiers."""
    script_sources: list[str] = []
    if inline_script_hash:
        script_sources.append(inline_script_hash)
    else:
        script_sources.append("'unsafe-inline'")
    if allow_mermaid_cdn:
        script_sources.append("https://cdn.jsdelivr.net")
    policy = "; ".join(
        [
            "default-src 'none'",
            f"script-src {' '.join(script_sources)}",
            "style-src 'unsafe-inline'",
            "img-src 'self' data:",
            "font-src 'self'",
            "connect-src 'none'",
            "object-src 'none'",
            "base-uri 'none'",
            "form-action 'none'",
        ]
    )
    return f'<meta http-equiv="Content-Security-Policy" content="{escape_attr(policy)}">'


def sha_matches(sha_a: str | None, sha_b: str | None) -> bool:
    """Return True when two git SHAs refer to the same commit (supports 7+ char prefix match)."""
    if not sha_a or not sha_b:
        return False
    a = sha_a.strip().lower()
    b = sha_b.strip().lower()
    if len(a) < 7 or len(b) < 7:
        return False
    if not (re.fullmatch(r"[0-9a-f]{7,40}", a) and re.fullmatch(r"[0-9a-f]{7,40}", b)):
        return False
    return a.startswith(b) or b.startswith(a)


@dataclass(frozen=True)
class FileChange:
    path: str
    status: str = "M"
    additions: int = 0
    deletions: int = 0
    is_binary: bool = False
    old_path: str | None = None
    layer: str = "other"


@dataclass(frozen=True)
class CheckRun:
    name: str
    status: str  # completed, in_progress, queued, pending
    conclusion: str  # success, failure, neutral, cancelled, skipped, timed_out, action_required, pending
    url: str = ""


@dataclass(frozen=True)
class PRMetadata:
    repo: str = "steve-hawkins/shed"
    pr_number: int | None = None
    title: str = "Local Branch Diff Dossier"
    pr_url: str = ""
    author: str = ""
    base_branch: str = "main"
    head_branch: str = ""
    base_sha: str = ""
    head_sha: str = ""
    state: str = "open"  # open, closed, merged
    merged_at: str = ""
    updated_at: str = ""
    check_runs: tuple[CheckRun, ...] = ()
    workflow_run_url: str = ""
    pages_base_url: str = ""


@dataclass(frozen=True)
class CriticFinding:
    category: str
    location: str
    description: str
    raw: str = ""


@dataclass(frozen=True)
class CriticReport:
    verdict: str = "PENDING"  # PASS, FAIL, PENDING
    scope_assessed: str = ""
    blocking_count: int = 0
    non_blocking_count: int = 0
    deterministic_risk: str = ""
    blast_radius_summary: str = ""
    elevated_waf_pillars: str = ""
    qualitative_delta: str = ""
    blocking_findings: tuple[CriticFinding, ...] = ()
    non_blocking_observations: tuple[CriticFinding, ...] = ()
    author: str = ""
    comment_url: str = ""
    updated_at: str = ""
    present: bool = False


@dataclass
class NarrativeResult:
    present: bool = False
    valid: bool = False
    data: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    is_stale: bool = False
    narrative_sha: str = ""
    current_sha: str = ""
    uncovered_files: list[str] = field(default_factory=list)
    phantom_files: list[str] = field(default_factory=list)
    source_author: str = ""
    source_url: str = ""
