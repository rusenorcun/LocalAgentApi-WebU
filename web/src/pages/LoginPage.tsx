import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { motion, AnimatePresence } from 'framer-motion'
import { Eye, EyeOff, ArrowLeft } from 'lucide-react'
import { useAuthStore } from '../store/authStore'
import { login, register } from '../api/auth'

function passwordScore(p: string): number {
  let s = 0
  if (p.length >= 8) s++
  if (p.length >= 12) s++
  if (/[A-Z]/.test(p)) s++
  if (/[0-9]/.test(p)) s++
  if (/[^A-Za-z0-9]/.test(p)) s++
  return Math.min(s, 4)
}

const strengthColors = ['var(--error)', 'var(--warning)', 'var(--info)', 'var(--success)']
const strengthLabels = ['weakPassword', 'fairPassword', 'strongPassword', 'veryStrongPassword']

export default function LoginPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { setTokens, setPreferences } = useAuthStore()
  const [isRegister, setIsRegister] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [shake, setShake] = useState(false)

  const score = passwordScore(password)

  const triggerShake = () => {
    setShake(true)
    setTimeout(() => setShake(false), 500)
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const fn = isRegister ? register : login
      const res = await fn(username, password)
      const { access_token, username: uname, role, theme, lang } = res.data
      setTokens(access_token, uname, role)
      if (theme || lang) setPreferences(theme, lang)
      navigate(localStorage.getItem('onboarded') ? '/panel' : '/onboarding')
    } catch (err: any) {
      const msg = err.response?.data?.detail || t('errors.unknown')
      setError(msg)
      triggerShake()
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      className="relative min-h-[100dvh] grid place-items-center pt-16 pb-6 px-4 sm:p-6 overflow-hidden"
      style={{ background: 'var(--bg)' }}
    >
      <div className="absolute inset-0 pointer-events-none arch-grid opacity-70" />

      <button
        type="button"
        onClick={() => navigate('/')}
        className="pm-btn-ghost absolute top-5 left-5 z-10 px-3 py-1.5 text-xs"
        style={{ background: 'var(--surface)' }}
      >
        <ArrowLeft size={14} /> Ana sayfa
      </button>

      <motion.div
        animate={shake ? { x: [0, -10, 10, -8, 8, -5, 5, 0] } : {}}
        transition={{ duration: 0.5 }}
        className="relative z-10 w-full max-w-[400px] anim-fade-up"
      >
        {/* Logo + başlık */}
        <div className="flex flex-col items-center gap-3 mb-7">
          <div className="logo-tile" style={{ width: 44, height: 44, fontSize: 18 }}>
            ›_
          </div>
          <div className="text-center">
            <h1
              className="text-[24px] font-bold m-0"
              style={{ color: 'var(--text)', letterSpacing: '-.02em' }}
            >
              {isRegister ? t('auth.registerTitle') : t('auth.loginTitle')}
            </h1>
            <p className="text-sm mt-1 mb-0" style={{ color: 'var(--text-2)' }}>
              {isRegister ? t('auth.subtitleRegister') : t('auth.subtitleLogin')}
            </p>
          </div>
        </div>

        {/* Kart */}
        <div className="pm-card p-6" style={{ boxShadow: 'var(--shadow-lg)' }}>
          <form onSubmit={submit}>
            <label
              className="block text-[12.5px] font-medium mb-1.5"
              style={{ color: 'var(--text-2)' }}
            >
              {t('auth.username')}
            </label>
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="pm-input mb-4"
              autoComplete="username"
              spellCheck={false}
              required
            />

            <label
              className="block text-[12.5px] font-medium mb-1.5"
              style={{ color: 'var(--text-2)' }}
            >
              {t('auth.password')}
            </label>
            <div className="relative" style={{ marginBottom: isRegister && password ? 10 : 20 }}>
              <input
                type={showPw ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="pm-input pr-10"
                autoComplete={isRegister ? 'new-password' : 'current-password'}
                required
              />
              <button
                type="button"
                onClick={() => setShowPw(!showPw)}
                aria-label={showPw ? 'Şifreyi gizle' : 'Şifreyi göster'}
                className="absolute right-3 top-1/2 -translate-y-1/2 p-0.5"
                style={{ color: 'var(--text-3)', background: 'none', border: 'none', cursor: 'pointer' }}
              >
                {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>

            {isRegister && password.length > 0 && (
              <div className="mb-4">
                <div className="flex gap-1">
                  {[0, 1, 2, 3].map((i) => (
                    <div
                      key={i}
                      className="flex-1 h-1 rounded-full transition-colors"
                      style={{ background: i < score ? strengthColors[score - 1] : 'var(--border)' }}
                    />
                  ))}
                </div>
                <p className="text-xs mt-1" style={{ color: strengthColors[score - 1] || 'var(--text-3)' }}>
                  {score > 0 ? t(`auth.${strengthLabels[score - 1]}`) : ''}
                </p>
              </div>
            )}

            <AnimatePresence>
              {error && (
                <motion.p
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={{ opacity: 0, height: 0 }}
                  className="text-sm px-3 py-2 rounded-lg mb-3"
                  style={{
                    background: 'color-mix(in srgb, var(--error) 12%, transparent)',
                    border: '1px solid color-mix(in srgb, var(--error) 35%, transparent)',
                    color: 'var(--error)',
                  }}
                >
                  {error}
                </motion.p>
              )}
            </AnimatePresence>

            <button
              type="submit"
              disabled={loading}
              className="pm-btn-primary w-full py-3 text-[15px]"
            >
              {loading
                ? isRegister
                  ? t('auth.registering')
                  : t('auth.loggingIn')
                : isRegister
                  ? t('auth.register')
                  : t('auth.login')}
            </button>
          </form>
        </div>

        <p className="text-center text-[12.5px] mt-5" style={{ color: 'var(--text-3)' }}>
          <button
            type="button"
            onClick={() => {
              setIsRegister(!isRegister)
              setError('')
            }}
            className="hover:underline"
            style={{ color: 'var(--accent)', background: 'none', border: 'none', cursor: 'pointer' }}
          >
            {isRegister ? t('auth.switchToLogin') : t('auth.switchToRegister')}
          </button>
        </p>
      </motion.div>
    </div>
  )
}
