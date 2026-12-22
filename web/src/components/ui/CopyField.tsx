import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { toast } from './Feedback'
import { IconButton } from './kit'

/** Tek tıkla kopyalanan kod/anahtar satırı. `copyText`: ekranda maskeli ya da kısaltılmış gösterilen değer için. */
export default function CopyField({ value, copyText = value, label }: { value: string; copyText?: string; label: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(copyText)
      setCopied(true)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      toast('Panoya kopyalanamadı', 'error')
    }
  }
  return (
    <div className="w-full flex items-center gap-1 pl-3 pr-1 rounded-[var(--radius)]" style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}>
      <code className="flex-1 min-w-0 py-2 text-xs break-all" style={{ color: 'var(--text-2)', background: 'none' }}>{value}</code>
      <IconButton icon={copied ? Check : Copy} size={14} label={`${label}: kopyala`} onClick={copy} />
    </div>
  )
}
