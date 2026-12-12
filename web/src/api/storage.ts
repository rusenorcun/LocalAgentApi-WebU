import { api } from './client'

export interface StorageComfyFile { folder: string; name: string; size: number | null; used_by: string[]; present: boolean }
export interface StorageReport {
  disk: { comfy_gb: number; ollama_gb: number; images_gb: number; total_gb: number }
  comfy_source: 'mount' | 'api' | 'none'
  comfy: StorageComfyFile[]
  missing: { name: string; needed_by: string[] }[]
  ollama_online: boolean
  ollama: { name: string; size: number; loaded: boolean }[]
  images: { count: number; size: number }
}

export const getStorage = () => api.get<StorageReport>('/api/v2/system/storage').then((r) => r.data)

export const fmtBytes = (b: number | null | undefined) => {
  if (b == null) return '—'
  if (b >= 1024 ** 3) return `${(b / 1024 ** 3).toFixed(2)} GB`
  if (b >= 1024 ** 2) return `${(b / 1024 ** 2).toFixed(1)} MB`
  if (b >= 1024) return `${(b / 1024).toFixed(0)} KB`
  return `${b} B`
}
