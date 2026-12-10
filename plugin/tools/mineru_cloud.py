#!/usr/bin/env python3
"""MinerU v4 cloud PDF-to-Markdown CLI (pure Python 3.12 stdlib)."""

from __future__ import annotations
import argparse, http.client, importlib.util, json, os, re, sys, time, urllib.parse

MAX_PDF_BYTES, MAX_BATCH_SIZE, DEFAULT_BATCH_SIZE = 200 * 1024 * 1024, 50, 20
DEFAULT_POLL_INTERVAL, DEFAULT_TIMEOUT = 5.0, 600.0
MINERU_API_HOST, MINERU_API_PORT, CHUNK_SIZE = "mineru.net", 443, 65536

def _load_archive_module():
    spec = importlib.util.spec_from_file_location("mineru_archive", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mineru_archive.py"))
    if spec is None or spec.loader is None:
        raise ImportError("Cannot load sibling module mineru_archive.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("mineru_archive", mod)
    spec.loader.exec_module(mod)
    return mod

_archive = _load_archive_module()

class MinerUError(Exception):
    def __init__(self, error_code: str, message: str, status: int | None = None, *, preflight: bool = False) -> None:
        super().__init__(message)
        self.error_code, self.message, self.status, self.preflight = error_code, message, status, preflight

def _is_invalid_token(value: str) -> bool:
    s, low = value.strip(), value.strip().lower()
    return (not s or (s.startswith("<") and s.endswith(">") and len(s) >= 2)
            or any(w in low for w in ("placeholder", "change_me", "changeme"))
            or bool(re.search(r"your_[a-z0-9_]*_here", s, re.I)))

def _read_token_from_env_file(path: str) -> str | None:
    try:
        exists = _archive.check_ancestors_no_reparse(path)
    except _archive.ArchiveError as exc:
        raise MinerUError("TOKEN_ENV_INVALID", exc.message, preflight=True) from exc
    if not exists or not os.path.isfile(path):
        raise MinerUError("TOKEN_ENV_UNREADABLE", f"无法读取环境文件: {path}", preflight=True)
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            lines = fh.read().splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise MinerUError("TOKEN_ENV_UNREADABLE", f"读取环境文件失败: {type(exc).__name__}", preflight=True) from exc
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

def resolve_token(env_file: str | None = None) -> str:
    if (env_val := os.environ.get("MINERU_API_TOKEN")) is not None and env_val.strip():
        if _is_invalid_token(env_val):
            raise MinerUError("TOKEN_INVALID", "环境变量中的 Token 无效或仍为占位符", preflight=True)
        return env_val.strip()
    candidate = (_read_token_from_env_file(os.path.abspath(env_file)) if env_file is not None
                 else _read_token_from_env_file(cwd_env) if os.path.lexists(cwd_env := os.path.join(os.getcwd(), ".env")) else None)
    if candidate is None or _is_invalid_token(candidate):
        raise MinerUError("TOKEN_MISSING", "未检测到有效的 MINERU_API_TOKEN", preflight=True)
    return candidate

def _scrub_secret(text: str, token: str = "") -> str:
    cleaned = re.sub(r"https?://[^\s?#]+\?[^\s]+", lambda m: _archive.sanitize_url(m.group(0)), text)
    return cleaned.replace(token, "***") if token else cleaned

class MinerUApiClient:
    """Strict MinerU v4 API client (no 3xx redirect following, sanitized errors)."""

    def __init__(self, token: str, *, host: str = MINERU_API_HOST, port: int = MINERU_API_PORT,
                 use_https: bool = True, timeout: float = 30.0, allow_insecure_loopback: bool = False) -> None:
        if not use_https and not (allow_insecure_loopback and _archive.is_loopback_host(host)):
            raise ValueError("Plain HTTP API client is only permitted for loopback tests")
        self.token, self.host, self.port = token, host, port
        self.use_https, self.timeout, self.allow_insecure_loopback = use_https, timeout, allow_insecure_loopback

    def _request_json(self, method: str, path: str, payload: dict[str, object] | None = None) -> dict[str, object]:
        conn: http.client.HTTPConnection | None = None
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}
        if body is not None:
            headers.update({"Content-Type": "application/json", "Content-Length": str(len(body))})
        try:
            conn = _archive.open_http_connection("https" if self.use_https else "http", self.host, self.port,
                                                 timeout=self.timeout, allow_insecure_loopback=self.allow_insecure_loopback)
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            if 300 <= resp.status < 400:
                resp.read(1024); raise MinerUError("API_REDIRECT_REJECTED", f"API 3xx redirect rejected (HTTP {resp.status})", resp.status)
            raw = resp.read(16 * 1024 * 1024)
        except _archive.ArchiveError as exc: raise MinerUError(exc.error_code, exc.message, exc.status) from None
        except (OSError, http.client.HTTPException, TimeoutError) as exc: raise MinerUError("API_NETWORK_ERROR", f"API network error ({type(exc).__name__})") from None
        finally:
            if conn is not None: conn.close()
        try: data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc: raise MinerUError("API_BAD_RESPONSE", f"Invalid JSON response (HTTP {resp.status})", resp.status) from exc
        if not isinstance(data, dict): raise MinerUError("API_BAD_RESPONSE", f"Unexpected JSON payload type (HTTP {resp.status})", resp.status)
        if resp.status != 200 or data.get("code") != 0:
            safe_msg = _scrub_secret(str(data.get("msg") or ""), self.token)[:240]
            low, code = safe_msg.lower(), data.get("code")
            if resp.status in (401, 403) or code in (-10001, -10002, 401, 403):
                raise MinerUError("API_AUTH_ERROR", f"MinerU 鉴权失败 (HTTP {resp.status})", resp.status)
            if resp.status == 429 or any(w in low for w in ("quota", "limit", "page")) or "页" in safe_msg or "额度" in safe_msg:
                raise MinerUError("API_QUOTA_OR_LIMIT", f"MinerU 额度或文档限制受限 (HTTP {resp.status}，单文档上限 200 页 / 200MB): {safe_msg}", resp.status)
            raise MinerUError("API_ERROR", f"MinerU API 错误 (HTTP {resp.status}, code={code}): {safe_msg}", resp.status)
        return data

    def create_batch(self, files: list[dict[str, object]], model_version: str) -> tuple[str, list[str]]:
        # Never retry POST when outcome may be unknown to avoid duplicate paid jobs.
        inner = self._request_json("POST", "/api/v4/file-urls/batch", payload={"model_version": model_version, "files": files}).get("data")
        if not isinstance(inner, dict) or not isinstance(bid := inner.get("batch_id"), str) or not bid.strip():
            raise MinerUError("API_BAD_RESPONSE", "Missing data/batch_id in batch response")
        urls = inner.get("file_urls")
        if not isinstance(urls, list) or len(urls) != len(files) or not all(isinstance(u, str) and u.strip() for u in urls):
            raise MinerUError("API_BAD_RESPONSE", "file_urls count or type mismatch in batch response")
        return bid, [u.strip() for u in urls]

    def get_batch_results(self, batch_id: str, *, deadline: float, sleep_fn=time.sleep, max_retries: int = 3) -> list[dict[str, object]]:
        path = f"/api/v4/extract-results/batch/{urllib.parse.quote(batch_id, safe='')}"
        for attempt in range(max_retries + 1):
            try:
                inner = self._request_json("GET", path).get("data")
                if not isinstance(inner, dict) or not isinstance(inner.get("extract_result"), list):
                    raise MinerUError("API_BAD_RESPONSE", "Invalid extract_result in poll response")
                return inner["extract_result"]
            except MinerUError as exc:
                is_transient = exc.error_code == "API_NETWORK_ERROR" or (exc.status is not None and exc.status >= 500)
                if not is_transient or attempt >= max_retries or (rem := deadline - time.monotonic()) <= 0:
                    raise
                sleep_fn(min(0.5 * (2**attempt), rem))
        raise MinerUError("API_NETWORK_ERROR", "Exhausted poll retries")

def _upload_presigned_pdf(presigned_url: str, pdf_path: str, *, timeout: float = 120.0, allow_insecure_loopback: bool = False) -> None:
    p = urllib.parse.urlsplit(presigned_url)
    if not p.hostname:
        raise MinerUError("UPLOAD_FAILED", "Presigned URL missing hostname")
    conn: http.client.HTTPConnection | None = None
    try:
        conn = _archive.open_http_connection(p.scheme, p.hostname, p.port, timeout=timeout, allow_insecure_loopback=allow_insecure_loopback)
        with open(pdf_path, "rb") as fh:
            conn.putrequest("PUT", (p.path or "/") + (f"?{p.query}" if p.query else ""))
            conn.putheader("Content-Length", str(os.fstat(fh.fileno()).st_size))
            conn.endheaders()
            while chunk := fh.read(CHUNK_SIZE): conn.send(chunk)
        resp = conn.getresponse(); resp.read(2048)
        if not (200 <= resp.status < 300): raise MinerUError("UPLOAD_FAILED", f"OSS PUT failed (HTTP {resp.status})", resp.status)
    except _archive.ArchiveError as exc: raise MinerUError("UPLOAD_FAILED", exc.message, exc.status) from None
    except (OSError, http.client.HTTPException, TimeoutError) as exc: raise MinerUError("UPLOAD_FAILED", f"OSS PUT network error ({type(exc).__name__})") from None
    finally:
        if conn is not None: conn.close()

def _validate_pdf_file(pdf_path: str) -> None:
    try:
        exists, is_rep = _archive.inspect_path(pdf_path)
    except _archive.ArchiveError as exc:
        raise MinerUError(exc.error_code, exc.message, preflight=True) from exc
    if not exists or is_rep or not os.path.isfile(pdf_path):
        raise MinerUError("INVALID_PDF", f"Invalid or symlinked PDF: {pdf_path}", preflight=True)
    if not (0 < os.path.getsize(pdf_path) <= MAX_PDF_BYTES):
        raise MinerUError("PDF_TOO_LARGE", f"PDF 大小无效或超过 200MB 上限: {os.path.basename(pdf_path)}", preflight=True)
    with open(pdf_path, "rb") as fh:
        if fh.read(5) != b"%PDF-":
            raise MinerUError("INVALID_PDF", f"文件缺少 %PDF- 文件头: {os.path.basename(pdf_path)}", preflight=True)

def discover_pdfs(input_path: str, output_dir: str, *, recursive: bool = False) -> list[str]:
    try:
        in_exists = _archive.check_ancestors_no_reparse(input_path)
        _archive.check_ancestors_no_reparse(output_dir)
    except _archive.ArchiveError as exc:
        raise MinerUError(exc.error_code, exc.message, preflight=True) from exc
    if not in_exists:
        raise MinerUError("INPUT_NOT_FOUND", f"输入路径不存在: {input_path}", preflight=True)
    in_abs, out_real, found = os.path.abspath(input_path), os.path.normcase(os.path.realpath(output_dir)), []
    out_prefix = out_real if out_real.endswith(os.sep) else out_real + os.sep
    is_under_out = lambda p: (pr := os.path.normcase(os.path.realpath(p))) == out_real or pr.startswith(out_prefix)
    if os.path.isfile(in_abs):
        if not in_abs.lower().endswith(".pdf"):
            raise MinerUError("INVALID_PDF", "输入文件必须是 .pdf 格式", preflight=True)
        _validate_pdf_file(in_abs)
        found.append(in_abs)
    elif os.path.isdir(in_abs):
        for cur, dirs, files in os.walk(in_abs, topdown=True, followlinks=False):
            kept = []
            for d in sorted(dirs, key=str.lower):
                if is_under_out(dp := os.path.join(cur, d)): continue
                try: is_rep = _archive.inspect_path(dp)[1]
                except _archive.ArchiveError as exc: raise MinerUError(exc.error_code, exc.message, preflight=True) from exc
                if is_rep: raise MinerUError("REPARSE_REJECTED", f"拒绝符号链接/重解析点: {dp}", preflight=True)
                if recursive: kept.append(d)
            dirs[:] = kept
            for f in sorted(files, key=str.lower):
                if not is_under_out(fp := os.path.join(cur, f)) and f.lower().endswith(".pdf"):
                    _validate_pdf_file(fp); found.append(fp)
        found.sort(key=lambda p: os.path.relpath(p, in_abs).lower())
    else:
        raise MinerUError("INVALID_INPUT", f"不支持的输入类型: {input_path}", preflight=True)
    if not found:
        raise MinerUError("NO_PDF_FOUND", "未发现待处理的 PDF 文件", preflight=True)
    stems_seen: dict[str, str] = {}
    for p in found:
        if (key := os.path.splitext(os.path.basename(p))[0].lower()) in stems_seen:
            raise MinerUError("STEM_CONFLICT", f"存在大小写不敏感同名 PDF 冲突 ({stems_seen[key]} vs {p})", preflight=True)
        stems_seen[key] = p
    return found

def _rec(item: dict[str, object], status: str, md: str | None = None, out_dir: str | None = None, err: str | None = None, msg: str = "") -> dict[str, object]:
    return {"input_path": item["input_path"], "stem": item["stem"], "status": status, "markdown_path": md, "output_dir": out_dir, "error_code": err, "message": msg}

def _process_batch(
    chunk: list[dict[str, object]], client: MinerUApiClient, out_abs: str, token: str, model_version: str, is_ocr: bool,
    poll_interval: float, timeout: float, force: bool, allow_insecure_loopback: bool, sleep_fn, out_map: dict[int, dict[str, object]],
) -> None:
    try:
        batch_id, file_urls = client.create_batch([{"name": it["name"], "data_id": it["data_id"], "is_ocr": it["is_ocr"]} for it in chunk], model_version)
    except MinerUError as exc:
        for it in chunk: out_map[int(it["idx"])] = _rec(it, "failed", err=exc.error_code, msg=exc.message)
        return
    pending: dict[str, dict[str, object]] = {}
    for it, upload_url in zip(chunk, file_urls):
        try:
            _upload_presigned_pdf(upload_url, str(it["input_path"]), allow_insecure_loopback=allow_insecure_loopback)
            pending[str(it["data_id"])] = it
        except MinerUError as exc:
            out_map[int(it["idx"])] = _rec(it, "failed", err=exc.error_code, msg=exc.message)
    deadline = time.monotonic() + timeout
    while pending:
        try: entries = client.get_batch_results(batch_id, deadline=deadline, sleep_fn=sleep_fn)
        except MinerUError as exc:
            for it in pending.values(): out_map[int(it["idx"])] = _rec(it, "failed", err=exc.error_code, msg=exc.message)
            return
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(did := entry.get("data_id"), str) or did not in pending:
                continue
            state = str(entry.get("state") or "").lower()
            if state == "done":
                it, zip_url = pending.pop(did), entry.get("full_zip_url")
                if not isinstance(zip_url, str) or not zip_url.strip():
                    out_map[int(it["idx"])] = _rec(it, "failed", err="MISSING_ZIP_URL", msg="Missing full_zip_url")
                    continue
                try:
                    replace_owned = force or _archive.is_valid_manifest(os.path.join(str(it["target_dir"]), _archive.MANIFEST_NAME)) is not None
                    pub = _archive.download_and_publish(zip_url.strip(), out_abs, str(it["stem"]), str(it["sha256"]),
                                                        model_version, is_ocr, force=replace_owned, allow_insecure_loopback=allow_insecure_loopback)
                    out_map[int(it["idx"])] = _rec(it, "done", md=os.path.join(pub, "full.md"), out_dir=pub, msg="OK")
                except _archive.ArchiveError as exc:
                    out_map[int(it["idx"])] = _rec(it, "failed", err=exc.error_code, msg=_scrub_secret(exc.message, token))
            elif state in ("failed", "error"):
                it = pending.pop(did)
                out_map[int(it["idx"])] = _rec(it, "failed", err="EXTRACT_FAILED", msg=_scrub_secret(str(entry.get("err_msg") or "MinerU extraction failed"), token))
        if not pending or (rem := deadline - time.monotonic()) <= 0: break
        sleep_fn(min(poll_interval, rem))
    for it in pending.values(): out_map[int(it["idx"])] = _rec(it, "failed", err="POLL_TIMEOUT", msg="Polling timed out")

def run_pipeline(
    input_path: str, output_dir: str, *, token: str, model_version: str = "vlm", is_ocr: bool = False,
    recursive: bool = False, batch_size: int = DEFAULT_BATCH_SIZE, poll_interval: float = DEFAULT_POLL_INTERVAL,
    timeout: float = DEFAULT_TIMEOUT, force: bool = False, api_client: MinerUApiClient | None = None,
    allow_insecure_loopback: bool = False, sleep_fn=time.sleep,
) -> list[dict[str, object]]:
    if not (1 <= batch_size <= MAX_BATCH_SIZE) or poll_interval <= 0 or timeout <= 0:
        raise MinerUError("INVALID_ARG", "Invalid batch_size, poll_interval, or timeout", preflight=True)
    pdfs, out_abs = discover_pdfs(input_path, output_dir, recursive=recursive), os.path.abspath(output_dir)
    client = api_client or MinerUApiClient(token, allow_insecure_loopback=allow_insecure_loopback)
    out_map, todo = {}, []
    for idx, pdf_path in enumerate(pdfs):
        stem = os.path.splitext(os.path.basename(pdf_path))[0]
        target_dir = os.path.join(out_abs, stem)
        item = {"idx": idx, "input_path": pdf_path, "name": os.path.basename(pdf_path), "stem": stem, "target_dir": target_dir, "is_ocr": bool(is_ocr)}
        if not force and _archive.should_skip(pdf_path, target_dir, model_version, bool(is_ocr)):
            out_map[idx] = _rec(item, "skipped", md=os.path.join(target_dir, "full.md"), out_dir=target_dir, msg="Skipped (manifest matches)")
            continue
        clean_stem = re.sub(r"[^A-Za-z0-9_]", "_", stem)[:32].strip("_") or "doc"
        item["data_id"], item["sha256"] = f"d{idx:04d}_{clean_stem}"[:64], _archive.compute_sha256(pdf_path)
        todo.append(item)
    for start in range(0, len(todo), batch_size):
        _process_batch(todo[start : start + batch_size], client, out_abs, token, model_version,
                       bool(is_ocr), poll_interval, timeout, force, allow_insecure_loopback, sleep_fn, out_map)
    return [out_map[i] for i in range(len(pdfs))]

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="MinerU v4 cloud PDF parser CLI.")
    for args_t, kw in [
        (("input_path",), {"help": "Path to .pdf or directory"}), (("-o", "--output"), {"required": True, "help": "Output root"}),
        (("--model-version",), {"default": "vlm", "help": "Model version (default: vlm)"}),
        (("--ocr",), {"action": "store_true", "help": "Enable OCR"}), (("--recursive",), {"action": "store_true", "help": "Recursive scan"}),
        (("--batch-size",), {"type": int, "default": DEFAULT_BATCH_SIZE, "help": "Batch size 1..50"}),
        (("--poll-interval",), {"type": float, "default": DEFAULT_POLL_INTERVAL, "help": "Poll interval seconds"}),
        (("--timeout",), {"type": float, "default": DEFAULT_TIMEOUT, "help": "Per-batch timeout seconds"}),
        (("--env-file",), {"default": None, "help": "Explicit .env file path"}),
        (("--force",), {"action": "store_true", "help": "Force re-parse"}), (("--json",), {"action": "store_true", "dest": "as_json", "help": "JSON stdout"}),
    ]:
        p.add_argument(*args_t, **kw)
    args = p.parse_args(argv)
    if not (1 <= args.batch_size <= MAX_BATCH_SIZE) or args.poll_interval <= 0 or args.timeout <= 0:
        p.error("Invalid --batch-size (1..50), --poll-interval (>0), or --timeout (>0)")
    try:
        results = run_pipeline(args.input_path, args.output, token=resolve_token(args.env_file), model_version=args.model_version,
                               is_ocr=args.ocr, recursive=args.recursive, batch_size=args.batch_size,
                               poll_interval=args.poll_interval, timeout=args.timeout, force=args.force)
    except MinerUError as exc:
        msg = ("未配置有效的 MinerU API Token（禁止使用占位符）。请配置：\n"
               "1. 推荐（PowerShell）：$env:MINERU_API_TOKEN = '<你的真实Token>'\n"
               "2. 推荐（配置文件）：传入 --env-file <路径>（含 MINERU_API_TOKEN=<你的真实Token>）\n"
               "3. 备选：工作目录 .env 文件（切勿提交至 Git）"
               if exc.error_code in ("TOKEN_MISSING", "TOKEN_INVALID") else f"[{exc.error_code}] {exc.message}")
        print(msg, file=sys.stderr); return 2
    ok = all(r["status"] in ("done", "skipped") for r in results)
    if args.as_json: print(json.dumps({"ok": ok, "results": results}, ensure_ascii=False, indent=2))
    else:
        for r in results: print(f"{r['status'].upper()}: {r['stem']} -> {r['markdown_path'] or r['error_code']} ({r['message']})")
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())
