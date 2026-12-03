"""Unit tests for .NET project dependency graph discovery and blast radius."""

from __future__ import annotations

import unittest

from helpers import POLICY_PATH, REPO_ROOT, make_file, sample_projects

from change_risk import DiffCollection, build_project_graph, load_policy, score_change


class TestBlastRadiusAndProjectGraph(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(POLICY_PATH)
        self.projects = sample_projects()

    def test_live_repo_project_graph_discovers_solution_projects(self) -> None:
        live_graph = build_project_graph(REPO_ROOT, self.policy)
        names = {node.name for node in live_graph.values()}
        self.assertIn("Shed.Web", names)
        self.assertIn("Shed.ServiceDefaults", names)
        self.assertIn("Shed.AppHost", names)
        self.assertIn("Shed.Web.Tests", names)
        self.assertIn("Shed.Architecture.Tests", names)

        web_node = live_graph["src/web/Shed.Web.csproj"]
        self.assertFalse(web_node.is_test)
        self.assertIn("src/service-defaults/Shed.ServiceDefaults.csproj", web_node.references)
        self.assertTrue(live_graph["tests/web-tests/Shed.Web.Tests.csproj"].is_test)

    def test_leaf_vs_web_vs_shared_foundation_ordering(self) -> None:
        apphost_diff = DiffCollection("test", "a", "b", (make_file("src/app-host/AppHost.cs", additions=5),))
        web_diff = DiffCollection("test", "a", "b", (make_file("src/web/Program.cs", additions=5),))
        sd_diff = DiffCollection("test", "a", "b", (make_file("src/service-defaults/Extensions.cs", additions=5),))

        r_app = score_change(apphost_diff, self.projects, self.policy)["components"]["blast_radius"]
        r_web = score_change(web_diff, self.projects, self.policy)["components"]["blast_radius"]
        r_sd = score_change(sd_diff, self.projects, self.policy)["components"]["blast_radius"]

        # Production-only transitive dependents (test projects stay in verification scope!)
        self.assertEqual(r_web["direct_prod_projects"], ["Shed.Web"])
        self.assertEqual(r_web["transitive_prod_dependents"], ["Shed.AppHost"])
        self.assertEqual(
            r_web["verification_scope_test_projects"],
            ["Shed.Architecture.Tests", "Shed.Web.Tests"],
        )
        self.assertIn(
            {"from": "Shed.AppHost", "to": "Shed.Web", "from_is_test": False, "to_is_test": False},
            r_web["project_edges"],
        )
        self.assertIn(
            {"from": "Shed.Web.Tests", "to": "Shed.Web", "from_is_test": True, "to_is_test": False},
            r_web["project_edges"],
        )
        # Small-repo smoothing prevents a single Shed.Web tweak from spiking to 80%
        self.assertLess(r_web["score"], 40)

        self.assertEqual(r_sd["direct_prod_projects"], ["Shed.ServiceDefaults"])
        self.assertEqual(r_sd["transitive_prod_dependents"], ["Shed.AppHost", "Shed.Web"])
        self.assertEqual(r_sd["scope_label"], "Solution-Wide")

        self.assertLess(r_app["score"], r_web["score"])
        self.assertLess(r_web["score"], r_sd["score"])

    def test_solution_wide_root_file_impacts_all_projects(self) -> None:
        diff = DiffCollection("test", "a", "b", (make_file("Directory.Build.props", additions=4),))
        br = score_change(diff, self.projects, self.policy)["components"]["blast_radius"]
        self.assertTrue(br["solution_wide_touched"])
        self.assertEqual(br["scope_label"], "Solution-Wide")
        self.assertEqual(len(br["impacted_prod_projects"]), 3)
        self.assertEqual(len(br["verification_scope_test_projects"]), 2)
        self.assertGreaterEqual(br["score"], 55)


if __name__ == "__main__":
    unittest.main()
