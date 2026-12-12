import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  X, Save, Folder, FileText, Upload, Plus, Trash2, MessageSquare, Unlink, Check, Loader2,
} from 'lucide-react'
import {
  listProjectDocs, listProjectChats, updateProject, addDocToProject,
  removeDocFromProject, removeChatFromProject, type ProjectOut,
} from '../../api/projects'
import { createChat } from '../../api/chats'
import { listDocuments, uploadDocument } from '../../api/rag'
import { useUIStore } from '../../store/uiStore'
import { lockBodyScroll } from '../../lib/scrollLock'
import { toast } from '../ui/Feedback'

const COLOR_SWATCHES = [
  { id: '#4f8ef7', label: 'Mavi' },
  { id: '#10b981', label: 'Yeşil' },
  { id: '#f59e0b', label: 'Amber' },
  { id: '#8b5cf6', label: 'Mor' },
  { id: '#ec4899', label: 'Pembe' },
  { id: '#64748b', label: 'Gri' },
]

interface Props {
  project: ProjectOut | null
  onClose: () => void
  activeChatId?: string
}

export default function ProjectDrawer({ project, onClose, activeChatId }: Props) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const fileRef = useRef<HTMLInputElement>(null)
  const setActiveProjectId = useUIStore((s) => s.setActiveProjectId)

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [systemPrompt, setSystemPrompt] = useState('')
  const [color, setColor] = useState<string | null>(null)
  const [selectedDocId, setSelectedDocId] = useState<string>('')

  useEffect(() => {
    if (!project) return
    setName(project.name || '')
    setDescription(project.description || '')
    setSystemPrompt(project.system_prompt || '')
    setColor(project.color || '#4f8ef7')
    setSelectedDocId('')
  }, [project])

  useEffect(() => {
    if (!project) return
    const release = lockBodyScroll()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      release()
      window.removeEventListener('keydown', onKey)
    }
  }, [project, onClose])

  const docsQ = useQuery({
    queryKey: ['project', project?.id, 'docs'],
    queryFn: () => listProjectDocs(project!.id).then((r) => r.data),
    enabled: !!project,
    refetchInterval: (query: any) => {
      const items: any[] = query.state?.data ?? []
      return items.some((d: any) => String(d.status).startsWith('processing')) ? 2500 : false
    },
  })

  const chatsQ = useQuery({
    queryKey: ['project', project?.id, 'chats'],
    queryFn: () => listProjectChats(project!.id).then((r) => r.data),
    enabled: !!project,
  })

  const allDocsQ = useQuery({
    queryKey: ['rag', 'documents'],
    queryFn: () => listDocuments().then((r) => r.data),
    enabled: !!project,
  })

  const saveMut = useMutation({
    mutationFn: () =>
      updateProject(project!.id, {
        name: name.trim() || project!.name,
        description,
        system_prompt: systemPrompt,
        color,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['projects'] })
      if (activeChatId) qc.invalidateQueries({ queryKey: ['chat', activeChatId] })
      toast('Proje ayarları kaydedildi', 'success')
    },
    onError: (e: any) => toast(e?.response?.data?.detail || 'Proje güncellenemedi', 'error'),
  })

  const attachDocMut = useMutation({
    mutationFn: (docId: number) => addDocToProject(project!.id, docId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['project', project!.id, 'docs'] })
      qc.invalidateQueries({ queryKey: ['projects'] })
      setSelectedDocId('')
      toast('Belge projeye bağlandı', 'success')
    },
    onError: (e: any) => toast(e?.response?.data?.detail || 'Belge bağlanamadı', 'error'),
  })

  const detachDocMut = useMutation({
    mutationFn: (docId: number) => removeDocFromProject(project!.id, docId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['project', project!.id, 'docs'] })
      qc.invalidateQueries({ queryKey: ['projects'] })
      toast('Belge projeden ayrıldı', 'info')
    },
  })

  const uploadAndAttachMut = useMutation({
    mutationFn: async (file: File) => {
      const up = await uploadDocument(file, activeChatId)
      const docId = up.data?.id
      if (docId) await addDocToProject(project!.id, docId)
      return up.data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['project', project!.id, 'docs'] })
      qc.invalidateQueries({ queryKey: ['rag', 'documents'] })
      qc.invalidateQueries({ queryKey: ['projects'] })
      toast('Belge yüklendi ve projeye eklendi', 'success')
    },
    onError: (e: any) => toast(e?.response?.data?.detail || 'Belge yüklenemedi', 'error'),
  })

  const unlinkChatMut = useMutation({
    mutationFn: (cid: string) => removeChatFromProject(project!.id, cid),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['project', project!.id, 'chats'] })
      qc.invalidateQueries({ queryKey: ['projects'] })
      qc.invalidateQueries({ queryKey: ['chats'] })
      if (activeChatId) qc.invalidateQueries({ queryKey: ['chat', activeChatId] })
    },
  })

  const newChatInProjectMut = useMutation({
    mutationFn: () => createChat('Yeni sohbet', undefined, project!.id),
    onSuccess: (res) => {
      setActiveProjectId(project!.id)
      qc.invalidateQueries({ queryKey: ['chats'] })
      qc.invalidateQueries({ queryKey: ['projects'] })
      qc.invalidateQueries({ queryKey: ['project', project!.id, 'chats'] })
      onClose()
      navigate(`/chat/${res.data.id}`)
    },
    onError: (e: any) => toast(e?.response?.data?.detail || 'Sohbet oluşturulamadı', 'error'),
  })

  if (!project) return null

  const linkedDocs = docsQ.data ?? []
  const linkedDocIds = new Set(linkedDocs.map((d) => d.id))
  const availableDocs: any[] = (allDocsQ.data?.documents ?? []).filter((d: any) => !linkedDocIds.has(d.id))
  const linkedChats = chatsQ.data ?? []

  return createPortal(
    <div
      className="fixed inset-0 z-[120] flex items-center justify-center p-2 sm:p-4"
      style={{ background: 'var(--scrim)' }}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        className="pm-card w-full max-w-2xl max-h-[92dvh] flex flex-col overflow-hidden anim-fade-up"
        style={{ boxShadow: 'var(--shadow-xl)' }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div
          className="flex items-center justify-between gap-2 px-4 sm:px-5 py-3 shrink-0"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <span
              className="w-3 h-3 rounded-full shrink-0"
              style={{ background: color || 'var(--accent)' }}
            />
            <Folder size={16} className="shrink-0" style={{ color: color || 'var(--accent)' }} />
            <div className="min-w-0">
              <div className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>Proje Çalışma Alanı</div>
              <h2 className="text-base font-semibold m-0 truncate" style={{ color: 'var(--text)' }}>
                {project.name}
              </h2>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => newChatInProjectMut.mutate()}
              disabled={newChatInProjectMut.isPending}
              className="pm-btn-primary px-3 py-1.5 text-xs"
            >
              <Plus size={13} />
              <span className="hidden sm:inline">Yeni Sohbet</span>
              <span className="sm:hidden">Yeni</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
              style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
            >
              <X size={16} />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {/* Kimlik & Renk */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-medium block mb-1" style={{ color: 'var(--text-2)' }}>Proje Adı</label>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="pm-input text-sm"
                placeholder="Proje adı"
              />
            </div>
            <div>
              <label className="text-xs font-medium block mb-1" style={{ color: 'var(--text-2)' }}>Renk Etiketi</label>
              <div className="flex items-center gap-2 h-[38px]">
                {COLOR_SWATCHES.map((s) => {
                  const active = (color || '#4f8ef7') === s.id
                  return (
                    <button
                      key={s.id}
                      type="button"
                      title={s.label}
                      onClick={() => setColor(s.id)}
                      className="w-6 h-6 rounded-full flex items-center justify-center transition-transform hover:scale-110"
                      style={{
                        background: s.id,
                        border: active ? '2px solid var(--text)' : '2px solid transparent',
                        cursor: 'pointer',
                      }}
                    >
                      {active && <Check size={12} color="#faf8f3" />}
                    </button>
                  )
                })}
              </div>
            </div>
          </div>

          <div>
            <label className="text-xs font-medium block mb-1" style={{ color: 'var(--text-2)' }}>Açıklama</label>
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="pm-input text-xs"
              placeholder="Bu proje ne hakkında? (isteğe bağlı)"
            />
          </div>

          {/* Proje Yönergesi */}
          <div>
            <div className="flex flex-wrap items-center justify-between gap-1 mb-1">
              <label className="text-xs font-medium" style={{ color: 'var(--text-2)' }}>Proje Yönergesi (Sistem Talimatı)</label>
              <span className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                Bu projedeki tüm sohbetlere otomatik eklenir
              </span>
            </div>
            <textarea
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
              rows={4}
              className="pm-input text-xs leading-relaxed resize-y"
              placeholder="Örn: Bu projede Python 3.12 ve FastAPI kullanıyoruz. Yanıtları kısa, doğrudan ve kod örnekli ver."
            />
            <div className="flex justify-end mt-2">
              <button
                type="button"
                onClick={() => saveMut.mutate()}
                disabled={saveMut.isPending}
                className="pm-btn-primary px-3.5 py-1.5 text-xs"
              >
                <Save size={13} /> {saveMut.isPending ? 'Kaydediliyor…' : 'Proje Ayarlarını Kaydet'}
              </button>
            </div>
          </div>

          {/* Proje Belgeleri (RAG) */}
          <div className="pt-4" style={{ borderTop: '1px solid var(--border)' }}>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
              <div>
                <div className="text-xs font-medium" style={{ color: 'var(--text-2)' }}>Proje Belgeleri (RAG)</div>
                <p className="text-[11px] m-0 mt-0.5" style={{ color: 'var(--text-3)' }}>
                  Bağlanan belgeler bu projedeki sohbetlerde otomatik taranır.
                </p>
              </div>
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                disabled={uploadAndAttachMut.isPending}
                className="pm-btn-ghost px-2.5 py-1.5 text-xs"
              >
                {uploadAndAttachMut.isPending ? <Loader2 size={13} className="animate-spin" /> : <Upload size={13} />}
                Dosya Yükle & Bağla
              </button>
              <input
                ref={fileRef}
                type="file"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0]
                  e.target.value = ''
                  if (f) uploadAndAttachMut.mutate(f)
                }}
              />
            </div>

            {availableDocs.length > 0 && (
              <div className="flex gap-2 mb-2.5">
                <select
                  value={selectedDocId}
                  onChange={(e) => setSelectedDocId(e.target.value)}
                  className="pm-input text-xs flex-1 min-w-0"
                >
                  <option value="">Bilgi tabanından mevcut belge seç…</option>
                  {availableDocs.map((d: any) => (
                    <option key={d.id} value={d.id}>{d.name}</option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={!selectedDocId || attachDocMut.isPending}
                  onClick={() => selectedDocId && attachDocMut.mutate(Number(selectedDocId))}
                  className="pm-btn-ghost px-3 py-1.5 text-xs shrink-0"
                >
                  Bağla
                </button>
              </div>
            )}

            <div className="space-y-1.5">
              {linkedDocs.length === 0 && (
                <p className="text-xs py-2" style={{ color: 'var(--text-3)' }}>
                  Bu projeye bağlı belge yok.
                </p>
              )}
              {linkedDocs.map((d) => (
                <div
                  key={d.id}
                  className="flex items-center gap-2 px-3 py-2 rounded-lg text-xs"
                  style={{ background: 'var(--surface-2)', border: '1px solid var(--border-2)' }}
                >
                  <FileText size={13} style={{ color: 'var(--accent)' }} />
                  <span className="flex-1 truncate" style={{ color: 'var(--text)' }}>{d.name}</span>
                  <span className="font-mono text-[10px]" style={{ color: 'var(--text-3)' }}>
                    {d.status}
                  </span>
                  <button
                    type="button"
                    onClick={() => detachDocMut.mutate(d.id)}
                    className="p-1 rounded hover:bg-[var(--surface-3)]"
                    style={{ background: 'none', border: 'none', color: 'var(--error)', cursor: 'pointer' }}
                    title="Projeden çıkar"
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              ))}
            </div>
          </div>

          {/* Proje Sohbetleri */}
          <div className="pt-4" style={{ borderTop: '1px solid var(--border)' }}>
            <div className="text-xs font-medium mb-2" style={{ color: 'var(--text-2)' }}>Proje Sohbetleri ({linkedChats.length})</div>
            <div className="space-y-1.5">
              {linkedChats.length === 0 && (
                <p className="text-xs py-2" style={{ color: 'var(--text-3)' }}>
                  Henüz sohbet eklenmemiş.
                </p>
              )}
              {linkedChats.map((c) => (
                <div
                  key={c.id}
                  className="flex items-center gap-2 px-3 py-2 rounded-lg text-xs hover:bg-[var(--surface-2)] transition-colors"
                  style={{ border: '1px solid var(--border-2)' }}
                >
                  <MessageSquare size={13} style={{ color: 'var(--text-3)' }} />
                  <button
                    type="button"
                    onClick={() => { onClose(); navigate(`/chat/${c.id}`) }}
                    className="flex-1 text-left truncate font-medium"
                    style={{ background: 'none', border: 'none', color: 'var(--text)', cursor: 'pointer' }}
                  >
                    {c.title}
                  </button>
                  <button
                    type="button"
                    onClick={() => unlinkChatMut.mutate(c.id)}
                    className="p-1 rounded hover:bg-[var(--surface-3)]"
                    style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
                    title="Projeden ayır"
                  >
                    <Unlink size={12} />
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  )
}
