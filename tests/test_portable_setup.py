#!/usr/bin/env python3
"""Offline tests for cross-user portability, path_guard, setup.py, and Round 1/2 fixes."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
PLUGIN_DIR = REPO_ROOT / "plugin"
SETUP_SCRIPT = SCRIPTS_DIR / "setup.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard_mod = _load("test_port_guard", SCRIPTS_DIR / "path_guard.py")
setup_mod = _load("test_port_setup", SETUP_SCRIPT)
deploy_mod = _load("test_port_deploy", SCRIPTS_DIR / "deploy_plugin.py")
sync_mod = _load("test_port_sync", SCRIPTS_DIR / "upstream_ars_sync.py")
sync_helpers = _load("test_port_sync_helpers", REPO_ROOT / "tests" / "test_m2_upstream_sync.py")
citation_mod = _load("test_port_citation", PLUGIN_DIR / "tools" / "citation_gate.py")
rda_mod = _load("test_port_rda", PLUGIN_DIR / "tools" / "rda_bridge_probe.py")
verify_mod = _load("test_port_verify", PLUGIN_DIR / "tools" / "upstream_ars_verify.py")


def _run_py(script: Path, *args: str, cwd: Path | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-B", str(script), *args],
        cwd=str(cwd) if cwd else None, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )


class TestPortabilityAndHardening(unittest.TestCase):
    def test_no_machine_specific_paths_in_distributable_files(self) -> None:
        forbidden = ("C:\\Users\\Administrator", "D:\\multiple-academic", "/Users/Administrator")
        roots = [PLUGIN_DIR, SCRIPTS_DIR, REPO_ROOT / "README.md", REPO_ROOT / "THIRD_PARTY.md"]
        for item in roots:
            files = [item] if item.is_file() else [p for p in item.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
            for fpath in files:
                text = fpath.read_text(encoding="utf-8")
                rel = fpath.relative_to(REPO_ROOT).as_posix()
                for marker in forbidden:
                    self.assertNotIn(marker, text, f"Machine-specific path {marker!r} found in {rel}")

    def test_p0_1_no_cwd_exec_hijack_and_skip_zotero_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cwd_dir, trusted_bin = base / "untrusted_cwd", base / "trusted_bin"
            cwd_dir.mkdir(); trusted_bin.mkdir()
            exe_name = "zotero-cli.exe" if os.name == "nt" else "zotero-cli"
            evil_cwd = cwd_dir / exe_name
            evil_cwd.write_bytes(b"MZ")
            if os.name != "nt": os.chmod(evil_cwd, 0o755)

            orig_cwd = os.getcwd()
            try:
                os.chdir(cwd_dir)
                clean_env = {"PATH": str(trusted_bin) + os.pathsep + "." + os.pathsep + ""}
                with mock.patch.dict(os.environ, clean_env, clear=True):
                    resolved = citation_mod._resolve_zotero_cli(None)
                    self.assertNotEqual(os.path.normcase(resolved), os.path.normcase(str(evil_cwd)))
                    self.assertEqual(os.path.normcase(resolved), os.path.normcase(citation_mod.DEFAULT_ZOTERO_CLI))
                    self.assertIsNone(guard_mod.find_trusted_executable("zotero-cli", env=clean_env))
                good_cli = trusted_bin / exe_name
                good_cli.write_bytes(b"MZ")
                if os.name != "nt": os.chmod(good_cli, 0o755)
                with mock.patch.dict(os.environ, clean_env, clear=True):
                    self.assertEqual(os.path.normcase(citation_mod._resolve_zotero_cli(None)), os.path.normcase(str(good_cli)))
            finally:
                os.chdir(orig_cwd)

            # --skip-zotero ignores invalid ARS_ZOTERO_CLI yet STILL refuses overwriting DEFAULT_ZOTERO_CLI.
            draft = base / "d.md"
            draft.write_text("## References\n\n[1] Doe (2024). Title. doi:10.1000/a.1\n", encoding="utf-8")
            for bad_env in (r"C:\bad\zotero.bat", r"\\server\share\zotero.exe"):
                with mock.patch.dict(os.environ, {"ARS_ZOTERO_CLI": bad_env}, clear=False):
                    self.assertEqual(citation_mod.verify_manuscript(str(draft), skip_zotero=True, online=False)["zotero_status"], "skipped")
            fake_def_zot = base / "def_zotero.exe"
            fake_def_zot.write_bytes(b"MZ")
            with mock.patch.object(citation_mod, "DEFAULT_ZOTERO_CLI", str(fake_def_zot)):
                with self.assertRaises(citation_mod.GateInputError):
                    citation_mod.verify_manuscript(str(draft), skip_zotero=True, out_path=str(fake_def_zot))

    def test_p1_6_mineru_token_stripped_from_all_child_envs_and_scrubbed(self) -> None:
        sentinel = "mineru_super_secret_token_7741"
        git_env = sync_mod.git_ops.build_isolated_git_env({"PATH": os.environ.get("PATH", ""), "MINERU_API_TOKEN": sentinel, "mineru_api_token": sentinel})
        self.assertFalse(any(k.upper() == "MINERU_API_TOKEN" for k in git_env))

        with mock.patch.dict(os.environ, {"MINERU_API_TOKEN": sentinel}, clear=False):
            fake_proc = subprocess.CompletedProcess(["git"], 1, stdout=b"", stderr=f"fatal: {sentinel}".encode("utf-8"))
            self.assertNotIn(sentinel, sync_mod.git_ops.format_git_error(fake_proc, "git fetch"))
            self.assertNotIn(sentinel, guard_mod.scrub_secrets(f"origin https://u:{sentinel}@example.com/r.git"))
            bad_flag = sync_mod.run_sync(target=f"rel/{sentinel}", repo_url=f"https://u:{sentinel}@example.com/r.git", apply=True, verify_only=True)
            self.assertNotIn(sentinel, json.dumps(bad_flag))
            ver_bad = verify_mod.verify_upstream(upstream_dir=f"rel/{sentinel}")
            self.assertNotIn(sentinel, json.dumps(ver_bad))
            with tempfile.TemporaryDirectory() as d_tmp:
                file_t = Path(d_tmp) / sentinel
                file_t.write_text("x", encoding="utf-8")
                res_file = sync_mod.run_sync(target=str(file_t), env={})
                self.assertNotIn(sentinel, json.dumps(res_file))
                with mock.patch.object(verify_mod, "_scan_worktree", return_value=(set(), set(), f"Invalid entry: {sentinel}")):
                    res_scan = verify_mod.verify_upstream(upstream_dir=d_tmp)
                self.assertNotIn(sentinel, json.dumps(res_scan))

            seen_g_envs: list[dict[str, str]] = []
            with mock.patch("subprocess.run", side_effect=lambda cmd, env=None, **kw: (seen_g_envs.append(dict(env or {})), fake_proc)[1]):
                rc_ls, _, err_ls = guard_mod.run_git_ls_files(str(REPO_ROOT))
            self.assertEqual(rc_ls, 1)
            self.assertNotIn(sentinel, err_ls)
            self.assertTrue(seen_g_envs and not any(k.upper() == "MINERU_API_TOKEN" for k in seen_g_envs[0]))

            seen_v_envs: list[dict[str, str]] = []
            with mock.patch.object(verify_mod.subprocess, "run", side_effect=lambda cmd, env=None, **kw: (seen_v_envs.append(dict(env or {})), fake_proc)[1]):
                v_errs = verify_mod._verify_git_state(str(REPO_ROOT), "0" * 40, b"")
            self.assertTrue(seen_v_envs and not any(k.upper() == "MINERU_API_TOKEN" for k in seen_v_envs[0]))
            self.assertFalse(any(sentinel in e for e in v_errs))

            with tempfile.TemporaryDirectory() as tmp:
                fake_zot = Path(tmp) / ("zotero-cli.exe" if os.name == "nt" else "zotero-cli")
                fake_zot.write_bytes(b"MZ")
                if os.name != "nt": os.chmod(fake_zot, 0o755)
                seen_z_envs: list[dict[str, str]] = []
                ok_proc = subprocess.CompletedProcess([], 0, stdout='{"ok":true,"data":{"items":[]}}', stderr="")
                with mock.patch.object(citation_mod.subprocess, "run", side_effect=lambda cmd, env=None, **kw: (seen_z_envs.append(dict(env or {})), ok_proc)[1]):
                    citation_mod._query_zotero_local({"doi": "10.1000/x"}, str(fake_zot), 5.0)
                self.assertTrue(seen_z_envs and not any(k.upper() == "MINERU_API_TOKEN" for k in seen_z_envs[0]))

    def test_default_profile_install_succeeds_alongside_rda_and_blocks_protected_zones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # Round 2 critical regression test: default target in simulated profile MUST succeed even with sibling RDA dir.
            sim_home = base / "alice_home"
            (sim_home / ".gemini" / "config" / "plugins" / "research-drawing-assistant").mkdir(parents=True)
            env_sim = {**os.environ, "USERPROFILE": str(sim_home), "HOME": str(sim_home)}
            env_sim.pop("ARS_RDA_PLUGIN_DIR", None)
            env_sim.pop("ARS_EGO_SKILLS_DIR", None)
            p_dry = _run_py(SETUP_SCRIPT, "install", "--json", env=env_sim)
            self.assertEqual(p_dry.returncode, 0, p_dry.stdout + p_dry.stderr)
            p_apply = _run_py(SETUP_SCRIPT, "install", "--apply", "--json", env=env_sim)
            self.assertEqual(p_apply.returncode, 0, p_apply.stdout + p_apply.stderr)
            self.assertTrue((sim_home / ".gemini" / "config" / "plugins" / "academic-research-suite" / "plugin.json").is_file())

            # Invalid relative USERPROFILE converges to structured JSON (no import-time traceback).
            env_bad_home = {**os.environ, "USERPROFILE": "relative_home", "HOME": "relative_home"}
            p_bh = _run_py(SCRIPTS_DIR / "upstream_ars_sync.py", "--target", str(base / "up_bh"), "--json", env=env_bad_home)
            self.assertEqual(p_bh.returncode, 3, p_bh.stderr)
            self.assertEqual(json.loads(p_bh.stdout)["status"], "UNSAFE_PATH")

            # Empty/blank target fails closed; protected zones & regular-file overrides rejected.
            with mock.patch.object(deploy_mod, "main", side_effect=AssertionError("must not invoke deploy on empty target")):
                for empty in ("", "   "):
                    with self.assertRaises(ValueError): setup_mod.run_install(target=empty, apply=False)
                    with self.assertRaises(ValueError): setup_mod.run_doctor(target=empty)

            home = Path(os.path.expanduser("~"))
            custom_rda, custom_ego = str(base / "my_rda"), str(base / "my_ego")
            with mock.patch.dict(os.environ, {"ARS_RDA_PLUGIN_DIR": custom_rda, "ARS_EGO_SKILLS_DIR": custom_ego}, clear=False):
                for bad_tgt in (
                    str(home / "Zotero" / "ars"), os.path.join(custom_ego, "ars"),
                    os.path.join(custom_rda, "ars"), str(home / ".gemini" / "config" / "plugins" / "other"),
                ):
                    with self.assertRaises(ValueError, msg=bad_tgt):
                        deploy_mod.validate_target_safety(bad_tgt, str(PLUGIN_DIR), str(REPO_ROOT))

            reg_file = base / "not_a_dir.txt"
            reg_file.write_text("x", encoding="utf-8")
            lock = sync_mod.load_lock_data()
            for bad_val in ("relative/ego", r"\rooted_only", "D:\\" if os.name == "nt" else "/", str(reg_file)):
                with self.assertRaises(ValueError, msg=bad_val):
                    sync_mod.resolve_and_validate_target(str(base / "ok_up"), lock, repo_root=str(REPO_ROOT), env={"ARS_EGO_SKILLS_DIR": bad_val})

            tgt = base / "custom_plugins" / "academic-research-suite"
            with self.assertRaises(ValueError):
                setup_mod.run_install(target=str(tgt), apply=False, sync_upstream=True, upstream_dir=str(tgt / "references"))
            self.assertFalse(tgt.exists())

            fresh_tgt = base / "nonexistent_gp" / "plugins" / "academic-research-suite"
            self.assertNotEqual(_run_py(SCRIPTS_DIR / "deploy_plugin.py", "--source", str(PLUGIN_DIR), "--target", str(fresh_tgt)).returncode, 0)

    def test_setup_lock_remediation_doctor_and_gbk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tgt = base / "p" / "academic-research-suite"
            with (
                mock.patch.object(setup_mod.deploy_mod, "main", return_value=1),
                mock.patch.object(setup_mod, "run_doctor", side_effect=AssertionError("doctor must not run after failed deploy")),
            ):
                fail_res = setup_mod.run_install(target=str(tgt), apply=False)
            self.assertEqual((fail_res["exit_code"], fail_res["doctor"]), (1, None))
            self.assertEqual((sync_mod.run_sync(target=str(base / "up"), lock_data={})["status"]), "ERROR")

            # Unrelated name or missing version -> invalid (not outdated/core_ready).
            for slug, meta in (("foreign", {"name": "other-plugin", "version": "1.0.0"}), ("no_ver", {"name": "academic-research-suite", "version": ""})):
                d = base / slug / "academic-research-suite"
                d.mkdir(parents=True)
                (d / "plugin.json").write_text(json.dumps(meta) + "\n", encoding="utf-8")
                doc = setup_mod.run_doctor(target=str(d), upstream_dir=str(base / "no_up"), rda_dir=str(base / "no_rda"))
                self.assertEqual(doc["core"]["plugin"]["status"], "invalid", slug)
                self.assertFalse(doc["core_ready"], slug)

            # Installed verifier emits <TRUSTED_REPO_ROOT> remediation (never relative) and escapes typographic apostrophe.
            installed = base / "inst" / "academic-research-suite"
            self.assertEqual(_run_py(SCRIPTS_DIR / "deploy_plugin.py", "--source", str(PLUGIN_DIR), "--target", str(installed), "--apply").returncode, 0)
            fake_home = base / "O\u2019Neill"
            fake_home.mkdir()
            env = {k: v for k, v in os.environ.items() if k != "ARS_UPSTREAM_DIR"}
            env.update({"USERPROFILE": str(fake_home), "HOME": str(fake_home)})
            p_ver = _run_py(installed / "tools" / "upstream_ars_verify.py", "--skill", "ars-deep-research", "--json", cwd=base, env=env)
            self.assertEqual(p_ver.returncode, 2, p_ver.stderr)
            vdata = json.loads(p_ver.stdout)
            self.assertIn("'<TRUSTED_REPO_ROOT>", vdata["remediation"])
            self.assertNotIn("& '", vdata["remediation"])
            self.assertIn("O\u2019\u2019Neill", verify_mod._ps_quote("O\u2019Neill"))

            # Real GBK stream test (independent of PYTHONIOENCODING under -I).
            rda_helpers = _load("test_port_rda_helpers", REPO_ROOT / "tests" / "test_rda_figure_bridge.py")
            rda_dir = base / "research-drawing-assistant"
            rda_helpers._make_synthetic_rda(rda_dir)
            gbk_buf = io.TextIOWrapper(io.BytesIO(), encoding="gbk", errors="strict")
            with contextlib.redirect_stdout(gbk_buf):
                rc_r = rda_mod.main(["probe", "--rda-dir", str(rda_dir), "--json"])
            gbk_buf.flush()
            self.assertEqual(rc_r, 0)
            self.assertEqual(json.loads(gbk_buf.buffer.getvalue().decode("ascii"))["author"], "AI科研葛师兄")

            # End-to-end isolated install + offline bare sync + post-sync verification failure propagation.
            bare, test_lock, _ = sync_helpers._create_temp_bare_repo(str(base / "remote"), sync_mod.load_lock_data())
            custom_up = base / "custom_up" / "ars"
            with mock.patch.object(setup_mod, "_load_validated_repo_lock", return_value=(test_lock, [])):
                res_ok = setup_mod.run_install(target=str(tgt), apply=True, upgrade=True, sync_upstream=True, upstream_dir=str(custom_up), repo_url=bare)
                self.assertEqual((res_ok["exit_code"], res_ok["upstream_sync"]["status"]), (0, "APPLIED"))
                self.assertTrue(any("ARS_UPSTREAM_DIR" in s for s in res_ok["doctor"]["next_steps"]))

                fake_ok_sync = {"status": "APPLIED", "exit_code": 0, "target": str(custom_up), "errors": []}
                with (
                    mock.patch.object(setup_mod.sync_mod, "run_sync", return_value=fake_ok_sync),
                    mock.patch.object(setup_mod.sync_mod, "verify_checkout", return_value=["tampered post-sync"]),
                ):
                    res_bad = setup_mod.run_install(target=str(tgt), apply=True, upgrade=True, sync_upstream=True, upstream_dir=str(custom_up), repo_url=bare)
                self.assertEqual((res_bad["exit_code"], res_bad["upstream_sync"]["status"]), (4, "VERIFY_FAILED"))


if __name__ == "__main__":
    unittest.main()
