import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Eye, EyeOff } from 'lucide-react'
import { changePassword } from '../../api/auth'
import { toast } from '../../components/ui/Feedback'

// Şifre değiştir. /settings/password
export default function PasswordTab() {
  const { t } = useTranslation()
  const [currentPw, setCurrentPw] = useState('')
  const [newPw, setNewPw] = useState('')
  const [confirmPw, setConfirmPw] = useState('')
  const [showCurrent, setShowCurrent] = useState(false)
  const [showNew, setShowNew] = useState(false)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState(false)
  const [loading, setLoading] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErr('')
    if (newPw !== confirmPw) {
      setErr(t('settings.passwordMismatch'))
      return
    }
    if (newPw.length < 8) {
      setErr(t('settings.passwordTooShort'))
      return
    }
    setLoading(true)
    try {
      await changePassword(currentPw, newPw)
      setOk(true)
      setCurrentPw('')
      setNewPw('')
      setConfirmPw('')
      toast(t('settings.passwordChanged', 'Şifre değiştirildi'), 'success')
      setTimeout(() => setOk(false), 2500)
    } catch (e: any) {
      const msg = e.response?.data?.detail || t('errors.unknown')
      setErr(msg)
      toast(msg, 'error')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="pm-card p-5 w-full">
      <h1 className="text-lg font-semibold mb-4" style={{ color: 'var(--text)' }}>
        {t('settings.changePassword')}
      </h1>
      <form onSubmit={submit} className="space-y-3 max-w-md">
        <div className="relative">
          <input
            type={showCurrent ? 'text' : 'password'}
            value={currentPw}
            onChange={(e) => setCurrentPw(e.target.value)}
            placeholder={t('settings.currentPassword')}
            required
            className="pm-input pr-9"
          />
          <button
            type="button"
            onClick={() => setShowCurrent((v) => !v)}
            aria-label="Mevcut şifreyi göster/gizle"
            className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1"
            style={{ color: 'var(--text-3)', background: 'none', border: 'none', cursor: 'pointer' }}
          >
            {showCurrent ? <EyeOff size={14} /> : <Eye size={14} />}
          </button>
        </div>
        <div className="relative">
          <input
            type={showNew ? 'text' : 'password'}
            value={newPw}
            onChange={(e) => setNewPw(e.target.value)}
            placeholder={t('settings.newPassword')}
            required
            className="pm-input pr-9"
          />
          <button
            type="button"
            onClick={() => setShowNew((v) => !v)}
            aria-label="Yeni şifreyi göster/gizle"
            className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1"
            style={{ color: 'var(--text-3)', background: 'none', border: 'none', cursor: 'pointer' }}
          >
            {showNew ? <EyeOff size={14} /> : <Eye size={14} />}
          </button>
        </div>
        <input
          type="password"
          value={confirmPw}
          onChange={(e) => setConfirmPw(e.target.value)}
          placeholder={t('settings.confirmPassword')}
          required
          className="pm-input"
        />
        {err && (
          <p className="text-xs m-0" style={{ color: 'var(--error)' }}>
            {err}
          </p>
        )}
        {ok && (
          <p className="text-xs m-0" style={{ color: 'var(--success)' }}>
            {t('settings.passwordChanged')}
          </p>
        )}
        <button type="submit" disabled={loading} className="pm-btn-primary px-4 py-2 text-sm">
          {loading ? '…' : t('settings.save')}
        </button>
      </form>
    </div>
  )
}
