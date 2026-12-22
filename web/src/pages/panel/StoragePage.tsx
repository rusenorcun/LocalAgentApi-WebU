import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { fmtBytes, getStorage, type StorageReport } from '../../api/storage'
import { getPresets, VIDEO_PRESET } from '../../api/images'

type Tab = 'comfy' | 'ollama' | 'presets' | 'images'
const TABS: { id: Tab; label: string }[] = [
  { id: 'comfy', label: 'ComfyUI dosyaları' },
  { id: 'ollama', label: 'Ollama' },
  { id: 'presets', label: 'Presetler' },
  { id: 'images', label: 'Görseller' },
]

function DiskBar({ disk }: { disk: StorageReport['disk'] }) {
  const total = Math.max(disk.total_gb, 0.0001)
  const parts = [
    { label: 'ComfyUI', gb: disk.comfy_gb, color: 'var(--accent)' },
    { label: 'Ollama', gb: disk.ollama_gb, color: 'var(--success)' },
    { label: 'Görseller', gb: disk.images_gb, color: 'var(--text-3)' },
  ]
  return (
    <div className="pm-card p-4 mb-5">
      <div className="text-sm font-medium mb-1" style={{ color: 'var(--text-3)' }}>Depolama Dağılımı</div>
      <div className="flex flex-wrap items-baseline justify-between gap-2 mb-2.5">
        <span
          className="text-base font-bold tabular-nums"
          style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
        >
          Toplam {disk.total_gb.toFixed(2)} GB
        </span>
        <span
          className="text-xs tabular-nums"
          style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}
        >
          {parts.map((p) => `${p.label} ${p.gb.toFixed(2)} GB`).join(' · ')}
        </span>
      </div>
      <div className="flex h-2.5 rounded-full overflow-hidden" style={{ background: 'var(--surface-2)' }}>
        {parts.map((p) => (
          <div
            key={p.label}
            title={`${p.label}: ${p.gb.toFixed(2)} GB`}
            style={{ width: `${(p.gb / total) * 100}%`, background: p.color }}
          />
        ))}
      </div>
    </div>
  )
}

function Badge({ children, tone }: { children: React.ReactNode; tone: 'ok' | 'warn' | 'muted' }) {
  const color = tone === 'ok' ? 'var(--success)' : tone === 'warn' ? 'var(--error)' : 'var(--text-3)'
  return (
    <span
      className="text-[10.5px] px-2 py-0.5 rounded-full whitespace-nowrap font-medium"
      style={{
        background: `color-mix(in srgb, ${color} 14%, transparent)`,
        color,
        fontFamily: 'var(--font-mono)',
      }}
    >
      {children}
    </span>
  )
}

function Table({ heads, children }: { heads: string[]; children: React.ReactNode }) {
  return (
    <div className="pm-card overflow-x-auto">
      <table className="w-full text-sm" style={{ minWidth: 560, borderCollapse: 'collapse' }}>
        <thead>
          <tr style={{ background: 'var(--surface-2)', borderBottom: '1px solid var(--border)' }}>
            {heads.map((h) => (
              <th
                key={h}
                className="text-left px-4 py-2.5 text-xs font-semibold uppercase tracking-wider"
                style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

const td = 'px-4 py-2.5'

export default function StoragePage() {
  const [tab, setTab] = useState<Tab>('comfy')
  const q = useQuery({ queryKey: ['storage'], queryFn: getStorage, refetchInterval: 60000 })
  const presetsQ = useQuery({
    queryKey: ['image-presets'],
    queryFn: getPresets,
    enabled: tab === 'presets',
    retry: false,
  })

  // Video modeli presets listesinde yer almaz; durumu ayri alanlarla gelir.
  const presetInfo = presetsQ.data
  const presetCards = [
    ...(presetInfo?.presets ?? []),
    ...(presetInfo?.video_available === undefined
      ? []
      : [{
          key: VIDEO_PRESET,
          label: 'LTX-2.5 (video)',
          description: 'Sesli video: metinden ya da görselden',
          sensitive: false,
          available_qualities: presetInfo.video_available ? (presetInfo.video_qualities ?? []) : [],
          missing: presetInfo.video_missing ?? [],
        }]),
  ]

  if (q.isLoading) {
    return (
      <div className="p-6 text-sm" style={{ color: 'var(--text-3)' }}>
        Yükleniyor…
      </div>
    )
  }
  if (q.isError || !q.data) {
    return (
      <div className="p-6 text-sm" style={{ color: 'var(--error)' }}>
        Depolama bilgisi alınamadı.
      </div>
    )
  }
  const d = q.data

  return (
    <div className="anim-fade-up">
      <DiskBar disk={d.disk} />
      <div className="flex gap-1.5 mb-4 flex-wrap">
        {TABS.map((t) => {
          const active = tab === t.id
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className="text-sm px-3.5 py-1.5 rounded-lg font-medium transition-colors cursor-pointer"
              style={{
                background: active ? 'var(--accent)' : 'var(--surface-2)',
                color: active ? 'var(--accent-fg)' : 'var(--text-2)',
                border: '1px solid var(--border)',
              }}
            >
              {t.label}
            </button>
          )
        })}
      </div>

      {tab === 'comfy' && (
        <>
          {d.comfy_source !== 'mount' && (
            <p className="text-xs mb-3" style={{ color: 'var(--text-3)' }}>
              {d.comfy_source === 'api'
                ? 'ComfyUI model klasörü bağlı değil — yalnızca ComfyUI’nin ad listesi gösteriliyor (boyut yok). .env içinde COMFY_MODELS_HOST_DIR verin.'
                : 'ComfyUI model klasörü bağlı değil ve ComfyUI çevrimdışı.'}
            </p>
          )}
          <Table heads={['Klasör', 'Dosya', 'Boyut', 'Kullanan presetler']}>
            {d.comfy.map((f) => (
              <tr
                key={`${f.folder}/${f.name}`}
                style={{ borderTop: '1px solid var(--border)', background: 'var(--surface)' }}
              >
                <td className={td} style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}>
                  {f.folder}
                </td>
                <td className={`${td} break-all`} style={{ color: 'var(--text)' }}>
                  {f.name}
                </td>
                <td className={`${td} tabular-nums`} style={{ color: 'var(--text-2)', fontFamily: 'var(--font-mono)' }}>
                  {fmtBytes(f.size)}
                </td>
                <td className={td}>
                  {f.used_by.length === 0 ? (
                    <Badge tone="muted">kullanılmıyor</Badge>
                  ) : (
                    <div className="flex gap-1 flex-wrap">
                      {f.used_by.map((k) => (
                        <Badge key={k} tone="ok">
                          {k}
                        </Badge>
                      ))}
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
          {d.missing.length > 0 && (
            <div className="pm-card p-4 mt-4">
              <div className="text-sm font-semibold mb-2" style={{ color: 'var(--text)' }}>
                Eksik dosyalar
              </div>
              {d.missing.map((m) => (
                <div
                  key={m.name}
                  className="text-xs flex gap-2 flex-wrap items-center py-0.5"
                  style={{ color: 'var(--text-2)' }}
                >
                  <span className="break-all" style={{ fontFamily: 'var(--font-mono)' }}>
                    {m.name}
                  </span>
                  {m.needed_by.map((k) => (
                    <Badge key={k} tone="warn">
                      {k}
                    </Badge>
                  ))}
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {tab === 'ollama' && (
        <>
          {!d.ollama_online && (
            <p className="text-xs mb-3" style={{ color: 'var(--error)' }}>
              Ollama’ya ulaşılamadı.
            </p>
          )}
          <Table heads={['Model', 'Boyut', 'Durum']}>
            {d.ollama.map((m) => (
              <tr key={m.name} style={{ borderTop: '1px solid var(--border)', background: 'var(--surface)' }}>
                <td className={td} style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}>
                  {m.name}
                </td>
                <td className={`${td} tabular-nums`} style={{ color: 'var(--text-2)', fontFamily: 'var(--font-mono)' }}>
                  {fmtBytes(m.size)}
                </td>
                <td className={td}>
                  {m.loaded ? <Badge tone="ok">bellekte</Badge> : <Badge tone="muted">diskte</Badge>}
                </td>
              </tr>
            ))}
          </Table>
        </>
      )}

      {tab === 'presets' && (
        <div className="grid gap-3" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))' }}>
          {presetsQ.isLoading && (
            <div className="text-sm" style={{ color: 'var(--text-3)' }}>
              Yükleniyor…
            </div>
          )}
          {presetCards.map((p) => {
            const ready = p.available_qualities.length > 0
            return (
              <div key={p.key} className="pm-card p-4">
                <div className="flex items-center gap-2 flex-wrap mb-1">
                  <span className="text-sm font-semibold" style={{ color: 'var(--text)' }}>
                    {p.label}
                  </span>
                  {p.sensitive && <Badge tone="warn">hassas</Badge>}
                  <Badge tone={ready ? 'ok' : 'warn'}>{ready ? 'hazır' : 'eksik'}</Badge>
                </div>
                <div className="text-xs mb-2" style={{ color: 'var(--text-3)' }}>
                  {p.description}
                </div>
                {!ready &&
                  p.missing.map((m) => (
                    <div
                      key={m}
                      className="text-xs break-all"
                      style={{ color: 'var(--error)', fontFamily: 'var(--font-mono)' }}
                    >
                      {m}
                    </div>
                  ))}
                {ready && (
                  <div className="text-xs" style={{ color: 'var(--text-2)' }}>
                    Kaliteler: {p.available_qualities.join(', ')}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      {tab === 'images' && (
        <div className="pm-card p-4 text-sm tabular-nums" style={{ color: 'var(--text-2)' }}>
          {d.images.count} görsel ve video · {fmtBytes(d.images.size)} (önizleme ve küçük resimler dahil)
        </div>
      )}
    </div>
  )
}
