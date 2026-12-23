#!/usr/bin/env python3
"""Structured reading card manifest, audit, and comparison matrix CLI."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse, csv, ctypes, io, json, os, re, tempfile

SCHEMA_VERSION, DEFAULT_MAX_BYTES = 1, 6144
MANIFEST_JSON_NAME, MANIFEST_MD_NAME = "_manifest.json", "_manifest.md"
FILE_ATTRIBUTE_REPARSE_POINT, INVALID_FILE_ATTRIBUTES = 0x0400, 0xFFFFFFFF

REQUIRED_CARD_FIELDS: tuple[str, ...] = (
    "paper_id", "group", "authors", "year", "venue", "target_object",
    "method_or_sensor", "quantitative_result", "ground_truth", "limitation", "evidence_anchor",
)
OPTIONAL_CARD_FIELDS: tuple[str, ...] = ("doi", "title", "source_md")
ALL_CARD_FIELDS = frozenset(REQUIRED_CARD_FIELDS) | frozenset(OPTIONAL_CARD_FIELDS)
MATRIX_COLUMNS: tuple[str, ...] = (
    "paper_id", "group", "title", "authors", "year", "venue", "target_object",
    "method_or_sensor", "quantitative_result", "ground_truth", "limitation", "evidence_anchor", "doi",
)
PAPER_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_BAD_WIN_SEG_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_CARD_LINE_RE = re.compile(r"^[ \t]*-\s+(?:\*\*([A-Za-z0-9_]+)\*\*|([A-Za-z0-9_]+))[ \t]*[:：] *(.*)$")
_PLACEHOLDER_RE = re.compile(r"^(?:todo|tbd|fixme|xxx|n/a|placeholder|pending|fill[\s_-]*in|待填|待补充|待完善|暂缺|[-–—−－─_.,;:/\\?!~·•…\s]+)$", re.IGNORECASE)
_ANGLE_PLACEHOLDER_RE = re.compile(r"^<[A-Za-z\u4e00-\u9fff_][^\r\n>]*>$")
_TAG_PLACEHOLDER_RE = re.compile(r"(?:<待填>|<todo>|<tbd>|<!--\s*todo\b)", re.IGNORECASE)
_PREFIX_PLACEHOLDER_RE = re.compile(r"^(?:todo|tbd|fixme)\s*[:：]", re.IGNORECASE)
_CSV_PM_DANGER_RE = re.compile(r"^[+-](?:.*[!=(@]|(?:\s*(?:cmd|powershell|mshta|hyperlink)\b))", re.IGNORECASE | re.DOTALL)
WIN_RESERVED_STEMS = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{p}{i}" for p in ("COM", "LPT") for i in (*range(1, 10), "\u00b9", "\u00b2", "\u00b3")}
)

if os.name == "nt":
    _GET_ATTRS = ctypes.WinDLL("kernel32", use_last_error=True).GetFileAttributesW
    _GET_ATTRS.argtypes, _GET_ATTRS.restype = [ctypes.c_wchar_p], ctypes.c_uint32
else:
    _GET_ATTRS = None

class PathSafetyError(ValueError):
    """Raised when an input/output path or manifest schema violates safety rules."""

def _reconfigure_stream(stream: object) -> None:
    if callable(reconf := getattr(stream, "reconfigure", None)):
        try: reconf(errors="backslashreplace")
        except (OSError, ValueError): pass

def reject_unsafe_path(path: str) -> None:
    if not isinstance(path, str) or not path.strip() or "\x00" in path:
        raise PathSafetyError(f"Empty or NUL path rejected: {path!r}")
    for cand in (path, os.path.abspath(path)):
        if cand.startswith(("\\\\", "//")) or os.path.splitdrive(cand)[0].startswith(("\\\\", "//")):
            raise PathSafetyError(f"UNC or device path rejected: {path}")
        tail = cand[2:] if re.match(r"^[A-Za-z]:", cand) else cand
        if ":" in tail:
            raise PathSafetyError(f"Colon or NTFS ADS path rejected: {path}")

def _strip_win_ext(path: str) -> str:
    if path.startswith("\\\\?\\"):
        rest = path[4:]
        if rest[:4].upper() == "UNC\\": return "\\\\" + rest[4:]
        if len(rest) >= 3 and rest[1:3] == ":\\": return rest
    return path

def norm_cmp(path: str) -> str:
    reject_unsafe_path(path)
    real_p = os.path.realpath(os.path.abspath(path))
    return os.path.normcase(_strip_win_ext(real_p)) if os.name == "nt" else real_p

def inspect_path(path: str) -> tuple[bool, bool]:
    """Return (exists, is_reparse_or_symlink) without following links."""
    if os.name == "nt" and _GET_ATTRS is not None:
        if (attrs := _GET_ATTRS(path)) == INVALID_FILE_ATTRIBUTES:
            if (err := ctypes.get_last_error()) in (2, 3): return False, bool(os.path.islink(path))
            raise PathSafetyError(f"GetFileAttributesW failed for {path} (winerr={err})")
        return True, bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT) or os.path.islink(path)
    return (os.path.islink(path) or os.path.lexists(path)), os.path.islink(path)

def check_ancestors_no_reparse(path: str) -> bool:
    reject_unsafe_path(path)
    cur = abs_p = os.path.abspath(path)
    chain, exists_leaf = [], False
    while cur:
        chain.append(cur)
        cur = "" if (parent := os.path.dirname(cur)) == cur else parent
    for item in reversed(chain):
        exists, is_rep = inspect_path(item)
        if is_rep: raise PathSafetyError(f"Reparse point or symlink rejected: {item}")
        if item == abs_p: exists_leaf = exists
    return exists_leaf

def is_safe_windows_segment(seg: str) -> bool:
    if not isinstance(seg, str) or not seg or seg in (".", "..") or seg.endswith((".", " ")) or _BAD_WIN_SEG_RE.search(seg):
        return False
    if seg.split(".", 1)[0].rstrip(" ").upper() in WIN_RESERVED_STEMS: return False
    isreserved = getattr(os.path, "isreserved", None)
    return not (callable(isreserved) and isreserved(seg))

def validate_paper_id(raw_id: object) -> str:
    if not isinstance(raw_id, str) or not PAPER_ID_RE.fullmatch(raw_id):
        raise PathSafetyError(f"Unsafe paper_id rejected: {raw_id!r}")
    if not is_safe_windows_segment(raw_id) or raw_id.casefold() == "_manifest":
        raise PathSafetyError(f"Reserved or unsafe paper_id rejected: {raw_id!r}")
    return raw_id

def validate_safe_relpath(rel: object, base_dir: str) -> str:
    if not isinstance(rel, str) or not rel or "\x00" in rel or "\\" in rel or rel.startswith("/") or rel.endswith("/"):
        raise PathSafetyError(f"Unsafe card_relpath rejected: {rel!r}")
    parts = rel.split("/")
    if ":" in parts[0] or any(not is_safe_windows_segment(seg) for seg in parts):
        raise PathSafetyError(f"Unsafe card_relpath segment rejected: {rel!r}")
    full_path = os.path.join(base_dir, *parts)
    if not norm_cmp(full_path).startswith(norm_cmp(base_dir) + os.sep):
        raise PathSafetyError(f"card_relpath escapes manifest directory: {rel!r}")
    check_ancestors_no_reparse(full_path)
    return full_path

def atomic_write_text(path: str, content: str) -> None:
    if check_ancestors_no_reparse(path) and os.path.isdir(path):
        raise PathSafetyError(f"Output path is a directory: {path}")
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp_rc_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content.replace("\r\n", "\n").replace("\r", "\n"))
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            try: os.unlink(tmp_path)
            except OSError: pass
        raise

def _read_json_file(path: str, label: str) -> object:
    if not check_ancestors_no_reparse(path) or not os.path.isfile(path):
        raise PathSafetyError(f"{label} does not exist or is not a regular file: {path}")
    with open(path, "rb") as fh: raw = fh.read()
    if b"\x00" in raw: raise PathSafetyError(f"{label} contains NUL byte: {path}")
    try: return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc: raise PathSafetyError(f"Invalid {label}: {exc}") from exc

def _norm_opt_str(item: dict[str, object], key: str) -> str:
    val = item.get(key)
    if val is None: return ""
    if key == "year" and type(val) is int: return str(val)
    if not isinstance(val, str): raise PathSafetyError(f"Field {key!r} must be a string")
    return val.strip(" ")

def _escape_md_cell(val: str) -> str:
    return val.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>").replace("|", "\\|")

def _sanitize_csv_cell(val: str) -> str:
    return ("'" + val) if val.startswith(("=", "@", "\t", "\r")) or _CSV_PM_DANGER_RE.match(val) else val

def is_placeholder(val: str) -> bool:
    s = val.strip()
    if not s or _ANGLE_PLACEHOLDER_RE.fullmatch(s): return True
    return bool(_PLACEHOLDER_RE.fullmatch(s) or _TAG_PLACEHOLDER_RE.search(s) or _PREFIX_PLACEHOLDER_RE.match(s))

def _collapse_ws(val: str) -> str:
    return re.sub(r"\s+", " ", val).strip()

def _render_card_skeleton(entry: dict[str, str]) -> str:
    lines = [f"# {entry['paper_id']} - {_collapse_ws(entry['title'])}", ""]
    for key in ("paper_id", "group", "title", "authors", "year", "venue", "doi", "source_md"):
        val = _collapse_ws(entry.get(key, ""))
        lines.append(f"- {key}: {'<待填>' if key in REQUIRED_CARD_FIELDS and not val else val}")
    lines.extend(f"- {k}: <待填>" for k in ("target_object", "method_or_sensor", "quantitative_result", "ground_truth", "limitation", "evidence_anchor"))
    return "\n".join(lines) + "\n"

def _render_manifest_md(papers: list[dict[str, str]]) -> str:
    cols = ("paper_id", "group", "title", "year", "card_relpath", "source_md")
    lines = ["# Reading Cards Manifest", "", f"- Total papers: {len(papers)}", "", "| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    lines.extend("| " + " | ".join(_escape_md_cell(p[k]) for k in cols) + " |" for p in papers)
    return "\n".join(lines) + "\n"

def cmd_init_manifest(input_path: str, cards_dir: str, *, scaffold: bool, force: bool) -> dict[str, object]:
    data = _read_json_file(input_path, "input papers JSON")
    if not isinstance(data, list) or not data:
        raise PathSafetyError("Input JSON must be a non-empty array of paper objects")
    if check_ancestors_no_reparse(cards_dir) and not os.path.isdir(cards_dir):
        raise PathSafetyError(f"cards-dir exists and is not a directory: {cards_dir}")
    seen_ids: dict[str, str] = {}
    papers: list[dict[str, str]] = []
    for idx, item in enumerate(data):
        if not isinstance(item, dict): raise PathSafetyError(f"papers[{idx}] must be an object")
        pid = validate_paper_id(item.get("paper_id"))
        if pid.casefold() in seen_ids:
            raise PathSafetyError(f"Case-insensitive paper_id collision: {seen_ids[pid.casefold()]} vs {pid}")
        seen_ids[pid.casefold()] = pid
        title, group = item.get("title"), item.get("group")
        if not isinstance(title, str) or not title.strip() or not isinstance(group, str) or not group.strip():
            raise PathSafetyError(f"papers[{idx}] requires non-empty 'title' and 'group'")
        papers.append({
            "paper_id": pid, "group": group.strip(), "title": title.strip(),
            "authors": _norm_opt_str(item, "authors"), "year": _norm_opt_str(item, "year"),
            "venue": _norm_opt_str(item, "venue"), "doi": _norm_opt_str(item, "doi"),
            "card_relpath": f"{pid}.md", "source_md": _norm_opt_str(item, "source_md"),
        })
    m_json, m_md = os.path.join(cards_dir, MANIFEST_JSON_NAME), os.path.join(cards_dir, MANIFEST_MD_NAME)
    check_ancestors_no_reparse(m_json); check_ancestors_no_reparse(m_md)
    card_paths = [os.path.join(cards_dir, p["card_relpath"]) for p in papers]
    if scaffold:
        for cp in card_paths: check_ancestors_no_reparse(cp)
    if norm_cmp(input_path) in {norm_cmp(p) for p in (m_json, m_md, *card_paths)}:
        raise PathSafetyError(f"Refusing to overwrite input file: {input_path}")
    atomic_write_text(m_json, json.dumps({"schema_version": SCHEMA_VERSION, "papers": papers}, ensure_ascii=False, indent=2) + "\n")
    atomic_write_text(m_md, _render_manifest_md(papers))
    created, skipped = [], []
    if scaffold:
        for p, cp in zip(papers, card_paths):
            if os.path.lexists(cp) and not force: skipped.append(p["card_relpath"])
            else: atomic_write_text(cp, _render_card_skeleton(p)); created.append(p["card_relpath"])
    return {"ok": True, "manifest_json": os.path.abspath(m_json), "manifest_md": os.path.abspath(m_md), "total_papers": len(papers), "created_cards": created, "skipped_cards": skipped}

def _parse_card_metadata(text: str) -> tuple[dict[str, str], list[str]]:
    meta, dup_keys = {}, []
    for line in text.lstrip("\ufeff").splitlines():
        if not (m := _CARD_LINE_RE.match(line)): continue
        key = m.group(1) or m.group(2)
        if key not in ALL_CARD_FIELDS: continue
        if key in meta: dup_keys.append(key)
        else: meta[key] = m.group(3).strip(" ")
    return meta, dup_keys

def audit_manifest(manifest_path: str, *, max_bytes: int = DEFAULT_MAX_BYTES) -> dict[str, object]:
    if max_bytes <= 0: raise PathSafetyError(f"--max-bytes must be positive, got {max_bytes}")
    data = _read_json_file(manifest_path, "manifest JSON")
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise PathSafetyError("Manifest must be a JSON object with schema_version == 1")
    papers = data.get("papers")
    if not isinstance(papers, list) or not papers:
        raise PathSafetyError("Manifest 'papers' must be a non-empty array")
    manifest_dir = os.path.dirname(os.path.abspath(manifest_path))
    seen_ids, seen_paths, validated = set(), set(), []
    for idx, entry in enumerate(papers):
        if not isinstance(entry, dict): raise PathSafetyError(f"Manifest papers[{idx}] must be an object")
        pid, group, rel = validate_paper_id(entry.get("paper_id")), entry.get("group"), entry.get("card_relpath")
        if not isinstance(group, str) or not group.strip():
            raise PathSafetyError(f"Manifest papers[{idx}] missing non-empty 'group'")
        card_path = validate_safe_relpath(rel, manifest_dir)
        rel_cf = str(rel).casefold()
        if pid.casefold() in seen_ids or rel_cf in seen_paths:
            raise PathSafetyError(f"Duplicate paper_id or card_relpath in manifest: {pid}")
        seen_ids.add(pid.casefold()); seen_paths.add(rel_cf); validated.append((entry, card_path))
    errors, warnings, group_counts, records = [], [], {}, []
    for entry, card_path in validated:
        pid, group, rel = str(entry["paper_id"]), str(entry["group"]).strip(), str(entry["card_relpath"])
        group_counts[group] = group_counts.get(group, 0) + 1
        if not os.path.isfile(card_path): errors.append(f"{pid}: missing card file {rel}"); continue
        with open(card_path, "rb") as fh: raw = fh.read()
        if b"\x00" in raw: errors.append(f"{pid}: card contains NUL byte ({rel})"); continue
        try: text = raw.decode("utf-8")
        except UnicodeDecodeError as exc: errors.append(f"{pid}: invalid UTF-8 in {rel}: {exc}"); continue
        if len(raw) > max_bytes:
            warnings.append(f"{pid}: card size {len(raw)} bytes exceeds max_bytes={max_bytes} ({rel})")
        meta, dup_keys = _parse_card_metadata(text)
        if dup_keys: errors.append(f"{pid}: duplicate field(s) {', '.join(sorted(set(dup_keys)))} in {rel}")
        if bad_fields := [f for f in REQUIRED_CARD_FIELDS if f not in meta or is_placeholder(meta[f])]:
            errors.append(f"{pid}: missing or placeholder required field(s): {', '.join(bad_fields)}")
        if "paper_id" in meta and meta["paper_id"] != pid:
            errors.append(f"{pid}: card paper_id {meta['paper_id']!r} != manifest {pid!r}")
        if "group" in meta and meta["group"] != group:
            errors.append(f"{pid}: card group {meta['group']!r} != manifest {group!r}")
        records.append({"entry": entry, "card_path": card_path, "meta": meta, "bytes": len(raw)})
    assert sum(group_counts.values()) == len(validated)
    return {"ok": not errors, "manifest": os.path.abspath(manifest_path), "total_papers": len(validated), "checked_cards": len(records), "group_counts": group_counts, "errors": errors, "warnings": warnings, "records": records}

def cmd_matrix(manifest_path: str, out_md: str, out_csv: str | None, *, max_bytes: int) -> dict[str, object]:
    for out_p in (out_md, out_csv) if out_csv else (out_md,):
        if check_ancestors_no_reparse(out_p) and os.path.isdir(out_p):
            raise PathSafetyError(f"Output path is a directory: {out_p}")
    if out_csv and norm_cmp(out_md) == norm_cmp(out_csv):
        raise PathSafetyError("--out-md and --out-csv must not point to the same path")
    audit = audit_manifest(manifest_path, max_bytes=max_bytes)
    manifest_md = os.path.join(os.path.dirname(os.path.abspath(manifest_path)), MANIFEST_MD_NAME)
    protected = {norm_cmp(manifest_path), norm_cmp(manifest_md)} | {norm_cmp(str(r["card_path"])) for r in audit["records"]}
    for out_p in (out_md, out_csv) if out_csv else (out_md,):
        if norm_cmp(out_p) in protected:
            raise PathSafetyError(f"Refusing to overwrite manifest or card file: {out_p}")
    if not audit["ok"]:
        return {**{k: v for k, v in audit.items() if k != "records"}, "out_md": None, "out_csv": None}
    rows = [{c: r["meta"].get(c) or str(r["entry"].get(c) or "") for c in MATRIX_COLUMNS} for r in audit["records"]]
    group_counts: dict[str, int] = audit["group_counts"]  # type: ignore[assignment]
    md_lines = ["# Literature Comparison Matrix", "", f"- Total papers: {audit['total_papers']}"]
    md_lines.extend(f"- {grp}: {cnt}" for grp, cnt in group_counts.items())
    md_lines.extend(["", "| " + " | ".join(MATRIX_COLUMNS) + " |", "| " + " | ".join("---" for _ in MATRIX_COLUMNS) + " |"])
    md_lines.extend("| " + " | ".join(_escape_md_cell(r[c]) for c in MATRIX_COLUMNS) + " |" for r in rows)
    atomic_write_text(out_md, "\n".join(md_lines) + "\n")
    if out_csv:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(MATRIX_COLUMNS)
        writer.writerows([_sanitize_csv_cell(r[c]) for c in MATRIX_COLUMNS] for r in rows)
        atomic_write_text(out_csv, buf.getvalue())
    return {"ok": True, "manifest": audit["manifest"], "total_papers": audit["total_papers"], "group_counts": group_counts, "warnings": audit["warnings"], "out_md": os.path.abspath(out_md), "out_csv": os.path.abspath(out_csv) if out_csv else None}

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Structured reading cards manifest, audit, and matrix CLI.")
    sub = p.add_subparsers(dest="cmd", required=True)
    specs = (
        ("init-manifest", "Create _manifest.json/_manifest.md and optional card scaffolds.",
         (("--input", {"required": True}), ("--cards-dir", {"required": True}),
          ("--scaffold", {"action": "store_true"}), ("--force", {"action": "store_true"}), ("--json", {"action": "store_true", "dest": "as_json"}))),
        ("audit", "Audit manifest-registered reading cards 1:1.",
         (("--manifest", {"required": True}), ("--max-bytes", {"type": int, "default": DEFAULT_MAX_BYTES}), ("--json", {"action": "store_true", "dest": "as_json"}))),
        ("matrix", "Run strict audit then export Markdown and optional CSV matrix.",
         (("--manifest", {"required": True}), ("--out-md", {"required": True}), ("--out-csv", {"default": None}),
          ("--max-bytes", {"type": int, "default": DEFAULT_MAX_BYTES}), ("--json", {"action": "store_true", "dest": "as_json"}))),
    )
    for name, help_txt, opts in specs:
        sp = sub.add_parser(name, help=help_txt)
        for arg, kw in opts: sp.add_argument(arg, **kw)
    return p

def main(argv: list[str] | None = None) -> int:
    _reconfigure_stream(sys.stderr)
    args = _build_parser().parse_args(argv)
    if not args.as_json: _reconfigure_stream(sys.stdout)
    try:
        if args.cmd == "init-manifest":
            res = cmd_init_manifest(args.input, args.cards_dir, scaffold=args.scaffold, force=args.force)
        elif args.cmd == "audit":
            res = {k: v for k, v in audit_manifest(args.manifest, max_bytes=args.max_bytes).items() if k != "records"}
        else:
            res = cmd_matrix(args.manifest, args.out_md, args.out_csv, max_bytes=args.max_bytes)
    except (PathSafetyError, OSError) as exc:
        if args.as_json: print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True, indent=2))
        if not args.as_json or isinstance(exc, OSError):
            print(f"{'I/O ERROR' if isinstance(exc, OSError) else 'PATH/SCHEMA ERROR'}: {exc}", file=sys.stderr)
        return 2
    if args.as_json: print(json.dumps(res, ensure_ascii=True, indent=2))
    else:
        print(f"OK: {res.get('total_papers', 0)} paper(s)" if res["ok"] else "AUDIT FAILED")
        for w in res.get("warnings", []): print(f"WARN: {w}", file=sys.stderr)
        for e in res.get("errors", []): print(f"ERR: {e}", file=sys.stderr)
    return 0 if res["ok"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
