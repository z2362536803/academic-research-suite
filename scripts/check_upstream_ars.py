#!/usr/bin/env python3
"""Offline M2 upstream compliance, lock consistency, and leak gate checks."""

from __future__ import annotations

import ast, hashlib, importlib.util, json, os, re

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_REPO_ROOT = os.path.dirname(_SCRIPT_DIR)
_DEFAULT_PLUGIN_DIR = os.path.join(_DEFAULT_REPO_ROOT, "plugin")

PINNED_LOCK_SHA256 = "bd3a5aeddf0ee1c7d4070f8f352bce0a5f8ea7209f55df5e93830bdce5d57c57"
MANIFEST_CONSTS = frozenset({"SCHEMA_VERSION", "UPSTREAM_META", "STORAGE_META", "EXCLUDED_UPSTREAM_SKILLS", "COMPLIANCE_FILES", "SHARED_FILES", "BRIDGE_SKILLS", "CLOSURE_FILES"})
_SAFE_ANN_NAMES = frozenset({"dict", "tuple", "list", "str", "int", "bool", "object"})
COMMIT_SHA_RE, SHA256_RE = re.compile(r"^[0-9a-f]{40}$"), re.compile(r"^[0-9a-f]{64}$")
_CODING_DECL_RE = re.compile(r"^[ \t\f]*#.*?coding[:=]")
M2_BRIDGE_SLUGS = ("ars-deep-research", "ars-sr-screener", "ars-academic-paper", "ars-paper-reviewer")
FORBIDDEN_SKILL_SLUGS = ("academic-pipeline", "deep-research", "sr-screener", "academic-paper", "academic-paper-reviewer")
EXCLUDED_PREFIXES = ("academic-pipeline/", "hooks/", "scripts/", "evals/", "tests/", "sr-screener/scripts/")
UPSTREAM_KEYS = ("repo_url", "tag", "commit", "release_date", "author", "orcid", "zenodo_doi", "copyright", "license_spdx", "license_url")
STORAGE_KEYS = ("default_relative_dir", "default_absolute_dir", "env_var", "sparse_checkout_mode")
CORE_ATTR_TOKENS = ("Cheng-I Wu", "Imbad0202", "Copyright (c) 2026 Cheng-I Wu", "v3.24.5", "74453f859a4625954e5d2a7dd30c5d716842d060", "https://creativecommons.org/licenses/by-nc/4.0/", "非商业", "无担保", "无背书")
THIRD_PARTY_TOKENS = (*CORE_ATTR_TOKENS, "10.5281/zenodo.20696614", "0009-0008-9523-0103", "CC-BY-NC 4.0")
README_TOKENS = CORE_ATTR_TOKENS
SKILL_MD_TOKENS = ("upstream_ars_verify.py", "[M1 交接请求 — 已暂停，等待您确认]", "ARS_CROSS_MODEL", "academic-pipeline", "非商业")
ATTR_DOC_TOKENS = (*CORE_ATTR_TOKENS, "https://github.com/Imbad0202/academic-research-skills", "0009-0008-9523-0103", "10.5281/zenodo.20696614", "MIT")
UPSTREAM_LEAK_MARKERS = ("<!-- routing-core:begin -->", "CLAUDE_PLUGIN_ROOT", "Universal deep research agent team", "Contract-audited academic research pipeline")


def _load_trusted_sibling(filename: str, *, check_reparse: bool = False):
    path = os.path.join(_SCRIPT_DIR, filename)
    if check_reparse:
        exists, is_rep, _ = policy.inspect_path(path)
        if is_rep:
            raise ValueError(f"Reparse point or symlink rejected: {path}")
        if not exists or not os.path.isfile(path):
            raise RuntimeError(f"Missing required trusted module: {path}")
    spec = importlib.util.spec_from_file_location(filename[:-3], path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {filename} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


policy = _load_trusted_sibling("payload_policy.py")


def _load_sync_module():
    return _load_trusted_sibling("upstream_ars_sync.py", check_reparse=True)


def _is_safe_rel_path(path: object) -> bool:
    return isinstance(path, str) and bool(path) and "\\" not in path and "\x00" not in path and not path.startswith("/") and all(p and p not in (".", "..") for p in path.split("/"))


def _is_excluded_upstream_path(path: str) -> bool:
    return any(path == p.rstrip("/") or path.startswith(p) for p in EXCLUDED_PREFIXES) or "/scripts/" in path or os.path.basename(path) == "calibration_mode_protocol.md"


def _validate_str_list(obj: object, label: str, errors: list[str], *, check_rel: bool = False) -> list[str]:
    if not isinstance(obj, list) or not obj or not all(isinstance(x, str) and x.strip() for x in obj):
        errors.append(f"{label} must be a non-empty list of non-empty strings")
        return []
    if check_rel:
        errors.extend(f"{label} contains invalid or excluded path: {i!r}" for i in obj if not _is_safe_rel_path(i) or _is_excluded_upstream_path(i))
    return obj


def _inspect_safe(path: str, errors: list[str]) -> tuple[bool, bool, bool]:
    try:
        exists, is_rep, _ = policy.inspect_path(path)
        return exists, is_rep, True
    except OSError as exc:
        errors.append(str(exc))
        return False, False, False


def _read_strict_json(path: str, label: str, errors: list[str]) -> dict[str, object] | None:
    try:
        return policy.parse_strict_json_object(policy.read_text_lf_no_bom(path, label), label)
    except ValueError as exc:
        errors.append(str(exc))
        return None


def _validate_lock_data(data: dict[str, object], label: str, errors: list[str]) -> bool:
    start_err_count = len(errors)
    if type(data.get("schema_version")) is not int or data.get("schema_version") != 1:
        errors.append(f"{label}: schema_version must be integer 1")
    for section, keys in (("upstream", UPSTREAM_KEYS), ("storage", STORAGE_KEYS)):
        sec = data.get(section)
        if not isinstance(sec, dict):
            errors.append(f"{label}: '{section}' must be an object")
            continue
        errors.extend(f"{label}: '{section}.{k}' must be a non-empty string" for k in keys if not isinstance(sec.get(k), str) or not str(sec.get(k)).strip())
        if section == "upstream" and isinstance(sec.get("commit"), str) and not COMMIT_SHA_RE.fullmatch(sec["commit"]):
            errors.append(f"{label}: upstream.commit must be 40-char lowercase hex")
    excl = _validate_str_list(data.get("excluded_upstream_skills"), f"{label}: excluded_upstream_skills", errors)
    if excl and "academic-pipeline" not in excl:
        errors.append(f"{label}: excluded_upstream_skills must include 'academic-pipeline'")
    comp = _validate_str_list(data.get("compliance_files"), f"{label}: compliance_files", errors, check_rel=True)
    shared = _validate_str_list(data.get("shared_files"), f"{label}: shared_files", errors, check_rel=True)
    bridges, bridge_closure = data.get("bridge_skills"), set()
    if not isinstance(bridges, dict) or set(bridges.keys()) != set(M2_BRIDGE_SLUGS):
        errors.append(f"{label}: bridge_skills must have exact keys {', '.join(M2_BRIDGE_SLUGS)}")
    else:
        for slug in M2_BRIDGE_SLUGS:
            cfg = bridges[slug]
            if not isinstance(cfg, dict):
                errors.append(f"{label}: bridge_skills.{slug} must be an object")
                continue
            if not isinstance(cfg.get("upstream_skill"), str) or not str(cfg.get("upstream_skill")).strip():
                errors.append(f"{label}: bridge_skills.{slug}.upstream_skill must be a non-empty string")
            for k, rel_chk in (("allowed_modes", False), ("forbidden_modes", False), ("closure_files", True)):
                vals = _validate_str_list(cfg.get(k), f"{label}: bridge_skills.{slug}.{k}", errors, check_rel=rel_chk)
                if rel_chk:
                    bridge_closure.update(vals)
    files, file_paths = data.get("files"), []
    if not isinstance(files, list) or len(files) != 42:
        errors.append(f"{label}: 'files' must contain exactly 42 entries")
    else:
        for idx, entry in enumerate(files):
            if not isinstance(entry, dict):
                errors.append(f"{label}: files[{idx}] must be an object")
                continue
            p, sz, sha = entry.get("path"), entry.get("bytes"), entry.get("sha256")
            file_paths.append(p) if (_is_safe_rel_path(p) and not _is_excluded_upstream_path(str(p))) else errors.append(f"{label}: files[{idx}] invalid or excluded path {p!r}")
            if type(sz) is not int or sz <= 0:
                errors.append(f"{label}: files[{idx}] bytes must be positive integer")
            if not isinstance(sha, str) or not SHA256_RE.fullmatch(sha):
                errors.append(f"{label}: files[{idx}] sha256 must be 64-char lowercase hex")
        if len(set(file_paths)) != len(file_paths):
            errors.append(f"{label}: duplicate path(s) in files")
        if len(file_paths) == 42 and set(file_paths) != (set(comp) | set(shared) | bridge_closure):
            errors.append(f"{label}: files path set must equal compliance_files | shared_files | bridge closure_files")
    try:
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        errors.append(f"{label}: lock data is not canonical JSON: {exc}")
    else:
        if (digest := hashlib.sha256(canonical.encode("ascii")).hexdigest()) != PINNED_LOCK_SHA256:
            errors.append(f"{label}: pinned lock SHA-256 mismatch ({digest} != {PINNED_LOCK_SHA256})")
    return len(errors) == start_err_count


def _check_tokens(text: str, tokens: tuple[str, ...], label: str, errors: list[str]) -> None:
    errors.extend(f"{label}: missing required attribution/compliance clause {t!r}" for t in tokens if t not in text)


def check_repo_upstream(repo_root: str, errors: list[str]) -> dict[str, object] | None:
    """Validate repo-level upstream lockfile, THIRD_PARTY.md, and .upstream safety."""
    for rel in (".upstream", os.path.join(".upstream", "academic-research-skills")):
        cand = os.path.join(repo_root, rel)
        exists, is_rep, ok = _inspect_safe(cand, errors)
        if ok and is_rep:
            errors.append(f"Reparse point or symlink rejected: {cand}")
        elif ok and exists and not os.path.isdir(cand):
            errors.append(f"Expected directory at {cand}")
    try:
        tp_text = policy.read_text_lf_no_bom(os.path.join(repo_root, "THIRD_PARTY.md"), "THIRD_PARTY.md")
    except ValueError as exc:
        errors.append(str(exc))
    else:
        if not re.search(r"M2[^\n]*已启用", tp_text) or "M1 暂未启用" in tp_text or "不启用该上游技能包" in tp_text:
            errors.append("THIRD_PARTY.md must mark Imbad0202/academic-research-skills as M2 enabled")
        _check_tokens(tp_text, THIRD_PARTY_TOKENS, "THIRD_PARTY.md", errors)
    lock_path = os.path.join(repo_root, "scripts", "upstream_ars_lock.json")
    exists, is_rep, ok = _inspect_safe(lock_path, errors)
    if not ok or is_rep or not exists or not os.path.isfile(lock_path):
        if ok:
            errors.append("Missing required lockfile: scripts/upstream_ars_lock.json")
        return None
    if (lock_data := _read_strict_json(lock_path, "scripts/upstream_ars_lock.json", errors)) is not None:
        _validate_lock_data(lock_data, "scripts/upstream_ars_lock.json", errors)
    return lock_data


def _dir_has_match(path: str, pred) -> bool:
    try:
        exists, is_rep, _ = policy.inspect_path(path)
    except OSError:
        return False
    return not is_rep and exists and os.path.isdir(path) and any(pred(n) for n in os.listdir(path))


def _is_m2_active(plugin_dir: str, pdata: dict[str, object], errors: list[str]) -> bool:
    try:
        force_m2 = policy.norm_cmp(plugin_dir) == policy.norm_cmp(_DEFAULT_PLUGIN_DIR)
    except (ValueError, OSError):
        force_m2 = True
    ver = pdata.get("version")
    has_ars = _dir_has_match(os.path.join(plugin_dir, "skills"), lambda n: n.startswith("ars-")) or _dir_has_match(os.path.join(plugin_dir, "tools"), lambda n: n.startswith("upstream_ars_") and n.endswith(".py"))
    if not force_m2 and isinstance(ver, str) and re.fullmatch(r"0\.[12]\.\d+(?:[-+].*)?", ver.strip()) and not has_ars:
        return False
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", ver.strip()) if isinstance(ver, str) else None
    if not m or (int(m.group(1)), int(m.group(2)), int(m.group(3))) < (0, 3, 0):
        errors.append(f"M2 plugin version must be >= 0.3.0, got {ver!r}")
    return True


def _is_safe_annotation(n: ast.AST) -> bool:
    return (isinstance(n, ast.Name) and n.id in _SAFE_ANN_NAMES) or (isinstance(n, ast.Constant) and n.value is Ellipsis) or (isinstance(n, ast.Subscript) and _is_safe_annotation(n.value) and _is_safe_annotation(n.slice)) or (isinstance(n, ast.Tuple) and all(_is_safe_annotation(e) for e in n.elts)) or (isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) and _is_safe_annotation(n.left) and _is_safe_annotation(n.right))


def _load_manifest_isolated(manifest_path: str, errors: list[str]) -> dict[str, object] | None:
    try:
        if not policy.check_ancestors_no_reparse(manifest_path) or not os.path.isfile(manifest_path):
            return None
        src = policy.read_text_lf_no_bom(manifest_path, "tools/upstream_ars_manifest.py")
        if any(_CODING_DECL_RE.match(ln) for ln in src.split("\n", 2)[:2]):
            raise ValueError("PEP 263 encoding declaration not allowed in upstream_ars_manifest.py")
        tree = ast.parse(src.encode("utf-8"), filename="upstream_ars_manifest.py")
        consts, has_to_lock = {}, False
        for idx, s in enumerate(tree.body):
            if idx == 0 and isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str):
                continue
            if isinstance(s, ast.ImportFrom) and s.module == "__future__" and s.level == 0 and len(s.names) == 1 and s.names[0].name == "annotations" and s.names[0].asname is None:
                continue
            if isinstance(s, ast.FunctionDef) and s.name == "to_lock_dict":
                a = s.args
                if has_to_lock or s.decorator_list or a.posonlyargs or a.args or a.kwonlyargs or a.vararg or a.kwarg or (s.returns is not None and not _is_safe_annotation(s.returns)):
                    raise ValueError("Invalid to_lock_dict() definition")
                has_to_lock = True
                continue
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
                name, vnode = s.targets[0].id, s.value
            elif isinstance(s, ast.AnnAssign) and s.simple == 1 and isinstance(s.target, ast.Name) and s.value is not None and _is_safe_annotation(s.annotation):
                name, vnode = s.target.id, s.value
            else:
                raise ValueError(f"Disallowed top-level statement: {type(s).__name__}")
            if name not in MANIFEST_CONSTS or name in consts:
                raise ValueError(f"Disallowed or duplicate top-level constant: {name}")
            if (val := ast.literal_eval(vnode)) is None:
                raise ValueError(f"Constant {name} cannot be None")
            consts[name] = val
        if set(consts) != MANIFEST_CONSTS or not has_to_lock:
            raise ValueError("Missing required manifest constants or def to_lock_dict()")
        closure = consts["CLOSURE_FILES"]
        if (
            not all(isinstance(consts[k], dict) for k in ("UPSTREAM_META", "STORAGE_META", "BRIDGE_SKILLS"))
            or not all(isinstance(consts[k], (tuple, list)) for k in ("EXCLUDED_UPSTREAM_SKILLS", "COMPLIANCE_FILES", "SHARED_FILES"))
            or not isinstance(closure, (tuple, list)) or not all(isinstance(r, (tuple, list)) and len(r) == 3 for r in closure)
        ):
            raise ValueError("Invalid manifest constant structure")
        return json.loads(json.dumps({
            "schema_version": consts["SCHEMA_VERSION"], "upstream": consts["UPSTREAM_META"], "storage": consts["STORAGE_META"],
            "excluded_upstream_skills": list(consts["EXCLUDED_UPSTREAM_SKILLS"]), "compliance_files": list(consts["COMPLIANCE_FILES"]),
            "shared_files": list(consts["SHARED_FILES"]), "bridge_skills": consts["BRIDGE_SKILLS"],
            "files": [{"path": p, "bytes": b, "sha256": h} for p, b, h in closure],
        }, allow_nan=False))
    except (OSError, SyntaxError, TypeError, ValueError) as exc:
        errors.append(f"Failed loading plugin tools/upstream_ars_manifest.py: {exc}")
        return None


def _scan_plugin_markdown_leaks(plugin_dir: str, upstream_hashes: dict[str, str], errors: list[str]) -> None:
    _, rel_files = policy.scan_tree_safe(plugin_dir, reject_hidden=False, errors=errors)
    for rel in sorted(f for f in rel_files if f.lower().endswith(".md")):
        try:
            with open(os.path.join(plugin_dir, *rel.split("/")), "rb") as fh:
                raw = fh.read()
        except OSError as exc:
            errors.append(f"Cannot read {rel}: {exc}")
            continue
        if (digest := hashlib.sha256(raw).hexdigest()) in upstream_hashes:
            errors.append(f"Upstream content leak (SHA-256 matches {upstream_hashes[digest]}): {rel}")
        text = raw.decode("utf-8", errors="replace")
        errors.extend(f"Upstream content leak marker {m!r} found in {rel}" for m in UPSTREAM_LEAK_MARKERS if m in text)


def check_plugin_upstream(plugin_dir: str, errors: list[str], repo_lock: dict[str, object] | None = None) -> None:
    """Validate M2 plugin bridges, attribution, manifest consistency, and anti-leak."""
    try:
        if not policy.check_ancestors_no_reparse(plugin_dir) or not os.path.isdir(plugin_dir):
            errors.append(f"Invalid plugin directory: {plugin_dir}")
            return
    except (ValueError, OSError) as exc:
        errors.append(str(exc))
        return
    if (pdata := _read_strict_json(os.path.join(plugin_dir, "plugin.json"), "plugin.json", errors)) is None or not _is_m2_active(plugin_dir, pdata, errors):
        return
    skill_checks = [item for slug in M2_BRIDGE_SLUGS for item in ((f"skills/{slug}/SKILL.md", SKILL_MD_TOKENS), (f"skills/{slug}/references/modes-and-attribution.md", ATTR_DOC_TOKENS))]
    req_ok: dict[str, bool] = {}
    for rel in ["tools/upstream_ars_manifest.py", "tools/upstream_ars_verify.py", *(r for r, _ in skill_checks)]:
        fpath = os.path.join(plugin_dir, *rel.split("/"))
        ex_f, rep_f, ok_f = _inspect_safe(fpath, errors)
        if ok_f and rep_f:
            errors.append(f"Reparse point or symlink rejected: {fpath}")
        elif ok_f and (not ex_f or not os.path.isfile(fpath)):
            errors.append(f"Missing required M2 plugin file: {rel}")
        req_ok[rel] = ok_f and ex_f and not rep_f and os.path.isfile(fpath)
    errors.extend(f"Forbidden upstream or excluded skill directory in plugin: skills/{b}" for b in FORBIDDEN_SKILL_SLUGS if os.path.lexists(os.path.join(plugin_dir, "skills", b)))
    manifest_path = os.path.join(plugin_dir, "tools", "upstream_ars_manifest.py")
    manifest_lock = _load_manifest_isolated(manifest_path, errors) if req_ok["tools/upstream_ars_manifest.py"] else None
    if manifest_lock is not None:
        _validate_lock_data(manifest_lock, "tools/upstream_ars_manifest.py", errors)
        if repo_lock is not None and manifest_lock != repo_lock:
            diffs = sorted(k for k in set(repo_lock) | set(manifest_lock) if repo_lock.get(k) != manifest_lock.get(k))
            errors.append(f"Lock drift between upstream_ars_lock.json and upstream_ars_manifest.py: {', '.join(diffs)}")
    for rel, toks in [("README.md", README_TOKENS), *skill_checks]:
        fpath = os.path.join(plugin_dir, *rel.split("/"))
        if req_ok.get(rel) or (rel not in req_ok and (r := _inspect_safe(fpath, errors))[2] and r[0] and not r[1] and os.path.isfile(fpath)):
            try:
                _check_tokens(policy.read_text_lf_no_bom(fpath, rel), toks, rel, errors)
            except ValueError as exc:
                errors.append(str(exc))
    hash_src = (manifest_lock or repo_lock or {}).get("files")
    upstream_hashes = {str(i["sha256"]): str(i["path"]) for i in (hash_src if isinstance(hash_src, list) else ()) if isinstance(i, dict) and "sha256" in i and "path" in i}
    _scan_plugin_markdown_leaks(plugin_dir, upstream_hashes, errors)


def verify_upstream_entity(repo_root: str | None, plugin_dir: str | None, upstream_dir: str | None, errors: list[str]) -> None:
    """Verify upstream checkout offline via trusted scripts/upstream_ars_sync.py."""
    if plugin_dir is not None:
        verifier = os.path.join(plugin_dir, "tools", "upstream_ars_verify.py")
        try:
            if not policy.check_ancestors_no_reparse(verifier) or not os.path.isfile(verifier):
                errors.append(f"Missing or invalid plugin tools/upstream_ars_verify.py: {verifier}")
                return
        except (ValueError, OSError) as exc:
            errors.append(str(exc))
            return
    try:
        sync_mod = _load_sync_module()
        lock = sync_mod.load_lock_data()
        if not _validate_lock_data(lock, "scripts/upstream_ars_lock.json", errors):
            return
        target = sync_mod.resolve_and_validate_target(upstream_dir, lock, repo_root=repo_root or _DEFAULT_REPO_ROOT)
        errors.extend(sync_mod.verify_checkout(target, lock, require_git=True))
    except (ValueError, OSError, RuntimeError) as exc:
        errors.append(str(exc))
