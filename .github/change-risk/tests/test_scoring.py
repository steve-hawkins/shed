"""Unit tests for size calibration, verification gap, WAF pillars, and edge cases."""

from __future__ import annotations

import unittest

from helpers import POLICY_PATH, make_file, sample_projects

from change_risk import (
    STICKY_MARKER,
    DiffCollection,
    _parse_unified_diff,
    load_policy,
    render_json,
    render_markdown,
    render_summary,
    score_change,
)


class TestSizeAndVerificationGap(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(POLICY_PATH)
        self.projects = sample_projects()

    def test_zero_diff_returns_zero_low(self) -> None:
        diff = DiffCollection("test", "a", "b", ())
        report = score_change(diff, self.projects, self.policy)
        self.assertEqual(report["overall_score"], 0)
        self.assertEqual(report["risk_tier"], "Low")
        self.assertEqual(report["escalations"], [])

    def test_small_docs_tweak_is_low_and_compact_markdown(self) -> None:
        diff = DiffCollection(
            "test",
            "a",
            "b",
            (make_file("README.md", added_lines=("Updated overview note.", "Second line.")),),
        )
        report = score_change(diff, self.projects, self.policy)
        self.assertEqual(report["risk_tier"], "Low")
        self.assertLess(report["overall_score"], 15)
        md = render_markdown(report)
        self.assertIn(STICKY_MARKER, md)
        self.assertIn("<summary>View Well-Architected Breakdown", md)

    def test_lockfile_and_binary_excluded_from_effective_churn(self) -> None:
        diff = DiffCollection(
            "test",
            "a",
            "b",
            (
                make_file("src/web/packages.lock.json", additions=1500, deletions=800),
                make_file("docs/logo.png", additions=0, deletions=0, is_binary=True),
            ),
        )
        size = score_change(diff, self.projects, self.policy)["components"]["size"]
        self.assertEqual(size["effective_churn"], 0)
        self.assertEqual(size["ignored_or_binary_files"], 2)
        self.assertEqual(size["binary_files"], 1)
        self.assertEqual(size["score"], 0)

    def test_dotnet_verification_gap_penalty_and_clearing(self) -> None:
        prod_lines = tuple(f"var line{i} = {i};" for i in range(30))
        untested = DiffCollection("test", "a", "b", (make_file("src/web/Feature.cs", added_lines=prod_lines),))
        tested = DiffCollection(
            "test",
            "a",
            "b",
            (
                make_file("src/web/Feature.cs", added_lines=prod_lines),
                make_file("tests/web-tests/FeatureTests.cs", added_lines=("Assert.Equal(1, actual);",)),
            ),
        )
        r_untested = score_change(untested, self.projects, self.policy)
        r_tested = score_change(tested, self.projects, self.policy)
        self.assertGreaterEqual(r_untested["components"]["verification_gap"]["penalty"], 10)
        self.assertEqual(r_tested["components"]["verification_gap"]["penalty"], 0)
        ops_rules = [e["rule_id"] for e in r_untested["pillars"]["operational_excellence"]["evidence"]]
        self.assertIn("ops-cross-verification-gap", ops_rules)

    def test_test_deletion_triggers_verification_gap_penalty(self) -> None:
        diff = DiffCollection(
            "test",
            "a",
            "b",
            (
                make_file(
                    "tests/web-tests/OldTests.cs",
                    status="D",
                    removed_lines=("Assert.Equal(200, code);", "Assert.NotNull(body);"),
                ),
            ),
        )
        vgap = score_change(diff, self.projects, self.policy)["components"]["verification_gap"]
        self.assertGreaterEqual(vgap["penalty"], 8)

    def test_factory_script_verification_gap_penalty(self) -> None:
        script_lines = tuple(f"x_{i} = {i}" for i in range(30))
        untested = DiffCollection(
            "test",
            "a",
            "b",
            (make_file(".agents/hooks/otel_telemetry/handlers.py", added_lines=script_lines),),
        )
        tested = DiffCollection(
            "test",
            "a",
            "b",
            (
                make_file(".agents/hooks/otel_telemetry/handlers.py", added_lines=script_lines),
                make_file(".agents/hooks/tests/test_otel_telemetry.py", added_lines=("self.assertTrue(ok)",)),
            ),
        )
        self.assertGreaterEqual(
            score_change(untested, self.projects, self.policy)["components"]["verification_gap"]["penalty"],
            8,
        )
        self.assertEqual(
            score_change(tested, self.projects, self.policy)["components"]["verification_gap"]["penalty"],
            0,
        )


class TestWafPillarsAndEscalations(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(POLICY_PATH)
        self.projects = sample_projects()

    def test_authorize_removal_directionality_and_docs_non_false_positive(self) -> None:
        removed_auth = DiffCollection(
            "test", "a", "b", (make_file("src/api/AuditController.cs", removed_lines=("[Authorize]",)),)
        )
        added_auth = DiffCollection(
            "test", "a", "b", (make_file("src/api/AuditController.cs", added_lines=("[Authorize]",)),)
        )
        docs_mention = DiffCollection(
            "test",
            "a",
            "b",
            (make_file("docs/security-guide.md", added_lines=("[AllowAnonymous] and task.Result",), removed_lines=("[Authorize]",)),),
        )

        sec_rem = score_change(removed_auth, self.projects, self.policy)["pillars"]["security"]
        sec_add = score_change(added_auth, self.projects, self.policy)["pillars"]["security"]
        sec_doc = score_change(docs_mention, self.projects, self.policy)["pillars"]["security"]

        self.assertIn("sec-diff-authorize-removed", [e["rule_id"] for e in sec_rem["evidence"]])
        self.assertNotIn("sec-diff-authorize-removed", [e["rule_id"] for e in sec_add["evidence"]])
        self.assertEqual(sec_doc["score"], 0)

    def test_dual_scope_tagging_for_cost_and_sustainability(self) -> None:
        domain_diff = DiffCollection(
            "test",
            "a",
            "b",
            (
                make_file(
                    "src/domain/EmissionsCalculator.cs",
                    added_lines=(
                        "decimal gCO2eq = kWh * carbonIntensity;",
                        "decimal spendGbp = Math.Round(cost * rate, 4, MidpointRounding.AwayFromZero);",
                    ),
                ),
            ),
        )
        ops_diff = DiffCollection(
            "test",
            "a",
            "b",
            (
                make_file(".agents/hooks/model-pricing.json", added_lines=('"input_per_1m": 1.25',)),
                make_file(".devcontainer/base/Dockerfile", added_lines=("RUN apt-get install -y curl",)),
            ),
        )

        r_dom = score_change(domain_diff, self.projects, self.policy)
        self.assertIn("Domain Logic", r_dom["pillars"]["cost_optimisation"]["scopes_triggered"])
        self.assertIn("Domain Logic", r_dom["pillars"]["sustainability"]["scopes_triggered"])

        r_ops = score_change(ops_diff, self.projects, self.policy)
        self.assertIn("Operational Footprint", r_ops["pillars"]["cost_optimisation"]["scopes_triggered"])
        self.assertIn("Operational Footprint", r_ops["pillars"]["sustainability"]["scopes_triggered"])

    def test_rule_max_points_cap_never_exceeded(self) -> None:
        repeated = tuple("var x = task.Result;" for _ in range(100))
        files = tuple(make_file(f"src/web/File{i}.cs", added_lines=repeated) for i in range(15))
        report = score_change(DiffCollection("test", "a", "b", files), self.projects, self.policy)
        rel_evidence = {e["rule_id"]: e["points"] for e in report["pillars"]["reliability"]["evidence"]}
        self.assertEqual(rel_evidence["rel-diff-sync-over-async"], 25)

    def test_control_plane_and_security_critical_escalation_floors(self) -> None:
        cp_diff = DiffCollection(
            "test", "a", "b", (make_file(".github/workflows/change-risk.yml", added_lines=("name: test",)),)
        )
        r_cp = score_change(cp_diff, self.projects, self.policy)
        self.assertGreaterEqual(r_cp["overall_score"], 55)
        self.assertIn(r_cp["risk_tier"], ("High", "Critical"))
        self.assertTrue(any(e["id"] == "control-plane-floor" for e in r_cp["escalations"]))

        crit_diff = DiffCollection(
            "test",
            "a",
            "b",
            (
                make_file(
                    "src/api/DangerousController.cs",
                    added_lines=(
                        "[AllowAnonymous]",
                        "var q = ctx.Items.FromSqlRaw(sql);",
                        "handler.ServerCertificateCustomValidationCallback = (_, _, _, _) => true;",
                    ),
                    removed_lines=("[Authorize]",),
                ),
                make_file("Directory.Packages.props", added_lines=('<PackageVersion Include="Foo" Version="1.0.0" />',)),
            ),
        )
        r_crit = score_change(crit_diff, self.projects, self.policy)
        self.assertGreaterEqual(r_crit["pillars"]["security"]["score"], 80)
        self.assertGreaterEqual(r_crit["components"]["blast_radius"]["score"], 50)
        self.assertGreaterEqual(r_crit["overall_score"], 75)
        self.assertEqual(r_crit["risk_tier"], "Critical")
        self.assertTrue(any(e["id"] == "security-blast-critical" for e in r_crit["escalations"]))

    def test_privacy_invariant_never_leaks_diff_content_and_exposes_flat_metrics(self) -> None:
        sentinel = "SUPER_SECRET_SENTINEL_VALUE_999"
        diff = DiffCollection(
            "test",
            "a",
            "b",
            (make_file("src/api/Config.cs", added_lines=(f'var conn = "Host=db;Password={sentinel}";',)),),
        )
        report = score_change(diff, self.projects, self.policy)
        json_out = render_json(report)
        md_out = render_markdown(report, force_expanded=True)
        summary_out = render_summary(report)

        self.assertNotIn(sentinel, json_out)
        self.assertNotIn(sentinel, md_out)
        self.assertNotIn(sentinel, summary_out)

        metrics = report["metrics"]
        for required_key in (
            "overall_score",
            "risk_tier",
            "size_score",
            "blast_radius_score",
            "pillar_composite_score",
            "verification_gap_penalty",
            "control_plane_touched",
            "pillar_reliability_score",
            "pillar_security_score",
            "pillar_performance_efficiency_score",
            "pillar_operational_excellence_score",
            "pillar_cost_optimisation_score",
            "pillar_sustainability_score",
        ):
            self.assertIn(required_key, metrics)


class TestCriticEdgeCaseHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(POLICY_PATH)
        self.projects = sample_projects()

    def test_unified_diff_preserves_plus_plus_and_minus_minus_lines_in_hunks(self) -> None:
        raw_diff = "\n".join(
            [
                "diff --git a/src/web/Counter.cs b/src/web/Counter.cs",
                "--- a/src/web/Counter.cs",
                "+++ b/src/web/Counter.cs",
                "@@ -1 +1 @@",
                "--- removed comment",
                "+++count;",
            ]
        )
        parsed = _parse_unified_diff(raw_diff)
        added, removed = parsed["src/web/Counter.cs"]
        self.assertEqual(added, ["++count;"])
        self.assertEqual(removed, ["-- removed comment"])

    def test_global_json_sts_version_and_observability_control_plane_security_rules(self) -> None:
        diff = DiffCollection(
            "test",
            "a",
            "b",
            (
                make_file("global.json", added_lines=('  "version": "11.0.100"',)),
                make_file("infra/factory-observability/otel-collector-config.yaml", added_lines=("receivers:",)),
            ),
        )
        sec = score_change(diff, self.projects, self.policy)["pillars"]["security"]
        rule_ids = [e["rule_id"] for e in sec["evidence"]]
        self.assertIn("sec-diff-sts-dotnet-target", rule_ids)
        self.assertIn("sec-path-control-plane", rule_ids)

    def test_deleting_factory_test_does_not_clear_verification_gap_and_binary_deletion_scores_zero(self) -> None:
        script_lines = tuple(f"line_{i} = {i}" for i in range(30))
        diff = DiffCollection(
            "test",
            "a",
            "b",
            (
                make_file(".github/change-risk/change_risk/scoring.py", added_lines=script_lines),
                make_file(".github/change-risk/tests/test_scoring.py", status="D", deletions=100),
            ),
        )
        vgap = score_change(diff, self.projects, self.policy)["components"]["verification_gap"]
        self.assertGreaterEqual(vgap["penalty"], 8)

        bin_del = DiffCollection(
            "test",
            "a",
            "b",
            (make_file("docs/old-logo.png", status="D", additions=0, deletions=0, is_binary=True),),
        )
        size = score_change(bin_del, self.projects, self.policy)["components"]["size"]
        self.assertEqual(size["score"], 0)


if __name__ == "__main__":
    unittest.main()
