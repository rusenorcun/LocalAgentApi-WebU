import { useEffect } from 'react'
import { create } from 'zustand'
import { useTranslation } from 'react-i18next'
import { X } from 'lucide-react'

export type ToastTone = 'info' | 'success' | 'error' | 'warning'

export interface ToastItem {
  id: string
  message: string
  tone: ToastTone
}

export interface ConfirmOptions {
  title?: string
  message: string
  confirmText?: string
  cancelText?: string
  danger?: boolean
}

interface InternalConfirmState extends ConfirmOptions {
  resolve: (value: boolean) => void
}

interface FeedbackState {
  toasts: ToastItem[]
  confirmState: InternalConfirmState | null
  addToast: (item: ToastItem) => void
  removeToast: (id: string) => void
  setConfirmState: (state: InternalConfirmState | null) => void
}

const useFeedbackStore = create<FeedbackState>((set) => ({
  toasts: [],
  confirmState: null,
  addToast: (item) =>
    set((s) => ({
      toasts: [...s.toasts.slice(-4), item],
    })),
  removeToast: (id) =>
    set((s) => ({
      toasts: s.toasts.filter((t) => t.id !== id),
    })),
  setConfirmState: (confirmState) => set({ confirmState }),
}))

export function toast(message: string, tone: ToastTone = 'info', durationMs = 3500): void {
  const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
  useFeedbackStore.getState().addToast({ id, message, tone })
  if (durationMs > 0) {
    window.setTimeout(() => {
      useFeedbackStore.getState().removeToast(id)
    }, durationMs)
  }
}

export function confirmDialog(opts: ConfirmOptions): Promise<boolean> {
  const prev = useFeedbackStore.getState().confirmState
  if (prev) prev.resolve(false)
  return new Promise<boolean>((resolve) => {
    useFeedbackStore.getState().setConfirmState({ ...opts, resolve })
  })
}

const TONE_COLOR: Record<ToastTone, string> = {
  info: 'var(--info)',
  success: 'var(--success)',
  error: 'var(--error)',
  warning: 'var(--warning)',
}

const TONE_TAG: Record<ToastTone, string> = {
  info: 'INFO',
  success: 'OK',
  error: 'ERR',
  warning: 'WARN',
}

export function FeedbackViewport() {
  const { t } = useTranslation()
  const toasts = useFeedbackStore((s) => s.toasts)
  const removeToast = useFeedbackStore((s) => s.removeToast)
  const confirmState = useFeedbackStore((s) => s.confirmState)
  const setConfirmState = useFeedbackStore((s) => s.setConfirmState)

  const closeConfirm = (result: boolean) => {
    const current = useFeedbackStore.getState().confirmState
    if (!current) return
    setConfirmState(null)
    current.resolve(result)
  }

  useEffect(() => {
    if (!confirmState) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        closeConfirm(false)
      } else if (e.key === 'Enter') {
        e.preventDefault()
        closeConfirm(true)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [confirmState])

  return (
    <>
      {/* Bildirim yığını (sağ alt) */}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="fixed bottom-4 right-4 z-[9998] flex flex-col gap-2 max-w-[calc(100vw-2rem)] w-[360px] pointer-events-none"
      >
        {toasts.map((item) => {
          const color = TONE_COLOR[item.tone]
          return (
            <div
              key={item.id}
              role="status"
              className="pointer-events-auto flex items-start gap-2.5 px-3.5 py-2.5 anim-fade-up"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--border-strong)',
                borderLeft: `3px solid ${color}`,
                borderRadius: 'var(--radius)',
                boxShadow: 'var(--shadow-lg)',
              }}
            >
              <span
                className="shrink-0 mt-0.5 px-1.5 py-0.5 text-[10px] font-semibold tracking-wider rounded"
                style={{
                  fontFamily: 'var(--font-mono)',
                  color,
                  background: 'var(--surface-2)',
                  border: '1px solid var(--border)',
                }}
              >
                {TONE_TAG[item.tone]}
              </span>
              <span className="flex-1 text-[13px] leading-snug break-words" style={{ color: 'var(--text)' }}>
                {item.message}
              </span>
              <button
                type="button"
                onClick={() => removeToast(item.id)}
                aria-label={t('common.close', 'Kapat')}
                className="shrink-0 p-1 rounded hover:bg-[var(--surface-2)] transition-colors"
                style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
              >
                <X size={14} />
              </button>
            </div>
          )
        })}
      </div>

      {/* Onay penceresi */}
      {confirmState && (
        <div
          className="fixed inset-0 z-[9999] flex items-center justify-center p-4"
          style={{ background: 'var(--scrim)' }}
          onClick={() => closeConfirm(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="feedback-confirm-title"
            className="pm-card w-full max-w-md p-5 anim-fade-up"
            style={{ boxShadow: 'var(--shadow-xl)' }}
            onClick={(e) => e.stopPropagation()}
          >
            {confirmState.title && (
              <h3
                id="feedback-confirm-title"
                className="text-base font-semibold mb-2"
                style={{ color: 'var(--text)', letterSpacing: '-.01em' }}
              >
                {confirmState.title}
              </h3>
            )}
            <p className="text-sm leading-relaxed mb-5" style={{ color: 'var(--text-2)' }}>
              {confirmState.message}
            </p>
            <div className="flex items-center justify-end gap-2.5">
              <button
                type="button"
                onClick={() => closeConfirm(false)}
                className="pm-btn-ghost px-3.5 py-2 text-sm"
              >
                {confirmState.cancelText || t('common.cancel', 'İptal')}
              </button>
              <button
                type="button"
                autoFocus
                onClick={() => closeConfirm(true)}
                className={confirmState.danger ? 'px-3.5 py-2 text-sm font-semibold rounded-[var(--radius)] transition-opacity hover:opacity-90' : 'pm-btn-primary px-3.5 py-2 text-sm'}
                style={
                  confirmState.danger
                    ? { background: 'var(--error)', color: '#faf8f3', border: 'none', cursor: 'pointer' }
                    : undefined
                }
              >
                {confirmState.confirmText || t('common.confirm', 'Onayla')}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
