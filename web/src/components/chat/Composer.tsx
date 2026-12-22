import { useRef, useState, useEffect, useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowUp, FileText, Globe, Mic, MicOff, Paperclip, Plus, Square, X } from 'lucide-react'
import ModelSelector from './ModelSelector'
import ContextRing from './ContextRing'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useUIStore } from '../../store/uiStore'
import { clearUpload } from '../../api/chats'
import { listPrompts, markPromptUsed } from '../../api/prompts'
import { api, fetchWithAuth } from '../../api/client'
import { expandSlashWithMeta, matchSlash } from '../../lib/slashCommands'
import { readSse } from '../../lib/sse'
import { errorText } from '../../lib/errors'
import { getModels } from '../../api/models'
import { toast } from '../ui/Feedback'
import { Menu } from '../ui/kit'

interface Props {
  chatId: string
  model?: string
  tokenCount?: number
  onModelChange: (model: string) => void
  onOpenSettings: () => void
}

interface UploadedFile {
  name: string
  num_images: number
  images_ignored: number
  text_chars: number
}

export default function Composer({ chatId, model, tokenCount = 0, onModelChange, onOpenSettings }: Props) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const { data: modelsResp } = useQuery({ queryKey: ['models', false], queryFn: () => getModels(false) })
  const { data: customPrompts = [] } = useQuery({
    queryKey: ['prompts'],
    queryFn: () => listPrompts().then((r) => r.data.prompts),
    staleTime: 60_000,
  })
  const chatModelIsVision = (modelsResp?.data?.models || []).some(
    (m) => m.ollama_name === model && m.is_vision,
  )

  const setDraft = useUIStore((s) => s.setDraft)
  const numCtx = useUIStore((s) => s.genParams.num_ctx)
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

  /** MessageList'e olay iletir (akış metni, durum satırı, hata). */
  const emit = (detail: Record<string, unknown>) =>
    window.dispatchEvent(new CustomEvent('chat-stream', { detail: { ...detail, chatId } }))
  const emitStatus = (status: string, message: string, progress?: number) =>
    emit({ type: 'status', status, message, progress })

  const streamFrom = async (url: string, body?: object) => {
    abortRef.current = new AbortController()
    setStreaming(true)
    emit({ type: 'start' })
    try {
      const resp = await fetchWithAuth(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
        signal: abortRef.current.signal,
      })
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: 'Hata' }))
        emit({ type: 'error', message: err.detail })
        return
      }
      for await (const ev of readSse(resp)) {
        if (ev.type === 'compacted') emitStatus('summarizing', t('chat.status.summarized'))
        emit(ev)
      }
    } catch (err: any) {
      if (err.name !== 'AbortError') emit({ type: 'error', message: t('chat.status.connectionError') })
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
    emit({ type: 'optimistic-user', content, tempId })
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
    } catch (err) {
      toast(errorText(err, t('errors.serverError')), 'error')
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
      emitStatus('error', t('chat.status.noVision'))
      return
    }
    setUploading(true)
    emitStatus('uploading', t('chat.status.uploading'), 0)
    try {
      const form = new FormData()
      form.append('file', file)
      const qs = chatModelIsVision ? '?direct_vision=true' : ''
      const resp = await fetchWithAuth(`/api/v2/chats/${chatId}/upload${qs}`, { method: 'POST', body: form })
      if (!resp.ok) throw new Error(t('chat.status.uploadError'))
      for await (const ev of readSse(resp)) {
        if (ev.type === 'progress') {
          emitStatus('processing', ev.message, ev.total > 0 ? Math.round((ev.current / ev.total) * 100) : undefined)
        } else if (ev.type === 'done') {
          setAttachment(ev.result)
          // Düzenleme kaynağı olarak saklanan fotoğraf yok sayılmış sayılmaz (edit_image kullanır).
          const ignored = ev.result?.edit_source ? 0 : (ev.result?.images_ignored || 0)
          if (ignored > 0) emitStatus('error', t('chat.status.imagesIgnored', { count: ignored }))
          else emitStatus('success', t('chat.status.fileReady'))
        } else if (ev.type === 'error') {
          emitStatus('error', ev.message || t('chat.status.uploadFailed'))
        }
      }
    } catch (err) {
      toast(errorText(err, t('chat.status.uploadFailed')), 'error')
      emit({ type: 'status-clear' })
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
      className="content-column shrink-0 pt-1 pb-[max(0.75rem,env(safe-area-inset-bottom))]"
      onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
      onDragLeave={() => setDragOver(false)}
      onDrop={onDrop}
    >
      {/* "/" komut önerileri (klavye ile gezilebilir) */}
      {slashMatches.length > 0 && (
        <div role="listbox" className="mb-2 max-h-64 overflow-y-auto rounded-[var(--radius)]"
          style={{ border: '1px solid var(--border-strong)', background: 'var(--surface)', boxShadow: 'var(--shadow-md)' }}>
          {slashMatches.map((cmd, idx) => (
            <button
              key={cmd.cmd}
              type="button"
              role="option"
              aria-selected={idx === slashIdx}
              onMouseEnter={() => setSlashIdx(idx)}
              onClick={() => { setText(`/${cmd.cmd} `); textareaRef.current?.focus() }}
              className="w-full flex items-center gap-2.5 px-3 py-2 text-left text-[13px] cursor-pointer"
              style={{ background: idx === slashIdx ? 'var(--surface-2)' : 'transparent' }}
            >
              <span className="font-medium" style={{ color: 'var(--accent)' }}>{cmd.label}</span>
              <span className="flex-1 truncate" style={{ color: 'var(--text-2)' }}>{cmd.desc}</span>
            </button>
          ))}
        </div>
      )}

      <div className={`composer-box ${dragOver ? 'is-drag' : ''}`}>
        {attachment && (
          <div className="flex items-center gap-2 mb-1.5 pl-2.5 pr-1 py-1 rounded-[var(--radius)] text-[13px]"
            style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
            <FileText size={15} className="shrink-0" style={{ color: 'var(--accent)' }} />
            <span className="truncate">{attachment.name}</span>
            <span className="flex-1 text-xs whitespace-nowrap" style={{ color: 'var(--text-3)' }}>
              {[
                attachment.num_images > 0 && !attachment.images_ignored && `${attachment.num_images} ${t('chat.attachment.images')}`,
                attachment.text_chars > 0 && `${attachment.text_chars} ${t('chat.attachment.chars')}`,
              ].filter(Boolean).join(' · ')}
            </span>
            <button type="button" onClick={removeAttachment} aria-label={t('chat.attachment.remove')} title={t('chat.attachment.remove')}
              className="p-1.5 rounded cursor-pointer hover:bg-[var(--surface-3)]" style={{ color: 'var(--text-3)' }}>
              <X size={14} />
            </button>
          </div>
        )}
        {attachment && attachment.num_images > 5 && !attachment.images_ignored && (
          <p className="text-xs m-0 mb-1.5 px-2" style={{ color: 'var(--warning)' }}>{t('chat.attachment.longDocWarn')}</p>
        )}

        {/* Yanıt üretilirken de taslak yazılabilir */}
        <textarea
          ref={textareaRef}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          onPaste={onPaste}
          placeholder={dragOver ? t('chat.composer.dropFile') : streaming ? t('chat.composer.placeholderBusy') : t('chat.composer.placeholder')}
          aria-label={t('chat.composer.placeholder')}
          rows={1}
          className="block w-full resize-none text-[15px] bg-transparent outline-none leading-relaxed px-2 py-1.5"
          style={{ color: 'var(--text)', maxHeight: 200 }}
        />

        <div className="flex items-center gap-1 min-w-0">
          <Menu
            label={t('chat.composer.add')}
            items={[
              { label: t('chat.composer.attachFile'), icon: Paperclip, disabled: uploading, onSelect: () => fileInputRef.current?.click() },
              { label: t('chat.webSearch'), icon: Globe, checked: webSearch, onSelect: () => setWebSearch((v) => !v) },
              speechSupported && { label: t(listening ? 'chat.composer.stopVoice' : 'chat.composer.voice'), icon: listening ? MicOff : Mic, onSelect: toggleVoice },
            ]}
            trigger={({ open, toggle, ref }) => (
              <button ref={ref} type="button" onClick={toggle} aria-haspopup="menu" aria-expanded={open}
                aria-label={t('chat.composer.add')} title={t('chat.composer.add')}
                className="grid place-items-center shrink-0 w-9 h-9 rounded-[var(--radius)] cursor-pointer hover:bg-[var(--surface-2)]"
                style={{ color: 'var(--text-2)' }}>
                <Plus size={19} />
              </button>
            )}
          />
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
          <ModelSelector value={model ?? ''} onChange={onModelChange} direction="up" />
          {webSearch && <Chip icon={Globe} label={t('chat.webSearch')} closeLabel={t('chat.composer.webOff')} onClose={() => setWebSearch(false)} />}
          {listening && <Chip icon={Mic} label={t('chat.composer.listening')} closeLabel={t('chat.composer.stopVoice')} onClose={toggleVoice} />}

          <div className="ml-auto flex items-center gap-1 shrink-0">
            {tokenCount > 0 && (
              <ContextRing used={tokenCount} limit={numCtx} busy={compacting} onCompact={manualCompact} onOpenSettings={onOpenSettings} />
            )}
            {streaming ? (
              <button type="button" onClick={stopGeneration} className="send-btn is-stop" aria-label={t('chat.stop')} title={`${t('chat.stop')} (Esc)`}>
                <Square size={13} fill="currentColor" />
              </button>
            ) : (
              <button type="button" onClick={sendMessage} disabled={!canSend} className="send-btn" aria-label={t('chat.composer.send')} title={t('chat.composer.send')}>
                <ArrowUp size={17} />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

/** Açık olan geçici seçenek; × ile kapanır. Dar ekranda yalnız ikon. */
function Chip({ icon: Icon, label, closeLabel, onClose }: { icon: typeof Globe; label: string; closeLabel: string; onClose: () => void }) {
  return (
    <button type="button" onClick={onClose} title={closeLabel} aria-label={closeLabel}
      className="inline-flex items-center gap-1.5 shrink-0 px-2.5 py-1.5 rounded-lg text-xs font-medium cursor-pointer"
      style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}>
      <Icon size={14} /> <span className="hidden sm:inline">{label}</span> <X size={12} />
    </button>
  )
}
