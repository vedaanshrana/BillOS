"""
BillOS — Contract Intelligence HTTP API (FastAPI).

Serves the pre-computed portfolio dataset, synthetic banking contracts,
rate-limited live AI chat (with offline grounded fallback), and the built
React SPA from a single origin.
"""
from __future__ import annotations

try:
    import pymupdf  # noqa: F401 — preload before numpy/pandas to avoid Windows DLL crash
except ImportError:
    pass

import asyncio
import json
import os
import queue
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import agent_runner as ar
import app_settings
import config

app = FastAPI(title="BillOS Contract Intelligence API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Content-Type"],
)

SPA_DIST = (Path(__file__).parent.parent / "frontend" / "dist").resolve()


# ── In-memory sliding-window rate limiter ────────────────────────────────────

class _RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_s: int) -> tuple[bool, int, int]:
        now = time.monotonic()
        cutoff = now - window_s
        with self._lock:
            dq = self._buckets[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry = max(1, int(dq[0] + window_s - now))
                return False, 0, retry
            dq.append(now)
            return True, limit - len(dq), 0


class _TokenLimiter:
    """Sliding-window token budget tracker for global free-tier TPM/TPD caps."""

    def __init__(self):
        self._lock = threading.Lock()
        self._events: dict[str, deque[tuple[float, int]]] = defaultdict(deque)

    def _prune(self, dq: deque[tuple[float, int]], cutoff: float) -> int:
        while dq and dq[0][0] < cutoff:
            dq.popleft()
        return sum(tok for _, tok in dq)

    def check(self, key: str, needed: int, limit: int, window_s: int) -> tuple[bool, int, int]:
        now = time.monotonic()
        cutoff = now - window_s
        with self._lock:
            dq = self._events[key]
            used = self._prune(dq, cutoff)
            if used + needed > limit:
                retry = max(1, int(dq[0][0] + window_s - now)) if dq else window_s
                return False, max(0, limit - used), retry
            return True, limit - used, 0

    def record(self, key: str, tokens: int) -> None:
        now = time.monotonic()
        with self._lock:
            self._events[key].append((now, max(0, int(tokens))))


_limiter = _RateLimiter()
_token_limiter = _TokenLimiter()

RATE_LIMIT_USER_MSG = "Your demo trial is over — try again later."
FREE_TIER_ERROR_MSG = (
    "Demo version uses a free API tier — this request cannot be handled. "
    "Switch to a paid API key."
)


def _is_rate_limit_error(err: Exception) -> bool:
    msg = str(err).lower()
    return any(
        k in msg
        for k in (
            "429",
            "rate limit",
            "rate_limit",
            "too many requests",
            "tokens per minute",
            "tokens per day",
            "requests per minute",
            "requests per day",
            "quota",
            "insufficient_quota",
        )
    )


def _rate_limit_response(reason: str, limit: int, retry_s: int) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={
            "detail": RATE_LIMIT_USER_MSG,
            "errorType": "rate_limit",
            "reason": reason,
            "retryAfter": retry_s,
        },
        headers={
            "Retry-After": str(retry_s),
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": "0",
        },
    )


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _require_writable():
    if config.DEMO_MODE:
        raise HTTPException(
            status_code=403,
            detail="Disabled in read-only portfolio demo mode. Pre-computed Agents are ready to explore.",
        )


# ── Request models ───────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    focus: list[str]
    messages: list[dict]
    invoices: bool = True


class SettingsPatch(BaseModel):
    chat_model: Optional[str] = None
    hier_model: Optional[str] = None
    extr_model: Optional[str] = None
    match_model: Optional[str] = None
    cpi_model: Optional[str] = None
    engagement_model: Optional[str] = None
    scope_model: Optional[str] = None
    dict_path: Optional[str] = None
    min_year: Optional[int] = None


class RunRequest(BaseModel):
    client: str


class FeedbackRequest(BaseModel):
    category: str = Field(max_length=80)
    title: str = Field(max_length=200)
    description: str = Field(default="", max_length=1500)
    question: str = Field(default="", max_length=1200)
    answer: str = Field(default="", max_length=3000)
    clients: list[str] = Field(default_factory=list)
    chat_model: str = Field(default="", max_length=80)
    user_name: str = Field(default="", max_length=120)
    user_email: str = Field(default="", max_length=160)


# ── SSE helper ───────────────────────────────────────────────────────────────

async def _sse(gen_factory):
    q: queue.Queue = queue.Queue()
    SENTINEL = object()

    def worker():
        try:
            for ev in gen_factory():
                q.put(ev)
        except Exception as e:  # noqa: BLE001
            q.put({"type": "error", "message": str(e)})
        finally:
            q.put(SENTINEL)

    threading.Thread(target=worker, daemon=True).start()
    loop = asyncio.get_event_loop()

    async def stream():
        yield ": stream-open\n\n"
        while True:
            ev = await loop.run_in_executor(None, q.get)
            if ev is SENTINEL:
                break
            yield f"data: {json.dumps(ev)}\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


# ── Meta / config ────────────────────────────────────────────────────────────

@app.get("/api/health")
def health():
    return {
        "ok": True,
        "demoMode": config.DEMO_MODE,
        "chatMode": "live" if bool(config.CHAT_API_KEY) else "offline_demo",
        "chatProvider": config.CHAT_PROVIDER,
        "chatModel": config.CHAT_MODEL,
    }


@app.get("/api/config")
def get_config():
    return {
        "demoMode": config.DEMO_MODE,
        "chatMode": "live" if bool(config.CHAT_API_KEY) else "offline_demo",
        "chatProvider": config.CHAT_PROVIDER,
        "chatModel": config.CHAT_MODEL,
        "rateLimit": {
            "perMinute": config.CHAT_RATE_LIMIT_PER_MIN,
            "perHour": config.CHAT_RATE_LIMIT_PER_HOUR,
            "perDay": config.CHAT_RATE_LIMIT_PER_DAY,
            "globalPerMinute": config.CHAT_GLOBAL_RATE_LIMIT_PER_MIN,
            "globalPerDay": config.CHAT_GLOBAL_RATE_LIMIT_PER_DAY,
            "tokensPerMinute": config.CHAT_GLOBAL_TOKENS_PER_MIN,
            "tokensPerDay": config.CHAT_GLOBAL_TOKENS_PER_DAY,
        },
        "settings": {
            **app_settings.get_all(),
            "chat_model": config.CHAT_MODEL if config.CHAT_PROVIDER == "groq" else app_settings.get("chat_model"),
        },
        "models": [
            config.GROQ_MODEL, "openai/gpt-oss-120b", "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant", "mixtral-8x7b-32768", "gemma2-9b-it",
            "gpt-4o-mini", "gpt-4.1-mini", "gpt-4.1-2025-04-14",
            "gpt-5.2", "gpt-5.2-2025-12-11",
        ],
        "agents": [{"key": k, "display": d} for k, d in ar.FRONTEND_AGENTS],
    }


@app.get("/api/settings")
def get_settings():
    return app_settings.get_all()


@app.put("/api/settings")
def put_settings(patch: SettingsPatch):
    _require_writable()
    return app_settings.update({k: v for k, v in patch.model_dump().items() if v is not None})


# ── Clients ──────────────────────────────────────────────────────────────────

@app.get("/api/clients")
def get_clients(status: bool = True):
    clients = ar.list_clients()
    if not status:
        return [{"client": c} for c in clients]
    return [ar.client_status(c) for c in clients]


@app.get("/api/clients/{client}/status")
def get_client_status(client: str):
    if not ar.is_valid_client(client):
        raise HTTPException(404, "Client not found")
    return ar.client_status(client)


@app.get("/api/clients/{client}/metrics")
def get_client_metrics(client: str):
    if not ar.is_valid_client(client):
        raise HTTPException(404, "Client not found")
    return ar.client_metrics(client)


@app.get("/api/portfolio")
def get_portfolio(clients: str = ""):
    names = [c.strip() for c in clients.split(",") if c.strip()]
    return ar.portfolio_kpis(names)


# ── PDFs ─────────────────────────────────────────────────────────────────────

@app.get("/api/clients/{client}/pdfs")
def get_client_pdfs(client: str):
    if not ar.is_valid_client(client):
        raise HTTPException(404, "Client not found")
    return {"pdfs": ar.list_pdfs(client)}


@app.get("/api/clients/{client}/pdfs/{name}")
def get_pdf(client: str, name: str):
    if not ar.is_valid_client(client):
        raise HTTPException(404, "Client not found")
    p = ar.resolve_pdf_path(client, name)
    if not p:
        raise HTTPException(404, "PDF not found")
    return FileResponse(
        str(p),
        media_type="application/pdf",
        filename=p.name,
        headers={"Content-Disposition": f'inline; filename="{p.name}"'},
    )


@app.get("/api/clients/{client}/invoices")
def get_client_invoices(client: str):
    if not ar.is_valid_client(client):
        raise HTTPException(404, "Client not found")
    return {"invoices": ar.list_invoice_pdfs(client)}


@app.get("/api/clients/{client}/invoices/{name}")
def get_invoice_pdf(client: str, name: str):
    if not ar.is_valid_client(client):
        raise HTTPException(404, "Client not found")
    p = ar.resolve_invoice_pdf_path(client, name)
    if not p:
        raise HTTPException(404, "Invoice PDF not found")
    return FileResponse(
        str(p),
        media_type="application/pdf",
        filename=p.name,
        headers={"Content-Disposition": f'inline; filename="{p.name}"'},
    )


# ── Agent outputs ────────────────────────────────────────────────────────────

@app.get("/api/clients/{client}/outputs/{key}")
def get_output(client: str, key: str):
    if not ar.is_valid_client(client):
        raise HTTPException(404, "Client not found")
    return ar.read_output(key, client)


@app.get("/api/clients/{client}/outputs/{key}/export")
def export_output(client: str, key: str):
    if not ar.is_valid_client(client):
        raise HTTPException(404, "Client not found")
    p = ar.output_path_for(key, client)
    if not p or not p.exists():
        raise HTTPException(404, "Output not found")
    safe = client.replace(" ", "_")
    return FileResponse(
        str(p),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"{safe}_{key}.xlsx",
    )


# ── Interactive hierarchy graph (Plotly HTML) ────────────────────────────────

_PLOTLY_THEMES = {
    "dark":  {"bg": "#09090b", "surface": "#18181b", "line": "#27272a", "ink": "#fafafa", "ink2": "#a1a1aa"},
    "light": {"bg": "#f9fafb", "surface": "#ffffff", "line": "#e5e7eb", "ink": "#111827", "ink2": "#4b5563"},
}
_PLOTLY_FONT = "'Nunito Sans', ui-sans-serif, system-ui, -apple-system, sans-serif"


def _theme_plotly_html(html: str, theme: str) -> str:
    t = _PLOTLY_THEMES.get(theme, _PLOTLY_THEMES["dark"])
    style = (
        f"<style>html,body{{margin:0;padding:0;background:{t['bg']};}}"
        f"body{{font-family:{_PLOTLY_FONT};}}.plotly-graph-div{{margin:0 auto;}}</style>"
    )
    ink, ink2 = json.dumps(t["ink"]), json.dumps(t["ink2"])
    line, fontj = json.dumps(t["line"]), json.dumps(_PLOTLY_FONT)
    script = (
        f"<script>(function(){{var INK={ink},INK2={ink2},LINE={line},FONT={fontj};"
        "function apply(){var gd=document.querySelector('.plotly-graph-div');"
        "if(!gd||!window.Plotly||!gd.layout){return setTimeout(apply,60);}"
        "try{window.Plotly.relayout(gd,{'paper_bgcolor':'rgba(0,0,0,0)','plot_bgcolor':'rgba(0,0,0,0)',"
        "'font.color':INK,'font.family':FONT,'title.font.color':INK,"
        "'legend.font.color':INK2,'legend.bgcolor':'rgba(0,0,0,0)',"
        "'xaxis.gridcolor':LINE,'yaxis.gridcolor':LINE});}catch(e){}}"
        "if(document.readyState!=='loading'){apply();}else{document.addEventListener('DOMContentLoaded',apply);}"
        "})();</script>"
    )
    html = html.replace("</head>", style + "</head>", 1) if "</head>" in html else style + html
    html = html.replace("</body>", script + "</body>", 1) if "</body>" in html else html + script
    return html


@app.get("/api/clients/{client}/hierarchy/html")
def get_hierarchy_html(client: str, theme: str = "dark"):
    if not ar.is_valid_client(client):
        raise HTTPException(404, "Client not found")
    p = ar.hierarchy_html_path(client)
    if not p:
        raise HTTPException(404, "Interactive hierarchy graph not found.")
    html = p.read_text(encoding="utf-8", errors="ignore")
    return HTMLResponse(_theme_plotly_html(html, theme))


# ── Running agents (SSE — disabled in demo mode) ─────────────────────────────

@app.post("/api/clients/{client}/load")
async def load_client(client: str, force: bool = False):
    if not ar.is_valid_client(client):
        raise HTTPException(404, "Client not found")
    if config.DEMO_MODE:
        return await _sse(lambda: ar.demo_pipeline_events(client))
    return await _sse(lambda: ar.pipeline_events(client, force=force))


@app.post("/api/agents/{key}/run")
async def run_agent(key: str, req: RunRequest):
    if not ar.is_valid_client(req.client):
        raise HTTPException(404, "Client not found")
    if config.DEMO_MODE:
        return await _sse(lambda: ar.demo_single_agent_events(key, req.client))

    def gen():
        yield {"type": "agent_start", "key": key, "display": key, "index": 0, "total": 1}
        logs: list[str] = []
        result = ar.run_one_agent(key, req.client, log=lambda m: logs.append(str(m)))
        for line in logs[-30:]:
            yield {"type": "log", "key": key, "message": line}
        status = (result or {}).get("status", "complete")
        ok = status in ("complete", "ok", "cached") or (result and "rows" in result and status != "error")
        yield {
            "type": "agent_done", "key": key, "display": key,
            "status": "complete" if ok else (status or "error"),
            "summary": ar._summarize_result(key, result),
            "index": 0, "total": 1, "agentsDone": 1 if ok else 0, "result": result,
        }
        yield {"type": "pipeline_done", "client": req.client, "agentsDone": 1 if ok else 0, "total": 1, "elapsedMs": 0}

    return await _sse(gen)


# ── Rate-limited Chat ────────────────────────────────────────────────────────

@app.post("/api/chat")
def chat(req: ChatRequest, request: Request):
    if not req.focus:
        return JSONResponse(
            status_code=400,
            content={"detail": "Select at least one client.", "errorType": "validation", "reason": "No clients selected in the sidebar."},
        )
    if not req.messages:
        return JSONResponse(
            status_code=400,
            content={"detail": "Enter a question first.", "errorType": "validation", "reason": "Message list is empty."},
        )

    last_msg = str(req.messages[-1].get("content", "") or "")
    if len(last_msg) > config.CHAT_MAX_MESSAGE_CHARS:
        return JSONResponse(
            status_code=400,
            content={
                "detail": FREE_TIER_ERROR_MSG,
                "errorType": "api_error",
                "reason": f"Message length ({len(last_msg)} chars) exceeds the {config.CHAT_MAX_MESSAGE_CHARS}-character free-tier demo cap.",
            },
        )

    ip = _client_ip(request)
    # 1. Per-IP request quotas (protects shared free-tier budget)
    ok_min, _, retry_min = _limiter.check(f"chat:m:{ip}", config.CHAT_RATE_LIMIT_PER_MIN, 60)
    if not ok_min:
        return _rate_limit_response(
            f"Per-minute limit reached ({config.CHAT_RATE_LIMIT_PER_MIN} req/min). Wait {retry_min}s.",
            config.CHAT_RATE_LIMIT_PER_MIN,
            retry_min,
        )
    ok_hr, rem_hr, retry_hr = _limiter.check(f"chat:h:{ip}", config.CHAT_RATE_LIMIT_PER_HOUR, 3600)
    if not ok_hr:
        return _rate_limit_response(
            f"Hourly demo limit reached ({config.CHAT_RATE_LIMIT_PER_HOUR} req/hr). Try again in {max(1, retry_hr // 60)} min.",
            config.CHAT_RATE_LIMIT_PER_HOUR,
            retry_hr,
        )
    ok_day, _, retry_day = _limiter.check(f"chat:d:{ip}", config.CHAT_RATE_LIMIT_PER_DAY, 86400)
    if not ok_day:
        return _rate_limit_response(
            f"Daily demo limit reached ({config.CHAT_RATE_LIMIT_PER_DAY} req/day). Try again in {max(1, retry_day // 3600)} hr.",
            config.CHAT_RATE_LIMIT_PER_DAY,
            retry_day,
        )

    # 2. Global request caps (safeguard Groq 10 RPM / 100 RPD)
    ok_gmin, _, retry_gmin = _limiter.check("chat:global:m", config.CHAT_GLOBAL_RATE_LIMIT_PER_MIN, 60)
    if not ok_gmin:
        return _rate_limit_response(
            f"Shared demo burst limit reached ({config.CHAT_GLOBAL_RATE_LIMIT_PER_MIN} req/min). Wait {retry_gmin}s.",
            config.CHAT_GLOBAL_RATE_LIMIT_PER_MIN,
            retry_gmin,
        )
    ok_gday, _, retry_gday = _limiter.check("chat:global:d", config.CHAT_GLOBAL_RATE_LIMIT_PER_DAY, 86400)
    if not ok_gday:
        return _rate_limit_response(
            f"Shared daily demo request cap reached ({config.CHAT_GLOBAL_RATE_LIMIT_PER_DAY}/day).",
            config.CHAT_GLOBAL_RATE_LIMIT_PER_DAY,
            retry_gday,
        )

    # 3. Global token budget check (safeguard Groq 8K TPM / 200K TPD)
    est_tokens = 3800 if config.CHAT_API_KEY else 0
    if est_tokens:
        ok_tpm, _, retry_tpm = _token_limiter.check("tok:m", est_tokens, config.CHAT_GLOBAL_TOKENS_PER_MIN, 60)
        if not ok_tpm:
            return _rate_limit_response(
                f"Token-per-minute limit reached ({config.CHAT_GLOBAL_TOKENS_PER_MIN} TPM cap). Wait {retry_tpm}s.",
                config.CHAT_GLOBAL_TOKENS_PER_MIN,
                retry_tpm,
            )
        ok_tpd, _, retry_tpd = _token_limiter.check("tok:d", est_tokens, config.CHAT_GLOBAL_TOKENS_PER_DAY, 86400)
        if not ok_tpd:
            return _rate_limit_response(
                f"Daily token limit reached ({config.CHAT_GLOBAL_TOKENS_PER_DAY} TPD cap).",
                config.CHAT_GLOBAL_TOKENS_PER_DAY,
                retry_tpd,
            )

    try:
        data = ar.build_chat_reply(req.focus, req.messages, use_invoices=req.invoices)
        used = int(data.pop("tokensUsed", 0) or 0)
        if used:
            _token_limiter.record("tok:m", used)
            _token_limiter.record("tok:d", used)
        return JSONResponse(
            content=data,
            headers={
                "X-RateLimit-Limit": str(config.CHAT_RATE_LIMIT_PER_HOUR),
                "X-RateLimit-Remaining": str(rem_hr),
            },
        )
    except ValueError as e:
        return JSONResponse(
            status_code=400,
            content={"detail": FREE_TIER_ERROR_MSG, "errorType": "api_error", "reason": str(e)},
        )
    except Exception as e:  # noqa: BLE001
        raw = str(e).strip() or e.__class__.__name__
        if _is_rate_limit_error(e):
            return _rate_limit_response(raw[:260], config.CHAT_GLOBAL_RATE_LIMIT_PER_MIN, 60)
        return JSONResponse(
            status_code=502,
            content={
                "detail": FREE_TIER_ERROR_MSG,
                "errorType": "api_error",
                "reason": raw[:280],
            },
        )


# ── Feedback ─────────────────────────────────────────────────────────────────

@app.post("/api/feedback")
def submit_feedback(req: FeedbackRequest, request: Request):
    if not req.title.strip() and not req.description.strip():
        raise HTTPException(400, "Provide a title or description.")
    ip = _client_ip(request)
    ok, _, retry = _limiter.check(f"fb:h:{ip}", config.FEEDBACK_RATE_LIMIT_PER_HOUR, 3600)
    if not ok:
        raise HTTPException(429, f"Feedback limit reached. Retry in {retry}s.")
    return ar.save_feedback(req.model_dump())


# ── Dictionary ───────────────────────────────────────────────────────────────

@app.get("/api/dictionary")
def get_dictionary():
    resolved = config.default_dictionary()
    exists = bool(resolved and resolved.exists())
    return {
        "resolvedName": resolved.name if exists else "",
        "matchingEnabled": exists,
    }


@app.post("/api/dictionary")
async def upload_dictionary(file: UploadFile = File(...)):
    _require_writable()
    name = Path(file.filename or "dictionary.xlsx").name
    if not name.lower().endswith((".xlsx", ".xls")):
        raise HTTPException(400, "Dictionary must be an .xlsx/.xls file")
    dest = ar.safe_resolve_under(config.INPUT_DIR, name)
    if not dest:
        raise HTTPException(400, "Invalid filename")
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(400, "File exceeds 10 MB limit")
    dest.write_bytes(data)
    app_settings.update({"dict_path": str(dest)})
    return {"name": name, "saved": True}


# ── Static SPA (single-origin prod) ──────────────────────────────────────────
if SPA_DIST.exists():
    app.mount("/", StaticFiles(directory=str(SPA_DIST), html=True), name="spa")
else:
    @app.get("/")
    def _no_spa():
        return JSONResponse({"message": "BillOS API is running. Build frontend/dist to serve the UI."})


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "0.0.0.0")
    uvicorn.run("server:app", host=host, port=port, reload=False)
