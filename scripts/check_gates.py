#!/usr/bin/env python3
"""Repository and plugin payload gate checker for academic-research-suite."""

from __future__ import annotations

import argparse
import ast
import ctypes
import json
import os
import re
import sys

UTF8_BOM = b"\xef\xbb\xbf"
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ALLOWED_PLUGIN_KEYS = frozenset({"name", "displayName", "version", "description", "logo",
                                 "suggestedPrompts", "author", "homepage", "repository", "disabled"})
REQUIRED_REPO_FILES = (".gitignore", ".env.example", "AGENTS.md", "CLAUDE.md", "THIRD_PARTY.md")
REQUIRED_GITIGNORE = ("logs/", ".env", ".venv/", ".upstream/", "__pycache__/")
JUNK_PY_NAMES = frozenset({"utils.py", "helpers.py", "common.py", "misc.py"})
SKIP_REPO_DIRS = frozenset({".git", "logs", ".venv", ".upstream", "__pycache__"})
MINERU_ASSIGN_RE = re.compile(r"MINERU_API_TOKEN" r"\s*=")
SECRET_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openai_style_key", re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}")),
    ("github_pat_classic", re.compile(r"(?<![A-Za-z0-9_-])ghp_[A-Za-z0-9]{20,}")),
    ("github_oauth_token", re.compile(r"(?<![A-Za-z0-9_-])gho_[A-Za-z0-9]{20,}")),
    ("github_fine_pat", re.compile(r"(?<![A-Za-z0-9_-])github_pat_[A-Za-z0-9_]{20,}")),
    ("jwt_token", re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
)
_GET_ATTRS = ctypes.WinDLL("kernel32", use_last_error=True).GetFileAttributesW if os.name == "nt" else None
if _GET_ATTRS is not None:
    _GET_ATTRS.argtypes, _GET_ATTRS.restype = [ctypes.c_wchar_p], ctypes.c_uint32


def inspect_path(path: str) -> tuple[bool, bool]:
    if os.name == "nt" and _GET_ATTRS is not None:
        attrs = _GET_ATTRS(path)
        if attrs == INVALID_FILE_ATTRIBUTES:
            err = ctypes.get_last_error()
            if err in (2, 3):
                return False, bool(os.path.islink(path))
            raise OSError(err, f"GetFileAttributesW failed for {path} (winerr={err})")
        return True, bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT) or os.path.islink(path)
    return (True, True) if os.path.islink(path) else (os.path.lexists(path), False)


def check_ancestors_no_reparse(path: str, errors: list[str]) -> bool:
    cur = abs_p = os.path.abspath(path)
    chain: list[str] = []
    while cur:
        chain.append(cur)
        parent = os.path.dirname(cur)
        cur = "" if parent == cur else parent
    exists_leaf = False
    for item in reversed(chain):
        try:
            exists, is_rep = inspect_path(item)
        except OSError as exc:
            errors.append(str(exc))
            return False
        if is_rep:
            errors.append(f"Reparse point or symlink rejected: {item}")
            return False
        if item == abs_p:
            exists_leaf = exists
    return exists_leaf


def read_utf8_no_bom(path: str, label: str, errors: list[str]) -> str | None:
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        errors.append(f"Cannot read {label}: {exc}")
        return None
    if raw.startswith(UTF8_BOM):
        errors.append(f"UTF-8 BOM not allowed: {label}")
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        errors.append(f"Invalid UTF-8 encoding: {label}")
        return None


def is_placeholder(value: str) -> bool:
    s = value.strip()
    if not s or (s.startswith("<") and s.endswith(">") and len(s) >= 2):
        return True
    low = s.lower()
    return ("placeholder" in low or "change_me" in low or "changeme" in low
            or bool(re.search(r"your_[a-z0-9_]*_here", s, re.IGNORECASE)))


def scan_line_for_secrets(line: str, rel_path: str, line_no: int, errors: list[str]) -> None:
    for m in MINERU_ASSIGN_RE.finditer(line):
        rest = line[m.end():].lstrip()
        if m.start() > 0 and line[m.start() - 1] in ('"', "'") and rest.startswith(line[m.start() - 1]):
            continue
        if not rest or rest[0] in ("#", "`"):
            continue
        if rest[0] in ('"', "'"):
            q = rest[0]
            qm = re.match(re.escape(q) + r"([^\r\n" + re.escape(q) + r"]*)" + re.escape(q), rest)
            flagged = not qm or not is_placeholder(qm.group(1))
        elif rest.startswith("<"):
            flagged = not re.match(r"<[^>\r\n]+>", rest)
        else:
            flagged = not is_placeholder(re.split(r"[\s#`\"']", rest, maxsplit=1)[0])
        if flagged:
            errors.append(f"Secret leak detected: {rel_path}:{line_no} [mineru_api_token]")
    for rule_name, pattern in SECRET_RULES:
        for m in pattern.finditer(line):
            if not is_placeholder(m.group(0)):
                errors.append(f"Secret leak detected: {rel_path}:{line_no} [{rule_name}]")


def scan_file_for_secrets(path: str, rel_path: str, errors: list[str]) -> None:
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        errors.append(f"Cannot scan {rel_path}: {exc}")
        return
    if b"\x00" in raw:
        return
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return
    for idx, line in enumerate(text.splitlines(), start=1):
        scan_line_for_secrets(line, rel_path, idx, errors)


def scan_dir_safe(root: str, skip_names: frozenset[str], errors: list[str]) -> tuple[set[str], set[str]]:
    rel_dirs: set[str] = set()
    rel_files: set[str] = set()

    def _walk(cur_abs: str, rel_prefix: str) -> None:
        with os.scandir(cur_abs) as entries:
            for entry in sorted(entries, key=lambda e: e.name):
                if entry.name in skip_names:
                    continue
                exists, is_rep = inspect_path(entry.path)
                if is_rep or not exists:
                    errors.append(f"Reparse point or invalid entry rejected: {entry.path}")
                    continue
                rel = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
                if entry.is_dir(follow_symlinks=False):
                    rel_dirs.add(rel)
                    _walk(entry.path, rel)
                elif entry.is_file(follow_symlinks=False):
                    rel_files.add(rel)
                else:
                    errors.append(f"Unsupported entry: {rel}")

    _walk(root, "")
    return rel_dirs, rel_files


def check_repo_root(repo_root: str, errors: list[str]) -> None:
    if not check_ancestors_no_reparse(repo_root, errors) or not os.path.isdir(repo_root):
        errors.append(f"Invalid repo root directory: {repo_root}")
        return
    valid_req: set[str] = set()
    for fname in REQUIRED_REPO_FILES:
        fpath = os.path.join(repo_root, fname)
        exists, is_rep = inspect_path(fpath)
        if is_rep or not exists or not os.path.isfile(fpath):
            errors.append(f"Missing required repository file: {fname}")
        else:
            valid_req.add(fname)
    errors.extend(f"Forbidden repository entry: {item}" for item in ("examples", "pyproject.toml", "uv.lock", ".venv")
                  if os.path.lexists(os.path.join(repo_root, item)))
    req_contents = {
        fname: read_utf8_no_bom(os.path.join(repo_root, fname), fname, errors)
        for fname in (".gitignore", "CLAUDE.md", "AGENTS.md")
        if fname in valid_req
    }
    if (gi := req_contents.get(".gitignore")) is not None:
        entries = {ln.strip() for ln in gi.splitlines() if ln.strip() and not ln.lstrip().startswith("#")}
        errors.extend(f".gitignore missing required entry: {req}" for req in REQUIRED_GITIGNORE if req not in entries)
    if (claude := req_contents.get("CLAUDE.md")) is not None and claude.strip() != "@AGENTS.md":
        errors.append("CLAUDE.md must contain strictly '@AGENTS.md'")
    if (agents := req_contents.get("AGENTS.md")) is not None and len(agents.splitlines()) > 100:
        errors.append(f"AGENTS.md exceeds 100 lines ({len(agents.splitlines())})")
    for top_dir in ("scripts", "tests"):
        base_dir = os.path.join(repo_root, top_dir)
        exists, is_rep = inspect_path(base_dir)
        if is_rep:
            errors.append(f"Reparse point or symlink rejected: {base_dir}")
        if is_rep or not exists or not os.path.isdir(base_dir):
            continue
        _, py_files = scan_dir_safe(base_dir, frozenset({"__pycache__"}), errors)
        for rel_sub in sorted(f for f in py_files if f.endswith(".py")):
            rel = f"{top_dir}/{rel_sub}"
            if os.path.basename(rel).lower() in JUNK_PY_NAMES:
                errors.append(f"Forbidden junk-drawer Python file: {rel}")
            if (py_text := read_utf8_no_bom(os.path.join(base_dir, *rel_sub.split("/")), rel, errors)) is None:
                continue
            if len(py_text.splitlines()) > 350:
                errors.append(f"Python file exceeds 350 lines ({len(py_text.splitlines())}): {rel}")
            try:
                ast.parse(py_text, filename=rel)
            except SyntaxError as exc:
                errors.append(f"Python syntax error in {rel}:{exc.lineno}: {exc.msg}")
    _, repo_files = scan_dir_safe(repo_root, SKIP_REPO_DIRS, errors)
    for rel in sorted(repo_files):
        scan_file_for_secrets(os.path.join(repo_root, *rel.split("/")), rel, errors)


def _no_dup_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj: dict[str, object] = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key: {key}")
        obj[key] = val
    return obj


def _reject_const(val: str) -> object:
    raise ValueError(f"Non-standard JSON constant not allowed: {val}")


def validate_plugin_json(path: str, errors: list[str]) -> None:
    text = read_utf8_no_bom(path, "plugin.json", errors)
    if text is None:
        return
    try:
        data = json.loads(text, object_pairs_hook=_no_dup_pairs, parse_constant=_reject_const)
    except (json.JSONDecodeError, ValueError) as exc:
        errors.append(f"Invalid plugin.json: {exc}")
        return
    if not isinstance(data, dict):
        errors.append("plugin.json top-level must be a JSON object")
        return
    unknown = set(data.keys()) - ALLOWED_PLUGIN_KEYS
    if unknown:
        errors.append(f"Disallowed plugin.json top-level key(s): {', '.join(sorted(unknown))}")
    if data.get("name") != "academic-research-suite":
        errors.append("plugin.json 'name' must be 'academic-research-suite'")
    for field in ("displayName", "version", "description"):
        if not isinstance(data.get(field), str) or not str(data.get(field)).strip():
            errors.append(f"plugin.json '{field}' must be a non-empty string")
    prompts = data.get("suggestedPrompts")
    if not isinstance(prompts, list) or not (1 <= len(prompts) <= 3) or not all(isinstance(p, str) and p.strip() for p in prompts):
        errors.append("plugin.json 'suggestedPrompts' must be 1-3 non-empty strings")
    if "disabled" in data and (not isinstance(data["disabled"], bool) or data["disabled"] is True):
        errors.append("plugin.json 'disabled' must not be true or non-boolean")


def validate_skill_md(path: str, rel_path: str, slug: str, errors: list[str]) -> None:
    text = read_utf8_no_bom(path, rel_path, errors)
    if text is None:
        return
    lines = text.replace("\r\n", "\n").split("\n")
    close_idx = next((i for i in range(1, len(lines)) if lines[i] == "---"), -1) if lines and lines[0] == "---" else -1
    if close_idx == -1:
        errors.append(f"{rel_path}: missing or unclosed frontmatter '---'")
        return
    fm: dict[str, str] = {}
    for line in lines[1:close_idx]:
        if not line.strip():
            continue
        m = re.match(r"^([A-Za-z0-9_-]+): (.*)$", line)
        if not m:
            errors.append(f"{rel_path}: invalid frontmatter line")
            return
        key, val = m.group(1), m.group(2).strip(" \t")
        if key not in ("name", "description") or key in fm:
            errors.append(f"{rel_path}: disallowed or duplicate frontmatter key '{key}'")
        else:
            fm[key] = val
    if fm.get("name") != slug:
        errors.append(f"{rel_path}: frontmatter name must match slug '{slug}'")
    desc = fm.get("description", "")
    if not (len(desc) >= 2 and desc.startswith('"') and desc.endswith('"')):
        errors.append(f"{rel_path}: description must be a double-quoted non-empty string")
    else:
        try:
            decoded = json.loads(desc)
        except json.JSONDecodeError:
            decoded = None
        if not isinstance(decoded, str) or not decoded.strip() or "# TODO" in decoded:
            errors.append(f"{rel_path}: invalid or placeholder description")
    if not "\n".join(lines[close_idx + 1 :]).strip():
        errors.append(f"{rel_path}: markdown body must be non-empty")


def check_plugin_dir(plugin_dir: str, errors: list[str]) -> None:
    if not check_ancestors_no_reparse(plugin_dir, errors) or not os.path.isdir(plugin_dir):
        errors.append(f"Invalid plugin directory: {plugin_dir}")
        return
    rel_dirs, rel_files = scan_dir_safe(plugin_dir, frozenset(), errors)
    expected_dirs: set[str] = set()
    skill_files: list[tuple[str, str]] = []
    for rel in sorted(rel_files):
        parts = rel.split("/")
        if any(p.startswith(".") or p == "__pycache__" for p in parts):
            errors.append(f"Hidden or cache entry not allowed in plugin: {rel}")
        elif rel in ("plugin.json", "README.md"):
            continue
        elif len(parts) == 3 and parts[0] == "skills" and parts[2] == "SKILL.md" and SLUG_RE.fullmatch(parts[1]):
            expected_dirs.update(("skills", f"skills/{parts[1]}"))
            skill_files.append((rel, parts[1]))
        else:
            errors.append(f"Unwhitelisted file in plugin: {rel}")
    errors.extend(f"Missing required plugin file: {req}" for req in ("plugin.json", "README.md", "skills/research-workflow/SKILL.md")
                  if req not in rel_files)
    errors.extend(f"Extra or empty directory not allowed in plugin: {d}" for d in sorted(rel_dirs - expected_dirs))
    if "plugin.json" in rel_files:
        validate_plugin_json(os.path.join(plugin_dir, "plugin.json"), errors)
    if "README.md" in rel_files:
        readme = read_utf8_no_bom(os.path.join(plugin_dir, "README.md"), "README.md", errors)
        if readme is not None and not readme.strip():
            errors.append("README.md must be non-empty")
    for rel, slug in skill_files:
        validate_skill_md(os.path.join(plugin_dir, *rel.split("/")), rel, slug, errors)
    for rel in sorted(rel_files):
        scan_file_for_secrets(os.path.join(plugin_dir, *rel.split("/")), rel, errors)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate M0 repo and plugin gates.")
    parser.add_argument("--repo-root")
    parser.add_argument("--plugin-dir")
    args = parser.parse_args(argv)
    if not args.repo_root and not args.plugin_dir:
        print("ERROR: at least one of --repo-root or --plugin-dir is required", file=sys.stderr)
        return 2
    errors: list[str] = []
    if args.repo_root:
        check_repo_root(os.path.abspath(args.repo_root), errors)
    if args.plugin_dir:
        check_plugin_dir(os.path.abspath(args.plugin_dir), errors)
    if errors:
        print(*(f"GATE FAIL: {err}" for err in errors), sep="\n", file=sys.stderr)
        return 1
    print("GATE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
