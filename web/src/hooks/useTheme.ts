import { useCallback, useEffect } from 'react'
import { useAuthStore } from '../store/authStore'
import { updatePreferences } from '../api/auth'
// Kod bloğu vurgulama teması (highlight.js) sabit "dark" olarak import edilmişti —
// bu yüzden açık temada kod blokları hep koyu kalıyordu ("ışık modu çalışmıyor"
// şikayetinin bir parçası). Artık iki temayı da ham CSS metni olarak alıp aktif
// temaya göre tek bir <style> etiketine basıyoruz.
import hljsLight from 'highlight.js/styles/github.css?raw'
import hljsDark from 'highlight.js/styles/github-dark.css?raw'

let hljsStyleEl: HTMLStyleElement | null = null
function getHljsStyleEl(): HTMLStyleElement {
  if (!hljsStyleEl) {
    hljsStyleEl = document.createElement('style')
    hljsStyleEl.id = 'hljs-theme'
    document.head.appendChild(hljsStyleEl)
  }
  return hljsStyleEl
}

const prefersDark = () => window.matchMedia('(prefers-color-scheme: dark)').matches

export function useTheme() {
  const { theme, setPreferences } = useAuthStore()
  const isDark = theme === 'dark' || (theme === 'system' && prefersDark())

  useEffect(() => {
    const apply = () => {
      const dark = theme === 'dark' || (theme === 'system' && prefersDark())
      document.documentElement.classList.toggle('dark', dark)
      getHljsStyleEl().textContent = dark ? hljsDark : hljsLight
    }
    apply()
    if (theme !== 'system') return
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    mq.addEventListener('change', apply)
    return () => mq.removeEventListener('change', apply)
  }, [theme])

  /** Sunucuya da kaydeder; kayıt başarısızsa tercih yalnızca bu cihazda kalır. */
  const setTheme = useCallback((next: string) => {
    setPreferences(next, undefined)
    updatePreferences({ theme: next }).catch(() => {})
  }, [setPreferences])
  const toggleTheme = useCallback(() => setTheme(isDark ? 'light' : 'dark'), [isDark, setTheme])

  return { theme, isDark, setTheme, toggleTheme }
}
