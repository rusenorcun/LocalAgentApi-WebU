import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  RefreshCw,
  Loader2,
  Settings,
  Cpu,
  HardDrive,
  Activity,
  Server,
  Zap,
  SlidersHorizontal,
  Layers,
  ChevronDown,
  ChevronUp,
  AlertTriangle,
} from 'lucide-react'
import { api } from '../../api/client'
import { useAuthStore } from '../../store/authStore'
import { fmtStat, fmtUptime, isDiskActive, type SystemStats } from '../../api/system'

export default function SystemMonitorPage() {
  const navigate = useNavigate()
  const role = useAuthStore((s) => s.role)
  const isAdmin = role === 'admin'

  const [showPerCoreCpu, setShowPerCoreCpu] = useState<boolean>(() => {
    try {
      return localStorage.getItem('localagent_monitor_show_per_core') === 'true'
    } catch {
      return false
    }
  })

  const [showDetailedMemory, setShowDetailedMemory] = useState<boolean>(() => {
    try {
      return localStorage.getItem('localagent_monitor_show_detailed_mem') === 'true'
    } catch {
      return false
    }
  })

  const [showOptionsBar, setShowOptionsBar] = useState<boolean>(false)

  useEffect(() => {
    try {
      localStorage.setItem('localagent_monitor_show_per_core', String(showPerCoreCpu))
    } catch {}
  }, [showPerCoreCpu])

  useEffect(() => {
    try {
      localStorage.setItem('localagent_monitor_show_detailed_mem', String(showDetailedMemory))
    } catch {}
  }, [showDetailedMemory])

  const statsQ = useQuery<SystemStats>({
    queryKey: ['admin', 'system', 'stats'],
    queryFn: () => api.get('/api/v2/admin/system/stats').then((r) => r.data),
    enabled: isAdmin,
    refetchInterval: 2500,
  })

  if (!isAdmin) {
    return (
      <div className="flex flex-col items-center py-12">
        <Badge tone="warn">Yönetici girişi gerekli</Badge>
      </div>
    )
  }

  if (statsQ.isLoading) {
    return (
      <div className="flex flex-col items-center justify-center py-20 gap-3" style={{ color: 'var(--text-2)' }}>
        <Loader2 className="animate-spin" size={32} />
        <span className="text-sm font-medium">Ollama sistem metrikleri yükleniyor...</span>
      </div>
    )
  }

  const stats = statsQ.data ?? ({} as Partial<SystemStats>)

  const gaugeColor = (usage?: number | null) => {
    const u = usage ?? 0
    if (u > 85) return 'var(--error)'
    if (u > 65) return 'var(--warning)'
    return 'var(--success)'
  }

  const diskActive = isDiskActive(stats)
  const coreUsages = stats.cpu_cores_usage ?? []
  const runningModels = stats.running_models ?? []
  const noTelemetry = stats.telemetry_source === 'none'
  const statusTone = stats.ollama_online ? 'var(--success)' : 'var(--error)'

  return (
    <div className="flex flex-col gap-5 w-full anim-fade-up">
      {/* ── Üst Başlık & Ollama Durumu ───────────────────────────────── */}
      <div className="pm-card flex flex-wrap items-center justify-between gap-3 p-4">
        <div className="flex items-center gap-3">
          <div
            className="w-10 h-10 rounded-xl grid place-items-center shrink-0"
            style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
          >
            <Activity size={20} />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-[16px] font-bold m-0" style={{ color: 'var(--text)' }}>
                Ollama Süreç Monitörü
              </h2>
              <span
                className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium"
                style={{
                  background: `color-mix(in srgb, ${statusTone} 14%, transparent)`,
                  color: statusTone,
                  fontFamily: 'var(--font-mono)',
                }}
              >
                <span
                  className={`size-1.5 rounded-full ${stats.ollama_online ? 'animate-pulse' : ''}`}
                  style={{ background: statusTone }}
                />
                {stats.ollama_online
                  ? `Çalışıyor${stats.uptime_seconds != null ? ` · ${fmtUptime(stats.uptime_seconds)}` : ''}`
                  : 'Ollama Kapalı'}
              </span>
            </div>
            <p className="text-[12px] m-0 mt-0.5" style={{ color: 'var(--text-3)' }}>
              Bilgisayarınızdaki Ollama süreçlerinin (CPU, RAM, GPU/VRAM ve Disk) gerçek kaynak kullanımı
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            onClick={() => setShowOptionsBar((v) => !v)}
            title="Gösterim Seçenekleri & Ekstra Özellikler"
            className="pm-btn-ghost px-3 py-1.5 text-[12.5px]"
            style={{
              background: showOptionsBar ? 'var(--accent-soft)' : 'var(--surface)',
              color: showOptionsBar ? 'var(--accent)' : 'var(--text-2)',
            }}
          >
            <SlidersHorizontal size={13} />
            <span>Gösterim Menüsü</span>
            {showOptionsBar ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          </button>

          <button
            type="button"
            onClick={() => statsQ.refetch()}
            title="Verileri Yenile"
            className="pm-btn-ghost px-3 py-1.5 text-[12.5px]"
          >
            <RefreshCw size={13} className={statsQ.isFetching ? 'animate-spin' : ''} />
            <span>Yenile</span>
          </button>

          <button
            type="button"
            onClick={() => navigate('/admin/models')}
            title="Modeller Sayfasına Git"
            className="pm-btn-primary px-3.5 py-1.5 text-[12.5px]"
          >
            <Settings size={14} />
            <span>Ayarlar (Modeller)</span>
          </button>
        </div>
      </div>

      {/* ── İsteğe Bağlı Gösterim Menüsü ─────────────────────────────── */}
      {showOptionsBar && (
        <div
          className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-[10px] text-[13px]"
          style={{ border: '1px solid var(--border)', background: 'var(--surface-2)' }}
        >
          <div className="flex items-center gap-2 font-medium" style={{ color: 'var(--text)' }}>
            <Layers size={16} style={{ color: 'var(--accent)' }} />
            <span>Ekstra Gösterim Özellikleri:</span>
          </div>

          <div className="flex flex-wrap items-center gap-4">
            <label className="flex items-center gap-2 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={showPerCoreCpu}
                onChange={(e) => setShowPerCoreCpu(e.target.checked)}
                className="size-4 rounded cursor-pointer"
              />
              <span style={{ color: showPerCoreCpu ? 'var(--text)' : 'var(--text-3)' }}>
                Çekirdek Başına CPU Dağılımı ({stats.cpu_count ?? 0} Çekirdek)
              </span>
            </label>

            <label className="flex items-center gap-2 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={showDetailedMemory}
                onChange={(e) => setShowDetailedMemory(e.target.checked)}
                className="size-4 rounded cursor-pointer"
              />
              <span style={{ color: showDetailedMemory ? 'var(--text)' : 'var(--text-3)' }}>
                Detaylı Bellek Dağılımı (Görev Yöneticisi Karşılaştırması)
              </span>
            </label>
          </div>
        </div>
      )}

      {noTelemetry && (
        <div
          className="flex items-start gap-2.5 p-3.5 rounded-[10px] text-[12.5px]"
          style={{
            border: '1px solid var(--warning)',
            background: 'color-mix(in srgb, var(--warning) 8%, var(--surface))',
            color: 'var(--text-2)',
          }}
        >
          <AlertTriangle size={16} className="shrink-0 mt-0.5" style={{ color: 'var(--warning)' }} />
          <div>
            <div className="font-semibold" style={{ color: 'var(--text)' }}>
              Ana makine telemetrisi çalışmıyor
            </div>
            Uygulama Docker içinde çalıştığı için Windows&apos;taki Ollama süreçlerini doğrudan göremez; CPU, RAM, disk
            hızı ve çalışma süresi ölçülemiyor. Ana makinede <code>scripts\start_host_telemetry.bat</code> dosyasını
            çalıştırın. VRAM ve GPU değerleri Ollama/nvidia-smi üzerinden gelmeye devam eder.
          </div>
        </div>
      )}

      {/* ── Kaynak Metrikleri (Ollama Odaklı) ───────────────────────── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <Card>
          <div className="flex items-center justify-between text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
            <span className="pm-kicker">Ollama CPU</span>
            <Cpu size={14} style={{ color: 'var(--accent)' }} />
          </div>
          <div
            className="text-2xl font-bold my-2 tabular-nums"
            style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
          >
            {fmtStat(stats.cpu_usage, '', '%')}
          </div>
          <div className="w-full rounded-full h-1.5 mb-1.5 overflow-hidden" style={{ background: 'var(--surface-2)' }}>
            <div
              className="h-full rounded-full transition-all duration-500"
              style={{ width: `${Math.min(stats.cpu_usage ?? 0, 100)}%`, background: gaugeColor(stats.cpu_usage) }}
            />
          </div>
          <div className="text-[11px] truncate" style={{ color: 'var(--text-3)' }}>
            {stats.cpu_count ? `${stats.cpu_count} Çekirdek · ` : ''}
            Sistem geneli {fmtStat(stats.system_cpu_usage, '', '%')}
          </div>
        </Card>

        <Card>
          <div className="flex items-center justify-between text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
            <span className="pm-kicker">Ollama RAM</span>
            <Server size={14} style={{ color: 'var(--accent)' }} />
          </div>
          <div
            className="text-2xl font-bold my-2 tabular-nums"
            style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
          >
            {stats.memory_used_gb != null ? `${stats.memory_used_gb} GB` : '—'}
          </div>
          <div className="w-full rounded-full h-1.5 mb-1.5 overflow-hidden" style={{ background: 'var(--surface-2)' }}>
            <div
              className="h-full rounded-full transition-all duration-500"
              style={{ width: `${Math.min(stats.memory_usage ?? 0, 100)}%`, background: gaugeColor(stats.memory_usage) }}
            />
          </div>
          <div className="text-[11px] truncate" style={{ color: 'var(--text-3)' }}>
            {fmtStat(stats.memory_usage, '', '%')} · Sistem {fmtStat(stats.memory_total_gb, ' GB')}
          </div>
        </Card>

        <Card>
          <div className="flex items-center justify-between text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
            <span className="pm-kicker">Ollama VRAM & GPU</span>
            <Zap size={14} style={{ color: 'var(--accent)' }} />
          </div>
          <div className="flex flex-wrap items-baseline justify-between my-2 gap-1">
            <span
              className="text-2xl font-bold tabular-nums"
              style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
            >
              {stats.vram_used_gb != null ? `${stats.vram_used_gb} GB` : '—'}
            </span>
            <span
              className="px-2 py-0.5 rounded text-[11.5px] font-bold tabular-nums"
              style={{
                background: 'var(--accent-soft)',
                color: 'var(--accent)',
                fontFamily: 'var(--font-mono)',
              }}
              title={`${stats.gpu_name ?? 'GPU'} toplam yükü${
                stats.ollama_gpu_usage != null ? ` · Ollama payı %${stats.ollama_gpu_usage}` : ''
              }`}
            >
              GPU {fmtStat(stats.gpu_usage, '', '%')}
            </span>
          </div>
          <div className="w-full rounded-full h-1.5 mb-1.5 overflow-hidden" style={{ background: 'var(--surface-2)' }}>
            <div
              className="h-full rounded-full transition-all duration-500"
              style={{ width: `${Math.min(stats.vram_usage ?? 0, 100)}%`, background: gaugeColor(stats.vram_usage) }}
            />
          </div>
          <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--text-3)' }}>
            <span className="truncate">
              {fmtStat(stats.vram_usage, '', '%')} · Toplam {fmtStat(stats.vram_total_gb, ' GB')}
            </span>
            <span className="shrink-0 ml-1" title="GPU'daki toplam bellek kullanımı (Ollama dışı uygulamalar dahil)">
              GPU: {fmtStat(stats.gpu_memory_used_gb, ' GB')}
            </span>
          </div>
        </Card>

        <Card>
          <div className="flex items-center justify-between text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
            <span className="pm-kicker">Ollama Disk & I/O</span>
            <HardDrive size={14} style={{ color: 'var(--accent)' }} />
          </div>
          <div
            className="text-2xl font-bold my-2 tabular-nums"
            style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
          >
            {diskActive ? fmtStat(stats.disk_read_mbs, ' MB/s') : fmtStat(stats.disk_used_gb, ' GB')}
          </div>
          <div className="w-full rounded-full h-1.5 mb-1.5 overflow-hidden" style={{ background: 'var(--surface-2)' }}>
            <div
              className={`h-full rounded-full transition-all duration-500 ${diskActive ? 'animate-pulse' : ''}`}
              style={{
                width: diskActive ? '100%' : `${Math.min(stats.disk_usage ?? 0, 100)}%`,
                background: diskActive ? 'var(--warning)' : gaugeColor(stats.disk_usage),
              }}
            />
          </div>
          <div className="text-[11px] truncate" style={{ color: diskActive ? 'var(--warning)' : 'var(--text-3)' }}>
            {diskActive
              ? `Okuma ${fmtStat(stats.disk_read_mbs, ' MB/s')} · Yazma ${fmtStat(stats.disk_write_mbs, ' MB/s')}${
                  stats.is_loading && stats.loading_model ? ` · ${stats.loading_model}` : ''
                }`
              : `Modeller ${fmtStat(stats.disk_usage, '', '%')} · Boş ${fmtStat(stats.disk_free_gb, ' GB')} / ${fmtStat(stats.disk_total_gb, ' GB')}`}
          </div>
        </Card>
      </div>

      {/* ── İşlemci Çekirdeği Başına Yük ─────────────────────────────── */}
      {showPerCoreCpu && (
        <Card>
          <div
            className="flex flex-wrap items-center justify-between gap-2 mb-3 pb-2"
            style={{ borderBottom: '1px solid var(--border)' }}
          >
            <div className="flex items-center gap-2">
              <Cpu size={16} style={{ color: 'var(--accent)' }} />
              <div className="text-[14px] font-semibold" style={{ color: 'var(--text)' }}>
                İşlemci Çekirdek Yük Dağılımı ({coreUsages.length || stats.cpu_count || 0} Mantıksal Çekirdek)
              </div>
            </div>
            <span className="text-[11.5px]" style={{ color: 'var(--text-3)' }}>
              Her çekirdeğin anlık kullanım yüzdesi
            </span>
          </div>

          {coreUsages.length > 0 ? (
            <div className="grid grid-cols-4 sm:grid-cols-7 md:grid-cols-14 gap-2">
              {coreUsages.map((usage, idx) => (
                <div
                  key={idx}
                  className="flex flex-col items-center justify-between p-2 rounded-lg text-center"
                  style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
                >
                  <span className="text-[10px] font-semibold" style={{ color: 'var(--text-3)' }}>
                    Ç{idx + 1}
                  </span>

                  <div
                    className="w-full rounded-full h-12 my-1.5 flex flex-col justify-end p-0.5 overflow-hidden"
                    style={{ background: 'var(--border)' }}
                  >
                    <div
                      className="w-full rounded-full transition-all duration-300"
                      style={{
                        height: `${Math.max(6, Math.min(100, usage))}%`,
                        background: gaugeColor(usage),
                      }}
                    />
                  </div>

                  <span
                    className="text-[11px] font-bold tabular-nums"
                    style={{
                      fontFamily: 'var(--font-mono)',
                      color: usage > 70 ? 'var(--error)' : usage > 40 ? 'var(--warning)' : 'var(--text)',
                    }}
                  >
                    %{usage}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <div className="text-center py-4 text-[12.5px]" style={{ color: 'var(--text-3)' }}>
              Çekirdek kullanım verisi toplanıyor...
            </div>
          )}
        </Card>
      )}

      {/* ── Detaylı Bellek Dağılımı ──────────────────────────────────── */}
      {showDetailedMemory && (
        <Card>
          <div
            className="flex flex-wrap items-center justify-between gap-2 mb-3 pb-2"
            style={{ borderBottom: '1px solid var(--border)' }}
          >
            <div className="flex items-center gap-2">
              <Server size={16} style={{ color: 'var(--accent)' }} />
              <div className="text-[14px] font-semibold" style={{ color: 'var(--text)' }}>
                Detaylı Bellek &amp; Donanım Ayrımı (Görev Yöneticisi)
              </div>
            </div>
            <span className="text-[11.5px]" style={{ color: 'var(--text-3)' }}>
              Çalışma Kümesi ve Donanım Katmanları
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-[13px]">
            <div className="p-3 rounded-[10px]" style={{ background: 'var(--surface-2)' }}>
              <div className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>
                Ollama Çalışma Kümesi (WS)
              </div>
              <div
                className="text-lg font-bold mt-1 tabular-nums"
                style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
              >
                {stats.memory_used_gb != null ? `${stats.memory_used_gb} GB` : '—'}
              </div>
              <div className="text-[10px] mt-0.5" style={{ color: 'var(--text-3)' }}>
                Görev Yöneticisi &apos;Bellek&apos; sütunu
              </div>
            </div>

            <div className="p-3 rounded-[10px]" style={{ background: 'var(--surface-2)' }}>
              <div className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>
                Ayrılmış Özel Bellek (Commit)
              </div>
              <div
                className="text-lg font-bold mt-1 tabular-nums"
                style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
              >
                {stats.ram_private_gb != null ? `${stats.ram_private_gb} GB` : '—'}
              </div>
              <div className="text-[10px] mt-0.5" style={{ color: 'var(--text-3)' }}>
                Sürece tahsis edilen özel boyut
              </div>
            </div>

            <div className="p-3 rounded-[10px]" style={{ background: 'var(--surface-2)' }}>
              <div className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>
                Windows Sistem Toplam RAM
              </div>
              <div
                className="text-lg font-bold mt-1 tabular-nums"
                style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
              >
                {stats.system_ram_used_gb != null
                  ? `${stats.system_ram_used_gb} / ${stats.memory_total_gb} GB`
                  : fmtStat(stats.memory_total_gb, ' GB')}
              </div>
              <div className="text-[10px] mt-0.5" style={{ color: 'var(--text-3)' }}>
                {stats.system_ram_usage_percent != null
                  ? `%${stats.system_ram_usage_percent} genel kullanım`
                  : 'Fiziksel RAM'}
              </div>
            </div>

            <div className="p-3 rounded-[10px]" style={{ background: 'var(--surface-2)' }}>
              <div className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>
                Ayrılmış GPU VRAM
              </div>
              <div
                className="text-lg font-bold mt-1 tabular-nums"
                style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
              >
                {stats.vram_used_gb != null ? `${stats.vram_used_gb} / ${fmtStat(stats.vram_total_gb)} GB` : '—'}
              </div>
              <div className="text-[10px] mt-0.5" style={{ color: 'var(--text-3)' }}>
                {fmtStat(stats.vram_usage, '', '%')} VRAM · {fmtStat(stats.gpu_usage, '', '%')} GPU Yükü
              </div>
            </div>
          </div>
        </Card>
      )}

      {/* ── Bellekteki Model(ler) ────────────────────────────────────── */}
      {runningModels.length > 0 ? (
        <Card>
          <div
            className="flex flex-wrap items-center justify-between gap-2 mb-3 pb-2"
            style={{ borderBottom: '1px solid var(--border)' }}
          >
            <div className="flex items-center gap-2 shrink-0">
              <span
                className="size-2 rounded-full animate-pulse"
                style={{ background: 'var(--success)' }}
              />
              <div className="text-[14px] font-semibold" style={{ color: 'var(--text)' }}>
                {runningModels.length > 1
                  ? `Bellekteki Modeller (${runningModels.length})`
                  : 'Bellekteki Aktif Model'}
              </div>
            </div>
            <span className="text-[11.5px] truncate" style={{ color: 'var(--text-3)' }}>
              {stats.active_processes} süreç
              {stats.process_names?.length ? ` · ${stats.process_names.join(', ')}` : ''}
            </span>
          </div>

          <div className="flex flex-col gap-3">
            {runningModels.map((m) => {
              const gpuShare = m.size_gb ? Math.round((m.vram_gb / m.size_gb) * 100) : null
              return (
                <div key={m.name} className="grid grid-cols-2 md:grid-cols-4 gap-3 text-[13px]">
                  <div
                    className="p-2.5 rounded-[10px] col-span-2 md:col-span-1 min-w-0"
                    style={{ background: 'var(--surface-2)' }}
                  >
                    <div className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>
                      Model
                    </div>
                    <div
                      className="text-base font-bold mt-1 truncate"
                      title={m.name}
                      style={{ color: 'var(--accent)', fontFamily: 'var(--font-mono)' }}
                    >
                      {m.name}
                    </div>
                    <div className="text-[10px] mt-0.5" style={{ color: 'var(--text-3)' }}>
                      {fmtStat(m.size_gb, ' GB')} toplam
                      {m.expires_at ? ` · ${fmtExpiry(m.expires_at)}` : ''}
                    </div>
                  </div>

                  <div className="p-2.5 rounded-[10px]" style={{ background: 'var(--surface-2)' }}>
                    <div className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>
                      VRAM (GPU)
                    </div>
                    <div
                      className="text-base font-bold mt-1 tabular-nums"
                      style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
                    >
                      {fmtStat(m.vram_gb, ' GB')}
                    </div>
                    <div className="text-[10px] mt-0.5" style={{ color: 'var(--text-3)' }}>
                      {gpuShare != null ? `Modelin %${gpuShare}'i GPU'da` : 'GPU bellek payı'}
                    </div>
                  </div>

                  <div className="p-2.5 rounded-[10px]" style={{ background: 'var(--surface-2)' }}>
                    <div className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>
                      RAM (CPU)
                    </div>
                    <div
                      className="text-base font-bold mt-1 tabular-nums"
                      style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
                    >
                      {fmtStat(m.ram_gb, ' GB')}
                    </div>
                    <div className="text-[10px] mt-0.5" style={{ color: 'var(--text-3)' }}>
                      {m.ram_gb > 0 ? "VRAM'e sığmayan kısım" : 'Tamamen GPU üzerinde'}
                    </div>
                  </div>

                  <div className="p-2.5 rounded-[10px]" style={{ background: 'var(--surface-2)' }}>
                    <div className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>
                      Ollama GPU Yükü
                    </div>
                    <div
                      className="text-base font-bold mt-1 tabular-nums"
                      style={{ color: 'var(--text)', fontFamily: 'var(--font-mono)' }}
                    >
                      {fmtStat(stats.ollama_gpu_usage ?? stats.gpu_usage, '', '%')}
                    </div>
                    <div className="text-[10px] mt-0.5 truncate" style={{ color: 'var(--text-3)' }}>
                      {stats.ollama_gpu_usage != null
                        ? `GPU toplam ${fmtStat(stats.gpu_usage, '', '%')}`
                        : stats.gpu_name || 'Hesaplama çekirdeği'}
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        </Card>
      ) : (
        <div
          className="rounded-[12px] p-5 text-center text-[13px]"
          style={{
            border: '1px dashed var(--border)',
            color: 'var(--text-3)',
            background: 'var(--surface)',
          }}
        >
          {stats.ollama_online
            ? 'Şu anda bellekte aktif model bulunmuyor (Ollama bekleme modunda). Bir istem gönderildiğinde model otomatik olarak belleğe alınacaktır.'
            : "Ollama sunucusuna ulaşılamıyor. Ana makinede Ollama'nın çalıştığından emin olun."}
        </div>
      )}
    </div>
  )
}

function fmtExpiry(iso: string) {
  const ms = new Date(iso).getTime() - Date.now()
  if (Number.isNaN(ms)) return ''
  if (ms > 365 * 86400 * 1000) return 'süresiz bellekte'
  if (ms <= 0) return 'boşaltılıyor'
  const min = Math.round(ms / 60000)
  return min >= 1 ? `${min} dk sonra boşalır` : `${Math.round(ms / 1000)} sn sonra boşalır`
}

function Card({ children }: { children: React.ReactNode }) {
  return <div className="pm-card p-4 md:p-5">{children}</div>
}

function Badge({
  children,
  tone,
}: {
  children: React.ReactNode
  tone?: 'warn' | 'info' | 'success' | 'danger'
}) {
  const colorMap = {
    warn: 'var(--warning)',
    info: 'var(--info)',
    success: 'var(--success)',
    danger: 'var(--error)',
  }
  const color = colorMap[tone || 'info']
  return (
    <span
      className="px-2 py-0.5 rounded text-[11px] font-medium"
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
