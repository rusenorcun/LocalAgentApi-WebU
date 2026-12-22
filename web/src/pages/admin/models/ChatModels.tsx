import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Gauge, MoreHorizontal, Pencil, Plus, Power, PowerOff, Star, Trash2 } from 'lucide-react'
import {
  addModel, benchmarkModel, getAdminModels, removeFromCatalog, uninstallModel, unloadModel, updateModel,
  type AdminModel, type BenchmarkResult, type ModelForm as ModelBody,
} from '../../../api/models'
import { fmtBytes } from '../../../api/storage'
import { errorText } from '../../../lib/errors'
import { confirmDialog, toast } from '../../../components/ui/Feedback'
import { Badge, Empty, Menu, Notice, Section, Spinner, type Tone } from '../../../components/ui/kit'
import ModelForm from './ModelForm'
import PullModel from './PullModel'

const KEY = ['admin', 'models']
const STATUS: Record<AdminModel['status'], { label: string; tone: Tone }> = {
  loaded: { label: 'Bellekte', tone: 'success' },
  ready: { label: 'Kurulu', tone: 'neutral' },
  missing: { label: 'Kurulu değil', tone: 'warning' },
}

/** Listedeki bölümler. Model ilk uyan bölümde görünür. */
const GROUPS: { title: string; desc: string; match: (m: AdminModel) => boolean }[] = [
  { title: 'Sohbette görünenler', desc: 'Kullanıcılar bu modellerden seçer.', match: (m) => m.in_catalog && !!m.enabled && !m.internal },
  { title: 'Gizli ve yardımcı modeller', desc: 'Sohbette seçilemez. Yardımcıları özetleme gibi işler için sistem kullanır.', match: (m) => m.in_catalog || m.helper },
  { title: 'Diskte duran diğer modeller', desc: 'Sohbette göstermek için ⋯ menüsünden ekle.', match: () => true },
]

export default function ChatModels() {
  const qc = useQueryClient()
  const { data, isError } = useQuery({ queryKey: KEY, queryFn: getAdminModels, refetchInterval: 5000 })
  /** Açık form: düzenlenen ya da kataloğa eklenen modelin adı */
  const [formFor, setFormFor] = useState<string | null>(null)
  const [bench, setBench] = useState<Record<string, BenchmarkResult | 'running'>>({})
  const benchBusy = Object.values(bench).includes('running')

  const act = useMutation({
    mutationFn: ({ run }: { run: () => Promise<unknown>; done: string }) => run(),
    onSuccess: (_, { done }) => {
      qc.invalidateQueries({ queryKey: KEY })
      qc.invalidateQueries({ queryKey: ['models'] })
      setFormFor(null)
      toast(done, 'success')
    },
    onError: (err) => toast(errorText(err, 'İşlem yapılamadı'), 'error'),
  })
  const update = (m: AdminModel, body: ModelBody, done = 'Model güncellendi') =>
    act.mutate({ run: () => updateModel(m.id!, body), done })

  const measure = async (name: string) => {
    setBench((b) => ({ ...b, [name]: 'running' }))
    const result = await benchmarkModel(name).catch((err): BenchmarkResult => ({ ok: false, note: errorText(err, 'Ölçülemedi') }))
    setBench((b) => ({ ...b, [name]: result }))
    qc.invalidateQueries({ queryKey: KEY })
  }
  const askUninstall = async (m: AdminModel) => {
    const ok = await confirmDialog({
      title: 'Diskten sil',
      message: m.helper
        ? `${m.ollama_name} sistemin kullandığı bir model; silinirse ilgili özellikler çalışmaz. Yine de diskten silinsin mi?`
        : `${m.ollama_name} diskten kalıcı olarak silinsin mi?`,
      confirmText: 'Sil', danger: true,
    })
    if (ok) act.mutate({ run: () => uninstallModel(m.ollama_name), done: 'Model diskten silindi' })
  }
  const askRemove = async (m: AdminModel) => {
    const ok = await confirmDialog({
      title: 'Listeden çıkar', message: `"${m.display_name}" model listesinden çıkarılsın mı? Dosyası diskte kalır.`,
      confirmText: 'Çıkar', danger: true,
    })
    if (ok) act.mutate({ run: () => removeFromCatalog(m.id!), done: 'Model listeden çıkarıldı' })
  }

  if (isError && !data) return <Notice tone="error">Modeller alınamadı.</Notice>
  if (!data) return <Spinner />

  const renderRow = (m: AdminModel) => {
    const installed = m.status !== 'missing'
    const status = STATUS[m.status]
    const result = bench[m.ollama_name]
    return (
      <div key={m.ollama_name} className="kit-row px-4 py-3">
        <div className="flex items-center gap-3">
          <div className="flex-1 min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-sm font-medium break-all" style={{ color: 'var(--text)' }}>{m.display_name}</span>
              {m.is_default && <Badge tone="accent"><Star size={10} fill="currentColor" /> Varsayılan</Badge>}
              {m.is_vision && <Badge>Görsel anlar</Badge>}
              {m.helper && <Badge tone="warning" title="Sistem kullanıyor; silme">Yardımcı</Badge>}
              {m.in_catalog && !m.enabled && <Badge>Kapalı</Badge>}
            </div>
            <div className="text-xs mt-0.5 break-all" style={{ color: 'var(--text-3)' }}>
              {[
                m.display_name !== m.ollama_name && m.ollama_name,
                m.engine === 'strata' && 'Strata',
                m.size > 0 && fmtBytes(m.size),
                m.size_vram > 0 && `${fmtBytes(m.size_vram)} VRAM`,
              ].filter(Boolean).join(' · ')}
            </div>
          </div>
          <Badge tone={status.tone}>{status.label}</Badge>
          <Menu
            label={m.display_name}
            items={[
              m.in_catalog && !m.is_default && { label: 'Varsayılan yap', icon: Star, onSelect: () => update(m, { is_default: true }) },
              m.in_catalog && { label: m.enabled ? 'Kapat' : 'Aç', icon: m.enabled ? PowerOff : Power, onSelect: () => update(m, { enabled: !m.enabled }) },
              { label: m.in_catalog ? 'Düzenle' : 'Sohbete ekle', icon: m.in_catalog ? Pencil : Plus, onSelect: () => setFormFor(m.ollama_name) },
              installed && { label: 'Hızını ölç', icon: Gauge, disabled: benchBusy, onSelect: () => measure(m.ollama_name) },
              m.status === 'loaded' && { label: 'Bellekten çıkar', icon: PowerOff,
                onSelect: () => act.mutate({ run: () => unloadModel(m.ollama_name), done: 'Model bellekten çıkarıldı' }) },
              'divider',
              m.in_catalog && { label: 'Listeden çıkar', icon: Trash2, danger: true, onSelect: () => askRemove(m) },
              installed && m.engine === 'ollama' && { label: 'Diskten sil', icon: Trash2, danger: true, onSelect: () => askUninstall(m) },
            ]}
            trigger={({ open, toggle, ref }) => (
              <button ref={ref} type="button" onClick={toggle} aria-haspopup="menu" aria-expanded={open} aria-label={`${m.display_name} işlemleri`} className="row-more">
                <MoreHorizontal size={17} />
              </button>
            )}
          />
        </div>
        {result && <BenchLine result={result} />}
        {formFor === m.ollama_name && (
          <ModelForm
            model={m}
            busy={act.isPending}
            onCancel={() => setFormFor(null)}
            onSave={(body) => m.in_catalog
              ? update(m, body)
              : act.mutate({ run: () => addModel({ ...body, ollama_name: m.ollama_name }), done: 'Model sohbete eklendi' })}
          />
        )}
      </div>
    )
  }

  const groups = GROUPS.map((g) => ({ ...g, items: data.models.filter((m) => GROUPS.find((x) => x.match(m)) === g) }))
  const measureAll = async () => {
    for (const m of data.models) if (m.status !== 'missing') await measure(m.ollama_name)
  }
  return (
    <>
      {!data.ollama_online && <div className="mb-6"><Notice>Ollama&apos;ya ulaşılamıyor; kurulu modeller görünmeyebilir.</Notice></div>}
      {groups.map((g, i) => (i === 0 || g.items.length > 0) && (
        <Section key={g.title} flush title={g.title} desc={g.desc}
          action={i === 0 && <button type="button" className="side-link" disabled={benchBusy} onClick={measureAll}>{benchBusy ? 'Ölçülüyor…' : 'Hepsinin hızını ölç'}</button>}>
          {g.items.length === 0 ? <Empty>Sohbette görünen model yok.</Empty> : g.items.map(renderRow)}
        </Section>
      ))}
      <PullModel onDone={() => qc.invalidateQueries({ queryKey: KEY })} />
    </>
  )
}

function BenchLine({ result: r }: { result: BenchmarkResult | 'running' }) {
  if (r === 'running') return <p className="text-xs mt-2 mb-0" style={{ color: 'var(--text-3)' }}>Hız ölçülüyor; bu sırada model yanıt veremeyebilir…</p>
  if (!r.ok) return <p className="text-xs mt-2 mb-0" style={{ color: r.skipped ? 'var(--text-3)' : 'var(--error)' }}>{r.note || 'Ölçülemedi'}</p>
  return (
    <p className="text-xs mt-2 mb-0 tabular-nums" style={{ color: 'var(--text-2)' }}
      title="Sabit bir istemle 256 token üretilir; değerler modeli çalıştıran sunucunun kendi sayaçlarındandır.">
      <strong style={{ color: 'var(--text)' }}>{r.gen_tps ?? '—'} token/sn</strong>
      {` · istem okuma ${r.prompt_tps ?? '—'} token/sn · yükleme ${r.load_s} sn · toplam ${r.total_s} sn`}
      {r.gpu_pct != null && ` · %${r.gpu_pct} GPU`}
      {r.num_ctx != null && ` · bağlam ${r.num_ctx}`}
    </p>
  )
}
