#!/usr/bin/env python3
"""Control-base selection, per-target locking, and atomic upgrade journaling."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import tempfile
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


def target_hash(target_abs: str) -> str:
    return hashlib.sha256(policy.norm_cmp(target_abs).encode("utf-8")).hexdigest()[:24]


def is_same_or_inside(norm_path: str, norm_parent: str) -> bool:
    drive_a, _ = os.path.splitdrive(norm_path)
    drive_b, _ = os.path.splitdrive(norm_parent)
    if drive_a != drive_b:
        return False
    return os.path.commonpath([norm_path, norm_parent]) == norm_parent


def _write_all(fd: int, payload: bytes) -> None:
    view = memoryview(payload)
    written = 0
    while written < len(view):
        written += os.write(fd, view[written:])


def list_candidate_bases(target_abs: str) -> list[str]:
    """Return valid same-volume control/staging bases outside target_parent.

    Order is deterministic: target grandparent first, then process TEMP fallback.
    """
    policy.reject_unc_or_device_path(target_abs)
    abs_target = os.path.abspath(target_abs)
    target_parent = os.path.dirname(abs_target)
    norm_parent = policy.norm_cmp(target_parent)

    raw_candidates: list[str] = []
    grandparent = os.path.dirname(target_parent)
    if grandparent and grandparent != target_parent:
        raw_candidates.append(grandparent)
    try:
        raw_candidates.append(os.path.abspath(tempfile.gettempdir()))
    except OSError:
        pass

    valid: list[str] = []
    seen: set[str] = set()
    for cand in raw_candidates:
        try:
            norm_cand = policy.norm_cmp(cand)
            if norm_cand in seen:
                continue
            if os.path.dirname(norm_cand) == norm_cand:
                continue
            if is_same_or_inside(norm_cand, norm_parent):
                continue
            if not policy.same_volume(cand, abs_target):
                continue
            if policy.check_ancestors_no_reparse(cand) and os.path.isdir(cand):
                seen.add(norm_cand)
                valid.append(cand)
        except (ValueError, OSError):
            continue
    return valid


def select_stage_base(target_abs: str, candidate_bases: list[str] | None = None) -> str:
    """Select the primary deterministic same-volume control/staging directory."""
    bases = list_candidate_bases(target_abs) if candidate_bases is None else list(candidate_bases)
    if bases:
        return bases[0]
    target_parent = os.path.dirname(os.path.abspath(target_abs))
    raise ValueError(f"Cannot find safe staging directory on same volume outside {target_parent}")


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
        _write_all(fd, payload.encode("utf-8"))
    except BaseException:
        os.close(fd)
        try:
            os.unlink(lock_path)
        except OSError:
            pass
        raise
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


def write_txn(txn_file: str, data: dict[str, object]) -> None:
    """Atomically persist txn.json via sibling temp file, fsync, and os.replace."""
    txn_dir = os.path.dirname(txn_file)
    tmp_path = os.path.join(txn_dir, f".txn_{uuid.uuid4().hex}.tmp")
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd = os.open(tmp_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        try:
            _write_all(fd, payload)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp_path, txn_file)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _scan_base_pending_txns(base: str, target_abs: str, norm_tgt: str, prefix: str) -> None:
    if not policy.check_ancestors_no_reparse(base) or not os.path.isdir(base):
        return
    with os.scandir(base) as entries:
        for entry in sorted(entries, key=lambda e: e.name):
            if not entry.name.startswith("ars_txn_"):
                continue
            exists, is_rep, _ = policy.inspect_path(entry.path)
            if not exists:
                continue
            if is_rep:
                if entry.name.startswith(prefix):
                    raise RuntimeError(f"Reparse point detected on transaction directory: {entry.path}")
                continue
            if not entry.is_dir(follow_symlinks=False):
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
            if not isinstance(data, dict):
                if entry.name.startswith(prefix):
                    raise RuntimeError(
                        f"Corrupt pending transaction record at {txn_file}: expected JSON object. "
                        f"Inspect {entry.path} and recover manually before deploying."
                    )
                continue
            if data.get("target_norm") == norm_tgt and data.get("state") != "committed":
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


def check_pending_transactions(target_abs: str, bases: list[str] | tuple[str, ...]) -> None:
    """Abort if any unfinished txn.json exists across candidate bases for this target."""
    norm_tgt = policy.norm_cmp(target_abs)
    prefix = f"ars_txn_{target_hash(target_abs)}_"
    seen: set[str] = set()
    for base in bases:
        norm_base = policy.norm_cmp(base)
        if norm_base in seen:
            continue
        seen.add(norm_base)
        _scan_base_pending_txns(base, target_abs, norm_tgt, prefix)
