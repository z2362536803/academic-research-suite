#!/usr/bin/env python3
"""Offline tests for M2 manifest, runtime verifier, and compliance gates."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "plugin" / "tools"
SCRIPTS_DIR = REPO_ROOT / "scripts"


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


manifest_mod = _load_mod("upstream_ars_manifest", TOOLS_DIR / "upstream_ars_manifest.py")
check_ars_mod = _load_mod("check_upstream_ars", SCRIPTS_DIR / "check_upstream_ars.py")


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _git(cwd: Path, *args: str) -> str:
    env = os.environ.copy()
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
    proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, env=env, check=True)
    return proc.stdout.decode("utf-8").strip()


def _make_junction(link: Path, target: Path) -> None:
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=True)


def _build_synthetic_upstream(base: Path) -> tuple[Path, Path]:
    """Create a 42-file git upstream tree and matching isolated verifier bundle."""
    upstream = base / "科研 上游" / "ars"
    upstream.mkdir(parents=True)
    _git(upstream, "init")
    _git(upstream, "config", "user.email", "test@example.local")
    _git(upstream, "config", "user.name", "Test")
    _git(upstream, "config", "core.autocrlf", "false")

    entries: list[tuple[str, int, str]] = []
    for idx, (rel, _, _) in enumerate(manifest_mod.CLOSURE_FILES):
        raw = f"synthetic-{idx}:{rel}\n".encode("utf-8")
        fpath = upstream / Path(*rel.split("/"))
        fpath.parent.mkdir(parents=True, exist_ok=True)
        fpath.write_bytes(raw)
        entries.append((rel, len(raw), hashlib.sha256(raw).hexdigest()))
    _git(upstream, "add", "-A")
    _git(upstream, "commit", "-m", "pinned")
    head_sha = _git(upstream, "rev-parse", "HEAD")

    tool_dir = base / "安装 插件" / "tools"
    tool_dir.mkdir(parents=True)
    shutil.copy2(TOOLS_DIR / "upstream_ars_verify.py", tool_dir / "upstream_ars_verify.py")
    _write_synthetic_manifest(tool_dir / "upstream_ars_manifest.py", head_sha, entries, base / "missing-default")
    return upstream, tool_dir / "upstream_ars_verify.py"


def _write_synthetic_manifest(path: Path, commit: str, entries: list[tuple[str, int, str]], default_dir: Path) -> None:
    meta = dict(manifest_mod.UPSTREAM_META, commit=commit)
    storage = dict(manifest_mod.STORAGE_META, default_absolute_dir=str(default_dir))
    src = (
        f"SCHEMA_VERSION = 1\n"
        f"UPSTREAM_META = {meta!r}\n"
        f"STORAGE_META = {storage!r}\n"
        f"EXCLUDED_UPSTREAM_SKILLS = {manifest_mod.EXCLUDED_UPSTREAM_SKILLS!r}\n"
        f"COMPLIANCE_FILES = {manifest_mod.COMPLIANCE_FILES!r}\n"
        f"SHARED_FILES = {manifest_mod.SHARED_FILES!r}\n"
        f"BRIDGE_SKILLS = {manifest_mod.BRIDGE_SKILLS!r}\n"
        f"CLOSURE_FILES = {tuple(entries)!r}\n"
        "def to_lock_dict():\n"
        "    return {'schema_version': SCHEMA_VERSION, 'upstream': dict(UPSTREAM_META), 'storage': dict(STORAGE_META),\n"
        "            'excluded_upstream_skills': list(EXCLUDED_UPSTREAM_SKILLS), 'compliance_files': list(COMPLIANCE_FILES),\n"
        "            'shared_files': list(SHARED_FILES), 'bridge_skills': BRIDGE_SKILLS,\n"
        "            'files': [{'path': p, 'bytes': b, 'sha256': h} for p, b, h in CLOSURE_FILES]}\n"
    )
    _write_lf(path, src)


def _run_verify(verifier: Path, *args: str, cwd: Path | None = None, env_over: dict[str, str] | None = None):
    env = os.environ.copy()
    env.pop("ARS_UPSTREAM_DIR", None)
    if env_over:
        env.update(env_over)
    proc = subprocess.run(
        [sys.executable, "-I", "-B", str(verifier), *args],
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        check=False,
    )
    out = proc.stdout.decode("utf-8", errors="replace").strip()
    return proc.returncode, (json.loads(out) if "--json" in args and out else out)


def _make_valid_m2_fixture(base: Path) -> tuple[Path, Path]:
    repo = base / "repo"
    plugin = repo / "plugin"
    (repo / "scripts").mkdir(parents=True)
    (plugin / "tools").mkdir(parents=True)
    _write_lf(repo / "scripts" / "upstream_ars_lock.json", json.dumps(manifest_mod.to_lock_dict(), indent=2) + "\n")
    shutil.copy2(TOOLS_DIR / "upstream_ars_manifest.py", plugin / "tools" / "upstream_ars_manifest.py")
    shutil.copy2(TOOLS_DIR / "upstream_ars_verify.py", plugin / "tools" / "upstream_ars_verify.py")

    tp_text = (
        "# Third-Party\nM2 已启用: Cheng-I Wu (Imbad0202), Copyright (c) 2026 Cheng-I Wu, "
        "v3.24.5, 74453f859a4625954e5d2a7dd30c5d716842d060, 10.5281/zenodo.20696614, "
        "0009-0008-9523-0103, CC-BY-NC 4.0, https://creativecommons.org/licenses/by-nc/4.0/, "
        "仅限非商业, 按原样提供无担保, 无背书.\n"
    )
    _write_lf(repo / "THIRD_PARTY.md", tp_text)
    _write_lf(plugin / "plugin.json", json.dumps({"name": "academic-research-suite", "displayName": "ARS", "version": "0.3.0", "description": "M2", "suggestedPrompts": ["p1"]}) + "\n")
    _write_lf(plugin / "README.md", "Cheng-I Wu Imbad0202 Copyright (c) 2026 Cheng-I Wu v3.24.5 74453f859a4625954e5d2a7dd30c5d716842d060 https://creativecommons.org/licenses/by-nc/4.0/ 非商业 无担保 无背书\n")
    for slug in manifest_mod.BRIDGE_SKILLS:
        _write_lf(plugin / "skills" / slug / "SKILL.md", f"---\nname: {slug}\ndescription: \"test\"\n---\nupstream_ars_verify.py\n[M1 交接请求 — 已暂停，等待您确认]\nARS_CROSS_MODEL\nacademic-pipeline\n非商业\n")
        _write_lf(plugin / "skills" / slug / "references" / "modes-and-attribution.md", "MIT Cheng-I Wu Imbad0202 Copyright (c) 2026 Cheng-I Wu v3.24.5 74453f859a4625954e5d2a7dd30c5d716842d060 https://github.com/Imbad0202/academic-research-skills 0009-0008-9523-0103 10.5281/zenodo.20696614 https://creativecommons.org/licenses/by-nc/4.0/ 非商业 无担保 无背书\n")
    return repo, plugin


class TestM2ComplianceGates(unittest.TestCase):
    def test_manifest_closure_integrity(self) -> None:
        self.assertEqual(manifest_mod.SCHEMA_VERSION, 1)
        self.assertEqual(len(manifest_mod.CLOSURE_FILES), 42)
        self.assertEqual(sum(sz for _, sz, _ in manifest_mod.CLOSURE_FILES), 645566)
        paths = [p for p, _, _ in manifest_mod.CLOSURE_FILES]
        self.assertEqual(len(set(paths)), 42)
        for _, sz, sha in manifest_mod.CLOSURE_FILES:
            self.assertGreater(sz, 0)
            self.assertRegex(sha, r"^[0-9a-f]{64}$")
        union = set(manifest_mod.COMPLIANCE_FILES) | set(manifest_mod.SHARED_FILES)
        for cfg in manifest_mod.BRIDGE_SKILLS.values():
            union.update(cfg["closure_files"])
        self.assertEqual(set(paths), union)
        lock = manifest_mod.to_lock_dict()
        self.assertEqual(len(lock["files"]), 42)

    def test_verifier_ok_skill_filter_and_index_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            upstream, verifier = _build_synthetic_upstream(base)
            cwd = base / "工作 目录"
            cwd.mkdir()
            idx_before = (upstream / ".git" / "index").read_bytes()

            rc, data = _run_verify(verifier, "--upstream-dir", str(upstream), "--require-git", "--json", cwd=cwd)
            self.assertEqual(rc, 0, data)
            self.assertEqual(data["status"], "OK")
            self.assertEqual(data["verified_count"], 42)
            self.assertEqual(len(data["readable_files"]), 42)
            self.assertEqual((upstream / ".git" / "index").read_bytes(), idx_before)

            rc2, data2 = _run_verify(verifier, "--skill", "ars-sr-screener", "--json", cwd=cwd, env_over={"ARS_UPSTREAM_DIR": str(upstream)})
            self.assertEqual(rc2, 0, data2)
            self.assertEqual(len(data2["readable_files"]), 14)
            self.assertTrue(all(Path(p).is_absolute() for p in data2["readable_files"]))

    def test_verifier_exit_code_2_and_3(self) -> None:
        real_verifier = TOOLS_DIR / "upstream_ars_verify.py"
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            rc, data = _run_verify(real_verifier, "--no-default-fallback", "--json")
            self.assertEqual((rc, data["status"]), (2, "NOT_CONFIGURED"))
            self.assertIn("upstream_ars_sync.py", data["remediation"])

            rc2, data2 = _run_verify(real_verifier, "--upstream-dir", str(base / "missing"), "--json")
            self.assertEqual((rc2, data2["status"]), (2, "NOT_SYNCED"))

            rc3, data3 = _run_verify(real_verifier, "--skill", "academic-pipeline", "--json")
            self.assertEqual((rc3, data3["status"]), (2, "INVALID_SKILL"))

            for bad in ("rel/path", "D:foo", r"\rootonly", r"\\server\share\x", ""):
                rc_u, data_u = _run_verify(real_verifier, "--upstream-dir", bad, "--json")
                self.assertEqual((rc_u, data_u["status"]), (3, "UNSAFE_PATH"), bad)

            real_dir = base / "real_target"
            real_dir.mkdir()
            junc = base / "junc_dir"
            _make_junction(junc, real_dir)
            try:
                rc_j, data_j = _run_verify(real_verifier, "--upstream-dir", str(junc), "--json")
                self.assertEqual((rc_j, data_j["status"]), (3, "UNSAFE_PATH"))
            finally:
                subprocess.run(["cmd", "/c", "rmdir", str(junc)], capture_output=True, check=False)

    def test_verifier_integrity_failures_code_4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            upstream, verifier = _build_synthetic_upstream(base)

            extra = upstream / "sr-screener" / "scripts" / "x.py"
            extra.parent.mkdir(parents=True, exist_ok=True)
            extra.write_text("print(1)\n", encoding="utf-8")
            rc, data = _run_verify(verifier, "--upstream-dir", str(upstream), "--json")
            self.assertEqual((rc, data["status"]), (4, "INTEGRITY_FAILED"))
            extra.unlink()
            extra.parent.rmdir()

            target = upstream / "LICENSE"
            orig_lic = target.read_bytes()
            target.write_bytes(orig_lic.replace(b"\n", b"\r\n"))
            rc_crlf, data_crlf = _run_verify(verifier, "--upstream-dir", str(upstream), "--json")
            self.assertEqual((rc_crlf, data_crlf["status"]), (4, "INTEGRITY_FAILED"))

            target.write_bytes(b"X" + orig_lic[1:])
            rc_sha, data_sha = _run_verify(verifier, "--upstream-dir", str(upstream), "--json")
            self.assertEqual((rc_sha, data_sha["status"]), (4, "INTEGRITY_FAILED"))
            target.write_bytes(orig_lic)

            (upstream / "NOTICE.md").unlink()
            rc_miss, data_miss = _run_verify(verifier, "--upstream-dir", str(upstream), "--json")
            self.assertEqual((rc_miss, data_miss["status"]), (4, "INTEGRITY_FAILED"))

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            upstream, verifier = _build_synthetic_upstream(base)
            lic_before = (upstream / "LICENSE").read_bytes()
            _git(upstream, "commit", "--allow-empty", "-m", "head-drift-only")
            self.assertEqual((upstream / "LICENSE").read_bytes(), lic_before)
            rc_h, data_h = _run_verify(verifier, "--upstream-dir", str(upstream), "--require-git", "--json")
            self.assertEqual((rc_h, data_h["status"]), (4, "INTEGRITY_FAILED"))
            self.assertEqual(data_h["verified_count"], 42)
            self.assertTrue(any("Git HEAD mismatch" in e for e in data_h["errors"]), data_h["errors"])

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            upstream, verifier = _build_synthetic_upstream(base)
            head_sha = _git(upstream, "rev-parse", "HEAD")
            new_lic = b"different-from-git-blob\n"
            (upstream / "LICENSE").write_bytes(new_lic)
            entries = [
                (p, len(new_lic), hashlib.sha256(new_lic).hexdigest()) if p == "LICENSE" else (p, b, h)
                for p, b, h in ((rel, (upstream / Path(*rel.split("/"))).stat().st_size, hashlib.sha256((upstream / Path(*rel.split("/"))).read_bytes()).hexdigest()) for rel, _, _ in manifest_mod.CLOSURE_FILES)
            ]
            _write_synthetic_manifest(verifier.parent / "upstream_ars_manifest.py", head_sha, entries, base / "missing")
            rc_b, data_b = _run_verify(verifier, "--upstream-dir", str(upstream), "--require-git", "--json")
            self.assertEqual((rc_b, data_b["status"]), (4, "INTEGRITY_FAILED"))
            self.assertTrue(any("LICENSE blob" in e for e in data_b["errors"]), data_b["errors"])

    def test_check_upstream_ars_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            m1 = base / "m1_plugin"
            m1.mkdir()
            _write_lf(m1 / "plugin.json", json.dumps({"name": "academic-research-suite", "displayName": "ARS", "version": "0.2.0", "description": "M1", "suggestedPrompts": ["p"]}))
            errs: list[str] = []
            check_ars_mod.check_plugin_upstream(str(m1), errs)
            self.assertEqual(errs, [])

            m2_min = base / "m2_missing"
            m2_min.mkdir()
            _write_lf(m2_min / "plugin.json", json.dumps({"name": "academic-research-suite", "displayName": "ARS", "version": "0.3.0", "description": "M2", "suggestedPrompts": ["p"]}))
            errs_min: list[str] = []
            check_ars_mod.check_plugin_upstream(str(m2_min), errs_min)
            self.assertTrue(any("upstream_ars_verify.py" in e for e in errs_min))
            self.assertTrue(any("ars-deep-research/SKILL.md" in e for e in errs_min))

            repo, plugin = _make_valid_m2_fixture(base)
            errs_ok: list[str] = []
            lock = check_ars_mod.check_repo_upstream(str(repo), errs_ok)
            check_ars_mod.check_plugin_upstream(str(plugin), errs_ok, repo_lock=lock)
            self.assertEqual(errs_ok, [])

            for bad_slug in ("academic-pipeline", "deep-research"):
                (plugin / "skills" / bad_slug).mkdir()
                errs_bad_dir: list[str] = []
                check_ars_mod.check_plugin_upstream(str(plugin), errs_bad_dir, repo_lock=lock)
                self.assertTrue(any(bad_slug in e for e in errs_bad_dir))
                (plugin / "skills" / bad_slug).rmdir()

            attr = plugin / "skills" / "ars-deep-research" / "references" / "modes-and-attribution.md"
            orig_attr = attr.read_text(encoding="utf-8")
            _write_lf(attr, orig_attr + "\nCLAUDE_PLUGIN_ROOT\n")
            errs_leak: list[str] = []
            check_ars_mod.check_plugin_upstream(str(plugin), errs_leak, repo_lock=lock)
            self.assertTrue(any("CLAUDE_PLUGIN_ROOT" in e for e in errs_leak))
            _write_lf(attr, orig_attr.replace("无背书", ""))
            errs_attr: list[str] = []
            check_ars_mod.check_plugin_upstream(str(plugin), errs_attr, repo_lock=lock)
            self.assertTrue(any("无背书" in e for e in errs_attr))
            _write_lf(attr, orig_attr)

            bad_lock = json.loads(json.dumps(lock))
            bad_lock["files"][0]["sha256"] = "0" * 64
            errs_drift: list[str] = []
            check_ars_mod.check_plugin_upstream(str(plugin), errs_drift, repo_lock=bad_lock)
            self.assertTrue(any("Lock drift" in e for e in errs_drift))

            upstream_real, verifier = _build_synthetic_upstream(base)
            shutil.copy2(verifier, plugin / "tools" / "upstream_ars_verify.py")
            shutil.copy2(verifier.parent / "upstream_ars_manifest.py", plugin / "tools" / "upstream_ars_manifest.py")
            leak_md = plugin / "skills" / "ars-deep-research" / "references" / "leak.md"
            shutil.copy2(upstream_real / "LICENSE", leak_md)
            errs_sha_leak: list[str] = []
            check_ars_mod.check_plugin_upstream(str(plugin), errs_sha_leak)
            self.assertTrue(any("SHA-256 matches" in e for e in errs_sha_leak))
            leak_md.unlink()
            synth_lock = _load_mod("synth_manifest", verifier.parent / "upstream_ars_manifest.py").to_lock_dict()
            synth_sha = hashlib.sha256(json.dumps(synth_lock, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
            sync_mod = check_ars_mod._load_sync_module()
            errs_ent: list[str] = []
            with (
                mock.patch.object(check_ars_mod, "_load_sync_module", return_value=sync_mod),
                mock.patch.object(sync_mod, "load_lock_data", return_value=synth_lock),
                mock.patch.object(check_ars_mod, "PINNED_LOCK_SHA256", synth_sha),
            ):
                check_ars_mod.verify_upstream_entity(str(repo), str(plugin), str(upstream_real), errs_ent)
            self.assertEqual(errs_ent, [])

            j_target = base / "j_target"
            j_target.mkdir()
            _make_junction(repo / ".upstream", j_target)
            try:
                errs_rep: list[str] = []
                check_ars_mod.check_repo_upstream(str(repo), errs_rep)
                self.assertTrue(any("Reparse point" in e for e in errs_rep))
            finally:
                subprocess.run(["cmd", "/c", "rmdir", str(repo / ".upstream")], capture_output=True, check=False)


if __name__ == "__main__":
    unittest.main()
