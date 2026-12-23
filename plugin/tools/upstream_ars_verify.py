#!/usr/bin/env python3
"""Offline read-only runtime verifier for pinned academic-research-skills."""

from __future__ import annotations

import argparse, ctypes, hashlib, importlib.util, json, os, subprocess, sys

sys.dont_write_bytecode = True

FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF
ERROR_FILE_NOT_FOUND = 2
ERROR_PATH_NOT_FOUND = 3

EXIT_OK = 0
EXIT_NOT_READY = 2
EXIT_UNSAFE_PATH = 3
EXIT_INTEGRITY_FAILED = 4

if os.name == "nt":
    _K32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _GET_ATTRS = _K32.GetFileAttributesW
    _GET_ATTRS.argtypes, _GET_ATTRS.restype = [ctypes.c_wchar_p], ctypes.c_uint32
else:
    _GET_ATTRS = None


def _load_manifest():
    manifest_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "upstream_ars_manifest.py")
    spec = importlib.util.spec_from_file_location("upstream_ars_manifest", manifest_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load upstream_ars_manifest.py from {manifest_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _inspect_path(path: str) -> tuple[bool, bool]:
    """Return (exists, is_reparse_or_symlink) without following links."""
    if os.name == "nt" and _GET_ATTRS is not None:
        attrs = _GET_ATTRS(path)
        if attrs == INVALID_FILE_ATTRIBUTES:
            err = ctypes.get_last_error()
            if err in (ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND):
                return False, bool(os.path.islink(path))
            raise OSError(err, f"GetFileAttributesW failed for {path} (winerr={err})")
        return True, bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT) or os.path.islink(path)
    is_link = os.path.islink(path)
    return (is_link or os.path.lexists(path)), is_link


def _validate_local_abs_path(raw_path: str) -> str:
    if not raw_path or not raw_path.strip() or "\x00" in raw_path:
        raise ValueError(f"Empty, blank, or NUL path rejected: {raw_path!r}")
    if raw_path.startswith("\\\\") or raw_path.startswith("//"):
        raise ValueError(f"UNC or device path rejected: {raw_path}")
    if os.name == "nt":
        drive, tail = os.path.splitdrive(raw_path)
        if not (len(drive) == 2 and drive[0].isascii() and drive[0].isalpha() and drive[1] == ":"):
            raise ValueError(f"Non-local or missing drive path rejected: {raw_path}")
        if not tail or tail[0] not in ("\\", "/"):
            raise ValueError(f"Drive-relative or relative path rejected: {raw_path}")
    elif not raw_path.startswith("/"):
        raise ValueError(f"Relative path rejected: {raw_path}")
    abs_p = os.path.abspath(raw_path)
    if abs_p.startswith("\\\\") or abs_p.startswith("//"):
        raise ValueError(f"UNC or device path rejected: {raw_path}")
    return os.path.normpath(abs_p)


def _check_ancestors_no_reparse(abs_path: str) -> bool:
    cur = abs_path
    chain: list[str] = []
    while cur:
        chain.append(cur)
        parent = os.path.dirname(cur)
        cur = "" if parent == cur else parent
    exists_leaf = False
    for item in reversed(chain):
        exists, is_rep = _inspect_path(item)
        if is_rep:
            raise ValueError(f"Reparse point or symlink rejected: {item}")
        if item == abs_path:
            exists_leaf = exists
    return exists_leaf


def _norm_cmp(path: str) -> str:
    real_p = os.path.realpath(os.path.abspath(path))
    if os.name == "nt":
        if real_p.startswith("\\\\?\\") and len(real_p) >= 7 and real_p[5:7] == ":\\":
            real_p = real_p[4:]
        return os.path.normcase(real_p)
    return real_p


def _scan_worktree(root: str) -> tuple[set[str], set[str], str | None]:
    """Scan tree skipping only top-level .git dir; return (dirs, files, unsafe_msg)."""
    found_dirs: set[str] = set()
    found_files: set[str] = set()

    def _walk(cur_abs: str, rel_prefix: str) -> str | None:
        try:
            with os.scandir(cur_abs) as entries:
                for entry in sorted(entries, key=lambda e: e.name):
                    if rel_prefix == "" and entry.name == ".git":
                        continue
                    exists, is_rep = _inspect_path(entry.path)
                    if is_rep or not exists:
                        return f"Reparse point or invalid entry rejected: {entry.path}"
                    rel = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
                    if entry.is_dir(follow_symlinks=False):
                        found_dirs.add(rel)
                        if err := _walk(entry.path, rel):
                            return err
                    elif entry.is_file(follow_symlinks=False):
                        found_files.add(rel)
                    else:
                        return f"Unsupported filesystem entry: {rel}"
        except OSError as exc:
            return f"Cannot scan worktree path {cur_abs}: {exc}"
        return None

    unsafe = _walk(root, "")
    return found_dirs, found_files, unsafe


def _run_git(upstream_dir: str, *args: str) -> subprocess.CompletedProcess[bytes]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update({
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
        "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "ars-offline-deny",
    })
    cmd = [
        "git", "--no-optional-locks", "-c", "core.fsmonitor=false",
        "-c", f"core.hooksPath={os.devnull}", "-c", "protocol.allow=never", "-C", upstream_dir, *args,
    ]
    return subprocess.run(cmd, capture_output=True, env=env, check=False)


def _verify_git_state(upstream_dir: str, expected_commit: str, license_raw: bytes) -> list[str]:
    errs: list[str] = []
    try:
        top = _run_git(upstream_dir, "rev-parse", "--show-toplevel")
        if top.returncode != 0:
            errs.append(f"git rev-parse --show-toplevel failed: {top.stderr.decode('utf-8', errors='replace').strip()}")
            return errs
        top_str = top.stdout.decode("utf-8", errors="replace").strip()
        if _norm_cmp(top_str) != _norm_cmp(upstream_dir):
            errs.append(f"Git toplevel mismatch: expected {upstream_dir}, got {top_str}")

        head = _run_git(upstream_dir, "rev-parse", "HEAD")
        if head.returncode != 0:
            errs.append(f"git rev-parse HEAD failed: {head.stderr.decode('utf-8', errors='replace').strip()}")
        elif (head_sha := head.stdout.decode("utf-8", errors="replace").strip()) != expected_commit:
            errs.append(f"Git HEAD mismatch: expected {expected_commit}, got {head_sha}")

        blob = _run_git(upstream_dir, "cat-file", "-p", f"{expected_commit}:LICENSE")
        if blob.returncode != 0:
            errs.append(f"git cat-file LICENSE failed: {blob.stderr.decode('utf-8', errors='replace').strip()}")
        elif blob.stdout != license_raw:
            errs.append("Git LICENSE blob raw bytes do not match working tree LICENSE")
    except OSError as exc:
        errs.append(f"Failed to execute git: {exc}")
    return errs


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _derive_sync_script(default_dir: str, default_rel: str) -> str:
    root = os.path.normpath(default_dir)
    rel_parts = [p for p in default_rel.replace("\\", "/").split("/") if p and p != "."]
    for _ in range(max(len(rel_parts), 2)):
        parent = os.path.dirname(root)
        if parent == root:
            break
        root = parent
    return os.path.join(root, "scripts", "upstream_ars_sync.py")


def _build_remediation(default_dir: str, default_rel: str, env_var: str, target_dir: str | None = None) -> str:
    sync_script = _derive_sync_script(default_dir, default_rel)
    eff_dir = default_dir if target_dir is None else target_dir
    target_opt = "" if target_dir is None else f" --target {_ps_quote(target_dir)}"
    return (
        "Run in PowerShell 5.1: "
        f"& 'C:\\Users\\Administrator\\.local\\bin\\python3.12.exe' -I -B {_ps_quote(sync_script)}{target_opt} --apply --json; "
        "if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; "
        f"$env:{env_var} = {_ps_quote(eff_dir)}"
    )


def _result(
    manifest, status: str, exit_code: int, upstream_dir: str, skill: str | None,
    verified_count: int = 0, readable_files: list[str] | None = None,
    errors: list[str] | None = None, remediation: str = "",
) -> dict[str, object]:
    return {
        "status": status, "exit_code": exit_code, "upstream_dir": upstream_dir,
        "tag": manifest.UPSTREAM_META["tag"], "commit": manifest.UPSTREAM_META["commit"],
        "skill": skill, "verified_count": verified_count,
        "readable_files": readable_files if readable_files is not None else [],
        "errors": errors if errors is not None else [], "remediation": remediation,
    }


def _verify_closure_bytes(manifest, abs_dir: str, errs: list[str]) -> tuple[int, bytes]:
    verified, license_raw = 0, b""
    for rel, exp_bytes, exp_sha in manifest.CLOSURE_FILES:
        fpath = os.path.join(abs_dir, *rel.split("/"))
        try:
            with open(fpath, "rb") as fh:
                raw = fh.read()
        except OSError as exc:
            errs.append(f"Cannot read {rel}: {exc}")
            continue
        if len(raw) != exp_bytes:
            errs.append(f"Byte length mismatch for {rel}: expected {exp_bytes}, got {len(raw)}")
            continue
        digest = hashlib.sha256(raw).hexdigest()
        if digest != exp_sha:
            errs.append(f"SHA-256 mismatch for {rel}: expected {exp_sha}, got {digest}")
            continue
        if rel == "LICENSE":
            license_raw = raw
        verified += 1
    return verified, license_raw


def verify_upstream(
    upstream_dir: str | None = None,
    skill: str | None = None,
    require_git: bool = False,
    no_default_fallback: bool = False,
) -> dict[str, object]:
    """Verify upstream checkout offline without modifying files or Git index."""
    manifest = _load_manifest()
    env_var = manifest.STORAGE_META["env_var"]
    default_dir = manifest.STORAGE_META["default_absolute_dir"]
    default_rel = manifest.STORAGE_META.get("default_relative_dir", ".upstream/academic-research-skills")
    default_rem = _build_remediation(default_dir, default_rel, env_var)
    fail = lambda st, code, udir, errs, rem="", vc=0: _result(manifest, st, code, udir, skill, vc, [], errs, rem)

    if skill is not None and skill not in manifest.BRIDGE_SKILLS:
        allowed = ", ".join(sorted(manifest.BRIDGE_SKILLS))
        return fail("INVALID_SKILL", EXIT_NOT_READY, "", [f"Skill {skill!r} is not in M2 bridge whitelist ({allowed})"], f"Use one of: {allowed}")

    if upstream_dir is not None:
        raw_target = upstream_dir
    elif env_val := os.environ.get(env_var, ""):
        raw_target = env_val
    elif not no_default_fallback:
        raw_target = default_dir
    else:
        return fail("NOT_CONFIGURED", EXIT_NOT_READY, "", [f"No --upstream-dir or {env_var} configured and fallback disabled"], default_rem)

    try:
        abs_dir = _validate_local_abs_path(raw_target)
        exists = _check_ancestors_no_reparse(abs_dir)
    except (ValueError, OSError) as exc:
        return fail("UNSAFE_PATH", EXIT_UNSAFE_PATH, raw_target, [str(exc)], f"Provide a local non-reparse absolute path or set {env_var}.")

    remediation_cmd = _build_remediation(default_dir, default_rel, env_var, abs_dir)
    if not exists:
        return fail("NOT_SYNCED", EXIT_NOT_READY, abs_dir, [f"Upstream directory does not exist: {abs_dir}"], remediation_cmd)
    if not os.path.isdir(abs_dir):
        return fail("INTEGRITY_FAILED", EXIT_INTEGRITY_FAILED, abs_dir, [f"Upstream path is not a directory: {abs_dir}"], remediation_cmd)

    git_path = os.path.join(abs_dir, ".git")
    try:
        git_exists, git_is_rep = _inspect_path(git_path)
    except OSError as exc:
        return fail("UNSAFE_PATH", EXIT_UNSAFE_PATH, abs_dir, [str(exc)], f"Check permissions on {git_path} or re-sync cleanly: {remediation_cmd}")
    if git_is_rep:
        return fail("UNSAFE_PATH", EXIT_UNSAFE_PATH, abs_dir, [f"Reparse point or symlink rejected: {git_path}"], f"Remove symlink/junction at {git_path} and re-sync cleanly: {remediation_cmd}")

    actual_dirs, actual_files, unsafe_msg = _scan_worktree(abs_dir)
    if unsafe_msg is not None:
        return fail("UNSAFE_PATH", EXIT_UNSAFE_PATH, abs_dir, [unsafe_msg], f"Fix permissions or remove symlinks/junctions in {abs_dir}, or re-sync cleanly: {remediation_cmd}")

    expected_set = {rel for rel, _, _ in manifest.CLOSURE_FILES}
    expected_dirs = {"/".join(parts[:idx]) for rel in expected_set for parts in (rel.split("/"),) for idx in range(1, len(parts))}
    errs: list[str] = []
    if missing := sorted(expected_set - actual_files):
        errs.append(f"Missing expected upstream file(s): {', '.join(missing)}")
    if extra := sorted(actual_files - expected_set):
        errs.append(f"Unexpected file(s) in upstream worktree: {', '.join(extra)}")
    if extra_dirs := sorted(actual_dirs - expected_dirs):
        errs.append(f"Unexpected directory(s) in upstream worktree: {', '.join(extra_dirs)}")
    if errs:
        return fail("INTEGRITY_FAILED", EXIT_INTEGRITY_FAILED, abs_dir, errs, remediation_cmd)

    verified, license_raw = _verify_closure_bytes(manifest, abs_dir, errs)
    if require_git or git_exists:
        if not git_exists or not os.path.isdir(git_path):
            errs.append(f"Missing or non-directory .git at {git_path}")
        else:
            errs.extend(_verify_git_state(abs_dir, manifest.UPSTREAM_META["commit"], license_raw))
    if errs:
        return fail("INTEGRITY_FAILED", EXIT_INTEGRITY_FAILED, abs_dir, errs, remediation_cmd, verified)

    if skill is not None:
        cfg = manifest.BRIDGE_SKILLS[skill]
        rels = list(dict.fromkeys([*manifest.COMPLIANCE_FILES, *manifest.SHARED_FILES, *cfg["closure_files"]]))
    else:
        rels = [rel for rel, _, _ in manifest.CLOSURE_FILES]
    readable = [os.path.join(abs_dir, *rel.split("/")) for rel in rels]
    return _result(manifest, "OK", EXIT_OK, abs_dir, skill, verified_count=verified, readable_files=readable)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify pinned academic-research-skills checkout.")
    parser.add_argument("--upstream-dir", default=None)
    parser.add_argument("--skill", default=None)
    parser.add_argument("--require-git", action="store_true")
    parser.add_argument("--no-default-fallback", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    res = verify_upstream(args.upstream_dir, args.skill, args.require_git, args.no_default_fallback)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    if args.json:
        print(json.dumps(res, ensure_ascii=True, indent=2))
    elif res["exit_code"] == EXIT_OK:
        print(f"OK: verified {res['verified_count']} files at {res['upstream_dir']}")
    else:
        print(f"{res['status']}: {'; '.join(res['errors'])}", file=sys.stderr)
    return int(res["exit_code"])  # type: ignore[arg-type]


if __name__ == "__main__":
    raise SystemExit(main())
