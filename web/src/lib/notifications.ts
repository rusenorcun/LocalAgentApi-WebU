import { useUIStore } from '../store/uiStore'

let titleRestoreHandler: (() => void) | null = null

export function playCompletionChime(): void {
  try {
    if (typeof window === 'undefined') return
    const Ctx = window.AudioContext || (window as any).webkitAudioContext
    if (!Ctx) return
    const ctx = new Ctx()
    const now = ctx.currentTime

    const playNote = (freq: number, start: number, dur: number) => {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.setValueAtTime(freq, start)
      gain.gain.setValueAtTime(0.0001, start)
      gain.gain.exponentialRampToValueAtTime(0.08, start + 0.015)
      gain.gain.exponentialRampToValueAtTime(0.0001, start + dur)
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.start(start)
      osc.stop(start + dur + 0.02)
    }

    // Yumuşak iki notalı bildirim (C5 -> E5)
    playNote(523.25, now, 0.09)
    playNote(659.25, now + 0.08, 0.14)

    window.setTimeout(() => {
      ctx.close().catch(() => {})
    }, 400)
  } catch {
    // Ses çalınamıyorsa sessizce geç
  }
}

export async function requestBrowserNotificationPermission(): Promise<NotificationPermission | 'unsupported'> {
  if (typeof window === 'undefined' || !('Notification' in window)) return 'unsupported'
  if (Notification.permission === 'granted') return 'granted'
  try {
    return await Notification.requestPermission()
  } catch {
    return Notification.permission
  }
}

export function notifyGenerationDone(chatTitle?: string): void {
  if (typeof document === 'undefined') return
  const { notifyOnComplete, soundOnComplete } = useUIStore.getState()

  if (soundOnComplete) {
    playCompletionChime()
  }

  const label = chatTitle?.trim() || 'LocalAgent'
  if (document.hidden) {
    document.title = `✓ Yanıt hazır — ${label}`
    if (titleRestoreHandler) {
      document.removeEventListener('visibilitychange', titleRestoreHandler)
    }
    titleRestoreHandler = () => {
      if (!document.hidden) {
        document.title = chatTitle ? `${chatTitle} — LocalAgent` : 'LocalAgent'
        if (titleRestoreHandler) {
          document.removeEventListener('visibilitychange', titleRestoreHandler)
          titleRestoreHandler = null
        }
      }
    }
    document.addEventListener('visibilitychange', titleRestoreHandler)
  }

  if (
    notifyOnComplete &&
    document.hidden &&
    typeof window !== 'undefined' &&
    'Notification' in window &&
    Notification.permission === 'granted'
  ) {
    try {
      const n = new Notification('LocalAgent — Yanıt hazır', {
        body: label,
        tag: 'localagent-done',
      })
      n.onclick = () => {
        window.focus()
        n.close()
      }
    } catch {
      // Tarayıcı bildirim hatasını yok say
    }
  }
}
