import { useTranslation } from 'react-i18next'
import { FileStack, SlidersHorizontal } from 'lucide-react'
import { Menu } from '../ui/kit'

const R = 9
const LENGTH = 2 * Math.PI * R

/** Bağlam doluluğu halkası; tıklayınca sayılar ve "Özetle". Pencere boyu sohbet ayarlarından değişir. */
export default function ContextRing({ used, limit, busy, onCompact, onOpenSettings }: {
  used: number; limit: number; busy: boolean; onCompact: () => void; onOpenSettings?: () => void
}) {
  const { t, i18n } = useTranslation()
  const ratio = limit > 0 ? Math.min(1, used / limit) : 0
  const color = ratio > 0.95 ? 'var(--error)' : ratio > 0.8 ? 'var(--warning)' : 'var(--accent)'
  const n = (v: number) => v.toLocaleString(i18n.language)
  const label = `${t('chat.tokenInfo.contextWindow')}: %${Math.round(ratio * 100)} ${t('chat.tokenInfo.used')}`

  return (
    <Menu
      label={label}
      header={
        <div className="px-3 pt-2 pb-2.5 mb-1 text-xs" style={{ borderBottom: '1px solid var(--border)', color: 'var(--text-2)' }}>
          <div className="font-medium" style={{ color: 'var(--text)' }}>{label}</div>
          <div className="tabular-nums mt-0.5">{n(used)} / {n(limit)} token</div>
        </div>
      }
      items={[
        { label: t('chat.compactHistory'), icon: FileStack, disabled: busy, onSelect: onCompact },
        onOpenSettings && { label: t('chat.quickSettings.title'), icon: SlidersHorizontal, onSelect: onOpenSettings },
      ]}
      trigger={({ open, toggle, ref }) => (
        <button ref={ref} type="button" onClick={toggle} aria-haspopup="menu" aria-expanded={open} aria-label={label} title={label}
          className="grid place-items-center w-9 h-9 rounded-[var(--radius)] cursor-pointer hover:bg-[var(--surface-2)]">
          <svg width="22" height="22" viewBox="0 0 24 24" className={busy ? 'animate-spin' : ''}>
            <circle cx="12" cy="12" r={R} fill="none" stroke="var(--border-strong)" strokeWidth="2.4" />
            <circle cx="12" cy="12" r={R} fill="none" stroke={color} strokeWidth="2.4" strokeLinecap="round"
              strokeDasharray={LENGTH} strokeDashoffset={LENGTH * (1 - (busy ? 0.3 : ratio))} transform="rotate(-90 12 12)" />
          </svg>
        </button>
      )}
    />
  )
}
