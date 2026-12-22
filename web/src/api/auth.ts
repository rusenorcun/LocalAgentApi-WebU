import { api } from './client'

export interface AuthResponse {
  access_token: string
  username: string
  role: string
  theme?: string
  lang?: string
}

export const login = (username: string, password: string) =>
  api.post<AuthResponse>('/api/v2/auth/login', { username, password })

export const register = (username: string, password: string) =>
  api.post<AuthResponse>('/api/v2/auth/register', { username, password })

export const logout = () => api.post('/api/v2/auth/logout')

/** Sunucudaki karşılığı: server/safety/permissions.py `features()`. */
export type Feature = 'admin' | 'images' | 'nsfw'

export interface Me {
  username: string
  role: string
  theme: string | null
  lang: string
  default_model: string | null
  persona: string
  features: Feature[]
}

export const getMe = () => api.get<Me>('/api/v2/auth/me')

export const updatePreferences = (prefs: { theme?: string; lang?: string; default_model?: string; persona?: string }) =>
  api.patch('/api/v2/auth/me/preferences', prefs)

export const changePassword = (current_password: string, new_password: string) =>
  api.patch('/api/v2/auth/me/password', { current_password, new_password })

export const exportUserData = () =>
  api.get('/api/v2/auth/me/export', { responseType: 'blob' })
