"""Unit tests for policy schema loading, modular pillar files, and glob matching."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from helpers import POLICY_PATH

from change_risk import PILLAR_ORDER, ChangeRiskError, load_policy, matches_glob


class TestPolicySchema(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(POLICY_PATH)

    def test_weights_sum_to_one(self) -> None:
        w = self.policy["weights"]
        self.assertAlmostEqual(w["size"] + w["blast_radius"] + w["pillar_composite"], 1.0, places=6)

        agg = self.policy["pillar_aggregation"]
        self.assertAlmostEqual(agg["max_weight"] + agg["top2_weight"] + agg["mean_weight"], 1.0, places=6)

    def test_tiers_cover_0_to_100_contiguously(self) -> None:
        tiers = self.policy["tiers"]
        self.assertEqual(tiers[0]["min"], 0)
        self.assertEqual(tiers[-1]["max"], 100)
        for prev, curr in zip(tiers, tiers[1:]):
            self.assertEqual(prev["max"] + 1, curr["min"])

    def test_all_six_pillars_and_regexes_valid(self) -> None:
        self.assertEqual(set(self.policy["pillars"].keys()), set(PILLAR_ORDER))
        for key in PILLAR_ORDER:
            pillar = self.policy["pillars"][key]
            self.assertTrue(pillar["review_prompts"], f"{key} must define review_prompts")
            for prule in pillar["path_rules"]:
                self.assertGreater(prule["weight"], 0)
                self.assertGreaterEqual(prule["max_points"], prule["weight"])
                self.assertTrue(prule["globs"])
            for drule in pillar["diff_rules"]:
                self.assertGreater(drule["weight"], 0)
                self.assertGreaterEqual(drule["max_points"], drule["weight"])
                self.assertIn(drule["direction"], ("added", "removed", "either"))
                compiled = re.compile(drule["pattern"])
                self.assertIsNotNone(compiled)

    def test_load_policy_rejects_pillar_file_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            policy_dir = Path(tmp) / "policy"
            policy_dir.mkdir()
            (Path(tmp) / "outside.json").write_text('{"display_name": "Evil"}\n', encoding="utf-8")
            bad_policy = policy_dir / "risk-policy.json"
            bad_policy.write_text(
                json.dumps({"pillar_files": {"reliability": "../outside.json"}}),
                encoding="utf-8",
            )
            with self.assertRaises(ChangeRiskError):
                load_policy(bad_policy)

    def test_load_policy_supports_inline_pillars_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inline_path = Path(tmp) / "inline-policy.json"
            inline_path.write_text(
                json.dumps({"pillars": {"reliability": {"display_name": "Reliability"}}}),
                encoding="utf-8",
            )
            loaded = load_policy(inline_path)
            self.assertEqual(loaded["pillars"]["reliability"]["display_name"], "Reliability")


class TestGlobMatching(unittest.TestCase):
    def test_double_star_matches_zero_or_more_segments(self) -> None:
        self.assertTrue(matches_glob("src/Program.cs", "src/**/*.cs"))
        self.assertTrue(matches_glob("src/domain/Models/Cost.cs", "src/**/*.cs"))
        self.assertFalse(matches_glob("docs/src/notes.md", "src/**/*.cs"))
        self.assertTrue(matches_glob("Dockerfile", "**/Dockerfile*"))
        self.assertTrue(matches_glob(".devcontainer/base/Dockerfile", "**/Dockerfile*"))


if __name__ == "__main__":
    unittest.main()
