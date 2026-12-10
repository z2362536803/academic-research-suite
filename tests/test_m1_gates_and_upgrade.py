#!/usr/bin/env python3
"""Unit tests for M1 gates (payload_policy, check_gates) and atomic upgrade."""

from __future__ import annotations

import contextlib
import ctypes
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS_DIR = REPO_ROOT / "scripts"
CHECK_GATES = SCRIPTS_DIR / "check_gates.py"
DEPLOY_PLUGIN = SCRIPTS_DIR / "deploy_plugin.py"
M0_TESTS = REPO_ROOT / "tests" / "test_m0_gates_and_deploy.py"


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m0 = _load_mod("test_m0_helpers", M0_TESTS)


def run_py(script: Path, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-B", str(script), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )


def make_m1_plugin(pdir: Path, version: str = "0.2.0") -> None:
    m0.make_valid_plugin(pdir)
    meta = m0.valid_plugin_dict()
    meta["version"] = version
    m0.write_utf8(pdir / "plugin.json", json.dumps(meta, indent=2) + "\n")
    m0.write_utf8(pdir / "tools" / "mineru_cloud.py", "def run() -> int:\n    return 0\n")
    m0.write_utf8(
        pdir / "skills" / "ego-zotero-connector" / "SKILL.md",
        '---\nname: ego-zotero-connector\ndescription: "Write via connector."\n---\n\n# Guide\n',
    )
    m0.write_utf8(
        pdir / "skills" / "ego-zotero-connector" / "references" / "setup-guide.md",
        "# Setup\n\nLocal Zotero only.\n",
    )


class TestM1Gates(unittest.TestCase):
    def test_m1_whitelist_valid_and_negative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            good = base / "good_m1"
            make_m1_plugin(good)
            ok = run_py(CHECK_GATES, "--plugin-dir", str(good))
            self.assertEqual(ok.returncode, 0, ok.stderr)

            bad_cases = [
                ("orphan_ref", lambda p: m0.write_utf8(p / "skills" / "orphan" / "references" / "doc.md", "# orphan\n")),
                ("junk_tool", lambda p: m0.write_utf8(p / "tools" / "utils.py", "x = 1\n")),
                ("bad_ref_space", lambda p: m0.write_utf8(p / "skills" / "research-workflow" / "references" / "Bad Name.md", "# x\n")),
                ("reserved_ref", lambda p: m0.write_utf8(p / "skills" / "research-workflow" / "references" / "con.md", "# x\n")),
                ("extra_empty_dir", lambda p: (p / "skills" / "research-workflow" / "references").mkdir(parents=True)),
            ]
            for label, mutate in bad_cases:
                pdir = base / f"bad_{label}"
                make_m1_plugin(pdir)
                mutate(pdir)
                proc = run_py(CHECK_GATES, "--plugin-dir", str(pdir))
                self.assertNotEqual(proc.returncode, 0, label)

    def test_crlf_nul_secret_and_compile_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            r_crlf = base / "r_crlf"
            m0.make_valid_repo(r_crlf)
            (r_crlf / "README.txt").write_bytes(b"hello\r\nworld\r\n")
            p_crlf = run_py(CHECK_GATES, "--repo-root", str(r_crlf))
            self.assertNotEqual(p_crlf.returncode, 0)
            self.assertIn("CRLF", p_crlf.stderr)

            r_nul = base / "r_nul"
            m0.make_valid_repo(r_nul)
            fake_ghp = "ghp_" + "B" * 36
            (r_nul / "leak.txt").write_bytes(b"ok\x00token=" + fake_ghp.encode("ascii") + b"\n")
            p_nul = run_py(CHECK_GATES, "--repo-root", str(r_nul))
            self.assertNotEqual(p_nul.returncode, 0)
            self.assertIn("NUL byte", p_nul.stderr)
            self.assertIn("Secret leak", p_nul.stderr)
            self.assertNotIn(fake_ghp, p_nul.stderr)

            r_comp = base / "r_comp"
            m0.make_valid_repo(r_comp)
            m0.write_utf8(r_comp / "scripts" / "top_return.py", "return 1\n")
            p_comp = run_py(CHECK_GATES, "--repo-root", str(r_comp))
            self.assertNotEqual(p_comp.returncode, 0)
            self.assertIn("compile error", p_comp.stderr.lower())

    def test_hidden_inside_plugin_rejected_but_dot_ancestor_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            pdir = base / ".gemini" / "plugins" / "academic-research-suite"
            make_m1_plugin(pdir)
            self.assertEqual(run_py(CHECK_GATES, "--plugin-dir", str(pdir)).returncode, 0)

            dot_p = base / "dot_plugin"
            make_m1_plugin(dot_p)
            m0.write_utf8(dot_p / ".hidden", "x\n")
            self.assertNotEqual(run_py(CHECK_GATES, "--plugin-dir", str(dot_p)).returncode, 0)

            if os.name == "nt":
                hid_p = base / "win_hid"
                make_m1_plugin(hid_p)
                hid_file = hid_p / "README.md"
                ctypes.WinDLL("kernel32", use_last_error=True).SetFileAttributesW(str(hid_file), 0x0002)
                proc = run_py(CHECK_GATES, "--plugin-dir", str(hid_p))
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("Hidden", proc.stderr)

    def test_git_tracked_forbidden_paths_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "git_repo"
            m0.make_valid_repo(rdir)
            init = subprocess.run(["git", "-C", str(rdir), "init"], capture_output=True, text=True, check=False)
            self.assertEqual(init.returncode, 0, init.stderr)
            m0.write_utf8(rdir / ".env", "MINERU_API_TOKEN=placeholder\n")
            add = subprocess.run(["git", "-C", str(rdir), "add", "-f", ".env"], capture_output=True, text=True, check=False)
            self.assertEqual(add.returncode, 0, add.stderr)
            proc = run_py(CHECK_GATES, "--repo-root", str(rdir))
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Forbidden git-tracked path: .env", proc.stderr)


class TestM1UpgradeAndRecovery(unittest.TestCase):
    def _stage_base_in_tmp(self, tmp: Path) -> Path:
        sb = tmp / "stage_base"
        sb.mkdir(parents=True, exist_ok=True)
        return sb

    def test_upgrade_preview_refuse_plain_apply_and_atomic_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_m0, src_m1 = base / "src_m0", base / "src_m1"
            tgt = base / "dest" / "academic-research-suite"
            m0.make_valid_plugin(src_m0)
            make_m1_plugin(src_m1)

            self.assertEqual(run_py(DEPLOY_PLUGIN, "--source", str(src_m0), "--target", str(tgt), "--apply").returncode, 0)
            self.assertNotEqual(run_py(DEPLOY_PLUGIN, "--source", str(src_m1), "--target", str(tgt), "--apply").returncode, 0)

            preview = run_py(DEPLOY_PLUGIN, "--source", str(src_m1), "--target", str(tgt), "--upgrade")
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertIn("+ tools/mineru_cloud.py", preview.stdout)
            self.assertIn("~ plugin.json", preview.stdout)
            self.assertFalse((tgt / "tools" / "mineru_cloud.py").exists())

            up = run_py(DEPLOY_PLUGIN, "--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade")
            self.assertEqual(up.returncode, 0, up.stderr)
            self.assertTrue((tgt / "tools" / "mineru_cloud.py").is_file())
            self.assertEqual(run_py(CHECK_GATES, "--plugin-dir", str(tgt)).returncode, 0)

            idem = run_py(DEPLOY_PLUGIN, "--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade")
            self.assertEqual(idem.returncode, 0, idem.stderr)
            self.assertIn("idempotent", idem.stdout.lower())

    def test_ownership_rejection_on_extra_or_foreign_plugin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_m1, tgt = base / "src_m1", base / "dest" / "academic-research-suite"
            make_m1_plugin(src_m1)
            m0.make_valid_plugin(tgt)
            m0.write_utf8(tgt / "user_notes.md", "keep me\n")
            proc = run_py(DEPLOY_PLUGIN, "--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade")
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("user_notes.md", proc.stderr)
            self.assertTrue((tgt / "user_notes.md").exists())

    def test_exclusive_lock_conflict(self) -> None:
        deploy_mod = _load_mod("deploy_plugin_lock", DEPLOY_PLUGIN)
        upgrade_mod = deploy_mod.upgrade
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src, tgt = base / "src", base / "dest" / "academic-research-suite"
            sb = self._stage_base_in_tmp(base)
            make_m1_plugin(src)
            lock_path, token = upgrade_mod.acquire_target_lock(str(sb), str(tgt))
            try:
                buf = io.StringIO()
                with (
                    mock.patch.object(upgrade_mod.tempfile, "gettempdir", return_value=str(sb)),
                    contextlib.redirect_stderr(buf),
                ):
                    rc = deploy_mod.main(["--source", str(src), "--target", str(tgt), "--apply"])
                self.assertNotEqual(rc, 0)
                self.assertIn("locked", buf.getvalue().lower())
                self.assertTrue(os.path.exists(lock_path))
            finally:
                upgrade_mod.release_target_lock(lock_path, token)

    def test_rename1_failure_and_unc_rejected(self) -> None:
        deploy_mod = _load_mod("deploy_plugin_r1", DEPLOY_PLUGIN)
        upgrade_mod = deploy_mod.upgrade
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_m0, src_m1 = base / "src_m0", base / "src_m1"
            tgt = base / "dest" / "academic-research-suite"
            sb = self._stage_base_in_tmp(base)
            m0.make_valid_plugin(src_m0)
            make_m1_plugin(src_m1)
            self.assertEqual(run_py(DEPLOY_PLUGIN, "--source", str(src_m0), "--target", str(tgt), "--apply").returncode, 0)

            buf = io.StringIO()
            with (
                mock.patch.object(upgrade_mod.tempfile, "gettempdir", return_value=str(sb)),
                mock.patch.object(upgrade_mod.os, "rename", side_effect=PermissionError("locked by AGY")),
                mock.patch.object(upgrade_mod.time, "sleep", return_value=None),
                contextlib.redirect_stderr(buf),
            ):
                rc = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade"])
            self.assertNotEqual(rc, 0)
            self.assertIn("Close AGY", buf.getvalue())
            self.assertTrue(tgt.is_dir())
            self.assertEqual(list(sb.glob("ars_txn_*")), [])

            for bad in (r"\\server\share\plugin", r"\\.\CON", "//server/share/plugin"):
                p = run_py(DEPLOY_PLUGIN, "--source", str(src_m1), "--target", bad)
                self.assertNotEqual(p.returncode, 0, bad)
                self.assertIn("rejected", p.stderr.lower())

    def test_rename2_failure_auto_rollback_and_rollback_failure_blocks_restart(self) -> None:
        deploy_mod = _load_mod("deploy_plugin_rb", DEPLOY_PLUGIN)
        upgrade_mod = deploy_mod.upgrade
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_m0, src_m1 = base / "src_m0", base / "src_m1"
            tgt = base / "dest" / "academic-research-suite"
            sb = self._stage_base_in_tmp(base)
            m0.make_valid_plugin(src_m0)
            make_m1_plugin(src_m1)
            self.assertEqual(run_py(DEPLOY_PLUGIN, "--source", str(src_m0), "--target", str(tgt), "--apply").returncode, 0)

            real_rename = os.rename
            calls = {"n": 0}

            def fail_second_rename(src: str, dst: str) -> None:
                calls["n"] += 1
                if calls["n"] == 2:
                    raise OSError("simulated swap failure")
                real_rename(src, dst)

            buf1 = io.StringIO()
            with (
                mock.patch.object(upgrade_mod.tempfile, "gettempdir", return_value=str(sb)),
                mock.patch.object(upgrade_mod.os, "rename", side_effect=fail_second_rename),
                contextlib.redirect_stderr(buf1),
            ):
                rc1 = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade"])
            self.assertNotEqual(rc1, 0)
            self.assertIn("rolled back", buf1.getvalue().lower())
            self.assertTrue(tgt.is_dir())
            self.assertFalse((tgt / "tools" / "mineru_cloud.py").exists())
            self.assertEqual(list(sb.glob("ars_txn_*")), [])

            def fail_swap_and_rollback(src: str, dst: str) -> None:
                if Path(dst) == tgt:
                    raise OSError("simulated double failure")
                real_rename(src, dst)

            buf2 = io.StringIO()
            with (
                mock.patch.object(upgrade_mod.tempfile, "gettempdir", return_value=str(sb)),
                mock.patch.object(upgrade_mod.os, "rename", side_effect=fail_swap_and_rollback),
                contextlib.redirect_stderr(buf2),
            ):
                rc2 = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade"])
            self.assertNotEqual(rc2, 0)
            self.assertIn("Manual recovery", buf2.getvalue())
            self.assertFalse(tgt.exists())
            txn_dirs = list(sb.glob("ars_txn_*"))
            self.assertEqual(len(txn_dirs), 1)
            self.assertTrue((txn_dirs[0] / "txn.json").is_file())
            self.assertTrue((txn_dirs[0] / "backup").is_dir())

            buf3 = io.StringIO()
            with (
                mock.patch.object(upgrade_mod.tempfile, "gettempdir", return_value=str(sb)),
                contextlib.redirect_stderr(buf3),
            ):
                rc3 = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply"])
            self.assertNotEqual(rc3, 0)
            self.assertIn("Unfinished upgrade transaction", buf3.getvalue())
            self.assertFalse(tgt.exists())

    def test_out_of_repo_cwd_isolated_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            staged_scripts = base / "bundle" / "scripts"
            staged_scripts.mkdir(parents=True)
            for fname in ("payload_policy.py", "check_gates.py", "deploy_upgrade.py", "deploy_plugin.py"):
                shutil.copy2(SCRIPTS_DIR / fname, staged_scripts / fname)
            src = base / "src_m1"
            tgt = base / "dest" / "academic-research-suite"
            outside_cwd = base / "outside"
            outside_cwd.mkdir()
            make_m1_plugin(src)

            g = run_py(staged_scripts / "check_gates.py", "--plugin-dir", str(src), cwd=outside_cwd)
            self.assertEqual(g.returncode, 0, g.stderr)
            d = run_py(staged_scripts / "deploy_plugin.py", "--source", str(src), "--target", str(tgt), cwd=outside_cwd)
            self.assertEqual(d.returncode, 0, d.stderr)


if __name__ == "__main__":
    unittest.main()
