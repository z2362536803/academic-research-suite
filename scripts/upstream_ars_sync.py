#!/usr/bin/env python3
"""Atomic sparse-checkout synchronizer and verifier for locked upstream ARS."""

from __future__ import annotations

import argparse, hashlib, importlib.util, json, os, re, secrets, sys, tempfile

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_REPO_ROOT = os.path.dirname(_SCRIPT_DIR)
_DEFAULT_LOCK_PATH = os.path.join(_SCRIPT_DIR, "upstream_ars_lock.json")


def _load_sibling(filename: str):
    path = os.path.join(_SCRIPT_DIR, filename)
    spec = importlib.util.spec_from_file_location(filename[:-3], path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {filename} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


policy = _load_sibling("payload_policy.py")
guard = _load_sibling("path_guard.py")
git_ops = _load_sibling("upstream_ars_git.py")
_rmtree_force = git_ops.rmtree_force


def _validate_lock_shape(data: object, *, verify_pin: bool) -> dict[str, object]:
    if not isinstance(data, dict):
        raise ValueError("Lock data must be a JSON object")
    if verify_pin:
        chk = _load_sibling("check_upstream_ars.py")
        errs: list[str] = []
        if not chk._validate_lock_data(data, "upstream_ars_lock.json", errs):
            raise ValueError("; ".join(errs))
        return data
    up, st, files = data.get("upstream"), data.get("storage"), data.get("files")
    if not isinstance(up, dict) or not all(isinstance(up.get(k), str) and str(up[k]).strip() for k in ("repo_url", "tag", "commit")):
        raise ValueError("Lock data missing valid upstream metadata (repo_url/tag/commit)")
    if not isinstance(st, dict) or not all(isinstance(st.get(k), str) and str(st[k]).strip() for k in ("env_var", "default_relative_dir")):
        raise ValueError("Lock data missing valid storage metadata")
    if not isinstance(files, list) or not files or not all(isinstance(f, dict) and isinstance(f.get("path"), str) and isinstance(f.get("bytes"), int) and isinstance(f.get("sha256"), str) for f in files):
        raise ValueError("Lock data missing valid files list")
    return data


def load_lock_data(lock_path: str = _DEFAULT_LOCK_PATH, *, verify_pin: bool = True) -> dict[str, object]:
    """Load, strictly parse, and pin-verify upstream_ars_lock.json."""
    data = policy.parse_strict_json_object(
        policy.read_text_lf_no_bom(lock_path, "upstream_ars_lock.json"), "upstream_ars_lock.json"
    )
    return _validate_lock_shape(data, verify_pin=verify_pin)


def resolve_and_validate_target(
    target_arg: str | None, lock_data: dict[str, object],
    repo_root: str = _DEFAULT_REPO_ROOT, env: dict[str, str] | None = None,
) -> str:
    """Resolve target path and enforce local, reparse, repo, and zone boundaries."""
    storage = lock_data["storage"]
    eff_env = os.environ if env is None else env
    env_val = eff_env.get(str(storage["env_var"]), "")
    raw, explicit = (
        (target_arg, True) if target_arg is not None
        else (env_val, True) if env_val != ""
        else (os.path.join(repo_root, *str(storage["default_relative_dir"]).split("/")), False)
    )
    if explicit:
        abs_target = guard.validate_local_abs_path(raw, "target")
    else:
        policy.reject_unc_or_device_path(raw)
        abs_target = guard.validate_local_abs_path(os.path.abspath(raw), "target")
    policy.check_ancestors_no_reparse(abs_target)
    for zone in guard.collect_protected_zones(eff_env):
        if guard.paths_overlap(abs_target, zone):
            raise ValueError(f"Target overlaps forbidden read-only directory {zone}: {abs_target}")
    norm_t, norm_repo = policy.norm_cmp(abs_target), policy.norm_cmp(repo_root)
    norm_up = policy.norm_cmp(os.path.join(repo_root, ".upstream"))
    in_up = norm_t != norm_up and guard.paths_overlap(abs_target, os.path.join(repo_root, ".upstream")) and os.path.commonpath([norm_t, norm_up]) == norm_up
    if guard.paths_overlap(abs_target, repo_root) and not in_up:
        raise ValueError(f"Target overlaps repo root or tracked path (only .upstream/<subdir> allowed): {abs_target}")
    return abs_target


def verify_checkout(target_abs: str, lock_data: dict[str, object], require_git: bool = True) -> list[str]:
    """Offline full-closure raw byte/SHA-256 and Git verification (zero disk writes)."""
    errors: list[str] = []
    try:
        exists = policy.check_ancestors_no_reparse(target_abs)
    except (ValueError, OSError) as exc:
        return [str(exc)]
    if not exists or not os.path.isdir(target_abs):
        return [f"Target directory does not exist: {target_abs}"]
    git_dir = os.path.join(target_abs, ".git")
    git_exists, git_rep, _ = policy.inspect_path(git_dir)
    if git_rep:
        errors.append(f"Reparse point or symlink rejected: {git_dir}")
    elif require_git and (not git_exists or not os.path.isdir(git_dir)):
        errors.append(f"Missing or invalid .git directory: {git_dir}")
    rel_dirs, rel_files = policy.scan_tree_safe(target_abs, skip_names=frozenset({".git"}), errors=errors)
    for d in sorted(rel_dirs):
        if os.path.lexists(os.path.join(target_abs, *d.split("/"), ".git")):
            errors.append(f"Unexpected nested .git entry rejected: {d}/.git")
    expected_map = {str(item["path"]): (int(item["bytes"]), str(item["sha256"])) for item in lock_data["files"]}
    expected_dirs = {"/".join(p.split("/")[:i]) for p in expected_map for i in range(1, len(p.split("/")))}
    for label, diff in (
        ("Missing locked file(s)", sorted(set(expected_map) - rel_files)),
        ("Unexpected unverified file(s)", sorted(rel_files - set(expected_map))),
        ("Unexpected directory(ies)", sorted(rel_dirs - expected_dirs)),
    ):
        if diff:
            errors.append(f"{label}: {', '.join(diff[:5])} (count={len(diff)})")
    license_raw: bytes | None = None
    for rel in sorted(set(expected_map) & rel_files):
        with open(os.path.join(target_abs, *rel.split("/")), "rb") as fh:
            raw = fh.read()
        if rel == "LICENSE":
            license_raw = raw
        exp_bytes, exp_sha = expected_map[rel]
        got_sha = hashlib.sha256(raw).hexdigest()
        if len(raw) != exp_bytes or got_sha != exp_sha:
            errors.append(f"Byte/SHA mismatch for {rel}: len={len(raw)}/{exp_bytes}, sha={got_sha}/{exp_sha}")
    if require_git and git_exists and not git_rep and os.path.isdir(git_dir):
        commit = str(lock_data["upstream"]["commit"])
        env = git_ops.build_isolated_git_env(offline=True)
        if (top := git_ops.git_capture(target_abs, env, "git rev-parse --show-toplevel", errors, "rev-parse", "--show-toplevel")) is not None:
            if policy.norm_cmp(top.decode("utf-8", errors="replace").strip()) != policy.norm_cmp(target_abs):
                errors.append(f"Git toplevel mismatch for {target_abs}")
        if (head := git_ops.git_capture(target_abs, env, "git rev-parse HEAD", errors, "rev-parse", "HEAD")) is not None:
            if head.decode("utf-8", errors="replace").strip() != commit:
                errors.append(f"Git HEAD mismatch: expected {commit}")
        if (lic_blob := git_ops.git_capture(target_abs, env, "git cat-file LICENSE", errors, "cat-file", "-p", f"{commit}:LICENSE")) is not None:
            if license_raw is not None and lic_blob != license_raw:
                errors.append("LICENSE raw bytes differ from git blob (possible CRLF drift)")
    return errors


def _same_origin_url(actual: str, expected: str) -> bool:
    a, e = actual.strip(), expected.strip()
    if a == e:
        return True
    if "://" not in a and "://" not in e and "@" not in a and "@" not in e:
        try:
            return policy.norm_cmp(a) == policy.norm_cmp(e)
        except (ValueError, OSError):
            return False
    return False


def verify_managed_checkout(target_abs: str, repo_url: str) -> list[str]:
    """Verify non-empty dir is a clean, tag-only managed same-origin checkout."""
    # WONTFIX residual: reflog-only commits or index-only diffs reverted in worktree (reading index/reflog reintroduces P2-1).
    git_dir = os.path.join(target_abs, ".git")
    git_exists, git_rep, _ = policy.inspect_path(git_dir)
    if git_rep or not git_exists or not os.path.isdir(git_dir):
        return [f"Refusing takeover of unmanaged non-empty directory (missing valid .git): {target_abs}"]
    errors: list[str] = []
    if os.path.lexists(os.path.join(git_dir, "worktrees")):
        errors.append(f"Refusing takeover: linked git worktrees present in {target_abs}")
    env = git_ops.build_isolated_git_env(offline=True)
    if (top := git_ops.git_capture(target_abs, env, "git rev-parse --show-toplevel", errors, "rev-parse", "--show-toplevel")) is not None:
        if policy.norm_cmp(top.decode("utf-8", errors="replace").strip()) != policy.norm_cmp(target_abs):
            errors.append(f"Refusing takeover: .git toplevel is not {target_abs}")
    if (org := git_ops.git_capture(target_abs, env, "git remote get-url origin", errors, "remote", "get-url", "origin")) is not None:
        if not _same_origin_url(org_s := org.decode("utf-8", errors="replace").strip(), repo_url):
            errors.append(f"Refusing takeover: origin URL mismatch ({guard.scrub_secrets(org_s)} != {guard.scrub_secrets(repo_url)})")
    head_b = git_ops.git_capture(target_abs, env, "git rev-parse HEAD", errors, "rev-parse", "--verify", "HEAD^{commit}")
    head_s = None if head_b is None else head_b.decode("utf-8", errors="replace").strip()
    if (refs := git_ops.git_capture(
        target_abs, env, "git for-each-ref", errors, "for-each-ref", "--format=%(refname) %(objectname) %(*objectname)"
    )) is not None:
        rows = [ln.split() for ln in refs.decode("utf-8", errors="replace").splitlines() if ln.strip()]
        bad_refs = [r[0] for r in rows if not (r[0].startswith("refs/tags/") and len(r[0]) > len("refs/tags/"))]
        if bad_refs:
            errors.append(f"Refusing takeover: non-tag git ref(s) present ({', '.join(bad_refs[:5])}) in {target_abs}")
        tag_commits = {r[-1] for r in rows if len(r) >= 2 and r[0].startswith("refs/tags/") and len(r[0]) > len("refs/tags/")}
        if head_s is not None and head_s not in tag_commits:
            errors.append(f"Refusing takeover: detached HEAD ({head_s[:12]}) is not a fetched tag commit in {target_abs}")
    rel_dirs, rel_files = policy.scan_tree_safe(target_abs, skip_names=frozenset({".git"}), errors=errors)
    nested_git = [f"{d}/.git" for d in sorted(rel_dirs) if os.path.lexists(os.path.join(target_abs, *d.split("/"), ".git"))]
    dirty = nested_git + git_ops.worktree_blob_mismatches(target_abs, env, rel_files, errors)
    if dirty:
        errors.append(f"Refusing takeover: working tree differs from HEAD ({', '.join(dirty[:5])}; count={len(dirty)}) in {target_abs}")
    return errors


def _reverify_target_before_swap(target_abs: str, repo_url: str, expect_exists: bool) -> None:
    exists_now = policy.check_ancestors_no_reparse(target_abs)
    if os.path.lexists(target_abs) != expect_exists or exists_now != expect_exists:
        raise RuntimeError(f"Target existence changed before swap (expected exists={expect_exists}): {target_abs}")
    if expect_exists:
        t_exists, t_rep, _ = policy.inspect_path(target_abs)
        if t_rep or not t_exists or not os.path.isdir(target_abs):
            raise RuntimeError(f"Target is no longer a valid non-reparse directory before swap: {target_abs}")
        if os.listdir(target_abs):
            if m_errs := verify_managed_checkout(target_abs, repo_url):
                raise RuntimeError("Target failed managed-checkout re-verification before swap: " + "; ".join(m_errs))


def _allocate_backup_path(target_abs: str) -> str:
    for _ in range(16):
        candidate = f"{target_abs}.ars_backup_{secrets.token_hex(4)}"
        if not os.path.lexists(candidate):
            return candidate
    raise RuntimeError(f"Unable to allocate unique backup path beside {target_abs}")


def _warn_stderr(msg: str) -> None:
    try: print(msg, file=sys.stderr)
    except UnicodeEncodeError: print(msg.encode("ascii", errors="replace").decode("ascii"), file=sys.stderr)


def _apply_atomic_sync(
    target_abs: str, repo_url: str, lock_data: dict[str, object], expect_exists: bool,
) -> None:
    parent_dir = os.path.dirname(target_abs)
    policy.check_ancestors_no_reparse(target_abs)
    os.makedirs(parent_dir, exist_ok=True)
    if not policy.same_volume(parent_dir, target_abs):
        raise RuntimeError(f"Parent and target are not on the same volume: {parent_dir} vs {target_abs}")
    tag, commit = str(lock_data["upstream"]["tag"]), str(lock_data["upstream"]["commit"])
    sparse_paths = [f"/{item['path']}" for item in lock_data["files"]]
    env = git_ops.build_isolated_git_env()
    stage_root = tempfile.mkdtemp(prefix=".ars_stage_", dir=parent_dir)
    try:
        policy.check_ancestors_no_reparse(stage_root)
        if not policy.same_volume(stage_root, target_abs):
            raise RuntimeError("Staging root is not on target volume")
        stage_checkout = os.path.join(stage_root, "checkout")
        os.makedirs(stage_checkout)
        git_ops.stage_sparse_checkout(stage_checkout, repo_url, tag, commit, sparse_paths, env)
        if errs := verify_checkout(stage_checkout, lock_data, require_git=True):
            raise RuntimeError("Staged checkout failed verification: " + "; ".join(errs))
        _reverify_target_before_swap(target_abs, repo_url, expect_exists)
        if not expect_exists:
            os.rename(stage_checkout, target_abs)
            return
        backup_dir = _allocate_backup_path(target_abs)
        os.rename(target_abs, backup_dir)
        try:
            os.rename(stage_checkout, target_abs)
        except OSError as swap_exc:
            try:
                os.rename(backup_dir, target_abs)
            except OSError as rb_exc:
                raise RuntimeError(
                    f"Swap failed ({swap_exc}) AND rollback failed ({rb_exc}); "
                    f"original backup preserved for manual recovery at: {backup_dir}"
                ) from swap_exc
            raise RuntimeError(f"Swap failed ({swap_exc}); original target rolled back cleanly") from swap_exc
        try:
            _rmtree_force(backup_dir)
        except OSError as cleanup_exc:
            _warn_stderr(f"WARNING: Sync succeeded, but failed to remove backup directory {backup_dir}: {cleanup_exc}")
    finally:
        try:
            _rmtree_force(stage_root)
        except OSError as stage_exc:
            _warn_stderr(f"WARNING: Failed to remove staging directory {stage_root}: {stage_exc}")


def run_sync(
    target: str | None = None, repo_url: str | None = None, apply: bool = False, verify_only: bool = False,
    lock_data: dict[str, object] | None = None, repo_root: str = _DEFAULT_REPO_ROOT, env: dict[str, str] | None = None,
) -> dict[str, object]:
    """Execute dry-run, --verify-only, or --apply and return structured result."""
    mode = "apply" if apply else ("verify-only" if verify_only else "dry-run")
    res: dict[str, object] = {
        "status": "ERROR", "exit_code": 1, "mode": mode, "target": guard.scrub_secrets(target or ""),
        "repo_url": guard.scrub_secrets(repo_url or ""), "tag": "", "commit": "", "file_count": 0, "total_bytes": 0, "errors": [],
    }
    def _done() -> dict[str, object]:
        s_env = os.environ if env is None else {**os.environ, **env}
        for k in ("repo_url", "tag", "commit"):
            res[k] = guard.scrub_secrets(str(res[k]), s_env)
        res["errors"] = [guard.scrub_secrets(str(e), s_env) for e in res["errors"]]
        if int(res["exit_code"]) != 0: res["target"] = guard.scrub_secrets(str(res["target"]), s_env)
        return res

    if apply and verify_only:
        res["errors"], res["exit_code"] = ["--apply and --verify-only cannot be used together"], 2
        return _done()
    try:
        data = _validate_lock_shape(load_lock_data() if lock_data is None else lock_data, verify_pin=False)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        res["errors"] = [f"Invalid upstream lockfile: {exc}"]
        return _done()
    eff_url = str(data["upstream"]["repo_url"]) if repo_url is None else repo_url
    res.update({
        "repo_url": eff_url, "tag": data["upstream"]["tag"], "commit": data["upstream"]["commit"],
        "file_count": len(data["files"]), "total_bytes": sum(int(x["bytes"]) for x in data["files"]),
    })
    try:
        res["target"] = target_abs = resolve_and_validate_target(target, data, repo_root=repo_root, env=env)
    except (ValueError, OSError) as exc:
        res["status"], res["exit_code"], res["errors"] = "UNSAFE_PATH", 3, [str(exc)]
        return _done()
    try:
        if verify_only:
            errs = verify_checkout(target_abs, data, require_git=True)
            res["errors"], (res["status"], res["exit_code"]) = errs, (("VERIFIED", 0) if not errs else ("VERIFY_FAILED", 4))
            return _done()
        exists = os.path.lexists(target_abs)
        if exists and not os.path.isdir(target_abs):
            res["errors"] = [f"Target exists and is not a directory: {target_abs}"]
            return _done()
        if exists and not verify_checkout(target_abs, data, require_git=True):
            res["status"], res["exit_code"] = "UP_TO_DATE", 0
            return _done()
        if exists and os.listdir(target_abs) and (m_errs := verify_managed_checkout(target_abs, eff_url)):
            res["status"], res["exit_code"], res["errors"] = "REFUSED_UNMANAGED", 1, m_errs
            return _done()
        if not apply:
            res["status"], res["exit_code"] = ("PLANNED_UPGRADE" if exists else "PLANNED_SYNC"), 0
            return _done()
    except OSError as exc:
        res["status"], res["exit_code"], res["errors"] = ("VERIFY_FAILED", 4, [str(exc)]) if verify_only else ("ERROR", 1, [str(exc)])
        return _done()
    try:
        _apply_atomic_sync(target_abs, eff_url, data, expect_exists=exists)
    except Exception as exc:
        res["status"], res["exit_code"], res["errors"] = "SYNC_FAILED", 1, [str(exc)]
        return _done()
    res["status"], res["exit_code"] = "APPLIED", 0
    return _done()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync and verify locked upstream academic-research-skills.")
    for opt in ("--target", "--repo-url"):
        parser.add_argument(opt, default=None)
    for flag in ("--apply", "--verify-only", "--json"):
        parser.add_argument(flag, action="store_true")
    args = parser.parse_args(argv)
    res = run_sync(target=args.target, repo_url=args.repo_url, apply=args.apply, verify_only=args.verify_only)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    if args.json:
        print(json.dumps(res, ensure_ascii=True, indent=2))
    elif res["exit_code"] == 0:
        print(f"[{res['status']}] {res['target']} ({res['tag']} @ {str(res['commit'])[:12]})")
    else:
        print(*(f"ERROR: {err}" for err in res["errors"]), sep="\n", file=sys.stderr)
    return int(res["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
