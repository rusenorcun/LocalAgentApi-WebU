import { api } from './client'

export interface ModelInfo {
  id?: number; display_name: string; description: string
  strengths: string[]; speed: number; is_default: boolean; enabled: boolean
  ollama_name?: string; internal?: boolean; is_vision?: boolean
}
export const getModels = (includeInternal = false) =>
  api.get<{ models: ModelInfo[]; default: string }>(
    `/api/v2/models${includeInternal ? '?include_internal=true' : ''}`)

export const listModels = getModels

// ── Yönetim (Modeller sayfası) ───────────────────────────────────────────────

/** Katalog + Ollama + Strata tek satırda (server/services/model_overview.py). */
export interface AdminModel {
  ollama_name: string
  display_name: string
  /** Katalogda yoksa null */
  id: number | null
  in_catalog: boolean
  /** Sistemin kendi kullandığı model (özetleme, gömme…) */
  helper: boolean
  engine: 'ollama' | 'strata'
  /** loaded: bellekte · ready: kurulu · missing: katalogda var, kurulu değil */
  status: 'loaded' | 'ready' | 'missing'
  size: number
  size_vram: number
  speed?: number
  is_default?: boolean
  is_vision?: boolean
  enabled?: boolean
  internal?: boolean
  name_i18n?: { tr?: string; en?: string }
  desc_i18n?: { tr?: string; en?: string }
}
export interface ModelForm {
  ollama_name?: string
  name_tr?: string; name_en?: string; desc_tr?: string
  speed?: number; enabled?: boolean; internal?: boolean; is_vision?: boolean; is_default?: boolean
}
export interface BenchmarkResult {
  ok: boolean; skipped?: boolean; note?: string
  gen_tps?: number | null; prompt_tps?: number | null; load_s?: number; total_s?: number
  gpu_pct?: number | null; num_ctx?: number
}

export const getAdminModels = () =>
  api.get<{ ollama_online: boolean; models: AdminModel[] }>('/api/v2/models/admin').then((r) => r.data)
export const addModel = (body: ModelForm) => api.post('/api/v2/models/admin', body)
export const updateModel = (id: number, body: ModelForm) => api.patch(`/api/v2/models/admin/${id}`, body)
export const removeFromCatalog = (id: number) => api.delete(`/api/v2/models/admin/${id}`)
export const uninstallModel = (name: string) => api.post('/api/v2/models/admin/uninstall', { name })
export const benchmarkModel = (model: string) =>
  api.post<BenchmarkResult>('/api/v2/models/admin/benchmark', { model }, { timeout: 0 }).then((r) => r.data)
export const unloadModel = async (model: string) => {
  const { data } = await api.post<{ ok: boolean; note?: string }>('/api/v2/admin/system/unload', { model })
  if (!data.ok) throw new Error(data.note || 'Model bellekten çıkarılamadı')
}
