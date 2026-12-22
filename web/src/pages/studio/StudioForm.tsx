import { useState, type ReactNode } from 'react'
import { Clapperboard, Pencil, Plus, Wand2, X } from 'lucide-react'
import {
  QUALITY_LABELS, type Aspect, type JobMode, type JobRequest, type LoraRef, type ModeInfo, type PresetKey, type PresetsResponse, type Quality,
} from '../../api/images'
import { SourcePicker, type SourceImage } from '../../components/images/EditSources'
import { Advanced, IconButton, Notice, Segmented } from '../../components/ui/kit'

const MAX_LORAS = 3
const MAX_SEED = 4294967295

/** Kiplerin yalnız metinleri buradadır; seçenekler ve sınırlar sunucudan gelir (ModeInfo). */
const TEXT: Record<JobMode, { icon: typeof Wand2; placeholder: string; submit: string; source: string; badge: string }> = {
  generate: { icon: Wand2, submit: 'Üret', source: '', badge: '',
    placeholder: 'Ne çizilsin? Örn. yağmurlu bir İstanbul sokağında kırmızı şemsiyeli bir kedi' },
  edit: { icon: Pencil, submit: 'Düzenle', source: 'Düzenlenecek görsel', badge: 'Kaynak',
    placeholder: 'Ne değişsin? Örn. arka planı karlı bir dağ yap' },
  video: { icon: Clapperboard, submit: 'Video üret', source: 'İlk kare (isteğe bağlı)', badge: 'İlk kare',
    placeholder: 'Videoda ne olsun? Hareketi, kamerayı ve sesi de yazabilirsin' },
}

export default function StudioForm({ info, mode, onModeChange, sources, onSourcesChange, busy, onSubmit }: {
  info: PresetsResponse
  mode: ModeInfo
  onModeChange: (mode: JobMode) => void
  sources: SourceImage[]
  onSourcesChange: (next: SourceImage[]) => void
  busy: boolean
  onSubmit: (body: JobRequest) => void
}) {
  const [prompt, setPrompt] = useState('')
  const [quality, setQuality] = useState<Quality>('quality')
  const [aspect, setAspect] = useState<Aspect | null>(null)
  const [duration, setDuration] = useState(5)
  const [preset, setPreset] = useState<PresetKey | 'auto'>('auto')
  const [negative, setNegative] = useState('')
  const [seed, setSeed] = useState('')
  const [verbatim, setVerbatim] = useState(false)
  const [loras, setLoras] = useState<LoraRef[]>([])

  const text = TEXT[mode.key]
  const model = mode.pick_preset ? info.presets.find((p) => p.key === preset) : undefined
  const qualities = model?.available_qualities ?? mode.qualities
  // Seçim yeni kipte ya da modelde yoksa en yakın geçerli değere düşer; kullanıcının tercihi saklı kalır.
  const chosenQuality = qualities.includes(quality) ? quality : qualities[qualities.length - 1]
  const chosenDuration = mode.durations.includes(duration) ? duration : mode.durations[0]
  const usedSources = sources.slice(0, mode.max_sources)
  const pickAspect = mode.aspects.length > 0 && usedSources.length === 0
  const canSend = mode.available && !busy && Boolean(prompt.trim()) && Boolean(chosenQuality)
    && (!mode.source_required || usedSources.length > 0)

  const send = () => {
    if (!canSend) return
    onSubmit({
      mode: mode.key,
      request: prompt.trim(),
      quality: chosenQuality,
      aspect: pickAspect ? aspect : null,
      seed: seed ? Math.min(Number(seed), MAX_SEED) : null,
      skip_craft: verbatim,
      ...(mode.max_sources > 0 && { sources: usedSources.map(({ kind, id }) => ({ kind, id })) }),
      ...(mode.durations.length > 0 && { duration_s: chosenDuration }),
      ...(mode.pick_preset && { preset: model ? preset : 'auto', negative: negative.trim() || null, loras }),
    })
  }
  const setLora = (i: number, patch: Partial<LoraRef>) => setLoras(loras.map((l, j) => (j === i ? { ...l, ...patch } : l)))

  return (
    <form className="pm-card p-4 flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); send() }}>
      {info.modes.length > 1 && (
        <Segmented tabs full label="Ne yapılacak" value={mode.key} onChange={onModeChange}
          options={info.modes.map((m) => ({ value: m.key, label: m.label, icon: TEXT[m.key].icon }))} />
      )}
      {!mode.available && info.comfy_online && (
        <Notice>
          {mode.label} şu an kullanılamıyor: gerekli model kurulu değil.
          {mode.missing.length > 0 && <Advanced label="Eksik dosyalar"><span className="text-xs break-all">{mode.missing.join(', ')}</span></Advanced>}
        </Notice>
      )}

      <textarea
        id="studio-prompt"
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
            e.preventDefault()
            send()
          }
        }}
        rows={5}
        maxLength={4000}
        placeholder={text.placeholder}
        aria-label="İstek"
        className="pm-input text-sm resize-y leading-relaxed"
      />

      {mode.max_sources > 0 && (
        <Field label={text.source}>
          <SourcePicker key={mode.key} sources={usedSources} onChange={onSourcesChange} max={mode.max_sources} badge={text.badge} />
          {info.allow_nsfw && usedSources.some((s) => s.kind === 'upload') && <Hint>Yüklenen görsellerden yetişkin içerik üretilemez.</Hint>}
        </Field>
      )}

      {qualities.length > 0 && (
        <Field label="Kalite">
          <Segmented full label="Kalite" value={chosenQuality} onChange={setQuality}
            options={qualities.map((q) => ({ value: q, label: QUALITY_LABELS[q] }))} />
        </Field>
      )}
      {mode.durations.length > 0 && (
        <Field label="Süre">
          <Segmented full label="Süre" value={chosenDuration} onChange={setDuration}
            options={mode.durations.map((s) => ({ value: s, label: `${s} sn` }))} />
          <Hint>Uzun ve kaliteli videolar dakikalar sürer.</Hint>
        </Field>
      )}
      {pickAspect && (
        <Field label="En-boy oranı">
          <Segmented<Aspect | 'auto'> full label="En-boy oranı" value={aspect ?? 'auto'} onChange={(v) => setAspect(v === 'auto' ? null : v)}
            options={[{ value: 'auto', label: 'Oto' }, ...mode.aspects.map((a) => ({ value: a, label: a }))]} />
        </Field>
      )}

      <Advanced label="Gelişmiş">
        <div className="flex flex-col gap-4 pt-2">
          {mode.pick_preset && (
            <Field label="Model">
              <select value={model ? preset : 'auto'} onChange={(e) => setPreset(e.target.value as PresetKey | 'auto')} aria-label="Model" className="pm-input text-sm">
                <option value="auto">Otomatik</option>
                {info.presets.map((p) => (
                  <option key={p.key} value={p.key} disabled={p.available_qualities.length === 0}>
                    {p.label}{p.available_qualities.length === 0 ? ' (kurulu değil)' : ''}
                  </option>
                ))}
              </select>
              {model && <Hint>{model.description}</Hint>}
            </Field>
          )}
          {mode.pick_preset && (!model || model.supports_negative) && (
            <Field label="Görselde olmasın">
              <textarea value={negative} onChange={(e) => setNegative(e.target.value)} rows={2} maxLength={2000} aria-label="Görselde olmasın"
                placeholder="Örn. bulanıklık, yazı, filigran" className="pm-input text-sm resize-y" />
            </Field>
          )}
          <Field label="Tohum (seed)">
            <input value={seed} maxLength={10} inputMode="numeric" onChange={(e) => setSeed(e.target.value.replace(/\D/g, ''))} aria-label="Tohum"
              placeholder="Boş: her seferinde farklı" className="pm-input text-sm tabular-nums" />
          </Field>
          {mode.pick_preset && info.loras.length > 0 && (
            <Field label="LoRA" action={loras.length < MAX_LORAS && (
              <button type="button" className="side-link" onClick={() => setLoras([...loras, { name: info.loras[0], strength: 1 }])}><Plus size={12} /> Ekle</button>
            )}>
              {loras.map((l, i) => (
                <div key={i} className="flex items-center gap-1">
                  <select value={l.name} aria-label="LoRA" onChange={(e) => setLora(i, { name: e.target.value })} className="pm-input text-xs flex-1 min-w-0">
                    {info.loras.map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                  <input type="number" step={0.05} min={-2} max={2} value={l.strength} aria-label="LoRA gücü"
                    onChange={(e) => setLora(i, { strength: Number(e.target.value) })} className="pm-input text-xs tabular-nums" style={{ width: 68 }} />
                  <IconButton icon={X} size={14} label="LoRA'yı kaldır" onClick={() => setLoras(loras.filter((_, j) => j !== i))} />
                </div>
              ))}
            </Field>
          )}
          <label className="flex items-start gap-2 text-[13px] cursor-pointer" style={{ color: 'var(--text-2)' }}>
            <input type="checkbox" className="mt-0.5" checked={verbatim} onChange={(e) => setVerbatim(e.target.checked)} />
            Yazdığımı olduğu gibi kullan (yapay zekâ zenginleştirmesin)
          </label>
        </div>
      </Advanced>

      <button type="submit" disabled={!canSend} title="Ctrl+Enter" className="pm-btn-primary py-2.5 text-sm">
        <text.icon size={16} /> {busy ? 'Gönderiliyor…' : text.submit}
      </button>
    </form>
  )
}

function Field({ label, action, children }: { label: string; action?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between text-xs font-medium" style={{ color: 'var(--text-2)' }}>{label}{action}</div>
      {children}
    </div>
  )
}

const Hint = ({ children }: { children: ReactNode }) => <p className="text-xs m-0" style={{ color: 'var(--text-3)' }}>{children}</p>
