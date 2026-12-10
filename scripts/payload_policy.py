#!/usr/bin/env python3
"""Authoritative path safety, volume identity, and plugin payload policy."""

from __future__ import annotations

import ctypes
import json
import os
import re

UTF8_BOM = b"\xef\xbb\xbf"
FILE_ATTRIBUTE_HIDDEN = 0x0002
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF
ERROR_FILE_NOT_FOUND = 2
ERROR_PATH_NOT_FOUND = 3

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TOOL_MOD_RE = re.compile(r"^[a-z][a-z0-9_]*\.py$")
REF_DOC_RE = re.compile(r"^[a-z0-9]+(?:[-_][a-z0-9]+)*\.md$")
JUNK_PY_NAMES = frozenset({"utils.py", "helpers.py", "common.py", "misc.py"})
WIN_RESERVED_STEMS = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})
REQUIRED_PLUGIN_FILES = frozenset({
    "plugin.json",
    "README.md",
    "skills/research-workflow/SKILL.md",
})

if os.name == "nt":
    _K32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _GET_ATTRS = _K32.GetFileAttributesW
    _GET_ATTRS.argtypes, _GET_ATTRS.restype = [ctypes.c_wchar_p], ctypes.c_uint32
    _GET_VOL_PATH = _K32.GetVolumePathNameW
    _GET_VOL_PATH.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    _GET_VOL_PATH.restype = ctypes.c_int
    _GET_VOL_NAME = _K32.GetVolumeNameForVolumeMountPointW
    _GET_VOL_NAME.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    _GET_VOL_NAME.restype = ctypes.c_int
else:
    _GET_ATTRS = _GET_VOL_PATH = _GET_VOL_NAME = None


def reject_unc_or_device_path(path: str) -> None:
    """Reject empty, NUL-containing, UNC, or Windows device/extended paths."""
    if not path or not path.strip() or "\x00" in path:
        raise ValueError(f"Invalid empty or NUL path rejected: {path!r}")
    for candidate in (path, os.path.abspath(path)):
        if candidate.startswith("\\\\") or candidate.startswith("//"):
            raise ValueError(f"UNC or device path rejected: {path}")
        drive, _ = os.path.splitdrive(candidate)
        if drive.startswith("\\\\") or drive.startswith("//"):
            raise ValueError(f"UNC or device drive rejected: {path}")


def _strip_win_extended_prefix(path: str) -> str:
    if path.startswith("\\\\?\\"):
        rest = path[4:]
        if rest[:4].upper() == "UNC\\":
            return "\\\\" + rest[4:]
        if len(rest) >= 3 and rest[1:3] == ":\\":
            return rest
    return path


def norm_cmp(path: str) -> str:
    """Normalize a local filesystem path for case-consistent comparison."""
    reject_unc_or_device_path(path)
    real_p = os.path.realpath(os.path.abspath(path))
    if os.name == "nt":
        return os.path.normcase(_strip_win_extended_prefix(real_p))
    return real_p


def inspect_path(path: str) -> tuple[bool, bool, bool]:
    """Return (exists, is_reparse_or_symlink, is_hidden) without following links."""
    if os.name == "nt" and _GET_ATTRS is not None:
        attrs = _GET_ATTRS(path)
        if attrs == INVALID_FILE_ATTRIBUTES:
            err = ctypes.get_last_error()
            if err in (ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND):
                return False, bool(os.path.islink(path)), False
            raise OSError(err, f"GetFileAttributesW failed for {path} (winerr={err})")
        is_rep = bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT) or os.path.islink(path)
        return True, is_rep, bool(attrs & FILE_ATTRIBUTE_HIDDEN)
    is_link = os.path.islink(path)
    return (is_link or os.path.lexists(path)), is_link, False


def check_ancestors_no_reparse(path: str) -> bool:
    """Verify path is local and all existing ancestors lack reparse points."""
    reject_unc_or_device_path(path)
    cur = abs_p = os.path.abspath(path)
    chain: list[str] = []
    while cur:
        chain.append(cur)
        parent = os.path.dirname(cur)
        cur = "" if parent == cur else parent
    exists_leaf = False
    for item in reversed(chain):
        exists, is_rep, _ = inspect_path(item)
        if is_rep:
            raise ValueError(f"Reparse point or symlink rejected: {item}")
        if item == abs_p:
            exists_leaf = exists
    return exists_leaf


def _existing_ancestor(path: str) -> str:
    check_ancestors_no_reparse(path)
    cur = os.path.abspath(path)
    while cur:
        exists, is_rep, _ = inspect_path(cur)
        if is_rep:
            raise ValueError(f"Reparse point or symlink rejected: {cur}")
        if exists:
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    raise ValueError(f"No existing ancestor found for path: {path}")


def _win_volume_id(existing_path: str) -> str:
    vol_buf = ctypes.create_unicode_buffer(max(len(existing_path) + 260, 1024))
    if not _GET_VOL_PATH(existing_path, vol_buf, len(vol_buf)):
        err = ctypes.get_last_error()
        raise OSError(err, f"GetVolumePathNameW failed for {existing_path} (winerr={err})")
    vol_path = vol_buf.value
    if _GET_VOL_NAME is not None:
        guid_buf = ctypes.create_unicode_buffer(128)
        if _GET_VOL_NAME(vol_path, guid_buf, len(guid_buf)):
            return guid_buf.value.casefold()
    return os.path.normcase(vol_path)


def same_volume(path_a: str, path_b: str) -> bool:
    """Verify two local paths reside on the same actual filesystem volume."""
    anc_a = _existing_ancestor(path_a)
    anc_b = _existing_ancestor(path_b)
    if os.name == "nt" and _GET_VOL_PATH is not None:
        return _win_volume_id(anc_a) == _win_volume_id(anc_b)
    return os.lstat(anc_a).st_dev == os.lstat(anc_b).st_dev


def scan_tree_safe(
    root: str,
    skip_names: frozenset[str] = frozenset(),
    reject_hidden: bool = False,
    errors: list[str] | None = None,
) -> tuple[set[str], set[str]]:
    """Scan root without following links; optionally reject hidden/dot entries."""
    rel_dirs: set[str] = set()
    rel_files: set[str] = set()

    def _fail(msg: str) -> None:
        if errors is None:
            raise ValueError(msg)
        errors.append(msg)

    def _walk(cur_abs: str, rel_prefix: str) -> None:
        with os.scandir(cur_abs) as entries:
            for entry in sorted(entries, key=lambda e: e.name):
                if entry.name in skip_names:
                    continue
                exists, is_rep, is_hid = inspect_path(entry.path)
                rel = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
                if is_rep or not exists:
                    _fail(f"Reparse point or invalid entry rejected: {entry.path}")
                    continue
                if reject_hidden and (is_hid or entry.name.startswith(".")):
                    _fail(f"Hidden or dot-prefixed entry not allowed: {rel}")
                    continue
                if entry.is_dir(follow_symlinks=False):
                    rel_dirs.add(rel)
                    _walk(entry.path, rel)
                elif entry.is_file(follow_symlinks=False):
                    rel_files.add(rel)
                else:
                    _fail(f"Unsupported filesystem entry: {rel}")

    _walk(root, "")
    return rel_dirs, rel_files


def read_text_lf_no_bom(path: str, label: str) -> str:
    """Read UTF-8 text file rejecting BOM, NUL bytes, invalid UTF-8, and CR/CRLF."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        raise ValueError(f"Cannot read {label}: {exc}") from exc
    if raw.startswith(UTF8_BOM):
        raise ValueError(f"UTF-8 BOM not allowed: {label}")
    if b"\x00" in raw:
        raise ValueError(f"NUL byte not allowed: {label}")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Invalid UTF-8 encoding: {label}") from exc
    if "\r" in text:
        raise ValueError(f"CR/CRLF line ending not allowed (LF required): {label}")
    return text


def parse_strict_json_object(text: str, label: str) -> dict[str, object]:
    """Parse JSON object rejecting duplicate keys and non-standard constants."""
    def _no_dup(pairs: list[tuple[str, object]]) -> dict[str, object]:
        obj: dict[str, object] = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError(f"Duplicate JSON key: {k}")
            obj[k] = v
        return obj

    def _no_const(val: str) -> object:
        raise ValueError(f"Non-standard JSON constant not allowed: {val}")

    try:
        data = json.loads(text, object_pairs_hook=_no_dup, parse_constant=_no_const)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Invalid {label}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{label} top-level must be a JSON object")
    return data


def validate_plugin_layout(
    plugin_dir: str, errors: list[str] | None = None
) -> tuple[set[str], set[str]]:
    """Enforce the authoritative M1 plugin payload whitelist and tree safety."""
    local_errors: list[str] = []
    try:
        exists = check_ancestors_no_reparse(plugin_dir)
    except (ValueError, OSError) as exc:
        local_errors.append(str(exc))
        exists = False
    if not exists or not os.path.isdir(plugin_dir):
        local_errors.append(f"Invalid plugin directory: {plugin_dir}")
        if errors is not None:
            errors.extend(local_errors)
            return set(), set()
        raise ValueError("; ".join(local_errors))

    rel_dirs, rel_files = scan_tree_safe(plugin_dir, reject_hidden=True, errors=local_errors)
    seen_lower: dict[str, str] = {}
    for rel in sorted(rel_dirs | rel_files):
        low = rel.casefold()
        if low in seen_lower:
            local_errors.append(f"Case-insensitive path collision: {seen_lower[low]} vs {rel}")
        else:
            seen_lower[low] = rel

    expected_dirs: set[str] = set()
    skill_slugs: set[str] = set()
    ref_slugs: set[str] = set()
    for rel in sorted(rel_files):
        parts = rel.split("/")
        if any(p.startswith(".") or p == "__pycache__" for p in parts):
            local_errors.append(f"Hidden or cache entry not allowed in plugin: {rel}")
        elif rel in ("plugin.json", "README.md"):
            continue
        elif len(parts) == 2 and parts[0] == "tools" and TOOL_MOD_RE.fullmatch(parts[1]):
            stem = parts[1][:-3].upper()
            if parts[1].lower() in JUNK_PY_NAMES or stem in WIN_RESERVED_STEMS:
                local_errors.append(f"Forbidden tool module name: {rel}")
            else:
                expected_dirs.add("tools")
        elif len(parts) == 3 and parts[0] == "skills" and parts[2] == "SKILL.md" and SLUG_RE.fullmatch(parts[1]):
            if parts[1].upper() in WIN_RESERVED_STEMS:
                local_errors.append(f"Reserved Windows name not allowed as skill slug: {rel}")
            else:
                expected_dirs.update(("skills", f"skills/{parts[1]}"))
                skill_slugs.add(parts[1])
        elif (
            len(parts) == 4 and parts[0] == "skills" and parts[2] == "references"
            and SLUG_RE.fullmatch(parts[1]) and REF_DOC_RE.fullmatch(parts[3])
        ):
            stem = parts[3][:-3].upper()
            if parts[1].upper() in WIN_RESERVED_STEMS or stem in WIN_RESERVED_STEMS:
                local_errors.append(f"Reserved Windows name not allowed in reference path: {rel}")
            else:
                expected_dirs.update(("skills", f"skills/{parts[1]}", f"skills/{parts[1]}/references"))
                ref_slugs.add(parts[1])
        else:
            local_errors.append(f"Unwhitelisted file in plugin: {rel}")

    for slug in sorted(ref_slugs - skill_slugs):
        local_errors.append(f"Orphan references directory without SKILL.md: skills/{slug}/references")
    for req in sorted(REQUIRED_PLUGIN_FILES - rel_files):
        local_errors.append(f"Missing required plugin file: {req}")
    for extra_d in sorted(rel_dirs - expected_dirs):
        local_errors.append(f"Extra or empty directory not allowed in plugin: {extra_d}")

    if local_errors:
        if errors is not None:
            errors.extend(local_errors)
        else:
            raise ValueError("; ".join(local_errors))
    return rel_dirs, rel_files
