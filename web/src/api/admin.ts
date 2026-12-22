import { api } from './client'

/** Sunucu ayarlarının tek kaynağı server/settings.py SETTINGS listesidir; arayüz şemayı çizer. */
export interface SettingItem {
  key: string
  type: 'str' | 'int' | 'bool'
  label: string
  desc: string
  min: number | null
  max: number | null
  advanced: boolean
  /** > 1 ise çok satırlı metin alanı */
  rows: number
  value: SettingValue
  default: SettingValue
}
export type SettingValue = string | number | boolean
export interface SettingGroup { key: string; label: string; items: SettingItem[] }

export const getSettings = () =>
  api.get<{ groups: SettingGroup[] }>('/api/v2/admin/settings').then((r) => r.data.groups)
export const saveSettings = (changes: Record<string, SettingValue>) =>
  api.put<{ groups: SettingGroup[] }>('/api/v2/admin/settings', { changes }).then((r) => r.data.groups)

export interface AdminUser {
  id: number
  username: string
  role: 'user' | 'admin'
  active_sessions: number
  last_login_at: string | null
  locked_until: string | null
  can_generate_images: boolean
  allowed_image_presets?: string[] | null
  effective_image_presets?: string[]
}
export const listUsers = () => api.get<{ users: AdminUser[] }>('/api/v2/admin/users').then((r) => r.data.users)
export const createUser = (body: { username: string; password: string; role: string; can_generate_images: boolean }) =>
  api.post('/api/v2/admin/users', body)
export const unlockUser = (id: number) => api.post(`/api/v2/admin/users/${id}/unlock`)
export const setUserRole = (id: number, role: string) => api.patch(`/api/v2/admin/users/${id}/role`, { role })
export const setUserImages = (id: number, can_generate_images: boolean) =>
  api.patch(`/api/v2/admin/users/${id}/image-perms`, { can_generate_images })
export const revokeUserSessions = (id: number) => api.delete(`/api/v2/admin/users/${id}/sessions`)
export const deleteUser = (id: number) => api.delete(`/api/v2/admin/users/${id}`)

export interface AuditLog { id: number; ts: string | null; username: string | null; ip: string | null; action: string; detail: string | null }
export const listAudit = (params: { action?: string; exclude?: string; username?: string; limit?: number }) =>
  api.get<{ logs: AuditLog[] }>('/api/v2/admin/audit', { params }).then((r) => r.data.logs)

export interface UsageStats {
  totals: { users: number; chats: number; messages: number }
  activity: { messages_24h: number; messages_7d: number; active_sessions: number }
}
export const getUsage = () => api.get<UsageStats>('/api/v2/admin/stats').then((r) => r.data)
