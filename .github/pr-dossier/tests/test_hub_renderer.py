"""Unit tests for GitHub Pages PR Review Hub & Merged PR Changelog manager."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import HUB_CLI

from pr_dossier import (
    DossierError,
    archive_merged_pr,
    cleanup_closed_pr,
    load_manifest,
    publish_open_pr,
)


class TestHubRendererAndManager(unittest.TestCase):
    def test_open_update_merge_archive_and_close_cleanup_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site_dir = root / "gh-pages"
            dossier_10 = root / "pr10.html"
            dossier_11 = root / "pr11.html"
            dossier_10.write_text("<html><body>PR 10 v1</body></html>", encoding="utf-8")
            dossier_11.write_text("<html><body>PR 11</body></html>", encoding="utf-8")

            # 1. Publish two open PRs
            publish_open_pr(
                site_dir,
                10,
                dossier_10,
                {
                    "title": "Add domain carbon calculator",
                    "pr_url": "https://github.com/steve-hawkins/shed/pull/10",
                    "author": "steve-hawkins",
                    "overall_score": 44,
                    "risk_tier": "Medium",
                    "has_narrative": True,
                    "critic_verdict": "PASS",
                    "impacted_areas": ["Domain Core", "Tests & Verification"],
                    "headline": "Deterministic gCO2eq calculator",
                },
            )
            publish_open_pr(
                site_dir,
                11,
                dossier_11,
                {
                    "title": "Experimental draft <script>alert(1)</script>",
                    "overall_score": 68,
                    "risk_tier": "High",
                    "has_narrative": False,
                    "critic_verdict": "PENDING",
                    "impacted_areas": ["Control Plane & Governance"],
                },
            )

            self.assertTrue((site_dir / ".nojekyll").is_file())
            self.assertTrue((site_dir / "pr-10" / "index.html").is_file())
            self.assertTrue((site_dir / "pr-11" / "index.html").is_file())
            self.assertTrue((site_dir / "index.html").is_file())
            self.assertTrue((site_dir / "changelog" / "index.html").is_file())

            # Verify XSS escaping and CSP in Hub HTML
            hub_html = (site_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn('http-equiv="Content-Security-Policy"', hub_html)
            self.assertNotIn("<script>alert(1)</script>", hub_html)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", hub_html)

            # 2. Update PR #10 in place (no duplicate open_prs entries)
            dossier_10.write_text("<html><body>PR 10 v2</body></html>", encoding="utf-8")
            m_after_update = publish_open_pr(
                site_dir,
                10,
                dossier_10,
                {"title": "Add domain carbon calculator (updated)", "overall_score": 32, "risk_tier": "Medium"},
            )
            self.assertEqual(len(m_after_update["open_prs"]), 2)
            self.assertIn("PR 10 v2", (site_dir / "pr-10" / "index.html").read_text(encoding="utf-8"))

            # 3. Close PR #11 without merging -> pr-11/ deleted and removed from open_prs
            m_after_close = cleanup_closed_pr(site_dir, 11)
            self.assertFalse((site_dir / "pr-11").exists())
            self.assertEqual([p["pr_number"] for p in m_after_close["open_prs"]], [10])
            self.assertEqual(len(m_after_close["merged_prs"]), 0)

            # 4. Merge PR #10 -> archived into changelog/pr-10/, pr-10/ deleted, moved to merged_prs
            m_after_merge = archive_merged_pr(
                site_dir,
                10,
                {"merged_at": "2026-12-03T19:00:00Z", "critic_verdict": "PASS"},
            )
            self.assertFalse((site_dir / "pr-10").exists())
            self.assertTrue((site_dir / "changelog" / "pr-10" / "index.html").is_file())
            self.assertIn("PR 10 v2", (site_dir / "changelog" / "pr-10" / "index.html").read_text(encoding="utf-8"))
            self.assertEqual(len(m_after_merge["open_prs"]), 0)
            self.assertEqual([p["pr_number"] for p in m_after_merge["merged_prs"]], [10])

            changelog_html = (site_dir / "changelog" / "index.html").read_text(encoding="utf-8")
            self.assertIn("pr-10/index.html", changelog_html)
            self.assertIn("Add domain carbon calculator (updated)", changelog_html)

    def test_rejects_invalid_pr_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            site_dir = Path(tmp) / "site"
            dummy = Path(tmp) / "index.html"
            dummy.write_text("<html></html>", encoding="utf-8")
            with self.assertRaises(DossierError):
                publish_open_pr(site_dir, 0, dummy, {})
            with self.assertRaises(DossierError):
                cleanup_closed_pr(site_dir, -5)

    def test_cli_publish_and_archive_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site_dir = root / "site"
            html_file = root / "dossier.html"
            entry_file = root / "entry.json"
            html_file.write_text("<html><body>CLI Dossier</body></html>", encoding="utf-8")
            entry_file.write_text(
                json.dumps({"title": "CLI PR #77", "overall_score": 20, "risk_tier": "Low", "impacted_areas": ["Documentation"]}),
                encoding="utf-8",
            )

            p1 = subprocess.run(
                [
                    sys.executable,
                    str(HUB_CLI),
                    "publish-open",
                    "--site-dir",
                    str(site_dir),
                    "--pr-number",
                    "77",
                    "--dossier-html",
                    str(html_file),
                    "--entry-json",
                    str(entry_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p1.returncode, 0, msg=p1.stderr)
            self.assertEqual(len(load_manifest(site_dir)["open_prs"]), 1)

            p2 = subprocess.run(
                [
                    sys.executable,
                    str(HUB_CLI),
                    "archive-merged",
                    "--site-dir",
                    str(site_dir),
                    "--pr-number",
                    "77",
                    "--entry-json",
                    str(entry_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p2.returncode, 0, msg=p2.stderr)
            manifest = load_manifest(site_dir)
            self.assertEqual(len(manifest["open_prs"]), 0)
            self.assertEqual(len(manifest["merged_prs"]), 1)


if __name__ == "__main__":
    unittest.main()
