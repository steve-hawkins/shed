#!/usr/bin/env python3
"""CLI entrypoint for managing the Shed GitHub Pages PR Review Hub & Changelog tree.

Operations:
  - publish-open: writes pr-<n>/index.html, updates manifest.json, renders /index.html & /changelog/index.html
  - archive-merged: archives final dossier to changelog/pr-<n>/index.html, removes pr-<n>/, updates manifest & indexes
  - cleanup-closed: deletes unmerged closed pr-<n>/, removes from open_prs, updates manifest & indexes
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from pr_dossier.hub_renderer import archive_merged_pr, cleanup_closed_pr, publish_open_pr  # noqa: E402
from pr_dossier.models import DossierError  # noqa: E402


def _load_entry_json(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    if not path.is_file():
        raise DossierError(f"Entry metadata JSON not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DossierError(f"Failed to read entry metadata JSON ({path}): {exc}") from exc
    if not isinstance(data, dict):
        raise DossierError(f"Entry metadata JSON must be an object: {path}")
    return data


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Update the Shed GitHub Pages PR Review Hub and Changelog.")
    parser.add_argument(
        "action",
        choices=("publish-open", "archive-merged", "cleanup-closed"),
        help="Hub update operation to execute.",
    )
    parser.add_argument("--site-dir", type=Path, required=True, help="Root directory of the gh-pages checkout.")
    parser.add_argument("--pr-number", type=int, required=True, help="GitHub pull request number.")
    parser.add_argument("--repo", default="steve-hawkins/shed", help="Repository full name (owner/repo).")
    parser.add_argument("--dossier-html", type=Path, default=None, help="Rendered PR dossier HTML path.")
    parser.add_argument("--entry-json", type=Path, default=None, help="PR hub entry metadata JSON path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        entry = _load_entry_json(args.entry_json)
        if args.action == "publish-open":
            if args.dossier_html is None:
                raise DossierError("publish-open requires --dossier-html.")
            manifest = publish_open_pr(
                args.site_dir,
                args.pr_number,
                args.dossier_html,
                entry,
                repo=args.repo,
            )
            sys.stdout.write(
                f"Published open PR #{args.pr_number} -> {args.site_dir}/pr-{args.pr_number}/index.html "
                f"(open={len(manifest['open_prs'])}, merged={len(manifest['merged_prs'])})\n"
            )
        elif args.action == "archive-merged":
            manifest = archive_merged_pr(
                args.site_dir,
                args.pr_number,
                entry,
                dossier_html=args.dossier_html,
                repo=args.repo,
            )
            sys.stdout.write(
                f"Archived merged PR #{args.pr_number} -> {args.site_dir}/changelog/pr-{args.pr_number}/index.html "
                f"(open={len(manifest['open_prs'])}, merged={len(manifest['merged_prs'])})\n"
            )
        else:
            manifest = cleanup_closed_pr(
                args.site_dir,
                args.pr_number,
                repo=args.repo,
            )
            sys.stdout.write(
                f"Cleaned up closed PR #{args.pr_number} from {args.site_dir} "
                f"(open={len(manifest['open_prs'])}, merged={len(manifest['merged_prs'])})\n"
            )
    except DossierError as exc:
        sys.stderr.write(f"error: {exc.message}\n")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
