import { useState } from 'react'
import type { AdminModel, ModelForm as ModelBody } from '../../../api/models'
import { Row, Toggle } from '../../../components/ui/kit'

/** Modelin sohbetteki görünümü. `model` katalogda değilse ekleme formudur. */
export default function ModelForm({ model, busy, onSave, onCancel }: {
  model: AdminModel; busy: boolean; onSave: (body: ModelBody) => void; onCancel: () => void
}) {
  const [form, setForm] = useState({
    name_tr: model.name_i18n?.tr ?? '',
    name_en: model.name_i18n?.en ?? '',
    desc_tr: model.desc_i18n?.tr ?? '',
    speed: model.speed ?? 3,
    enabled: model.enabled ?? true,
    internal: model.internal ?? false,
    is_vision: model.is_vision ?? false,
  })
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch })
  const text = (key: 'name_tr' | 'name_en' | 'desc_tr', label: string) => (
    <Row label={label}>
      <input value={form[key]} aria-label={label} onChange={(e) => set({ [key]: e.target.value })} placeholder={key === 'desc_tr' ? '' : model.ollama_name}
        className="pm-input text-sm sm:w-72" />
    </Row>
  )
  const toggle = (key: 'enabled' | 'internal' | 'is_vision', label: string, desc?: string) => (
    <Row label={label} desc={desc}><Toggle label={label} checked={form[key]} onChange={(v) => set({ [key]: v })} /></Row>
  )
  return (
    <form className="mt-3 px-4 rounded-[var(--radius)]" style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}
      onSubmit={(e) => { e.preventDefault(); onSave(form) }}>
      {text('name_tr', 'Türkçe adı')}
      {text('name_en', 'İngilizce adı')}
      {text('desc_tr', 'Açıklama')}
      <Row label="Hız" desc="Model seçicide gösterilen puan; 5 en hızlı">
        <select value={form.speed} aria-label="Hız" onChange={(e) => set({ speed: Number(e.target.value) })} className="pm-input text-sm w-20">
          {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </Row>
      {toggle('enabled', 'Açık')}
      {toggle('is_vision', 'Görsel anlar', 'Eklenen görseller doğrudan modele gönderilir')}
      {toggle('internal', 'Yalnız sistem kullansın', 'Sohbette listelenmez')}
      <div className="kit-row flex justify-end gap-2 py-3">
        <button type="button" onClick={onCancel} className="pm-btn-ghost px-3.5 py-1.5 text-[13px]">Vazgeç</button>
        <button type="submit" disabled={busy} className="pm-btn-primary px-4 py-1.5 text-[13px]">Kaydet</button>
      </div>
    </form>
  )
}
