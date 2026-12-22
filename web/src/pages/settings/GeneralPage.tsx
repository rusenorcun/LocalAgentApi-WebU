import { useTranslation } from 'react-i18next'
import { useAuthStore } from '../../store/authStore'
import { useUIStore, type ContentWidth } from '../../store/uiStore'
import { useTheme } from '../../hooks/useTheme'
import { updatePreferences } from '../../api/auth'
import { errorText } from '../../lib/errors'
import { playCompletionChime, requestBrowserNotificationPermission } from '../../lib/notifications'
import { toast } from '../../components/ui/Feedback'
import { Row, Section, Segmented, Toggle } from '../../components/ui/kit'

export default function GeneralPage() {
  const { t, i18n } = useTranslation()
  const { lang, setLang } = useAuthStore()
  const { theme, setTheme } = useTheme()
  const ui = useUIStore()

  const savePref = (prefs: { theme?: string; lang?: string }) =>
    updatePreferences(prefs).catch((err) => toast(errorText(err, t('settings.saveFailed')), 'error'))

  const changeNotify = async (on: boolean) => {
    if (on) {
      const permission = await requestBrowserNotificationPermission()
      if (permission === 'denied') toast(t('settings.notifyDenied'), 'warning')
      else if (permission === 'unsupported') toast(t('settings.notifyUnsupported'), 'info')
    }
    ui.setNotifyOnComplete(on)
  }

  return (
    <>
      <Section title={t('settings.appearance')}>
        <Row label={t('settings.theme')}>
          <Segmented
            label={t('settings.theme')}
            value={theme}
            onChange={(v) => { setTheme(v); savePref({ theme: v }) }}
            options={['system', 'light', 'dark'].map((v) => ({ value: v, label: t(`settings.${v}`) }))}
          />
        </Row>
        <Row label={t('settings.language')}>
          <Segmented
            label={t('settings.language')}
            value={lang}
            onChange={(v) => { setLang(v); i18n.changeLanguage(v); savePref({ lang: v }) }}
            options={[{ value: 'tr', label: 'Türkçe' }, { value: 'en', label: 'English' }]}
          />
        </Row>
        <Row label={t('settings.width')} desc={t('settings.widthHint')}>
          <Segmented<ContentWidth>
            label={t('settings.width')}
            value={ui.contentWidth}
            onChange={ui.setContentWidth}
            options={(['narrow', 'normal', 'wide'] as const).map((v) => ({ value: v, label: t(`settings.widths.${v}`) }))}
          />
        </Row>
      </Section>

      <Section title={t('settings.whenDone')}>
        <Row label={t('settings.notify')} desc={t('settings.notifyHint')}>
          <Toggle label={t('settings.notify')} checked={ui.notifyOnComplete} onChange={changeNotify} />
        </Row>
        <Row label={t('settings.sound')} desc={t('settings.soundHint')}>
          <button type="button" onClick={playCompletionChime} className="side-link">{t('settings.soundTest')}</button>
          <Toggle label={t('settings.sound')} checked={ui.soundOnComplete} onChange={ui.setSoundOnComplete} />
        </Row>
      </Section>
    </>
  )
}
