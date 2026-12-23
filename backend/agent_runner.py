"""
UI-free orchestration layer for the BillOS Contract Intelligence API.

Directly manages clients under ``Input/<Client>/`` and precomputed / generated
outputs under ``Output/<Client>/`` with strict path-traversal containment.
"""
from __future__ import annotations

try:
    import pymupdf  # preload before numpy/pandas to avoid Windows DLL crash
except ImportError:
    pymupdf = None  # type: ignore[assignment]

import datetime
import importlib
import json
import math
import re
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

import app_settings
import config
import invoice_store
import run_metrics
from config import (
    CPI_API_KEY,
    EXTRACTION_API_KEY,
    HIERARCHY_API_KEY,
    INPUT_DIR,
    MASTER_CONTRACT_API_KEY,
    MNR_API_KEY,
    MNR_MODEL,
    OUTPUT_DIR,
    SCOPE_AGENT_API_KEY,
    VALIDATION_API_KEY,
    VALIDATION_MODEL,
    client_input_dir,
    default_dictionary,
)

RUN_LOCK = threading.Lock()
FEEDBACK_DIR = config.BASE_DIR / "Feedbacks"
RECON_OUTPUTS_DIR = config.BASE_DIR / "Recon Outputs"
_FEEDBACK_LOCK = threading.Lock()

# ── Agent catalogue ──────────────────────────────────────────────────────────
FRONTEND_AGENTS: tuple[tuple[str, str], ...] = (
    ("contract_hierarchy", "Hierarchy Agent"),
    ("contract_scope",     "Engagement Overview Agent"),
    ("product_module",     "Product Module Agent"),
    ("fee_digitization",   "Fee Description Agent"),
    ("material_match",     "Material Code Matching Agent"),
    ("material_validation","Invoice Validated Material Agent"),
    ("cpi_terms",          "CPI Terms Agent"),
    ("termination_clause", "Termination Clause Agent"),
    ("mnr_template",       "Billing Setup Template Agent"),
)

PIPELINE: tuple[tuple[str, str, bool], ...] = (
    ("contract_hierarchy", "Hierarchy Agent",                 False),
    ("contract_scope",     "Engagement Overview Agent",       False),
    ("product_module",     "Product Module Agent",            False),
    ("scope_agent",        "Scope Triage",                        True),
    ("fee_digitization",   "Fee Description Agent",            False),
    ("material_match",     "Material Code Matching Agent",     False),
    ("material_validation","Invoice Validated Material Agent", False),
    ("cpi_terms",          "CPI Terms Agent",                  False),
    ("term_renewal",       "Term & Renewal",                      True),
    ("termination_clause", "Termination Clause Agent",         False),
    ("sla",                "SLA & Credits",                       True),
    ("volume_tiers",       "Volume Tiers",                        True),
    ("mnr_template",       "Billing Setup Template Agent",    False),
)

_CLAUSE_KEYS = {
    "term_renewal": "term_renewal",
    "termination_clause": "termination",
    "sla": "sla",
    "volume_tiers": "volume_tiers",
}

_OUTPUT_FILES: dict[str, str] = {
    "contract_hierarchy": "contracts_hierarchy.xlsx",
    "contract_scope":     "engagement_overview_output.xlsx",
    "product_module":     "product_hierarchy_output.xlsx",
    "fee_digitization":   "extraction_output.xlsx",
    "material_match":     "material_match_output.xlsx",
    "material_validation":"validated_material_output.xlsx",
    "cpi_terms":          "cpi_output.xlsx",
    "termination_clause": "termination_output.xlsx",
    "scope_agent":        "scope_report.json",
    "term_renewal":       "term_renewal_output.xlsx",
    "sla":                "sla_output.xlsx",
    "volume_tiers":       "volume_tiers_output.xlsx",
    "mnr_template":       "mnr_output.xlsx",
}


# ── Path safety ──────────────────────────────────────────────────────────────

def safe_resolve_under(base: Path, *parts: str) -> Optional[Path]:
    """Resolve ``base / parts`` and guarantee the result stays strictly inside ``base``."""
    try:
        base_r = base.resolve()
        candidate = base_r.joinpath(*parts).resolve()
        if candidate == base_r or base_r not in candidate.parents:
            return None
        return candidate
    except Exception:
        return None


def is_valid_client(client: str) -> bool:
    return bool(client) and client in list_clients()


# ── Client & PDF discovery ───────────────────────────────────────────────────

def list_clients() -> list[str]:
    if not INPUT_DIR.exists():
        return []
    return sorted(
        p.name for p in INPUT_DIR.iterdir()
        if p.is_dir() and not p.name.startswith(".")
    )


def list_pdfs(client: str) -> list[dict]:
    cdir = safe_resolve_under(INPUT_DIR, client)
    if not cdir or not cdir.exists():
        return []
    pdfs = sorted(
        set(list(cdir.glob("*.pdf")) + list(cdir.glob("*.PDF"))),
        key=lambda p: p.name,
    )
    return [{"name": p.name, "label": f"{client} — {p.name}"} for p in pdfs]


def resolve_pdf_path(client: str, name: str) -> Optional[Path]:
    cdir = safe_resolve_under(INPUT_DIR, client)
    if not cdir or not cdir.exists():
        return None
    candidate = safe_resolve_under(cdir, name)
    if not candidate or not candidate.is_file():
        return None
    return candidate


def list_invoice_pdfs(client: str) -> list[dict]:
    idir = safe_resolve_under(config.INVOICES_DIR, client)
    if not idir or not idir.exists():
        return []
    pdfs = sorted(idir.glob("*.pdf"), key=lambda p: p.name)
    return [{"name": p.name, "label": f"[Invoice] {client} — {p.name}", "kind": "invoice"} for p in pdfs]


def resolve_invoice_pdf_path(client: str, name: str) -> Optional[Path]:
    idir = safe_resolve_under(config.INVOICES_DIR, client)
    if not idir or not idir.exists():
        return None
    candidate = safe_resolve_under(idir, name)
    if not candidate or not candidate.is_file():
        return None
    return candidate


# ── Agent status & metrics ───────────────────────────────────────────────────

def _frontend_is_processed(key: str, client: str) -> bool:
    fname = _OUTPUT_FILES.get(key)
    if not fname:
        return False
    p = safe_resolve_under(OUTPUT_DIR, client, fname)
    if not p:
        return False
    try:
        if key == "contract_scope":
            return p.exists() and p.stat().st_size > 1_000
        if key == "product_module":
            if not (p.exists() and p.stat().st_size > 1_000):
                return False
            df = pd.read_excel(str(p))
            if df.empty or "Product" not in df.columns:
                return False
            prod = df["Product"].astype(str).str.strip()
            return bool(((prod != "") & (prod.str.lower() != "nan")).any())
        if key == "material_validation":
            return p.exists() and p.stat().st_size > 1_000
        return p.exists()
    except Exception:
        return False


def frontend_done_count(client: str) -> int:
    return sum(1 for k, _ in FRONTEND_AGENTS if _frontend_is_processed(k, client))


def count_contracts(client: str) -> int:
    cache = OUTPUT_DIR / "hierarchy_cache.json"
    if cache.exists():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            n = sum(1 for k in data if str(k).startswith(f"{client}/"))
            if n:
                return n
        except Exception:
            pass
    xlsx = safe_resolve_under(OUTPUT_DIR, client, "contracts_hierarchy.xlsx")
    if xlsx and xlsx.exists():
        try:
            return len(pd.read_excel(str(xlsx)))
        except Exception:
            return 0
    return 0


_PAGE_COUNT_CACHE: dict[str, tuple] = {}
_PAGE_CACHE_LOCK = threading.Lock()


def count_pages(client: str) -> int:
    cdir = safe_resolve_under(INPUT_DIR, client)
    if not cdir or not cdir.exists():
        return 0
    try:
        pdfs = sorted(set(list(cdir.glob("*.pdf")) + list(cdir.glob("*.PDF"))), key=lambda p: p.name)
    except Exception:
        return 0
    if not pdfs:
        return 0
    try:
        sig = tuple((p.name, p.stat().st_size, int(p.stat().st_mtime)) for p in pdfs)
    except Exception:
        sig = None
    if sig is not None:
        with _PAGE_CACHE_LOCK:
            hit = _PAGE_COUNT_CACHE.get(client)
            if hit and hit[0] == sig:
                return hit[1]
    if pymupdf is None:
        return 0
    total = 0
    for p in pdfs:
        try:
            with pymupdf.open(str(p)) as doc:
                total += doc.page_count
        except Exception:
            continue
    if sig is not None:
        with _PAGE_CACHE_LOCK:
            _PAGE_COUNT_CACHE[client] = (sig, total)
    return total


def client_status(client: str) -> dict:
    agents = {k: _frontend_is_processed(k, client) for k, _ in FRONTEND_AGENTS}
    done = sum(1 for v in agents.values() if v)
    total = len(FRONTEND_AGENTS)
    return {
        "client": client,
        "agents": agents,
        "agentsDone": done,
        "agentsTotal": total,
        "contracts": count_contracts(client),
        "pages": count_pages(client),
        "state": "done" if done == total else ("partial" if done else "not_run"),
    }


# ── Output readers ───────────────────────────────────────────────────────────

def _df_to_records(df: pd.DataFrame) -> list[dict]:
    df = df.where(pd.notna(df), None)
    out: list[dict] = []
    for row in df.to_dict(orient="records"):
        clean: dict = {}
        for k, v in row.items():
            if isinstance(v, float) and math.isnan(v):
                v = None
            elif hasattr(v, "item"):
                try:
                    v = v.item()
                except Exception:
                    v = str(v)
            clean[str(k)] = v
        out.append(clean)
    return out


def output_path_for(key: str, client: str) -> Optional[Path]:
    fname = _OUTPUT_FILES.get(key)
    if not fname:
        return None
    return safe_resolve_under(OUTPUT_DIR, client, fname)


def hierarchy_html_path(client: str) -> Optional[Path]:
    p = safe_resolve_under(OUTPUT_DIR, client, "contracts_hierarchy.html")
    return p if p and p.exists() else None


def read_output(key: str, client: str) -> dict:
    p = output_path_for(key, client)
    if not p or not p.exists():
        return {"columns": [], "rows": [], "exists": False}
    try:
        df = pd.read_excel(str(p))
    except Exception as e:
        return {"columns": [], "rows": [], "exists": True, "error": str(e)}
    return {
        "columns": [str(c) for c in df.columns],
        "rows": _df_to_records(df),
        "exists": True,
    }


# ── Portfolio KPIs & metrics ─────────────────────────────────────────────────

def portfolio_kpis(clients: list[str]) -> dict:
    contracts = items = matched = 0
    value = 0.0
    agents_done = agents_total = 0
    active = pending = expired = 0
    valid_set = set(list_clients())

    for c in clients:
        if c not in valid_set:
            continue
        contracts += count_contracts(c)
        agents_total += len(FRONTEND_AGENTS)
        agents_done += frontend_done_count(c)

        ext = safe_resolve_under(OUTPUT_DIR, c, "extraction_output.xlsx")
        if ext and ext.exists():
            try:
                df = pd.read_excel(str(ext))
                items += len(df)
                price_col = "Cleaned Price" if "Cleaned Price" in df.columns else "Price"
                if price_col in df.columns:
                    nums = pd.to_numeric(
                        df[price_col].astype(str).str.replace(r"[^0-9.\-]", "", regex=True),
                        errors="coerce",
                    )
                    value += float(nums.sum(skipna=True) or 0)
            except Exception:
                pass

        val = safe_resolve_under(OUTPUT_DIR, c, "validated_material_output.xlsx")
        if val and val.exists() and val.stat().st_size > 1_000:
            try:
                matched += len(pd.read_excel(str(val)))
            except Exception:
                pass

        try:
            from context_builder import _get_contract_status
            for _, info in _get_contract_status(c).items():
                st = info.get("status")
                if st == "ACTIVE":
                    active += 1
                elif st in ("ROOT-PARTIAL",):
                    pending += 1
                elif st in ("SUPERSEDED", "ORPHAN"):
                    expired += 1
        except Exception:
            pass

    pct = int(round(100 * agents_done / agents_total)) if agents_total else 0
    return {
        "clients": sum(1 for c in clients if c in valid_set),
        "contracts": contracts,
        "items": items,
        "matched": matched,
        "unmatched": max(0, items - matched),
        "value": value,
        "pipelinePct": pct,
        "lifecycle": {"active": active, "pending": pending, "expired": expired},
    }


def client_metrics(client: str) -> dict:
    runs = run_metrics.load_runs(client)
    latest = run_metrics.latest_by_agent(client)
    latest_runs = list(latest.values())
    total_in = sum(r.get("input_tokens", 0) for r in latest_runs)
    total_out = sum(r.get("output_tokens", 0) for r in latest_runs)
    total_runtime = sum(r.get("runtime_s", 0) for r in latest_runs)
    total_cost = sum(run_metrics.cost_for_run(r) for r in latest_runs)
    return {
        "client": client,
        "runs": runs,
        "latestByAgent": latest,
        "totals": {
            "inputTokens": total_in,
            "outputTokens": total_out,
            "costUsd": round(total_cost, 4),
            "runtimeS": round(total_runtime, 2),
            "runCount": len(latest_runs),
        },
    }


# ── Single-agent execution (available when DEMO_MODE=false) ──────────────────

def _scope_for(client: str, agent_name: str):
    from agents.scope_agent import load_scope
    try:
        return load_scope(client, agent_name)
    except Exception:
        return None


def _resolve_dict_path() -> Optional[Path]:
    override = app_settings.get("dict_path")
    if override:
        p = Path(override)
        if p.exists():
            return p
    d = default_dictionary()
    return d if d and d.exists() else None


def _metric_meta(key: str, s: dict) -> tuple[str, str, str]:
    table = {
        "contract_hierarchy": (s["hier_model"], "hierarchy", "Hierarchy Agent"),
        "contract_scope":     (s["engagement_model"], "engagement_overview", "Engagement Overview Agent"),
        "product_module":     (s["engagement_model"], "product_module", "Product Module Agent"),
        "scope_agent":        (s["scope_model"], "scope_agent", "Scope Triage (internal)"),
        "fee_digitization":   (s["extr_model"], "extraction", "Fee Description Agent"),
        "material_match":     (s["match_model"], "material_match", "Material Code Matching Agent"),
        "material_validation":(VALIDATION_MODEL, "material_validation", "Invoice Validated Material Agent"),
        "cpi_terms":          (s["cpi_model"], "cpi", "CPI Terms Agent"),
        "term_renewal":       ("", "term_renewal", "Term & Renewal (internal)"),
        "termination_clause": ("", "termination", "Termination Clause Agent"),
        "sla":                ("", "sla", "SLA & Credits (internal)"),
        "volume_tiers":       ("", "volume_tiers", "Volume Tiers (internal)"),
        "mnr_template":       (MNR_MODEL, "mnr_template", "Billing Setup Template Agent"),
    }
    return table.get(key, ("", key, key))


def _dispatch_agent(key: str, client: str, s: dict, log: Callable[[str], None]) -> dict:
    min_year = int(s.get("min_year", 2022) or 2022)
    if key == "contract_hierarchy":
        from agents.hierarchy import run as hier_run
        return hier_run(client, api_key=HIERARCHY_API_KEY, hierarchy_model=s["hier_model"], progress_callback=log)
    if key == "contract_scope":
        from agents.engagement_overview import run as eo_run
        return eo_run(client, api_key=MASTER_CONTRACT_API_KEY, model=s["engagement_model"], progress_callback=log)
    if key == "product_module":
        from agents.product_module import run as pm_run
        return pm_run(client, api_key=MASTER_CONTRACT_API_KEY, model=s["engagement_model"], progress_callback=log)
    if key == "scope_agent":
        from agents.scope_agent import run as scope_run
        return scope_run(client, api_key=SCOPE_AGENT_API_KEY, model=s["scope_model"], progress_callback=log)
    if key == "fee_digitization":
        mod = importlib.reload(importlib.import_module("agents.extraction"))
        return mod.run(client, api_key=EXTRACTION_API_KEY, extraction_model=s["extr_model"],
                       progress_callback=log, contracts=_scope_for(client, "extraction"), min_year=min_year)
    if key == "material_match":
        dict_p = _resolve_dict_path()
        mod = importlib.reload(importlib.import_module("agents.material_match"))
        return mod.run(client, api_key=EXTRACTION_API_KEY, matching_model=s["match_model"],
                       dictionary_path=dict_p, progress_callback=log, min_year=min_year)
    if key == "cpi_terms":
        from agents.cpi import run_full as cpi_run_full
        return cpi_run_full(client, api_key=CPI_API_KEY, model=s["cpi_model"],
                            progress_callback=log, contracts=_scope_for(client, "cpi"))
    if key == "material_validation":
        from agents.material_validation import run as mv_run
        return mv_run(client, api_key=VALIDATION_API_KEY, progress_callback=log)
    if key == "mnr_template":
        from agents.mnr_template import run as mnr_run
        return mnr_run(client, api_key=MNR_API_KEY, model=MNR_MODEL, progress_callback=log,
                       contracts=_scope_for(client, "mnr_template"), dictionary_path=_resolve_dict_path())
    if key in _CLAUSE_KEYS:
        mod = importlib.import_module(f"agents.{_CLAUSE_KEYS[key]}")
        return mod.run(client, progress_callback=log, contracts=_scope_for(client, _CLAUSE_KEYS[key]))
    raise ValueError(f"unknown agent key: {key}")


def run_one_agent(key: str, client: str, log: Optional[Callable[[str], None]] = None) -> dict:
    log = log or (lambda m: None)
    s = app_settings.get_all()
    display = dict((k, d) for k, d, _ in PIPELINE).get(key, key)
    with RUN_LOCK:
        mark = run_metrics.snapshot()
        t0 = time.perf_counter()
        ok = False
        fallback_model = ""
        metric_agent = key
        metric_display = display
        try:
            result = _dispatch_agent(key, client, s, log)
            ok = (result or {}).get("status", "complete") in ("complete", "ok", None) or "rows" in (result or {})
            fallback_model, metric_agent, metric_display = _metric_meta(key, s)
            return result or {"status": "complete"}
        except Exception as e:
            log(f"Error in {display}: {e}")
            return {"status": "error", "error": str(e), "agent": key}
        finally:
            try:
                run_metrics.finalize(client, metric_agent, metric_display, t0, mark,
                                     fallback_model=fallback_model, status="complete" if ok else "error")
            except Exception:
                pass


def pipeline_events(client: str, force: bool = False):
    steps = list(PIPELINE)
    total = len(steps)
    t_start = time.perf_counter()
    yield {"type": "pipeline_start", "client": client, "total": total}
    done_count = 0
    for idx, (key, display, internal) in enumerate(steps):
        already = _frontend_is_processed(key, client)
        yield {"type": "agent_start", "key": key, "display": display, "internal": internal, "index": idx, "total": total}
        if already and not force:
            done_count += 1
            yield {"type": "agent_done", "key": key, "display": display, "status": "cached",
                   "summary": "already processed", "index": idx, "total": total, "agentsDone": done_count}
            continue
        logs: list[str] = []
        result = run_one_agent(key, client, log=lambda m, _l=logs: _l.append(str(m)))
        for line in logs[-12:]:
            yield {"type": "log", "key": key, "message": line}
        status = (result or {}).get("status", "complete")
        ok = status in ("complete", "cached", "ok") or (result and "rows" in result and status != "error")
        if ok:
            done_count += 1
        yield {"type": "agent_done", "key": key, "display": display,
               "status": "complete" if ok else (status or "error"),
               "summary": _summarize_result(key, result),
               "index": idx, "total": total, "agentsDone": done_count}
    elapsed_ms = int((time.perf_counter() - t_start) * 1000)
    yield {"type": "pipeline_done", "client": client, "agentsDone": done_count, "total": total, "elapsedMs": elapsed_ms}


def _summarize_result(key: str, result: Optional[dict]) -> str:
    if not result:
        return ""
    if result.get("status") == "error":
        return result.get("error", "error")
    if result.get("rows") is not None:
        return f"{result['rows']} rows"
    return str(result.get("status", "complete"))


# ── Simulated Demo Execution (read-only SSE mockup over pre-computed data) ──

def _precomputed_row_count(key: str, client: str) -> int:
    p = output_path_for(key, client)
    if not p or not p.exists():
        return 0
    try:
        if p.suffix.lower() == ".json":
            return len(json.loads(p.read_text(encoding="utf-8")))
        return len(pd.read_excel(str(p)))
    except Exception:
        return 0


_DEMO_AGENT_LOGS: dict[str, list[str]] = {
    "contract_hierarchy": [
        "Scanning client PDF corpus and classifying document types…",
        "Linking amendments, POs, license agreements & order forms to parent MSA…",
        "Generated interactive contract hierarchy tree (served from pre-computed cache).",
    ],
    "contract_scope": [
        "Inspecting cover & signature pages (typed / scanned / photographed / handwritten)…",
        "Extracted client/provider addresses, signatories, and executive summaries.",
    ],
    "product_module": [
        "Mapping product schedules and service modules across agreements…",
        "Populated structured product hierarchy from pre-computed cache.",
    ],
    "fee_digitization": [
        "Scanning fee schedule tables & checkbox states across contract pages…",
        "Normalized dollar and textual fee items (Included / Waived / Prev Paid).",
    ],
    "material_match": [
        "Embedding fee descriptions against BillOS catalog (BOS-*)…",
        "Assigned standardized service codes with confidence scores.",
    ],
    "material_validation": [
        "Cross-referencing matched codes against sample ERP invoice history…",
        "Scored GREEN / YELLOW / RED validation confidence bands.",
    ],
    "cpi_terms": [
        "Scanning renewal & pricing clauses for CPI-U escalation caps…",
        "Extracted eligibility months, caps, and advance notice windows.",
    ],
    "termination_clause": [
        "Analyzing for-cause and for-convenience termination provisions…",
        "Extracted cure periods, notice windows, and early-termination fee rules.",
    ],
    "mnr_template": [
        "Assembling color-coded ERP billing setup workbook…",
        "Loaded pre-computed Excel export draft (zero LLM tokens spent).",
    ],
}


def demo_pipeline_events(client: str):
    """Yield realistic SSE progress events for all 9 agents using pre-computed outputs only."""
    steps = list(FRONTEND_AGENTS)
    total = len(steps)
    contracts = count_contracts(client)
    pages = count_pages(client)
    t_start = time.perf_counter()
    yield {"type": "pipeline_start", "client": client, "total": total}
    yield {
        "type": "log",
        "key": "pipeline",
        "message": f"[DEMO] Found {contracts} contracts ({pages} pages) for {client} — serving pre-computed outputs.",
    }

    for idx, (key, display) in enumerate(steps):
        yield {"type": "agent_start", "key": key, "display": display, "internal": False, "index": idx, "total": total}
        for line in _DEMO_AGENT_LOGS.get(key, [f"Loading {display}…"]):
            time.sleep(0.22)
            yield {"type": "log", "key": key, "message": f"[DEMO] {line}"}
        rows = _precomputed_row_count(key, client)
        time.sleep(0.18)
        yield {
            "type": "agent_done",
            "key": key,
            "display": display,
            "status": "complete",
            "summary": f"{rows} rows (pre-computed)",
            "index": idx,
            "total": total,
            "agentsDone": idx + 1,
        }

    elapsed_ms = int((time.perf_counter() - t_start) * 1000)
    yield {"type": "pipeline_done", "client": client, "agentsDone": total, "total": total, "elapsedMs": elapsed_ms}


def demo_single_agent_events(key: str, client: str):
    """Yield realistic SSE progress events for a single agent using pre-computed outputs only."""
    display = dict(FRONTEND_AGENTS).get(key, key)
    yield {"type": "agent_start", "key": key, "display": display, "index": 0, "total": 1}
    for line in _DEMO_AGENT_LOGS.get(key, [f"Running {display}…"]):
        time.sleep(0.32)
        yield {"type": "log", "key": key, "message": f"[DEMO] {line}"}
    rows = _precomputed_row_count(key, client)
    time.sleep(0.2)
    yield {
        "type": "agent_done",
        "key": key,
        "display": display,
        "status": "complete",
        "summary": f"{rows} rows (pre-computed)",
        "index": 0,
        "total": 1,
        "agentsDone": 1,
    }
    yield {"type": "pipeline_done", "client": client, "agentsDone": 1, "total": 1, "elapsedMs": 0}


# ── Citations ────────────────────────────────────────────────────────────────

def find_cited_pdfs(message_text: str, pdf_entries: list[dict]) -> list[dict]:
    if not message_text or not pdf_entries:
        return []
    sources_match = re.search(r'(?im)^\s*(?:#+\s*|\*+\s*)?sources?\s*:?\s*(?:\*+\s*)?$', message_text)
    search_in = message_text[sources_match.end():] if sources_match else message_text
    search_low = search_in.lower()
    found: list[dict] = []
    seen: set = set()
    for entry in pdf_entries:
        name = entry["name"]
        stem = name.rsplit(".", 1)[0]
        if name in seen:
            continue
        if name.lower() in search_low or stem.lower() in search_low:
            page = _first_page_for(search_in, name, stem)
            found.append({"client": entry.get("client", ""), "name": name, "label": entry.get("label", name), "page": page})
            seen.add(name)
    return found


def _first_page_for(text: str, name: str, stem: str) -> Optional[int]:
    idx = text.lower().find(name.lower())
    if idx < 0:
        idx = text.lower().find(stem.lower())
    if idx < 0:
        return None
    line_end = text.find("\n", idx)
    end = line_end if line_end > idx else len(text)
    window = text[idx: min(end, idx + 200)]
    pages = [int(m.group(1)) for m in re.finditer(r'p\.\s*(\d+)', window)]
    return min(pages) if pages else None


def find_cited_invoices(message_text: str, focus: list[str]) -> list[dict]:
    if not message_text:
        return []
    registry = invoice_store.get_last_invoice_links(focus)
    found: list[dict] = []
    seen: set = set()
    low = message_text.lower()
    for doc, url in registry.items():
        if doc and doc not in seen and doc.lower() in low:
            found.append({"doc": doc, "url": url})
            seen.add(doc)
    return found


# ── Billing Recon "Review Required" ──────────────────────────────────────────

_RECON_NORM_RE = re.compile(r"[^a-z0-9]+")
_COMPARISON_RE = re.compile(
    r"compar|reconcil|\brecon\b|missing|not\s+(?:in|on|billed|present|found|invoiced|charged)|"
    r"under[\s-]?bill|over[\s-]?bill|review\s+required|potential\s+miss|\bvs\.?\b|versus",
    re.IGNORECASE,
)


def _recon_norm(s) -> str:
    return _RECON_NORM_RE.sub("", str(s or "").lower())


def _recon_file_for_client(client: str) -> Optional[Path]:
    if not RECON_OUTPUTS_DIR.is_dir():
        return None
    cnorm = _recon_norm(client)
    for p in RECON_OUTPUTS_DIR.glob("*.xlsx"):
        if p.name.startswith("~$"):
            continue
        stem = re.sub(r"[ _-]*recon([ _-]*output)?\s*$", "", p.stem, flags=re.IGNORECASE)
        if _recon_norm(stem) == cnorm:
            return p
    return None


def build_recon_review_context(focus: list[str]) -> str:
    blocks: list[str] = []
    for client in focus:
        path = _recon_file_for_client(client)
        if not path:
            continue
        try:
            with pd.ExcelFile(str(path)) as xl:
                sheet = next((s for s in xl.sheet_names if str(s).strip().lower() == "review required"), None)
                if not sheet:
                    continue
                df = xl.parse(sheet)
        except Exception:
            continue
        if df.empty:
            continue
        blocks.append(f"\n— {client} ({len(df)} contracted fee(s) potentially missing from recent invoices):")
        for _, row in df.head(100).iterrows():
            code = str(row.get("Final Material Code") or row.get("Original Material Code") or "")
            desc = str(row.get("Tool-extracted Description") or "")
            price = str(row.get("Tool-extracted Price") or "")
            src = str(row.get("Source Contract") or "")
            pg = row.get("Page Number")
            pg_str = f" [p.{int(pg)}]" if pd.notna(pg) else ""
            blocks.append(f"    • [CONTRACT] {code} | {desc} | {price} | {src}{pg_str}")
    if not blocks:
        return ""
    return "=== BILLING RECONCILIATION — REVIEW REQUIRED ===\n" + "\n".join(blocks)


def _wants_invoice_context(text: str) -> bool:
    return bool(invoice_store.is_invoice_query(text) or _COMPARISON_RE.search(text or ""))


# ── Offline grounded demo chat fallback (when OPENAI_API_KEY is unset) ───────

def _offline_demo_reply(focus: list[str], question: str, use_invoices: bool) -> str:
    q = (question or "").lower()
    lines: list[str] = [
        "_Running in grounded offline demo mode (no `OPENAI_API_KEY` set on this server). "
        "Below is a direct lookup from the pre-computed contract Agents._\n"
    ]
    sources: list[str] = []

    for c in focus[:3]:
        lines.append(f"### {c}")
        if any(k in q for k in ("cpi", "escalat", "annual increase", "terminat", "notice")):
            cpi_p = safe_resolve_under(OUTPUT_DIR, c, "cpi_output.xlsx")
            term_p = safe_resolve_under(OUTPUT_DIR, c, "termination_output.xlsx")
            if cpi_p and cpi_p.exists():
                df = pd.read_excel(str(cpi_p)).head(3)
                lines.append("**CPI Escalation Terms:**")
                for _, r in df.iterrows():
                    src = str(r.get("Source Contract", ""))
                    pg = int(r["Page Number"]) if pd.notna(r.get("Page Number")) else 1
                    lines.append(f"- {r.get('CPI Terms (per Contract)', '')} ({r.get('Notice Requirement', '')}) — `{src}` [p.{pg}]")
                    sources.append(f"- [CONTRACT] {src} [p.{pg}]")
            if term_p and term_p.exists():
                df = pd.read_excel(str(term_p)).head(2)
                lines.append("\n**Termination Clauses:**")
                for _, r in df.iterrows():
                    src = str(r.get("Source Contract", ""))
                    pg = int(r["Page Number"]) if pd.notna(r.get("Page Number")) else 1
                    lines.append(f"- **{r.get('Contract Type', '')}**: {r.get('Contract Language/Information', '')} — `{src}` [p.{pg}]")
                    sources.append(f"- [CONTRACT] {src} [p.{pg}]")
        elif any(k in q for k in ("missing", "recon", "invoice", "bill", "charge", "compar")):
            if use_invoices:
                invs = invoice_store.get_invoices_for_client(c)
                tot = sum(float(r.get("net_amount") or 0) for r in invs)
                uniq_invs = sorted({str(r.get("invoice_number", "")) for r in invs if r.get("invoice_number")})
                lines.append(f"- **Sample ERP Invoices:** {len(uniq_invs)} PDF invoice(s), {len(invs)} line items totaling **${tot:,.2f}**.")
                for inv_num in uniq_invs[:4]:
                    lines.append(f"  - `[INVOICE] {inv_num}`")
                    sources.append(f"- [INVOICE] {inv_num}")
            rp = _recon_file_for_client(c)
            if rp:
                df = pd.read_excel(str(rp), sheet_name="Review Required")
                lines.append(f"\n**Potential Missing-from-Invoice Flags ({len(df)}):**")
                for _, r in df.head(5).iterrows():
                    src = str(r.get("Source Contract", ""))
                    pg = int(r["Page Number"]) if pd.notna(r.get("Page Number")) else 1
                    lines.append(f"- `{r.get('Final Material Code', '')}` — {r.get('Tool-extracted Description', '')} ({r.get('Tool-extracted Price', '')}) — `{src}` [p.{pg}]")
                    sources.append(f"- [CONTRACT] {src} [p.{pg}]")
        elif any(k in q for k in ("fee", "price", "code", "material", "line item")):
            mp = safe_resolve_under(OUTPUT_DIR, c, "material_match_output.xlsx")
            if mp and mp.exists():
                df = pd.read_excel(str(mp)).head(8)
                lines.append("| Material Code | Fee Item | Price | Source | Page |")
                lines.append("| --- | --- | --- | --- | --- |")
                for _, r in df.iterrows():
                    src = str(r.get("Source Contract", ""))
                    pg = int(r["Page Number"]) if pd.notna(r.get("Page Number")) else 1
                    lines.append(f"| `{r.get('Material Code', '')}` | {r.get('Item', '')} | {r.get('Price', '')} | `{src}` | p.{pg} |")
                    sources.append(f"- [CONTRACT] {src} [p.{pg}]")
        else:
            hp = safe_resolve_under(OUTPUT_DIR, c, "contracts_hierarchy.xlsx")
            if hp and hp.exists():
                df = pd.read_excel(str(hp))
                lines.append(f"**{len(df)} contracts in corpus:**")
                for _, r in df.head(6).iterrows():
                    src = str(r.get("Filename", ""))
                    lines.append(f"- **{r.get('Contract_Type', '')}** ({r.get('Page_Count', '?')} pages, {str(r.get('Document_Style', '')).replace('_', ' ')}, signed {r.get('Signed_Date', '')}) — `{src}` [p.1]")
                    sources.append(f"- [CONTRACT] {src} [p.1]")
        lines.append("")

    if len(focus) > 3:
        lines.append(f"_Showing first 3 of {len(focus)} selected clients._\n")

    if sources:
        uniq = list(dict.fromkeys(sources))
        lines.append("Sources:\n" + "\n".join(uniq[:8]))
    return "\n".join(lines)


# ── Chat ─────────────────────────────────────────────────────────────────────

def build_chat_reply(focus: list[str], messages: list[dict], use_invoices: bool = True) -> dict:
    from chat_engine import ChatEngine
    from config import CHAT_API_KEY
    from context_builder import build_multi_client_context

    valid = [c for c in focus if is_valid_client(c)]
    if not valid:
        raise ValueError("No valid clients selected.")

    last_user = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
    pdf_entries: list[dict] = []
    for c in valid:
        for e in list_pdfs(c):
            pdf_entries.append({**e, "client": c})

    if not CHAT_API_KEY:
        reply = _offline_demo_reply(valid, last_user, use_invoices)
        return {
            "reply": reply,
            "citations": find_cited_pdfs(reply, pdf_entries),
            "invoices": find_cited_invoices(reply, valid),
            "mode": "offline_demo",
            "provider": "offline_demo",
        }

    s = app_settings.get_all()
    active_model = config.CHAT_MODEL if config.CHAT_PROVIDER == "groq" else s["chat_model"]
    ctx = build_multi_client_context(valid)
    want_inv = _wants_invoice_context(last_user)
    recon_ctx = build_recon_review_context(valid) if want_inv else ""
    invoice_ctx = (
        invoice_store.build_invoice_context(valid, last_user, suppress_contract_only=bool(recon_ctx))
        if (use_invoices and want_inv)
        else ""
    )

    # Cap total prompt context to stay safely within free-tier TPM (e.g. Groq 8K/min).
    max_ctx = config.CHAT_MAX_CONTEXT_CHARS

    def _cap(text: str, budget: int) -> str:
        t = text or ""
        if len(t) <= budget:
            return t
        return t[:budget] + "\n… [truncated for free-tier token budget]"

    engine = ChatEngine(api_key=CHAT_API_KEY, model=active_model, base_url=config.CHAT_BASE_URL)
    system_prompt = engine.build_system_prompt(
        client_name=", ".join(valid),
        kb_context=_cap(ctx.get("kb", ""), int(max_ctx * 0.06)),
        hierarchy_context=_cap(ctx.get("hierarchy", ""), int(max_ctx * 0.16)),
        master_contract_context=_cap(ctx.get("master_contract", ""), int(max_ctx * 0.10)),
        product_hierarchy_context=_cap(ctx.get("product_hierarchy", ""), int(max_ctx * 0.10)),
        extraction_context=_cap(ctx.get("extraction", ""), int(max_ctx * 0.24)),
        cpi_context=_cap(ctx.get("cpi", ""), int(max_ctx * 0.08)),
        clauses_context=_cap(ctx.get("clauses", ""), int(max_ctx * 0.08)),
        invoice_context=_cap(invoice_ctx, int(max_ctx * 0.10)),
        recon_context=_cap(recon_ctx, int(max_ctx * 0.08)),
    )
    history = [
        {"role": m["role"], "content": str(m.get("content", ""))[: config.CHAT_MAX_MESSAGE_CHARS]}
        for m in messages[-config.CHAT_MAX_HISTORY_TURNS :]
        if m.get("role") in ("user", "assistant")
    ]
    approx_input_tokens = max(
        1,
        (len(system_prompt) + sum(len(m["content"]) for m in history)) // 4,
    )
    reply = engine.chat(history, system_prompt)
    approx_total_tokens = approx_input_tokens + max(1, len(reply) // 4)
    return {
        "reply": reply,
        "citations": find_cited_pdfs(reply, pdf_entries),
        "invoices": find_cited_invoices(reply, valid),
        "mode": "live",
        "provider": config.CHAT_PROVIDER,
        "tokensUsed": approx_total_tokens,
    }


# ── Feedback ─────────────────────────────────────────────────────────────────

def save_feedback(payload: dict) -> dict:
    FEEDBACK_DIR.mkdir(parents=True, exist_ok=True)
    path = FEEDBACK_DIR / "feedback.xlsx"
    clients = payload.get("clients")
    if isinstance(clients, (list, tuple)):
        clients = ", ".join(str(c)[:80] for c in clients[:10])
    row = {
        "timestamp":   datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "category":    str(payload.get("category", "") or "")[:80],
        "title":       str(payload.get("title", "") or "")[:200],
        "description": str(payload.get("description", "") or "")[:1500],
        "question":    str(payload.get("question", "") or "")[:1200],
        "answer":      str(payload.get("answer", "") or "")[:3000],
        "clients":     str(clients or "")[:500],
        "chat_model":  str(payload.get("chat_model", "") or "")[:80],
        "user_name":   str(payload.get("user_name", "") or "")[:120],
        "user_email":  str(payload.get("user_email", "") or "")[:160],
    }
    with _FEEDBACK_LOCK:
        if path.exists():
            try:
                df = pd.read_excel(str(path))
                df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
            except Exception:
                df = pd.DataFrame([row])
        else:
            df = pd.DataFrame([row])
        df.to_excel(str(path), index=False)
        count = len(df)
    return {"saved": True, "count": int(count)}
