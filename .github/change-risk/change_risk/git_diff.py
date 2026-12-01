"""Git diff collection and parsing utilities."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .models import EMPTY_TREE_SHA, ChangeRiskError, DiffCollection, FileDiff, normalize_posix


def _run_git(repo_root: Path, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        raise ChangeRiskError(f"Failed to invoke git: {exc}") from exc

    if check and proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        raise ChangeRiskError(f"git {' '.join(args)} failed (exit {proc.returncode}): {err}")
    return proc


def resolve_repo_root(start_dir: Path | None = None) -> Path:
    cwd = start_dir or Path.cwd()
    proc = _run_git(cwd, ["rev-parse", "--show-toplevel"])
    return Path(proc.stdout.strip()).resolve()


def _ref_exists(repo_root: Path, ref: str) -> bool:
    proc = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], check=False)
    return proc.returncode == 0


def _resolve_local_base(repo_root: Path) -> str:
    has_head = _ref_exists(repo_root, "HEAD")
    if not has_head:
        return EMPTY_TREE_SHA

    for candidate in ("origin/main", "main", "origin/master", "master"):
        if _ref_exists(repo_root, candidate):
            mb = _run_git(repo_root, ["merge-base", candidate, "HEAD"], check=False)
            if mb.returncode == 0 and mb.stdout.strip():
                return mb.stdout.strip()
    return "HEAD"


def _parse_name_status_z(raw: str) -> dict[str, tuple[str, str | None]]:
    """Parse `git diff --name-status -M -z` output into path -> (status, old_path)."""
    result: dict[str, tuple[str, str | None]] = {}
    tokens = raw.split("\0")
    i = 0
    n = len(tokens)
    while i < n:
        status_tok = tokens[i]
        if not status_tok:
            i += 1
            continue
        code = status_tok[0]
        if code in ("R", "C"):
            if i + 2 >= n:
                break
            old_p = normalize_posix(tokens[i + 1])
            new_p = normalize_posix(tokens[i + 2])
            result[new_p] = (code, old_p)
            i += 3
        else:
            if i + 1 >= n:
                break
            path = normalize_posix(tokens[i + 1])
            result[path] = (code, None)
            i += 2
    return result


def _parse_numstat_z(raw: str) -> dict[str, tuple[int, int, bool]]:
    """Parse `git diff --numstat -M -z` output into path -> (add, del, is_binary)."""
    result: dict[str, tuple[int, int, bool]] = {}
    tokens = raw.split("\0")
    i = 0
    n = len(tokens)
    while i < n:
        entry = tokens[i]
        if not entry:
            i += 1
            continue
        parts = entry.split("\t")
        if len(parts) < 3:
            i += 1
            continue
        add_s, del_s, path_field = parts[0], parts[1], parts[2]
        is_binary = add_s == "-" or del_s == "-"
        additions = 0 if is_binary else int(add_s)
        deletions = 0 if is_binary else int(del_s)
        if path_field == "":
            # Rename/copy in -z numstat: "add\tdel\t\0old_path\0new_path\0"
            if i + 2 >= n:
                break
            new_p = normalize_posix(tokens[i + 2])
            result[new_p] = (additions, deletions, is_binary)
            i += 3
        else:
            result[normalize_posix(path_field)] = (additions, deletions, is_binary)
            i += 1
    return result


def _parse_unified_diff(raw: str) -> dict[str, tuple[list[str], list[str]]]:
    """Parse `git diff --unified=0 --no-color` into path -> (added_lines, removed_lines)."""
    per_file: dict[str, tuple[list[str], list[str]]] = {}
    current_path: str | None = None
    old_path: str | None = None
    in_hunk = False

    for line in raw.splitlines():
        if line.startswith("diff --git "):
            current_path = None
            old_path = None
            in_hunk = False
            m = re.match(r"^diff --git a/(.+?) b/(.+)$", line)
            if m:
                old_path = normalize_posix(m.group(1))
                current_path = normalize_posix(m.group(2))
            continue
        if not in_hunk:
            if line.startswith("+++ "):
                target = line[4:].strip()
                if target == "/dev/null":
                    current_path = old_path
                elif target.startswith("b/"):
                    current_path = normalize_posix(target[2:])
                continue
            if line.startswith("--- "):
                src = line[4:].strip()
                if src.startswith("a/"):
                    old_path = normalize_posix(src[2:])
                continue
        if line.startswith("@@ "):
            in_hunk = True
            continue
        if not in_hunk or current_path is None:
            continue
        if line.startswith("+"):
            added, _ = per_file.setdefault(current_path, ([], []))
            added.append(line[1:])
        elif line.startswith("-"):
            _, removed = per_file.setdefault(current_path, ([], []))
            removed.append(line[1:])

    return per_file


def _collect_untracked_files(repo_root: Path) -> list[FileDiff]:
    proc = _run_git(repo_root, ["ls-files", "--others", "--exclude-standard", "-z"], check=False)
    if proc.returncode != 0 or not proc.stdout:
        return []

    untracked: list[FileDiff] = []
    for raw_path in proc.stdout.split("\0"):
        if not raw_path:
            continue
        rel = normalize_posix(raw_path)
        full = repo_root / rel
        if not full.is_file():
            continue
        try:
            raw_bytes = full.read_bytes()
        except OSError:
            continue
        is_binary = b"\x00" in raw_bytes[:8192]
        if is_binary:
            untracked.append(
                FileDiff(
                    path=rel,
                    status="A",
                    additions=0,
                    deletions=0,
                    is_binary=True,
                    is_untracked=True,
                )
            )
        else:
            text = raw_bytes.decode("utf-8", errors="replace")
            lines = tuple(text.splitlines())
            untracked.append(
                FileDiff(
                    path=rel,
                    status="A",
                    additions=len(lines),
                    deletions=0,
                    is_binary=False,
                    is_untracked=True,
                    added_lines=lines,
                    removed_lines=(),
                )
            )
    return untracked


def collect_git_diff(
    repo_root: Path,
    *,
    base_ref: str | None = None,
    head_ref: str | None = None,
    staged: bool = False,
    working_tree: bool = False,
) -> DiffCollection:
    include_untracked = False

    if base_ref or head_ref:
        if not (base_ref and head_ref):
            raise ChangeRiskError("Both --base and --head must be provided together.")
        if base_ref.startswith("-") or head_ref.startswith("-"):
            raise ChangeRiskError("Git refs for --base and --head must not start with '-'.")
        mode = "commit-range"
        diff_args = [base_ref, head_ref]
        display_base = base_ref
        display_head = head_ref
    elif staged:
        mode = "staged"
        target = "HEAD" if _ref_exists(repo_root, "HEAD") else EMPTY_TREE_SHA
        diff_args = ["--cached", target]
        display_base = target
        display_head = "INDEX"
    elif working_tree:
        mode = "working-tree"
        target = "HEAD" if _ref_exists(repo_root, "HEAD") else EMPTY_TREE_SHA
        diff_args = [target]
        display_base = target
        display_head = "WORKING-TREE"
        include_untracked = True
    else:
        mode = "local-smart"
        resolved_base = _resolve_local_base(repo_root)
        diff_args = [resolved_base]
        display_base = resolved_base
        display_head = "WORKING-TREE"
        include_untracked = True

    ns_proc = _run_git(repo_root, ["diff", "--name-status", "-M", "-z", *diff_args])
    num_proc = _run_git(repo_root, ["diff", "--numstat", "-M", "-z", *diff_args])
    uni_proc = _run_git(repo_root, ["diff", "--unified=0", "--no-color", "-M", *diff_args])

    name_status = _parse_name_status_z(ns_proc.stdout)
    numstat = _parse_numstat_z(num_proc.stdout)
    unified = _parse_unified_diff(uni_proc.stdout)

    all_paths = sorted(set(name_status.keys()) | set(numstat.keys()))
    file_diffs: dict[str, FileDiff] = {}

    for path in all_paths:
        status, old_path = name_status.get(path, ("M", None))
        additions, deletions, is_binary = numstat.get(path, (0, 0, False))
        added_lines, removed_lines = unified.get(path, ([], []))
        file_diffs[path] = FileDiff(
            path=path,
            status=status,
            additions=additions,
            deletions=deletions,
            is_binary=is_binary,
            is_untracked=False,
            old_path=old_path,
            added_lines=tuple(added_lines),
            removed_lines=tuple(removed_lines),
        )

    if include_untracked:
        for ut in _collect_untracked_files(repo_root):
            file_diffs.setdefault(ut.path, ut)

    ordered = tuple(file_diffs[p] for p in sorted(file_diffs.keys()))
    return DiffCollection(
        mode=mode,
        base_ref=display_base,
        head_ref=display_head,
        files=ordered,
    )
