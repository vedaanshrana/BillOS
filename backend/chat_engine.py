"""
OpenAI-based multi-turn chat engine for BillOS.

Wraps Chat Completions with a grounded system prompt constructed from each
selected client's extracted contract outputs, reconciliation flags, and
optional sample ERP invoice context.
"""
from __future__ import annotations

import os
import time

import config
from llm_client import make_client

_CHAT_MAX_RETRIES = int(os.environ.get("CHAT_MAX_RETRIES", "2"))

_SYSTEM_TEMPLATE = """\
You are BillOS, a Contract Intelligence Assistant for banking and credit union billing teams.
You help analysts, billers, and relationship managers quickly inspect client contract corpora,
extracted fees, catalog codes, escalation clauses, and sample ERP invoice history.

━━━ AVAILABLE DATA STREAMS ━━━
• Hierarchy Agent: document types, dates, parties, and parent-child amendment trees.
• Engagement Overview: addresses, signatories, document styles (typed / scanned / photographed / handwritten), and summaries.
• Product Module Agent: products, schedules, and modules covered within each contract.
• Fee Description Agent: dollar and textual fee items ("Included", "Waived", "Prev Paid", "By Quote", "No Charge"), checkboxes, and page numbers.
• Material Code Matching & Validation: standardized BillOS catalog codes (BOS-*) and invoice-validated confidence bands (GREEN/YELLOW/RED).
• CPI Terms & Termination Clauses: annual adjustment caps/floors, eligibility dates, notice windows, for-cause / for-convenience termination, and ETFs.
• Billing Reconciliation — Review Required: contracted active fees not observed on recent ERP invoices (potential revenue leakage).
• Sample ERP Invoice Data: actual billed line items and pre-computed per-code totals for the synthetic portfolio demo.

━━━ GROUND RULES ━━━
• Answer strictly from the provided data below. Never invent numbers, dates, or page numbers.
• Be concise and structured; use bullet points or Markdown tables for multi-item answers.
• Distinguish clearly between contract *unit rates* and actual *billed invoice totals*.
• Mention document styles when helpful (e.g., handwritten order forms or photographed amendments).
• If asked about data not present, state that plainly.

━━━ CITING SOURCES (REQUIRED) ━━━
End every data-backed answer with a "Sources:" block using ONLY these tags:
  - [CONTRACT] <Exact Filename> [p.N, p.M]
  - [INVOICE] <Invoice Number>

Never copy internal status tags ([ACTIVE], [SUPERSEDED], etc.) into the Sources block.
NEVER invent or shorten filenames (e.g., never write "CPI-Escalation-Terms-1.pdf").
Always copy the EXACT `.pdf` contract filename, exact `INV-...` invoice number, and exact `URL:` path verbatim from the data sections above (along with `[p.N]` page numbers), so the UI can render clickable PDF and invoice links/chips.
When the user asks for an invoice URL/link, return the invoice's exact Markdown link (e.g., `[INV-PSB-202611-003.pdf](/api/clients/...)`) verbatim.

━━━ BILLING REFERENCE ━━━
{kb_context}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CLIENT SCOPE: {client_name}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

{hierarchy_context}

{master_contract_context}

{product_hierarchy_context}

{extraction_context}

{invoice_context}

{recon_context}

{cpi_context}

{clauses_context}
"""


class ChatEngine:
    def __init__(self, api_key: str, model: str = "openai/gpt-oss-120b", base_url: str | None = None):
        self._client = make_client(api_key, base_url=base_url)
        self.model = model

    def build_system_prompt(
        self,
        client_name: str,
        kb_context: str = "",
        hierarchy_context: str = "",
        extraction_context: str = "",
        cpi_context: str = "",
        clauses_context: str = "",
        master_contract_context: str = "",
        product_hierarchy_context: str = "",
        invoice_context: str = "",
        recon_context: str = "",
    ) -> str:
        return _SYSTEM_TEMPLATE.format(
            client_name=client_name,
            kb_context=kb_context or "(Using synthetic banking contract portfolio reference)",
            hierarchy_context=hierarchy_context or "(no contract hierarchy data available)",
            master_contract_context=master_contract_context or "(no engagement overview data available)",
            product_hierarchy_context=product_hierarchy_context or "(no product module data available)",
            extraction_context=extraction_context or "(no fee extraction data available)",
            invoice_context=invoice_context or "(invoice context disabled or not requested for this turn)",
            recon_context=recon_context or "(no Billing Reconciliation Review Required block attached for this turn)",
            cpi_context=cpi_context or "(no CPI data available)",
            clauses_context=clauses_context or "(no clause-level data available)",
        )

    def chat(self, messages: list[dict], system_prompt: str) -> str:
        full_messages = [{"role": "system", "content": system_prompt}] + messages
        last_err: Exception | None = None
        for attempt in range(_CHAT_MAX_RETRIES):
            try:
                resp = self._client.chat.completions.create(
                    model=self.model,
                    messages=full_messages,
                    temperature=0.2,
                    max_tokens=config.CHAT_MAX_OUTPUT_TOKENS,
                )
                return resp.choices[0].message.content or ""
            except Exception as e:  # noqa: BLE001
                last_err = e
                msg = str(e).lower()
                # Never stall the UI retrying rate-limit / quota / payload errors on free tier.
                is_hard = any(k in msg for k in (
                    "429", "rate", "too many requests", "quota", "limit",
                    "413", "too large", "401", "403", "invalid_api_key",
                ))
                is_net = any(k in msg for k in ("connection", "timeout", "timed out", "apiconnection"))
                if is_hard or attempt == _CHAT_MAX_RETRIES - 1 or not is_net:
                    raise
                time.sleep(1.5 * (attempt + 1))
        raise last_err if last_err else RuntimeError("chat failed")
