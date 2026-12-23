"""Shared configuration for the BillOS Contract Intelligence API."""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env", override=False)
except ImportError:
    pass

# ── Folder layout ────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
INPUT_DIR = BASE_DIR / "Input"       # Input/<Client>/*.pdf + catalog .xlsx
OUTPUT_DIR = BASE_DIR / "Output"     # Output/<Client>/*
INVOICES_DIR = BASE_DIR / "Invoices" # Invoices/<Client>/INV-*.pdf
KB_PATH = BASE_DIR / "knowledge_base.md"


def client_input_dir(client_name: str) -> Path:
    """Resolve the folder of contract PDFs for a client."""
    return INPUT_DIR / client_name


# ── Deployment / Demo guardrails ─────────────────────────────────────────────
DEMO_MODE = (os.environ.get("DEMO_MODE") or "true").strip().lower() in ("1", "true", "yes", "on")

# Rate limits tuned for Groq free tier on openai/gpt-oss-120b:
#   Model limits: 10 RPM · 100 RPD · 8K TPM · 200K TPD
# Per-IP limits prevent a single visitor from exhausting the shared quota.
CHAT_RATE_LIMIT_PER_MIN = int(os.environ.get("CHAT_RATE_LIMIT_PER_MIN", "3"))
CHAT_RATE_LIMIT_PER_HOUR = int(os.environ.get("CHAT_RATE_LIMIT_PER_HOUR", "12"))
CHAT_RATE_LIMIT_PER_DAY = int(os.environ.get("CHAT_RATE_LIMIT_PER_DAY", "15"))

# Global server-wide safety margins below Groq's 10 RPM / 100 RPD / 8K TPM / 200K TPD.
CHAT_GLOBAL_RATE_LIMIT_PER_MIN = int(os.environ.get("CHAT_GLOBAL_RATE_LIMIT_PER_MIN", "8"))
CHAT_GLOBAL_RATE_LIMIT_PER_DAY = int(os.environ.get("CHAT_GLOBAL_RATE_LIMIT_PER_DAY", "90"))
CHAT_GLOBAL_TOKENS_PER_MIN = int(os.environ.get("CHAT_GLOBAL_TOKENS_PER_MIN", "7000"))
CHAT_GLOBAL_TOKENS_PER_DAY = int(os.environ.get("CHAT_GLOBAL_TOKENS_PER_DAY", "180000"))

# Token / prompt budgets so multi-client questions fit comfortably inside 8K TPM.
CHAT_MAX_MESSAGE_CHARS = int(os.environ.get("CHAT_MAX_MESSAGE_CHARS", "800"))
CHAT_MAX_HISTORY_TURNS = int(os.environ.get("CHAT_MAX_HISTORY_TURNS", "6"))
CHAT_MAX_CONTEXT_CHARS = int(os.environ.get("CHAT_MAX_CONTEXT_CHARS", "14000"))
CHAT_MAX_OUTPUT_TOKENS = int(os.environ.get("CHAT_MAX_OUTPUT_TOKENS", "900"))
FEEDBACK_RATE_LIMIT_PER_HOUR = int(os.environ.get("FEEDBACK_RATE_LIMIT_PER_HOUR", "10"))

_raw_origins = os.environ.get(
    "ALLOWED_ORIGINS",
    "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:8000,http://localhost:8000",
)
ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.split(",") if o.strip()]

# ── Default LLM model names ──────────────────────────────────────────────────
HIERARCHY_MODEL = os.environ.get("HIERARCHY_MODEL", "gpt-5.2")
EXTRACTION_MODEL = os.environ.get("EXTRACTION_MODEL", "gpt-5.2-2025-12-11")
MATCHING_MODEL = os.environ.get("MATCHING_MODEL", "gpt-4.1-2025-04-14")

# ── API keys (env only — never hardcoded) ────────────────────────────────────
GROQ_API_KEY = (os.environ.get("GROQ_API_KEY") or "").strip()
GROQ_BASE_URL = (os.environ.get("GROQ_BASE_URL") or "https://api.groq.com/openai/v1").strip()
GROQ_MODEL = (os.environ.get("GROQ_MODEL") or "openai/gpt-oss-120b").strip()

OPENAI_API_KEY = (os.environ.get("OPENAI_API_KEY") or "").strip()
EXTRACTION_API_KEY = os.environ.get("EXTRACTION_API_KEY") or OPENAI_API_KEY
CHAT_API_KEY = (os.environ.get("CHAT_API_KEY") or "").strip() or GROQ_API_KEY or OPENAI_API_KEY

# Auto-select chat provider: Groq (free/fast demo tier) > OpenAI > offline fallback
if GROQ_API_KEY and not os.environ.get("CHAT_API_KEY"):
    CHAT_PROVIDER = "groq"
    CHAT_BASE_URL = GROQ_BASE_URL
    CHAT_MODEL = os.environ.get("CHAT_MODEL") or GROQ_MODEL
elif OPENAI_API_KEY or os.environ.get("CHAT_API_KEY"):
    CHAT_PROVIDER = "openai"
    CHAT_BASE_URL = (os.environ.get("CHAT_BASE_URL") or "").strip() or None
    CHAT_MODEL = os.environ.get("CHAT_MODEL") or "gpt-4o-mini"
else:
    CHAT_PROVIDER = "offline_demo"
    CHAT_BASE_URL = None
    CHAT_MODEL = os.environ.get("CHAT_MODEL") or GROQ_MODEL
CPI_API_KEY = os.environ.get("CPI_API_KEY") or EXTRACTION_API_KEY
MASTER_CONTRACT_API_KEY = os.environ.get("MASTER_CONTRACT_API_KEY") or EXTRACTION_API_KEY
MNR_API_KEY = os.environ.get("MNR_API_KEY") or EXTRACTION_API_KEY
HIERARCHY_API_KEY = os.environ.get("HIERARCHY_API_KEY") or EXTRACTION_API_KEY
SCOPE_AGENT_API_KEY = os.environ.get("SCOPE_AGENT_API_KEY") or EXTRACTION_API_KEY
VALIDATION_API_KEY = os.environ.get("VALIDATION_API_KEY") or EXTRACTION_API_KEY

CPI_MODEL = os.environ.get("CPI_MODEL", "gpt-4o-mini")
CPI_VISION_MODEL = os.environ.get("CPI_VISION_MODEL", "gpt-5.2-2025-12-11")
MASTER_CONTRACT_MODEL = os.environ.get("MASTER_CONTRACT_MODEL", "gpt-5.2-2025-12-11")
MNR_MODEL = os.environ.get("MNR_MODEL", "gpt-5.2-2025-12-11")
SCOPE_AGENT_MODEL = os.environ.get("SCOPE_AGENT_MODEL", "gpt-4o-mini")
VALIDATION_MODEL = os.environ.get("VALIDATION_MODEL", "gpt-4.1-2025-04-14")

MNR_FREQ_CATALOG_NAME = os.environ.get("MNR_FREQ_CATALOG_NAME", "Frequently_Used_Material_Codes.xlsx")
MNR_CHECKBOX_REF = BASE_DIR / "marked_checkbox_example.png"
MNR_TEMPLATE_NAME = os.environ.get("MNR_TEMPLATE_NAME", "MNR_template.xlsx")
MNR_DPI = int(os.environ.get("MNR_DPI", "600"))
MNR_CHUNK_SIZE = int(os.environ.get("MNR_CHUNK_SIZE", "12"))
MNR_MATCH_MIN_CONF = float(os.environ.get("MNR_MATCH_MIN_CONF", "0.70"))

# ── Model pricing (USD per 1,000,000 tokens) ─────────────────────────────────
MODEL_PRICING: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-120b":     (0.15,  0.60),
    "gpt-5.4":                 (2.50, 15.00),
    "gpt-5.2":                 (1.75, 14.00),
    "gpt-5.1":                 (1.25, 10.00),
    "gpt-4.1-mini":            (0.40,  1.60),
    "gpt-4.1":                 (2.00,  8.00),
    "gpt-4o-mini":             (0.15,  0.60),
    "llama-3.3-70b-versatile": (0.59,  0.79),
    "llama-3.1-8b-instant":    (0.05,  0.08),
    "mixtral-8x7b-32768":      (0.24,  0.24),
    "gemma2-9b-it":            (0.20,  0.20),
}


def price_for_model(name: str) -> tuple[float, float]:
    n = (name or "").strip().lower()
    if not n:
        return (0.0, 0.0)
    best_key = ""
    for key in MODEL_PRICING:
        k = key.lower()
        if n.startswith(k) and len(k) > len(best_key):
            best_key = key
    return MODEL_PRICING.get(best_key, (0.0, 0.0))


DPI = 600
CHUNK_SIZE = 8

DICTIONARY_SHEET_CANDIDATES: tuple[str, ...] = (
    "Dictionary",
    "Primary Catalog",
    "Combined Dictionary",
    "Final",
    "Sheet1",
)


def default_dictionary() -> Path:
    """Locate the material-code dictionary workbook inside ``Input/``."""
    if INPUT_DIR.exists():
        xlsx = [p for p in INPUT_DIR.glob("*.xlsx") if p.is_file() and not p.name.startswith("~$")]
        if xlsx:
            named = [p for p in xlsx if "dict" in p.name.lower()]
            if named:
                return max(named, key=lambda p: p.stat().st_size)
            return max(xlsx, key=lambda p: p.stat().st_size)
    return Path()


KB_KEY_SECTION_NUMS = {"8", "9", "11", "14", "15", "17"}
KB_MAX_SECTION_CHARS = 2500
