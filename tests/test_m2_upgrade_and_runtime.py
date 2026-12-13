#!/usr/bin/env python3
"""Offline M2 integration tests: isolated bundle, M1->M2 atomic upgrade, and runtime verifier."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS_DIR = REPO_ROOT / "scripts"
REPO_PLUGIN = REPO_ROOT / "plugin"
CHECK_GATES = SCRIPTS_DIR / "check_gates.py"
DEPLOY_PLUGIN = SCRIPTS_DIR / "deploy_plugin.py"
M1_TESTS = REPO_ROOT / "tests" / "test_m1_gates_and_upgrade.py"

LEGACY_BUNDLE = ("payload_policy.py", "deploy_journal.py", "check_gates.py", "deploy_upgrade.py", "deploy_plugin.py")
M2_BUNDLE = (*LEGACY_BUNDLE, "check_upstream_ars.py")
EXPECTED_SKILL_COUNTS = {
    "ars-deep-research": 17, "ars-sr-screener": 14, "ars-academic-paper": 18, "ars-paper-reviewer": 17,
}


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m1 = _load_mod("test_m1_upgrade_helpers", M1_TESTS)
m0 = m1.m0


def run_py(script: Path, *args: str, cwd: Path | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-B", str(script), *args],
        cwd=str(cwd) if cwd else None, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )


def make_full_m1_plugin(pdir: Path) -> None:
    m1.make_m1_plugin(pdir, version="0.2.0")
    for tool_name in ("mineru_archive.py", "mineru_inputs.py"):
        m0.write_utf8(pdir / "tools" / tool_name, "def helper() -> bool:\n    return True\n")
    for slug in ("paper-search-cli", "ego-literature-download", "zotero-cli"):
        m0.write_utf8(
            pdir / "skills" / slug / "SKILL.md",
            f'---\nname: {slug}\ndescription: "M1 {slug} skill."\n---\n\n# {slug}\n',
        )


def extract_baseline_m1_plugin(dest_parent: Path) -> Path:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "archive", "--format=tar", "f8484b7d4b900cc2a3b0da222bf04b16023acea2", "plugin"],
        capture_output=True, check=True,
    )
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tf:
        tf.extractall(dest_parent, filter="data")
    return dest_parent / "plugin"


def make_synthetic_upstream_and_manifest(base: Path, installed_plugin: Path) -> Path:
    manifest = _load_mod("real_ars_manifest", REPO_PLUGIN / "tools" / "upstream_ars_manifest.py")
    synth_up = base / "合成 上游目录"
    entries: list[tuple[str, int, str]] = []
    for rel, _, _ in manifest.CLOSURE_FILES:
        body = f"# synthetic upstream file\npath={rel}\n".encode("utf-8")
        dst = synth_up / Path(*rel.split("/"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(body)
        entries.append((rel, len(body), hashlib.sha256(body).hexdigest()))
    src_text = (REPO_PLUGIN / "tools" / "upstream_ars_manifest.py").read_text(encoding="utf-8")
    start = src_text.index("CLOSURE_FILES: tuple[tuple[str, int, str], ...] = (")
    end = src_text.index("\n\ndef to_lock_dict", start)
    lines = ["CLOSURE_FILES: tuple[tuple[str, int, str], ...] = ("]
    lines.extend(f'    ({p!r}, {sz}, {sha!r}),' for p, sz, sha in entries)
    lines.append(")")
    patched = src_text[:start] + "\n".join(lines) + src_text[end:]
    m0.write_utf8(installed_plugin / "tools" / "upstream_ars_manifest.py", patched)
    return synth_up


class TestM2UpgradeAndRuntime(unittest.TestCase):
    def test_out_of_repo_bundle_legacy_and_m2_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            outside = base / "仓外 运行目录"
            outside.mkdir()
            legacy_dir = base / "legacy_scripts"
            legacy_dir.mkdir()
            for fname in LEGACY_BUNDLE:
                shutil.copy2(SCRIPTS_DIR / fname, legacy_dir / fname)
            src_m1 = base / "src_m1"
            make_full_m1_plugin(src_m1)

            ok_m1 = run_py(legacy_dir / "check_gates.py", "--plugin-dir", str(src_m1), cwd=outside)
            self.assertEqual(ok_m1.returncode, 0, ok_m1.stderr)

            fail_m2 = run_py(legacy_dir / "check_gates.py", "--plugin-dir", str(REPO_PLUGIN), cwd=outside)
            self.assertNotEqual(fail_m2.returncode, 0)
            self.assertIn("check_upstream_ars.py", fail_m2.stderr)

            fail_repo = run_py(legacy_dir / "check_gates.py", "--repo-root", str(REPO_ROOT), cwd=outside)
            self.assertNotEqual(fail_repo.returncode, 0)
            self.assertIn("check_upstream_ars.py", fail_repo.stderr)

            fail_ver = run_py(
                legacy_dir / "check_gates.py", "--plugin-dir", str(src_m1), "--verify-upstream", cwd=outside
            )
            self.assertNotEqual(fail_ver.returncode, 0)
            self.assertIn("check_upstream_ars.py", fail_ver.stderr)

            m2_dir = base / "bundle" / "scripts"
            m2_dir.mkdir(parents=True)
            for fname in M2_BUNDLE:
                shutil.copy2(SCRIPTS_DIR / fname, m2_dir / fname)
            ok_m2 = run_py(m2_dir / "check_gates.py", "--plugin-dir", str(REPO_PLUGIN), cwd=outside)
            self.assertEqual(ok_m2.returncode, 0, ok_m2.stderr)
            tgt = base / "preview_tgt" / "academic-research-suite"
            dry = run_py(
                m2_dir / "deploy_plugin.py", "--source", str(REPO_PLUGIN), "--target", str(tgt), cwd=outside
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse(tgt.exists())

    def test_m1_v020_to_m2_v030_isolated_atomic_upgrade_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_m1 = extract_baseline_m1_plugin(base)
            tgt = base / "installed" / "academic-research-suite"

            fresh = run_py(DEPLOY_PLUGIN, "--source", str(src_m1), "--target", str(tgt), "--apply")
            self.assertEqual(fresh.returncode, 0, fresh.stderr)

            refused = run_py(DEPLOY_PLUGIN, "--source", str(REPO_PLUGIN), "--target", str(tgt), "--apply")
            self.assertNotEqual(refused.returncode, 0)

            preview = run_py(DEPLOY_PLUGIN, "--source", str(REPO_PLUGIN), "--target", str(tgt), "--upgrade")
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertIn("+ tools/upstream_ars_verify.py", preview.stdout)
            self.assertIn("+ skills/ars-deep-research/SKILL.md", preview.stdout)
            self.assertFalse((tgt / "tools" / "upstream_ars_verify.py").exists())

            up = run_py(DEPLOY_PLUGIN, "--source", str(REPO_PLUGIN), "--target", str(tgt), "--apply", "--upgrade")
            self.assertEqual(up.returncode, 0, up.stderr)
            self.assertEqual(run_py(CHECK_GATES, "--plugin-dir", str(tgt)).returncode, 0)
            pmeta = json.loads((tgt / "plugin.json").read_text(encoding="utf-8"))
            self.assertEqual(pmeta["version"], "0.3.1")
            self.assertTrue((tgt / "skills" / "ars-deep-research" / "references" / "reading-and-report-guide.md").is_file())
            for slug in EXPECTED_SKILL_COUNTS:
                self.assertTrue((tgt / "skills" / slug / "SKILL.md").is_file())
            self.assertTrue((tgt / "tools" / "mineru_cloud.py").is_file())
            self.assertTrue((tgt / "tools" / "mineru_archive.py").is_file())
            self.assertTrue((tgt / "tools" / "upstream_ars_verify.py").is_file())

            idem = run_py(
                DEPLOY_PLUGIN, "--source", str(REPO_PLUGIN), "--target", str(tgt), "--apply", "--upgrade"
            )
            self.assertEqual(idem.returncode, 0, idem.stderr)
            self.assertIn("idempotent", idem.stdout.lower())

    def test_modified_whitelisted_file_during_staging_and_unowned_file_blocked(self) -> None:
        deploy_mod = _load_mod("m2_deploy_mod", DEPLOY_PLUGIN)
        upgrade_mod = deploy_mod.upgrade
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src_m1 = base / "src_m1"
            tgt = base / "installed" / "academic-research-suite"
            make_full_m1_plugin(src_m1)
            self.assertEqual(
                run_py(DEPLOY_PLUGIN, "--source", str(src_m1), "--target", str(tgt), "--apply").returncode, 0
            )

            real_stage = upgrade_mod.stage_and_verify_source

            def stage_then_modify_whitelisted(*args, **kwargs):
                real_stage(*args, **kwargs)
                m0.write_utf8(tgt / "README.md", "# Modified by user mid-staging\n")

            buf = io.StringIO()
            with (
                mock.patch.object(upgrade_mod, "stage_and_verify_source", side_effect=stage_then_modify_whitelisted),
                mock.patch.object(upgrade_mod.os, "rename") as rename_mock,
                contextlib.redirect_stderr(buf),
            ):
                rc = deploy_mod.main(
                    ["--source", str(REPO_PLUGIN), "--target", str(tgt), "--apply", "--upgrade"]
                )
            self.assertNotEqual(rc, 0)
            self.assertIn("Target changed during staging", buf.getvalue())
            rename_mock.assert_not_called()
            self.assertIn("Modified by user", (tgt / "README.md").read_text(encoding="utf-8"))

            m0.write_utf8(tgt / "unexpected_user_file.txt", "keep\n")
            blocked = run_py(
                DEPLOY_PLUGIN, "--source", str(REPO_PLUGIN), "--target", str(tgt), "--apply", "--upgrade"
            )
            self.assertNotEqual(blocked.returncode, 0)
            self.assertTrue((tgt / "unexpected_user_file.txt").is_file())

    def test_staging_m2_compliance_rejection_blocks_deploy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bad_src = base / "bad_m2_plugin"
            shutil.copytree(REPO_PLUGIN, bad_src)
            skill = bad_src / "skills" / "ars-deep-research" / "SKILL.md"
            m0.write_utf8(skill, skill.read_text(encoding="utf-8") + "\nCLAUDE_PLUGIN_ROOT\n")
            tgt = base / "dest" / "academic-research-suite"
            proc = run_py(DEPLOY_PLUGIN, "--source", str(bad_src), "--target", str(tgt), "--apply")
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("CLAUDE_PLUGIN_ROOT", proc.stderr)
            self.assertFalse(tgt.exists())

            deploy_mod = _load_mod("m2_deploy_stage_mod", DEPLOY_PLUGIN)
            upgrade_mod = deploy_mod.upgrade
            real_read_bytes = upgrade_mod.read_bytes
            stage_tgt = base / "stage_dest" / "academic-research-suite"
            suffix = os.path.join("skills", "ars-deep-research", "SKILL.md")

            def inject_stage_leak(path: str) -> bytes:
                raw = real_read_bytes(path)
                return raw + b"\nCLAUDE_PLUGIN_ROOT\n" if path.endswith(suffix) else raw

            buf = io.StringIO()
            with (
                mock.patch.object(upgrade_mod, "read_bytes", side_effect=inject_stage_leak),
                contextlib.redirect_stderr(buf),
            ):
                rc = deploy_mod.main(["--source", str(REPO_PLUGIN), "--target", str(stage_tgt), "--apply"])
            self.assertNotEqual(rc, 0)
            self.assertIn("Staged payload failed", buf.getvalue())
            self.assertIn("CLAUDE_PLUGIN_ROOT", buf.getvalue())
            self.assertFalse(stage_tgt.exists())

    def test_installed_runtime_verifier_from_chinese_space_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            installed = base / "插件 安装目录" / "academic-research-suite"
            work_cwd = base / "科研 工作区 测试"
            work_cwd.mkdir(parents=True)
            deploy = run_py(DEPLOY_PLUGIN, "--source", str(REPO_PLUGIN), "--target", str(installed), "--apply")
            self.assertEqual(deploy.returncode, 0, deploy.stderr)

            verifier = installed / "tools" / "upstream_ars_verify.py"
            clean_env = {k: v for k, v in os.environ.items() if k != "ARS_UPSTREAM_DIR"}

            p_nc = run_py(verifier, "--no-default-fallback", "--json", cwd=work_cwd, env=clean_env)
            self.assertEqual(p_nc.returncode, 2, p_nc.stderr)
            self.assertEqual(json.loads(p_nc.stdout)["status"], "NOT_CONFIGURED")

            missing_dir = base / "missing_upstream"
            p_ns = run_py(verifier, "--upstream-dir", str(missing_dir), "--json", cwd=work_cwd, env=clean_env)
            self.assertEqual(p_ns.returncode, 2, p_ns.stderr)
            ns_data = json.loads(p_ns.stdout)
            self.assertEqual(ns_data["status"], "NOT_SYNCED")
            self.assertIn("upstream_ars_sync.py", ns_data["remediation"])

            p_un = run_py(verifier, "--upstream-dir", "relative/upstream", "--json", cwd=work_cwd, env=clean_env)
            self.assertEqual(p_un.returncode, 3, p_un.stderr)
            self.assertEqual(json.loads(p_un.stdout)["status"], "UNSAFE_PATH")

            empty_dir = base / "empty_dir"
            empty_dir.mkdir()
            p_if = run_py(verifier, "--upstream-dir", str(empty_dir), "--json", cwd=work_cwd, env=clean_env)
            self.assertEqual(p_if.returncode, 4, p_if.stderr)
            self.assertEqual(json.loads(p_if.stdout)["status"], "INTEGRITY_FAILED")

            synth_up = make_synthetic_upstream_and_manifest(base, installed)
            for slug, expected_count in EXPECTED_SKILL_COUNTS.items():
                p_ok = run_py(
                    verifier, "--upstream-dir", str(synth_up), "--skill", slug, "--json", cwd=work_cwd, env=clean_env
                )
                self.assertEqual(p_ok.returncode, 0, f"{slug}: {p_ok.stdout} {p_ok.stderr}")
                payload = json.loads(p_ok.stdout)
                self.assertEqual(payload["status"], "OK")
                self.assertEqual(payload["verified_count"], 42)
                self.assertEqual(len(payload["readable_files"]), expected_count)
                self.assertTrue(all(os.path.isabs(p) and os.path.isfile(p) for p in payload["readable_files"]))

    def test_m1_gate_boundaries_and_router_in_v031_plugin(self) -> None:
        pmeta = json.loads((REPO_PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(pmeta["version"], "0.3.1")
        self.assertEqual(len(pmeta["suggestedPrompts"]), 3)
        for prompt in pmeta["suggestedPrompts"]:
            self.assertFalse("ego-literature-download" in prompt and "MinerU" in prompt)

        router = (REPO_PLUGIN / "skills" / "research-workflow" / "SKILL.md").read_text(encoding="utf-8")
        for required in (
            "doi_match == true", "title_match == true", "doi_evidence", "MINERU_API_TOKEN", "Windows 用户环境变量",
            "ZOTERO_LOCAL", "zotero-cli plugin", "<PLUGIN_ROOT>\\tools\\mineru_cloud.py", "upstream_ars_verify.py",
            "[M1 交接请求 — 已暂停，等待您确认]", "academic-pipeline", "ARS_CROSS_MODEL", "M3 暂未启用",
            "分片抽卡片", "ego-zotero-connector", *EXPECTED_SKILL_COUNTS.keys(),
        ):
            self.assertIn(required, router, f"Missing router boundary clause: {required}")
        guide = (REPO_PLUGIN / "skills" / "ars-deep-research" / "references" / "reading-and-report-guide.md").read_text(encoding="utf-8")
        self.assertEqual([k for k in ("cards/", "谁干了什么", "文末附录", "本次纳入清单") if k not in guide], [])
        for rel in ("research-workflow/SKILL.md", "ego-literature-download/SKILL.md"):
            sec, s2, _ = (REPO_PLUGIN / "skills" / rel).read_text(encoding="utf-8").split("单字段命中", 1)[1].partition("**无 DOI")
            self.assertEqual([k for k in ("doi_evidence", "in_references == false", "建议放行", "证据不足强制止损", "严禁列入「建议放行」或纳入一句批量放行", "均未出现与期望 DOI 完全一致的 DOI", "证据不足·不予放行", "互相矛盾的 DOI 候选", "首页扫描模糊") if k not in sec] if s2 else ["**无 DOI"], [], rel)

    def test_check_gates_line_budget_and_gbk_safe_output(self) -> None:
        self.assertLessEqual(len(CHECK_GATES.read_text(encoding="utf-8").splitlines()), 337)
        with tempfile.TemporaryDirectory() as tmp:
            bad_unicode = Path(tmp) / "non_gbk_\u2603_plugin"
            env = {**os.environ, "PYTHONIOENCODING": "gbk:strict"}
            proc = subprocess.run(
                [sys.executable, "-I", "-B", str(CHECK_GATES), "--plugin-dir", str(bad_unicode)],
                env=env, capture_output=True, check=False,
            )
            stderr_txt = proc.stderr.decode("gbk", errors="replace")
            self.assertNotEqual(proc.returncode, 0)
            self.assertNotIn("UnicodeEncodeError", stderr_txt)
            self.assertNotIn("Traceback", stderr_txt)
            self.assertIn("GATE FAIL:", stderr_txt)

    def test_isolated_repo_default_plugin_blocks_legacy_bypass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            iso_scripts = base / "isolated_repo" / "scripts"
            iso_scripts.mkdir(parents=True)
            for fname in ("check_gates.py", "payload_policy.py"):
                shutil.copy2(SCRIPTS_DIR / fname, iso_scripts / fname)
            iso_plugin = base / "isolated_repo" / "plugin"
            make_full_m1_plugin(iso_plugin)
            ext_m1 = base / "external_m1"
            make_full_m1_plugin(ext_m1)

            fail = run_py(iso_scripts / "check_gates.py", "--plugin-dir", str(iso_plugin), cwd=base)
            self.assertNotEqual(fail.returncode, 0)
            self.assertIn("Missing required sibling module", fail.stderr)

            ok = run_py(iso_scripts / "check_gates.py", "--plugin-dir", str(ext_m1), cwd=base)
            self.assertEqual(ok.returncode, 0, ok.stderr)


if __name__ == "__main__":
    unittest.main()
