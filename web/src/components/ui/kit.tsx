import {
  useEffect, useId, useLayoutEffect, useRef, useState, type ButtonHTMLAttributes, type CSSProperties, type ReactNode,
} from 'react'
import { createPortal } from 'react-dom'
import { ChevronRight, ChevronDown, Loader2, type LucideIcon } from 'lucide-react'

/**
 * Ortak arayüz parçaları. Sayfalar kendi Card/Badge/Spinner/Menu kopyasını yazmaz.
 * Renk ve ölçüler index.css'teki değişkenlerden gelir.
 */

// ── Yerleşim ─────────────────────────────────────────────────────────────────

/** Başlıklı kart. Satırlar için içine <Row> koy. */
export function Section({ title, desc, action, children, flush = false, bare = false }: {
  title?: ReactNode; desc?: ReactNode; action?: ReactNode; children: ReactNode
  /** İçerik kart kenarına kadar uzansın (liste ve tablolar). */
  flush?: boolean
  /** Kart çizme; içerik kendi kartlarını getirir. */
  bare?: boolean
}) {
  return (
    <section className="mb-7">
      {(title || action) && (
        <div className="flex items-end justify-between gap-3 mb-2.5 px-0.5">
          <div className="min-w-0">
            {title && <h2 className="text-[15px] font-semibold m-0" style={{ color: 'var(--text)' }}>{title}</h2>}
            {desc && <p className="text-xs mt-0.5 mb-0" style={{ color: 'var(--text-3)' }}>{desc}</p>}
          </div>
          {action && <div className="shrink-0 flex items-center gap-2">{action}</div>}
        </div>
      )}
      <div className={bare ? '' : `pm-card ${flush ? 'overflow-hidden' : 'px-4 py-1'}`}>{children}</div>
    </section>
  )
}

/** Solda etiket ve açıklama, sağda kontrol. `stack`: kontrol alta geniş yerleşir. */
export function Row({ label, desc, children, stack = false }: {
  label: ReactNode; desc?: ReactNode; children?: ReactNode; stack?: boolean
}) {
  return (
    <div
      className={`kit-row flex gap-x-6 gap-y-2.5 py-3.5 ${stack ? 'flex-col' : 'flex-col sm:flex-row sm:items-center sm:justify-between'}`}
    >
      <div className="min-w-0 max-w-2xl">
        <div className="text-sm font-medium" style={{ color: 'var(--text)' }}>{label}</div>
        {desc && <div className="text-xs mt-0.5 leading-relaxed" style={{ color: 'var(--text-3)' }}>{desc}</div>}
      </div>
      {children && <div className={stack ? 'w-full flex flex-col items-end gap-1.5' : 'shrink-0 flex items-center gap-2'}>{children}</div>}
    </div>
  )
}

/** Kapalı başlayan bölüm: seyrek kullanılan seçenekler için. */
export function Advanced({ label = 'Gelişmiş', hint, children, defaultOpen = false }: {
  label?: string; hint?: ReactNode; children: ReactNode; defaultOpen?: boolean
}) {
  const [open, setOpen] = useState(defaultOpen)
  const id = useId()
  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-1.5 py-2 text-xs font-medium cursor-pointer hover:text-[var(--text)]"
        style={{ color: 'var(--text-2)' }}
      >
        <ChevronRight size={14} className="transition-transform" style={{ transform: open ? 'rotate(90deg)' : 'none' }} />
        {label}
        {hint && <span className="font-normal" style={{ color: 'var(--text-3)' }}>{hint}</span>}
      </button>
      {open && <div id={id} className="pb-1">{children}</div>}
    </div>
  )
}

// ── Durum ────────────────────────────────────────────────────────────────────

export function Spinner({ label = 'Yükleniyor…' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center justify-center gap-2 py-12 text-sm" style={{ color: 'var(--text-3)' }}>
      <Loader2 size={15} className="animate-spin" /> {label}
    </div>
  )
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 px-6 py-12 text-center text-sm" style={{ color: 'var(--text-3)' }}>
      <div>{children}</div>
      {action}
    </div>
  )
}

export type Tone = 'neutral' | 'accent' | 'success' | 'warning' | 'error'
const TONE_VAR: Record<Tone, string> = {
  neutral: 'var(--text-3)', accent: 'var(--accent)', success: 'var(--success)',
  warning: 'var(--warning)', error: 'var(--error)',
}

export function Badge({ tone = 'neutral', children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  const color = TONE_VAR[tone]
  return (
    <span
      title={title}
      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] font-medium whitespace-nowrap"
      style={{ color, background: `color-mix(in srgb, ${color} 13%, transparent)` }}
    >
      {children}
    </span>
  )
}

export function Notice({ tone = 'warning', children }: { tone?: Tone; children: ReactNode }) {
  const color = TONE_VAR[tone]
  return (
    <div
      role={tone === 'error' ? 'alert' : undefined}
      className="px-3.5 py-2.5 rounded-[var(--radius)] text-[13px] leading-relaxed"
      style={{ color: 'var(--text)', background: `color-mix(in srgb, ${color} 10%, transparent)`,
        border: `1px solid color-mix(in srgb, ${color} 35%, transparent)` }}
    >
      {children}
    </div>
  )
}

// ── Kontroller ───────────────────────────────────────────────────────────────

/** Yan yana seçenekler. `tabs`: sayfa içi sekme görünümü. */
export function Segmented<T extends string | number>({ value, options, onChange, label, tabs = false, full = false }: {
  value: T
  options: { value: T; label: ReactNode; icon?: LucideIcon; disabled?: boolean; title?: string }[]
  onChange: (v: T) => void
  label: string
  tabs?: boolean
  full?: boolean
}) {
  return (
    <div
      role={tabs ? 'tablist' : 'radiogroup'}
      aria-label={label}
      className={`${full ? 'flex' : 'inline-flex'} max-w-full overflow-x-auto gap-0.5 p-0.5 rounded-[var(--radius)]`}
      style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
    >
      {options.map(({ value: v, label: text, icon: Icon, disabled, title }) => {
        const active = v === value
        return (
          <button
            key={String(v)}
            type="button"
            role={tabs ? 'tab' : 'radio'}
            aria-selected={tabs ? active : undefined}
            aria-checked={tabs ? undefined : active}
            disabled={disabled}
            title={title}
            onClick={() => onChange(v)}
            className={`kit-seg inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-[6px] text-[13px] font-medium whitespace-nowrap cursor-pointer transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${full ? 'flex-1' : ''}`}
            style={{
              background: active ? 'var(--surface)' : 'transparent',
              color: active ? 'var(--text)' : 'var(--text-2)',
              boxShadow: active ? 'var(--shadow)' : 'none',
            }}
          >
            {Icon && <Icon size={14} style={{ color: active ? 'var(--accent)' : 'inherit' }} />}
            {text}
          </button>
        )
      })}
    </div>
  )
}

export function Toggle({ checked, onChange, label, disabled }: {
  checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="relative shrink-0 w-[38px] h-[22px] rounded-full cursor-pointer transition-colors disabled:opacity-50"
      style={{ background: checked ? 'var(--accent)' : 'var(--border-strong)' }}
    >
      <span
        className="absolute top-[3px] left-[3px] w-4 h-4 rounded-full transition-transform"
        style={{ background: '#fff', transform: checked ? 'translateX(16px)' : 'none', boxShadow: '0 1px 2px rgba(0,0,0,.3)' }}
      />
    </button>
  )
}

export function IconButton({ icon: Icon, label, active = false, size = 17, className = '', ...rest }: {
  icon: LucideIcon; label: string; active?: boolean; size?: number
} & Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children'>) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...rest}
      className={`kit-icon-btn relative grid place-items-center shrink-0 w-9 h-9 rounded-[var(--radius)] cursor-pointer transition-colors hover:bg-[var(--surface-2)] disabled:opacity-45 disabled:cursor-not-allowed ${className}`}
      style={{
        color: active ? 'var(--accent)' : 'var(--text-2)',
        background: active ? 'var(--accent-soft)' : undefined,
        ...rest.style,
      }}
    >
      <Icon size={size} />
    </button>
  )
}

// ── Açılır menü ──────────────────────────────────────────────────────────────

export interface MenuItem {
  label: ReactNode
  icon?: LucideIcon
  onSelect?: () => void
  danger?: boolean
  disabled?: boolean
  checked?: boolean
  /** Seçenek alt liste açar (ör. "Projeye taşı"). */
  children?: MenuItem[]
}
type MenuEntry = MenuItem | 'divider' | false | null | undefined

const MENU_WIDTH = 224

/** Tetikleyiciye yaslanan menü; ekrana sığacak yöne açılır, Esc ve dış tıklamayla kapanır. */
export function Menu({ trigger, items, label, header }: {
  trigger: (p: { open: boolean; toggle: (e: React.MouseEvent) => void; ref: React.RefObject<HTMLButtonElement> }) => ReactNode
  items: MenuEntry[]
  label: string
  header?: ReactNode
}) {
  const ref = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [expanded, setExpanded] = useState<number | null>(null)
  const [style, setStyle] = useState<CSSProperties>({ visibility: 'hidden' })

  useLayoutEffect(() => {
    if (!open || !ref.current || !panelRef.current) return
    const r = ref.current.getBoundingClientRect()
    const h = panelRef.current.scrollHeight
    // Düğmenin solundan hizalı açılır; ekrana sığmıyorsa sağından.
    const fits = r.left + MENU_WIDTH <= window.innerWidth - 8
    const below = window.innerHeight - r.bottom - 12
    const above = r.top - 12
    const up = h > below && above > below
    setStyle({
      left: Math.max(8, fits ? r.left : r.right - MENU_WIDTH),
      width: MENU_WIDTH,
      maxHeight: Math.max(120, up ? above : below),
      ...(up ? { bottom: window.innerHeight - r.top + 4 } : { top: r.bottom + 4 }),
    })
  }, [open, expanded])

  useEffect(() => {
    if (!open) return
    panelRef.current?.querySelector<HTMLElement>('[role^="menuitem"]')?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        setOpen(false)
        ref.current?.focus()
      } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault()
        const all = [...(panelRef.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]:not(:disabled)') ?? [])]
        const i = all.indexOf(document.activeElement as HTMLElement)
        all[(i + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length]?.focus()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [open])

  const close = () => setOpen(false)
  const renderItem = (it: MenuItem, i: number, nested = false) => {
    const Icon = it.icon
    const isOpen = !nested && expanded === i
    return (
      <div key={i}>
        <button
          type="button"
          role={it.checked === undefined ? 'menuitem' : 'menuitemcheckbox'}
          aria-checked={it.checked}
          aria-expanded={it.children ? isOpen : undefined}
          disabled={it.disabled}
          onClick={(e) => {
            e.stopPropagation()
            if (it.children) { setExpanded(isOpen ? null : i); return }
            close()
            it.onSelect?.()
          }}
          className={`w-full flex items-center gap-2.5 py-2 pr-3 text-[13px] text-left cursor-pointer hover:bg-[var(--surface-2)] focus-visible:bg-[var(--surface-2)] disabled:opacity-45 disabled:cursor-not-allowed ${nested ? 'pl-9' : 'pl-3'}`}
          style={{ color: it.danger ? 'var(--error)' : 'var(--text)', outlineOffset: -2 }}
        >
          {Icon && <Icon size={15} className="shrink-0" style={{ color: it.danger ? 'inherit' : it.checked ? 'var(--accent)' : 'var(--text-2)' }} />}
          <span className="flex-1 truncate">{it.label}</span>
          {it.checked && <span aria-hidden style={{ color: 'var(--accent)' }}>✓</span>}
          {it.children && <ChevronDown size={13} style={{ transform: isOpen ? 'rotate(180deg)' : 'none', color: 'var(--text-3)' }} />}
        </button>
        {isOpen && it.children!.map((c, j) => renderItem(c, j, true))}
      </div>
    )
  }

  return (
    <>
      {trigger({ open, ref: ref as React.RefObject<HTMLButtonElement>, toggle: (e) => { e.stopPropagation(); setExpanded(null); setOpen((v) => !v) } })}
      {open && createPortal(
        <>
          <div className="fixed inset-0 z-[129]" onClick={(e) => { e.stopPropagation(); close() }} />
          <div
            ref={panelRef}
            role="menu"
            aria-label={label}
            className="fixed z-[130] py-1 overflow-y-auto rounded-[var(--radius)]"
            style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)', boxShadow: 'var(--shadow-xl)', ...style }}
          >
            {header}
            {items.map((it, i) => !it ? null
              : it === 'divider'
                ? <div key={i} className="h-px my-1" style={{ background: 'var(--border)' }} />
                : renderItem(it, i))}
          </div>
        </>,
        document.body,
      )}
    </>
  )
}
