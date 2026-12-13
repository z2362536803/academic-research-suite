#!/usr/bin/env python3
"""MinerU v4 cloud PDF-to-Markdown CLI (pure Python 3.12 stdlib)."""

from __future__ import annotations
import argparse, http.client, importlib.util, json, os, re, sys, time, urllib.parse

MAX_PDF_BYTES, MAX_BATCH_SIZE, DEFAULT_BATCH_SIZE = 200 * 1024 * 1024, 50, 20
DEFAULT_POLL_INTERVAL, DEFAULT_TIMEOUT = 5.0, 600.0
MINERU_API_HOST, MINERU_API_PORT, CHUNK_SIZE = "mineru.net", 443, 65536
_AUTH_HINT = "MinerU 鉴权失败 (HTTP {}；请核对是否为官网完整 JWT 格式 API Token 且未过期，勿填账号 ID 或短密钥)"

def _load_sibling(module_name: str):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{module_name}.py")
    existing = sys.modules.get(module_name)
    if existing is not None and os.path.normcase(os.path.abspath(getattr(existing, "__file__", "") or "")) == os.path.normcase(path):
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load sibling module {module_name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod

_inputs = _load_sibling("mineru_inputs")
_archive = _load_sibling("mineru_archive")
_is_invalid_token, _scrub_secret = _inputs.is_invalid_token, _inputs.scrub_secret

class MinerUError(Exception):
    def __init__(self, error_code: str, message: str, status: int | None = None, *, preflight: bool = False) -> None:
        super().__init__(message)
        self.error_code, self.message, self.status, self.preflight = error_code, message, status, preflight

def _read_token_from_env_file(path: str) -> str | None:
    try: exists = _archive.check_ancestors_no_reparse(path)
    except _archive.ArchiveError as exc: raise MinerUError("TOKEN_ENV_INVALID", exc.message, preflight=True) from exc
    if not exists or not os.path.isfile(path):
        raise MinerUError("TOKEN_ENV_UNREADABLE", f"无法读取环境文件: {path}", preflight=True)
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return _inputs.parse_env_file_token(fh.read().splitlines())
    except (OSError, UnicodeDecodeError) as exc:
        raise MinerUError("TOKEN_ENV_UNREADABLE", f"读取环境文件失败: {type(exc).__name__}", preflight=True) from exc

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

class MinerUApiClient:
    """Strict MinerU v4 API client (no 3xx redirect following, sanitized errors)."""

    def __init__(
        self, token: str, *, host: str = MINERU_API_HOST, port: int = MINERU_API_PORT,
        use_https: bool = True, timeout: float = 30.0, allow_insecure_loopback: bool = False,
    ) -> None:
        if not use_https and not (allow_insecure_loopback and _archive.is_loopback_host(host)):
            raise ValueError("Plain HTTP API client is only permitted for loopback tests")
        self.token, self.host, self.port = token, host, port
        self.use_https, self.timeout, self.allow_insecure_loopback = use_https, timeout, allow_insecure_loopback

    def _request_json(
        self, method: str, path: str, payload: dict[str, object] | None = None, *, timeout_override: float | None = None
    ) -> dict[str, object]:
        conn: http.client.HTTPConnection | None = None
        resp: http.client.HTTPResponse | None = None
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}
        if body is not None:
            headers.update({"Content-Type": "application/json", "Content-Length": str(len(body))})
        req_timeout = self.timeout if timeout_override is None else timeout_override
        try:
            conn = _archive.open_http_connection("https" if self.use_https else "http", self.host, self.port,
                                                 timeout=req_timeout, allow_insecure_loopback=self.allow_insecure_loopback)
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            status = resp.status
            if 300 <= status < 400:
                raise MinerUError("API_REDIRECT_REJECTED", f"API 3xx redirect rejected (HTTP {status})", status)
            raw = resp.read(16 * 1024 * 1024)
        except _archive.ArchiveError as exc: raise MinerUError(exc.error_code, exc.message, exc.status) from None
        except (OSError, http.client.HTTPException, TimeoutError) as exc: raise MinerUError("API_NETWORK_ERROR", f"API network error ({type(exc).__name__})") from None
        finally:
            if resp is not None: resp.close()
            if conn is not None: conn.close()
        if status in (401, 403):
            raise MinerUError("API_AUTH_ERROR", _AUTH_HINT.format(status), status)
        try: data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc: raise MinerUError("API_BAD_RESPONSE", f"Invalid JSON response (HTTP {status})", status) from exc
        if not isinstance(data, dict): raise MinerUError("API_BAD_RESPONSE", f"Unexpected JSON payload type (HTTP {status})", status)
        code = data.get("code")
        is_int_code = isinstance(code, int) and not isinstance(code, bool)
        if status != 200 or not is_int_code or code != 0:
            safe_msg = _scrub_secret(str(data.get("msg") or ""), self.token)[:240]
            low, safe_code = safe_msg.lower(), (str(code) if is_int_code else "n/a")
            if status in (401, 403) or (is_int_code and code in (-10001, -10002, 401, 403)):
                raise MinerUError("API_AUTH_ERROR", _AUTH_HINT.format(status), status)
            if status == 429 or any(w in low for w in ("quota", "limit", "page")) or "页" in safe_msg or "额度" in safe_msg:
                raise MinerUError("API_QUOTA_OR_LIMIT", f"MinerU 额度或文档限制受限 (HTTP {status}，单文档上限 200 页 / 200MB): {safe_msg}", status)
            raise MinerUError("API_ERROR", f"MinerU API 错误 (HTTP {status}, code={safe_code}): {safe_msg}", status)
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

    def get_batch_results(
        self, batch_id: str, *, deadline: float, sleep_fn=time.sleep, max_retries: int = 3, _initial_remaining: float | None = None
    ) -> list[dict[str, object]]:
        path = f"/api/v4/extract-results/batch/{urllib.parse.quote(batch_id, safe='')}"
        for attempt in range(max_retries + 1):
            remaining = _initial_remaining if (attempt == 0 and _initial_remaining is not None) else (deadline - time.monotonic())
            if remaining <= 0:
                raise MinerUError("POLL_TIMEOUT", "Polling timed out")
            socket_timeout = min(30.0, max(0.5, remaining))
            try:
                inner = self._request_json("GET", path, timeout_override=socket_timeout).get("data")
                if not isinstance(inner, dict) or not isinstance(inner.get("extract_result"), list):
                    raise MinerUError("API_BAD_RESPONSE", "Invalid extract_result in poll response")
                return inner["extract_result"]
            except MinerUError as exc:
                is_transient = exc.error_code == "API_NETWORK_ERROR" or (exc.status is not None and exc.status >= 500)
                if not is_transient:
                    raise
                if (rem := deadline - time.monotonic()) <= 0:
                    raise MinerUError("POLL_TIMEOUT", "Polling timed out") from None
                if attempt >= max_retries:
                    raise
                sleep_fn(min(0.5 * (2**attempt), rem))
        raise MinerUError("API_NETWORK_ERROR", "Exhausted poll retries")

def _upload_presigned_pdf(presigned_url: str, pdf_path: str, *, timeout: float = 120.0, allow_insecure_loopback: bool = False) -> None:
    try: scheme, host, port, target = _archive.parse_http_url(presigned_url, error_code="UPLOAD_FAILED", allow_insecure_loopback=allow_insecure_loopback)
    except _archive.ArchiveError as exc: raise MinerUError(exc.error_code, exc.message, exc.status) from None
    conn, resp = None, None
    try:
        conn = _archive.open_http_connection(scheme, host, port, timeout=timeout, allow_insecure_loopback=allow_insecure_loopback)
        with open(pdf_path, "rb") as fh:
            conn.putrequest("PUT", target)
            conn.putheader("Content-Length", str(os.fstat(fh.fileno()).st_size))
            conn.endheaders()
            while chunk := fh.read(CHUNK_SIZE): conn.send(chunk)
        resp = conn.getresponse(); resp.read(2048)
        if not (200 <= resp.status < 300): raise MinerUError("UPLOAD_FAILED", f"OSS PUT failed (HTTP {resp.status})", resp.status)
    except _archive.ArchiveError as exc:
        raise MinerUError(exc.error_code if exc.error_code == "PROXY_UNSUPPORTED" else "UPLOAD_FAILED", exc.message, exc.status) from None
    except (OSError, http.client.HTTPException, TimeoutError) as exc:
        raise MinerUError("UPLOAD_FAILED", f"OSS PUT network error ({type(exc).__name__})") from None
    finally:
        if resp is not None: resp.close()
        if conn is not None: conn.close()

def _validate_pdf_file(pdf_path: str) -> None:
    try: exists, is_rep = _archive.inspect_path(pdf_path)
    except _archive.ArchiveError as exc: raise MinerUError(exc.error_code, exc.message, preflight=True) from exc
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
    except _archive.ArchiveError as exc: raise MinerUError(exc.error_code, exc.message, preflight=True) from exc
    if not in_exists: raise MinerUError("INPUT_NOT_FOUND", f"输入路径不存在: {input_path}", preflight=True)
    in_abs, out_real, found = os.path.abspath(input_path), os.path.normcase(os.path.realpath(output_dir)), []
    out_prefix = out_real if out_real.endswith(os.sep) else out_real + os.sep
    is_under_out = lambda p: (pr := os.path.normcase(os.path.realpath(p))) == out_real or pr.startswith(out_prefix)
    if os.path.isfile(in_abs):
        if not in_abs.lower().endswith(".pdf"): raise MinerUError("INVALID_PDF", "输入文件必须是 .pdf 格式", preflight=True)
        _validate_pdf_file(in_abs); found.append(in_abs)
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
    else: raise MinerUError("INVALID_INPUT", f"不支持的输入类型: {input_path}", preflight=True)
    if not found: raise MinerUError("NO_PDF_FOUND", "未发现待处理的 PDF 文件", preflight=True)
    stems_seen: dict[str, str] = {}
    for p in found:
        stem = _inputs.pdf_stem(p)
        if not _archive.is_safe_windows_segment(stem):
            raise MinerUError("STEM_INVALID", f"PDF 输出目录名不安全或违反 Windows 命名规则 ({stem!r}): {p}", preflight=True)
        if (key := stem.lower()) in stems_seen:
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
        for it in chunk: out_map[int(it["idx"])] = _rec(it, "failed", err=exc.error_code, msg=_scrub_secret(exc.message, token))
        return
    pending: dict[str, dict[str, object]] = {}
    for it, upload_url in zip(chunk, file_urls):
        try:
            _upload_presigned_pdf(upload_url, str(it["input_path"]), allow_insecure_loopback=allow_insecure_loopback)
            pending[str(it["data_id"])] = it
        except (MinerUError, _archive.ArchiveError) as exc:
            out_map[int(it["idx"])] = _rec(it, "failed", err=exc.error_code, msg=_scrub_secret(exc.message, token))
        except (ValueError, OSError) as exc:
            out_map[int(it["idx"])] = _rec(it, "failed", err="UPLOAD_FAILED", msg=_scrub_secret(f"Upload error ({type(exc).__name__})", token))
    deadline = time.monotonic() + timeout
    while pending:
        if (remaining := deadline - time.monotonic()) <= 0: break
        try: entries = client.get_batch_results(batch_id, deadline=deadline, sleep_fn=sleep_fn, _initial_remaining=remaining)
        except MinerUError as exc:
            if exc.error_code == "POLL_TIMEOUT": break
            for it in pending.values(): out_map[int(it["idx"])] = _rec(it, "failed", err=exc.error_code, msg=_scrub_secret(exc.message, token))
            return
        for entry in sorted(entries, key=_inputs.poll_row_priority):
            if not isinstance(entry, dict) or not isinstance(did := entry.get("data_id"), str) or did not in pending: continue
            state = str(entry.get("state") or "").lower()
            if state == "done":
                it, zip_url = pending.pop(did), entry.get("full_zip_url")
                if not isinstance(zip_url, str) or not zip_url.strip():
                    out_map[int(it["idx"])] = _rec(it, "failed", err="MISSING_ZIP_URL", msg="Missing full_zip_url"); continue
                try:
                    pub = _archive.download_and_publish(zip_url.strip(), out_abs, str(it["stem"]), str(it["sha256"]), model_version, is_ocr,
                                                        force=force or bool(it.get("replace_existing")), allow_insecure_loopback=allow_insecure_loopback)
                    out_map[int(it["idx"])] = _rec(it, "done", md=os.path.join(pub, "full.md"), out_dir=pub, msg="OK")
                except (MinerUError, _archive.ArchiveError) as exc:
                    out_map[int(it["idx"])] = _rec(it, "failed", err=exc.error_code, msg=_scrub_secret(exc.message, token))
                except (ValueError, OSError) as exc:
                    out_map[int(it["idx"])] = _rec(it, "failed", err="OUTPUT_PUBLISH_FAILED", msg=_scrub_secret(f"Publish error ({type(exc).__name__})", token))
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
    if not _inputs.is_valid_run_args(batch_size, poll_interval, timeout, MAX_BATCH_SIZE):
        raise MinerUError("INVALID_ARG", "Invalid batch_size, poll_interval, or timeout", preflight=True)
    pdfs, out_abs = discover_pdfs(input_path, output_dir, recursive=recursive), os.path.abspath(output_dir)
    client = api_client or MinerUApiClient(token, allow_insecure_loopback=allow_insecure_loopback)
    out_map, todo = {}, []
    for idx, pdf_path in enumerate(pdfs):
        stem = _inputs.pdf_stem(pdf_path)
        target_dir = os.path.join(out_abs, stem)
        item: dict[str, object] = {"idx": idx, "input_path": pdf_path, "name": os.path.basename(pdf_path),
                                   "stem": stem, "target_dir": target_dir, "is_ocr": bool(is_ocr), "replace_existing": False}
        if not force and _archive.should_skip(pdf_path, target_dir, model_version, bool(is_ocr)):
            out_map[idx] = _rec(item, "skipped", md=os.path.join(target_dir, "full.md"), out_dir=target_dir, msg="Skipped (manifest matches)")
            continue
        try:
            if _archive.check_ancestors_no_reparse(target_dir):
                _archive.check_replaceable_output(target_dir)
                item["replace_existing"] = True
        except _archive.ArchiveError as exc:
            out_map[idx] = _rec(item, "failed", err=exc.error_code, msg=_scrub_secret(exc.message, token)); continue
        clean_stem = re.sub(r"[^A-Za-z0-9_]", "_", stem)[:32].strip("_") or "doc"
        item["data_id"], item["sha256"] = f"d{idx:04d}_{clean_stem}"[:64], _archive.compute_sha256(pdf_path)
        todo.append(item)
    for start in range(0, len(todo), batch_size):
        _process_batch(todo[start : start + batch_size], client, out_abs, token, model_version,
                       bool(is_ocr), poll_interval, timeout, force, allow_insecure_loopback, sleep_fn, out_map)
    return [out_map[i] for i in range(len(pdfs))]

def _reconfigure_stream(stream: object) -> None:
    if callable(reconf := getattr(stream, "reconfigure", None)):
        try: reconf(errors="backslashreplace")
        except (OSError, ValueError): pass

def main(argv: list[str] | None = None) -> int:
    _reconfigure_stream(sys.stderr)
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
    if not args.as_json: _reconfigure_stream(sys.stdout)
    if not _inputs.is_valid_run_args(args.batch_size, args.poll_interval, args.timeout, MAX_BATCH_SIZE):
        p.error("Invalid --batch-size (1..50), --poll-interval (finite >0), or --timeout (finite >0)")
    try:
        results = run_pipeline(args.input_path, args.output, token=resolve_token(args.env_file), model_version=args.model_version,
                               is_ocr=args.ocr, recursive=args.recursive, batch_size=args.batch_size,
                               poll_interval=args.poll_interval, timeout=args.timeout, force=args.force)
    except MinerUError as exc:
        msg = ("未配置有效的 MinerU API Token（禁止使用占位符，请填写官网完整 JWT 格式 Token）。请配置：\n"
               "1. 跨目录复用（推荐，掩码交互输入不留命令历史，写入用户环境变量并同步当前会话）：\n"
               "   $tok = (New-Object System.Net.NetworkCredential('', (Read-Host '请粘贴 MinerU 官网完整 JWT Token' -AsSecureString))).Password\n"
               "   [Environment]::SetEnvironmentVariable('MINERU_API_TOKEN', $tok, 'User')\n"
               "   Set-Item Env:MINERU_API_TOKEN ([Environment]::GetEnvironmentVariable('MINERU_API_TOKEN', 'User'))\n"
               "   Remove-Variable tok\n"
               "2. 当前 PowerShell 会话临时生效（掩码交互输入）：\n"
               "   Set-Item Env:MINERU_API_TOKEN (New-Object System.Net.NetworkCredential('', (Read-Host '请粘贴 MinerU 官网完整 JWT Token' -AsSecureString))).Password\n"
               "3. 配置文件：传入 --env-file <路径>（或在工作目录放 .env，切勿提交至 Git）"
               if exc.error_code in ("TOKEN_MISSING", "TOKEN_INVALID") else f"[{exc.error_code}] {exc.message}")
        print(msg, file=sys.stderr); return 2
    ok = all(r["status"] in ("done", "skipped") for r in results)
    if args.as_json: print(json.dumps({"ok": ok, "results": results}, ensure_ascii=True, indent=2))
    else:
        for r in results: print(f"{r['status'].upper()}: {r['stem']} -> {r['markdown_path'] or r['error_code']} ({r['message']})")
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())
