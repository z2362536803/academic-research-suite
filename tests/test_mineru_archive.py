#!/usr/bin/env python3
"""Offline unit tests for plugin/tools/mineru_archive.py."""

from __future__ import annotations

import http.server
import importlib.util
import io
import json
import os
import struct
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVE_PATH = os.path.join(REPO_ROOT, "plugin", "tools", "mineru_archive.py")


def _load_archive():
    spec = importlib.util.spec_from_file_location("mineru_archive", ARCHIVE_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


archive = _load_archive()


def _make_zip_bytes(entries: list[tuple[str, bytes, int]], compress: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=compress) as zf:
        for name, data, ext_attr in entries:
            zi = zipfile.ZipInfo(name)
            zi.compress_type = compress
            zi.external_attr = ext_attr
            zf.writestr(zi, data)
    return buf.getvalue()


def _forge_header_uncompressed_size(zip_bytes: bytes, fake_size: int = 4) -> bytes:
    """Patch uncompressed size fields in LFH and CDH to simulate a forged zip bomb header."""
    raw = bytearray(zip_bytes)
    lfh = raw.find(b"PK\x03\x04")
    cdh = raw.find(b"PK\x01\x02")
    assert lfh != -1 and cdh != -1
    struct.pack_into("<I", raw, lfh + 22, fake_size)
    struct.pack_into("<I", raw, cdh + 24, fake_size)
    return bytes(raw)


def _corrupt_crc(zip_bytes: bytes) -> bytes:
    raw = bytearray(zip_bytes)
    lfh = raw.find(b"PK\x03\x04")
    cdh = raw.find(b"PK\x01\x02")
    raw[lfh + 14] ^= 0xFF
    raw[cdh + 16] ^= 0xFF
    return bytes(raw)


class _ZipHandler(http.server.BaseHTTPRequestHandler):
    routes: dict[str, tuple[int, dict[str, str], bytes]] = {}
    redirect_body_reads: list[bool] = []

    def do_GET(self) -> None:
        item = self.routes.get(self.path)
        if not item:
            self.send_response(404)
            self.end_headers()
            return
        status, hdrs, body = item
        self.send_response(status)
        for k, v in hdrs.items():
            self.send_header(k, v)
        self.end_headers()
        if body:
            try:
                self.wfile.write(body)
            except OSError:
                pass

    def log_message(self, format: str, *args) -> None:
        return


class TestMineruArchive(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write_zip(self, data: bytes, name: str = "test.zip") -> str:
        p = os.path.join(self.root, name)
        with open(p, "wb") as fh:
            fh.write(data)
        return p

    def test_is_safe_windows_segment_and_unsafe_zip_paths(self) -> None:
        for bad_seg in ("", ".", "..", "a.", "a ", "a\x07b", "a<b", "a:b", "a/b", "a\\b",
                        "CON", "con .txt", "PRN", "AUX", "NUL.md", "CONIN$", "conout$.txt",
                        "COM1", "com9.pdf", "LPT1", "COM\u00b9", "com\u00b2.md", "LPT\u00b3.txt"):
            self.assertFalse(archive.is_safe_windows_segment(bad_seg), bad_seg)
        for good_seg in ("paper", "paper_v1.2", "CON1", "NUL_doc", "论文_2025"):
            self.assertTrue(archive.is_safe_windows_segment(good_seg), good_seg)

        bad_cases = [
            ("../evil.txt", b"x", 0), ("a/../../evil.txt", b"x", 0), ("a\\..\\evil.txt", b"x", 0),
            ("/abs/full.md", b"# x", 0), ("\\winabs\\full.md", b"# x", 0), ("C:full.md", b"# x", 0),
            ("full.md:Zone.Identifier", b"ads", 0), ("CON", b"x", 0), ("sub/NUL.md", b"x", 0),
            ("sub/CONIN$.txt", b"x", 0), ("sub/COM\u00b9.txt", b"x", 0), ("sub/LPT\u00b2.txt", b"x", 0),
            ("bad./full.md", b"x", 0), ("bad /full.md", b"x", 0), ("sub/CON .md", b"x", 0),
            ("link.md", b"target", 0o120777 << 16), ("reparse.md", b"x", 0x0400),
        ]
        stage = os.path.join(self.root, "stage_unsafe")
        os.makedirs(stage, exist_ok=True)
        for fname, data, attr in bad_cases:
            with self.subTest(fname=fname, attr=hex(attr)):
                zp = self._write_zip(_make_zip_bytes([(fname, data, attr)]), "bad.zip")
                with self.assertRaises(archive.ArchiveError) as ctx:
                    archive.inspect_and_extract_zip(zp, stage)
                self.assertEqual(ctx.exception.error_code, "ZIP_UNSAFE_PATH")

    def test_rejects_case_duplicate_dir_alias_and_prefix_conflict(self) -> None:
        stage = os.path.join(self.root, "stage_dup")
        os.makedirs(stage, exist_ok=True)
        for label, entries in [
            ("file_ci_dup", [("Images/a.png", b"1", 0), ("images/a.png", b"2", 0)]),
            ("dir_case_alias", [("Images/a.png", b"1", 0), ("images/b.png", b"2", 0)]),
            ("explicit_dir_alias", [("Images/", b"", 0), ("images/b.png", b"2", 0)]),
            ("prefix_conflict", [("a/b", b"1", 0), ("a/b/c.txt", b"2", 0)]),
        ]:
            with self.subTest(label=label):
                zp = self._write_zip(_make_zip_bytes(entries), f"{label}.zip")
                with self.assertRaises(archive.ArchiveError) as ctx:
                    archive.inspect_and_extract_zip(zp, stage)
                self.assertEqual(ctx.exception.error_code, "ZIP_UNSAFE_PATH")

    def test_eocd_precheck_deflate_bomb_bzip2_and_crc(self) -> None:
        stage = os.path.join(self.root, "stage_cap")
        os.makedirs(stage, exist_ok=True)

        # EOCD pre-check rejects entry cap BEFORE zipfile.ZipFile is called
        zp_many = self._write_zip(_make_zip_bytes([(f"f{i}.txt", b"x", 0) for i in range(4)]), "many.zip")
        with mock.patch.object(archive.zipfile, "ZipFile", side_effect=AssertionError("ZipFile must not open")):
            with self.assertRaises(archive.ArchiveError) as ctx:
                archive.inspect_and_extract_zip(zp_many, stage, max_entries=3)
            self.assertEqual(ctx.exception.error_code, "ZIP_TOO_LARGE")

            # ZIP64 EOCD locator PK\x06\x07 and 0xFFFF sentinel rejected before ZipFile
            zip64_loc = b"PK\x06\x07" + b"\x00" * 16 + b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, 1, 1, 0, 0, 0)
            zp_z64 = self._write_zip(zip64_loc, "z64.zip")
            with self.assertRaises(archive.ArchiveError) as ctx_z64:
                archive.inspect_and_extract_zip(zp_z64, stage)
            self.assertEqual(ctx_z64.exception.error_code, "ZIP_TOO_LARGE")

            sentinel = b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, 0xFFFF, 0xFFFF, 0, 0, 0)
            zp_sent = self._write_zip(sentinel, "sent.zip")
            with self.assertRaises(archive.ArchiveError) as ctx_sent:
                archive.inspect_and_extract_zip(zp_sent, stage)
            self.assertEqual(ctx_sent.exception.error_code, "ZIP_TOO_LARGE")

        # Real ZIP_DEFLATED bomb: compressed size << 512, uncompressed 8192, forged header size = 4
        bomb = _make_zip_bytes([("full.md", b"A" * 8192, 0)], compress=zipfile.ZIP_DEFLATED)
        self.assertLess(len(bomb), 512)
        zp_bomb = self._write_zip(bomb, "bomb.zip")
        with self.assertRaises(archive.ArchiveError) as ctx_bomb:
            archive.inspect_and_extract_zip(zp_bomb, stage, max_extract_bytes=512)
        self.assertEqual(ctx_bomb.exception.error_code, "ZIP_TOO_LARGE")

        forged_bomb = _forge_header_uncompressed_size(bomb, fake_size=4)
        zp_forged = self._write_zip(forged_bomb, "forged.zip")
        with self.assertRaises(archive.ArchiveError) as ctx_forged:
            archive.inspect_and_extract_zip(zp_forged, stage, max_extract_bytes=512)
        self.assertIn(ctx_forged.exception.error_code, ("ZIP_BAD_ARCHIVE", "ZIP_TOO_LARGE"))

        # Forged header claiming larger size (200) than actual 100-byte DEFLATE stream (valid CRC!) -> caught by entry_bytes != info.file_size
        small_deflate = _make_zip_bytes([("full.md", b"B" * 100, 0)], compress=zipfile.ZIP_DEFLATED)
        zp_mismatch = self._write_zip(_forge_header_uncompressed_size(small_deflate, fake_size=200), "mismatch.zip")
        with self.assertRaises(archive.ArchiveError) as ctx_mm:
            archive.inspect_and_extract_zip(zp_mismatch, stage, max_extract_bytes=512)
        self.assertEqual(ctx_mm.exception.error_code, "ZIP_BAD_ARCHIVE")
        self.assertIn("size mismatch", ctx_mm.exception.message.lower())

        # ZIP_BZIP2 rejected
        zp_bz2 = self._write_zip(_make_zip_bytes([("full.md", b"# bzip2", 0)], compress=zipfile.ZIP_BZIP2), "bz2.zip")
        with self.assertRaises(archive.ArchiveError) as ctx_bz2:
            archive.inspect_and_extract_zip(zp_bz2, stage)
        self.assertEqual(ctx_bz2.exception.error_code, "ZIP_BAD_ARCHIVE")

        # CRC32 corruption on real DEFLATE
        bad_crc = _corrupt_crc(_make_zip_bytes([("full.md", b"# hello world" * 10, 0)], compress=zipfile.ZIP_DEFLATED))
        zp_crc = self._write_zip(bad_crc, "crc.zip")
        with self.assertRaises(archive.ArchiveError) as ctx_crc:
            archive.inspect_and_extract_zip(zp_crc, stage)
        self.assertEqual(ctx_crc.exception.error_code, "ZIP_BAD_ARCHIVE")

    def test_download_redirect_no_body_drain_and_v2_manifest(self) -> None:
        payload = _make_zip_bytes([("wrap/full.md", b"# Title\nbody", 0), ("wrap/images/a.png", b"PNG", 0)])
        _ZipHandler.routes = {
            "/ok.zip": (200, {"Content-Length": str(len(payload))}, payload),
            "/big.zip": (200, {}, b"Z" * 1024),
            "/to_http": (302, {"Location": "http://example.com/evil.zip"}, b""),
            "/to_ok": (302, {"Location": "/ok.zip", "Content-Length": "999999999"}, b""),
        }
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ZipHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        port = srv.server_address[1]
        try:
            with self.assertRaises(archive.ArchiveError) as ctx_no_loop:
                archive.download_zip(f"http://127.0.0.1:{port}/ok.zip", os.path.join(self.root, "a.zip"))
            self.assertEqual(ctx_no_loop.exception.error_code, "ZIP_REDIRECT_REJECTED")

            with self.assertRaises(archive.ArchiveError) as ctx_redir:
                archive.download_zip(f"http://127.0.0.1:{port}/to_http", os.path.join(self.root, "b.zip"), allow_insecure_loopback=True)
            self.assertEqual(ctx_redir.exception.error_code, "ZIP_REDIRECT_REJECTED")

            with self.assertRaises(archive.ArchiveError) as ctx_lim:
                archive.download_zip(f"http://127.0.0.1:{port}/big.zip", os.path.join(self.root, "c.zip"),
                                     max_zip_bytes=256, allow_insecure_loopback=True)
            self.assertEqual(ctx_lim.exception.error_code, "ZIP_TOO_LARGE")

            # /to_ok advertises Content-Length: 999999999 with 0 body bytes; succeeds ONLY if 3xx does NOT read body
            out_root = os.path.join(self.root, "out")
            pub = archive.download_and_publish(
                f"http://127.0.0.1:{port}/to_ok", out_root, "paper1", "sha_abc", "vlm", False,
                timeout=3.0, allow_insecure_loopback=True,
            )
            self.assertTrue(os.path.isfile(os.path.join(pub, "full.md")))
            self.assertTrue(os.path.isfile(os.path.join(pub, "images", "a.png")))
            with open(os.path.join(pub, "mineru_manifest.json"), "r", encoding="utf-8") as mf:
                manifest = json.load(mf)
            self.assertEqual(manifest["tool"], "mineru_cloud")
            self.assertEqual(manifest["schema_version"], 2)
            self.assertEqual(manifest["source_sha256"], "sha_abc")
            self.assertEqual(manifest["files"], ["full.md", "images/a.png"])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_atomic_publish_ownership_inventory_stem_and_rollback(self) -> None:
        out_root = os.path.join(self.root, "out")
        os.makedirs(out_root, exist_ok=True)
        zp1 = self._write_zip(_make_zip_bytes([("full.md", b"# V1", 0)]), "v1.zip")
        zp2 = self._write_zip(_make_zip_bytes([("full.md", b"# V2", 0)]), "v2.zip")

        for bad_stem in ("paper.", "paper ", "CON", "COM\u00b9"):
            with self.assertRaises(archive.ArchiveError) as ctx_stem:
                archive.extract_and_publish_zip(zp1, out_root, bad_stem, "sha1", "vlm", False)
            self.assertEqual(ctx_stem.exception.error_code, "STEM_INVALID")

        foreign = os.path.join(out_root, "foreign")
        os.makedirs(foreign)
        with open(os.path.join(foreign, "notes.txt"), "w", encoding="utf-8") as fh:
            fh.write("keep me")
        with self.assertRaises(archive.ArchiveError) as ctx_own:
            archive.extract_and_publish_zip(zp1, out_root, "foreign", "sha1", "vlm", False, force=True)
        self.assertEqual(ctx_own.exception.error_code, "OUTPUT_OWNERSHIP_FAILED")
        self.assertTrue(os.path.isfile(os.path.join(foreign, "notes.txt")))

        pub = archive.extract_and_publish_zip(zp1, out_root, "doc", "sha1", "vlm", False)
        archive.check_replaceable_output(pub)
        with self.assertRaises(archive.ArchiveError) as ctx_exists:
            archive.extract_and_publish_zip(zp2, out_root, "doc", "sha2", "vlm", False, force=False)
        self.assertEqual(ctx_exists.exception.error_code, "TARGET_EXISTS")

        # User adds extra file, empty dir, >10 extras, or v1 manifest -> ownership check rejects
        extra_note = os.path.join(pub, "notes.md")
        with open(extra_note, "w", encoding="utf-8") as fh:
            fh.write("user notes")
        with self.assertRaises(archive.ArchiveError) as ctx_note:
            archive.extract_and_publish_zip(zp2, out_root, "doc", "sha2", "vlm", False, force=True)
        self.assertEqual(ctx_note.exception.error_code, "OUTPUT_OWNERSHIP_FAILED")
        self.assertIn("notes.md", ctx_note.exception.message)
        os.remove(extra_note)

        extra_dir = os.path.join(pub, "user_dir")
        os.makedirs(extra_dir)
        with self.assertRaises(archive.ArchiveError) as ctx_dir:
            archive.check_replaceable_output(pub)
        self.assertEqual(ctx_dir.exception.error_code, "OUTPUT_OWNERSHIP_FAILED")
        self.assertIn("user_dir/", ctx_dir.exception.message)
        os.rmdir(extra_dir)

        for i in range(12):
            with open(os.path.join(pub, f"u{i:02d}.txt"), "w", encoding="utf-8") as fh:
                fh.write("x")
        with self.assertRaises(archive.ArchiveError) as ctx_12:
            archive.check_replaceable_output(pub)
        self.assertIn("+2 more", ctx_12.exception.message)
        for i in range(12):
            os.remove(os.path.join(pub, f"u{i:02d}.txt"))

        v1_dir = os.path.join(out_root, "legacy_v1")
        os.makedirs(v1_dir)
        with open(os.path.join(v1_dir, "full.md"), "w", encoding="utf-8") as fh:
            fh.write("# legacy")
        with open(os.path.join(v1_dir, "mineru_manifest.json"), "w", encoding="utf-8") as fh:
            json.dump({"tool": "mineru_cloud", "schema_version": 1, "source_sha256": "s", "model_version": "vlm", "is_ocr": False, "markdown_file": "full.md"}, fh)
        with self.assertRaises(archive.ArchiveError) as ctx_v1:
            archive.check_replaceable_output(v1_dir)
        self.assertEqual(ctx_v1.exception.error_code, "OUTPUT_OWNERSHIP_FAILED")

        # Rollback on second rename failure
        real_rename = os.rename
        calls = 0

        def fail_second_rename(src: str, dst: str) -> None:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated rename failure")
            real_rename(src, dst)

        with mock.patch.object(archive.os, "rename", side_effect=fail_second_rename):
            with self.assertRaises(archive.ArchiveError) as ctx_rb:
                archive.extract_and_publish_zip(zp2, out_root, "doc", "sha2", "vlm", False, force=True)
            self.assertEqual(ctx_rb.exception.error_code, "OUTPUT_PUBLISH_FAILED")
        with open(os.path.join(pub, "full.md"), "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "# V1")

        archive.extract_and_publish_zip(zp2, out_root, "doc", "sha2", "vlm", False, force=True)
        with open(os.path.join(pub, "full.md"), "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "# V2")


if __name__ == "__main__":
    unittest.main()
