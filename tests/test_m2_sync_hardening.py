#!/usr/bin/env python3
"""Offline hardening tests for upstream_ars_sync.py and upstream_ars_git.py."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
LOCK_PATH = os.path.join(SCRIPTS_DIR, "upstream_ars_lock.json")


def _load_sync_module():
    path = os.path.join(SCRIPTS_DIR, "upstream_ars_sync.py")
    spec = importlib.util.spec_from_file_location("upstream_ars_sync", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sync = _load_sync_module()
git_ops = sync.git_ops


def _read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def _write_bytes(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def _git_raw(cwd: str, *args: str, extra_cfg: tuple[str, ...] = ()) -> str:
    env = git_ops.build_isolated_git_env()
    return git_ops.git_must(cwd, env, "git helper", *args, extra_config=extra_cfg)


def _create_bare_fixture(root_dir: str, real_lock: dict[str, object]) -> tuple[str, dict[str, object], str]:
    bare, work = os.path.join(root_dir, "bare.git"), os.path.join(root_dir, "work")
    os.makedirs(bare)
    os.makedirs(work)
    _git_raw(bare, "init", "--bare", "--template=")
    _git_raw(work, "init", "--template=")
    _git_raw(work, "config", "user.email", "test@example.invalid")
    _git_raw(work, "config", "user.name", "Test")

    _write_bytes(os.path.join(work, "LICENSE"), b"old-license\n")
    _write_bytes(os.path.join(work, ".gitignore"), b"*.ignored\n")
    _git_raw(work, "add", "LICENSE", ".gitignore")
    _git_raw(work, "commit", "-m", "v0.9.0")
    _git_raw(work, "tag", "v0.9.0")
    old_commit = _git_raw(work, "rev-parse", "HEAD")

    _git_raw(work, "rm", ".gitignore")
    test_lock = copy.deepcopy(real_lock)
    files_meta = []
    for idx, entry in enumerate(real_lock["files"]):
        rel = str(entry["path"])
        body = f"hardening-{idx}-{rel}\nline2\n".encode("utf-8")
        _write_bytes(os.path.join(work, *rel.split("/")), body)
        files_meta.append({"path": rel, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()})
    for excluded in ("academic-pipeline/SKILL.md", "scripts/unsafe_helper.py"):
        _write_bytes(os.path.join(work, *excluded.split("/")), b"excluded\n")

    _git_raw(work, "add", "-A")
    _git_raw(work, "commit", "-m", "locked")
    tag = str(real_lock["upstream"]["tag"])
    _git_raw(work, "tag", tag)
    locked_commit = _git_raw(work, "rev-parse", "HEAD")
    _git_raw(work, "push", bare, "HEAD:refs/heads/main", "refs/tags/v0.9.0", f"refs/tags/{tag}")

    test_lock["upstream"]["repo_url"] = bare
    test_lock["upstream"]["commit"] = locked_commit
    test_lock["files"] = files_meta
    return bare, test_lock, old_commit


def _checkout_old_managed(target: str, bare: str, old_commit: str) -> None:
    os.makedirs(target)
    _git_raw(target, "init", "--template=")
    _git_raw(target, "remote", "add", "origin", bare)
    _git_raw(
        target, "fetch", "--depth", "1", "--no-tags", "origin", "refs/tags/v0.9.0:refs/tags/v0.9.0",
        extra_cfg=git_ops.FETCH_PROTOCOL_CONFIG,
    )
    _git_raw(target, "checkout", "--detach", old_commit)


class TestSyncHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.root = tempfile.mkdtemp(prefix="m2_hardening_")
        self.addCleanup(git_ops.rmtree_force, self.root)
        self.real_lock = sync.load_lock_data(LOCK_PATH)
        self.bare, self.test_lock, self.old_commit = _create_bare_fixture(
            os.path.join(self.root, "remote"), self.real_lock
        )

    def test_dual_rename_failure_preserves_backup_and_reports_path(self) -> None:
        target = os.path.join(self.root, "dual_fail_target")
        _checkout_old_managed(target, self.bare, self.old_commit)

        real_rename = os.rename
        state: dict[str, object] = {"calls": 0, "backup_dir": None}

        def _fail_2_and_3(src: str, dst: str) -> None:
            state["calls"] = int(state["calls"]) + 1
            if state["calls"] == 1:
                state["backup_dir"] = dst
                real_rename(src, dst)
                return
            raise OSError(f"Simulated rename failure #{state['calls']}")

        with mock.patch("os.rename", side_effect=_fail_2_and_3):
            res = sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})

        self.assertEqual(res["status"], "SYNC_FAILED")
        self.assertNotEqual(res["exit_code"], 0)
        self.assertEqual(state["calls"], 3)
        backup_dir = str(state["backup_dir"])
        self.assertEqual(os.path.dirname(backup_dir), os.path.dirname(target))
        self.assertTrue(os.path.basename(backup_dir).startswith(f"{os.path.basename(target)}.ars_backup_"))
        self.assertTrue(os.path.isdir(backup_dir))
        self.assertEqual(_read_bytes(os.path.join(backup_dir, "LICENSE")), b"old-license\n")
        self.assertTrue(any(backup_dir in err for err in res["errors"]), res["errors"])
        leftover_stage = [n for n in os.listdir(self.root) if n.startswith(".ars_stage_")]
        self.assertEqual(leftover_stage, [])

    def test_backup_cleanup_failure_warns_without_rollback(self) -> None:
        target = os.path.join(self.root, "cleanup_warn_target")
        _checkout_old_managed(target, self.bare, self.old_commit)

        real_rmtree = git_ops.rmtree_force
        blocked_backups: list[str] = []

        def _flaky_rmtree(path: str) -> None:
            if ".ars_backup_" in os.path.basename(path):
                blocked_backups.append(path)
                raise PermissionError("Simulated locked backup directory")
            real_rmtree(path)

        stderr_buf = io.StringIO()
        with mock.patch.object(sync, "_rmtree_force", side_effect=_flaky_rmtree), contextlib.redirect_stderr(stderr_buf):
            res = sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})

        self.assertEqual(res["status"], "APPLIED", res["errors"])
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(len(blocked_backups), 1)
        self.assertTrue(os.path.isdir(blocked_backups[0]))
        self.assertIn("WARNING:", stderr_buf.getvalue())
        self.assertIn(blocked_backups[0], stderr_buf.getvalue())
        self.assertEqual(sync.verify_checkout(target, self.test_lock, require_git=True), [])

    def test_managed_takeover_refuses_unstaged_staged_ignored_and_branch(self) -> None:
        cases = (
            "unstaged_tracked", "staged_tracked", "gitignore_ignored", "local_branch",
            "git_stash", "assume_unchanged", "detached_local_commit", "linked_worktree",
        )
        for case in cases:
            with self.subTest(case=case):
                target = os.path.join(self.root, f"takeover_{case}")
                _checkout_old_managed(target, self.bare, self.old_commit)
                lic = os.path.join(target, "LICENSE")
                if case == "unstaged_tracked":
                    _write_bytes(lic, b"unstaged-user-edit\n")
                elif case == "staged_tracked":
                    _write_bytes(lic, b"staged-user-edit\n")
                    _git_raw(target, "add", "LICENSE")
                elif case == "gitignore_ignored":
                    ign = os.path.join(target, "private.ignored")
                    _write_bytes(ign, b"keep-ignored\n")
                    self.assertEqual(_git_raw(target, "status", "--porcelain", "--untracked-files=all"), "")
                elif case == "local_branch":
                    _git_raw(target, "branch", "main", "HEAD")
                elif case == "git_stash":
                    _write_bytes(lic, b"stashed-edit\n")
                    _git_raw(target, "stash", "push", "-m", "wip", extra_cfg=("user.name=T", "user.email=t@e"))
                elif case == "assume_unchanged":
                    _git_raw(target, "update-index", "--assume-unchanged", "LICENSE")
                    _write_bytes(lic, b"hidden-user-edit\n")
                    self.assertEqual(_git_raw(target, "status", "--porcelain"), "")
                    self.assertTrue(sync.verify_managed_checkout(target, self.bare))
                elif case == "detached_local_commit":
                    _git_raw(target, "commit", "--allow-empty", "-m", "local-wip", extra_cfg=("user.name=T", "user.email=t@e"))
                elif case == "linked_worktree":
                    _git_raw(target, "worktree", "add", "--detach", os.path.join(self.root, "wt_linked"), "HEAD")

                res = sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})
                self.assertEqual(res["status"], "REFUSED_UNMANAGED", (case, res))
                self.assertEqual(res["exit_code"], 1)
                if case == "gitignore_ignored":
                    self.assertEqual(_read_bytes(os.path.join(target, "private.ignored")), b"keep-ignored\n")
                elif case in ("unstaged_tracked", "staged_tracked", "assume_unchanged"):
                    self.assertIn(b"user-edit", _read_bytes(lic))
                elif case == "detached_local_commit":
                    self.assertTrue(any("tag commit" in e for e in res["errors"]), res["errors"])
                elif case == "linked_worktree":
                    self.assertTrue(any("worktrees" in e for e in res["errors"]), res["errors"])

    def test_preswap_reverification_aborts_without_rename(self) -> None:
        for scenario in ("unexpected_appear", "tampered_to_unmanaged"):
            with self.subTest(scenario=scenario):
                target = os.path.join(self.root, f"toctou_{scenario}")
                if scenario == "tampered_to_unmanaged":
                    _checkout_old_managed(target, self.bare, self.old_commit)

                real_verify = sync.verify_checkout
                real_rename = os.rename
                mutated = {"done": False}
                rename_calls: list[tuple[str, str]] = []

                def _inject_after_stage(path: str, lock_data: dict[str, object], require_git: bool = True) -> list[str]:
                    errs = real_verify(path, lock_data, require_git=require_git)
                    if not mutated["done"] and ".ars_stage_" in path and not errs:
                        mutated["done"] = True
                        if scenario == "unexpected_appear":
                            _write_bytes(os.path.join(target, "user_created.txt"), b"do-not-overwrite\n")
                        else:
                            git_ops.rmtree_force(os.path.join(target, ".git"))
                            _write_bytes(os.path.join(target, "user_created.txt"), b"tampered\n")
                    return errs

                def _spy_rename(src: str, dst: str) -> None:
                    rename_calls.append((src, dst))
                    real_rename(src, dst)

                with mock.patch.object(sync, "verify_checkout", side_effect=_inject_after_stage), \
                        mock.patch("os.rename", side_effect=_spy_rename):
                    res = sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})

                self.assertTrue(mutated["done"])
                self.assertEqual(res["status"], "SYNC_FAILED", res)
                self.assertEqual(rename_calls, [])
                self.assertTrue(os.path.isfile(os.path.join(target, "user_created.txt")))

    def test_git_env_isolation_fsmonitor_block_and_protocol_lock(self) -> None:
        stripped = git_ops.build_isolated_git_env({
            "PATH": "C:\\Windows", "GIT_DIR": "C:\\evil", "git_work_tree": "C:\\evil2",
            "GIT_CONFIG_PARAMETERS": "'core.autocrlf=true'", "GIT_SSH_COMMAND": "evil",
        })
        git_keys = {k for k in stripped if k.upper().startswith("GIT_")}
        self.assertEqual(
            git_keys,
            {"GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_GLOBAL", "GIT_TERMINAL_PROMPT", "GIT_NO_REPLACE_OBJECTS"},
        )
        self.assertEqual(stripped["GIT_CONFIG_GLOBAL"], git_ops.DEVNULL_PATH)

        poison_env = {
            "GIT_DIR": os.path.join(self.root, "nonexistent_git_dir"),
            "GIT_CONFIG_PARAMETERS": "'core.autocrlf=true' 'core.fsmonitor=evil'",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "core.autocrlf",
            "GIT_CONFIG_VALUE_0": "true",
        }
        target = os.path.join(self.root, "env_isolated_target")
        with mock.patch.dict(os.environ, poison_env, clear=False):
            applied = sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})
            self.assertEqual(applied["status"], "APPLIED", applied["errors"])
            self.assertFalse(os.path.exists(os.path.join(target, ".git", "hooks")))
            verified = sync.run_sync(target=target, verify_only=True, lock_data=self.test_lock, env={})
            self.assertEqual(verified["status"], "VERIFIED", verified["errors"])

        # Configure a working core.fsmonitor hook script and prove it never executes under sync/verify.
        fsm_marker = os.path.join(self.root, "fsmonitor_executed.flag")
        fsm_script = os.path.join(self.root, "fsm_probe.py")
        _write_bytes(fsm_script, f"open({fsm_marker!r}, 'w', encoding='utf-8').write('ran')\n".encode("utf-8"))
        py_cmd = f'"{sys.executable.replace(chr(92), "/")}" -I -B "{fsm_script.replace(chr(92), "/")}"'

        old_target = os.path.join(self.root, "fsmonitor_old_target")
        _checkout_old_managed(old_target, self.bare, self.old_commit)
        for repo in (target, old_target):
            _git_raw(repo, "config", "core.fsmonitor", py_cmd)

        v_res = sync.run_sync(target=target, verify_only=True, lock_data=self.test_lock, env={})
        self.assertEqual(v_res["status"], "VERIFIED", v_res["errors"])
        self.assertEqual(sync.verify_managed_checkout(old_target, self.bare), [])
        d_res = sync.run_sync(target=old_target, repo_url=self.bare, apply=False, lock_data=self.test_lock, env={})
        self.assertEqual(d_res["status"], "PLANNED_UPGRADE", d_res["errors"])
        self.assertFalse(os.path.exists(fsm_marker), "core.fsmonitor executed despite -c core.fsmonitor=false")

        # Sanity check: unguarded git status DOES trigger the same fsmonitor probe.
        subprocess.run(
            ["git", "-C", old_target, "status", "--porcelain"],
            env=git_ops.build_isolated_git_env(), capture_output=True, check=False,
        )
        self.assertTrue(os.path.exists(fsm_marker), "Sanity probe failed: core.fsmonitor script did not trigger")

        # Verify protocol lock blocks disallowed protocols like http:// and ext::.
        http_target = os.path.join(self.root, "http_blocked")
        r_http = sync.run_sync(
            target=http_target, repo_url="http://127.0.0.1:1/repo.git", apply=True, lock_data=self.test_lock, env={}
        )
        self.assertEqual(r_http["status"], "SYNC_FAILED")
        self.assertTrue(any("not allowed" in e for e in r_http["errors"]), r_http["errors"])

    def test_readonly_paths_never_call_mkdtemp(self) -> None:
        synced = os.path.join(self.root, "ro_synced")
        old_managed = os.path.join(self.root, "ro_old")
        absent = os.path.join(self.root, "ro_absent")
        self.assertEqual(
            sync.run_sync(target=synced, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})["status"],
            "APPLIED",
        )
        _checkout_old_managed(old_managed, self.bare, self.old_commit)

        with mock.patch("tempfile.mkdtemp", side_effect=PermissionError("mkdtemp forbidden in read-only paths")):
            self.assertEqual(
                sync.run_sync(target=absent, repo_url=self.bare, apply=False, lock_data=self.test_lock, env={})["status"],
                "PLANNED_SYNC",
            )
            self.assertEqual(
                sync.run_sync(target=old_managed, repo_url=self.bare, apply=False, lock_data=self.test_lock, env={})["status"],
                "PLANNED_UPGRADE",
            )
            self.assertEqual(
                sync.run_sync(target=synced, repo_url=self.bare, apply=False, lock_data=self.test_lock, env={})["status"],
                "UP_TO_DATE",
            )
            self.assertEqual(
                sync.run_sync(target=synced, verify_only=True, lock_data=self.test_lock, env={})["status"],
                "VERIFIED",
            )
            self.assertEqual(sync.verify_managed_checkout(old_managed, self.bare), [])


if __name__ == "__main__":
    unittest.main()
