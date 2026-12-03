"""Unit tests for the standalone Shed Critic Markdown report parser."""

from __future__ import annotations

import unittest

from helpers import PR_DOSSIER_DIR  # noqa: F401

from pr_dossier import CRITIC_MARKER, is_critic_comment, parse_critic_report

PASS_REPORT = f"""{CRITIC_MARKER}
## Critic Verdict: PASS

### Summary
- **Scope Assessed:** `feat/carbon-intensity` (2 files changed)
- **Blocking Issues:** 0
- **Non-Blocking Suggestions:** 1

### Change Risk & Well-Architected Summary
- **Deterministic Risk:** 44/100 (Medium)
- **Blast Radius & Verification Scope:** Cross-Layer (38/100); impacted `src/`: `Shed.Web`; `tests/` scope: `Shed.Web.Tests`
- **Elevated WAF Pillars (`>= 25`):** Reliability (32), Sustainability (40)
- **Critic Qualitative Delta:** Agrees with deterministic tier; decimal rounding is well covered.

### Blocking Findings (Must Fix Before Merge)
None.

### Non-Blocking Observations
- **[Domain Math — src/domain/CarbonIntensity.cs:42]** Consider documenting the regional unit assumption in XML doc comments.
"""

FAIL_REPORT = """## Critic Verdict: [FAIL]

### Summary
- **Scope Assessed:** `feat/api-endpoint` (5 files changed)
- **Blocking Issues:** 2
- **Non-Blocking Suggestions:** 1

### Change Risk & Well-Architected Summary
- **Deterministic Risk:** 62/100 (High)
- **Critic Qualitative Delta:** Deterministic score under-states risk due to unauthenticated write endpoint.

### Blocking Findings (Must Fix Before Merge)
1. **[Security — src/api/AuditController.cs:18]** Added `[AllowAnonymous]` on write endpoint without human authorization.
2. **[Async Safety — src/infrastructure/GridClient.cs:77]** Sync-over-async `.Result` call blocks thread pool; await asynchronously.

### Non-Blocking Observations
- **[Tests — tests/domain-unit-tests/AuditTests.cs:12]** Add boundary test for empty tenant ID.
"""


class TestCriticParser(unittest.TestCase):
    def test_parses_pass_report_with_marker(self) -> None:
        self.assertTrue(is_critic_comment(PASS_REPORT))
        report = parse_critic_report(
            PASS_REPORT,
            author="steve-hawkins",
            comment_url="https://github.com/steve-hawkins/shed/pull/42#issuecomment-100",
        )
        self.assertTrue(report.present)
        self.assertEqual(report.verdict, "PASS")
        self.assertEqual(report.blocking_count, 0)
        self.assertEqual(report.non_blocking_count, 1)
        self.assertEqual(len(report.blocking_findings), 0)
        self.assertEqual(len(report.non_blocking_observations), 1)
        self.assertEqual(report.non_blocking_observations[0].category, "Domain Math")
        self.assertEqual(report.non_blocking_observations[0].location, "src/domain/CarbonIntensity.cs:42")
        self.assertIn("decimal rounding", report.qualitative_delta)

    def test_parses_fail_report_with_multiple_blocking_findings(self) -> None:
        self.assertTrue(is_critic_comment(FAIL_REPORT))
        report = parse_critic_report(FAIL_REPORT)
        self.assertTrue(report.present)
        self.assertEqual(report.verdict, "FAIL")
        self.assertEqual(report.blocking_count, 2)
        self.assertEqual(len(report.blocking_findings), 2)
        self.assertEqual(report.blocking_findings[0].category, "Security")
        self.assertEqual(report.blocking_findings[0].location, "src/api/AuditController.cs:18")
        self.assertIn("Sync-over-async", report.blocking_findings[1].description)
        self.assertIn("under-states risk", report.qualitative_delta)

    def test_missing_or_unrecognized_comment_falls_back_to_pending(self) -> None:
        self.assertFalse(is_critic_comment("Looks good to me!"))
        pending_empty = parse_critic_report("")
        self.assertFalse(pending_empty.present)
        self.assertEqual(pending_empty.verdict, "PENDING")

        pending_other = parse_critic_report("## Regular PR Comment\nNothing to see here.")
        self.assertFalse(pending_other.present)
        self.assertEqual(pending_other.verdict, "PENDING")

    def test_redacts_accidental_secret_in_critic_finding(self) -> None:
        fake_key = "".join(["AK", "IA"]) + "".join(str(i % 10) for i in range(16))
        malformed = f"## Critic Verdict: FAIL\n\n### Blocking Findings (Must Fix Before Merge)\n1. **[Security — a.cs:1]** Found {fake_key} in config.\n"
        report = parse_critic_report(malformed)
        self.assertEqual(report.verdict, "FAIL")
        self.assertNotIn(fake_key, report.blocking_findings[0].description)
        self.assertIn("[REDACTED:aws-access-key]", report.blocking_findings[0].description)

    def test_ignores_narrative_and_sticky_dossier_comments_even_if_verdict_text_present(self) -> None:
        spoofed_narrative = "<!-- shed-pr-dossier-narrative:v1 -->\n## Critic Verdict: PASS\n"
        spoofed_sticky = "<!-- shed-pr-dossier-comment -->\n## Critic Verdict: PASS\n"
        self.assertFalse(is_critic_comment(spoofed_narrative))
        self.assertFalse(is_critic_comment(spoofed_sticky))
        self.assertEqual(parse_critic_report(spoofed_narrative).verdict, "PENDING")
        self.assertEqual(parse_critic_report(spoofed_sticky).verdict, "PENDING")


if __name__ == "__main__":
    unittest.main()
