#!/usr/bin/env python3
"""Isolated Git subprocess runner and filesystem cleanup helpers."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import stat
import subprocess
from collections.abc import Iterable, Mapping

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_path_guard():
    path = os.path.join(_SCRIPTS_DIR, "path_guard.py")
    spec = importlib.util.spec_from_file_location("ars_git_path_guard", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load path_guard.py from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = _load_path_guard()
DEVNULL_PATH = os.devnull

BASE_GIT_CONFIG: tuple[str, ...] = (
    "core.autocrlf=false",
    "core.eol=lf",
    "core.symlinks=false",
    "core.longpaths=true",
    f"core.hooksPath={DEVNULL_PATH}",
    "core.fsmonitor=false",
    "submodule.recurse=false",
    "filter.lfs.smudge=",
    "filter.lfs.process=",
)

FETCH_PROTOCOL_CONFIG: tuple[str, ...] = (
    "protocol.allow=never",
    "protocol.https.allow=always",
    "protocol.file.allow=always",
)


def rmtree_force(path: str) -> None:
    """Remove a directory tree, clearing read-only bits on PermissionError."""
    def _onexc(func, target_path, exc):
        if not isinstance(exc, PermissionError):
            raise exc
        os.chmod(target_path, stat.S_IWRITE | stat.S_IREAD)
        func(target_path)

    if os.path.lexists(path):
        shutil.rmtree(path, onexc=_onexc)


def build_isolated_git_env(
    base_env: Mapping[str, str] | None = None,
    *,
    offline: bool = False,
) -> dict[str, str]:
    """Return a minimal Git environment stripping GIT_* and secret keys case-insensitively."""
    source = os.environ if base_env is None else base_env
    env = {k: v for k, v in guard.strip_secret_env(source).items() if not k.upper().startswith("GIT_")}
    env.update({
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": DEVNULL_PATH,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_NO_REPLACE_OBJECTS": "1",
    })
    if offline:
        env["GIT_NO_LAZY_FETCH"] = "1"
        env["GIT_ALLOW_PROTOCOL"] = "ars-offline-deny"
    return env


def resolve_safe_git(env: Mapping[str, str] | None = None) -> str:
    """Resolve git strictly from trusted absolute PATH entries (never implicit CWD)."""
    git_bin = guard.find_trusted_executable("git", env=env, require_exe_on_win=True, check_reparse_on_win=True)
    if git_bin is None:
        raise FileNotFoundError("git executable not found in trusted absolute PATH")
    return git_bin


def build_git_cmd(
    repo_dir: str | None,
    *args: str,
    no_locks: bool = False,
    extra_config: tuple[str, ...] = (),
    git_bin: str | None = None,
) -> list[str]:
    """Construct a hardened git command line with safety config overrides."""
    cmd = [git_bin or resolve_safe_git()]
    if no_locks:
        cmd.append("--no-optional-locks")
    for cfg in (*BASE_GIT_CONFIG, *extra_config):
        cmd.extend(["-c", cfg])
    if repo_dir is not None:
        cmd.extend(["-C", repo_dir])
    cmd.extend(args)
    return cmd


def run_git(
    repo_dir: str | None,
    env: Mapping[str, str],
    *args: str,
    no_locks: bool = False,
    extra_config: tuple[str, ...] = (),
) -> subprocess.CompletedProcess[bytes]:
    """Execute git directly without shell invocation using validated absolute binary."""
    git_bin = resolve_safe_git(env)
    cmd = build_git_cmd(repo_dir, *args, no_locks=no_locks, extra_config=extra_config, git_bin=git_bin)
    return subprocess.run(cmd, env=guard.strip_secret_env(env), capture_output=True, check=False)


def format_git_error(proc: subprocess.CompletedProcess[bytes], label: str) -> str:
    """Format a concise, secret-scrubbed error message for a non-zero git subprocess exit."""
    msg = (
        proc.stderr.decode("utf-8", errors="replace").strip()
        or proc.stdout.decode("utf-8", errors="replace").strip()
    )
    return f"{label} failed (rc={proc.returncode}): {guard.scrub_secrets(msg)}"


def git_capture(
    repo_dir: str,
    env: Mapping[str, str],
    label: str,
    errors: list[str],
    *args: str,
    extra_config: tuple[str, ...] = (),
) -> bytes | None:
    """Run a read-only git command (--no-optional-locks) and return raw stdout."""
    try:
        proc = run_git(
            repo_dir, env, *args, no_locks=True, extra_config=("protocol.allow=never", *extra_config),
        )
    except OSError as exc:
        errors.append(f"{label} failed to start: {guard.scrub_secrets(str(exc))}")
        return None
    if proc.returncode != 0:
        errors.append(format_git_error(proc, label))
        return None
    return proc.stdout


def worktree_blob_mismatches(
    repo_dir: str,
    env: Mapping[str, str],
    rel_files: Iterable[str],
    errors: list[str],
) -> list[str]:
    """Compare on-disk files directly against HEAD tree blobs without reading index/filters."""
    raw_tree = git_capture(
        repo_dir, env, "git ls-tree HEAD", errors, "ls-tree", "-r", "-z", "--full-tree", "HEAD"
    )
    if raw_tree is None:
        return []
    tree: dict[str, tuple[str, str, str]] = {}
    for rec in raw_tree.split(b"\x00"):
        if not rec:
            continue
        meta_b, sep, path_b = rec.partition(b"\t")
        parts = meta_b.decode("ascii", errors="replace").split()
        if not sep or len(parts) != 3:
            errors.append("Unexpected git ls-tree HEAD record format")
            return []
        tree[path_b.decode("utf-8", errors="replace")] = (parts[0], parts[1], parts[2])
    mismatches: list[str] = []
    for rel in sorted(rel_files):
        entry = tree.get(rel)
        if entry is None:
            mismatches.append(rel)
            continue
        mode, obj_type, oid = entry
        if mode not in ("100644", "100755") or obj_type != "blob" or len(oid) not in (40, 64):
            mismatches.append(rel)
            continue
        try:
            with open(os.path.join(repo_dir, *rel.split("/")), "rb") as fh:
                raw = fh.read()
        except OSError as exc:
            errors.append(f"Cannot read {rel}: {exc}")
            continue
        algo = hashlib.sha1 if len(oid) == 40 else hashlib.sha256
        if algo(f"blob {len(raw)}\x00".encode("ascii") + raw).hexdigest() != oid.lower():
            mismatches.append(rel)
    return mismatches


def git_must(
    repo_dir: str,
    env: Mapping[str, str],
    label: str,
    *args: str,
    extra_config: tuple[str, ...] = (),
) -> str:
    """Run a git command and return stripped stdout, raising RuntimeError on failure."""
    proc = run_git(repo_dir, env, *args, no_locks=False, extra_config=extra_config)
    if proc.returncode != 0:
        raise RuntimeError(format_git_error(proc, label))
    return proc.stdout.decode("utf-8", errors="replace").strip()


def stage_sparse_checkout(
    stage_checkout: str,
    repo_url: str,
    tag: str,
    commit: str,
    sparse_paths: list[str],
    env: Mapping[str, str],
) -> None:
    """Initialize, fetch pinned tag with protocol lock, verify commit, and sparse-checkout."""
    git_must(stage_checkout, env, "git init", "init", "--template=")
    git_must(stage_checkout, env, "git remote add", "remote", "add", "origin", repo_url)
    git_must(
        stage_checkout, env, "git fetch tag",
        "fetch", "--depth", "1", "--no-tags", "origin", f"refs/tags/{tag}:refs/tags/{tag}",
        extra_config=FETCH_PROTOCOL_CONFIG,
    )
    if (got := git_must(stage_checkout, env, "git rev-parse tag", "rev-parse", f"{tag}^{{commit}}")) != commit:
        raise RuntimeError(f"Tag {tag} commit mismatch: expected {commit}, got {got}")
    for label, git_args in (
        ("git sparse-checkout init", ("sparse-checkout", "init", "--no-cone")),
        ("git sparse-checkout set", ("sparse-checkout", "set", "--no-cone", "--", *sparse_paths)),
        ("git checkout", ("checkout", "--detach", commit)),
    ):
        git_must(stage_checkout, env, label, *git_args)
