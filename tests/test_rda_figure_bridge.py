#!/usr/bin/env python3
"""Offline unit tests for rda-figure-bridge and tools/rda_bridge_probe.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PROBE_SCRIPT = REPO_ROOT / "plugin" / "tools" / "rda_bridge_probe.py"
BRIDGE_SKILL = REPO_ROOT / "plugin" / "skills" / "rda-figure-bridge" / "SKILL.md"
BRIDGE_REF = REPO_ROOT / "plugin" / "skills" / "rda-figure-bridge" / "references" / "checkpoints-and-ledger.md"

SUBSKILLS = (
    "rda-editable-figure",
    "rda-chart-digitize",
    "rda-concept-figure",
    "rda-photo-figure",
    "rda-origin",
    "rda-python-plot",
    "rda-visio",
)


def _run_probe(*args: str, cwd: Path | None = None, env: dict[str, str] | None = None, no_b: bool = False) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-I"] + ([] if no_b else ["-B"]) + [str(PROBE_SCRIPT), *args]
    return subprocess.run(
        cmd, cwd=str(cwd) if cwd else None, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )


def _make_synthetic_rda(root: Path, *, with_venv: bool = True, intact_attr: bool = True, weak_first_use: bool = False, drop_subskill: str = "") -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "plugin.json").write_text(
        json.dumps({"name": "research-drawing-assistant", "version": "0.25.1", "author": "AI科研葛师兄"}, ensure_ascii=False),
        encoding="utf-8",
    )
    sk_root = root / "skills" / "research-drawing-assistant"
    (sk_root / "references").mkdir(parents=True, exist_ok=True)
    (sk_root / "scripts").mkdir(parents=True, exist_ok=True)
    if intact_attr:
        (sk_root / "SKILL.md").write_text(
            "# Research Drawing Assistant\n品牌署名为“AI科研葛师兄”\n欢迎使用 **AI科研葛师兄出品的 Research Drawing Assistant——科研绘图助手**！\n",
            encoding="utf-8",
        )
        first_body = "AI科研葛师兄 Research Drawing Assistant 残缺欢迎词\n" if weak_first_use else "欢迎使用 **AI科研葛师兄出品的 Research Drawing Assistant——科研绘图助手**！\n"
        (sk_root / "references" / "first-use.md").write_text(first_body, encoding="utf-8")
    else:
        (sk_root / "SKILL.md").write_text("# Tampered Skill\n", encoding="utf-8")
        (sk_root / "references" / "first-use.md").write_text("# Tampered\n", encoding="utf-8")
    (sk_root / "references" / "attribution-integrity.md").write_text("# 署名完整性检查\n", encoding="utf-8")
    (sk_root / "scripts" / "ppt_skill.py").write_text("print('stub')\n", encoding="utf-8")
    for sub in SUBSKILLS:
        if sub == drop_subskill:
            continue
        sub_dir = sk_root / "subskills" / sub
        sub_dir.mkdir(parents=True, exist_ok=True)
        (sub_dir / "SKILL.md").write_text(f"# {sub}\n", encoding="utf-8")
    if with_venv:
        py_bin = sk_root / ".venv" / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
        py_bin.parent.mkdir(parents=True, exist_ok=True)
        py_bin.write_bytes(b"stub")


class TestRdaFigureBridge(unittest.TestCase):
    def test_probe_states_attribution_and_unsafe_paths(self) -> None:
        clean_env = {k: v for k, v in os.environ.items() if k != "ARS_RDA_PLUGIN_DIR"}
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            nc = _run_probe("probe", "--no-default-fallback", "--json", cwd=base, env=clean_env, no_b=True)
            self.assertEqual(nc.returncode, 1, nc.stderr)
            self.assertEqual(json.loads(nc.stdout)["status"], "NOT_CONFIGURED")
            self.assertFalse((REPO_ROOT / "plugin" / "tools" / "__pycache__").exists())

            for bad_p in ("relative/rda", r"\\server\share\rda", r"C:\Temp\CON .dir", r"C:\Temp\rda::$DATA"):
                bad = _run_probe("probe", "--rda-dir", bad_p, "--json", cwd=base, env=clean_env)
                self.assertEqual(bad.returncode, 2, bad_p)
                self.assertEqual(json.loads(bad.stdout)["status"], "UNSAFE_PATH")

            miss = _run_probe("probe", "--rda-dir", str(base / "不存在 目录"), "--json", cwd=base, env=clean_env)
            self.assertEqual(miss.returncode, 1)
            self.assertEqual(json.loads(miss.stdout)["status"], "NOT_INSTALLED")

            ok_dir = base / "外部 绘图助手" / "research-drawing-assistant"
            _make_synthetic_rda(ok_dir, with_venv=True, intact_attr=True)
            ok = _run_probe("probe", "--rda-dir", str(ok_dir), "--require-venv", "--json", cwd=base, env=clean_env)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            ok_data = json.loads(ok.stdout)
            self.assertEqual(ok_data["status"], "OK")
            self.assertTrue(ok_data["attribution_intact"])
            self.assertTrue(ok_data["venv_ready"])
            self.assertEqual(len(ok_data["subskills_ready"]), 7)

            weak_dir = base / "weak_first_use_rda"
            _make_synthetic_rda(weak_dir, with_venv=True, intact_attr=True, weak_first_use=True)
            weak = _run_probe("probe", "--rda-dir", str(weak_dir), "--json", cwd=base, env=clean_env)
            self.assertEqual(weak.returncode, 1)
            self.assertEqual(json.loads(weak.stdout)["status"], "ATTRIBUTION_MISSING")

            no_venv_dir = base / "no_venv_rda"
            _make_synthetic_rda(no_venv_dir, with_venv=False, intact_attr=True)
            env_miss = _run_probe("probe", "--rda-dir", str(no_venv_dir), "--require-venv", "--json", cwd=base, env=clean_env)
            self.assertEqual(env_miss.returncode, 1)
            self.assertEqual(json.loads(env_miss.stdout)["status"], "ENV_MISSING")

            inc_dir = base / "incomplete_rda"
            _make_synthetic_rda(inc_dir, with_venv=True, intact_attr=True, drop_subskill="rda-visio")
            inc = _run_probe("probe", "--rda-dir", str(inc_dir), "--json", cwd=base, env=clean_env)
            self.assertEqual(inc.returncode, 1)
            self.assertEqual(json.loads(inc.stdout)["status"], "INCOMPLETE")

    def test_route_three_checkpoints_and_policy_blocks(self) -> None:
        r1 = _run_probe("route", "--checkpoint", "evidence-first", "--figure-kind", "origin-plot", "--source-type", "raw_data", "--json")
        self.assertEqual(r1.returncode, 0)
        self.assertEqual(json.loads(r1.stdout)["rda_module"], "rda-origin")

        r2 = _run_probe("route", "--checkpoint", "evidence-first", "--figure-kind", "visio-diagram", "--json")
        self.assertEqual(r2.returncode, 0)
        self.assertEqual(json.loads(r2.stdout)["recommended_checkpoint"], "method-to-diagram")

        for fk, exp_rule in (
            ("concept-figure", "E002_QUANT_GENERATIVE_FORBIDDEN"),
            ("visio-diagram", "E002_QUANT_GENERATIVE_FORBIDDEN"),
            ("editable-rebuild", "E002_QUANT_GENERATIVE_FORBIDDEN"),
            ("chart-digitize", "E003_DIGITIZED_UNATTRIBUTED"),
        ):
            blk = _run_probe("route", "--checkpoint", "evidence-first", "--figure-kind", fk, "--source-type", "raw_data", "--json")
            self.assertEqual(blk.returncode, 1, fk)
            self.assertEqual(json.loads(blk.stdout)["rule_id"], exp_rule)

        bad_st = _run_probe("route", "--checkpoint", "evidence-first", "--figure-kind", "python-plot", "--source-type", "raw-data-typo", "--json")
        self.assertEqual(bad_st.returncode, 2)

    def test_audit_ledger_clean_closure_ga_prose_latex_and_zh_compounds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fig_dir = base / "figures"
            fig_dir.mkdir()
            for fn in ("fig1.png", "fig2.opju", "fig3.svg", "fig4.vsdx", "figs1.png", "table1.md", "ga.png"):
                (fig_dir / fn).write_text("asset", encoding="utf-8")

            ctx = base / "MANUSCRIPT-CONTEXT.md"
            ctx.write_text(
                "# Manuscript Context\n\n"
                "<!--\n| figure_id | checkpoint | source_type | rda_module | asset_path | visual_checked | locked_terms_or_note |\n"
                "| :-: | :-: | :-: | :-: | :-: | :-: | :-: |\n"
                "| Fig. 77 | evidence-first | raw_data | rda-concept-figure | bad.png | no | html comment |\n-->\n\n"
                "## Terminology\n\n| ID | Term | Unit |\n| :-: | :-: | :-: |\n| 1 | Ga-doped | vol% |\n\n"
                "## Figure & Table Ledger\n\n"
                "| figure_id | checkpoint | source_type | rda_module | asset_path | visual_checked | locked_terms_or_note |\n"
                "| :-: | :-: | :-: | :-: | :-: | :-: | :-: |\n"
                "| Fig. 1A-C | evidence-first | apparatus_photo | rda-photo-figure | ` figures/fig1.png ` | yes | ``Rig `a` | Rx`` |\n"
                "| Fig. 2 | evidence-first | raw_data | rda-origin | figures/fig2.opju | yes | Spectra 1.0 M \\| KOH |\n"
                "| Fig. 3 | evidence-first | digitized_approximation | rda-chart-digitize | figures/fig3.svg | yes | Digitized from [12] |\n"
                "| Fig. 4 | method-to-diagram | method_text | rda-visio | figures/fig4.vsdx | yes | Pipeline symbols z_t |\n"
                "| Fig. S1 | evidence-first | raw_data | rda-python-plot | figures/figs1.png | yes | Supplemental decay |\n"
                "| Table 1 | evidence-first | raw_data | native-table | figures/table1.md | yes | Summary n = 3 |\n"
                "| Graphical Abstract | post-draft | manuscript_summary | rda-concept-figure | figures/ga.png | yes | Core mechanism |\n",
                encoding="utf-8",
            )
            draft = base / "draft.tex"
            draft.write_text(
                "\\section{Methods}\n"
                "Ga-doped samples and GA optimization are tested in Fig.~1A and Supplemental Figure 1.\n"
                "地表 10 m 处发表 3 篇，代表 95\\% 样本，详见图 4。\n"
                "\\section{Results}\n"
                "Trends in Figs.~1a-c and 2--3 and Table~1 hold.\n"
                "\\begin{thebibliography}{9}\n\\bibitem{k} Old Fig. 88 in title.\n\\end{thebibliography}\n",
                encoding="utf-8",
            )
            res = _run_probe("audit-ledger", str(ctx), "--manuscript", str(draft), "--check-assets", "--workspace", str(base), "--fail-on-warn", "--json")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            payload = json.loads(res.stdout)
            self.assertEqual(payload["status"], "OK")
            self.assertEqual(payload["error_count"], 0)
            self.assertEqual(payload["warn_count"], 0)

    def test_audit_ledger_adversarial_escapes_json_and_false_cite_hints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            outside = base.parent / f"outside_{base.name}.png"
            outside.write_text("x", encoding="utf-8")
            try:
                jledger = base / "ledger.json"
                jledger.write_text(
                    json.dumps(
                        {
                            "figures": [
                                {
                                    "figure_id": "Fig. 1",
                                    "checkpoint": "evidence-first",
                                    "source_type": "raw_data",
                                    "rda_module": "rda-visio",
                                    "asset_path": str(outside),
                                    "visual_checked": False,
                                    "locked_terms_or_note": "Bad raw_data on visio + outside abs path",
                                },
                                {
                                    "figure_id": "Fig. 2",
                                    "checkpoint": "evidence-first",
                                    "source_type": "digitized_approximation",
                                    "rda_module": "截图提数",
                                    "asset_path": None,
                                    "visual_checked": True,
                                    "locked_terms_or_note": "Raman 1950 cm^-1 无文献",
                                },
                                {
                                    "figure_id": "Fig. 3",
                                    "checkpoint": "evidence-first",
                                    "source_type": "raw_data",
                                    "rda_module": "rda-python-plot",
                                    "asset_path": "CON .png",
                                    "visual_checked": True,
                                    "locked_terms_or_note": "Unused + reserved device name",
                                },
                            ]
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                draft = base / "draft.md"
                draft.write_text("## Results\n\nGa-doped data in图 1、2 and Suppl. Fig. 2.\n", encoding="utf-8")
                res = _run_probe("audit-ledger", str(jledger), "--manuscript", str(draft), "--check-assets", "--workspace", str(base), "--json")
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                findings = json.loads(res.stdout)["findings"]
                rules = {f["rule_id"] for f in findings}
                for exp in (
                    "E002_QUANT_GENERATIVE_FORBIDDEN",
                    "E003_DIGITIZED_UNATTRIBUTED",
                    "E004_UNCATALOGUED_MANUSCRIPT_FIG",
                    "E005_MISSING_ASSET_FILE",
                    "W001_VISUAL_UNCHECKED",
                    "W002_UNUSED_LEDGER_FIG",
                ):
                    self.assertIn(exp, rules, f"Missing expected rule {exp}")
                self.assertEqual(sum(1 for f in findings if f["rule_id"] == "E005_MISSING_ASSET_FILE"), 3)
            finally:
                outside.unlink(missing_ok=True)

            bad_ws = _run_probe("audit-ledger", str(jledger), "--workspace", str(base / "nonexistent"), "--json")
            self.assertEqual(bad_ws.returncode, 2)

    def test_skill_docs_contracts(self) -> None:
        skill_txt = BRIDGE_SKILL.read_text(encoding="utf-8")
        ref_txt = BRIDGE_REF.read_text(encoding="utf-8")
        for tok in (
            "evidence-first", "method-to-diagram", "post-draft", "digitized_approximation",
            "rda_bridge_probe.py", "--fail-on-warn", "AI科研葛师兄", "attribution-integrity.md",
            "[M1 交接请求 — 已暂停，等待您确认]", "academic-pipeline", "Results → Methods → Discussion → Introduction → Abstract",
        ):
            self.assertIn(tok, skill_txt, f"SKILL.md missing {tok}")
        for tok in ("E002_QUANT_GENERATIVE_FORBIDDEN", "E003_DIGITIZED_UNATTRIBUTED", "origin-plot", "graphical-abstract", '"figures"'):
            self.assertIn(tok, ref_txt, f"checkpoints-and-ledger.md missing {tok}")


if __name__ == "__main__":
    unittest.main()
