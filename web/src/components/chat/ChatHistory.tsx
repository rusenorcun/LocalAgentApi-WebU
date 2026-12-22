import { useState } from 'react'
import { useMatch, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Archive, CheckSquare, FolderInput, MoreHorizontal, Pencil, Pin, PinOff, Trash2, X } from 'lucide-react'
import { getChats, patchChat, deleteChat, type ChatSummary } from '../../api/chats'
import { batchSummarize } from '../../api/summaries'
import { listProjects, addChatToProject } from '../../api/projects'
import { errorText } from '../../lib/errors'
import { useUIStore } from '../../store/uiStore'
import { confirmDialog, toast } from '../ui/Feedback'
import { IconButton, Menu } from '../ui/kit'
import ProjectsPanel from './ProjectsPanel'

const DAY = 86_400_000

/** Sohbetleri tarih gruplarına ayırır; boş gruplar döndürülmez. */
function groupChats(chats: ChatSummary[]) {
  const today = new Date().setHours(0, 0, 0, 0)
  const bucket = (c: ChatSummary) => {
    if (c.pinned) return 'pinned'
    const at = new Date(c.updated_at).getTime()
    return at >= today ? 'today' : at >= today - DAY ? 'yesterday' : at >= today - 6 * DAY ? 'thisWeek' : 'older'
  }
  return (['pinned', 'today', 'yesterday', 'thisWeek', 'older'] as const)
    .map((key) => ({ key, items: chats.filter((c) => bucket(c) === key) }))
    .filter((g) => g.items.length > 0)
}

/** Kenar çubuğundaki proje ve sohbet listesi. Arama komut paletindedir (Ctrl+K). */
export default function ChatHistory() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const chatId = useMatch('/chat/:chatId')?.params.chatId
  const qc = useQueryClient()
  const activeProjectId = useUIStore((s) => s.activeProjectId)
  const setNavOpen = useUIStore((s) => s.setMainNavOpen)
  const [renaming, setRenaming] = useState<{ id: string; title: string } | null>(null)
  /** null: seçim kapalı */
  const [selected, setSelected] = useState<Set<string> | null>(null)

  const { data: all = [] } = useQuery({ queryKey: ['chats'], queryFn: () => getChats().then((r) => r.data.chats) })
  const { data: projects = [] } = useQuery({ queryKey: ['projects'], queryFn: () => listProjects().then((r) => r.data) })
  const chats = activeProjectId ? all.filter((c) => c.project_ids?.includes(activeProjectId)) : all
  const projectColor = new Map(projects.map((p) => [p.id, p.color || 'var(--accent)']))

  const onError = (e: unknown) => toast(errorText(e, t('errors.serverError')), 'error')
  const refresh = (...keys: string[]) => keys.forEach((k) => qc.invalidateQueries({ queryKey: [k] }))

  const patch = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<ChatSummary> }) => patchChat(id, data),
    onSuccess: (_, { id }) => { refresh('chats'); qc.invalidateQueries({ queryKey: ['chat', id] }) },
    onError,
  })
  const remove = useMutation({
    mutationFn: deleteChat,
    onSuccess: (_, id) => {
      refresh('chats', 'projects')
      toast(t('chat.chatDeleted'), 'info')
      if (chatId === id) navigate('/chat')
    },
    onError,
  })
  const summarize = useMutation({
    mutationFn: batchSummarize,
    onSuccess: () => {
      refresh('summaries')
      setSelected(null)
      toast(t('chat.sidebar.summaryReady'), 'success', 6000)
    },
    onError,
  })
  const move = useMutation({
    mutationFn: ({ projectId, id }: { projectId: string; id: string }) => addChatToProject(projectId, id),
    onSuccess: () => { refresh('projects', 'chats'); toast(t('chat.sidebar.movedToProject'), 'success') },
    onError,
  })

  const askDelete = async (c: ChatSummary) => {
    const ok = await confirmDialog({
      title: t('chat.deleteChat'), message: t('chat.deleteConfirm', { title: c.title }),
      confirmText: t('common.delete'), danger: true,
    })
    if (ok) remove.mutate(c.id)
  }
  const commitRename = () => {
    const title = renaming?.title.trim()
    if (renaming && title && title !== all.find((c) => c.id === renaming.id)?.title) {
      patch.mutate({ id: renaming.id, data: { title } })
    }
    setRenaming(null)
  }
  const toggleSelected = (id: string) => setSelected((prev) => {
    const next = new Set(prev)
    if (!next.delete(id)) next.add(id)
    return next
  })

  const renderChat = (c: ChatSummary) => {
    if (renaming?.id === c.id) {
      return (
        <input
          key={c.id}
          autoFocus
          value={renaming.title}
          aria-label={t('chat.renameChat')}
          onChange={(e) => setRenaming({ id: c.id, title: e.target.value })}
          onKeyDown={(e) => {
            if (e.key === 'Enter') commitRename()
            if (e.key === 'Escape') setRenaming(null)
          }}
          onBlur={commitRename}
          className="pm-input text-[13px]"
          style={{ padding: '5px 8px' }}
        />
      )
    }
    const color = c.project_ids?.map((id) => projectColor.get(id)).find(Boolean)
    const checked = selected?.has(c.id) ?? false
    return (
      <div key={c.id} className={`side-row group ${chatId === c.id || checked ? 'is-active' : ''}`}>
        <button
          type="button"
          className="side-row-main"
          title={c.title}
          aria-current={chatId === c.id ? 'page' : undefined}
          aria-pressed={selected ? checked : undefined}
          onClick={() => {
            if (selected) { toggleSelected(c.id); return }
            navigate(`/chat/${c.id}`)
            setNavOpen(false)
          }}
        >
          {selected && <input type="checkbox" readOnly tabIndex={-1} checked={checked} className="pointer-events-none" />}
          {color && <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: color }} />}
          <span className="truncate">{c.title}</span>
        </button>
        {!selected && (
          <Menu
            label={c.title}
            items={[
              { label: t(c.pinned ? 'chat.unpinChat' : 'chat.pinChat'), icon: c.pinned ? PinOff : Pin,
                onSelect: () => patch.mutate({ id: c.id, data: { pinned: !c.pinned } }) },
              { label: t('chat.renameChat'), icon: Pencil, onSelect: () => setRenaming({ id: c.id, title: c.title }) },
              projects.length > 0 && {
                label: t('chat.sidebar.moveToProject'), icon: FolderInput,
                children: projects.map((p) => ({ label: p.name, onSelect: () => move.mutate({ projectId: p.id, id: c.id }) })),
              },
              { label: t('chat.sidebar.extractSummary'), icon: Archive, onSelect: () => {
                toast(t('chat.compacting'), 'info')
                summarize.mutate([c.id])
              } },
              { label: t('chat.sidebar.select'), icon: CheckSquare, onSelect: () => setSelected(new Set([c.id])) },
              'divider',
              { label: t('common.delete'), icon: Trash2, danger: true, onSelect: () => askDelete(c) },
            ]}
            trigger={({ open, toggle, ref }) => (
              <button ref={ref} type="button" onClick={toggle} aria-haspopup="menu" aria-expanded={open}
                aria-label={t('chat.sidebar.more')} className={`side-row-more ${open ? 'is-open' : ''}`}>
                <MoreHorizontal size={15} />
              </button>
            )}
          />
        )}
      </div>
    )
  }

  const groups = groupChats(chats)
  return (
    <>
      <ProjectsPanel activeChatId={chatId} />

      {selected && (
        <div className="sticky top-0 z-[1] flex items-center gap-1 mb-2 pl-2.5 pr-1 py-1 rounded-[var(--radius)] text-xs"
          style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)' }}>
          <span className="flex-1" style={{ color: 'var(--text-2)' }}>{t('chat.sidebar.selected', { count: selected.size })}</span>
          <button type="button" disabled={!selected.size || summarize.isPending} onClick={() => summarize.mutate([...selected])}
            className="pm-btn-primary px-2.5 py-1 text-xs">
            {summarize.isPending ? t('chat.compacting') : t('chat.compact')}
          </button>
          <IconButton icon={X} size={14} label={t('common.cancel')} onClick={() => setSelected(null)} className="!w-7 !h-7" />
        </div>
      )}

      {groups.map((g) => (
        <div key={g.key} className="mb-3">
          <div className="side-label">{t(`chat.groups.${g.key}`)}</div>
          {g.items.map(renderChat)}
        </div>
      ))}
      {groups.length === 0 && (
        <p className="px-2.5 py-3 m-0 text-xs" style={{ color: 'var(--text-3)' }}>{t('chat.noChats')}</p>
      )}
    </>
  )
}
