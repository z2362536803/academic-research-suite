#!/usr/bin/env python3
"""Atomic upgrade staging, ownership verification, staleness check, and rollback."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time

TargetSnapshot = tuple[tuple[str, ...], tuple[tuple[str, str], ...]]


def _load_sibling(name: str):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.py")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {name}.py from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


journal = _load_sibling("deploy_journal")
policy = journal.policy
RETRY_DELAYS = (0.05, 0.1, 0.2, 0.4)

# Re-export control-base, locking, and pending-transaction helpers for callers.
target_hash = journal.target_hash
is_same_or_inside = journal.is_same_or_inside
list_candidate_bases = journal.list_candidate_bases
select_stage_base = journal.select_stage_base
acquire_target_lock = journal.acquire_target_lock
release_target_lock = journal.release_target_lock
check_pending_transactions = journal.check_pending_transactions


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def _hash_file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_tree_match(
    dir_a: str, dirs_a: set[str], files_a: set[str],
    dir_b: str, dirs_b: set[str], files_b: set[str],
) -> tuple[list[str], list[str], list[str], list[str]]:
    missing = sorted(files_a - files_b)
    extra = sorted(files_b - files_a)
    dir_diff = sorted((dirs_b - dirs_a) | (dirs_a - dirs_b))
    modified = [
        rel for rel in sorted(files_a & files_b)
        if read_bytes(os.path.join(dir_a, *rel.split("/"))) != read_bytes(os.path.join(dir_b, *rel.split("/")))
    ]
    return missing, extra, modified, dir_diff


def stage_and_verify_source(
    source_abs: str, source_dirs: set[str], source_files: set[str],
    stage_dir: str, gates_script: str,
) -> None:
    """Copy source into private stage, run check_gates on stage, and byte-verify."""
    for rel in sorted(source_files):
        src_file = os.path.join(source_abs, *rel.split("/"))
        dst_file = os.path.join(stage_dir, *rel.split("/"))
        os.makedirs(os.path.dirname(dst_file), exist_ok=True)
        with open(dst_file, "wb") as fh:
            fh.write(read_bytes(src_file))
    stage_dirs, stage_files = policy.scan_tree_safe(stage_dir, reject_hidden=True)
    proc = subprocess.run(
        [sys.executable, "-I", "-B", gates_script, "--plugin-dir", stage_dir],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip()
        raise ValueError(f"Staged payload failed check_gates:\n{detail}")
    missing, extra, modified, dir_diff = verify_tree_match(
        source_abs, source_dirs, source_files, stage_dir, stage_dirs, stage_files
    )
    if missing or extra or modified or dir_diff:
        raise RuntimeError(
            f"Staging mismatch: missing={missing} extra={extra} modified={modified} dirs={dir_diff}"
        )


def verify_upgrade_ownership(target_abs: str) -> TargetSnapshot:
    """Prove target_abs is an unmodified academic-research-suite tree and snapshot it."""
    errors: list[str] = []
    rel_dirs, rel_files = policy.validate_plugin_layout(target_abs, errors)
    pjson_path = os.path.join(target_abs, "plugin.json")
    try:
        p_exists, p_rep, _ = policy.inspect_path(pjson_path)
    except OSError as exc:
        p_exists, p_rep = False, False
        errors.append(f"Cannot inspect target plugin.json: {exc}")
    if p_exists and not p_rep and os.path.isfile(pjson_path):
        try:
            text = policy.read_text_lf_no_bom(pjson_path, "target plugin.json")
            data = policy.parse_strict_json_object(text, "target plugin.json")
            if data.get("name") != "academic-research-suite":
                errors.append("target plugin.json 'name' must be 'academic-research-suite'")
        except ValueError as exc:
            errors.append(str(exc))

    file_hashes: list[tuple[str, str]] = []
    if not errors:
        for rel in sorted(rel_files):
            fpath = os.path.join(target_abs, *rel.split("/"))
            try:
                exists, is_rep, _ = policy.inspect_path(fpath)
                if is_rep or not exists or not os.path.isfile(fpath):
                    errors.append(f"Target file changed or invalid during snapshot: {rel}")
                    continue
                file_hashes.append((rel, _hash_file_sha256(fpath)))
            except OSError as exc:
                errors.append(f"Cannot read target file {rel}: {exc}")

    if errors:
        joined = "\n  - ".join(errors)
        raise ValueError(f"Upgrade ownership verification failed for {target_abs}:\n  - {joined}")
    return tuple(sorted(rel_dirs)), tuple(file_hashes)


def _describe_snapshot_diff(before: TargetSnapshot, after: TargetSnapshot) -> str:
    dirs_b, files_b = set(before[0]), dict(before[1])
    dirs_a, files_a = set(after[0]), dict(after[1])
    diffs = (
        ("added", sorted(set(files_a) - set(files_b))),
        ("removed", sorted(set(files_b) - set(files_a))),
        ("modified", sorted(k for k in (set(files_a) & set(files_b)) if files_a[k] != files_b[k])),
        ("dirs", sorted((dirs_a - dirs_b) | (dirs_b - dirs_a))),
    )
    return ", ".join(f"{name}={items}" for name, items in diffs if items) or "snapshot mismatch"


def _write_txn(txn_file: str, data: dict[str, object]) -> None:
    journal.write_txn(txn_file, data)


def _try_write_txn(txn_file: str, data: dict[str, object]) -> Exception | None:
    try:
        _write_txn(txn_file, data)
        return None
    except Exception as exc:
        return exc


def _cleanup_txn_dir(txn_dir: str, txn_file: str, stage_dir: str | None = None) -> str:
    if stage_dir and os.path.lexists(stage_dir):
        shutil.rmtree(stage_dir, ignore_errors=True)
    warn = ""
    if os.path.lexists(txn_file):
        try:
            os.unlink(txn_file)
        except OSError as exc:
            warn = f"leftover txn record {txn_file} could not be removed: {exc}"
    if os.path.lexists(txn_dir):
        shutil.rmtree(txn_dir, ignore_errors=True)
    return warn


def _is_transient_lock(exc: OSError) -> bool:
    return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32)


def _rename_with_retry(src: str, dst: str) -> None:
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            os.rename(src, dst)
            return
        except OSError as exc:
            if not _is_transient_lock(exc) or attempt >= len(RETRY_DELAYS):
                raise
            time.sleep(RETRY_DELAYS[attempt])


def _rollback_after_backup(
    target_abs: str, backup_dir: str, stage_dir: str,
    txn_dir: str, txn_file: str, txn_data: dict[str, object], swap_exc: Exception,
) -> int:
    txn_data["state"] = "rolling_back"
    txn_data["error"] = str(swap_exc)
    rb_journal_err = _try_write_txn(txn_file, txn_data)
    try:
        _rename_with_retry(backup_dir, target_abs)
    except Exception as rb_exc:
        txn_data["state"] = "rollback_failed"
        txn_data["error"] = f"swap={swap_exc}; rollback={rb_exc}"
        _try_write_txn(txn_file, txn_data)
        print(
            f"CRITICAL: Upgrade swap failed ({swap_exc}) AND rollback failed ({rb_exc})!\n"
            f"  Target path: {target_abs}\n"
            f"  Backup path: {backup_dir}\n"
            f"  Txn record:  {txn_file}\n"
            f"Manual recovery: Close AGY, move '{backup_dir}' back to '{target_abs}', "
            f"then remove '{txn_dir}'.",
            file=sys.stderr,
        )
        return 1
    cleanup_err = _cleanup_txn_dir(txn_dir, txn_file, stage_dir=stage_dir)
    notes = [
        msg for msg in (
            f"journal update warning: {rb_journal_err}" if rb_journal_err else "",
            cleanup_err,
        ) if msg
    ]
    note = f" ({'; '.join(notes)})" if notes else ""
    print(
        f"ERROR: Upgrade swap failed ({swap_exc}); original plugin was rolled back cleanly.{note}",
        file=sys.stderr,
    )
    return 1


def _finalize_committed_upgrade(
    target_abs: str, backup_dir: str, txn_dir: str,
    txn_file: str, txn_data: dict[str, object], file_count: int,
) -> int:
    try:
        ok = policy.check_ancestors_no_reparse(target_abs) and os.path.isdir(target_abs)
    except (ValueError, OSError) as exc:
        print(f"ERROR: Post-upgrade verification failed at {target_abs}: {exc}", file=sys.stderr)
        return 1
    if not ok:
        print(f"ERROR: Post-upgrade verification failed at {target_abs}", file=sys.stderr)
        return 1

    txn_data["state"] = "committed"
    _try_write_txn(txn_file, txn_data)

    cleanup_warn = ""
    if os.path.lexists(backup_dir):
        try:
            shutil.rmtree(backup_dir)
        except OSError as exc:
            cleanup_warn = (
                f"WARNING: New version is active at {target_abs}, but backup cleanup failed "
                f"({exc}). Remove leftover backup manually: {backup_dir}"
            )
    try:
        if os.path.lexists(txn_file):
            os.unlink(txn_file)
        if not cleanup_warn and os.path.lexists(txn_dir):
            shutil.rmtree(txn_dir)
    except OSError as exc:
        if not cleanup_warn:
            cleanup_warn = f"WARNING: New version is active, but txn cleanup failed: {exc}"
    if cleanup_warn:
        print(cleanup_warn, file=sys.stderr)
    print(f"Upgraded {target_abs} ({file_count} file(s))")
    return 0


def upgrade_target(
    source_abs: str, source_dirs: set[str], source_files: set[str],
    target_abs: str, stage_base: str, gates_script: str,
    candidate_bases: list[str] | None = None,
) -> int:
    """Perform two-phase atomic upgrade with transaction persistence and rollback."""
    bases = journal.list_candidate_bases(target_abs) if candidate_bases is None else list(candidate_bases)
    journal.check_pending_transactions(target_abs, bases)
    if not policy.check_ancestors_no_reparse(target_abs) or not os.path.isdir(target_abs):
        raise ValueError(f"Upgrade target missing or not a directory: {target_abs}")

    initial_snapshot = verify_upgrade_ownership(target_abs)
    txn_dir = tempfile.mkdtemp(prefix=f"ars_txn_{journal.target_hash(target_abs)}_", dir=stage_base)
    stage_dir = os.path.join(txn_dir, "stage")
    backup_dir = os.path.join(txn_dir, "backup")
    txn_file = os.path.join(txn_dir, "txn.json")
    txn_data: dict[str, object] = {
        "version": 1,
        "target": target_abs,
        "target_norm": policy.norm_cmp(target_abs),
        "stage": stage_dir,
        "backup": backup_dir,
        "state": "staging",
    }
    try:
        os.makedirs(stage_dir, exist_ok=False)
        stage_and_verify_source(source_abs, source_dirs, source_files, stage_dir, gates_script)
        txn_data["state"] = "prepared"
        _write_txn(txn_file, txn_data)
        current_snapshot = verify_upgrade_ownership(target_abs)
        if current_snapshot != initial_snapshot:
            diff = _describe_snapshot_diff(initial_snapshot, current_snapshot)
            raise ValueError(f"Target changed during staging ({diff}); aborting upgrade before swap.")
    except Exception:
        _cleanup_txn_dir(txn_dir, txn_file, stage_dir=stage_dir)
        raise

    try:
        _rename_with_retry(target_abs, backup_dir)
    except OSError as exc:
        _cleanup_txn_dir(txn_dir, txn_file, stage_dir=stage_dir)
        print(
            f"ERROR: Could not move existing target to backup ({exc}). "
            "Close AGY and any process holding files in the plugin directory, then retry.",
            file=sys.stderr,
        )
        return 1

    try:
        txn_data["state"] = "backed_up"
        _write_txn(txn_file, txn_data)
        post_rename_snapshot = verify_upgrade_ownership(backup_dir)
        if post_rename_snapshot != initial_snapshot:
            raise ValueError(
                f"Target changed before swap ({_describe_snapshot_diff(initial_snapshot, post_rename_snapshot)})"
            )
        _rename_with_retry(stage_dir, target_abs)
    except Exception as swap_exc:
        return _rollback_after_backup(
            target_abs, backup_dir, stage_dir, txn_dir, txn_file, txn_data, swap_exc
        )

    return _finalize_committed_upgrade(
        target_abs, backup_dir, txn_dir, txn_file, txn_data, len(source_files)
    )
