import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { KeyRound, Copy, Check, Trash2, RotateCcw, Plus, Edit2, Globe, RefreshCw, Server } from 'lucide-react'
import {
  listApiKeys,
  createApiKey,
  updateApiKey,
  deleteApiKey,
  type ApiKey,
} from '../../api/apiKeys'
import {
  listOllamaConnections,
  createOllamaConnection,
  updateOllamaConnection,
  deleteOllamaConnection,
  testOllamaConnection,
  type OllamaConnection,
  type OllamaConnectionCreate,
  type OllamaConnectionUpdate,
} from '../../api/ollamaConnections'
import { useAuthStore } from '../../store/authStore'
import { confirmDialog, toast } from '../../components/ui/Feedback'

export default function ApiKeysPage() {
  const qc = useQueryClient()
  const [newName, setNewName] = useState('')
  const [newScopes, setNewScopes] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [justCreated, setJustCreated] = useState<ApiKey | null>(null)
  const [copiedId, setCopiedId] = useState<number | null>(null)

  const q = useQuery({ queryKey: ['api-keys'], queryFn: listApiKeys })
  const keys = q.data ?? []

  const invalidate = () => qc.invalidateQueries({ queryKey: ['api-keys'] })

  const create = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!newName.trim()) {
      setError('Anahtar adı gerekli.')
      return
    }
    try {
      const created = await createApiKey({ name: newName.trim(), scopes: newScopes.trim() })
      setNewName('')
      setNewScopes('')
      if (created.key) {
        setJustCreated(created)
      }
      toast('API anahtarı oluşturuldu', 'success')
      invalidate()
    } catch (err: any) {
      const detail = err?.response?.data?.detail
      const msg = typeof detail === 'string' ? detail : 'Anahtar oluşturulamadı.'
      setError(msg)
      toast(msg, 'error')
    }
  }

  const revoke = async (id: number, revoked: boolean) => {
    try {
      await updateApiKey(id, { revoked })
      toast(revoked ? 'Anahtar askıya alındı' : 'Anahtar aktifleştirildi', 'info')
      invalidate()
    } catch (err: any) {
      toast(err?.response?.data?.detail || 'Anahtar güncellenemedi', 'error')
    }
  }

  const remove = async (id: number) => {
    const ok = await confirmDialog({
      title: 'API anahtarını sil',
      message: 'Bu API anahtarını kalıcı olarak silmek istediğinize emin misiniz?',
      confirmText: 'Sil',
      danger: true,
    })
    if (!ok) return
    try {
      await deleteApiKey(id)
      toast('API anahtarı silindi', 'info')
      invalidate()
    } catch (err: any) {
      toast(err?.response?.data?.detail || 'Anahtar silinemedi', 'error')
    }
  }

  const copyKey = async (text: string, id: number) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopiedId(id)
      toast('Anahtar kopyalandı', 'success', 2000)
      setTimeout(() => setCopiedId((c) => (c === id ? null : c)), 1600)
    } catch {
      toast('Panoya kopyalanamadı', 'error')
    }
  }

  return (
    <div className="w-full anim-fade-up">
      <OllamaConnectionsCard />

      <Card className="mt-4">
        <div className="flex items-center gap-3 mb-4">
          <div className="w-10 h-10 rounded-xl grid place-items-center shrink-0" style={{ background: 'var(--accent-soft)' }}>
            <KeyRound size={20} style={{ color: 'var(--accent)' }} />
          </div>
          <div>
            <div className="text-[16px] font-semibold" style={{ color: 'var(--text)' }}>
              API anahtarları
            </div>
            <div className="text-xs" style={{ color: 'var(--text-3)' }}>
              Programatik erişim için kişisel anahtarlarını yönet. Aider, MCP istemcileri veya özel betiklerde kullanılabilir.
            </div>
          </div>
        </div>

        <form
          onSubmit={create}
          className="p-3 rounded-[10px] mb-4"
          style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}
        >
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 mb-2.5">
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Anahtar adı (örn. linux-mint-aider)"
              className="pm-input sm:col-span-1 text-[13px]"
            />
            <input
              value={newScopes}
              onChange={(e) => setNewScopes(e.target.value)}
              placeholder="Kapsam: boş=tam, images, images:file, images:inline (virgülle)"
              className="pm-input sm:col-span-2 text-[13px]"
            />
          </div>
          {error && (
            <p className="text-[12px] mb-2" style={{ color: 'var(--error)' }}>
              {error}
            </p>
          )}
          <button
            type="submit"
            className="pm-btn-ghost rounded-full px-4 py-2 text-[12.5px]"
            style={{ borderColor: 'var(--accent)', color: 'var(--accent)' }}
          >
            <Plus size={14} /> Yeni anahtar oluştur
          </button>
        </form>

        <div className="flex flex-col">
          {keys.map((k, i) => (
            <div key={k.id} className="py-3" style={{ borderTop: i > 0 ? '1px solid var(--border-2)' : undefined }}>
              <div className="flex items-center justify-between gap-2 mb-1">
                <div className="flex items-center gap-2 min-w-0 flex-wrap">
                  <div className="text-[13.5px] font-medium" style={{ color: 'var(--text)' }}>
                    {k.name}
                  </div>
                  {k.revoked ? <Badge tone="warn">askıya alındı</Badge> : <Badge tone="good">aktif</Badge>}
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    onClick={() => revoke(k.id, !k.revoked)}
                    title={k.revoked ? 'Aktif et' : 'Askıya al'}
                    className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
                    style={{ border: 'none', background: 'transparent', color: 'var(--text-2)', cursor: 'pointer' }}
                  >
                    <RotateCcw size={14} />
                  </button>
                  <button
                    type="button"
                    onClick={() => remove(k.id)}
                    title="Sil"
                    className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
                    style={{ border: 'none', background: 'transparent', color: 'var(--error)', cursor: 'pointer' }}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
              <div className="text-[11px] mb-2" style={{ color: 'var(--text-3)' }}>
                Kapsam: <span style={{ color: 'var(--text-2)' }}>{k.scopes || 'tam erişim'}</span> · Oluşturulma:{' '}
                {new Date(k.created_at).toLocaleString()}
                {k.last_used_at && <> · Son kullanım: {new Date(k.last_used_at).toLocaleString()}</>}
              </div>
              {justCreated && justCreated.id === k.id && justCreated.key && (
                <div
                  className="p-2.5 rounded-lg mb-2"
                  style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}
                >
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[11px] font-medium" style={{ color: 'var(--success)' }}>
                      Anahtarı şimdi kopyala — bir daha gösterilmeyecek
                    </span>
                    <button
                      type="button"
                      onClick={() => copyKey(justCreated.key!, k.id)}
                      style={{
                        border: 'none',
                        background: 'none',
                        color: copiedId === k.id ? 'var(--success)' : 'var(--text-3)',
                        cursor: 'pointer',
                      }}
                    >
                      {copiedId === k.id ? <Check size={14} /> : <Copy size={14} />}
                    </button>
                  </div>
                  <code
                    className="block text-[11px] break-all"
                    style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-2)' }}
                  >
                    {justCreated.key}
                  </code>
                  <button
                    type="button"
                    onClick={() => setJustCreated(null)}
                    className="text-[11px] mt-1.5"
                    style={{ border: 'none', background: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
                  >
                    Gizle
                  </button>
                </div>
              )}
            </div>
          ))}
          {keys.length === 0 && !q.isLoading && (
            <div className="text-[12.5px] py-6 text-center" style={{ color: 'var(--text-3)' }}>
              Henüz bir API anahtarın yok.
            </div>
          )}
        </div>
      </Card>

      <Card className="mt-4">
        <div className="text-[14px] font-semibold mb-2" style={{ color: 'var(--text)' }}>
          Aider ile kullanım
        </div>
        <p className="text-xs mb-2" style={{ color: 'var(--text-3)' }}>
          Yukarıda oluşturduğun kişisel anahtarı Aider&apos;da şu şekilde kullanabilirsin:
        </p>
        <code
          className="block p-3 rounded-[10px] text-[12px] break-all"
          style={{
            fontFamily: 'var(--font-mono)',
            background: 'var(--bg-subtle)',
            border: '1px solid var(--border)',
            color: 'var(--text-2)',
          }}
        >
          aider --model openai/qwen4:latest --openai-api-base https://api.rorcun.com/v1 --openai-api-key{' '}
          {'<ANAHTAR>'}
        </code>
      </Card>
    </div>
  )
}

function Card({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return <div className={`pm-card p-5 ${className}`}>{children}</div>
}

function Badge({ children, tone }: { children: React.ReactNode; tone?: 'good' | 'warn' }) {
  const color = tone === 'good' ? 'var(--success)' : tone === 'warn' ? 'var(--warning)' : 'var(--text-2)'
  return (
    <span
      className="text-[11px] font-medium px-2 py-0.5 rounded-full"
      style={{
        border: '1px solid var(--border)',
        background: 'var(--surface-2)',
        color,
        fontFamily: 'var(--font-mono)',
      }}
    >
      {children}
    </span>
  )
}

function OllamaConnectionsCard() {
  const isAdmin = useAuthStore((s) => s.role) === 'admin'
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
    } catch (err: any) {
      const detail = err?.response?.data?.detail
      const msg = typeof detail === 'string' ? detail : 'Kaydedilemedi.'
      setFormError(msg)
      toast(msg, 'error')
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
    } catch (err: any) {
      toast(err?.response?.data?.detail || 'Bağlantı silinemedi', 'error')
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

  return (
    <Card>
      <div className="flex items-center justify-between mb-3.5">
        <div>
          <div className="text-[15px] font-semibold" style={{ color: 'var(--text)' }}>
            Ollama API bağlantıları
          </div>
        </div>
        <Badge>{conns.length}</Badge>
      </div>
      <p className="text-xs mb-3" style={{ color: 'var(--text-3)' }}>
        MCP relay hem yerel hem kaydedilmiş uzak Ollama endpoint&apos;lerine bağlanabilir.
        Uzak bağlantılar api.rorcun.com/ollama/&lt;id&gt; güvenli proxy&apos;sinden geçer.
        Her uzak bağlantı için bir API anahtarı zorunludur; anahtar olmadan Ollama&apos;ya bağlantı hiç başlamaz.
        Aider ile vibe coding için <code>https://api.rorcun.com/v1</code> OpenAI-compatible endpoint&apos;ini kullanın.
      </p>

      {isAdmin && (
        <form
          onSubmit={submit}
          className="mb-4 p-3 rounded-[10px]"
          style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}
        >
          {editingLocal && (
            <div className="text-[12px] mb-2" style={{ color: 'var(--text-2)' }}>
              <b>{form.name}</b> düzenleniyor — yerel bağlantıda yalnızca bağlam, varsayılan ve aktiflik değiştirilebilir.
            </div>
          )}
          {!editingLocal && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 mb-2.5">
              <input
                value={form.name ?? ''}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="Bağlantı adı"
                disabled={!isAdmin}
                className="pm-input text-[13px]"
              />
              <input
                value={form.base_url ?? ''}
                onChange={(e) => setForm({ ...form, base_url: e.target.value })}
                placeholder="https://ollama.ornek.com"
                disabled={!isAdmin}
                className="pm-input text-[13px]"
              />
              <input
                value={form.api_key ?? ''}
                onChange={(e) => setForm({ ...form, api_key: e.target.value })}
                type="password"
                placeholder={editingId ? 'API anahtarı (boş = değiştirme)' : 'API anahtarı *'}
                disabled={!isAdmin}
                required={!editingId}
                className="pm-input text-[13px]"
              />
              <input
                value={form.notes ?? ''}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
                placeholder="Not"
                disabled={!isAdmin}
                className="pm-input text-[13px]"
              />
            </div>
          )}
          <div className="mb-2.5">
            <label className="block text-[12px] mb-1" style={{ color: 'var(--text-2)' }}>
              Bağlam penceresi (num_ctx, token)
            </label>
            <div className="flex flex-wrap items-center gap-2">
              <input
                value={ctxText}
                onChange={(e) => setCtxText(e.target.value.replace(/[^0-9]/g, ''))}
                inputMode="numeric"
                placeholder="Boş = global API ayarı"
                className="pm-input w-[180px] max-w-full text-[13px]"
                style={{ fontFamily: 'var(--font-mono)' }}
              />
              {[8192, 16384, 32768, 65536, 131072].map((v) => (
                <button
                  key={v}
                  type="button"
                  onClick={() => setCtxText(String(v))}
                  className="rounded-full px-2.5 py-1 text-[11.5px]"
                  style={{
                    border: '1px solid var(--border)',
                    cursor: 'pointer',
                    background: ctxText === String(v) ? 'var(--accent-soft)' : 'transparent',
                    color: ctxText === String(v) ? 'var(--accent)' : 'var(--text-2)',
                    fontFamily: 'var(--font-mono)',
                  }}
                >
                  {v / 1024}k
                </button>
              ))}
            </div>
            <p className="text-[11px] mt-1" style={{ color: 'var(--text-3)' }}>
              Bu bağlantı üzerinden gelen /v1 (OpenCode, Aider…) ve proxy isteklerinde modele gönderilir.
              Boş = Ayarlar&apos;daki global API bağlamı, 0 = otomatik (model kataloğu / Ollama varsayılanı). Öncelik: istemci num_ctx &gt; modele özel değer (API_MODEL_NUM_CTX) &gt; bu alan.
            </p>
          </div>
          <div className="flex items-center gap-4 mb-2.5">
            <label className="flex items-center gap-2 text-[12.5px] cursor-pointer" style={{ color: 'var(--text-2)' }}>
              <input
                type="checkbox"
                checked={!!form.is_default}
                onChange={(e) => setForm({ ...form, is_default: e.target.checked })}
                disabled={!isAdmin}
              />
              Varsayılan
            </label>
            <label className="flex items-center gap-2 text-[12.5px] cursor-pointer" style={{ color: 'var(--text-2)' }}>
              <input
                type="checkbox"
                checked={form.enabled !== false}
                onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
                disabled={!isAdmin}
              />
              Aktif
            </label>
          </div>
          {formError && (
            <p className="text-[12px] mb-2" style={{ color: 'var(--error)' }}>
              {formError}
            </p>
          )}
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={!isAdmin}
              className="pm-btn-ghost rounded-full px-4 py-1.5 text-[12.5px]"
              style={{ borderColor: 'var(--accent)', color: 'var(--accent)' }}
            >
              {editingId ? 'Güncelle' : 'Ekle'}
            </button>
            {editingId && (
              <button
                type="button"
                onClick={resetForm}
                className="pm-btn-ghost rounded-full px-4 py-1.5 text-[12.5px]"
              >
                İptal
              </button>
            )}
          </div>
        </form>
      )}

      <div className="flex flex-col">
        {conns.map((c, i) => (
          <div
            key={c.id}
            className="flex items-start gap-3 py-3"
            style={{ borderTop: i > 0 ? '1px solid var(--border-2)' : undefined }}
          >
            {c.is_local ? (
              <Server size={15} className="shrink-0" style={{ color: 'var(--text-3)', marginTop: 2 }} />
            ) : (
              <Globe
                size={15}
                className="shrink-0"
                style={{ color: c.is_https ? 'var(--success)' : 'var(--warning)', marginTop: 2 }}
              />
            )}
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <div
                  className="text-[13.5px] font-medium"
                  style={{ fontFamily: 'var(--font-mono)', color: 'var(--text)' }}
                >
                  {c.name}
                </div>
                {c.is_default && <Badge tone="good">varsayılan</Badge>}
                {!c.enabled && <Badge tone="warn">kapalı</Badge>}
                {!c.is_local && !c.is_https && <Badge tone="warn">http</Badge>}
                <Badge>
                  ctx {c.effective_num_ctx > 0 ? c.effective_num_ctx.toLocaleString() : 'otomatik'}
                  {c.num_ctx == null ? ' · global' : ''}
                </Badge>
              </div>
              <div className="text-xs mt-0.5 truncate" style={{ color: 'var(--text-3)' }}>
                {c.base_url}
              </div>
              {!c.is_local && (
                <div className="text-[11px] mt-0.5 truncate" style={{ color: 'var(--text-3)' }}>
                  proxy: <code style={{ fontFamily: 'var(--font-mono)' }}>{c.proxy_url}</code>
                </div>
              )}
              {c.last_seen_ok && (
                <div className="text-[11px] mt-0.5" style={{ color: 'var(--success)' }}>
                  Son başarılı bağlantı: {new Date(c.last_seen_ok).toLocaleString()}
                </div>
              )}
              {c.models.length > 0 && (
                <div className="text-[11px] mt-1 truncate" style={{ color: 'var(--text-3)' }}>
                  {c.models.length} model: {c.models.slice(0, 4).join(', ')}
                  {c.models.length > 4 ? ' …' : ''}
                </div>
              )}
              {!c.is_local && c.models.length > 0 && <AiderHint connection={c} />}
            </div>
            {isAdmin && (
              <div className="flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  onClick={() => test(c.id)}
                  disabled={testingId === c.id || c.is_local}
                  title={c.is_local ? 'Yerel bağlantıyı test etmek için MCP sağlık durumunu kullanın' : 'Test et'}
                  className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] transition-opacity disabled:opacity-40"
                  style={{ border: 'none', background: 'transparent', color: 'var(--text-2)', cursor: 'pointer' }}
                >
                  {testingId === c.id ? <RefreshCw size={14} className="animate-spin" /> : <Check size={14} />}
                </button>
                <button
                  type="button"
                  onClick={() => startEdit(c)}
                  title="Düzenle"
                  className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
                  style={{ border: 'none', background: 'transparent', color: 'var(--text-2)', cursor: 'pointer' }}
                >
                  <Edit2 size={14} />
                </button>
                {!c.is_local && (
                  <button
                    type="button"
                    onClick={() => remove(c.id)}
                    title="Sil"
                    className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
                    style={{ border: 'none', background: 'transparent', color: 'var(--error)', cursor: 'pointer' }}
                  >
                    <Trash2 size={14} />
                  </button>
                )}
              </div>
            )}
          </div>
        ))}
        {conns.length === 0 && !q.isLoading && (
          <div className="text-[12.5px] py-3" style={{ color: 'var(--text-3)' }}>
            Henüz bağlantı yok.
          </div>
        )}
      </div>
    </Card>
  )
}

function AiderHint({ connection }: { connection: OllamaConnection }) {
  const [copied, setCopied] = useState(false)
  const firstModel = connection.models[0] || 'qwen4:latest'
  const cmd = `aider --model openai/${firstModel} --api-base https://api.rorcun.com/v1 --api-key ${connection.api_key_masked || '<API_ANAHTARI>'}`

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(cmd)
      setCopied(true)
      toast('Komut kopyalandı', 'success', 2000)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      toast('Panoya kopyalanamadı', 'error')
    }
  }

  return (
    <div
      className="mt-2 p-2.5 rounded-lg"
      style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}
    >
      <div className="flex items-center justify-between mb-1">
        <div className="text-[11px] font-medium" style={{ color: 'var(--text-2)' }}>
          Aider örneği
        </div>
        <button
          type="button"
          onClick={copy}
          title="Kopyala"
          style={{
            border: 'none',
            background: 'none',
            color: copied ? 'var(--success)' : 'var(--text-3)',
            cursor: 'pointer',
          }}
        >
          {copied ? <Check size={13} /> : <Copy size={13} />}
        </button>
      </div>
      <code
        className="block text-[10.5px] break-all"
        style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-3)' }}
      >
        {cmd}
      </code>
    </div>
  )
}
