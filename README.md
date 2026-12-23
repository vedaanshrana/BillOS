# BillOS — Contract Intelligence & Billing Reconciliation Platform

**Document Type:** Product Requirements & Technical Specification (README)  
**Version:** `1.0` (Interactive Demo Edition)  
**Status:** Active — Deployed  
**Live Deployment:** [https://billos-portfolio-demo.onrender.com](https://billos-portfolio-demo.onrender.com)

> *Note: Free-tier hosting may take 30–60 seconds to wake up on the first request after inactivity.*

![BillOS Dashboard](docs/screenshots/dashboard.png)

---

## 1. Executive Summary

**BillOS** is a multi-agent contract intelligence and billing reconciliation platform built for banking and credit union finance teams. It transforms multi-document commercial contract corpora—spanning clean digital agreements, scanned PDFs, desk-photographed amendments, and handwritten order forms—into structured, queryable datasets reconciled against ERP invoices and accessible through a citation-grounded AI chat interface.

This edition ships pre-loaded with a fully synthetic five-institution dataset (**52 contracts / 554 pages**, **15 ERP invoice PDFs**, and **227 extracted fee lines**), pre-computed agent outputs, client-side interactive pipeline simulation, and a rate-limited live LLM chat layer with automatic offline fallback.

---

## 2. Problem Statement

Financial institutions execute dozens of interconnected commercial agreements over multi-year vendor relationships: Master Services Agreements (50–100+ pages), amendments, license schedules, purchase orders, statements of work, order forms, and renewal notices. Operational billing teams routinely face four core problems:

1. **Fragmented Source of Truth:** Active fee rates and terms are scattered across amendment chains, scanned attachments, and handwritten addenda rather than centralized in a single ledger.
2. **Manual Revenue-Leakage Auditing:** Comparing contracted fees against actual ERP invoices requires tedious cross-checking of non-uniform service descriptions against internal catalog codes.
3. **Opaque Clause Lookup:** Finding CPI escalation caps, eligibility windows, termination notice periods, and early-termination fees across long agreements is slow and error-prone.
4. **Unverifiable AI Answers:** Generic document chatbots hallucinate figures, misattribute superseded agreements, or fail to link claims back to verifiable source pages and invoice PDFs.

---

## 3. Product Goals & Non-Goals

### Goals
- Provide a unified workspace covering **portfolio KPIs**, **structured agent outputs**, **relationship visualizations**, and **citation-grounded Q&A**.
- Model realistic document heterogeneity: digital vector PDFs, flatbed scans, photographed printed pages, and handwritten schedules.
- Enforce **strict source grounding**: every answer cites exact contract filenames, page numbers, and ERP invoice IDs/URLs rendered as clickable links.
- Operate safely in a public **read-only demo configuration** with zero unintended LLM spend via layered per-IP and global rate/token controls.
- Package frontend and backend into a single-origin Docker deployment requiring zero external database or VPN dependencies.

### Non-Goals (Out of Scope for v1.0 Demo)
- Live user authentication, SSO/SAML, or role-based access control (RBAC).
- Live ingestion or OCR/vision re-processing of user-uploaded contract PDFs in demo mode.
- Direct live ERP, SAP, or Snowflake warehouse connectivity.
- Persistent multi-tenant database storage or server-side conversation history across sessions.

---

## 4. Target Users & Personas

| Persona | Primary Workflow | Key Value |
| --- | --- | --- |
| **Billing Analyst** | Inspects extracted fee lines, catalog codes, validation confidence bands, and `Review Required` recon misses | Spots unbilled contracted fees and exports color-coded Excel setup drafts |
| **Finance / Commercial Lead** | Reviews portfolio KPIs, contract lifecycle health, and CPI escalation terms across institutions | Rapid cross-client visibility without reading 50–100 page agreements |
| **Account / Relationship Manager** | Uses AI Chat to answer renewal, termination, and invoice verification questions | Fast, cited responses with inline PDF page jumps and direct invoice links |

---

## 5. Functional Requirements & Capabilities

### 5.1 Workspace Entry & Session Management
- **FR-1 — Single Demo Entry:** Pre-filled dummy demo email (`demo@billos.app`) grants instant access to the workspace with no password requirement.
- **FR-2 — Direct Client Selection:** All institutions are listed directly in the sidebar navigator with single-select and multi-select scope modes, live search, and completion counters (`9/9`).
- **FR-3 — Ephemeral Session History:** Recent AI Chat conversations persist only in client memory during the active session and are completely cleared upon logout or re-login.
- **FR-4 — Theme Support:** Full dark/light mode toggle synchronized across the React UI and embedded Plotly hierarchy graphs.

### 5.2 Dashboard & Orchestrator
- **FR-5 — Portfolio KPIs:** Aggregates clients in scope, contracts analyzed, extracted fee items, matched catalog codes, extracted contract value, pipeline completion percentage, and contract lifecycle breakdown (`Active` vs. `Non active`).
- **FR-6 — Interactive Pipeline Simulation:** Supports **Run All**, per-client **Play / Pause / Reset**, and expanded per-agent runs (`Run Selected` or single play) driven by a cancelable frontend simulation emitting realistic progress and log events while preserving pre-computed backend results.

### 5.3 Agent Intelligence (9 User-Facing Agents)
Each client exposes structured spreadsheet outputs, row filtering, `.xlsx` export, token/runtime/cost metrics drawer, and an interactive Plotly contract relationship graph:

| # | Agent | Output Artifact | Responsibility |
| --- | --- | --- | --- |
| 1 | **Hierarchy Agent** | `contracts_hierarchy.xlsx`, `.html` | Maps parent-child amendment chains, document types, styles, and lifecycle status |
| 2 | **Engagement Overview Agent** | `engagement_overview_output.xlsx` | Captures parties, addresses, signatories, effective dates, and summaries |
| 3 | **Product Module Agent** | `product_hierarchy_output.xlsx` | Extracts product/schedule/module structures within each contract |
| 4 | **Fee Description Agent** | `extraction_output.xlsx` | Captures dollar and textual fees (`Included`, `Waived`, `Prev Paid`, `By Quote`, `No Charge`), checkbox state, and page anchors |
| 5 | **Material Code Matching Agent** | `material_match_output.xlsx` | Maps fee descriptions to standardized `BOS-*` catalog codes with confidence scores |
| 6 | **Invoice Validated Material Agent** | `validated_material_output.xlsx` | Re-scores matches against ERP invoice history using `GREEN` / `YELLOW` / `RED` bands |
| 7 | **CPI Terms Agent** | `cpi_output.xlsx` | Extracts annual escalation caps, eligibility dates, and advance notice windows |
| 8 | **Termination Clause Agent** | `termination_output.xlsx` | Extracts for-cause/for-convenience terms, cure periods, notice windows, and ETFs |
| 9 | **Billing Setup Template Agent** | `mnr_output.xlsx` | Produces a color-coded ERP-ready Excel setup draft |

*(Four additional supporting modules—Scope Triage, Term & Renewal, SLA & Credits, and Volume Tiers—feed additional structured context into the AI Chat engine.)*

### 5.4 Grounded AI Chat & Inline Document Viewer
- **FR-7 — Multi-Provider LLM Layer:** OpenAI-compatible client ([`backend/llm_client.py`](backend/llm_client.py)) auto-selects provider in priority order:
  1. **Groq** (`GROQ_API_KEY`, default `openai/gpt-oss-120b`)
  2. **OpenAI** (`OPENAI_API_KEY`, default `gpt-4o-mini`)
  3. **Offline Grounded Fallback** (direct read from pre-computed Excel/JSON outputs when no key is configured)
- **FR-8 — ERP Invoice Cross-Reference Toggle:** Attaches synthetic ERP invoice summaries, per-code billed totals, invoice PDF URLs, and `Review Required` reconciliation flags on billing/comparison queries.
- **FR-9 — Exact Citations & Side-by-Side Viewer:**
  - Cited `[CONTRACT]` chips open the referenced contract PDF inline and jump directly to the cited page (`#page=N`).
  - Cited `[INVOICE]` chips and inline Markdown links open the corresponding generated ERP invoice PDF (`/api/clients/<client>/invoices/<inv>.pdf`).
  - The document viewer dropdown lists both **contracts** and **ERP invoices** for every selected client.
- **FR-10 — Structured Error Handling:**
  - Rate-limit hits (local or upstream `429`) return HTTP `429` with `"Your demo trial is over — try again later."` plus the specific quota reason.
  - Other failures (payload limits, auth, upstream errors, network timeouts) return HTTP `502`/`400` with `"Demo version uses a free API tier — this request cannot be handled. Switch to a paid API key."` plus the exact reason.
- **FR-11 — Answer Feedback Reporting:** Users can flag incorrect answers via the Report modal, persisting rate-limited feedback entries to `backend/Feedbacks/feedback.xlsx`.

---

## 6. System Architecture

```mermaid
flowchart LR
    subgraph Client ["Frontend SPA (React 19 + TypeScript + Vite + Tailwind v4)"]
        UI["Dashboard · Agent Intelligence · AI Chat"]
        SIM["Client-Side Agent Run Simulator"]
        PDFV["Inline PDF & Invoice Viewer"]
    end

    subgraph Server ["Backend API (FastAPI Single-Origin Server)"]
        API["REST Endpoints (server.py)"]
        GUARD["DEMO_MODE Guard + Path Containment"]
        RL["Per-IP & Global Request / Token Rate Limiter"]
        ORCH["Orchestration Layer (agent_runner.py)"]
        CTX["Context Builder (context_builder.py)"]
        INV["Invoice Store (invoice_store.py)"]
        CHAT["Chat Engine (chat_engine.py)"]
    end

    subgraph Data ["Bundled Synthetic Data Store"]
        CONTRACTS["backend/Input/ (52 PDFs + Catalogs)"]
        OUTPUTS["backend/Output/ (Excel, Plotly HTML, Metrics)"]
        INVOICES["backend/Invoices/ (15 ERP Invoice PDFs)"]
        RECON["backend/Recon Outputs/ (Review Required .xlsx)"]
        LEDGER["backend/sample_invoices.json"]
    end

    LLM["External LLM API (Groq / OpenAI)"]

    UI --> API
    UI --> SIM
    PDFV --> API
    API --> GUARD --> RL --> ORCH
    ORCH --> CTX --> OUTPUTS
    ORCH --> INV --> LEDGER
    ORCH --> CONTRACTS
    ORCH --> INVOICES
    ORCH --> RECON
    ORCH --> CHAT --> LLM
```

---

## 7. Synthetic Dataset Specification

All entities, contracts, fee schedules, catalog codes (`BOS-*`), ERP invoices, and signatories are **100% fictional**.

| Client | Contracts | Total Pages | MSA Length | Fee Lines | ERP Invoices | Recon Flags |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Harborview Community Bank** | 9 | 96 | 64 pp. | 39 | 3 (`28` lines) | 3 |
| **Crestline Federal Credit Union** | 12 | 125 | 78 pp. | 56 | 3 (`30` lines) | 6 |
| **Pinecrest Savings Bank** | 7 | 75 | 52 pp. | 34 | 3 (`21` lines) | 4 |
| **Northbridge Credit Union** | 14 | 154 | 92 pp. | 54 | 3 (`29` lines) | 5 |
| **Silveroak Regional Bank** | 10 | 104 | 68 pp. | 44 | 3 (`24` lines) | 4 |
| **Total** | **52** | **554** | **52–92 pp.** | **227** | **15 (`132` lines)** | **22** |

- **Contract Types:** Master Services Agreements, Amendments, Purchase Orders, License Agreements, Statements of Work, Order Forms, and Renewal Notices.
- **Visual Document Styles:** Typed vector PDFs (with scanned/photographed fee-schedule & signature pages inside long MSAs), flatbed-scanned copies (3-hole punches, skew, stamps), desk-photographed copies (perspective warp, crease, lamp lighting, grain), and handwritten legal-pad / annotated forms.
- **Cross-Referenced Invoices:** Each monthly ERP invoice PDF (`INV-*-202609-001.pdf` through `202611-003.pdf`) explicitly lists `Ref: <Contract>.pdf [p.N]` per line item.

---

## 8. API Surface

| Method | Endpoint | Purpose | Demo Behavior |
| --- | --- | --- | --- |
| `GET` | `/api/health` | Liveness, active `chatMode`, `chatProvider`, `chatModel` | Always enabled |
| `GET` | `/api/config` | Client config, rate limits, model list, agent catalog | Always enabled |
| `GET` | `/api/clients` | Lists clients with completion counts, contracts, and pages | Always enabled |
| `GET` | `/api/clients/{client}/status` | Single client status snapshot | Always enabled |
| `GET` | `/api/clients/{client}/metrics` | Token/cost/runtime history & latest-by-agent totals | Always enabled |
| `GET` | `/api/portfolio?clients=...` | Aggregated dashboard KPIs | Always enabled |
| `GET` | `/api/clients/{client}/outputs/{key}` | Agent output table (JSON, no server paths exposed) | Always enabled |
| `GET` | `/api/clients/{client}/outputs/{key}/export` | Downloads raw `.xlsx` artifact | Always enabled |
| `GET` | `/api/clients/{client}/hierarchy/html` | Serves themed interactive Plotly hierarchy graph | Always enabled |
| `GET` | `/api/clients/{client}/pdfs` | Lists contract PDFs for a client | Always enabled |
| `GET` | `/api/clients/{client}/pdfs/{name}` | Streams inline contract PDF | Path-validated |
| `GET` | `/api/clients/{client}/invoices` | Lists ERP invoice PDFs for a client | Always enabled |
| `GET` | `/api/clients/{client}/invoices/{name}` | Streams inline ERP invoice PDF | Path-validated |
| `POST` | `/api/chat` | Grounded AI chat (or offline fallback) | Rate-limited |
| `POST` | `/api/feedback` | Saves chat answer feedback report | Rate-limited |
| `GET` | `/api/dictionary` | Reports active catalog filename | Always enabled |
| `PUT` | `/api/settings` | Updates persisted model routing | `403` in `DEMO_MODE` |
| `POST` | `/api/dictionary` | Uploads custom `.xlsx` catalog | `403` in `DEMO_MODE` |
| `POST` | `/api/clients/{client}/load` | SSE pipeline run | Demo SSE in `DEMO_MODE` |
| `POST` | `/api/agents/{key}/run` | SSE single-agent run | Demo SSE in `DEMO_MODE` |

---

## 9. Security, Rate Limiting & Cost Controls

### Free-Tier Rate Limits (Tuned for Groq `openai/gpt-oss-120b`)
Upstream model quotas: **10 RPM · 100 RPD · 8K TPM · 200K TPD**.

| Control | Default | Rationale |
| --- | :---: | --- |
| `CHAT_RATE_LIMIT_PER_MIN` | `3` | Per-IP burst protection |
| `CHAT_RATE_LIMIT_PER_HOUR` | `12` | Prevents one visitor draining daily pool |
| `CHAT_RATE_LIMIT_PER_DAY` | `15` | Per-IP daily cap |
| `CHAT_GLOBAL_RATE_LIMIT_PER_MIN` | `8` | Safety margin under `10 RPM` |
| `CHAT_GLOBAL_RATE_LIMIT_PER_DAY` | `90` | Safety margin under `100 RPD` |
| `CHAT_GLOBAL_TOKENS_PER_MIN` | `7000` | Safety margin under `8K TPM` |
| `CHAT_GLOBAL_TOKENS_PER_DAY` | `180000` | Safety margin under `200K TPD` |
| `CHAT_MAX_CONTEXT_CHARS` | `14000` | Proportional section budget (~3.5K tokens) |
| `CHAT_MAX_OUTPUT_TOKENS` | `900` | Caps response tokens inside `8K TPM` |
| `CHAT_MAX_HISTORY_TURNS` | `6` | Bounds multi-turn token growth |
| `CHAT_MAX_MESSAGE_CHARS` | `800` | Prevents oversized user prompts |

### Additional Hardening
- **Path Traversal Prevention:** All file endpoints pass through `safe_resolve_under()` containment checks and client allow-list validation.
- **No Leaked Server Paths:** API responses omit absolute host filesystem paths.
- **Read-Only Demo Guard:** `DEMO_MODE=true` blocks configuration mutations and file uploads with HTTP `403`.
- **Restricted CORS:** Configurable via `ALLOWED_ORIGINS`; single-origin production serving requires no wildcard CORS.
- **Secret Isolation:** API keys are loaded strictly from environment variables (`backend/.env` is git-ignored).
- **Non-Root Container:** Production Docker image executes as an unprivileged `appuser`.

---

## 10. Known Limitations

1. **Pre-Computed & Read-Only Agent Outputs:** Contract extraction, matching, validation, and Excel generation results are pre-computed. Clicking **Run All** or individual agent play buttons executes a realistic **frontend simulation** rather than live vision/OCR inference.
2. **Free-Tier LLM Constraints:** Default live chat runs against Groq's free tier (`openai/gpt-oss-120b`), imposing strict request/token caps (`10 RPM / 100 RPD / 8K TPM / 200K TPD`). Context sections are proportionally truncated at `14,000` characters, which can omit rows when querying all 5 clients simultaneously.
3. **In-Memory Rate Limiting:** Sliding-window request and token trackers live in process memory and reset whenever the container restarts or scales horizontally beyond one instance.
4. **No Real Authentication or Multi-Tenancy:** The login gateway accepts the demo email without credential verification; all workspace users share read-only access to the same synthetic corpus.
5. **Ephemeral Feedback Storage:** Submitted feedback appends to a local Excel file (`backend/Feedbacks/feedback.xlsx`), which resets on container redeploy unless mounted to persistent storage.
6. **Hosting Cold Starts (Free Tier):** Single-container free-tier hosts (e.g., Render Free) sleep after ~15 minutes of inactivity, resulting in a 30–60 second cold start on the first request after idle.
7. **Simulated Invoice Ledger:** ERP invoices are static synthetic PDFs and JSON records rather than live warehouse/ERP queries.
8. **Offline Mode Narrowing:** When no LLM API key is configured, the fallback responder performs keyword-based lookups directly against pre-computed spreadsheets rather than open-ended semantic reasoning.
9. **Citation Accuracy Depends on LLM Compliance:** While prompt context and URL formats are grounded and verified, free-tier models may occasionally paraphrase filenames or omit links on multi-part queries.
10. **PDF Viewer Browser Dependency:** Inline PDF page navigation (`#page=N`) relies on the browser's built-in PDF viewer support and may behave differently across mobile browsers.
11. **Windows PyMuPDF Import Ordering:** On certain Windows Python environments, `pymupdf` must be imported before `pandas`/`numpy` to prevent native DLL conflicts (already handled at the top of `server.py` and `agent_runner.py`).
12. **Flat-File Dataset Scale:** Outputs are stored as `.xlsx` and `.json` files rather than a relational/vector database; suitable for the demo corpus, not production concurrency.

---

## 11. Production Roadmap (Beyond v1.0 Demo)

- **Persistent Storage & Database:** Migrate Excel/JSON artifacts and run metrics to PostgreSQL + object storage (S3/GCS) + pgvector retrieval.
- **Distributed Rate Limiting & Auth:** Move rate/token limiters to Redis; integrate SSO (OIDC/SAML 2.0) with enforced tenant-level RBAC.
- **Async Pipeline Queue:** Offload live 600 DPI vision/OCR extraction to Celery/Temporal workers backed by durable job state and real SSE streams.
- **Live ERP & Warehouse Connectors:** Replace `invoice_store.py` with pluggable production ERP/billing warehouse adapters.
- **Full-Context Retrieval:** Replace fixed character truncation with hybrid BM25 + semantic chunk retrieval for large multi-client questions.

---

## 12. Local Development & Deployment

### Local Setup

```bash
# 1. Backend
cd backend
pip install -r requirements.txt
cp .env.example .env          # Add GROQ_API_KEY=gsk_... (optional; falls back offline)
python server.py              # Serves API (and built SPA if frontend/dist exists) on :8000

# 2. Frontend (separate terminal, hot reload on :5173)
cd frontend
npm install
npm run dev
```

Sign in with the pre-filled demo email `demo@billos.app`. To run single-origin locally, build the frontend once with `cd frontend && npm run build` and open `http://127.0.0.1:8000`.

### Docker Deployment

```bash
docker build -t billos-demo .
docker run -p 8000:8000 \
  -e DEMO_MODE=true \
  -e GROQ_API_KEY=gsk_your_key_here \
  billos-demo
```

### Render Blueprint Deployment
1. Push this repository to GitHub (ensure `backend/.env` is ignored).
2. In Render, select **New + → Blueprint** and connect the repository ([`render.yaml`](render.yaml)).
3. Provide **`GROQ_API_KEY`** when prompted (leave `OPENAI_API_KEY` blank unless overriding provider).
4. Verify deployment health at `https://<your-service>/api/health`:
   ```json
   {
     "ok": true,
     "demoMode": true,
     "chatMode": "live",
     "chatProvider": "groq",
     "chatModel": "openai/gpt-oss-120b"
   }
   ```

---

## 13. Repository Structure

```text
BillOS/
├── backend/
│   ├── server.py               # FastAPI server, rate/token limiters, SPA static mount
│   ├── agent_runner.py         # Orchestration, path-safe IO, demo fallback & prompt budgeting
│   ├── chat_engine.py          # Grounded multi-turn OpenAI-compatible chat engine
│   ├── context_builder.py      # Serializes Excel/JSON outputs into structured LLM context
│   ├── invoice_store.py        # Synthetic ERP invoice context & URL provider
│   ├── llm_client.py           # Metered OpenAI/Groq client factory
│   ├── run_metrics.py          # Token, runtime, and cost tracking
│   ├── app_settings.py         # Persisted model configuration
│   ├── config.py               # Env configuration, provider selection & guardrails
│   ├── agents/                 # Extraction, matching, validation & clause-analysis modules
│   ├── Input/                  # 52 synthetic contract PDFs + BOS-* catalogs
│   ├── Invoices/               # 15 synthetic cross-referenced ERP invoice PDFs
│   ├── Output/                 # Pre-computed Excel outputs, Plotly HTML & run metrics
│   ├── Recon Outputs/          # Synthetic contract-vs-invoice Review Required sheets
│   ├── sample_invoices.json    # Structured invoice ledger synced with Invoices/
│   ├── requirements.txt        # Production runtime dependencies
│   ├── requirements-pipeline.txt # Optional offline ML extraction dependencies
│   └── .env.example            # Environment variable template
├── frontend/                   # React 19 + TypeScript + Vite 8 + Tailwind CSS v4
├── Dockerfile                  # Multi-stage non-root single-origin image
├── render.yaml                 # Render deployment blueprint
└── .dockerignore
```
