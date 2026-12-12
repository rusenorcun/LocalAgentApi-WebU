import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Plus, Search, Pin, PinOff, Pencil, Trash2, Sparkles, Terminal, X, ArrowUpRight,
} from 'lucide-react'
import {
  listPrompts, createPrompt, updatePrompt, deletePrompt, markPromptUsed,
  type PromptTemplate,
} from '../../api/prompts'
import { patchChat } from '../../api/chats'
import { useUIStore } from '../../store/uiStore'
import { confirmDialog, toast } from '../ui/Feedback'

interface Props {
  chatId?: string
}

export default function PromptLibrary({ chatId }: Props) {
  const qc = useQueryClient()
  const setComposerInsert = useUIStore((s) => s.setComposerInsert)

  const [filter, setFilter] = useState<'all' | 'prompt' | 'persona'>('all')
  const [search, setSearch] = useState('')
  const [editing, setEditing] = useState<PromptTemplate | null>(null)
  const [creating, setCreating] = useState(false)

  const [title, setTitle] = useState('')
  const [shortcut, setShortcut] = useState('')
  const [category, setCategory] = useState('')
  const [content, setContent] = useState('')
  const [isSystem, setIsSystem] = useState(false)
  const [pinned, setPinned] = useState(false)

  const { data } = useQuery({
    queryKey: ['prompts'],
    queryFn: () => listPrompts().then((r) => r.data.prompts),
  })
  const prompts = data ?? []

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return prompts.filter((p) => {
      if (filter === 'prompt' && p.is_system) return false
      if (filter === 'persona' && !p.is_system) return false
      if (!q) return true
      return (
        p.title.toLowerCase().includes(q) ||
        p.content.toLowerCase().includes(q) ||
        (p.shortcut || '').toLowerCase().includes(q) ||
        (p.category || '').toLowerCase().includes(q)
      )
    })
  }, [prompts, filter, search])

  const resetForm = () => {
    setCreating(false)
    setEditing(null)
    setTitle('')
    setShortcut('')
    setCategory('')
    setContent('')
    setIsSystem(false)
    setPinned(false)
  }

  const startNew = () => {
    setEditing(null)
    setTitle('')
    setShortcut('')
    setCategory('')
    setContent('')
    setIsSystem(filter === 'persona')
    setPinned(false)
    setCreating(true)
  }

  const startEdit = (p: PromptTemplate) => {
    setCreating(false)
    setEditing(p)
    setTitle(p.title)
    setShortcut(p.shortcut || '')
    setCategory(p.category || '')
    setContent(p.content)
    setIsSystem(p.is_system)
    setPinned(p.pinned)
  }

  const saveMut = useMutation({
    mutationFn: async () => {
      const payload = {
        title: title.trim(),
        content: content.trim(),
        shortcut: shortcut.trim() || null,
        category: category.trim() || null,
        is_system: isSystem,
        pinned,
      }
      if (editing) return updatePrompt(editing.id, payload)
      return createPrompt(payload)
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['prompts'] })
      toast(editing ? 'İstem güncellendi' : 'İstem kaydedildi', 'success')
      resetForm()
    },
    onError: (e: any) => toast(e?.response?.data?.detail || 'İstem kaydedilemedi', 'error'),
  })

  const togglePinMut = useMutation({
    mutationFn: (p: PromptTemplate) => updatePrompt(p.id, { pinned: !p.pinned }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['prompts'] }),
  })

  const deleteMut = useMutation({
    mutationFn: (id: string) => deletePrompt(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['prompts'] })
      toast('İstem silindi', 'info')
    },
  })

  const handleUse = async (p: PromptTemplate) => {
    if (p.is_system) {
      if (!chatId) {
        toast('Persona uygulamak için bir sohbet açın', 'info')
        return
      }
      try {
        await patchChat(chatId, { system_prompt: p.content })
        await markPromptUsed(p.id).catch(() => {})
        qc.invalidateQueries({ queryKey: ['chat', chatId] })
        qc.invalidateQueries({ queryKey: ['prompts'] })
        toast(`"${p.title}" sohbet personası olarak uygulandı`, 'success')
      } catch (e: any) {
        toast(e?.response?.data?.detail || 'Persona uygulanamadı', 'error')
      }
      return
    }
    setComposerInsert(p.content)
    markPromptUsed(p.id).then(() => qc.invalidateQueries({ queryKey: ['prompts'] })).catch(() => {})
    toast('İstem kutuya aktarıldı', 'info', 2000)
  }

  const handleDelete = async (p: PromptTemplate) => {
    const ok = await confirmDialog({
      title: 'İstemi sil',
      message: `"${p.title}" silinsin mi?`,
      confirmText: 'Sil',
      danger: true,
    })
    if (ok) deleteMut.mutate(p.id)
  }

  const showForm = creating || !!editing

  return (
    <div className="p-4 flex flex-col gap-3">
      {/* Üst kontroller */}
      <div className="flex items-center gap-2">
        <div
          className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg flex-1"
          style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
        >
          <Search size={13} style={{ color: 'var(--text-3)' }} />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="İstem veya /kısayol ara…"
            className="flex-1 bg-transparent text-xs outline-none"
            style={{ color: 'var(--text)' }}
          />
          {search && (
            <button type="button" onClick={() => setSearch('')} style={{ color: 'var(--text-3)', background: 'none', border: 'none', cursor: 'pointer' }}>
              <X size={12} />
            </button>
          )}
        </div>
        <button
          type="button"
          onClick={showForm ? resetForm : startNew}
          className={showForm ? 'pm-btn-ghost px-2.5 py-1.5 text-xs' : 'pm-btn-primary px-2.5 py-1.5 text-xs'}
        >
          {showForm ? <X size={13} /> : <Plus size={13} />}
          <span>{showForm ? 'Vazgeç' : 'Yeni'}</span>
        </button>
      </div>

      {/* Filtre */}
      <div className="flex gap-1 p-1 rounded-lg" style={{ background: 'var(--surface-2)', border: '1px solid var(--border-2)' }}>
        {[
          { id: 'all' as const, label: 'Tümü' },
          { id: 'prompt' as const, label: 'İstemler' },
          { id: 'persona' as const, label: 'Personalar' },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setFilter(t.id)}
            className="flex-1 py-1 text-[11px] font-medium rounded-md transition-colors"
            style={{
              background: filter === t.id ? 'var(--accent)' : 'transparent',
              color: filter === t.id ? 'var(--accent-fg)' : 'var(--text-2)',
              border: 'none',
              cursor: 'pointer',
            }}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Oluştur / Düzenle Formu */}
      {showForm && (
        <div
          className="p-3 rounded-lg space-y-2.5"
          style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
        >
          <div className="pm-kicker">{editing ? 'İSTEMİ DÜZENLE' : 'YENİ İSTEM / PERSONA'}</div>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Başlık (örn. Kod İnceleme)"
            className="pm-input text-xs"
          />
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setIsSystem(false)}
              className="flex-1 py-1.5 px-2 rounded-lg text-[11px] font-medium flex items-center justify-center gap-1"
              style={{
                background: !isSystem ? 'var(--accent-soft)' : 'var(--surface)',
                color: !isSystem ? 'var(--accent)' : 'var(--text-2)',
                border: `1px solid ${!isSystem ? 'var(--accent)' : 'var(--border)'}`,
                cursor: 'pointer',
              }}
            >
              <Terminal size={12} /> İstem Şablonu
            </button>
            <button
              type="button"
              onClick={() => setIsSystem(true)}
              className="flex-1 py-1.5 px-2 rounded-lg text-[11px] font-medium flex items-center justify-center gap-1"
              style={{
                background: isSystem ? 'var(--accent-soft)' : 'var(--surface)',
                color: isSystem ? 'var(--accent)' : 'var(--text-2)',
                border: `1px solid ${isSystem ? 'var(--accent)' : 'var(--border)'}`,
                cursor: 'pointer',
              }}
            >
              <Sparkles size={12} /> Persona
            </button>
          </div>
          {!isSystem && (
            <div className="grid grid-cols-2 gap-2">
              <input
                value={shortcut}
                onChange={(e) => setShortcut(e.target.value)}
                placeholder="/kısayol (örn. mail)"
                className="pm-input text-xs font-mono"
              />
              <input
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                placeholder="Kategori (isteğe bağlı)"
                className="pm-input text-xs"
              />
            </div>
          )}
          <textarea
            value={content}
            onChange={(e) => setContent(e.target.value)}
            rows={4}
            placeholder={
              isSystem
                ? 'Modelin rolü ve davranış kuralları…'
                : 'İstem metni… ({input} yazarsan /kısayol sonrası metin oraya yerleşir)'
            }
            className="pm-input text-xs resize-y leading-relaxed"
          />
          <div className="flex items-center justify-between">
            <label className="flex items-center gap-1.5 text-xs cursor-pointer" style={{ color: 'var(--text-2)' }}>
              <input type="checkbox" checked={pinned} onChange={(e) => setPinned(e.target.checked)} />
              Sabitle
            </label>
            <button
              type="button"
              disabled={!title.trim() || !content.trim() || saveMut.isPending}
              onClick={() => saveMut.mutate()}
              className="pm-btn-primary px-3 py-1.5 text-xs"
            >
              {saveMut.isPending ? 'Kaydediliyor…' : 'Kaydet'}
            </button>
          </div>
        </div>
      )}

      {/* Liste */}
      <div className="space-y-2">
        {filtered.length === 0 && !showForm && (
          <p className="text-xs text-center py-6" style={{ color: 'var(--text-3)' }}>
            {prompts.length === 0
              ? 'Henüz kayıtlı istem yok. Sık kullandığın istemleri ve personaları buraya ekleyebilirsin.'
              : 'Eşleşen istem bulunamadı.'}
          </p>
        )}
        {filtered.map((p) => (
          <div
            key={p.id}
            className="group p-2.5 rounded-lg transition-colors hover:border-[var(--border-strong)]"
            style={{ background: 'var(--surface-2)', border: '1px solid var(--border-2)' }}
          >
            <div className="flex items-start gap-2">
              <button
                type="button"
                onClick={() => handleUse(p)}
                className="flex-1 text-left min-w-0"
                style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 0 }}
                title={p.is_system ? 'Sohbet personası olarak uygula' : 'Mesaj kutusuna aktar'}
              >
                <div className="flex items-center gap-1.5 flex-wrap">
                  {p.pinned && <Pin size={11} style={{ color: 'var(--accent)' }} />}
                  <span className="text-xs font-semibold truncate" style={{ color: 'var(--text)' }}>
                    {p.title}
                  </span>
                  {p.shortcut && (
                    <span
                      className="text-[10px] font-mono px-1.5 py-0.5 rounded"
                      style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                    >
                      /{p.shortcut}
                    </span>
                  )}
                  {p.is_system && (
                    <span
                      className="text-[10px] font-mono px-1.5 py-0.5 rounded"
                      style={{ background: 'var(--surface)', color: 'var(--text-3)', border: '1px solid var(--border)' }}
                    >
                      persona
                    </span>
                  )}
                </div>
                <p className="text-[11px] line-clamp-2 mt-1 mb-0 leading-snug" style={{ color: 'var(--text-3)' }}>
                  {p.content}
                </p>
              </button>
              <div className="flex items-center gap-0.5 shrink-0 opacity-100 md:opacity-0 md:group-hover:opacity-100 transition-opacity">
                <button
                  type="button"
                  onClick={() => handleUse(p)}
                  className="p-1 rounded hover:bg-[var(--surface-3)]"
                  style={{ background: 'none', border: 'none', color: 'var(--accent)', cursor: 'pointer' }}
                  title={p.is_system ? 'Uygula' : 'Kullan'}
                >
                  <ArrowUpRight size={13} />
                </button>
                <button
                  type="button"
                  onClick={() => togglePinMut.mutate(p)}
                  className="p-1 rounded hover:bg-[var(--surface-3)]"
                  style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
                  title={p.pinned ? 'Sabitlemeyi kaldır' : 'Sabitle'}
                >
                  {p.pinned ? <PinOff size={12} /> : <Pin size={12} />}
                </button>
                <button
                  type="button"
                  onClick={() => startEdit(p)}
                  className="p-1 rounded hover:bg-[var(--surface-3)]"
                  style={{ background: 'none', border: 'none', color: 'var(--text-2)', cursor: 'pointer' }}
                  title="Düzenle"
                >
                  <Pencil size={12} />
                </button>
                <button
                  type="button"
                  onClick={() => handleDelete(p)}
                  className="p-1 rounded hover:bg-[var(--surface-3)]"
                  style={{ background: 'none', border: 'none', color: 'var(--error)', cursor: 'pointer' }}
                  title="Sil"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
