#!/usr/bin/env python3
"""CLI entrypoint for Shed Deterministic Change Risk & Well-Architected Scorer.

Privacy invariant:
  Never emits raw diff lines, source code snippets, or secret values into JSON,
  Markdown, or summary outputs — only structured metadata, file paths, rule IDs,
  scores, and review prompts.

Zero external dependencies (Python 3.11+ standard library only).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from change_risk import (  # noqa: E402
    DEFAULT_POLICY_PATH,
    ChangeRiskError,
    build_project_graph,
    collect_git_diff,
    load_policy,
    render_json,
    render_markdown,
    render_summary,
    resolve_repo_root,
    score_change,
)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compute deterministic Change Risk & Well-Architected Framework scores for a git diff."
    )
    parser.add_argument("--repo-root", type=Path, default=None, help="Repository root path (auto-detected via git).")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY_PATH, help="Path to risk-policy.json.")
    parser.add_argument("--base", dest="base_ref", default=None, help="Base git ref/SHA (requires --head).")
    parser.add_argument("--head", dest="head_ref", default=None, help="Head git ref/SHA (requires --base).")
    parser.add_argument("--staged", action="store_true", help="Score staged changes only.")
    parser.add_argument("--working-tree", action="store_true", help="Score HEAD vs working tree (including untracked files).")
    parser.add_argument(
        "--format",
        choices=("markdown", "json", "summary"),
        default="markdown",
        help="Primary stdout output format (default: markdown).",
    )
    parser.add_argument("--expanded", action="store_true", help="Force expanded Markdown layout even for Low-risk diffs.")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path to write JSON report.")
    parser.add_argument("--markdown-out", type=Path, default=None, help="Optional path to write Markdown report.")
    parser.add_argument(
        "--fail-above",
        type=int,
        default=None,
        help="Optional threshold (0-100). Exit 2 if overall_score > threshold; advisory (exit 0) when omitted.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.fail_above is not None and not (0 <= args.fail_above <= 100):
        sys.stderr.write("error: --fail-above must be between 0 and 100.\n")
        return 1

    if sum(bool(x) for x in (bool(args.base_ref or args.head_ref), args.staged, args.working_tree)) > 1:
        sys.stderr.write("error: --base/--head, --staged, and --working-tree are mutually exclusive.\n")
        return 1

    try:
        repo_root = args.repo_root.resolve() if args.repo_root else resolve_repo_root()
        policy = load_policy(args.policy)
        diff = collect_git_diff(
            repo_root,
            base_ref=args.base_ref,
            head_ref=args.head_ref,
            staged=args.staged,
            working_tree=args.working_tree,
        )
        projects = build_project_graph(repo_root, policy)
        report = score_change(diff, projects, policy)
    except ChangeRiskError as exc:
        sys.stderr.write(f"error: {exc.message}\n")
        return 1

    md_text = render_markdown(report, force_expanded=args.expanded)
    json_text = render_json(report)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json_text, encoding="utf-8")

    if args.markdown_out is not None:
        args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_out.write_text(md_text, encoding="utf-8")

    if args.format == "json":
        sys.stdout.write(json_text)
    elif args.format == "summary":
        sys.stdout.write(render_summary(report))
    else:
        sys.stdout.write(md_text)

    if args.fail_above is not None and report["overall_score"] > args.fail_above:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
