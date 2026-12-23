#!/usr/bin/env python3
"""Read-only citation extraction and deterministic comparison for .md, .tex, and .bib."""

from __future__ import annotations
import os, re, sys, unicodedata

sys.dont_write_bytecode = True

_DOI_RE = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/[^\s\]>,;\"'{}]+)", re.I)
_ARXIV_RE = re.compile(r"(?:https?://arxiv\.org/(?:abs|pdf)/|arXiv:\s*)([0-9]{4}\.[0-9]{4,5}(?:v\d+)?|[a-z-]+(?:\.[a-z-]+)?/[0-9]{7}(?:v\d+)?)(?:\.pdf)?", re.I)
_REF_WORDS = r"(?:References|Bibliography|Works\s+Cited|参考文献|引用文献)"
_REF_NUM = r"(?:(?:\d+|[IVXLCDM]+|[一二三四五六七八九十]+)[.、．\s]+)?"
_REF_MD_HEAD_RE = re.compile(rf"^(?:(#{{1,6}})\s*(?:\*\*|__)?{_REF_NUM}{_REF_WORDS}\b.*|(?:\*\*|__)\s*{_REF_NUM}{_REF_WORDS}\s*[:：]?\s*(?:\*\*|__)\s*[:：]?|{_REF_NUM}{_REF_WORDS}\s*[:：]?)$", re.I)
_MD_ANY_HEAD_RE = re.compile(r"^(#{1,6})\s+\S")
_END_SEC_RE = re.compile(r"^(?:#{1,6}\s*(?:Appendix|Supplementary|Acknowledgments?|Biograph(?:y|ies)|致谢|附录)\b|(?:\*\*|__)?\s*(?:Appendix|Supplementary(?:\s+Material)?|Acknowledgments?|Author\s+Biograph(?:y|ies)|Biograph(?:y|ies)|致谢|附录)\s*(?:\*\*|__)?\s*[:：]?$|\\(?:section|chapter|end\{document\}))", re.I)
_ENTRY_START_RE = re.compile(r"^\s*(?:\[([A-Za-z0-9_.:-]+)\]|(\d{1,3})[.)]\s+|（(\d{1,3})）\s+|[-*]\s+)")
_QUOTED_TITLE_RE = re.compile(r'(?:``|\u201c|")([^"\u201d\n]{6,300}?)(?:\'\'|\u201d|")')
_PAREN_YEAR_RE = re.compile(r"\(((?:19|20)\d{2})[a-z]?\)", re.I)
_ANY_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_BIB_HEAD_RE = re.compile(r"@([A-Za-z]+)\s*([{(])")
_LATEX_CMD_RE = re.compile(r"\\(?:emph|textit|textbf|textrm|text|url)\{([^{}]*)\}")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
_PARTICLES = frozenset({"van", "von", "de", "del", "della", "di", "da", "la", "le", "el", "al", "bin", "dos", "das"})
_TITLE_STOPWORDS = frozenset({"the", "a", "an", "of", "in", "on", "for", "to", "and", "with", "by", "from", "at", "using", "based", "study", "review", "survey"})


def _clean_markup(text: str) -> str:
    s = re.sub(r"\\[\"'`^~=.](?=[A-Za-z{])", "", unicodedata.normalize("NFKC", text))
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    for _ in range(3): s = _LATEX_CMD_RE.sub(r"\1", s)
    s = re.sub(r"\\[a-zA-Z]+\*?\s*", " ", s)
    return re.sub(r"\s+", " ", s.replace("{", "").replace("}", "").replace("*", "").replace("`", "")).strip()

def _strip_trailing_punct(raw: str) -> str:
    s = raw.strip()
    while s and (s[-1] in ".,;]}>'\"" or (s[-1] == ")" and s.count(")") > s.count("("))): s = s[:-1]
    return s

def normalize_doi(raw: object) -> str | None:
    if not isinstance(raw, str) or not raw.strip(): return None
    s = _strip_trailing_punct(re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi\.org/|doi:\s*)", "", raw.strip(), flags=re.I)).lower()
    return s if re.fullmatch(r"10\.\d{4,9}/\S+", s) else None

def normalize_arxiv(raw: object) -> str | None:
    if not isinstance(raw, str) or not raw.strip(): return None
    s = re.sub(r"\.pdf$", "", re.sub(r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arXiv:\s*)", "", raw.strip(), flags=re.I), flags=re.I)
    s = re.sub(r"v\d+$", "", _strip_trailing_punct(s).lower())
    return s if re.fullmatch(r"(?:[0-9]{4}\.[0-9]{4,5}|[a-z-]+(?:\.[a-z-]+)?/[0-9]{7})", s) else None

def parse_year(val: object) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool) and 1800 <= val <= 2099: return val
    if isinstance(val, str) and (m := _ANY_YEAR_RE.search(val)) and 1800 <= (yr := int(m.group(1))) <= 2099: return yr
    return None

def clean_query_title(title: object, max_len: int = 240) -> str | None:
    if not isinstance(title, str) or not (cleaned := _clean_markup(title)): return None
    return cleaned[:max_len].strip()

def _strip_accents_lower(text: str) -> str:
    s = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9\u4e00-\u9fff\s-]", " ", s.lower()).strip()

def normalize_title(raw: object) -> str:
    if not isinstance(raw, str): return ""
    s = "".join(ch for ch in unicodedata.normalize("NFKD", _clean_markup(raw).lower()) if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", s)).strip()

def _title_tokens(raw: object, *, strip_stopwords: bool = True) -> set[str]:
    toks = set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", normalize_title(raw)))
    return {t for t in toks if t not in _TITLE_STOPWORDS} if strip_stopwords else toks

def title_similarity(title_a: object, title_b: object, *, strip_stopwords: bool = True) -> float:
    ta, tb = _title_tokens(title_a, strip_stopwords=strip_stopwords), _title_tokens(title_b, strip_stopwords=strip_stopwords)
    if not ta or not tb: return 0.0
    inter = len(ta & tb)
    jaccard, smaller = inter / len(ta | tb), min(len(ta), len(tb))
    containment = inter / smaller
    return max(jaccard, 0.85 * containment) if (smaller >= 4 and inter >= 4 and containment >= 0.85) else jaccard

def _surname_tokens(text: str) -> list[str]:
    return [t for p in _strip_accents_lower(text).split() if (t := p.strip("-"))]


def extract_first_author_surname(author_raw: object) -> str | None:
    if isinstance(author_raw, list):
        if not author_raw:
            return None
        first_item = author_raw[0]
        if isinstance(first_item, dict):
            for k in ("family", "lastName", "last", "surname"):
                if isinstance(first_item.get(k), str) and first_item[k].strip():
                    if toks := _surname_tokens(first_item[k]):
                        parts = [p for p in toks if p not in _PARTICLES] or toks
                        return parts[-1]
            author_raw = first_item.get("name") or first_item.get("display_name") or ""
        else:
            author_raw = str(first_item)
    if not isinstance(author_raw, str) or not author_raw.strip():
        return None
    s = re.sub(r"\bet\s+al\.?", "", _clean_markup(author_raw), flags=re.I).strip(" ,;.")
    first = re.split(r"\s+(?:and|&)\s+|;", s, maxsplit=1, flags=re.I)[0].strip()
    if not first:
        return None
    if "," in first:
        before, after = [p.strip() for p in first.split(",", 1)]
        b_words, a_words = [w for w in before.split() if w], [w for w in after.split() if w]
        if len(b_words) == 1 or (a_words and (len(a_words[0].rstrip(".")) <= 2 or "." in after or len(b_words) <= 2)):
            toks = _surname_tokens(before)
            parts = [p for p in toks if p not in _PARTICLES] or toks
            return parts[-1] if parts else None
        first = before
    if _CJK_RE.fullmatch(first.replace(" ", "")):
        return first.replace(" ", "")
    toks = _surname_tokens(first)
    return toks[-1] if toks else None


def surnames_compatible(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return True
    na, nb = _strip_accents_lower(a), _strip_accents_lower(b)
    if not na or not nb:
        return True
    if na == nb or (set(na.replace("-", " ").split()) & set(nb.replace("-", " ").split())):
        return True
    return bool(_CJK_RE.search(na) and _CJK_RE.search(nb) and na[0] == nb[0] and (len(na) == 1 or len(nb) == 1))


def _scan_balanced(text: str, start: int, opener: str, closer: str) -> int:
    depth, i, n = 1, start, len(text)
    while i < n and depth > 0:
        if text[i] == opener:
            depth += 1
        elif text[i] == closer:
            depth -= 1
        i += 1
    return i


def _extract_bib_entries(text: str) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    pos = 0
    while m := _BIB_HEAD_RE.search(text, pos):
        etype, opener = m.group(1).lower(), m.group(2)
        pos = _scan_balanced(text, m.end(), opener, "}" if opener == "{" else ")")
        if etype in ("comment", "preamble", "string") or "," not in (body := text[m.end():pos - 1].strip()):
            continue
        key, rest = [p.strip() for p in body.split(",", 1)]
        fields, j, mlen = {}, 0, len(rest)
        while j < mlen:
            while j < mlen and rest[j] in " \t\r\n,":
                j += 1
            if j >= mlen or (eq := rest.find("=", j)) == -1:
                break
            fname, j = rest[j:eq].strip().lower(), eq + 1
            while j < mlen and rest[j] in " \t\r\n":
                j += 1
            if j >= mlen:
                break
            if rest[j] == "{":
                end = _scan_balanced(rest, j + 1, "{", "}")
                fval, j = rest[j + 1:end - 1], end
            elif rest[j] == '"':
                start = (j := j + 1)
                while j < mlen and not (rest[j] == '"' and rest[j - 1] != "\\"):
                    j += 1
                fval, j = rest[start:j], j + 1
            else:
                start = j
                while j < mlen and rest[j] not in ",\r\n":
                    j += 1
                fval = rest[start:j]
            fields[fname] = _clean_markup(fval)
        author_raw = fields.get("author") or fields.get("editor")
        entries.append({
            "ref_id": key or f"bib_{len(entries) + 1}", "key": key or None,
            "title": fields.get("title") or None, "author": author_raw,
            "first_author_surname": extract_first_author_surname(author_raw),
            "year": parse_year(fields.get("year") or fields.get("date")),
            "doi": normalize_doi(fields.get("doi") or fields.get("url")),
            "arxiv": normalize_arxiv(fields.get("eprint") or fields.get("url")),
            "source_kind": "bib", "raw": text[m.start():pos][:400],
        })
    return entries


def _parse_ref_entry(raw_entry: str, ref_id: str) -> dict[str, object]:
    doi = normalize_doi(m.group(1)) if (m := _DOI_RE.search(raw_entry)) else None
    arxiv = normalize_arxiv(m.group(1)) if (m := _ARXIV_RE.search(raw_entry)) else None
    masked = _DOI_RE.sub(lambda m: ")" * max(0, m.group(0).count(")") - m.group(0).count("(")) or " ", raw_entry)
    masked = re.sub(r"\(\s*\)", " ", re.sub(r"https?://\S+", " ", _ARXIV_RE.sub(" ", masked)))
    cleaned = _clean_markup(re.sub(r"^\s*(?:\[[A-Za-z0-9_.:-]+\]|\d{1,3}[.)]|（\d{1,3}）|[-*])\s*", "", masked))
    yr_m = _PAREN_YEAR_RE.search(cleaned) or _ANY_YEAR_RE.search(cleaned)
    year = int(yr_m.group(1)) if yr_m else None
    title, author = None, None
    title_split = r"(?<=[A-Za-z0-9\u4e00-\u9fff]{2})\.\s+|\[[JCMDBR]\]"
    if qm := _QUOTED_TITLE_RE.search(cleaned):
        title, author = qm.group(1).strip(" .,"), cleaned[:qm.start()].strip(" .,;:")
    elif py := _PAREN_YEAR_RE.search(cleaned):
        author = cleaned[:py.start()].strip(" .,;:")
        title = re.split(title_split, cleaned[py.end():].strip(" .,;:"), maxsplit=1)[0].strip(" .,")
    elif ai := re.match(r"^((?:[^.,;]+,\s*(?:[A-Z]\.(?:\s*[A-Z]\.)+|[A-Z]\.)(?:\s*,\s*|\s*;\s*|\s+(?:and|&)\s+)?)+)\s+(.+)$", cleaned):
        author = ai.group(1).strip(" .,;:")
        title = re.split(title_split, ai.group(2).strip(), maxsplit=1)[0].strip(" .,")
    else:
        parts = [p.strip() for p in re.split(r"(?<=[A-Za-z0-9\u4e00-\u9fff]{2})\.\s+", cleaned) if p.strip()]
        if len(parts) >= 2:
            author, title = parts[0], re.split(r"\[[JCMDBR]\]", parts[1], maxsplit=1)[0].strip(" .,")
        elif parts:
            title = parts[0]
    if author:
        author = _PAREN_YEAR_RE.sub("", author).strip(" .,;:")
    return {
        "ref_id": ref_id, "key": ref_id if not ref_id.startswith("[") else None,
        "title": title or None, "author": author or None,
        "first_author_surname": extract_first_author_surname(author),
        "year": year, "doi": doi, "arxiv": arxiv,
        "source_kind": "reference_entry", "raw": raw_entry[:400],
    }


def _is_ref_block(raw: str) -> bool:
    return bool(_ENTRY_START_RE.match(raw) or _ANY_YEAR_RE.search(raw) or _DOI_RE.search(raw) or _ARXIV_RE.search(raw))


def _extract_reference_blocks(text: str, ext: str) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    if ext == ".tex" and (env_m := re.search(r"\\begin\{thebibliography\}\{[^}]*\}(.*?)\\end\{thebibliography\}", text, re.S)):
        parts = re.split(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}", env_m.group(1))
        return [(parts[i].strip() or f"bib_{i}", parts[i + 1].strip()) for i in range(1, len(parts), 2)]
    in_refs, sec_level, cur_lines, cur_id = False, 2, [], None

    def _flush() -> None:
        nonlocal cur_lines, cur_id
        if cur_lines:
            raw = " ".join(cur_lines)
            if _is_ref_block(raw):
                blocks.append((cur_id or f"ref_{len(blocks) + 1}", raw))
            cur_lines, cur_id = [], None

    for line in text.splitlines():
        s = line.strip()
        if not in_refs:
            if hm := _REF_MD_HEAD_RE.match(s):
                in_refs, sec_level = True, (len(hm.group(1)) if hm.group(1) else 6)
            elif ext == ".tex" and re.match(r"\\section\*?(?:\[[^\]]*\])?\{(?:References|Bibliography|参考文献)\}", s, re.I):
                in_refs = True
            continue
        if _END_SEC_RE.match(s) or ((hm := _MD_ANY_HEAD_RE.match(s)) and len(hm.group(1)) <= sec_level):
            break
        if not s or s == "---":
            _flush()
        elif em := _ENTRY_START_RE.match(s):
            _flush()
            tag = next((g for g in em.groups() if g), None)
            cur_id = f"[{tag}]" if em.group(1) else (tag or f"ref_{len(blocks) + 1}")
            cur_lines = [s]
        else:
            cur_lines.append(s)
    _flush()
    return blocks


def extract_citations(text: str, ext: str) -> list[dict[str, object]]:
    ext_low = ext.lower()
    if ext_low == ".bib":
        return _extract_bib_entries(text)
    entries = [_parse_ref_entry(raw, rid) for rid, raw in _extract_reference_blocks(text, ext_low)]
    seen_dois, seen_arx = {e["doi"] for e in entries if e["doi"]}, {e["arxiv"] for e in entries if e["arxiv"]}
    for rx, key, norm_fn, seen in ((_DOI_RE, "doi", normalize_doi, seen_dois), (_ARXIV_RE, "arxiv", normalize_arxiv, seen_arx)):
        for m in rx.finditer(text):
            if (val := norm_fn(m.group(1))) and val not in seen:
                seen.add(val)
                item = {"ref_id": f"{key}:{val}", "key": None, "title": None, "author": None,
                        "first_author_surname": None, "year": None, "doi": None, "arxiv": None,
                        "source_kind": "inline_id", "raw": m.group(0)[:200]}
                item[key] = val
                entries.append(item)
    return entries


def extract_from_file(path: str) -> list[dict[str, object]]:
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".md", ".tex", ".bib"):
        raise ValueError(f"Unsupported manuscript extension: {ext}")
    with open(path, "r", encoding="utf-8") as fh:
        return extract_citations(fh.read(), ext)


def compare_citation(expected: dict[str, object], authoritative: dict[str, object]) -> dict[str, object]:
    reasons, notes = [], []
    exp_doi, auth_doi = normalize_doi(expected.get("doi")), normalize_doi(authoritative.get("doi"))
    doi_match = (exp_doi == auth_doi) if (exp_doi and auth_doi) else None
    if doi_match is False:
        reasons.append(f"doi_mismatch ({exp_doi} != {auth_doi})")
    exp_arx, auth_arx = normalize_arxiv(expected.get("arxiv")), normalize_arxiv(authoritative.get("arxiv"))
    arx_match = (exp_arx == auth_arx) if (exp_arx and auth_arx) else None
    if arx_match is False and doi_match is not True:
        reasons.append(f"arxiv_mismatch ({exp_arx} != {auth_arx})")
    exp_yr, auth_yr = parse_year(expected.get("year")), parse_year(authoritative.get("year"))
    year_diff = abs(exp_yr - auth_yr) if (exp_yr is not None and auth_yr is not None) else None
    if year_diff is not None:
        if year_diff >= 2:
            reasons.append(f"year_mismatch (expected={exp_yr}, actual={auth_yr})")
        elif year_diff == 1:
            notes.append(f"year_diff_1 (expected={exp_yr}, actual={auth_yr}; online-first lag allowed)")
    exp_sur = expected.get("first_author_surname") or extract_first_author_surname(expected.get("author"))
    auth_sur = authoritative.get("first_author_surname") or extract_first_author_surname(authoritative.get("author"))
    author_match = surnames_compatible(str(exp_sur), str(auth_sur)) if (exp_sur and auth_sur) else None
    if author_match is False:
        reasons.append(f"author_mismatch (expected={exp_sur}, actual={auth_sur})")
    sim: float | None = None
    if expected.get("title") and authoritative.get("title"):
        ta, tb = _title_tokens(expected["title"]), _title_tokens(authoritative["title"])
        sim = title_similarity(expected["title"], authoritative["title"])
        corroborated = (doi_match is True) or (arx_match is True) or (author_match is True and year_diff is not None and year_diff <= 1)
        if corroborated:
            if sim < 0.55:
                reasons.append(f"title_mismatch (sim={sim:.2f} < 0.55)")
        else:
            raw_j = (len(ta & tb) / len(ta | tb)) if (ta and tb) else 0.0
            if min(len(ta), len(tb)) < 3 or raw_j < 0.85:
                reasons.append(f"title_mismatch (uncorroborated eff={min(len(ta), len(tb))}, jaccard={raw_j:.2f})")
    return {
        "status": "mismatch" if reasons else "match", "reasons": reasons, "notes": notes,
        "title_similarity": round(sim, 4) if sim is not None else None,
        "year_diff": year_diff, "doi_match": doi_match, "author_match": author_match,
    }
