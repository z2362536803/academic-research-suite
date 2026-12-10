#!/usr/bin/env python3
"""Safe, idempotent M0 plugin deployer for academic-research-suite."""

from __future__ import annotations

import argparse
import ctypes
import os
import re
import shutil
import subprocess
import sys
import tempfile

DEFAULT_TARGET = (
    r"C:\Users\Administrator\.gemini\config\plugins\academic-research-suite"
)
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF
ERROR_FILE_NOT_FOUND = 2
ERROR_PATH_NOT_FOUND = 3

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
REQUIRED_FILES = frozenset({"plugin.json", "README.md", "skills/research-workflow/SKILL.md"})

if os.name == "nt":
    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _GET_FILE_ATTRS = _KERNEL32.GetFileAttributesW
    _GET_FILE_ATTRS.argtypes = [ctypes.c_wchar_p]
    _GET_FILE_ATTRS.restype = ctypes.c_uint32
else:
    _GET_FILE_ATTRS = None


def _strip_win_extended_prefix(path: str) -> str:
    if path.startswith("\\\\?\\"):
        rest = path[4:]
        if rest[:4].upper() == "UNC\\":
            return "\\\\" + rest[4:]
        if len(rest) >= 3 and rest[1:3] == ":\\":
            return rest
    return path


def norm_cmp(path: str) -> str:
    abs_p = os.path.abspath(path)
    if os.name == "nt":
        abs_p = _strip_win_extended_prefix(abs_p)
    real_p = os.path.realpath(abs_p)
    if os.name == "nt":
        real_p = _strip_win_extended_prefix(real_p)
        return os.path.normcase(real_p)
    return real_p


def inspect_path(path: str) -> tuple[bool, bool]:
    """Return (exists, is_reparse_or_symlink) without following links."""
    if os.name == "nt" and _GET_FILE_ATTRS is not None:
        attrs = _GET_FILE_ATTRS(path)
        if attrs == INVALID_FILE_ATTRIBUTES:
            err = ctypes.get_last_error()
            if err in (ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND):
                return False, bool(os.path.islink(path))
            raise OSError(err, f"GetFileAttributesW failed for {path} (winerr={err})")
        is_rep = bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT) or os.path.islink(path)
        return True, is_rep
    if os.path.islink(path):
        return True, True
    return os.path.lexists(path), False


def check_ancestors_no_reparse(path: str) -> bool:
    """Verify path and all existing ancestors contain no reparse points."""
    abs_p = os.path.abspath(path)
    chain: list[str] = []
    cur = abs_p
    while True:
        chain.append(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    exists_leaf = False
    for item in reversed(chain):
        exists, is_rep = inspect_path(item)
        if is_rep:
            raise ValueError(f"Reparse point or symlink rejected: {item}")
        if item == abs_p:
            exists_leaf = exists
    return exists_leaf


def scan_tree_no_reparse(root_dir: str) -> tuple[set[str], set[str]]:
    """Scan root_dir without following links; return (rel_dirs, rel_files)."""
    rel_dirs: set[str] = set()
    rel_files: set[str] = set()

    def _walk(cur_abs: str, rel_prefix: str) -> None:
        with os.scandir(cur_abs) as entries:
            for entry in entries:
                entry_path = entry.path
                exists, is_rep = inspect_path(entry_path)
                if is_rep:
                    raise ValueError(f"Reparse point or symlink rejected: {entry_path}")
                if not exists:
                    raise ValueError(f"Missing entry during scan: {entry_path}")
                rel = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
                if entry.is_dir(follow_symlinks=False):
                    rel_dirs.add(rel)
                    _walk(entry_path, rel)
                elif entry.is_file(follow_symlinks=False):
                    rel_files.add(rel)
                else:
                    raise ValueError(f"Unsupported filesystem entry: {entry_path}")

    _walk(root_dir, "")
    return rel_dirs, rel_files


def paths_overlap(norm_a: str, norm_b: str) -> bool:
    drive_a, _ = os.path.splitdrive(norm_a)
    drive_b, _ = os.path.splitdrive(norm_b)
    if drive_a != drive_b:
        return False
    common = os.path.commonpath([norm_a, norm_b])
    return common == norm_a or common == norm_b


def is_same_or_inside(norm_path: str, norm_parent: str) -> bool:
    drive_a, _ = os.path.splitdrive(norm_path)
    drive_b, _ = os.path.splitdrive(norm_parent)
    if drive_a != drive_b:
        return False
    return os.path.commonpath([norm_path, norm_parent]) == norm_parent


def validate_source_payload(source_abs: str) -> tuple[set[str], set[str]]:
    if not check_ancestors_no_reparse(source_abs):
        raise ValueError(f"Source directory does not exist: {source_abs}")
    if not os.path.isdir(source_abs):
        raise ValueError(f"Source path is not a directory: {source_abs}")

    rel_dirs, rel_files = scan_tree_no_reparse(source_abs)
    expected_dirs: set[str] = set()

    for rel_file in sorted(rel_files):
        parts = rel_file.split("/")
        if any(p.startswith(".") or p == "__pycache__" for p in parts):
            raise ValueError(f"Hidden or cache entry not allowed: {rel_file}")
        if rel_file in ("plugin.json", "README.md"):
            continue
        if len(parts) == 3 and parts[0] == "skills" and parts[2] == "SKILL.md":
            slug = parts[1]
            if not SLUG_RE.fullmatch(slug):
                raise ValueError(f"Invalid skill slug directory: {rel_file}")
            expected_dirs.add("skills")
            expected_dirs.add(f"skills/{slug}")
            continue
        raise ValueError(f"Unwhitelisted file in plugin payload: {rel_file}")

    missing_req = REQUIRED_FILES - rel_files
    if missing_req:
        raise ValueError(f"Missing required plugin file(s): {', '.join(sorted(missing_req))}")

    extra_dirs = rel_dirs - expected_dirs
    if extra_dirs:
        raise ValueError(f"Extra or empty directory not allowed: {', '.join(sorted(extra_dirs))}")
    return rel_dirs, rel_files


def validate_target_safety(target_abs: str, source_abs: str, repo_root_abs: str) -> bool:
    target_exists = check_ancestors_no_reparse(target_abs)
    check_ancestors_no_reparse(repo_root_abs)

    norm_target = norm_cmp(target_abs)
    norm_source = norm_cmp(source_abs)
    norm_repo = norm_cmp(repo_root_abs)

    if os.path.dirname(norm_target) == norm_target:
        raise ValueError(f"Refusing drive/filesystem root as target: {target_abs}")
    if paths_overlap(norm_target, norm_source):
        raise ValueError(f"Target must not overlap with source: {target_abs} vs {source_abs}")
    if paths_overlap(norm_target, norm_repo):
        raise ValueError(f"Target must not overlap with repo root: {target_abs} vs {repo_root_abs}")
    return target_exists


def select_stage_base(target_abs: str) -> str:
    target_parent = os.path.dirname(target_abs)
    norm_parent = norm_cmp(target_parent)
    target_drive, _ = os.path.splitdrive(norm_cmp(target_abs))

    candidates = [os.path.abspath(tempfile.gettempdir())]
    grandparent = os.path.dirname(target_parent)
    if grandparent != target_parent:
        candidates.append(grandparent)

    for cand in candidates:
        norm_cand = norm_cmp(cand)
        cand_drive, _ = os.path.splitdrive(norm_cand)
        if cand_drive != target_drive:
            continue
        if is_same_or_inside(norm_cand, norm_parent):
            continue
        try:
            exists = check_ancestors_no_reparse(cand)
        except (ValueError, OSError):
            continue
        if exists and os.path.isdir(cand):
            return cand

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
    extra_dirs = sorted((dirs_b - dirs_a) | (dirs_a - dirs_b))
    modified: list[str] = []
    for rel in sorted(files_a & files_b):
        p_a = os.path.join(dir_a, *rel.split("/"))
        p_b = os.path.join(dir_b, *rel.split("/"))
        if read_bytes(p_a) != read_bytes(p_b):
            modified.append(rel)
    return missing, extra, modified, extra_dirs


def deploy_new_target(
    source_abs: str, source_dirs: set[str], source_files: set[str], target_abs: str
) -> int:
    stage_base = select_stage_base(target_abs)
    stage_dir = tempfile.mkdtemp(prefix="deploy_stage_", dir=stage_base)
    try:
        for rel in sorted(source_files):
            src_file = os.path.join(source_abs, *rel.split("/"))
            dst_file = os.path.join(stage_dir, *rel.split("/"))
            os.makedirs(os.path.dirname(dst_file), exist_ok=True)
            data = read_bytes(src_file)
            with open(dst_file, "wb") as fh:
                fh.write(data)

        stage_dirs, stage_files = scan_tree_no_reparse(stage_dir)
        missing, extra, modified, extra_dirs = verify_tree_match(
            source_abs, source_dirs, source_files, stage_dir, stage_dirs, stage_files
        )
        if missing or extra or modified or extra_dirs:
            raise RuntimeError(
                "Staging verification mismatch: "
                f"missing={missing} extra={extra} "
                f"modified={modified} dirs={extra_dirs}"
            )

        target_parent = os.path.dirname(target_abs)
        os.makedirs(target_parent, exist_ok=True)
        os.rename(stage_dir, target_abs)
        print(f"Deployed {len(source_files)} file(s) to {target_abs}")
        return 0
    finally:
        if os.path.lexists(stage_dir):
            shutil.rmtree(stage_dir, ignore_errors=False)


def main(argv: list[str] | None = None) -> int:
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    default_source = os.path.join(repo_root, "plugin")

    parser = argparse.ArgumentParser(description="Safe M0 plugin deployer (dry-run by default).")
    parser.add_argument("--source", default=default_source)
    parser.add_argument("--target", default=DEFAULT_TARGET)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    source_abs = os.path.abspath(args.source)
    target_abs = os.path.abspath(args.target)

    try:
        source_dirs, source_files = validate_source_payload(source_abs)
        gates_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_gates.py")
        proc = subprocess.run(
            [sys.executable, "-I", "-B", gates_script, "--plugin-dir", source_abs],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        if proc.returncode != 0:
            detail = proc.stderr.strip() or proc.stdout.strip()
            raise ValueError(f"Source payload failed check_gates:\n{detail}")
        target_exists = validate_target_safety(target_abs, source_abs, repo_root)

        if not target_exists:
            if not args.apply:
                print(f"[dry-run] Planned deployment to {target_abs}:")
                for rel in sorted(source_files):
                    print(f"  + {rel}")
                return 0
            return deploy_new_target(source_abs, source_dirs, source_files, target_abs)

        if not os.path.isdir(target_abs):
            print(f"ERROR: Target exists and is not a directory: {target_abs}", file=sys.stderr)
            return 1

        target_dirs, target_files = scan_tree_no_reparse(target_abs)
        missing, extra, modified, extra_dirs = verify_tree_match(
            source_abs, source_dirs, source_files, target_abs, target_dirs, target_files
        )
        if not (missing or extra or modified or extra_dirs):
            print(f"No changes (idempotent): {target_abs}")
            return 0

        print(f"ERROR: Target differs from source ({target_abs}):", file=sys.stderr)
        for label, items in (
            ("missing", missing), ("extra", extra), ("modified", modified), ("dir mismatch", extra_dirs)
        ):
            if items:
                print(f"  {label}: {', '.join(items)}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
