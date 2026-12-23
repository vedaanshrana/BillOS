import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import type {
  BackendConfig,
  ChatSession,
  ClientStatus,
  Settings,
  TabId,
  User,
} from './types'
import { api } from './api'

export type SelectMode = 'single' | 'multi'

const LEGACY_SESS_KEY = 'billos.sessions.v1'

function clearPersistedSessions() {
  try {
    localStorage.removeItem(LEGACY_SESS_KEY)
  } catch {
    /* ignore storage errors */
  }
}

interface Store {
  user: User | null
  login: (u: User) => void
  logout: () => void

  theme: 'dark' | 'light'
  toggleTheme: () => void

  sidebarCollapsed: boolean
  setSidebarCollapsed: (v: boolean) => void

  config: BackendConfig | null
  settings: Settings | null
  saveSettings: (patch: Partial<Settings>) => Promise<void>

  clients: ClientStatus[]
  clientsLoading: boolean
  refreshClients: () => void

  selectMode: SelectMode
  setSelectMode: (m: SelectMode) => void
  selectedIds: Set<string>
  toggleClient: (name: string) => void
  clearSelection: () => void
  selectAll: (names?: string[]) => void

  scopeClients: ClientStatus[]
  scopeNames: string[]
  scopeLabel: string

  activeTab: TabId
  setActiveTab: (t: TabId) => void

  settingsOpen: boolean
  setSettingsOpen: (v: boolean) => void

  sessions: ChatSession[]
  activeSessionId: string | null
  setActiveSessionId: (id: string | null) => void
  upsertSession: (s: ChatSession) => void
  deleteSession: (id: string) => void
}

const Ctx = createContext<Store | null>(null)

export function AppProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [theme, setTheme] = useState<'dark' | 'light'>('dark')
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)

  const [config, setConfig] = useState<BackendConfig | null>(null)
  const [settings, setSettings] = useState<Settings | null>(null)

  const [clients, setClients] = useState<ClientStatus[]>([])
  const [clientsLoading, setClientsLoading] = useState(false)

  const [selectMode, setSelectModeRaw] = useState<SelectMode>('multi')
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())

  const [activeTab, setActiveTab] = useState<TabId>('dashboard')
  const [settingsOpen, setSettingsOpen] = useState(false)

  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null)

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
  }, [theme])

  const refreshClients = useCallback(() => {
    setClientsLoading(true)
    api
      .clients()
      .then(setClients)
      .catch(() => setClients([]))
      .finally(() => setClientsLoading(false))
  }, [])

  useEffect(() => {
    if (!user) return
    let alive = true
    api
      .config()
      .then((cfg) => {
        if (!alive) return
        setConfig(cfg)
        setSettings(cfg.settings)
      })
      .catch(() => {
        /* surfaced by views */
      })
    refreshClients()
    return () => {
      alive = false
    }
  }, [user, refreshClients])

  const toggleClient = useCallback(
    (name: string) => {
      setSelectedIds((prev) => {
        if (selectMode === 'single') return new Set(prev.has(name) ? [] : [name])
        const next = new Set(prev)
        if (next.has(name)) next.delete(name)
        else next.add(name)
        return next
      })
    },
    [selectMode],
  )

  const selectAll = useCallback(
    (names?: string[]) => {
      setSelectedIds(new Set(names ?? clients.map((c) => c.client)))
    },
    [clients],
  )

  const setSelectMode = useCallback((m: SelectMode) => {
    setSelectModeRaw(m)
    if (m === 'single')
      setSelectedIds((prev) => {
        const first = prev.values().next().value
        return new Set(first ? [first] : [])
      })
  }, [])

  const scopeClients = useMemo(
    () => (selectedIds.size === 0 ? clients : clients.filter((c) => selectedIds.has(c.client))),
    [selectedIds, clients],
  )
  const scopeNames = useMemo(() => scopeClients.map((c) => c.client), [scopeClients])

  const saveSettings = useCallback(async (patch: Partial<Settings>) => {
    const next = await api.putSettings(patch)
    setSettings(next)
  }, [])

  const upsertSession = useCallback((s: ChatSession) => {
    setSessions((prev) =>
      [s, ...prev.filter((x) => x.id !== s.id)]
        .sort((a, b) => b.updatedAt - a.updatedAt)
        .slice(0, 50),
    )
  }, [])

  const deleteSession = useCallback((id: string) => {
    setSessions((prev) => prev.filter((x) => x.id !== id))
    setActiveSessionId((cur) => (cur === id ? null : cur))
  }, [])

  const store: Store = {
    user,
    login: (u: User) => {
      clearPersistedSessions()
      setSessions([])
      setActiveSessionId(null)
      setUser(u)
    },
    logout: () => {
      clearPersistedSessions()
      setUser(null)
      setSelectedIds(new Set())
      setClients([])
      setSessions([])
      setActiveSessionId(null)
    },
    theme,
    toggleTheme: () => setTheme((t) => (t === 'dark' ? 'light' : 'dark')),
    sidebarCollapsed,
    setSidebarCollapsed,
    config,
    settings,
    saveSettings,
    clients,
    clientsLoading,
    refreshClients,
    selectMode,
    setSelectMode,
    selectedIds,
    toggleClient,
    clearSelection: () => setSelectedIds(new Set()),
    selectAll,
    scopeClients,
    scopeNames,
    scopeLabel: selectedIds.size === 0 ? `All ${clients.length} Clients` : `${selectedIds.size} Selected`,
    activeTab,
    setActiveTab,
    settingsOpen,
    setSettingsOpen,
    sessions,
    activeSessionId,
    setActiveSessionId,
    upsertSession,
    deleteSession,
  }

  return <Ctx.Provider value={store}>{children}</Ctx.Provider>
}

export function useApp() {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useApp outside AppProvider')
  return ctx
}

export function formatMs(ms: number) {
  const m = Math.floor(ms / 60000)
  const s = Math.floor((ms % 60000) / 1000)
  const mmm = Math.floor(ms % 1000)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}.${String(mmm).padStart(3, '0')}`
}

export function formatInt(n: number) {
  return Math.round(n || 0).toLocaleString('en-US')
}

export function formatDuration(seconds: number) {
  const total = Math.max(0, Math.round(seconds || 0))
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${m}m ${s}s`
}

export function formatUsd(n: number) {
  const v = n || 0
  const digits = v > 0 && v < 0.01 ? 4 : 2
  return `$${v.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })}`
}
