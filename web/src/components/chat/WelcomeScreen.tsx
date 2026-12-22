import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { ArrowUp, Folder } from 'lucide-react'
import { getModels } from '../../api/models'
import { listProjects } from '../../api/projects'
import { listPrompts } from '../../api/prompts'
import { useNewChat } from '../../hooks/useNewChat'
import { useUIStore } from '../../store/uiStore'
import ModelSelector from './ModelSelector'

const STARTERS = ['code', 'architecture', 'summarize', 'debug'] as const

/** Sohbet seçili değilken: ilk mesaj kutusu ve hazır istemler. */
export default function WelcomeScreen() {
  const { t } = useTranslation()
  const newChat = useNewChat()
  const activeProjectId = useUIStore((s) => s.activeProjectId)
  const [prompt, setPrompt] = useState('')
  const [pickedModel, setPickedModel] = useState('')
  const [projectId, setProjectId] = useState('')
  const [creating, setCreating] = useState(false)
  useEffect(() => { setProjectId(activeProjectId || '') }, [activeProjectId])

  const { data: modelsResp } = useQuery({ queryKey: ['models', false], queryFn: () => getModels(false) })
  const { data: projects = [] } = useQuery({ queryKey: ['projects'], queryFn: () => listProjects().then((r) => r.data) })
  const { data: saved = [] } = useQuery({ queryKey: ['prompts'], queryFn: () => listPrompts().then((r) => r.data.prompts) })
  const models = modelsResp?.data?.models ?? []
  const model = pickedModel || modelsResp?.data?.default || models[0]?.ollama_name || ''

  // Sabitlenen kişisel istemler önce gelir, boş yerleri hazır istemler doldurur.
  const starters = [
    ...saved.filter((p) => p.pinned && !p.is_system).map((p) => ({ id: `p${p.id}`, title: p.title, prompt: p.content })),
    ...STARTERS.map((k) => ({ id: k, title: t(`chat.welcome.prompts.${k}`), prompt: t(`chat.welcome.prompts.${k}Text`) })),
  ].slice(0, 4)

  const start = async (text?: string) => {
    if (creating) return
    setCreating(true)
    await newChat({ title: text?.slice(0, 48), prompt: text, model, projectId })
    setCreating(false)
  }
  const send = () => { if (prompt.trim()) start(prompt.trim()) }

  return (
    <div className="flex-1 min-h-0 overflow-y-auto flex flex-col items-center p-4 md:p-8">
      <div className="my-auto w-full max-w-2xl flex flex-col gap-5 anim-fade-up">
        <h1 className="text-2xl md:text-[28px] font-semibold text-center m-0" style={{ color: 'var(--text)', letterSpacing: '-.025em' }}>
          {t('chat.welcome.title')}
        </h1>

        <div className="composer-box flex flex-col">
          <textarea
            autoFocus
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                send()
              }
            }}
            placeholder={t('chat.composer.placeholder')}
            aria-label={t('chat.composer.placeholder')}
            rows={3}
            disabled={creating}
            className="w-full resize-none bg-transparent text-[15px] outline-none leading-relaxed px-2 pt-1.5"
            style={{ color: 'var(--text)' }}
          />
          <div className="flex items-center gap-1.5">
            <ModelSelector value={model} onChange={setPickedModel} direction="down" />
            {projects.length > 0 && (
              <label className="flex items-center gap-1.5 px-2 py-1.5 rounded-lg text-xs min-w-0 hover:bg-[var(--surface-2)]" style={{ color: 'var(--text-2)' }}>
                <Folder size={14} className="shrink-0" />
                <select value={projectId} onChange={(e) => setProjectId(e.target.value)} aria-label={t('projects.title')}
                  className="bg-transparent outline-none cursor-pointer max-w-[140px] truncate">
                  <option value="" style={{ background: 'var(--surface)' }}>{t('projects.none')}</option>
                  {projects.map((p) => <option key={p.id} value={p.id} style={{ background: 'var(--surface)' }}>{p.name}</option>)}
                </select>
              </label>
            )}
            <button type="button" onClick={send} disabled={!prompt.trim() || creating} aria-label={t('chat.composer.send')}
              title={t('chat.composer.send')} className="send-btn ml-auto">
              <ArrowUp size={17} />
            </button>
          </div>
        </div>

        <div className="flex flex-wrap justify-center gap-2">
          {starters.map((s) => (
            <button key={s.id} type="button" disabled={creating} title={s.prompt} onClick={() => setPrompt(s.prompt)}
              className="pm-btn-ghost px-3 py-1.5 text-[13px]" style={{ borderRadius: 999 }}>
              {s.title}
            </button>
          ))}
        </div>
        <button type="button" disabled={creating} onClick={() => start()} className="side-link self-center text-xs">
          {t('chat.welcome.emptyChat')}
        </button>
      </div>
    </div>
  )
}
