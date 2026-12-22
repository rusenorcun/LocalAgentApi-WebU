import { useEffect, useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import {
  ChevronDown, ChevronUp, Download, FileJson, Menu as MenuIcon, MoreHorizontal, PanelRight, Search, X,
} from 'lucide-react'
import MessageList from '../components/chat/MessageList'
import Composer from '../components/chat/Composer'
import ToolsPanel from '../components/chat/ToolsPanel'
import ProjectDrawer from '../components/chat/ProjectDrawer'
import WelcomeScreen from '../components/chat/WelcomeScreen'
import { isGenParamsModified } from '../components/chat/QuickSettings'
import { toast } from '../components/ui/Feedback'
import { IconButton, Menu } from '../components/ui/kit'
import { useUIStore } from '../store/uiStore'
import { getChat, patchChat, type Chat, type Message } from '../api/chats'
import { listProjects, type ProjectOut } from '../api/projects'
import { downloadFile, safeFileName } from '../lib/download'
import { errorText } from '../lib/errors'

/** Özet dışındaki sistem mesajları kullanıcıya gösterilmez. */
const isVisible = (m: Message) => m.role !== 'system' || m.content.includes('Sistem Özeti')

function exportMarkdown(chat: Chat) {
  const who = { user: 'Kullanıcı', assistant: 'Asistan', system: 'Sistem' }
  const body = chat.messages.filter(isVisible).flatMap((m) => [`## ${who[m.role]}`, '', m.content, ''])
  downloadFile(`${safeFileName(chat.title, 'sohbet')}.md`, [`# ${chat.title}`, '', ...body].join('\n'), 'text/markdown;charset=utf-8')
}

function exportJson(chat: Chat) {
  downloadFile(`${safeFileName(chat.title, 'sohbet')}.json`, JSON.stringify(chat, null, 2), 'application/json;charset=utf-8')
}

export default function ChatPage() {
  const { chatId } = useParams<{ chatId?: string }>()
  const { t } = useTranslation()
  const qc = useQueryClient()
  const setNavOpen = useUIStore((s) => s.setMainNavOpen)
  const genModified = useUIStore((s) => isGenParamsModified(s.genParams))
  const [toolsOpen, setToolsOpen] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [matchId, setMatchId] = useState<number | null>(null)
  const [drawerProject, setDrawerProject] = useState<ProjectOut | null>(null)

  // Ctrl+. (sohbet ayarları), Ctrl+Shift+F (sohbet içi arama)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return
      if (e.key === '.') {
        e.preventDefault()
        setToolsOpen((v) => !v)
      } else if (e.shiftKey && e.key.toLowerCase() === 'f' && chatId) {
        e.preventDefault()
        setSearchOpen((v) => !v)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [chatId])

  const { data: chat } = useQuery({
    queryKey: ['chat', chatId],
    queryFn: () => getChat(chatId!).then((r) => r.data),
    enabled: !!chatId,
  })
  const { data: projects = [] } = useQuery({ queryKey: ['projects'], queryFn: () => listProjects().then((r) => r.data) })

  useEffect(() => {
    document.title = `${chat?.title || t('nav.chat')} — LocalAgent`
    return () => { document.title = 'LocalAgent' }
  }, [chat?.title, t])

  useEffect(() => { setSearchOpen(false) }, [chatId])
  useEffect(() => { if (!searchOpen) setMatchId(null) }, [searchOpen])

  const update = async (data: Parameters<typeof patchChat>[1]) => {
    try {
      await patchChat(chatId!, data)
      qc.invalidateQueries({ queryKey: ['chat', chatId] })
      qc.invalidateQueries({ queryKey: ['chats'] })
    } catch (err) {
      toast(errorText(err, t('errors.serverError')), 'error')
    }
  }

  return (
    <div className="flex h-full min-h-0">
      <div className="flex flex-col flex-1 min-w-0">
        <header
          className="flex items-center gap-1.5 px-2 md:px-4 min-h-12 shrink-0 pt-safe"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <IconButton icon={MenuIcon} label={t('nav.openMenu')} className="md:hidden" onClick={() => setNavOpen(true)} />
          <div className="flex-1 min-w-0 flex items-center gap-2 px-1">
            {chat ? <ChatTitle key={chat.id} title={chat.title} onRename={(title) => update({ title })} />
              : <span className="text-sm font-medium" style={{ color: 'var(--text-2)' }}>{chatId ? '' : t('chat.newChat')}</span>}
            {chat?.projects?.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setDrawerProject(projects.find((x) => x.id === p.id) ?? null)}
                title={t('projects.settings')}
                className="hidden sm:inline-flex items-center gap-1.5 text-xs px-2 py-0.5 rounded-full shrink-0 cursor-pointer hover:bg-[var(--surface-3)]"
                style={{ background: 'var(--surface-2)', color: 'var(--text-2)' }}
              >
                <span className="w-2 h-2 rounded-full" style={{ background: p.color || 'var(--accent)' }} />
                <span className="truncate max-w-[130px]">{p.name}</span>
              </button>
            ))}
          </div>

          {chat && (
            <Menu
              label={t('chat.actions')}
              items={[
                { label: t('chat.searchInChat'), icon: Search, onSelect: () => setSearchOpen(true) },
                { label: t('chat.downloadMarkdown'), icon: Download, onSelect: () => exportMarkdown(chat) },
                { label: t('chat.downloadJson'), icon: FileJson, onSelect: () => exportJson(chat) },
              ]}
              trigger={({ open, toggle, ref }) => (
                <button ref={ref} type="button" onClick={toggle} aria-haspopup="menu" aria-expanded={open}
                  aria-label={t('chat.actions')} title={t('chat.actions')}
                  className="grid place-items-center w-9 h-9 rounded-[var(--radius)] cursor-pointer hover:bg-[var(--surface-2)]"
                  style={{ color: 'var(--text-2)' }}>
                  <MoreHorizontal size={17} />
                </button>
              )}
            />
          )}
          <span className="relative">
            <IconButton icon={PanelRight} label={`${t('chat.tools')} (Ctrl+.)`} active={toolsOpen} aria-expanded={toolsOpen}
              onClick={() => setToolsOpen((v) => !v)} />
            {genModified && !toolsOpen && (
              <span className="absolute top-1.5 right-1.5 w-1.5 h-1.5 rounded-full pointer-events-none" style={{ background: 'var(--accent)' }} />
            )}
          </span>
        </header>

        {chat && searchOpen && <InChatSearch messages={chat.messages} onMatch={setMatchId} onClose={() => setSearchOpen(false)} />}

        {!chatId ? <WelcomeScreen /> : (
          <div className="flex flex-col flex-1 min-h-0">
            <MessageList key={`list-${chatId}`} chatId={chatId} highlightedMsgId={matchId} />
            <Composer key={`composer-${chatId}`} chatId={chatId} model={chat?.model} tokenCount={chat?.token_count}
              onModelChange={(model) => update({ model })} onOpenSettings={() => setToolsOpen(true)} />
          </div>
        )}
      </div>

      {toolsOpen && <div className="drawer-scrim is-tools" onClick={() => setToolsOpen(false)} />}
      <ToolsPanel open={toolsOpen} onClose={() => setToolsOpen(false)} chatId={chatId} />
      <ProjectDrawer
        project={drawerProject && (projects.find((p) => p.id === drawerProject.id) || drawerProject)}
        onClose={() => setDrawerProject(null)}
        activeChatId={chatId}
      />
    </div>
  )
}

/** Tıklayınca düzenlenen sohbet başlığı. */
function ChatTitle({ title, onRename }: { title: string; onRename: (title: string) => void }) {
  const { t } = useTranslation()
  const [draft, setDraft] = useState<string | null>(null)
  const commit = () => {
    const next = draft?.trim()
    if (next && next !== title) onRename(next)
    setDraft(null)
  }
  if (draft === null) {
    return (
      <button type="button" onClick={() => setDraft(title)} title={t('chat.renameChat')}
        className="text-sm font-semibold truncate text-left cursor-text" style={{ color: 'var(--text)' }}>
        {title}
      </button>
    )
  }
  return (
    <input
      autoFocus
      value={draft}
      aria-label={t('chat.renameChat')}
      onChange={(e) => setDraft(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') commit()
        if (e.key === 'Escape') setDraft(null)
      }}
      onBlur={commit}
      className="pm-input max-w-sm text-sm font-semibold"
      style={{ padding: '3px 8px' }}
    />
  )
}

function InChatSearch({ messages, onMatch, onClose }: {
  messages: Message[]; onMatch: (id: number | null) => void; onClose: () => void
}) {
  const { t } = useTranslation()
  const [query, setQuery] = useState('')
  const [index, setIndex] = useState(0)
  const matches = useMemo(() => {
    const q = query.trim().toLowerCase()
    return q ? messages.filter((m) => m.id != null && isVisible(m) && m.content.toLowerCase().includes(q)).map((m) => m.id!) : []
  }, [query, messages])
  const current = Math.min(index, matches.length - 1)
  const move = (step: number) => { if (matches.length) setIndex((current + step + matches.length) % matches.length) }
  const matched = matches[current] ?? null
  useEffect(() => { onMatch(matched) }, [matched, onMatch])

  return (
    <div className="flex items-center gap-1 px-3 md:px-5 py-1 shrink-0"
      style={{ background: 'var(--surface)', borderBottom: '1px solid var(--border)' }}>
      <Search size={15} style={{ color: 'var(--text-3)' }} />
      <input
        autoFocus
        value={query}
        onChange={(e) => { setQuery(e.target.value); setIndex(0) }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') onClose()
          if (e.key === 'Enter') move(e.shiftKey ? -1 : 1)
        }}
        placeholder={t('chat.searchInChat')}
        aria-label={t('chat.searchInChat')}
        className="flex-1 min-w-0 bg-transparent text-[13px] outline-none px-2"
        style={{ color: 'var(--text)' }}
      />
      {query.trim() && (
        <span className="text-xs tabular-nums px-1" style={{ color: 'var(--text-3)' }}>
          {matches.length ? current + 1 : 0}/{matches.length}
        </span>
      )}
      <IconButton icon={ChevronUp} label={t('chat.previousMatch')} disabled={!matches.length} onClick={() => move(-1)} />
      <IconButton icon={ChevronDown} label={t('chat.nextMatch')} disabled={!matches.length} onClick={() => move(1)} />
      <IconButton icon={X} label={t('common.close')} onClick={onClose} />
    </div>
  )
}
