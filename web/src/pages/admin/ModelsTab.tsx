import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Pencil, Trash2, X, Check, Download, Star, PowerOff, Gauge, Loader2, Eye } from 'lucide-react'
import { api, fetchWithAuth } from '../../api/client'
import { confirmDialog, toast } from '../../components/ui/Feedback'

export default function ModelsTab() {
  const qc = useQueryClient()
  const [editing, setEditing] = useState<any | null>(null)
  const [adding, setAdding] = useState(false)
  const [prefillOllamaName, setPrefillOllamaName] = useState<string | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['admin', 'models'],
    queryFn: () => api.get('/api/v2/models/admin').then((r) => r.data),
  })

  const updateModel = useMutation({
    mutationFn: ({ id, body }: { id: number; body: any }) =>
      api.patch(`/api/v2/models/admin/${id}`, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'models'] })
      qc.invalidateQueries({ queryKey: ['models'] })
      setEditing(null)
      toast('Model güncellendi', 'success')
    },
    onError: (err: any) => toast(err?.response?.data?.detail || 'Model güncellenemedi', 'error'),
  })

  const createModel = useMutation({
    mutationFn: (body: any) => api.post('/api/v2/models/admin', body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'models'] })
      qc.invalidateQueries({ queryKey: ['models'] })
      setAdding(false)
      setPrefillOllamaName(null)
      toast('Model kataloğa eklendi', 'success')
    },
    onError: (err: any) => toast(err?.response?.data?.detail || 'Model eklenemedi', 'error'),
  })

  const deleteModel = useMutation({
    mutationFn: (id: number) => api.delete(`/api/v2/models/admin/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'models'] })
      qc.invalidateQueries({ queryKey: ['models'] })
      toast('Model katalogdan silindi', 'info')
    },
    onError: (err: any) => toast(err?.response?.data?.detail || 'Model silinemedi', 'error'),
  })

  const [pullName, setPullName] = useState('')
  const [pullStatus, setPullStatus] = useState<string | null>(null)
  const statusQ = useQuery({
    queryKey: ['admin', 'ollama-status'],
    queryFn: () => api.get('/api/v2/models/admin/status').then((r) => r.data),
    refetchInterval: 5000,
  })
  const uninstall = useMutation({
    mutationFn: (name: string) => api.post('/api/v2/models/admin/uninstall', { name }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'ollama-status'] })
      qc.invalidateQueries({ queryKey: ['admin', 'models'] })
      toast('Model diskten silindi', 'info')
    },
    onError: (err: any) => toast(err?.response?.data?.detail || 'Model diskten silinemedi', 'error'),
  })

  const [unloading, setUnloading] = useState<string | null>(null)
  const [unloadNote, setUnloadNote] = useState<string | null>(null)
  const unloadModel = async (name: string) => {
    setUnloading(name)
    setUnloadNote(null)
    try {
      const r = await api.post('/api/v2/admin/system/unload', { model: name }).then((r) => r.data)
      if (!r.ok) {
        const msg = `${name}: ${r.note || 'boşaltılamadı'}`
        setUnloadNote(msg)
        toast(msg, 'warning')
      } else {
        toast(`${name} bellekten çıkarıldı`, 'info')
      }
    } catch (e: any) {
      const msg = `${name}: ${e?.response?.data?.detail || 'istek başarısız'}`
      setUnloadNote(msg)
      toast(msg, 'error')
    } finally {
      setUnloading(null)
      qc.invalidateQueries({ queryKey: ['admin', 'ollama-status'] })
    }
  }

  const [bench, setBench] = useState<Record<string, any>>({})
  const [benchRunning, setBenchRunning] = useState<string | null>(null)
  const runBench = async (name: string) => {
    setBenchRunning(name)
    setBench((b) => ({ ...b, [name]: { pending: true } }))
    try {
      const r = await api.post('/api/v2/models/admin/benchmark', { model: name }, { timeout: 0 }).then((r) => r.data)
      setBench((b) => ({ ...b, [name]: r }))
    } catch (e: any) {
      setBench((b) => ({
        ...b,
        [name]: { ok: false, note: e?.response?.data?.detail || 'istek başarısız' },
      }))
    } finally {
      setBenchRunning(null)
      qc.invalidateQueries({ queryKey: ['admin', 'ollama-status'] })
    }
  }
  const runBenchAll = async () => {
    for (const m of statusQ.data?.installed || []) await runBench(m.name)
    for (const m of statusQ.data?.strata || []) await runBench(m.name)
  }

  const fmtBytes = (b: number) =>
    b >= 1e9 ? (b / 1e9).toFixed(1) + ' GB' : b >= 1e6 ? (b / 1e6).toFixed(0) + ' MB' : (b / 1e3).toFixed(0) + ' KB'

  const pullModel = async () => {
    const name = pullName.trim()
    if (!name) return
    setPullStatus('başlatılıyor…')
    try {
      const resp = await fetchWithAuth('/api/v2/models/admin/pull', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
      })
      if (!resp.ok || !resp.body) {
        const msg = `İndirme başlatılamadı (${resp.status})`
        setPullStatus(msg)
        toast(msg, 'error')
        return
      }
      const reader = resp.body.getReader()
      const dec = new TextDecoder()
      let buf = ''
      let hasError = false
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        const lines = buf.split('\n')
        buf = lines.pop() || ''
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          try {
            const ev = JSON.parse(line.slice(6))
            if (ev.error) {
              hasError = true
              setPullStatus('Hata: ' + ev.error)
              toast('İndirme hatası: ' + ev.error, 'error')
            } else if (ev.total) {
              setPullStatus(`${ev.status || 'indiriliyor'} %${Math.round(((ev.completed || 0) / ev.total) * 100)}`)
            } else if (ev.status) {
              setPullStatus(ev.status)
            }
          } catch {
            /* yoksay */
          }
        }
      }
      if (!hasError) {
        setPullStatus('tamamlandı ✓')
        toast(`${name} indirildi`, 'success')
        setPullName('')
        qc.invalidateQueries({ queryKey: ['admin', 'ollama-status'] })
        qc.invalidateQueries({ queryKey: ['admin', 'models'] })
        setTimeout(() => setPullStatus(null), 3000)
      }
    } catch {
      setPullStatus('Hata')
      toast('Model indirme isteği başarısız oldu', 'error')
    }
  }

  const confirmUninstall = async (name: string, helper = false) => {
    const msg = helper
      ? `${name} bir SİSTEM YARDIMCISI — silinirse ilgili özellikler bozulur. Yine de diskten silinsin mi?`
      : `${name} diskten kalıcı olarak silinsin mi?`
    const ok = await confirmDialog({
      title: 'Modeli diskten sil',
      message: msg,
      confirmText: 'Sil',
      danger: true,
    })
    if (ok) uninstall.mutate(name)
  }

  const confirmDeleteCatalog = async (m: any) => {
    const ok = await confirmDialog({
      title: 'Katalogdan sil',
      message: `"${m.name_i18n?.tr || m.ollama_name}" modelini katalogdan silmek istediğinize emin misiniz?`,
      confirmText: 'Sil',
      danger: true,
    })
    if (ok) deleteModel.mutate(m.id)
  }

  if (isLoading) return <Spinner />
  const catalog: any[] = data?.catalog ?? []
  const unnamed: any[] = data?.unnamed_ollama_models ?? []

  return (
    <div className="anim-fade-up">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-lg font-semibold m-0" style={{ color: 'var(--text)' }}>
            Modeller
          </h1>
        </div>
        <button
          type="button"
          onClick={() => {
            setPrefillOllamaName(null)
            setAdding(true)
          }}
          className="pm-btn-primary px-4 py-2 text-sm"
        >
          <Plus size={16} /> Ekle
        </button>
      </div>

      {/* Sistem / Ollama paneli */}
      <div className="pm-card mb-6 p-4">
        <h2 className="text-sm font-semibold mb-3" style={{ color: 'var(--text)' }}>
          Sistem / Ollama
        </h2>

        <p className="pm-kicker mb-1.5">Bellekte yüklü (VRAM)</p>
        {(statusQ.data?.running || []).length === 0 ? (
          <p className="text-xs" style={{ color: 'var(--text-3)' }}>
            Şu an bellekte yüklü model yok
          </p>
        ) : (
          (statusQ.data?.running || []).map((m: any) => (
            <div key={m.name} className="flex flex-wrap items-center justify-between gap-2 text-xs mb-1.5">
              <span className="min-w-0 break-all" style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}>{m.name}</span>
              <div className="flex flex-wrap items-center gap-2">
                <span className="tabular-nums" style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}>
                  {fmtBytes(m.size_vram)} VRAM · {fmtBytes(m.size)}
                  {m.size > 0 && m.size_vram < m.size && ` · %${Math.round((m.size_vram / m.size) * 100)} GPU`}
                </span>
                <button
                  type="button"
                  onClick={() => unloadModel(m.name)}
                  disabled={unloading === m.name}
                  className="pm-btn-ghost px-2 py-0.5 text-xs"
                  style={{ color: 'var(--error)' }}
                  title="Modeli bellekten çıkar"
                >
                  {unloading === m.name ? <Loader2 size={12} className="animate-spin" /> : <PowerOff size={12} />}
                  Bellekten çıkar
                </button>
              </div>
            </div>
          ))
        )}
        {unloadNote && (
          <p className="text-xs mt-1" style={{ color: 'var(--error)' }}>
            {unloadNote}
          </p>
        )}

        <p className="pm-kicker mt-4 mb-1.5">Diskte yüklü</p>
        <div className="space-y-1">
          {(statusQ.data?.installed || []).map((m: any) => (
            <div key={m.name} className="flex items-center justify-between gap-2 text-xs">
              <span className="min-w-0 truncate" style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}>{m.name}</span>
              <div className="flex items-center gap-2 shrink-0">
                <span className="tabular-nums" style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}>
                  {fmtBytes(m.size)}
                </span>
                <button
                  type="button"
                  onClick={() => runBench(m.name)}
                  disabled={!!benchRunning}
                  className="p-1 rounded hover:bg-[var(--surface-2)] disabled:opacity-40 cursor-pointer"
                  style={{ color: 'var(--accent)', border: 'none', background: 'transparent' }}
                  title="Hız testi (token/s)"
                >
                  {benchRunning === m.name ? <Loader2 size={12} className="animate-spin" /> : <Gauge size={12} />}
                </button>
                <button
                  type="button"
                  onClick={() => confirmUninstall(m.name)}
                  className="p-1 rounded hover:bg-[var(--surface-2)] cursor-pointer"
                  style={{ color: 'var(--error)', border: 'none', background: 'transparent' }}
                  title="Sil"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            </div>
          ))}
        </div>

        {(statusQ.data?.strata || []).length > 0 && (
          <>
            <p className="pm-kicker mt-4 mb-1.5">Strata (ana makinede)</p>
            <div className="space-y-1">
              {(statusQ.data?.strata || []).map((m: any) => (
                <div key={m.name} className="flex items-center justify-between gap-2 text-xs">
                  <span className="min-w-0 truncate" style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}>
                    {m.name}
                  </span>
                  <div className="flex items-center gap-2 shrink-0">
                    <span
                      className="tabular-nums"
                      style={{ color: m.loaded ? 'var(--success)' : 'var(--text-3)', fontFamily: 'var(--font-mono)' }}
                    >
                      {m.loaded ? 'yüklü (RAM/VRAM)' : m.up ? 'boşta (sunucu açık)' : 'kapalı'}
                    </span>
                    <button
                      type="button"
                      onClick={() => runBench(m.name)}
                      disabled={!!benchRunning}
                      className="p-1 rounded hover:bg-[var(--surface-2)] disabled:opacity-40 cursor-pointer"
                      style={{ color: 'var(--accent)', border: 'none', background: 'transparent' }}
                      title="Hız testi (token/s) — kapalıysa Strata başlatılır, Ollama boşaltılır"
                    >
                      {benchRunning === m.name ? <Loader2 size={12} className="animate-spin" /> : <Gauge size={12} />}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}

        <div className="flex items-center gap-2 mt-3">
          <input
            value={pullName}
            onChange={(e) => setPullName(e.target.value)}
            placeholder="örn. qwen2.5:7b-instruct"
            className="pm-input flex-1 text-xs py-1.5"
            style={{ fontFamily: 'var(--font-mono)' }}
          />
          <button type="button" onClick={pullModel} className="pm-btn-primary px-3 py-1.5 text-xs shrink-0">
            <Download size={12} /> İndir
          </button>
        </div>
        {pullStatus && (
          <p className="text-xs mt-1.5 mb-0" style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}>
            {pullStatus}
          </p>
        )}

        {/* Hız testi */}
        <div className="flex flex-wrap items-center justify-between gap-2 mt-4 mb-1">
          <p className="pm-kicker m-0">Hız testi (token/s)</p>
          <button
            type="button"
            onClick={runBenchAll}
            disabled={!!benchRunning}
            className="pm-btn-ghost px-3 py-1 text-xs"
            style={{ borderColor: 'var(--accent)', color: 'var(--accent)' }}
          >
            {benchRunning ? <Loader2 size={12} className="animate-spin" /> : <Gauge size={12} />}
            {benchRunning ? `Test ediliyor: ${benchRunning}` : 'Tüm modelleri test et'}
          </button>
        </div>
        <p className="text-[11px] mb-2" style={{ color: 'var(--text-3)' }}>
          Sabit bir istemle 256 token üretilir; hız Ollama&apos;nın kendi sayaçlarından (eval_count / eval_duration) hesaplanır.
          Sohbetteki num_ctx ayarı kullanılır, GPU katman dağılımını Ollama yapar, model test sonrası bellekten çıkarılır. Modeller sırayla test edilir.
          Strata modellerinde hız Strata&apos;nın kendi sayaçlarındandır (düşünme kapalı); Strata modeli yüklü değilse önce Ollama boşaltılıp Strata modeli yüklenir (~25 sn; sunucu kapalıysa başlatılır) ve bu süre &quot;Yükleme&quot;ye yazılır.
        </p>
        {Object.keys(bench).length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }} className="text-left">
                  <th className="py-1 pr-3 font-medium">Model</th>
                  <th className="py-1 pr-3 font-medium">Üretim</th>
                  <th className="py-1 pr-3 font-medium">Prompt</th>
                  <th className="py-1 pr-3 font-medium">Yükleme</th>
                  <th className="py-1 pr-3 font-medium">Toplam</th>
                  <th className="py-1 pr-3 font-medium">GPU</th>
                  <th className="py-1 font-medium">ctx</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(bench).map(([name, r]) => (
                  <tr key={name} style={{ borderTop: '1px solid var(--border)', color: 'var(--text)' }}>
                    <td className="py-1 pr-3" style={{ fontFamily: 'var(--font-mono)' }} title={r.note || undefined}>
                      {name}
                      {r.engine === 'strata' && (
                        <span className="ml-1" style={{ color: 'var(--text-3)' }}>
                          (Strata)
                        </span>
                      )}
                    </td>
                    {r.pending ? (
                      <td colSpan={6} className="py-1" style={{ color: 'var(--text-3)' }}>
                        çalışıyor…
                      </td>
                    ) : !r.ok ? (
                      <td colSpan={6} className="py-1" style={{ color: r.skipped ? 'var(--text-3)' : 'var(--error)' }}>
                        {r.note}
                      </td>
                    ) : (
                      <>
                        <td className="py-1 pr-3 font-semibold tabular-nums">{r.gen_tps ?? '—'} t/s</td>
                        <td className="py-1 pr-3 tabular-nums">{r.prompt_tps ?? '—'} t/s</td>
                        <td className="py-1 pr-3 tabular-nums">{r.load_s} sn</td>
                        <td className="py-1 pr-3 tabular-nums">{r.total_s} sn</td>
                        <td
                          className="py-1 pr-3 tabular-nums"
                          style={{ color: r.gpu_pct != null && r.gpu_pct < 100 ? 'var(--warning)' : undefined }}
                        >
                          {r.gpu_pct != null ? `%${r.gpu_pct}` : '—'}
                        </td>
                        <td className="py-1 tabular-nums">{r.num_ctx}</td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Katalog */}
      <div className="flex flex-col gap-2 mb-8">
        {catalog.map((m) =>
          editing?.id === m.id ? (
            <ModelEditRow
              key={m.id}
              model={m}
              onSave={(body) => updateModel.mutate({ id: m.id, body })}
              onCancel={() => setEditing(null)}
            />
          ) : (
            <ModelRow
              key={m.id}
              model={m}
              onSetDefault={() => updateModel.mutate({ id: m.id, body: { is_default: true } })}
              onEdit={() => setEditing(m)}
              onDelete={() => confirmDeleteCatalog(m)}
            />
          ),
        )}
        {adding && (
          <ModelEditRow
            key={prefillOllamaName ?? 'new-blank'}
            model={null}
            initialOllamaName={prefillOllamaName ?? ''}
            onSave={(body) => createModel.mutate(body)}
            onCancel={() => {
              setAdding(false)
              setPrefillOllamaName(null)
            }}
          />
        )}
      </div>

      {/* Ollama'da katalogda olmayan */}
      {unnamed.length > 0 && (
        <div>
          <p className="text-sm font-semibold mb-1" style={{ color: 'var(--text-2)' }}>
            Katalogda Olmayan Ollama Modelleri
          </p>
          <p className="text-xs mb-3" style={{ color: 'var(--text-3)' }}>
            Sohbet modeli olarak seçilemezler. &quot;Yardımcı&quot; işaretliler sistem tarafından
            kullanılır (özetleme/görsel betimleme/kod) — silmeyin. Diğerleri güvenle kaldırılabilir.
          </p>
          <div className="flex flex-col gap-1.5">
            {unnamed.map((m: any) => (
              <div
                key={m.ollama_name}
                className="pm-card flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 sm:gap-3 px-4 py-3"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <code className="text-sm truncate" style={{ color: m.helper ? 'var(--text)' : 'var(--text-2)' }}>
                    {m.ollama_name}
                  </code>
                  {m.helper && (
                    <span
                      className="text-[10.5px] px-1.5 py-0.5 rounded-full shrink-0"
                      style={{
                        background: 'color-mix(in srgb, var(--warning) 15%, transparent)',
                        color: 'var(--warning)',
                      }}
                    >
                      yardımcı
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  {!!m.size && (
                    <span className="text-xs tabular-nums" style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}>
                      {fmtBytes(m.size)}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setPrefillOllamaName(m.ollama_name)
                      setAdding(true)
                    }}
                    className="pm-btn-ghost text-xs px-3 py-1"
                  >
                    Kataloğa Ekle
                  </button>
                  <button
                    type="button"
                    onClick={() => confirmUninstall(m.ollama_name, m.helper)}
                    className="p-1.5 rounded hover:bg-[var(--surface-2)] cursor-pointer"
                    style={{ color: 'var(--error)', border: 'none', background: 'transparent' }}
                    title="Diskten sil"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function ModelRow({
  model: m,
  onSetDefault,
  onEdit,
  onDelete,
}: {
  model: any
  onSetDefault: () => void
  onEdit: () => void
  onDelete: () => void
}) {
  return (
    <div className="pm-card flex items-center gap-2 sm:gap-4 px-4 py-3">
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="font-medium text-sm" style={{ color: 'var(--text)' }}>
            {m.name_i18n?.tr || m.ollama_name}
          </span>
          {!m.enabled && (
            <span
              className="text-xs px-1.5 py-0.5 rounded-full"
              style={{ background: 'var(--surface-2)', color: 'var(--text-3)' }}
            >
              Kapalı
            </span>
          )}
          {m.internal && (
            <span
              className="text-xs px-1.5 py-0.5 rounded-full"
              style={{
                background: 'color-mix(in srgb, var(--warning) 15%, transparent)',
                color: 'var(--warning)',
              }}
            >
              Dahili
            </span>
          )}
          {m.is_vision && (
            <span
              className="inline-flex items-center gap-1 text-xs px-1.5 py-0.5 rounded-full"
              style={{
                background: 'color-mix(in srgb, var(--info) 15%, transparent)',
                color: 'var(--info)',
              }}
            >
              <Eye size={10} /> Vision
            </span>
          )}
          {m.is_default ? (
            <span
              className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full font-medium"
              style={{
                background: 'color-mix(in srgb, var(--accent) 15%, transparent)',
                color: 'var(--accent)',
              }}
            >
              <Star size={11} fill="currentColor" /> Varsayılan
            </span>
          ) : (
            <button
              type="button"
              onClick={onSetDefault}
              className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full border border-dashed hover:border-solid hover:bg-[var(--surface-2)] transition-all cursor-pointer opacity-75 hover:opacity-100"
              style={{ borderColor: 'var(--border)', color: 'var(--text-3)', background: 'transparent' }}
              title="Bu modeli varsayılan yap"
            >
              <Star size={10} /> Varsayılan Yap
            </button>
          )}
        </div>
        <code className="block truncate text-xs" style={{ color: 'var(--text-3)' }}>
          {m.ollama_name}
        </code>
      </div>
      <div className="flex items-center gap-1 shrink-0">
        {!m.is_default && (
          <button
            type="button"
            onClick={onSetDefault}
            className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
            style={{ color: 'var(--warning)', border: 'none', background: 'transparent' }}
            title="Varsayılan Yap"
          >
            <Star size={14} />
          </button>
        )}
        <button
          type="button"
          onClick={onEdit}
          className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] cursor-pointer"
          style={{ color: 'var(--text-3)', border: 'none', background: 'transparent' }}
          title="Düzenle"
        >
          <Pencil size={14} />
        </button>
        <button
          type="button"
          onClick={onDelete}
          className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] cursor-pointer"
          style={{ color: 'var(--error)', border: 'none', background: 'transparent' }}
          title="Sil"
        >
          <Trash2 size={14} />
        </button>
      </div>
    </div>
  )
}

function ModelEditRow({
  model,
  initialOllamaName = '',
  onSave,
  onCancel,
}: {
  model: any
  initialOllamaName?: string
  onSave: (b: any) => void
  onCancel: () => void
}) {
  const [form, setForm] = useState({
    ollama_name: model?.ollama_name ?? initialOllamaName,
    name_tr: model?.name_i18n?.tr ?? '',
    name_en: model?.name_i18n?.en ?? '',
    desc_tr: model?.desc_i18n?.tr ?? '',
    speed: model?.speed ?? 3,
    enabled: model?.enabled ?? true,
    internal: model?.internal ?? false,
    is_vision: model?.is_vision ?? false,
    is_default: model?.is_default ?? false,
  })
  const f = (k: string) => (e: any) =>
    setForm((s) => ({
      ...s,
      [k]: e.target.type === 'checkbox' ? e.target.checked : k === 'speed' ? Number(e.target.value) : e.target.value,
    }))

  return (
    <div className="pm-card p-4" style={{ borderColor: 'var(--accent)' }}>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-3">
        {!model && <Input label="Ollama adı" value={form.ollama_name} onChange={f('ollama_name')} />}
        <Input label="Ad (TR)" value={form.name_tr} onChange={f('name_tr')} />
        <Input label="Ad (EN)" value={form.name_en} onChange={f('name_en')} />
        <Input label="Açıklama (TR)" value={form.desc_tr} onChange={f('desc_tr')} />
        <div className="flex flex-wrap items-center gap-4 sm:col-span-2">
          <label
            className="flex items-center gap-2 text-sm cursor-pointer select-none font-medium"
            style={{ color: form.is_default ? 'var(--accent)' : 'var(--text-2)' }}
          >
            <input type="checkbox" checked={form.is_default} onChange={f('is_default')} className="w-4 h-4" /> Varsayılan Model
          </label>
          <label className="flex items-center gap-2 text-sm cursor-pointer select-none" style={{ color: 'var(--text-2)' }}>
            <input type="checkbox" checked={form.enabled} onChange={f('enabled')} className="w-4 h-4" /> Aktif
          </label>
          <label className="flex items-center gap-2 text-sm cursor-pointer select-none" style={{ color: 'var(--text-2)' }}>
            <input type="checkbox" checked={form.internal} onChange={f('internal')} className="w-4 h-4" /> Dahili
          </label>
          <label className="flex items-center gap-2 text-sm cursor-pointer select-none" style={{ color: 'var(--text-2)' }}>
            <input type="checkbox" checked={form.is_vision} onChange={f('is_vision')} className="w-4 h-4" /> Görsel (Vision)
          </label>
          <label className="flex items-center gap-2 text-sm" style={{ color: 'var(--text-2)' }}>
            Hız:
            <select
              value={form.speed}
              onChange={f('speed')}
              className="px-2 py-1 rounded-lg text-sm"
              style={{ background: 'var(--surface-2)', color: 'var(--text)', border: '1px solid var(--border)' }}
            >
              {[1, 2, 3, 4, 5].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onCancel} className="pm-btn-ghost p-2" title="İptal">
          <X size={16} />
        </button>
        <button type="button" onClick={() => onSave(form)} className="pm-btn-primary p-2" title="Kaydet">
          <Check size={16} />
        </button>
      </div>
    </div>
  )
}

function Input({ label, value, onChange }: { label: string; value: string; onChange: any }) {
  return (
    <div>
      <label className="block text-xs mb-1" style={{ color: 'var(--text-3)' }}>
        {label}
      </label>
      <input value={value} onChange={onChange} className="pm-input py-1.5 text-sm" />
    </div>
  )
}

function Spinner() {
  return (
    <div className="flex items-center justify-center h-32" style={{ color: 'var(--text-3)' }}>
      Yükleniyor…
    </div>
  )
}
