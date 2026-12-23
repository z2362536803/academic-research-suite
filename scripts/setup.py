#!/usr/bin/env python3
"""Cross-user installer and read-only environment doctor for academic-research-suite."""

from __future__ import annotations

import argparse, contextlib, importlib.util, io, json, os, sys

sys.dont_write_bytecode = True

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_SCRIPTS_DIR)
_PLUGIN_SRC = os.path.join(_REPO_ROOT, "plugin")
DEFAULT_UPSTREAM_HOME = os.path.join(os.path.expanduser("~"), ".ars-upstream", "academic-research-skills")


def _load_sibling(filename: str, name: str):
    path = os.path.join(_SCRIPTS_DIR, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {filename} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


policy = _load_sibling("payload_policy.py", "ars_setup_policy")
guard = _load_sibling("path_guard.py", "ars_setup_guard")
deploy_mod = _load_sibling("deploy_plugin.py", "ars_setup_deploy")
sync_mod = _load_sibling("upstream_ars_sync.py", "ars_setup_sync")
check_ars = _load_sibling("check_upstream_ars.py", "ars_setup_check_ars")


_safe_file_exists = guard.safe_file_exists


def _has_env_var(name: str) -> bool:
    if os.environ.get(name, "").strip():
        return True
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                val, _ = winreg.QueryValueEx(key, name)
            return bool(str(val).strip())
        except OSError:
            return False
    return False


def _find_cli(name: str, env_var: str | None = None, *, require_exe_on_win: bool = True) -> str | None:
    local_bin = os.path.join(os.path.expanduser("~"), ".local", "bin")
    return guard.find_trusted_executable(
        name, env_var=env_var, extra_dirs=(local_bin,),
        require_exe_on_win=require_exe_on_win, check_reparse_on_win=True,
    )


def _validate_explicit_or_default(value: str | None, default: str, label: str) -> str:
    raw = default if value is None else value
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise ValueError(f"Invalid empty or blank {label}")
    policy.reject_unc_or_device_path(raw)
    return os.path.normpath(os.path.abspath(raw))


def _check_plugin(target_abs: str) -> dict[str, object]:
    repo_ver = str(policy.parse_strict_json_object(
        policy.read_text_lf_no_bom(os.path.join(_PLUGIN_SRC, "plugin.json"), "plugin/plugin.json"),
        "plugin/plugin.json",
    ).get("version", ""))
    base: dict[str, object] = {"target": target_abs, "repo_version": repo_ver, "installed_version": ""}
    try:
        exists = policy.check_ancestors_no_reparse(target_abs)
    except (ValueError, OSError) as exc:
        return {**base, "status": "unsafe_path", "error": str(exc)}
    ctrl_ok = bool(deploy_mod.journal.list_candidate_bases(target_abs))
    base["control_base_ready"] = ctrl_ok
    if not exists:
        return {**base, "status": "not_installed"}
    if not os.path.isdir(target_abs):
        return {**base, "status": "invalid", "error": "Target is not a directory"}
    pjson = os.path.join(target_abs, "plugin.json")
    if not _safe_file_exists(pjson):
        return {**base, "status": "invalid", "error": "Missing plugin.json"}
    try:
        inst_meta = policy.parse_strict_json_object(policy.read_text_lf_no_bom(pjson, "plugin.json"), "plugin.json")
        if inst_meta.get("name") != "academic-research-suite":
            return {**base, "status": "invalid", "error": f"Unrelated plugin name: {inst_meta.get('name')!r}"}
        raw_ver = inst_meta.get("version")
        if not isinstance(raw_ver, str) or not raw_ver.strip():
            return {**base, "status": "invalid", "error": "Missing or invalid plugin version"}
        inst_ver = raw_ver.strip()
        src_dirs, src_files = policy.validate_plugin_layout(_PLUGIN_SRC)
        layout_errs: list[str] = []
        tgt_dirs, tgt_files = policy.validate_plugin_layout(target_abs, layout_errs)
        if layout_errs:
            return {**base, "status": "invalid", "installed_version": inst_ver, "error": "; ".join(layout_errs[:3])}
        diff = deploy_mod.upgrade.verify_tree_match(_PLUGIN_SRC, src_dirs, src_files, target_abs, tgt_dirs, tgt_files)
    except (ValueError, OSError) as exc:
        return {**base, "status": "invalid", "error": str(exc)}
    return {**base, "status": "ok" if not any(diff) else "outdated", "installed_version": inst_ver}


def _check_ego_skills() -> dict[str, object]:
    try:
        ego_dir = guard.resolve_optional_external_dir(os.environ, "ARS_EGO_SKILLS_DIR", guard.default_ego_dir())
    except (ValueError, OSError) as exc:
        return {"status": "invalid", "dir": os.environ.get("ARS_EGO_SKILLS_DIR", ""), "error": str(exc), "ego_browser": False, "download_bridge": False, "zotero_connector": False}
    ego_browser = bool(guard.find_trusted_executable("ego-browser", require_exe_on_win=True, check_reparse_on_win=False))
    dl_ok = _safe_file_exists(os.path.join(ego_dir, "lit-fetch.mjs")) and _safe_file_exists(
        os.path.join(ego_dir, "ego-literature-download", "scripts", "verify_pdf.py")
    )
    zot_ok = _safe_file_exists(os.path.join(ego_dir, "ego-zotero-connector", "scripts", "connector.mjs"))
    status = "ok" if (ego_browser and dl_ok and zot_ok) else ("partial" if (ego_browser or dl_ok or zot_ok) else "missing")
    return {"status": status, "dir": ego_dir, "ego_browser": ego_browser, "download_bridge": dl_ok, "zotero_connector": zot_ok}


def _load_validated_repo_lock() -> tuple[dict[str, object] | None, list[str]]:
    errs: list[str] = []
    repo_lock = check_ars.check_repo_upstream(_REPO_ROOT, errs)
    check_ars.check_plugin_upstream(_PLUGIN_SRC, errs, repo_lock=repo_lock)
    return (repo_lock if not errs else None), errs


def _check_upstream_installed_runtime(upstream_dir: str | None) -> dict[str, object]:
    """Verify M2 upstream using trusted scripts only, matching installed-plugin resolution."""
    try:
        eff = resolve_upstream_target(upstream_dir)
        abs_up = guard.validate_local_abs_path(eff, "upstream_dir")
        exists = policy.check_ancestors_no_reparse(abs_up)
    except (ValueError, OSError) as exc:
        return {"status": "UNSAFE_PATH", "exit_code": 3, "upstream_dir": str(upstream_dir or ""), "verified_count": 0, "error": guard.scrub_secrets(str(exc))}
    if not exists:
        return {"status": "NOT_SYNCED", "exit_code": 2, "upstream_dir": abs_up, "verified_count": 0}
    lock, lock_errs = _load_validated_repo_lock()
    if lock is None:
        return {"status": "LOCK_INVALID", "exit_code": 4, "upstream_dir": abs_up, "verified_count": 0, "error": "; ".join(lock_errs[:2])}
    v_errs = sync_mod.verify_checkout(abs_up, lock, require_git=os.path.lexists(os.path.join(abs_up, ".git")))
    if v_errs:
        return {"status": "INTEGRITY_FAILED", "exit_code": 4, "upstream_dir": abs_up, "verified_count": 0, "error": "; ".join(v_errs[:2])}
    return {"status": "OK", "exit_code": 0, "upstream_dir": abs_up, "verified_count": len(lock["files"])}


def _check_rda_readonly(rda_dir: str | None) -> dict[str, object]:
    return guard.probe_rda_readonly(rda_dir=rda_dir)


def resolve_upstream_target(upstream_dir: str | None) -> str:
    if upstream_dir is not None:
        if not upstream_dir.strip():
            raise ValueError("Invalid empty --upstream-dir")
        return upstream_dir
    if (env_raw := os.environ.get("ARS_UPSTREAM_DIR")) is not None and env_raw != "":
        if not env_raw.strip():
            raise ValueError("Invalid whitespace-only ARS_UPSTREAM_DIR")
        return env_raw
    return os.path.join(os.path.expanduser("~"), ".ars-upstream", "academic-research-skills")


def run_doctor(
    target: str | None = None, upstream_dir: str | None = None, rda_dir: str | None = None,
) -> dict[str, object]:
    """Run strictly read-only environment check without executing candidate plugin code."""
    target_abs = _validate_explicit_or_default(target, guard.default_plugin_target(), "--target")
    py_ok = sys.version_info >= (3, 12)
    git_bin = guard.find_trusted_executable("git", require_exe_on_win=True, check_reparse_on_win=True)
    agy_bin = _find_cli("agy")
    plugin_info = _check_plugin(target_abs)
    upstream_info = _check_upstream_installed_runtime(upstream_dir)
    rda_info = _check_rda_readonly(rda_dir)
    paper_cli = _find_cli("paper-search")
    zot_cli = _find_cli("zotero-cli", "ARS_ZOTERO_CLI", require_exe_on_win=True)
    ego_info = _check_ego_skills()
    mineru_set = _has_env_var("MINERU_API_TOKEN")

    next_steps: list[str] = []
    if not py_ok:
        next_steps.append("Install Python 3.12+ and re-run setup.")
    if not git_bin:
        next_steps.append("Install Git and ensure 'git' is on trusted PATH.")
    if plugin_info.get("control_base_ready") is False:
        gp = os.path.dirname(os.path.dirname(target_abs))
        next_steps.append(f"Initialize parent config directory '{gp}' (launch Antigravity once or create it) before installing.")
    if plugin_info["status"] == "not_installed":
        next_steps.append("Install plugin: python -I -B scripts/setup.py install --apply")
    elif plugin_info["status"] == "outdated":
        next_steps.append("Close Antigravity and upgrade: python -I -B scripts/setup.py install --apply --upgrade")
    elif plugin_info["status"] == "invalid":
        next_steps.append(f"Resolve invalid target installation ({plugin_info.get('error', 'unknown error')}) before upgrading.")
    if upstream_info["status"] != "OK":
        next_steps.append("Optional M2 methodology (CC-BY-NC 4.0 non-commercial): python -I -B scripts/setup.py install --apply --upgrade --sync-upstream")
    if not mineru_set:
        next_steps.append("Optional MinerU PDF parser: configure user env var MINERU_API_TOKEN (see README.md).")
    if not paper_cli:
        next_steps.append("Optional multi-source search: install paper-search-mcp (MIT) so 'paper-search' is on PATH.")
    if not zot_cli:
        next_steps.append("Optional local Zotero read: install zotero-mcp (use MIT zotero-cli only; never run 'zotero-cli plugin').")
    if ego_info["status"] != "ok":
        next_steps.append("Optional institutional PDF download/Zotero write: set up ego lite + ARS_EGO_SKILLS_DIR (see README.md).")
    if rda_info["status"] != "OK":
        next_steps.append("Optional figure drawing bridge: install research-drawing-assistant separately from its author.")

    core_ready = bool(py_ok and git_bin and plugin_info["status"] in ("ok", "outdated"))
    return {
        "mode": "doctor",
        "core_ready": core_ready,
        "core": {
            "python": {"ok": py_ok, "version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}", "executable": sys.executable},
            "git": {"ok": bool(git_bin), "path": git_bin or ""},
            "plugin": plugin_info,
            "agy_cli": {"ok": bool(agy_bin), "path": agy_bin or ""},
        },
        "optional": {
            "mineru_token": {"configured": mineru_set},
            "upstream_ars": upstream_info,
            "paper_search_cli": {"ok": bool(paper_cli), "path": paper_cli or ""},
            "zotero_cli": {"ok": bool(zot_cli), "path": zot_cli or ""},
            "ego_skills": ego_info,
            "rda_plugin": rda_info,
        },
        "next_steps": next_steps,
    }


def run_install(
    target: str | None = None, *, apply: bool = False, upgrade: bool = False,
    sync_upstream: bool = False, upstream_dir: str | None = None, repo_url: str | None = None,
) -> dict[str, object]:
    """Validate preflight, then preview or execute plugin deploy and optional upstream sync."""
    target_abs = _validate_explicit_or_default(target, guard.default_plugin_target(), "--target")
    deploy_mod.validate_target_safety(target_abs, os.path.abspath(_PLUGIN_SRC), os.path.abspath(_REPO_ROOT))
    repo_lock, lock_errs = _load_validated_repo_lock()
    if repo_lock is None:
        raise ValueError("Repository/plugin compliance lock check failed: " + "; ".join(lock_errs))

    eff_up_abs: str | None = None
    if sync_upstream:
        eff_up_raw = resolve_upstream_target(upstream_dir)
        eff_up_abs = sync_mod.resolve_and_validate_target(eff_up_raw, repo_lock, repo_root=_REPO_ROOT)
        if guard.paths_overlap(target_abs, eff_up_abs):
            raise ValueError(f"Upstream directory must not overlap plugin target: {eff_up_abs} vs {target_abs}")

    argv = ["--source", _PLUGIN_SRC, "--target", target_abs] + (["--apply"] if apply else []) + (["--upgrade"] if upgrade else [])
    out_buf, err_buf = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        dep_rc = deploy_mod.main(argv)
    dep_res: dict[str, object] = {
        "exit_code": dep_rc, "target": target_abs,
        "stdout": guard.scrub_secrets(out_buf.getvalue().strip()),
        "stderr": guard.scrub_secrets(err_buf.getvalue().strip()),
    }
    if dep_rc != 0:
        return {"mode": "apply" if apply else "dry-run", "exit_code": dep_rc, "deploy": dep_res, "upstream_sync": None, "doctor": None}

    sync_res: dict[str, object] | None = None
    if sync_upstream and eff_up_abs is not None:
        sync_res = sync_mod.run_sync(target=eff_up_abs, repo_url=repo_url, apply=apply, lock_data=repo_lock)
        if apply and int(sync_res["exit_code"]) == 0:
            v_errs = sync_mod.verify_checkout(eff_up_abs, repo_lock, require_git=True)
            if v_errs:
                sync_res = {**sync_res, "status": "VERIFY_FAILED", "exit_code": 4, "errors": v_errs}

    doctor = run_doctor(target=target_abs, upstream_dir=(eff_up_abs if sync_upstream else upstream_dir))
    if sync_res is not None and int(sync_res["exit_code"]) == 0 and eff_up_abs and not guard.is_same_path(eff_up_abs, os.path.join(os.path.expanduser("~"), ".ars-upstream", "academic-research-skills")):
        doctor["next_steps"].append(f"Set ARS_UPSTREAM_DIR to '{eff_up_abs}' so the installed plugin locates your custom upstream directory.")
    final_rc = int(sync_res["exit_code"]) if sync_res is not None else 0
    return {"mode": "apply" if apply else "dry-run", "exit_code": final_rc, "deploy": dep_res, "upstream_sync": sync_res, "doctor": doctor}


def _print_doctor(doc: dict[str, object]) -> None:
    core, opt = doc["core"], doc["optional"]
    print("=== Academic Research Suite Doctor ===")
    print(f"[{'OK' if core['python']['ok'] else 'FAIL'}] Python {core['python']['version']} ({core['python']['executable']})")
    print(f"[{'OK' if core['git']['ok'] else 'FAIL'}] Git ({core['git']['path'] or 'not found'})")
    p = core["plugin"]
    err_s = f" error={p['error']}" if p.get("error") else ""
    print(f"[{str(p['status']).upper()}] Plugin at {p['target']} (installed={p.get('installed_version') or '-'}, repo={p['repo_version']}){err_s}")
    print(f"[{'OK' if core['agy_cli']['ok'] else 'OPTIONAL'}] agy CLI ({core['agy_cli']['path'] or 'not found'})")
    print("--- Optional Modules (install on demand) ---")
    print(f"[{'OK' if opt['mineru_token']['configured'] else 'OPTIONAL'}] MinerU API token (MINERU_API_TOKEN)")
    up = opt["upstream_ars"]
    print(f"[{'OK' if up['status'] == 'OK' else 'OPTIONAL'}] M2 Upstream ARS ({up['status']}, {up['verified_count']}/42 at {up['upstream_dir']})")
    print(f"[{'OK' if opt['paper_search_cli']['ok'] else 'OPTIONAL'}] paper-search CLI ({opt['paper_search_cli']['path'] or 'not found'})")
    print(f"[{'OK' if opt['zotero_cli']['ok'] else 'OPTIONAL'}] zotero-cli ({opt['zotero_cli']['path'] or 'not found'})")
    ego, rda = opt["ego_skills"], opt["rda_plugin"]
    print(f"[{str(ego['status']).upper() if ego['status'] == 'ok' else 'OPTIONAL'}] ego-skills ({ego['status']} at {ego['dir']})")
    print(f"[{'OK' if rda['status'] == 'OK' else 'OPTIONAL'}] research-drawing-assistant ({rda['status']} at {rda['rda_dir']})")
    if doc["next_steps"]:
        print("--- Next Steps ---")
        for step in doc["next_steps"]:
            print(f"  - {step}")


def main(argv: list[str] | None = None) -> int:
    for st in (sys.stdout, sys.stderr):
        getattr(st, "reconfigure", lambda **_: None)(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="Cross-user setup and doctor CLI for academic-research-suite.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_doc = sub.add_parser("doctor", help="Check installed plugin and optional dependencies (read-only).")
    for opt in ("--target", "--upstream-dir", "--rda-dir"):
        p_doc.add_argument(opt, default=None)
    p_doc.add_argument("--require-installed", action="store_true")
    p_doc.add_argument("--json", action="store_true")
    p_ins = sub.add_parser("install", help="Preview or apply plugin install/upgrade (dry-run by default).")
    for opt in ("--target", "--upstream-dir"):
        p_ins.add_argument(opt, default=None)
    for flag in ("--apply", "--upgrade", "--sync-upstream", "--json"):
        p_ins.add_argument(flag, action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "doctor":
            doc = run_doctor(target=args.target, upstream_dir=args.upstream_dir, rda_dir=args.rda_dir)
            pstat = doc["core"]["plugin"]["status"]
            rc = 2 if pstat == "unsafe_path" else (1 if (not (doc["core"]["python"]["ok"] and doc["core"]["git"]["ok"]) or pstat == "invalid" or (args.require_installed and pstat != "ok")) else 0)
            print(json.dumps({**doc, "exit_code": rc}, ensure_ascii=True, indent=2)) if args.json else _print_doctor(doc)
            return rc
        res = run_install(target=args.target, apply=args.apply, upgrade=args.upgrade, sync_upstream=args.sync_upstream, upstream_dir=args.upstream_dir)
    except (ValueError, OSError, RuntimeError) as exc:
        msg = guard.scrub_secrets(str(exc))
        print(json.dumps({"status": "INPUT_ERROR", "exit_code": 2, "error": msg}, ensure_ascii=True, indent=2)) if getattr(args, "json", False) else print(f"ERROR: {msg}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, ensure_ascii=True, indent=2))
    else:
        dep = res["deploy"]
        if dep["stdout"]: print(dep["stdout"])
        if dep["stderr"]: print(dep["stderr"], file=sys.stderr)
        if (up := res["upstream_sync"]) is not None:
            print(f"[upstream:{up['status']}] {up['target']}")
            for err in up.get("errors", []): print(f"ERROR: {err}", file=sys.stderr)
        if not args.apply and res["exit_code"] == 0:
            print("Dry-run only. Re-run with --apply (and --upgrade for existing installs) to apply.")
        if res["doctor"] is not None:
            _print_doctor(res["doctor"])
    return int(res["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
