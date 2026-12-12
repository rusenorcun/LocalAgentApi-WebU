import { useState, useRef, useEffect, useCallback } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { ChevronDown, Star, Eye, Check } from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'
import { useQuery } from '@tanstack/react-query'
import { getModels } from '../../api/models'

interface Props {
  value: string
  onChange: (model: string) => void
  /** Açılır listenin yönü — composer yanında 'up' kullanılır */
  direction?: 'up' | 'down'
  /** Dar paneller için tam genişlik tetikleyici + taşmayan açılır menü */
  block?: boolean
}

interface MenuPos {
  left: number
  width: number
  top?: number
  bottom?: number
  maxHeight: number
  openUp: boolean
}

export default function ModelSelector({ value, onChange, direction = 'down', block = false }: Props) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const [pos, setPos] = useState<MenuPos | null>(null)

  const { data } = useQuery({
    queryKey: ['models', false],
    queryFn: () => getModels(false),
  })
  const models = data?.data?.models ?? []
  const current =
    models.find((m: any) => m.ollama_name === value || m.display_name === value) ?? null

  const updatePos = useCallback(() => {
    const el = triggerRef.current
    if (!el) return
    const rect = el.getBoundingClientRect()
    const vw = window.innerWidth
    const vh = window.innerHeight
    const menuWidth = block ? Math.min(rect.width, vw - 24) : Math.min(340, vw - 24)
    const left = Math.max(12, Math.min(rect.left, vw - menuWidth - 12))

    const spaceBelow = vh - rect.bottom - 12
    const spaceAbove = rect.top - 12
    let openUp = direction === 'up'
    if (openUp && spaceAbove < 220 && spaceBelow > spaceAbove) openUp = false
    if (!openUp && spaceBelow < 220 && spaceAbove > spaceBelow) openUp = true

    const avail = openUp ? spaceAbove - 6 : spaceBelow - 6
    const maxHeight = Math.max(160, Math.min(340, avail))

    setPos({
      left,
      width: menuWidth,
      top: openUp ? undefined : rect.bottom + 6,
      bottom: openUp ? vh - rect.top + 6 : undefined,
      maxHeight,
      openUp,
    })
  }, [block, direction])

  useEffect(() => {
    if (!open) return
    updatePos()
    const onResizeOrScroll = () => updatePos()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    window.addEventListener('resize', onResizeOrScroll)
    window.addEventListener('scroll', onResizeOrScroll, { capture: true, passive: true })
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('resize', onResizeOrScroll)
      window.removeEventListener('scroll', onResizeOrScroll, { capture: true })
      window.removeEventListener('keydown', onKey)
    }
  }, [open, updatePos])

  const speedDots = (speed: number) =>
    Array.from({ length: 5 }, (_, i) => (
      <span
        key={i}
        className="rounded-full"
        style={{
          width: 4,
          height: 4,
          background: i < speed ? 'var(--accent)' : 'var(--border-strong)',
        }}
      />
    ))

  return (
    <div className="relative inline-block min-w-0 max-w-full">
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={`flex items-center gap-2 px-3 py-1.5 text-[13px] font-medium transition-colors hover:bg-[var(--surface-2)] ${block ? 'w-full justify-between' : 'max-w-full'}`}
        style={{
          color: 'var(--text)',
          border: '1px solid var(--border)',
          background: 'var(--surface)',
          borderRadius: 8,
          cursor: 'pointer',
        }}
      >
        <span className="flex items-center gap-2 min-w-0">
          <span data-dot="active" />
          {current?.is_vision && <Eye size={13} className="shrink-0" style={{ color: 'var(--accent)' }} />}
          <span className="max-w-[135px] sm:max-w-[180px] truncate">{current?.display_name ?? (value || t('model.selector', 'Model seç'))}</span>
        </span>
        <ChevronDown
          size={13}
          className="shrink-0 transition-transform"
          style={{ color: 'var(--text-3)', transform: open ? 'rotate(180deg)' : 'none' }}
        />
      </button>

      {typeof document !== 'undefined' && createPortal(
        <AnimatePresence>
          {open && pos && (
            <>
              <div
                className="fixed inset-0 z-[139]"
                onClick={() => setOpen(false)}
              />
              <motion.div
                initial={{ opacity: 0, y: pos.openUp ? 6 : -6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: pos.openUp ? 6 : -6 }}
                transition={{ duration: 0.12 }}
                style={{
                  position: 'fixed',
                  left: pos.left,
                  width: pos.width,
                  top: pos.top,
                  bottom: pos.bottom,
                  zIndex: 140,
                  background: 'var(--surface)',
                  border: '1px solid var(--border-strong)',
                  borderRadius: 10,
                  boxShadow: 'var(--shadow-xl)',
                  overflow: 'hidden',
                }}
              >
                <div className="overflow-y-auto py-1" style={{ maxHeight: pos.maxHeight }}>
                  {models.filter((m: any) => !m.internal).map((m: any) => {
                    const isActive = (m.ollama_name ?? m.display_name) === value
                    return (
                      <button
                        key={m.id ?? m.display_name}
                        type="button"
                        onClick={() => {
                          onChange(m.ollama_name ?? m.display_name)
                          setOpen(false)
                        }}
                        className="w-full text-left px-3 py-2.5 transition-colors hover:bg-[var(--surface-2)] flex flex-col gap-0.5"
                        style={{
                          border: 'none',
                          cursor: 'pointer',
                          borderBottom: '1px solid var(--border-2)',
                          background: isActive ? 'var(--accent-soft)' : 'transparent',
                        }}
                      >
                        <div className="flex items-center gap-2">
                          <span className="text-[13px] font-semibold truncate" style={{ color: 'var(--text)' }}>
                            {m.display_name}
                          </span>
                          {m.is_default && (
                            <Star size={11} fill="var(--warning)" style={{ color: 'var(--warning)', flexShrink: 0 }} />
                          )}
                          {m.is_vision && (
                            <span
                              title={t('chat.modelSelector.visionBadge')}
                              className="inline-flex items-center gap-1 text-[10px] font-medium px-1.5 py-0.5 rounded shrink-0"
                              style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                            >
                              <Eye size={10} /> Görsel
                            </span>
                          )}
                          <span className="ml-auto flex items-center gap-1.5 shrink-0">
                            <span className="flex gap-[3px]">{speedDots(m.speed ?? 3)}</span>
                            {isActive && <Check size={13} style={{ color: 'var(--accent)' }} />}
                          </span>
                        </div>
                        {m.description && (
                          <p className="text-[11.5px] truncate m-0" style={{ color: 'var(--text-3)' }}>
                            {m.description}
                          </p>
                        )}
                      </button>
                    )
                  })}
                </div>
              </motion.div>
            </>
          )}
        </AnimatePresence>,
        document.body,
      )}
    </div>
  )
}
