import { useEffect, useMemo, useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion, AnimatePresence } from 'framer-motion'
import {
  PanelLeft,
  History,
  Search,
  SlidersHorizontal,
  ArrowUp,
  Plus,
  Code2,
  Layers,
  FileText,
  Languages,
  ChevronUp,
  ChevronDown,
  X,
  Folder,
  Sparkles,
} from 'lucide-react'
import MessageList from '../components/chat/MessageList'
import Composer from '../components/chat/Composer'
import ToolsPanel from '../components/chat/ToolsPanel'
import Sidebar from '../components/chat/Sidebar'
import ModelSelector from '../components/chat/ModelSelector'
import ProjectDrawer from '../components/chat/ProjectDrawer'
import { isGenParamsModified } from '../components/chat/QuickSettings'
import { toast } from '../components/ui/Feedback'
import { useTranslation } from 'react-i18next'
import { useUIStore } from '../store/uiStore'
import { createChat, getChat, patchChat } from '../api/chats'
import { getModels } from '../api/models'
import { listProjects, type ProjectOut } from '../api/projects'
import { listPrompts } from '../api/prompts'

export default function ChatPage() {
  const { chatId } = useParams<{ chatId?: string }>()
  const navigate = useNavigate()
  const { t } = useTranslation()
  const chatListOpen = useUIStore((s) => s.sidebarOpen)
  const toggleSidebar = useUIStore((s) => s.toggleSidebar)
  const setChatListOpen = useUIStore((s) => s.setSidebarOpen)
  const setMainNavOpen = useUIStore((s) => s.setMainNavOpen)
  const setCommandPaletteOpen = useUIStore((s) => s.setCommandPaletteOpen)
  const genParams = useUIStore((s) => s.genParams)
  const genModified = isGenParamsModified(genParams)
  const chatGapPercent = useUIStore((s) => s.chatGapPercent ?? 10)
  const composerGapPercent = useUIStore((s) => s.composerGapPercent ?? 20)
  const qc = useQueryClient()
  const [toolsOpen, setToolsOpen] = useState(false)
  const [renamingTitle, setRenamingTitle] = useState(false)
  const [titleDraft, setTitleDraft] = useState('')
  const [inChatSearchOpen, setInChatSearchOpen] = useState(false)
  const [inChatQuery, setInChatQuery] = useState('')
  const [matchIdx, setMatchIdx] = useState(0)
  const [drawerProject, setDrawerProject] = useState<ProjectOut | null>(null)

  // Ctrl+B (kenar çubuğu), Ctrl+. (araçlar), Ctrl+Shift+F (sohbet içi arama)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
        e.preventDefault()
        toggleSidebar()
      } else if ((e.ctrlKey || e.metaKey) && e.key === '.') {
        e.preventDefault()
        setToolsOpen((v) => !v)
      } else if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'f' && chatId) {
        e.preventDefault()
        setInChatSearchOpen((v) => !v)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [toggleSidebar, chatId])

  const { data: chat } = useQuery({
    queryKey: ['chat', chatId],
    queryFn: () => getChat(chatId!).then((r) => r.data),
    enabled: !!chatId,
  })

  const { data: allProjects = [] } = useQuery<ProjectOut[]>({
    queryKey: ['projects'],
    queryFn: () => listProjects().then((r) => r.data),
  })

  useEffect(() => {
    document.title = chat?.title ? `${chat.title} — LocalAgent` : 'Sohbet — LocalAgent'
    return () => { document.title = 'LocalAgent' }
  }, [chat?.title])

  useEffect(() => {
    setRenamingTitle(false)
    setInChatSearchOpen(false)
    setInChatQuery('')
    setMatchIdx(0)
  }, [chatId])

  const searchMatches = useMemo(() => {
    const q = inChatQuery.trim().toLowerCase()
    if (!q || !chat?.messages) return []
    return chat.messages
      .filter((m) => (m.role !== 'system' || m.content.includes('Sistem Özeti')) && m.content.toLowerCase().includes(q) && m.id != null)
      .map((m) => m.id as number)
  }, [inChatQuery, chat?.messages])

  const activeMatchId = searchMatches.length > 0
    ? searchMatches[Math.min(matchIdx, searchMatches.length - 1)]
    : null

  const commitTitleRename = async () => {
    setRenamingTitle(false)
    const trimmed = titleDraft.trim()
    if (!chatId || !chat || !trimmed || trimmed === chat.title) return
    try {
      await patchChat(chatId, { title: trimmed })
      qc.invalidateQueries({ queryKey: ['chat', chatId] })
      qc.invalidateQueries({ queryKey: ['chats'] })
    } catch (err: any) {
      toast(err?.response?.data?.detail || 'Başlık güncellenemedi', 'error')
    }
  }

  // Sohbeti Markdown olarak indir (rol başlıkları + içerik).
  const exportChat = () => {
    if (!chat) return
    const lines: string[] = [`# ${chat.title}`, '']
    for (const m of chat.messages || []) {
      if (m.role === 'system' && !m.content.includes('Sistem Özeti')) continue
      const who = m.role === 'user' ? 'Kullanıcı' : m.role === 'assistant' ? 'Asistan' : 'Sistem'
      lines.push(`## ${who}`, '', m.content, '')
    }
    const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = (chat.title || 'sohbet').replace(/[\\/:*?"<>|]/g, '_') + '.md'
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  const exportChatJson = () => {
    if (!chat) return
    const blob = new Blob([JSON.stringify(chat, null, 2)], { type: 'application/json;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = (chat.title || 'sohbet').replace(/[\\/:*?"<>|]/g, '_') + '.json'
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  return (
    <div
      className="flex h-[100dvh] overflow-hidden"
      style={{
        background: 'var(--bg)',
        ['--chat-gap' as any]: `${chatGapPercent}%`,
        ['--composer-gap' as any]: `${composerGapPercent}%`,
      }}
    >
      {/* Masaüstü: açılır/kapanır sohbet geçmişi sütunu */}
      {chatListOpen && (
        <aside
          className="hidden md:flex flex-col w-[268px] shrink-0 border-r h-[100dvh] p-2"
          style={{ background: 'var(--bg-subtle)', borderColor: 'var(--border)' }}
        >
          <Sidebar fullHeight />
        </aside>
      )}

      <div className="flex flex-col flex-1 min-w-0">
        {/* Üst bar */}
        <header
          className="flex items-center gap-1.5 md:gap-2.5 px-3 md:px-5 min-h-[3.5rem] py-1 shrink-0 border-b pt-safe"
          style={{
            background: 'color-mix(in srgb, var(--surface) 78%, transparent)',
            backdropFilter: 'blur(10px)',
            borderColor: 'var(--border)',
          }}
        >
          <button
            onClick={() => setMainNavOpen(true)}
            title="Ana menü"
            className="md:hidden p-1.5 rounded-lg hover:bg-[var(--surface-2)] shrink-0"
            style={{ color: 'var(--text-2)' }}
          >
            <PanelLeft size={18} />
          </button>

          <button
            onClick={toggleSidebar}
            title="Sohbet geçmişi (Ctrl+B)"
            className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] shrink-0 transition-colors"
            style={{
              color: chatListOpen ? 'var(--accent)' : 'var(--text-2)',
              background: chatListOpen ? 'var(--accent-soft)' : 'transparent',
            }}
          >
            <History size={18} />
          </button>

          <div className="flex-1 min-w-0 flex items-center gap-2">
            {chat ? (
              <>
                {renamingTitle ? (
                  <input
                    autoFocus
                    value={titleDraft}
                    onChange={(e) => setTitleDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') commitTitleRename()
                      if (e.key === 'Escape') setRenamingTitle(false)
                    }}
                    onBlur={commitTitleRename}
                    className="w-full text-sm font-semibold px-2 py-0.5 rounded-md outline-none min-w-0 max-w-xs"
                    style={{
                      background: 'var(--surface-2)',
                      color: 'var(--text)',
                      border: '1px solid var(--accent)',
                    }}
                  />
                ) : (
                  <button
                    type="button"
                    onClick={() => { setTitleDraft(chat.title); setRenamingTitle(true) }}
                    title="Başlığı düzenlemek için tıkla"
                    className="text-sm font-semibold truncate text-left hover:underline"
                    style={{
                      color: 'var(--text)',
                      letterSpacing: '-.01em',
                      background: 'none',
                      border: 'none',
                      cursor: 'pointer',
                      padding: 0,
                    }}
                  >
                    {chat.title}
                  </button>
                )}
                {(chat.projects ?? []).map((proj) => (
                  <button
                    key={proj.id}
                    type="button"
                    onClick={() => {
                      const full = allProjects.find((p) => p.id === proj.id)
                      if (full) setDrawerProject(full)
                    }}
                    title="Proje çalışma alanını aç"
                    className="hidden sm:inline-flex items-center gap-1.5 text-[11px] font-medium px-2 py-0.5 rounded-full shrink-0 hover:brightness-95"
                    style={{
                      background: 'var(--surface-2)',
                      color: 'var(--text-2)',
                      border: '1px solid var(--border)',
                      cursor: 'pointer',
                    }}
                  >
                    <span
                      className="w-2 h-2 rounded-full"
                      style={{ background: proj.color || 'var(--accent)' }}
                    />
                    <span className="truncate max-w-[110px]">{proj.name}</span>
                  </button>
                ))}
                {chat.summarized_count > 0 && (
                  <span
                    className="hidden sm:inline text-[10px] font-mono px-1.5 py-0.5 rounded shrink-0"
                    style={{
                      background: 'var(--surface-2)',
                      color: 'var(--text-3)',
                      border: '1px solid var(--border)',
                    }}
                    title={t('chat.welcome.summaryCount')}
                  >
                    ⧉ {chat.summarized_count}
                  </span>
                )}
              </>
            ) : (
              <span className="text-sm font-medium hidden sm:inline" style={{ color: 'var(--text-2)' }}>Yeni Sohbet</span>
            )}
          </div>

          {chatId && (
            <button
              type="button"
              onClick={() => setInChatSearchOpen((v) => !v)}
              title="Sohbet içinde ara (Ctrl+Shift+F)"
              className="p-1.5 rounded-lg transition-colors hover:bg-[var(--surface-2)] shrink-0"
              style={{
                color: inChatSearchOpen ? 'var(--accent)' : 'var(--text-2)',
                background: inChatSearchOpen ? 'var(--accent-soft)' : 'transparent',
              }}
            >
              <Search size={16} />
            </button>
          )}

          <button
            onClick={() => setCommandPaletteOpen(true)}
            title={t('commands.placeholder', 'Komut veya sohbet ara...')}
            className="flex items-center gap-1.5 px-2 sm:px-2.5 py-1.5 rounded-lg text-xs transition-colors hover:bg-[var(--surface-2)] shrink-0"
            style={{
              color: 'var(--text-2)',
              border: '1px solid var(--border)',
              background: 'var(--surface)',
            }}
          >
            <Search size={13} />
            <span className="hidden sm:inline">{t('common.search', 'Ara')}</span>
            <kbd
              className="hidden sm:inline-block font-mono text-[10px] px-1 py-0.5 rounded"
              style={{ background: 'var(--surface-2)', color: 'var(--text-3)' }}
            >
              ⌘K
            </kbd>
          </button>

          <button
            onClick={() => setToolsOpen((v) => !v)}
            title="Araçlar paneli (Ctrl+.)"
            className="relative flex items-center gap-1.5 px-2 sm:px-2.5 py-1.5 rounded-lg text-xs transition-colors hover:bg-[var(--surface-2)] shrink-0"
            style={{
              color: toolsOpen ? 'var(--accent)' : 'var(--text-2)',
              background: toolsOpen ? 'var(--accent-soft)' : 'var(--surface)',
              border: '1px solid var(--border)',
            }}
          >
            <SlidersHorizontal size={15} />
            <span className="hidden sm:inline">Araçlar</span>
            {genModified && (
              <span
                className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full"
                style={{ background: 'var(--accent)' }}
              />
            )}
          </button>
        </header>

        {/* Sohbet içi arama şeridi */}
        {chatId && inChatSearchOpen && (
          <div
            className="flex items-center gap-2 px-3 md:px-5 py-2 border-b shrink-0"
            style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}
          >
            <Search size={14} style={{ color: 'var(--accent)' }} />
            <input
              autoFocus
              value={inChatQuery}
              onChange={(e) => { setInChatQuery(e.target.value); setMatchIdx(0) }}
              onKeyDown={(e) => {
                if (e.key === 'Escape') { setInChatSearchOpen(false); setInChatQuery('') }
                if (e.key === 'Enter' && searchMatches.length > 0) {
                  setMatchIdx((i) => (i + 1) % searchMatches.length)
                }
              }}
              placeholder="Bu sohbette ara…"
              className="flex-1 bg-transparent text-xs outline-none"
              style={{ color: 'var(--text)' }}
            />
            {inChatQuery.trim() && (
              <span className="text-[11px] font-mono tabular-nums" style={{ color: 'var(--text-3)' }}>
                {searchMatches.length === 0 ? '0/0' : `${Math.min(matchIdx, searchMatches.length - 1) + 1}/${searchMatches.length}`}
              </span>
            )}
            <button
              type="button"
              disabled={searchMatches.length === 0}
              onClick={() => setMatchIdx((i) => (i - 1 + searchMatches.length) % searchMatches.length)}
              className="p-1 rounded hover:bg-[var(--surface-2)] disabled:opacity-30"
              style={{ color: 'var(--text-2)', background: 'none', border: 'none', cursor: 'pointer' }}
            >
              <ChevronUp size={14} />
            </button>
            <button
              type="button"
              disabled={searchMatches.length === 0}
              onClick={() => setMatchIdx((i) => (i + 1) % searchMatches.length)}
              className="p-1 rounded hover:bg-[var(--surface-2)] disabled:opacity-30"
              style={{ color: 'var(--text-2)', background: 'none', border: 'none', cursor: 'pointer' }}
            >
              <ChevronDown size={14} />
            </button>
            <button
              type="button"
              onClick={() => { setInChatSearchOpen(false); setInChatQuery('') }}
              className="p-1 rounded hover:bg-[var(--surface-2)]"
              style={{ color: 'var(--text-3)', background: 'none', border: 'none', cursor: 'pointer' }}
            >
              <X size={14} />
            </button>
          </div>
        )}

        {/* Mesaj alanı + alt sabit composer */}
        <div className="flex-1 overflow-hidden relative flex flex-col min-h-0 chat-page-vt">
          {!chatId ? (
            <WelcomeScreen onNewChat={(id) => navigate(`/chat/${id}`)} />
          ) : (
            <div className="flex flex-col flex-1 min-h-0">
              <MessageList
                key={chatId}
                chatId={chatId}
                highlightedMsgId={activeMatchId}
              />
              <div
                className="shrink-0 border-t"
                style={{ borderColor: 'var(--border-2)', background: 'var(--bg)' }}
              >
                <Composer
                  key={chatId}
                  chatId={chatId}
                  model={chat?.model}
                  tokenCount={chat?.token_count}
                  maxTokens={chat?.max_tokens}
                  onModelChange={async (model) => {
                    try {
                      await patchChat(chatId!, { model })
                      qc.invalidateQueries({ queryKey: ['chat', chatId] })
                    } catch (err: any) {
                      toast(
                        err?.response?.data?.detail || err?.message || t('errors.serverError'),
                        'error',
                      )
                    }
                  }}
                />
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Sağ araç paneli */}
      {toolsOpen && (
        <div className="drawer-scrim is-tools" onClick={() => setToolsOpen(false)} />
      )}
      <ToolsPanel
        open={toolsOpen}
        onClose={() => setToolsOpen(false)}
        chatId={chatId}
        onExport={chatId && chat ? exportChat : undefined}
        onExportJson={chatId && chat ? exportChatJson : undefined}
      />

      <ProjectDrawer
        project={drawerProject ? (allProjects.find((p) => p.id === drawerProject.id) || drawerProject) : null}
        onClose={() => setDrawerProject(null)}
        activeChatId={chatId}
      />

      {/* Mobil sohbet listesi bottom sheet */}
      <AnimatePresence>
        {chatListOpen && (
          <div className="md:hidden">
            <motion.div
              className="fixed inset-0 z-40"
              style={{ background: 'var(--scrim)' }}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setChatListOpen(false)}
            />
            <motion.div
              className="sidebar-sheet z-50 flex flex-col pb-safe"
              style={{
                background: 'var(--surface)',
                borderTop: '1px solid var(--border)',
                boxShadow: 'var(--shadow-xl)',
              }}
              initial={{ y: '100%' }}
              animate={{ y: 0 }}
              exit={{ y: '100%' }}
              transition={{ type: 'spring', damping: 32, stiffness: 320 }}
            >
              <div className="flex items-center justify-center pt-2.5 pb-1 shrink-0">
                <div style={{ width: 36, height: 4, borderRadius: 2, background: 'var(--border)' }} />
              </div>
              <div className="flex-1 min-h-0 flex flex-col px-2 pb-2">
                <Sidebar fullHeight />
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </div>
  )
}

interface StarterPrompt {
  id: string
  title: string
  prompt: string
  icon: typeof Code2
}

function WelcomeScreen({ onNewChat }: { onNewChat: (id: string) => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const activeProjectId = useUIStore((s) => s.activeProjectId)
  const [prompt, setPrompt] = useState('')
  const [selectedModel, setSelectedModel] = useState('')
  const [projectId, setProjectId] = useState<string>(activeProjectId || '')
  const [creating, setCreating] = useState(false)

  useEffect(() => {
    setProjectId(activeProjectId || '')
  }, [activeProjectId])

  const { data: modelsResp } = useQuery({
    queryKey: ['models', false],
    queryFn: () => getModels(false),
  })
  const models = modelsResp?.data?.models ?? []

  const { data: projects = [] } = useQuery<ProjectOut[]>({
    queryKey: ['projects'],
    queryFn: () => listProjects().then((r) => r.data),
  })

  const { data: savedPrompts = [] } = useQuery({
    queryKey: ['prompts'],
    queryFn: () => listPrompts().then((r) => r.data.prompts),
  })

  useEffect(() => {
    if (!selectedModel && models.length > 0) {
      const def =
        modelsResp?.data?.default ||
        models.find((m) => m.is_default)?.ollama_name ||
        models.find((m) => !m.internal)?.ollama_name ||
        models[0]?.ollama_name ||
        models[0]?.display_name ||
        ''
      if (def) setSelectedModel(def)
    }
  }, [models, modelsResp?.data?.default, selectedModel])

  const rawPrompts = t('chat.welcome.prompts', { returnObjects: true }) as
    | Array<{ title?: string; label?: string; prompt?: string; text?: string }>
    | Record<string, string>
    | string

  const starterCards: StarterPrompt[] = (() => {
    const pinnedUserPrompts: StarterPrompt[] = savedPrompts
      .filter((p) => p.pinned && !p.is_system)
      .slice(0, 4)
      .map((p) => ({
        id: `custom-${p.id}`,
        title: p.title,
        prompt: p.content,
        icon: Sparkles,
      }))
    const icons = [Code2, Layers, FileText, Languages]
    let defaults: StarterPrompt[]
    if (Array.isArray(rawPrompts) && rawPrompts.length > 0) {
      defaults = rawPrompts.slice(0, 4).map((item, idx) => ({
        id: String(idx),
        title: item.title || item.label || 'İstem',
        prompt: item.prompt || item.text || '',
        icon: icons[idx % icons.length],
      }))
    } else if (rawPrompts && typeof rawPrompts === 'object') {
      const obj = rawPrompts as Record<string, string>
      defaults = [
        {
          id: 'code',
          title: obj.code || 'Kod Analizi',
          prompt: obj.codeText || 'Bu kodu performans ve okunabilirlik açısından incele ve iyileştir.',
          icon: Code2,
        },
        {
          id: 'architecture',
          title: obj.architecture || 'Mimari Tasarım',
          prompt: obj.architectureText || 'Bu özellik için temiz, ölçeklenebilir bir mimari öner.',
          icon: Layers,
        },
        {
          id: 'summarize',
          title: obj.summarize || 'Metin Özeti',
          prompt: obj.summarizeText || 'Eklediğim metni veya belgeyi ana maddelerle özetle.',
          icon: FileText,
        },
        {
          id: 'translate',
          title: obj.debug || 'Teknik Çeviri',
          prompt: obj.debugText || 'Bu metni teknik terminolojiyi koruyarak Türkçeye/İngilizceye çevir.',
          icon: Languages,
        },
      ]
    } else {
      defaults = [
        {
          id: 'code',
          title: 'Kod Analizi',
          prompt: 'Bu kodu performans ve okunabilirlik açısından incele ve iyileştir.',
          icon: Code2,
        },
        {
          id: 'architecture',
          title: 'Mimari Tasarım',
          prompt: 'Bu özellik için temiz, ölçeklenebilir bir mimari öner.',
          icon: Layers,
        },
        {
          id: 'summarize',
          title: 'Metin Özeti',
          prompt: 'Eklediğim metni ana maddelerle özetle.',
          icon: FileText,
        },
        {
          id: 'translate',
          title: 'Teknik Çeviri',
          prompt: 'Bu metni teknik terminolojiyi koruyarak doğal bir dile çevir.',
          icon: Languages,
        },
      ]
    }
    return [...pinnedUserPrompts, ...defaults].slice(0, 4)
  })()

  const handleEmptyChat = async () => {
    if (creating) return
    setCreating(true)
    try {
      const res = await createChat(t('chat.newChat', 'Yeni sohbet'), selectedModel || undefined, projectId || undefined)
      if (!res?.data?.id) throw new Error(t('chat.welcome.createFailed'))
      qc.invalidateQueries({ queryKey: ['chats'] })
      if (projectId) qc.invalidateQueries({ queryKey: ['projects'] })
      onNewChat(res.data.id)
    } catch (err: any) {
      toast(err?.response?.data?.detail || err?.message || t('chat.welcome.createFailed'), 'error')
    } finally {
      setCreating(false)
    }
  }

  const startWithPrompt = async (textToSend: string) => {
    const trimmed = textToSend.trim()
    if (!trimmed || creating) return
    setCreating(true)
    try {
      const title = trimmed.slice(0, 48)
      const res = await createChat(title, selectedModel || undefined, projectId || undefined)
      const id = res?.data?.id
      if (!id) throw new Error(t('chat.welcome.createFailed'))
      sessionStorage.setItem(
        'pending-initial-prompt',
        JSON.stringify({ chatId: id, content: trimmed }),
      )
      qc.invalidateQueries({ queryKey: ['chats'] })
      if (projectId) qc.invalidateQueries({ queryKey: ['projects'] })
      onNewChat(id)
    } catch (err: any) {
      toast(err?.response?.data?.detail || err?.message || t('chat.welcome.createFailed'), 'error')
    } finally {
      setCreating(false)
    }
  }

  return (
    <div className="relative flex-1 flex flex-col items-center p-4 md:p-8 overflow-y-auto">
      <div className="absolute inset-0 pointer-events-none arch-grid opacity-70" />

      <div className="relative z-10 my-auto w-full max-w-2xl flex flex-col items-center gap-5 anim-fade-up">
        <div className="text-center space-y-1.5">
          <h2
            className="text-2xl md:text-3xl font-semibold leading-tight"
            style={{ color: 'var(--text)', letterSpacing: '-.025em' }}
          >
            {t('chat.welcome.title')}
          </h2>
          <p className="text-sm" style={{ color: 'var(--text-3)' }}>
            {t('chat.welcome.badge', 'Yerel · Gizli · Senin donanımında')}
          </p>
        </div>

        {/* Doğrudan istem kutusu + model seçici */}
        <div
          className="w-full pm-card p-3 flex flex-col gap-2.5"
          style={{ boxShadow: 'var(--shadow-md)' }}
        >
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                startWithPrompt(prompt)
              }
            }}
            placeholder={t('chat.composer.placeholder', 'Mesaj yaz…')}
            rows={2}
            disabled={creating}
            className="w-full resize-none bg-transparent text-sm outline-none leading-relaxed px-1"
            style={{ color: 'var(--text)', minHeight: '48px' }}
          />
          <div
            className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t"
            style={{ borderColor: 'var(--border-2)' }}
          >
            <div className="flex flex-wrap items-center gap-2">
              <ModelSelector
                value={selectedModel}
                onChange={setSelectedModel}
                direction="down"
              />
              {projects.length > 0 && (
                <div
                  className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs"
                  style={{
                    background: 'var(--surface-2)',
                    border: '1px solid var(--border)',
                    color: 'var(--text-2)',
                  }}
                >
                  <Folder size={13} style={{ color: 'var(--accent)' }} />
                  <select
                    value={projectId}
                    onChange={(e) => setProjectId(e.target.value)}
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
              <button
                type="button"
                onClick={handleEmptyChat}
                disabled={creating}
                className="pm-btn-ghost px-2.5 py-1.5 text-xs"
              >
                <Plus size={13} />
                Boş Sohbet
              </button>
            </div>
            <button
              type="button"
              onClick={() => startWithPrompt(prompt)}
              disabled={!prompt.trim() || creating}
              className="pm-btn-primary px-3.5 py-1.5 text-xs"
            >
              <span>{t('chat.composer.send', 'Gönder')}</span>
              <ArrowUp size={14} />
            </button>
          </div>
        </div>

        {/* 4 tıklanabilir başlangıç kartı */}
        <div className="w-full grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          {starterCards.map((card) => {
            const Icon = card.icon
            return (
              <button
                key={card.id}
                type="button"
                disabled={creating}
                onClick={() => startWithPrompt(card.prompt)}
                className="pm-card text-left p-3.5 transition-colors hover:border-[var(--border-strong)] hover:bg-[var(--surface-2)] cursor-pointer flex items-start gap-3 disabled:opacity-50"
              >
                <span
                  className="shrink-0 w-8 h-8 rounded-[var(--radius)] flex items-center justify-center"
                  style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                >
                  <Icon size={15} />
                </span>
                <div className="min-w-0">
                  <div className="text-xs font-semibold mb-0.5" style={{ color: 'var(--text)' }}>
                    {card.title}
                  </div>
                  <p className="text-xs line-clamp-2 leading-snug" style={{ color: 'var(--text-2)' }}>
                    {card.prompt}
                  </p>
                </div>
              </button>
            )
          })}
        </div>
      </div>
    </div>
  )
}
