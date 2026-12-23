#!/usr/bin/env python3
"""Read-only probe, 3-checkpoint router, and figure-ledger auditor for RDA bridge."""

from __future__ import annotations
import argparse, importlib.util, json, os, re, sys

sys.dont_write_bytecode = True

DEFAULT_RDA_DIR = os.path.join(os.path.expanduser("~"), ".gemini", "config", "plugins", "research-drawing-assistant")
ENV_RDA_DIR = "ARS_RDA_PLUGIN_DIR"
SUBSKILLS = ("rda-editable-figure", "rda-chart-digitize", "rda-concept-figure", "rda-photo-figure", "rda-origin", "rda-python-plot", "rda-visio")
CHECKPOINTS = ("evidence-first", "method-to-diagram", "post-draft")
QUANT_OK_MODULES = frozenset({"rda-origin", "rda-python-plot", "native-table"})
REQUIRED_COLS = frozenset({"figure_id", "checkpoint", "source_type", "rda_module", "asset_path", "visual_checked", "note"})
ROUTE_SPECS: dict[str, tuple[str, str, str, str]] = {
    "origin-plot": ("evidence-first", "rda-origin", "raw_data CSV/Excel + VENUE-PROFILE.md", "OPJU + PNG -> lock into MANUSCRIPT-CONTEXT.md before drafting Results"),
    "python-plot": ("evidence-first", "rda-python-plot", "raw_data CSV/Excel + VENUE-PROFILE.md", "SVG/PDF + PNG + reproducible script -> lock into MANUSCRIPT-CONTEXT.md"),
    "photo-illustration": ("evidence-first", "rda-photo-figure", "apparatus_photo + component confirmation", "scientific illustration (and optional PPT) -> lock component terms for Methods"),
    "chart-digitize": ("evidence-first", "rda-chart-digitize", "published literature chart screenshot + source citation", "digitized_approximation CSV + overlay check (literature comparison ONLY, never raw_data)"),
    "visio-diagram": ("method-to-diagram", "rda-visio", "finalized plan/Methods text with locked symbols & modules", "native VSDX + PNG -> verify labels match Methods text 1:1"),
    "concept-figure": ("method-to-diagram", "rda-concept-figure", "finalized mechanism/workflow text + communicative intent", "schematic image (optional editable PPT) -> verify zero invented mechanism steps"),
    "editable-rebuild": ("method-to-diagram", "rda-editable-figure", "reference image/PDF or generated schematic + target app", "editable PPTX/SVG/drawio/PSD/AI/VSDX -> visual inspection at journal column width"),
    "graphical-abstract": ("post-draft", "rda-concept-figure", "finalized manuscript core contribution + VENUE-PROFILE.md", "Graphical Abstract image -> final visual check before submission"),
    "revision-edit": ("post-draft", "rda-editable-figure|rda-origin|rda-visio|rda-python-plot", "existing figure project + user save_mode (overwrite vs save-as)", "updated figure -> run writing_style_check.py submission-check"),
}
COL_ALIASES = {
    "figure_id": "figure_id", "图号": "figure_id", "图表编号": "figure_id", "checkpoint": "checkpoint", "stage": "checkpoint", "路口": "checkpoint", "阶段": "checkpoint",
    "source_type": "source_type", "source": "source_type", "数据来源": "source_type", "来源类型": "source_type", "rda_module": "rda_module", "module": "rda_module", "绘图模块": "rda_module",
    "asset_path": "asset_path", "path": "asset_path", "file": "asset_path", "文件路径": "asset_path", "visual_checked": "visual_checked", "checked": "visual_checked", "视觉复检": "visual_checked",
    "locked_terms_or_note": "note", "note": "note", "notes": "note", "锁定术语与备注": "note", "备注": "note",
}
CP_ALIASES = {"evidence-first": "evidence-first", "method-to-diagram": "method-to-diagram", "post-draft": "post-draft", "写前立骨": "evidence-first", "以文定图": "method-to-diagram", "定稿返修": "post-draft"}
SRC_ALIASES = {
    "raw_data": "raw_data", "quantitative": "raw_data", "实测数据": "raw_data", "原始数据": "raw_data", "apparatus_photo": "apparatus_photo", "photo": "apparatus_photo", "实物照片": "apparatus_photo",
    "digitized_approximation": "digitized_approximation", "digitized": "digitized_approximation", "截图提数": "digitized_approximation", "数字化近似": "digitized_approximation",
    "method_text": "method_text", "manuscript_summary": "manuscript_summary", "reference_figure": "reference_figure", "方法文本": "method_text", "全文摘要": "manuscript_summary", "参考图": "reference_figure",
}
MOD_ALIASES = {**{s: s for s in SUBSKILLS}, "native-table": "native-table", "原生三线表": "native-table", "三线表": "native-table", "实物转绘": "rda-photo-figure", "文生图": "rda-concept-figure", "截图提数": "rda-chart-digitize", "可编辑重建": "rda-editable-figure"}
CITE_HINT_RE = re.compile(r"(\[\d+(?:\s*[-–,]\s*\d+)*\]|10\.\d{4,9}/\S+|\\cite[a-zA-Z*]*\{[^}]+\}|\b[A-Z][A-Za-z'\-]+(?:\s+et\s+al\.?)?\s*(?:,\s*|\(\s*)(?:19|20)\d{2}[a-z]?\b|[（(][^）)\n]{1,50}(?:19|20)\d{2}[a-z]?[）)]|(?:引自|重构自|数字化自|摘自|adapted\s+from|digitized\s+from)\s*\S+)", re.I)
_RNG = r"(?:--|[–—−\-~～])"
_SUBP = rf"(?:[a-l](?:\s*{_RNG}\s*[a-l])?|\([a-l]\)(?:\s*{_RNG}\s*\([a-l]\))?|\([a-l](?:\s*{_RNG}\s*[a-l])?\))"
_SEP = r"(?:\s*[,，、]\s*(?:and|&)\s+|\s*[,，、]\s*|\s+(?:and|&)\s+|\s*[和与]\s*)"
_ITEM = rf"[Ss]?[1-9]\d*(?:{_SUBP})?"
_PF = r"(?:(?:Extended\s+Data|Supplementary|Supplemental|Suppl\.?)\s+)?(?:Fig(?:ure)?s?\.?|Tables?)|附图|附表|(?<![地发代列图试意版量水电秒手制绘插原底])(?:图|表)"
PLURAL_FIG_RE = re.compile(rf"(?<![A-Za-z])(?P<pf>{_PF})[\s~]*(?P<nums>{_ITEM}(?:(?:{_SEP}|\s*{_RNG}\s*){_ITEM})*)(?![A-Za-z0-9%°℃年月日篇处个次])", re.I)
SINGLE_ITEM_RE = re.compile(rf"^([Ss]?)([1-9]\d*)(?:{_SUBP})?$", re.I)
RANGE_ITEM_RE = re.compile(rf"^([Ss]?)([1-9]\d*)(?:{_SUBP})?\s*{_RNG}\s*([Ss]?)([1-9]\d*)(?:{_SUBP})?$", re.I)


def _load_carrier_io():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "writing_carrier_io.py")
    if (ex := sys.modules.get("writing_carrier_io")) is not None and os.path.normcase(os.path.abspath(getattr(ex, "__file__", "") or "")) == os.path.normcase(path):
        return ex
    if (spec := importlib.util.spec_from_file_location("writing_carrier_io", path)) is None or spec.loader is None:
        raise ImportError(f"Cannot load writing_carrier_io.py from {path}")
    mod = importlib.util.module_from_spec(spec); sys.modules["writing_carrier_io"] = mod; spec.loader.exec_module(mod); return mod


_io = _load_carrier_io()
ProbeInputError = _io.StyleInputError
_inspect_raw = _io._archive.inspect_path
_safe_seg = _io._inputs.is_safe_windows_segment


def _canon_real(path: str) -> str:
    real_p = os.path.realpath(os.path.abspath(path))
    if os.name == "nt" and real_p.startswith("\\\\?\\") and len(real_p) >= 7 and real_p[5:7] == ":\\":
        real_p = real_p[4:]
    return os.path.normcase(real_p)


def _validate_local_path(raw: str, label: str, *, require_abs: bool) -> str:
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw: raise ProbeInputError(f"{label}: empty or NUL path rejected")
    if raw.startswith(("\\\\", "//")): raise ProbeInputError(f"{label}: UNC or device path rejected: {raw}")
    drv, tail = os.path.splitdrive(raw)
    if os.name == "nt":
        if drv:
            if not (len(drv) == 2 and drv[0].isascii() and drv[0].isalpha() and drv[1] == ":" and tail and tail[0] in "\\/"):
                raise ProbeInputError(f"{label}: drive-relative or invalid drive path rejected: {raw}")
        elif require_abs or tail.startswith(("\\", "/")):
            raise ProbeInputError(f"{label}: absolute drive path required (rooted/relative rejected): {raw}")
    elif require_abs and not raw.startswith("/"):
        raise ProbeInputError(f"{label}: absolute path required: {raw}")
    for seg in (s for s in tail.replace("\\", "/").split("/") if s and s not in (".", "..")):
        if not _safe_seg(seg): raise ProbeInputError(f"{label}: unsafe path segment {seg!r} in {raw}")
    norm = os.path.normpath(os.path.abspath(raw))
    _, ntail = os.path.splitdrive(norm)
    for seg in (s for s in ntail.replace("\\", "/").split("/") if s):
        if not _safe_seg(seg): raise ProbeInputError(f"{label}: unsafe normalized segment {seg!r} in {raw}")
    return norm


def _read_bounded_utf8(base_dir: str, rel_parts: tuple[str, ...], max_bytes: int = 2 * 1024 * 1024) -> str | None:
    cur = base_dir
    for part in rel_parts:
        cur = os.path.join(cur, part)
        exists, is_rep = _inspect_raw(cur)
        if is_rep: raise ProbeInputError(f"Reparse point or symlink rejected: {cur}")
        if not exists: return None
    if not os.path.isfile(cur) or os.path.getsize(cur) > max_bytes: return None
    with open(cur, "rb") as fh: return fh.read().decode("utf-8", errors="replace")


def probe_rda(rda_dir: str | None = None, no_default_fallback: bool = False, require_venv: bool = False) -> dict[str, object]:
    env_v = os.environ.get(ENV_RDA_DIR, "").strip()
    raw_dir, source = (rda_dir, "--rda-dir") if rda_dir is not None else ((env_v, f"$env:{ENV_RDA_DIR}") if env_v else ((None, "unconfigured") if no_default_fallback else (DEFAULT_RDA_DIR, "default")))
    if raw_dir is None:
        return {"mode": "probe", "status": "NOT_CONFIGURED", "exit_code": 1, "source": source, "rda_dir": "", "errors": ["RDA directory not configured"], "remediation": f"Pass --rda-dir or set $env:{ENV_RDA_DIR}"}
    try:
        abs_dir = _validate_local_path(raw_dir, source, require_abs=True)
        exists = _io.check_no_reparse(abs_dir, source)
    except (ProbeInputError, ValueError, OSError) as exc:
        return {"mode": "probe", "status": "UNSAFE_PATH", "exit_code": 2, "source": source, "rda_dir": raw_dir, "errors": [str(exc)], "remediation": "Provide a local absolute non-symlink directory"}
    if not exists or not os.path.isdir(abs_dir):
        return {"mode": "probe", "status": "NOT_INSTALLED", "exit_code": 1, "source": source, "rda_dir": abs_dir, "errors": [f"Directory not found: {abs_dir}"], "remediation": "Install research-drawing-assistant plugin separately"}

    errors, version, author = [], "", ""
    try:
        pjson_txt = _read_bounded_utf8(abs_dir, ("plugin.json",))
        skill_txt = _read_bounded_utf8(abs_dir, ("skills", "research-drawing-assistant", "SKILL.md"))
        first_txt = _read_bounded_utf8(abs_dir, ("skills", "research-drawing-assistant", "references", "first-use.md"))
        attr_txt = _read_bounded_utf8(abs_dir, ("skills", "research-drawing-assistant", "references", "attribution-integrity.md"))
        cli_txt = _read_bounded_utf8(abs_dir, ("skills", "research-drawing-assistant", "scripts", "ppt_skill.py"))
        found_subs = [s for s in SUBSKILLS if _read_bounded_utf8(abs_dir, ("skills", "research-drawing-assistant", "subskills", s, "SKILL.md")) is not None]
        venv_rel = ("skills", "research-drawing-assistant", ".venv", "Scripts" if os.name == "nt" else "bin", "python.exe" if os.name == "nt" else "python")
        venv_cur, venv_ok, venv_rep = abs_dir, True, False
        for vp in venv_rel:
            venv_cur = os.path.join(venv_cur, vp)
            vex, vrep = _inspect_raw(venv_cur)
            if vrep or not vex: venv_ok, venv_rep = False, bool(vrep); break
        venv_ready = venv_ok and os.path.isfile(venv_cur)
    except (ProbeInputError, _io._archive.ArchiveError, ValueError, OSError) as exc:
        return {"mode": "probe", "status": "UNSAFE_PATH", "exit_code": 2, "source": source, "rda_dir": abs_dir, "errors": [str(exc)], "remediation": "Remove symlinks/reparse points inside external plugin directory"}

    if pjson_txt is None: errors.append("Missing plugin.json")
    else:
        try:
            pdata = json.loads(pjson_txt)
            if not isinstance(pdata, dict) or pdata.get("name") != "research-drawing-assistant": errors.append("plugin.json name must be 'research-drawing-assistant'")
            else: version, author = str(pdata.get("version", "")), str(pdata.get("author", ""))
        except json.JSONDecodeError as exc: errors.append(f"Invalid plugin.json: {exc}")
    for lbl, txt in (("SKILL.md", skill_txt), ("references/first-use.md", first_txt), ("references/attribution-integrity.md", attr_txt), ("scripts/ppt_skill.py", cli_txt)):
        if txt is None: errors.append(f"Missing required file: {lbl}")
    if (miss_s := [s for s in SUBSKILLS if s not in found_subs]): errors.append(f"Missing subskills: {', '.join(miss_s)}")

    welcome_norm = "欢迎使用AI科研葛师兄出品的ResearchDrawingAssistant——科研绘图助手"
    norm_s = lambda t: re.sub(r"[\s*]+", "", t or "")
    attr_ok = bool(skill_txt and first_txt and '品牌署名为“AI科研葛师兄”' in skill_txt and re.search(re.escape(welcome_norm) + r"[！!]", norm_s(skill_txt)) and re.search(re.escape(welcome_norm) + r"[！!]", norm_s(first_txt)))
    if not errors and not attr_ok: status, code = "ATTRIBUTION_MISSING", 1; errors.append("Author attribution integrity check failed in external SKILL.md or first-use.md")
    elif errors: status, code = "INCOMPLETE", 1
    elif require_venv and not venv_ready: status, code = "ENV_MISSING", 1; errors.append("Dedicated .venv python interpreter not ready (or symlinked)")
    else: status, code = "OK", 0
    return {"mode": "probe", "status": status, "exit_code": code, "source": source, "rda_dir": abs_dir, "version": version, "author": author, "attribution_intact": attr_ok, "subskills_ready": found_subs, "venv_ready": venv_ready, "venv_reparse_skipped": venv_rep, "errors": errors}


def route_task(checkpoint: str, figure_kind: str, source_type: str = "") -> dict[str, object]:
    rec_cp, mod, req_in, handoff = ROUTE_SPECS[figure_kind]
    st_raw = source_type.strip()
    st_can = SRC_ALIASES.get(st_raw.lower(), st_raw.lower()) if st_raw else ""
    if st_raw and st_raw.lower() not in SRC_ALIASES:
        raise ProbeInputError(f"Unsupported --source-type {source_type!r}; allowed: {', '.join(sorted({v for v in SRC_ALIASES.values()}))}")
    if st_can == "raw_data":
        if figure_kind == "chart-digitize":
            return {"mode": "route", "status": "BLOCKED_RULE", "exit_code": 1, "rule_id": "E003_DIGITIZED_UNATTRIBUTED", "checkpoint": checkpoint, "figure_kind": figure_kind, "message": "Chart-digitized values must be tagged 'digitized_approximation', never 'raw_data'."}
        if figure_kind not in {"origin-plot", "python-plot"}:
            return {"mode": "route", "status": "BLOCKED_RULE", "exit_code": 1, "rule_id": "E002_QUANT_GENERATIVE_FORBIDDEN", "checkpoint": checkpoint, "figure_kind": figure_kind, "message": "Quantitative raw_data must use origin-plot (rda-origin) or python-plot (rda-python-plot)."}
    advisories: list[str] = []
    if checkpoint != rec_cp:
        advisories.append(f"Recommended checkpoint for '{figure_kind}' is '{rec_cp}' (requested '{checkpoint}'); align stage order to avoid symbol drift or ungrounded Results prose.")
    if figure_kind == "chart-digitize":
        advisories.append("Mandatory tag: mark output as 'digitized_approximation' with source paper citation; never mix into raw_data/.")
    return {"mode": "route", "status": "OK", "exit_code": 0, "checkpoint": checkpoint, "recommended_checkpoint": rec_cp, "figure_kind": figure_kind, "rda_module": mod, "required_inputs": req_in, "downstream_handoff": handoff, "advisories": advisories}


def _canon_fig_ids(raw: str, *, for_ledger: bool = False) -> set[str]:
    s = raw.strip()
    if for_ledger:
        if re.fullmatch(r"(?:graphical\s+abstract|ga|图文摘要)", s, re.I): return {"ga:0"}
        if not PLURAL_FIG_RE.fullmatch(s): return set()
    out: set[str] = set()
    for m in (([PLURAL_FIG_RE.fullmatch(s)] if for_ledger else PLURAL_FIG_RE.finditer(s))):
        if m is None: continue
        pf_low = re.sub(r"\s+", " ", m.group("pf").lower().rstrip("."))
        is_tbl = "table" in pf_low or "表" in pf_low
        is_supp = any(k in pf_low for k in ("supplementary", "supplemental", "suppl", "extended data", "附"))
        for part in (p.strip() for p in re.split(_SEP, m.group("nums"), flags=re.I) if p.strip()):
            if (mr := RANGE_ITEM_RE.fullmatch(part)):
                lo, hi, s_flag = int(mr.group(2)), int(mr.group(4)), (is_supp or bool(mr.group(1) or mr.group(3)))
                if 1 <= lo <= hi and hi - lo <= 30:
                    kind = ("stable" if is_tbl else "sfig") if s_flag else ("table" if is_tbl else "fig")
                    out.update(f"{kind}:{n}" for n in range(lo, hi + 1))
            elif (ms := SINGLE_ITEM_RE.fullmatch(part)):
                kind = ("stable" if is_tbl else "sfig") if (is_supp or bool(ms.group(1))) else ("table" if is_tbl else "fig")
                out.add(f"{kind}:{int(ms.group(2))}")
    return out


def _split_md_row(line: str) -> list[str]:
    masked = re.sub(r"(?<!`)(`+)(?!`)([^\n]*?)(?<!`)\1(?!`)", lambda m: m.group(0).replace("\\", "\x02").replace("|", "\x01"), line.strip())
    masked = masked.replace("\\\\", "\x02").replace("\\|", "\x01")
    inner = masked[1:] if masked.startswith("|") else masked
    inner = inner[:-1] if inner.endswith("|") else inner
    return [c.replace("\x01", "|").replace("\x02", "\\").strip() for c in inner.split("|")]


def _mk(sev: str, rid: str, ln: int, snip: str, msg: str) -> dict[str, object]:
    return {"severity": sev, "rule_id": rid, "line": ln, "snippet": snip[:80], "message": msg}


def _parse_ledger_rows(path: str) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    issues: list[dict[str, object]] = []
    if path.lower().endswith(".json"):
        raw_rows = _io.parse_strict_json(path, "ledger").get("figures")
        if not isinstance(raw_rows, list) or not raw_rows: return [], [_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", 1, os.path.basename(path), "JSON ledger must contain non-empty 'figures' list")]
        rows = []
        for idx, item in enumerate(raw_rows, start=1):
            if not isinstance(item, dict): issues.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", idx, str(item), "Ledger entry must be an object")); continue
            row: dict[str, object] = {}
            bad = False
            for k, v in item.items():
                ck = COL_ALIASES.get(str(k).strip().lower(), str(k).strip().lower())
                if ck in row: issues.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", idx, str(k), f"Duplicate aliased column '{ck}'")); bad = True
                elif v is None: row[ck] = ""
                elif isinstance(v, bool):
                    if ck == "visual_checked": row[ck] = "yes" if v else "no"
                    else: issues.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", idx, f"{k}={v}", f"Boolean not allowed for '{ck}'")); bad = True
                elif isinstance(v, (str, int, float)): row[ck] = str(v).strip()
                else: issues.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", idx, str(k), f"Non-scalar value for '{ck}'")); bad = True
            if (miss := sorted(REQUIRED_COLS - set(row))): issues.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", idx, ",".join(miss), f"Missing required ledger keys: {', '.join(miss)}")); bad = True
            if not bad: row["_line"] = idx; rows.append(row)
        return rows, issues

    lines = str(_io.read_carrier(path, label="ledger", exts=(".md", ".txt", ".qmd", ".rmd"))["text"]).split("\n")
    _, blocked = _io.scan_md_blocks(lines, is_tex=False)
    for i in range(len(lines) - 1):
        if (i + 1) in blocked or "|" not in lines[i] or (i + 2) in blocked: continue
        hdr, sep = [COL_ALIASES.get(c.lower(), c.lower()) for c in _split_md_row(lines[i])], _split_md_row(lines[i + 1])
        if "figure_id" in hdr and len(sep) == len(hdr) and all(re.fullmatch(r":?-{1,}:?", s) for s in sep):
            if len(set(hdr)) != len(hdr) or not (REQUIRED_COLS <= set(hdr)):
                miss = sorted(REQUIRED_COLS - set(hdr))
                return [], [_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", i + 1, lines[i].strip(), f"Malformed ledger columns (duplicate header or missing: {', '.join(miss)})")]
            rows, j = [], i + 2
            while j < len(lines) and (j + 1) not in blocked and "|" in lines[j] and lines[j].strip():
                cells = _split_md_row(lines[j])
                if len(cells) != len(hdr): issues.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", j + 1, lines[j].strip(), f"Row has {len(cells)} cells, expected {len(hdr)}"))
                else: row = dict(zip(hdr, cells)); row["_line"] = j + 1; rows.append(row)
                j += 1
            if not rows and not issues: issues.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", i + 1, lines[i].strip(), "Figure ledger table has 0 data rows"))
            return rows, issues
    return [], [_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", 1, os.path.basename(path), "No valid Figure & Table Ledger Markdown table found")]


def audit_ledger(ledger_path: str, manuscript_path: str | None = None, check_assets: bool = False, workspace: str | None = None) -> dict[str, object]:
    abs_ledger = _io.check_safe_file(_validate_local_path(ledger_path, "ledger", require_abs=False), "ledger", exts=(".md", ".txt", ".qmd", ".rmd", ".json"))
    if workspace is not None:
        ws_base = _validate_local_path(workspace, "--workspace", require_abs=False)
        if not _io.check_no_reparse(ws_base, "--workspace") or not os.path.isdir(ws_base): raise ProbeInputError(f"Invalid or missing --workspace directory: {workspace}")
    else:
        ws_base = os.path.dirname(abs_ledger)
    ws_real = _canon_real(ws_base)
    abs_ms = _io.check_safe_file(_validate_local_path(manuscript_path, "--manuscript", require_abs=False), "--manuscript") if manuscript_path else None

    rows, findings = _parse_ledger_rows(abs_ledger)
    seen_ids, ledger_canon = set(), set()
    for r in rows:
        ln, fid = int(r.get("_line", 1)), str(r.get("figure_id", "")).strip()
        cids = _canon_fig_ids(fid, for_ledger=True)
        if not fid or not cids: findings.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", ln, fid or "<empty>", "Invalid or unrecognizable figure_id")); continue
        if cids & seen_ids: findings.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", ln, fid, f"Duplicate figure/table ID in ledger: {sorted(cids & seen_ids)}"))
        seen_ids.update(cids); ledger_canon.update(cids)
        cp_raw, st_raw, rm_raw = str(r.get("checkpoint", "")).strip().lower(), str(r.get("source_type", "")).strip().lower(), str(r.get("rda_module", "")).strip().lower()
        note, vchk, apath = str(r.get("note", "")).strip(), str(r.get("visual_checked", "")).strip().lower(), str(r.get("asset_path", "")).strip().strip("`").strip()
        if cp_raw not in CP_ALIASES: findings.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", ln, f"{fid}: checkpoint={cp_raw!r}", "Invalid checkpoint; expected evidence-first, method-to-diagram, or post-draft"))
        if st_raw not in SRC_ALIASES: findings.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", ln, f"{fid}: source_type={st_raw!r}", "Invalid source_type in ledger"))
        if rm_raw not in MOD_ALIASES: findings.append(_mk("ERROR", "E001_EMPTY_OR_MALFORMED_LEDGER", ln, f"{fid}: rda_module={rm_raw!r}", "Invalid rda_module in ledger"))
        stype, rmod = SRC_ALIASES.get(st_raw, st_raw), MOD_ALIASES.get(rm_raw, rm_raw)
        if rmod == "rda-chart-digitize" and stype == "raw_data":
            findings.append(_mk("ERROR", "E003_DIGITIZED_UNATTRIBUTED", ln, f"{fid}: {stype} via {rmod}", "Chart-digitized values must be tagged 'digitized_approximation', never 'raw_data'"))
        elif stype == "raw_data" and rmod in MOD_ALIASES.values() and rmod not in QUANT_OK_MODULES:
            findings.append(_mk("ERROR", "E002_QUANT_GENERATIVE_FORBIDDEN", ln, f"{fid}: {stype} -> {rmod}", "Quantitative raw_data must use rda-origin, rda-python-plot, or native-table"))
        if (stype == "digitized_approximation" or rmod == "rda-chart-digitize") and stype != "raw_data" and not CITE_HINT_RE.search(note):
            findings.append(_mk("ERROR", "E003_DIGITIZED_UNATTRIBUTED", ln, f"{fid}: {note}", "Digitized approximation entry must record explicit source paper citation in note"))
        if vchk not in {"yes", "true", "pass", "passed", "ok", "1", "已复检", "通过", "是"}:
            findings.append(_mk("WARN", "W001_VISUAL_UNCHECKED", ln, f"{fid}: visual_checked={vchk!r}", "Visually inspect final-size rendered figure before locking for manuscript prose"))
        if check_assets:
            if not apath: findings.append(_mk("ERROR", "E005_MISSING_ASSET_FILE", ln, fid, "Missing asset_path when --check-assets is enabled"))
            else:
                try:
                    _validate_local_path(apath, "asset_path", require_abs=False)
                    c_abs = os.path.normpath(apath) if os.path.isabs(apath) else os.path.normpath(os.path.join(ws_base, apath))
                    exists = _io.check_no_reparse(c_abs, "asset_path")
                    c_real = _canon_real(c_abs)
                    if os.path.commonpath([ws_real, c_real]) != ws_real: raise ProbeInputError("asset_path escapes workspace")
                    if not exists or not os.path.isfile(c_abs): findings.append(_mk("ERROR", "E005_MISSING_ASSET_FILE", ln, apath, f"Figure asset file not found: {c_abs}"))
                except (ProbeInputError, ValueError, OSError) as exc: findings.append(_mk("ERROR", "E005_MISSING_ASSET_FILE", ln, apath, f"Unsafe asset_path ({apath}): {exc}"))

    if abs_ms:
        mdoc = _io.read_carrier(abs_ms, label="--manuscript")
        raw_ms, is_tex = str(mdoc["text"]), bool(mdoc["is_tex"])
        parsed = _io.split_sections_and_mask(raw_ms, is_tex=is_tex)
        _, blocked_ms = _io.scan_md_blocks(raw_ms.split("\n"), is_tex=is_tex)
        roles, b_lines = list(parsed["line_roles"]), str(parsed["body_only_text"]).split("\n")
        clean_txt = "\n".join(("" if (i + 1) in blocked_ms or roles[i] in {"references", "declarations"} else b_lines[i]) for i in range(len(b_lines)))
        for pat in (_io.TEX_VERBATIM_RE, re.compile(r"(?s)\$\$.*?\$\$|\\\[.*?\\\]|(?<!\\)\$(?!\s)([^\n$]*?\S)(?<!\\)\$|\\\(.*?\\\)|`[^`\n]+`"), _io.URL_RE):
            clean_txt = _io.blank_preserve_nl(clean_txt, pat)
        if is_tex:
            clean_txt = _io.blank_preserve_nl(clean_txt, re.compile(r"(?m)(?<!\\)%[^\n]*"))
            clean_txt = _io.blank_preserve_nl(clean_txt, re.compile(r"(?s)\\begin\{(?:equation\*?|align\*?|gather\*?|thebibliography)\}.*?\\end\{[A-Za-z*]+\}"))
        cited_canon = _canon_fig_ids(clean_txt, for_ledger=False)
        for miss in sorted(cited_canon - ledger_canon): findings.append(_mk("ERROR", "E004_UNCATALOGUED_MANUSCRIPT_FIG", 1, miss, f"Manuscript cites '{miss}' missing from locked Figure & Table Ledger"))
        for unused in sorted((ledger_canon - {"ga:0"}) - cited_canon): findings.append(_mk("WARN", "W002_UNUSED_LEDGER_FIG", 1, unused, f"Ledger item '{unused}' is never referenced in manuscript body"))
    errs = sum(1 for f in findings if f["severity"] == "ERROR")
    return {"mode": "audit-ledger", "status": "OK" if errs == 0 else "FAILED", "exit_code": (1 if errs > 0 else 0), "ledger": abs_ledger, "manuscript": abs_ms, "entry_count": len(rows), "error_count": errs, "warn_count": len(findings) - errs, "findings": findings}


def main(argv: list[str] | None = None) -> int:
    for st in (sys.stdout, sys.stderr): getattr(st, "reconfigure", lambda **_: None)(errors="backslashreplace")
    ap = argparse.ArgumentParser(description="Read-only probe, 3-checkpoint router, and figure-ledger gate for research-drawing-assistant.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_pr = sub.add_parser("probe"); p_pr.add_argument("--rda-dir"); p_pr.add_argument("--no-default-fallback", action="store_true"); p_pr.add_argument("--require-venv", action="store_true"); p_pr.add_argument("--json", action="store_true")
    p_rt = sub.add_parser("route"); p_rt.add_argument("--checkpoint", required=True, choices=CHECKPOINTS); p_rt.add_argument("--figure-kind", required=True, choices=tuple(ROUTE_SPECS)); p_rt.add_argument("--source-type", default=""); p_rt.add_argument("--json", action="store_true")
    p_al = sub.add_parser("audit-ledger"); p_al.add_argument("ledger"); p_al.add_argument("--manuscript"); p_al.add_argument("--check-assets", action="store_true"); p_al.add_argument("--workspace"); p_al.add_argument("--fail-on-warn", action="store_true"); p_al.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "probe": res = probe_rda(args.rda_dir, args.no_default_fallback, args.require_venv); rc = int(res["exit_code"])
        elif args.cmd == "route": res = route_task(args.checkpoint, args.figure_kind, args.source_type); rc = int(res["exit_code"])
        else:
            res = audit_ledger(args.ledger, args.manuscript, args.check_assets, args.workspace)
            rc = 1 if (int(res["error_count"]) > 0 or (args.fail_on_warn and int(res["warn_count"]) > 0)) else 0
            res["exit_code"], res["status"] = rc, ("OK" if rc == 0 else "FAILED")
    except (ProbeInputError, ValueError, OSError) as exc:
        print(json.dumps({"status": "INPUT_ERROR", "exit_code": 2, "error": str(exc)}, ensure_ascii=True) if getattr(args, "json", False) else f"ERROR: {exc}", file=(sys.stdout if getattr(args, "json", False) else sys.stderr))
        return 2
    print(json.dumps(res, ensure_ascii=True, indent=(2 if args.json else None)))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
