#!/usr/bin/env python3
"""Safe ZIP download, validation, extraction, manifest, and atomic publish for MinerU."""

from __future__ import annotations
import ctypes, hashlib, http.client, json, os, re, shutil, tempfile, urllib.parse, uuid, zipfile, zlib

MANIFEST_NAME = "mineru_manifest.json"
DEFAULT_MAX_ZIP_BYTES, DEFAULT_MAX_ENTRIES, DEFAULT_MAX_EXTRACT_BYTES = 300 * 1024 * 1024, 2000, 500 * 1024 * 1024
CHUNK_SIZE, MAX_REDIRECTS = 65536, 5
RESERVED_WIN_NAMES = frozenset({"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)})
_DRIVE_RE, _BAD_WIN_CHARS_RE = re.compile(r"^[A-Za-z]:"), re.compile(r'[<>:"|?*\x00-\x1f]')
_GET_ATTRS = ctypes.WinDLL("kernel32", use_last_error=True).GetFileAttributesW if os.name == "nt" else None
if _GET_ATTRS is not None:
    _GET_ATTRS.argtypes, _GET_ATTRS.restype = [ctypes.c_wchar_p], ctypes.c_uint32

class ArchiveError(Exception):
    def __init__(self, error_code: str, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.error_code, self.message, self.status = error_code, message, status

def inspect_path(path: str) -> tuple[bool, bool]:
    if path.startswith(("\\\\", "//")):
        raise ArchiveError("REPARSE_REJECTED", f"UNC or device path rejected: {path}")
    if os.name == "nt" and _GET_ATTRS is not None:
        if (attrs := _GET_ATTRS(path)) == 0xFFFFFFFF:
            if (err := ctypes.get_last_error()) in (2, 3):
                return False, bool(os.path.islink(path))
            raise ArchiveError("PATH_ERROR", f"GetFileAttributesW failed (winerr={err})")
        return True, bool(attrs & 0x0400) or os.path.islink(path)
    return (True, True) if os.path.islink(path) else (os.path.lexists(path), False)

def check_ancestors_no_reparse(path: str) -> bool:
    if path.startswith(("\\\\", "//")) or (abs_p := os.path.abspath(path)).startswith(("\\\\", "//")):
        raise ArchiveError("REPARSE_REJECTED", "UNC or device path rejected")
    cur, chain, exists_leaf = abs_p, [], False
    while cur:
        chain.append(cur)
        cur = "" if (parent := os.path.dirname(cur)) == cur else parent
    for item in reversed(chain):
        exists, is_rep = inspect_path(item)
        if is_rep:
            raise ArchiveError("REPARSE_REJECTED", f"Reparse point or symlink rejected: {item}")
        exists_leaf = exists if item == abs_p else exists_leaf
    return exists_leaf

def check_tree_no_reparse(root: str) -> None:
    check_ancestors_no_reparse(root)
    stack = [os.path.abspath(root)]
    while stack:
        with os.scandir(stack.pop()) as it:
            for entry in it:
                exists, is_rep = inspect_path(entry.path)
                if is_rep or not exists:
                    raise ArchiveError("REPARSE_REJECTED", f"Reparse point rejected in tree: {entry.path}")
                if entry.is_dir(follow_symlinks=False):
                    stack.append(entry.path)

def is_loopback_host(host: str | None) -> bool:
    return (host or "").strip("[]").lower() in ("127.0.0.1", "localhost", "::1")

def sanitize_url(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    return f"{p.scheme}://{p.netloc}{p.path or '/'}"

def open_http_connection(scheme: str, host: str, port: int | None, *, timeout: float, allow_insecure_loopback: bool = False) -> http.client.HTTPConnection:
    low, target_port = scheme.lower(), port or (443 if scheme.lower() == "https" else 80)
    if low == "http":
        if not (allow_insecure_loopback and is_loopback_host(host)):
            raise ArchiveError("ZIP_REDIRECT_REJECTED", "Insecure HTTP connection rejected")
        return http.client.HTTPConnection(host, target_port, timeout=timeout)
    if low != "https":
        raise ArchiveError("ZIP_REDIRECT_REJECTED", f"Unsupported URL scheme: {low}")
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if proxy and not is_loopback_host(host):
        p = urllib.parse.urlsplit(proxy if "://" in proxy else f"http://{proxy}")
        if p.hostname:
            conn = http.client.HTTPSConnection(p.hostname, p.port or 8080, timeout=timeout)
            conn.set_tunnel(host, target_port)
            return conn
    return http.client.HTTPSConnection(host, target_port, timeout=timeout)

def download_zip(url: str, dest_path: str, *, max_zip_bytes: int = DEFAULT_MAX_ZIP_BYTES,
                 timeout: float = 120.0, allow_insecure_loopback: bool = False) -> int:
    current_url = url
    for hop in range(MAX_REDIRECTS + 1):
        p = urllib.parse.urlsplit(current_url)
        scheme, host = p.scheme.lower(), p.hostname
        if not host or not (scheme == "https" or (scheme == "http" and allow_insecure_loopback and is_loopback_host(host))):
            raise ArchiveError("ZIP_REDIRECT_REJECTED", f"Unsafe or non-HTTPS URL rejected ({scheme or 'none'})")
        conn: http.client.HTTPConnection | None = None
        try:
            conn = open_http_connection(scheme, host, p.port, timeout=timeout, allow_insecure_loopback=allow_insecure_loopback)
            conn.request("GET", (p.path or "/") + (f"?{p.query}" if p.query else ""), headers={"Accept-Encoding": "identity"})
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308):
                loc = resp.getheader("Location"); resp.read()
                if not loc or hop >= MAX_REDIRECTS:
                    raise ArchiveError("ZIP_REDIRECT_REJECTED", "Too many or invalid redirects", resp.status)
                current_url = urllib.parse.urljoin(current_url, loc); continue
            if resp.status != 200:
                resp.read(4096)
                raise ArchiveError("ZIP_DOWNLOAD_FAILED", f"ZIP download failed (HTTP {resp.status})", resp.status)
            if (cl := resp.getheader("Content-Length")) is not None and (not cl.strip().lstrip("+-").isdigit() or not (0 <= int(cl.strip()) <= max_zip_bytes)):
                raise ArchiveError("ZIP_TOO_LARGE", "ZIP Content-Length invalid or exceeds cap")
            total = 0
            with open(dest_path, "wb") as out_fh:
                while chunk := resp.read(CHUNK_SIZE):
                    if (total := total + len(chunk)) > max_zip_bytes:
                        raise ArchiveError("ZIP_TOO_LARGE", f"ZIP stream exceeds cap ({max_zip_bytes} bytes)")
                    out_fh.write(chunk)
            if total == 0:
                raise ArchiveError("ZIP_BAD_ARCHIVE", "Downloaded ZIP is empty")
            return total
        except (OSError, http.client.HTTPException, TimeoutError) as exc:
            raise ArchiveError("ZIP_DOWNLOAD_FAILED", f"ZIP download network error ({type(exc).__name__})") from None
        finally:
            if conn is not None: conn.close()
    raise ArchiveError("ZIP_REDIRECT_REJECTED", "Exceeded maximum redirects")

def _validate_zip_entry_parts(info: zipfile.ZipInfo) -> tuple[str, bool]:
    raw = info.filename
    if not raw or "\x00" in raw or raw.startswith(("/", "\\")) or _DRIVE_RE.match(raw) or ":" in raw:
        raise ArchiveError("ZIP_UNSAFE_PATH", f"Unsafe ZIP entry path: {raw}")
    unix_mode = (info.external_attr >> 16) & 0o170000
    if unix_mode not in (0, 0o100000, 0o040000) or (info.external_attr & 0x0400) != 0:
        raise ArchiveError("ZIP_UNSAFE_PATH", f"Unsupported ZIP entry mode/reparse: {raw}")
    ends_slash = raw.endswith(("/", "\\"))
    is_dir = ends_slash or unix_mode == 0o040000
    if ends_slash and unix_mode == 0o100000:
        raise ArchiveError("ZIP_UNSAFE_PATH", f"File mode with trailing slash rejected: {raw}")
    parts = re.split(r"[/\\]", raw[:-1] if ends_slash else raw)
    if not parts or any(not s or s in (".", "..") for s in parts):
        raise ArchiveError("ZIP_UNSAFE_PATH", f"Unsafe path traversal or empty segment: {raw}")
    for s in parts:
        if s.endswith((".", " ")) or _BAD_WIN_CHARS_RE.search(s) or s.split(".", 1)[0].upper() in RESERVED_WIN_NAMES:
            raise ArchiveError("ZIP_UNSAFE_PATH", f"Invalid or reserved Windows segment in ZIP: {raw}")
    return "/".join(parts), is_dir

def inspect_and_extract_zip(zip_path: str, stage_dir: str, *, max_entries: int = DEFAULT_MAX_ENTRIES,
                            max_extract_bytes: int = DEFAULT_MAX_EXTRACT_BYTES) -> None:
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            if len(infos := zf.infolist()) > max_entries:
                raise ArchiveError("ZIP_TOO_LARGE", f"ZIP entry count exceeds limit ({len(infos)} > {max_entries})")
            seen_ci, file_paths, dir_paths, implicit_dirs, declared_bytes, plan = set(), set(), set(), set(), 0, []
            for info in infos:
                rel, is_dir = _validate_zip_entry_parts(info)
                if (low := rel.lower()) in seen_ci:
                    raise ArchiveError("ZIP_UNSAFE_PATH", f"Duplicate or case-conflicting ZIP entry: {rel}")
                seen_ci.add(low)
                if info.file_size < 0 or (declared_bytes := declared_bytes + info.file_size) > max_extract_bytes:
                    raise ArchiveError("ZIP_TOO_LARGE" if info.file_size >= 0 else "ZIP_BAD_ARCHIVE", f"Invalid size: {rel}")
                segs = rel.split("/")
                implicit_dirs.update("/".join(segs[:i]).lower() for i in range(1, len(segs)))
                (dir_paths if is_dir else file_paths).add(low)
                plan.append((info, rel, is_dir))
            if file_paths & (dir_paths | implicit_dirs):
                raise ArchiveError("ZIP_UNSAFE_PATH", "File/directory prefix conflict inside ZIP")
            actual_bytes = 0
            for info, rel, is_dir in plan:
                dst = os.path.join(stage_dir, *rel.split("/"))
                os.makedirs(dst if is_dir else os.path.dirname(dst), exist_ok=True)
                if not is_dir:
                    with zf.open(info, "r") as src, open(dst, "wb") as out_fh:
                        while chunk := src.read(CHUNK_SIZE):
                            if (actual_bytes := actual_bytes + len(chunk)) > max_extract_bytes:
                                raise ArchiveError("ZIP_TOO_LARGE", "Actual extracted bytes exceed limit")
                            out_fh.write(chunk)
    except ArchiveError:
        raise
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, OSError) as exc:
        raise ArchiveError("ZIP_BAD_ARCHIVE", f"Invalid or corrupted ZIP archive: {exc}") from exc

def _flatten_and_validate_markdown(stage_dir: str) -> None:
    top = os.listdir(stage_dir)
    if len(top) == 1 and os.path.isdir(only := os.path.join(stage_dir, top[0])) and os.path.isfile(os.path.join(only, "full.md")):
        tmp_wrap = os.path.join(stage_dir, f".wrap_{uuid.uuid4().hex[:8]}")
        os.rename(only, tmp_wrap)
        for child in os.listdir(tmp_wrap):
            os.rename(os.path.join(tmp_wrap, child), os.path.join(stage_dir, child))
        os.rmdir(tmp_wrap)
    md_paths = [os.path.relpath(os.path.join(r, f), stage_dir) for r, _, fs in os.walk(stage_dir) for f in fs if f.lower() == "full.md"]
    if len(md_paths) != 1 or md_paths[0].lower() != "full.md":
        raise ArchiveError("ZIP_INVALID_OUTPUT", "Archive must contain a unique full.md at output root")
    try:
        with open(os.path.join(stage_dir, md_paths[0]), "rb") as fh:
            if not fh.read().decode("utf-8").strip():
                raise ArchiveError("ZIP_INVALID_OUTPUT", "Extracted full.md is empty")
    except (OSError, UnicodeDecodeError) as exc:
        raise ArchiveError("ZIP_INVALID_OUTPUT", f"Unreadable full.md: {exc}") from exc

def compute_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as fh:
        while chunk := fh.read(CHUNK_SIZE):
            h.update(chunk)
    return h.hexdigest()

def is_valid_manifest(manifest_path: str) -> dict[str, object] | None:
    try:
        exists, is_rep = inspect_path(manifest_path)
        if not exists or is_rep or not os.path.isfile(manifest_path):
            return None
        with open(manifest_path, "r", encoding="utf-8") as fh:
            d = json.load(fh)
    except (ArchiveError, OSError, ValueError):
        return None
    ok = (isinstance(d, dict) and d.get("tool") == "mineru_cloud" and d.get("schema_version") == 1
          and d.get("markdown_file") == "full.md" and isinstance(d.get("source_sha256"), str) and bool(d["source_sha256"])
          and isinstance(d.get("model_version"), str) and bool(d["model_version"]) and isinstance(d.get("is_ocr"), bool))
    return d if ok else None

def should_skip(pdf_path: str, target_dir: str, model_version: str, is_ocr: bool) -> bool:
    try:
        if not check_ancestors_no_reparse(target_dir) or not os.path.isdir(target_dir):
            return False
        exists_md, rep_md = inspect_path(md_path := os.path.join(target_dir, "full.md"))
        if not exists_md or rep_md or not os.path.isfile(md_path):
            return False
        with open(md_path, "rb") as fh:
            if not fh.read().strip():
                return False
        m = is_valid_manifest(os.path.join(target_dir, MANIFEST_NAME))
        return bool(m and m["source_sha256"] == compute_sha256(pdf_path) and m["model_version"] == model_version and m["is_ocr"] is bool(is_ocr))
    except (ArchiveError, OSError):
        return False

def extract_and_publish_zip(
    zip_path: str, output_root: str, stem: str, source_sha256: str, model_version: str, is_ocr: bool,
    *, force: bool = False, max_entries: int = DEFAULT_MAX_ENTRIES, max_extract_bytes: int = DEFAULT_MAX_EXTRACT_BYTES,
) -> str:
    if not stem or stem in (".", "..") or any(c in stem for c in ("/", "\\", ":", "\x00")):
        raise ArchiveError("ZIP_UNSAFE_PATH", f"Unsafe output stem: {stem}")
    check_ancestors_no_reparse(out_abs := os.path.abspath(output_root))
    os.makedirs(out_abs, exist_ok=True)
    check_ancestors_no_reparse(out_abs)
    target_dir, stage_dir = os.path.join(out_abs, stem), tempfile.mkdtemp(prefix=".mineru_stage_", dir=out_abs)
    try:
        inspect_and_extract_zip(zip_path, stage_dir, max_entries=max_entries, max_extract_bytes=max_extract_bytes)
        _flatten_and_validate_markdown(stage_dir)
        with open(os.path.join(stage_dir, MANIFEST_NAME), "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"tool": "mineru_cloud", "schema_version": 1, "source_sha256": source_sha256,
                       "model_version": model_version, "is_ocr": bool(is_ocr), "markdown_file": "full.md"}, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        if not os.path.lexists(target_dir):
            os.rename(stage_dir, target_dir); return target_dir
        if not force:
            raise ArchiveError("TARGET_EXISTS", f"Output target already exists without --force: {target_dir}")
        check_tree_no_reparse(target_dir)
        if not os.path.isdir(target_dir) or is_valid_manifest(os.path.join(target_dir, MANIFEST_NAME)) is None:
            raise ArchiveError("OUTPUT_OWNERSHIP_FAILED", f"Refusing --force on non-MinerU directory: {target_dir}")
        backup_dir = os.path.join(out_abs, f".mineru_bak_{uuid.uuid4().hex[:10]}")
        os.rename(target_dir, backup_dir)
        try:
            os.rename(stage_dir, target_dir)
        except OSError as exc:
            try: os.rename(backup_dir, target_dir)
            except OSError as rb_exc:
                raise ArchiveError("OUTPUT_PUBLISH_FAILED", f"Publish and rollback failed; backup preserved at {backup_dir}") from rb_exc
            raise ArchiveError("OUTPUT_PUBLISH_FAILED", f"Publish failed ({exc}); previous output restored") from exc
        shutil.rmtree(backup_dir, ignore_errors=True)
        return target_dir
    finally:
        if os.path.lexists(stage_dir): shutil.rmtree(stage_dir, ignore_errors=True)

def download_and_publish(
    zip_url: str, output_root: str, stem: str, source_sha256: str, model_version: str, is_ocr: bool,
    *, force: bool = False, max_zip_bytes: int = DEFAULT_MAX_ZIP_BYTES, max_entries: int = DEFAULT_MAX_ENTRIES,
    max_extract_bytes: int = DEFAULT_MAX_EXTRACT_BYTES, timeout: float = 120.0, allow_insecure_loopback: bool = False,
) -> str:
    check_ancestors_no_reparse(out_abs := os.path.abspath(output_root))
    os.makedirs(out_abs, exist_ok=True)
    fd, tmp_zip = tempfile.mkstemp(prefix=".mineru_dl_", suffix=".zip", dir=out_abs)
    os.close(fd)
    try:
        download_zip(zip_url, tmp_zip, max_zip_bytes=max_zip_bytes, timeout=timeout, allow_insecure_loopback=allow_insecure_loopback)
        return extract_and_publish_zip(tmp_zip, out_abs, stem, source_sha256, model_version, is_ocr,
                                       force=force, max_entries=max_entries, max_extract_bytes=max_extract_bytes)
    finally:
        if os.path.lexists(tmp_zip):
            try: os.remove(tmp_zip)
            except OSError: pass
