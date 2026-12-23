# BillOS — Multi-Agent Banking Contract Intelligence

An interactive portfolio showcase of a **multi-agent contract extraction, catalog matching, and billing reconciliation platform** originally built during a fintech internship and fully anonymized with **100% synthetic bank and credit union data**.

> **Portfolio Note:** All client names, contracts, fee schedules, catalog codes (`BOS-*`), ERP invoices, and executive signatories in this repository are **fictional**. Corporate integrations, internal endpoints, and proprietary datasets have been removed and replaced with a clean OpenAI-compatible client (`llm_client.py`) and synthetic ERP ledger (`invoice_store.py`).

## Highlights

- **9 Pre-Computed Background Agents** (plus 4 internal supporting extractors):
  - **Hierarchy** — builds MSA → Amendment / PO / License / SOW / Order Form trees with an interactive Plotly graph
  - **Engagement Overview** — signatories, addresses, document types, styles, and summaries
  - **Product Module** — nested schedule/product breakdown inside contracts
  - **Fee Description** — dollar and textual fees (`Included`, `Waived`, `Prev Paid`, `By Quote`), checkbox states, and exact source page anchors
  - **Material Code Matching** — maps line items to standardized `BOS-*` catalog codes
  - **Invoice Validated Material** — confidence bands (`GREEN` / `YELLOW` / `RED`) against sample ERP invoice history
  - **CPI Terms & Termination Clauses** — escalation caps, notice windows, ETF terms
  - **Billing Setup Template** — color-coded Excel billing setup export
- **5 Fictional Banks & Credit Unions (52 Synthetic Contracts)**:
  - **Harborview Community Bank** (9 contracts, 64-page MSA)
  - **Crestline Federal Credit Union** (12 contracts, 78-page MSA)
  - **Pinecrest Savings Bank** (7 contracts, 52-page MSA)
  - **Northbridge Credit Union** (14 contracts, 92-page MSA)
  - **Silveroak Regional Bank** (10 contracts, 68-page MSA)
  - Realistic mix of **typed vector PDFs**, **flatbed-scanned contracts**, **desk-photographed contracts** (perspective tilt, lamp lighting, grain), and **handwritten notes / annotated order forms** with ink checkmarks and struck-through price revisions.
- **Grounded AI Chat + Side-by-Side PDF Viewer**:
  - **Live rate-limited AI mode** — supports **Groq** (`GROQ_API_KEY`, default `llama-3.3-70b-versatile`) or **OpenAI** (`OPENAI_API_KEY`, default `gpt-4o-mini`) via OpenAI-compatible client with sliding-window per-IP rate limiting
  - **Automatic offline demo fallback** when no API key is set — answers directly from the pre-computed Agents with clickable `[CONTRACT]` page citations and cross-referenced **ERP Invoice PDFs** (`backend/Invoices/`).

## Architecture

```mermaid
flowchart LR
    UI["React 19 + TypeScript + Vite SPA"] --> API["FastAPI Single-Origin Server (server.py)"]
    API --> RL["Sliding-Window Rate Limiter & DEMO_MODE Guard"]
    API --> AR["Orchestration Layer (agent_runner.py)"]
    AR --> DATA["Pre-Computed Agents (Output/*.xlsx, Plotly HTML)"]
    AR --> PDFS["Synthetic Contracts (Input/*.pdf)"]
    AR --> INV["Sample ERP Invoices (invoice_store.py)"]
    AR --> CHAT["ChatEngine (chat_engine.py)"]
    CHAT --> LLM["OpenAI API (via metered llm_client.py)"]
```

## Quick Start (Local)

```bash
# 1. Backend
cd backend
pip install -r requirements.txt
# Optional: copy .env.example to .env and add OPENAI_API_KEY for live chat
python server.py

# 2. Frontend (separate terminal, dev mode with hot reload)
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` (dev) or build the SPA (`cd frontend && npm run build`) and open `http://127.0.0.1:8000` (single-origin production mode). Click **Enter Demo Workspace** with the pre-filled `demo@billos.app` email.

## Deploy with Docker / Render

A multi-stage [`Dockerfile`](Dockerfile) and [`render.yaml`](render.yaml) are included:

```bash
docker build -t billos-demo .
docker run -p 8000:8000 -e DEMO_MODE=true -e OPENAI_API_KEY=your_key_here billos-demo
```

### Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `DEMO_MODE` | `true` | Locks pipeline re-runs, settings updates, and uploads to read-only |
| `GROQ_API_KEY` | *(empty)* | Preferred key for fast live demo chat (`openai/gpt-oss-120b`) |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Default Groq model (10 RPM / 100 RPD / 8K TPM / 200K TPD) |
| `OPENAI_API_KEY` | *(empty)* | Fallback live chat key (`gpt-4o-mini`); offline demo activates if both keys are empty |
| `CHAT_MODEL` | *(auto)* | Optional model override |
| `CHAT_RATE_LIMIT_PER_MIN` | `3` | Per-IP burst limit on `POST /api/chat` |
| `CHAT_RATE_LIMIT_PER_HOUR` | `12` | Per-IP hourly quota on `POST /api/chat` |
| `CHAT_RATE_LIMIT_PER_DAY` | `15` | Per-IP daily quota on `POST /api/chat` |
| `CHAT_GLOBAL_RATE_LIMIT_PER_MIN` | `8` | Global server burst safety cap (under 10 RPM) |
| `CHAT_GLOBAL_RATE_LIMIT_PER_DAY` | `90` | Global daily request safety cap (under 100 RPD) |
| `CHAT_GLOBAL_TOKENS_PER_MIN` | `7000` | Global TPM safety cap (under 8K TPM) |
| `CHAT_GLOBAL_TOKENS_PER_DAY` | `180000` | Global TPD safety cap (under 200K TPD) |
| `ALLOWED_ORIGINS` | localhost dev origins | CORS allow-list (same-origin prod requires none) |

## Repository Structure

```text
BillOS/
├── backend/
│   ├── server.py               # FastAPI API, rate limiter, SPA static serving
│   ├── agent_runner.py         # Orchestration, path-safe IO, offline demo chat
│   ├── chat_engine.py          # Grounded multi-turn OpenAI chat engine
│   ├── context_builder.py      # Prompt context serializer for Agents
│   ├── llm_client.py           # Metered OpenAI client wrapper
│   ├── invoice_store.py        # Synthetic ERP invoice context loader
│   ├── run_metrics.py          # Per-agent token/cost metering
│   ├── app_settings.py         # Persisted model settings
│   ├── config.py               # Env configuration & demo guardrails
│   ├── agents/                 # Multi-agent extraction & analysis modules
│   ├── Input/                  # 5 synthetic banks/CUs (52 PDFs) + catalogs
│   ├── Output/                 # Pre-computed Excel outputs, Plotly HTML, metrics
│   ├── Recon Outputs/          # Synthetic contract-vs-invoice Review Required sheets
│   └── sample_invoices.json    # Synthetic ERP ledger for invoice Q&A
├── frontend/                   # React 19 + TypeScript + Vite + Tailwind v4
├── Dockerfile                  # Multi-stage single-origin production image
├── render.yaml                 # One-click Render deployment blueprint
└── .dockerignore
```
