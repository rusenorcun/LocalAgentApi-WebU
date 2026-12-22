import { useQuery } from '@tanstack/react-query'
import { getUsage } from '../../api/admin'
import { fetchAdminSystemStats, fmtStat, fmtUptime, isDiskActive, type SystemStats } from '../../api/system'
import { Advanced, Badge, Empty, Notice, Row, Section, Spinner } from '../../components/ui/kit'

export default function SystemPage() {
  const { data: stats, isError } = useQuery({
    queryKey: ['admin', 'system', 'stats'], queryFn: fetchAdminSystemStats, refetchInterval: 2500,
  })
  if (isError && !stats) return <Notice tone="error">Sistem bilgisi alınamadı.</Notice>
  if (!stats) return <Spinner />
  return (
    <>
      {stats.telemetry_source === 'none' && (
        <div className="mb-6">
          <Notice>
            İşlemci, RAM ve disk ölçülemiyor: uygulama Docker içinde çalıştığı için ana makineyi göremiyor. Ana makinede{' '}
            <code>scripts\start_host_telemetry.bat</code> dosyasını çalıştır.
          </Notice>
        </div>
      )}
      <Gauges s={stats} />
      <LoadedModels s={stats} />
      <Usage />
      <Details s={stats} />
    </>
  )
}

function Gauge({ label, value, percent, note }: { label: string; value: string; percent?: number | null; note: string }) {
  const p = Math.min(Math.max(percent ?? 0, 0), 100)
  const color = p > 85 ? 'var(--error)' : p > 65 ? 'var(--warning)' : 'var(--accent)'
  return (
    <div className="pm-card p-4">
      <div className="text-xs" style={{ color: 'var(--text-2)' }}>{label}</div>
      <div className="text-2xl font-semibold my-1.5 tabular-nums" style={{ color: 'var(--text)', letterSpacing: '-.02em' }}>{value}</div>
      <div className="h-1.5 rounded-full overflow-hidden mb-2" style={{ background: 'var(--surface-3)' }}>
        <div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${p}%`, background: color }} />
      </div>
      <div className="text-xs truncate" title={note} style={{ color: 'var(--text-3)' }}>{note}</div>
    </div>
  )
}

function Gauges({ s }: { s: SystemStats }) {
  const gb = (used?: number | null, total?: number | null) => `${fmtStat(used)} / ${fmtStat(total, ' GB')}`
  return (
    <Section
      bare
      title={<span className="flex items-center gap-2">Ollama <Badge tone={s.ollama_online ? 'success' : 'error'}>{s.ollama_online ? 'Çalışıyor' : 'Kapalı'}</Badge></span>}
      desc={s.ollama_online && s.uptime_seconds != null ? `${fmtUptime(s.uptime_seconds)} süredir açık` : undefined}
    >
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
        <Gauge label="Ekran kartı belleği (VRAM)" value={fmtStat(s.vram_used_gb, ' GB')} percent={s.vram_usage}
          note={`${fmtStat(s.vram_usage, '', '%')} · toplam ${fmtStat(s.vram_total_gb, ' GB')} · GPU yükü ${fmtStat(s.gpu_usage, '', '%')}`} />
        <Gauge label="Bellek (RAM)" value={fmtStat(s.memory_used_gb, ' GB')} percent={s.memory_usage}
          note={`${fmtStat(s.memory_usage, '', '%')} · sistem ${gb(s.system_ram_used_gb, s.memory_total_gb)}`} />
        <Gauge label="İşlemci" value={fmtStat(s.cpu_usage, '', '%')} percent={s.cpu_usage}
          note={`Sistem geneli ${fmtStat(s.system_cpu_usage, '', '%')}`} />
        <Gauge label="Disk" value={fmtStat(s.disk_used_gb, ' GB')} percent={s.disk_usage}
          note={isDiskActive(s)
            ? `Okuma ${fmtStat(s.disk_read_mbs, ' MB/s')} · yazma ${fmtStat(s.disk_write_mbs, ' MB/s')}`
            : `Boş ${fmtStat(s.disk_free_gb, ' GB')} / ${fmtStat(s.disk_total_gb, ' GB')}`} />
      </div>
    </Section>
  )
}

function expiry(iso?: string | null) {
  const ms = iso ? new Date(iso).getTime() - Date.now() : NaN
  if (Number.isNaN(ms)) return ''
  if (ms > 365 * 86_400_000) return ' · süresiz bellekte'
  if (ms <= 0) return ' · boşaltılıyor'
  return ms >= 60_000 ? ` · ${Math.round(ms / 60_000)} dk sonra boşalır` : ` · ${Math.round(ms / 1000)} sn sonra boşalır`
}

function LoadedModels({ s }: { s: SystemStats }) {
  const models = s.running_models ?? []
  return (
    <Section title="Bellekteki modeller">
      {s.is_loading && s.loading_model && <Row label={s.loading_model} desc="Belleğe yükleniyor…" />}
      {models.length === 0 && !s.is_loading && (
        <Empty>{s.ollama_online ? 'Bellekte model yok. İlk mesajda kendiliğinden yüklenir.' : 'Ollama sunucusuna ulaşılamıyor.'}</Empty>
      )}
      {models.map((m) => (
        <Row key={m.name} label={m.name} desc={`${fmtStat(m.size_gb, ' GB')}${expiry(m.expires_at)}`}>
          <span className="text-[13px] tabular-nums" style={{ color: 'var(--text-2)' }}>VRAM {fmtStat(m.vram_gb, ' GB')}</span>
          {m.ram_gb > 0
            ? <Badge tone="warning" title="VRAM'e sığmayan kısım RAM'de çalışır ve yavaşlatır">RAM {m.ram_gb} GB</Badge>
            : <Badge tone="success">Tamamı ekran kartında</Badge>}
        </Row>
      ))}
    </Section>
  )
}

function Usage() {
  const { data } = useQuery({ queryKey: ['admin', 'stats'], queryFn: getUsage, refetchInterval: 30_000 })
  if (!data) return null
  const items: [string, number][] = [
    ['Kullanıcı', data.totals.users], ['Açık oturum', data.activity.active_sessions], ['Sohbet', data.totals.chats],
    ['Mesaj', data.totals.messages], ['Son 24 saat mesaj', data.activity.messages_24h], ['Son 7 gün mesaj', data.activity.messages_7d],
  ]
  return (
    <Section title="Kullanım">
      <dl className="grid grid-cols-2 sm:grid-cols-3 gap-x-4 gap-y-4 py-3 m-0">
        {items.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs" style={{ color: 'var(--text-3)' }}>{label}</dt>
            <dd className="text-lg font-semibold m-0 tabular-nums" style={{ color: 'var(--text)' }}>{value.toLocaleString('tr')}</dd>
          </div>
        ))}
      </dl>
    </Section>
  )
}

function Details({ s }: { s: SystemStats }) {
  const cores = s.cpu_cores_usage ?? []
  const rows: [string, string][] = [
    ['Ekran kartı', s.gpu_name || '—'],
    ['GPU belleği, tüm uygulamalar', fmtStat(s.gpu_memory_used_gb, ' GB')],
    ['Ollama GPU payı', fmtStat(s.ollama_gpu_usage, '', '%')],
    ['Ollama ayrılmış bellek (commit)', fmtStat(s.ram_private_gb, ' GB')],
    ['Ollama süreçleri', `${s.active_processes}${s.process_names?.length ? ` (${s.process_names.join(', ')})` : ''}`],
  ]
  return (
    <Advanced label="Ayrıntılar">
      <Section>
        {rows.map(([label, value]) => (
          <Row key={label} label={label}><span className="text-[13px] tabular-nums" style={{ color: 'var(--text-2)' }}>{value}</span></Row>
        ))}
        {cores.length > 0 && (
          <Row label={`İşlemci çekirdekleri (${cores.length})`} stack>
            <div className="w-full grid gap-1.5" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(28px, 1fr))' }}>
              {cores.map((usage, i) => (
                <div key={i} title={`Çekirdek ${i + 1}: %${usage}`} className="h-12 flex items-end rounded overflow-hidden" style={{ background: 'var(--surface-3)' }}>
                  <div className="w-full transition-[height]" style={{ height: `${Math.max(4, Math.min(100, usage))}%`, background: usage > 85 ? 'var(--error)' : 'var(--accent)' }} />
                </div>
              ))}
            </div>
          </Row>
        )}
      </Section>
    </Advanced>
  )
}
