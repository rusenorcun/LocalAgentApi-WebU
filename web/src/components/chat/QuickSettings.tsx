import { useState, useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { ChevronDown, RotateCcw } from 'lucide-react'
import { useUIStore, DEFAULT_GEN_PARAMS, type GenParams } from '../../store/uiStore'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getChat, patchChat } from '../../api/chats'
import { listPrompts, markPromptUsed } from '../../api/prompts'
import { errorText } from '../../lib/errors'
import { toast } from '../ui/Feedback'
import { Advanced, Menu } from '../ui/kit'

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
  advanced?: boolean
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
    advanced: true,
    min: 0,
    max: 16384,
    step: 512,
    format: (v) => v === 0 ? '∞' : `${v} token`,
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
    advanced: true,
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
  const [persona, setPersona] = useState('')
  useEffect(() => { setPersona(chatData?.system_prompt || '') }, [chatData?.system_prompt, chatId])
  const savePersona = async (nextVal?: string) => {
    const val = nextVal !== undefined ? nextVal : persona
    if (!chatId || val === (chatData?.system_prompt || '')) return
    try {
      await patchChat(chatId, { system_prompt: val })
      qc.invalidateQueries({ queryKey: ['chat', chatId] })
      toast(t('settings.saved', 'Kaydedildi'), 'success')
    } catch (err) {
      toast(errorText(err, t('errors.serverError')), 'error')
    }
  }

  const slider = ({ key, labelKey, min, max, step, format, warnKey, warnThreshold }: SliderDef) => {
    const val = genParams[key]
    return (
      <div key={key} className="py-1.5">
        <label className="block">
          <span className="flex items-center justify-between mb-1.5 text-[13px]" style={{ color: 'var(--text)' }}>
            {t(labelKey)}
            <span className="tabular-nums" style={{ color: val !== DEFAULT_GEN_PARAMS[key] ? 'var(--accent)' : 'var(--text-3)' }}>{format(val)}</span>
          </span>
          <input type="range" min={min} max={max} step={step} value={val} className="w-full cursor-pointer"
            onChange={(e) => setGenParams({ [key]: parseFloat(e.target.value) })} />
        </label>
        {warnKey && warnThreshold && val > warnThreshold && (
          <p className="text-xs mt-1 mb-0" style={{ color: 'var(--warning)' }}>{t(warnKey)}</p>
        )}
      </div>
    )
  }

  const presets: { savedId?: string; title: string; content: string }[] = [
    ...BUILTIN_PERSONAS,
    ...(promptsData ?? []).filter((p) => p.is_system).map((p) => ({ savedId: p.id, title: p.title, content: p.content.trim() })),
  ]
  const pickPreset = (p: { savedId?: string; content: string }) => {
    setPersona(p.content)
    savePersona(p.content)
    if (p.savedId) markPromptUsed(p.savedId).catch(() => {})
  }

  return (
    <div className="px-4 py-3">
      {chatId && (
        <div className="mb-4">
          <div className="flex items-center justify-between gap-2 mb-1.5">
            <label htmlFor="chat-persona" className="text-[13px] font-medium" style={{ color: 'var(--text)' }}>
              {t('chat.quickSettings.persona')}
            </label>
            <Menu
              label={t('chat.quickSettings.presets')}
              items={presets.map((p) => ({ label: p.title, checked: persona.trim() === p.content, onSelect: () => pickPreset(p) }))}
              trigger={({ open, toggle, ref }) => (
                <button ref={ref} type="button" className="side-link" onClick={toggle} aria-haspopup="menu" aria-expanded={open}>
                  {t('chat.quickSettings.presets')} <ChevronDown size={12} />
                </button>
              )}
            />
          </div>
          <textarea
            id="chat-persona"
            value={persona}
            onChange={(e) => setPersona(e.target.value)}
            onBlur={() => savePersona()}
            rows={4}
            placeholder={t('chat.quickSettings.personaPlaceholder')}
            className="pm-input text-[13px] resize-y leading-relaxed"
          />
        </div>
      )}

      {SLIDER_DEFS.filter((d) => !d.advanced).map(slider)}
      <Advanced label={t('common.advanced')}>{SLIDER_DEFS.filter((d) => d.advanced).map(slider)}</Advanced>
      {isGenParamsModified(genParams) && (
        <button type="button" onClick={resetGenParams} className="side-link mt-1">
          <RotateCcw size={12} className="mr-1.5" /> {t('chat.quickSettings.resetTitle')}
        </button>
      )}
    </div>
  )
}
