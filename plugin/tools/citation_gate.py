#!/usr/bin/env python3
"""Two-tier read-only citation verification CLI (offline local/Zotero + opt-in --online)."""

from __future__ import annotations
import argparse, http.client, importlib.util, json, math, os, re, subprocess, sys, tempfile, urllib.parse

sys.dont_write_bytecode = True

DEFAULT_ZOTERO_CLI = os.path.join(os.path.expanduser("~"), ".local", "bin", "zotero-cli.exe" if os.name == "nt" else "zotero-cli")
DEFAULT_CROSSREF_BASE, DEFAULT_OPENALEX_BASE = "https://api.crossref.org", "https://api.openalex.org"
DEFAULT_TIMEOUT, MAX_TIMEOUT, MAX_RESPONSE_BYTES = 15.0, 120.0, 4 * 1024 * 1024
VERIFIED_LOCAL, VERIFIED_ONLINE, MISMATCH = "VERIFIED_LOCAL", "VERIFIED_ONLINE", "MISMATCH"
UNVERIFIED_OFFLINE, UNVERIFIED_OR_HALLUCINATED = "UNVERIFIED_OFFLINE", "UNVERIFIED_OR_HALLUCINATED"


def _load_sibling(name: str):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.py")
    if (ex := sys.modules.get(name)) is not None and os.path.normcase(os.path.abspath(getattr(ex, "__file__", "") or "")) == os.path.normcase(path): return ex
    if (spec := importlib.util.spec_from_file_location(name, path)) is None or spec.loader is None: raise ImportError(f"Cannot load {name}.py")
    mod = importlib.util.module_from_spec(spec); sys.modules[name] = mod; spec.loader.exec_module(mod); return mod

_ext, _inputs, _archive = _load_sibling("citation_extract"), _load_sibling("mineru_inputs"), _load_sibling("mineru_archive")

class GateInputError(Exception):
    """Raised for invalid arguments, unsafe paths, or unreadable inputs (exit 2)."""

def _reconfigure_stream(stream: object) -> None:
    if callable(reconf := getattr(stream, "reconfigure", None)):
        try: reconf(errors="backslashreplace")
        except (OSError, ValueError): pass

def _norm_real(path: str) -> str: return os.path.normcase(os.path.realpath(os.path.abspath(path)))

def _check_no_reparse(path: str, label: str) -> bool:
    try: return _archive.check_ancestors_no_reparse(path)
    except _archive.ArchiveError as exc: raise GateInputError(f"Unsafe {label} path: {exc.message}") from exc

def _check_safe_file(path: str, label: str, *, exts: tuple[str, ...] | None = None) -> str:
    if not _check_no_reparse(path, label) or not os.path.isfile(path): raise GateInputError(f"Missing or non-file {label}: {path}")
    abs_p = os.path.abspath(path)
    if exts and os.path.splitext(abs_p)[1].lower() not in exts:
        raise GateInputError(f"Unsupported {label} extension (expected {', '.join(exts)}): {path}")
    return abs_p

def _validate_out_path(out_path: str, protected: set[str]) -> str:
    if _check_no_reparse(out_path, "--out") and os.path.isdir(out_path): raise GateInputError(f"--out points to a directory: {out_path}")
    abs_out = os.path.abspath(out_path)
    if _norm_real(abs_out) in protected: raise GateInputError(f"Refusing to overwrite input/index file via --out: {out_path}")
    return abs_out

def _normalize_record(raw: dict[str, object], source: str) -> dict[str, object]:
    author = raw.get("authors") or raw.get("author") or raw.get("creators")
    return {
        "source": source, "ref_id": str(raw.get("paper_id") or raw.get("key") or raw.get("itemKey") or raw.get("id") or ""),
        "title": raw.get("title") if isinstance(raw.get("title"), str) else None, "author": author,
        "first_author_surname": _ext.extract_first_author_surname(author),
        "year": _ext.parse_year(raw.get("year") or raw.get("date") or raw.get("publication_year")),
        "doi": _ext.normalize_doi(raw.get("doi") or raw.get("DOI")), "arxiv": _ext.normalize_arxiv(raw.get("arxiv") or raw.get("eprint")),
    }

def _enrich_from_card(entry: dict[str, object], manifest_dir: str, protected: set[str] | None = None) -> dict[str, object]:
    rel = entry.get("card_relpath")
    if not isinstance(rel, str) or not rel or "\\" in rel or rel.startswith("/") or os.path.isabs(rel) or any(p in ("", ".", "..") for p in rel.split("/")):
        return entry
    card_path = os.path.join(manifest_dir, *rel.split("/"))
    try:
        if not _archive.check_ancestors_no_reparse(card_path) or not os.path.isfile(card_path): return entry
        if protected is not None: protected.add(_norm_real(card_path))
        with open(card_path, "r", encoding="utf-8") as fh: text = fh.read(32768)
    except (_archive.ArchiveError, OSError, UnicodeDecodeError):
        return entry
    enriched = dict(entry)
    for line in text.splitlines():
        if (m := re.match(r"^\s*-\s*([A-Za-z0-9_]+)\s*[:：]\s*(.+?)\s*$", line)) and (k := m.group(1).lower()) in ("authors", "year", "doi", "title"):
            if not enriched.get(k) and not (v := m.group(2).strip()).startswith("<"): enriched[k] = v
    return enriched

def _read_json_file(path: str, label: str) -> tuple[str, object]:
    abs_p = _check_safe_file(path, label)
    try:
        with open(abs_p, "r", encoding="utf-8") as fh: return abs_p, json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GateInputError(f"Invalid {label} JSON: {exc}") from exc

def _load_local_corpus(cards_manifest: str | None, local_index: str | None, protected: set[str]) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    if cards_manifest:
        protected.add(_norm_real(cards_manifest))
        abs_p, data = _read_json_file(cards_manifest, "--cards-manifest")
        items = data.get("papers") if isinstance(data, dict) else data
        if not isinstance(items, list): raise GateInputError("--cards-manifest must contain a 'papers' list")
        mdir = os.path.dirname(abs_p)
        records.extend(_normalize_record(_enrich_from_card(it, mdir, protected), "cards_manifest") for it in items if isinstance(it, dict))
    if local_index:
        protected.add(_norm_real(local_index))
        _, data = _read_json_file(local_index, "--local-index")
        items = (data.get("papers") or data.get("items")) if isinstance(data, dict) else data
        if not isinstance(items, list): raise GateInputError("--local-index must be a JSON list")
        records.extend(_normalize_record(it, "local_index") for it in items if isinstance(it, dict))
    return records

def _match_records(cit: dict[str, object], records: list[dict[str, object]]) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    for key in ("doi", "arxiv"):
        if val := cit.get(key):
            for rec in records:
                if rec.get(key) == val: return rec, _ext.compare_citation(cit, rec)
    if cit.get("title"):
        best_pair, best_key = None, (-1, 0.0)
        for rec in records:
            if not rec.get("title") or (sim := _ext.title_similarity(cit["title"], rec["title"])) < 0.55: continue
            cmp_res = _ext.compare_citation(cit, rec)
            if any(str(r).startswith("title_mismatch") for r in cmp_res["reasons"]): continue
            if (rank := (1 if cmp_res["status"] == "match" else 0, sim)) > best_key: best_key, best_pair = rank, (rec, cmp_res)
        if best_pair is not None: return best_pair
    return None, None

def _is_trusted_exec(path: str) -> bool:
    if not path or "\x00" in path or path.startswith(("\\\\", "//")): return False
    if os.name == "nt":
        drv, tail = os.path.splitdrive(path)
        if not (len(drv) == 2 and drv[0].isascii() and drv[0].isalpha() and drv[1] == ":" and tail and tail[0] in "\\/" and path.lower().endswith(".exe")): return False
        try:
            if not _archive.check_ancestors_no_reparse(path): return False
        except _archive.ArchiveError: return False
    elif not path.startswith("/"): return False
    return os.path.isfile(path) and (os.name == "nt" or os.access(path, os.X_OK))


def _query_zotero_local(cit: dict[str, object], zotero_cli: str, timeout: float) -> tuple[bool, list[dict[str, object]]]:
    if not _is_trusted_exec(zotero_cli): return False, []
    queries = [q for q in (cit.get("doi"), _ext.clean_query_title(cit.get("title"))) if q] or ([f"arXiv:{cit['arxiv']}"] if cit.get("arxiv") else [])
    if not queries: return True, []
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("ZOTERO_API_KEY", "ZOTERO_LIBRARY_ID", "ZOTERO_LIBRARY_TYPE", "MINERU_API_TOKEN")}
    env["ZOTERO_LOCAL"] = "true"
    for query in queries:
        cmd = [os.path.abspath(zotero_cli), "search", "--json", "--mode", "items", "--qmode", "everything", "--limit", "5", "--detail", "summary", "--", str(query)]
        try:
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
            data = json.loads(proc.stdout or "{}") if proc.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError): return False, []
        if not isinstance(data, (dict, list)) or (isinstance(data, dict) and (data.get("error") or data.get("ok") is False)): return False, []
        if isinstance(data, dict) and isinstance(data.get("data"), dict): data = data["data"]
        if not isinstance(data, (dict, list)) or (isinstance(data, dict) and (data.get("error") or data.get("ok") is False)): return False, []
        raw_items = data if isinstance(data, list) else next((data.get(k) for k in ("items", "results", "data", "matches") if isinstance(data.get(k), list)), [])
        items = [_normalize_record({**it, **(it["data"] if isinstance(it.get("data"), dict) else {}), **({"key": it["key"]} if "key" in it else {})}, "zotero_local")
                 for it in raw_items if isinstance(it, dict)]
        if items: return True, items
    return True, []


def _http_get_json(url: str, *, timeout: float, allow_insecure_loopback: bool = False) -> tuple[int, dict[str, object] | None, str | None]:
    conn: http.client.HTTPConnection | None = None
    resp: http.client.HTTPResponse | None = None
    try:
        scheme, host, port, target = _inputs.parse_http_url(url, allow_insecure_loopback=allow_insecure_loopback)
        if scheme == "http":
            conn = http.client.HTTPConnection(host, port or 80, timeout=timeout)
        else:
            proxy = (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "").strip()
            if proxy and not _inputs.is_loopback_host(host):
                ph, pp = _inputs.parse_https_proxy(proxy)
                conn = http.client.HTTPSConnection(ph, pp, timeout=timeout); conn.set_tunnel(host, port or 443)
            else:
                conn = http.client.HTTPSConnection(host, port or 443, timeout=timeout)
        conn.request("GET", target, headers={"Accept": "application/json", "User-Agent": "academic-research-suite-citation-gate/0.4"})
        resp = conn.getresponse()
        if 300 <= resp.status < 400:
            return resp.status, None, f"redirect_rejected (HTTP {resp.status})"
        if (cl := resp.getheader("Content-Length")) is not None and (not cl.strip().isdigit() or int(cl.strip()) > MAX_RESPONSE_BYTES):
            return resp.status, None, "response_too_large"
        raw = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            return resp.status, None, "response_too_large"
        if resp.status != 200:
            return resp.status, None, f"http_status_{resp.status}"
        data = json.loads(raw.decode("utf-8"))
        return (200, data, None) if isinstance(data, dict) else (200, None, "non_object_json")
    except json.JSONDecodeError as exc: return 0, None, f"bad_json ({type(exc).__name__})"
    except ValueError as exc: return 0, None, f"rejected ({exc})"
    except (OSError, http.client.HTTPException, TimeoutError, UnicodeDecodeError) as exc: return 0, None, f"network_or_parse_error ({type(exc).__name__})"
    finally:
        if resp is not None: resp.close()
        if conn is not None: conn.close()


def _norm_provider_work(w: dict[str, object], provider: str) -> dict[str, object]:
    if provider == "crossref":
        titles = w.get("title")
        title = titles[0] if isinstance(titles, list) and titles else (titles if isinstance(titles, str) else None)
        yr = next((y for k in ("published-print", "published-online", "published", "issued", "created")
                   if isinstance(sec := w.get(k), dict) and isinstance(dp := sec.get("date-parts"), list) and dp and isinstance(dp[0], list) and dp[0]
                   and (y := _ext.parse_year(dp[0][0]))), None)
        return _normalize_record({"title": title, "author": w.get("author"), "year": yr, "DOI": w.get("DOI"), "key": w.get("DOI")}, "crossref")
    auths = w.get("authorships")
    authors = [a["author"]["display_name"] for a in auths if isinstance(a, dict) and isinstance(a.get("author"), dict) and a["author"].get("display_name")] if isinstance(auths, list) else []
    return _normalize_record({"title": w.get("title") or w.get("display_name"), "authors": authors, "year": w.get("publication_year"), "doi": w.get("doi"), "id": w.get("id")}, "openalex")


def _query_online_provider(
    cit: dict[str, object], provider: str, base_url: str, timeout: float, allow_insecure_loopback: bool
) -> tuple[dict[str, object] | None, dict[str, object] | None, str | None]:
    base, clean_title = base_url.rstrip("/"), _ext.clean_query_title(cit.get("title"))
    query_doi = cit.get("doi") or (f"10.48550/arxiv.{cit['arxiv']}" if (not clean_title and cit.get("arxiv")) else None)
    if provider == "crossref":
        url = f"{base}/works/{urllib.parse.quote(str(query_doi), safe='')}" if query_doi else (f"{base}/works?query.bibliographic={urllib.parse.quote_plus(clean_title)}&rows=3" if clean_title else None)
    else:
        url = f"{base}/works/https://doi.org/{urllib.parse.quote(str(query_doi), safe='/')}" if query_doi else (f"{base}/works?search={urllib.parse.quote_plus(clean_title)}&per-page=3" if clean_title else None)
    if not url: return None, None, None
    _, data, err = _http_get_json(url, timeout=timeout, allow_insecure_loopback=allow_insecure_loopback)
    if err or data is None: return None, None, f"{provider}: {err}"
    root = (data.get("message") if isinstance(data.get("message"), dict) else data) if provider == "crossref" else data
    list_key = "items" if provider == "crossref" else "results"
    works = root.get(list_key) if isinstance(root.get(list_key), list) else ([root] if query_doi and isinstance(root, dict) else [])
    records = [_norm_provider_work(w, provider) for w in works if isinstance(w, dict)]
    if query_doi and records: return records[0], _ext.compare_citation(cit, records[0]), None
    rec, cmp_res = _match_records(cit, records)
    return rec, cmp_res, None


def _resolve_zotero_cli(zotero_cli: str | None) -> str:
    if zotero_cli is not None: return zotero_cli
    if env_cli := os.environ.get("ARS_ZOTERO_CLI", "").strip(): return env_cli
    bin_name = "zotero-cli.exe" if os.name == "nt" else "zotero-cli"
    for raw_d in (p.strip().strip('"') for p in os.environ.get("PATH", "").split(os.pathsep)):
        if not raw_d or raw_d in (".", "..") or "\x00" in raw_d or raw_d.startswith(("\\\\", "//")): continue
        if os.name == "nt":
            drv, tail = os.path.splitdrive(raw_d)
            if not (len(drv) == 2 and drv[0].isascii() and drv[0].isalpha() and drv[1] == ":" and tail and tail[0] in "\\/"): continue
        elif not raw_d.startswith("/"): continue
        if _is_trusted_exec(cand := os.path.join(raw_d, bin_name)): return os.path.abspath(cand)
    return DEFAULT_ZOTERO_CLI


def verify_manuscript(
    input_path: str, *, cards_manifest: str | None = None, local_index: str | None = None,
    zotero_cli: str | None = None, skip_zotero: bool = False, online: bool = False,
    timeout: float = DEFAULT_TIMEOUT, out_path: str | None = None,
    allow_insecure_loopback: bool = False, crossref_base_url: str = DEFAULT_CROSSREF_BASE,
    openalex_base_url: str = DEFAULT_OPENALEX_BASE,
) -> dict[str, object]:
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not math.isfinite(timeout) or not (0 < timeout <= MAX_TIMEOUT):
        raise GateInputError(f"Invalid --timeout (must be finite and 0 < timeout <= {int(MAX_TIMEOUT)})")
    abs_in = _check_safe_file(input_path, "input manuscript", exts=(".md", ".tex", ".bib"))
    protected = {_norm_real(abs_in), _norm_real(DEFAULT_ZOTERO_CLI)}
    zot_bin = ""
    if not skip_zotero:
        zot_bin = _resolve_zotero_cli(zotero_cli)
        if not zot_bin.strip() or "\x00" in zot_bin or zot_bin.startswith(("\\\\", "//")) or os.path.abspath(zot_bin).startswith(("\\\\", "//")) or (os.name == "nt" and not zot_bin.lower().endswith(".exe")):
            raise GateInputError(f"Unsafe --zotero-cli path rejected: {zot_bin}")
        protected.add(_norm_real(zot_bin))
    elif zotero_cli is not None:
        if "\x00" in zotero_cli or zotero_cli.startswith(("\\\\", "//")): raise GateInputError(f"Unsafe --zotero-cli path rejected: {zotero_cli}")
        protected.add(_norm_real(zotero_cli))
    local_records = _load_local_corpus(cards_manifest, local_index, protected)
    abs_out = _validate_out_path(out_path, protected) if out_path else None
    try: citations = _ext.extract_from_file(abs_in)
    except (OSError, UnicodeDecodeError, ValueError) as exc: raise GateInputError(f"Failed to read/parse manuscript: {exc}") from exc

    zot_status, zot_broken = ("skipped" if skip_zotero else "not_queried"), skip_zotero
    results, counts = [], {VERIFIED_LOCAL: 0, VERIFIED_ONLINE: 0, MISMATCH: 0, UNVERIFIED_OFFLINE: 0, UNVERIFIED_OR_HALLUCINATED: 0}
    for cit in citations:
        matched, cmp_res = _match_records(cit, local_records) if local_records else (None, None)
        notes: list[str] = []
        if matched is None and not zot_broken:
            ok_zot, zot_items = _query_zotero_local(cit, zot_bin, float(timeout))
            if not ok_zot: zot_broken, zot_status = True, "unavailable"
            else: zot_status = "available"; matched, cmp_res = _match_records(cit, zot_items)
        if matched is not None and cmp_res is not None:
            status = VERIFIED_LOCAL if cmp_res["status"] == "match" else MISMATCH
            notes.extend(cmp_res.get("notes", []))
        elif online:
            if not (cit.get("doi") or _ext.clean_query_title(cit.get("title")) or cit.get("arxiv")):
                status = UNVERIFIED_OFFLINE; notes.append("no_queryable_metadata")
            else:
                for prov, base in (("crossref", crossref_base_url), ("openalex", openalex_base_url)):
                    matched, cmp_res, err = _query_online_provider(cit, prov, base, float(timeout), allow_insecure_loopback)
                    if err: notes.append(err)
                    if matched is not None and cmp_res is not None: break
                status = (VERIFIED_ONLINE if cmp_res["status"] == "match" else MISMATCH) if (matched and cmp_res) else UNVERIFIED_OR_HALLUCINATED
                if cmp_res: notes.extend(cmp_res.get("notes", []))
        else:
            status = UNVERIFIED_OFFLINE
        counts[status] += 1
        results.append({
            "ref_id": cit["ref_id"], "status": status, "doi": cit["doi"], "arxiv": cit["arxiv"],
            "title": cit["title"], "year": cit["year"], "first_author_surname": cit["first_author_surname"],
            "matched_source": matched["source"] if matched else None, "matched_title": matched["title"] if matched else None,
            "matched_doi": matched["doi"] if matched else None, "reasons": cmp_res["reasons"] if cmp_res else [], "notes": notes,
        })
    total = len(citations)
    ok = total > 0 and (counts[MISMATCH] + counts[UNVERIFIED_OFFLINE] + counts[UNVERIFIED_OR_HALLUCINATED]) == 0
    report: dict[str, object] = {"input_path": abs_in, "online_enabled": bool(online), "zotero_status": zot_status, "summary": {"total": total, **counts}, "ok": ok, "results": results, "report_path": abs_out}
    if total == 0: report["warning"] = "no_citations_found"
    if abs_out: _write_markdown_report(abs_out, report)
    return report


def _write_markdown_report(out_abs: str, report: dict[str, object]) -> None:
    os.makedirs(parent := os.path.dirname(out_abs), exist_ok=True)
    s = report["summary"]
    lines = ["# Citation Verification Report", "", f"- Input: `{report['input_path']}`",
             f"- Online Mode: `{report['online_enabled']}` | Zotero Status: `{report['zotero_status']}`",
             f"- Summary: total={s['total']}, verified_local={s[VERIFIED_LOCAL]}, verified_online={s[VERIFIED_ONLINE]}, mismatch={s[MISMATCH]}, unverified_offline={s[UNVERIFIED_OFFLINE]}, unverified_or_hallucinated={s[UNVERIFIED_OR_HALLUCINATED]}"]
    if report.get("warning"): lines.append(f"- Warning: `{report['warning']}`")
    lines.extend(["", "| ref_id | status | doi | year | author | title | source | reasons/notes |", "| --- | --- | --- | --- | --- | --- | --- | --- |"])
    esc = lambda v: str(v if v is not None else "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")
    for r in report["results"]:
        lines.append(f"| {esc(r['ref_id'])} | {esc(r['status'])} | {esc(r['doi'])} | {esc(r['year'])} | {esc(r['first_author_surname'])} | {esc(r['title'])} | {esc(r['matched_source'])} | {esc('; '.join([*r['reasons'], *r['notes']]))} |")
    fd, tmp_path = tempfile.mkstemp(prefix=".cit_gate_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh: fh.write("\n".join(lines) + "\n")
        os.replace(tmp_path, out_abs)
    finally:
        if os.path.lexists(tmp_path):
            try: os.remove(tmp_path)
            except OSError: pass

def main(argv: list[str] | None = None) -> int:
    _reconfigure_stream(sys.stderr)
    p = argparse.ArgumentParser(description="Two-tier read-only citation verification gate.")
    for opts, kw in [
        (("input_path",), {"help": "Path to .md, .tex, or .bib manuscript"}), (("--cards-manifest",), {"default": None}),
        (("--local-index",), {"default": None}), (("--zotero-cli",), {"default": None}),
        (("--skip-zotero",), {"action": "store_true"}), (("--online",), {"action": "store_true"}),
        (("--timeout",), {"type": float, "default": DEFAULT_TIMEOUT}), (("--out",), {"default": None}),
        (("--json",), {"action": "store_true", "dest": "as_json"}),
    ]: p.add_argument(*opts, **kw)
    args = p.parse_args(argv)
    if not args.as_json: _reconfigure_stream(sys.stdout)
    try:
        report = verify_manuscript(args.input_path, cards_manifest=args.cards_manifest, local_index=args.local_index,
                                   zotero_cli=args.zotero_cli, skip_zotero=args.skip_zotero, online=args.online, timeout=args.timeout, out_path=args.out)
    except (GateInputError, OSError) as exc:
        if args.as_json: print(json.dumps({"ok": False, "error": str(exc), "error_type": type(exc).__name__}, ensure_ascii=True, indent=2))
        print(f"{'I/O ERROR' if isinstance(exc, OSError) else 'ERROR'}: {exc}", file=sys.stderr); return 2
    if args.as_json: print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        s = report["summary"]
        print(f"Citations: total={s['total']} local={s[VERIFIED_LOCAL]} online={s[VERIFIED_ONLINE]} mismatch={s[MISMATCH]} unverified_offline={s[UNVERIFIED_OFFLINE]} unverified_or_hallucinated={s[UNVERIFIED_OR_HALLUCINATED]} (zotero={report['zotero_status']})")
        if report.get("warning"): print(f"WARNING: {report['warning']}")
        for r in report["results"]:
            detail = "; ".join([*r["reasons"], *r["notes"]])
            print(f"[{r['status']}] {r['ref_id']} | doi={r['doi'] or '-'} | {r['title'] or '-'}" + (f" -> {detail}" if detail else ""))
    return 0 if report["ok"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
