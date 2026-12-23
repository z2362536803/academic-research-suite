#!/usr/bin/env python3
"""Unit tests for M3 structured reading cards manifest, audit, and matrix CLI."""

from __future__ import annotations

import contextlib
import csv
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL_PATH = os.path.join(REPO_ROOT, "plugin", "tools", "reading_cards.py")


def _load_tool():
    spec = importlib.util.spec_from_file_location("reading_cards", TOOL_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["reading_cards"] = mod
    spec.loader.exec_module(mod)
    return mod


rc = _load_tool()


def _make_card_text(
    paper_id: str,
    group: str,
    *,
    quant: str = "-4.9% error",
    limitation: str = "Small sample size",
    colon: str = ":",
    bold_id: bool = False,
) -> str:
    id_key = "**paper_id**" if bold_id else "paper_id"
    return "\n".join([
        f"# {paper_id} - Sample Paper",
        "",
        f"- {id_key}{colon} {paper_id}",
        f"- group{colon} {group}",
        f"- title{colon} Title for {paper_id} | Part A",
        f"- authors{colon} Alice Zhang; Bob Li",
        f"- year{colon} 2025",
        f"- venue{colon} Geophysics",
        f"- doi{colon} 10.1000/test.{paper_id}",
        f"- target_object{colon} Shallow buried pipeline",
        f"- method_or_sensor{colon} Dual-polarized GPR | 400 MHz",
        f"- quantitative_result{colon} {quant}",
        f"- ground_truth{colon} 12 validation boreholes",
        f"- limitation{colon} {limitation}",
        f"- evidence_anchor{colon} Sec. 3.2, Fig. 4, Table 2",
        "",
    ])


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out_buf, err_buf = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        code = rc.main(argv)
    return code, out_buf.getvalue(), err_buf.getvalue()


class TestM3ReadingCards(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.cards_dir = os.path.join(self.root, "cards")
        self.papers_json = os.path.join(self.root, "papers.json")
        self.sample_papers = [
            {
                "paper_id": "P01_alpha", "group": "GPR-Field", "title": "Field GPR | Test",
                "authors": "A. Author", "year": 2025, "venue": "IEEE TGRS",
                "doi": "10.1000/p01", "source_md": "parsed/P01/full.md",
            },
            {
                "paper_id": "P02_beta", "group": "Sim-Only", "title": "FDTD Modeling",
                "authors": "B. Author", "year": "2024", "venue": "NDT&E",
            },
        ]
        with open(self.papers_json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(self.sample_papers, fh, ensure_ascii=False, indent=2)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_init_manifest_scaffold_and_no_overwrite(self) -> None:
        code, out, _ = _run_cli([
            "init-manifest", "--input", self.papers_json, "--cards-dir", self.cards_dir, "--scaffold", "--json",
        ])
        self.assertEqual(code, 0)
        res = json.loads(out)
        self.assertEqual(res["total_papers"], 2)
        self.assertEqual(res["created_cards"], ["P01_alpha.md", "P02_beta.md"])
        self.assertEqual(res["skipped_cards"], [])

        m_json = os.path.join(self.cards_dir, "_manifest.json")
        m_md = os.path.join(self.cards_dir, "_manifest.md")
        self.assertTrue(os.path.isfile(m_json))
        self.assertTrue(os.path.isfile(m_md))
        with open(m_json, "r", encoding="utf-8") as fh:
            mdata = json.load(fh)
        self.assertEqual(mdata["schema_version"], 1)
        self.assertEqual([p["card_relpath"] for p in mdata["papers"]], ["P01_alpha.md", "P02_beta.md"])

        # Scaffolded cards contain <待填>, so audit must fail with exit 1
        acode, aout, _ = _run_cli(["audit", "--manifest", m_json, "--json"])
        self.assertEqual(acode, 1)
        self.assertFalse(json.loads(aout)["ok"])

        # Edit P01_alpha.md, then re-run init-manifest --scaffold without --force -> preserved
        p1_path = os.path.join(self.cards_dir, "P01_alpha.md")
        custom_text = _make_card_text("P01_alpha", "GPR-Field")
        with open(p1_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(custom_text)
        code2, out2, _ = _run_cli([
            "init-manifest", "--input", self.papers_json, "--cards-dir", self.cards_dir, "--scaffold", "--json",
        ])
        self.assertEqual(code2, 0)
        res2 = json.loads(out2)
        self.assertEqual(res2["created_cards"], [])
        self.assertEqual(res2["skipped_cards"], ["P01_alpha.md", "P02_beta.md"])
        with open(p1_path, "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), custom_text)

        # With --force, existing cards are overwritten with skeleton
        code3, out3, _ = _run_cli([
            "init-manifest", "--input", self.papers_json, "--cards-dir", self.cards_dir, "--scaffold", "--force", "--json",
        ])
        self.assertEqual(code3, 0)
        self.assertEqual(json.loads(out3)["created_cards"], ["P01_alpha.md", "P02_beta.md"])
        with open(p1_path, "r", encoding="utf-8") as fh:
            self.assertIn("<待填>", fh.read())

    def test_init_manifest_rejects_bad_or_colliding_paper_id(self) -> None:
        for bad_items in (
            [{"paper_id": "../evil", "group": "G", "title": "T"}],
            [{"paper_id": "CON", "group": "G", "title": "T"}],
            [{"paper_id": "_manifest", "group": "G", "title": "T"}],
            [{"paper_id": "P01", "group": "G", "title": "T1"}, {"paper_id": "p01", "group": "G", "title": "T2"}],
        ):
            bad_json = os.path.join(self.root, "bad_papers.json")
            with open(bad_json, "w", encoding="utf-8") as fh:
                json.dump(bad_items, fh)
            code, out, _ = _run_cli(["init-manifest", "--input", bad_json, "--cards-dir", self.cards_dir, "--json"])
            self.assertEqual(code, 2, out)

    def test_audit_passes_and_ignores_unlisted_cards(self) -> None:
        _run_cli(["init-manifest", "--input", self.papers_json, "--cards-dir", self.cards_dir])
        with open(os.path.join(self.cards_dir, "P01_alpha.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_make_card_text("P01_alpha", "GPR-Field", colon="：", bold_id=True))
        with open(os.path.join(self.cards_dir, "P02_beta.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_make_card_text("P02_beta", "Sim-Only"))
        # Unrelated stale card with broken/invalid bytes must be completely ignored (no cards/*.md glob!)
        with open(os.path.join(self.cards_dir, "stale_old_card.md"), "wb") as fh:
            fh.write(b"- paper_id: WRONG\n- target_object: TODO\n\xff\xfe")

        m_json = os.path.join(self.cards_dir, "_manifest.json")
        code, out, _ = _run_cli(["audit", "--manifest", m_json, "--max-bytes", "100", "--json"])
        self.assertEqual(code, 0)
        res = json.loads(out)
        self.assertTrue(res["ok"])
        self.assertEqual(res["group_counts"], {"GPR-Field": 1, "Sim-Only": 1})
        self.assertEqual(sum(res["group_counts"].values()), res["total_papers"])
        self.assertEqual(len(res["warnings"]), 2)

    def test_audit_failures_missing_placeholder_mismatch_and_bad_utf8(self) -> None:
        _run_cli(["init-manifest", "--input", self.papers_json, "--cards-dir", self.cards_dir])
        m_json = os.path.join(self.cards_dir, "_manifest.json")
        p1 = os.path.join(self.cards_dir, "P01_alpha.md")
        p2 = os.path.join(self.cards_dir, "P02_beta.md")

        # Missing P02_beta.md -> exit 1
        with open(p1, "w", encoding="utf-8") as fh:
            fh.write(_make_card_text("P01_alpha", "GPR-Field"))
        code, out, _ = _run_cli(["audit", "--manifest", m_json, "--json"])
        self.assertEqual(code, 1)
        self.assertTrue(any("missing card" in e for e in json.loads(out)["errors"]))

        # Placeholder TODO + paper_id mismatch -> exit 1
        with open(p2, "w", encoding="utf-8") as fh:
            fh.write(_make_card_text("OTHER_ID", "Sim-Only", limitation="TODO"))
        code2, out2, _ = _run_cli(["audit", "--manifest", m_json, "--json"])
        self.assertEqual(code2, 1)
        errs = json.loads(out2)["errors"]
        self.assertTrue(any("limitation" in e for e in errs))
        self.assertTrue(any("paper_id" in e for e in errs))

        # Invalid UTF-8 -> exit 1
        with open(p2, "wb") as fh:
            fh.write(b"\xff\xfeinvalid")
        code3, out3, _ = _run_cli(["audit", "--manifest", m_json, "--json"])
        self.assertEqual(code3, 1)
        self.assertTrue(any("UTF-8" in e for e in json.loads(out3)["errors"]))

    def test_audit_rejects_path_escape_and_reparse_point(self) -> None:
        os.makedirs(self.cards_dir, exist_ok=True)
        m_json = os.path.join(self.cards_dir, "_manifest.json")
        for bad_rel in ("../outside.md", "/abs/P01.md", "C:P01.md", "sub\\P01.md", "\\\\srv\\share\\P01.md"):
            with open(m_json, "w", encoding="utf-8") as fh:
                json.dump({"schema_version": 1, "papers": [{"paper_id": "P01", "group": "G1", "card_relpath": bad_rel}]}, fh)
            code, _, _ = _run_cli(["audit", "--manifest", m_json, "--json"])
            self.assertEqual(code, 2, f"Expected exit 2 for {bad_rel!r}")

        real_target = os.path.join(self.root, "junction_target")
        os.makedirs(real_target, exist_ok=True)
        with open(os.path.join(real_target, "P01.md"), "w", encoding="utf-8") as fh:
            fh.write(_make_card_text("P01", "G1"))
        junc_dir = os.path.join(self.cards_dir, "sub")
        with open(m_json, "w", encoding="utf-8") as fh:
            json.dump({"schema_version": 1, "papers": [{"paper_id": "P01", "group": "G1", "card_relpath": "sub/P01.md"}]}, fh)
        if os.name == "nt":
            mk = subprocess.run(["cmd", "/c", "mklink", "/J", junc_dir, real_target], capture_output=True, text=True)
            if mk.returncode == 0:
                self.assertEqual(_run_cli(["audit", "--manifest", m_json, "--json"])[0], 2)
        mock_dir = os.path.join(self.cards_dir, "mock_sub")
        os.makedirs(mock_dir, exist_ok=True)
        with open(os.path.join(mock_dir, "P01.md"), "w", encoding="utf-8") as fh:
            fh.write(_make_card_text("P01", "G1"))
        with open(m_json, "w", encoding="utf-8") as fh:
            json.dump({"schema_version": 1, "papers": [{"paper_id": "P01", "group": "G1", "card_relpath": "mock_sub/P01.md"}]}, fh)
        orig_inspect, target_norm = rc.inspect_path, os.path.normcase(os.path.abspath(mock_dir))
        side_eff = lambda p: (True, True) if os.path.normcase(os.path.abspath(p)) == target_norm else orig_inspect(p)
        with mock.patch.object(rc, "inspect_path", side_effect=side_eff):
            code_m, out_m, _ = _run_cli(["audit", "--manifest", m_json, "--json"])
            self.assertEqual(code_m, 2)
            self.assertIn("mock_sub", json.loads(out_m)["error"])

    def test_matrix_exports_escaped_md_safe_csv_and_blocks_on_audit_fail(self) -> None:
        _run_cli(["init-manifest", "--input", self.papers_json, "--cards-dir", self.cards_dir, "--scaffold"])
        m_json = os.path.join(self.cards_dir, "_manifest.json")
        out_md = os.path.join(self.root, "out", "matrix.md")
        out_csv = os.path.join(self.root, "out", "matrix.csv")

        # Audit fails on scaffolded cards -> matrix must fail and write nothing
        code_fail, _, _ = _run_cli(["matrix", "--manifest", m_json, "--out-md", out_md, "--out-csv", out_csv, "--json"])
        self.assertEqual(code_fail, 1)
        self.assertFalse(os.path.exists(out_md))
        self.assertFalse(os.path.exists(out_csv))

        with open(os.path.join(self.cards_dir, "P01_alpha.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_make_card_text("P01_alpha", "GPR-Field", quant="-4.9% bias | +3.7% gain", limitation="=SUM(A1:A2)"))
        with open(os.path.join(self.cards_dir, "P02_beta.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_make_card_text("P02_beta", "Sim-Only", quant="+cmd|' /C calc'!A0", limitation="+HYPERLINK(\"http://x\",\"y\")"))

        # Refuse overwriting manifest (_manifest.json / _manifest.md) or any card
        m_md = os.path.join(self.cards_dir, "_manifest.md")
        self.assertEqual(_run_cli(["matrix", "--manifest", m_json, "--out-md", m_json, "--json"])[0], 2)
        self.assertEqual(_run_cli(["matrix", "--manifest", m_json, "--out-md", m_md, "--json"])[0], 2)
        self.assertEqual(_run_cli(["matrix", "--manifest", m_json, "--out-md", out_md, "--out-csv", m_md, "--json"])[0], 2)
        self.assertEqual(_run_cli(["matrix", "--manifest", m_json, "--out-md", out_md, "--out-csv", os.path.join(self.cards_dir, "P01_alpha.md"), "--json"])[0], 2)

        code_ok, out_ok, _ = _run_cli(["matrix", "--manifest", m_json, "--out-md", out_md, "--out-csv", out_csv, "--json"])
        self.assertEqual(code_ok, 0, out_ok)
        with open(out_md, "rb") as fh: md_raw = fh.read()
        self.assertNotIn(b"\r", md_raw)
        md_text = md_raw.decode("utf-8")
        self.assertIn("- GPR-Field: 1", md_text)
        self.assertIn("- Sim-Only: 1", md_text)
        self.assertIn(r"-4.9% bias \| +3.7% gain", md_text)

        with open(out_csv, "rb") as fh: csv_raw = fh.read()
        self.assertNotIn(b"\r\n", csv_raw)
        with open(out_csv, "r", encoding="utf-8", newline="") as fh: rows = list(csv.DictReader(fh))
        self.assertEqual(rows[0]["quantitative_result"], "-4.9% bias | +3.7% gain")
        self.assertEqual(rows[0]["limitation"], "'=SUM(A1:A2)")
        self.assertEqual(rows[1]["quantitative_result"], "'+cmd|' /C calc'!A0")
        self.assertEqual(rows[1]["limitation"], "'+HYPERLINK(\"http://x\",\"y\")")
        for safe in ("+3.7%", "-4.9%", "-4.9% bias | +3.7% gain"):
            self.assertEqual(rc._sanitize_csv_cell(safe), safe)
        for unsafe in ("@cmd('calc')", "\tTAB", "\rCR", "-@SUM(1,1)", "+powershell -c 1"):
            self.assertEqual(rc._sanitize_csv_cell(unsafe), "'" + unsafe)

    def test_no_pycache_without_dash_B_and_gbk_terminal_safety(self) -> None:
        tool_dir = os.path.join(self.root, "isolated_tool")
        os.makedirs(tool_dir, exist_ok=True)
        tool_copy = os.path.join(tool_dir, "reading_cards.py")
        shutil.copy2(TOOL_PATH, tool_copy)

        _run_cli(["init-manifest", "--input", self.papers_json, "--cards-dir", self.cards_dir])
        with open(os.path.join(self.cards_dir, "P01_alpha.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_make_card_text("P01_alpha", "GPR-Field", quant="\U0001f9ea \u2248 -4.9% \u2022 OK"))
        with open(os.path.join(self.cards_dir, "P02_beta.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_make_card_text("P02_beta", "Sim-Only"))
        m_json = os.path.join(self.cards_dir, "_manifest.json")

        env = dict(os.environ)
        env.pop("PYTHONDONTWRITEBYTECODE", None)
        env["PYTHONIOENCODING"] = "gbk"
        p1 = subprocess.run([sys.executable, tool_copy, "audit", "--manifest", m_json], capture_output=True, env=env)
        self.assertEqual(p1.returncode, 0, p1.stderr.decode("gbk", errors="replace"))
        p2 = subprocess.run([sys.executable, tool_copy, "audit", "--manifest", m_json, "--json"], capture_output=True, env=env)
        self.assertEqual(p2.returncode, 0, p2.stderr.decode("gbk", errors="replace"))
        self.assertTrue(json.loads(p2.stdout.decode("ascii"))["ok"])
        self.assertFalse(os.path.exists(os.path.join(tool_dir, "__pycache__")))

    def test_hardening_self_overwrite_folding_placeholders_ads_and_oserror(self) -> None:
        self.assertEqual(_run_cli(["init-manifest", "--input", self.papers_json, "--cards-dir", self.cards_dir, "--scaffold"])[0], 0)
        m_json, m_md = os.path.join(self.cards_dir, "_manifest.json"), os.path.join(self.cards_dir, "_manifest.md")
        p1_md = os.path.join(self.cards_dir, "P01_alpha.md")
        for self_in in (m_json, m_md, p1_md):
            self.assertEqual(_run_cli(["init-manifest", "--input", self_in, "--cards-dir", self.cards_dir, "--json"])[0], 2)

        ml_json, ml_dir = os.path.join(self.root, "multiline.json"), os.path.join(self.root, "ml_cards")
        with open(ml_json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump([{"paper_id": "P01", "group": "Sim", "title": "Line1\n- authors: Evil\tInject", "authors": "Alice\r\nBob"}], fh)
        self.assertEqual(_run_cli(["init-manifest", "--input", ml_json, "--cards-dir", ml_dir, "--scaffold"])[0], 0)
        with open(os.path.join(ml_dir, "P01.md"), "r", encoding="utf-8") as fh: card_txt = fh.read()
        self.assertIn("- title: Line1 - authors: Evil Inject", card_txt)
        self.assertIn("- authors: Alice Bob", card_txt)
        self.assertNotIn("\n- authors: Evil", card_txt)

        for ok_val in ("<0.5 mm>", "< 1.2 m>", "无"): self.assertFalse(rc.is_placeholder(ok_val), ok_val)
        for bad_val in ("<待填>", "<TODO>", "N/A", "TBD", "TODO", "-", "—", "--", "..."): self.assertTrue(rc.is_placeholder(bad_val), bad_val)
        with open(p1_md, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_make_card_text("P01_alpha", "GPR-Field", quant="<0.5 mm>").replace("12 validation boreholes", "无"))
        with open(os.path.join(self.cards_dir, "P02_beta.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_make_card_text("P02_beta", "Sim-Only", limitation="N/A"))
        acode, aout, _ = _run_cli(["audit", "--manifest", m_json, "--json"])
        self.assertEqual((acode, len(json.loads(aout)["errors"])), (1, 1))
        self.assertIn("P02_beta", json.loads(aout)["errors"][0])

        for bad_cmd in (
            ["audit", "--manifest", f"{m_json}:stream", "--json"],
            ["init-manifest", "--input", f"{self.papers_json}:ads", "--cards-dir", self.cards_dir],
            ["matrix", "--manifest", m_json, "--out-md", os.path.join(self.root, "out.md:ads")],
        ):
            self.assertEqual(_run_cli(bad_cmd)[0], 2)

        with mock.patch.object(rc, "atomic_write_text", side_effect=PermissionError("disk denied")):
            c_os, _, err_os = _run_cli(["init-manifest", "--input", self.papers_json, "--cards-dir", self.cards_dir])
            self.assertEqual(c_os, 2); self.assertIn("disk denied", err_os)
            c_osj, out_osj, err_osj = _run_cli(["init-manifest", "--input", self.papers_json, "--cards-dir", self.cards_dir, "--json"])
            self.assertEqual(c_osj, 2); self.assertIn("disk denied", err_osj); self.assertFalse(json.loads(out_osj)["ok"])


if __name__ == "__main__":
    unittest.main()
