#!/usr/bin/env python3
"""CLI entrypoint for Shed Interactive PR Dossier Renderer.

Zero external dependencies (Python 3.11+ standard library only).
Privacy invariant: never embeds raw diff dumps or secret values into HTML.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
CHANGE_RISK_DIR = SCRIPT_DIR.parent / "change-risk"
for _p in (str(SCRIPT_DIR), str(CHANGE_RISK_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from pr_dossier.critic_parser import parse_critic_report  # noqa: E402
from pr_dossier.html_renderer import render_pr_dossier_html, render_sticky_pr_comment  # noqa: E402
from pr_dossier.models import (  # noqa: E402
    CheckRun,
    CriticReport,
    DossierError,
    FileChange,
    NarrativeResult,
    PRMetadata,
    normalize_posix,
)
from pr_dossier.narrative import format_narrative_comment, load_and_validate_narrative  # noqa: E402


def _load_json_file(path: Path, label: str) -> Any:
    if not path.is_file():
        raise DossierError(f"{label} file not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DossierError(f"Failed to read {label} ({path}): {exc}") from exc


def _resolve_git_head_sha(repo_root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except OSError:
        pass
    return ""


def _resolve_git_branch(repo_root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except OSError:
        pass
    return ""


def _collect_change_risk_and_files(
    *,
    repo_root: Path | None,
    change_risk_json: Path | None,
    files_json: Path | None,
    base_ref: str | None,
    head_ref: str | None,
    staged: bool,
    working_tree: bool,
) -> tuple[dict[str, Any], list[FileChange], Path]:
    from change_risk import (
        DEFAULT_POLICY_PATH,
        ChangeRiskError,
        build_project_graph,
        collect_git_diff,
        load_policy,
        resolve_repo_root,
        score_change,
    )

    try:
        resolved_root = repo_root.resolve() if repo_root else resolve_repo_root()
    except ChangeRiskError:
        resolved_root = Path.cwd().resolve()

    policy = load_policy(DEFAULT_POLICY_PATH)
    files: list[FileChange] = []
    report: dict[str, Any]

    if change_risk_json is not None:
        raw_report = _load_json_file(change_risk_json, "change-risk JSON")
        if not isinstance(raw_report, dict):
            raise DossierError(f"Invalid change-risk JSON object in {change_risk_json}")
        report = raw_report
    else:
        try:
            diff = collect_git_diff(
                resolved_root,
                base_ref=base_ref,
                head_ref=head_ref,
                staged=staged,
                working_tree=working_tree,
            )
            projects = build_project_graph(resolved_root, policy)
            report = score_change(diff, projects, policy)
        except ChangeRiskError as exc:
            raise DossierError(f"Change risk scoring failed: {exc.message}") from exc

        layer_map = _layer_by_file(report)
        files = [
            FileChange(
                path=normalize_posix(f.path),
                status=f.status,
                additions=f.additions,
                deletions=f.deletions,
                is_binary=f.is_binary,
                old_path=f.old_path,
                layer=layer_map.get(normalize_posix(f.path), "other"),
            )
            for f in diff.files
        ]

    if files_json is not None:
        raw_files = _load_json_file(files_json, "files JSON")
        if not isinstance(raw_files, list):
            raise DossierError(f"Expected JSON array in {files_json}")
        layer_map = _layer_by_file(report)
        files = []
        for item in raw_files:
            if not isinstance(item, dict) or not item.get("path"):
                continue
            norm = normalize_posix(str(item["path"]))
            files.append(
                FileChange(
                    path=norm,
                    status=str(item.get("status", "M"))[:1].upper() or "M",
                    additions=int(item.get("additions", 0)),
                    deletions=int(item.get("deletions", 0)),
                    is_binary=bool(item.get("is_binary", False)),
                    old_path=item.get("old_path"),
                    layer=layer_map.get(norm, "other"),
                )
            )
    elif not files:
        # Match report diff_scope when no explicit diff flags were supplied
        eff_base, eff_head, eff_staged, eff_wt = base_ref, head_ref, staged, working_tree
        if not any((eff_base, eff_head, eff_staged, eff_wt)):
            scope = report.get("diff_scope") if isinstance(report.get("diff_scope"), dict) else {}
            scope_mode = str(scope.get("mode") or "")
            if scope_mode == "staged":
                eff_staged = True
            elif scope_mode == "working-tree":
                eff_wt = True
            elif scope_mode == "commit-range" and scope.get("base_ref") and scope.get("head_ref"):
                eff_base = str(scope["base_ref"])
                eff_head = str(scope["head_ref"])
        try:
            diff = collect_git_diff(
                resolved_root,
                base_ref=eff_base,
                head_ref=eff_head,
                staged=eff_staged,
                working_tree=eff_wt,
            )
            layer_map = _layer_by_file(report)
            files = [
                FileChange(
                    path=normalize_posix(f.path),
                    status=f.status,
                    additions=f.additions,
                    deletions=f.deletions,
                    is_binary=f.is_binary,
                    old_path=f.old_path,
                    layer=layer_map.get(normalize_posix(f.path), "other"),
                )
                for f in diff.files
            ]
        except ChangeRiskError:
            seen: set[str] = set()
            for area in report.get("impact_areas", []):
                lyr = str(area.get("layer", "other"))
                for fp in area.get("files", []):
                    norm = normalize_posix(str(fp))
                    if norm and norm not in seen:
                        seen.add(norm)
                        files.append(FileChange(path=norm, layer=lyr))

    return report, files, resolved_root


def _layer_by_file(report: dict[str, Any]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for area in report.get("impact_areas", []):
        layer = str(area.get("layer", "other"))
        for fp in area.get("files", []):
            norm = normalize_posix(str(fp))
            if norm and norm not in mapping:
                mapping[norm] = layer
    return mapping


def _load_pr_meta(path: Path | None, repo_root: Path) -> PRMetadata:
    if path is None:
        return PRMetadata(
            head_branch=_resolve_git_branch(repo_root),
            head_sha=_resolve_git_head_sha(repo_root),
        )
    raw = _load_json_file(path, "PR metadata JSON")
    if not isinstance(raw, dict):
        raise DossierError(f"Expected JSON object in {path}")
    runs: list[CheckRun] = []
    for item in raw.get("check_runs", []) or []:
        if isinstance(item, dict) and item.get("name"):
            runs.append(
                CheckRun(
                    name=str(item["name"]),
                    status=str(item.get("status", "completed")),
                    conclusion=str(item.get("conclusion") or item.get("status") or "pending"),
                    url=str(item.get("url") or item.get("html_url") or ""),
                )
            )
    pr_num_raw = raw.get("pr_number")
    pr_num = int(pr_num_raw) if isinstance(pr_num_raw, int) and not isinstance(pr_num_raw, bool) else None
    return PRMetadata(
        repo=str(raw.get("repo") or "steve-hawkins/shed"),
        pr_number=pr_num,
        title=str(raw.get("title") or (f"Pull Request #{pr_num}" if pr_num else "Local Branch Diff Dossier")),
        pr_url=str(raw.get("pr_url") or ""),
        author=str(raw.get("author") or ""),
        base_branch=str(raw.get("base_branch") or "main"),
        head_branch=str(raw.get("head_branch") or ""),
        base_sha=str(raw.get("base_sha") or ""),
        head_sha=str(raw.get("head_sha") or _resolve_git_head_sha(repo_root)),
        state=str(raw.get("state") or "open"),
        merged_at=str(raw.get("merged_at") or ""),
        updated_at=str(raw.get("updated_at") or ""),
        check_runs=tuple(runs),
        workflow_run_url=str(raw.get("workflow_run_url") or ""),
        pages_base_url=str(raw.get("pages_base_url") or ""),
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Render a self-contained interactive Shed PR Dossier HTML file.")
    parser.add_argument("--repo-root", type=Path, default=None, help="Repository root path (auto-detected via git).")
    parser.add_argument("--change-risk-json", type=Path, default=None, help="Optional pre-computed score-change-risk.py JSON.")
    parser.add_argument("--files-json", type=Path, default=None, help="Optional JSON array of changed files ({path, status, additions, deletions}).")
    parser.add_argument("--base", dest="base_ref", default=None, help="Base git ref/SHA (requires --head).")
    parser.add_argument("--head", dest="head_ref", default=None, help="Head git ref/SHA (requires --base).")
    parser.add_argument("--staged", action="store_true", help="Inspect staged changes only.")
    parser.add_argument("--working-tree", action="store_true", help="Inspect HEAD vs working tree.")
    parser.add_argument("--pr-meta-json", type=Path, default=None, help="Optional PR metadata and check-runs JSON.")
    parser.add_argument("--narrative", type=Path, default=None, help="Optional documenter narrative JSON or comment Markdown file.")
    parser.add_argument("--critic-report", type=Path, default=None, help="Optional standalone Critic Markdown file.")
    parser.add_argument("--critic-author", default="", help="Optional Critic comment author login.")
    parser.add_argument("--critic-url", default="", help="Optional Critic source comment URL.")
    parser.add_argument("--hub-url", default="", help="Optional relative or absolute link to the PR Review Hub.")
    parser.add_argument("--preview-url", default="", help="Optional published Pages preview URL (used in sticky comment).")
    parser.add_argument("--out", type=Path, default=None, help="Output HTML file path (required unless --validate-only).")
    parser.add_argument("--sticky-comment-out", type=Path, default=None, help="Optional path to write compact sticky PR comment Markdown.")
    parser.add_argument("--format-comment-out", type=Path, default=None, help="Optional path to write formatted narrative marker comment Markdown.")
    parser.add_argument("--validate-only", action="store_true", help="Validate --narrative JSON against schema and secret guard without rendering HTML.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.validate_only:
        if args.narrative is None or not args.narrative.is_file():
            sys.stderr.write("error: --validate-only requires an existing --narrative file.\n")
            return 1
        raw_text = args.narrative.read_text(encoding="utf-8")
        res = load_and_validate_narrative(raw_text)
        if not res.valid:
            sys.stderr.write("Narrative validation FAILED:\n")
            for err in res.errors:
                sys.stderr.write(f"  - {err}\n")
            return 1
        if args.format_comment_out is not None:
            args.format_comment_out.parent.mkdir(parents=True, exist_ok=True)
            args.format_comment_out.write_text(format_narrative_comment(res.data), encoding="utf-8")
        sys.stdout.write(f"Narrative OK (schema v{res.data['schema_version']}, head_sha={res.narrative_sha[:12]}, groups={len(res.data['walkthrough_groups'])}).\n")
        return 0

    if args.out is None:
        sys.stderr.write("error: --out <path> is required unless --validate-only is set.\n")
        return 1

    try:
        change_risk, files, repo_root = _collect_change_risk_and_files(
            repo_root=args.repo_root,
            change_risk_json=args.change_risk_json,
            files_json=args.files_json,
            base_ref=args.base_ref,
            head_ref=args.head_ref,
            staged=args.staged,
            working_tree=args.working_tree,
        )
        pr_meta = _load_pr_meta(args.pr_meta_json, repo_root)

        narrative = NarrativeResult()
        if args.narrative is not None and args.narrative.is_file():
            raw_narr = args.narrative.read_text(encoding="utf-8")
            narrative = load_and_validate_narrative(
                raw_narr,
                current_head_sha=pr_meta.head_sha,
                changed_files=[f.path for f in files],
            )
            if args.format_comment_out is not None and narrative.valid:
                args.format_comment_out.parent.mkdir(parents=True, exist_ok=True)
                args.format_comment_out.write_text(format_narrative_comment(narrative.data), encoding="utf-8")

        critic = CriticReport()
        if args.critic_report is not None and args.critic_report.is_file():
            raw_critic = args.critic_report.read_text(encoding="utf-8")
            critic = parse_critic_report(
                raw_critic,
                author=args.critic_author,
                comment_url=args.critic_url,
            )

        html_doc = render_pr_dossier_html(
            change_risk=change_risk,
            files=files,
            pr_meta=pr_meta,
            narrative=narrative,
            critic=critic,
            hub_relative_url=args.hub_url,
        )
    except DossierError as exc:
        sys.stderr.write(f"error: {exc.message}\n")
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(html_doc, encoding="utf-8")

    if args.sticky_comment_out is not None:
        comment_md = render_sticky_pr_comment(
            pr_meta=pr_meta,
            change_risk=change_risk,
            narrative=narrative,
            critic=critic,
            preview_url=args.preview_url,
            hub_url=pr_meta.pages_base_url or args.hub_url,
            artifact_url=pr_meta.workflow_run_url,
        )
        args.sticky_comment_out.parent.mkdir(parents=True, exist_ok=True)
        args.sticky_comment_out.write_text(comment_md, encoding="utf-8")

    sys.stdout.write(
        f"Rendered PR Dossier -> {args.out} "
        f"(risk={change_risk.get('overall_score', 0)}/100 {change_risk.get('risk_tier', 'Low')}, "
        f"files={len(files)}, narrative={'valid' if narrative.valid else ('invalid' if narrative.present else 'none')}, "
        f"critic={critic.verdict})\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
