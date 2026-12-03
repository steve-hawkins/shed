"""Unit tests for SVG charts, self-contained HTML dossier rendering, XSS/CSP guards, and CLI."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import (
    RENDER_CLI,
    sample_change_risk_report,
    sample_files,
    sample_narrative_dict,
    sample_pr_meta,
)

from pr_dossier import (
    MERMAID_CDN_SRI,
    MERMAID_CDN_URL,
    STICKY_COMMENT_MARKER,
    CriticReport,
    NarrativeResult,
    github_diff_anchor,
    load_and_validate_narrative,
    parse_critic_report,
    render_pr_dossier_html,
    render_sticky_pr_comment,
)


class TestHtmlAndSvgRenderer(unittest.TestCase):
    def test_github_diff_anchor_matches_sha256_of_posix_path(self) -> None:
        expected = "#diff-" + hashlib.sha256(b"src/domain/CarbonIntensity.cs").hexdigest()
        self.assertEqual(github_diff_anchor("./src\\domain\\CarbonIntensity.cs"), expected)

    def test_deterministic_only_mode_renders_all_svgs_and_csp(self) -> None:
        html = render_pr_dossier_html(
            change_risk=sample_change_risk_report(with_projects=True),
            files=sample_files(),
            pr_meta=sample_pr_meta(),
            narrative=NarrativeResult(),
            critic=CriticReport(),
            hub_relative_url="../index.html",
        )
        self.assertIn("Deterministic-Only Mode", html)
        self.assertIn('http-equiv="Content-Security-Policy"', html)
        self.assertIn("sha256-", html)
        self.assertNotIn(MERMAID_CDN_URL, html)  # No Mermaid script tag when no diagrams exist
        self.assertIn("gauge-svg", html)
        self.assertIn("radar-svg", html)
        self.assertIn("arch-map-svg", html)
        self.assertIn("blast-svg", html)
        self.assertIn("Shed.AppHost", html)
        self.assertIn(github_diff_anchor("src/domain/CarbonIntensity.cs"), html)

    def test_non_dotnet_fallback_blast_graph_renders_cleanly(self) -> None:
        html = render_pr_dossier_html(
            change_risk=sample_change_risk_report(with_projects=False),
            files=[],
            pr_meta=sample_pr_meta(),
            narrative=NarrativeResult(),
            critic=CriticReport(),
        )
        self.assertIn("NON-.NET / FACTORY SCOPE", html)
        self.assertIn("Owner Review Gate", html)
        self.assertIn("Escalation Floor", html)

    def test_enriched_mode_with_stale_banner_mermaid_sri_and_critic(self) -> None:
        narr_payload = sample_narrative_dict(head_sha="99999990000000")
        narrative = load_and_validate_narrative(
            json.dumps(narr_payload),
            current_head_sha="a1b2c3d4e5f60718293a4b5c6d7e8f9012345678",
            changed_files=["src/domain/CarbonIntensity.cs", "src/api/Extra.cs"],
        )
        critic = parse_critic_report("## Critic Verdict: PASS\n\n### Summary\n- **Blocking Issues:** 0\n")
        html = render_pr_dossier_html(
            change_risk=sample_change_risk_report(with_projects=True),
            files=sample_files(),
            pr_meta=sample_pr_meta(),
            narrative=narrative,
            critic=critic,
        )
        self.assertIn("Stale Walkthrough Warning", html)
        self.assertIn("Other Changed Files (Not Covered in Narrative)", html)
        self.assertIn("src/api/Extra.cs", html)
        self.assertIn(MERMAID_CDN_URL, html)
        self.assertIn(MERMAID_CDN_SRI, html)
        self.assertIn("Critic: PASS", html)
        self.assertIn("Carbon Audit Data Flow", html)

    def test_xss_payloads_are_strictly_escaped(self) -> None:
        pr_meta = sample_pr_meta()
        xss_meta = type(pr_meta)(
            **{
                **pr_meta.__dict__,
                "repo": "steve-hawkins/</script><script>alert(3)</script>",
                "title": '<script>alert("xss")</script> & "quotes"',
                "pr_url": "javascript:alert(1)",
            }
        )
        narr_payload = sample_narrative_dict()
        narr_payload["executive_summary"]["headline"] = '<img src=x onerror="alert(2)">'
        narrative = load_and_validate_narrative(
            json.dumps(narr_payload),
            current_head_sha=xss_meta.head_sha,
            changed_files=[f.path for f in sample_files()],
        )
        html = render_pr_dossier_html(
            change_risk=sample_change_risk_report(with_projects=True),
            files=sample_files(),
            pr_meta=xss_meta,
            narrative=narrative,
            critic=CriticReport(),
        )
        self.assertNotIn('<script>alert("xss")</script>', html)
        self.assertNotIn('<script>alert(3)</script>', html)
        self.assertNotIn('<img src=x onerror="alert(2)">', html)
        self.assertNotIn('href="javascript:alert(1)"', html)
        self.assertIn('&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;', html)

    def test_sticky_pr_comment_and_cli_validate_and_render(self) -> None:
        cr = sample_change_risk_report(with_projects=True)
        pr_meta = sample_pr_meta()
        narr_payload = sample_narrative_dict(head_sha=pr_meta.head_sha)
        narrative = load_and_validate_narrative(json.dumps(narr_payload), current_head_sha=pr_meta.head_sha)
        critic = parse_critic_report("## Critic Verdict: PASS\n")

        comment = render_sticky_pr_comment(
            pr_meta=pr_meta,
            change_risk=cr,
            narrative=narrative,
            critic=critic,
            preview_url="https://steve-hawkins.github.io/shed/pr-42/",
            hub_url="https://steve-hawkins.github.io/shed/",
            artifact_url="https://github.com/steve-hawkins/shed/actions/runs/999",
        )
        self.assertIn(STICKY_COMMENT_MARKER, comment)
        self.assertIn("https://steve-hawkins.github.io/shed/pr-42/", comment)
        self.assertIn("✅ Enriched", comment)
        self.assertIn("✅ `PASS`", comment)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cr_file = tmp_path / "cr.json"
            narr_file = tmp_path / "narr.json"
            meta_file = tmp_path / "meta.json"
            files_file = tmp_path / "files.json"
            out_html = tmp_path / "index.html"
            out_comment = tmp_path / "sticky.md"
            out_narr_comment = tmp_path / "narr-comment.md"

            cr_file.write_text(json.dumps(cr), encoding="utf-8")
            narr_file.write_text(json.dumps(narr_payload), encoding="utf-8")
            meta_file.write_text(
                json.dumps(
                    {
                        "repo": pr_meta.repo,
                        "pr_number": pr_meta.pr_number,
                        "title": pr_meta.title,
                        "pr_url": pr_meta.pr_url,
                        "head_sha": pr_meta.head_sha,
                    }
                ),
                encoding="utf-8",
            )
            files_file.write_text(
                json.dumps([{"path": f.path, "status": f.status, "additions": f.additions, "deletions": f.deletions} for f in sample_files()]),
                encoding="utf-8",
            )

            vproc = subprocess.run(
                [
                    sys.executable,
                    str(RENDER_CLI),
                    "--validate-only",
                    "--narrative",
                    str(narr_file),
                    "--format-comment-out",
                    str(out_narr_comment),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(vproc.returncode, 0, msg=vproc.stderr)
            self.assertTrue(out_narr_comment.is_file())

            rproc = subprocess.run(
                [
                    sys.executable,
                    str(RENDER_CLI),
                    "--change-risk-json",
                    str(cr_file),
                    "--files-json",
                    str(files_file),
                    "--pr-meta-json",
                    str(meta_file),
                    "--narrative",
                    str(narr_file),
                    "--preview-url",
                    "https://steve-hawkins.github.io/shed/pr-42/",
                    "--out",
                    str(out_html),
                    "--sticky-comment-out",
                    str(out_comment),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(rproc.returncode, 0, msg=rproc.stderr)
            self.assertTrue(out_html.is_file())
            self.assertTrue(out_comment.is_file())
            self.assertIn("Domain Carbon Intensity Math", out_html.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
