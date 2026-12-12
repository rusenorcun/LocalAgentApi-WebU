import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowLeftRight, Check, ChevronDown, ChevronRight, Copy, History, Languages,
  Loader2, MessageSquarePlus, Star, Trash2, X,
} from 'lucide-react'
import { getTranslateOptions, translateText } from '../api/translate'
import { createChat } from '../api/chats'
import { toast } from '../components/ui/Feedback'

const LS_KEY = 'translate.prefs'
const HISTORY_KEY = 'translate.history'
const MAX_HISTORY = 30
const field = { background: 'var(--surface-2)', border: '1px solid var(--border)', color: 'var(--text)' }
const optStyle = { background: 'var(--surface-2)', color: 'var(--text)' }

const FALLBACK_TONES = [
  { code: 'natural', name: 'Doğal' },
  { code: 'formal', name: 'Resmi' },
  { code: 'casual', name: 'Günlük' },
  { code: 'technical', name: 'Teknik' },
  { code: 'concise', name: 'Kısa & Öz' },
]

interface HistoryEntry {
  id: string
  source: string
  target: string
  tone: string
  input: string
  output: string
  model: string
  pinned: boolean
  ts: string
}

function loadPrefs(): { source?: string; target?: string; model?: string; tone?: string } {
  try {
    return JSON.parse(localStorage.getItem(LS_KEY) || '{}')
  } catch {
    return {}
  }
}

function loadHistory(): HistoryEntry[] {
  try {
    const arr = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]')
    return Array.isArray(arr) ? arr : []
  } catch {
    return []
  }
}

function saveHistory(items: HistoryEntry[]) {
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(items))
  } catch {}
}

function countWords(s: string): number {
  const trimmed = s.trim()
  return trimmed ? trimmed.split(/\s+/).length : 0
}

export default function TranslatePage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const optsQ = useQuery({ queryKey: ['translate-options'], queryFn: getTranslateOptions, retry: false })
  const prefs = loadPrefs()
  const [source, setSource] = useState(prefs.source || 'auto')
  const [target, setTarget] = useState(prefs.target || 'en')
  const [model, setModel] = useState(prefs.model || '')
  const [tone, setTone] = useState(prefs.tone || 'natural')
  const [text, setText] = useState('')
  const [copied, setCopied] = useState(false)
  const [detected, setDetected] = useState<string | null>(null)
  const [history, setHistory] = useState<HistoryEntry[]>(loadHistory)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [continuing, setContinuing] = useState(false)

  const opts = optsQ.data
  const tones = opts?.tones?.length ? opts.tones : FALLBACK_TONES
  const maxChars = opts?.max_chars ?? 8000
  const activeModel = model && opts?.models.includes(model) ? model : opts?.default_model || ''

  useEffect(() => {
    try {
      localStorage.setItem(LS_KEY, JSON.stringify({ source, target, model, tone }))
    } catch {
      /* yok say */
    }
  }, [source, target, model, tone])

  const run = useMutation({
    mutationFn: (v: { text: string; source: string; target: string; tone: string }) =>
      translateText({ ...v, model: activeModel || null }),
    onSuccess: (r, vars) => {
      setDetected(r.detected ?? null)
      const entry: HistoryEntry = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        source: r.detected || vars.source,
        target: vars.target,
        tone: vars.tone,
        input: vars.text,
        output: r.translation,
        model: r.model,
        pinned: false,
        ts: new Date().toISOString(),
      }
      setHistory((prev) => {
        const pinned = prev.filter((x) => x.pinned)
        const unpinned = prev.filter((x) => !x.pinned)
        const next = [entry, ...unpinned].slice(0, Math.max(10, MAX_HISTORY - pinned.length))
        const merged = [...pinned, ...next].slice(0, MAX_HISTORY)
        saveHistory(merged)
        return merged
      })
    },
    onError: (err: any) => {
      toast(err?.response?.data?.detail || 'Çeviri başarısız oldu', 'error')
    },
  })
  const output = run.data?.translation ?? ''
  const errMsg = run.isError
    ? ((run.error as { response?: { data?: { detail?: string } } })?.response?.data?.detail || 'Çeviri başarısız oldu')
    : null

  const canRun = text.trim().length > 0 && !run.isPending && text.length <= maxChars
  const go = () => {
    if (canRun) run.mutate({ text, source, target, tone })
  }

  const langName = (code: string | null) => opts?.languages.find((l) => l.code === code)?.name ?? ''
  const detectedName = source === 'auto' ? langName(detected) : ''
  const canSwap = !run.isPending && (source !== 'auto' || Boolean(detected))

  const swap = () => {
    if (!canSwap) return
    const newSource = target
    let newTarget = source
    if (source === 'auto') {
      newTarget = detected === target ? (target === 'en' ? 'tr' : 'en') : (detected as string)
    }
    setSource(newSource)
    setTarget(newTarget)
    setDetected(null)
    if (output) {
      setText(output)
      run.mutate({ text: output, source: newSource, target: newTarget, tone })
    } else {
      run.reset()
    }
  }

  const copy = async (val = output) => {
    try {
      await navigator.clipboard.writeText(val)
      setCopied(true)
      toast('Çeviri panoya kopyalandı', 'success', 2000)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      toast('Panoya kopyalanamadı', 'error')
    }
  }

  const continueInChat = async () => {
    if (!output || continuing) return
    setContinuing(true)
    try {
      const res = await createChat(`Çeviri: ${text.trim().slice(0, 36)}`)
      const id = res.data.id
      const prompt =
        `Şu çeviri üzerinde çalışalım (${source} -> ${target}, ton: ${tone}):\n\n` +
        `**Kaynak:**\n${text.trim()}\n\n**Çeviri:**\n${output}`
      sessionStorage.setItem('pending-initial-prompt', JSON.stringify({ chatId: id, content: prompt }))
      qc.invalidateQueries({ queryKey: ['chats'] })
      navigate(`/chat/${id}`)
    } catch (e: any) {
      toast(e?.response?.data?.detail || 'Sohbet oluşturulamadı', 'error')
    } finally {
      setContinuing(false)
    }
  }

  const toggleHistoryPin = (id: string) => {
    setHistory((prev) => {
      const next = prev.map((x) => (x.id === id ? { ...x, pinned: !x.pinned } : x))
      saveHistory(next)
      return next
    })
  }

  const deleteHistoryItem = (id: string) => {
    setHistory((prev) => {
      const next = prev.filter((x) => x.id !== id)
      saveHistory(next)
      return next
    })
  }

  const clearUnpinned = () => {
    setHistory((prev) => {
      const next = prev.filter((x) => x.pinned)
      saveHistory(next)
      return next
    })
  }

  const langSelect = (
    value: string,
    onChange: (v: string) => void,
    withAuto: boolean,
    label: string,
    autoLabel = 'Dili algıla',
  ) => (
    <select
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      style={field}
      className="min-w-0 flex-1 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-[var(--accent)]"
    >
      {withAuto && (
        <option value="auto" style={optStyle}>
          {autoLabel}
        </option>
      )}
      {opts?.languages.map((l) => (
        <option key={l.code} value={l.code} style={optStyle}>
          {l.name}
        </option>
      ))}
    </select>
  )

  const boxCls =
    'h-48 sm:h-64 w-full resize-none rounded-xl p-4 pr-12 pb-10 text-base leading-relaxed outline-none focus:ring-2 focus:ring-[var(--accent)] md:h-80'

  const inputWords = countWords(text)
  const outputWords = countWords(output)

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 anim-fade-up">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold m-0" style={{ color: 'var(--text)' }}>
            Yerel Çeviri
          </h1>
        </div>
        {opts && !opts.recommended_installed && (
          <p className="text-xs m-0" style={{ color: 'var(--text-3)' }}>
            Önerilen çeviri modeli: <code>ollama pull {opts.recommended}</code>
          </p>
        )}
      </div>

      {optsQ.isError && (
        <p role="alert" className="text-sm m-0" style={{ color: 'var(--error)' }}>
          Çeviri seçenekleri yüklenemedi.
        </p>
      )}

      <div className="pm-card p-4 flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex min-w-0 basis-full md:basis-auto flex-1 items-center gap-2">
            {langSelect(
              source,
              setSource,
              true,
              'Kaynak dil',
              detectedName ? `Dili algıla (${detectedName})` : 'Dili algıla',
            )}
            <button
              type="button"
              onClick={swap}
              disabled={!canSwap}
              style={field}
              title={canSwap ? 'Dilleri değiştir ve çevir' : 'Önce bir çeviri yapın (dil algılanınca değiştirilebilir)'}
              aria-label="Dilleri değiştir"
              className="shrink-0 rounded-full p-2 hover:bg-[var(--accent-soft)] disabled:opacity-40 cursor-pointer"
            >
              <ArrowLeftRight size={16} />
            </button>
            {langSelect(target, setTarget, false, 'Hedef dil')}
          </div>
          <select
            aria-label="Model"
            value={activeModel}
            onChange={(e) => setModel(e.target.value)}
            style={field}
            className="w-full rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-[var(--accent)] md:w-56"
          >
            {opts?.models.length ? (
              opts.models.map((m) => (
                <option key={m} value={m} style={optStyle}>
                  {m}
                </option>
              ))
            ) : (
              <option value="" style={optStyle}>
                {opts?.default_model || 'Model yok'}
              </option>
            )}
          </select>
        </div>

        {/* Ton seçici */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="pm-kicker mr-1">TON:</span>
          {tones.map((tn) => {
            const active = tone === tn.code
            return (
              <button
                key={tn.code}
                type="button"
                onClick={() => setTone(tn.code)}
                className="px-2.5 py-1 rounded-full text-xs font-medium transition-colors cursor-pointer"
                style={{
                  background: active ? 'var(--accent)' : 'var(--surface-2)',
                  color: active ? 'var(--accent-fg)' : 'var(--text-2)',
                  border: `1px solid ${active ? 'var(--accent)' : 'var(--border)'}`,
                }}
              >
                {tn.name}
              </button>
            )
          })}
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="relative">
            <textarea
              aria-label="Çevrilecek metin"
              value={text}
              maxLength={maxChars}
              onChange={(e) => {
                setText(e.target.value)
                setDetected(null)
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                  e.preventDefault()
                  go()
                }
              }}
              placeholder="Çevrilecek metni yazın…"
              className={boxCls}
              style={field}
            />
            {text && (
              <button
                type="button"
                aria-label="Temizle"
                onClick={() => {
                  setText('')
                  run.reset()
                }}
                className="absolute right-3 top-3 rounded p-1 opacity-60 hover:opacity-100 cursor-pointer"
                style={{ border: 'none', background: 'transparent', color: 'var(--text-2)' }}
              >
                <X size={16} />
              </button>
            )}
            <span
              className="absolute bottom-3 left-4 right-4 truncate text-right pointer-events-none text-[11px] tabular-nums"
              style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-3)' }}
            >
              {inputWords} kelime · {text.length}/{maxChars}
            </span>
          </div>

          <div className="relative">
            <textarea
              aria-label="Çeviri"
              readOnly
              value={output}
              className={boxCls}
              style={{ ...field, background: 'var(--bg-subtle)' }}
              placeholder={run.isPending ? 'Çevriliyor…' : 'Çeviri burada görünecek'}
            />
            {output && (
              <button
                type="button"
                onClick={() => copy(output)}
                aria-label="Kopyala"
                className="absolute right-3 top-3 rounded p-1 opacity-75 hover:opacity-100 cursor-pointer"
                style={{
                  border: 'none',
                  background: 'transparent',
                  color: copied ? 'var(--success)' : 'var(--text-2)',
                }}
              >
                {copied ? <Check size={16} /> : <Copy size={16} />}
              </button>
            )}
            {(output || run.data) && (
              <span
                className="absolute bottom-3 left-4 right-4 truncate text-right pointer-events-none text-[11px] tabular-nums"
                style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-3)' }}
              >
                {output ? `${outputWords} kelime · ${output.length} krk` : ''}
                {output && run.data?.model ? ' · ' : ''}
                {run.data?.model || ''}
              </span>
            )}
          </div>
        </div>

        {errMsg && (
          <p role="alert" className="text-sm m-0" style={{ color: 'var(--error)' }}>
            {errMsg}
          </p>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            {output && (
              <button
                type="button"
                onClick={continueInChat}
                disabled={continuing}
                className="pm-btn-ghost px-3 py-2 text-xs"
              >
                <MessageSquarePlus size={14} /> Sohbette Devam Et
              </button>
            )}
          </div>
          <div className="flex items-center gap-3 ml-auto">
            <span
              className="hidden text-xs md:inline"
              style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-3)' }}
            >
              Ctrl+Enter
            </span>
            <button type="button" onClick={go} disabled={!canRun} className="pm-btn-primary px-5 py-2 text-sm">
              {run.isPending ? <Loader2 size={16} className="animate-spin" /> : <Languages size={16} />}
              Çevir
            </button>
          </div>
        </div>
      </div>

      {/* Son Çeviriler (Yerel Geçmiş) */}
      {history.length > 0 && (
        <div className="pm-card p-4">
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => setHistoryOpen((v) => !v)}
              className="flex items-center gap-2 text-xs font-semibold cursor-pointer"
              style={{ background: 'none', border: 'none', color: 'var(--text)', padding: 0 }}
            >
              {historyOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
              <History size={14} style={{ color: 'var(--accent)' }} />
              <span>Son Çeviriler ({history.length})</span>
            </button>
            {historyOpen && history.some((x) => !x.pinned) && (
              <button
                type="button"
                onClick={clearUnpinned}
                className="text-[11px] hover:underline"
                style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
              >
                Sabitsizleri temizle
              </button>
            )}
          </div>

          {historyOpen && (
            <div className="mt-3 space-y-2 max-h-80 overflow-y-auto">
              {[...history]
                .sort((a, b) => Number(b.pinned) - Number(a.pinned))
                .map((h) => (
                  <div
                    key={h.id}
                    className="p-2.5 rounded-lg flex items-start gap-2"
                    style={{ background: 'var(--surface-2)', border: '1px solid var(--border-2)' }}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        setSource(h.source || 'auto')
                        setTarget(h.target)
                        setTone(h.tone || 'natural')
                        setText(h.input)
                      }}
                      className="flex-1 text-left min-w-0 cursor-pointer"
                      style={{ background: 'none', border: 'none', padding: 0 }}
                      title="Editöre yükle"
                    >
                      <div className="flex items-center gap-1.5 text-[10px] font-mono mb-1" style={{ color: 'var(--text-3)' }}>
                        <span className="uppercase">{h.source} → {h.target}</span>
                        <span>· {tones.find((t) => t.code === h.tone)?.name || h.tone}</span>
                      </div>
                      <div className="text-xs truncate" style={{ color: 'var(--text-2)' }}>{h.input}</div>
                      <div className="text-xs truncate font-medium mt-0.5" style={{ color: 'var(--text)' }}>{h.output}</div>
                    </button>
                    <div className="flex items-center gap-0.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => copy(h.output)}
                        className="p-1 rounded hover:bg-[var(--surface-3)]"
                        style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
                        title="Çeviriyi kopyala"
                      >
                        <Copy size={12} />
                      </button>
                      <button
                        type="button"
                        onClick={() => toggleHistoryPin(h.id)}
                        className="p-1 rounded hover:bg-[var(--surface-3)]"
                        style={{ background: 'none', border: 'none', color: h.pinned ? 'var(--accent)' : 'var(--text-3)', cursor: 'pointer' }}
                        title={h.pinned ? 'Sabitlemeyi kaldır' : 'Sabitle'}
                      >
                        <Star size={12} fill={h.pinned ? 'currentColor' : 'none'} />
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteHistoryItem(h.id)}
                        className="p-1 rounded hover:bg-[var(--surface-3)]"
                        style={{ background: 'none', border: 'none', color: 'var(--error)', cursor: 'pointer' }}
                        title="Sil"
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  </div>
                ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
