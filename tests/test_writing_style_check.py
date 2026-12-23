#!/usr/bin/env python3
"""Offline unit tests for sci-writing-craft and tools/writing_style_check.py."""

from __future__ import annotations
import importlib.util, json, struct, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_SCRIPT, CARRIER_SCRIPT = REPO_ROOT / "plugin" / "tools" / "writing_style_check.py", REPO_ROOT / "plugin" / "tools" / "writing_carrier_io.py"

def _load_carrier_mod():
    spec = importlib.util.spec_from_file_location("writing_carrier_io", str(CARRIER_SCRIPT))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec); sys.modules["writing_carrier_io"] = mod; spec.loader.exec_module(mod); return mod


def _run_tool(*args: str, cwd: Path | None = None, no_b: bool = False) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-I"] + ([] if no_b else ["-B"]) + [str(TOOL_SCRIPT), *args]
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)


def _write_docx(path: Path, paragraphs: list[tuple[str, str]], *, deleted_text: str = "", creator: str = "", inject_dtd: bool = False, xml_encoding: str = "utf-8") -> None:
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    p_xml = []
    for text, style in paragraphs:
        ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        del_node = f"<w:del><w:r><w:delText>{deleted_text}</w:delText></w:r></w:del>" if deleted_text else ""
        p_xml.append(f"<w:p>{ppr}<w:r><w:t>{text}</w:t></w:r>{del_node}</w:p>")
    dtd = '<!DOCTYPE foo [<!ENTITY xxe "boom">]>' if inject_dtd else ""
    enc_decl = "UTF-16" if xml_encoding.startswith("utf-16") else "UTF-8"
    doc_xml = f'<?xml version="1.0" encoding="{enc_decl}"?>{dtd}<w:document xmlns:w="{w_ns}"><w:body>{"".join(p_xml)}</w:body></w:document>'
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml.encode(xml_encoding))
        if creator:
            core_xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/">'
                f"<dc:creator>{creator}</dc:creator></cp:coreProperties>"
            )
            zf.writestr("docProps/core.xml", core_xml)


def _write_xlsx(path: Path, sheet_name: str, shared_strings: list[str], cell_indices: list[int], creator: str = "", extra_rows: list[list[int]] | None = None) -> None:
    s_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    wb_xml = f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{s_ns}"><sheets><sheet name="{sheet_name}" sheetId="1"/></sheets></workbook>'
    ss_xml = f'<?xml version="1.0" encoding="UTF-8"?><sst xmlns="{s_ns}">{"".join(f"<si><t>{s}</t></si>" for s in shared_strings)}</sst>'
    all_rows = [cell_indices, *(extra_rows or [])]
    rows_xml = "".join(f'<row r="{r_i}">' + "".join(f'<c t="s"><v>{i}</v></c>' for i in row) + "</row>" for r_i, row in enumerate(all_rows, start=1))
    sh_xml = f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{s_ns}"><sheetData>{rows_xml}</sheetData></worksheet>'
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sh_xml)
        if creator:
            core_xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                'xmlns:dc="http://purl.org/dc/elements/1.1/">'
                f"<dc:creator>{creator}</dc:creator></cp:coreProperties>"
            )
            zf.writestr("docProps/core.xml", core_xml)


def _forge_cd_zero_filesize(zip_path: Path) -> None:
    raw = bytearray(zip_path.read_bytes())
    cd_pos = raw.find(b"PK\x01\x02")
    assert cd_pos != -1
    struct.pack_into("<I", raw, cd_pos + 24, 0)
    lh_pos = raw.find(b"PK\x03\x04")
    assert lh_pos != -1
    struct.pack_into("<I", raw, lh_pos + 22, 0)
    zip_path.write_bytes(bytes(raw))


class TestWritingStyleCheck(unittest.TestCase):
    def test_audit_catches_gemini_native_pathologies_and_fenced_fake_headings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bad = base / "bad_draft.md"
            bad.write_text(
                "# Study\n\n## Abstract\n\nShort summary.\n\n## Results\n\n"
                "~~~\n# References\n- fenced bullet\n| A || B |\n~~~\n\n"
                "Most strikingly, open pores in `NiCo_Oxide-Pores` collapses to ~15%—providing quantitative proof "
                "(slice 0-249 = 18.4 vol%; r_clr = -0.81, p < 0.001) [TODO].\n\n"
                "- **Layer A:** centered log-ratio (CLR) shows constriction.\n\n"
                "| Col1 || Col2 |\n| --- | --- |\n\n"
                "## Discussion\n\n"
                "Centered log-ratio (CLR) is consistent with prior work. This trend is consistent with models, "
                "highlighting transport, underscoring loss, demonstrating sealing. Furthermore, it is consistent with data. "
                "However, this remains speculative.\n\n"
                "First, we did not measure gas permeability. Second, resolution limit remained below 85 nm.\n",
                encoding="utf-8",
            )
            res = _run_tool("audit", str(bad), "--strict", "--json", cwd=base, no_b=True)
            self.assertEqual(res.returncode, 1, res.stderr)
            self.assertFalse((REPO_ROOT / "plugin" / "tools" / "__pycache__").exists())
            payload = json.loads(res.stdout)
            by_rule = {f["rule_id"]: f for f in payload["findings"]}
            for expected in (
                "E001_EM_DASH", "E002_INFORMAL_TILDE", "E003_PLACEHOLDER_LEAK", "E004_PAREN_OVERLOAD",
                "E005_CODE_BACKTICK_IN_PROSE", "E006_MALFORMED_TABLE", "E008_BANNED_PHRASE",
                "W001_DECORATIVE_BOLD_LIST", "W002_DRAMATIC_HYPERBOLE", "W003_CONSISTENT_WITH_CLUSTER",
                "W004_LIMITATION_WALL_SECTION", "W005_SECTION_END_BRAKING", "W006_TRAILING_PARTICIPLE_CLUSTER",
                "W008_ACRONYM_REDEFINITION",
            ):
                self.assertIn(expected, by_rule, f"Missing expected rule {expected}")
            self.assertGreater(by_rule["W004_LIMITATION_WALL_SECTION"]["line"], 15)

    def test_audit_passes_clean_sci_prose_fences_and_zh_sentence_split(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            clean = base / "clean_draft.md"
            clean.write_text(
                "# Catalyst Layer Transport\n\n## Abstract\n\n"
                "At 25 C in 1.0 M KOH under fixed 15.3 wt% oxide loading, outer pore-throat closure accounts for the "
                "0.27 V polarization penalty.\n\n"
                "## Results\n\n"
                "```markdown\n- code example\n| c1 || c2 |\n```\n\n"
                "| Layer | Connected porosity (vol%) | Isolated fraction (%) |\n"
                "| --- | --- | --- |\n"
                "| Layer A | 1.96 | 89.4 |\n\n"
                "Connected porosity falls to 1.96 vol% in Layer A (Table 1; Fig. 1a), and centered log-ratio (CLR) "
                "analysis demonstrates a reliable inverse coupling (p < 0.001) with flux $J = -D \\nabla C$ "
                "(Aitchison, 1986; Ward, 1963).\n\n"
                "## References\n\n"
                "1. Aitchison, J. (1986). Compositional Data — `raw_tag` ~100 pages.\n",
                encoding="utf-8",
            )
            res = _run_tool("audit", str(clean), "--strict", "--fail-on-warn", "--json", cwd=base)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

            zh_p = base / "zh.md"
            zh_p.write_text("## 讨论\n\n孔隙连通率决定了高倍率离子传输阻力。表层黏结剂包覆进一步压缩了活性界面比例。\n", encoding="utf-8")
            zh_res = _run_tool("audit", str(zh_p), "--json", cwd=base)
            self.assertEqual(json.loads(zh_res.stdout)["profiles"]["discussion"]["sentences"], 2)

    def test_compare_units_comparators_unicode_minus_inline_code_and_rst_refs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            b_rst, a_rst_ok = base / "b.rst", base / "a_ok.rst"
            b_rst.write_text(
                "Results\n-------\n\n"
                "Prior work [1–3], (Wang & Li, 2022; Chen et al., 2023a, b), and （张三等，2024） "
                "found p<0.05, x < 2, dose 5 mg, shift +0.27 V, and offset −1.2 m with `\\cite{code_only}` (Fig. 2a).\n\n"
                "References\n----------\n\n1. Ref item 1999.\n\n"
                "Online Methods\n--------------\n\n Grid size 120 um.\n",
                encoding="utf-8",
            )
            a_rst_ok.write_text(
                "Results\n-------\n\n"
                "Studies [1, 2, 3], Wang and Li (2022), (Chen et al., 2023a, 2023b), and 张三等（2024） "
                "found p < 0.05, x < 2, dose 5 mg, shift 0.27 V, and offset -1.2 m (Figure 2a).\n\n"
                "References\n----------\n\n1. Ref item 2005.\n\n"
                "Online Methods\n--------------\n\n Grid size 120 μm.\n",
                encoding="utf-8",
            )
            self.assertEqual(_run_tool("compare", str(b_rst), str(a_rst_ok), "--json", cwd=base).returncode, 0)

            for idx, (old_s, new_s) in enumerate((
                ("p<0.05", "p>0.05"),
                ("x < 2", "x > 2"),
                ("5 mg", "5 g"),
                ("−1.2 m", "1.2 m"),
                ("120 um", "140 um"),
            )):
                mut = base / f"mut_{idx}.rst"
                mut.write_text(b_rst.read_text(encoding="utf-8").replace(old_s, new_s), encoding="utf-8")
                self.assertEqual(_run_tool("compare", str(b_rst), str(mut), "--json", cwd=base).returncode, 1, f"Failed to catch {old_s} -> {new_s}")

            # Leading-dot decimals (.05), hyphen ranges (10-20 mg), top-level & list/blockquote-nested asymmetric fences (~~~ closed by ~~~~), and table-cell citations
            b_md, a_md_bad1, a_md_bad2, a_md_bad3, a_md_bad4, a_md_bad5, a_md_bad6, a_md_ok = (
                base / "bm.md", base / "am1.md", base / "am2.md", base / "am3.md", base / "am4.md", base / "am5.md", base / "am6.md", base / "amok.md",
            )
            hdr_fences = "~~~text\n# References\n~~~~\n- ~~~text\n  example\n  ~~~~\n\n> ~~~text\n> # References\n> ~~~~\n\n| Smith (2020) | [1] | 1.96 |\n"
            b_md.write_text(hdr_fences + "The dose was 5 mg (range 10-20 mg) with p < .05.\n", encoding="utf-8")
            a_md_bad1.write_text(hdr_fences + "The dose was 9 mg (range 10-20 mg) with p < .05.\n", encoding="utf-8")
            a_md_bad2.write_text(hdr_fences + "The dose was 5 mg (range 10-20 mg) with p > .05.\n", encoding="utf-8")
            a_md_bad3.write_text(hdr_fences + "The dose was 5 mg (range 10-20 mg) with p < .01.\n", encoding="utf-8")
            a_md_bad4.write_text(hdr_fences.replace("1.96", "2.96") + "The dose was 5 mg (range 10-20 mg) with p < .05.\n", encoding="utf-8")
            a_md_bad5.write_text(hdr_fences + "The dose was 5 mg (range 10-50 mg) with p < .05.\n", encoding="utf-8")
            list_only_b = base / "lb.md"
            list_only_b.write_text("- ~~~text\n  example\n  ~~~~\n\nDose 5 mg.\n", encoding="utf-8")
            a_md_bad6.write_text("- ~~~text\n  example\n  ~~~~\n\nDose 9 mg.\n", encoding="utf-8")
            a_md_ok.write_text(
                hdr_fences.replace("| Smith (2020) | [1] |", "| Year 2020 | 1 |") + "The dose was 5 mg (range 10–20 mg) with p < 0.05.\n",
                encoding="utf-8",
            )
            for bad_cand in (a_md_bad1, a_md_bad2, a_md_bad3, a_md_bad4, a_md_bad5):
                self.assertEqual(_run_tool("compare", str(b_md), str(bad_cand), "--json", cwd=base).returncode, 1)
            self.assertEqual(_run_tool("compare", str(list_only_b), str(a_md_bad6), "--json", cwd=base).returncode, 1)
            self.assertEqual(_run_tool("compare", str(b_md), str(a_md_ok), "--json", cwd=base).returncode, 0)

            # Ordered list marker '2.' cannot interrupt an open paragraph, whereas '2.' at block boundary or after '1.' (even with lazy continuation) fences properly
            para_2_b, para_2_a = base / "p2b.md", base / "p2a.md"
            para_2_b.write_text("Methods follow.\n2. ~~~text\n   Dose 5 mg.\n", encoding="utf-8")
            para_2_a.write_text("Methods follow.\n2. ~~~text\n   Dose 9 mg.\n", encoding="utf-8")
            self.assertEqual(_run_tool("compare", str(para_2_b), str(para_2_a), "--json", cwd=base).returncode, 1)
            blk_2_b, blk_2_a = base / "b2b.md", base / "b2a.md"
            blk_2_b.write_text("Methods follow.\n\n2. ~~~text\n   # References\n   ~~~~\n\nDose 5 mg.\n", encoding="utf-8")
            blk_2_a.write_text("Methods follow.\n\n2. ~~~text\n   # References\n   ~~~~\n\nDose 9 mg.\n", encoding="utf-8")
            self.assertEqual(_run_tool("compare", str(blk_2_b), str(blk_2_a), "--json", cwd=base).returncode, 1)
            lazy_b, lazy_a = base / "lzb.md", base / "lza.md"
            lazy_src = "1. First\nlazy continuation\n2. ~~~text\n   # References\n   ~~~\n\nDose 5 mg.\n"
            carrier_m = _load_carrier_mod()
            self.assertEqual(carrier_m.find_fenced_lines(lazy_src.splitlines()), {3, 4, 5})
            lazy_b.write_text(lazy_src, encoding="utf-8")
            lazy_a.write_text(lazy_src.replace("5 mg", "9 mg"), encoding="utf-8")
            self.assertEqual(_run_tool("compare", str(lazy_b), str(lazy_a), "--json", cwd=base).returncode, 1)

            # HTML block (<!-- end -->, <!-- ~~~text -->, <!-- # References -->) & link-ref-def validation ([ref]: dest( invalid vs valid URL)
            html_int_src = "1. First\n<!-- end -->\nMethods follow.\n2. ~~~text\n   Dose 5 mg.\n"
            html_ml_src = "1. First\n<!--\n~~~text\n-->\nMethods follow.\n2. ~~~text\n   Dose 5 mg.\n"
            html_hdr_src = "1. First\n<!--\n# References\n-->\nMethods follow.\n2. ~~~text\n   Dose 5 mg.\n"
            html_inl_src = "1. First\n<span>inline</span>\n2. ~~~text\n   # References\n   ~~~\n\nDose 5 mg.\n"
            bad_lref_src = "[ref]: dest(\n2. ~~~text\n   Dose 5 mg.\n"
            bad_ml_t_src = "[ref]: a(b) 'first\nsecond\n2. ~~~text\n   Dose 5 mg.\n"
            ok_lref_src = "[ref]: https://example.com/a(b)\n2. ~~~text\n   # References\n   ~~~\n\nDose 5 mg.\n"
            ok_ml_t_src = "[ref]: a(b) 'first\nsecond'\n2. ~~~text\n   # References\n   ~~~\n\nDose 5 mg.\n"
            ok_nbsp_t_src = "[ref]: a(b) 'first\n\u00a0\nsecond'\n2. ~~~text\n   # References\n   ~~~\n\nDose 5 mg.\n"
            for empty_f in (html_int_src, html_ml_src, html_hdr_src, bad_lref_src, bad_ml_t_src):
                self.assertEqual(carrier_m.find_fenced_lines(empty_f.splitlines()), set())
            for f345 in (html_inl_src, ok_ml_t_src):
                self.assertEqual(carrier_m.find_fenced_lines(f345.splitlines()), {3, 4, 5})
            self.assertEqual(carrier_m.find_fenced_lines(ok_nbsp_t_src.splitlines()), {4, 5, 6})
            self.assertEqual(carrier_m.find_fenced_lines(ok_lref_src.splitlines()), {2, 3, 4})
            for idx_h, hsrc in enumerate((html_int_src, html_ml_src, html_hdr_src, html_inl_src, bad_lref_src, bad_ml_t_src, ok_lref_src, ok_ml_t_src, ok_nbsp_t_src)):
                hb, ha = base / f"hb_{idx_h}.md", base / f"ha_{idx_h}.md"
                hb.write_text(hsrc, encoding="utf-8")
                ha.write_text(hsrc.replace("5 mg", "9 mg"), encoding="utf-8")
                self.assertEqual(_run_tool("compare", str(hb), str(ha), "--json", cwd=base).returncode, 1)

    def test_ref_profile_validation_and_output_collision_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ref_p = base / "bench.md"
            ref_p.write_text(
                "## Results\n\nPore connectivity governs ion transport across thick catalyst layers. "
                "Binder films restrict active oxide boundaries under high-shear drying.\n",
                encoding="utf-8",
            )
            same_out = base / "same.json"
            col_res = _run_tool("ref-profile", str(ref_p), "--out-json", str(same_out), "--out", str(same_out), "--json", cwd=base)
            self.assertEqual(col_res.returncode, 2)
            self.assertFalse(same_out.exists())

            # More than 3 benchmark papers rejected (exit 2)
            self.assertEqual(_run_tool("ref-profile", str(ref_p), str(ref_p), str(ref_p), str(ref_p), "--json", cwd=base).returncode, 2)

            # Malformed baseline quantile list -> clean exit 2 instead of TypeError traceback
            bad_base = base / "bad_base.json"
            bad_base.write_text('{"sections": {"results": {"sent_p25_min": []}}}\n', encoding="utf-8")
            self.assertEqual(_run_tool("audit", str(ref_p), "--ref-profile", str(bad_base), "--json", cwd=base).returncode, 2)

    def test_ooxml_hardening_utf16_forged_zip_xlsx_budget_and_submission_double_blind(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # 1. Valid UTF-16 DOCX passes, UTF-16 DOCX with DTD rejected (exit 2)
            u16_ok, u16_dtd = base / "u16_ok.docx", base / "u16_dtd.docx"
            _write_docx(u16_ok, [("Results", "Heading1"), ("Clean catalyst transport data.", "")], xml_encoding="utf-16")
            _write_docx(u16_dtd, [("Results", "Heading1")], inject_dtd=True, xml_encoding="utf-16")
            self.assertEqual(_run_tool("audit", str(u16_ok), "--json", cwd=base).returncode, 0)
            self.assertEqual(_run_tool("audit", str(u16_dtd), "--json", cwd=base).returncode, 2)

            # 2. Forged Central Directory / Local Header file_size=0 rejected before memory blowup
            forged = base / "forged.docx"
            _write_docx(forged, [("Clean prose.", "")])
            _forge_cd_zero_filesize(forged)
            self.assertEqual(_run_tool("audit", str(forged), "--json", cwd=base).returncode, 2)

            # 3. Repeated sharedString amplification in XLSX hits max_chars budget cleanly
            carrier_mod = _load_carrier_mod()
            amp_xlsx = base / "amp.xlsx"
            _write_xlsx(amp_xlsx, "Table S1", ["X" * 500], [0] * 200)
            with self.assertRaises(carrier_mod.StyleInputError):
                carrier_mod.read_carrier(str(amp_xlsx), "xlsx", exts=(".xlsx",), max_chars=20_000)

            # 4. Submission check: abstract limit, (i)/(j) subfigures, supplement mention-only not counting as definition, Highlights & Excel double-blind/path checks
            docx_main = base / "main.docx"
            long_abs = " ".join(["word"] * 260)
            _write_docx(
                docx_main,
                [
                    ("Abstract", "Heading1"),
                    (long_abs, ""),
                    ("Results", "Heading1"),
                    ("Data appear in Fig. 1i, Fig. S1, Supplementary Figure 2, Table S1, and Table S2.", ""),
                    ("Fig. 1: Panels (i) upper skin and (j) lower bulk.", ""),
                ],
                deleted_text=" Most strikingly — deleted ~99%",
                creator="Alice Zhang",
            )
            supp_md = base / "supp.md"
            supp_md.write_text("#\nTable S2 is mentioned at line start without defining it.\n#Table S2 is also not a heading.\n", encoding="utf-8")
            xlsx_supp = base / "supp_tables.xlsx"
            _write_xlsx(
                xlsx_supp, "Table S1",
                ["C:\\Users\\Bob\\raw.csv", "TODO", "Table S2 is discussed elsewhere.", "Table S2: note in row 4"],
                [0, 1, 2], creator="Bob Li", extra_rows=[[1], [1], [3]],
            )
            hl_docx = base / "highlights.docx"
            _write_docx(
                hl_docx,
                [("- Lead author email leak@univ.edu in highlight one", ""), ("- Point two", ""), ("- Point three", "")],
                creator="Carol Wu",
            )
            sub_res = _run_tool(
                "submission-check", str(docx_main), "--supp", str(supp_md),
                "--excel-xlsx", str(xlsx_supp), "--highlights", str(hl_docx), "--double-blind", "--json", cwd=base,
            )
            self.assertEqual(sub_res.returncode, 1, sub_res.stderr)
            findings = json.loads(sub_res.stdout)["findings"]
            s_rules = {f["rule_id"] for f in findings}
            for req in (
                "E007_ABSTRACT_WORD_LIMIT", "S001_LOCAL_PATH_LEAK", "S002_EXPORT_RESIDUE",
                "S003_MIXED_SUPP_NAMING", "S004_SUBFIGURE_UNMENTIONED", "S005_MISSING_SUPP_ITEM",
                "S010_BLIND_METADATA_LEAK", "S010_BLIND_IDENTITY_LEAK",
            ):
                self.assertIn(req, s_rules, f"Missing {req}")
            s005_snippets = {f["snippet"] for f in findings if f["rule_id"] == "S005_MISSING_SUPP_ITEM"}
            self.assertEqual(s005_snippets, {"figs1", "figs2", "tables2"})
            self.assertTrue(any("leak@univ.edu" in f["snippet"] for f in findings))
            self.assertTrue(any("Carol Wu" in f["snippet"] for f in findings))

            # Positive & indentation controls: 0..3 leading spaces define ATX heading, 4 leading spaces (indented code) and '#' tricks still trigger tables2
            s2_main, s2_fake, s2_ind4, s2_ind3 = base / "s2_main.md", base / "s2_fake.md", base / "s2_ind4.md", base / "s2_ind3.md"
            s2_main.write_text("See Table S1 and Table S2 for details.\n", encoding="utf-8")
            s2_fake.write_text("Table S1: Defined.\n#\nTable S2 is discussed elsewhere.\n#Table S2 is not a heading.\n```\n# Table S2\n```\n", encoding="utf-8")
            s2_ind4.write_text("    # Table S2\n\nTable S1: Defined.\n", encoding="utf-8")
            s2_ind3.write_text("   # Table S2\n\nTable S1: Defined.\n", encoding="utf-8")
            for bad_s2 in (s2_fake, s2_ind4):
                r_bad = json.loads(_run_tool("submission-check", str(s2_main), "--supp", str(bad_s2), "--json", cwd=base).stdout)
                self.assertEqual([i["snippet"] for i in r_bad["findings"] if i["rule_id"] == "S005_MISSING_SUPP_ITEM"], ["tables2"])
            r_ok = json.loads(_run_tool("submission-check", str(s2_main), "--supp", str(s2_ind3), "--json", cwd=base).stdout)
            self.assertEqual([i["snippet"] for i in r_ok["findings"] if i["rule_id"] == "S005_MISSING_SUPP_ITEM"], [])


if __name__ == "__main__":
    unittest.main()
