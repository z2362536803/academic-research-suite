#!/usr/bin/env python3
"""Atomic upgrade staging, ownership verification, locking, and rollback."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid


def _load_payload_policy():
    policy_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "payload_policy.py")
    spec = importlib.util.spec_from_file_location("payload_policy", policy_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load payload_policy.py from {policy_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


policy = _load_payload_policy()
RETRY_DELAYS = (0.05, 0.1, 0.2, 0.4)


def target_hash(target_abs: str) -> str:
    return hashlib.sha256(policy.norm_cmp(target_abs).encode("utf-8")).hexdigest()[:24]


def is_same_or_inside(norm_path: str, norm_parent: str) -> bool:
    drive_a, _ = os.path.splitdrive(norm_path)
    drive_b, _ = os.path.splitdrive(norm_parent)
    if drive_a != drive_b:
        return False
    return os.path.commonpath([norm_path, norm_parent]) == norm_parent


def select_stage_base(target_abs: str) -> str:
    """Select an existing same-volume staging directory strictly outside target_parent."""
    policy.reject_unc_or_device_path(target_abs)
    target_parent = os.path.dirname(target_abs)
    norm_parent = policy.norm_cmp(target_parent)
    candidates = [os.path.abspath(tempfile.gettempdir())]
    grandparent = os.path.dirname(target_parent)
    if grandparent != target_parent:
        candidates.append(grandparent)
    for cand in candidates:
        try:
            norm_cand = policy.norm_cmp(cand)
            if is_same_or_inside(norm_cand, norm_parent):
                continue
            if not policy.same_volume(cand, target_abs):
                continue
            if policy.check_ancestors_no_reparse(cand) and os.path.isdir(cand):
                return cand
        except (ValueError, OSError):
            continue
    raise ValueError(f"Cannot find safe staging directory on same volume outside {target_parent}")


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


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


def acquire_target_lock(stage_base: str, target_abs: str) -> tuple[str, str]:
    """Create an exclusive per-target lock file in stage_base."""
    lock_path = os.path.join(stage_base, f"ars_deploy_{target_hash(target_abs)}.lock")
    token = uuid.uuid4().hex
    payload = json.dumps({"pid": os.getpid(), "target": policy.norm_cmp(target_abs), "token": token})
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise RuntimeError(
            f"Target is locked by another deployment ({lock_path}). "
            "Wait for it to finish or inspect pending transactions before removing a stale lock."
        ) from exc
    try:
        os.write(fd, payload.encode("utf-8"))
    finally:
        os.close(fd)
    return lock_path, token


def release_target_lock(lock_path: str, token: str) -> None:
    """Release lock_path only if owned by this process token."""
    try:
        with open(lock_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return
    if isinstance(data, dict) and data.get("token") == token:
        try:
            os.unlink(lock_path)
        except OSError:
            pass


def check_pending_transactions(stage_base: str, target_abs: str) -> None:
    """Abort if any unfinished txn.json exists in stage_base for this target."""
    norm_tgt = policy.norm_cmp(target_abs)
    prefix = f"ars_txn_{target_hash(target_abs)}_"
    with os.scandir(stage_base) as entries:
        for entry in sorted(entries, key=lambda e: e.name):
            if not entry.name.startswith("ars_txn_"):
                continue
            exists, is_rep, _ = policy.inspect_path(entry.path)
            if not exists or is_rep or not entry.is_dir(follow_symlinks=False):
                continue
            txn_file = os.path.join(entry.path, "txn.json")
            t_exists, t_rep, _ = policy.inspect_path(txn_file)
            if not t_exists:
                continue
            if t_rep:
                raise RuntimeError(f"Reparse point detected on transaction file: {txn_file}")
            try:
                with open(txn_file, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, json.JSONDecodeError) as exc:
                if entry.name.startswith(prefix):
                    raise RuntimeError(
                        f"Corrupt pending transaction record at {txn_file}: {exc}. "
                        f"Inspect {entry.path} and recover manually before deploying."
                    ) from exc
                continue
            if isinstance(data, dict) and data.get("target_norm") == norm_tgt and data.get("state") != "committed":
                backup = str(data.get("backup", ""))
                b_exists = bool(backup) and os.path.lexists(backup)
                raise RuntimeError(
                    f"Unfinished upgrade transaction detected for {target_abs}!\n"
                    f"  txn_file: {txn_file}\n"
                    f"  state:    {data.get('state')}\n"
                    f"  backup:   {backup} (exists={b_exists})\n"
                    f"  stage:    {data.get('stage')}\n"
                    "Recovery: Close AGY, restore the backup directory back to the target path if needed, "
                    "verify target contents, and remove the transaction directory before retrying."
                )


def verify_upgrade_ownership(target_abs: str) -> None:
    """Prove target_abs is an unmodified academic-research-suite installation."""
    errors: list[str] = []
    policy.validate_plugin_layout(target_abs, errors)
    pjson_path = os.path.join(target_abs, "plugin.json")
    if os.path.isfile(pjson_path) and not os.path.islink(pjson_path):
        try:
            text = policy.read_text_lf_no_bom(pjson_path, "target plugin.json")
            data = policy.parse_strict_json_object(text, "target plugin.json")
            if data.get("name") != "academic-research-suite":
                errors.append("target plugin.json 'name' must be 'academic-research-suite'")
        except ValueError as exc:
            errors.append(str(exc))
    if errors:
        joined = "\n  - ".join(errors)
        raise ValueError(f"Upgrade ownership verification failed for {target_abs}:\n  - {joined}")


def _write_txn(txn_file: str, data: dict[str, object]) -> None:
    with open(txn_file, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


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


def upgrade_target(
    source_abs: str, source_dirs: set[str], source_files: set[str],
    target_abs: str, stage_base: str, gates_script: str,
) -> int:
    """Perform two-phase atomic upgrade with transaction persistence and rollback."""
    verify_upgrade_ownership(target_abs)
    txn_dir = tempfile.mkdtemp(prefix=f"ars_txn_{target_hash(target_abs)}_", dir=stage_base)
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
    except Exception:
        shutil.rmtree(txn_dir, ignore_errors=True)
        raise

    try:
        _rename_with_retry(target_abs, backup_dir)
    except OSError as exc:
        shutil.rmtree(txn_dir, ignore_errors=True)
        print(
            f"ERROR: Could not move existing target to backup ({exc}). "
            "Close AGY and any process holding files in the plugin directory, then retry.",
            file=sys.stderr,
        )
        return 1

    txn_data["state"] = "backed_up"
    _write_txn(txn_file, txn_data)

    try:
        _rename_with_retry(stage_dir, target_abs)
    except OSError as swap_exc:
        txn_data["state"] = "rolling_back"
        txn_data["error"] = str(swap_exc)
        _write_txn(txn_file, txn_data)
        try:
            _rename_with_retry(backup_dir, target_abs)
        except OSError as rb_exc:
            txn_data["state"] = "rollback_failed"
            txn_data["error"] = f"swap={swap_exc}; rollback={rb_exc}"
            _write_txn(txn_file, txn_data)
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
        shutil.rmtree(txn_dir, ignore_errors=True)
        print(
            f"ERROR: Upgrade swap failed ({swap_exc}); original plugin was rolled back cleanly.",
            file=sys.stderr,
        )
        return 1

    if not policy.check_ancestors_no_reparse(target_abs) or not os.path.isdir(target_abs):
        print(f"ERROR: Post-upgrade verification failed at {target_abs}", file=sys.stderr)
        return 1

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
    print(f"Upgraded {target_abs} ({len(source_files)} file(s))")
    return 0
