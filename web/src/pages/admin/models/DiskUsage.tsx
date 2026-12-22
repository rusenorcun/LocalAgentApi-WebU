import { useQuery } from '@tanstack/react-query'
import { fmtBytes, getStorage } from '../../../api/storage'
import { Badge, Empty, Notice, Row, Section, Spinner } from '../../../components/ui/kit'

/** Birden çok modelin kullandığı dosyalar manifestte 'common' olarak geçer. */
const userLabel = (key: string) => (key === 'common' ? 'ortak' : key)

export default function DiskUsage() {
  const { data: d, isError } = useQuery({ queryKey: ['storage'], queryFn: getStorage, refetchInterval: 60_000 })
  if (isError && !d) return <Notice tone="error">Disk bilgisi alınamadı.</Notice>
  if (!d) return <Spinner />
  const parts = [
    { label: 'Sohbet modelleri', gb: d.disk.ollama_gb, color: 'var(--accent)' },
    { label: 'Görsel ve video modelleri', gb: d.disk.comfy_gb, color: 'var(--success)' },
    { label: `Üretilenler (${d.images.count})`, gb: d.disk.images_gb, color: 'var(--warning)' },
  ]
  return (
    <>
      <Section title={`Toplam ${d.disk.total_gb.toFixed(1)} GB`}>
        <div className="flex h-2.5 rounded-full overflow-hidden mt-3" style={{ background: 'var(--surface-3)' }}>
          {parts.map((p) => <div key={p.label} style={{ width: `${(p.gb / Math.max(d.disk.total_gb, 0.0001)) * 100}%`, background: p.color }} />)}
        </div>
        <ul className="flex flex-wrap gap-x-5 gap-y-1.5 list-none p-0 my-3 text-[13px]" style={{ color: 'var(--text-2)' }}>
          {parts.map((p) => (
            <li key={p.label} className="flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full" style={{ background: p.color }} /> {p.label}
              <span className="tabular-nums" style={{ color: 'var(--text)' }}>{p.gb.toFixed(1)} GB</span>
            </li>
          ))}
        </ul>
      </Section>

      {d.missing.length > 0 && (
        <Section title="Eksik dosyalar" desc="Bu dosyalar olmadan yanlarında yazan modeller çalışmaz.">
          {d.missing.map((m) => <Row key={m.name} label={<span className="break-all">{m.name}</span>}>{m.needed_by.map((k) => <Badge key={k} tone="error">{userLabel(k)}</Badge>)}</Row>)}
        </Section>
      )}

      <Section title="Görsel ve video dosyaları"
        desc={d.comfy_source === 'mount' ? undefined : d.comfy_source === 'api'
          ? 'Boyutlar bilinmiyor: .env içinde COMFY_MODELS_HOST_DIR tanımlı değil.'
          : 'ComfyUI kapalı ve model klasörü bağlı değil.'}>
        {d.comfy.length === 0 && <Empty>Dosya bulunamadı.</Empty>}
        {d.comfy.map((f) => (
          <Row key={`${f.folder}/${f.name}`} label={<span className="break-all">{f.name}</span>} desc={f.folder}>
            {f.used_by.length ? f.used_by.map((k) => <Badge key={k}>{userLabel(k)}</Badge>) : <Badge tone="warning">Kullanılmıyor</Badge>}
            <span className="text-[13px] tabular-nums whitespace-nowrap" style={{ color: 'var(--text-2)' }}>{fmtBytes(f.size)}</span>
          </Row>
        ))}
      </Section>
    </>
  )
}
