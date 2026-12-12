import { api } from './client'

// Sistem izleci metrikleri — GET /api/v2/system/stats (giriş yapmış kullanıcı)
// Ölçülemeyen değerler null gelir (ör. ana makine telemetrisi kapalıyken) — UI "—" gösterir.
export interface SystemStats {
  telemetry_source?: 'host' | 'local' | 'none' | null
  cpu_usage: number | null
  cpu_count?: number | null
  cpu_cores_usage?: number[] | null
  system_cpu_usage?: number | null
  memory_usage: number | null
  memory_used_gb?: number | null
  memory_total_gb?: number | null
  ram_private_gb?: number | null
  system_ram_used_gb?: number | null
  system_ram_usage_percent?: number | null
  vram_usage?: number | null
  vram_used_gb?: number | null
  vram_used_mb?: number | null
  vram_total_gb?: number | null
  vram_total_mb?: number | null
  gpu_usage?: number | null
  ollama_gpu_usage?: number | null
  gpu_name?: string | null
  gpu_memory_used_gb?: number | null
  disk_usage: number | null
  disk_used_gb?: number | null
  disk_total_gb?: number | null
  disk_free_gb?: number | null
  disk_read_mbs?: number | null
  disk_write_mbs?: number | null
  active_processes: number
  process_names?: string[] | null
  running_model: string | null
  running_models?: Array<{
    name: string
    vram_gb: number
    ram_gb: number
    size_gb?: number
    expires_at?: string | null
  }> | null
  ollama_online?: boolean
  uptime_seconds?: number | null
  platform?: string | null
  is_loading?: boolean | null
  loading_model?: string | null
}

/** null/undefined → "—", aksi halde önek + değer + sonek */
export const fmtStat = (v: number | null | undefined, suffix = '', prefix = '') =>
  v == null || Number.isNaN(v) ? '—' : `${prefix}${v}${suffix}`

/** Saniyeyi "2g 3s", "4s 12d", "35d", "20sn" biçimine çevirir */
export const fmtUptime = (sec?: number | null) => {
  if (sec == null || sec < 0) return '—'
  const d = Math.floor(sec / 86400)
  const h = Math.floor((sec % 86400) / 3600)
  const m = Math.floor((sec % 3600) / 60)
  if (d > 0) return `${d}g ${h}s`
  if (h > 0) return `${h}s ${m}d`
  if (m > 0) return `${m}d`
  return `${Math.floor(sec)}sn`
}

/** Disk okuma/yazma hızı model yüklemesi gibi belirgin bir akış gösteriyor mu */
export const isDiskActive = (s?: Partial<SystemStats>) =>
  Boolean(s?.is_loading || (s?.disk_read_mbs ?? 0) >= 5 || (s?.disk_write_mbs ?? 0) >= 5)

export interface SystemModelItem {
  name: string
  size: number
  size_gb: number
  vram_used: number
  vram_used_mb: number
  vram_used_gb: number
  ram_used: number
  ram_used_mb: number
  ram_used_gb: number
  vram_total: number
  is_loaded: boolean
  expires_at?: string | null
}

export const fetchSystemStats = () =>
  api.get<SystemStats>('/api/v2/system/stats').then((r) => r.data)
