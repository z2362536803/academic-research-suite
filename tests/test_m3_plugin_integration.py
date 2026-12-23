#!/usr/bin/env python3
"""Offline M3 (v0.4.0) integration tests: no-pycache, isolated CLIs, and contracts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_PLUGIN = REPO_ROOT / "plugin"
DEPLOY_PLUGIN = REPO_ROOT / "scripts" / "deploy_plugin.py"
CHECK_GATES = REPO_ROOT / "scripts" / "check_gates.py"

EXPECTED_M3_TOOLS = (
    "mineru_cloud.py",
    "mineru_archive.py",
    "mineru_inputs.py",
    "upstream_ars_manifest.py",
    "upstream_ars_verify.py",
    "reading_cards.py",
    "citation_extract.py",
    "citation_gate.py",
    "writing_carrier_io.py",
    "writing_fidelity_rules.py",
    "writing_style_check.py",
    "rda_bridge_probe.py",
)


def _run_py(script: Path, *args: str, cwd: Path | None = None, no_b_flag: bool = False) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-I"] + ([] if no_b_flag else ["-B"]) + [str(script), *args]
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


class TestM3PluginIntegration(unittest.TestCase):
    def test_installed_v040_tools_create_no_pycache_without_B_and_run_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            installed = base / "插件 安装目录" / "academic-research-suite"
            work_cwd = base / "科研 工作区 M3"
            work_cwd.mkdir(parents=True)

            dep = _run_py(DEPLOY_PLUGIN, "--source", str(REPO_PLUGIN), "--target", str(installed), "--apply")
            self.assertEqual(dep.returncode, 0, dep.stderr)
            self.assertEqual(_run_py(CHECK_GATES, "--plugin-dir", str(installed)).returncode, 0)
            pmeta = json.loads((installed / "plugin.json").read_text(encoding="utf-8"))
            self.assertEqual(pmeta["version"], "0.4.0")
            for tool_name in EXPECTED_M3_TOOLS:
                self.assertTrue((installed / "tools" / tool_name).is_file(), tool_name)

            # Run every CLI tool WITHOUT -B and verify zero tools/__pycache__ pollution.
            for cli_name in ("mineru_cloud.py", "upstream_ars_verify.py", "reading_cards.py", "citation_gate.py", "writing_style_check.py", "rda_bridge_probe.py"):
                proc = _run_py(installed / "tools" / cli_name, "--help", cwd=work_cwd, no_b_flag=True)
                self.assertEqual(proc.returncode, 0, f"{cli_name}: {proc.stderr}")
            self.assertFalse((installed / "tools" / "__pycache__").exists())

            # Out-of-repo isolated workflow: reading_cards -> citation_gate (offline) without -B.
            papers_json = work_cwd / "papers.json"
            papers_json.write_text(
                json.dumps(
                    [
                        {
                            "paper_id": "MRG-001",
                            "group": "natural_slope",
                            "title": "Integrated UAV-Borne GPR and LiDAR for Slope Deformation",
                            "authors": "Famiglietti et al.",
                            "year": "2026",
                            "venue": "Drones",
                            "doi": "10.3390/drones10050331",
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            cards_dir = work_cwd / "cards"
            rc_init = _run_py(
                installed / "tools" / "reading_cards.py",
                "init-manifest",
                "--input",
                str(papers_json),
                "--cards-dir",
                str(cards_dir),
                "--scaffold",
                "--json",
                cwd=work_cwd,
                no_b_flag=True,
            )
            self.assertEqual(rc_init.returncode, 0, rc_init.stderr)
            card_file = cards_dir / "MRG-001.md"
            card_file.write_text(
                "# MRG-001\n\n"
                "- paper_id: MRG-001\n"
                "- group: natural_slope\n"
                "- authors: Famiglietti et al.\n"
                "- year: 2026\n"
                "- venue: Drones\n"
                "- doi: 10.3390/drones10050331\n"
                "- target_object: Melizzano 滑坡\n"
                "- method_or_sensor: 20-140 MHz UAV-GPR + LiDAR\n"
                "- quantitative_result: 10 m 主滑面，与钻孔差 -1.2 m\n"
                "- ground_truth: 钻孔 S2\n"
                "- limitation: 单条测线，粘土衰减\n"
                "- evidence_anchor: Section 3.2, Fig. 6\n",
                encoding="utf-8",
            )
            manifest_path = cards_dir / "_manifest.json"
            out_md = work_cwd / "matrix.md"
            out_csv = work_cwd / "matrix.csv"
            rc_mat = _run_py(
                installed / "tools" / "reading_cards.py",
                "matrix",
                "--manifest",
                str(manifest_path),
                "--out-md",
                str(out_md),
                "--out-csv",
                str(out_csv),
                "--json",
                cwd=work_cwd,
                no_b_flag=True,
            )
            self.assertEqual(rc_mat.returncode, 0, rc_mat.stderr)
            self.assertTrue(out_md.is_file() and out_csv.is_file())

            draft = work_cwd / "draft.md"
            draft.write_text(
                "# Draft\n\n## References\n\n"
                "1. Famiglietti et al. (2026). Integrated UAV-Borne GPR and LiDAR for Slope Deformation. "
                "Drones. https://doi.org/10.3390/drones10050331\n",
                encoding="utf-8",
            )
            audit_md = work_cwd / "citation_audit.md"
            rc_cit = _run_py(
                installed / "tools" / "citation_gate.py",
                str(draft),
                "--cards-manifest",
                str(manifest_path),
                "--skip-zotero",
                "--out",
                str(audit_md),
                "--json",
                cwd=work_cwd,
                no_b_flag=True,
            )
            self.assertEqual(rc_cit.returncode, 0, rc_cit.stdout + rc_cit.stderr)
            payload = json.loads(rc_cit.stdout)
            self.assertEqual(payload["summary"]["VERIFIED_LOCAL"], 1)
            self.assertTrue(audit_md.is_file())
            rc_style = _run_py(installed / "tools" / "writing_style_check.py", "audit", str(draft), "--json", cwd=work_cwd, no_b_flag=True)
            self.assertEqual(rc_style.returncode, 0, rc_style.stdout + rc_style.stderr)
            ctx_md = work_cwd / "MANUSCRIPT-CONTEXT.md"
            ctx_md.write_text(
                "## Figure & Table Ledger\n\n"
                "| figure_id | checkpoint | source_type | rda_module | asset_path | visual_checked | locked_terms_or_note |\n"
                "| --- | --- | --- | --- | --- | --- | --- |\n"
                "| Graphical Abstract | post-draft | manuscript_summary | rda-concept-figure | ga.png | yes | Slope overview |\n",
                encoding="utf-8",
            )
            rc_rda = _run_py(installed / "tools" / "rda_bridge_probe.py", "audit-ledger", str(ctx_md), "--manuscript", str(draft), "--fail-on-warn", "--json", cwd=work_cwd, no_b_flag=True)
            self.assertEqual(rc_rda.returncode, 0, rc_rda.stdout + rc_rda.stderr)
            self.assertFalse((installed / "tools" / "__pycache__").exists())

            # Upgrade idempotency remains green even after running all tools without -B.
            idem = _run_py(DEPLOY_PLUGIN, "--source", str(REPO_PLUGIN), "--target", str(installed), "--apply", "--upgrade")
            self.assertEqual(idem.returncode, 0, idem.stderr)
            self.assertIn("idempotent", idem.stdout.lower())

    def test_m3_skill_contracts_and_locked_decisions(self) -> None:
        reviewer = (REPO_PLUGIN / "skills" / "ars-paper-reviewer" / "SKILL.md").read_text(encoding="utf-8")
        for tok in ("cross-review", "oil-delegate", "双盲", "第三方双盲保密稿件", "一律严禁外发", "OpenAI 云端", "calibration", "ARS_CROSS_MODEL", "academic-pipeline"):
            self.assertIn(tok, reviewer, f"ars-paper-reviewer missing {tok}")
        self.assertNotIn("经授权可脱敏", reviewer)

        reviewer_ref = (REPO_PLUGIN / "skills" / "ars-paper-reviewer" / "references" / "modes-and-attribution.md").read_text(encoding="utf-8")
        for tok in ("第三方双盲保密稿件", "一律严禁外发", "OpenAI 云端"):
            self.assertIn(tok, reviewer_ref, f"ars-paper-reviewer modes-and-attribution missing {tok}")
        self.assertNotIn("经授权可脱敏", reviewer_ref)

        paper = (REPO_PLUGIN / "skills" / "ars-academic-paper" / "SKILL.md").read_text(encoding="utf-8")
        for tok in ("citation_gate.py", "--online", "citation-check-advisory", "cross-review", "academic-pipeline", "$LASTEXITCODE -ge 2"):
            self.assertIn(tok, paper, f"ars-academic-paper missing {tok}")
        self.assertNotIn("citation_gate.py --input", paper)

        research = (REPO_PLUGIN / "skills" / "ars-deep-research" / "SKILL.md").read_text(encoding="utf-8")
        for tok in ("reading_cards.py", "init-manifest", "audit", "matrix", "academic-pipeline"):
            self.assertIn(tok, research, f"ars-deep-research missing {tok}")

        router = (REPO_PLUGIN / "skills" / "research-workflow" / "SKILL.md").read_text(encoding="utf-8")
        for tok in ("第三方双盲保密稿件", "一律严禁外发", "OpenAI 云端"):
            self.assertIn(tok, router, f"research-workflow missing {tok}")
        self.assertNotIn("经授权可脱敏", router)

        readme = (REPO_PLUGIN / "README.md").read_text(encoding="utf-8")
        for tok in ("Set-Clipboard", "$LASTEXITCODE -ge 2"):
            self.assertIn(tok, readme, f"README.md missing {tok}")
        for doc_name, doc in (("research-workflow", router), ("README.md", readme)):
            for tok in ("Get-Clipboard", "reading_cards.py", "citation_gate.py", "rda_bridge_probe.py", "rda-figure-bridge", "cross-review", "Orca", "academic-pipeline"):
                self.assertIn(tok, doc, f"{doc_name} missing {tok}")
            self.assertNotIn("Read-Host -AsSecureString", doc, f"{doc_name} still references Read-Host -AsSecureString")


if __name__ == "__main__":
    unittest.main()
