import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { motion, AnimatePresence } from 'framer-motion'
import {
  FolderPlus, Folder, ChevronDown, ChevronRight, Trash2, SlidersHorizontal,
  Check, X, Plus, FileText,
} from 'lucide-react'
import {
  listProjects, createProject, deleteProject, type ProjectOut,
} from '../../api/projects'
import { createChat } from '../../api/chats'
import { useUIStore } from '../../store/uiStore'
import { confirmDialog, toast } from '../ui/Feedback'
import ProjectDrawer from './ProjectDrawer'

export default function ProjectsPanel({ activeChatId }: { activeChatId?: string }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const activeProjectId = useUIStore((s) => s.activeProjectId)
  const setActiveProjectId = useUIStore((s) => s.setActiveProjectId)

  const [open, setOpen] = useState(true)
  const [creating, setCreating] = useState(false)
  const [newName, setNewName] = useState('')
  const [drawerProject, setDrawerProject] = useState<ProjectOut | null>(null)

  const { data: projects = [] } = useQuery<ProjectOut[]>({
    queryKey: ['projects'],
    queryFn: () => listProjects().then((r) => r.data),
  })

  const createMut = useMutation({
    mutationFn: (name: string) => createProject(name),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ['projects'] })
      setCreating(false)
      setNewName('')
      if (res.data?.id) {
        setActiveProjectId(res.data.id)
      }
    },
    onError: (e: any) => toast(e?.response?.data?.detail || 'Proje oluşturulamadı', 'error'),
  })

  const deleteMut = useMutation({
    mutationFn: (id: string) => deleteProject(id),
    onSuccess: (_, id) => {
      if (activeProjectId === id) setActiveProjectId(null)
      qc.invalidateQueries({ queryKey: ['projects'] })
      qc.invalidateQueries({ queryKey: ['chats'] })
      toast('Proje silindi', 'info')
    },
  })

  const newChatMut = useMutation({
    mutationFn: (projectId: string) => createChat('Yeni sohbet', undefined, projectId),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ['chats'] })
      qc.invalidateQueries({ queryKey: ['projects'] })
      navigate(`/chat/${res.data.id}`)
    },
    onError: (e: any) => toast(e?.response?.data?.detail || 'Sohbet oluşturulamadı', 'error'),
  })

  const activeProject = projects.find((p) => p.id === activeProjectId) || null
  const freshDrawerProject = drawerProject
    ? (projects.find((p) => p.id === drawerProject.id) || drawerProject)
    : null

  return (
    <div className="mx-2 mb-1">
      <div className="flex items-center gap-1 px-2 py-1 rounded-lg transition-colors hover:bg-[var(--surface-2)]">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="flex-1 flex items-center gap-1.5 py-0.5 text-xs font-medium text-left"
          style={{ color: 'var(--text-2)', background: 'none', border: 'none', cursor: 'pointer' }}
        >
          {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
          <Folder size={13} />
          <span className="flex-1 uppercase tracking-wider">Projeler</span>
          {projects.length > 0 && (
            <span className="text-[10px] font-mono" style={{ color: 'var(--text-3)' }}>
              {projects.length}
            </span>
          )}
        </button>
        <button
          type="button"
          onClick={() => { setCreating(true); setOpen(true) }}
          className="p-1 rounded hover:bg-[var(--surface-3)] transition-colors"
          style={{ color: 'var(--text-2)', background: 'none', border: 'none', cursor: 'pointer' }}
          title="Yeni proje"
        >
          <FolderPlus size={13} />
        </button>
      </div>

      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            className="overflow-hidden"
          >
            {creating && (
              <div className="flex items-center gap-1 px-2 py-1 mt-0.5">
                <input
                  autoFocus
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && newName.trim()) createMut.mutate(newName.trim())
                    if (e.key === 'Escape') { setCreating(false); setNewName('') }
                  }}
                  placeholder="Proje adı..."
                  className="flex-1 text-xs px-2 py-1 rounded-lg outline-none"
                  style={{ background: 'var(--surface-2)', color: 'var(--text)', border: '1px solid var(--accent)' }}
                />
                <button
                  type="button"
                  onClick={() => newName.trim() && createMut.mutate(newName.trim())}
                  className="p-1 rounded hover:bg-[var(--surface-2)]"
                  style={{ color: 'var(--accent)', background: 'none', border: 'none', cursor: 'pointer' }}
                >
                  <Check size={12} />
                </button>
                <button
                  type="button"
                  onClick={() => { setCreating(false); setNewName('') }}
                  className="p-1 rounded hover:bg-[var(--surface-2)]"
                  style={{ color: 'var(--text-3)', background: 'none', border: 'none', cursor: 'pointer' }}
                >
                  <X size={12} />
                </button>
              </div>
            )}

            {projects.length === 0 && !creating && (
              <p className="px-4 py-1 text-xs" style={{ color: 'var(--text-3)' }}>Henüz proje yok</p>
            )}

            {projects.map((p) => {
              const isSelected = activeProjectId === p.id
              const dotColor = p.color || 'var(--accent)'
              return (
                <div
                  key={p.id}
                  onClick={() => setActiveProjectId(isSelected ? null : p.id)}
                  className="group flex items-center gap-1.5 px-2 py-1.5 rounded-lg text-xs transition-colors cursor-pointer hover:bg-[var(--surface-2)]"
                  style={{
                    background: isSelected ? 'var(--accent-soft)' : 'transparent',
                    color: 'var(--text)',
                  }}
                >
                  <span
                    className="w-2 h-2 rounded-full shrink-0"
                    style={{ background: dotColor }}
                  />
                  <span className="flex-1 truncate font-medium">{p.name}</span>
                  {p.doc_count > 0 && (
                    <span
                      className="inline-flex items-center gap-0.5 text-[10px] font-mono"
                      style={{ color: 'var(--text-3)' }}
                      title={`${p.doc_count} belge`}
                    >
                      <FileText size={9} />{p.doc_count}
                    </span>
                  )}
                  <span className="text-[10px] font-mono" style={{ color: 'var(--text-3)' }}>
                    {p.chat_count}
                  </span>
                  <div className="flex items-center gap-0.5 opacity-100 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 transition-opacity">
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); setDrawerProject(p) }}
                      className="p-0.5 rounded hover:bg-[var(--surface-3)]"
                      style={{ color: 'var(--text-2)', background: 'none', border: 'none', cursor: 'pointer' }}
                      title="Proje ayarları, yönerge ve belgeler"
                    >
                      <SlidersHorizontal size={11} />
                    </button>
                    <button
                      type="button"
                      onClick={async (e) => {
                        e.stopPropagation()
                        const ok = await confirmDialog({
                          title: 'Projeyi sil',
                          message: `"${p.name}" projesi silinsin mi? (Sohbetler silinmez, yalnızca proje bağlantısı kalkar.)`,
                          confirmText: 'Sil',
                          danger: true,
                        })
                        if (ok) deleteMut.mutate(p.id)
                      }}
                      className="p-0.5 rounded hover:bg-[var(--surface-3)]"
                      style={{ color: 'var(--error)', background: 'none', border: 'none', cursor: 'pointer' }}
                      title="Projeyi sil"
                    >
                      <Trash2 size={11} />
                    </button>
                  </div>
                </div>
              )
            })}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Aktif proje filtresi şeridi */}
      {activeProject && (
        <div
          className="mt-1.5 px-2 py-1.5 rounded-lg flex items-center gap-1.5 text-[11px]"
          style={{
            background: 'var(--accent-soft)',
            border: '1px solid var(--border-strong)',
            color: 'var(--text)',
          }}
        >
          <span
            className="w-2 h-2 rounded-full shrink-0"
            style={{ background: activeProject.color || 'var(--accent)' }}
          />
          <span className="flex-1 truncate font-semibold">{activeProject.name}</span>
          <button
            type="button"
            onClick={() => newChatMut.mutate(activeProject.id)}
            disabled={newChatMut.isPending}
            className="p-0.5 rounded hover:bg-[var(--surface)]"
            style={{ color: 'var(--accent)', background: 'none', border: 'none', cursor: 'pointer' }}
            title="Bu projede yeni sohbet başlat"
          >
            <Plus size={13} />
          </button>
          <button
            type="button"
            onClick={() => setDrawerProject(activeProject)}
            className="p-0.5 rounded hover:bg-[var(--surface)]"
            style={{ color: 'var(--text-2)', background: 'none', border: 'none', cursor: 'pointer' }}
            title="Proje ayarları"
          >
            <SlidersHorizontal size={12} />
          </button>
          <button
            type="button"
            onClick={() => setActiveProjectId(null)}
            className="px-1 py-0.5 rounded text-[10px] font-mono hover:bg-[var(--surface)]"
            style={{ color: 'var(--text-2)', background: 'none', border: 'none', cursor: 'pointer' }}
            title="Proje filtresini kaldır"
          >
            Tümü
          </button>
        </div>
      )}

      <ProjectDrawer
        project={freshDrawerProject}
        onClose={() => setDrawerProject(null)}
        activeChatId={activeChatId}
      />
    </div>
  )
}
