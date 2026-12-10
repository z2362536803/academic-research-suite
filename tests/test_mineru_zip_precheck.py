#!/usr/bin/env python3
"""Unit tests for R2-F7 ZIP EOCD and central-directory precheck hardening."""

from __future__ import annotations

import importlib.util
import io
import os
import struct
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.join(REPO_ROOT, "plugin", "tools")


def _load_tool(name: str):
    path = os.path.join(TOOLS_DIR, f"{name}.py")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


inputs = _load_tool("mineru_inputs")
archive = _load_tool("mineru_archive")


def _build_zip(entries: list[tuple[str, bytes]], comment: bytes = b"") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            zf.writestr(name, data)
        if comment:
            zf.comment = comment
    return buf.getvalue()


def _patch_eocd_counts(raw_zip: bytes, disk_entries: int, total_entries: int) -> bytes:
    raw = bytearray(raw_zip)
    eocd = raw.rfind(b"PK\x05\x06")
    assert eocd != -1 and len(raw) - eocd == 22
    struct.pack_into("<HH", raw, eocd + 8, disk_entries, total_entries)
    return bytes(raw)


class TestMineruZipPrecheck(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write(self, name: str, data: bytes) -> str:
        path = os.path.join(self.root, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def test_forged_low_entry_count_rejected_before_zipfile(self) -> None:
        raw = _build_zip([("full.md", b"# ok\n"), ("a.txt", b"1"), ("b.txt", b"2")])
        forged = _patch_eocd_counts(raw, disk_entries=1, total_entries=1)
        zp = self._write("forged_count.zip", forged)
        out_dir = os.path.join(self.root, "out_forged")

        with mock.patch.object(archive.zipfile, "ZipFile", side_effect=AssertionError("ZipFile must not open")):
            err = inputs.precheck_zip_eocd(zp, max_entries=2)
            self.assertIsNotNone(err)
            assert err is not None
            self.assertEqual(err[0], "ZIP_TOO_LARGE")

            with self.assertRaises(archive.ArchiveError) as ctx:
                archive.extract_and_publish_zip(
                    zp, out_dir, "doc", "0" * 64, "vlm", False, max_entries=2
                )
            self.assertEqual(ctx.exception.error_code, "ZIP_TOO_LARGE")

    def test_fake_eocd_in_comment_rejected_before_zipfile(self) -> None:
        fake_bad_len = b"note " + b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, 1, 1, 0, 0, 99) + b"tail"
        fake_zero_clen = b"note " + b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, 1, 1, 64, 0, 0)
        out_dir = os.path.join(self.root, "out_comment")

        for idx, comment in enumerate((fake_bad_len, fake_zero_clen)):
            with self.subTest(case=idx):
                zp = self._write(f"fake_comment_{idx}.zip", _build_zip([("full.md", b"# ok\n")], comment=comment))
                with mock.patch.object(archive.zipfile, "ZipFile", side_effect=AssertionError("ZipFile must not open")):
                    err = inputs.precheck_zip_eocd(zp, max_entries=10)
                    self.assertIsNotNone(err)
                    assert err is not None
                    self.assertEqual(err[0], "ZIP_BAD_ARCHIVE")

                    with self.assertRaises(archive.ArchiveError) as ctx:
                        archive.extract_and_publish_zip(
                            zp, out_dir, f"doc_{idx}", "0" * 64, "vlm", False, max_entries=10
                        )
                    self.assertEqual(ctx.exception.error_code, "ZIP_BAD_ARCHIVE")

    def test_eocd_cd_count_mismatch_rejected_before_zipfile(self) -> None:
        raw = _build_zip([("full.md", b"# ok\n"), ("a.txt", b"1"), ("b.txt", b"2")])
        out_dir = os.path.join(self.root, "out_mismatch")

        for claimed in (2, 5):
            with self.subTest(claimed=claimed):
                zp = self._write(f"mismatch_{claimed}.zip", _patch_eocd_counts(raw, claimed, claimed))
                with mock.patch.object(archive.zipfile, "ZipFile", side_effect=AssertionError("ZipFile must not open")):
                    err = inputs.precheck_zip_eocd(zp, max_entries=10)
                    self.assertIsNotNone(err)
                    assert err is not None
                    self.assertEqual(err[0], "ZIP_BAD_ARCHIVE")

                    with self.assertRaises(archive.ArchiveError) as ctx:
                        archive.extract_and_publish_zip(
                            zp, out_dir, f"doc_{claimed}", "0" * 64, "vlm", False, max_entries=10
                        )
                    self.assertEqual(ctx.exception.error_code, "ZIP_BAD_ARCHIVE")

    def test_valid_zips_with_and_without_comment_pass(self) -> None:
        entries = [("full.md", b"# Valid Title\n"), ("images/fig1.png", b"\x89PNG\r\n\x1a\n")]
        for label, comment in (("no_comment", b""), ("with_comment", b"mineru archive ok")):
            with self.subTest(label=label):
                zp = self._write(f"{label}.zip", _build_zip(entries, comment=comment))
                self.assertIsNone(inputs.precheck_zip_eocd(zp, max_entries=10))
                out_dir = os.path.join(self.root, f"out_{label}")
                published = archive.extract_and_publish_zip(
                    zp, out_dir, "paper", "a" * 64, "vlm", False, max_entries=10
                )
                self.assertTrue(os.path.isfile(os.path.join(published, "full.md")))

        concat_zp = self._write("concat.zip", (b"STUB" * 16) + _build_zip(entries))
        self.assertIsNone(inputs.precheck_zip_eocd(concat_zp, max_entries=10))
        empty_zp = self._write("empty.zip", _build_zip([]))
        self.assertIsNone(inputs.precheck_zip_eocd(empty_zp, max_entries=0))


if __name__ == "__main__":
    unittest.main()
