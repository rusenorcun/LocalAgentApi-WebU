import { useState, useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { RotateCcw, AlertTriangle } from 'lucide-react'
import { useUIStore, DEFAULT_GEN_PARAMS, type GenParams } from '../../store/uiStore'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getChat, patchChat } from '../../api/chats'
import { listPrompts, markPromptUsed } from '../../api/prompts'
import { toast } from '../ui/Feedback'

const BUILTIN_PERSONAS = [
  {
    id: 'coder',
    title: 'Kıdemli Yazılımcı',
    content: 'Kıdemli bir yazılım mühendisi gibi davran. Temiz, güvenli, test edilebilir kod örnekleri ver; gereksiz giriş/çıkış cümlelerinden kaçın.',
  },
  {
    id: 'editor',
    title: 'Akademik Editör',
    content: 'Metinleri net, akıcı ve mantıksal tutarlılığı yüksek şekilde düzenle. Argümanları güçlendir ve gereksiz tekrarları ayıkla.',
  },
  {
    id: 'concise',
    title: 'Öz & Net',
    content: 'Kısa, doğrudan ve madde işaretli yanıtlar ver. Yalnızca sorulana odaklan.',
  },
]

interface Props {
  chatId?: string
}

interface SliderDef {
  key: keyof typeof DEFAULT_GEN_PARAMS
  labelKey: string
  min: number
  max: number
  step: number
  format: (v: number) => string
  warnKey?: string
  warnThreshold?: number
}

const SLIDER_DEFS: SliderDef[] = [
  {
    key: 'num_ctx',
    labelKey: 'chat.quickSettings.numCtx',
    min: 4096,
    max: 131072,
    step: 4096,
    format: (v) => v >= 1024 ? `${Math.round(v / 1024)}K` : String(v),
    warnKey: 'chat.quickSettings.vramWarn',
    warnThreshold: 65536,
  },
  {
    key: 'num_predict',
    labelKey: 'chat.quickSettings.numPredict',
    min: 0,
    max: 16384,
    step: 512,
    format: (v) => v === 0 ? 'Sınırsız' : `${v} tok`,
  },
  {
    key: 'temperature',
    labelKey: 'chat.quickSettings.temperature',
    min: 0,
    max: 2,
    step: 0.05,
    format: (v) => v.toFixed(2),
  },
  {
    key: 'top_p',
    labelKey: 'chat.quickSettings.topP',
    min: 0,
    max: 1,
    step: 0.05,
    format: (v) => v.toFixed(2),
  },
]

/** Üretim parametreleri varsayılandan farklı mı (panel sekmesindeki noktayı sürer). */
export function isGenParamsModified(p: GenParams) {
  return p.num_ctx !== DEFAULT_GEN_PARAMS.num_ctx ||
    p.num_predict !== DEFAULT_GEN_PARAMS.num_predict ||
    p.temperature !== DEFAULT_GEN_PARAMS.temperature ||
    p.top_p !== DEFAULT_GEN_PARAMS.top_p
}

export default function QuickSettings({ chatId }: Props) {
  const { t } = useTranslation()
  const genParams = useUIStore((s) => s.genParams)
  const setGenParams = useUIStore((s) => s.setGenParams)
  const resetGenParams = useUIStore((s) => s.resetGenParams)

  const qc = useQueryClient()
  const { data: chatData } = useQuery({
    queryKey: ['chat', chatId],
    queryFn: () => getChat(chatId!).then((r) => r.data),
    enabled: !!chatId,
  })
  const { data: promptsData } = useQuery({
    queryKey: ['prompts'],
    queryFn: () => listPrompts().then((r) => r.data.prompts),
    enabled: !!chatId,
  })
  const customPersonas = (promptsData ?? []).filter((p) => p.is_system)
  const [persona, setPersona] = useState('')
  useEffect(() => { setPersona(chatData?.system_prompt || '') }, [chatData?.system_prompt, chatId])
  const savePersona = async (nextVal?: string) => {
    const val = nextVal !== undefined ? nextVal : persona
    if (!chatId || val === (chatData?.system_prompt || '')) return
    try {
      await patchChat(chatId, { system_prompt: val })
      qc.invalidateQueries({ queryKey: ['chat', chatId] })
      toast(t('settings.saved', 'Kaydedildi'), 'success')
    } catch (err: any) {
      toast(err?.response?.data?.detail || err?.message || t('errors.serverError'), 'error')
    }
  }

  const isModified = isGenParamsModified(genParams)

  return (
    <div className="p-4 space-y-4">
      {chatId && (
        <div>
          <p className="pm-kicker mb-1.5">
            {t('chat.quickSettings.persona')}
          </p>
          <div className="flex flex-wrap gap-1 mb-2">
            {BUILTIN_PERSONAS.map((bp) => (
              <button
                key={bp.id}
                type="button"
                onClick={() => { setPersona(bp.content); savePersona(bp.content) }}
                className="text-[10.5px] px-2 py-0.5 rounded-full transition-colors hover:bg-[var(--surface-3)]"
                style={{
                  background: persona.trim() === bp.content ? 'var(--accent-soft)' : 'var(--surface-2)',
                  color: persona.trim() === bp.content ? 'var(--accent)' : 'var(--text-2)',
                  border: '1px solid var(--border)',
                  cursor: 'pointer',
                }}
              >
                {bp.title}
              </button>
            ))}
            {customPersonas.map((cp) => (
              <button
                key={cp.id}
                type="button"
                onClick={() => {
                  setPersona(cp.content)
                  savePersona(cp.content)
                  markPromptUsed(cp.id).catch(() => {})
                }}
                className="text-[10.5px] px-2 py-0.5 rounded-full transition-colors hover:bg-[var(--surface-3)]"
                style={{
                  background: persona.trim() === cp.content.trim() ? 'var(--accent-soft)' : 'var(--surface-2)',
                  color: persona.trim() === cp.content.trim() ? 'var(--accent)' : 'var(--text-2)',
                  border: '1px solid var(--border)',
                  cursor: 'pointer',
                }}
              >
                {cp.title}
              </button>
            ))}
          </div>
          <textarea
            value={persona}
            onChange={(e) => setPersona(e.target.value)}
            onBlur={() => savePersona()}
            rows={3}
            placeholder={t('chat.quickSettings.personaPlaceholder')}
            className="pm-input text-xs resize-none leading-relaxed"
          />
        </div>
      )}

      <div style={{ borderTop: '1px solid var(--border)' }} />

      {/* Üretim parametreleri */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <p className="pm-kicker">
            {t('chat.quickSettings.genParams')}
          </p>
          {isModified && (
            <button
              type="button"
              onClick={resetGenParams}
              className="flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-lg transition-colors hover:bg-[var(--surface-2)]"
              style={{ color: 'var(--text-3)' }}
              title={t('chat.quickSettings.resetTitle')}
            >
              <RotateCcw size={10} /> {t('chat.quickSettings.reset')}
            </button>
          )}
        </div>

        {SLIDER_DEFS.map(({ key, labelKey, min, max, step, format, warnKey, warnThreshold }) => {
          const val = genParams[key] as number
          const warning = warnKey && warnThreshold && val > warnThreshold ? t(warnKey) : null
          return (
            <div key={key}>
              <div className="flex items-center justify-between mb-1">
                <span className="text-xs" style={{ color: 'var(--text-2)' }}>{t(labelKey)}</span>
                <span
                  className="text-xs font-mono font-medium"
                  style={{ color: val !== DEFAULT_GEN_PARAMS[key] ? 'var(--accent)' : 'var(--text-2)' }}
                >
                  {format(val)}
                </span>
              </div>
              <input
                type="range"
                min={min}
                max={max}
                step={step}
                value={val}
                onChange={(e) => setGenParams({ [key]: parseFloat(e.target.value) })}
                className="w-full h-1.5 rounded-full appearance-none cursor-pointer"
                style={{ accentColor: 'var(--accent)' }}
              />
              {warning && (
                <p
                  className="flex items-center gap-1 text-[10px] mt-1"
                  style={{ color: 'var(--warning)' }}
                >
                  <AlertTriangle size={9} /> {warning}
                </p>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
