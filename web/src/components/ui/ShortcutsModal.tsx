import { useEffect } from 'react'
import { createPortal } from 'react-dom'
import { Keyboard, X } from 'lucide-react'
import { useUIStore } from '../../store/uiStore'

const SHORTCUT_GROUPS = [
  {
    title: 'GENEL & GEZİNTİ',
    items: [
      { keys: '⌘K / Ctrl+K', desc: 'Komut paletini aç (sohbet, proje, istem ara)' },
      { keys: 'Alt+N', desc: 'Yeni sohbet başlat' },
      { keys: 'Ctrl+Shift+L', desc: 'Açık / koyu tema arasında geç' },
      { keys: 'Shift+?', desc: 'Klavye kısayolları penceresini aç / kapat' },
    ],
  },
  {
    title: 'SOHBET ALANI',
    items: [
      { keys: 'Ctrl+B', desc: 'Sohbet geçmişi kenar çubuğunu aç / kapat' },
      { keys: 'Ctrl+.', desc: 'Sağ araçlar panelini (ayarlar, bilgi, istemler, yer imleri) aç / kapat' },
      { keys: 'Ctrl+Shift+F', desc: 'Aktif sohbet içinde mesaj ara' },
      { keys: 'Enter', desc: 'Mesaj gönder (Shift+Enter: yeni satır)' },
      { keys: '/', desc: 'Slash komutlarını ve kişisel istem kısayollarını aç' },
      { keys: 'Esc', desc: 'Aktif üretimi durdur veya açık menüyü kapat' },
    ],
  },
]

export default function ShortcutsModal() {
  const open = useUIStore((s) => s.shortcutsOpen)
  const setOpen = useUIStore((s) => s.setShortcutsOpen)

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        setOpen(false)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, setOpen])

  if (!open) return null

  return createPortal(
    <div
      className="fixed inset-0 z-[130] flex items-center justify-center p-4"
      style={{ background: 'var(--scrim)' }}
      onClick={() => setOpen(false)}
    >
      <div
        role="dialog"
        aria-modal="true"
        className="pm-card w-full max-w-lg overflow-hidden anim-fade-up"
        style={{ boxShadow: 'var(--shadow-xl)' }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="flex items-center justify-between px-5 py-3.5"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <div className="flex items-center gap-2.5">
            <Keyboard size={16} style={{ color: 'var(--accent)' }} />
            <div>
              <div className="pm-kicker">VERİMLİLİK</div>
              <h2 className="text-base font-bold m-0" style={{ color: 'var(--text)' }}>
                Klavye Kısayolları
              </h2>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="p-1.5 rounded-lg hover:bg-[var(--surface-2)]"
            style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
          >
            <X size={16} />
          </button>
        </div>

        <div className="p-5 space-y-5 max-h-[75vh] overflow-y-auto">
          {SHORTCUT_GROUPS.map((g) => (
            <div key={g.title}>
              <div className="pm-kicker mb-2">{g.title}</div>
              <div className="space-y-1.5">
                {g.items.map((it) => (
                  <div
                    key={it.keys}
                    className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg text-xs"
                    style={{ background: 'var(--surface-2)', border: '1px solid var(--border-2)' }}
                  >
                    <span style={{ color: 'var(--text-2)' }}>{it.desc}</span>
                    <kbd
                      className="shrink-0 font-mono text-[11px] px-2 py-0.5 rounded"
                      style={{
                        background: 'var(--surface)',
                        border: '1px solid var(--border)',
                        color: 'var(--accent)',
                      }}
                    >
                      {it.keys}
                    </kbd>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>,
    document.body,
  )
}
