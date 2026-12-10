#!/usr/bin/env python3
"""Unit tests for M0 gates (check_gates.py) and safe deployment (deploy_plugin.py)."""

from __future__ import annotations

import importlib.util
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


def load_deploy_module():
    spec = importlib.util.spec_from_file_location("deploy_plugin", DEPLOY_PLUGIN)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_utf8(path: Path, content: str, bom: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = content.encode("utf-8")
    if bom:
        raw = b"\xef\xbb\xbf" + raw
    path.write_bytes(raw)


def valid_plugin_dict() -> dict[str, object]:
    return {
        "name": "academic-research-suite",
        "displayName": "Academic Research Suite",
        "version": "0.1.0",
        "description": "Lightweight academic research plugin.",
        "suggestedPrompts": ["Search literature", "Draft review"],
    }


def make_valid_plugin(plugin_dir: Path) -> None:
    write_utf8(
        plugin_dir / "plugin.json",
        json.dumps(valid_plugin_dict(), ensure_ascii=False, indent=2) + "\n",
    )
    write_utf8(plugin_dir / "README.md", "# Academic Research Suite\n\nM0 skeleton.\n")
    write_utf8(
        plugin_dir / "skills" / "research-workflow" / "SKILL.md",
        '---\nname: research-workflow\ndescription: "Run academic workflow."\n---\n\n# Workflow\n',
    )


def make_valid_repo(repo_dir: Path) -> None:
    write_utf8(
        repo_dir / ".gitignore",
        "logs/\n.env\n.venv/\n.upstream/\n__pycache__/\n",
    )
    write_utf8(
        repo_dir / ".env.example",
        "# Placeholder only\nMINERU_API_TOKEN=your_mineru_api_token_here\n",
    )
    write_utf8(repo_dir / "AGENTS.md", "# Rules\n\nKeep files concise.\n")
    write_utf8(repo_dir / "CLAUDE.md", "@AGENTS.md\n")
    write_utf8(
        repo_dir / "THIRD_PARTY.md",
        "# Third Party\n\nMIT notices: task-research-workflow-configuration.\n",
    )
    write_utf8(repo_dir / "scripts" / "ok.py", "def ok():\n    return 1\n")
    write_utf8(repo_dir / "tests" / "test_ok.py", "def test_ok():\n    assert True\n")
    make_valid_plugin(repo_dir / "plugin")


def run_py(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-B", str(script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


class TestM0GatesAndDeploy(unittest.TestCase):
    def test_real_repo_passes_gates(self) -> None:
        proc = run_py(
            CHECK_GATES,
            "--repo-root",
            str(REPO_ROOT),
            "--plugin-dir",
            str(REPO_ROOT / "plugin"),
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"Real repo gate check failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

    def test_plugin_json_negative_cases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "plugin"
            make_valid_plugin(pdir)

            bad_extra = valid_plugin_dict()
            bad_extra["unexpectedKey"] = "bad"
            write_utf8(pdir / "plugin.json", json.dumps(bad_extra) + "\n")
            self.assertNotEqual(run_py(CHECK_GATES, "--plugin-dir", str(pdir)).returncode, 0)

            dup_raw = (
                '{"name": "academic-research-suite", "name": "academic-research-suite", '
                '"displayName": "A", "version": "0.1.0", "description": "d", '
                '"suggestedPrompts": ["p1"]}\n'
            )
            write_utf8(pdir / "plugin.json", dup_raw)
            self.assertNotEqual(run_py(CHECK_GATES, "--plugin-dir", str(pdir)).returncode, 0)

            write_utf8(
                pdir / "plugin.json",
                json.dumps(valid_plugin_dict()) + "\n",
                bom=True,
            )
            self.assertNotEqual(run_py(CHECK_GATES, "--plugin-dir", str(pdir)).returncode, 0)

            bad_disabled = valid_plugin_dict()
            bad_disabled["disabled"] = True
            write_utf8(pdir / "plugin.json", json.dumps(bad_disabled) + "\n")
            self.assertNotEqual(run_py(CHECK_GATES, "--plugin-dir", str(pdir)).returncode, 0)

    def test_skill_md_negative_cases(self) -> None:
        bad_headers = (
            'name: wrong-slug\ndescription: "Valid"',
            "name: research-workflow\ndescription: # TODO",
            'name: research-workflow\ndescription: ""',
            'name:research-workflow\ndescription: "Valid"',
            'name: research-workflow\ndescription: "bad \\q"',
            'name: research-workflow\ndescription: "foo\\"',
            'name: research-workflow\ndescription: "Valid"\u00a0',
        )
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "plugin"
            make_valid_plugin(pdir)
            skill = pdir / "skills" / "research-workflow" / "SKILL.md"
            for hdr in bad_headers:
                write_utf8(skill, f"---\n{hdr}\n---\n\nBody\n")
                self.assertNotEqual(
                    run_py(CHECK_GATES, "--plugin-dir", str(pdir)).returncode, 0, hdr
                )

    def test_plugin_disallowed_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for extra_rel in ("rules/rule.md", "mcp_config.json"):
                pdir = Path(tmp) / ("p_" + extra_rel.replace("/", "_"))
                make_valid_plugin(pdir)
                write_utf8(pdir / extra_rel, "forbidden\n")
                self.assertNotEqual(
                    run_py(CHECK_GATES, "--plugin-dir", str(pdir)).returncode, 0
                )

    def test_repo_negative_cases(self) -> None:
        cases = (
            ("r_long_py", "scripts/big.py", "x = 1\n" * 351),
            ("r_long_agents", "AGENTS.md", "line\n" * 101),
            ("r_junk", "scripts/utils.py", "x = 1\n"),
            ("r_pyproject", "pyproject.toml", "[project]\nname = 'bad'\n"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            for name, rel, content in cases:
                rdir = Path(tmp) / name
                make_valid_repo(rdir)
                write_utf8(rdir / rel, content)
                self.assertNotEqual(
                    run_py(CHECK_GATES, "--repo-root", str(rdir)).returncode, 0, name
                )

    def test_secret_leak_intercepted_without_echo(self) -> None:
        fake_ghp = "ghp_" + "A" * 36
        fake_sk = "sk-" + "1" * 32
        fake_mineru = "MINERU_API_TOKEN=" + "secret_" + "value_987654"
        for idx, secret_line in enumerate((fake_ghp, fake_sk, fake_mineru)):
            with tempfile.TemporaryDirectory() as tmp:
                rdir = Path(tmp) / f"repo_{idx}"
                make_valid_repo(rdir)
                write_utf8(rdir / "notes.txt", f"token={secret_line}\n")
                proc = run_py(CHECK_GATES, "--repo-root", str(rdir))
                combined = proc.stdout + proc.stderr
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("notes.txt", combined)
                self.assertNotIn(fake_ghp, combined)
                self.assertNotIn(fake_sk, combined)
                self.assertNotIn("secret_" + "value_987654", combined)

    def test_deploy_dry_run_apply_tamper_and_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src_plugin"
            tgt = Path(tmp) / "installed" / "academic-research-suite"
            make_valid_plugin(src)

            dry = run_py(DEPLOY_PLUGIN, "--source", str(src), "--target", str(tgt))
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse(tgt.exists())

            first = run_py(
                DEPLOY_PLUGIN, "--source", str(src), "--target", str(tgt), "--apply"
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(
                run_py(CHECK_GATES, "--plugin-dir", str(tgt)).returncode, 0
            )

            again = run_py(
                DEPLOY_PLUGIN, "--source", str(src), "--target", str(tgt), "--apply"
            )
            self.assertEqual(again.returncode, 0, again.stderr)

            pjson = tgt / "plugin.json"
            write_utf8(pjson, '{"tampered": true}\n')
            self.assertNotEqual(
                run_py(CHECK_GATES, "--plugin-dir", str(tgt)).returncode, 0
            )
            mod_fail = run_py(
                DEPLOY_PLUGIN, "--source", str(src), "--target", str(tgt), "--apply"
            )
            self.assertNotEqual(mod_fail.returncode, 0)
            self.assertEqual(pjson.read_text(encoding="utf-8"), '{"tampered": true}\n')

            make_valid_plugin(src)
            tgt2 = Path(tmp) / "installed2" / "academic-research-suite"
            self.assertEqual(
                run_py(
                    DEPLOY_PLUGIN, "--source", str(src), "--target", str(tgt2), "--apply"
                ).returncode,
                0,
            )
            extra_file = tgt2 / "extra.txt"
            write_utf8(extra_file, "extra\n")
            extra_fail = run_py(
                DEPLOY_PLUGIN, "--source", str(src), "--target", str(tgt2), "--apply"
            )
            self.assertNotEqual(extra_fail.returncode, 0)
            self.assertTrue(extra_file.exists())

    def test_deploy_rejects_invalid_source_plugin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src_plugin"
            tgt = Path(tmp) / "dest" / "academic-research-suite"
            make_valid_plugin(src)
            write_utf8(src / "plugin.json", "{invalid json\n")
            proc = run_py(DEPLOY_PLUGIN, "--source", str(src), "--target", str(tgt), "--apply")
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(os.path.lexists(tgt))

    @unittest.skipUnless(os.name == "nt", "Windows Junction test")
    def test_junction_rejected_by_deploy_and_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real_plugin = base / "real_plugin"
            make_valid_plugin(real_plugin)

            src_junc = base / "src_junc"
            mk = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(src_junc), str(real_plugin)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(mk.returncode, 0, mk.stderr)

            tgt = base / "target_clean"
            self.assertNotEqual(
                run_py(DEPLOY_PLUGIN, "--source", str(src_junc), "--target", str(tgt)).returncode,
                0,
            )
            self.assertNotEqual(
                run_py(CHECK_GATES, "--plugin-dir", str(src_junc)).returncode, 0
            )

            real_tgt = base / "real_tgt_dir"
            make_valid_plugin(real_tgt)
            tgt_junc = base / "tgt_junc"
            mk2 = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(tgt_junc), str(real_tgt)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(mk2.returncode, 0, mk2.stderr)
            tgt_proc = run_py(
                DEPLOY_PLUGIN, "--source", str(real_plugin), "--target", str(tgt_junc), "--apply"
            )
            self.assertNotEqual(tgt_proc.returncode, 0)
            self.assertIn("reparse", tgt_proc.stderr.lower())

    def test_overlapping_target_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "bundle" / "plugin"
            make_valid_plugin(src)
            bad_targets = [str(src), str(src / "nested"), str(src.parent)]
            if os.name == "nt":
                bad_targets.append("\\\\?\\" + str(src))
            for bad_tgt in bad_targets:
                proc = run_py(
                    DEPLOY_PLUGIN, "--source", str(src), "--target", bad_tgt
                )
                self.assertNotEqual(proc.returncode, 0, bad_tgt)

    def test_rename_failure_cleans_staging_and_leaves_no_target(self) -> None:
        deploy_mod = load_deploy_module()
        real_mkdtemp = tempfile.mkdtemp
        created_stages: list[str] = []

        def tracking_mkdtemp(*args, **kwargs):
            path = real_mkdtemp(*args, **kwargs)
            created_stages.append(path)
            return path

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src_plugin"
            tgt = Path(tmp) / "dest" / "academic-research-suite"
            make_valid_plugin(src)

            with (
                mock.patch.object(deploy_mod.tempfile, "mkdtemp", side_effect=tracking_mkdtemp),
                mock.patch.object(
                    deploy_mod.os, "rename", side_effect=OSError("disk error")
                ) as rename_mock,
            ):
                rc = deploy_mod.main(
                    ["--source", str(src), "--target", str(tgt), "--apply"]
                )

            self.assertNotEqual(rc, 0)
            self.assertFalse(os.path.lexists(tgt))
            self.assertEqual(len(created_stages), 1)
            self.assertFalse(os.path.lexists(created_stages[0]))
            rename_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
