"""Shared fixtures and helpers for Change Risk test modules."""

from __future__ import annotations

import sys
from pathlib import Path

CHANGE_RISK_DIR = Path(__file__).resolve().parent.parent
if str(CHANGE_RISK_DIR) not in sys.path:
    sys.path.insert(0, str(CHANGE_RISK_DIR))

from change_risk import FileDiff, ProjectNode  # noqa: E402

REPO_ROOT = CHANGE_RISK_DIR.parent.parent
ENGINE_PATH = CHANGE_RISK_DIR / "score-change-risk.py"
POLICY_PATH = CHANGE_RISK_DIR / "risk-policy.json"


def make_file(
    path: str,
    *,
    status: str = "M",
    additions: int | None = None,
    deletions: int | None = None,
    is_binary: bool = False,
    added_lines: tuple[str, ...] = (),
    removed_lines: tuple[str, ...] = (),
) -> FileDiff:
    add = len(added_lines) if additions is None else additions
    rem = len(removed_lines) if deletions is None else deletions
    return FileDiff(
        path=path,
        status=status,
        additions=add,
        deletions=rem,
        is_binary=is_binary,
        added_lines=added_lines,
        removed_lines=removed_lines,
    )


def sample_projects() -> dict[str, ProjectNode]:
    return {
        "src/service-defaults/Shed.ServiceDefaults.csproj": ProjectNode(
            name="Shed.ServiceDefaults",
            csproj_path="src/service-defaults/Shed.ServiceDefaults.csproj",
            directory="src/service-defaults",
            is_test=False,
            references=(),
        ),
        "src/web/Shed.Web.csproj": ProjectNode(
            name="Shed.Web",
            csproj_path="src/web/Shed.Web.csproj",
            directory="src/web",
            is_test=False,
            references=("src/service-defaults/Shed.ServiceDefaults.csproj",),
        ),
        "src/app-host/Shed.AppHost.csproj": ProjectNode(
            name="Shed.AppHost",
            csproj_path="src/app-host/Shed.AppHost.csproj",
            directory="src/app-host",
            is_test=False,
            references=("src/web/Shed.Web.csproj",),
        ),
        "tests/web-tests/Shed.Web.Tests.csproj": ProjectNode(
            name="Shed.Web.Tests",
            csproj_path="tests/web-tests/Shed.Web.Tests.csproj",
            directory="tests/web-tests",
            is_test=True,
            references=(
                "src/service-defaults/Shed.ServiceDefaults.csproj",
                "src/web/Shed.Web.csproj",
            ),
        ),
        "tests/architecture-tests/Shed.Architecture.Tests.csproj": ProjectNode(
            name="Shed.Architecture.Tests",
            csproj_path="tests/architecture-tests/Shed.Architecture.Tests.csproj",
            directory="tests/architecture-tests",
            is_test=True,
            references=(
                "src/service-defaults/Shed.ServiceDefaults.csproj",
                "src/web/Shed.Web.csproj",
            ),
        ),
    }
