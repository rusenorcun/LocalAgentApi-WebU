import { useState, useRef, useEffect, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate, useParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Plus, Search, Pin, PinOff, Pencil, Trash2, X, CheckSquare,
  MoreVertical, Archive, FolderInput, ChevronRight, ChevronDown, Download, MessageSquareText,
} from 'lucide-react'
import { getChats, createChat, patchChat, deleteChat } from '../../api/chats'
import type { ChatSummary } from '../../api/chats'
import { listSummaries, batchSummarize, injectSummary, deleteSummary } from '../../api/summaries'
import type { SummaryOut } from '../../api/summaries'
import { listProjects, addChatToProject } from '../../api/projects'
import type { ProjectOut } from '../../api/projects'
import { api } from '../../api/client'
import { useUIStore } from '../../store/uiStore'
import { confirmDialog, toast } from '../ui/Feedback'
import ProjectsPanel from './ProjectsPanel'

function groupChats(chats: ChatSummary[]) {
  const now = new Date()
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const yesterdayStart = todayStart - 86400000
  const weekStart = todayStart - 6 * 86400000

  const pinned = chats.filter((c) => c.pinned)
  const rest = chats.filter((c) => !c.pinned)

  const today: ChatSummary[] = []
  const yesterday: ChatSummary[] = []
  const thisWeek: ChatSummary[] = []
  const older: ChatSummary[] = []

  for (const c of rest) {
    const t = new Date(c.updated_at).getTime()
    if (t >= todayStart) today.push(c)
    else if (t >= yesterdayStart) yesterday.push(c)
    else if (t >= weekStart) thisWeek.push(c)
    else older.push(c)
  }
  return { pinned, today, yesterday, thisWeek, older }
}

function SummaryItem({ s, chats, onInject, onDelete }: {
  s: SummaryOut
  chats: ChatSummary[]
  onInject: (chatId: string) => void
  onDelete: () => void
}) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [showChatPicker, setShowChatPicker] = useState(false)
  const btnRef = useRef<HTMLButtonElement>(null)
  const [menuStyle, setMenuStyle] = useState<React.CSSProperties>({})

  const openMenu = () => {
    const el = btnRef.current
    if (el) {
      const r = el.getBoundingClientRect()
      const estH = 230
      const right = Math.max(8, window.innerWidth - r.right)
      const openUp = r.bottom + estH > window.innerHeight
      setMenuStyle(openUp
        ? { position: 'fixed', bottom: window.innerHeight - r.top + 4, right }
        : { position: 'fixed', top: r.bottom + 4, right })
    }
    setShowChatPicker(false)
    setMenuOpen(v => !v)
  }
  const sourceCount = (() => { try { return JSON.parse(s.source_chat_ids).length } catch { return 1 } })()
  const date = new Date(s.created_at).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short' })

  const downloadSummary = () => {
    const blob = new Blob([s.summary_text], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = (s.title || 'ozet').replace(/[\\/:*?"<>|]/g, '_') + '.md'
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="group relative flex items-start gap-1.5 px-2 py-1.5 rounded-lg transition-colors hover:bg-[var(--surface-2)]">
      <div className="flex-1 min-w-0">
        <p className="text-xs font-medium truncate" style={{ color: 'var(--text)' }}>{s.title}</p>
        <p className="text-[10px] font-mono" style={{ color: 'var(--text-3)' }}>{sourceCount} sohbet · {date}</p>
      </div>
      <div className="relative shrink-0">
        <button
          ref={btnRef}
          type="button"
          onClick={(e) => { e.stopPropagation(); openMenu() }}
          className="p-1 rounded opacity-100 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 transition-opacity hover:bg-[var(--surface-3)]"
          style={{ color: 'var(--text-2)' }}
        >
          <MoreVertical size={13} />
        </button>
        {createPortal(
          <AnimatePresence>
            {menuOpen && (
              <>
                <div className="fixed inset-0 z-[100]" onClick={() => { setMenuOpen(false); setShowChatPicker(false) }} />
                <motion.div
                  initial={{ opacity: 0, scale: 0.95, y: -6 }}
                  animate={{ opacity: 1, scale: 1, y: 0 }}
                  exit={{ opacity: 0, scale: 0.95, y: -6 }}
                  transition={{ duration: 0.12 }}
                  className="w-56 py-1 rounded-xl shadow-lg border z-[101] overflow-y-auto"
                  style={{ background: 'var(--surface)', borderColor: 'var(--border)', maxHeight: 'calc(100vh - 16px)', ...menuStyle }}
                >
                  <div className="relative">
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); setShowChatPicker(v => !v) }}
                      className="w-full flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--surface-2)] transition-colors text-left"
                      style={{ color: 'var(--text)' }}
                    >
                      <Archive size={13} />
                      <span className="flex-1">Sohbete Aktar</span>
                      <ChevronRight size={11} />
                    </button>
                    {showChatPicker && (
                      <div
                        className="mt-1 w-full max-h-48 overflow-y-auto py-1 rounded-lg border"
                        style={{ background: 'var(--surface-2)', borderColor: 'var(--border)' }}
                      >
                        {chats.length === 0 && (
                          <p className="px-3 py-2 text-xs" style={{ color: 'var(--text-3)' }}>Sohbet yok</p>
                        )}
                        {chats.map(c => (
                          <button
                            key={c.id}
                            type="button"
                            onClick={(e) => { e.stopPropagation(); onInject(c.id); setMenuOpen(false); setShowChatPicker(false) }}
                            className="w-full flex items-start px-3 py-2 text-xs hover:bg-[var(--surface-3)] transition-colors text-left truncate"
                            style={{ color: 'var(--text)' }}
                          >
                            {c.title}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={(e) => { e.stopPropagation(); downloadSummary(); setMenuOpen(false) }}
                    className="w-full flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--surface-2)] transition-colors text-left"
                    style={{ color: 'var(--text)' }}
                  >
                    <Download size={13} />
                    Özeti indir
                  </button>
                  <div className="h-px mx-2 my-1" style={{ background: 'var(--border)' }} />
                  <button
                    type="button"
                    onClick={(e) => { e.stopPropagation(); onDelete(); setMenuOpen(false) }}
                    className="w-full flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--surface-2)] transition-colors text-left"
                    style={{ color: 'var(--error)' }}
                  >
                    <Trash2 size={13} />
                    Sil
                  </button>
                </motion.div>
              </>
            )}
          </AnimatePresence>,
          document.body,
        )}
      </div>
    </div>
  )
}

interface ChatItemProps {
  c: ChatSummary
  active: boolean
  projectColor?: string | null
  renaming: boolean
  renameVal: string
  onRenameChange: (v: string) => void
  onRenameCommit: (c: ChatSummary, title: string) => void
  onRenameCancel: () => void
  onRenameStart: (c: ChatSummary) => void
  onOpen: (id: string) => void
  onPinToggle: (c: ChatSummary) => void
  onDelete: (c: ChatSummary) => void
  multiSelectMode?: boolean
  selected?: boolean
  onToggleSelect?: (id: string) => void
  onEnableMultiSelect?: () => void
  onCreateSummary?: (c: ChatSummary) => void
  projects?: ProjectOut[]
  onAddToProject?: (projectId: string, chatId: string) => void
}

function ChatItem({
  c, active, projectColor, renaming, renameVal, onRenameChange, onRenameCommit,
  onRenameCancel, onRenameStart, onOpen, onPinToggle, onDelete,
  multiSelectMode, selected, onToggleSelect, onEnableMultiSelect, onCreateSummary,
  projects, onAddToProject,
}: ChatItemProps) {
  const { t } = useTranslation()
  const [menuOpen, setMenuOpen] = useState(false)
  const [showProjects, setShowProjects] = useState(false)
  const btnRef = useRef<HTMLButtonElement>(null)
  const [menuStyle, setMenuStyle] = useState<React.CSSProperties>({})

  const openMenu = () => {
    const el = btnRef.current
    if (el) {
      const r = el.getBoundingClientRect()
      const estH = 260
      const width = 208
      const left = Math.max(8, Math.min(r.right - width, window.innerWidth - width - 8))
      const openUp = r.bottom + estH > window.innerHeight && r.top > estH
      setMenuStyle(
        openUp
          ? { position: 'fixed', bottom: window.innerHeight - r.top + 4, left, width }
          : { position: 'fixed', top: r.bottom + 4, left, width },
      )
    }
    setShowProjects(false)
    setMenuOpen((v) => !v)
  }

  if (renaming) {
    return (
      <div className="px-2 py-1">
        <input
          autoFocus
          value={renameVal}
          onChange={(e) => onRenameChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') onRenameCommit(c, renameVal)
            if (e.key === 'Escape') onRenameCancel()
          }}
          onBlur={onRenameCancel}
          className="w-full px-2 py-1 text-sm rounded-lg"
          style={{ background: 'var(--surface-2)', color: 'var(--text)', border: '1px solid var(--accent)', outline: 'none' }}
        />
      </div>
    )
  }

  return (
    <motion.div
      layout
      initial={{ opacity: 0, x: -8 }}
      animate={{ opacity: 1, x: 0 }}
      className="group relative flex items-center px-2 py-2 rounded-lg cursor-pointer transition-colors hover:bg-[var(--surface-2)]"
      style={{
        background: selected
          ? 'color-mix(in srgb, var(--accent) 22%, transparent)'
          : (active ? 'var(--accent-soft)' : 'transparent'),
        color: active || selected ? 'var(--text)' : 'var(--text-2)',
      }}
      onClick={() => {
        if (multiSelectMode && onToggleSelect) onToggleSelect(c.id)
        else onOpen(c.id)
      }}
    >
      {multiSelectMode && (
        <div
          className="mr-2 flex items-center justify-center shrink-0 w-4 h-4 rounded border"
          style={{ borderColor: selected ? 'var(--accent)' : 'var(--border)', background: selected ? 'var(--accent)' : 'transparent' }}
        >
          {selected && <div className="w-2 h-2 bg-[var(--surface)] rounded-sm" />}
        </div>
      )}
      {!multiSelectMode && c.pinned && <Pin size={12} className="mr-1.5 shrink-0 pointer-events-none" style={{ color: 'var(--accent)' }} />}
      {!multiSelectMode && projectColor && (
        <span
          className="w-1.5 h-1.5 rounded-full mr-1.5 shrink-0 pointer-events-none"
          style={{ background: projectColor }}
        />
      )}
      <span className="text-sm truncate flex-1 pointer-events-none">{c.title}</span>
      {!multiSelectMode && (
        <div className="relative flex items-center ml-1 opacity-100 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 transition-opacity">
          <button
            ref={btnRef}
            type="button"
            onClick={(e) => { e.stopPropagation(); openMenu() }}
            className="p-1 rounded hover:bg-[var(--surface-3)] transition-colors"
            title="Daha fazla"
          >
            <MoreVertical size={14} style={{ color: 'var(--text-2)' }} />
          </button>

          {typeof document !== 'undefined' && createPortal(
            <AnimatePresence>
              {menuOpen && (
                <>
                  <div className="fixed inset-0 z-[129]" onClick={(e) => { e.stopPropagation(); setMenuOpen(false); setShowProjects(false) }} />
                  <motion.div
                    initial={{ opacity: 0, scale: 0.96, y: -4 }}
                    animate={{ opacity: 1, scale: 1, y: 0 }}
                    exit={{ opacity: 0, scale: 0.96, y: -4 }}
                    transition={{ duration: 0.12 }}
                    className="py-1 rounded-xl border z-[130] flex flex-col overflow-y-auto"
                    style={{
                      background: 'var(--surface)',
                      borderColor: 'var(--border-strong)',
                      boxShadow: 'var(--shadow-xl)',
                      maxHeight: 'calc(100vh - 16px)',
                      ...menuStyle,
                    }}
                  >
                    {onCreateSummary && (
                      <button
                        type="button"
                        onClick={(e) => { e.stopPropagation(); setMenuOpen(false); onCreateSummary(c) }}
                        className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--surface-2)] transition-colors w-full text-left"
                        style={{ color: 'var(--text)' }}
                      >
                        <Archive size={14} /> {t('chat.sidebar.extractSummary')}
                      </button>
                    )}
                    {onEnableMultiSelect && (
                      <button
                        type="button"
                        onClick={(e) => { e.stopPropagation(); setMenuOpen(false); onEnableMultiSelect(); if (onToggleSelect) onToggleSelect(c.id) }}
                        className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--surface-2)] transition-colors w-full text-left"
                        style={{ color: 'var(--text)' }}
                      >
                        <CheckSquare size={14} /> {t('chat.sidebar.select')}
                      </button>
                    )}
                    <div className="h-px w-full my-1" style={{ background: 'var(--border)' }} />
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); setMenuOpen(false); onPinToggle(c) }}
                      className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--surface-2)] transition-colors w-full text-left"
                      style={{ color: 'var(--text)' }}
                    >
                      {c.pinned ? <PinOff size={14} /> : <Pin size={14} />} {c.pinned ? t('chat.unpinChat', 'Sabitlemeyi Kaldır') : t('chat.pinChat', 'Sabitle')}
                    </button>
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); setMenuOpen(false); onRenameStart(c) }}
                      className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--surface-2)] transition-colors w-full text-left"
                      style={{ color: 'var(--text)' }}
                    >
                      <Pencil size={14} /> {t('chat.renameChat', 'Yeniden Adlandır')}
                    </button>
                    {onAddToProject && projects && projects.length > 0 && (
                      <div>
                        <button
                          type="button"
                          onClick={(e) => { e.stopPropagation(); setShowProjects((v) => !v) }}
                          className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--surface-2)] transition-colors w-full text-left"
                          style={{ color: 'var(--text)' }}
                        >
                          <FolderInput size={14} /> {t('chat.sidebar.moveToProject')}
                          {showProjects ? <ChevronDown size={12} className="ml-auto" /> : <ChevronRight size={12} className="ml-auto" />}
                        </button>
                        {showProjects && (
                          <div
                            className="mx-2 my-1 max-h-40 overflow-y-auto py-1 rounded-lg border"
                            style={{ background: 'var(--surface-2)', borderColor: 'var(--border)' }}
                          >
                            {projects.map((p) => (
                              <button
                                key={p.id}
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation()
                                  onAddToProject(p.id, c.id)
                                  setShowProjects(false)
                                  setMenuOpen(false)
                                }}
                                className="flex items-center gap-2 px-2.5 py-1.5 text-xs hover:bg-[var(--surface-3)] transition-colors w-full text-left truncate"
                                style={{ color: 'var(--text)' }}
                              >
                                <span
                                  className="w-2 h-2 rounded-full shrink-0"
                                  style={{ background: p.color || 'var(--accent)' }}
                                />
                                <span className="truncate">{p.name}</span>
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); setMenuOpen(false); onDelete(c) }}
                      className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-[var(--surface-2)] transition-colors w-full text-left"
                      style={{ color: 'var(--error)' }}
                    >
                      <Trash2 size={14} /> {t('common.delete', 'Sil')}
                    </button>
                  </motion.div>
                </>
              )}
            </AnimatePresence>,
            document.body,
          )}
        </div>
      )}
    </motion.div>
  )
}

function Group({ label, items, render }: {
  label: string
  items: ChatSummary[]
  render: (c: ChatSummary) => ReactNode
}) {
  if (!items.length) return null
  return (
    <div className="mb-2">
      <p className="pm-kicker px-2 py-1">{label}</p>
      <AnimatePresence>
        {items.map((c) => render(c))}
      </AnimatePresence>
    </div>
  )
}

interface SearchHit {
  chat_id: string
  snippet: string
  ts: string
  title?: string
  message_id?: number
}

export default function Sidebar({ fullHeight = false }: { fullHeight?: boolean }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { chatId } = useParams<{ chatId: string }>()
  const qc = useQueryClient()
  const setInjectedAttachment = useUIStore((s) => s.setInjectedAttachment)
  const activeProjectId = useUIStore((s) => s.activeProjectId)

  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [renamingId, setRenamingId] = useState<string | null>(null)
  const [renameVal, setRenameVal] = useState('')
  const [summariesOpen, setSummariesOpen] = useState(true)

  const [multiSelectMode, setMultiSelectMode] = useState(false)
  const [selectedChats, setSelectedChats] = useState<Set<string>>(new Set())

  useEffect(() => {
    const q = search.trim()
    if (q.length < 2) {
      setDebouncedSearch('')
      return
    }
    const id = window.setTimeout(() => setDebouncedSearch(q), 250)
    return () => window.clearTimeout(id)
  }, [search])

  const { data } = useQuery({ queryKey: ['chats'], queryFn: () => getChats().then((r) => r.data.chats) })
  const chats = data || []

  const { data: contentHits = [] } = useQuery<SearchHit[]>({
    queryKey: ['chats', 'search', debouncedSearch],
    queryFn: () =>
      api
        .get<{ results: SearchHit[] }>('/api/v2/chats/search', { params: { q: debouncedSearch } })
        .then((r) => r.data.results || []),
    enabled: debouncedSearch.length >= 2,
  })

  const { data: summariesData } = useQuery({ queryKey: ['summaries'], queryFn: () => listSummaries().then(r => r.data) })
  const summaries = summariesData || []

  const { data: projectsData } = useQuery({ queryKey: ['projects'], queryFn: () => listProjects().then(r => r.data) })
  const projects = projectsData || []

  const projectScopedChats = activeProjectId
    ? chats.filter((c) => c.project_ids?.includes(activeProjectId))
    : chats

  const filtered = search
    ? projectScopedChats.filter((c) => c.title.toLowerCase().includes(search.toLowerCase()))
    : projectScopedChats

  const createMut = useMutation({
    mutationFn: () => createChat(t('chat.newChat'), undefined, activeProjectId || undefined).then((r) => r.data),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ['chats'] })
      if (activeProjectId) qc.invalidateQueries({ queryKey: ['projects'] })
      navigate(`/chat/${c.id}`)
    },
    onError: (e: any) => toast(e?.response?.data?.detail || e?.message || t('chat.welcome.createFailed'), 'error'),
  })

  const patchMut = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<ChatSummary> }) =>
      patchChat(id, data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['chats'] }),
  })

  const deleteMut = useMutation({
    mutationFn: (id: string) => deleteChat(id),
    onSuccess: (_, id) => {
      qc.invalidateQueries({ queryKey: ['chats'] })
      toast(t('chat.chatDeleted'), 'info')
      if (chatId === id) navigate('/chat')
    },
    onError: (e: any) => toast(e?.response?.data?.detail || e?.message || t('errors.serverError'), 'error'),
  })

  const batchSumMut = useMutation({
    mutationFn: (ids: string[]) => batchSummarize(ids),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['summaries'] })
      await qc.refetchQueries({ queryKey: ['summaries'] })
      setSummariesOpen(true)
      setMultiSelectMode(false)
      setSelectedChats(new Set())
      toast('Özet oluşturuldu', 'success')
    },
    onError: (e: any) => {
      toast('Özetleme başarısız: ' + (e?.response?.data?.detail || e?.message || 'Sunucu hatası'), 'error')
    },
  })

  const injectSumMut = useMutation({
    mutationFn: ({ chatId, summaryId }: { chatId: string, summaryId: string }) => injectSummary(chatId, summaryId),
    onSuccess: (res, { chatId }) => {
      setInjectedAttachment(res.data)
      qc.invalidateQueries({ queryKey: ['chat', chatId] })
      toast('Özet sohbete aktarıldı', 'success')
    },
    onError: (e: any) => toast(e?.response?.data?.detail || e?.message || 'Özet aktarılamadı', 'error'),
  })

  const deleteSumMut = useMutation({
    mutationFn: (id: string) => deleteSummary(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['summaries'] })
      toast('Özet silindi', 'info')
    },
    onError: (e: any) => toast('Özet silinemedi: ' + (e?.response?.data?.detail || e?.message || 'Hata'), 'error'),
  })

  const addToProjectMut = useMutation({
    mutationFn: ({ projectId, chatId }: { projectId: string; chatId: string }) =>
      addChatToProject(projectId, chatId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['projects'] })
      toast('Sohbet projeye eklendi', 'success')
    },
    onError: (e: any) => toast(e?.response?.data?.detail || e?.message || 'Projeye eklenemedi', 'error'),
  })

  const handleDelete = async (c: ChatSummary) => {
    const ok = await confirmDialog({
      title: t('chat.deleteChat'),
      message: `"${c.title}" silinsin mi?`,
      confirmText: t('common.delete'),
      cancelText: t('common.cancel'),
      danger: true,
    })
    if (!ok) return
    deleteMut.mutate(c.id)
  }

  const groups = groupChats(filtered)
  const projectColorMap = new Map(projects.map((p) => [p.id, p.color || 'var(--accent)']))

  const renderItem = (c: ChatSummary) => {
    const firstProjId = c.project_ids?.[0]
    const pColor = firstProjId ? (projectColorMap.get(firstProjId) ?? null) : null
    return (
      <ChatItem
        key={c.id}
        c={c}
        active={chatId === c.id}
        projectColor={pColor}
      renaming={renamingId === c.id}
      renameVal={renameVal}
      onRenameChange={setRenameVal}
      onRenameCommit={(cc, title) => { patchMut.mutate({ id: cc.id, data: { title } }); setRenamingId(null) }}
      onRenameCancel={() => setRenamingId(null)}
      onRenameStart={(cc) => { setRenamingId(cc.id); setRenameVal(cc.title) }}
      onOpen={(id) => navigate(`/chat/${id}`)}
      onPinToggle={(cc) => patchMut.mutate({ id: cc.id, data: { pinned: !cc.pinned } })}
      onDelete={handleDelete}
      multiSelectMode={multiSelectMode}
      selected={selectedChats.has(c.id)}
      onToggleSelect={(id) => {
        const next = new Set(selectedChats)
        if (next.has(id)) next.delete(id)
        else next.add(id)
        setSelectedChats(next)
      }}
      onEnableMultiSelect={() => setMultiSelectMode(true)}
      onCreateSummary={(cc) => batchSumMut.mutate([cc.id])}
      projects={projects}
      onAddToProject={(projectId, cid) => addToProjectMut.mutate({ projectId, chatId: cid })}
    />
    )
  }

  return (
    <div className={`flex flex-col gap-0.5 overflow-y-auto pr-0.5 -mr-0.5 ${fullHeight ? 'flex-1 min-h-0' : 'max-h-[46vh]'}`}>
      {/* Header */}
      <div className="flex items-center justify-between px-1 py-1.5 shrink-0">
        {multiSelectMode ? (
          <div className="flex w-full items-center justify-between animate-in fade-in slide-in-from-top-2 duration-200">
            <span className="text-sm font-medium" style={{ color: 'var(--text)' }}>
              {t('chat.sidebar.selected', { count: selectedChats.size })}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={selectedChats.size === 0 || batchSumMut.isPending}
                onClick={() => batchSumMut.mutate(Array.from(selectedChats))}
                className="text-xs px-3 py-1.5 rounded-[var(--radius)] font-medium disabled:opacity-50 flex items-center gap-1.5"
                style={{ background: 'var(--grad)', color: 'var(--accent-fg)' }}
              >
                {batchSumMut.isPending ? 'Özetleniyor…' : (
                  <><Archive size={14} /> {t('chat.sidebar.summarizeAll')}</>
                )}
              </button>
              <button
                type="button"
                onClick={() => { setMultiSelectMode(false); setSelectedChats(new Set()) }}
                className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] transition-colors"
                style={{ color: 'var(--text-3)' }}
              >
                <X size={16} />
              </button>
            </div>
          </div>
        ) : (
          <div className="flex w-full items-center justify-between animate-in fade-in duration-200">
            <span className="pm-kicker px-1">
              {t('chat.sidebar.title', 'Sohbetler')}
            </span>
            <div className="flex gap-1">
              <button
                type="button"
                onClick={() => {
                  setMultiSelectMode(!multiSelectMode)
                  setSelectedChats(new Set())
                }}
                className="p-1.5 rounded-lg transition-colors hover:bg-[var(--surface-2)]"
                style={{ color: multiSelectMode ? 'var(--accent)' : 'var(--text-3)' }}
                title={t('chat.sidebar.multiSelect')}
              >
                <CheckSquare size={17} />
              </button>
              <button
                type="button"
                onClick={() => createMut.mutate()}
                className="p-1.5 rounded-lg transition-colors hover:bg-[var(--surface-2)]"
                style={{ color: 'var(--text-2)' }}
                title={t('chat.newChat')}
              >
                <Plus size={17} />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Arama */}
      <div className="px-2 pt-1 pb-1 shrink-0">
        <div
          className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg"
          style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
        >
          <Search size={14} style={{ color: 'var(--text-3)' }} />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('chat.search')}
            className="flex-1 bg-transparent text-xs outline-none"
            style={{ color: 'var(--text)' }}
          />
          {search && (
            <button type="button" onClick={() => setSearch('')} style={{ color: 'var(--text-3)' }}>
              <X size={12} />
            </button>
          )}
        </div>
      </div>

      {/* Projeler */}
      <ProjectsPanel activeChatId={chatId} />

      {/* Sohbet listesi */}
      <div className="flex-1 overflow-y-auto px-1.5 py-1">
        <Group label={t('chat.groups.pinned')} items={groups.pinned} render={renderItem} />
        <Group label={t('chat.groups.today')} items={groups.today} render={renderItem} />
        <Group label={t('chat.groups.yesterday')} items={groups.yesterday} render={renderItem} />
        <Group label={t('chat.groups.thisWeek')} items={groups.thisWeek} render={renderItem} />
        <Group label={t('chat.groups.older')} items={groups.older} render={renderItem} />

        {/* İçerik arama sonuçları (2+ karakter) */}
        {debouncedSearch.length >= 2 && contentHits.length > 0 && (
          <div className="mt-3 mb-2 pt-2 border-t" style={{ borderColor: 'var(--border)' }}>
            <p className="pm-kicker px-2 py-1 flex items-center gap-1.5">
              <MessageSquareText size={11} />
              İçerik Eşleşmeleri ({contentHits.length})
            </p>
            <div className="space-y-1">
              {contentHits.map((hit, idx) => {
                const matchedChat = chats.find((c) => c.id === hit.chat_id)
                const title = matchedChat?.title || hit.title || 'Sohbet'
                return (
                  <button
                    key={`${hit.chat_id}-${hit.message_id ?? idx}`}
                    type="button"
                    onClick={() => navigate(`/chat/${hit.chat_id}${hit.message_id ? `?msg=${hit.message_id}` : ''}`)}
                    className="w-full text-left px-2 py-1.5 rounded-lg transition-colors hover:bg-[var(--surface-2)]"
                    style={{
                      background: chatId === hit.chat_id ? 'var(--accent-soft)' : 'transparent',
                    }}
                  >
                    <div className="text-xs font-medium truncate" style={{ color: 'var(--text)' }}>
                      {title}
                    </div>
                    <p className="text-[11px] line-clamp-2 mt-0.5 leading-snug" style={{ color: 'var(--text-3)' }}>
                      {hit.snippet}
                    </p>
                  </button>
                )
              })}
            </div>
          </div>
        )}

        {filtered.length === 0 && contentHits.length === 0 && (
          <p className="px-4 py-8 text-center text-sm" style={{ color: 'var(--text-3)' }}>
            {search ? t('chat.noResults') : t('chat.noChats')}
          </p>
        )}
      </div>

      {/* Özetler bölümü */}
      {summaries.length > 0 && (
        <div className="shrink-0 border-t px-1.5 py-2" style={{ borderColor: 'var(--border)' }}>
          <button
            type="button"
            onClick={() => setSummariesOpen(v => !v)}
            className="flex w-full items-center justify-between px-2 py-1 rounded-lg hover:bg-[var(--surface-2)] transition-colors"
          >
            <span className="pm-kicker">
              {t('chat.summaries.title')} ({summaries.length})
            </span>
            {summariesOpen
              ? <ChevronDown size={13} style={{ color: 'var(--text-3)' }} />
              : <ChevronRight size={13} style={{ color: 'var(--text-3)' }} />}
          </button>
          <AnimatePresence>
            {summariesOpen && (
              <motion.div
                initial={{ height: 0, opacity: 0 }}
                animate={{ height: 'auto', opacity: 1 }}
                exit={{ height: 0, opacity: 0 }}
                className="overflow-hidden"
              >
                <div className="max-h-[40vh] min-h-[100px] overflow-y-auto space-y-0.5 mt-1">
                  {summaries.map((s: SummaryOut) => (
                    <SummaryItem
                      key={s.id}
                      s={s}
                      chats={chats}
                      onInject={(cid) => injectSumMut.mutate({ chatId: cid, summaryId: s.id })}
                      onDelete={() => deleteSumMut.mutate(s.id)}
                    />
                  ))}
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      )}
    </div>
  )
}
