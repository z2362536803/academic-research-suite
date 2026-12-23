#!/usr/bin/env python3
"""Safe, idempotent M1 plugin deployer and upgrade CLI for academic-research-suite."""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

DEFAULT_TARGET = os.path.join(
    os.path.expanduser("~"), ".gemini", "config", "plugins", "academic-research-suite"
)


def _load_sibling(name: str, *, required: bool = True):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.py")
    if not required and not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {name}.py from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


upgrade = _load_sibling("deploy_upgrade")
guard = _load_sibling("path_guard", required=False)
journal = upgrade.journal
policy = upgrade.policy


def paths_overlap(norm_a: str, norm_b: str) -> bool:
    drive_a, _ = os.path.splitdrive(norm_a)
    drive_b, _ = os.path.splitdrive(norm_b)
    if drive_a != drive_b:
        return False
    common = os.path.commonpath([norm_a, norm_b])
    return common == norm_a or common == norm_b


def _validate_protected_zones(target_abs: str) -> None:
    if guard is not None:
        guard.validate_deploy_protected_zones(target_abs)
        return
    home = os.path.expanduser("~")
    norm_t = policy.norm_cmp(target_abs)
    auth = policy.norm_cmp(os.path.join(home, ".gemini", "config", "plugins", "academic-research-suite"))
    gp = os.path.dirname(os.path.dirname(os.path.abspath(target_abs)))
    norm_gp = policy.norm_cmp(gp) if gp and os.path.dirname(gp) != gp else ""
    zones = [
        os.path.join(home, "Zotero"),
        os.path.join(home, ".gemini", "config", "plugins", "research-drawing-assistant"),
        r"D:\ego-skills" if os.name == "nt" else os.path.join(home, "ego-skills"),
    ]
    for ev in ("ARS_EGO_SKILLS_DIR", "ARS_RDA_PLUGIN_DIR"):
        if (val := os.environ.get(ev)) is not None and val != "":
            policy.reject_unc_or_device_path(val)
            drv, tail = os.path.splitdrive(val)
            valid_abs = (len(drv) == 2 and drv[0].isascii() and drv[0].isalpha() and drv[1] == ":" and bool(tail) and tail[0] in "\\/") if os.name == "nt" else val.startswith("/")
            if not valid_abs or os.path.dirname(os.path.abspath(val)) == os.path.abspath(val) or (os.path.lexists(val) and not os.path.isdir(val)):
                raise ValueError(f"Invalid {ev}: {val}")
            zones.append(val)
    for z in zones:
        nz = policy.norm_cmp(z)
        if paths_overlap(norm_t, nz) or (norm_gp and journal.is_same_or_inside(norm_gp, nz)):
            raise ValueError(f"Target overlaps protected read-only directory {z}: {target_abs}")
    cfg = policy.norm_cmp(os.path.join(home, ".gemini", "config"))
    if paths_overlap(norm_t, cfg) and norm_t != auth:
        raise ValueError(f"Target overlaps protected ~/.gemini/config outside authorized plugin path: {target_abs}")


def validate_target_safety(target_abs: str, source_abs: str, repo_root_abs: str) -> bool:
    target_exists = policy.check_ancestors_no_reparse(target_abs)
    policy.check_ancestors_no_reparse(repo_root_abs)
    norm_target = policy.norm_cmp(target_abs)
    norm_source = policy.norm_cmp(source_abs)
    norm_repo = policy.norm_cmp(repo_root_abs)
    if os.path.dirname(norm_target) == norm_target:
        raise ValueError(f"Refusing drive/filesystem root as target: {target_abs}")
    if paths_overlap(norm_target, norm_source):
        raise ValueError(f"Target must not overlap with source: {target_abs} vs {source_abs}")
    if paths_overlap(norm_target, norm_repo):
        raise ValueError(f"Target must not overlap with repo root: {target_abs} vs {repo_root_abs}")
    _validate_protected_zones(target_abs)
    return target_exists


def run_gates_check(plugin_dir: str, gates_script: str, repo_root: str | None = None) -> None:
    cmd = [sys.executable, "-I", "-B", gates_script]
    if repo_root is not None and os.path.isfile(os.path.join(os.path.dirname(gates_script), "check_upstream_ars.py")):
        if policy.norm_cmp(plugin_dir) == policy.norm_cmp(os.path.join(repo_root, "plugin")):
            cmd.extend(["--repo-root", repo_root])
    cmd.extend(["--plugin-dir", plugin_dir])
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip()
        raise ValueError(f"Source payload failed check_gates:\n{detail}")


def deploy_new_target(
    source_abs: str, source_dirs: set[str], source_files: set[str],
    target_abs: str, stage_base: str, gates_script: str,
    candidate_bases: list[str] | None = None,
) -> int:
    bases = journal.list_candidate_bases(target_abs) if candidate_bases is None else list(candidate_bases)
    journal.check_pending_transactions(target_abs, bases)
    if policy.check_ancestors_no_reparse(target_abs):
        raise RuntimeError(f"Target already exists; refusing fresh deploy overwrite: {target_abs}")
    stage_dir = tempfile.mkdtemp(prefix="deploy_stage_", dir=stage_base)
    try:
        upgrade.stage_and_verify_source(source_abs, source_dirs, source_files, stage_dir, gates_script)
        journal.check_pending_transactions(target_abs, bases)
        if policy.check_ancestors_no_reparse(target_abs):
            raise RuntimeError(f"Target appeared during staging; refusing overwrite: {target_abs}")
        os.makedirs(os.path.dirname(target_abs), exist_ok=True)
        os.rename(stage_dir, target_abs)
        print(f"Deployed {len(source_files)} file(s) to {target_abs}")
        return 0
    finally:
        if os.path.lexists(stage_dir):
            shutil.rmtree(stage_dir, ignore_errors=False)


def print_upgrade_preview(
    target_abs: str, added: list[str], modified: list[str], deleted: list[str], dir_diff: list[str],
) -> None:
    print(f"[dry-run] Planned upgrade for {target_abs}:")
    for rel in added:
        print(f"  + {rel}")
    for rel in modified:
        print(f"  ~ {rel}")
    for rel in deleted:
        print(f"  - {rel}")
    if dir_diff:
        print(f"  ! dir changes: {', '.join(dir_diff)}")


def _handle_existing_target(
    args: argparse.Namespace,
    source_abs: str, source_dirs: set[str], source_files: set[str],
    target_abs: str, stage_base: str | None, gates_script: str,
    candidate_bases: list[str] | None,
) -> int:
    if not os.path.isdir(target_abs):
        print(f"ERROR: Target exists and is not a directory: {target_abs}", file=sys.stderr)
        return 1
    target_dirs, target_files = policy.scan_tree_safe(target_abs, reject_hidden=False)
    added, deleted, modified, dir_diff = upgrade.verify_tree_match(
        source_abs, source_dirs, source_files, target_abs, target_dirs, target_files
    )
    if not (added or deleted or modified or dir_diff):
        print(f"No changes (idempotent): {target_abs}")
        return 0
    if not args.upgrade:
        print(f"ERROR: Target differs from source ({target_abs}):", file=sys.stderr)
        for label, items in (
            ("missing", added), ("extra", deleted), ("modified", modified), ("dir mismatch", dir_diff)
        ):
            if items:
                print(f"  {label}: {', '.join(items)}", file=sys.stderr)
        return 1
    if not args.apply:
        upgrade.verify_upgrade_ownership(target_abs)
        print_upgrade_preview(target_abs, added, modified, deleted, dir_diff)
        return 0
    assert stage_base is not None
    return upgrade.upgrade_target(
        source_abs, source_dirs, source_files, target_abs, stage_base, gates_script, candidate_bases
    )


def main(argv: list[str] | None = None) -> int:
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(scripts_dir)
    gates_script = os.path.join(scripts_dir, "check_gates.py")

    parser = argparse.ArgumentParser(description="Safe M1 plugin deployer (dry-run by default).")
    parser.add_argument("--source", default=os.path.join(repo_root, "plugin"))
    parser.add_argument("--target", default=DEFAULT_TARGET)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--upgrade", action="store_true")
    args = parser.parse_args(argv)

    try:
        policy.reject_unc_or_device_path(args.source)
        policy.reject_unc_or_device_path(args.target)
        source_abs = os.path.abspath(args.source)
        target_abs = os.path.abspath(args.target)

        source_dirs, source_files = policy.validate_plugin_layout(source_abs)
        run_gates_check(source_abs, gates_script, repo_root=repo_root)

        if not args.apply:
            target_exists = validate_target_safety(target_abs, source_abs, repo_root)
            journal.select_stage_base(target_abs)
            if not target_exists:
                print(f"[dry-run] Planned deployment to {target_abs}:")
                for rel in sorted(source_files):
                    print(f"  + {rel}")
                return 0
            return _handle_existing_target(
                args, source_abs, source_dirs, source_files, target_abs, None, gates_script, None
            )

        validate_target_safety(target_abs, source_abs, repo_root)
        candidate_bases = journal.list_candidate_bases(target_abs)
        stage_base = journal.select_stage_base(target_abs, candidate_bases)
        lock_path, lock_token = journal.acquire_target_lock(stage_base, target_abs)
        try:
            journal.check_pending_transactions(target_abs, candidate_bases)
            target_exists = validate_target_safety(target_abs, source_abs, repo_root)
            if not target_exists:
                return deploy_new_target(
                    source_abs, source_dirs, source_files, target_abs, stage_base, gates_script, candidate_bases
                )
            return _handle_existing_target(
                args, source_abs, source_dirs, source_files, target_abs, stage_base, gates_script, candidate_bases
            )
        finally:
            journal.release_target_lock(lock_path, lock_token)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
