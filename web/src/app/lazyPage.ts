import { lazy, type ComponentType } from 'react'

// Yeniden derlemeden (deploy) sonra acik kalan sekme eski chunk adlarini ister
// ve 404 alir ("Failed to fetch dynamically imported module"). Boyle bir hatada
// sayfa bir kez yenilenir; yeni index.html guncel chunk adlarini getirir.
// Dongu olmasin diye son 10 sn icinde zaten yenilendiyse (veya sessionStorage
// kullanilamiyorsa) hata ErrorBoundary'e birakilir.
const CHUNK_RELOAD_KEY = 'chunk-reload-at'

function reloadOnceForStaleChunk(): boolean {
  try {
    const last = Number(sessionStorage.getItem(CHUNK_RELOAD_KEY)) || 0
    if (Date.now() - last < 10_000) return false
    sessionStorage.setItem(CHUNK_RELOAD_KEY, String(Date.now()))
  } catch {
    return false
  }
  window.location.reload()
  return true
}

/** Sayfa duzeyinde kod bolme: her sayfa kendi chunk'inda, ilk acildiginda yuklenir. */
export function lazyPage<T extends ComponentType<any>>(load: () => Promise<{ default: T }>) {
  return lazy(() => load().catch((err) => {
    // Yenileme surerken Suspense yedegi ekranda kalsin (hata sayfasi yanip sonmesin)
    if (reloadOnceForStaleChunk()) return new Promise<never>(() => {})
    throw err
  }))
}
