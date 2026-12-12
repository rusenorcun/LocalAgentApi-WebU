import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Cpu,
  Languages,
  Sparkles,
  SlidersHorizontal,
  Activity,
  Plus,
  ArrowUpRight,
  ArrowUp,
  Pin,
  Folder,
  Bookmark,
} from 'lucide-react'
import { api } from '../../api/client'
import { createChat, getChats, listBookmarks, type ChatSummary } from '../../api/chats'
import { listProjects, type ProjectOut } from '../../api/projects'
import { getModels } from '../../api/models'
import { getMe } from '../../api/auth'
import { type SystemStats } from '../../api/system'
import { useAuthStore } from '../../store/authStore'
import { useUIStore } from '../../store/uiStore'
import ModelSelector from '../../components/chat/ModelSelector'
import { toast } from '../../components/ui/Feedback'

function formatRelative(iso?: string | null): string {
  if (!iso) return ''
  const diff = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'az önce'
  if (mins < 60) return `${mins} dk`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs} sa`
  const days = Math.floor(hrs / 24)
  if (days < 7) return `${days} g`
  return new Date(iso).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short' })
}

export default function OverviewPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const role = useAuthStore((s) => s.role)
  const username = useAuthStore((s) => s.username)
  const isAdmin = role === 'admin'
  const setActiveProjectId = useUIStore((s) => s.setActiveProjectId)

  const [quickPrompt, setQuickPrompt] = useState('')
  const [selectedModel, setSelectedModel] = useState('')
  const [selectedProjectId, setSelectedProjectId] = useState('')
  const [launching, setLaunching] = useState(false)

  const { data: me } = useQuery({
    queryKey: ['me'],
    queryFn: () => getMe().then((r) => r.data),
    staleTime: 60_000,
  })
  const canStudio = isAdmin || Boolean(me?.can_generate_images)

  const { data: modelsResp } = useQuery({
    queryKey: ['models', false],
    queryFn: () => getModels(false),
  })
  const models = modelsResp?.data?.models ?? []

  useEffect(() => {
    if (!selectedModel && models.length > 0) {
      const def =
        modelsResp?.data?.default ||
        models.find((m: any) => m.is_default)?.ollama_name ||
        models.find((m: any) => !m.internal)?.ollama_name ||
        models[0]?.ollama_name ||
        ''
      if (def) setSelectedModel(def)
    }
  }, [models, modelsResp?.data?.default, selectedModel])

  // DİKKAT: ['chats'] anahtarı Sidebar & CommandPalette ile paylaşılıyor — dizi dönmeli!
  const chatsQ = useQuery<ChatSummary[]>({
    queryKey: ['chats'],
    queryFn: () => getChats().then((r) => r.data.chats),
  })
  const projectsQ = useQuery<ProjectOut[]>({
    queryKey: ['projects'],
    queryFn: () => listProjects().then((r) => r.data),
  })
  const bookmarksQ = useQuery({
    queryKey: ['bookmarks'],
    queryFn: () => listBookmarks().then((r) => r.data.bookmarks),
  })

  const statsQ = useQuery({
    queryKey: ['admin', 'stats'],
    queryFn: () => api.get('/api/v2/admin/stats').then((r) => r.data),
    enabled: isAdmin,
    refetchInterval: 30000,
  })
  const statusQ = useQuery({
    queryKey: ['admin', 'ollama-status'],
    queryFn: () => api.get('/api/v2/models/admin/status').then((r) => r.data),
    enabled: isAdmin,
    refetchInterval: 10000,
  })
  const sysQ = useQuery<SystemStats>({
    queryKey: ['admin', 'system', 'stats'],
    queryFn: () => api.get('/api/v2/admin/system/stats').then((r) => r.data),
    enabled: isAdmin,
    refetchInterval: 5000,
  })
  const auditQ = useQuery({
    queryKey: ['admin', 'audit', 'overview'],
    queryFn: () => api.get('/api/v2/admin/audit', { params: { limit: 5 } }).then((r) => r.data),
    enabled: isAdmin,
  })

  const launchQuickChat = async () => {
    const trimmed = quickPrompt.trim()
    if (!trimmed || launching) return
    setLaunching(true)
    try {
      const res = await createChat(
        trimmed.slice(0, 48),
        selectedModel || undefined,
        selectedProjectId || undefined,
      )
      const id = res.data.id
      if (selectedProjectId) setActiveProjectId(selectedProjectId)
      sessionStorage.setItem('pending-initial-prompt', JSON.stringify({ chatId: id, content: trimmed }))
      qc.invalidateQueries({ queryKey: ['chats'] })
      qc.invalidateQueries({ queryKey: ['projects'] })
      navigate(`/chat/${id}`)
    } catch (err: any) {
      toast(err?.response?.data?.detail || 'Sohbet başlatılamadı', 'error')
    } finally {
      setLaunching(false)
    }
  }

  const chats = chatsQ.data ?? []
  const projects = projectsQ.data ?? []
  const bookmarks = bookmarksQ.data ?? []
  const projectMap = new Map(projects.map((p) => [p.id, p]))
  const recentChats = [...chats]
    .sort((a, b) => Number(b.pinned) - Number(a.pinned) || new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime())
    .slice(0, 6)

  const { totals, activity } = statsQ.data ?? {}
  const installed: any[] = statusQ.data?.installed ?? []
  const running: any[] = statusQ.data?.running ?? []
  const runningNames = new Set(running.map((m: any) => m.name))
  const logs: any[] = auditQ.data?.logs ?? []
  const sys = sysQ.data

  return (
    <div className="flex flex-col gap-6 anim-fade-up">
      {/* 1. Karşılama & Hızlı Başlat */}
      <section className="pm-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <h1
            className="text-xl font-semibold m-0"
            style={{ color: 'var(--text)', letterSpacing: '-.02em' }}
          >
            Hoş geldin{username ? `, ${username}` : ''}
          </h1>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => navigate('/chat')}
              className="pm-btn-ghost px-3 py-1.5 text-xs"
            >
              <Plus size={13} /> Yeni Sohbet
            </button>
            <button
              type="button"
              onClick={() => navigate('/translate')}
              className="pm-btn-ghost px-3 py-1.5 text-xs"
            >
              <Languages size={13} /> Çeviri
            </button>
            {canStudio && (
              <button
                type="button"
                onClick={() => navigate('/studio')}
                className="pm-btn-ghost px-3 py-1.5 text-xs"
              >
                <Sparkles size={13} /> Stüdyo
              </button>
            )}
            <button
              type="button"
              onClick={() => navigate('/settings/persona')}
              className="pm-btn-ghost px-3 py-1.5 text-xs"
            >
              <SlidersHorizontal size={13} /> Ayarlar
            </button>
          </div>
        </div>

        <div
          className="rounded-xl p-3.5 flex flex-col gap-3"
          style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}
        >
          <textarea
            value={quickPrompt}
            onChange={(e) => setQuickPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                launchQuickChat()
              }
            }}
            rows={2}
            disabled={launching}
            placeholder="Bir soru sor veya yeni bir görev başlat…"
            className="w-full resize-none bg-transparent text-sm outline-none leading-relaxed"
            style={{ color: 'var(--text)' }}
          />
          <div
            className="flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t"
            style={{ borderColor: 'var(--border)' }}
          >
            <div className="flex flex-wrap items-center gap-2">
              <ModelSelector value={selectedModel} onChange={setSelectedModel} direction="down" />
              {projects.length > 0 && (
                <div
                  className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs"
                  style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
                >
                  <Folder size={13} style={{ color: 'var(--accent)' }} />
                  <select
                    value={selectedProjectId}
                    onChange={(e) => setSelectedProjectId(e.target.value)}
                    className="bg-transparent outline-none text-xs cursor-pointer"
                    style={{ color: 'var(--text)' }}
                    aria-label="Proje seç"
                  >
                    <option value="" style={{ background: 'var(--surface)' }}>Proje yok</option>
                    {projects.map((p) => (
                      <option key={p.id} value={p.id} style={{ background: 'var(--surface)' }}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
            <button
              type="button"
              onClick={launchQuickChat}
              disabled={!quickPrompt.trim() || launching}
              className="pm-btn-primary px-4 py-1.5 text-xs"
            >
              <span>Gönder</span>
              <ArrowUp size={14} />
            </button>
          </div>
        </div>
      </section>

      {/* 2. Son Sohbetler */}
      <section className="pm-card p-5">
        <div className="flex justify-between items-center mb-3.5">
          <h2 className="text-[15px] font-semibold m-0" style={{ color: 'var(--text)' }}>
            Son Sohbetler
          </h2>
          <button
            type="button"
            onClick={() => navigate('/chat')}
            className="inline-flex items-center gap-1 text-xs font-medium hover:underline"
            style={{ border: 'none', background: 'none', color: 'var(--accent)', cursor: 'pointer' }}
          >
            Tümü <ArrowUpRight size={13} />
          </button>
        </div>

        {recentChats.length === 0 ? (
          <p className="text-sm m-0 py-2" style={{ color: 'var(--text-3)' }}>
            Henüz sohbet yok. Yukarıdan ilk sohbetini başlatabilirsin.
          </p>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {recentChats.map((c) => {
              const proj = c.project_ids?.[0] ? projectMap.get(c.project_ids[0]) : undefined
              return (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => navigate(`/chat/${c.id}`)}
                  className="text-left p-3.5 rounded-xl transition-colors hover:bg-[var(--surface-2)] cursor-pointer flex flex-col gap-1.5 min-w-0"
                  style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}
                >
                  <div className="flex items-center gap-1.5 min-w-0">
                    {c.pinned && <Pin size={12} style={{ color: 'var(--accent)', flexShrink: 0 }} />}
                    {proj && (
                      <span
                        className="w-2 h-2 rounded-full shrink-0"
                        style={{ background: proj.color || 'var(--accent)' }}
                        title={proj.name}
                      />
                    )}
                    <span className="text-[13px] font-medium truncate flex-1" style={{ color: 'var(--text)' }}>
                      {c.title}
                    </span>
                  </div>
                  <div
                    className="flex items-center justify-between text-[11.5px]"
                    style={{ color: 'var(--text-3)' }}
                  >
                    <span className="truncate max-w-[140px]">{c.model}</span>
                    <span className="shrink-0">{formatRelative(c.updated_at)}</span>
                  </div>
                </button>
              )
            })}
          </div>
        )}
      </section>

      {/* 3. Projeler & Yer İmleri */}
      <section className="grid md:grid-cols-2 gap-4">
        <div className="pm-card p-5 min-w-0">
          <div className="flex justify-between items-center mb-3.5">
            <h2 className="text-[15px] font-semibold m-0" style={{ color: 'var(--text)' }}>
              Projeler
            </h2>
            <button
              type="button"
              onClick={() => { setActiveProjectId(null); navigate('/chat') }}
              className="inline-flex items-center gap-1 text-xs font-medium hover:underline"
              style={{ border: 'none', background: 'none', color: 'var(--accent)', cursor: 'pointer' }}
            >
              Yönet <ArrowUpRight size={13} />
            </button>
          </div>
          {projects.length === 0 ? (
            <p className="text-sm m-0 py-2" style={{ color: 'var(--text-3)' }}>
              Henüz proje oluşturulmadı. Sohbet kenar çubuğundan proje oluşturarak belge ve yönergelerini gruplayabilirsin.
            </p>
          ) : (
            <div className="space-y-2">
              {projects.slice(0, 5).map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => { setActiveProjectId(p.id); navigate('/chat') }}
                  className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-left transition-colors hover:bg-[var(--surface-2)]"
                  style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border-2)', cursor: 'pointer' }}
                >
                  <span
                    className="w-2.5 h-2.5 rounded-full shrink-0"
                    style={{ background: p.color || 'var(--accent)' }}
                  />
                  <div className="flex-1 min-w-0">
                    <div className="text-xs font-medium truncate" style={{ color: 'var(--text)' }}>
                      {p.name}
                    </div>
                    {p.description && (
                      <div className="text-[11px] truncate" style={{ color: 'var(--text-3)' }}>
                        {p.description}
                      </div>
                    )}
                  </div>
                  <span className="text-[11px] shrink-0" style={{ color: 'var(--text-3)' }}>
                    {p.chat_count} sohbet · {p.doc_count} belge
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="pm-card p-5 min-w-0">
          <div className="flex justify-between items-center mb-3.5">
            <h2 className="text-[15px] font-semibold m-0" style={{ color: 'var(--text)' }}>
              Yer İmleri
            </h2>
            <span className="text-xs" style={{ color: 'var(--text-3)' }}>
              {bookmarks.length} kayıt
            </span>
          </div>
          {bookmarks.length === 0 ? (
            <p className="text-sm m-0 py-2" style={{ color: 'var(--text-3)' }}>
              Önemli mesajları yıldızlayarak buradan tek tıkla ulaşabilirsin.
            </p>
          ) : (
            <div className="space-y-2">
              {bookmarks.slice(0, 4).map((b) => (
                <button
                  key={b.message_id}
                  type="button"
                  onClick={() => navigate(`/chat/${b.chat_id}?msg=${b.message_id}`)}
                  className="w-full text-left px-3 py-2 rounded-lg transition-colors hover:bg-[var(--surface-2)]"
                  style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border-2)', cursor: 'pointer' }}
                >
                  <div className="flex items-center justify-between gap-2 mb-0.5">
                    <span className="inline-flex items-center gap-1 text-[11px] font-medium truncate" style={{ color: 'var(--accent)' }}>
                      <Bookmark size={11} fill="currentColor" /> {b.chat_title}
                    </span>
                    <ArrowUpRight size={12} style={{ color: 'var(--text-3)' }} />
                  </div>
                  <p className="text-xs line-clamp-1 m-0" style={{ color: 'var(--text-2)' }}>
                    {b.content}
                  </p>
                </button>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* 4. Sistem Özeti (Yalnızca Admin) */}
      {isAdmin && (
        <section className="pm-card p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 pb-3.5" style={{ borderBottom: '1px solid var(--border-2)' }}>
            <div className="flex items-center gap-2.5">
              <span data-dot={sys?.ollama_online ? 'active' : 'idle'} />
              <div>
                <h2 className="text-[15px] font-semibold m-0" style={{ color: 'var(--text)' }}>
                  Sistem Özeti
                </h2>
                <div className="text-xs mt-0.5" style={{ color: 'var(--text-3)' }}>
                  Ollama {sys?.ollama_online ? 'Çevrimiçi' : 'Çevrimdışı'}
                  {running.length > 0 ? ` · Bellekte: ${running.map((m: any) => m.name).join(', ')}` : ''}
                </div>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs" style={{ color: 'var(--text-2)' }}>
              {sys?.cpu_usage != null && <span>CPU %{Math.round(sys.cpu_usage)}</span>}
              {sys?.memory_usage != null && <span>RAM %{Math.round(sys.memory_usage)}</span>}
              {sys?.gpu_usage != null && <span>GPU %{Math.round(sys.gpu_usage)}</span>}
              {sys?.vram_usage != null && <span>VRAM %{Math.round(sys.vram_usage)}</span>}
              <button
                type="button"
                onClick={() => navigate('/system')}
                className="pm-btn-ghost px-2.5 py-1 text-xs"
              >
                <Activity size={13} /> Monitör
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {[
              { label: 'Kullanıcı', value: totals?.users ?? '—' },
              { label: 'Sohbet', value: totals?.chats ?? '—' },
              { label: 'Mesaj', value: totals?.messages ?? '—' },
              { label: 'Son 24s Mesaj', value: activity?.messages_24h ?? '—' },
            ].map((s) => (
              <div
                key={s.label}
                className="p-3 rounded-lg"
                style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border-2)' }}
              >
                <div className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>{s.label}</div>
                <div className="text-xl font-semibold mt-1 tabular-nums" style={{ color: 'var(--text)' }}>
                  {s.value}
                </div>
              </div>
            ))}
          </div>

          <div className="grid md:grid-cols-2 gap-4 pt-1">
            <div className="min-w-0">
              <div className="flex justify-between items-center mb-2">
                <span className="text-xs font-semibold" style={{ color: 'var(--text-2)' }}>Yüklü Modeller</span>
                <button
                  type="button"
                  onClick={() => navigate('/admin/models')}
                  className="inline-flex items-center gap-1 text-xs hover:underline"
                  style={{ border: 'none', background: 'none', color: 'var(--accent)', cursor: 'pointer' }}
                >
                  <Cpu size={12} /> Yönet
                </button>
              </div>
              <div className="space-y-1">
                {installed.length === 0 && (
                  <p className="text-xs m-0 py-2" style={{ color: 'var(--text-3)' }}>Henüz model indirilmemiş.</p>
                )}
                {installed.slice(0, 5).map((m: any) => {
                  const isRunning = runningNames.has(m.name)
                  return (
                    <div
                      key={m.name}
                      className="flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-xs"
                      style={{ background: isRunning ? 'var(--accent-soft)' : 'transparent' }}
                    >
                      <span data-dot={isRunning ? 'active' : 'idle'} />
                      <span className="flex-1 min-w-0 truncate font-medium" style={{ color: 'var(--text)' }}>
                        {m.name}
                      </span>
                      {isRunning && (
                        <span
                          className="text-[10px] px-1.5 py-0.5 rounded font-medium"
                          style={{
                            background: 'color-mix(in srgb, var(--success) 16%, transparent)',
                            color: 'var(--success)',
                          }}
                        >
                          VRAM
                        </span>
                      )}
                      <span className="text-[11px] tabular-nums" style={{ color: 'var(--text-3)' }}>
                        {(m.size / 1e9).toFixed(1)} GB
                      </span>
                    </div>
                  )
                })}
              </div>
            </div>

            <div className="min-w-0">
              <div className="flex justify-between items-center mb-2">
                <span className="text-xs font-semibold" style={{ color: 'var(--text-2)' }}>Son Etkinlik</span>
                <button
                  type="button"
                  onClick={() => navigate('/admin/audit')}
                  className="inline-flex items-center gap-1 text-xs hover:underline"
                  style={{ border: 'none', background: 'none', color: 'var(--accent)', cursor: 'pointer' }}
                >
                  Loglar <ArrowUpRight size={12} />
                </button>
              </div>
              <div className="space-y-1.5">
                {logs.length === 0 && (
                  <p className="text-xs m-0 py-2" style={{ color: 'var(--text-3)' }}>Henüz kayıt yok.</p>
                )}
                {logs.map((l: any) => (
                  <div
                    key={l.id}
                    className="flex gap-2.5 items-baseline text-xs py-1"
                    style={{ borderBottom: '1px solid var(--border-2)' }}
                  >
                    <span className="shrink-0 text-[11px] tabular-nums" style={{ color: 'var(--text-3)' }}>
                      {l.ts ? new Date(l.ts).toLocaleTimeString('tr-TR') : '—'}
                    </span>
                    <span className="truncate" style={{ color: 'var(--text-2)' }}>
                      <span style={{ color: 'var(--text)' }}>{l.action}</span>
                      {l.username ? ` · ${l.username}` : ''}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>
      )}
    </div>
  )
}
