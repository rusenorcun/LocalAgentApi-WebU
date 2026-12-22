import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Search, SquarePen, Sun, Moon, Hash, Folder, Sparkles, Bookmark, Keyboard } from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'
import { useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useUIStore } from '../../store/uiStore'
import { useTheme } from '../../hooks/useTheme'
import { api } from '../../api/client'
import { getChats, listBookmarks } from '../../api/chats'
import { listProjects } from '../../api/projects'
import { listPrompts, markPromptUsed } from '../../api/prompts'
import { useSession } from '../../hooks/useSession'
import { useNewChat } from '../../hooks/useNewChat'
import { HOME_PATH, PAGES } from '../../app/navigation'

interface PaletteItem {
  id: string
  group: string
  icon: ReactNode
  label: string
  hint?: string
  action: () => void | Promise<void>
}

interface SearchHit {
  chat_id: string
  snippet: string
  ts: string
  message_id?: number
}

export default function CommandPalette() {
  const { t } = useTranslation()
  const loc = useLocation()
  const commandPaletteOpen = useUIStore((s) => s.commandPaletteOpen)
  const setCommandPaletteOpen = useUIStore((s) => s.setCommandPaletteOpen)
  const setActiveProjectId = useUIStore((s) => s.setActiveProjectId)
  const setComposerInsert = useUIStore((s) => s.setComposerInsert)
  const setShortcutsOpen = useUIStore((s) => s.setShortcutsOpen)
  const { can } = useSession()
  const { isDark, toggleTheme } = useTheme()
  const newChat = useNewChat()
  const navigate = useNavigate()
  const inputRef = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState(0)
  const [searchHits, setSearchHits] = useState<SearchHit[]>([])
  const [searching, setSearching] = useState(false)

  // DİKKAT: ['chats'] anahtarı Sidebar ile paylaşılıyor — queryFn ŞEKLİ AYNI OLMALI (dizi).
  const { data } = useQuery({
    queryKey: ['chats'],
    queryFn: () => getChats().then((r) => r.data.chats),
    enabled: commandPaletteOpen,
  })
  const chats = data ?? []

  const { data: projects = [] } = useQuery({
    queryKey: ['projects'],
    queryFn: () => listProjects().then((r) => r.data),
    enabled: commandPaletteOpen,
  })

  const { data: prompts = [] } = useQuery({
    queryKey: ['prompts'],
    queryFn: () => listPrompts().then((r) => r.data.prompts),
    enabled: commandPaletteOpen,
  })

  const { data: bookmarks = [] } = useQuery({
    queryKey: ['bookmarks'],
    queryFn: () => listBookmarks().then((r) => r.data.bookmarks),
    enabled: commandPaletteOpen,
  })

  // Ctrl+K / Cmd+K aç/kapat
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setCommandPaletteOpen(!commandPaletteOpen)
      }
      if (e.key === 'Escape' && commandPaletteOpen) {
        setCommandPaletteOpen(false)
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [commandPaletteOpen, setCommandPaletteOpen])

  useEffect(() => {
    if (commandPaletteOpen) {
      setQuery('')
      setSelected(0)
      setSearchHits([])
      setTimeout(() => inputRef.current?.focus(), 40)
    }
  }, [commandPaletteOpen])

  // Mesaj içeriklerinde debounce'lu sunucu araması (>= 2 karakter)
  useEffect(() => {
    const trimmed = query.trim()
    if (!commandPaletteOpen || trimmed.length < 2) {
      setSearchHits([])
      setSearching(false)
      return
    }
    let cancelled = false
    setSearching(true)
    const timer = window.setTimeout(async () => {
      try {
        const res = await api.get<{ results: SearchHit[] }>('/api/v2/chats/search', {
          params: { q: trimmed },
        })
        if (!cancelled) setSearchHits(res.data?.results ?? [])
      } catch {
        if (!cancelled) setSearchHits([])
      } finally {
        if (!cancelled) setSearching(false)
      }
    }, 200)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [query, commandPaletteOpen])

  const items = useMemo<PaletteItem[]>(() => {
    const q = query.trim().toLowerCase()
    const matchesQuery = (text: string) => !q || text.toLowerCase().includes(q)

    const close = () => setCommandPaletteOpen(false)
    const go = (path: string) => () => { navigate(path); close() }

    const actions: PaletteItem[] = [
      { id: 'new', group: 'action', icon: <SquarePen size={15} />, label: t('palette.newChat'), hint: 'Alt+N', action: go(HOME_PATH) },
      { id: 'theme', group: 'action', icon: isDark ? <Sun size={15} /> : <Moon size={15} />,
        label: t(isDark ? 'palette.lightMode' : 'palette.darkMode'), hint: 'Ctrl+Shift+L', action: () => { toggleTheme(); close() } },
      { id: 'shortcuts', group: 'action', icon: <Keyboard size={15} />, label: t('nav.shortcuts'), hint: 'Shift+?',
        action: () => { close(); setShortcutsOpen(true) } },
    ].filter((it) => matchesQuery(it.label))

    const navRoutes: PaletteItem[] = PAGES
      .filter((p) => can(p.requires) && matchesQuery(`${t(`nav.${p.id}`)} ${t(`navDesc.${p.id}`)}`))
      .map((p) => ({
        id: `nav-${p.id}`, group: 'nav', icon: <p.icon size={15} />, label: t(`nav.${p.id}`),
        hint: p.group === 'main' ? undefined : t('nav.settings'), action: go(p.path),
      }))

    const projectItems: PaletteItem[] = projects
      .filter((p) => matchesQuery(p.name) || (p.description && matchesQuery(p.description)))
      .slice(0, 4)
      .map((p) => ({
        id: `proj-${p.id}`,
        group: 'project',
        icon: <Folder size={15} style={{ color: p.color || 'var(--accent)' }} />,
        label: p.name,
        hint: `Proje · ${p.chat_count} sohbet`,
        action: () => {
          setActiveProjectId(p.id)
          navigate('/chat')
          setCommandPaletteOpen(false)
        },
      }))

    const promptItems: PaletteItem[] = prompts
      .filter((p) => !p.is_system && (matchesQuery(p.title) || (p.shortcut && matchesQuery(p.shortcut)) || matchesQuery(p.content)))
      .slice(0, 5)
      .map((p) => ({
        id: `prompt-${p.id}`,
        group: 'prompt',
        icon: <Sparkles size={15} />,
        label: p.title,
        hint: p.shortcut ? `/${p.shortcut}` : 'İstem',
        action: async () => {
          markPromptUsed(p.id).catch(() => {})
          if (loc.pathname.startsWith('/chat/')) {
            setComposerInsert(p.content)
            setCommandPaletteOpen(false)
            return
          }
          setCommandPaletteOpen(false)
          await newChat({ title: p.title.slice(0, 48), prompt: p.content })
        },
      }))

    const filteredChats = (q
      ? chats.filter((c) => c.title.toLowerCase().includes(q))
      : chats
    ).slice(0, 10).map<PaletteItem>((c) => ({
      id: `chat-${c.id}`,
      group: 'chat',
      icon: <Hash size={15} />,
      label: c.title,
      action: () => {
        navigate(`/chat/${c.id}`)
        setCommandPaletteOpen(false)
      },
    }))

    const bookmarkItems: PaletteItem[] = (q
      ? bookmarks.filter((b) => matchesQuery(b.content) || matchesQuery(b.chat_title))
      : bookmarks
    ).slice(0, 4).map<PaletteItem>((b) => ({
      id: `bm-${b.message_id}`,
      group: 'bookmark',
      icon: <Bookmark size={14} />,
      label: b.content.slice(0, 90),
      hint: `★ ${b.chat_title}`,
      action: () => {
        navigate(`/chat/${b.chat_id}?msg=${b.message_id}`)
        setCommandPaletteOpen(false)
      },
    }))

    const chatTitleMap = new Map<string, string>(chats.map((c) => [c.id, c.title]))
    const snippetItems: PaletteItem[] = searchHits.slice(0, 8).map((hit, i) => ({
      id: `hit-${hit.chat_id}-${hit.message_id ?? i}`,
      group: 'search',
      icon: <Search size={14} />,
      label: hit.snippet,
      hint: chatTitleMap.get(hit.chat_id) || undefined,
      action: () => {
        navigate(`/chat/${hit.chat_id}${hit.message_id ? `?msg=${hit.message_id}` : ''}`)
        setCommandPaletteOpen(false)
      },
    }))

    // Boşken eylemler ve son sohbetler; arama varken önce sohbetler, sonra sayfalar.
    return q
      ? [...filteredChats, ...snippetItems, ...navRoutes, ...projectItems, ...promptItems, ...bookmarkItems, ...actions]
      : [...actions, ...filteredChats, ...navRoutes]
  }, [
    query, isDark, can, chats, projects, prompts, bookmarks, searchHits, loc.pathname, t, navigate, newChat,
    setActiveProjectId, setCommandPaletteOpen, setComposerInsert, setShortcutsOpen, toggleTheme,
  ])

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setSelected((s) => (items.length ? Math.min(s + 1, items.length - 1) : 0))
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault()
      setSelected((s) => Math.max(s - 1, 0))
    }
    if (e.key === 'Enter') {
      e.preventDefault()
      items[selected]?.action()
    }
  }

  return (
    <AnimatePresence>
      {commandPaletteOpen && (
        <>
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50"
            style={{ background: 'var(--scrim)' }}
            onClick={() => setCommandPaletteOpen(false)}
          />
          <div className="fixed inset-x-0 top-20 z-[51] flex justify-center px-4 pointer-events-none">
            <motion.div
              initial={{ opacity: 0, scale: 0.97, y: -10 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.97, y: -10 }}
              transition={{ duration: 0.14 }}
              className="pointer-events-auto w-full max-w-lg max-w-[calc(100vw-2rem)] rounded-[var(--radius-lg)] overflow-hidden"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--border-strong)',
                boxShadow: 'var(--shadow-xl)',
              }}
            >
              {/* Arama */}
              <div className="flex items-center gap-3 px-4 py-3" style={{ borderBottom: '1px solid var(--border)' }}>
                <Search size={16} style={{ color: 'var(--accent)' }} />
                <input
                  ref={inputRef}
                  value={query}
                  onChange={(e) => { setQuery(e.target.value); setSelected(0) }}
                  onKeyDown={onKeyDown}
                  placeholder={t('palette.placeholder')}
                  className="flex-1 bg-transparent text-sm outline-none"
                  style={{ color: 'var(--text)' }}
                />
                {searching && (
                  <span className="text-[11px]" style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}>
                    …
                  </span>
                )}
                <kbd
                  className="text-[11px] px-1.5 py-0.5 rounded"
                  style={{
                    fontFamily: 'var(--font-mono)',
                    background: 'var(--surface-2)',
                    border: '1px solid var(--border)',
                    color: 'var(--text-3)',
                  }}
                >
                  Esc
                </kbd>
              </div>

              {/* Sonuçlar */}
              <div className="p-2 max-h-[min(26rem,60vh)] overflow-y-auto">
                {items.map((item, idx) => (
                  <Fragment key={item.id}>
                  {item.group !== items[idx - 1]?.group && (
                    <div className="px-3 pt-2 pb-1 text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>{t(`palette.groups.${item.group}`)}</div>
                  )}
                  <button
                    onClick={() => item.action()}
                    onMouseEnter={() => setSelected(idx)}
                    className="w-full flex items-center gap-3 px-3 py-2 rounded-[var(--radius)] text-sm text-left transition-colors"
                    style={{
                      border: 'none',
                      cursor: 'pointer',
                      background: idx === selected ? 'var(--surface-2)' : 'transparent',
                      color: 'var(--text)',
                    }}
                  >
                    <span className="shrink-0" style={{ color: idx === selected ? 'var(--accent)' : 'var(--text-3)' }}>
                      {item.icon}
                    </span>
                    <span className="flex-1 truncate">{item.label}</span>
                    {item.hint && (
                      <span
                        className="shrink-0 text-[11px] truncate max-w-[140px]"
                        style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}
                      >
                        {item.hint}
                      </span>
                    )}
                  </button>
                  </Fragment>
                ))}
                {items.length === 0 && !searching && (
                  <p className="text-center py-6 text-sm" style={{ color: 'var(--text-3)' }}>
                    {t('palette.noResults')}
                  </p>
                )}
              </div>
            </motion.div>
          </div>
        </>
      )}
    </AnimatePresence>
  )
}
