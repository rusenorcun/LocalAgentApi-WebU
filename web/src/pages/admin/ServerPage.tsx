import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RotateCcw } from 'lucide-react'
import { getSettings, saveSettings, type SettingItem, type SettingValue } from '../../api/admin'
import { errorText } from '../../lib/errors'
import { toast } from '../../components/ui/Feedback'
import { Advanced, Empty, Notice, Row, Section, Spinner, Toggle } from '../../components/ui/kit'

/** Alanlar sunucudan gelir (server/settings.py SETTINGS): yeni ayar için bu dosya değişmez. */
export default function ServerPage() {
  const qc = useQueryClient()
  const { data: groups, isError } = useQuery({ queryKey: ['admin', 'settings'], queryFn: getSettings })
  const [changes, setChanges] = useState<Record<string, SettingValue>>({})
  const [query, setQuery] = useState('')

  const save = useMutation({
    mutationFn: () => saveSettings(changes),
    onSuccess: (next) => {
      qc.setQueryData(['admin', 'settings'], next)
      qc.invalidateQueries({ queryKey: ['models'] })
      setChanges({})
      toast('Ayarlar kaydedildi ve uygulandı', 'success')
    },
    onError: (err) => toast(errorText(err, 'Ayarlar kaydedilemedi'), 'error'),
  })

  if (isError) return <Notice tone="error">Ayarlar alınamadı.</Notice>
  if (!groups) return <Spinner />

  const set = (item: SettingItem, value: SettingValue) => setChanges((prev) => {
    const { [item.key]: _, ...rest } = prev
    return value === item.value ? rest : { ...rest, [item.key]: value }
  })
  const row = (item: SettingItem) => {
    const value = changes[item.key] ?? item.value
    return (
      <Row key={item.key} label={item.label} desc={item.desc} stack={item.rows > 1}>
        {value !== item.default && (
          <button type="button" className="side-link" title="Varsayılana dön" aria-label={`${item.label}: varsayılana dön`} onClick={() => set(item, item.default)}>
            <RotateCcw size={13} />
          </button>
        )}
        <Control item={item} value={value} onChange={(v) => set(item, v)} />
      </Row>
    )
  }

  const q = query.trim().toLocaleLowerCase('tr')
  const matches = (i: SettingItem) => `${i.label} ${i.desc} ${i.key}`.toLocaleLowerCase('tr').includes(q)
  const visible = groups.map((g) => ({ ...g, items: q ? g.items.filter(matches) : g.items })).filter((g) => g.items.length)
  const count = Object.keys(changes).length

  return (
    <>
      <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Ayar ara…" aria-label="Ayar ara"
        className="pm-input text-sm mb-6" />
      {visible.length === 0 && <Empty>Eşleşen ayar yok.</Empty>}
      {visible.map((g) => {
        const basic = q ? g.items : g.items.filter((i) => !i.advanced)
        const advanced = q ? [] : g.items.filter((i) => i.advanced)
        return (
          <Section key={g.key} title={g.label}>
            {basic.map(row)}
            {advanced.length > 0 && (basic.length > 0
              ? <div className="kit-row"><Advanced hint={`(${advanced.length})`}>{advanced.map(row)}</Advanced></div>
              : advanced.map(row))}
          </Section>
        )
      })}
      {count > 0 && (
        <div className="save-bar">
          <span className="flex-1 text-[13px]" style={{ color: 'var(--text-2)' }}>{count} değişiklik kaydedilmedi</span>
          <button type="button" className="pm-btn-ghost px-3.5 py-1.5 text-[13px]" onClick={() => setChanges({})}>Vazgeç</button>
          <button type="button" className="pm-btn-primary px-4 py-1.5 text-[13px]" disabled={save.isPending} onClick={() => save.mutate()}>Kaydet</button>
        </div>
      )}
    </>
  )
}

function Control({ item, value, onChange }: { item: SettingItem; value: SettingValue; onChange: (v: SettingValue) => void }) {
  if (item.type === 'bool') return <Toggle label={item.label} checked={Boolean(value)} onChange={onChange} />
  if (item.type === 'int') {
    return (
      <input type="number" value={String(value)} min={item.min ?? undefined} max={item.max ?? undefined} aria-label={item.label}
        onChange={(e) => { if (e.target.value !== '') onChange(e.target.valueAsNumber) }}
        className="pm-input text-sm tabular-nums sm:w-36" />
    )
  }
  if (item.rows > 1) {
    return (
      <textarea value={String(value)} rows={item.rows} aria-label={item.label} onChange={(e) => onChange(e.target.value)}
        className="pm-input text-sm resize-y leading-relaxed" />
    )
  }
  return <input value={String(value)} aria-label={item.label} onChange={(e) => onChange(e.target.value)} className="pm-input text-sm sm:w-72" />
}
