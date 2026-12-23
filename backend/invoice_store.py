"""
Synthetic ERP invoice context provider for BillOS portfolio demo.

Reads pre-generated sample invoice records from ``sample_invoices.json`` so
contract-vs-invoice Q&A works out of the box without any external warehouse
or corporate VPN credentials.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from config import BASE_DIR, INVOICES_DIR

_STORE_PATH = BASE_DIR / "sample_invoices.json"
_CACHE: Optional[dict] = None

_INVOICE_QUERY_RE = re.compile(
    r"\binvoice|\bbilled\b|\bbilling\b|\bcharged\b|\berp\b|\bnet\s+amount|"
    r"\bactual\b|\bcompar|\breconcil|\bmissing\b|\bover[\s-]?bill|\bunder[\s-]?bill|"
    r"\bvs\.?\b|\bversus\b|\bpaid\b|\bpayment|\brevenue\b|\bspend\b",
    re.IGNORECASE,
)


def _load_store() -> dict:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    if not _STORE_PATH.exists():
        _CACHE = {}
        return _CACHE
    try:
        data = json.loads(_STORE_PATH.read_text(encoding="utf-8"))
        _CACHE = data if isinstance(data, dict) else {}
    except Exception:
        _CACHE = {}
    return _CACHE


def is_invoice_query(text: str) -> bool:
    return bool(text and _INVOICE_QUERY_RE.search(text))


def get_invoices_for_client(client: str) -> list[dict]:
    return list(_load_store().get(client, []))


def get_last_invoice_links(focus: list[str] | None = None) -> dict[str, str]:
    """Return {invoice_number: /api/clients/<client>/invoices/<inv>.pdf} for known invoices."""
    store = _load_store()
    clients = focus if focus else list(store.keys())
    out: dict[str, str] = {}
    for c in clients:
        for row in store.get(c, []):
            inv = str(row.get("invoice_number") or "")
            if inv and inv not in out:
                pdf_p = INVOICES_DIR / c / f"{inv}.pdf"
                out[inv] = f"/api/clients/{quote(c)}/invoices/{quote(inv + '.pdf')}" if pdf_p.exists() else ""
    return out


def build_invoice_context(focus: list[str], question: str = "", suppress_contract_only: bool = False) -> str:
    """Format synthetic invoice lines & per-code totals for the chat prompt."""
    store = _load_store()
    blocks: list[str] = []
    for client in focus:
        rows = store.get(client, [])
        if not rows:
            blocks.append(f"\n— {client}: No sample ERP invoices recorded.")
            continue
        total_net = sum(float(r.get("net_amount") or 0) for r in rows)
        by_code: dict[str, dict] = {}
        for r in rows:
            code = str(r.get("material_code") or "UNKNOWN")
            b = by_code.setdefault(code, {"net": 0.0, "qty": 0, "count": 0, "desc": r.get("description", ""), "src": r.get("source_contract", ""), "page": r.get("page")})
            b["net"] += float(r.get("net_amount") or 0)
            b["qty"] += float(r.get("quantity") or 0)
            b["count"] += 1

        blocks.append(
            f"\n— {client}: {len(rows)} sample ERP invoice line(s), total billed ${total_net:,.2f}."
        )
        # Put exact invoice PDF numbers FIRST so they are never truncated under tight TPM caps.
        by_inv: dict[str, dict] = {}
        for r in rows:
            inv_id = str(r.get("invoice_number") or "")
            if not inv_id:
                continue
            ib = by_inv.setdefault(inv_id, {"date": r.get("invoice_date", ""), "count": 0, "net": 0.0})
            ib["count"] += 1
            ib["net"] += float(r.get("net_amount") or 0)
        blocks.append("  ERP Invoice PDFs (cite these EXACT invoice numbers and URLs):")
        for inv_id, ib in sorted(by_inv.items()):
            inv_url = f"/api/clients/{quote(client)}/invoices/{quote(inv_id + '.pdf')}"
            pdf_exists = (INVOICES_DIR / client / f"{inv_id}.pdf").exists()
            url_str = f" | URL: {inv_url}" if pdf_exists else ""
            blocks.append(
                f"    • [INVOICE] {inv_id} ({ib['date']}) | {ib['count']} lines | total ${ib['net']:,.2f}{url_str}"
            )
        blocks.append("  Per-code billed totals:")
        for code, b in sorted(by_code.items(), key=lambda kv: -kv[1]["net"]):
            pct = (100.0 * b["net"] / total_net) if total_net else 0.0
            pg = f" [p.{b['page']}]" if b.get("page") else ""
            blocks.append(
                f"    • {code} — {b['desc']} | net ${b['net']:,.2f} ({pct:.1f}%, {b['count']} line(s)) | {b['src']}{pg}"
            )
    if not blocks:
        return ""
    header = (
        "=== SAMPLE ERP INVOICE DATA (Synthetic Portfolio Dataset) ===\n"
        "Pre-computed totals below represent actual billed amounts in the demo ERP ledger. "
        "When citing an invoice line, use the [INVOICE] tag with its invoice number.\n"
    )
    if suppress_contract_only:
        header += "For contract→invoice potential misses, rely strictly on the BILLING RECONCILIATION — REVIEW REQUIRED section.\n"
    return header + "\n".join(blocks)
