import { api } from './client'

export interface PresetCatalogItem { key: string; label: string; sensitive: boolean }
export interface AdminUserRow {
  id: number
  username: string
  allowed_image_presets?: string[] | null
  effective_image_presets?: string[]
}

export const getImagePresetCatalog = () =>
  api.get<PresetCatalogItem[]>('/api/v2/admin/image-presets').then((r) => r.data)

// null = varsayilana don; liste = tam izin kumesi
export const setUserImagePresets = (userId: number, presets: string[] | null) =>
  api.patch(`/api/v2/admin/users/${userId}/image-perms`, { allowed_image_presets: presets }).then((r) => r.data)
