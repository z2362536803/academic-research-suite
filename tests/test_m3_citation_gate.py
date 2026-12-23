#!/usr/bin/env python3
"""Offline unit tests for plugin/tools/citation_extract.py and citation_gate.py."""

from __future__ import annotations

import contextlib, http.server, importlib.util, io, json, os, shutil, subprocess, sys, tempfile, threading, unittest, urllib.parse
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.join(REPO_ROOT, "plugin", "tools")


def _load(name: str):
    path = os.path.join(TOOLS_DIR, f"{name}.py")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ext = _load("citation_extract")
gate = _load("citation_gate")


class _MockScholarServer:
    """Loopback HTTP server simulating Crossref and OpenAlex APIs."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requests: list[str] = []
        self.redirect_paths: set[str] = set()
        self.oversize_paths: set[str] = set()
        self.crossref_works: dict[str, dict[str, object]] = {}
        self.crossref_searches: list[dict[str, object]] = []
        self.openalex_works: dict[str, dict[str, object]] = {}
        self.openalex_searches: list[dict[str, object]] = []
        parent = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                with parent.lock: parent.requests.append(self.path)
                base_path = self.path.split("?", 1)[0]
                if base_path in parent.redirect_paths:
                    self.send_response(302); self.send_header("Location", "/evil-redirect"); self.end_headers(); return
                if base_path in parent.oversize_paths:
                    payload = b'{"message": "' + (b"x" * (gate.MAX_RESPONSE_BYTES + 128)) + b'"}'
                    self.send_response(200); self.send_header("Content-Length", str(len(payload))); self.end_headers(); self.wfile.write(payload); return
                if base_path.startswith("/cr/works/"):
                    doi = urllib.parse.unquote(base_path[len("/cr/works/"):]).lower()
                    if doi in parent.crossref_works: self._send_json(200, {"status": "ok", "message": parent.crossref_works[doi]})
                    else: self._send_json(404, {"status": "failed"})
                    return
                if base_path == "/cr/works":
                    self._send_json(200, {"status": "ok", "message": {"items": parent.crossref_searches}}); return
                if base_path.startswith("/oa/works/https://doi.org/"):
                    doi = urllib.parse.unquote(base_path[len("/oa/works/https://doi.org/"):]).lower()
                    if doi in parent.openalex_works: self._send_json(200, parent.openalex_works[doi])
                    else: self._send_json(404, {"error": "not found"})
                    return
                if base_path == "/oa/works":
                    self._send_json(200, {"results": parent.openalex_searches}); return
                self._send_json(404, {"error": "unknown"})

            def _send_json(self, status: int, obj: dict[str, object]) -> None:
                raw = json.dumps(obj).encode("utf-8")
                self.send_response(status); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

            def log_message(self, format: str, *args) -> None: return

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    @property
    def crossref_base(self) -> str: return f"http://127.0.0.1:{self.port}/cr"

    @property
    def openalex_base(self) -> str: return f"http://127.0.0.1:{self.port}/oa"

    def close(self) -> None: self.srv.shutdown(); self.srv.server_close()


class TestCitationExtractAndGate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.srv = _MockScholarServer()

    def tearDown(self) -> None:
        self.srv.close()
        self.tmp.cleanup()

    def _write(self, rel: str, content: str) -> str:
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh: fh.write(content)
        return p

    def _read(self, path: str) -> str:
        with open(path, "r", encoding="utf-8") as fh: return fh.read()

    def test_extract_md_tex_bib_headings_and_paren_doi(self) -> None:
        md = (
            "# Intro\n\nReferences to earlier studies matter. See https://doi.org/10.1000/inline.1 and arXiv:2301.07041.\n\n"
            "## References\n\n"
            "[1] Vaswani, A., Shazeer, N. (2017). Attention is all you need. NeurIPS, 30. https://doi.org/10.5555/3295222.3295349.\n"
            "[2] He, K., Zhang, X., Ren, S., Sun, J. Deep Residual Learning for Image Recognition. CVPR, 2016. doi:10.1109/CVPR.2016.90\n"
            "[3] Huang, C. (2020). Clinical features of patients. Lancet. (https://doi.org/10.1016/S0140-6736(20)30183-5).\n"
        )
        cits = ext.extract_citations(md, ".md")
        self.assertEqual(len(cits), 5)
        self.assertEqual(cits[0]["doi"], "10.5555/3295222.3295349")
        self.assertEqual(cits[0]["first_author_surname"], "vaswani")
        self.assertEqual(cits[0]["year"], 2017)
        self.assertIn("attention", cits[0]["title"].lower())
        self.assertEqual(cits[1]["first_author_surname"], "he")
        self.assertEqual(cits[2]["doi"], "10.1016/s0140-6736(20)30183-5")
        self.assertEqual(cits[3]["doi"], "10.1000/inline.1")
        self.assertEqual(cits[4]["arxiv"], "2301.07041")
        self.assertEqual(ext.extract_citations("See [paper](https://doi.org/10.1016/S0140-6736(20)30183-5).", ".md")[0]["doi"], "10.1016/s0140-6736(20)30183-5")

        # Plain REFERENCES and bold **References** headings recognized; prose line is ignored.
        plain_cits = ext.extract_citations("References to prior work are omitted.\n\nREFERENCES\n\n[1] Lin, W. (2021). Plain Heading Study. doi:10.1000/p.1\n", ".md")
        bold_cits = ext.extract_citations("**References**\n\n[1] Lin, W. (2021). Bold Heading Study. doi:10.1000/b.1\n", ".md")
        self.assertEqual([c["doi"] for c in plain_cits], ["10.1000/p.1"])
        self.assertEqual([c["doi"] for c in bold_cits], ["10.1000/b.1"])

        bib = '@article{muller2021,\n  author = {M{\\"u}ller, Klaus and Doe, Jane},\n  title = {{Graph Neural Networks for Molecules}},\n  year = {2021},\n  doi = {https://doi.org/10.1038/S41586-021-00001-1},\n  eprint = {2101.12345v2}\n}\n'
        bcits = ext.extract_citations(bib, ".bib")
        self.assertEqual((len(bcits), bcits[0]["key"], bcits[0]["first_author_surname"], bcits[0]["doi"], bcits[0]["arxiv"]),
                         (1, "muller2021", "muller", "10.1038/s41586-021-00001-1", "2101.12345"))

        tex = "\\begin{thebibliography}{9}\n\\bibitem{lecun2015} LeCun, Y., Bengio, Y., Hinton, G. (2015). Deep learning. Nature. doi:10.1038/nature14539\n\\end{thebibliography}\n"
        tcits = ext.extract_citations(tex, ".tex")
        self.assertEqual((len(tcits), tcits[0]["ref_id"], tcits[0]["doi"], tcits[0]["year"]), (1, "lecun2015", "10.1038/nature14539", 2015))

    def test_non_latin_surnames_and_compare_rules(self) -> None:
        # P1-3: Cyrillic, Korean, Kana, punctuation-only surnames never raise IndexError.
        self.assertIsNone(ext.extract_first_author_surname([{"family": "\u0418\u0432\u0430\u043d\u043e\u0432"}]))
        self.assertEqual(ext.extract_first_author_surname([{"family": "\u0418\u0432\u0430\u043d\u043e\u0432", "name": "Ivanov, A."}]), "ivanov")
        self.assertIsNone(ext.extract_first_author_surname([{"lastName": "\uae40"}]))
        self.assertIsNone(ext.extract_first_author_surname([{"family": "\u30bf\u30ca\u30ab"}]))
        self.assertIsNone(ext.extract_first_author_surname([{"family": "..."}]))
        self.assertIsNone(ext.extract_first_author_surname([{"family": "---"}]))

        base = {"doi": "10.1000/xyz", "title": "Attention Is All You Need", "year": 2017, "first_author_surname": "vaswani"}
        ok = ext.compare_citation(base, {"doi": "https://doi.org/10.1000/XYZ", "title": "Attention is all you need.", "year": 2018, "author": "Ashish Vaswani"})
        self.assertEqual(ok["status"], "match")
        self.assertTrue(any("year_diff_1" in n for n in ok["notes"]))
        for bad_kw, expect_tok in (
            ({"doi": "10.1000/xyz", "title": "Unrelated Chemistry Survey", "year": 2017, "author": "Ashish Vaswani"}, "title_mismatch"),
            ({"doi": "10.1000/xyz", "title": "Attention Is All You Need", "year": 2020, "author": "Ashish Vaswani"}, "year_mismatch"),
            ({"doi": "10.1000/xyz", "title": "Attention Is All You Need", "year": 2017, "author": "John Smith"}, "author_mismatch"),
        ):
            res = ext.compare_citation(base, bad_kw)
            self.assertEqual(res["status"], "mismatch")
            self.assertTrue(any(expect_tok in r for r in res["reasons"]))

        # P2-14: Stopwords stripped; generic short title cannot match long or uncorroborated title.
        self.assertLess(ext.title_similarity("A Survey of Deep Learning", "A Survey of Deep Learning for Autonomous Driving in Urban Traffic"), 0.55)
        generic_cmp = ext.compare_citation({"title": "A Survey of Deep Learning"}, {"title": "A Survey of Deep Learning Methods", "year": 2021, "author": "Bob"})
        self.assertEqual(generic_cmp["status"], "mismatch")
        self.assertTrue(any("title_mismatch" in r for r in generic_cmp["reasons"]))

    def test_offline_cards_manifest_zero_socket_and_unverified(self) -> None:
        self._write("cards/vaswani.md", "# Card\n- authors: Vaswani, Ashish\n- year: 2017\n- doi: 10.5555/3295222.3295349\n")
        manifest = self._write("cards/_manifest.json", json.dumps({
            "schema_version": 1,
            "papers": [{"paper_id": "vaswani", "group": "G1", "title": "Attention Is All You Need", "card_relpath": "vaswani.md"}],
        }))
        draft = self._write("draft.md", (
            "## References\n\n"
            "[1] Vaswani, A. (2017). Attention Is All You Need. doi:10.5555/3295222.3295349\n"
            "[2] Ghost, X. (2025). Hallucinated Paper Not In Local Index. doi:10.9999/ghost.1\n"
        ))
        out_md = os.path.join(self.root, "report.md")
        with mock.patch("socket.socket.connect", side_effect=AssertionError("offline socket")):
            rep = gate.verify_manuscript(draft, cards_manifest=manifest, skip_zotero=True, online=False, out_path=out_md)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["summary"][gate.VERIFIED_LOCAL], 1)
        self.assertEqual(rep["summary"][gate.UNVERIFIED_OFFLINE], 1)
        self.assertEqual(self.srv.requests, [])
        self.assertTrue(os.path.isfile(out_md))

    def test_zotero_envelope_arg_injection_bat_reject_and_scalar(self) -> None:
        fake_cli = self._write("fake_zotero.exe", "")
        if os.name != "nt": os.chmod(fake_cli, 0o755)
        bat_cli = self._write("evil_zotero.bat", "@echo off\n")
        draft = self._write("paper.bib", '@article{inj, author={Doe, Jane}, title={--delete-all Real Local Zotero Paper}, year={2022}}\n')
        seen_envs, seen_cmds = [], []

        def _fake_run(cmd, env=None, **kwargs):
            seen_cmds.append(list(cmd))
            seen_envs.append(dict(env or {}))
            envelope = {"ok": True, "command": "search", "schema": 1, "data": {"items": [
                {"key": "Z1", "data": {"title": "--delete-all Real Local Zotero Paper", "date": "2022-05-01", "creators": [{"firstName": "Jane", "lastName": "Doe"}]}}
            ]}}
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(envelope), stderr="")

        with mock.patch.dict(os.environ, {"ZOTERO_API_KEY": "secret_key", "ZOTERO_LIBRARY_ID": "99999", "ZOTERO_LOCAL": "false"}):
            with mock.patch.object(gate.subprocess, "run", side_effect=_fake_run):
                rep = gate.verify_manuscript(draft, zotero_cli=fake_cli, online=False)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["zotero_status"], "available")
        self.assertEqual(rep["results"][0]["status"], gate.VERIFIED_LOCAL)
        self.assertEqual(seen_envs[0].get("ZOTERO_LOCAL"), "true")
        self.assertNotIn("ZOTERO_API_KEY", seen_envs[0])
        self.assertNotIn("ZOTERO_LIBRARY_ID", seen_envs[0])
        # Verify --qmode everything and -- before query starting with '-'.
        cmd0 = seen_cmds[0]
        self.assertEqual(cmd0[cmd0.index("--qmode") + 1], "everything")
        self.assertEqual(cmd0[-2], "--")
        self.assertTrue(cmd0[-1].startswith("--delete-all"))

        # Scalar JSON "5" returns unavailable without AttributeError.
        with mock.patch.object(gate.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout="5", stderr="")):
            rep_scalar = gate.verify_manuscript(draft, zotero_cli=fake_cli, online=False)
        self.assertFalse(rep_scalar["ok"])
        self.assertEqual(rep_scalar["zotero_status"], "unavailable")
        self.assertEqual(rep_scalar["results"][0]["status"], gate.UNVERIFIED_OFFLINE)

        # Windows rejects .bat / .cmd to block BatBadBut injection.
        if os.name == "nt":
            with self.assertRaises(gate.GateInputError):
                gate.verify_manuscript(draft, zotero_cli=bat_cli, online=False)
            with mock.patch.object(gate.subprocess, "run", side_effect=AssertionError("bat executed")):
                self.assertEqual(gate._query_zotero_local({"title": "X"}, bat_cli, 5.0), (False, []))

    def test_online_crossref_openalex_arxiv_bio_privacy_and_redirects(self) -> None:
        self.srv.crossref_works["10.1000/good.cr"] = {"DOI": "10.1000/good.cr", "title": ["Verified Crossref Paper"], "issued": {"date-parts": [[2021]]}, "author": [{"family": "Lin", "given": "Wei"}]}
        self.srv.crossref_works["10.1000/hijack"] = {"DOI": "10.1000/hijack", "title": ["Completely Different Biology Paper"], "issued": {"date-parts": [[2019]]}, "author": [{"family": "Brown", "given": "A"}]}
        self.srv.openalex_works["10.48550/arxiv.2301.07041"] = {"id": "https://openalex.org/W999", "title": "Pure ArXiv Paper", "publication_year": 2023, "doi": "https://doi.org/10.48550/arXiv.2301.07041", "authorships": [{"author": {"display_name": "Jane Doe"}}]}
        self.srv.openalex_searches.append({"id": "https://openalex.org/W123", "title": "OpenAlex Title Verified Paper", "publication_year": 2023, "doi": "https://doi.org/10.1000/oa.1", "authorships": [{"author": {"display_name": "Alice Chen"}}]})
        long_title = "OpenAlex Title Verified Paper " + ("X" * 260)
        secret_body, secret_bio = "CONFIDENTIAL_MANUSCRIPT_BODY_9988", "PRIVATE_IEEE_AUTHOR_BIO_RADAR_SECRET_7744"
        draft = self._write("manuscript.md", (
            f"# Body\n\n{secret_body} See arXiv:2301.07041.\n\n## References\n\n"
            "[1] Lin, W. (2021). Verified Crossref Paper. doi:10.1000/good.cr\n"
            "[2] Smith, B. (2024). Quantum Gravity Synthesis. doi:10.1000/hijack\n"
            f"[3] Chen, A. (2023). \"{long_title}\". Journal.\n"
            "[4] Ghost, Z. (2025). Nonexistent Fabricated Study. doi:10.9999/no.such\n"
            "[5] (2020).\n\n"
            f"Alice Smith is a senior professor at Secret University. Her work covers {secret_bio}.\n"
        ))
        rep = gate.verify_manuscript(
            draft, skip_zotero=True, online=True, allow_insecure_loopback=True,
            crossref_base_url=self.srv.crossref_base, openalex_base_url=self.srv.openalex_base,
        )
        by_id = {r["ref_id"]: r for r in rep["results"]}
        self.assertEqual(by_id["[1]"]["status"], gate.VERIFIED_ONLINE)
        self.assertEqual(by_id["[2]"]["status"], gate.MISMATCH)
        self.assertEqual(by_id["[3]"]["status"], gate.VERIFIED_ONLINE)
        self.assertEqual(by_id["[4]"]["status"], gate.UNVERIFIED_OR_HALLUCINATED)
        self.assertEqual(by_id["[5]"]["status"], gate.UNVERIFIED_OFFLINE)
        self.assertIn("no_queryable_metadata", by_id["[5]"]["notes"])
        self.assertEqual(by_id["arxiv:2301.07041"]["status"], gate.VERIFIED_ONLINE)
        self.assertTrue(any("10.48550/arxiv.2301.07041" in urllib.parse.unquote(p).lower() for p in self.srv.requests))
        for req_path in self.srv.requests:
            unq = urllib.parse.unquote_plus(req_path)
            self.assertNotIn(secret_body, unq)
            self.assertNotIn(secret_bio, unq)
            if "query.bibliographic=" in req_path or "search=" in req_path:
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(req_path).query)
                self.assertLessEqual(len(qs.get("query.bibliographic", qs.get("search", [""]))[0]), 240)

        self.srv.redirect_paths.update({"/cr/works/10.1000%2Fredir", "/cr/works/10.1000/redir"})
        self.srv.oversize_paths.add("/oa/works/https://doi.org/10.1000/redir")
        st, _, err = gate._http_get_json(f"{self.srv.crossref_base}/works/10.1000/redir", timeout=5.0, allow_insecure_loopback=True)
        self.assertEqual(st, 302); self.assertIn("redirect_rejected", err or "")
        _, _, err2 = gate._http_get_json(f"{self.srv.openalex_base}/works/https://doi.org/10.1000/redir", timeout=5.0, allow_insecure_loopback=True)
        self.assertEqual(err2, "response_too_large")

    def test_https_proxy_redaction_and_loopback_security(self) -> None:
        _, _, err_http = gate._http_get_json(f"{self.srv.crossref_base}/works/10.1/a", timeout=2.0, allow_insecure_loopback=False)
        self.assertIn("rejected", err_http or "")
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://user:pass@127.0.0.1:8080"}):
            _, _, err_proxy = gate._http_get_json("https://api.crossref.org/works/10.1000/a", timeout=2.0)
            self.assertIn("rejected", err_proxy or "")
            self.assertNotIn("pass", err_proxy or "")

    def test_cli_zero_cits_overwrite_oserror_timeout_gbk_and_isolated_no_pycache(self) -> None:
        card_txt = "# Card\n- authors: \u5f20\u4e09\n- year: 2021\n- doi: 10.1000/zh.1\n"
        card = self._write("cards/zh.md", card_txt)
        manifest = self._write("cards/_manifest.json", json.dumps({"papers": [{"paper_id": "zh", "title": "\u4e2d\u6587\u6d4b\u8bd5\u8bba\u6587\u6807\u9898", "card_relpath": "zh.md"}]}))
        zot_exe = self._write("zot_stub.exe", "MZ_STUB")
        draft_txt = "## \u53c2\u8003\u6587\u732e\n\n[1] \u5f20\u4e09 (2021). \u4e2d\u6587\u6d4b\u8bd5\u8bba\u6587\u6807\u9898. doi:10.1000/zh.1\n"
        draft = self._write("zh_draft.md", draft_txt)
        empty_draft = self._write("empty.md", "# Draft\n\nJust body text without any references.\n")
        idx = self._write("idx.json", json.dumps([{"title": "\u4e2d\u6587\u6d4b\u8bd5\u8bba\u6587\u6807\u9898", "authors": "\u5f20\u4e09", "year": 2021, "doi": "10.1000/zh.1"}]))

        # Overwrite protection for draft, card, zotero-cli, UNC, timeout > 120, and unknown flag.
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(gate.main([draft, "--out", draft, "--skip-zotero"]), 2)
            self.assertEqual(gate.main([draft, "--cards-manifest", manifest, "--out", card, "--skip-zotero"]), 2)
            self.assertEqual(gate.main([draft, "--zotero-cli", zot_exe, "--out", zot_exe, "--skip-zotero"]), 2)
            self.assertEqual(gate.main([draft, "--out", r"\\server\share\out.md", "--skip-zotero"]), 2)
            self.assertEqual(gate.main([draft, "--timeout", "121", "--skip-zotero"]), 2)
            with self.assertRaises(SystemExit) as cm: gate.main([draft, "--allow-insecure-loopback"])
            self.assertEqual(cm.exception.code, 2)
        self.assertEqual(self._read(draft), draft_txt)
        self.assertEqual(self._read(card), card_txt)
        self.assertEqual(self._read(zot_exe), "MZ_STUB")

        # 0 citations must fail gate with exit 1 and warning=no_citations_found.
        out_zero = io.StringIO()
        with contextlib.redirect_stdout(out_zero):
            rc_zero = gate.main([empty_draft, "--skip-zotero", "--json"])
        self.assertEqual(rc_zero, 1)
        zjson = json.loads(out_zero.getvalue())
        self.assertFalse(zjson["ok"])
        self.assertEqual(zjson.get("warning"), "no_citations_found")

        # OSError in main() returns exit 2 with structured JSON error.
        out_err, err_buf = io.StringIO(), io.StringIO()
        with mock.patch.object(gate, "_write_markdown_report", side_effect=OSError("disk full")):
            with contextlib.redirect_stdout(out_err), contextlib.redirect_stderr(err_buf):
                rc_io = gate.main([draft, "--local-index", idx, "--skip-zotero", "--out", os.path.join(self.root, "rep.md"), "--json"])
        self.assertEqual(rc_io, 2)
        self.assertFalse(json.loads(out_err.getvalue())["ok"])
        self.assertIn("disk full", err_buf.getvalue())

        # Copy tools into isolated TemporaryDirectory to test no-'-B' pycache without touching repo __pycache__.
        iso_tools = os.path.join(self.root, "iso_tools")
        os.makedirs(iso_tools, exist_ok=True)
        for name in ("citation_gate.py", "citation_extract.py", "mineru_inputs.py", "mineru_archive.py"):
            shutil.copy2(os.path.join(TOOLS_DIR, name), os.path.join(iso_tools, name))
        iso_gate, iso_pycache = os.path.join(iso_tools, "citation_gate.py"), os.path.join(iso_tools, "__pycache__")
        env = {**os.environ, "PYTHONIOENCODING": "gbk"}
        proc_json = subprocess.run([sys.executable, "-I", iso_gate, draft, "--local-index", idx, "--skip-zotero", "--json"],
                                   capture_output=True, text=True, encoding="gbk", errors="replace", env=env, check=False)
        self.assertEqual(proc_json.returncode, 0, proc_json.stderr)
        self.assertTrue(json.loads(proc_json.stdout)["ok"])
        self.assertFalse(os.path.exists(iso_pycache))

        proc_text = subprocess.run([sys.executable, "-I", iso_gate, draft, "--skip-zotero"],
                                   capture_output=True, text=True, encoding="gbk", errors="replace", env=env, check=False)
        self.assertEqual(proc_text.returncode, 1)
        self.assertIn("UNVERIFIED_OFFLINE", proc_text.stdout)
        self.assertFalse(os.path.exists(iso_pycache))


if __name__ == "__main__":
    unittest.main()
