import { api } from './client'

export interface PromptTemplate {
  id: string
  title: string
  shortcut: string | null
  content: string
  category: string | null
  is_system: boolean
  pinned: boolean
  use_count: number
  created_at: string | null
  updated_at: string | null
}

export interface PromptInput {
  title: string
  content: string
  shortcut?: string | null
  category?: string | null
  is_system?: boolean
  pinned?: boolean
}

export const listPrompts = () =>
  api.get<{ prompts: PromptTemplate[] }>('/api/v2/prompts')

export const createPrompt = (body: PromptInput) =>
  api.post<PromptTemplate>('/api/v2/prompts', body)

export const updatePrompt = (id: string, body: Partial<PromptInput>) =>
  api.patch<PromptTemplate>(`/api/v2/prompts/${id}`, body)

export const deletePrompt = (id: string) =>
  api.delete(`/api/v2/prompts/${id}`)

export const markPromptUsed = (id: string) =>
  api.post<PromptTemplate>(`/api/v2/prompts/${id}/use`)
