import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { X } from 'lucide-react'
import QuickSettings from './QuickSettings'
import KnowledgeBase from '../rag/KnowledgeBase'
import PromptLibrary from './PromptLibrary'
import BookmarksPanel from './BookmarksPanel'
import { IconButton, Segmented } from '../ui/kit'
import { lockBodyScroll } from '../../lib/scrollLock'

type Tab = 'settings' | 'kb' | 'prompts' | 'bookmarks'

interface Props {
  open: boolean
  onClose: () => void
  chatId?: string
}

export default function ToolsPanel({ open, onClose, chatId }: Props) {
  const { t } = useTranslation()
  const [tab, setTab] = useState<Tab>('settings')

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

  const tabs: { value: Tab; label: string }[] = [
    { value: 'settings', label: t('chat.quickSettings.shortTitle') },
    { value: 'kb', label: t('chat.knowledgeBaseShort') },
    { value: 'prompts', label: t('chat.promptsShort') },
    { value: 'bookmarks', label: t('chat.bookmarksShort') },
  ]

  return (
    <aside
      className={`tools-drawer flex flex-col pt-safe pb-safe ${open ? 'is-open' : ''}`}
      style={{ background: 'var(--surface)' }}
      aria-label={t('chat.tools')}
      aria-hidden={!open}
      {...(open ? {} : ({ inert: '' } as object))}
    >
      <div className="flex items-center justify-between pl-4 pr-2 h-12 shrink-0">
        <span className="text-sm font-semibold" style={{ color: 'var(--text)' }}>{t('chat.tools')}</span>
        <IconButton icon={X} label={t('common.close')} onClick={onClose} />
      </div>
      <div className="px-3 pb-2 shrink-0">
        <Segmented tabs full label={t('chat.tools')} value={tab} options={tabs} onChange={setTab} />
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto">
        {tab === 'settings' && <QuickSettings chatId={chatId} />}
        {tab === 'kb' && <KnowledgeBase />}
        {tab === 'prompts' && <PromptLibrary chatId={chatId} />}
        {tab === 'bookmarks' && <BookmarksPanel onNavigate={() => { if (!window.matchMedia('(min-width: 1024px)').matches) onClose() }} />}
      </div>
    </aside>
  )
}
