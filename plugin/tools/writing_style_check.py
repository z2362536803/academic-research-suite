#!/usr/bin/env python3
"""Deterministic academic writing style linter, 1:1 fidelity diff, and submission gate CLI."""

from __future__ import annotations
import argparse, importlib.util, json, math, os, re, sys

sys.dont_write_bytecode = True


def _load_sibling(name: str):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.py")
    if (ex := sys.modules.get(name)) is not None and os.path.normcase(os.path.abspath(getattr(ex, "__file__", "") or "")) == os.path.normcase(path):
        return ex
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None: raise ImportError(f"Cannot load sibling module {name}.py")
    mod = importlib.util.module_from_spec(spec); sys.modules[name] = mod; spec.loader.exec_module(mod)
    return mod

_io, _fid = _load_sibling("writing_carrier_io"), _load_sibling("writing_fidelity_rules")
StyleInputError = _io.StyleInputError

PRESETS: dict[str, dict[str, object]] = {
    "sci-strict": {
        "schema_version": 1, "preset": "sci-strict", "abstract_max_words": 250, "forbid_em_dash": True,
        "forbid_tilde": True, "forbid_code_backticks_in_prose": True, "forbid_prose_bullet_lists": True,
        "strict_parens": False, "max_parens_per_sentence": 2, "max_parens_per_paragraph": 6,
        "max_consistent_with_per_section": 2, "figure_prefix": "Fig.", "supp_figure_prefix": "Fig. S",
        "supp_table_prefix": "Table S", "required_declarations": [], "double_blind": False,
        "banned_phrases": ["quantitative proof", "undeniable proof", "under current observation conditions", "在当前观测条件下"],
        "allow_parens": [],
    },
    "ieee": {"figure_prefix": "Fig.", "supp_figure_prefix": "Fig. S", "abstract_max_words": 250},
    "nature": {"figure_prefix": "Fig.", "supp_figure_prefix": "Extended Data Fig.", "supp_table_prefix": "Extended Data Table", "abstract_max_words": 200},
    "elsevier": {"figure_prefix": "Fig.", "supp_figure_prefix": "Fig. S", "abstract_max_words": 250},
    "chinese-core": {"figure_prefix": "图", "supp_figure_prefix": "附图", "supp_table_prefix": "附表", "abstract_max_words": 400},
}
INT_KEYS = frozenset({"schema_version", "abstract_max_words", "max_parens_per_sentence", "max_parens_per_paragraph", "max_consistent_with_per_section"})
BOOL_KEYS = frozenset({"forbid_em_dash", "forbid_tilde", "forbid_code_backticks_in_prose", "forbid_prose_bullet_lists", "strict_parens", "double_blind"})
STR_KEYS = frozenset({"preset", "figure_prefix", "supp_figure_prefix", "supp_table_prefix"})
LIST_KEYS = frozenset({"required_declarations", "banned_phrases", "allow_parens"})
ALLOWED_CFG_KEYS = INT_KEYS | BOOL_KEYS | STR_KEYS | LIST_KEYS

HYPERBOLE_RE = re.compile(
    r"\b(?:most\s+strikingly|dramatically|astonishingly|collapses?\s+to|plummets?\s+to|plunges?\s+to|"
    r"surges?\s+to|skyrockets?\s+to|delve[sd]?|delving|tapestry|testament\s+to|paramount|pivotal|"
    r"it\s+is\s+(?:important|worth)\s+to\s+note\s+that|paves?\s+the\s+way\s+for|sheds?\s+(?:new\s+)?light\s+on)\b|"
    r"(?:急剧坍缩|定量铁证|不可或缺|赋能|随着[^\n，。]{1,18}的不断发展)",
    re.I,
)
CONSISTENT_RE = re.compile(r"\b(?:is\s+consistent\s+with|are\s+consistent\s+with|may\s+potentially\s+suggest)\b|提示可能存在", re.I)
BRAKE_RE = re.compile(
    r"\b(?:however,\s+this\s+remains\s+speculative|cannot\s+establish\s+causality|alone\s+cannot\s+prove|"
    r"cannot\s+rule\s+out|warrants?\s+further\s+investigation|under\s+current\s+observation\s+conditions)\b|"
    r"(?:但这并不能单独证明|仍属推断|尚无法分辨|缺乏直接实测|在当前观测条件下)",
    re.I,
)
PARTICIPLE_RE = re.compile(r",\s+(?:highlighting|underscoring|showcasing|demonstrating|emphasizing|illustrating|fostering|paving)\b", re.I)
ACRONYM_DEF_RE = re.compile(r"\b([A-Za-z][A-Za-z\-]+(?:\s+[A-Za-z][A-Za-z\-]+){1,5})\s*\(([A-Z][A-Z0-9\-]{1,9})\)")


def _load_config(cfg_path: str | None, protected: set[str]) -> dict[str, object]:
    cfg = dict(PRESETS["sci-strict"])
    if not cfg_path: return cfg
    raw = _io.parse_strict_json(cfg_path, "--config"); protected.add(_io.norm_real(cfg_path))
    if (unknown := set(raw.keys()) - ALLOWED_CFG_KEYS): raise StyleInputError(f"Unknown keys in --config: {', '.join(sorted(unknown))}")
    for k, v in raw.items():
        if k in INT_KEYS and (type(v) is not int or v < 0): raise StyleInputError(f"--config '{k}' must be a non-negative integer")
        if k in BOOL_KEYS and type(v) is not bool: raise StyleInputError(f"--config '{k}' must be a boolean")
        if k in STR_KEYS and not isinstance(v, str): raise StyleInputError(f"--config '{k}' must be a string")
        if k in LIST_KEYS and (not isinstance(v, list) or not all(isinstance(x, str) for x in v)): raise StyleInputError(f"--config '{k}' must be a list of strings")
    preset_name = str(raw.get("preset", "sci-strict"))
    if preset_name not in PRESETS: raise StyleInputError(f"Unsupported preset in --config: {preset_name}")
    cfg.update(PRESETS[preset_name]); cfg.update(raw)
    return cfg

def _num_val(obj: dict[str, object], key: str, default: float) -> float:
    val = obj.get(key, default)
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
        raise StyleInputError(f"Invalid numeric field '{key}' in --ref-profile JSON")
    return float(val)


def run_audit(doc: dict[str, object], cfg: dict[str, object], ref_baseline: dict[str, object] | None = None) -> dict[str, object]:
    raw_text, is_tex = str(doc["text"]), bool(doc["is_tex"])
    parsed = _io.split_sections_and_mask(raw_text, is_tex=is_tex)
    lines, roles, headings = list(parsed["lines"]), list(parsed["line_roles"]), list(parsed["headings"])
    sec_starts, fenced_lines = dict(parsed["section_starts"]), set(parsed["fenced_lines"])
    prose_bt, pure_prose, cjk_dom = str(parsed["prose_keep_backticks"]), str(parsed["pure_prose"]), bool(parsed["cjk_dominant"])
    pure_lines = pure_prose.split("\n")
    allow_p = {str(x) for x in cfg.get("allow_parens", []) if isinstance(x, str)}
    findings: list[dict[str, object]] = []
    mk = _fid.mk_finding

    if cfg.get("forbid_em_dash", True):
        for m in re.finditer(r"—+|——+", pure_prose):
            ln, col = _io.offset_to_line_col(pure_prose, m.start())
            findings.append(mk("ERROR", "E001_EM_DASH", roles[ln - 1], ln, col, m.group(0), "Em-dash in narrative prose", "Replace with clause, comma, colon, or semicolon"))
    if cfg.get("forbid_tilde", True):
        for m in re.finditer(r"(?<![A-Za-z0-9~.])~\s*\d", pure_prose):
            ln, col = _io.offset_to_line_col(pure_prose, m.start())
            findings.append(mk("ERROR", "E002_INFORMAL_TILDE", roles[ln - 1], ln, col, m.group(0), "Informal tilde approximation", "Use 'approximately' (EN) or '约' (ZH)"))
    for pat in _fid.PLACEHOLDER_RES:
        for m in pat.finditer(raw_text):
            ln, col = _io.offset_to_line_col(raw_text, m.start())
            if ln not in fenced_lines and roles[ln - 1] != "references":
                findings.append(mk("ERROR", "E003_PLACEHOLDER_LEAK", roles[ln - 1], ln, col, m.group(0), "Draft placeholder or chat residue", "Replace with verified content or delete residue"))
    if cfg.get("forbid_code_backticks_in_prose", True) and not is_tex:
        for m in re.finditer(r"`([^`\n]{1,80})`", prose_bt):
            ln, col = _io.offset_to_line_col(prose_bt, m.start())
            findings.append(mk("ERROR", "E005_CODE_BACKTICK_IN_PROSE", roles[ln - 1], ln, col, m.group(0), "Code backtick in academic prose", "Convert variable/column tag into standard domain English"))

    in_tbl, exp_cols = False, 0
    for idx, raw_ln in enumerate(lines, start=1):
        if idx in fenced_lines:
            in_tbl = False; continue
        st = raw_ln.strip()
        if st.startswith("|") and st.endswith("|") and st.count("|") >= 2:
            if "||" in st:
                findings.append(mk("ERROR", "E006_MALFORMED_TABLE", roles[idx - 1], idx, 1, st, "Empty double-pipe merged table", "Split into separate 3-line academic tables"))
            cols = len(st.split("|")[1:-1])
            if not in_tbl: in_tbl, exp_cols = True, cols
            elif cols != exp_cols:
                findings.append(mk("ERROR", "E006_MALFORMED_TABLE", roles[idx - 1], idx, 1, st, f"Table column mismatch ({cols} vs {exp_cols})", "Align pipe table columns"))
        else:
            in_tbl = False

    abs_txt = "\n".join(pure_lines[i] for i, r in enumerate(roles) if r == "abstract")
    if abs_txt.strip():
        abs_cnt = len(re.findall(r"[\u4e00-\u9fff]", abs_txt)) if cjk_dom else len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", abs_txt))
        lim = int(cfg.get("abstract_max_words", 250))
        if lim > 0 and abs_cnt > lim:
            findings.append(mk("ERROR", "E007_ABSTRACT_WORD_LIMIT", "abstract", int(sec_starts.get("abstract", 1)), 1, f"count={abs_cnt}", f"Abstract length {abs_cnt} exceeds limit {lim}", "Condense abstract within venue limit"))

    for phrase in cfg.get("banned_phrases", []):
        if isinstance(phrase, str) and phrase.strip():
            for m in re.finditer(re.escape(phrase.strip()), pure_prose, re.I):
                ln, col = _io.offset_to_line_col(pure_prose, m.start())
                findings.append(mk("ERROR", "E008_BANNED_PHRASE", roles[ln - 1], ln, col, m.group(0), f"Banned phrase '{phrase}'", "Replace with concrete falsifiable condition or quantitative verb"))

    max_p_sent, max_p_para, strict_p = int(cfg.get("max_parens_per_sentence", 2)), int(cfg.get("max_parens_per_paragraph", 6)), bool(cfg.get("strict_parens", False))
    total_parens, non_std_total = 0, 0
    openers: list[tuple[int, str]] = []
    for m_para in re.finditer(r"(?:[^\n]+\n?)+", pure_prose):
        p_off, para = m_para.start(), m_para.group(0)
        if not para.strip(): continue
        p_ln, _ = _io.offset_to_line_col(pure_prose, p_off)
        sec = roles[p_ln - 1]
        p_matches = list(re.finditer(r"[（(]([^（）()\n]{1,260})[）)]", para))
        total_parens += len(p_matches)
        para_non_std = 0
        for pm in p_matches:
            inner = pm.group(1).strip()
            if _io.is_standard_paren(inner, allow_p): continue
            para_non_std += 1; non_std_total += 1
            ln, col = _io.offset_to_line_col(pure_prose, p_off + pm.start())
            wc, zh_c, eq_cnt = len(inner.split()), len(re.findall(r"[\u4e00-\u9fff]", inner)), len(re.findall(r"[=<>≤≥]", inner))
            if strict_p or wc >= 10 or zh_c >= 20 or ((";" in inner or "；" in inner) and (wc >= 5 or zh_c >= 10)) or eq_cnt >= 2:
                findings.append(mk("ERROR", "E004_PAREN_OVERLOAD", sec, ln, col, pm.group(0), "Data/clause stuffed into parentheses", "Move multi-metric data into a Table or weave into main clause"))
        if len(p_matches) > max_p_para and para_non_std >= 2:
            findings.append(mk("ERROR", "E004_PAREN_OVERLOAD", sec, p_ln, 1, para.strip()[:80], f"Paragraph has {len(p_matches)} parentheticals (limit {max_p_para})", "Consolidate numerical details into a 3-line Table"))
        for sm in re.finditer(r"[^.!?。！？\n]+[.!?。！？]?", para):
            s_non = [m for m in re.finditer(r"[（(]([^（）()\n]{1,260})[）)]", sm.group(0)) if not _io.is_standard_paren(m.group(1), allow_p)]
            if len(s_non) > max_p_sent:
                ln, col = _io.offset_to_line_col(pure_prose, p_off + sm.start())
                findings.append(mk("ERROR", "E004_PAREN_OVERLOAD", sec, ln, col, sm.group(0).strip(), f"Sentence has {len(s_non)} explanatory parentheticals", "Integrate conditions and numbers into clause syntax"))
        if len(PARTICIPLE_RE.findall(para)) >= 3:
            findings.append(mk("WARN", "W006_TRAILING_PARTICIPLE_CLUSTER", sec, p_ln, 1, para.strip()[:80], "Cluster of trailing '-ing' participial clauses", "Rewrite as direct finite verbs or explicit causal clauses"))
        w3 = " ".join(re.findall(r"[A-Za-z]+", para.lower())[:3])
        if len(w3.split()) == 3: openers.append((p_ln, w3))

    for idx in range(len(openers) - 2):
        if openers[idx][1] == openers[idx + 1][1] == openers[idx + 2][1]:
            ln = openers[idx + 1][0]
            findings.append(mk("WARN", "W007_CROSS_PARA_BOILERPLATE", roles[ln - 1], ln, 1, openers[idx][1], "3 consecutive paragraphs share identical opening mold", "Vary paragraph openings around distinct scientific transitions"))

    if cfg.get("forbid_prose_bullet_lists", True):
        for idx, raw_ln in enumerate(lines, start=1):
            if idx in fenced_lines or roles[idx - 1] in {"references", "declarations", "abstract"}: continue
            st = raw_ln.strip()
            if st.startswith(("#", "|", ">", "```", "~~~", "\\")): continue
            if re.match(r"^(?:[-*•]\s+|\d+[.)]\s+)", st) or re.match(r"^\*\*[^*\n]{2,60}[:：]\*\*", st) or (not re.fullmatch(r"\*\*[^*\n]+\*\*", st) and re.search(r"\*\*[^*\n]{1,60}\*\*", st) and not re.match(r"^\*\*(?:Fig|Table|图|表)", st)):
                findings.append(mk("WARN", "W001_DECORATIVE_BOLD_LIST", roles[idx - 1], idx, 1, st, "Chat-style list or decorative bold in prose", "Convert into continuous plain-text academic prose"))

    for m in HYPERBOLE_RE.finditer(pure_prose):
        ln, col = _io.offset_to_line_col(pure_prose, m.start())
        findings.append(mk("WARN", "W002_DRAMATIC_HYPERBOLE", roles[ln - 1], ln, col, m.group(0), f"Hyperbolic or AI-cliche diction '{m.group(0)}'", "Use restrained neutral quantitative verbs (e.g. falls to, contracts to)"))

    cw_by_sec: dict[str, list[int]] = {}
    for m in CONSISTENT_RE.finditer(pure_prose):
        ln, _ = _io.offset_to_line_col(pure_prose, m.start())
        cw_by_sec.setdefault(roles[ln - 1], []).append(ln)
    cw_lim = int(cfg.get("max_consistent_with_per_section", 2))
    for sec, lns in cw_by_sec.items():
        if len(lns) > cw_lim:
            findings.append(mk("WARN", "W003_CONSISTENT_WITH_CLUSTER", sec, lns[0], 1, f"count={len(lns)}", f"Safety-phrase cluster ({len(lns)}x consistent with / potentially suggest)", "State specific physical or statistical causal relation instead"))

    for h in headings:
        if h["role"] == "limitation_wall":
            findings.append(mk("WARN", "W004_LIMITATION_WALL_SECTION", "discussion", int(h["line"]), 1, str(h["title"]), "Dedicated self-undermining limitation subsection", "Remove standalone limitation wall; fold 1-2 objective scope sentences into final paragraph"))
    disc_only = "\n".join((pure_lines[i] if roles[i] == "discussion" else " " * len(pure_lines[i])) for i in range(len(pure_lines)))
    if (mw := re.search(r"\bfirst\s*[,:]\s+.{1,450}\bsecond\s*[,:]\s+", disc_only, re.I | re.S)) and re.search(r"\b(?:did not measure|was not measured|not directly measured|resolution limit|lack[s]? direct)\b", disc_only[mw.start():mw.end() + 250], re.I):
        w_ln, w_col = _io.offset_to_line_col(disc_only, mw.start())
        findings.append(mk("WARN", "W004_LIMITATION_WALL_SECTION", "discussion", w_ln, w_col, mw.group(0).strip()[:80], "Enumerated self-deprecating limitation wall in Discussion", "Replace apology list with objective engineering scope + next verification test"))

    for m in BRAKE_RE.finditer(pure_prose):
        ln, col = _io.offset_to_line_col(pure_prose, m.start())
        findings.append(mk("WARN", "W005_SECTION_END_BRAKING", roles[ln - 1], ln, col, m.group(0), "Defensive trailing brake or empty scope hat", "Apply functional deletion test; embed concrete operating condition in main clause"))

    acr_seen: dict[str, int] = {}
    for m in ACRONYM_DEF_RE.finditer(pure_prose):
        acr, (ln, col) = m.group(2), _io.offset_to_line_col(pure_prose, m.start())
        if acr in acr_seen:
            findings.append(mk("WARN", "W008_ACRONYM_REDEFINITION", roles[ln - 1], ln, col, m.group(0), f"Acronym '{acr}' redefined (first at line {acr_seen[acr]})", "Define acronym once at first mention and reuse abbreviation thereafter"))
        else:
            acr_seen[acr] = ln

    profiles = _fid.compute_section_profiles(raw_text, is_tex=is_tex, allowed_parens=allow_p)
    if ref_baseline is not None:
        ref_secs = ref_baseline.get("sections")
        if not isinstance(ref_secs, dict):
            raise StyleInputError("--ref-profile JSON must contain a 'sections' object generated by ref-profile")
        for sec, r_sec in ref_secs.items():
            if not isinstance(r_sec, dict):
                raise StyleInputError(f"--ref-profile section '{sec}' must be a JSON object")
            lo, hi = _num_val(r_sec, "sent_p25_min", 0.0), _num_val(r_sec, "sent_p75_max", 999.0)
            if lo < 0 or hi < lo:
                raise StyleInputError(f"--ref-profile section '{sec}' has invalid quantile range [{lo}, {hi}]")
            if sec == "overall" or sec not in profiles: continue
            med = float(profiles[sec]["sent_median"])
            if lo > 0 and (med < lo * 0.65 or med > hi * 1.45):
                findings.append(mk("WARN", "W009_SECTION_RHYTHM_DRIFT", sec, int(sec_starts.get(sec, 1)), 1, f"median={med}", f"Section '{sec}' sentence median {med} outside benchmark band [{lo}, {hi}]", "Align clause pacing with target-venue section exemplar"))

    errs = sum(1 for f in findings if f["severity"] == "ERROR")
    return {"mode": "audit", "path": doc["path"], "error_count": errs, "warn_count": len(findings) - errs, "total_parens": total_parens, "non_standard_parens": non_std_total, "profiles": profiles, "findings": findings}


def _emit_output(payload: dict[str, object], as_json: bool, abs_out: str | None) -> None:
    text_json = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    md_lines = [f"# Writing Style Gate ({payload.get('mode')})", ""]
    if "error_count" in payload:
        md_lines.append(f"- Errors: {payload['error_count']} | Warnings: {payload['warn_count']}")
        for f in payload.get("findings", []):
            md_lines.append(f"- [{f['severity']}] L{f['line']}:C{f['col']} `{f['rule_id']}` ({f['section']}): {f['message']} -> {f['remediation']}")
    elif payload.get("mode") == "compare":
        md_lines.extend([f"- Hard Gate Passed: {payload['hard_gate_passed']}", f"- Hard Checks: `{json.dumps(payload['hard_checks'], ensure_ascii=False)}`"])
        for fl in payload.get("advisory_flags", []): md_lines.append(f"- [ADVISORY] {fl}")
    else:
        md_lines.append(text_json.rstrip("\n"))
    md_text = "\n".join(md_lines) + "\n"
    if abs_out:
        _io.write_atomic_lf(abs_out, text_json if abs_out.lower().endswith(".json") else md_text)
    sys.stdout.write(text_json if as_json else md_text)


def main(argv: list[str] | None = None) -> int:
    for st in (sys.stdout, sys.stderr):
        if callable(rc := getattr(st, "reconfigure", None)):
            try: rc(encoding="utf-8", errors="backslashreplace")
            except (OSError, ValueError): pass
    ap = argparse.ArgumentParser(description="Deterministic academic writing style & fidelity checker.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_aud = sub.add_parser("audit", help="Scan manuscript for AI-style, paren overload, em-dash, and defensive walls.")
    for a in ("manuscript", "--config", "--ref-profile", "--out"): p_aud.add_argument(a)
    p_aud.add_argument("--strict", action="store_true", help="Enforce hard ERROR gate (default behavior; pair --fail-on-warn to block on WARN).")
    for fl in ("--strict-parens", "--fail-on-warn", "--json"): p_aud.add_argument(fl, action="store_true")

    p_cmp = sub.add_parser("compare", help="1:1 body-only fidelity check across 5 citation classes, signed numbers/units, and displays.")
    for a in ("before", "after", "--out"): p_cmp.add_argument(a)
    for fl in ("--check-modality", "--json"): p_cmp.add_argument(fl, action="store_true")

    p_ref = sub.add_parser("ref-profile", help="Extract section-level syntactic baseline from 1-3 benchmark papers.")
    p_ref.add_argument("refs", nargs="+")
    for a in ("--out-json", "--out"): p_ref.add_argument(a)
    p_ref.add_argument("--json", action="store_true")

    p_sub = sub.add_parser("submission-check", help="Cross-check main manuscript, supplements, Excel sheets, Highlights, and double-blind leaks.")
    p_sub.add_argument("manuscript")
    p_sub.add_argument("--supp", action="append", default=[])
    p_sub.add_argument("--excel-xlsx", action="append", default=[])
    for a in ("--highlights", "--config", "--out"): p_sub.add_argument(a)
    for fl in ("--double-blind", "--json"): p_sub.add_argument(fl, action="store_true")

    p_cfg = sub.add_parser("init-config", help="Write a preset .manuscript_lint.json file.")
    p_cfg.add_argument("--preset", choices=sorted(PRESETS.keys()), default="sci-strict")
    p_cfg.add_argument("--out", default=".manuscript_lint.json"); p_cfg.add_argument("--json", action="store_true")

    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2

    protected: set[str] = set()
    try:
        if args.cmd == "init-config":
            cfg = dict(PRESETS["sci-strict"]); cfg.update(PRESETS[args.preset]); cfg["preset"] = args.preset
            abs_out = _io.validate_out_path(args.out, protected)
            _io.write_atomic_lf(abs_out, json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")
            _emit_output({"mode": "init-config", "preset": args.preset, "out": abs_out, "config": cfg}, args.json, None)
            return 0
        if args.cmd == "audit":
            doc = _io.read_carrier(args.manuscript, "manuscript"); protected.add(_io.norm_real(str(doc["path"])))
            cfg = _load_config(args.config, protected)
            if args.strict_parens: cfg["strict_parens"] = True
            ref_b = _io.parse_strict_json(args.ref_profile, "--ref-profile") if args.ref_profile else None
            if args.ref_profile: protected.add(_io.norm_real(args.ref_profile))
            abs_out = _io.validate_out_path(args.out, protected) if args.out else None
            rep = run_audit(doc, cfg, ref_b)
            _emit_output(rep, args.json, abs_out)
            return 1 if (rep["error_count"] > 0 or (args.fail_on_warn and rep["warn_count"] > 0)) else 0
        if args.cmd == "compare":
            b_doc = _io.read_carrier(args.before, "before"); protected.add(_io.norm_real(str(b_doc["path"])))
            a_doc = _io.read_carrier(args.after, "after"); protected.add(_io.norm_real(str(a_doc["path"])))
            abs_out = _io.validate_out_path(args.out, protected) if args.out else None
            rep = _fid.run_compare_docs(b_doc, a_doc, check_modality=args.check_modality)
            _emit_output(rep, args.json, abs_out)
            return 0 if rep["hard_gate_passed"] else 1
        if args.cmd == "ref-profile":
            if len(args.refs) > 3: raise StyleInputError("Pass 1-3 benchmark papers per venue track to avoid pooled style dilution")
            docs = []
            for r in args.refs:
                d = _io.read_carrier(r, "benchmark paper"); protected.add(_io.norm_real(str(d["path"]))); docs.append(d)
            abs_j = _io.validate_out_path(args.out_json, protected, "--out-json") if args.out_json else None
            abs_out = _io.validate_out_path(args.out, protected, "--out") if args.out else None
            if abs_j and abs_out and _io.norm_real(abs_j) == _io.norm_real(abs_out):
                raise StyleInputError("--out and --out-json must not point to the same path")
            rep = _fid.run_ref_profile(docs)
            if abs_j: _io.write_atomic_lf(abs_j, json.dumps(rep, ensure_ascii=False, indent=2) + "\n")
            _emit_output(rep, args.json, abs_out)
            return 0
        if args.cmd == "submission-check":
            m_doc = _io.read_carrier(args.manuscript, "manuscript"); protected.add(_io.norm_real(str(m_doc["path"])))
            s_docs = [_io.read_carrier(s, "--supp", exts=_io.SUPP_EXTS) for s in args.supp]
            x_docs = [_io.read_carrier(x, "--excel-xlsx", exts=(".xlsx",)) for x in args.excel_xlsx]
            for d in [*s_docs, *x_docs]: protected.add(_io.norm_real(str(d["path"])))
            hl_doc = _io.read_carrier(args.highlights, "--highlights") if args.highlights else None
            if hl_doc: protected.add(_io.norm_real(str(hl_doc["path"])))
            cfg = _load_config(args.config, protected)
            abs_out = _io.validate_out_path(args.out, protected) if args.out else None
            rep = _fid.run_submission_check(m_doc, s_docs, x_docs, hl_doc, cfg, args.double_blind, cfg_explicit=bool(args.config))
            _emit_output(rep, args.json, abs_out)
            return 1 if rep["error_count"] > 0 else 0
    except StyleInputError as exc:
        sys.stderr.write((json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False) if getattr(args, "json", False) else f"ERROR: {exc}") + "\n")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
