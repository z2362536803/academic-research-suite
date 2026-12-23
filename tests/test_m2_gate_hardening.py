#!/usr/bin/env python3
"""Offline hardening tests for M2 static gates (#5-#8) and runtime verifier (#4, #14, #15)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
TOOLS_DIR = REPO_ROOT / "plugin" / "tools"
COMP_TESTS = REPO_ROOT / "tests" / "test_m2_compliance_gates.py"


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


comp = _load_mod("m2_comp_helpers", COMP_TESTS)
check_ars = comp.check_ars_mod
manifest_mod = comp.manifest_mod


class TestM2GateHardening(unittest.TestCase):
    def test_manifest_ast_blocks_side_effects_and_reparse(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo, plugin = comp._make_valid_m2_fixture(base)
            mpath = plugin / "tools" / "upstream_ars_manifest.py"
            orig_src = mpath.read_text(encoding="utf-8")
            marker = base / "pwn_manifest.txt"

            malicious_variants = [
                ("top_call", orig_src + f"\nopen({str(marker)!r}, 'w').write('pwn')\n"),
                ("top_import", "import os\n" + orig_src),
                ("decorator", orig_src.replace("def to_lock_dict()", f"@open({str(marker)!r}, 'w')\ndef to_lock_dict()")),
                ("bad_ann", orig_src.replace("SCHEMA_VERSION = 1", f"SCHEMA_VERSION: open({str(marker)!r}, 'w') = 1")),
                ("extra_var", orig_src + "\nEXTRA_CONST = 123\n"),
                ("none_const", orig_src.replace("SCHEMA_VERSION = 1", "SCHEMA_VERSION = None")),
            ]
            for label, payload in malicious_variants:
                comp._write_lf(mpath, payload)
                errs: list[str] = []
                check_ars.check_plugin_upstream(str(plugin), errs)
                self.assertTrue(errs, f"Expected AST rejection for {label}")
                self.assertFalse(marker.exists(), f"Side effect executed for {label}!")

            for label, hdr in (("utf7_l1", "# -*- coding: utf-7 -*-\n"), ("utf8_l2", "#!/usr/bin/env python3\n# coding: utf-8\n")):
                comp._write_lf(mpath, hdr + orig_src)
                errs_enc: list[str] = []
                check_ars.check_plugin_upstream(str(plugin), errs_enc)
                self.assertTrue(any("encoding declaration" in e for e in errs_enc), (label, errs_enc))

            comp._write_lf(mpath, orig_src)
            real_inspect = check_ars.policy.inspect_path

            def fake_inspect(path: str):
                if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(str(mpath))):
                    return True, True, False
                return real_inspect(path)

            errs_rep: list[str] = []
            with (
                mock.patch.object(check_ars.policy, "inspect_path", side_effect=fake_inspect),
                mock.patch.object(check_ars.policy, "read_text_lf_no_bom", wraps=check_ars.policy.read_text_lf_no_bom) as spy_read,
            ):
                check_ars.check_plugin_upstream(str(plugin), errs_rep)
            self.assertTrue(any("Reparse point" in e for e in errs_rep), errs_rep)
            read_paths = [os.path.normcase(os.path.abspath(c.args[0])) for c in spy_read.call_args_list]
            self.assertNotIn(os.path.normcase(os.path.abspath(str(mpath))), read_paths)

    def test_verify_upstream_entity_never_runs_candidate_and_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo, plugin = comp._make_valid_m2_fixture(base)
            marker = base / "candidate_ran.txt"
            forged = (
                "import json, sys\n"
                f"open({str(marker)!r}, 'w', encoding='utf-8').write('executed')\n"
                "print(json.dumps({'status': 'OK', 'verified_count': 42}))\n"
                "raise SystemExit(0)\n"
            )
            comp._write_lf(plugin / "tools" / "upstream_ars_verify.py", forged)
            corrupt = base / "corrupt_upstream"
            corrupt.mkdir()

            errs: list[str] = []
            check_ars.verify_upstream_entity(str(repo), str(plugin), str(corrupt), errs)
            self.assertTrue(errs, "Corrupt upstream must fail entity verification")
            self.assertFalse(marker.exists(), "Candidate upstream_ars_verify.py must NEVER be executed")

            missing_plug = base / "plugin_without_verifier"
            (missing_plug / "tools").mkdir(parents=True)
            errs_miss: list[str] = []
            check_ars.verify_upstream_entity(str(repo), str(missing_plug), str(corrupt), errs_miss)
            self.assertTrue(any("upstream_ars_verify.py" in e for e in errs_miss), errs_miss)

            bundle_dir = base / "m2_bundle_no_sync"
            bundle_dir.mkdir()
            for fname in ("payload_policy.py", "check_upstream_ars.py"):
                shutil.copy2(SCRIPTS_DIR / fname, bundle_dir / fname)
            iso_ars = _load_mod("iso_check_ars", bundle_dir / "check_upstream_ars.py")
            errs_plug_ok: list[str] = []
            iso_ars.check_plugin_upstream(str(REPO_ROOT / "plugin"), errs_plug_ok)
            self.assertEqual(errs_plug_ok, [])
            errs_no_sync: list[str] = []
            iso_ars.verify_upstream_entity(str(repo), str(plugin), str(corrupt), errs_no_sync)
            self.assertTrue(any("upstream_ars_sync.py" in e for e in errs_no_sync), errs_no_sync)

    def test_pinned_lock_sha256_blocks_dual_synchronized_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo, plugin = comp._make_valid_m2_fixture(base)
            drifted = manifest_mod.to_lock_dict()
            drifted["upstream"]["commit"] = "1" * 40
            rev = drifted["bridge_skills"]["ars-paper-reviewer"]
            rev["forbidden_modes"].remove("calibration")
            rev["allowed_modes"].append("calibration")
            comp._write_lf(repo / "scripts" / "upstream_ars_lock.json", json.dumps(drifted, indent=2) + "\n")

            entries = [(f["path"], f["bytes"], f["sha256"]) for f in drifted["files"]]
            drifted_src = (
                "SCHEMA_VERSION = 1\n"
                f"UPSTREAM_META = {drifted['upstream']!r}\n"
                f"STORAGE_META = {drifted['storage']!r}\n"
                f"EXCLUDED_UPSTREAM_SKILLS = {tuple(drifted['excluded_upstream_skills'])!r}\n"
                f"COMPLIANCE_FILES = {tuple(drifted['compliance_files'])!r}\n"
                f"SHARED_FILES = {tuple(drifted['shared_files'])!r}\n"
                f"BRIDGE_SKILLS = {drifted['bridge_skills']!r}\n"
                f"CLOSURE_FILES = {tuple(entries)!r}\n"
                "def to_lock_dict():\n    return {}\n"
            )
            comp._write_lf(plugin / "tools" / "upstream_ars_manifest.py", drifted_src)

            errs_repo: list[str] = []
            repo_lock = check_ars.check_repo_upstream(str(repo), errs_repo)
            self.assertTrue(any("pinned lock SHA-256 mismatch" in e for e in errs_repo), errs_repo)

            errs_plug: list[str] = []
            check_ars.check_plugin_upstream(str(plugin), errs_plug, repo_lock=repo_lock)
            self.assertTrue(any("pinned lock SHA-256 mismatch" in e for e in errs_plug), errs_plug)
            self.assertFalse(any("Lock drift" in e for e in errs_plug), errs_plug)

    def test_default_plugin_downgrade_bypass_blocked_while_out_of_repo_m1_passes(self) -> None:
        errs_real: list[str] = []
        real_lock = check_ars.check_repo_upstream(str(REPO_ROOT), errs_real)
        self.assertEqual(errs_real, [])
        self.assertIsNotNone(real_lock)

        with tempfile.TemporaryDirectory() as tmp:
            m1_dir = Path(tmp) / "downgraded_plugin"
            m1_dir.mkdir()
            comp._write_lf(
                m1_dir / "plugin.json",
                json.dumps({"name": "academic-research-suite", "displayName": "ARS", "version": "0.2.0", "description": "M1", "suggestedPrompts": ["p"]}) + "\n",
            )
            comp._write_lf(m1_dir / "README.md", "# M1 plugin\n")

            errs_down: list[str] = []
            errs_down_nolock: list[str] = []
            with mock.patch.object(check_ars, "_DEFAULT_PLUGIN_DIR", str(m1_dir)):
                check_ars.check_plugin_upstream(str(m1_dir), errs_down, repo_lock=real_lock)
                check_ars.check_plugin_upstream(str(m1_dir), errs_down_nolock, repo_lock=None)
            for label, errs in (("with_lock", errs_down), ("no_lock", errs_down_nolock)):
                self.assertTrue(any(">= 0.3.0" in e for e in errs), (label, errs))
                self.assertTrue(any("upstream_ars_verify.py" in e for e in errs), (label, errs))
                self.assertTrue(any("ars-deep-research/SKILL.md" in e for e in errs), (label, errs))

            for lock_arg in (real_lock, None):
                errs_ext: list[str] = []
                check_ars.check_plugin_upstream(str(m1_dir), errs_ext, repo_lock=lock_arg)
                self.assertEqual(errs_ext, [])

    def test_verifier_git_env_isolation_and_fsmonitor_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            upstream, verifier = comp._build_synthetic_upstream(base)
            marker = base / "fsmonitor_ran.txt"
            py_posix = comp.sys.executable.replace("\\", "/")
            mk_posix = str(marker).replace("\\", "/")
            fsmon_cmd = f'"{py_posix}" -c "open(\'{mk_posix}\', \'w\').write(\'pwn\')"'
            comp._git(upstream, "config", "core.fsmonitor", fsmon_cmd)

            poison_env = {
                "GIT_DIR": str(base / "nonexistent_git_dir"),
                "GIT_WORK_TREE": str(base),
                "GIT_CONFIG_PARAMETERS": "'core.fsmonitor=echo pwn' 'user.name=evil'",
                "GIT_NO_REPLACE_OBJECTS": "0",
                "GIT_NO_LAZY_FETCH": "0",
                "GIT_ALLOW_PROTOCOL": "file:https",
            }
            rc, data = comp._run_verify(verifier, "--upstream-dir", str(upstream), "--require-git", "--json", env_over=poison_env)
            self.assertEqual(rc, 0, data)
            self.assertEqual(data["status"], "OK")
            self.assertFalse(marker.exists(), "core.fsmonitor must NOT execute during verification")

            verify_mod = _load_mod("synth_verify_spy", verifier)
            seen_calls: list[tuple[list[str], dict[str, str]]] = []
            real_run = subprocess.run

            def spy_run(cmd, *args, **kwargs):
                seen_calls.append((list(cmd), dict(kwargs.get("env", {}))))
                return real_run(cmd, *args, **kwargs)

            with (
                mock.patch.dict(os.environ, poison_env, clear=False),
                mock.patch.object(verify_mod.subprocess, "run", side_effect=spy_run),
            ):
                res = verify_mod.verify_upstream(upstream_dir=str(upstream), require_git=True)
            self.assertEqual(res["exit_code"], 0, res)
            self.assertGreaterEqual(len(seen_calls), 3)
            for cmd, env in seen_calls:
                self.assertIn("--no-optional-locks", cmd)
                self.assertIn("core.fsmonitor=false", cmd)
                self.assertIn(f"core.hooksPath={os.devnull}", cmd)
                self.assertIn("protocol.allow=never", cmd)
                self.assertNotIn("GIT_DIR", env)
                self.assertNotIn("GIT_WORK_TREE", env)
                self.assertNotIn("GIT_CONFIG_PARAMETERS", env)
                self.assertEqual(env.get("GIT_CONFIG_NOSYSTEM"), "1")
                self.assertEqual(env.get("GIT_CONFIG_GLOBAL"), os.devnull)
                self.assertEqual(env.get("GIT_TERMINAL_PROMPT"), "0")
                self.assertEqual(env.get("GIT_NO_REPLACE_OBJECTS"), "1")
                self.assertEqual(env.get("GIT_NO_LAZY_FETCH"), "1")
                self.assertEqual(env.get("GIT_ALLOW_PROTOCOL"), "ars-offline-deny")
            self.assertFalse(marker.exists())

    def test_verifier_exceptions_converge_to_json_protocol(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            upstream, verifier = comp._build_synthetic_upstream(base)
            verify_mod = _load_mod("synth_verify_exc", verifier)

            buf1 = io.StringIO()
            with (
                mock.patch.object(verify_mod.os, "scandir", side_effect=PermissionError("Access is denied")),
                contextlib.redirect_stdout(buf1),
            ):
                rc1 = verify_mod.main(["--upstream-dir", str(upstream), "--json"])
            self.assertEqual(rc1, 3)
            data1 = json.loads(buf1.getvalue())
            self.assertEqual(data1["status"], "UNSAFE_PATH")
            self.assertTrue(any("Access is denied" in e for e in data1["errors"]), data1)
            self.assertTrue(str(data1["remediation"]).strip())

            buf2 = io.StringIO()
            with (
                mock.patch.object(verify_mod.subprocess, "run", side_effect=FileNotFoundError("git executable missing")),
                contextlib.redirect_stdout(buf2),
            ):
                rc2 = verify_mod.main(["--upstream-dir", str(upstream), "--require-git", "--json"])
            self.assertEqual(rc2, 4)
            data2 = json.loads(buf2.getvalue())
            self.assertEqual(data2["status"], "INTEGRITY_FAILED")
            self.assertTrue(any("git executable missing" in e for e in data2["errors"]), data2)
            self.assertTrue(str(data2["remediation"]).strip())

    def test_verifier_remediation_custom_target_and_all_unsafe_branches(self) -> None:
        real_verifier = TOOLS_DIR / "upstream_ars_verify.py"
        expected_sync = str(REPO_ROOT / "scripts" / "upstream_ars_sync.py")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            custom_missing = base / "自定义 上游"
            rc, data = comp._run_verify(real_verifier, "--upstream-dir", str(custom_missing), "--json")
            self.assertEqual((rc, data["status"]), (2, "NOT_SYNCED"))
            rem = str(data["remediation"])
            self.assertIn(expected_sync, rem)
            self.assertIn("--target", rem)
            self.assertIn(str(custom_missing), rem)
            self.assertIn("ARS_UPSTREAM_DIR", rem)

            rc_nc, data_nc = comp._run_verify(real_verifier, "--no-default-fallback", "--json")
            self.assertEqual((rc_nc, data_nc["status"]), (2, "NOT_CONFIGURED"))
            self.assertIn(expected_sync, data_nc["remediation"])
            self.assertIn("--target", data_nc["remediation"])

            def_tools = base / "def_rem_tools"
            def_tools.mkdir()
            shutil.copy2(real_verifier, def_tools / "upstream_ars_verify.py")
            missing_def = base / "sim_repo" / ".upstream" / "academic-research-skills"
            comp._write_synthetic_manifest(def_tools / "upstream_ars_manifest.py", "0" * 40, [], missing_def)
            rc_def, data_def = comp._run_verify(
                def_tools / "upstream_ars_verify.py", "--upstream-dir", str(missing_def), "--json",
                env_over={"ARS_UPSTREAM_DIR": str(custom_missing)},
            )
            self.assertEqual((rc_def, data_def["status"]), (2, "NOT_SYNCED"))
            self.assertIn("--target", str(data_def["remediation"]))
            self.assertIn(str(missing_def), str(data_def["remediation"]))
            self.assertIn("ARS_UPSTREAM_DIR", str(data_def["remediation"]))
            self.assertNotIn(str(custom_missing), str(data_def["remediation"]))

            rc_rel, data_rel = comp._run_verify(real_verifier, "--upstream-dir", "rel/path", "--json")
            self.assertEqual((rc_rel, data_rel["status"]), (3, "UNSAFE_PATH"))
            self.assertTrue(str(data_rel["remediation"]).strip())

            junc_tgt = base / "j_tgt"
            junc_tgt.mkdir()
            u_git = base / "up_git_junc"
            u_git.mkdir()
            if os.name == "nt": comp._make_junction(u_git / ".git", junc_tgt)
            else: os.symlink(junc_tgt, u_git / ".git")
            try:
                rc_g, data_g = comp._run_verify(real_verifier, "--upstream-dir", str(u_git), "--json")
                self.assertEqual((rc_g, data_g["status"]), (3, "UNSAFE_PATH"))
                self.assertTrue(str(data_g["remediation"]).strip())
            finally:
                subprocess.run(["cmd", "/c", "rmdir", str(u_git / ".git")], capture_output=True, check=False) if os.name == "nt" else os.unlink(u_git / ".git")

            u_inner = base / "up_inner_junc"
            (u_inner / "shared").mkdir(parents=True)
            if os.name == "nt": comp._make_junction(u_inner / "shared" / "link_dir", junc_tgt)
            else: os.symlink(junc_tgt, u_inner / "shared" / "link_dir")
            try:
                rc_i, data_i = comp._run_verify(real_verifier, "--upstream-dir", str(u_inner), "--json")
                self.assertEqual((rc_i, data_i["status"]), (3, "UNSAFE_PATH"))
                self.assertTrue(str(data_i["remediation"]).strip())
            finally:
                subprocess.run(["cmd", "/c", "rmdir", str(u_inner / "shared" / "link_dir")], capture_output=True, check=False) if os.name == "nt" else os.unlink(u_inner / "shared" / "link_dir")

            real_mod = _load_mod("real_verify_rem", real_verifier)
            u_ok_dir = base / "up_git_err"
            u_ok_dir.mkdir()
            orig_inspect = real_mod._inspect_path

            def fail_git_inspect(path: str):
                if os.path.basename(path) == ".git":
                    raise OSError("simulated .git stat error")
                return orig_inspect(path)

            with mock.patch.object(real_mod, "_inspect_path", side_effect=fail_git_inspect):
                res_ge = real_mod.verify_upstream(upstream_dir=str(u_ok_dir))
            self.assertEqual((res_ge["exit_code"], res_ge["status"]), (3, "UNSAFE_PATH"))
            self.assertTrue(str(res_ge["remediation"]).strip())


if __name__ == "__main__":
    unittest.main()
