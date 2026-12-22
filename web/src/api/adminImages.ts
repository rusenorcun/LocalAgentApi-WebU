import { api } from './client'
import { VIDEO_PRESET } from './images'

export interface PresetCatalogItem { key: string; label: string; sensitive: boolean }
export interface AdminUserRow {
  id: number
  username: string
  allowed_image_presets?: string[] | null
  effective_image_presets?: string[]
}

// effective_image_presets yalniz gorsel modellerini tasiyabilir; video izni ham listeden okunur
// (null = varsayilan = acik). Aksi halde pencereyi kaydetmek video iznini sessizce kaldirirdi.
export const effectivePresets = (u: AdminUserRow): string[] => {
  const keys = u.effective_image_presets ?? []
  const video = u.allowed_image_presets === null || u.allowed_image_presets?.includes(VIDEO_PRESET)
  return video && !keys.includes(VIDEO_PRESET) ? [...keys, VIDEO_PRESET] : keys
}

export const getImagePresetCatalog = () =>
  api.get<PresetCatalogItem[]>('/api/v2/admin/image-presets').then((r) => r.data)

// null = varsayilana don; liste = tam izin kumesi
export const setUserImagePresets = (userId: number, presets: string[] | null) =>
  api.patch(`/api/v2/admin/users/${userId}/image-perms`, { allowed_image_presets: presets }).then((r) => r.data)
