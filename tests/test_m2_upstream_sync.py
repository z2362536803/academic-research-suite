#!/usr/bin/env python3
"""Offline tests for upstream_ars_lock.json and upstream_ars_sync.py."""

from __future__ import annotations

import contextlib, copy, hashlib, importlib.util, io, json, os, subprocess, sys, tempfile, unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
LOCK_PATH = os.path.join(SCRIPTS_DIR, "upstream_ars_lock.json")


def _load_sync_module():
    path = os.path.join(SCRIPTS_DIR, "upstream_ars_sync.py")
    spec = importlib.util.spec_from_file_location("upstream_ars_sync", path)
    if spec is None or spec.loader is None: raise RuntimeError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod


sync = _load_sync_module()
policy = sync.policy


def _read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def _write_bytes(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def _git_iso(cwd: str, *args: str) -> str:
    env = os.environ.copy()
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
    proc = subprocess.run(
        ["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", "-C", cwd, *args],
        env=env, capture_output=True, check=True,
    )
    return proc.stdout.decode("utf-8", errors="replace").strip()


def _create_temp_bare_repo(root_dir: str, real_lock: dict[str, object]) -> tuple[str, dict[str, object], str]:
    """Create a local bare git repo with all 42 locked paths plus excluded paths."""
    bare = os.path.join(root_dir, "bare.git")
    work = os.path.join(root_dir, "work")
    os.makedirs(bare)
    os.makedirs(work)
    subprocess.run(["git", "init", "--bare", bare], check=True, capture_output=True)
    subprocess.run(["git", "init", work], check=True, capture_output=True)
    _git_iso(work, "config", "user.email", "test@example.invalid")
    _git_iso(work, "config", "user.name", "Test")

    _write_bytes(os.path.join(work, "LICENSE"), b"old-license\n")
    _git_iso(work, "add", "LICENSE")
    _git_iso(work, "commit", "-m", "v0.9.0")
    _git_iso(work, "tag", "v0.9.0")
    old_commit = _git_iso(work, "rev-parse", "HEAD")

    test_lock = copy.deepcopy(real_lock)
    files_meta = []
    for idx, entry in enumerate(real_lock["files"]):
        rel = str(entry["path"])
        body = f"content-{idx}-{rel}\nline2\n".encode("utf-8")
        _write_bytes(os.path.join(work, *rel.split("/")), body)
        files_meta.append({"path": rel, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()})

    for extra_rel in ("academic-pipeline/SKILL.md", "scripts/unsafe_helper.py", "sr-screener/scripts/screen.py"):
        _write_bytes(os.path.join(work, *extra_rel.split("/")), b"excluded-payload\n")

    _git_iso(work, "add", "-A")
    _git_iso(work, "commit", "-m", "v3.24.5")
    tag = str(real_lock["upstream"]["tag"])
    _git_iso(work, "tag", tag)
    locked_commit = _git_iso(work, "rev-parse", "HEAD")
    _git_iso(work, "push", bare, "HEAD:refs/heads/main", "refs/tags/v0.9.0", f"refs/tags/{tag}")

    test_lock["upstream"]["repo_url"] = bare
    test_lock["upstream"]["commit"] = locked_commit
    test_lock["files"] = files_meta
    return bare, test_lock, old_commit


class TestLockAndPathSafety(unittest.TestCase):
    def test_real_lock_manifest_integrity(self) -> None:
        raw = _read_bytes(LOCK_PATH)
        self.assertFalse(raw.startswith(policy.UTF8_BOM))
        self.assertNotIn(b"\r", raw)
        data = sync.load_lock_data(LOCK_PATH)
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["excluded_upstream_skills"], ["academic-pipeline"])
        self.assertEqual(len(data["compliance_files"]), 5)
        self.assertEqual(len(data["shared_files"]), 3)
        self.assertEqual(len(data["bridge_skills"]), 4)
        files = data["files"]
        self.assertEqual(len(files), 42)
        self.assertEqual(sum(int(x["bytes"]) for x in files), 645566)
        for item in files:
            self.assertRegex(str(item["sha256"]), r"^[0-9a-f]{64}$")
        union_paths = set(data["compliance_files"]) | set(data["shared_files"])
        for skill_cfg in data["bridge_skills"].values():
            union_paths |= set(skill_cfg["closure_files"])
        self.assertEqual(len(union_paths), 42)
        self.assertEqual(union_paths, {x["path"] for x in files})

    def test_path_priority_and_rejections(self) -> None:
        lock = sync.load_lock_data(LOCK_PATH)
        default_t = sync.resolve_and_validate_target(None, lock, repo_root=REPO_ROOT, env={})
        self.assertEqual(
            policy.norm_cmp(default_t),
            policy.norm_cmp(os.path.join(REPO_ROOT, ".upstream", "academic-research-skills")),
        )
        with tempfile.TemporaryDirectory() as tmp:
            t_env, t_arg = os.path.join(tmp, "from_env"), os.path.join(tmp, "from_arg")
            self.assertEqual(
                sync.resolve_and_validate_target(None, lock, repo_root=REPO_ROOT, env={"ARS_UPSTREAM_DIR": t_env}),
                os.path.abspath(t_env),
            )
            self.assertEqual(
                sync.resolve_and_validate_target(t_arg, lock, repo_root=REPO_ROOT, env={"ARS_UPSTREAM_DIR": t_env}),
                os.path.abspath(t_arg),
            )

        home = os.path.expanduser("~")
        bad_targets = [
            "", "   ", "relative\\dir", "D:drive_rel", "\\root_no_drive",
            "D:\\bad\x00path", r"\\server\share\ars", "//server/share/ars", r"\\?\D:\tmp\ars",
            r"D:\tmp\..\escape", "D:\\", "C:\\", REPO_ROOT, os.path.dirname(REPO_ROOT),
            os.path.join(REPO_ROOT, ".upstream"), os.path.join(REPO_ROOT, "plugin", "ars"),
            os.path.join(REPO_ROOT, "scripts", "ars"), os.path.join(REPO_ROOT, "tests", "ars"),
            os.path.join(REPO_ROOT, ".git", "ars"),
            os.path.join(home, ".gemini", "config"), os.path.join(home, ".gemini", "config", "sub"),
            os.path.join(home, ".gemini"),
            os.path.join(home, ".gemini", "config", "plugins", "academic-research-suite"),
            os.path.join(home, ".gemini", "config", "plugins", "academic-research-suite", "sub"),
            os.path.join(home, "Zotero"), os.path.join(home, "Zotero", "storage"),
            home, *((r"D:\ego-skills", r"D:\ego-skills\sub") if os.name == "nt" else ()),
        ]
        for bad in bad_targets:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    sync.resolve_and_validate_target(bad, lock, repo_root=REPO_ROOT, env={})

    def test_junction_target_and_ancestor_rejected(self) -> None:
        lock = sync.load_lock_data(LOCK_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            real_dir, junc = os.path.join(tmp, "real_dir"), os.path.join(tmp, "junc_dir")
            os.makedirs(real_dir)
            if os.name == "nt":
                proc = subprocess.run(["cmd", "/c", "mklink", "/J", junc, real_dir], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)
            else:
                os.symlink(real_dir, junc)
            try:
                for candidate in (junc, os.path.join(junc, "nested")):
                    res = sync.run_sync(target=candidate, lock_data=lock, repo_root=REPO_ROOT, env={})
                    self.assertEqual(res["exit_code"], 3)
                    self.assertEqual(res["status"], "UNSAFE_PATH")
            finally:
                if os.path.lexists(junc):
                    os.rmdir(junc) if os.name == "nt" else os.unlink(junc)


class TestOfflineBareSyncAndAnomalies(unittest.TestCase):
    def setUp(self) -> None:
        self.root = tempfile.mkdtemp(prefix="m2_sync_test_")
        self.addCleanup(sync._rmtree_force, self.root)
        self.real_lock = sync.load_lock_data(LOCK_PATH)
        self.bare, self.test_lock, self.old_commit = _create_temp_bare_repo(
            os.path.join(self.root, "remote"), self.real_lock
        )

    def test_dry_run_apply_sparse_idempotent_verify_and_cli(self) -> None:
        target = os.path.join(self.root, "parent_new", "ars_checkout")
        dry = sync.run_sync(target=target, repo_url=self.bare, apply=False, lock_data=self.test_lock, env={})
        self.assertEqual(dry["exit_code"], 0)
        self.assertEqual(dry["status"], "PLANNED_SYNC")
        self.assertFalse(os.path.exists(os.path.dirname(target)))

        applied = sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})
        self.assertEqual(applied["exit_code"], 0, applied["errors"])
        self.assertEqual(applied["status"], "APPLIED")
        self.assertFalse(os.path.exists(os.path.join(target, "academic-pipeline")))
        self.assertFalse(os.path.exists(os.path.join(target, "scripts")))
        self.assertFalse(os.path.exists(os.path.join(target, "sr-screener", "scripts")))

        verified = sync.run_sync(target=target, verify_only=True, lock_data=self.test_lock, env={})
        self.assertEqual(verified["exit_code"], 0, verified["errors"])
        self.assertEqual(verified["status"], "VERIFIED")

        sync._rmtree_force(self.bare)
        idem = sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})
        self.assertEqual(idem["exit_code"], 0, idem["errors"])
        self.assertEqual(idem["status"], "UP_TO_DATE")

        ext_cwd = os.path.join(self.root, "ext cwd")
        os.makedirs(ext_cwd)
        cli = subprocess.run(
            [sys.executable, "-I", "-B", os.path.join(SCRIPTS_DIR, "upstream_ars_sync.py"),
             "--target", os.path.join(self.root, "nonexistent_cli"), "--json"],
            cwd=ext_cwd, capture_output=True, text=True, check=False,
        )
        self.assertEqual(cli.returncode, 0, cli.stderr)
        self.assertEqual(json.loads(cli.stdout)["status"], "PLANNED_SYNC")

    def test_crlf_sha_missing_extra_and_inner_junction_fail(self) -> None:
        target = os.path.join(self.root, "chk")
        res = sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})
        self.assertEqual(res["exit_code"], 0, res["errors"])

        lic = os.path.join(target, "LICENSE")
        orig_lic = _read_bytes(lic)
        _write_bytes(lic, orig_lic.replace(b"\n", b"\r\n"))
        r_crlf = sync.run_sync(target=target, verify_only=True, lock_data=self.test_lock, env={})
        self.assertEqual(r_crlf["exit_code"], 4)
        self.assertTrue(any("Byte/SHA mismatch" in e or "CRLF" in e for e in r_crlf["errors"]))
        _write_bytes(lic, orig_lic)

        extra = os.path.join(target, "sr-screener", "scripts", "evil.py")
        _write_bytes(extra, b"print(1)\n")
        self.assertEqual(sync.run_sync(target=target, verify_only=True, lock_data=self.test_lock, env={})["exit_code"], 4)
        os.unlink(extra)
        os.rmdir(os.path.dirname(extra))

        outside = os.path.join(self.root, "outside_dir")
        os.makedirs(outside)
        inner_junc = os.path.join(target, "shared", "evil_junc")
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", inner_junc, outside], check=True, capture_output=True)
        else:
            os.symlink(outside, inner_junc)
        self.assertEqual(sync.run_sync(target=target, verify_only=True, lock_data=self.test_lock, env={})["exit_code"], 4)
        os.rmdir(inner_junc) if os.name == "nt" else os.unlink(inner_junc)

        os.unlink(os.path.join(target, "NOTICE.md"))
        self.assertEqual(sync.run_sync(target=target, verify_only=True, lock_data=self.test_lock, env={})["exit_code"], 4)

    def test_tag_commit_mismatch_and_unmanaged_refusal(self) -> None:
        bad_lock = copy.deepcopy(self.test_lock)
        bad_lock["upstream"]["commit"] = "0" * 40
        target = os.path.join(self.root, "bad_tag_target")
        self.assertNotEqual(
            sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=bad_lock, env={})["exit_code"], 0
        )
        self.assertFalse(os.path.exists(target))

        unmanaged = os.path.join(self.root, "unmanaged")
        _write_bytes(os.path.join(unmanaged, "user_notes.txt"), b"keep me\n")
        r_unm = sync.run_sync(target=unmanaged, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})
        self.assertEqual(r_unm["status"], "REFUSED_UNMANAGED")
        self.assertTrue(os.path.exists(os.path.join(unmanaged, "user_notes.txt")))

        m_dir = os.path.join(self.root, "managed_dirty")
        sync.run_sync(target=m_dir, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})
        _write_bytes(os.path.join(m_dir, "LICENSE"), b"modified\n")
        _write_bytes(os.path.join(m_dir, "stray_untracked.txt"), b"stray\n")
        self.assertEqual(
            sync.run_sync(target=m_dir, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})["status"],
            "REFUSED_UNMANAGED",
        )

        file_target = os.path.join(self.root, "regular_file")
        _write_bytes(file_target, b"x")
        self.assertNotEqual(sync.run_sync(target=file_target, lock_data=self.test_lock, env={})["exit_code"], 0)

    def _checkout_old(self, name: str) -> str:
        target = os.path.join(self.root, name)
        os.makedirs(target)
        for args in (
            ("init",), ("remote", "add", "origin", self.bare),
            ("fetch", "--depth", "1", "--no-tags", "origin", "refs/tags/v0.9.0:refs/tags/v0.9.0"),
            ("checkout", "--detach", self.old_commit),
        ):
            _git_iso(target, *args)
        return target

    def test_mid_swap_failure_rolls_back_to_old_checkout(self) -> None:
        target = self._checkout_old("rollback_target")
        real_rename, calls = os.rename, {"count": 0}

        def _flaky_rename(src: str, dst: str) -> None:
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError("Simulated mid-swap rename failure")
            real_rename(src, dst)

        with mock.patch("os.rename", side_effect=_flaky_rename):
            res = sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})
        self.assertEqual((res["status"], res["exit_code"]), ("SYNC_FAILED", 1))
        self.assertTrue(any("rolled back cleanly" in e for e in res["errors"]))
        self.assertEqual(_read_bytes(os.path.join(target, "LICENSE")), b"old-license\n")
        self.assertEqual(_git_iso(target, "rev-parse", "HEAD"), self.old_commit)

    def test_offline_env_clean_filter_and_split_index_readonly(self) -> None:
        off_env = sync.git_ops.build_isolated_git_env({"PATH": "C:\\Windows", "GIT_ALLOW_PROTOCOL": "file"}, offline=True)
        self.assertEqual((off_env["GIT_NO_LAZY_FETCH"], off_env["GIT_ALLOW_PROTOCOL"]), ("1", "ars-offline-deny"))
        on_env = sync.git_ops.build_isolated_git_env({"GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "file"})
        self.assertNotIn("GIT_NO_LAZY_FETCH", on_env)
        self.assertNotIn("GIT_ALLOW_PROTOCOL", on_env)

        target = self._checkout_old("clean_filter_target")
        _git_iso(target, "update-index", "--split-index")
        marker, probe = os.path.join(self.root, "clean_filter_ran.flag"), os.path.join(self.root, "clean_probe.py")
        _write_bytes(probe, f"import sys\nopen({marker!r}, 'w', encoding='utf-8').write('ran')\nsys.stdout.buffer.write(sys.stdin.buffer.read())\n".encode("utf-8"))
        _git_iso(target, "config", "filter.probe.clean", f'"{sys.executable.replace(chr(92), "/")}" -I -B "{probe.replace(chr(92), "/")}"')
        _write_bytes(os.path.join(target, ".git", "info", "attributes"), b"* filter=probe\n")
        lic = os.path.join(target, "LICENSE")
        os.utime(lic, (os.stat(lic).st_atime + 60, os.stat(lic).st_mtime + 60))
        shared = [os.path.join(target, ".git", n) for n in os.listdir(os.path.join(target, ".git")) if n.startswith("sharedindex.")]
        self.assertEqual(len(shared), 1)
        os.utime(shared[0], (os.stat(shared[0]).st_atime - 60, os.stat(shared[0]).st_mtime - 60))
        idx_mtime_before = os.stat(shared[0]).st_mtime

        self.assertEqual(sync.verify_managed_checkout(target, self.bare), [])
        dry = sync.run_sync(target=target, repo_url=self.bare, apply=False, lock_data=self.test_lock, env={})
        self.assertEqual(dry["status"], "PLANNED_UPGRADE", dry["errors"])
        self.assertFalse(os.path.exists(marker), "clean filter executed on read-only path")
        self.assertEqual(os.stat(shared[0]).st_mtime, idx_mtime_before)
        subprocess.run(["git", "-C", target, "status", "--porcelain"], env=sync.git_ops.build_isolated_git_env(), capture_output=True, check=False)
        self.assertTrue(os.path.exists(marker), "Sanity probe failed: clean filter did not trigger under git status")

    def test_verify_only_json_converges_oserror_to_exit_4(self) -> None:
        target = os.path.join(self.root, "verify_oserror")
        self.assertEqual(sync.run_sync(target=target, repo_url=self.bare, apply=True, lock_data=self.test_lock, env={})["status"], "APPLIED")
        with mock.patch.object(sync, "load_lock_data", return_value=self.test_lock):
            for patch_target, exc, token in (
                ("os.scandir", PermissionError("scan denied"), "scan denied"),
                ("subprocess.run", FileNotFoundError("git missing"), "git missing"),
            ):
                with self.subTest(patch_target=patch_target):
                    buf = io.StringIO()
                    with mock.patch(patch_target, side_effect=exc), contextlib.redirect_stdout(buf):
                        rc = sync.main(["--verify-only", "--json", "--target", target])
                    payload = json.loads(buf.getvalue())
                    self.assertEqual((rc, payload["status"], payload["exit_code"]), (4, "VERIFY_FAILED", 4))
                    self.assertTrue(any(token in e for e in payload["errors"]), payload["errors"])


if __name__ == "__main__":
    unittest.main()
