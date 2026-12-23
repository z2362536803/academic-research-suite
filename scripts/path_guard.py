#!/usr/bin/env python3
"""Shared path-safety, protected-zone, trusted executable, and secret-scrubbing guards."""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from collections.abc import Mapping

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
SECRET_ENV_KEYS = frozenset({"MINERU_API_TOKEN"})
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?<![A-Za-z0-9_-])ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"(?<![A-Za-z0-9_-])gho_[A-Za-z0-9]{20,}"),
    re.compile(r"(?<![A-Za-z0-9_-])github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
)


def _load_policy():
    path = os.path.join(_SCRIPTS_DIR, "payload_policy.py")
    spec = importlib.util.spec_from_file_location("ars_guard_policy", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load payload_policy.py from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


policy = _load_policy()
_CASE_FOLD = os.name == "nt" or sys.platform == "darwin"


def validate_local_abs_path(raw: str, label: str, *, reject_root: bool = True) -> str:
    """Validate a strict local absolute path (drive-letter on Windows, leading / on POSIX)."""
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise ValueError(f"{label}: empty, blank, or NUL path rejected")
    policy.reject_unc_or_device_path(raw)
    if os.name == "nt":
        drive, tail = os.path.splitdrive(raw)
        if len(drive) != 2 or not (drive[0].isascii() and drive[0].isalpha() and drive[1] == ":") or not tail or tail[0] not in ("\\", "/"):
            raise ValueError(f"{label}: Windows drive-letter absolute path required: {raw}")
    elif not raw.startswith("/"):
        raise ValueError(f"{label}: absolute path required: {raw}")
    if ".." in re.split(r"[\\/]+", raw):
        raise ValueError(f"{label}: parent traversal '..' not allowed: {raw}")
    abs_p = os.path.abspath(raw)
    policy.reject_unc_or_device_path(abs_p)
    if reject_root and (os.path.splitdrive(abs_p)[1] in ("\\", "/", "") or os.path.dirname(abs_p) == abs_p):
        raise ValueError(f"{label}: filesystem or drive root rejected: {abs_p}")
    return os.path.normpath(abs_p)


def _norm_lexical(path: str) -> str:
    norm = os.path.normpath(os.path.abspath(path))
    return norm.casefold() if _CASE_FOLD else norm


def _norm_physical(path: str) -> str:
    norm = policy.norm_cmp(path)
    return norm.casefold() if _CASE_FOLD else norm


def _pair_overlaps(norm_a: str, norm_b: str) -> bool:
    if os.path.splitdrive(norm_a)[0] != os.path.splitdrive(norm_b)[0]:
        return False
    return os.path.commonpath([norm_a, norm_b]) in (norm_a, norm_b)


def paths_overlap(path_a: str, path_b: str) -> bool:
    """Compare both lexical and physical canonical identities for ancestor/equality overlap."""
    if _pair_overlaps(_norm_lexical(path_a), _norm_lexical(path_b)):
        return True
    return _pair_overlaps(_norm_physical(path_a), _norm_physical(path_b))


def is_same_path(path_a: str, path_b: str) -> bool:
    return _norm_lexical(path_a) == _norm_lexical(path_b) or _norm_physical(path_a) == _norm_physical(path_b)


def is_same_or_inside(path: str, ancestor: str) -> bool:
    """Return True if path equals or resides strictly inside ancestor (lexical or physical)."""
    for na, nb in ((_norm_lexical(path), _norm_lexical(ancestor)), (_norm_physical(path), _norm_physical(ancestor))):
        if os.path.splitdrive(na)[0] == os.path.splitdrive(nb)[0] and os.path.commonpath([na, nb]) == nb:
            return True
    return False


def default_ego_dir() -> str:
    return r"D:\ego-skills" if os.name == "nt" else os.path.join(os.path.expanduser("~"), "ego-skills")


def default_rda_dir() -> str:
    return os.path.join(os.path.expanduser("~"), ".gemini", "config", "plugins", "research-drawing-assistant")


def default_plugin_target() -> str:
    return os.path.join(os.path.expanduser("~"), ".gemini", "config", "plugins", "academic-research-suite")


def resolve_optional_external_dir(env: Mapping[str, str], env_var: str, fallback: str) -> str:
    """Resolve optional external root; fail closed on malformed non-empty override or regular file."""
    raw = env.get(env_var)
    if raw is None or raw == "":
        abs_p = validate_local_abs_path(fallback, env_var)
        if os.path.lexists(abs_p) and not os.path.isdir(abs_p):
            raise ValueError(f"{env_var}: expected directory, found non-directory: {abs_p}")
        return abs_p
    abs_p = validate_local_abs_path(raw, env_var)
    if policy.check_ancestors_no_reparse(abs_p) and not os.path.isdir(abs_p):
        raise ValueError(f"{env_var}: expected directory, found non-directory: {abs_p}")
    return abs_p


def collect_protected_zones(
    env: Mapping[str, str] | None = None,
    *,
    include_gemini_config: bool = True,
    include_default_plugin: bool = True,
) -> list[str]:
    """Build protected read-only roots; fail closed on invalid explicit EGO/RDA env vars."""
    eff = os.environ if env is None else env
    home = validate_local_abs_path(os.path.expanduser("~"), "HOME")
    zones = [
        os.path.join(home, "Zotero"),
        default_ego_dir(),
        default_rda_dir(),
    ]
    if include_gemini_config:
        zones.append(os.path.join(home, ".gemini", "config"))
    if include_default_plugin:
        zones.append(os.path.join(home, ".gemini", "config", "plugins", "academic-research-suite"))
    for env_var, fallback in (("ARS_EGO_SKILLS_DIR", default_ego_dir()), ("ARS_RDA_PLUGIN_DIR", default_rda_dir())):
        raw = eff.get(env_var)
        if raw is not None and raw != "":
            zones.append(resolve_optional_external_dir(eff, env_var, fallback))
    dedup: list[str] = []
    seen: set[str] = set()
    for z in zones:
        key = _norm_lexical(z)
        if key not in seen:
            seen.add(key)
            dedup.append(os.path.normpath(os.path.abspath(z)))
    return dedup


def validate_deploy_protected_zones(target_abs: str, env: Mapping[str, str] | None = None) -> None:
    """Ensure deployment target stays out of protected zones and staging grandparent is not inside them."""
    eff = os.environ if env is None else env
    authorized = default_plugin_target()
    zones = collect_protected_zones(eff, include_gemini_config=False, include_default_plugin=False)
    gp = os.path.dirname(os.path.dirname(os.path.abspath(target_abs)))
    for zone in zones:
        if paths_overlap(target_abs, zone):
            raise ValueError(f"Target overlaps protected read-only directory {zone}: {target_abs}")
        if gp and os.path.dirname(gp) != gp and is_same_or_inside(gp, zone):
            raise ValueError(f"Staging grandparent sits inside protected read-only directory {zone}: {gp}")
    gemini_cfg = os.path.join(os.path.expanduser("~"), ".gemini", "config")
    if paths_overlap(target_abs, gemini_cfg) and not is_same_path(target_abs, authorized):
        raise ValueError(
            f"Target overlaps protected ~/.gemini/config outside authorized plugin path ({authorized}): {target_abs}"
        )


def _is_valid_exec(path: str, *, require_exe_on_win: bool, check_reparse: bool) -> bool:
    if os.name == "nt" and require_exe_on_win and not path.lower().endswith(".exe"):
        return False
    try:
        validate_local_abs_path(path, "executable")
        if check_reparse:
            if not policy.check_ancestors_no_reparse(path):
                return False
    except (ValueError, OSError):
        return False
    if not os.path.isfile(path):
        return False
    return os.name == "nt" or os.access(path, os.X_OK)


def find_trusted_executable(
    name: str,
    *,
    env: Mapping[str, str] | None = None,
    env_var: str | None = None,
    extra_dirs: tuple[str, ...] = (),
    require_exe_on_win: bool = True,
    check_reparse_on_win: bool = True,
) -> str | None:
    """Resolve an executable strictly from trusted absolute directories (never implicit CWD)."""
    eff = os.environ if env is None else env
    check_rep = check_reparse_on_win if os.name == "nt" else False
    if env_var and (override := eff.get(env_var, "").strip()):
        return os.path.normpath(os.path.abspath(override)) if _is_valid_exec(
            override, require_exe_on_win=require_exe_on_win, check_reparse=check_rep
        ) else None
    if os.name == "nt":
        low = name.lower()
        bin_names = (name,) if low.endswith((".exe", ".cmd", ".bat")) else ((f"{name}.exe",) if require_exe_on_win else (f"{name}.exe", f"{name}.cmd"))
    else:
        bin_names = (name,)
    raw_dirs = [p.strip().strip('"') for p in eff.get("PATH", "").split(os.pathsep)]
    raw_dirs.extend(extra_dirs)
    for raw_d in raw_dirs:
        if not raw_d or raw_d in (".", ".."):
            continue
        try:
            abs_d = validate_local_abs_path(raw_d, "PATH", reject_root=False)
        except ValueError:
            continue
        for bn in bin_names:
            cand = os.path.join(abs_d, bn)
            if _is_valid_exec(cand, require_exe_on_win=require_exe_on_win, check_reparse=check_rep):
                return os.path.normpath(os.path.abspath(cand))
    return None


def strip_secret_env(env: Mapping[str, str]) -> dict[str, str]:
    """Return a copy of env with secret credential keys removed case-insensitively."""
    return {k: v for k, v in env.items() if k.upper() not in SECRET_ENV_KEYS}


def scrub_secrets(text: str, env: Mapping[str, str] | None = None) -> str:
    """Redact live secret environment values and common token formats from diagnostics."""
    out = text
    eff = os.environ if env is None else env
    for k, v in eff.items():
        if k.upper() in SECRET_ENV_KEYS and v and len(v.strip()) >= 4:
            out = out.replace(v.strip(), "<REDACTED>")
    for pat in _SECRET_PATTERNS:
        out = pat.sub("<REDACTED>", out)
    return out


_RDA_SUBSKILLS = (
    "rda-editable-figure", "rda-chart-digitize", "rda-concept-figure",
    "rda-photo-figure", "rda-origin", "rda-python-plot", "rda-visio",
)


def safe_file_exists(path: str) -> bool:
    try:
        return bool(policy.check_ancestors_no_reparse(path) and os.path.isfile(path))
    except (ValueError, OSError):
        return False


def _read_bounded_utf8(base: str, parts: tuple[str, ...]) -> str | None:
    path = os.path.join(base, *parts)
    if not safe_file_exists(path) or os.path.getsize(path) > 2 * 1024 * 1024:
        return None
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8", errors="replace")


def run_git_ls_files(repo_root: str) -> tuple[int, bytes, str]:
    """Execute read-only git ls-files -z using trusted absolute git and scrubbed secret-free env."""
    import subprocess
    git_bin = find_trusted_executable("git", require_exe_on_win=True, check_reparse_on_win=True)
    if git_bin is None:
        return 1, b"", "git executable not found in trusted absolute PATH"
    env = {k: v for k, v in strip_secret_env(os.environ).items() if not k.upper().startswith("GIT_")}
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0"})
    cmd = [git_bin, "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", "-C", repo_root, "ls-files", "-z"]
    try:
        proc = subprocess.run(cmd, env=env, capture_output=True, check=False)
    except OSError as exc:
        return 1, b"", scrub_secrets(str(exc))
    return proc.returncode, proc.stdout, scrub_secrets(proc.stderr.decode("utf-8", errors="replace").strip())


def probe_rda_readonly(rda_dir: str | None = None, env: Mapping[str, str] | None = None) -> dict[str, object]:
    """Pure read-only RDA readiness check without importing candidate plugin code."""
    import json
    eff = os.environ if env is None else env
    if rda_dir is None:
        raw_env = eff.get("ARS_RDA_PLUGIN_DIR")
        raw = default_rda_dir() if (raw_env is None or raw_env == "") else raw_env
    else:
        raw = rda_dir
    try:
        abs_dir = validate_local_abs_path(raw, "rda_dir")
        exists = policy.check_ancestors_no_reparse(abs_dir)
    except (ValueError, OSError) as exc:
        return {"status": "UNSAFE_PATH", "exit_code": 2, "rda_dir": raw, "version": "", "attribution_intact": False, "venv_ready": False, "error": str(exc)}
    if not exists or not os.path.isdir(abs_dir):
        return {"status": "NOT_INSTALLED", "exit_code": 1, "rda_dir": abs_dir, "version": "", "attribution_intact": False, "venv_ready": False}
    pjson = _read_bounded_utf8(abs_dir, ("plugin.json",))
    skill = _read_bounded_utf8(abs_dir, ("skills", "research-drawing-assistant", "SKILL.md"))
    first = _read_bounded_utf8(abs_dir, ("skills", "research-drawing-assistant", "references", "first-use.md"))
    attr = _read_bounded_utf8(abs_dir, ("skills", "research-drawing-assistant", "references", "attribution-integrity.md"))
    cli = _read_bounded_utf8(abs_dir, ("skills", "research-drawing-assistant", "scripts", "ppt_skill.py"))
    subs_ok = all(_read_bounded_utf8(abs_dir, ("skills", "research-drawing-assistant", "subskills", s, "SKILL.md")) is not None for s in _RDA_SUBSKILLS)
    venv_py = os.path.join(abs_dir, "skills", "research-drawing-assistant", ".venv", "Scripts" if os.name == "nt" else "bin", "python.exe" if os.name == "nt" else "python")
    venv_ok = safe_file_exists(venv_py)
    ver, meta_ok = "", False
    if pjson is not None:
        try:
            pdata = json.loads(pjson)
            if isinstance(pdata, dict) and pdata.get("name") == "research-drawing-assistant":
                ver, meta_ok = str(pdata.get("version", "")), True
        except json.JSONDecodeError:
            pass
    welcome = "欢迎使用AI科研葛师兄出品的ResearchDrawingAssistant——科研绘图助手"
    norm_s = lambda t: re.sub(r"[\s*]+", "", t or "")
    attr_ok = bool(skill and first and "品牌署名为“AI科研葛师兄”" in skill and re.search(re.escape(welcome) + r"[！!]", norm_s(skill)) and re.search(re.escape(welcome) + r"[！!]", norm_s(first)))
    files_ok = meta_ok and bool(skill and first and attr and cli) and subs_ok
    status, code = ("OK", 0) if (files_ok and attr_ok) else (("ATTRIBUTION_MISSING", 1) if files_ok else ("INCOMPLETE", 1))
    return {"status": status, "exit_code": code, "rda_dir": abs_dir, "version": ver, "attribution_intact": attr_ok, "venv_ready": venv_ok}
