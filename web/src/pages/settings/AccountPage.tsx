import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Download } from 'lucide-react'
import { changePassword, exportUserData } from '../../api/auth'
import { useAuthStore } from '../../store/authStore'
import { downloadFile, safeFileName } from '../../lib/download'
import { errorText } from '../../lib/errors'
import { toast } from '../../components/ui/Feedback'
import { Notice, Row, Section } from '../../components/ui/kit'

export default function AccountPage() {
  return (
    <>
      <PasswordForm />
      <DataBackup />
    </>
  )
}

const EMPTY = { current: '', next: '', confirm: '' }

function PasswordForm() {
  const { t } = useTranslation()
  const [form, setForm] = useState(EMPTY)
  const [visible, setVisible] = useState(false)
  const [error, setError] = useState('')

  const save = useMutation({
    mutationFn: () => changePassword(form.current, form.next),
    onSuccess: () => { setForm(EMPTY); toast(t('settings.passwordChanged'), 'success') },
    onError: (err) => setError(errorText(err, t('errors.unknown'))),
  })
  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    const problem = form.next !== form.confirm ? 'settings.passwordMismatch'
      : form.next.length < 8 ? 'settings.passwordTooShort' : null
    setError(problem ? t(problem) : '')
    if (!problem) save.mutate()
  }
  const field = (key: keyof typeof EMPTY, label: string, autoComplete: string) => (
    <Row label={<label htmlFor={`pw-${key}`}>{label}</label>}>
      <input
        id={`pw-${key}`}
        type={visible ? 'text' : 'password'}
        value={form[key]}
        onChange={(e) => setForm({ ...form, [key]: e.target.value })}
        autoComplete={autoComplete}
        required
        className="pm-input text-sm sm:w-64"
      />
    </Row>
  )

  return (
    <form onSubmit={submit}>
      <Section title={t('settings.changePassword')}>
        {field('current', t('settings.currentPassword'), 'current-password')}
        {field('next', t('settings.newPassword'), 'new-password')}
        {field('confirm', t('settings.confirmPassword'), 'new-password')}
        <div className="kit-row flex flex-wrap items-center justify-between gap-3 py-3.5">
          <label className="flex items-center gap-2 text-[13px] cursor-pointer" style={{ color: 'var(--text-2)' }}>
            <input type="checkbox" checked={visible} onChange={(e) => setVisible(e.target.checked)} />
            {t('settings.showPassword')}
          </label>
          <button type="submit" disabled={save.isPending} className="pm-btn-primary px-4 py-2 text-sm">
            {t('settings.changePassword')}
          </button>
        </div>
        {error && <div className="pb-3.5"><Notice tone="error">{error}</Notice></div>}
      </Section>
    </form>
  )
}

function DataBackup() {
  const { t } = useTranslation()
  const username = useAuthStore((s) => s.username)
  const backup = useMutation({
    mutationFn: () => exportUserData(),
    onSuccess: ({ data }) => {
      const day = new Date().toISOString().slice(0, 10)
      downloadFile(`localagent-${safeFileName(username ?? '', 'yedek')}-${day}.json`, data, 'application/json;charset=utf-8')
    },
    onError: (err) => toast(errorText(err, t('errors.serverError')), 'error'),
  })
  return (
    <Section title={t('settings.myData')}>
      <Row label={t('settings.backup')} desc={t('settings.backupHint')}>
        <button type="button" onClick={() => backup.mutate()} disabled={backup.isPending} className="pm-btn-ghost px-3.5 py-2 text-[13px]">
          <Download size={14} /> {backup.isPending ? t('common.loading') : t('settings.backupAction')}
        </button>
      </Row>
    </Section>
  )
}
