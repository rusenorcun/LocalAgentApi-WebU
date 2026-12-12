import { api } from './client'

export interface TranslateLanguage { code: string; name: string }
export interface TranslateTone { code: string; name: string }
export interface TranslateOptions {
  languages: TranslateLanguage[]
  tones?: TranslateTone[]
  models: string[]
  default_model: string
  recommended: string
  recommended_installed: boolean
  max_chars: number
}
export interface TranslateRequest { text: string; source: string; target: string; model?: string | null; tone?: string | null }

export const getTranslateOptions = () =>
  api.get<TranslateOptions>('/api/v2/translate/options').then((r) => r.data)
export const translateText = (body: TranslateRequest) =>
  api.post<{ translation: string; model: string; detected?: string | null }>('/api/v2/translate', body).then((r) => r.data)
