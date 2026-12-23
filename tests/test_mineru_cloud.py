#!/usr/bin/env python3
"""Offline unit tests for plugin/tools/mineru_cloud.py using a real loopback HTTP server."""

from __future__ import annotations

import contextlib
import http.server
import importlib.util
import io
import json
import os
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLOUD_PATH = os.path.join(REPO_ROOT, "plugin", "tools", "mineru_cloud.py")


def _load_cloud():
    spec = importlib.util.spec_from_file_location("mineru_cloud", CLOUD_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cloud = _load_cloud()


def _make_zip_bytes(md_text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("full.md", md_text.encode("utf-8"))
    return buf.getvalue()


class _MockMinerUServer:
    """Thread-safe configurable loopback HTTP server simulating MinerU v4 + OSS."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.post_calls: list[dict[str, object]] = []
        self.put_calls: list[dict[str, object]] = []
        self.get_paths: list[str] = []
        self.zip_gets: dict[str, int] = {}
        self.redirect_post = False
        self.drop_post_conn = False
        self.poll_plan: list[callable] = []
        self.poll_idx = 0
        self.zip_payloads: dict[str, bytes] = {}
        self.fail_put_paths: set[str] = set()

        parent = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(length) if length else b""
                if parent.redirect_post:
                    self.send_response(302)
                    self.send_header("Location", "/evil_redirect")
                    self.end_headers()
                    return
                if parent.drop_post_conn:
                    with parent.lock:
                        parent.post_calls.append({"path": self.path, "body": raw})
                    self.connection.close()
                    return
                body = json.loads(raw.decode("utf-8"))
                with parent.lock:
                    b_idx = len(parent.post_calls) + 1
                    parent.post_calls.append({"path": self.path, "body": body, "auth": self.headers.get("Authorization")})
                files = body["files"]
                urls = [f"http://127.0.0.1:{parent.port}/oss/{b_idx}/{i}?Signature=signed_secret_xyz&Expires=999"
                        for i in range(len(files))]
                resp = json.dumps({"code": 0, "data": {"batch_id": f"batch_{b_idx}", "file_urls": urls}}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

            def do_PUT(self) -> None:
                length = int(self.headers.get("Content-Length") or "0")
                data = self.rfile.read(length)
                hdrs = {k.lower(): v for k, v in self.headers.items()}
                with parent.lock:
                    parent.put_calls.append({"path": self.path, "headers": hdrs, "body": data})
                base_path = self.path.split("?", 1)[0]
                if base_path in parent.fail_put_paths:
                    self.send_response(403)
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()

            def do_GET(self) -> None:
                with parent.lock:
                    parent.get_paths.append(self.path)
                if self.path.startswith("/api/v4/extract-results/batch/"):
                    batch_id = self.path.rsplit("/", 1)[-1]
                    with parent.lock:
                        idx = parent.poll_idx
                        parent.poll_idx += 1
                    fn = parent.poll_plan[min(idx, len(parent.poll_plan) - 1)]
                    items = fn(batch_id, idx, parent)
                    resp = json.dumps({"code": 0, "data": {"extract_result": items}}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(resp)))
                    self.end_headers()
                    self.wfile.write(resp)
                    return
                if self.path.startswith("/zip/"):
                    base = self.path.split("?", 1)[0]
                    with parent.lock:
                        parent.zip_gets[base] = parent.zip_gets.get(base, 0) + 1
                    payload = parent.zip_payloads.get(base, _make_zip_bytes("# OK"))
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                self.send_response(404)
                self.end_headers()

            def log_message(self, format: str, *args) -> None:
                return

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def client(self, token: str) -> cloud.MinerUApiClient:
        return cloud.MinerUApiClient(token, host="127.0.0.1", port=self.port, use_https=False, allow_insecure_loopback=True)

    def close(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()


class TestMineruCloud(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.token = "tok_" + "demo_secret_98765"
        self.srv = _MockMinerUServer()

    def tearDown(self) -> None:
        self.srv.close()
        self.tmp.cleanup()

    def _make_pdf(self, rel: str, content: bytes = b"%PDF-1.4\n1 0 obj\n%%EOF\n") -> str:
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            fh.write(content)
        return p

    def test_put_headers_query_ocr_and_skip_fingerprint(self) -> None:
        pdf = self._make_pdf("in/paper_a.pdf")
        out = os.path.join(self.root, "out")
        self.srv.zip_payloads["/zip/a"] = _make_zip_bytes("# Paper A")

        def poll_done(batch_id: str, idx: int, s: _MockMinerUServer):
            dids = [f["data_id"] for f in s.post_calls[-1]["body"]["files"]]
            return [{"data_id": dids[0], "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/a?Signature=signed_secret_xyz"}]

        self.srv.poll_plan = [poll_done]
        res1 = cloud.run_pipeline(pdf, out, token=self.token, is_ocr=True, api_client=self.srv.client(self.token),
                                  allow_insecure_loopback=True, sleep_fn=lambda _: None)
        self.assertEqual(res1[0]["status"], "done")
        put = self.srv.put_calls[0]
        self.assertNotIn("content-type", put["headers"])
        self.assertNotIn("authorization", put["headers"])
        self.assertEqual(int(put["headers"]["content-length"]), os.path.getsize(pdf))
        self.assertIn("Signature=signed_secret_xyz&Expires=999", put["path"])
        self.assertTrue(self.srv.post_calls[0]["body"]["files"][0]["is_ocr"])

        post_before = len(self.srv.post_calls)
        res2 = cloud.run_pipeline(pdf, out, token=self.token, is_ocr=True, api_client=self.srv.client(self.token),
                                  allow_insecure_loopback=True, sleep_fn=lambda _: None)
        self.assertEqual(res2[0]["status"], "skipped")
        self.assertEqual(len(self.srv.post_calls), post_before)

        res3 = cloud.run_pipeline(pdf, out, token=self.token, is_ocr=False, api_client=self.srv.client(self.token),
                                  allow_insecure_loopback=True, sleep_fn=lambda _: None)
        self.assertEqual(res3[0]["status"], "done")
        res4 = cloud.run_pipeline(pdf, out, token=self.token, model_version="pipeline", is_ocr=False,
                                  api_client=self.srv.client(self.token), allow_insecure_loopback=True, sleep_fn=lambda _: None)
        self.assertEqual(res4[0]["status"], "done")
        self._make_pdf("in/paper_a.pdf", b"%PDF-1.7\nchanged\n%%EOF\n")
        res5 = cloud.run_pipeline(pdf, out, token=self.token, model_version="pipeline", is_ocr=False,
                                  api_client=self.srv.client(self.token), allow_insecure_loopback=True, sleep_fn=lambda _: None)
        self.assertEqual(res5[0]["status"], "done")

    def test_batching_50_and_cli_batch_size_51_rejected(self) -> None:
        in_dir = os.path.join(self.root, "pdfs55")
        out = os.path.join(self.root, "pdfs55", "out_inside")
        for i in range(55):
            self._make_pdf(f"pdfs55/doc_{i:02d}.pdf")
        self._make_pdf("pdfs55/out_inside/already_ignored.pdf")

        def poll_all(batch_id: str, idx: int, s: _MockMinerUServer):
            bnum = int(batch_id.split("_")[1]) - 1
            return [{"data_id": f["data_id"], "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/ok"}
                    for f in s.post_calls[bnum]["body"]["files"]]

        self.srv.poll_plan = [poll_all]
        res = cloud.run_pipeline(in_dir, out, token=self.token, batch_size=50, api_client=self.srv.client(self.token),
                                 allow_insecure_loopback=True, sleep_fn=lambda _: None)
        self.assertEqual(len(res), 55)
        self.assertTrue(all(r["status"] == "done" for r in res))
        self.assertEqual([len(c["body"]["files"]) for c in self.srv.post_calls], [50, 5])

        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as se:
            cloud.main([in_dir, "-o", out, "--batch-size", "51"])
        self.assertEqual(se.exception.code, 2)

    def test_poll_out_of_order_duplicate_immediate_download_and_timeout(self) -> None:
        in_dir = os.path.join(self.root, "batch3")
        out = os.path.join(self.root, "out3")
        for n in ("p1.pdf", "p2.pdf", "p3.pdf"):
            self._make_pdf(f"batch3/{n}")
        self.srv.zip_payloads["/zip/p2"] = _make_zip_bytes("# P2 Early")
        p2_present_on_poll2 = []

        def poll1(batch_id: str, idx: int, s: _MockMinerUServer):
            dids = [f["data_id"] for f in s.post_calls[0]["body"]["files"]]
            return [
                {"data_id": dids[1], "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/p2?sig=signed_secret_xyz"},
                {"data_id": dids[0], "state": "running"},
            ]

        def poll2(batch_id: str, idx: int, s: _MockMinerUServer):
            p2_present_on_poll2.append(os.path.isfile(os.path.join(out, "p2", "full.md")))
            dids = [f["data_id"] for f in s.post_calls[0]["body"]["files"]]
            return [
                {"data_id": dids[1], "state": "done", "full_zip_url": f"http://127.0.0.1:{s.port}/zip/p2?sig=signed_secret_xyz"},
                {"data_id": dids[0], "state": "failed", "err_msg": f"bad {self.token}"},
                {"data_id": dids[2], "state": "running"},
            ]

        self.srv.poll_plan = [poll1, poll2, poll2]
        ticks = iter([0.0, 0.1, 0.2, 0.3, 0.4, 2.0])
        with mock.patch.object(cloud.time, "monotonic", side_effect=lambda: next(ticks, 5.0)):
            res = cloud.run_pipeline(in_dir, out, token=self.token, poll_interval=0.1, timeout=1.0,
                                     api_client=self.srv.client(self.token), allow_insecure_loopback=True, sleep_fn=lambda _: None)
        self.assertTrue(len(p2_present_on_poll2) >= 1 and all(p2_present_on_poll2))
        self.assertEqual(self.srv.zip_gets.get("/zip/p2"), 1)
        by_stem = {r["stem"]: r for r in res}
        self.assertEqual(by_stem["p2"]["status"], "done")
        self.assertEqual(by_stem["p1"]["error_code"], "EXTRACT_FAILED")
        self.assertNotIn(self.token, by_stem["p1"]["message"])
        self.assertEqual(by_stem["p3"]["error_code"], "POLL_TIMEOUT")

    def test_api_3xx_rejected_and_unknown_post_not_retried(self) -> None:
        pdf = self._make_pdf("x.pdf")
        out = os.path.join(self.root, "out_err")
        self.srv.redirect_post = True
        res1 = cloud.run_pipeline(pdf, out, token=self.token, api_client=self.srv.client(self.token), allow_insecure_loopback=True)
        self.assertEqual(res1[0]["error_code"], "API_REDIRECT_REJECTED")
        self.assertNotIn("/evil_redirect", self.srv.get_paths)

        self.srv.redirect_post = False
        self.srv.drop_post_conn = True
        res2 = cloud.run_pipeline(pdf, out, token=self.token, api_client=self.srv.client(self.token), allow_insecure_loopback=True)
        self.assertEqual(res2[0]["error_code"], "API_NETWORK_ERROR")
        self.assertEqual(len(self.srv.post_calls), 1)

        self.srv.drop_post_conn = False
        self.srv.fail_put_paths.add("/oss/2/0")
        res3 = cloud.run_pipeline(pdf, out, token=self.token, api_client=self.srv.client(self.token), allow_insecure_loopback=True)
        self.assertEqual(res3[0]["error_code"], "UPLOAD_FAILED")
        self.assertNotIn("signed_secret_xyz", res3[0]["message"])
        self.assertNotIn(self.token, res3[0]["message"])

    def test_token_exit2_stem_invalid_conflict_and_prepost_ownership(self) -> None:
        pdf = self._make_pdf("sub/Paper.pdf")
        out = os.path.join(self.root, "out_tok")
        env_file = os.path.join(self.root, "custom.env")
        with open(env_file, "w", encoding="utf-8") as fh:
            fh.write('export MINERU_API_' + 'TOKEN="' + self.token + '" # inline comment\n')
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(cloud.resolve_token(env_file), self.token)
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf), mock.patch.object(os, "getcwd", return_value=self.root):
                self.assertEqual(cloud.main([pdf, "-o", out]), 2)
            self.assertIn("MINERU_API_TOKEN", err_buf.getvalue())
            self.assertIn("SetEnvironmentVariable", err_buf.getvalue())
            self.assertIn("Get-Clipboard", err_buf.getvalue())
            self.assertIn("JWT", err_buf.getvalue())

            with open(env_file, "w", encoding="utf-8") as fh:
                fh.write("MINERU_API_" + "TOKEN=your_mineru_api_token_here\n")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cloud.main([pdf, "-o", out, "--env-file", env_file]), 2)

        # F4/F14: invalid stems rejected before POST (exit 2)
        for bad_name in ("paper..pdf", "paper .pdf"):
            bad_pdf = self._make_pdf(f"badstem/{bad_name}")
            with mock.patch.dict(os.environ, {"MINERU_API_TOKEN": self.token}), contextlib.redirect_stderr(io.StringIO()) as eb:
                self.assertEqual(cloud.main([bad_pdf, "-o", out]), 2)
                self.assertIn("STEM_INVALID", eb.getvalue())

        # F5: pre-POST ownership rejection (zero POST!) & TOCTOU rejection during poll
        pdf_own = self._make_pdf("own/doc.pdf")
        out_own = os.path.join(self.root, "out_own")
        os.makedirs(os.path.join(out_own, "doc"))
        with open(os.path.join(out_own, "doc", "notes.md"), "w", encoding="utf-8") as fh:
            fh.write("user note")
        for force_flag in (False, True):
            r = cloud.run_pipeline(pdf_own, out_own, token=self.token, force=force_flag,
                                   api_client=self.srv.client(self.token), allow_insecure_loopback=True)
            self.assertEqual(r[0]["error_code"], "OUTPUT_OWNERSHIP_FAILED")
        self.assertEqual(len(self.srv.post_calls), 0)

        # F4/F14: stem conflict in clean directory tree
        conflict_root = os.path.join(self.root, "conflict_case")
        self._make_pdf("conflict_case/sub1/Paper.pdf")
        self._make_pdf("conflict_case/sub2/paper.PDF")
        with self.assertRaises(cloud.MinerUError) as ctx_stem:
            cloud.discover_pdfs(conflict_root, out, recursive=True)
        self.assertEqual(ctx_stem.exception.error_code, "STEM_CONFLICT")


if __name__ == "__main__":
    unittest.main()
