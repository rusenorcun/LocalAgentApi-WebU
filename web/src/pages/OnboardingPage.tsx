import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { motion, AnimatePresence } from 'framer-motion'
import { Sun, Moon, Monitor, Globe } from 'lucide-react'
import { useAuthStore } from '../store/authStore'
import { useTheme } from '../hooks/useTheme'
import i18n from '../i18n/index'

const themes = [
  { id: 'light', icon: Sun, labelKey: 'theme.light' },
  { id: 'dark', icon: Moon, labelKey: 'theme.dark' },
  { id: 'system', icon: Monitor, labelKey: 'theme.system' },
]

const langs = [
  { id: 'tr', code: 'TR', label: 'Türkçe' },
  { id: 'en', code: 'EN', label: 'English' },
]

export default function OnboardingPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { setTheme } = useTheme()
  const { setPreferences } = useAuthStore()
  const [step, setStep] = useState(0)
  const [selTheme, setSelTheme] = useState('dark')
  const [selLang, setSelLang] = useState('tr')

  const finish = async () => {
    setTheme(selTheme)
    setPreferences(selTheme, selLang)
    i18n.changeLanguage(selLang)
    localStorage.setItem('onboarded', '1')
    try {
      const { updatePreferences } = await import('../api/auth')
      await updatePreferences({ theme: selTheme, lang: selLang })
    } catch {
      /* yerel tercih yeterli */
    }
    navigate('/panel')
  }

  return (
    <div
      className="relative min-h-[100dvh] flex items-center justify-center p-4 overflow-hidden"
      style={{ background: 'var(--bg)' }}
    >
      <div className="absolute inset-0 pointer-events-none arch-grid opacity-70" />
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        className="pm-card relative z-10 w-full max-w-md p-7 md:p-8 text-center"
        style={{ boxShadow: 'var(--shadow-xl)' }}
      >
        <div className="logo-tile mx-auto mb-3" style={{ width: 44, height: 44, fontSize: 18 }}>
          ›_
        </div>
        <div className="text-xs font-medium mb-5" style={{ color: 'var(--text-3)' }}>Adım {step + 1} / 2</div>

        <AnimatePresence mode="wait">
          {step === 0 && (
            <motion.div
              key="step0"
              initial={{ opacity: 0, x: 18 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: -18 }}
            >
              <h1 className="text-2xl font-bold mb-2" style={{ color: 'var(--text)' }}>
                {t('onboarding.welcome')}
              </h1>
              <p className="mb-7 text-sm" style={{ color: 'var(--text-2)' }}>
                {t('onboarding.step1')}
              </p>
              <div className="grid grid-cols-3 gap-3 mb-7">
                {themes.map(({ id, icon: Icon, labelKey }) => {
                  const active = selTheme === id
                  return (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setSelTheme(id)}
                      className="flex flex-col items-center gap-2 p-4 rounded-xl border transition-all cursor-pointer"
                      style={{
                        borderColor: active ? 'var(--accent)' : 'var(--border)',
                        background: active ? 'var(--accent-soft)' : 'var(--surface-2)',
                        color: 'var(--text)',
                      }}
                    >
                      <Icon size={22} style={{ color: active ? 'var(--accent)' : 'var(--text-2)' }} />
                      <span className="text-sm font-medium">{t(labelKey)}</span>
                    </button>
                  )
                })}
              </div>
              <button
                type="button"
                onClick={() => setStep(1)}
                className="pm-btn-primary w-full py-3 text-[15px]"
              >
                {t('onboarding.continue')}
              </button>
            </motion.div>
          )}
          {step === 1 && (
            <motion.div
              key="step1"
              initial={{ opacity: 0, x: 18 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: -18 }}
            >
              <Globe size={34} className="mx-auto mb-3" style={{ color: 'var(--accent)' }} />
              <h2 className="text-2xl font-bold mb-2" style={{ color: 'var(--text)' }}>
                {t('onboarding.step2')}
              </h2>
              <div className="grid grid-cols-2 gap-3 my-7">
                {langs.map(({ id, code, label }) => {
                  const active = selLang === id
                  return (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setSelLang(id)}
                      className="flex flex-col items-center gap-2 p-5 rounded-xl border transition-all cursor-pointer"
                      style={{
                        borderColor: active ? 'var(--accent)' : 'var(--border)',
                        background: active ? 'var(--accent-soft)' : 'var(--surface-2)',
                      }}
                    >
                      <span
                        className="text-lg font-bold tracking-widest"
                        style={{
                          fontFamily: 'var(--font-mono)',
                          color: active ? 'var(--accent)' : 'var(--text-2)',
                        }}
                      >
                        {code}
                      </span>
                      <span className="font-medium text-sm" style={{ color: 'var(--text)' }}>
                        {label}
                      </span>
                    </button>
                  )
                })}
              </div>
              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={() => setStep(0)}
                  className="pm-btn-ghost flex-1 py-3 text-sm"
                >
                  ← Geri
                </button>
                <button
                  type="button"
                  onClick={finish}
                  className="pm-btn-primary flex-grow py-3 text-sm"
                >
                  {t('onboarding.finish')} →
                </button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </motion.div>
    </div>
  )
}
