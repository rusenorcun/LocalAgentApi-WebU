import { api } from './client'

export interface ProjectOut {
  id: string
  name: string
  description: string | null
  system_prompt?: string
  color?: string | null
  chat_count: number
  doc_count: number
  chat_ids?: string[]
  created_at: string
  updated_at: string
}

export interface ProjectChatOut {
  id: string
  title: string
  model: string | null
  pinned: boolean
  token_count: number
  updated_at: string | null
}

export interface DocOut {
  id: number
  name: string
  status: string
  created_at: string
}

export const listProjects = () =>
  api.get<ProjectOut[]>('/api/v2/projects')

export const createProject = (
  name: string,
  description?: string,
  system_prompt?: string,
  color?: string | null,
) =>
  api.post<ProjectOut>('/api/v2/projects', { name, description, system_prompt, color })

export const updateProject = (
  id: string,
  data: { name?: string; description?: string; system_prompt?: string; color?: string | null },
) =>
  api.patch<ProjectOut>(`/api/v2/projects/${id}`, data)

export const deleteProject = (id: string) =>
  api.delete(`/api/v2/projects/${id}`)

export const listProjectChats = (projectId: string) =>
  api.get<ProjectChatOut[]>(`/api/v2/projects/${projectId}/chats`)

export const addChatToProject = (projectId: string, chatId: string) =>
  api.post(`/api/v2/projects/${projectId}/chats`, { chat_id: chatId })

export const removeChatFromProject = (projectId: string, chatId: string) =>
  api.delete(`/api/v2/projects/${projectId}/chats/${chatId}`)

export const listProjectDocs = (projectId: string) =>
  api.get<DocOut[]>(`/api/v2/projects/${projectId}/documents`)

export const addDocToProject = (projectId: string, docId: number) =>
  api.post(`/api/v2/projects/${projectId}/documents`, { doc_id: docId })

export const removeDocFromProject = (projectId: string, docId: number) =>
  api.delete(`/api/v2/projects/${projectId}/documents/${docId}`)
