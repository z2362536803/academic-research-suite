#!/usr/bin/env python3
"""5-class body citation/number/unit fidelity diff, section rhythm profiling, and submission checks."""

from __future__ import annotations
from collections import Counter
import importlib.util, os, re, statistics, sys

sys.dont_write_bytecode = True


def _load_sibling(name: str):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.py")
    if (ex := sys.modules.get(name)) is not None and os.path.normcase(os.path.abspath(getattr(ex, "__file__", "") or "")) == os.path.normcase(path):
        return ex
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load sibling module {name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_io = _load_sibling("writing_carrier_io")

NON_AUTHOR_LOW = frozenset({
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
    "november", "december", "table", "fig", "figure", "section", "layer", "phase", "stage", "sample",
    "model", "case", "group", "year", "appendix", "in", "by", "from", "since", "under", "during", "after",
})
ZH_NON_AUTH = frozenset({
    "我国", "中国", "全国", "全球", "世界", "研究区", "样品", "样本", "实验", "试验", "方法", "模型",
    "结果", "数据", "标准", "规范", "指南", "报告", "文献", "研究", "系统", "地区", "工程", "阶段",
})
ZH_PAREN_BLK_RE = re.compile(r"[（(]([^（）()\n]{4,220})[）)]")
ZH_NARR_RE = re.compile(
    rf"(?:^|[\s，。；：、！？（(「『“”据按如由在和与])([\u4e00-\u9fff]{{2,4}}(?:等|(?:和|与|、)[\u4e00-\u9fff]{{2,4}})?)\s*[（(]\s*({_io.YEARS_PAT})\s*[）)]"
)
NUM_BRACKET_RE = re.compile(r"(?<!\\)(?<!\^)\[\s*(\d+(?:\s*[-–,，]\s*\d+)*)\s*\](?!\()")
LATEX_CITE_RE = re.compile(r"\\cite[a-zA-Z*]*\s*(?:\[[^\]]*\]\s*)*\{([^}]*)\}")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s,;)}\]]+")
UNIT_PAT = (
    r"(?:wt%|vol%|at%|mol%|%|°C|℃|μm|µm|um|nm|mm|cm|km|mg|μg|µg|ug|ng|kg|g|mL|μL|µL|uL|L|"
    r"mmol|μmol|µmol|mol|mM|μM|µM|nM|M|mV|kV|V|mA|μA|µA|A|mW|kW|MW|W|kHz|MHz|GHz|Hz|"
    r"ms|μs|µs|ns|min|h|s|kPa|MPa|GPa|Pa|keV|eV|K|Ω|ppm|ppb)"
)
NUM_CORE = r"[+-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
QUANT_RE = re.compile(
    rf"(?:(?P<cmp><=|>=|[<>≤≥])\s*(?P<n1>{NUM_CORE})(?:\s*(?P<u1>{UNIT_PAT})(?![A-Za-z0-9_]))?)"
    rf"|(?:(?<![A-Za-z0-9_.\^])(?P<n2>{NUM_CORE})(?:\s*(?P<u2>{UNIT_PAT})(?![A-Za-z0-9_]))?)"
)
SAMPLE_ID_RE = re.compile(r"\b[A-Za-z]{1,6}\d*[-_]\d+(?:\.\d+)?(?:[-_][A-Za-z0-9.]+)*\b|\b[23]D\b")
NEGATION_RE = re.compile(r"\b(?:not|no|never|neither|nor|without|cannot|did not|do not|does not)\b|(?:并非|未能|没有|不是|难以)")
DIRECTION_RE = re.compile(r"\b(?:increase[sd]?|increasing|decrease[sd]?|decreasing|higher|lower|rise[sn]?|drop(?:s|ped)?|decline[sd]?|reduce[sd]?)\b|(?:升高|降低|增加|减少|上升|下降)")
HEDGE_RE = re.compile(r"\b(?:may|might|could|possibly|likely|suggest(?:s|ed|ing)?|appear(?:s|ed)?|plausible|potentially|consistent with)\b|(?:可能|或许|推测|提示)")
ASSERTIVE_RE = re.compile(r"\b(?:prove[sd]?|establish(?:es|ed)?|confirm(?:s|ed)?|demonstrate[sd]?|verify|verified|conclusively)\b|(?:证实|证明|确立|明确表明)")
ABBREV_DOT_RE = re.compile(r"\b(?:e\.g|i\.e|et al|Fig|Figs|Eq|Eqs|Ref|Refs|Dr|Prof|vs|etc|ca|cf|No|Vol|approx|wt|vol)\.", re.I)
CONNECTORS_EN = ("however", "moreover", "furthermore", "notably", "importantly", "additionally", "consequently", "collectively", "taken together", "meanwhile")
CONNECTORS_ZH = ("值得注意的是", "需要指出的是", "综上所述", "总而言之", "基于此", "由此可见", "此外", "然而")
LOCAL_PATH_RE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/]|\\\\|/(?:Users|home|tmp)/)[^<>\r\n\t \"')]+")
PLACEHOLDER_RES = (
    re.compile(r"\b(?:TBD|TODO|FIXME|XXX)\b|(?<!\?)\?\?(?!\?)"),
    re.compile(r"\[[^\]]*(?:to be inserted|to be confirmed|citation needed|insert here|待填入|待确认|待补充)[^\]]*\]", re.I),
    re.compile(r"\b(?:As requested,|Here is the revised|I have updated the manuscript|Sure, here is)\b|以下是修改后的", re.I),
)
UNIT_CANON = {"℃": "°C", "µm": "μm", "um": "μm", "µg": "μg", "ug": "μg", "µL": "μL", "uL": "μL", "µmol": "μmol", "µM": "μM", "µA": "μA", "µs": "μs"}
CMP_CANON = {"<=": "≤", ">=": "≥"}


def mk_finding(sev: str, rule_id: str, section: str, line: int, col: int, snippet: str, msg: str, fix: str) -> dict[str, object]:
    return {"severity": sev, "rule_id": rule_id, "section": section, "line": line, "col": col, "snippet": snippet[:90], "message": msg, "remediation": fix}


def _expand_years(years_str: str) -> list[str]:
    out, base = [], ""
    for tok in (t.strip() for t in re.split(r"[,，]", years_str) if t.strip()):
        if re.fullmatch(_io.YEAR_PAT, tok): base = tok[:4]; out.append(tok)
        elif re.fullmatch(r"[a-z]", tok) and base: out.append(f"{base}{tok}")
    return out


def _valid_zh_author(name: str) -> bool:
    base = name[:-1] if name.endswith("等") else name
    return all(2 <= len(p) <= 4 and p not in ZH_NON_AUTH and p[0] not in "本该此其某各第" and p[-1] not in "年月日期区省市国组层法率量度值表图式节章" for p in re.split(r"[和与、]", base))


def _expand_num_cites(inner: str) -> list[int] | None:
    nums: list[int] = []
    for tok in (t.strip() for t in re.split(r"[,，]", inner) if t.strip()):
        if (mr := re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", tok)):
            lo, hi = int(mr.group(1)), int(mr.group(2))
            if not (1 <= lo <= hi <= 500 and hi - lo <= 50): return None
            nums.extend(range(lo, hi + 1))
        elif tok.isdigit() and 1 <= int(tok) <= 500:
            nums.append(int(tok))
        else:
            return None
    return nums or None


def extract_fidelity_tokens(raw_text: str, is_tex: bool = False) -> dict[str, object]:
    parsed = _io.split_sections_and_mask(raw_text, is_tex=is_tex)
    fenced_lines: set[int] = set(parsed["fenced_lines"])
    b_lines = str(parsed["body_only_text"]).split("\n")
    un_fenced = "\n".join((" " * len(b_lines[i]) if (i + 1) in fenced_lines else b_lines[i]) for i in range(len(b_lines)))
    base_view = _io.blank_preserve_nl(
        _io.blank_preserve_nl(un_fenced, _io.TEX_VERBATIM_RE),
        re.compile(r"(?s)\$\$.*?\$\$|\\\[.*?\\\]|(?<!\\)\$(?!\s)([^\n$]*?\S)(?<!\\)\$|\\\(.*?\\\)|`[^`\n]+`"),
    )
    if is_tex:
        base_view = _io.blank_preserve_nl(base_view, re.compile(r"(?m)(?<!\\)%[^\n]*"))
        base_view = _io.blank_preserve_nl(base_view, re.compile(r"(?s)\\begin\{(?:equation\*?|align\*?|gather\*?|thebibliography)\}.*?\\end\{[A-Za-z*]+\}"))
    cite_view = "\n".join((" " * len(ln) if ln.strip().startswith("|") else ln) for ln in base_view.split("\n"))

    cites: Counter[str] = Counter()
    cite_spans: list[tuple[int, int]] = []
    for m in LATEX_CITE_RE.finditer(cite_view):
        cite_spans.append((m.start(), m.end()))
        for k in (x.strip() for x in m.group(1).split(",") if x.strip()): cites[f"\\cite{{{k}}}"] += 1
    for m in _io.EN_AUTH_RE.finditer(cite_view):
        au = re.sub(r"\s*&\s*", " and ", re.sub(r"\s+", " ", m.group(1).strip()))
        if au.split()[0].lower() in NON_AUTHOR_LOW: continue
        cite_spans.append((m.start(), m.end()))
        for y in _expand_years(m.group(2)): cites[f"{au}, {y}"] += 1
    zh_spans: list[tuple[int, int]] = []
    for mb in ZH_PAREN_BLK_RE.finditer(cite_view):
        hit = False
        for seg in re.split(r"[;；]", mb.group(1)):
            if (mi := _io.ZH_PAREN_ITEM_RE.match(seg)) and _valid_zh_author(mi.group(1)):
                hit = True; zau = re.sub(r"[与、]", "和", mi.group(1).strip())
                for y in _expand_years(mi.group(2)): cites[f"{zau}, {y}"] += 1
        if hit: zh_spans.append((mb.start(), mb.end())); cite_spans.append((mb.start(), mb.end()))
    for mn in ZH_NARR_RE.finditer(cite_view):
        if any(s <= mn.start(1) < e for s, e in zh_spans) or not _valid_zh_author(mn.group(1)): continue
        zau = re.sub(r"[与、]", "和", mn.group(1).strip())
        cite_spans.append((mn.start(1), mn.end()))
        for y in _expand_years(mn.group(2)): cites[f"{zau}, {y}"] += 1
    for ln_m in re.finditer(r"(?m)^.*$", cite_view):
        line = ln_m.group(0)
        if re.match(r"^\s*\[\d+\]:", line) or line.strip().startswith("|"): continue
        for mc in NUM_BRACKET_RE.finditer(line):
            if (exp := _expand_num_cites(mc.group(1))):
                cite_spans.append((ln_m.start() + mc.start(), ln_m.start() + mc.end()))
                for n in exp: cites[f"[{n}]"] += 1

    disp: Counter[str] = Counter()
    disp_spans: list[tuple[int, int]] = []
    for md in _io.DISPLAY_RE.finditer(base_view):
        disp_spans.append((md.start(), md.end()))
        pf = re.sub(r"\s+", " ", md.group("prefix").lower().rstrip("."))
        for sw, dw in (("figures", "fig"), ("figure", "fig"), ("figs", "fig"), ("tables", "table"), ("equations", "eq"), ("equation", "eq"), ("eqs", "eq")):
            pf = pf.replace(sw, dw)
        disp[f"{pf} {md.group('id').lower()}{(md.group('subp') or '').strip('()').lower()}"] += 1

    chars = list(base_view)
    for s, e in cite_spans + disp_spans:
        for pos in range(s, min(e, len(chars))):
            if chars[pos] != "\n": chars[pos] = " "
    num_clean = SAMPLE_ID_RE.sub(" ", DOI_RE.sub(" ", _io.URL_RE.sub(" ", "".join(chars)))).replace("\u2212", "-")
    nums: Counter[str] = Counter()
    for mq in QUANT_RE.finditer(num_clean):
        cmp_s = CMP_CANON.get(mq.group("cmp") or "", mq.group("cmp") or "")
        num_s = (mq.group("n1") or mq.group("n2") or "").replace(",", "")
        if num_s.startswith("+"): num_s = num_s[1:]
        if num_s.startswith("."): num_s = "0" + num_s
        elif num_s.startswith("-."): num_s = "-0" + num_s[1:]
        unit_raw = mq.group("u1") or mq.group("u2") or ""
        unit_s = UNIT_CANON.get(unit_raw, unit_raw)
        tok = f"{cmp_s}{num_s}" + (f" {unit_s}" if unit_s and unit_s != "%" else unit_s)
        nums[tok] += 1

    prose = str(parsed["pure_prose"])
    return {
        "citations": cites, "numbers": nums, "display_refs": disp,
        "negation": len(NEGATION_RE.findall(prose)), "direction": len(DIRECTION_RE.findall(prose)),
        "hedges": len(HEDGE_RE.findall(prose)), "assertive": len(ASSERTIVE_RE.findall(prose)),
    }


def compute_section_profiles(raw_text: str, is_tex: bool = False, allowed_parens: set[str] | None = None) -> dict[str, dict[str, object]]:
    parsed = _io.split_sections_and_mask(raw_text, is_tex=is_tex)
    prose_lines, roles, cjk_dom = str(parsed["pure_prose"]).split("\n"), list(parsed["line_roles"]), bool(parsed["cjk_dominant"])
    buckets: dict[str, list[str]] = {"overall": []}
    for i, pln in enumerate(prose_lines):
        if roles[i] not in {"references", "declarations"}:
            buckets["overall"].append(pln); buckets.setdefault(roles[i], []).append(pln)
    out: dict[str, dict[str, object]] = {}
    for sec, sec_lines in buckets.items():
        txt = "\n".join(sec_lines)
        safe = ABBREV_DOT_RE.sub(lambda m: m.group(0)[:-1] + "_", txt)
        sents = [s.strip() for s in re.split(r"(?<=[。！？])\s*|(?<=[.!?])\s+|\n{2,}", safe) if s.strip()]
        lens = [len(re.findall(r"[\u4e00-\u9fff]", s)) if cjk_dom else len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", s)) for s in sents]
        lens = [x for x in lens if x >= 3]
        scale = len(re.findall(r"[\u4e00-\u9fff]", txt)) if cjk_dom else len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", txt))
        if not lens or scale == 0: continue
        sl = sorted(lens)
        non_std_p = sum(1 for m in re.finditer(r"[（(]([^（）()\n]{1,260})[）)]", txt) if not _io.is_standard_paren(m.group(1), allowed_parens))
        conns = sum(len(re.findall(rf"\b{re.escape(c)}\b", txt.lower())) for c in CONNECTORS_EN) + sum(txt.count(c) for c in CONNECTORS_ZH)
        out[sec] = {
            "language": "zh" if cjk_dom else "en", "scale": scale, "sentences": len(sl),
            "sent_median": round(float(statistics.median(sl)), 2), "sent_p25": sl[len(sl) // 4], "sent_p75": sl[(len(sl) * 3) // 4],
            "parens_per_1k": round(non_std_p * 1000.0 / scale, 2), "connectors_per_1k": round(conns * 1000.0 / scale, 2),
        }
    return out


def run_compare_docs(before_doc: dict[str, object], after_doc: dict[str, object], check_modality: bool = False) -> dict[str, object]:
    b_tok = extract_fidelity_tokens(str(before_doc["text"]), is_tex=bool(before_doc["is_tex"]))
    a_tok = extract_fidelity_tokens(str(after_doc["text"]), is_tex=bool(after_doc["is_tex"]))
    def _diff(c1, c2):
        return ({k: c1[k] - c2[k] for k in sorted(c1) if c1[k] > c2[k]}, {k: c2[k] - c1[k] for k in sorted(c2) if c2[k] > c1[k]})
    num_m, num_a = _diff(b_tok["numbers"], a_tok["numbers"])
    cit_m, cit_a = _diff(b_tok["citations"], a_tok["citations"])
    dsp_m, dsp_a = _diff(b_tok["display_refs"], a_tok["display_refs"])
    flags, mod_fail = [], False
    for key, label in (("negation", "Negation"), ("direction", "Trend-direction"), ("hedges", "Hedge"), ("assertive", "Assertive")):
        bv, av = int(b_tok[key]), int(a_tok[key])
        if bv != av:
            flags.append(f"{label} count shifted ({bv} -> {av})")
            if check_modality and key in {"negation", "assertive", "hedges"}: mod_fail = True
    return {
        "mode": "compare", "before": before_doc["path"], "after": after_doc["path"],
        "hard_gate_passed": not any((num_m, num_a, cit_m, cit_a, dsp_m, dsp_a, mod_fail)),
        "hard_checks": {"numbers": {"missing": num_m, "added": num_a}, "citations": {"missing": cit_m, "added": cit_a}, "display_refs": {"missing": dsp_m, "added": dsp_a}},
        "advisory_flags": flags,
        "preference_note": "Promote style deltas to AUTHOR-VOICE.md only if edits are author-authored (not reviewer compromises) and explicitly confirmed.",
    }


def run_ref_profile(docs: list[dict[str, object]]) -> dict[str, object]:
    agg: dict[str, list[dict[str, object]]] = {}
    per_paper = []
    for d in docs:
        profs = compute_section_profiles(str(d["text"]), is_tex=bool(d["is_tex"]))
        per_paper.append({"path": d["path"], "sections": profs})
        for sec, pr in profs.items(): agg.setdefault(sec, []).append(pr)
    sections_summary = {
        sec: {
            "paper_count": len(items),
            "sent_median_range": [min(float(x["sent_median"]) for x in items), max(float(x["sent_median"]) for x in items)],
            "sent_p25_min": min(int(x["sent_p25"]) for x in items), "sent_p75_max": max(int(x["sent_p75"]) for x in items),
            "parens_per_1k_max": max(float(x["parens_per_1k"]) for x in items), "connectors_per_1k_max": max(float(x["connectors_per_1k"]) for x in items),
        }
        for sec, items in agg.items()
    }
    return {"schema_version": 1, "mode": "ref-profile", "papers": per_paper, "sections": sections_summary}


def run_submission_check(main_doc: dict[str, object], supp_docs: list[dict[str, object]], xlsx_docs: list[dict[str, object]], hl_doc: dict[str, object] | None, cfg: dict[str, object], double_blind: bool, cfg_explicit: bool = False) -> dict[str, object]:
    issues: list[dict[str, object]] = []
    main_txt = str(main_doc["text"])
    parsed_main = _io.split_sections_and_mask(main_txt, is_tex=bool(main_doc["is_tex"]))
    roles, sec_starts, cjk_dom = list(parsed_main["line_roles"]), dict(parsed_main["section_starts"]), bool(parsed_main["cjk_dominant"])
    pure_lines = str(parsed_main["pure_prose"]).split("\n")
    abs_txt = "\n".join(pure_lines[i] for i, r in enumerate(roles) if r == "abstract")
    if abs_txt.strip():
        abs_cnt = len(re.findall(r"[\u4e00-\u9fff]", abs_txt)) if cjk_dom else len(re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", abs_txt))
        lim = int(cfg.get("abstract_max_words", 250))
        if lim > 0 and abs_cnt > lim:
            issues.append(mk_finding("ERROR", "E007_ABSTRACT_WORD_LIMIT", "abstract", int(sec_starts.get("abstract", 1)), 1, f"count={abs_cnt}", f"Abstract length {abs_cnt} exceeds limit {lim}", "Condense abstract within venue limit"))

    prose_docs = [main_doc, *supp_docs]
    every_doc = [*prose_docs, *xlsx_docs, *([hl_doc] if hl_doc is not None else [])]
    supp_forms = set()
    for d in prose_docs:
        txt = str(d["text"])
        for label, pat in (("Fig. S", r"\bFigs?\.?\s*S\d+"), ("Supplementary Figure", r"\bSupplementary\s+Figures?\s+\d+"), ("Extended Data Fig.", r"\bExtended\s+Data\s+Figs?\.?\s*\d+"), ("附图", r"附图\s*\d+")):
            if re.search(pat, txt, re.I): supp_forms.add(label)
    for d in every_doc:
        txt, dbase = str(d["text"]), os.path.basename(str(d["path"]))
        for m in LOCAL_PATH_RE.finditer(txt):
            ln, col = _io.offset_to_line_col(txt, m.start())
            issues.append(mk_finding("ERROR", "S001_LOCAL_PATH_LEAK", "submission", ln, col, m.group(0), f"Local path leaked in {dbase}", "Strip local disk path before submission"))
        for pat in PLACEHOLDER_RES:
            for m in pat.finditer(txt):
                ln, col = _io.offset_to_line_col(txt, m.start())
                issues.append(mk_finding("ERROR", "S002_EXPORT_RESIDUE", "submission", ln, col, m.group(0), f"Unresolved placeholder or AI residue in {dbase}", "Clean draft marker"))
    if len(supp_forms) >= 2:
        issues.append(mk_finding("ERROR", "S003_MIXED_SUPP_NAMING", "submission", 1, 1, ", ".join(sorted(supp_forms)), f"Mixed supplementary figure naming styles: {sorted(supp_forms)}", "Unify to target journal prefix"))
    elif cfg_explicit and len(supp_forms) == 1:
        exp_sf = str(cfg.get("supp_figure_prefix", "")).strip()
        used = next(iter(supp_forms))
        if exp_sf and not used.lower().startswith(exp_sf.lower().rstrip(".")):
            issues.append(mk_finding("WARN", "S003_VENUE_PREFIX_MISMATCH", "submission", 1, 1, used, f"Used '{used}' differs from configured supp_figure_prefix '{exp_sf}'", "Align supplementary prefix with venue config"))

    for cap_m in re.finditer(r"(?m)^\s*(?:\*{1,2})?(Fig(?:ure)?\.?|图)\s*(S?\d+)\s*[.:：|][^\n]*(?:\n(?![ \t]*$|\s*(?:#|\*{0,2}(?:Fig|Table|图|表)\s*S?\d))[^\n]+)*", main_txt, re.I):
        fig_num = cap_m.group(2).lower()
        panels = sorted(set(re.findall(r"\(([a-l])\)", cap_m.group(0).lower())))
        if len(panels) >= 2:
            body_wo = main_txt[:cap_m.start()] + main_txt[cap_m.end():]
            for pan in panels:
                if not re.search(rf"(?:fig(?:ure)?s?\.?|图)\s*{re.escape(fig_num)}\s*\(?{pan}\)?\b|\b{re.escape(fig_num)}\s*\({pan}\)", body_wo, re.I):
                    ln, _ = _io.offset_to_line_col(main_txt, cap_m.start())
                    issues.append(mk_finding("WARN", "S004_SUBFIGURE_UNMENTIONED", "results", ln, 1, f"Fig {fig_num}({pan})", f"Subfigure panel ({pan}) in caption not cited in body text", "Mention panel in body or remove unused label"))

    def _norm_sid(raw_id: str) -> str:
        return re.sub(r"[\s.]+", "", raw_id.lower()).replace("supplementaryfigure", "figs").replace("extendeddatafig", "figs").replace("extendeddatafigure", "figs").replace("figure", "fig").replace("supplementarytable", "tables").replace("extendeddatatable", "tables")

    supp_item_pat = r"(?:(?:Supplementary|Extended\s+Data)\s+(?:Fig(?:ure)?\.?|Table)\s+\d+|(?:Fig(?:ure)?\.?|Table)\s*S\d+|(?:附图|附表)\s*\d+)"
    main_srefs = {_norm_sid(m.group(0)) for m in re.finditer(rf"\b{supp_item_pat}", main_txt, re.I)}
    if main_srefs and not supp_docs and not xlsx_docs:
        issues.append(mk_finding("WARN", "S005_SUPP_UNVERIFIED", "submission", 1, 1, ", ".join(sorted(main_srefs)), "Main text cites supplementary items, but no --supp/--excel-xlsx files supplied", "Pass supplementary files to verify item definitions"))
    elif (supp_docs or xlsx_docs) and main_srefs:
        supp_def = set()
        def_line_re = re.compile(rf"^[ ]{{0,3}}(?:#{{1,6}}[ \t]+(?P<hitem>{supp_item_pat})\b|\*{{0,2}}(?P<citem>{supp_item_pat})\*{{0,2}}[ \t]*(?:$|[.:：|—\-]))", re.I)
        for sd in supp_docs:
            sd_lns = str(sd["text"]).split("\n")
            sd_fnc = _io.scan_md_blocks(sd_lns, is_tex=bool(sd.get("is_tex")))[1]
            supp_def.update(_norm_sid(ms.group("hitem") or ms.group("citem")) for i_l, s_l in enumerate(sd_lns, 1) if i_l not in sd_fnc and (ms := def_line_re.match(s_l.expandtabs(4))))
        for xd in xlsx_docs:
            for sh in (xd.get("sheet_headers") if "sheet_headers" in xd else xd.get("sheets", [])):
                supp_def.update(_norm_sid(mx.group("hitem") or mx.group("citem")) for sl in str(sh).split("\n") if (mx := def_line_re.match(sl.strip())))
        for rk in sorted(main_srefs - supp_def):
            issues.append(mk_finding("ERROR", "S005_MISSING_SUPP_ITEM", "submission", 1, 1, rk, f"Main text cites '{rk}' but no matching title/sheet defined in supplements", "Define missing item in supplement or fix numbering"))

    if re.search(r"\bEq(?:uation)?\.?\s*\(?\d+\.\d+\)?", main_txt) and re.search(r"\bEq(?:uation)?\.?\s*\([1-9]\d*\)", main_txt):
        issues.append(mk_finding("WARN", "S006_MIXED_EQ_NUMBERING", "submission", 1, 1, "Eq.(x.y) vs Eq.(z)", "Mixed section-numbered and flat equation numbering", "Unify equation numbering format"))

    for req_d in cfg.get("required_declarations", []):
        if isinstance(req_d, str) and req_d.strip() and not re.search(re.escape(req_d.strip()), main_txt, re.I):
            issues.append(mk_finding("ERROR", "S007_MISSING_DECLARATION", "declarations", 1, 1, req_d, f"Required declaration '{req_d}' missing", "Add required journal declaration"))

    if hl_doc is not None:
        bullets = [re.sub(r"^(?:[-*•]\s+|\d+[.)]\s+)", "", ln.strip()) for ln in str(hl_doc["text"]).split("\n") if ln.strip() and not re.match(r"^(?:#|highlights?\b|研究亮点)", ln.strip(), re.I)]
        if not (3 <= len(bullets) <= 5):
            issues.append(mk_finding("ERROR", "S008_HIGHLIGHTS_COUNT", "highlights", 1, 1, f"count={len(bullets)}", f"Highlights has {len(bullets)} items (expected 3-5)", "Adjust Highlights to 3-5 bullets"))
        for idx, b in enumerate(bullets, start=1):
            if len(b) > 85:
                issues.append(mk_finding("ERROR", "S009_HIGHLIGHTS_LENGTH", "highlights", idx, 1, b[:60], f"Highlight {idx} is {len(b)} chars (limit 85)", "Shorten Highlight bullet to <= 85 chars"))

    if double_blind or bool(cfg.get("double_blind", False)):
        for d in every_doc:
            dname, txt = os.path.basename(str(d["path"])), str(d["text"])
            for au in d.get("ooxml_authors", []):
                issues.append(mk_finding("ERROR", "S010_BLIND_METADATA_LEAK", "double-blind", 1, 1, str(au), f"OOXML metadata exposes author identity in {dname}: {au}", "Strip document author properties"))
            for pat, msg in (
                (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "Email exposed in double-blind file"),
                (re.compile(r"\b(?:Grant\s+No\.?|NSFC|National\s+Natural\s+Science\s+Foundation)\b|国家自然科学基金", re.I), "Funding grant exposed in double-blind file"),
                (re.compile(r"https?://(?:www\.)?(?:github\.com/(?!anonymous\b)[A-Za-z0-9_.-]+|orcid\.org/\d)", re.I), "Identifying repo/ORCID URL in double-blind file"),
                (re.compile(r"\b(?:in\s+our\s+(?:previous|earlier)\s+(?:work|study|paper)|we\s+previously\s+(?:showed|reported))\b|我们前期的研究", re.I), "Self-identifying citation phrasing"),
            ):
                for m in pat.finditer(txt):
                    ln, col = _io.offset_to_line_col(txt, m.start())
                    issues.append(mk_finding("ERROR", "S010_BLIND_IDENTITY_LEAK", "double-blind", ln, col, m.group(0), f"{msg} ({dname})", "Anonymize or redact for double-blind review"))

    errs = sum(1 for x in issues if x["severity"] == "ERROR")
    return {"mode": "submission-check", "path": main_doc["path"], "error_count": errs, "warn_count": len(issues) - errs, "findings": issues}
