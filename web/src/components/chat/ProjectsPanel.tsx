import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { FolderPlus, MoreHorizontal, SlidersHorizontal, Trash2 } from 'lucide-react'
import { listProjects, createProject, deleteProject, type ProjectOut } from '../../api/projects'
import { errorText } from '../../lib/errors'
import { useUIStore } from '../../store/uiStore'
import { confirmDialog, toast } from '../ui/Feedback'
import { Menu } from '../ui/kit'
import ProjectDrawer from './ProjectDrawer'

/** Kenar çubuğundaki projeler. Seçili proje sohbet listesini süzer ve yeni sohbetin projesi olur. */
export default function ProjectsPanel({ activeChatId }: { activeChatId?: string }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const activeId = useUIStore((s) => s.activeProjectId)
  const setActiveId = useUIStore((s) => s.setActiveProjectId)
  /** null: yeni proje kutusu kapalı */
  const [newName, setNewName] = useState<string | null>(null)
  const [drawer, setDrawer] = useState<ProjectOut | null>(null)

  const { data: projects = [] } = useQuery({ queryKey: ['projects'], queryFn: () => listProjects().then((r) => r.data) })
  const onError = (e: unknown) => toast(errorText(e, t('errors.serverError')), 'error')

  const create = useMutation({
    mutationFn: (name: string) => createProject(name),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ['projects'] })
      setNewName(null)
      setActiveId(res.data.id)
    },
    onError,
  })
  const remove = useMutation({
    mutationFn: deleteProject,
    onSuccess: (_, id) => {
      if (activeId === id) setActiveId(null)
      qc.invalidateQueries({ queryKey: ['projects'] })
      qc.invalidateQueries({ queryKey: ['chats'] })
      toast(t('projects.deleted'), 'info')
    },
    onError,
  })
  const askDelete = async (p: ProjectOut) => {
    const ok = await confirmDialog({
      title: t('projects.delete'), message: t('projects.deleteConfirm', { name: p.name }),
      confirmText: t('common.delete'), danger: true,
    })
    if (ok) remove.mutate(p.id)
  }

  return (
    <div className="mb-3">
      <div className="side-label flex items-center justify-between">
        <span>{t('projects.title')}</span>
        <span className="flex items-center gap-1">
          {activeId && (
            <button type="button" className="side-link" onClick={() => setActiveId(null)}>{t('projects.showAll')}</button>
          )}
          <button type="button" className="side-link" aria-label={t('projects.new')} title={t('projects.new')} onClick={() => setNewName('')}>
            <FolderPlus size={14} />
          </button>
        </span>
      </div>

      {newName !== null && (
        <input
          autoFocus
          value={newName}
          placeholder={t('projects.namePlaceholder')}
          aria-label={t('projects.new')}
          onChange={(e) => setNewName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && newName.trim()) create.mutate(newName.trim())
            if (e.key === 'Escape') setNewName(null)
          }}
          onBlur={() => { if (!newName.trim()) setNewName(null) }}
          className="pm-input text-[13px]"
          style={{ padding: '5px 8px' }}
        />
      )}

      {projects.map((p) => (
        <div key={p.id} className={`side-row group ${activeId === p.id ? 'is-active' : ''}`}>
          <button type="button" className="side-row-main" aria-pressed={activeId === p.id} title={p.name}
            onClick={() => setActiveId(activeId === p.id ? null : p.id)}>
            <span className="w-2 h-2 rounded-full shrink-0" style={{ background: p.color || 'var(--accent)' }} />
            <span className="truncate flex-1">{p.name}</span>
            <span className="text-[11px] tabular-nums side-row-count" style={{ color: 'var(--text-3)' }}>{p.chat_count}</span>
          </button>
          <Menu
            label={p.name}
            items={[
              { label: t('projects.settings'), icon: SlidersHorizontal, onSelect: () => setDrawer(p) },
              'divider',
              { label: t('common.delete'), icon: Trash2, danger: true, onSelect: () => askDelete(p) },
            ]}
            trigger={({ open, toggle, ref }) => (
              <button ref={ref} type="button" onClick={toggle} aria-haspopup="menu" aria-expanded={open}
                aria-label={t('chat.sidebar.more')} className={`side-row-more ${open ? 'is-open' : ''}`}>
                <MoreHorizontal size={15} />
              </button>
            )}
          />
        </div>
      ))}

      <ProjectDrawer
        project={drawer && (projects.find((p) => p.id === drawer.id) || drawer)}
        onClose={() => setDrawer(null)}
        activeChatId={activeChatId}
      />
    </div>
  )
}
