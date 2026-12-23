#!/usr/bin/env python3
"""Repository and plugin payload gate checker for academic-research-suite."""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
import re
import sys


def _load_sibling(filename: str, required: bool = True):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    if not required:
        exists, is_rep, _ = policy.inspect_path(path)
        if is_rep:
            raise ValueError(f"Reparse point or symlink rejected: {path}")
        if not exists or not os.path.isfile(path):
            return None
    spec = importlib.util.spec_from_file_location(filename[:-3], path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {filename} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


policy = _load_sibling("payload_policy.py")

ALLOWED_PLUGIN_KEYS = frozenset({
    "name", "displayName", "version", "description", "logo",
    "suggestedPrompts", "author", "homepage", "repository", "disabled",
})
REQUIRED_REPO_FILES = (".gitignore", ".env.example", "AGENTS.md", "CLAUDE.md", "THIRD_PARTY.md")
REQUIRED_GITIGNORE = ("logs/", ".env", ".venv/", ".upstream/", "__pycache__/")
SKIP_REPO_DIRS = frozenset({".git", "logs", ".venv", ".upstream", "__pycache__"})
MINERU_ASSIGN_RE = re.compile(r"MINERU_API_TOKEN" r"\s*=")
SECRET_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openai_style_key", re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}")),
    ("github_pat_classic", re.compile(r"(?<![A-Za-z0-9_-])ghp_[A-Za-z0-9]{20,}")),
    ("github_oauth_token", re.compile(r"(?<![A-Za-z0-9_-])gho_[A-Za-z0-9]{20,}")),
    ("github_fine_pat", re.compile(r"(?<![A-Za-z0-9_-])github_pat_[A-Za-z0-9_]{20,}")),
    ("jwt_token", re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
)


def is_placeholder(value: str) -> bool:
    s = value.strip()
    if not s or (s.startswith("<") and s.endswith(">") and len(s) >= 2):
        return True
    low = s.lower()
    return any(k in low for k in ("placeholder", "change_me", "changeme")) or bool(
        re.search(r"your_[a-z0-9_]*_here", s, re.IGNORECASE)
    )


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


def check_text_and_scan_secrets(path: str, rel_path: str, errors: list[str]) -> str | None:
    """Validate UTF-8, no BOM, no NUL, pure LF, then always scan for secrets."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        errors.append(f"Cannot read {rel_path}: {exc}")
        return None
    bad_text = False
    body = raw
    if raw.startswith(policy.UTF8_BOM):
        errors.append(f"UTF-8 BOM not allowed: {rel_path}")
        bad_text = True
        body = raw[len(policy.UTF8_BOM):]
    if b"\x00" in raw:
        errors.append(f"NUL byte not allowed: {rel_path}")
        bad_text = True
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        errors.append(f"Invalid UTF-8 encoding: {rel_path}")
        bad_text = True
        text = body.decode("utf-8", errors="replace")
    if "\r" in text:
        errors.append(f"CR/CRLF line ending not allowed (LF required): {rel_path}")
        bad_text = True
    for idx, line in enumerate(text.splitlines(), start=1):
        scan_line_for_secrets(line, rel_path, idx, errors)
    return None if bad_text else text


def validate_py_text(text: str, rel: str, errors: list[str]) -> None:
    if os.path.basename(rel).lower() in policy.JUNK_PY_NAMES:
        errors.append(f"Forbidden junk-drawer Python file: {rel}")
    line_count = len(text.splitlines())
    if line_count > 350:
        errors.append(f"Python file exceeds 350 lines ({line_count}): {rel}")
    try:
        ast.parse(text, filename=rel)
        compile(text, rel, "exec")
    except (SyntaxError, ValueError) as exc:
        lineno = getattr(exc, "lineno", "?")
        msg = getattr(exc, "msg", str(exc))
        errors.append(f"Python syntax/compile error in {rel}:{lineno}: {msg}")


def check_git_tracked_paths(repo_root: str, errors: list[str]) -> None:
    git_entry = os.path.join(repo_root, ".git")
    try:
        exists, is_rep, _ = policy.inspect_path(git_entry)
    except OSError as exc:
        errors.append(str(exc))
        return
    if is_rep:
        errors.append(f"Reparse point or symlink rejected: {git_entry}")
        return
    if not exists:
        return
    if (guard := _load_sibling("path_guard.py", required=False)) is None:
        errors.append("Missing required sibling module: path_guard.py")
        return
    rc, stdout_b, err_s = guard.run_git_ls_files(repo_root)
    if rc != 0:
        errors.append(f"git ls-files failed for {repo_root}: {err_s}")
        return
    for raw_item in stdout_b.split(b"\x00"):
        if not raw_item:
            continue
        rel = raw_item.decode("utf-8", errors="surrogateescape").replace("\\", "/")
        parts_low = [part.lower() for part in rel.split("/")]
        base_low = parts_low[-1]
        if (base_low == ".env" or (base_low.startswith(".env.") and base_low != ".env.example")
                or parts_low[0] in (".upstream", "logs", ".venv") or "__pycache__" in parts_low):
            errors.append(f"Forbidden git-tracked path: {rel}")


def check_repo_root(repo_root: str, errors: list[str]) -> None:
    try:
        exists = policy.check_ancestors_no_reparse(repo_root)
    except (ValueError, OSError) as exc:
        errors.append(str(exc))
        return
    if not exists or not os.path.isdir(repo_root):
        errors.append(f"Invalid repo root directory: {repo_root}")
        return

    for fname in REQUIRED_REPO_FILES:
        fpath = os.path.join(repo_root, fname)
        exists, is_rep, _ = policy.inspect_path(fpath)
        if is_rep or not exists or not os.path.isfile(fpath):
            errors.append(f"Missing required repository file: {fname}")
    for item in ("examples", "pyproject.toml", "uv.lock", ".venv"):
        if os.path.lexists(os.path.join(repo_root, item)):
            errors.append(f"Forbidden repository entry: {item}")

    check_git_tracked_paths(repo_root, errors)
    _, repo_files = policy.scan_tree_safe(repo_root, SKIP_REPO_DIRS, reject_hidden=False, errors=errors)
    texts: dict[str, str] = {}
    for rel in sorted(repo_files):
        txt = check_text_and_scan_secrets(os.path.join(repo_root, *rel.split("/")), rel, errors)
        if txt is not None:
            texts[rel] = txt

    if (gi := texts.get(".gitignore")) is not None:
        entries = {ln.strip() for ln in gi.splitlines() if ln.strip() and not ln.lstrip().startswith("#")}
        errors.extend(f".gitignore missing required entry: {req}" for req in REQUIRED_GITIGNORE if req not in entries)
    if (claude := texts.get("CLAUDE.md")) is not None and claude.strip() != "@AGENTS.md":
        errors.append("CLAUDE.md must contain strictly '@AGENTS.md'")
    if (agents := texts.get("AGENTS.md")) is not None and len(agents.splitlines()) > 100:
        errors.append(f"AGENTS.md exceeds 100 lines ({len(agents.splitlines())})")

    for top_dir in ("scripts", "tests", "plugin/tools"):
        base_dir = os.path.join(repo_root, *top_dir.split("/"))
        exists, is_rep, _ = policy.inspect_path(base_dir)
        if is_rep:
            errors.append(f"Reparse point or symlink rejected: {base_dir}")
        if is_rep or not exists or not os.path.isdir(base_dir):
            continue
        _, py_files = policy.scan_tree_safe(base_dir, frozenset({"__pycache__"}), errors=errors)
        for rel_sub in sorted(f for f in py_files if f.endswith(".py")):
            rel = f"{top_dir}/{rel_sub}"
            if rel in texts:
                validate_py_text(texts[rel], rel, errors)
            elif rel not in repo_files:
                if (txt := check_text_and_scan_secrets(os.path.join(base_dir, *rel_sub.split("/")), rel, errors)) is not None:
                    validate_py_text(txt, rel, errors)


def validate_plugin_json_text(text: str, errors: list[str]) -> str | None:
    try:
        data = policy.parse_strict_json_object(text, "plugin.json")
    except ValueError as exc:
        errors.append(str(exc))
        return None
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
    return data["version"].strip() if isinstance(data.get("version"), str) else None


def validate_skill_md_text(text: str, rel_path: str, slug: str, errors: list[str]) -> None:
    lines = text.split("\n")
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
    if not "\n".join(lines[close_idx + 1:]).strip():
        errors.append(f"{rel_path}: markdown body must be non-empty")


def check_plugin_dir(plugin_dir: str, errors: list[str]) -> bool:
    _, rel_files = policy.validate_plugin_layout(plugin_dir, errors)
    ver: str | None = None
    for rel in sorted(rel_files):
        fpath = os.path.join(plugin_dir, *rel.split("/"))
        text = check_text_and_scan_secrets(fpath, rel, errors)
        if text is None:
            continue
        parts = rel.split("/")
        if rel == "plugin.json":
            ver = validate_plugin_json_text(text, errors)
        elif rel == "README.md":
            if not text.strip():
                errors.append("README.md must be non-empty")
        elif len(parts) == 2 and parts[0] == "tools" and parts[1].endswith(".py"):
            validate_py_text(text, rel, errors)
        elif len(parts) == 3 and parts[0] == "skills" and parts[2] == "SKILL.md":
            validate_skill_md_text(text, rel, parts[1], errors)
        elif len(parts) == 4 and parts[0] == "skills" and parts[2] == "references":
            if not text.strip():
                errors.append(f"{rel}: reference markdown must be non-empty")
    return bool(ver and re.fullmatch(r"0\.[12]\.\d+(?:[-+].*)?", ver)) and not any(
        r.startswith(("skills/ars-", "tools/upstream_ars_")) for r in rel_files)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        getattr(stream, "reconfigure", lambda **_: None)(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="Validate M2 repo and plugin gates.")
    parser.add_argument("--repo-root")
    parser.add_argument("--plugin-dir")
    parser.add_argument("--verify-upstream", action="store_true")
    parser.add_argument("--upstream-dir")
    args = parser.parse_args(argv)
    if (not args.repo_root and not args.plugin_dir) or (args.upstream_dir is not None and not args.verify_upstream):
        print("ERROR: require --repo-root/--plugin-dir, and --upstream-dir requires --verify-upstream", file=sys.stderr)
        return 2
    errors: list[str] = []
    repo_abs = os.path.abspath(args.repo_root) if args.repo_root else None
    plugin_abs = os.path.abspath(args.plugin_dir) if args.plugin_dir else None
    if repo_abs:
        check_repo_root(repo_abs, errors)
    is_legacy = check_plugin_dir(plugin_abs, errors) if plugin_abs else False
    if plugin_abs and os.path.normcase(os.path.realpath(plugin_abs)) == os.path.normcase(os.path.realpath(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin"))):
        is_legacy = False
    try:
        upstream = _load_sibling("check_upstream_ars.py", required=False)
    except (OSError, ValueError, RuntimeError) as exc:
        errors.append(str(exc))
    else:
        if upstream is None and (repo_abs or args.verify_upstream or (plugin_abs and not is_legacy)):
            errors.append("Missing required sibling module: check_upstream_ars.py")
        elif upstream is not None:
            repo_lock = upstream.check_repo_upstream(repo_abs, errors) if repo_abs else None
            if plugin_abs:
                upstream.check_plugin_upstream(plugin_abs, errors, repo_lock=repo_lock)
            if args.verify_upstream:
                upstream.verify_upstream_entity(repo_abs, plugin_abs, args.upstream_dir, errors)
    if errors:
        print(*(f"GATE FAIL: {err}" for err in errors), sep="\n", file=sys.stderr)
        return 1
    print("GATE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
