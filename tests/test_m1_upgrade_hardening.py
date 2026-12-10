#!/usr/bin/env python3
"""Hardening regression tests for F1, F2, F3 (staleness), and F17."""

from __future__ import annotations

import contextlib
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

REPO_ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS_DIR = REPO_ROOT / "scripts"
CHECK_GATES = SCRIPTS_DIR / "check_gates.py"
DEPLOY_PLUGIN = SCRIPTS_DIR / "deploy_plugin.py"


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m0 = _load_mod("hardening_m0_helpers", REPO_ROOT / "tests" / "test_m0_gates_and_deploy.py")
m1 = _load_mod("hardening_m1_helpers", REPO_ROOT / "tests" / "test_m1_gates_and_upgrade.py")


def run_py_env(script: Path, *args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-I", "-B", str(script), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, env=env,
    )


def _setup_m0_installed(base: Path) -> tuple[Path, Path]:
    src_m0, src_m1 = base / "src_m0", base / "src_m1"
    tgt = base / "dest" / "academic-research-suite"
    m0.make_valid_plugin(src_m0)
    m1.make_m1_plugin(src_m1)
    proc = run_py_env(DEPLOY_PLUGIN, "--source", str(src_m0), "--target", str(tgt), "--apply")
    assert proc.returncode == 0, proc.stderr
    return src_m1, tgt


def _write_pending_txn(journal_mod, parent: Path, suffix: str, tgt: Path, state: str) -> Path:
    txn_dir = parent / f"ars_txn_{journal_mod.target_hash(str(tgt))}_{suffix}"
    backup_dir = txn_dir / "backup"
    backup_dir.mkdir(parents=True)
    journal_mod.write_txn(
        str(txn_dir / "txn.json"),
        {
            "version": 1,
            "target": str(tgt),
            "target_norm": journal_mod.policy.norm_cmp(str(tgt)),
            "stage": str(txn_dir / "stage"),
            "backup": str(backup_dir),
            "state": state,
        },
    )
    return txn_dir


class TestM1UpgradeHardening(unittest.TestCase):
    def test_f1_different_temp_dirs_share_control_base_lock_and_txn(self) -> None:
        deploy_mod = _load_mod("deploy_f1_shared", DEPLOY_PLUGIN)
        journal_mod = deploy_mod.journal
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_dir, temp_a, temp_b = root / "config", root / "temp_a", root / "temp_b"
            for d in (cfg_dir, temp_a, temp_b):
                d.mkdir()
            tgt = cfg_dir / "plugins" / "academic-research-suite"
            src = root / "src_m1"
            m1.make_m1_plugin(src)

            with mock.patch.object(journal_mod.tempfile, "gettempdir", return_value=str(temp_a)):
                bases_a = journal_mod.list_candidate_bases(str(tgt))
                primary_a = journal_mod.select_stage_base(str(tgt), bases_a)
            with mock.patch.object(journal_mod.tempfile, "gettempdir", return_value=str(temp_b)):
                bases_b = journal_mod.list_candidate_bases(str(tgt))
                primary_b = journal_mod.select_stage_base(str(tgt), bases_b)

            self.assertEqual(Path(primary_a), cfg_dir)
            self.assertEqual(Path(primary_b), cfg_dir)
            self.assertEqual(Path(bases_a[1]), temp_a)
            self.assertEqual(Path(bases_b[1]), temp_b)

            env_b = {"TEMP": str(temp_b), "TMP": str(temp_b)}
            lock_path, token = journal_mod.acquire_target_lock(primary_a, str(tgt))
            try:
                proc_locked = run_py_env(DEPLOY_PLUGIN, "--source", str(src), "--target", str(tgt), "--apply", extra_env=env_b)
                self.assertNotEqual(proc_locked.returncode, 0)
                self.assertIn("locked", proc_locked.stderr.lower())
            finally:
                journal_mod.release_target_lock(lock_path, token)

            txn_dir = _write_pending_txn(journal_mod, cfg_dir, "interrupted", tgt, "backed_up")
            proc_blocked = run_py_env(DEPLOY_PLUGIN, "--source", str(src), "--target", str(tgt), "--apply", extra_env=env_b)
            self.assertNotEqual(proc_blocked.returncode, 0)
            self.assertIn("Unfinished upgrade transaction", proc_blocked.stderr)
            self.assertFalse(tgt.exists())

            (txn_dir / "txn.json").unlink()
            (txn_dir / "backup").rmdir()
            txn_dir.rmdir()
            _write_pending_txn(journal_mod, temp_b, "fallback", tgt, "prepared")
            proc_fb = run_py_env(DEPLOY_PLUGIN, "--source", str(src), "--target", str(tgt), "--apply", extra_env=env_b)
            self.assertNotEqual(proc_fb.returncode, 0)
            self.assertIn("Unfinished upgrade transaction", proc_fb.stderr)

    def test_f1_skip_drive_root_grandparent_and_recheck_target_under_lock(self) -> None:
        deploy_mod = _load_mod("deploy_f1_recheck", DEPLOY_PLUGIN)
        journal_mod = deploy_mod.journal
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            drive, _ = os.path.splitdrive(str(root))
            root_gp_target = os.path.join(drive + os.sep, "ars_nonexistent_parent_test", "academic-research-suite")
            with mock.patch.object(journal_mod.tempfile, "gettempdir", return_value=str(root)):
                bases = journal_mod.list_candidate_bases(root_gp_target)
            self.assertEqual([Path(b) for b in bases], [root])

            src, tgt = root / "src_m1", root / "dest" / "academic-research-suite"
            m1.make_m1_plugin(src)
            real_acquire = journal_mod.acquire_target_lock

            def acquire_while_target_appears(stage_base: str, target_abs: str):
                lock_info = real_acquire(stage_base, target_abs)
                m0.make_valid_plugin(tgt)
                return lock_info

            buf = io.StringIO()
            with (
                mock.patch.object(journal_mod, "acquire_target_lock", side_effect=acquire_while_target_appears),
                mock.patch.object(deploy_mod, "deploy_new_target") as new_deploy_mock,
                contextlib.redirect_stderr(buf),
            ):
                rc = deploy_mod.main(["--source", str(src), "--target", str(tgt), "--apply"])
            self.assertNotEqual(rc, 0)
            new_deploy_mock.assert_not_called()
            self.assertIn("differs from source", buf.getvalue().lower())
            self.assertFalse((tgt / "tools" / "mineru_cloud.py").exists())

    def test_f2_atomic_write_txn_and_backed_up_failure_rolls_back(self) -> None:
        deploy_mod = _load_mod("deploy_f2_backed_up", DEPLOY_PLUGIN)
        upgrade_mod, journal_mod = deploy_mod.upgrade, deploy_mod.journal
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            txn_path = base / "txn.json"
            journal_mod.write_txn(str(txn_path), {"state": "prepared"})
            with mock.patch.object(journal_mod.os, "replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    journal_mod.write_txn(str(txn_path), {"state": "backed_up"})
            self.assertEqual(json.loads(txn_path.read_text(encoding="utf-8")), {"state": "prepared"})
            self.assertEqual(list(base.glob(".txn_*.tmp")), [])

            src_m1, tgt = _setup_m0_installed(base)
            real_write_txn, real_rename = upgrade_mod._write_txn, os.rename
            renames: list[tuple[str, str]] = []

            def spy_rename(src: str, dst: str) -> None:
                renames.append((src, dst))
                real_rename(src, dst)

            def fail_backed_up(path: str, data: dict[str, object]) -> None:
                if data.get("state") == "backed_up":
                    raise OSError("simulated backed_up journal I/O failure")
                real_write_txn(path, data)

            buf = io.StringIO()
            with (
                mock.patch.object(upgrade_mod, "_write_txn", side_effect=fail_backed_up),
                mock.patch.object(upgrade_mod.os, "rename", side_effect=spy_rename),
                contextlib.redirect_stderr(buf),
            ):
                rc = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade"])
            self.assertNotEqual(rc, 0)
            self.assertIn("rolled back", buf.getvalue().lower())
            self.assertTrue(tgt.is_dir())
            self.assertFalse((tgt / "tools" / "mineru_cloud.py").exists())
            self.assertEqual(len(renames), 2)
            self.assertEqual(Path(renames[1][1]), tgt)
            self.assertEqual(list(base.glob("ars_txn_*")), [])

    def test_f2_rolling_back_journal_failure_and_double_failure_recovery(self) -> None:
        deploy_mod = _load_mod("deploy_f2_rb_journal", DEPLOY_PLUGIN)
        upgrade_mod = deploy_mod.upgrade
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_m1, tgt = _setup_m0_installed(base)
            real_write_txn, real_rename = upgrade_mod._write_txn, os.rename
            renames: list[tuple[str, str]] = []

            def fail_rename2(src: str, dst: str) -> None:
                renames.append((src, dst))
                if len(renames) == 2:
                    raise OSError("simulated swap failure")
                real_rename(src, dst)

            def fail_rb_journal(path: str, data: dict[str, object]) -> None:
                if data.get("state") == "rolling_back":
                    raise OSError("simulated rolling_back journal failure")
                real_write_txn(path, data)

            buf1 = io.StringIO()
            with (
                mock.patch.object(upgrade_mod, "_write_txn", side_effect=fail_rb_journal),
                mock.patch.object(upgrade_mod.os, "rename", side_effect=fail_rename2),
                contextlib.redirect_stderr(buf1),
            ):
                rc1 = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade"])
            self.assertNotEqual(rc1, 0)
            self.assertIn("rolled back", buf1.getvalue().lower())
            self.assertTrue(tgt.is_dir())
            self.assertFalse((tgt / "tools" / "mineru_cloud.py").exists())
            self.assertEqual((len(renames), Path(renames[2][1])), (3, tgt))
            self.assertEqual(list(base.glob("ars_txn_*")), [])

            def fail_post_r1_writes(path: str, data: dict[str, object]) -> None:
                if data.get("state") in ("backed_up", "rolling_back", "rollback_failed"):
                    raise OSError("simulated read-only journal disk")
                real_write_txn(path, data)

            def fail_restore(src: str, dst: str) -> None:
                if Path(dst) == tgt:
                    raise OSError("simulated rollback rename failure")
                real_rename(src, dst)

            buf2 = io.StringIO()
            with (
                mock.patch.object(upgrade_mod, "_write_txn", side_effect=fail_post_r1_writes),
                mock.patch.object(upgrade_mod.os, "rename", side_effect=fail_restore),
                contextlib.redirect_stderr(buf2),
            ):
                rc2 = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade"])
            self.assertNotEqual(rc2, 0)
            self.assertIn("Backup path:", buf2.getvalue())
            self.assertIn("Txn record:", buf2.getvalue())
            txn_dirs = list(base.glob("ars_txn_*"))
            self.assertEqual(len(txn_dirs), 1)
            self.assertTrue((txn_dirs[0] / "backup").is_dir())
            self.assertEqual(json.loads((txn_dirs[0] / "txn.json").read_text(encoding="utf-8")).get("state"), "prepared")

    def test_f3_target_mutated_during_staging_aborts_before_rename1(self) -> None:
        deploy_mod = _load_mod("deploy_f3_staleness", DEPLOY_PLUGIN)
        upgrade_mod = deploy_mod.upgrade
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_m1, tgt = _setup_m0_installed(base)
            real_stage = upgrade_mod.stage_and_verify_source

            def stage_then_modify(*args, **kwargs) -> None:
                real_stage(*args, **kwargs)
                m0.write_utf8(tgt / "README.md", "# Modified concurrently during staging\n")

            buf1 = io.StringIO()
            with (
                mock.patch.object(upgrade_mod, "stage_and_verify_source", side_effect=stage_then_modify),
                mock.patch.object(upgrade_mod.os, "rename") as rename_mock,
                contextlib.redirect_stderr(buf1),
            ):
                rc1 = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade"])
            self.assertNotEqual(rc1, 0)
            rename_mock.assert_not_called()
            self.assertIn("changed during staging", buf1.getvalue().lower())
            self.assertIn("Modified concurrently", (tgt / "README.md").read_text(encoding="utf-8"))
            self.assertEqual(list(base.glob("ars_txn_*")), [])

            def stage_then_add_file(*args, **kwargs) -> None:
                real_stage(*args, **kwargs)
                m0.write_utf8(tgt / "user_notes.md", "do not lose me\n")

            buf2 = io.StringIO()
            with (
                mock.patch.object(upgrade_mod, "stage_and_verify_source", side_effect=stage_then_add_file),
                mock.patch.object(upgrade_mod.os, "rename") as rename_mock2,
                contextlib.redirect_stderr(buf2),
            ):
                rc2 = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade"])
            self.assertNotEqual(rc2, 0)
            rename_mock2.assert_not_called()
            self.assertTrue((tgt / "user_notes.md").is_file())
            self.assertEqual(list(base.glob("ars_txn_*")), [])

    def test_f17_git_tracked_forbidden_paths_case_insensitive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "git_case_repo"
            m0.make_valid_repo(rdir)
            init = subprocess.run(["git", "-C", str(rdir), "init"], capture_output=True, text=True, check=False)
            self.assertEqual(init.returncode, 0, init.stderr)

            bad_relpaths = (".ENV", "Logs/run.txt", ".Env.Prod", "scripts/__PyCache__/note.txt", ".Upstream/ref.txt")
            for rel in bad_relpaths:
                m0.write_utf8(rdir / rel, "harmless test content\n")
            add = subprocess.run(
                ["git", "-C", str(rdir), "add", "-f", ".env.example", *bad_relpaths],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(add.returncode, 0, add.stderr)

            proc = run_py_env(CHECK_GATES, "--repo-root", str(rdir))
            self.assertNotEqual(proc.returncode, 0)
            for rel in bad_relpaths:
                self.assertIn(f"Forbidden git-tracked path: {rel}", proc.stderr)
            self.assertNotIn("Forbidden git-tracked path: .env.example", proc.stderr)


if __name__ == "__main__":
    unittest.main()
