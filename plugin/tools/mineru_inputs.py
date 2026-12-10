#!/usr/bin/env python3
"""Pure-stdlib validation, URL/proxy parsing, EOCD pre-check, and secret scrubbing for MinerU."""

from __future__ import annotations
import math, os, re, struct, urllib.parse, zipfile

ALLOWED_COMPRESS_TYPES = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
_DRIVE_RE = re.compile(r"^[A-Za-z]:")

_SUPERSCRIPTS = ("\u00b9", "\u00b2", "\u00b3")
RESERVED_WIN_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
    | {f"COM{s}" for s in _SUPERSCRIPTS} | {f"LPT{s}" for s in _SUPERSCRIPTS}
)
_BAD_WIN_SEG_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_URL_WITH_QUERY_RE = re.compile(r"https?://[^\s?#]+\?[^\s]+")
_DETACHED_SECRET_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9_-])"
    r"(signature|sig|[a-z0-9_-]*token|x-oss-[a-z0-9_-]*|ossaccesskeyid|security-token|access_key[a-z0-9_-]*|expires)"
    r"\s*=\s*[^\s&;,\"'<>)\]}]+"
)
_BEARER_SECRET_RE = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._~+/-]+=*")

def is_safe_windows_segment(name: str) -> bool:
    """Return True iff name is a safe single path segment on Windows and POSIX."""
    if not isinstance(name, str) or not name or name in (".", ".."):
        return False
    if name.endswith((".", " ")) or _BAD_WIN_SEG_RE.search(name):
        return False
    if name.split(".", 1)[0].rstrip(" ").upper() in RESERVED_WIN_NAMES:
        return False
    isreserved = getattr(os.path, "isreserved", None)
    return not (callable(isreserved) and isreserved(name))

def pdf_stem(pdf_path: str) -> str:
    """Derive output stem from a PDF file path (stripping trailing .pdf case-insensitively)."""
    base = os.path.basename(pdf_path)
    return base[:-4] if base.lower().endswith(".pdf") else os.path.splitext(base)[0]

def is_loopback_host(host: str | None) -> bool:
    return (host or "").strip("[]").lower() in ("127.0.0.1", "localhost", "::1")

def sanitize_url(url: str) -> str:
    """Strip query string, fragment, and userinfo from a URL without raising."""
    try:
        p = urllib.parse.urlsplit(url)
        if p.scheme and p.netloc and (host_part := p.hostname or ""):
            if ":" in host_part and not host_part.startswith("["):
                host_part = f"[{host_part}]"
            port_part = f":{p.port}" if p.port is not None else ""
            return f"{p.scheme}://{host_part}{port_part}{p.path or '/'}"
    except ValueError:
        pass
    return url.split("?", 1)[0].split("#", 1)[0]

def scrub_secret(text: str, token: str = "") -> str:
    """Redact URL query strings, detached auth/signature params, bearer values, and active token."""
    cleaned = _URL_WITH_QUERY_RE.sub(lambda m: sanitize_url(m.group(0)), text)
    cleaned = _DETACHED_SECRET_RE.sub(lambda m: f"{m.group(1)}=***", cleaned)
    cleaned = _BEARER_SECRET_RE.sub(lambda m: f"{m.group(1)} ***", cleaned)
    return cleaned.replace(token, "***") if token else cleaned

def parse_http_url(url: str, *, allow_insecure_loopback: bool = False) -> tuple[str, str, int | None, str]:
    """Validate an HTTP(S) URL and return (scheme, host, port, request_target) or raise ValueError."""
    if not isinstance(url, str) or not url.strip() or any(ord(c) < 32 for c in url):
        raise ValueError("Malformed URL rejected")
    p = urllib.parse.urlsplit(url.strip())
    port = p.port
    if port is not None and port <= 0:
        raise ValueError("Invalid URL port rejected")
    scheme, host = p.scheme.lower(), p.hostname
    if not host or not (scheme == "https" or (scheme == "http" and allow_insecure_loopback and is_loopback_host(host))):
        raise ValueError(f"Unsafe or non-HTTPS URL rejected ({scheme or 'none'})")
    return scheme, host, port, (p.path or "/") + (f"?{p.query}" if p.query else "")

def parse_https_proxy(raw_proxy: str) -> tuple[str, int]:
    """Allow ONLY http://host[:port] proxies without userinfo, path, query, or fragment."""
    s = raw_proxy.strip()
    if not s or any(ord(c) < 32 for c in s):
        raise ValueError("Unsupported proxy configuration")
    try:
        p = urllib.parse.urlsplit(s)
        port = p.port
    except ValueError as exc:
        raise ValueError("Unsupported proxy configuration") from exc
    if (
        p.scheme.lower() != "http" or not p.hostname or p.username is not None or p.password is not None
        or "@" in p.netloc or (port is not None and port <= 0) or p.path not in ("", "/") or p.query or p.fragment
    ):
        raise ValueError("Unsupported proxy configuration")
    return p.hostname, (port if port is not None else 8080)

def precheck_zip_eocd(zip_path: str, max_entries: int) -> tuple[str, str] | None:
    """Inspect ZIP EOCD and central directory headers before zipfile.ZipFile() allocates memory."""
    with open(zip_path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        file_size = fh.tell()
        if file_size < 22:
            return ("ZIP_BAD_ARCHIVE", "ZIP file too small for EOCD")
        tail_len = min(file_size, 65557)
        fh.seek(file_size - tail_len)
        tail = fh.read(tail_len)
        if tail[-22:-18] == b"PK\x05\x06" and struct.unpack_from("<H", tail, len(tail) - 2)[0] == 0:
            pos = len(tail) - 22
        else:
            pos = tail.rfind(b"PK\x05\x06")
            if pos == -1 or len(tail) - pos < 22:
                return ("ZIP_BAD_ARCHIVE", "Missing or invalid ZIP EOCD record")
        disk_no, cd_disk, disk_entries, total_entries, cd_size, cd_offset, comment_len = struct.unpack_from(
            "<HHHHIIH", tail, pos + 4
        )
        if pos + 22 + comment_len != len(tail):
            return ("ZIP_BAD_ARCHIVE", "Invalid ZIP EOCD comment length")
        eocd_abs = file_size - (len(tail) - pos)
        if eocd_abs >= 20:
            fh.seek(eocd_abs - 20)
            if fh.read(4) == b"PK\x06\x07":
                return ("ZIP_TOO_LARGE", "ZIP64 EOCD locator rejected")
        if 0xFFFF in (disk_no, cd_disk, disk_entries, total_entries) or 0xFFFFFFFF in (cd_size, cd_offset):
            return ("ZIP_TOO_LARGE", "ZIP64 sentinel EOCD values rejected")
        if disk_no != 0 or cd_disk != 0 or disk_entries != total_entries:
            return ("ZIP_BAD_ARCHIVE", "Multi-disk or inconsistent ZIP EOCD rejected")
        if total_entries > max_entries:
            return ("ZIP_TOO_LARGE", f"ZIP entry count exceeds limit ({total_entries} > {max_entries})")
        cd_start = eocd_abs - cd_size
        if cd_start < 0 or cd_offset > cd_start:
            return ("ZIP_BAD_ARCHIVE", "ZIP central directory bounds invalid")
        fh.seek(cd_start)
        consumed, count = 0, 0
        while consumed < cd_size:
            if cd_size - consumed < 46:
                return ("ZIP_BAD_ARCHIVE", "Truncated central directory header")
            hdr = fh.read(46)
            if len(hdr) != 46 or hdr[:4] != b"PK\x01\x02":
                return ("ZIP_BAD_ARCHIVE", "Invalid central directory header")
            fname_len, extra_len, cmt_len = struct.unpack_from("<HHH", hdr, 28)
            var_len = fname_len + extra_len + cmt_len
            consumed += 46 + var_len
            if consumed > cd_size:
                return ("ZIP_BAD_ARCHIVE", "Central directory entry exceeds directory size")
            count += 1
            if count > max_entries:
                return ("ZIP_TOO_LARGE", f"ZIP entry count exceeds limit ({max_entries})")
            if var_len:
                fh.seek(var_len, os.SEEK_CUR)
        if consumed != cd_size or count != total_entries:
            return ("ZIP_BAD_ARCHIVE", "Central directory entry count mismatch")
    return None

def validate_manifest_files(files: object, manifest_name: str) -> tuple[set[str], set[str]] | None:
    """Validate manifest['files'] safe POSIX relpaths and return (expected_files, expected_dirs)."""
    if not isinstance(files, list) or not files:
        return None
    exp_files, exp_dirs, seen_ci, dir_spelling, manifest_low = set(), set(), set(), {}, manifest_name.lower()
    for item in files:
        if not isinstance(item, str) or not item or "\\" in item or item.startswith("/") or item.endswith("/"):
            return None
        parts = item.split("/")
        if any(not is_safe_windows_segment(seg) for seg in parts):
            return None
        low = item.lower()
        if low == manifest_low or low in seen_ci:
            return None
        seen_ci.add(low)
        exp_files.add(item)
        for i in range(1, len(parts)):
            orig_d = "/".join(parts[:i])
            low_d = orig_d.lower()
            if (prev := dir_spelling.get(low_d)) is not None and prev != orig_d:
                return None
            dir_spelling[low_d] = orig_d
            exp_dirs.add(orig_d)
    if not any(f.lower() == "full.md" for f in exp_files) or ({f.lower() for f in exp_files} & {d.lower() for d in exp_dirs}):
        return None
    return exp_files, exp_dirs

def is_invalid_token(value: str) -> bool:
    s, low = value.strip(), value.strip().lower()
    return (
        not s or (s.startswith("<") and s.endswith(">") and len(s) >= 2)
        or any(w in low for w in ("placeholder", "change_me", "changeme"))
        or bool(re.search(r"your_[a-z0-9_]*_here", s, re.I))
    )

def parse_env_file_token(lines: list[str]) -> str | None:
    found: str | None = None
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        s = s[6:].lstrip() if s.startswith(("export ", "export\t")) else s
        if "=" in s and (parts := s.split("=", 1))[0].strip() == "MINERU_API_TOKEN":
            val = parts[1].strip()
            if val and val[0] in ('"', "'"):
                end = val.find(val[0], 1)
                found = "" if end == -1 or (val[end + 1 :].strip() and not val[end + 1 :].strip().startswith("#")) else val[1:end].strip()
            else:
                found = val.split("#", 1)[0].strip() if val else ""
    return found

def is_valid_run_args(batch_size: object, poll_interval: object, timeout: object, max_batch_size: int) -> bool:
    """Validate batch_size, finite positive poll_interval, and finite positive timeout."""
    return (
        isinstance(batch_size, int) and not isinstance(batch_size, bool) and 1 <= batch_size <= max_batch_size
        and isinstance(poll_interval, (int, float)) and not isinstance(poll_interval, bool) and math.isfinite(poll_interval) and poll_interval > 0
        and isinstance(timeout, (int, float)) and not isinstance(timeout, bool) and math.isfinite(timeout) and timeout > 0
    )

def poll_row_priority(entry: object) -> int:
    """Prioritize valid 'done' rows with non-empty full_zip_url ahead of malformed duplicates."""
    if not isinstance(entry, dict):
        return 3
    state, zip_url = str(entry.get("state") or "").lower(), entry.get("full_zip_url")
    if state == "done" and isinstance(zip_url, str) and zip_url.strip():
        return 0
    return 1 if state == "done" else 2 if state in ("failed", "error") else 3

def validate_zip_entry_parts(raw: str, external_attr: int) -> tuple[str, bool]:
    """Validate a ZIP entry filename and attributes; return (posix_relpath, is_dir) or raise ValueError."""
    if not raw or "\x00" in raw or raw.startswith(("/", "\\")) or _DRIVE_RE.match(raw) or ":" in raw:
        raise ValueError(f"Unsafe ZIP entry path: {raw}")
    unix_mode = (external_attr >> 16) & 0o170000
    if unix_mode not in (0, 0o100000, 0o040000) or (external_attr & 0x0400) != 0:
        raise ValueError(f"Unsupported ZIP entry mode/reparse: {raw}")
    ends_slash = raw.endswith(("/", "\\"))
    is_dir = ends_slash or unix_mode == 0o040000
    if ends_slash and unix_mode == 0o100000:
        raise ValueError(f"File mode with trailing slash rejected: {raw}")
    parts = re.split(r"[/\\]", raw[:-1] if ends_slash else raw)
    if not parts or any(not is_safe_windows_segment(seg) for seg in parts):
        raise ValueError(f"Invalid or reserved Windows segment in ZIP: {raw}")
    return "/".join(parts), is_dir

def plan_zip_entries(
    infos: list[zipfile.ZipInfo], max_entries: int, max_extract_bytes: int
) -> tuple[list[tuple[zipfile.ZipInfo, str, bool]] | None, tuple[str, str] | None]:
    """Validate all ZipInfo records (compression, paths, dir case-aliases, sizes) and build extract plan."""
    if len(infos) > max_entries:
        return None, ("ZIP_TOO_LARGE", f"ZIP entry count exceeds limit ({len(infos)} > {max_entries})")
    seen_ci, dir_spelling, file_paths, dir_paths, implicit_dirs = set(), {}, set(), set(), set()
    declared_bytes, plan = 0, []
    for info in infos:
        if info.compress_type not in ALLOWED_COMPRESS_TYPES or (info.flag_bits & 0x1):
            return None, ("ZIP_BAD_ARCHIVE", f"Unsupported ZIP compression or encryption: {info.filename}")
        try:
            rel, is_dir = validate_zip_entry_parts(info.filename, info.external_attr)
        except ValueError as exc:
            return None, ("ZIP_UNSAFE_PATH", str(exc))
        if (low := rel.lower()) in seen_ci:
            return None, ("ZIP_UNSAFE_PATH", f"Duplicate or case-conflicting ZIP entry: {rel}")
        seen_ci.add(low)
        segs = rel.split("/")
        for i in range(1, (len(segs) if is_dir else len(segs) - 1) + 1):
            orig_dir = "/".join(segs[:i])
            low_dir = orig_dir.lower()
            if (prev_dir := dir_spelling.get(low_dir)) is not None and prev_dir != orig_dir:
                return None, ("ZIP_UNSAFE_PATH", f"Directory case-alias conflict in ZIP: {prev_dir} vs {orig_dir}")
            dir_spelling[low_dir] = orig_dir
            if i < len(segs):
                implicit_dirs.add(low_dir)
        if (is_dir and info.file_size != 0) or info.file_size < 0:
            return None, ("ZIP_BAD_ARCHIVE", f"Invalid entry size: {rel}")
        if (declared_bytes := declared_bytes + info.file_size) > max_extract_bytes:
            return None, ("ZIP_TOO_LARGE", f"Declared extracted bytes exceed limit: {rel}")
        (dir_paths if is_dir else file_paths).add(low)
        plan.append((info, rel, is_dir))
    if file_paths & (dir_paths | implicit_dirs):
        return None, ("ZIP_UNSAFE_PATH", "File/directory prefix conflict inside ZIP")
    return plan, None
