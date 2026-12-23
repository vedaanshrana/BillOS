/**
 * Typed client for the BillOS Contract Intelligence API.
 * All paths are relative ("/api/...") so dev proxy and prod single-origin both work.
 */
import type {
  BackendConfig,
  ChatResponse,
  ClientStatus,
  MetricsResult,
  OutputTable,
  PipelineEvent,
  Portfolio,
  Settings,
} from './types'

const BASE = ''
const enc = encodeURIComponent

async function j<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    let detail = ''
    let reason = ''
    try {
      const body = await res.json()
      detail = body?.detail ?? ''
      reason = body?.reason ?? ''
    } catch {
      detail = await res.text().catch(() => '')
    }
    if (res.status === 429 && !detail) {
      detail = 'Your demo trial is over — try again later.'
    } else if (res.status >= 500 && !detail) {
      detail =
        'Demo version uses a free API tier — this request cannot be handled. Switch to a paid API key.'
    }
    const msg = reason
      ? `**${detail || `${res.status} ${res.statusText}`}**\n\n**Reason:** ${reason}`
      : detail || `${res.status} ${res.statusText}`
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => j<{ ok: boolean; demoMode: boolean; chatMode: string }>('/api/health'),
  config: () => j<BackendConfig>('/api/config'),

  getSettings: () => j<Settings>('/api/settings'),
  putSettings: (patch: Partial<Settings>) =>
    j<Settings>('/api/settings', { method: 'PUT', body: JSON.stringify(patch) }),

  clients: (status = true) => j<ClientStatus[]>(`/api/clients?status=${status}`),
  clientStatus: (client: string) => j<ClientStatus>(`/api/clients/${enc(client)}/status`),
  metrics: (client: string) => j<MetricsResult>(`/api/clients/${enc(client)}/metrics`),

  portfolio: (clients: string[]) =>
    j<Portfolio>(`/api/portfolio?clients=${enc(clients.join(','))}`),

  pdfs: (client: string) =>
    j<{ pdfs: { name: string; label: string }[] }>(`/api/clients/${enc(client)}/pdfs`),
  pdfUrl: (client: string, name: string, page?: number | null) => {
    const frag = page ? `#page=${page}` : ''
    return `/api/clients/${enc(client)}/pdfs/${enc(name)}${frag}`
  },
  invoices: (client: string) =>
    j<{ invoices: { name: string; label: string; kind: 'invoice' }[] }>(
      `/api/clients/${enc(client)}/invoices`,
    ),
  invoicePdfUrl: (client: string, name: string) =>
    `/api/clients/${enc(client)}/invoices/${enc(name)}`,

  output: (client: string, key: string) =>
    j<OutputTable>(`/api/clients/${enc(client)}/outputs/${enc(key)}`),
  exportUrl: (client: string, key: string) =>
    `/api/clients/${enc(client)}/outputs/${enc(key)}/export`,

  hierarchyHtmlUrl: (client: string, theme: 'dark' | 'light' = 'dark') =>
    `/api/clients/${enc(client)}/hierarchy/html?theme=${enc(theme)}`,

  chat: (focus: string[], messages: { role: string; content: string }[], invoices: boolean) =>
    j<ChatResponse>('/api/chat', {
      method: 'POST',
      body: JSON.stringify({ focus, messages, invoices }),
    }),

  submitFeedback: (payload: {
    category: string
    title: string
    description: string
    question: string
    answer: string
    clients: string[]
    chat_model: string
    user_name: string
    user_email: string
  }) =>
    j<{ saved: boolean; count: number }>('/api/feedback', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  dictionary: () =>
    j<{ resolvedName: string; matchingEnabled: boolean }>('/api/dictionary'),

  uploadDictionary: async (file: File) => {
    const form = new FormData()
    form.append('file', file)
    const res = await fetch(`${BASE}/api/dictionary`, { method: 'POST', body: form })
    if (!res.ok) {
      let detail = ''
      try {
        detail = (await res.json())?.detail ?? ''
      } catch {
        detail = await res.text().catch(() => '')
      }
      throw new Error(detail || `${res.status} ${res.statusText}`)
    }
    return res.json() as Promise<{ name: string; saved: boolean }>
  },
}

export function streamPipeline(
  path: string,
  body: Record<string, unknown> | null,
  onEvent: (ev: PipelineEvent) => void,
  onDone?: () => void,
  onError?: (e: Error) => void,
): () => void {
  const ctrl = new AbortController()
  ;(async () => {
    try {
      const res = await fetch(`${BASE}${path}`, {
        method: 'POST',
        headers: body ? { 'Content-Type': 'application/json' } : {},
        body: body ? JSON.stringify(body) : undefined,
        signal: ctrl.signal,
      })
      if (!res.ok || !res.body) {
        let detail = ''
        try {
          detail = (await res.json())?.detail ?? ''
        } catch {
          detail = `${res.status} ${res.statusText}`
        }
        throw new Error(detail || `${res.status} ${res.statusText}`)
      }
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buf = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buf += decoder.decode(value, { stream: true })
        const chunks = buf.split('\n\n')
        buf = chunks.pop() ?? ''
        for (const chunk of chunks) {
          const line = chunk.split('\n').find((l) => l.startsWith('data:'))
          if (!line) continue
          const payload = line.slice(5).trim()
          if (!payload) continue
          try {
            onEvent(JSON.parse(payload) as PipelineEvent)
          } catch {
            /* ignore malformed event */
          }
        }
      }
      onDone?.()
    } catch (e) {
      if ((e as Error).name !== 'AbortError') onError?.(e as Error)
      else onDone?.()
    }
  })()
  return () => ctrl.abort()
}

const DEMO_AGENT_LOGS: Record<string, string[]> = {
  contract_hierarchy: [
    'Scanning client PDF corpus and classifying document types…',
    'Linking amendments, POs, license agreements & order forms to parent MSA…',
    'Loaded interactive contract hierarchy graph (pre-computed).',
  ],
  contract_scope: [
    'Inspecting cover & signature pages (typed / scanned / photographed / handwritten)…',
    'Extracted addresses, signatories, and executive summaries.',
  ],
  product_module: [
    'Mapping product schedules and service modules across agreements…',
    'Loaded structured product hierarchy (pre-computed).',
  ],
  fee_digitization: [
    'Scanning fee schedule tables & checkbox states across contract pages…',
    'Normalized dollar and textual fee items (Included / Waived / Prev Paid).',
  ],
  material_match: [
    'Embedding fee descriptions against BillOS catalog (BOS-*)…',
    'Assigned standardized service codes with confidence scores.',
  ],
  material_validation: [
    'Cross-referencing matched codes against sample ERP invoice history…',
    'Scored GREEN / YELLOW / RED validation confidence bands.',
  ],
  cpi_terms: [
    'Scanning renewal & pricing clauses for CPI-U escalation caps…',
    'Extracted eligibility months, caps, and notice windows.',
  ],
  termination_clause: [
    'Analyzing for-cause and for-convenience termination provisions…',
    'Extracted cure periods, notice windows, and early-termination rules.',
  ],
  mnr_template: [
    'Assembling color-coded ERP billing setup draft…',
    'Ready for Excel export (pre-computed result).',
  ],
}

const DEMO_AGENT_KEYS = [
  ['contract_hierarchy', 'Hierarchy Agent'],
  ['contract_scope', 'Engagement Overview Agent'],
  ['product_module', 'Product Module Agent'],
  ['fee_digitization', 'Fee Description Agent'],
  ['material_match', 'Material Code Matching Agent'],
  ['material_validation', 'Invoice Validated Material Agent'],
  ['cpi_terms', 'CPI Terms Agent'],
  ['termination_clause', 'Termination Clause Agent'],
  ['mnr_template', 'Billing Setup Template Agent'],
] as const

/**
 * Pure frontend simulated stream for portfolio demo mode.
 * Produces smooth live progress & log events with zero backend calls or SSE drops,
 * while all displayed data continues to come from the pre-computed outputs.
 */
function simulateEvents(
  steps: { key: string; display: string }[],
  client: string,
  onEvent: (ev: PipelineEvent) => void,
  onDone?: () => void,
): () => void {
  let cancelled = false
  let timer: ReturnType<typeof setTimeout> | null = null
  const startedAt = performance.now()
  const total = steps.length

  const schedule = (fn: () => void, ms: number) => {
    timer = setTimeout(() => {
      if (!cancelled) fn()
    }, ms)
  }

  schedule(() => {
    onEvent({ type: 'pipeline_start', client, total })
    let stepIdx = 0

    const runStep = () => {
      if (cancelled) return
      if (stepIdx >= total) {
        onEvent({
          type: 'pipeline_done',
          client,
          agentsDone: total,
          total,
          elapsedMs: Math.round(performance.now() - startedAt),
        })
        onDone?.()
        return
      }

      const { key, display } = steps[stepIdx]
      const logs = DEMO_AGENT_LOGS[key] ?? [`Running ${display}…`]
      onEvent({ type: 'agent_start', key, display, internal: false, index: stepIdx, total })

      let logIdx = 0
      const emitLog = () => {
        if (cancelled) return
        if (logIdx < logs.length) {
          onEvent({ type: 'log', key, message: logs[logIdx] })
          logIdx++
          schedule(emitLog, 260 + Math.floor(Math.random() * 140))
          return
        }
        onEvent({
          type: 'agent_done',
          key,
          display,
          status: 'complete',
          summary: 'complete (pre-computed)',
          index: stepIdx,
          total,
          agentsDone: stepIdx + 1,
        })
        stepIdx++
        schedule(runStep, 180)
      }

      schedule(emitLog, 220)
    }

    runStep()
  }, 60)

  return () => {
    cancelled = true
    if (timer) clearTimeout(timer)
  }
}

export function loadClientStream(
  client: string,
  onEvent: (ev: PipelineEvent) => void,
  onDone?: () => void,
  _onError?: (e: Error) => void,
) {
  return simulateEvents(
    DEMO_AGENT_KEYS.map(([key, display]) => ({ key, display })),
    client,
    onEvent,
    onDone,
  )
}

export function runAgentStream(
  key: string,
  client: string,
  onEvent: (ev: PipelineEvent) => void,
  onDone?: () => void,
  _onError?: (e: Error) => void,
) {
  const display = DEMO_AGENT_KEYS.find(([k]) => k === key)?.[1] ?? key
  return simulateEvents([{ key, display }], client, onEvent, onDone)
}
