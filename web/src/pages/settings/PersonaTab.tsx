import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Save, Check } from 'lucide-react'
import { getMe, updatePreferences } from '../../api/auth'
import { toast } from '../../components/ui/Feedback'

// Global persona (tüm sohbetler). /settings/persona
export default function PersonaTab() {
  const { t } = useTranslation()
  const [persona, setPersona] = useState('')
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    getMe()
      .then((r) => setPersona(r.data?.persona || ''))
      .catch((err: any) => {
        toast(err?.response?.data?.detail || 'Persona yüklenemedi', 'error')
      })
  }, [])

  const save = async () => {
    setSaving(true)
    try {
      await updatePreferences({ persona })
      setSaved(true)
      toast(t('settings.saved', 'Kaydedildi'), 'success')
      setTimeout(() => setSaved(false), 2000)
    } catch (err: any) {
      toast(err?.response?.data?.detail || 'Persona kaydedilemedi', 'error')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="pm-card p-5 w-full">
      <h1 className="text-lg font-semibold mb-1" style={{ color: 'var(--text)' }}>
        {t('settings.persona')}
      </h1>
      <p className="text-xs mb-4" style={{ color: 'var(--text-3)' }}>
        {t('settings.personaHint')}
      </p>
      <textarea
        value={persona}
        onChange={(e) => setPersona(e.target.value)}
        rows={10}
        placeholder={t('settings.personaPlaceholder')}
        className="pm-input text-sm resize-y leading-relaxed"
      />
      <div className="flex items-center gap-3 mt-3">
        <button type="button" onClick={save} disabled={saving} className="pm-btn-primary px-4 py-2 text-sm">
          <Save size={15} /> {saving ? '…' : t('settings.save')}
        </button>
        {saved && (
          <span className="flex items-center gap-1 text-xs" style={{ color: 'var(--success)' }}>
            <Check size={14} /> {t('settings.saved')}
          </span>
        )}
      </div>
    </div>
  )
}
