import { api } from './client'

export type PresetKey = 'zimage' | 'qwen' | 'qwen21' | 'juggernaut'
// Video modeli yalnız iş nesnelerinde görünür; görsel preseti olarak seçilemez.
export const VIDEO_PRESET = 'ltx25'
export type JobPresetKey = PresetKey | typeof VIDEO_PRESET
export type Quality = 'fast' | 'quality' | 'max'
export type Aspect = '1:1' | '3:4' | '4:3' | '16:9' | '9:16'
export type JobStatus = 'queued' | 'running' | 'done' | 'error' | 'cancelled'
export interface LoraRef { name: string; strength: number }
export interface PresetInfo {
  key: PresetKey; label: string; description: string; aspects: Aspect[]
  supports_negative: boolean; available_qualities: Quality[]; missing: string[]; sensitive?: boolean
  supports_edit?: boolean
}
/** Üretim kipi (görsel/düzenle/video). Kuralların tek kaynağı server/services/image_modes.py MODES. */
export interface ModeInfo {
  key: JobMode; label: string; available: boolean; missing: string[]
  qualities: Quality[]
  /** Boş: oran kaynak görselden gelir */
  aspects: Aspect[]
  /** Saniye; boş: süre seçilmez */
  durations: number[]
  /** 0: kaynak görsel kullanılamaz */
  max_sources: number
  source_required: boolean
  /** Model, negatif istem ve LoRA seçilebilir */
  pick_preset: boolean
}
export interface PresetsResponse {
  comfy_online: boolean; allow_nsfw: boolean; presets: PresetInfo[]; modes: ModeInfo[]; loras: string[]
}
export type JobMode = 'generate' | 'edit' | 'video'
export interface SourceRef { kind: 'image' | 'upload'; id: string }
export interface ImageJob {
  id: string; status: JobStatus; preset: JobPresetKey | null; quality: Quality; aspect: Aspect | null
  title: string | null; user_prompt: string; final_prompt: string | null; negative_prompt: string | null
  seed: number | null; width: number | null; height: number | null; loras: LoraRef[]
  error: string | null; elapsed_ms: number | null; created_at: string | null; finished_at: string | null
  chat_id: string | null; stage?: string | null; progress?: number | null
  mode?: JobMode; parent_id?: string | null; sources?: SourceRef[]
  duration_s?: number | null
}
export interface JobRequest {
  request: string; preset?: PresetKey | 'auto'; quality?: Quality; aspect?: Aspect | null
  seed?: number | null; loras?: LoraRef[]; skip_craft?: boolean; negative?: string | null; chat_id?: string | null
  mode?: JobMode; sources?: SourceRef[]; duration_s?: number
}
export interface UploadResult { upload_id: string; width: number; height: number }

export const QUALITY_LABELS: Record<Quality, string> = { fast: 'Hızlı', quality: 'Kaliteli', max: 'Maksimum' }
export const STAGE_LABELS: Record<string, string> = {
  queued: 'Sırada', prompt: 'Talimat/prompt yazılıyor', waiting_gpu: 'GPU bekleniyor', rendering: 'Çiziliyor',
}
export const stageLabel = (job: ImageJob) =>
  job.mode === 'video' && job.stage === 'rendering'
    ? 'Video üretiliyor'
    : (STAGE_LABELS[job.stage ?? 'queued'] ?? 'Hazırlanıyor')
export const isTerminal = (s: JobStatus) => s === 'done' || s === 'error' || s === 'cancelled'

export const getPresets = () => api.get<PresetsResponse>('/api/v2/images/presets').then((r) => r.data)
export const listActiveJobs = () => api.get<{ jobs: ImageJob[] }>('/api/v2/images/jobs').then((r) => r.data.jobs)
export const createJob = (body: JobRequest) => api.post<{ job_id: string }>('/api/v2/images/jobs', body).then((r) => r.data)
export const getJob = (id: string) => api.get<ImageJob>(`/api/v2/images/jobs/${id}`).then((r) => r.data)
export const cancelJob = (id: string) => api.post<{ cancelled: boolean }>(`/api/v2/images/jobs/${id}/cancel`).then((r) => r.data)
export const listImages = (limit = 60, offset = 0) =>
  api.get<{ images: ImageJob[] }>(`/api/v2/images?limit=${limit}&offset=${offset}`).then((r) => r.data)
export const deleteImage = (id: string) => api.delete(`/api/v2/images/${id}`)
// <img>/<video> Bearer header gonderemez: dosya blob olarak cekilip object URL yapilir.
// Buyuk MP4 icin zaman asimi yok (axios varsayilani 0); signal yarim kalan indirmeyi keser.
export const fetchImageBlob = (id: string, thumb = false, signal?: AbortSignal) =>
  api.get<Blob>(`/api/v2/images/${id}/file${thumb ? '?thumb=1' : ''}`, { responseType: 'blob', signal }).then((r) => r.data)
export const uploadSource = (file: File) => {
  const fd = new FormData()
  fd.append('file', file)
  return api.post<UploadResult>('/api/v2/images/uploads', fd).then((r) => r.data)
}
export const fetchSourceBlob = (src: SourceRef) =>
  src.kind === 'image'
    ? fetchImageBlob(src.id)
    : api.get<Blob>(`/api/v2/images/uploads/${src.id}/file`, { responseType: 'blob' }).then((r) => r.data)
