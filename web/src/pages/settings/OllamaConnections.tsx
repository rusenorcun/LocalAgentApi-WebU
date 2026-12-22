import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { MoreHorizontal, Pencil, Plus, Trash2, Zap } from 'lucide-react'
import {
  createOllamaConnection, deleteOllamaConnection, listOllamaConnections, testOllamaConnection, updateOllamaConnection,
  type OllamaConnection, type OllamaConnectionCreate, type OllamaConnectionUpdate,
} from '../../api/ollamaConnections'
import { useSession } from '../../hooks/useSession'
import { errorText } from '../../lib/errors'
import { confirmDialog, toast } from '../../components/ui/Feedback'
import { Badge, Empty, Menu, Notice, Row, Section, Toggle } from '../../components/ui/kit'

/** Yerel ve uzak Ollama sunucuları. Ekleme ve düzenleme yalnız yöneticide. */
export default function OllamaConnections() {
  const { can } = useSession()
  const isAdmin = can('admin')
  const [formOpen, setFormOpen] = useState(false)
  const qc = useQueryClient()
  const [form, setForm] = useState<Partial<OllamaConnectionCreate>>({ enabled: true })
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editingLocal, setEditingLocal] = useState(false)
  const [ctxText, setCtxText] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  const [testingId, setTestingId] = useState<string | null>(null)

  const q = useQuery({
    queryKey: ['ollama-connections'],
    queryFn: listOllamaConnections,
    refetchInterval: 30000,
  })

  const conns = q.data ?? []
  const invalidate = () => qc.invalidateQueries({ queryKey: ['ollama-connections'] })

  const startEdit = (c: OllamaConnection) => {
    setFormOpen(true)
    setEditingId(c.id)
    setEditingLocal(c.is_local)
    setCtxText(c.num_ctx == null ? '' : String(c.num_ctx))
    setForm({
      name: c.name,
      base_url: c.base_url,
      api_key: '',
      is_default: c.is_default,
      enabled: c.enabled,
      notes: c.notes ?? '',
    })
    setFormError(null)
  }

  const resetForm = () => {
    setFormOpen(false)
    setEditingId(null)
    setEditingLocal(false)
    setCtxText('')
    setForm({ enabled: true })
    setFormError(null)
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setFormError(null)
    let numCtx: number | null = null
    if (ctxText.trim()) {
      numCtx = parseInt(ctxText.trim(), 10)
      if (!Number.isFinite(numCtx) || numCtx < 0 || numCtx > 262144) {
        setFormError('Bağlam penceresi 0 ile 262144 arasında olmalı (boş = global ayar).')
        return
      }
    }
    try {
      if (editingLocal && editingId) {
        await updateOllamaConnection(editingId, {
          is_default: !!form.is_default,
          enabled: form.enabled !== false,
          num_ctx: numCtx,
        })
        toast('Bağlantı güncellendi', 'success')
        resetForm()
        invalidate()
        return
      }
      if (!form.name?.trim() || !form.base_url?.trim()) {
        setFormError('İsim ve URL gerekli.')
        return
      }
      if (!editingId && !form.api_key?.trim()) {
        setFormError('API anahtarı zorunludur; anahtar olmadan Ollama bağlantısı başlamaz.')
        return
      }
      if (editingId) {
        const body: OllamaConnectionUpdate = {
          name: form.name.trim(),
          base_url: form.base_url.trim(),
          is_default: !!form.is_default,
          enabled: form.enabled !== false,
          notes: form.notes?.trim() ?? '',
          num_ctx: numCtx,
        }
        if (form.api_key?.trim()) body.api_key = form.api_key.trim()
        await updateOllamaConnection(editingId, body)
        toast('Bağlantı güncellendi', 'success')
      } else {
        const body: OllamaConnectionCreate = {
          name: form.name.trim(),
          base_url: form.base_url.trim(),
          api_key: form.api_key!.trim(),
          is_default: !!form.is_default,
          enabled: form.enabled !== false,
          notes: form.notes?.trim() || undefined,
          num_ctx: numCtx,
        }
        await createOllamaConnection(body)
        toast('Bağlantı eklendi', 'success')
      }
      resetForm()
      invalidate()
    } catch (err) {
      setFormError(errorText(err, 'Kaydedilemedi.'))
    }
  }

  const remove = async (id: string) => {
    const ok = await confirmDialog({
      title: 'Bağlantıyı sil',
      message: 'Bu Ollama bağlantısını silmek istediğinize emin misiniz?',
      confirmText: 'Sil',
      danger: true,
    })
    if (!ok) return
    try {
      await deleteOllamaConnection(id)
      toast('Bağlantı silindi', 'info')
      invalidate()
    } catch (err) {
      toast(errorText(err, 'Bağlantı silinemedi'), 'error')
    }
  }

  const test = async (id: string) => {
    setTestingId(id)
    try {
      const r = await testOllamaConnection(id)
      if (r.ok) {
        toast(`${r.count} model bulundu.`, 'success')
      } else {
        toast(`Bağlantı hatası: ${r.error}`, 'error')
      }
      invalidate()
    } catch {
      toast('Test isteği başarısız oldu.', 'error')
    } finally {
      setTestingId(null)
    }
  }

  const text = (key: 'name' | 'base_url' | 'api_key' | 'notes', label: string, placeholder = '', desc?: string) => (
    <Row label={<label htmlFor={`oc-${key}`}>{label}</label>} desc={desc}>
      <input id={`oc-${key}`} type={key === 'api_key' ? 'password' : 'text'} autoComplete="off" value={form[key] ?? ''}
        placeholder={placeholder} onChange={(e) => setForm({ ...form, [key]: e.target.value })} className="pm-input text-sm sm:w-72" />
    </Row>
  )

  return (
    <>
      <Section
        flush
        title="Ollama sunucuları"
        desc="Yerel sunucu ve eklenen uzak sunucular. Uzak sunucular güvenli vekil adresinden geçer."
        action={isAdmin && !formOpen && (
          <button type="button" className="pm-btn-ghost px-3 py-1.5 text-[13px]" onClick={() => { resetForm(); setFormOpen(true) }}>
            <Plus size={14} /> Ekle
          </button>
        )}
      >
        {conns.length === 0 && !q.isLoading && <Empty>Henüz bağlantı yok.</Empty>}
        {conns.map((c) => (
          <div key={c.id} className="kit-row flex items-center gap-3 px-4 py-3">
            <div className="flex-1 min-w-0">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-sm font-medium" style={{ color: 'var(--text)' }}>{c.name}</span>
                {c.is_default && <Badge tone="accent">Varsayılan</Badge>}
                {!c.enabled && <Badge tone="warning">Kapalı</Badge>}
                {!c.is_local && !c.is_https && <Badge tone="warning">Şifresiz (http)</Badge>}
              </div>
              <div className="text-xs mt-0.5 break-all" style={{ color: 'var(--text-3)' }}>{c.is_local ? c.base_url : c.proxy_url}</div>
              <div className="text-xs mt-0.5" style={{ color: 'var(--text-3)' }}>
                Bağlam: {c.effective_num_ctx > 0 ? c.effective_num_ctx.toLocaleString('tr') : 'otomatik'}
                {c.models.length > 0 && <span title={c.models.join('\n')}> · {c.models.length} model</span>}
                {c.last_seen_ok && ` · son bağlantı ${new Date(c.last_seen_ok).toLocaleString('tr')}`}
              </div>
            </div>
            {isAdmin && (
              <Menu
                label={c.name}
                items={[
                  !c.is_local && { label: testingId === c.id ? 'Sınanıyor…' : 'Bağlantıyı sına', icon: Zap, disabled: testingId === c.id, onSelect: () => test(c.id) },
                  { label: 'Düzenle', icon: Pencil, onSelect: () => startEdit(c) },
                  !c.is_local && { label: 'Sil', icon: Trash2, danger: true, onSelect: () => remove(c.id) },
                ]}
                trigger={({ open, toggle, ref }) => (
                  <button ref={ref} type="button" onClick={toggle} aria-haspopup="menu" aria-expanded={open} aria-label={`${c.name} işlemleri`} className="row-more">
                    <MoreHorizontal size={17} />
                  </button>
                )}
              />
            )}
          </div>
        ))}
      </Section>

      {isAdmin && formOpen && (
        <form onSubmit={submit}>
          <Section title={editingId ? `${form.name} düzenleniyor` : 'Yeni Ollama sunucusu'}>
            {!editingLocal && (
              <>
                {text('name', 'Ad')}
                {text('base_url', 'Adres', 'https://ollama.ornek.com')}
                {text('api_key', 'API anahtarı', '', editingId ? 'Boş bırakılırsa değişmez' : 'Uzak sunucular için zorunlu')}
                {text('notes', 'Not')}
              </>
            )}
            <Row label={<label htmlFor="oc-ctx">Bağlam penceresi (token)</label>} desc="Boş: sunucu ayarı geçerli · 0: modele göre otomatik">
              <input id="oc-ctx" inputMode="numeric" list="oc-ctx-options" value={ctxText} className="pm-input text-sm tabular-nums sm:w-40"
                onChange={(e) => setCtxText(e.target.value.replace(/[^0-9]/g, ''))} />
              <datalist id="oc-ctx-options">{[8192, 16384, 32768, 65536, 131072].map((v) => <option key={v} value={v} />)}</datalist>
            </Row>
            <Row label="Varsayılan sunucu">
              <Toggle label="Varsayılan sunucu" checked={!!form.is_default} onChange={(v) => setForm({ ...form, is_default: v })} />
            </Row>
            <Row label="Açık">
              <Toggle label="Açık" checked={form.enabled !== false} onChange={(v) => setForm({ ...form, enabled: v })} />
            </Row>
            {formError && <div className="py-2"><Notice tone="error">{formError}</Notice></div>}
            <div className="kit-row flex justify-end gap-2 py-3">
              <button type="button" onClick={resetForm} className="pm-btn-ghost px-3.5 py-1.5 text-[13px]">Vazgeç</button>
              <button type="submit" className="pm-btn-primary px-4 py-1.5 text-[13px]">Kaydet</button>
            </div>
          </Section>
        </form>
      )}
    </>
  )
}
