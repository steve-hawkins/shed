"""End-to-end CLI tests against temporary git repositories."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import ENGINE_PATH, POLICY_PATH

from change_risk import STICKY_MARKER


class TestEndToEndGitRepoCli(unittest.TestCase):
    def _git(self, cwd: Path, *args: str) -> str:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip()

    def test_end_to_end_cli_smart_default_commit_range_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._git(repo, "init", "-b", "main")
            self._git(repo, "config", "user.email", "test@example.invalid")
            self._git(repo, "config", "user.name", "Test User")

            # Seed minimal .NET solution on main
            (repo / "shed.slnx").write_text(
                '<Solution><Folder Name="/src/"><Project Path="src/core/Shed.Core.csproj" />'
                '<Project Path="src/web/Shed.Web.csproj" /></Folder></Solution>\n',
                encoding="utf-8",
            )
            (repo / "src/core").mkdir(parents=True)
            (repo / "src/core/Shed.Core.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk"></Project>\n', encoding="utf-8")
            (repo / "src/core/Core.cs").write_text("public class Core {}\n", encoding="utf-8")
            (repo / "src/web").mkdir(parents=True)
            (repo / "src/web/Shed.Web.csproj").write_text(
                '<Project Sdk="Microsoft.NET.Sdk.Web"><ItemGroup>'
                '<ProjectReference Include="..\\core\\Shed.Core.csproj" />'
                "</ItemGroup></Project>\n",
                encoding="utf-8",
            )
            (repo / "src/web/Program.cs").write_text("Console.WriteLine();\n", encoding="utf-8")

            self._git(repo, "add", ".")
            self._git(repo, "commit", "-m", "initial")
            base_sha = self._git(repo, "rev-parse", "HEAD")

            # Create feature branch with a committed change + untracked file
            self._git(repo, "checkout", "-b", "feat/test-risk")
            (repo / "src/core/Core.cs").write_text(
                "public class Core { public int Get(Task<int> t) => t.Result; }\n",
                encoding="utf-8",
            )
            self._git(repo, "add", "src/core/Core.cs")
            self._git(repo, "commit", "-m", "core change")
            head_sha = self._git(repo, "rev-parse", "HEAD")

            # Add an untracked control-plane file
            (repo / ".github/workflows").mkdir(parents=True)
            (repo / ".github/workflows/new.yml").write_text("name: New\npermissions:\n  contents: write\n", encoding="utf-8")

            json_out = repo / "out" / "report.json"
            md_out = repo / "out" / "report.md"

            # 1. Strict commit range ignores untracked control-plane file
            proc_range = subprocess.run(
                [
                    sys.executable,
                    str(ENGINE_PATH),
                    "--repo-root",
                    str(repo),
                    "--policy",
                    str(POLICY_PATH),
                    "--base",
                    base_sha,
                    "--head",
                    head_sha,
                    "--json-out",
                    str(json_out),
                    "--markdown-out",
                    str(md_out),
                    "--format",
                    "summary",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_range.returncode, 0, proc_range.stderr)
            range_report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertFalse(range_report["components"]["blast_radius"]["control_plane_touched"])
            self.assertEqual(range_report["components"]["blast_radius"]["direct_prod_projects"], ["Shed.Core"])
            self.assertEqual(range_report["components"]["blast_radius"]["transitive_prod_dependents"], ["Shed.Web"])
            self.assertIn(STICKY_MARKER, md_out.read_text(encoding="utf-8"))

            # 2. Smart local default includes committed branch diff AND untracked control-plane file
            proc_local = subprocess.run(
                [
                    sys.executable,
                    str(ENGINE_PATH),
                    "--repo-root",
                    str(repo),
                    "--policy",
                    str(POLICY_PATH),
                    "--format",
                    "json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_local.returncode, 0, proc_local.stderr)
            local_report = json.loads(proc_local.stdout)
            self.assertTrue(local_report["components"]["blast_radius"]["control_plane_touched"])
            self.assertGreaterEqual(local_report["overall_score"], 55)

            # 3. --fail-above triggers exit code 2 when overall_score > threshold
            proc_gate = subprocess.run(
                [
                    sys.executable,
                    str(ENGINE_PATH),
                    "--repo-root",
                    str(repo),
                    "--policy",
                    str(POLICY_PATH),
                    "--fail-above",
                    "40",
                    "--format",
                    "summary",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_gate.returncode, 2)

            # 4. Invalid --fail-above exits 1
            proc_bad = subprocess.run(
                [sys.executable, str(ENGINE_PATH), "--repo-root", str(repo), "--fail-above", "150"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_bad.returncode, 1)

            # 5. --staged mode scores staged changes only; --working-tree scores HEAD vs working tree
            (repo / "README.md").write_text("# Staged Doc\n", encoding="utf-8")
            self._git(repo, "add", "README.md")
            proc_staged = subprocess.run(
                [
                    sys.executable,
                    str(ENGINE_PATH),
                    "--repo-root",
                    str(repo),
                    "--policy",
                    str(POLICY_PATH),
                    "--staged",
                    "--format",
                    "json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_staged.returncode, 0, proc_staged.stderr)
            staged_report = json.loads(proc_staged.stdout)
            self.assertEqual(staged_report["diff_scope"]["mode"], "staged")
            self.assertEqual(staged_report["components"]["size"]["files_changed"], 1)
            self.assertFalse(staged_report["components"]["blast_radius"]["control_plane_touched"])

            # Rename a control-plane file out of .github/ and verify control_plane_touched still fires
            self._git(repo, "add", ".github/workflows/new.yml")
            self._git(repo, "commit", "-m", "add workflow")
            self._git(repo, "mv", ".github/workflows/new.yml", "docs-moved-workflow.yml")
            proc_wt = subprocess.run(
                [
                    sys.executable,
                    str(ENGINE_PATH),
                    "--repo-root",
                    str(repo),
                    "--policy",
                    str(POLICY_PATH),
                    "--working-tree",
                    "--format",
                    "json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_wt.returncode, 0, proc_wt.stderr)
            wt_report = json.loads(proc_wt.stdout)
            self.assertEqual(wt_report["diff_scope"]["mode"], "working-tree")
            self.assertTrue(wt_report["components"]["blast_radius"]["control_plane_touched"])
            self.assertIn(".github/workflows/new.yml", wt_report["components"]["blast_radius"]["control_plane_files"])


if __name__ == "__main__":
    unittest.main()
