import { useEffect, useRef, useState, useCallback, memo } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Copy,
  Check,
  RotateCcw,
  Pencil,
  ChevronDown,
  Link2,
  Wrench,
  ChevronLeft,
  ChevronRight,
  Brain,
  Code2,
  Bookmark,
  BookmarkPlus,
  GitFork,
  Volume2,
  VolumeX,
} from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeHighlight from 'rehype-highlight'
import rehypeKatex from 'rehype-katex'
import { getChat, getChatLive, selectBranch, toggleBookmark, forkChat } from '../../api/chats'
import type { Message } from '../../api/chats'
import { createPrompt } from '../../api/prompts'
import { notifyGenerationDone } from '../../lib/notifications'
import { toast } from '../ui/Feedback'
import StatusMessage, { StatusType } from './StatusMessage'
import { useAuthStore } from '../../store/authStore'
import ImageJobCard from '../images/ImageJobCard'

interface StreamState {
  streaming: boolean
  content: string
  thinking?: string
  queued?: number
  waking?: boolean
  thinkStart?: number
  thinkMs?: number
  streamStart?: number
}

interface ActivityItem {
  kind: 'status' | 'tool'
  status?: string
  label: string
}

const TOOL_LABELS: Record<string, string> = {
  web_search: 'Web araması',
  calculator: 'Hesap makinesi',
  run_python: 'Python',
  generate_image: 'Görsel üretimi',
  edit_image: 'Görsel düzenleme',
  generate_video: 'Video üretimi',
}

function bufferedMarkdown(raw: string): string {
  const codeBlockCount = (raw.match(/```/g) || []).length
  if (codeBlockCount % 2 !== 0) return raw + '\n```'
  return raw
}

function hastText(node: any): string {
  if (!node) return ''
  if (node.type === 'text') return node.value || ''
  return (node.children || []).map(hastText).join('')
}

function CodeBlock({ className, raw, children }: { className?: string; raw: string; children: any }) {
  const [copied, setCopied] = useState(false)
  const lang = /language-(\w+)/.exec(className || '')?.[1]
  const copy = () => {
    navigator.clipboard.writeText(raw)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  return (
    <div className="my-2 rounded-lg overflow-hidden" style={{ border: '1px solid var(--border)' }}>
      <div
        className="flex items-center justify-between px-3 py-1 text-[11px]"
        style={{ background: 'var(--surface-2)', color: 'var(--text-3)' }}
      >
        <span className="font-mono uppercase tracking-wide">{lang || 'kod'}</span>
        <button
          type="button"
          onClick={copy}
          className="flex items-center gap-1 transition-colors hover:text-[var(--text)]"
          style={{ color: 'var(--text-3)' }}
        >
          {copied ? <Check size={12} /> : <Copy size={12} />}
          {copied ? 'Kopyalandı' : 'Kopyala'}
        </button>
      </div>
      <pre
        className="overflow-x-auto p-3 text-[13px] leading-relaxed !m-0 !border-0 !rounded-none"
        style={{ background: 'var(--bg-subtle)', borderTop: '1px solid var(--border-2)', color: 'var(--text)' }}
      >
        <code className={`${className || ''} hljs`} style={{ background: 'transparent' }}>{children}</code>
      </pre>
    </div>
  )
}

const MD_COMPONENTS = {
  pre: ({ children }: any) => <>{children}</>,
  table: ({ children }: any) => (
    <div className="overflow-x-auto my-2">
      <table>{children}</table>
    </div>
  ),
  code(props: any) {
    const { className, children, node } = props
    const isBlock = /language-(\w+)/.test(className || '') || hastText(node).includes('\n')
    if (!isBlock) {
      return (
        <code
          className="px-1 py-0.5 rounded text-[0.85em] font-mono"
          style={{ background: 'var(--surface-2)', color: 'var(--accent)' }}
        >
          {children}
        </code>
      )
    }
    return <CodeBlock className={className} raw={hastText(node)}>{children}</CodeBlock>
  },
}

function formatMsgTime(ts?: string): string | null {
  if (!ts) return null
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return null
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

function stripMarkdownForSpeech(raw: string): string {
  return raw
    .replace(/```[\s\S]*?```/g, ' kod bloğu ')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/[*_~>-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

const MessageBubble = memo(function MessageBubble({
  msg, isStreaming, isOptimistic, isFailed, isHighlighted,
  onCopy, onEdit, onRegenerate, onSelectBranch, onBookmark, onFork, onSavePrompt,
}: {
  msg: Message
  isStreaming?: boolean
  isOptimistic?: boolean
  isFailed?: boolean
  isHighlighted?: boolean
  onCopy: (text: string) => void
  onEdit?: (text: string, messageId?: number) => void
  onRegenerate?: () => void
  onSelectBranch?: (messageId: number) => void
  onBookmark?: (messageId: number, current: boolean) => void
  onFork?: (messageId: number) => void
  onSavePrompt?: (content: string) => void
}) {
  const { t, i18n } = useTranslation()
  const [copied, setCopied] = useState(false)
  const [showSources, setShowSources] = useState(false)
  const [rawMode, setRawMode] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const isUser = msg.role === 'user'
  const isSystem = msg.role === 'system'
  const username = useAuthStore((s) => s.username)
  const userInitial = username?.[0]?.toUpperCase() || 'S'

  useEffect(() => {
    return () => {
      if (speaking && typeof window !== 'undefined' && 'speechSynthesis' in window) {
        try { window.speechSynthesis.cancel() } catch {}
      }
    }
  }, [speaking])

  const toggleSpeak = () => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return
    try {
      if (speaking) {
        window.speechSynthesis.cancel()
        setSpeaking(false)
        return
      }
      window.speechSynthesis.cancel()
      const plain = stripMarkdownForSpeech(msg.content)
      if (!plain) return
      const u = new SpeechSynthesisUtterance(plain)
      u.lang = i18n.language === 'en' ? 'en-US' : 'tr-TR'
      u.onend = () => setSpeaking(false)
      u.onerror = () => setSpeaking(false)
      setSpeaking(true)
      window.speechSynthesis.speak(u)
    } catch {
      setSpeaking(false)
    }
  }

  const copy = () => {
    navigator.clipboard.writeText(msg.content)
    setCopied(true)
    onCopy(msg.content)
    setTimeout(() => setCopied(false), 2000)
  }

  const timeStr = formatMsgTime(msg.ts)
  const speedPart =
    !isUser && !isSystem && msg.eval_ms && msg.eval_ms > 0 && msg.tokens > 0
      ? `${(msg.tokens / (msg.eval_ms / 1000)).toFixed(1)} tok/s · ${(msg.eval_ms / 1000).toFixed(1)}s`
      : null
  const metaParts = [
    !isUser && !isSystem ? msg.model : null,
    msg.tokens > 0 ? `${msg.tokens} tok` : null,
    speedPart,
    timeStr,
  ].filter(Boolean) as string[]

  return (
    <motion.div
      id={msg.id != null ? `msg-${msg.id}` : undefined}
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      className={`group flex gap-2 sm:gap-3 w-full ${isUser ? 'flex-row-reverse' : 'flex-row'}`}
    >
      {/* Avatar */}
      <div className="shrink-0 mt-1">
        <div
          className="w-7 h-7 sm:w-8 sm:h-8 flex items-center justify-center text-xs sm:text-sm font-bold"
          style={{
            borderRadius: 8,
            background: isUser ? 'var(--surface-2)' : isSystem ? 'var(--warning)' : 'var(--grad)',
            border: isUser ? '1px solid var(--border)' : 'none',
            color: isUser ? 'var(--text)' : isSystem ? '#141210' : 'var(--accent-fg)',
            fontFamily: isUser ? 'inherit' : 'var(--font-mono)',
          }}
        >
          {isUser ? userInitial : isSystem ? '!' : '›'}
        </div>
      </div>

      {/* İçerik */}
      <div className={`flex-1 min-w-0 flex flex-col gap-1 ${isUser ? 'items-end' : 'items-start'}`}>
        {/* Dosya ekleri */}
        {msg.attachments && msg.attachments.filter((a) => a.type !== 'generated_image').length > 0 && (
          <div className={`flex flex-wrap gap-1.5 mb-1 ${isUser ? 'justify-end' : 'justify-start'}`}>
            {msg.attachments.filter((a) => a.type !== 'generated_image').map((att, i) => (
              <span
                key={i}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium"
                style={{ background: 'var(--surface-2)', color: 'var(--text-2)', border: '1px solid var(--border)' }}
              >
                📎 {att.name}
                {att.num_images ? ` (${att.num_images} görsel)` : ''}
              </span>
            ))}
          </div>
        )}

        {/* Kaydedilmiş düşünme süreci */}
        {!isUser && !isSystem && msg.thinking && (
          <ThinkingPanel text={msg.thinking} live={false} defaultOpen={false} className="w-full mb-1" />
        )}

        {/* Mesaj bloğu */}
        <div
          className={`px-3 py-2.5 sm:px-4 sm:py-3 overflow-hidden transition-shadow ${isOptimistic ? 'opacity-60' : ''} ${isUser ? 'max-w-[90%] sm:max-w-[85%] md:max-w-[75%]' : 'w-full'}`}
          style={{
            borderRadius: 12,
            background: isUser
              ? 'var(--surface-2)'
              : isSystem
                ? 'color-mix(in srgb, var(--warning) 10%, var(--surface))'
                : 'var(--surface)',
            color: 'var(--text)',
            border: isFailed
              ? '1px solid var(--error)'
              : isHighlighted
                ? '1.5px solid var(--accent)'
                : '1px solid var(--border)',
            boxShadow: isHighlighted ? '0 0 0 3px var(--accent-soft)' : undefined,
            overflowWrap: 'anywhere',
          }}
        >
          {isUser ? (
            <div className="flex justify-between items-start gap-4">
              <p className="text-sm whitespace-pre-wrap leading-relaxed break-words flex-1 text-left">{msg.content}</p>
              {isFailed && (
                <div className="flex items-center gap-1.5 shrink-0">
                  <span className="text-xs font-medium" style={{ color: 'var(--error)' }}>Gönderilemedi</span>
                  {onEdit && (
                    <button
                      type="button"
                      onClick={() => onEdit(msg.content, msg.id)}
                      className="p-1 rounded-lg hover:bg-[var(--surface-3)] transition-colors"
                      style={{ color: 'var(--error)' }}
                      title="Yeniden gönder"
                    >
                      <RotateCcw size={12} />
                    </button>
                  )}
                </div>
              )}
            </div>
          ) : rawMode ? (
            <pre
              className="whitespace-pre-wrap text-xs font-mono leading-relaxed m-0 overflow-x-auto"
              style={{ color: 'var(--text)', background: 'transparent', border: 'none', padding: 0 }}
            >
              {msg.content}
            </pre>
          ) : (
            <div className={`prose text-sm leading-relaxed ${isStreaming ? 'streaming-cursor' : ''}`}>
              <ReactMarkdown
                remarkPlugins={[remarkGfm, remarkMath]}
                rehypePlugins={[[rehypeHighlight, { ignoreMissing: true }], rehypeKatex]}
                components={MD_COMPONENTS}
              >
                {bufferedMarkdown(msg.content)}
              </ReactMarkdown>
            </div>
          )}

          {/* Tek katlanabilir kaynak çekmecesi */}
          {!isUser && showSources && msg.sources && msg.sources.length > 0 && (
            <div className="mt-3 pt-2.5 border-t" style={{ borderColor: 'var(--border)' }}>
              <div className="flex items-center gap-1.5 mb-1.5">
                <Link2 size={12} style={{ color: 'var(--accent)' }} />
                <p className="pm-kicker">{t('chat.sources', 'Kaynaklar')}</p>
              </div>
              <div className="space-y-1">
                {msg.sources.map((src, i) => src.url ? (
                  <a
                    key={i}
                    href={src.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="block text-xs hover:underline break-all"
                    style={{ color: 'var(--accent)' }}
                    title={src.snippet || src.url}
                  >
                    [{i + 1}] {src.title || src.url}
                  </a>
                ) : (
                  <div key={i} className="text-xs" style={{ color: 'var(--text-2)' }}>
                    📄 [{i + 1}] {src.title}{src.snippet ? ` — ${src.snippet}` : ''}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {!isUser && msg.attachments?.some((a) => a.type === 'generated_image') && (
          <div className="flex w-full flex-col gap-2">
            {(msg.attachments ?? []).filter((a) => a.type === 'generated_image' && a.job_id).map((a) => (
              <ImageJobCard key={a.job_id} jobId={a.job_id!} />
            ))}
          </div>
        )}

        {/* Aksiyon çubuğu + meta bilgi */}
        <div
          className={`flex items-center gap-1.5 flex-wrap transition-opacity ${
            msg.bookmarked ? 'opacity-100' : 'opacity-100 md:opacity-0 md:group-hover:opacity-100 md:focus-within:opacity-100'
          } ${
            isUser ? 'justify-end' : 'justify-start'
          }`}
        >
          {!!msg.branch_count && msg.branch_count > 1 && msg.siblings && onSelectBranch && (
            <div className="flex items-center gap-0.5 mr-1">
              <button
                type="button"
                disabled={(msg.branch_index || 1) <= 1}
                onClick={() => {
                  const cur = (msg.branch_index || 1) - 1
                  const tgt = msg.siblings![cur - 1]
                  if (tgt != null) onSelectBranch(tgt)
                }}
                className="p-0.5 rounded hover:bg-[var(--surface-2)] disabled:opacity-30 transition-colors"
                style={{ color: 'var(--text-3)' }}
                title="Önceki dal"
              >
                <ChevronLeft size={13} />
              </button>
              <span className="text-[10px] font-mono tabular-nums" style={{ color: 'var(--text-3)' }}>
                {msg.branch_index}/{msg.branch_count}
              </span>
              <button
                type="button"
                disabled={(msg.branch_index || 1) >= msg.branch_count}
                onClick={() => {
                  const cur = (msg.branch_index || 1) - 1
                  const tgt = msg.siblings![cur + 1]
                  if (tgt != null) onSelectBranch(tgt)
                }}
                className="p-0.5 rounded hover:bg-[var(--surface-2)] disabled:opacity-30 transition-colors"
                style={{ color: 'var(--text-3)' }}
                title="Sonraki dal"
              >
                <ChevronRight size={13} />
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={copy}
            className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] transition-colors"
            style={{ color: 'var(--text-3)' }}
            title={copied ? t('chat.copied') : t('chat.copy')}
          >
            {copied ? <Check size={13} style={{ color: 'var(--success)' }} /> : <Copy size={13} />}
          </button>

          {!isUser && !isSystem && (
            <button
              type="button"
              onClick={() => setRawMode((v) => !v)}
              className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] transition-colors"
              style={{ color: rawMode ? 'var(--accent)' : 'var(--text-3)' }}
              title={rawMode ? t('chat.renderedMarkdown', 'Biçimlendirilmiş Görünüm') : t('chat.rawMarkdown', 'Ham Markdown')}
            >
              <Code2 size={13} />
            </button>
          )}

          {!isUser && msg.sources && msg.sources.length > 0 && (
            <button
              type="button"
              onClick={() => setShowSources(v => !v)}
              className="px-2 py-1 rounded-lg hover:bg-[var(--surface-2)] flex items-center gap-1 transition-colors text-[11px] font-mono"
              style={{
                color: showSources ? 'var(--accent)' : 'var(--text-2)',
                background: showSources ? 'var(--accent-soft)' : 'transparent',
                border: '1px solid var(--border)',
              }}
              title={t('chat.sources', 'Kaynaklar')}
            >
              <Link2 size={12} />
              <span>{msg.sources.length} {t('chat.source', 'kaynak').toLowerCase()}</span>
            </button>
          )}

          {isUser && onEdit && (
            <button
              type="button"
              onClick={() => onEdit(msg.content, msg.id)}
              className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
              style={{ color: 'var(--text-3)' }}
              title={t('chat.edit')}
            >
              <Pencil size={13} />
            </button>
          )}

          {!isUser && onRegenerate && (
            <button
              type="button"
              onClick={onRegenerate}
              className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
              style={{ color: 'var(--text-3)' }}
              title={t('chat.regenerate')}
            >
              <RotateCcw size={13} />
            </button>
          )}

          {!isUser && !isSystem && !isStreaming && typeof window !== 'undefined' && 'speechSynthesis' in window && (
            <button
              type="button"
              onClick={toggleSpeak}
              className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
              style={{ color: speaking ? 'var(--accent)' : 'var(--text-3)' }}
              title={speaking ? 'Okumayı durdur' : 'Sesli oku'}
            >
              {speaking ? <VolumeX size={13} /> : <Volume2 size={13} />}
            </button>
          )}

          {isUser && !isOptimistic && msg.id != null && onSavePrompt && (
            <button
              type="button"
              onClick={() => onSavePrompt(msg.content)}
              className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
              style={{ color: 'var(--text-3)' }}
              title="İstem kütüphanesine kaydet"
            >
              <BookmarkPlus size={13} />
            </button>
          )}

          {!isSystem && !isOptimistic && msg.id != null && onBookmark && (
            <button
              type="button"
              onClick={() => onBookmark(msg.id!, Boolean(msg.bookmarked))}
              className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
              style={{ color: msg.bookmarked ? 'var(--accent)' : 'var(--text-3)' }}
              title={msg.bookmarked ? 'Yer iminden kaldır' : 'Yer imi ekle'}
            >
              <Bookmark size={13} fill={msg.bookmarked ? 'currentColor' : 'none'} />
            </button>
          )}

          {!isSystem && !isOptimistic && msg.id != null && onFork && (
            <button
              type="button"
              onClick={() => onFork(msg.id!)}
              className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
              style={{ color: 'var(--text-3)' }}
              title="Bu mesajdan sohbeti çatalla"
            >
              <GitFork size={13} />
            </button>
          )}

          {metaParts.length > 0 && (
            <span className="font-mono text-[10.5px] ml-1" style={{ color: 'var(--text-3)' }}>
              {metaParts.join(' · ')}
            </span>
          )}
        </div>
      </div>
    </motion.div>
  )
})

function ThinkingPanel({ text, live, startedAt, durationMs, defaultOpen = true, className = '' }: {
  text: string; live: boolean; startedAt?: number; durationMs?: number
  defaultOpen?: boolean; className?: string
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(defaultOpen)
  const [, setTick] = useState(0)
  const boxRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!live || !startedAt) return
    const id = setInterval(() => setTick((n) => n + 1), 1000)
    return () => clearInterval(id)
  }, [live, startedAt])

  useEffect(() => {
    if (live && open) boxRef.current?.scrollTo({ top: boxRef.current.scrollHeight })
  }, [text, live, open])

  if (!text) return null

  const secs = live && startedAt
    ? Math.max(0, Math.round((Date.now() - startedAt) / 1000))
    : durationMs != null ? Math.max(1, Math.round(durationMs / 1000)) : null
  const label = live
    ? (secs != null ? t('chat.thinkingLive', { s: secs }) : t('chat.thinking'))
    : (secs != null ? t('chat.thinkingDuration', { s: secs }) : t('chat.thinkingProcess'))

  return (
    <div
      className={`overflow-hidden ${className}`}
      style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 8 }}
    >
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-2 text-[12.5px] font-medium w-full cursor-pointer select-none"
        style={{ color: 'var(--text-2)', padding: '9px 13px', background: 'transparent', border: 'none' }}
      >
        <Brain
          size={14}
          style={{
            color: 'var(--accent)',
            animation: live ? 'pulse-soft 1.2s ease-in-out infinite' : 'none',
          }}
        />
        <span>{label}</span>
        {live && (
          <span className="inline-flex gap-[3px] ml-0.5">
            {[0, 0.15, 0.3].map((d) => (
              <span
                key={d}
                className="w-1 h-1 rounded-full"
                style={{ background: 'var(--accent)', animation: `bounce-dot 1s infinite ${d}s` }}
              />
            ))}
          </span>
        )}
        <ChevronDown
          size={14}
          className="ml-auto transition-transform"
          style={{ color: 'var(--text-3)', transform: open ? 'rotate(180deg)' : 'none' }}
        />
      </button>
      {open && (
        <div
          ref={boxRef}
          className="text-[12.5px] leading-relaxed whitespace-pre-wrap"
          style={{
            color: 'var(--text-3)',
            maxHeight: 220,
            overflowY: 'auto',
            padding: '4px 13px 12px',
            borderTop: '1px solid var(--border-2)',
            fontFamily: 'var(--font-mono)',
          }}
        >
          {text}
        </div>
      )}
    </div>
  )
}

function ActivityTimeline({ items, busy }: { items: ActivityItem[]; busy: boolean }) {
  const { t } = useTranslation()
  if (!items.length) return null
  return (
    <div
      className="px-4 py-2.5 w-full"
      style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 8 }}
    >
      <div className="flex items-center gap-2 text-xs font-medium mb-1.5" style={{ color: 'var(--text-2)' }}>
        <Wrench size={13} className={busy ? 'animate-pulse' : ''} style={{ color: 'var(--accent)' }} />
        <span>{t('chat.activityTitle')}</span>
      </div>
      <div className="space-y-1">
        {items.map((it, i) => {
          const isLast = i === items.length - 1
          const active = isLast && busy
          return (
            <div key={i} className="flex items-center gap-2 text-xs" style={{ color: active ? 'var(--text-2)' : 'var(--text-3)' }}>
              {active ? (
                <span className="w-3.5 h-3.5 flex items-center justify-center shrink-0">
                  <span className="w-2 h-2 rounded-full animate-pulse" style={{ background: 'var(--accent)' }} />
                </span>
              ) : (
                <Check size={14} className="shrink-0" style={{ color: 'var(--success)' }} />
              )}
              {it.kind === 'tool' && <Wrench size={11} className="shrink-0" />}
              <span className="truncate">{it.label}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

export default function MessageList({
  chatId,
  highlightedMsgId,
}: {
  chatId: string
  highlightedMsgId?: number | null
}) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const bottomRef = useRef<HTMLDivElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  const [autoScroll, setAutoScroll] = useState(true)
  const [showScrollBtn, setShowScrollBtn] = useState(false)
  const [deepLinkId, setDeepLinkId] = useState<number | null>(null)
  const [stream, setStream] = useState<StreamState>({ streaming: false, content: '' })
  const streamRef = useRef<StreamState>(stream)
  streamRef.current = stream
  const [optimisticMsg, setOptimisticMsg] = useState<{ id: string, content: string, failed: boolean } | null>(null)
  const [statusMsg, setStatusMsg] = useState<{ type: StatusType, message: string, progress?: number } | null>(null)
  const [activity, setActivity] = useState<ActivityItem[]>([])
  const queryClient = useQueryClient()

  const { data: chat, refetch } = useQuery({
    queryKey: ['chat', chatId],
    queryFn: () => getChat(chatId).then((r) => r.data),
    staleTime: 0,
  })
  const chatTitleRef = useRef<string | undefined>(chat?.title)
  chatTitleRef.current = chat?.title

  // ?msg=<id> deep-link kaydırma + vurgu
  const msgParam = searchParams.get('msg')
  useEffect(() => {
    if (!msgParam || !chat?.messages?.length) return
    const targetId = Number(msgParam)
    if (!Number.isFinite(targetId)) return
    const el = document.getElementById(`msg-${targetId}`)
    if (!el) return
    setAutoScroll(false)
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    setDeepLinkId(targetId)
    const timer = window.setTimeout(() => setDeepLinkId(null), 2600)
    const next = new URLSearchParams(searchParams)
    next.delete('msg')
    setSearchParams(next, { replace: true })
    return () => window.clearTimeout(timer)
  }, [msgParam, chat?.messages, searchParams, setSearchParams])

  // Sohbet içi arama eşleşmesine kaydır
  useEffect(() => {
    if (!highlightedMsgId) return
    const el = document.getElementById(`msg-${highlightedMsgId}`)
    if (el) {
      setAutoScroll(false)
      el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }, [highlightedMsgId])

  useEffect(() => {
    let raf = 0
    const pend = { content: '', thinking: '' }
    const flush = () => {
      raf = 0
      const c = pend.content, th = pend.thinking
      pend.content = ''; pend.thinking = ''
      if (!c && !th) return
      setStream((s) => ({
        ...s,
        content: c ? s.content + c : s.content,
        thinking: th ? (s.thinking || '') + th : s.thinking,
        thinkStart: th ? (s.thinkStart ?? Date.now()) : s.thinkStart,
        thinkMs: c ? (s.thinkMs ?? (s.thinkStart ? Date.now() - s.thinkStart : undefined)) : s.thinkMs,
      }))
    }
    const schedule = () => { if (!raf) raf = requestAnimationFrame(flush) }
    const clearPending = () => {
      pend.content = ''; pend.thinking = ''
      if (raf) { cancelAnimationFrame(raf); raf = 0 }
    }

    const handler = (e: Event) => {
      const ev = (e as CustomEvent).detail
      if (ev.chatId !== chatId) return
      if (ev.type === 'optimistic-user') {
        setOptimisticMsg({ id: ev.tempId, content: ev.content, failed: false })
      } else if (ev.type === 'status') {
        setStatusMsg({ type: ev.status, message: ev.message, progress: ev.progress })
        setActivity((prev) => prev.length && prev[prev.length - 1].label === ev.message
          ? prev : [...prev, { kind: 'status', status: ev.status, label: ev.message }])
      } else if (ev.type === 'status-clear') {
        setStatusMsg(null)
      } else if (ev.type === 'tool') {
        const label = TOOL_LABELS[ev.name] || ev.name
        setActivity((prev) => prev.length && prev[prev.length - 1].label === label
          ? prev : [...prev, { kind: 'tool', label }])
      } else if (ev.type === 'start') {
        clearPending()
        setStream({ streaming: true, content: '', thinking: '', streamStart: Date.now() })
        setActivity([])
      } else if (ev.type === 'thinking_delta') {
        setStatusMsg(null)
        setStream((s) => (s.waking ? { ...s, waking: false } : s))
        pend.thinking += ev.text
        schedule()
      } else if (ev.type === 'delta') {
        setStatusMsg(null)
        setStream((s) => (s.waking ? { ...s, waking: false } : s))
        pend.content += ev.text
        schedule()
      } else if (ev.type === 'done') {
        clearPending()
        setStream({ streaming: false, content: '', thinking: '' })
        setStatusMsg(null)
        setActivity([])
        setOptimisticMsg(null)
        notifyGenerationDone(ev.title || chatTitleRef.current)
        refetch()
        queryClient.invalidateQueries({ queryKey: ['chats'] })
      } else if (ev.type === 'error') {
        clearPending()
        setStream({ streaming: false, content: '' })
        setStatusMsg(null)
        setActivity([])
        setOptimisticMsg(prev => prev ? { ...prev, failed: true } : null)
        refetch()
      } else if (ev.type === 'queue') {
        setStream((s) => ({ ...s, queued: ev.position }))
      } else if (ev.type === 'wake') {
        // Ana makine Wake-on-LAN ile uyandiriliyor / hazir
        setStream((s) => ({ ...s, waking: ev.state === 'waking' }))
      }
    }
    window.addEventListener('chat-stream', handler)
    return () => {
      window.removeEventListener('chat-stream', handler)
      if (raf) cancelAnimationFrame(raf)
    }
  }, [chatId, refetch, queryClient])

  useEffect(() => {
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const prev = { textLen: 0, thinkLen: 0, toolsEmitted: 0, started: false, waking: false }

    const emit = (detail: Record<string, unknown>) =>
      window.dispatchEvent(new CustomEvent('chat-stream', {
        detail: { chatId, __live: true, ...detail },
      }))

    const stopPoll = () => {
      stopped = true
      if (timer) clearTimeout(timer)
    }

    const onLocal = (e: Event) => {
      const ev = (e as CustomEvent).detail
      if (ev.chatId === chatId && ev.type === 'start' && !ev.__live) stopPoll()
    }
    window.addEventListener('chat-stream', onLocal)

    const poll = async () => {
      try {
        const s = await getChatLive(chatId)
        if (stopped) return
        if (!s.active && !s.finished) return

        // Zaten bitmiş anlık görüntüde akış replay titreşimi yapma — veriyi tazele
        if (s.finished && !streamRef.current.streaming && !prev.started) {
          queryClient.invalidateQueries({ queryKey: ['chat', chatId] })
          stopPoll()
          return
        }

        const hasAny = !!((s.text?.length) || (s.thinking?.length) || s.tools?.length || s.waking)
        if (!prev.started && hasAny) {
          prev.started = true
          emit({ type: 'start' })
        }

        if (!!s.waking !== prev.waking) {
          prev.waking = !!s.waking
          emit({ type: 'wake', state: s.waking ? 'waking' : 'ready' })
        }

        if (s.status?.message) {
          emit({ type: 'status', status: s.status.status || 'processing', message: s.status.message })
        }

        const th = s.thinking || ''
        const tx = s.text || ''
        if (th.length > prev.thinkLen) emit({ type: 'thinking_delta', text: th.slice(prev.thinkLen) })
        if (tx.length > prev.textLen) emit({ type: 'delta', text: tx.slice(prev.textLen) })
        prev.thinkLen = th.length
        prev.textLen = tx.length

        for (; prev.toolsEmitted < (s.tools?.length ?? 0); prev.toolsEmitted++) {
          emit({ type: 'tool', name: s.tools![prev.toolsEmitted] })
        }

        if (s.error) {
          emit({ type: 'error', message: s.error })
          stopPoll()
          return
        }
        if (s.finished) {
          emit({ type: 'done' })
          stopPoll()
          return
        }
      } catch {}
      if (!stopped) timer = setTimeout(poll, 1000)
    }
    poll()

    return () => {
      stopPoll()
      window.removeEventListener('chat-stream', onLocal)
    }
  }, [chatId, queryClient])

  useEffect(() => {
    if (autoScroll) bottomRef.current?.scrollIntoView({ behavior: stream.streaming ? 'auto' : 'smooth' })
  }, [chat?.messages?.length, stream.content, stream.thinking, autoScroll, stream.streaming])

  const handleEdit = useCallback((text: string, messageId?: number) => {
    window.dispatchEvent(new CustomEvent('edit-message', { detail: { chatId, text, messageId } }))
  }, [chatId])
  const handleRegenerate = useCallback(() => {
    window.dispatchEvent(new CustomEvent('regenerate', { detail: { chatId } }))
  }, [chatId])
  const handleSelectBranch = useCallback((mid: number) => {
    selectBranch(chatId, mid).then(() => refetch())
  }, [chatId, refetch])
  const handleBookmark = useCallback(async (mid: number, current: boolean) => {
    try {
      await toggleBookmark(chatId, mid, !current)
      queryClient.invalidateQueries({ queryKey: ['chat', chatId] })
      queryClient.invalidateQueries({ queryKey: ['bookmarks'] })
      toast(!current ? 'Yer imlerine eklendi' : 'Yer imi kaldırıldı', 'info', 1800)
    } catch (e: any) {
      toast(e?.response?.data?.detail || 'Yer imi güncellenemedi', 'error')
    }
  }, [chatId, queryClient])
  const handleFork = useCallback(async (mid: number) => {
    try {
      const res = await forkChat(chatId, mid)
      queryClient.invalidateQueries({ queryKey: ['chats'] })
      queryClient.invalidateQueries({ queryKey: ['projects'] })
      toast('Sohbet bu noktadan çatallandı', 'success')
      navigate(`/chat/${res.data.id}`)
    } catch (e: any) {
      toast(e?.response?.data?.detail || 'Sohbet çatallanamadı', 'error')
    }
  }, [chatId, queryClient, navigate])
  const handleSavePrompt = useCallback(async (content: string) => {
    const trimmed = content.trim()
    if (!trimmed) return
    try {
      await createPrompt({
        title: trimmed.split('\n')[0].slice(0, 48) || 'Kayıtlı istem',
        content: trimmed,
        is_system: false,
      })
      queryClient.invalidateQueries({ queryKey: ['prompts'] })
      toast('İstem kütüphanesine kaydedildi', 'success')
    } catch (e: any) {
      toast(e?.response?.data?.detail || 'İstem kaydedilemedi', 'error')
    }
  }, [queryClient])
  const handleCopy = useCallback(() => {}, [])

  const handleScroll = useCallback(() => {
    const el = containerRef.current
    if (!el) return
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80
    setAutoScroll(nearBottom)
    setShowScrollBtn(!nearBottom)
  }, [])

  const messages = chat?.messages || []

  return (
    <div className="relative flex-1 min-h-0">
      <div
        ref={containerRef}
        onScroll={handleScroll}
        className="chat-messages-container h-full overflow-y-auto pt-4 md:pt-6 pb-6 space-y-4"
        style={{ scrollBehavior: stream.streaming ? 'auto' : 'smooth' }}
      >
        <AnimatePresence initial={false}>
          {messages.filter((m) => m.role !== 'system' || m.content.includes('Sistem Özeti')).map((msg, i) => (
            <MessageBubble
              key={msg.id || i}
              msg={msg}
              isHighlighted={msg.id != null && (msg.id === deepLinkId || msg.id === highlightedMsgId)}
              onCopy={handleCopy}
              onEdit={handleEdit}
              onRegenerate={handleRegenerate}
              onSelectBranch={handleSelectBranch}
              onBookmark={handleBookmark}
              onFork={handleFork}
              onSavePrompt={handleSavePrompt}
            />
          ))}
          {optimisticMsg && (
            <MessageBubble
              key={optimisticMsg.id}
              msg={{ id: parseInt(optimisticMsg.id) || 0, role: 'user', content: optimisticMsg.content, tokens: 0 }}
              isOptimistic={!optimisticMsg.failed}
              isFailed={optimisticMsg.failed}
              onCopy={handleCopy}
              onEdit={optimisticMsg.failed ? (text) => {
                setOptimisticMsg(null)
                window.dispatchEvent(new CustomEvent('edit-message', { detail: { chatId, text } }))
              } : undefined}
            />
          )}
        </AnimatePresence>

        {stream.streaming && activity.length > 0 && (
          <ActivityTimeline items={activity} busy={stream.content === ''} />
        )}

        {!stream.streaming && statusMsg && (
          <StatusMessage
            type={statusMsg.type}
            message={statusMsg.message}
            progress={statusMsg.progress}
          />
        )}

        {stream.streaming && stream.thinking && (
          <ThinkingPanel
            text={stream.thinking}
            live={stream.content === ''}
            startedAt={stream.thinkStart}
            durationMs={stream.thinkMs}
            className="mb-2 w-full"
          />
        )}

        {stream.streaming && stream.content === '' && !stream.thinking && activity.length === 0 && (
          <StatusMessage
            type="thinking"
            message={stream.waking
              ? t('chat.hostWaking')
              : stream.queued ? t('chat.queuePosition', { count: stream.queued }) : t('chat.thinking')}
          />
        )}

        {stream.streaming && stream.content && (
          <MessageBubble
            msg={{ role: 'assistant', content: stream.content, tokens: 0 }}
            isStreaming
            onCopy={handleCopy}
          />
        )}

        <div ref={bottomRef} />
      </div>

      {/* Aşağı kaydır butonu */}
      <AnimatePresence>
        {showScrollBtn && (
          <motion.button
            type="button"
            initial={{ opacity: 0, scale: 0.8 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.8 }}
            onClick={() => { setAutoScroll(true); bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }}
            className="absolute bottom-4 right-4 z-10 p-2.5 rounded-full shadow-lg"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
            title="En alta git"
          >
            <ChevronDown size={18} />
          </motion.button>
        )}
      </AnimatePresence>
    </div>
  )
}
