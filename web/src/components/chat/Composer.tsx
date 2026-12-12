import { useRef, useState, useEffect, useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { Send, Paperclip, Square, X, FileStack, Globe, Plus, Check, Mic, MicOff } from 'lucide-react'
import ModelSelector from './ModelSelector'
import { motion, AnimatePresence } from 'framer-motion'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useUIStore } from '../../store/uiStore'
import { clearUpload } from '../../api/chats'
import { listPrompts, markPromptUsed } from '../../api/prompts'
import { api, fetchWithAuth } from '../../api/client'
import { expandSlashWithMeta, matchSlash } from '../../lib/slashCommands'
import { toast } from '../ui/Feedback'

interface Props {
  chatId: string
  model?: string
  tokenCount?: number
  maxTokens?: number
  onModelChange?: (model: string) => void
}

interface UploadedFile {
  name: string
  num_images: number
  images_ignored: number
  text_chars: number
}

interface TokenContextRingProps {
  tokenCount: number
  currentMaxTokens: number
  tokenPct: number
  ringColor: string
  showTokenSettings: boolean
  setShowTokenSettings: React.Dispatch<React.SetStateAction<boolean>>
  onChangeNumCtx: (val: number) => void
}

function TokenContextRing({
  tokenCount,
  currentMaxTokens,
  tokenPct,
  ringColor,
  showTokenSettings,
  setShowTokenSettings,
  onChangeNumCtx,
}: TokenContextRingProps) {
  const { t } = useTranslation()
  const pct = Math.min(1, Math.max(0, tokenPct))
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!showTokenSettings) return
    const onDocDown = (e: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setShowTokenSettings(false)
      }
    }
    document.addEventListener('pointerdown', onDocDown)
    return () => document.removeEventListener('pointerdown', onDocDown)
  }, [showTokenSettings, setShowTokenSettings])

  return (
    <div
      ref={containerRef}
      className="relative flex items-center"
      onMouseEnter={() => { if (window.matchMedia('(hover: hover)').matches) setShowTokenSettings(true) }}
      onMouseLeave={() => { if (window.matchMedia('(hover: hover)').matches) setShowTokenSettings(false) }}
    >
      <button
        type="button"
        onClick={() => setShowTokenSettings((v) => !v)}
        className="flex items-center justify-center rounded-lg p-1 hover:bg-[var(--surface-2)] transition-colors"
        style={{ background: 'none', border: 'none', cursor: 'pointer' }}
        title={`${Math.round(pct * 100)}% ${t('chat.tokenInfo.used')}`}
      >
        <svg width="24" height="24" viewBox="0 0 28 28" className="shrink-0">
          <circle cx="14" cy="14" r="11" fill="none" stroke="var(--border)" strokeWidth="2.2" />
          <circle
            cx="14"
            cy="14"
            r="11"
            fill="none"
            stroke={ringColor}
            strokeWidth="2.2"
            strokeDasharray={`${2 * Math.PI * 11}`}
            strokeDashoffset={`${2 * Math.PI * 11 * (1 - pct)}`}
            strokeLinecap="round"
            transform="rotate(-90 14 14)"
            style={{ transition: 'stroke-dashoffset 0.5s, stroke 0.3s' }}
          />
        </svg>
      </button>

      <AnimatePresence>
        {showTokenSettings && (
          <motion.div
            initial={{ opacity: 0, y: 5 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 5 }}
            className="absolute bottom-full right-0 mb-3 p-3 rounded-[var(--radius)] shadow-lg border w-56 max-w-[calc(100vw-2rem)] z-50 cursor-default"
            style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)', boxShadow: 'var(--shadow-xl)' }}
          >
            <div className="mb-2.5">
              <div className="flex items-center justify-between text-xs font-semibold" style={{ color: ringColor }}>
                <span>{Math.round(pct * 100)}% {t('chat.tokenInfo.used')}</span>
                <span>{(currentMaxTokens / 1024).toFixed(0)}K {t('chat.tokenInfo.contextWindow')}</span>
              </div>
              <div className="text-[11px] font-mono mt-0.5" style={{ color: 'var(--text-3)' }}>
                {tokenCount.toLocaleString('tr-TR')} / {currentMaxTokens.toLocaleString('tr-TR')} tok
              </div>
            </div>

            <div className="mb-2.5" style={{ borderTop: '1px solid var(--border)' }} />

            <div className="flex items-center justify-between text-xs mb-1" style={{ color: 'var(--text-2)' }}>
              <span>{t('chat.quickSettings.numCtx')}</span>
              <span className="font-mono" style={{ color: 'var(--accent)' }}>
                {(currentMaxTokens / 1024).toFixed(0)}K
              </span>
            </div>
            <input
              type="range"
              min="4096"
              max="131072"
              step="4096"
              value={currentMaxTokens}
              onChange={(e) => onChangeNumCtx(parseInt(e.target.value, 10))}
              className="w-full cursor-pointer"
              style={{ accentColor: 'var(--accent)' }}
            />
            <div className="text-[10px] flex justify-between opacity-50 mt-0.5 font-mono" style={{ color: 'var(--text)' }}>
              <span>4K</span><span>128K</span>
            </div>

            {currentMaxTokens > 65536 && (
              <div className="flex items-start gap-1 text-[10px] mt-2" style={{ color: 'var(--warning)' }}>
                <span>⚠️</span>
                <span>{t('chat.tokenInfo.vramWarn')}</span>
              </div>
            )}

            <div className="text-[10px] mt-2 pt-2" style={{ borderTop: '1px solid var(--border)', color: 'var(--text-3)' }}>
              {t('chat.tokenInfo.settingsHint')}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

export default function Composer({ chatId, model, tokenCount = 0, maxTokens = 250000, onModelChange }: Props) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const { data: _modelsResp } = useQuery({
    queryKey: ['models', false],
    queryFn: () => import('../../api/models').then(m => m.getModels(false)),
  })
  const { data: customPrompts = [] } = useQuery({
    queryKey: ['prompts'],
    queryFn: () => listPrompts().then((r) => r.data.prompts),
    staleTime: 60_000,
  })
  const chatModelIsVision = (_modelsResp?.data?.models || []).some(
    (m: any) => m.ollama_name === model && m.is_vision,
  )

  const setDraft = useUIStore((s) => s.setDraft)
  const globalMaxTokens = useUIStore((s) => s.globalMaxTokens)
  const genParams = useUIStore((s) => s.genParams)
  const setGenParams = useUIStore((s) => s.setGenParams)
  const injectedAttachment = useUIStore((s) => s.injectedAttachment)
  const setInjectedAttachment = useUIStore((s) => s.setInjectedAttachment)
  const composerInsert = useUIStore((s) => s.composerInsert)
  const setComposerInsert = useUIStore((s) => s.setComposerInsert)

  const [text, setText] = useState(() => useUIStore.getState().getDraft(chatId))
  const [streaming, setStreaming] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [webSearch, setWebSearch] = useState(false)
  const [compacting, setCompacting] = useState(false)
  const [listening, setListening] = useState(false)
  const [showTokenSettings, setShowTokenSettings] = useState(false)
  const [mobileToolsOpen, setMobileToolsOpen] = useState(false)
  const [attachment, setAttachment] = useState<UploadedFile | null>(null)
  const [dragOver, setDragOver] = useState(false)
  const [slashIdx, setSlashIdx] = useState(0)
  const [slashDismissed, setSlashDismissed] = useState(false)

  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const abortRef = useRef<AbortController | null>(null)
  const editIdRef = useRef<number | null>(null)
  const stopTimerRef = useRef<number | null>(null)
  const recRef = useRef<any>(null)
  const prevTitleRef = useRef<string | null>(null)

  const speechSupported =
    typeof window !== 'undefined' &&
    Boolean((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition)

  const autoResize = useCallback(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = Math.min(el.scrollHeight, 200) + 'px'
  }, [])

  useEffect(() => { autoResize() }, [text, autoResize])

  useEffect(() => {
    setDraft(chatId, text)
  }, [chatId, text, setDraft])

  useEffect(() => {
    setSlashIdx(0)
    setSlashDismissed(false)
  }, [text])

  useEffect(() => {
    const handler = (e: Event) => {
      const { chatId: cid, text: tVal, messageId } = (e as CustomEvent).detail
      if (cid === chatId) {
        setText(tVal)
        editIdRef.current = typeof messageId === 'number' ? messageId : null
        textareaRef.current?.focus()
      }
    }
    window.addEventListener('edit-message', handler)
    return () => window.removeEventListener('edit-message', handler)
  }, [chatId])

  useEffect(() => {
    const handler = (e: Event) => {
      const ev = (e as CustomEvent).detail
      if (ev.chatId !== chatId) return
      if (ev.type === 'start') setStreaming(true)
      if (ev.type === 'done' || ev.type === 'error') {
        setStreaming(false)
        if (stopTimerRef.current != null) {
          window.clearTimeout(stopTimerRef.current)
          stopTimerRef.current = null
        }
      }
    }
    window.addEventListener('chat-stream', handler)
    return () => window.removeEventListener('chat-stream', handler)
  }, [chatId])

  useEffect(() => {
    if (injectedAttachment) {
      setAttachment(injectedAttachment)
      setInjectedAttachment(null)
    }
  }, [injectedAttachment, setInjectedAttachment])

  useEffect(() => {
    if (composerInsert == null) return
    setText((prev) => (prev.trim() ? `${prev.trimEnd()}\n${composerInsert}` : composerInsert))
    setComposerInsert(null)
    window.setTimeout(() => textareaRef.current?.focus(), 20)
  }, [composerInsert, setComposerInsert])

  useEffect(() => {
    if (streaming) {
      if (prevTitleRef.current === null && !document.title.startsWith('●')) {
        prevTitleRef.current = document.title
      }
      document.title = '● Yanıt üretiliyor… — LocalAgent'
    } else if (prevTitleRef.current !== null) {
      if (document.title.startsWith('●')) {
        document.title = prevTitleRef.current
      }
      prevTitleRef.current = null
    }
  }, [streaming])

  useEffect(() => {
    return () => {
      try { recRef.current?.stop?.() } catch {}
      recRef.current = null
    }
  }, [])

  const toggleVoice = () => {
    if (!speechSupported) return
    try {
      if (listening && recRef.current) {
        recRef.current.stop()
        setListening(false)
        return
      }
      const Rec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition
      const rec = new Rec()
      rec.lang = i18n.language === 'en' ? 'en-US' : 'tr-TR'
      rec.interimResults = false
      rec.continuous = false
      rec.onresult = (ev: any) => {
        const transcript = Array.from(ev.results || [])
          .map((r: any) => r[0]?.transcript || '')
          .join(' ')
          .trim()
        if (transcript) {
          setText((prev) => (prev.trim() ? `${prev.trimEnd()} ${transcript}` : transcript))
        }
      }
      rec.onerror = () => setListening(false)
      rec.onend = () => {
        setListening(false)
        recRef.current = null
      }
      recRef.current = rec
      setListening(true)
      rec.start()
    } catch {
      setListening(false)
    }
  }

  const currentMaxTokens = genParams.num_ctx || globalMaxTokens || maxTokens
  const tokenPct = currentMaxTokens > 0 ? tokenCount / currentMaxTokens : 0
  const ringColor = tokenPct > 0.95 ? 'var(--error)' : tokenPct > 0.8 ? 'var(--warning)' : 'var(--accent)'

  const streamFrom = async (url: string, body?: object) => {
    abortRef.current = new AbortController()
    setStreaming(true)

    window.dispatchEvent(new CustomEvent('chat-stream', {
      detail: { chatId, type: 'start' },
    }))

    try {
      const resp = await fetchWithAuth(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
        signal: abortRef.current.signal,
      })

      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: 'Hata' }))
        window.dispatchEvent(new CustomEvent('chat-stream', {
          detail: { chatId, type: 'error', message: err.detail },
        }))
        return
      }

      const reader = resp.body!.getReader()
      const decoder = new TextDecoder()
      let buf = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += decoder.decode(value, { stream: true })
        const lines = buf.split('\n')
        buf = lines.pop() || ''
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          try {
            const ev = JSON.parse(line.slice(6))
            if (ev.type === 'compacted') {
              window.dispatchEvent(new CustomEvent('chat-stream', {
                detail: { chatId, type: 'status', status: 'summarizing', message: t('chat.status.summarized') },
              }))
            }
            window.dispatchEvent(new CustomEvent('chat-stream', { detail: { ...ev, chatId } }))
          } catch {}
        }
      }
    } catch (err: any) {
      if (err.name !== 'AbortError') {
        window.dispatchEvent(new CustomEvent('chat-stream', {
          detail: { chatId, type: 'error', message: t('chat.status.connectionError') },
        }))
      }
    }
    setStreaming(false)
    setAttachment(null)
  }

  const sendMessageText = async (rawContent: string, allowEmptyWithAttachment = false) => {
    if (streaming) return
    const { text: expanded, customId } = expandSlashWithMeta(rawContent.trim(), customPrompts)
    let content = expanded
    if (customId) {
      markPromptUsed(customId).then(() => qc.invalidateQueries({ queryKey: ['prompts'] })).catch(() => {})
    }
    if (!content && !(allowEmptyWithAttachment && attachment)) return

    if (!content && attachment) {
      content = `[Dosya eklendi: ${attachment.name}]`
    }

    const _editId = editIdRef.current
    editIdRef.current = null

    setText('')
    setDraft(chatId, '')
    const tempId = crypto.randomUUID()
    window.dispatchEvent(new CustomEvent('chat-stream', {
      detail: { chatId, type: 'optimistic-user', content, tempId },
    }))
    const { num_predict, temperature, top_p, num_ctx: storeCtx } = useUIStore.getState().genParams
    const payload: any = {
      content,
      web_search: webSearch,
      num_ctx: storeCtx,
      temperature,
      top_p,
    }
    if (num_predict && num_predict > 0) payload.num_predict = num_predict
    if (_editId != null) payload.edit_message_id = _editId

    await streamFrom(`/api/v2/chats/${chatId}/messages`, payload)
  }

  const sendMessage = () => sendMessageText(text, true)

  // WelcomeScreen'den gelen ilk istemi otomatik gönder
  useEffect(() => {
    try {
      const raw = sessionStorage.getItem('pending-initial-prompt')
      if (!raw) return
      const parsed = JSON.parse(raw)
      if (parsed?.chatId === chatId && parsed?.content) {
        sessionStorage.removeItem('pending-initial-prompt')
        sendMessageText(parsed.content)
      }
    } catch {}
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chatId])

  useEffect(() => {
    const handler = (e: Event) => {
      const { chatId: cid } = (e as CustomEvent).detail
      if (cid !== chatId || streaming) return
      streamFrom(`/api/v2/chats/${chatId}/regenerate`)
    }
    window.addEventListener('regenerate', handler)
    return () => window.removeEventListener('regenerate', handler)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chatId, streaming])

  const stopGeneration = useCallback(async () => {
    const finishLocally = () => {
      abortRef.current?.abort()
      window.dispatchEvent(new CustomEvent('chat-stream', { detail: { chatId, type: 'done' } }))
    }
    try {
      await api.post(`/api/v2/chats/${chatId}/stop`)
      if (stopTimerRef.current != null) window.clearTimeout(stopTimerRef.current)
      stopTimerRef.current = window.setTimeout(() => {
        stopTimerRef.current = null
        finishLocally()
      }, 5000)
    } catch {
      finishLocally()
    }
  }, [chatId])

  // Streaming sırasında Escape ile üretimi durdur
  useEffect(() => {
    if (!streaming) return
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        stopGeneration()
      }
    }
    window.addEventListener('keydown', onEsc)
    return () => window.removeEventListener('keydown', onEsc)
  }, [streaming, stopGeneration])

  const manualCompact = async () => {
    if (!chatId || compacting) return
    setCompacting(true)
    try {
      await api.post(`/api/v2/chats/${chatId}/compact`)
      qc.invalidateQueries({ queryKey: ['chat', chatId] })
      toast(t('chat.status.summarized'), 'success')
    } catch (err: any) {
      toast(err?.response?.data?.detail || err?.message || t('errors.serverError'), 'error')
    } finally {
      setCompacting(false)
    }
  }

  const handleFile = async (file: File) => {
    if (file.size > 40 * 1024 * 1024) {
      toast(t('chat.composer.fileTooBig', { max: 40 }), 'error')
      return
    }
    if (file.type.startsWith('image/') && !chatModelIsVision) {
      window.dispatchEvent(new CustomEvent('chat-stream', {
        detail: { chatId, type: 'status', status: 'error', message: t('chat.status.noVision') },
      }))
      return
    }
    setUploading(true)

    window.dispatchEvent(new CustomEvent('chat-stream', {
      detail: { chatId, type: 'status', status: 'uploading', message: t('chat.status.uploading'), progress: 0 },
    }))

    try {
      const form = new FormData()
      form.append('file', file)
      const qs = chatModelIsVision ? '?direct_vision=true' : ''

      const resp = await fetchWithAuth(`/api/v2/chats/${chatId}/upload${qs}`, {
        method: 'POST',
        body: form,
      })

      if (!resp.ok) throw new Error(t('chat.status.uploadError'))

      const reader = resp.body!.getReader()
      const decoder = new TextDecoder()
      let buf = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += decoder.decode(value, { stream: true })
        const lines = buf.split('\n')
        buf = lines.pop() || ''
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          try {
            const ev = JSON.parse(line.slice(6))
            if (ev.type === 'progress') {
              const pct = ev.total > 0 ? Math.round((ev.current / ev.total) * 100) : undefined
              window.dispatchEvent(new CustomEvent('chat-stream', {
                detail: { chatId, type: 'status', status: 'processing', message: ev.message, progress: pct },
              }))
            } else if (ev.type === 'done') {
              setAttachment(ev.result)
              // Düzenleme kaynağı olarak saklanan fotoğraf yok sayılmış sayılmaz (edit_image kullanır).
              const ignored = ev.result?.edit_source ? 0 : (ev.result?.images_ignored || 0)
              window.dispatchEvent(new CustomEvent('chat-stream', {
                detail: ignored > 0
                  ? { chatId, type: 'status', status: 'error', message: t('chat.status.imagesIgnored', { count: ignored }) }
                  : { chatId, type: 'status', status: 'success', message: t('chat.status.fileReady') },
              }))
            } else if (ev.type === 'error') {
              window.dispatchEvent(new CustomEvent('chat-stream', {
                detail: { chatId, type: 'status', status: 'error', message: ev.message || t('chat.status.uploadFailed') },
              }))
            }
          } catch {}
        }
      }
    } catch (err: any) {
      toast(err.message || t('chat.status.uploadFailed'), 'error')
      window.dispatchEvent(new CustomEvent('chat-stream', {
        detail: { chatId, type: 'status-clear' },
      }))
    } finally {
      setUploading(false)
    }
  }

  const removeAttachment = async () => {
    await clearUpload(chatId).catch(() => {})
    setAttachment(null)
  }

  const onPaste = (e: React.ClipboardEvent) => {
    const items = e.clipboardData.items
    for (const item of items) {
      if (item.type.startsWith('image/')) {
        const file = item.getAsFile()
        if (file) handleFile(file)
      }
    }
  }

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files[0]
    if (file) handleFile(file)
  }

  const slashMatches = !streaming && !slashDismissed ? matchSlash(text, customPrompts) : []

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (slashMatches.length > 0) {
      if (e.key === 'ArrowDown') {
        e.preventDefault()
        setSlashIdx((i) => (i + 1) % slashMatches.length)
        return
      }
      if (e.key === 'ArrowUp') {
        e.preventDefault()
        setSlashIdx((i) => (i - 1 + slashMatches.length) % slashMatches.length)
        return
      }
      if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) {
        e.preventDefault()
        const chosen = slashMatches[slashIdx] ?? slashMatches[0]
        if (chosen) {
          setText(`/${chosen.cmd} `)
          setSlashIdx(0)
        }
        return
      }
      if (e.key === 'Escape') {
        e.preventDefault()
        setSlashDismissed(true)
        return
      }
    }

    if (e.key === 'Escape' && streaming) {
      e.preventDefault()
      stopGeneration()
      return
    }

    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  const canSend = (Boolean(text.trim()) || Boolean(attachment)) && !uploading && !streaming

  return (
    <div
      className="chat-composer-container pt-2.5 pb-[max(0.75rem,env(safe-area-inset-bottom))] md:pb-3 relative"
      style={{ background: 'transparent' }}
      onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
      onDragLeave={() => setDragOver(false)}
      onDrop={onDrop}
    >
      <div className="w-full">
        {/* Dosya eki önizleme */}
        <AnimatePresence>
          {attachment && (
            <motion.div
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 8 }}
              className="flex items-center gap-2 mb-2 px-3 py-2 rounded-[var(--radius)]"
              style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
            >
              <span className="text-sm truncate flex-1" style={{ color: 'var(--text)' }}>
                📎 {attachment.name}
                <span className="ml-2 text-xs font-mono" style={{ color: 'var(--text-3)' }}>
                  {attachment.num_images > 0 && !attachment.images_ignored ? `${attachment.num_images} ${t('chat.attachment.images')} · ` : ''}
                  {attachment.text_chars > 0 ? `${attachment.text_chars} ${t('chat.attachment.chars')}` : ''}
                </span>
                {attachment.num_images > 5 && !attachment.images_ignored && (
                  <div className="text-[10px] mt-1" style={{ color: 'var(--warning)' }}>
                    {t('chat.attachment.longDocWarn')}
                  </div>
                )}
              </span>
              <button
                type="button"
                onClick={removeAttachment}
                className="p-1 rounded hover:bg-[var(--surface-3)]"
                style={{ color: 'var(--text-3)' }}
              >
                <X size={14} />
              </button>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Sürükle-bırak overlay */}
        <AnimatePresence>
          {dragOver && (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="absolute inset-0 flex items-center justify-center rounded-[var(--radius-lg)] z-10 pointer-events-none"
              style={{
                background: 'color-mix(in srgb, var(--accent) 12%, transparent)',
                border: '2px dashed var(--accent)',
              }}
            >
              <p className="text-sm font-medium" style={{ color: 'var(--accent)' }}>
                {t('chat.composer.dropFile')}
              </p>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Slash komut önerileri (klavye ile gezilebilir) */}
        {slashMatches.length > 0 && (
          <div
            className="mb-2 rounded-[var(--radius)] border overflow-hidden"
            style={{ borderColor: 'var(--border)', background: 'var(--surface)', boxShadow: 'var(--shadow-md)' }}
          >
            {slashMatches.map((cmd, idx) => {
              const active = idx === slashIdx
              return (
                <button
                  key={cmd.cmd}
                  type="button"
                  onMouseEnter={() => setSlashIdx(idx)}
                  onClick={() => { setText(`/${cmd.cmd} `); textareaRef.current?.focus() }}
                  className="w-full flex items-center gap-2.5 px-3 py-2 text-left transition-colors"
                  style={{ background: active ? 'var(--accent-soft)' : 'transparent' }}
                >
                  <span className="text-xs font-mono font-semibold" style={{ color: 'var(--accent)' }}>{cmd.label}</span>
                  <span className="text-xs flex-1 truncate" style={{ color: 'var(--text-2)' }}>{cmd.desc}</span>
                  {cmd.custom && (
                    <span
                      className="text-[10px] font-mono px-1.5 py-0.5 rounded"
                      style={{ background: 'var(--surface-2)', color: 'var(--text-3)', border: '1px solid var(--border)' }}
                    >
                      Kişisel
                    </span>
                  )}
                </button>
              )
            })}
          </div>
        )}

        {/* Model seçici + mobil kontrol şeridi */}
        <div className="flex min-w-0 items-center justify-between mb-1.5 gap-2">
          {onModelChange ? (
            <ModelSelector value={model ?? ''} onChange={onModelChange} direction="up" />
          ) : <div />}

          <div className="flex items-center gap-1 md:hidden shrink-0">
            {tokenCount > 0 && (
              <TokenContextRing
                tokenCount={tokenCount}
                currentMaxTokens={currentMaxTokens}
                tokenPct={tokenPct}
                ringColor={ringColor}
                showTokenSettings={showTokenSettings}
                setShowTokenSettings={setShowTokenSettings}
                onChangeNumCtx={(val) => setGenParams({ num_ctx: val })}
              />
            )}

            <div className="relative">
              <button
                type="button"
                onClick={() => setMobileToolsOpen((v) => !v)}
                className="flex items-center justify-center rounded-lg shrink-0 transition-colors hover:bg-[var(--surface-2)]"
                style={{ color: mobileToolsOpen ? 'var(--accent)' : 'var(--text-2)', height: '32px', width: '32px' }}
              >
                <Plus size={18} style={{ transform: mobileToolsOpen ? 'rotate(45deg)' : 'none', transition: 'transform .15s' }} />
                {webSearch && !mobileToolsOpen && (
                  <span
                    className="absolute top-0.5 right-0.5 w-[7px] h-[7px] rounded-full"
                    style={{ background: 'var(--accent)' }}
                  />
                )}
              </button>
              <AnimatePresence>
                {mobileToolsOpen && (
                  <>
                    <div className="fixed inset-0 z-40" onClick={() => setMobileToolsOpen(false)} />
                    <motion.div
                      initial={{ opacity: 0, y: 8, scale: 0.96 }}
                      animate={{ opacity: 1, y: 0, scale: 1 }}
                      exit={{ opacity: 0, y: 8, scale: 0.96 }}
                      transition={{ duration: 0.13 }}
                      className="absolute bottom-full right-0 mb-2 w-52 py-1.5 rounded-[var(--radius)] z-50 shadow-lg origin-bottom-right"
                      style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
                    >
                      <button
                        type="button"
                        onClick={() => { fileInputRef.current?.click(); setMobileToolsOpen(false) }}
                        disabled={uploading}
                        className="w-full flex items-center gap-2.5 px-3 py-2 text-sm text-left transition-colors hover:bg-[var(--surface-2)] disabled:opacity-50"
                        style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text)' }}
                      >
                        <Paperclip size={15} /> {t('chat.composer.attachFile')}
                      </button>
                      <button
                        type="button"
                        onClick={() => setWebSearch((v) => !v)}
                        className="w-full flex items-center justify-between gap-2.5 px-3 py-2 text-sm text-left transition-colors hover:bg-[var(--surface-2)]"
                        style={{ background: 'none', border: 'none', cursor: 'pointer', color: webSearch ? 'var(--accent)' : 'var(--text)' }}
                      >
                        <span className="flex items-center gap-2.5"><Globe size={15} /> {t('chat.webSearch')}</span>
                        {webSearch && <Check size={14} />}
                      </button>
                      <button
                        type="button"
                        onClick={() => { manualCompact(); setMobileToolsOpen(false) }}
                        disabled={compacting}
                        className="w-full flex items-center gap-2.5 px-3 py-2 text-sm text-left transition-colors hover:bg-[var(--surface-2)] disabled:opacity-50"
                        style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text)' }}
                      >
                        <FileStack size={15} className={compacting ? 'animate-spin' : ''} /> {t('chat.compact')}
                      </button>
                      {speechSupported && (
                        <button
                          type="button"
                          onClick={() => { toggleVoice(); setMobileToolsOpen(false) }}
                          className="w-full flex items-center gap-2.5 px-3 py-2 text-sm text-left transition-colors hover:bg-[var(--surface-2)]"
                          style={{ background: 'none', border: 'none', cursor: 'pointer', color: listening ? 'var(--accent)' : 'var(--text)' }}
                        >
                          {listening ? <MicOff size={15} /> : <Mic size={15} />}
                          {listening ? 'Dinlemeyi durdur' : 'Sesle yazdır'}
                        </button>
                      )}
                    </motion.div>
                  </>
                )}
              </AnimatePresence>
            </div>

            {streaming ? (
              <button
                type="button"
                onClick={stopGeneration}
                className="flex items-center justify-center transition-colors hover:brightness-110"
                style={{
                  color: '#faf8f3',
                  background: 'var(--error)',
                  border: 'none',
                  borderRadius: 8,
                  height: '32px',
                  width: '32px',
                  cursor: 'pointer',
                }}
                title={t('chat.stop')}
              >
                <Square size={14} fill="currentColor" />
              </button>
            ) : (
              <button
                type="button"
                onClick={sendMessage}
                disabled={!canSend}
                className="flex items-center justify-center transition-opacity disabled:opacity-40 hover:brightness-110"
                style={{
                  background: canSend ? 'var(--grad)' : 'var(--surface-2)',
                  color: canSend ? 'var(--accent-fg)' : 'var(--text-3)',
                  border: 'none',
                  borderRadius: 8,
                  height: '32px',
                  width: '32px',
                  cursor: 'pointer',
                }}
                title={t('chat.composer.send')}
              >
                <Send size={14} />
              </button>
            )}
          </div>
        </div>

        {/* Ana giriş kartı */}
        <div
          className="relative flex items-end gap-1.5 p-2 md:px-2.5 transition-colors border focus-within:border-[var(--border-strong)]"
          style={{
            background: 'var(--surface)',
            borderColor: 'var(--border)',
            borderRadius: 10,
            boxShadow: 'var(--shadow)',
          }}
        >
          {/* Sol Butonlar (Masaüstü) */}
          <div className="hidden md:flex items-center gap-1 shrink-0">
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={uploading}
              className="flex items-center justify-center p-2 rounded-lg shrink-0 transition-colors hover:bg-[var(--surface-2)]"
              style={{ color: uploading ? 'var(--text-3)' : 'var(--text-2)', height: '36px', width: '36px' }}
              title={t('chat.composer.attachFile')}
            >
              <Paperclip size={17} />
            </button>

            <button
              type="button"
              onClick={() => setWebSearch((v) => !v)}
              onMouseDown={(e) => e.preventDefault()}
              className="flex items-center justify-center p-2 rounded-lg shrink-0 transition-colors hover:bg-[var(--surface-2)]"
              style={{
                color: webSearch ? 'var(--accent)' : 'var(--text-2)',
                background: webSearch ? 'var(--accent-soft)' : 'transparent',
                height: '36px',
                width: '36px',
              }}
              title={t('chat.webSearch')}
            >
              <Globe size={17} />
            </button>

            {speechSupported && (
              <button
                type="button"
                onClick={toggleVoice}
                onMouseDown={(e) => e.preventDefault()}
                className={`flex items-center justify-center p-2 rounded-lg shrink-0 transition-colors hover:bg-[var(--surface-2)] ${listening ? 'animate-pulse' : ''}`}
                style={{
                  color: listening ? 'var(--accent)' : 'var(--text-2)',
                  background: listening ? 'var(--accent-soft)' : 'transparent',
                  height: '36px',
                  width: '36px',
                }}
                title={listening ? 'Dinlemeyi durdur' : 'Sesle yazdır'}
              >
                {listening ? <MicOff size={17} /> : <Mic size={17} />}
              </button>
            )}
          </div>

          <input
            ref={fileInputRef}
            type="file"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0]
              e.target.value = ''
              if (f) handleFile(f)
            }}
          />

          {/* Textarea — streaming sırasında da taslak yazılabilir */}
          <textarea
            ref={textareaRef}
            value={text}
            onChange={(e) => { setText(e.target.value); autoResize() }}
            onKeyDown={onKeyDown}
            onPaste={onPaste}
            placeholder={streaming ? 'Sonraki mesajınızı yazabilirsiniz (Esc durdurur)…' : t('chat.composer.placeholder')}
            rows={1}
            className="flex-1 resize-none text-sm bg-transparent outline-none leading-relaxed py-1.5 px-1"
            style={{ color: 'var(--text)', minHeight: '24px', maxHeight: '200px' }}
          />

          {/* Sağ Butonlar (Masaüstü) */}
          <div className="hidden md:flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={manualCompact}
              disabled={compacting}
              className="flex items-center justify-center p-1.5 md:p-2 rounded-lg transition-colors hover:bg-[var(--surface-2)] disabled:opacity-50"
              style={{ height: '36px', width: '36px', color: compacting ? 'var(--accent)' : 'var(--text-3)' }}
              title={t('chat.compactHint')}
            >
              <FileStack size={16} className={compacting ? 'animate-spin' : ''} />
            </button>

            {tokenCount > 0 && (
              <TokenContextRing
                tokenCount={tokenCount}
                currentMaxTokens={currentMaxTokens}
                tokenPct={tokenPct}
                ringColor={ringColor}
                showTokenSettings={showTokenSettings}
                setShowTokenSettings={setShowTokenSettings}
                onChangeNumCtx={(val) => setGenParams({ num_ctx: val })}
              />
            )}

            {streaming ? (
              <button
                type="button"
                onClick={stopGeneration}
                className="flex items-center justify-center transition-colors hover:brightness-110"
                style={{
                  color: '#faf8f3',
                  background: 'var(--error)',
                  border: 'none',
                  borderRadius: 8,
                  height: '36px',
                  width: '36px',
                  cursor: 'pointer',
                }}
                title={`${t('chat.stop')} (Esc)`}
              >
                <Square size={14} fill="currentColor" />
              </button>
            ) : (
              <button
                type="button"
                onClick={sendMessage}
                disabled={!canSend}
                className="flex items-center justify-center transition-all disabled:opacity-40 hover:brightness-110"
                style={{
                  background: canSend ? 'var(--grad)' : 'var(--surface-2)',
                  color: canSend ? 'var(--accent-fg)' : 'var(--text-3)',
                  border: 'none',
                  borderRadius: 8,
                  height: '36px',
                  width: '36px',
                  cursor: canSend ? 'pointer' : 'not-allowed',
                }}
                title={t('chat.composer.send')}
              >
                <Send size={15} />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
