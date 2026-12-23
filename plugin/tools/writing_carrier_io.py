#!/usr/bin/env python3
"""Read-only carrier I/O, bounded OOXML stream/Expat precheck, and non-prose masking."""

from __future__ import annotations
import importlib.util, json, os, re, struct, sys, tempfile, xml.etree.ElementTree as ET, xml.parsers.expat as expat, zipfile, zlib

sys.dont_write_bytecode = True

PROSE_EXTS = (".md", ".qmd", ".rmd", ".txt", ".rst", ".tex", ".docx")
SUPP_EXTS = (*PROSE_EXTS, ".xlsx")
W_NS, M_NS, S_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main", "http://schemas.openxmlformats.org/officeDocument/2006/math", "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
MAX_ARCHIVE_BYTES, MAX_ENTRY_BYTES, MAX_ZIP_ENTRIES, MAX_TEXT_CHARS = 64 * 1024 * 1024, 16 * 1024 * 1024, 2000, 4_000_000
YEAR_PAT = r"(?:18|19|20)\d{2}[a-z]?"
YEARS_PAT = rf"{YEAR_PAT}(?:\s*[,，]\s*(?:{YEAR_PAT}|[a-z]\b))*"
EN_AUTH_RE = re.compile(rf"\b([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'\-]+(?:\s+(?:and|&)\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'\-]+|\s+et\s+al\.)?)(?:\s*,|\s*[（(])\s*({YEARS_PAT})")
ZH_PAREN_ITEM_RE = re.compile(rf"^\s*(?:见|参见|如)?([\u4e00-\u9fff]{{2,4}}(?:等|(?:和|与|、)[\u4e00-\u9fff]{{2,4}})?)\s*[,，]\s*({YEARS_PAT})\s*$")
DISPLAY_RE = re.compile(r"(?<![A-Za-z])(?P<prefix>(?:Extended\s+Data\s+|Supplementary\s+)?(?:Fig(?:ure)?s?\.?|Tables?|Eq(?:uation)?s?\.?)|附图|附表|附录|图|表|式)\s*[（(]?(?P<id>[Ss]?\d+)(?P<subp>[a-l]|\([a-l](?:[–\-][a-l])?\))?[）)]?(?![A-Za-z0-9])", re.I)
URL_RE = re.compile(r"https?://[^\s<>()]+(?:\([^\s<>()]*\)[^\s<>()]*)*")
TEX_VERBATIM_RE = re.compile(r"(?s)\\begin\{(verbatim\*?|lstlisting|minted)\}.*?\\end\{\1\}")
HTML_T6_RE = re.compile(r"^[ ]{0,3}</?(?:address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|ol|optgroup|option|p|param|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul)(?:[ \t>]|/>|$)", re.I)
HTML_T7_RE = re.compile(r"^[ ]{0,3}(?:<[A-Za-z][A-Za-z0-9-]*(?:[ \t]+[A-Za-z_:][A-Za-z0-9_.:-]*(?:[ \t]*=[ \t]*(?:[^ \t\r\n\"'=<>`]+|'[^']*'|\"[^\"]*\"))?)*[ \t]*/?>|</[A-Za-z][A-Za-z0-9-]*[ \t]*>)[ \t]*$")
HTML_RULES: tuple[tuple[re.Pattern[str], re.Pattern[str] | str, bool], ...] = (
    (re.compile(r"^[ ]{0,3}<(?:pre|script|style|textarea)(?:[ \t>]|$)", re.I), re.compile(r"</(?:pre|script|style|textarea)>", re.I), True),
    (re.compile(r"^[ ]{0,3}<!--"), re.compile(r"-->"), True), (re.compile(r"^[ ]{0,3}<\?"), re.compile(r"\?>"), True),
    (re.compile(r"^[ ]{0,3}<![A-Za-z]"), re.compile(r">"), True), (re.compile(r"^[ ]{0,3}<!\[CDATA\["), re.compile(r"\]\]>"), True),
    (HTML_T6_RE, "BL", True), (HTML_T7_RE, "BL", False),
)
STD_PAREN_EXACT = frozenset({"I", "II", "III", "IV", "V", "VI", "vol%", "area%", "wt%", "mol%", "at%", "SD", "SE", "CI", "IQR", "RMSE", "MAE", "p < 0.05", "p < 0.01", "p < 0.001"})

def _step_stack(raw_ln: str, stack: list[tuple[str, int, str]]) -> tuple[str, int, bool, str]:
    s, pos = raw_ln.expandtabs(4), 0
    for k, (kind, w, dlm) in enumerate(stack):
        sub = s[pos:]
        if kind == "bq":
            if not (mb := re.match(r"^[ ]{0,3}>[ ]?", sub)): return s[pos:], k, True, ""
            pos += mb.end()
        elif not sub.strip(" \t"): pos = len(s)
        elif len(sub) - len(sub.lstrip(" ")) >= w: pos += w
        else: return s[pos:], k, True, dlm
    return s[pos:], len(stack), False, ""

def _next_lref_sub(lines: list[str], j: int, stack: list[tuple[str, int, str]]) -> str | None:
    if j >= len(lines): return None
    rest, k, broke, _ = _step_stack(lines[j], stack)
    if broke or k != len(stack) or not rest.strip(" \t") or re.match(r"^[ ]{0,3}(?:(?:=+|-+)[ \t]*$|>|#{1,6}(?:[ \t]+|$)|([-*_])(?:[ \t]*\1){2,}[ \t]*$)", rest): return None
    if ((mf := re.match(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$", rest)) and not (mf.group(1)[0] == "`" and "`" in mf.group(2))) or any(ci and st.match(rest) for st, _, ci in HTML_RULES): return None
    if (ml := re.match(r"^([ ]{0,3})([-*+]|\d{1,9}[.)])(?:([ ]+)|$)", rest)) and ml.group(3) and rest[ml.end():].strip(" \t") and (ml.group(2)[-1] in "-*+" or ml.group(2) in {"1.", "1)"}): return None
    return rest

def _scan_lref_title(lines: list[str], cur: int, stack: list[tuple[str, int, str]], t_src: str) -> int:
    if not (s := t_src.lstrip(" \t")) or s[0] not in "\"'(": return -1
    q, cq, buf, c_ln = s[0], (")" if s[0] == "(" else s[0]), s[1:], cur
    while True:
        i = 0
        while i < len(buf):
            if buf[i] == "\\" and i + 1 < len(buf): i += 2; continue
            if q == "(" and buf[i] == "(": return -1
            if buf[i] == cq: return c_ln if not buf[i + 1:].strip(" \t") else -1
            i += 1
        if (ns := _next_lref_sub(lines, c_ln + 1, stack)) is None: return -1
        c_ln += 1; buf = ns

def _lref_end_line(lines: list[str], i0: int, stack: list[tuple[str, int, str]], rest0: str) -> int:
    if not re.match(r"^[ ]{0,3}\[", rest0): return 0
    buf, cur = rest0.lstrip(" ")[1:], i0
    while not (m_lbl := re.match(r"^((?:[^\[\]\\]|\\[^\r\n]|\\(?=[\r\n]))*)\]:(.*)$", buf, re.S)):
        if any(c in "[]" for c in re.sub(r"\\.", "", buf)) or len(buf) > 999 or (ns := _next_lref_sub(lines, cur + 1, stack)) is None: return 0
        cur += 1; buf += "\n" + ns
    if not m_lbl.group(1).strip(" \t\r\n") or len(m_lbl.group(1)) > 999: return 0
    if not (d_src := m_lbl.group(2).lstrip(" \t")):
        if (ns := _next_lref_sub(lines, cur + 1, stack)) is None: return 0
        cur += 1; d_src = ns.lstrip(" \t")
    if d_src.startswith("<"):
        if not (md := re.match(r"^<(?:[^<>\\\r\n]|\\[^\r\n])*>(.*)$", d_src)): return 0
        rem = md.group(1)
    else:
        if not (md := re.match(r"^([^ \x00-\x1f\x7f]+)(.*)$", d_src)): return 0
        dest, rem, i, depth = md.group(1), md.group(2), 0, 0
        while i < len(dest):
            if dest[i] == "\\" and i + 1 < len(dest): i += 2; continue
            if dest[i] in "()" and not (0 <= (depth := depth + (1 if dest[i] == "(" else -1)) <= 32): return 0
            i += 1
        if depth != 0: return 0
    if rem.strip(" \t"): return (te + 1) if (rem[:1] in " \t" and (te := _scan_lref_title(lines, cur, stack, rem)) >= cur) else 0
    return (te + 1) if ((ns := _next_lref_sub(lines, cur + 1, stack)) is not None and (te := _scan_lref_title(lines, cur + 1, stack, ns)) >= cur + 1) else (cur + 1)

def scan_md_blocks(lines: list[str], is_tex: bool = False) -> tuple[set[int], set[int]]:
    fenced, non_hdr = set(), set()
    if is_tex:
        for fm in TEX_VERBATIM_RE.finditer(raw := "\n".join(lines)): fenced.update(range(raw.count("\n", 0, fm.start()) + 1, raw.count("\n", 0, fm.end()) + 2))
        return fenced, set(fenced)
    stack, open_ch, open_len, f_depth, html_end, h_depth, lref_end, in_para = [], "", 0, 0, None, 0, 0, False
    for idx, raw_ln in enumerate(lines, start=1):
        orig_stack, was_para, entered = list(stack), in_para, False
        rest, k, broke, popped_dlm = _step_stack(raw_ln, stack)
        if broke:
            stack = stack[:k]
            if open_ch and f_depth > k: open_ch, open_len, in_para = "", 0, False
            if html_end is not None and h_depth > k: html_end, in_para = None, False
        if idx <= lref_end: non_hdr.add(idx); in_para = False; continue
        if open_ch:
            fenced.add(idx); (open_ch := "") if re.match(rf"^[ ]{{0,3}}{re.escape(open_ch)}{{{open_len},}}[ \t]*$", rest) else None; continue
        if html_end is not None:
            if html_end == "BL" and not rest.strip(" \t"): html_end = None
            else:
                non_hdr.add(idx); html_end = None if (isinstance(html_end, re.Pattern) and html_end.search(rest)) else html_end
            in_para = False; continue
        if not rest.strip(" \t") or (in_para and not broke and re.match(r"^[ ]{0,3}(?:=+|-+)[ \t]*$", rest)): in_para = False; continue
        while True:
            if (mb := re.match(r"^[ ]{0,3}>[ ]?", rest)): stack.append(("bq", 0, "")); rest, popped_dlm, in_para, entered = rest[mb.end():], "", False, True
            elif not re.match(r"^[ ]{0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$", rest) and (ml := re.match(r"^([ ]{0,3})([-*+]|\d{1,9}[.)])(?:([ ]+)|$)", rest)):
                pre, mk_s, sp_s, tail = len(ml.group(1)), ml.group(2), ml.group(3) or "", rest[ml.end():]
                dlm, non_emp = mk_s[-1], bool(sp_s and tail.strip(" \t"))
                if in_para and dlm != popped_dlm and not (non_emp and (dlm in "-*+" or mk_s in {"1.", "1)"})): break
                w = pre + len(mk_s) + (1 if (not non_emp or len(sp_s) >= 5) else len(sp_s))
                stack.append(("list", w, dlm)); rest, popped_dlm, in_para, entered = ("" if not non_emp else rest[w:]), "", False, True
            else: break
        if not rest.strip(" \t"): in_para = False; continue
        if (mf := re.match(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$", rest)) and not (mf.group(1)[0] == "`" and "`" in mf.group(2)):
            open_ch, open_len, f_depth, in_para = mf.group(1)[0], len(mf.group(1)), len(stack), False; fenced.add(idx); continue
        if (hm := next(((ec, st) for st, ec, ci in HTML_RULES if (ci or not in_para) and st.match(rest)), None)) is not None:
            non_hdr.add(idx); html_end, h_depth, in_para = (None if (isinstance(hm[0], re.Pattern) and hm[0].search(rest)) else hm[0]), len(stack), False; continue
        if re.match(r"^[ ]{0,3}(?:#{1,6}(?:[ \t]+|$)|([-*_])(?:[ \t]*\1){2,}[ \t]*$)", rest): in_para = False
        elif not in_para and len(rest) - len(rest.lstrip(" ")) >= 4: non_hdr.add(idx); in_para = False
        elif not in_para and (le := _lref_end_line(lines, idx - 1, stack, rest)): lref_end, in_para = le, False; non_hdr.add(idx)
        else:
            if was_para and broke and not entered: stack = orig_stack
            in_para = True
    return fenced, fenced | non_hdr
def find_fenced_lines(lines: list[str], is_tex: bool = False) -> set[int]: return scan_md_blocks(lines, is_tex=is_tex)[0]
class StyleInputError(Exception): """Invalid CLI flags, unsafe path/reparse point, or malformed input file (exit 2)."""
def _load_sibling(name: str):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.py")
    if (ex := sys.modules.get(name)) is not None and os.path.normcase(os.path.abspath(getattr(ex, "__file__", "") or "")) == os.path.normcase(path): return ex
    if (spec := importlib.util.spec_from_file_location(name, path)) is None or spec.loader is None: raise ImportError(f"Cannot load sibling {name}.py")
    mod = importlib.util.module_from_spec(spec); sys.modules[name] = mod; spec.loader.exec_module(mod); return mod
_archive, _inputs = _load_sibling("mineru_archive"), _load_sibling("mineru_inputs")
def norm_real(path: str) -> str: return os.path.normcase(os.path.realpath(os.path.abspath(path)))

def check_no_reparse(path: str, label: str) -> bool:
    if not isinstance(path, str) or not path.strip() or "\x00" in path: raise StyleInputError(f"Empty or NUL {label} path rejected")
    try: return _archive.check_ancestors_no_reparse(path)
    except _archive.ArchiveError as exc: raise StyleInputError(f"Unsafe {label} path: {exc.message}") from exc
def check_safe_file(path: str, label: str, exts: tuple[str, ...] = PROSE_EXTS) -> str:
    if not check_no_reparse(path, label) or not os.path.isfile(path): raise StyleInputError(f"Missing or non-file {label}: {path}")
    if exts and os.path.splitext(abs_p := os.path.abspath(path))[1].lower() not in exts: raise StyleInputError(f"Unsupported {label} extension: {path}")
    return os.path.abspath(path)

def validate_out_path(out_path: str, protected: set[str], label: str = "--out") -> str:
    if check_no_reparse(out_path, label) and os.path.isdir(out_path): raise StyleInputError(f"{label} points to an existing directory: {out_path}")
    if norm_real(abs_out := os.path.abspath(out_path)) in protected: raise StyleInputError(f"Refusing to overwrite protected input file via {label}: {out_path}")
    if not check_no_reparse(parent := os.path.dirname(abs_out) or ".", f"{label} parent") or not os.path.isdir(parent): raise StyleInputError(f"Missing parent: {parent}")
    return abs_out

def write_atomic_lf(abs_out: str, content: str) -> None:
    fd, tmp_p = tempfile.mkstemp(prefix=".ars_style_", suffix=".tmp", dir=os.path.dirname(abs_out) or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh: fh.write(content.replace("\r\n", "\n").replace("\r", "\n"))
        os.replace(tmp_p, abs_out)
    except Exception:
        try: os.remove(tmp_p)
        except OSError: pass
        raise

def parse_strict_json(path: str, label: str) -> dict[str, object]:
    if os.path.getsize(abs_p := check_safe_file(path, label, exts=(".json",))) > MAX_ENTRY_BYTES: raise StyleInputError(f"{label} JSON exceeds size limit: {path}")
    def _no_dup(pairs: list[tuple[str, object]]) -> dict[str, object]:
        obj: dict[str, object] = {}
        for k, v in pairs:
            if k in obj: raise ValueError(f"Duplicate JSON key: {k}")
            obj[k] = v
        return obj
    try:
        with open(abs_p, "r", encoding="utf-8") as fh:
            data = json.loads(fh.read(), object_pairs_hook=_no_dup, parse_constant=lambda v: (_ for _ in ()).throw(ValueError(f"Non-standard JSON constant: {v}")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc: raise StyleInputError(f"Invalid {label} JSON ({path}): {exc}") from exc
    if not isinstance(data, dict): raise StyleInputError(f"{label} top-level must be a JSON object: {path}")
    return data
def _read_member_bounded(zf: zipfile.ZipFile, raw_fh, file_len: int, member: str, budget: list[int]) -> bytes:
    info, cap = zf.getinfo(member), min(MAX_ENTRY_BYTES, budget[0])
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or (info.flag_bits & 0x1): raise StyleInputError(f"Unsupported ZIP entry: {member}")
    if info.file_size > cap or info.compress_size > MAX_ENTRY_BYTES or info.header_offset + 30 > file_len: raise StyleInputError(f"OOXML member exceeds limit: {member}")
    raw_fh.seek(info.header_offset); lfh = raw_fh.read(30)
    if len(lfh) != 30 or lfh[:4] != b"PK\x03\x04": raise StyleInputError(f"Corrupted ZIP local header: {member}")
    fn_len, ex_len = struct.unpack_from("<HH", lfh, 26)
    if (data_pos := info.header_offset + 30 + fn_len + ex_len) + info.compress_size > file_len: raise StyleInputError(f"Truncated ZIP payload: {member}")
    raw_fh.seek(data_pos); rem_c, chunks, out_len = info.compress_size, [], 0
    decomp = zlib.decompressobj(-15) if info.compress_type == zipfile.ZIP_DEFLATED else None
    while rem_c > 0:
        if not (buf := raw_fh.read(min(16384, rem_c))): raise StyleInputError(f"Unexpected EOF in ZIP member: {member}")
        rem_c -= len(buf)
        if decomp is None:
            if (out_len := out_len + len(buf)) > cap: raise StyleInputError(f"Stored OOXML member exceeds budget: {member}")
            chunks.append(buf)
        else:
            part = decomp.decompress(buf, cap - out_len + 1); out_len += len(part)
            if out_len > cap or decomp.unconsumed_tail: raise StyleInputError(f"Deflated OOXML member exceeds budget: {member}")
            if part: chunks.append(part)
    if decomp is not None:
        tail = decomp.flush(cap - out_len + 1); out_len += len(tail)
        if out_len > cap or not decomp.eof or decomp.unused_data: raise StyleInputError(f"Invalid deflate stream end: {member}")
        if tail: chunks.append(tail)
    if len(raw := b"".join(chunks)) != info.file_size or (zlib.crc32(raw) & 0xFFFFFFFF) != info.CRC: raise StyleInputError(f"ZIP size/CRC mismatch: {member}")
    budget[0] -= len(raw); return raw

def _parse_xml_no_dtd(raw: bytes, member: str) -> ET.Element:
    chk = expat.ParserCreate()
    def _reject(*_a: object) -> None: raise StyleInputError(f"XML DTD/ENTITY declaration rejected in {member}")
    chk.StartDoctypeDeclHandler = chk.EntityDeclHandler = _reject
    try: chk.Parse(raw, True)
    except expat.ExpatError as exc: raise StyleInputError(f"Malformed XML in {member}: {exc}") from exc
    return ET.fromstring(raw)

def _walk_docx_p(p_el: ET.Element) -> tuple[str, str]:
    pst = ppr.find(f"{{{W_NS}}}pStyle") if (ppr := p_el.find(f"{{{W_NS}}}pPr")) is not None else None
    style_val, parts, skip = (pst.attrib.get(f"{{{W_NS}}}val", "") if pst is not None else ""), [], {f"{{{W_NS}}}{t}" for t in ("del", "delText", "instrText", "fldData", "proofErr", "pPr", "rPr")}
    def _walk(node: ET.Element) -> None:
        if node.tag in skip: return
        if node.tag in {f"{{{M_NS}}}oMath", f"{{{M_NS}}}oMathPara"}: parts.append(" $MATH$ ")
        elif node.tag == f"{{{W_NS}}}t": parts.append(node.text or "")
        elif node.tag in {f"{{{W_NS}}}tab", f"{{{W_NS}}}br", f"{{{W_NS}}}cr"}: parts.append(" ")
        else:
            for ch in node: _walk(ch)
    _walk(p_el); return re.sub(r"[ \t]+", " ", "".join(parts)).strip(), style_val

def _extract_ooxml_authors(zf: zipfile.ZipFile, raw_fh, flen: int, names: set[str], budget: list[int]) -> list[str]:
    au = [f"{e.tag.split('}')[-1].lower()}={(e.text or '').strip()}" for e in (_parse_xml_no_dtd(_read_member_bounded(zf, raw_fh, flen, "docProps/core.xml", budget), "docProps/core.xml") if "docProps/core.xml" in names else ()) if e.tag.split("}")[-1].lower() in {"creator", "lastmodifiedby"} and (e.text or "").strip()]
    if "word/comments.xml" in names:
        au += [f"comment_author={v}" for c in _parse_xml_no_dtd(_read_member_bounded(zf, raw_fh, flen, "word/comments.xml", budget), "word/comments.xml").iter(f"{{{W_NS}}}comment") if (v := c.attrib.get(f"{{{W_NS}}}author", "").strip())]
    return sorted(set(au))

def read_carrier(path: str, label: str = "input", exts: tuple[str, ...] = PROSE_EXTS, max_chars: int = MAX_TEXT_CHARS) -> dict[str, object]:
    abs_p, ext = check_safe_file(path, label, exts=exts), os.path.splitext(path)[1].lower()
    try:
        if (fsize := os.path.getsize(abs_p)) > MAX_ARCHIVE_BYTES: raise StyleInputError(f"{label} exceeds {MAX_ARCHIVE_BYTES} bytes: {path}")
        if ext in {".docx", ".xlsx"}:
            if (pre := _inputs.precheck_zip_eocd(abs_p, MAX_ZIP_ENTRIES)) is not None: raise StyleInputError(f"Invalid OOXML archive ({pre[0]}): {pre[1]}")
            budget, blocks, char_used = [MAX_ARCHIVE_BYTES], [], 0
            def _push(piece: str) -> None:
                nonlocal char_used
                if (char_used := char_used + len(piece) + 2) > max_chars: raise StyleInputError(f"Expanded OOXML text exceeds {max_chars} chars budget: {path}")
                blocks.append(piece)
            with open(abs_p, "rb") as raw_fh, zipfile.ZipFile(abs_p, "r") as zf:
                names, authors = set(zf.namelist()), []
                authors = _extract_ooxml_authors(zf, raw_fh, fsize, names, budget)
                if ext == ".docx":
                    if "word/document.xml" not in names: raise StyleInputError("Invalid .docx: missing word/document.xml")
                    body = _parse_xml_no_dtd(_read_member_bounded(zf, raw_fh, fsize, "word/document.xml", budget), "word/document.xml").find(f"{{{W_NS}}}body")
                    for child in (body if body is not None else ()):
                        if child.tag == f"{{{W_NS}}}p":
                            if not (txt := (tp := _walk_docx_p(child))[0]): continue
                            st = tp[1].lower()
                            if (mh := re.match(r"(?:heading|标题)\s*([1-6])$", st)): txt = f"{'#' * int(mh.group(1))} {txt}"
                            elif st == "title" and not txt.startswith("#"): txt = f"# {txt}"
                            elif _classify_heading(txt) != "body" and len(txt.split()) <= 6: txt = f"## {txt.rstrip(':：')}"
                            _push(txt)
                        elif child.tag == f"{{{W_NS}}}tbl":
                            rows = ["| " + " | ".join(cells) + " |" for tr in child.findall(f"{{{W_NS}}}tr") if (cells := [" ".join(_walk_docx_p(p)[0] for p in tc.findall(f"{{{W_NS}}}p")).strip().replace("|", "/") for tc in tr.findall(f"{{{W_NS}}}tc")])]
                            if len(rows) >= 2: rows.insert(1, "| " + " | ".join("---" for _ in rows[0].split("|")[1:-1]) + " |")
                            if rows: _push("\n".join(rows))
                    return {"path": abs_p, "ext": ext, "is_tex": False, "text": "\n\n".join(blocks), "ooxml_authors": authors, "sheets": []}
                if "xl/workbook.xml" not in names: raise StyleInputError("Invalid .xlsx: missing xl/workbook.xml")
                wb = _parse_xml_no_dtd(_read_member_bounded(zf, raw_fh, fsize, "xl/workbook.xml", budget), "xl/workbook.xml")
                sheets = [el.attrib.get("name", "") for el in wb.iter(f"{{{S_NS}}}sheet") if el.attrib.get("name")]
                sheet_headers = list(sheets)
                for sh in sheets: _push(sh)
                shared = ["".join(si.itertext()) for si in _parse_xml_no_dtd(_read_member_bounded(zf, raw_fh, fsize, "xl/sharedStrings.xml", budget), "xl/sharedStrings.xml").findall(f"{{{S_NS}}}si")] if "xl/sharedStrings.xml" in names else []
                for member in sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")):
                    ws_root = _parse_xml_no_dtd(_read_member_bounded(zf, raw_fh, fsize, member, budget), member)
                    for r_idx, row_el in enumerate(ws_root.iter(f"{{{S_NS}}}row")):
                        is_hdr_row = (row_el.attrib.get("r") in {None, "1", "2"}) and r_idx < 2
                        for c_el in row_el.findall(f"{{{S_NS}}}c"):
                            ctype, v_el, val = c_el.attrib.get("t", ""), c_el.find(f"{{{S_NS}}}v"), ""
                            if ctype == "s" and v_el is not None and (v_el.text or "").isdigit() and 0 <= int(v_el.text) < len(shared): val = shared[int(v_el.text)]
                            elif ctype == "inlineStr": val = "".join(c_el.itertext())
                            elif v_el is not None and v_el.text: val = v_el.text
                            if val: _push(val); (sheet_headers.append(val.strip()) if is_hdr_row else None)
                return {"path": abs_p, "ext": ext, "is_tex": False, "text": "\n".join(blocks), "ooxml_authors": authors, "sheets": sheets, "sheet_headers": sheet_headers}
        with open(abs_p, "r", encoding="utf-8") as fh: raw = fh.read().replace("\r\n", "\n").replace("\r", "\n")
        if len(raw) > max_chars: raise StyleInputError(f"Text carrier exceeds {max_chars} chars budget: {path}")
        return {"path": abs_p, "ext": ext, "is_tex": ext == ".tex", "text": raw[1:] if raw.startswith("\ufeff") else raw, "ooxml_authors": [], "sheets": []}
    except StyleInputError: raise
    except (OSError, UnicodeDecodeError, zipfile.BadZipFile, zlib.error, ET.ParseError, KeyError, struct.error) as exc: raise StyleInputError(f"Failed to read {label} ({path}): {exc}") from exc

def blank_preserve_nl(text: str, pattern: re.Pattern[str]) -> str: return pattern.sub(lambda m: "".join("\n" if ch == "\n" else " " for ch in m.group(0)), text)

def _classify_heading(title: str) -> str:
    clean = re.sub(r"^(?:[0-9]+(?:\.[0-9]+)*\.?|[IVX]+\.|第[一二三四五六七八九十0-9]+[章节]|[一二三四五六七八九十]+[、.])\s*", "", title.strip()).strip(":：. ").lower()
    if re.search(r"\b(?:limitations?|methodological\s+scope|measurement\s+boundaries|shortcomings)\b|局限|不足之处|测量边界", clean): return "limitation_wall"
    for role, pat in (
        ("references", r"^(?:references|bibliography|参考文献)$"), ("abstract", r"^(?:abstract|摘要)$"),
        ("introduction", r"^(?:introduction|background|related\s+work|引言|绪论|前言|研究背景)$"),
        ("methods", r"^(?:(?:materials?\s+and\s+|online\s+|experimental\s+)?methods?|methodology|experimental|材料与方法|研究方法|实验方法|方法)$"),
        ("results", r"^(?:results?(?:\s+(?:and|&)\s+discussion)?|结果(?:与(?:讨论|分析))?)$"), ("discussion", r"^(?:discussion|讨论)$"),
        ("conclusion", r"^(?:conclusions?|summary|结论|结语)$"),
        ("declarations", r"^(?:acknowledg(?:e)?ments?|funding|data\s+availability|code\s+availability|competing\s+interests?|conflicts?\s+of\s+interest|credit|author\s+contributions?|致谢|利益冲突|数据可用性|作者贡献|基金(?:资助|项目)?)$"),
    ):
        if re.match(pat, clean): return role
    return "body"

def split_sections_and_mask(raw_text: str, is_tex: bool = False) -> dict[str, object]:
    lines = raw_text.split("\n")
    (fenced_lines, non_hdr_lines), headings, rst_underline_lines = scan_md_blocks(lines, is_tex=is_tex), [], set()
    for idx, ln in enumerate(lines):
        if (ln_no := idx + 1) in non_hdr_lines or not (s := ln.strip()): continue
        ind = len(ln.expandtabs(4)) - len(ln.expandtabs(4).lstrip(" "))
        if is_tex:
            if (m := re.match(r"^\\((?:sub)*section)\*?(?:\[[^\]]*\])?\{([^}]*)\}", s)):
                headings.append({"line": ln_no, "level": 2 + m.group(1).count("sub"), "title": m.group(2).strip(), "role": _classify_heading(m.group(2))})
        elif (m := re.match(r"^[ ]{0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$", ln)):
            headings.append({"line": ln_no, "level": len(m.group(1)), "title": m.group(2).strip(), "role": _classify_heading(m.group(2))})
        elif ind <= 3 and idx + 1 < len(lines) and (idx + 2) not in non_hdr_lines and re.fullmatch(r"([=\-~^\"`#*+])\1{2,}", lines[idx + 1].strip()) and len(lines[idx + 1].strip()) >= min(3, len(s)):
            rst_underline_lines.add(idx + 2); headings.append({"line": ln_no, "level": 2, "title": s, "role": _classify_heading(s)})
        elif ind <= 3 and (idx == 0 or not lines[idx - 1].strip()) and (idx + 1 == len(lines) or not lines[idx + 1].strip()) and len(s) <= 60 and _classify_heading(s) != "body":
            headings.append({"line": ln_no, "level": 2, "title": s, "role": _classify_heading(s)})

    line_roles, section_starts = ["body"] * len(lines), {}
    for h_i, h in enumerate(headings):
        start_0, end_0 = int(h["line"]) - 1, (int(headings[h_i + 1]["line"]) - 1 if h_i + 1 < len(headings) else len(lines))
        role = "discussion" if h["role"] == "limitation_wall" else str(h["role"])
        section_starts.setdefault(role, int(h["line"]))
        for li in range(start_0, end_0): line_roles[li] = role
    heading_lines = {int(h["line"]) for h in headings} | rst_underline_lines
    body_only_text = "\n".join("" if line_roles[i] == "references" else lines[i] for i in range(len(lines)))
    masked = "\n".join((" " * len(lines[i]) if (i + 1) in fenced_lines else lines[i]) for i in range(len(lines)))
    for pat in (TEX_VERBATIM_RE, re.compile(r"(?s)\$\$.*?\$\$|\\\[.*?\\\]"), re.compile(r"(?s)\\begin\{(?:equation\*?|align\*?|gather\*?|table\*?|tabular\*?|thebibliography)\}.*?\\end\{[A-Za-z*]+\}"), re.compile(r"(?<!\\)\$(?!\s)([^\n$]*?\S)(?<!\\)\$|\\\(.*?\\\)"), URL_RE):
        masked = blank_preserve_nl(masked, pat)
    if is_tex: masked = blank_preserve_nl(masked, re.compile(r"(?m)(?<!\\)%[^\n]*"))
    m_lines, cap_re = masked.split("\n"), re.compile(r"^\s*(?:\*{1,2})?(?:Fig(?:ure)?\.?|Table|图|表|附图|附表)\s*S?\d+[a-z]?\s*[.:：|]", re.I)
    for i, ln in enumerate(m_lines):
        rs = lines[i].strip()
        if (i + 1) in heading_lines or (i + 1) in fenced_lines or line_roles[i] in {"references", "declarations"} or rs.startswith(("#", "|", ">", "\\documentclass", "\\usepackage", "\\begin", "\\end", "\\label", "\\caption")) or cap_re.match(rs):
            m_lines[i] = " " * len(ln)
    prose_keep_bt = "\n".join(m_lines)
    pure_prose = blank_preserve_nl(prose_keep_bt, re.compile(r"`[^`\n]+`"))
    if is_tex: pure_prose = blank_preserve_nl(pure_prose, re.compile(r"\\(?:cite[a-zA-Z*]*|ref|eqref|autoref|cref|label)\*?(?:\[[^\]]*\])*\{[^}]*\}"))
    cjk_dom = len(re.findall(r"[\u4e00-\u9fff]", pure_prose)) > len(re.findall(r"[A-Za-z]+", pure_prose))
    return {"lines": lines, "headings": headings, "line_roles": line_roles, "section_starts": section_starts, "fenced_lines": fenced_lines, "body_only_text": body_only_text, "prose_keep_backticks": prose_keep_bt, "pure_prose": pure_prose, "cjk_dominant": cjk_dom}

def offset_to_line_col(text: str, offset: int) -> tuple[int, int]:
    last_nl = text.rfind("\n", 0, offset)
    return text.count("\n", 0, offset) + 1, (offset + 1 if last_nl == -1 else offset - last_nl)

def is_standard_paren(inner: str, allowed_parens: set[str] | None = None) -> bool:
    if not (c := inner.strip()) or (allowed_parens and c in allowed_parens) or c in STD_PAREN_EXACT: return True
    if re.fullmatch(YEARS_PAT, c) or re.fullmatch(r"[a-l](?:[–\-][a-l]|[,、]\s*[a-l])*|[1-9]", c) or (re.fullmatch(r"[A-Z][A-Za-z0-9\-]{1,11}", c) and sum(ch.isupper() for ch in c) >= 2): return True
    if re.fullmatch(r"(?:[nNpPrR]|R\^2)\s*[=<>≤≥]\s*[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?", c) or re.match(r"^(?:see\s+|e\.g\.,?\s+|cf\.\s+)?(?:(?:Extended\s+Data\s+|Supplementary\s+)?(?:Figs?\.?|Figures?|Tables?|Eqs?\.?|Equations?|Sections?|Appendix)|图|表|附图|附表|式)\s*[Ss]?\d", c, re.I): return True
    return bool(segs := [s.strip() for s in re.split(r"[;；]", c) if s.strip()]) and all(EN_AUTH_RE.search(f"({sg})") or ZH_PAREN_ITEM_RE.match(sg) or DISPLAY_RE.fullmatch(sg) for sg in segs)
