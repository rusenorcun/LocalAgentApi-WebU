import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { X, SlidersHorizontal, Database, Download, BookOpen, Bookmark, FileJson } from 'lucide-react'
import QuickSettings, { isGenParamsModified } from './QuickSettings'
import KnowledgeBase from '../rag/KnowledgeBase'
import PromptLibrary from './PromptLibrary'
import BookmarksPanel from './BookmarksPanel'
import { useUIStore } from '../../store/uiStore'
import { lockBodyScroll } from '../../lib/scrollLock'

type Tab = 'settings' | 'kb' | 'prompts' | 'bookmarks'

interface Props {
  open: boolean
  onClose: () => void
  chatId?: string
  /** Sohbeti Markdown olarak indir — sohbet yoksa verilmez. */
  onExport?: () => void
  /** Sohbeti JSON olarak indir — sohbet yoksa verilmez. */
  onExportJson?: () => void
}

export default function ToolsPanel({ open, onClose, chatId, onExport, onExportJson }: Props) {
  const { t } = useTranslation()
  const [tab, setTab] = useState<Tab>('settings')
  const genParams = useUIStore((s) => s.genParams)
  const modified = isGenParamsModified(genParams)

  useEffect(() => {
    if (!open) return
    const overlayMode = !window.matchMedia('(min-width: 1024px)').matches
    const release = overlayMode ? lockBodyScroll() : null
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => {
      release?.()
      window.removeEventListener('keydown', onKey)
    }
  }, [open, onClose])

  const tabs: { id: Tab; label: string; icon: typeof Database; dot?: boolean }[] = [
    { id: 'settings', label: t('chat.quickSettings.shortTitle', 'Ayarlar'), icon: SlidersHorizontal, dot: modified },
    { id: 'kb', label: t('chat.knowledgeBaseShort', 'Bilgi'), icon: Database },
    { id: 'prompts', label: t('chat.promptsShort', 'İstemler'), icon: BookOpen },
    { id: 'bookmarks', label: t('chat.bookmarksShort', 'Yer İmi'), icon: Bookmark },
  ]

  return (
    <aside
      className={`tools-drawer flex flex-col ${open ? 'is-open' : ''}`}
      style={{ background: 'var(--surface)' }}
      aria-hidden={!open}
    >
      <div className="flex items-center justify-between px-4 pt-3.5 pb-2 shrink-0 pt-safe">
        <span className="text-xs font-semibold" style={{ color: 'var(--text-2)' }}>Araçlar</span>
        <button
          type="button"
          onClick={onClose}
          title={t('common.close', 'Kapat')}
          className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] transition-colors"
          style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
        >
          <X size={16} />
        </button>
      </div>

      {/* Sekmeler */}
      <div className="grid grid-cols-4 gap-1 px-3 pb-2 shrink-0">
        {tabs.map(({ id, label, icon: Icon, dot }) => {
          const active = tab === id
          return (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className="relative flex flex-col items-center justify-center gap-1 px-1.5 py-2 text-[11px] font-medium transition-colors"
              style={{
                borderRadius: 8,
                border: '1px solid ' + (active ? 'var(--border-strong)' : 'var(--border)'),
                background: active ? 'var(--accent-soft)' : 'transparent',
                color: active ? 'var(--accent)' : 'var(--text-2)',
                cursor: 'pointer',
              }}
            >
              <Icon size={13} />
              <span className="truncate max-w-full">{label}</span>
              {dot && !active && (
                <span
                  className="absolute top-1.5 right-1.5 w-1.5 h-1.5 rounded-full"
                  style={{ background: 'var(--accent)' }}
                />
              )}
            </button>
          )
        })}
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto">
        {tab === 'settings' && <QuickSettings chatId={chatId} />}
        {tab === 'kb' && <KnowledgeBase />}
        {tab === 'prompts' && <PromptLibrary chatId={chatId} />}
        {tab === 'bookmarks' && <BookmarksPanel onNavigate={() => { if (!window.matchMedia('(min-width: 1024px)').matches) onClose() }} />}
      </div>

      {(onExport || onExportJson) && (
        <div className="p-3 shrink-0 pb-safe flex gap-2" style={{ borderTop: '1px solid var(--border)' }}>
          {onExport && (
            <button
              type="button"
              onClick={onExport}
              className="pm-btn-ghost flex-1 py-2 text-xs"
            >
              <Download size={14} /> Markdown
            </button>
          )}
          {onExportJson && (
            <button
              type="button"
              onClick={onExportJson}
              className="pm-btn-ghost flex-1 py-2 text-xs"
            >
              <FileJson size={14} /> JSON
            </button>
          )}
        </div>
      )}
    </aside>
  )
}
