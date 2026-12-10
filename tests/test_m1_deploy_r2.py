#!/usr/bin/env python3
"""Round 2 deploy regression tests for R2-F1 (single grandparent base) and R2-F3 (post-Rename-1 check)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEPLOY_PLUGIN = REPO_ROOT / "scripts" / "deploy_plugin.py"


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m0 = _load_mod("r2_deploy_m0_helpers", REPO_ROOT / "tests" / "test_m0_gates_and_deploy.py")
m1 = _load_mod("r2_deploy_m1_helpers", REPO_ROOT / "tests" / "test_m1_gates_and_upgrade.py")


def _run_deploy_env(*args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-I", "-B", str(DEPLOY_PLUGIN), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, env=env,
    )


def _setup_installed(base: Path) -> tuple[Path, Path]:
    src_m0, src_m1 = base / "src_m0", base / "src_m1"
    tgt = base / "dest" / "academic-research-suite"
    m0.make_valid_plugin(src_m0)
    m1.make_m1_plugin(src_m1)
    proc = _run_deploy_env("--source", str(src_m0), "--target", str(tgt), "--apply")
    assert proc.returncode == 0, proc.stderr
    return src_m1, tgt


class TestM1DeployR2(unittest.TestCase):
    def test_r2_f3_edit_during_rename1_retry_rolls_back_and_preserves_edit(self) -> None:
        deploy_mod = _load_mod("deploy_r2_f3_edit", DEPLOY_PLUGIN)
        upgrade_mod = deploy_mod.upgrade
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_m1, tgt = _setup_installed(base)
            real_rename = os.rename
            renames: list[tuple[str, str]] = []
            edited_readme = "# Edited concurrently during Rename 1 retry\n"

            def mutate_on_first_rename(src: str, dst: str) -> None:
                renames.append((src, dst))
                if len(renames) == 1:
                    m0.write_utf8(tgt / "README.md", edited_readme)
                    raise PermissionError("transient lock during Rename 1")
                real_rename(src, dst)

            buf = io.StringIO()
            with (
                mock.patch.object(upgrade_mod.os, "rename", side_effect=mutate_on_first_rename),
                mock.patch.object(upgrade_mod.time, "sleep", return_value=None),
                contextlib.redirect_stderr(buf),
            ):
                rc = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade"])

            self.assertNotEqual(rc, 0)
            stderr = buf.getvalue()
            self.assertIn("Target changed before swap", stderr)
            self.assertIn("README.md", stderr)
            self.assertIn("rolled back", stderr.lower())
            self.assertEqual(len(renames), 3)
            self.assertEqual(Path(renames[2][0]).name, "backup")
            self.assertEqual(Path(renames[2][1]), tgt)
            self.assertEqual((tgt / "README.md").read_text(encoding="utf-8"), edited_readme)
            self.assertFalse((tgt / "tools" / "mineru_cloud.py").exists())
            self.assertEqual(list(base.glob("ars_txn_*")), [])

    def test_r2_f3_add_file_during_rename1_retry_rolls_back_and_preserves_files(self) -> None:
        deploy_mod = _load_mod("deploy_r2_f3_add", DEPLOY_PLUGIN)
        upgrade_mod = deploy_mod.upgrade
        cases = (
            ("unwhitelisted", Path("user_notes.md"), "keep my local notes\n", "user_notes.md"),
            ("whitelisted_tool", Path("tools") / "local_note.py", "def keep() -> int:\n    return 7\n", "Target changed before swap"),
        )
        for label, rel_path, content, expected_msg in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                src_m1, tgt = _setup_installed(base)
                real_rename = os.rename
                renames: list[tuple[str, str]] = []

                def add_file_on_first_rename(src: str, dst: str) -> None:
                    renames.append((src, dst))
                    if len(renames) == 1:
                        m0.write_utf8(tgt / rel_path, content)
                        raise PermissionError("transient lock during Rename 1")
                    real_rename(src, dst)

                buf = io.StringIO()
                with (
                    mock.patch.object(upgrade_mod.os, "rename", side_effect=add_file_on_first_rename),
                    mock.patch.object(upgrade_mod.time, "sleep", return_value=None),
                    contextlib.redirect_stderr(buf),
                ):
                    rc = deploy_mod.main(["--source", str(src_m1), "--target", str(tgt), "--apply", "--upgrade"])

                self.assertNotEqual(rc, 0)
                stderr = buf.getvalue()
                self.assertIn(expected_msg, stderr)
                self.assertIn("rolled back", stderr.lower())
                self.assertEqual(len(renames), 3)
                self.assertEqual(Path(renames[2][1]), tgt)
                self.assertTrue((tgt / rel_path).is_file())
                self.assertEqual((tgt / rel_path).read_text(encoding="utf-8"), content)
                self.assertFalse((tgt / "tools" / "mineru_cloud.py").exists())
                self.assertEqual(list(base.glob("ars_txn_*")), [])

    def test_r2_f1_drive_root_grandparent_rejected_even_with_same_volume_temp(self) -> None:
        deploy_mod = _load_mod("deploy_r2_f1_root", DEPLOY_PLUGIN)
        journal_mod = deploy_mod.journal
        policy_mod = journal_mod.policy
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            same_vol_temp = root / "same_vol_temp"
            same_vol_temp.mkdir()
            src = root / "src_m1"
            m1.make_m1_plugin(src)

            drive, _ = os.path.splitdrive(str(root))
            root_gp_target = os.path.join(drive + os.sep, "ars_r2_root_gp_parent", "academic-research-suite")
            self.assertTrue(policy_mod.same_volume(str(same_vol_temp), root_gp_target))

            env = {"TEMP": str(same_vol_temp), "TMP": str(same_vol_temp)}
            with mock.patch.dict(os.environ, env):
                self.assertEqual(journal_mod.list_candidate_bases(root_gp_target), [])
                with self.assertRaises(ValueError) as ctx:
                    journal_mod.select_stage_base(root_gp_target)
            err_msg = str(ctx.exception)
            self.assertIn("Cannot find safe control directory on same volume outside", err_msg)
            self.assertIn("target must sit >=2 directories below a volume root on a non-reparse path", err_msg)

            proc = _run_deploy_env("--source", str(src), "--target", root_gp_target, "--apply", extra_env=env)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Cannot find safe control directory on same volume outside", proc.stderr)
            self.assertIn(">=2 directories below a volume root", proc.stderr)
            self.assertEqual(list(same_vol_temp.iterdir()), [])

    def test_r2_f1_invalid_grandparent_cases_never_fallback_to_temp(self) -> None:
        deploy_mod = _load_mod("deploy_r2_f1_invalid", DEPLOY_PLUGIN)
        journal_mod = deploy_mod.journal
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            same_vol_temp = root / "temp_dir"
            same_vol_temp.mkdir()
            file_gp = root / "file_gp"
            m0.write_utf8(file_gp, "not a directory\n")

            missing_gp_target = str(root / "missing_gp" / "plugins" / "academic-research-suite")
            file_gp_target = str(file_gp / "plugins" / "academic-research-suite")

            with mock.patch.dict(os.environ, {"TEMP": str(same_vol_temp), "TMP": str(same_vol_temp)}):
                for bad_target in (missing_gp_target, file_gp_target):
                    self.assertEqual(journal_mod.list_candidate_bases(bad_target), [], bad_target)
                    with self.assertRaises(ValueError, msg=bad_target):
                        journal_mod.select_stage_base(bad_target)

            real_norm = journal_mod.policy.norm_cmp
            drive, _ = os.path.splitdrive(str(root))
            valid_gp = root / "cfg"
            valid_gp.mkdir()
            mocked_target = str(valid_gp / "plugins" / "academic-research-suite")

            def root_for_gp(path: str) -> str:
                if os.path.abspath(path) == str(valid_gp):
                    return os.path.normcase(drive + os.sep)
                return real_norm(path)

            with (
                mock.patch.dict(os.environ, {"TEMP": str(same_vol_temp), "TMP": str(same_vol_temp)}),
                mock.patch.object(journal_mod.policy, "norm_cmp", side_effect=root_for_gp),
            ):
                self.assertEqual(journal_mod.list_candidate_bases(mocked_target), [])
                with self.assertRaises(ValueError):
                    journal_mod.select_stage_base(mocked_target)


if __name__ == "__main__":
    unittest.main()
