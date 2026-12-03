""".NET project dependency graph discovery, impact areas, and blast radius."""

from __future__ import annotations

import os
import posixpath
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path
from typing import Any

from .models import FileDiff, ProjectNode, matches_any_glob, normalize_posix


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _discover_csproj_paths(repo_root: Path) -> list[str]:
    discovered: set[str] = set()

    slnx_path = repo_root / "shed.slnx"
    if slnx_path.is_file():
        try:
            tree = ET.parse(slnx_path)
            for elem in tree.getroot().iter():
                if _local_tag(elem.tag) == "Project":
                    raw_p = elem.attrib.get("Path", "").strip()
                    if raw_p:
                        norm = normalize_posix(raw_p)
                        if (repo_root / norm).is_file():
                            discovered.add(norm)
        except ET.ParseError:
            pass

    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in {".git", "bin", "obj", "node_modules", ".vs", "TestResults", "StrykerOutput"}
        ]
        for fname in filenames:
            if fname.endswith(".csproj"):
                full = Path(dirpath) / fname
                rel = normalize_posix(str(full.relative_to(repo_root)))
                discovered.add(rel)

    return sorted(discovered)


def build_project_graph(
    repo_root: Path,
    policy: dict[str, Any],
) -> dict[str, ProjectNode]:
    test_prefix = str(policy["blast_radius"].get("test_project_prefix", "tests/"))
    nodes: dict[str, ProjectNode] = {}

    for csproj_rel in _discover_csproj_paths(repo_root):
        csproj_full = repo_root / csproj_rel
        proj_dir = posixpath.dirname(csproj_rel)
        proj_name = Path(csproj_rel).stem
        is_test = csproj_rel.startswith(test_prefix)
        refs: list[str] = []

        try:
            tree = ET.parse(csproj_full)
            for elem in tree.getroot().iter():
                tag = _local_tag(elem.tag)
                if tag == "IsTestProject" and (elem.text or "").strip().lower() == "true":
                    is_test = True
                elif tag == "ProjectReference":
                    inc = elem.attrib.get("Include", "").strip()
                    if inc:
                        inc_posix = inc.replace("\\", "/")
                        resolved = normalize_posix(posixpath.join(proj_dir, inc_posix))
                        refs.append(resolved)
        except (ET.ParseError, OSError):
            pass

        nodes[csproj_rel] = ProjectNode(
            name=proj_name,
            csproj_path=csproj_rel,
            directory=proj_dir,
            is_test=is_test,
            references=tuple(sorted(set(refs))),
        )

    return nodes


def _map_file_to_project(path: str, projects: dict[str, ProjectNode]) -> ProjectNode | None:
    norm = normalize_posix(path)
    best: ProjectNode | None = None
    best_len = -1
    for node in projects.values():
        prefix = node.directory.rstrip("/") + "/"
        if norm == node.csproj_path or norm.startswith(prefix):
            if len(prefix) > best_len:
                best = node
                best_len = len(prefix)
    return best


def compute_impact_areas(files: tuple[FileDiff, ...], policy: dict[str, Any]) -> list[dict[str, Any]]:
    areas: list[dict[str, Any]] = []
    for area_cfg in policy.get("impact_areas", []):
        globs = area_cfg.get("globs", [])
        matched = [f.path for f in files if matches_any_glob(f.path, globs)]
        if matched:
            areas.append(
                {
                    "name": str(area_cfg["name"]),
                    "layer": str(area_cfg["layer"]),
                    "file_count": len(matched),
                    "files": matched,
                }
            )
    return areas


def compute_blast_radius(
    files: tuple[FileDiff, ...],
    projects: dict[str, ProjectNode],
    impact_areas: list[dict[str, Any]],
    policy: dict[str, Any],
) -> dict[str, Any]:
    br_cfg = policy["blast_radius"]
    control_plane_files = sorted(
        {
            p
            for f in files
            for p in ((f.path, f.old_path) if f.old_path else (f.path,))
            if matches_any_glob(p, policy["control_plane_globs"])
        }
    )
    solution_wide_files = sorted(
        {
            p
            for f in files
            for p in ((f.path, f.old_path) if f.old_path else (f.path,))
            if matches_any_glob(p, policy["solution_wide_globs"])
        }
    )

    control_plane_touched = bool(control_plane_files)
    solution_wide_touched = bool(solution_wide_files)

    prod_projects = {p: n for p, n in projects.items() if not n.is_test}
    test_projects = {p: n for p, n in projects.items() if n.is_test}

    # Build reverse adjacency maps: target_csproj -> dependent csprojs
    prod_rev: dict[str, set[str]] = {p: set() for p in projects}
    test_rev: dict[str, set[str]] = {p: set() for p in projects}
    for csproj_path, node in projects.items():
        for ref in node.references:
            if ref in projects:
                if node.is_test:
                    test_rev[ref].add(csproj_path)
                else:
                    prod_rev[ref].add(csproj_path)

    direct_prod_paths: set[str] = set()
    direct_test_paths: set[str] = set()
    for f in files:
        owner = _map_file_to_project(f.path, projects)
        if owner is None:
            continue
        if owner.is_test:
            direct_test_paths.add(owner.csproj_path)
        else:
            direct_prod_paths.add(owner.csproj_path)

    # BFS over production reverse dependencies only
    transitive_prod_paths: set[str] = set()
    if solution_wide_touched:
        transitive_prod_paths = set(prod_projects.keys()) - direct_prod_paths
    else:
        queue: deque[str] = deque(direct_prod_paths)
        visited: set[str] = set(direct_prod_paths)
        while queue:
            curr = queue.popleft()
            for dep in prod_rev.get(curr, ()):
                if dep not in visited:
                    visited.add(dep)
                    transitive_prod_paths.add(dep)
                    queue.append(dep)

    impacted_prod_paths = direct_prod_paths | transitive_prod_paths

    # Separate Verification Scope: test projects directly touched OR covering impacted prod projects
    verification_test_paths: set[str] = set(direct_test_paths)
    if solution_wide_touched:
        verification_test_paths |= set(test_projects.keys())
    else:
        for p in impacted_prod_paths:
            verification_test_paths |= test_rev.get(p, set())

    # Runtime / architectural layers crossed (exclude tests & docs from runtime spread)
    runtime_layers = sorted(
        {
            str(area["layer"])
            for area in impact_areas
            if area["layer"] not in {"tests", "docs"}
        }
    )

    total_prod = len(prod_projects)
    dep_sat = float(br_cfg.get("dependent_saturation_count", 6.0))
    ref_prod = float(br_cfg.get("small_repo_reference_prod_projects", 8.0))
    fanin_max = float(br_cfg.get("fanin_max_points", 55))

    if total_prod > 0 and impacted_prod_paths:
        abs_factor = min(
            1.0,
            (0.35 * len(direct_prod_paths) + 1.0 * len(transitive_prod_paths)) / max(dep_sat, 1.0),
        )
        ratio_factor = len(impacted_prod_paths) / float(total_prod)
        small_repo_weight = min(1.0, float(total_prod) / max(ref_prod, 1.0))
        effective_fanin = 0.65 * abs_factor + 0.35 * (ratio_factor * small_repo_weight)
        fanin_points = effective_fanin * fanin_max
    else:
        fanin_points = 0.0

    layer_points = min(
        float(br_cfg.get("layer_max_points", 20)),
        len(runtime_layers) * float(br_cfg.get("layer_points_per_layer", 5)),
    )

    shared_foundation = (
        not solution_wide_touched
        and total_prod >= 2
        and len(transitive_prod_paths) >= 2
        and len(impacted_prod_paths) == total_prod
    )
    shared_bonus = float(br_cfg.get("shared_foundation_bonus", 10)) if shared_foundation else 0.0
    solution_bonus = float(br_cfg.get("solution_wide_bonus", 40)) if solution_wide_touched else 0.0
    control_bonus = float(br_cfg.get("control_plane_bonus", 45)) if control_plane_touched else 0.0

    score = int(max(0, min(100, round(fanin_points + layer_points + shared_bonus + solution_bonus + control_bonus))))

    if control_plane_touched:
        scope_label = "Control-Plane"
    elif solution_wide_touched or shared_foundation:
        scope_label = "Solution-Wide"
    elif len(runtime_layers) >= 2 or len(transitive_prod_paths) >= 2:
        scope_label = "Cross-Layer"
    elif impacted_prod_paths:
        scope_label = "Localized"
    else:
        scope_label = "Isolated"

    project_edges: list[dict[str, Any]] = []
    for csproj_path in sorted(projects.keys()):
        node = projects[csproj_path]
        for ref in sorted(node.references):
            if ref in projects:
                target = projects[ref]
                project_edges.append(
                    {
                        "from": node.name,
                        "to": target.name,
                        "from_is_test": node.is_test,
                        "to_is_test": target.is_test,
                    }
                )

    return {
        "score": score,
        "scope_label": scope_label,
        "total_prod_projects": total_prod,
        "total_test_projects": len(test_projects),
        "direct_prod_projects": sorted(projects[p].name for p in direct_prod_paths),
        "transitive_prod_dependents": sorted(projects[p].name for p in transitive_prod_paths),
        "impacted_prod_projects": sorted(projects[p].name for p in impacted_prod_paths),
        "verification_scope_test_projects": sorted(projects[p].name for p in verification_test_paths),
        "project_edges": project_edges,
        "runtime_layers_crossed": runtime_layers,
        "control_plane_touched": control_plane_touched,
        "control_plane_files": control_plane_files,
        "solution_wide_touched": solution_wide_touched,
        "solution_wide_files": solution_wide_files,
    }
