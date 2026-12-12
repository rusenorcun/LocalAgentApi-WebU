import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Activity, Server } from 'lucide-react'
import { fetchSystemStats, fmtStat, fmtUptime, isDiskActive } from '../../api/system'

export default function SystemMonitorCard() {
  const { t } = useTranslation()

  const q = useQuery({
    queryKey: ['system', 'stats'],
    queryFn: fetchSystemStats,
    refetchInterval: 3000,
  })

  const s = q.data
  const cpu = s?.cpu_usage
  const memPct = s?.memory_usage
  const vramPct = s?.vram_usage
  const isDiskLoading = isDiskActive(s)

  const gaugeColor = (v?: number | null) => {
    const u = v ?? 0
    if (u > 85) return 'var(--error)'
    if (u > 65) return 'var(--warning)'
    return 'var(--success)'
  }

  const onlineTone = s?.ollama_online ? 'var(--success)' : 'var(--error)'

  return (
    <div className="pm-card p-4 mb-6">
      {/* Başlık + durum */}
      <div className="flex items-center justify-between gap-2 mb-4">
        <div className="flex items-center gap-2.5 min-w-0">
          <Activity size={16} className="flex-none" style={{ color: 'var(--accent)' }} />
          <div className="min-w-0">
            <div className="text-[14px] font-semibold leading-tight" style={{ color: 'var(--text)' }}>
              Ollama Kaynak İzleyici
            </div>
            <div className="text-[10.5px] truncate" style={{ color: 'var(--text-3)' }}>
              Bilgisayarınızdaki Ollama süreçlerinin anlık CPU, RAM, VRAM ve Disk kullanımı
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2 flex-none">
          <span
            className="px-2 py-0.5 rounded text-[10px] font-medium whitespace-nowrap"
            style={{
              background: `color-mix(in srgb, ${onlineTone} 14%, transparent)`,
              color: onlineTone,
              fontFamily: 'var(--font-mono)',
            }}
          >
            {s?.ollama_online ? 'Ollama Aktif' : 'Ollama Kapalı'}
          </span>
          <span
            className="flex items-center gap-1 text-[10px] whitespace-nowrap"
            style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}
          >
            <span
              className={`inline-block size-1.5 rounded-full ${q.isError ? '' : 'animate-pulse'}`}
              style={{ background: q.isError ? 'var(--error)' : 'var(--success)' }}
            />
            {t('settings.monitor.live', 'Canlı')}
          </span>
        </div>
      </div>

      {/* Kaynak göstergeleri (4'lü grid) */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Gauge
          label="Ollama CPU"
          valueDisplay={cpu != null ? `%${cpu}` : '—'}
          barPercent={cpu ?? 0}
          color={gaugeColor(cpu)}
          detail={s?.cpu_count ? `${s.cpu_count} Çekirdek · Sistem ${fmtStat(s.system_cpu_usage, '', '%')}` : undefined}
        />
        <Gauge
          label="Ollama RAM"
          valueDisplay={fmtStat(s?.memory_used_gb, ' GB')}
          barPercent={memPct ?? 0}
          color={gaugeColor(memPct)}
          detail={s?.memory_total_gb != null ? `${fmtStat(memPct, '', '%')} (${s.memory_total_gb} GB)` : undefined}
        />
        <Gauge
          label="Ollama VRAM"
          valueDisplay={fmtStat(s?.vram_used_gb, ' GB')}
          barPercent={vramPct ?? 0}
          color={gaugeColor(vramPct)}
          detail={s?.vram_total_gb != null ? `${fmtStat(vramPct, '', '%')} (${s.vram_total_gb} GB)` : undefined}
        />
        <Gauge
          label="Ollama Disk"
          valueDisplay={isDiskLoading ? fmtStat(s?.disk_read_mbs, ' MB/s') : fmtStat(s?.disk_used_gb, ' GB')}
          barPercent={isDiskLoading ? 100 : (s?.disk_usage ?? 0)}
          color={isDiskLoading ? 'var(--warning)' : gaugeColor(s?.disk_usage)}
          detail={
            isDiskLoading
              ? `Okuma hızı · Yazma ${fmtStat(s?.disk_write_mbs, ' MB/s')}`
              : `Modeller: ${fmtStat(s?.disk_usage, '', '%')}`
          }
        />
      </div>

      {/* LLM Kaynak Kullanımı / Çalışan Model */}
      {s?.running_model && (
        <div className="mt-4 pt-3" style={{ borderTop: '1px solid var(--border)' }}>
          <div className="flex items-center gap-2 mb-2">
            <Server size={15} style={{ color: 'var(--accent)' }} />
            <div className="text-[13px] font-semibold" style={{ color: 'var(--text)' }}>
              Bellekteki Model:{' '}
              <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--accent)' }}>
                {s.running_model}
              </span>
            </div>
          </div>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
            <MiniStat label="VRAM" value={fmtStat(s.vram_used_gb, ' GB')} mono />
            <MiniStat label="Ollama RAM" value={fmtStat(s.memory_used_gb, ' GB')} mono />
            <MiniStat label="Ollama GPU Yükü" value={fmtStat(s.ollama_gpu_usage ?? s.gpu_usage, '', '%')} mono />
            <MiniStat label="Disk Okuma" value={fmtStat(s.disk_read_mbs, ' MB/s')} mono />
          </div>
        </div>
      )}

      {/* Performans istatistikleri */}
      <div className="grid grid-cols-3 gap-2 mt-4 pt-3" style={{ borderTop: '1px solid var(--border)' }}>
        <MiniStat label="Ollama Çalışma Süresi" value={fmtUptime(s?.uptime_seconds)} />
        <MiniStat
          label="Ollama Süreçleri"
          value={s?.active_processes != null ? `${s.active_processes} Süreç` : '—'}
        />
        <MiniStat label="GPU Kullanımı" value={fmtStat(s?.gpu_usage, '', '%')} mono />
      </div>

      {/* Hata durumu */}
      {q.isError && (
        <div
          className="flex items-center justify-between mt-3 pt-2 text-[11px]"
          style={{ borderTop: '1px solid var(--border)', color: 'var(--error)' }}
        >
          <span>Metrikler alınamadı</span>
          <button
            type="button"
            onClick={() => q.refetch()}
            className="text-[11px] font-medium hover:underline"
            style={{ background: 'transparent', border: 'none', cursor: 'pointer', color: 'var(--error)', padding: 0 }}
          >
            Tekrar dene
          </button>
        </div>
      )}
    </div>
  )
}

function Gauge({
  label,
  valueDisplay,
  barPercent,
  color,
  detail,
}: {
  label: string
  valueDisplay: string
  barPercent: number
  color: string
  detail?: string
}) {
  return (
    <div className="min-w-0">
      <div className="pm-kicker">{label}</div>
      <div
        className="text-lg font-bold mt-1 tabular-nums"
        style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
      >
        {valueDisplay}
      </div>
      <div className="w-full h-1.5 rounded-full mt-1.5 overflow-hidden" style={{ background: 'var(--surface-2)' }}>
        <div
          className="h-full rounded-full transition-all duration-500"
          style={{ width: `${Math.min(Math.max(barPercent, 0), 100)}%`, background: color }}
        />
      </div>
      {detail && (
        <div className="text-[10px] mt-1 truncate" style={{ color: 'var(--text-3)' }}>
          {detail}
        </div>
      )}
    </div>
  )
}

function MiniStat({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="min-w-0">
      <div className="text-[9px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-3)' }}>
        {label}
      </div>
      <div
        className="text-[12px] font-medium mt-0.5 truncate tabular-nums"
        title={value}
        style={{ color: 'var(--text)', fontFamily: mono ? 'var(--font-mono)' : undefined }}
      >
        {value}
      </div>
    </div>
  )
}
