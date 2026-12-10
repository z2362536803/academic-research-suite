#!/usr/bin/env python3
"""Safe ZIP download, validation, extraction, manifest v2, and atomic publish for MinerU."""

from __future__ import annotations
import ctypes, hashlib, http.client, importlib.util, json, os, re, shutil, sys, tempfile, urllib.parse, uuid, zipfile, zlib

def _load_inputs_module():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mineru_inputs.py")
    existing = sys.modules.get("mineru_inputs")
    if existing is not None and os.path.normcase(os.path.abspath(getattr(existing, "__file__", "") or "")) == os.path.normcase(path):
        return existing
    spec = importlib.util.spec_from_file_location("mineru_inputs", path)
    if spec is None or spec.loader is None:
        raise ImportError("Cannot load sibling module mineru_inputs.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["mineru_inputs"] = mod
    spec.loader.exec_module(mod)
    return mod

_inputs = _load_inputs_module()

MANIFEST_NAME, MANIFEST_SCHEMA_VERSION = "mineru_manifest.json", 2
DEFAULT_MAX_ZIP_BYTES, DEFAULT_MAX_ENTRIES, DEFAULT_MAX_EXTRACT_BYTES = 300 * 1024 * 1024, 2000, 500 * 1024 * 1024
CHUNK_SIZE, MAX_REDIRECTS = 65536, 5
ALLOWED_COMPRESS_TYPES = _inputs.ALLOWED_COMPRESS_TYPES
RESERVED_WIN_NAMES = _inputs.RESERVED_WIN_NAMES
is_safe_windows_segment = _inputs.is_safe_windows_segment
is_loopback_host = _inputs.is_loopback_host
sanitize_url = _inputs.sanitize_url

_DIGITS_RE = re.compile(r"^[0-9]+$")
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

def _scan_dir_inventory(root_dir: str, *, exclude_root_manifest: bool = True) -> tuple[set[str], set[str]]:
    rel_files: set[str] = set()
    rel_dirs: set[str] = set()
    stack: list[tuple[str, str]] = [(os.path.abspath(root_dir), "")]
    while stack:
        cur_abs, rel_prefix = stack.pop()
        with os.scandir(cur_abs) as it:
            for entry in it:
                exists, is_rep = inspect_path(entry.path)
                if is_rep or not exists:
                    raise ArchiveError("REPARSE_REJECTED", f"Reparse point rejected in tree: {entry.path}")
                rel = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
                if entry.is_dir(follow_symlinks=False):
                    rel_dirs.add(rel); stack.append((entry.path, rel))
                elif entry.is_file(follow_symlinks=False):
                    if not (exclude_root_manifest and not rel_prefix and entry.name.lower() == MANIFEST_NAME):
                        rel_files.add(rel)
                else:
                    raise ArchiveError("OUTPUT_OWNERSHIP_FAILED", f"Unsupported filesystem entry in output: {rel}")
    return rel_files, rel_dirs

def check_tree_no_reparse(root: str) -> None:
    check_ancestors_no_reparse(root)
    _scan_dir_inventory(root, exclude_root_manifest=False)

def parse_http_url(url: str, *, error_code: str, allow_insecure_loopback: bool = False) -> tuple[str, str, int | None, str]:
    try:
        return _inputs.parse_http_url(url, allow_insecure_loopback=allow_insecure_loopback)
    except ValueError as exc:
        raise ArchiveError(error_code, str(exc)) from None

def open_http_connection(
    scheme: str, host: str, port: int | None, *, timeout: float, allow_insecure_loopback: bool = False
) -> http.client.HTTPConnection:
    low, target_port = scheme.lower(), port or (443 if scheme.lower() == "https" else 80)
    if low == "http":
        if not (allow_insecure_loopback and is_loopback_host(host)):
            raise ArchiveError("ZIP_REDIRECT_REJECTED", "Insecure HTTP connection rejected")
        return http.client.HTTPConnection(host, target_port, timeout=timeout)
    if low != "https":
        raise ArchiveError("ZIP_REDIRECT_REJECTED", f"Unsupported URL scheme: {low}")
    proxy = (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "").strip()
    if proxy and not is_loopback_host(host):
        try:
            proxy_host, proxy_port = _inputs.parse_https_proxy(proxy)
        except ValueError:
            raise ArchiveError("PROXY_UNSUPPORTED", "Unsupported proxy configuration") from None
        conn = http.client.HTTPSConnection(proxy_host, proxy_port, timeout=timeout)
        conn.set_tunnel(host, target_port)
        return conn
    return http.client.HTTPSConnection(host, target_port, timeout=timeout)

def download_zip(
    url: str, dest_path: str, *, max_zip_bytes: int = DEFAULT_MAX_ZIP_BYTES,
    timeout: float = 120.0, allow_insecure_loopback: bool = False,
) -> int:
    current_url = url
    for hop in range(MAX_REDIRECTS + 1):
        scheme, host, port, target = parse_http_url(current_url, error_code="ZIP_REDIRECT_REJECTED", allow_insecure_loopback=allow_insecure_loopback)
        conn: http.client.HTTPConnection | None = None
        resp: http.client.HTTPResponse | None = None
        try:
            conn = open_http_connection(scheme, host, port, timeout=timeout, allow_insecure_loopback=allow_insecure_loopback)
            conn.request("GET", target, headers={"Accept-Encoding": "identity"})
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308):
                loc = (resp.getheader("Location") or "").strip()
                if not loc or any(ord(c) < 32 for c in loc) or hop >= MAX_REDIRECTS:
                    raise ArchiveError("ZIP_REDIRECT_REJECTED", "Too many or invalid redirects", resp.status)
                next_url = urllib.parse.urljoin(current_url, loc)
                parse_http_url(next_url, error_code="ZIP_REDIRECT_REJECTED", allow_insecure_loopback=allow_insecure_loopback)
                current_url = next_url; continue
            if resp.status != 200:
                raise ArchiveError("ZIP_DOWNLOAD_FAILED", f"ZIP download failed (HTTP {resp.status})", resp.status)
            if (cl := resp.getheader("Content-Length")) is not None:
                cl_s = cl.strip()
                if not _DIGITS_RE.fullmatch(cl_s) or int(cl_s) > max_zip_bytes:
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
        except ArchiveError:
            raise
        except (OSError, http.client.HTTPException, TimeoutError) as exc:
            raise ArchiveError("ZIP_DOWNLOAD_FAILED", f"ZIP download network error ({type(exc).__name__})") from None
        finally:
            if resp is not None: resp.close()
            if conn is not None: conn.close()
    raise ArchiveError("ZIP_REDIRECT_REJECTED", "Exceeded maximum redirects")

def _validate_zip_entry_parts(info: zipfile.ZipInfo) -> tuple[str, bool]:
    try:
        return _inputs.validate_zip_entry_parts(info.filename, info.external_attr)
    except ValueError as exc:
        raise ArchiveError("ZIP_UNSAFE_PATH", str(exc)) from None

def inspect_and_extract_zip(
    zip_path: str, stage_dir: str, *, max_entries: int = DEFAULT_MAX_ENTRIES, max_extract_bytes: int = DEFAULT_MAX_EXTRACT_BYTES,
) -> None:
    try:
        if (pre_err := _inputs.precheck_zip_eocd(zip_path, max_entries)) is not None:
            raise ArchiveError(pre_err[0], pre_err[1])
        with zipfile.ZipFile(zip_path, "r") as zf:
            plan, plan_err = _inputs.plan_zip_entries(zf.infolist(), max_entries, max_extract_bytes)
            if plan_err is not None or plan is None:
                raise ArchiveError(plan_err[0], plan_err[1])
            actual_bytes = 0
            for info, rel, is_dir in plan:
                dst = os.path.join(stage_dir, *rel.split("/"))
                os.makedirs(dst if is_dir else os.path.dirname(dst), exist_ok=True)
                if is_dir:
                    continue
                entry_bytes = 0
                with zf.open(info, "r") as src, open(dst, "wb") as out_fh:
                    while chunk := src.read(min(CHUNK_SIZE, max_extract_bytes - actual_bytes + 1)):
                        entry_bytes += len(chunk)
                        if (actual_bytes := actual_bytes + len(chunk)) > max_extract_bytes:
                            raise ArchiveError("ZIP_TOO_LARGE", "Actual extracted bytes exceed limit")
                        out_fh.write(chunk)
                if entry_bytes != info.file_size:
                    raise ArchiveError("ZIP_BAD_ARCHIVE", f"Extracted size mismatch for {rel}")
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
    for cur, _dirs, _files in os.walk(stage_dir, topdown=False):
        if cur != stage_dir and not os.listdir(cur):
            os.rmdir(cur)
    if any(entry.lower() == MANIFEST_NAME for entry in os.listdir(stage_dir)):
        raise ArchiveError("ZIP_INVALID_OUTPUT", f"Archive must not contain {MANIFEST_NAME}")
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
    ok = (
        isinstance(d, dict) and d.get("tool") == "mineru_cloud"
        and type(d.get("schema_version")) is int and d.get("schema_version") == MANIFEST_SCHEMA_VERSION
        and d.get("markdown_file") == "full.md"
        and isinstance(d.get("source_sha256"), str) and bool(d["source_sha256"])
        and isinstance(d.get("model_version"), str) and bool(d["model_version"])
        and isinstance(d.get("is_ocr"), bool)
        and _inputs.validate_manifest_files(d.get("files"), MANIFEST_NAME) is not None
    )
    return d if ok else None

def check_replaceable_output(target_dir: str) -> None:
    abs_target = os.path.abspath(target_dir)
    if not check_ancestors_no_reparse(abs_target) or not os.path.isdir(abs_target):
        raise ArchiveError("OUTPUT_OWNERSHIP_FAILED", f"Refusing overwrite on non-MinerU target: {abs_target}")
    manifest = is_valid_manifest(os.path.join(abs_target, MANIFEST_NAME))
    if manifest is None or (expected := _inputs.validate_manifest_files(manifest.get("files"), MANIFEST_NAME)) is None:
        raise ArchiveError("OUTPUT_OWNERSHIP_FAILED", f"Missing or invalid v2 MinerU manifest: {abs_target}")
    exp_files, exp_dirs = expected
    act_files, act_dirs = _scan_dir_inventory(abs_target, exclude_root_manifest=True)
    unexpected = sorted((act_files - exp_files) | {f"{d}/" for d in (act_dirs - exp_dirs)})
    missing = sorted((exp_files - act_files) | {f"{d}/" for d in (exp_dirs - act_dirs)})
    if unexpected or missing:
        diffs = [f"+{p}" for p in unexpected] + [f"-{p}" for p in missing]
        extra = f" (+{len(diffs) - 10} more)" if len(diffs) > 10 else ""
        raise ArchiveError("OUTPUT_OWNERSHIP_FAILED", f"Output inventory mismatch in {abs_target}: {', '.join(diffs[:10])}{extra}")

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
    if not is_safe_windows_segment(stem):
        raise ArchiveError("STEM_INVALID", f"Invalid or unsafe output stem: {stem}")
    check_ancestors_no_reparse(out_abs := os.path.abspath(output_root))
    os.makedirs(out_abs, exist_ok=True)
    check_ancestors_no_reparse(out_abs)
    target_dir, stage_dir = os.path.join(out_abs, stem), tempfile.mkdtemp(prefix=".mineru_stage_", dir=out_abs)
    try:
        inspect_and_extract_zip(zip_path, stage_dir, max_entries=max_entries, max_extract_bytes=max_extract_bytes)
        _flatten_and_validate_markdown(stage_dir)
        stage_files, _ = _scan_dir_inventory(stage_dir, exclude_root_manifest=True)
        with open(os.path.join(stage_dir, MANIFEST_NAME), "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"tool": "mineru_cloud", "schema_version": MANIFEST_SCHEMA_VERSION, "source_sha256": source_sha256,
                       "model_version": model_version, "is_ocr": bool(is_ocr), "markdown_file": "full.md", "files": sorted(stage_files)},
                      fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        if not check_ancestors_no_reparse(target_dir):
            os.rename(stage_dir, target_dir); return target_dir
        if not force:
            raise ArchiveError("TARGET_EXISTS", f"Output target already exists without --force: {target_dir}")
        check_replaceable_output(target_dir)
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
    if not is_safe_windows_segment(stem):
        raise ArchiveError("STEM_INVALID", f"Invalid or unsafe output stem: {stem}")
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
