#!/usr/bin/env python3
"""Hardening regression tests for MinerU fixes F5/F8/F10/F11/F12/F13/F16."""

from __future__ import annotations
import contextlib, http.server, importlib.util, io, json, os, socket, ssl, subprocess, sys, tempfile, threading, unittest, zipfile
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.join(REPO_ROOT, "plugin", "tools")

def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(TOOLS_DIR, f"{name}.py"))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

archive, cloud = _load("mineru_archive"), _load("mineru_cloud")

def _make_zip(md_text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("full.md", md_text.encode("utf-8"))
    return buf.getvalue()

class _HardeningServer:
    """Configurable loopback HTTP server for F5-TOCTOU, F8, F10, F11, F12, F16 tests."""

    def __init__(self) -> None:
        self.lock, self.post_count, self.poll_count = threading.Lock(), 0, 0
        self.custom_post_resp: tuple[int, dict[str, object] | bytes] | None = None
        self.custom_file_urls: list[str] | None = None
        self.poll_fn = None
        self.zip_payloads: dict[str, bytes] = {}
        parent = self

        class _H(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or "0")).decode("utf-8"))
                with parent.lock:
                    parent.post_count += 1; bnum = parent.post_count
                    custom, custom_urls = parent.custom_post_resp, parent.custom_file_urls
                if custom is not None:
                    st, payload = custom
                else:
                    st = 200
                    urls = custom_urls or [f"http://127.0.0.1:{parent.port}/oss/{bnum}/{i}" for i in range(len(body["files"]))]
                    payload = {"code": 0, "data": {"batch_id": f"b{bnum}", "file_urls": urls}}
                raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
                self.send_response(st); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

            def do_PUT(self) -> None:
                self.rfile.read(int(self.headers.get("Content-Length") or "0"))
                self.send_response(200); self.end_headers()

            def do_GET(self) -> None:
                if self.path.startswith("/api/v4/extract-results/batch/"):
                    with parent.lock:
                        parent.poll_count += 1; idx = parent.poll_count
                    raw = json.dumps({"code": 0, "data": {"extract_result": parent.poll_fn(idx, parent)}}).encode("utf-8")
                    self.send_response(200); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
                    return
                if self.path.startswith("/zip/"):
                    data = parent.zip_payloads.get(self.path.split("?", 1)[0], _make_zip("# OK"))
                    self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
                    return
                self.send_response(404); self.end_headers()

            def log_message(self, format: str, *args) -> None: return

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def client(self, token: str) -> cloud.MinerUApiClient:
        return cloud.MinerUApiClient(token, host="127.0.0.1", port=self.port, use_https=False, allow_insecure_loopback=True)

    def close(self) -> None:
        self.srv.shutdown(); self.srv.server_close()

class _LoopbackConnectProxy:
    """Real loopback HTTP CONNECT proxy fixture verifying wire-level tunnel + TLS ClientHello."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0)); self.sock.listen(5); self.sock.settimeout(3.0)
        self.port, self.connect_lines, self.saw_tls_client_hello = self.sock.getsockname()[1], [], False
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try: cli, _ = self.sock.accept()
            except OSError: continue
            with cli:
                cli.settimeout(2.0); buf = b""
                while b"\r\n\r\n" not in buf and len(buf) < 4096:
                    if not (chunk := cli.recv(1024)): break
                    buf += chunk
                if buf:
                    self.connect_lines.append(buf.split(b"\r\n", 1)[0].decode("ascii", errors="replace"))
                    cli.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    try:
                        tls_hdr = cli.recv(5)
                        if len(tls_hdr) >= 2 and tls_hdr[0] == 0x16 and tls_hdr[1] == 0x03:
                            self.saw_tls_client_hello = True
                    except OSError: pass

    def close(self) -> None:
        self._stop.set(); self.sock.close(); self.thread.join(timeout=2.0)

class TestMineruHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root, self.token, self.srv = self.tmp.name, "tok_" + "hardening_999", _HardeningServer()

    def tearDown(self) -> None:
        self.srv.close(); self.tmp.cleanup()

    def _make_pdf(self, rel: str, content: bytes = b"%PDF-1.4\n%%EOF\n") -> str:
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh: fh.write(content)
        return p

    def test_f8_sanitized_code_and_detached_secret_scrubbing(self) -> None:
        raw_msg = ("err Signature=sig_secret_1 sig=sig_2 token=tok_val x-oss-security-token=sts_val "
                   "OSSAccessKeyId=ak_id security-token=sec_tok access_key_id=ak2 Expires=1999999")
        for bad_code in ("Signature=leaked_code_secret", True, False):
            self.srv.custom_post_resp = (500, {"code": bad_code, "msg": raw_msg})
            with self.assertRaises(cloud.MinerUError) as ctx:
                self.srv.client(self.token).create_batch([{"name": "a.pdf", "data_id": "d0", "is_ocr": False}], "vlm")
            msg = ctx.exception.message
            self.assertIn("code=n/a", msg)
            for secret in ("leaked_code_secret", "sig_secret_1", "sig_2", "tok_val", "sts_val", "ak_id", "sec_tok", "ak2", "1999999"):
                self.assertNotIn(secret, msg)

    def test_f5_toctou_ownership_during_poll_preserves_user_file(self) -> None:
        pdf, out = self._make_pdf("t/doc.pdf"), os.path.join(self.root, "out_toctou")
        self.srv.poll_fn = lambda idx, s: [{"data_id": "d0000_doc", "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/v1"}]
        r1 = cloud.run_pipeline(pdf, out, token=self.token, api_client=self.srv.client(self.token), allow_insecure_loopback=True)
        self.assertEqual(r1[0]["status"], "done")

        note_path = os.path.join(out, "doc", "notes.md")
        def poll_with_toctou(idx: int, s: _HardeningServer):
            with open(note_path, "w", encoding="utf-8") as fh: fh.write("added mid-flight")
            return [{"data_id": "d0000_doc", "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/v2"}]

        self.srv.poll_fn = poll_with_toctou
        r2 = cloud.run_pipeline(pdf, out, token=self.token, force=True, api_client=self.srv.client(self.token), allow_insecure_loopback=True)
        self.assertEqual(r2[0]["error_code"], "OUTPUT_OWNERSHIP_FAILED")
        self.assertTrue(os.path.isfile(note_path))

    def test_f10_per_item_isolation_on_bad_urls_and_local_oserror(self) -> None:
        in_dir, out = os.path.join(self.root, "iso"), os.path.join(self.root, "out_iso")
        self._make_pdf("iso/a.pdf"); self._make_pdf("iso/b.pdf")
        self.srv.custom_file_urls = ["http://127.0.0.1:notaport/oss/0", f"http://127.0.0.1:{self.srv.port}/oss/1"]
        self.srv.poll_fn = lambda idx, s: [{"data_id": "d0001_b", "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/b"}]
        res = cloud.run_pipeline(in_dir, out, token=self.token, api_client=self.srv.client(self.token), allow_insecure_loopback=True)
        by_stem = {r["stem"]: r for r in res}
        self.assertEqual(by_stem["a"]["error_code"], "UPLOAD_FAILED")
        self.assertEqual(by_stem["b"]["status"], "done")

        out2 = os.path.join(self.root, "out_iso2")
        self.srv.custom_file_urls = None
        self.srv.poll_fn = lambda idx, s: [
            {"data_id": "d0000_a", "state": "done", "full_zip_url": "http://127.0.0.1:badport/zip/a"},
            {"data_id": "d0001_b", "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/b"},
        ]
        res2 = cloud.run_pipeline(in_dir, out2, token=self.token, api_client=self.srv.client(self.token), allow_insecure_loopback=True)
        by_stem2 = {r["stem"]: r for r in res2}
        self.assertEqual(by_stem2["a"]["error_code"], "ZIP_REDIRECT_REJECTED")
        self.assertEqual(by_stem2["b"]["status"], "done")

        # Simulated local OSError during publish for item a must not abort item b
        out3 = os.path.join(self.root, "out_iso3")
        real_dl_pub = archive.download_and_publish
        def fail_a_oserror(zip_url, out_root, stem, *a, **kw):
            if stem == "a": raise OSError("disk full")
            return real_dl_pub(zip_url, out_root, stem, *a, **kw)
        self.srv.poll_fn = lambda idx, s: [
            {"data_id": "d0000_a", "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/a"},
            {"data_id": "d0001_b", "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/b"},
        ]
        with mock.patch.object(archive, "download_and_publish", side_effect=fail_a_oserror):
            res3 = cloud.run_pipeline(in_dir, out3, token=self.token, api_client=self.srv.client(self.token), allow_insecure_loopback=True)
        by_stem3 = {r["stem"]: r for r in res3}
        self.assertEqual(by_stem3["a"]["error_code"], "OUTPUT_PUBLISH_FAILED")
        self.assertEqual(by_stem3["b"]["status"], "done")

    def test_f11_finite_args_and_socket_timeout_capping(self) -> None:
        pdf, out = self._make_pdf("f11/a.pdf"), os.path.join(self.root, "out_f11")
        for bad_to, bad_pi in ((float("nan"), 1.0), (float("inf"), 1.0), (1.0, float("nan")), (1.0, float("inf"))):
            with self.assertRaises(cloud.MinerUError) as ctx:
                cloud.run_pipeline(pdf, out, token=self.token, timeout=bad_to, poll_interval=bad_pi)
            self.assertEqual(ctx.exception.error_code, "INVALID_ARG")
        for cli_flag in (["--timeout", "nan"], ["--timeout", "inf"], ["--poll-interval", "nan"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as se:
                cloud.main([pdf, "-o", out, *cli_flag])
            self.assertEqual(se.exception.code, 2)

        seen_timeouts: list[float] = []
        real_open = archive.open_http_connection
        def spy_open(scheme, host, port, *, timeout, allow_insecure_loopback=False):
            seen_timeouts.append(timeout)
            return real_open(scheme, host, port, timeout=timeout, allow_insecure_loopback=allow_insecure_loopback)

        self.srv.poll_fn = lambda idx, s: []
        client = self.srv.client(self.token)
        with mock.patch.object(archive, "open_http_connection", side_effect=spy_open):
            for rem, expected in ((100.0, 30.0), (2.5, 2.5), (0.1, 0.5)):
                with mock.patch.object(cloud.time, "monotonic", return_value=10.0):
                    client.get_batch_results("b1", deadline=10.0 + rem)
                self.assertAlmostEqual(seen_timeouts[-1], expected)
            before_polls = self.srv.poll_count
            with mock.patch.object(cloud.time, "monotonic", return_value=20.0):
                with self.assertRaises(cloud.MinerUError) as ctx_exp:
                    client.get_batch_results("b1", deadline=15.0)
            self.assertEqual(ctx_exp.exception.error_code, "POLL_TIMEOUT")
            self.assertEqual(self.srv.poll_count, before_polls)

    def test_f12_duplicate_poll_row_prefers_valid_done(self) -> None:
        pdf, out = self._make_pdf("f12/doc.pdf"), os.path.join(self.root, "out_f12")
        self.srv.poll_fn = lambda idx, s: [
            {"data_id": "d0000_doc", "state": "done", "full_zip_url": ""},
            {"data_id": "d0000_doc", "state": "failed", "err_msg": "stale"},
            {"data_id": "d0000_doc", "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/good"},
        ]
        res = cloud.run_pipeline(pdf, out, token=self.token, api_client=self.srv.client(self.token), allow_insecure_loopback=True)
        self.assertEqual(res[0]["status"], "done")

    def test_f13_connect_proxy_and_rejected_proxy_configs(self) -> None:
        proxy = _LoopbackConnectProxy()
        try:
            with mock.patch.dict(os.environ, {"HTTPS_PROXY": f"http://127.0.0.1:{proxy.port}"}, clear=False):
                conn = archive.open_http_connection("https", "mineru.test", 443, timeout=3.0)
                try:
                    with self.assertRaises((ssl.SSLError, OSError)): conn.connect()
                finally: conn.close()
            self.assertEqual(proxy.connect_lines, ["CONNECT mineru.test:443 HTTP/1.1"])
            self.assertTrue(proxy.saw_tls_client_hello)
        finally:
            proxy.close()

        bad_proxies = [
            "https://127.0.0.1:8443", "http://alice:pw999@127.0.0.1:8080", "http://alice@127.0.0.1:8080",
            "socks5://127.0.0.1:1080", "127.0.0.1:8080", "http://127.0.0.1:99999", "http://127.0.0.1:8080/p",
        ]
        for bad in bad_proxies:
            with mock.patch.dict(os.environ, {"HTTPS_PROXY": bad}, clear=False):
                with self.assertRaises(archive.ArchiveError) as ctx:
                    archive.open_http_connection("https", "mineru.test", 443, timeout=2.0)
                self.assertEqual(ctx.exception.error_code, "PROXY_UNSUPPORTED")
                self.assertEqual(ctx.exception.message, "Unsupported proxy configuration")
                for leak in ("alice", "pw999", "8443", "socks5", "127.0.0.1"):
                    self.assertNotIn(leak, ctx.exception.message)
                with self.assertRaises(cloud.MinerUError) as ctx_api:
                    cloud.MinerUApiClient(self.token, host="mineru.test", port=443, use_https=True).create_batch([], "vlm")
                self.assertEqual(ctx_api.exception.error_code, "PROXY_UNSUPPORTED")

    def test_f16_gbk_subprocess_json_text_and_stderr_with_emoji(self) -> None:
        stem = "paper_\U0001f680_\u2211"
        pdf = self._make_pdf(f"f16/{stem}.pdf")
        out_json, out_txt = os.path.join(self.root, "out_f16_json"), os.path.join(self.root, "out_f16_txt")
        self.srv.poll_fn = lambda idx, s: [{"data_id": "d0000_paper", "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/ok"}]
        runner = (
            "import importlib.util, sys; "
            f"spec = importlib.util.spec_from_file_location('mineru_cloud', {os.path.join(TOOLS_DIR, 'mineru_cloud.py')!r}); "
            "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); orig = m.run_pipeline; "
            f"m.run_pipeline = lambda ip, od, **kw: orig(ip, od, api_client=m.MinerUApiClient(kw['token'], host='127.0.0.1', port={self.srv.port}, use_https=False, allow_insecure_loopback=True), allow_insecure_loopback=True, **kw); "
            "raise SystemExit(m.main(sys.argv[1:]))"
        )
        env = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHONUTF8", "PYTHONIOENCODING")}
        env["PYTHONIOENCODING"], env["MINERU_API_TOKEN"] = "gbk", self.token

        p_json = subprocess.run([sys.executable, "-I", "-B", "-c", runner, pdf, "-o", out_json, "--json"], env=env, capture_output=True, check=False)
        self.assertEqual(p_json.returncode, 0, p_json.stderr.decode("gbk", errors="replace"))
        parsed = json.loads(p_json.stdout.decode("ascii"))
        self.assertTrue(parsed["ok"] and parsed["results"][0]["stem"] == stem)

        p_txt = subprocess.run([sys.executable, "-I", "-B", "-c", runner, pdf, "-o", out_txt], env=env, capture_output=True, check=False)
        self.assertEqual(p_txt.returncode, 0, p_txt.stderr.decode("gbk", errors="replace"))
        txt_out = p_txt.stdout.decode("gbk", errors="strict")
        self.assertIn("DONE:", txt_out)
        self.assertIn("\\U0001f680", txt_out)

        p_err = subprocess.run([sys.executable, "-I", "-B", os.path.join(TOOLS_DIR, "mineru_cloud.py"),
                                os.path.join(self.root, f"missing_{stem}.pdf"), "-o", out_txt], env=env, capture_output=True, check=False)
        self.assertEqual(p_err.returncode, 2)
        self.assertIn("INPUT_NOT_FOUND", p_err.stderr.decode("gbk", errors="strict"))

    def test_v031_api_auth_error_jwt_guidance_and_scrubbing(self) -> None:
        cases: list[tuple[str, tuple[int, dict[str, object] | bytes]]] = [
            ("json_401", (401, {"code": 401, "msg": f"bad token {self.token}"})),
            ("html_401", (401, b"<html>Unauthorized</html>")),
            ("empty_403", (403, b"")),
        ]
        for label, resp in cases:
            pdf = self._make_pdf(f"auth_{label}/doc.pdf")
            out = os.path.join(self.root, f"out_auth_{label}")
            self.srv.custom_post_resp = resp
            res = cloud.run_pipeline(
                pdf, out, token=self.token, api_client=self.srv.client(self.token), allow_insecure_loopback=True
            )
            self.assertEqual(res[0]["error_code"], "API_AUTH_ERROR")
            self.assertIn("JWT", str(res[0]["message"]))
            self.assertNotIn(self.token, str(res[0]["message"]))

if __name__ == "__main__":
    unittest.main()
