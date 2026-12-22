import { create } from 'zustand'

export interface GenParams {
  num_ctx: number
  num_predict: number
  temperature: number
  top_p: number
}

const DEFAULT_GEN_PARAMS: GenParams = {
  num_ctx: 16384,
  num_predict: 0,  // 0 = sınırsız (cap gönderilmez, model EOS'a kadar üretir)
  temperature: 0.7,
  top_p: 0.9,
}

function loadGenParams(): GenParams {
  try {
    const raw = localStorage.getItem('genParams')
    if (raw) return { ...DEFAULT_GEN_PARAMS, ...JSON.parse(raw) }
  } catch {}
  return { ...DEFAULT_GEN_PARAMS }
}

/** İçerik genişliği (px): sohbet, yazma alanı ve sayfalar bunu birlikte kullanır. */
export const CONTENT_WIDTHS = { narrow: 720, normal: 920, wide: 1320 } as const
export type ContentWidth = keyof typeof CONTENT_WIDTHS

function loadContentWidth(): ContentWidth {
  try {
    const saved = localStorage.getItem('contentWidth')
    if (saved && saved in CONTENT_WIDTHS) return saved as ContentWidth
    // Eski "kenar boşluğu yüzdesi" sürgüsünden geçiş
    const gap = parseInt(localStorage.getItem('chatGapPercent') ?? '', 10)
    if (!isNaN(gap)) return gap <= 3 ? 'wide' : gap >= 15 ? 'narrow' : 'normal'
  } catch {}
  return 'normal'
}

function loadBool(key: string, defaultVal: boolean): boolean {
  try {
    return localStorage.getItem(key) === 'true'
  } catch {
    return defaultVal
  }
}

interface UIState {
  /** Mobil: kenar çubuğu çekmecesi açık mı */
  mainNavOpen: boolean
  /** Masaüstü: kenar çubuğu ikon şeridine daraltılmış mı */
  navCollapsed: boolean
  commandPaletteOpen: boolean
  setMainNavOpen: (v: boolean) => void
  toggleNavCollapsed: () => void
  setCommandPaletteOpen: (v: boolean) => void
  drafts: Record<string, string>
  setDraft: (chatId: string, text: string) => void
  getDraft: (chatId: string) => string
  injectedAttachment: any | null
  setInjectedAttachment: (val: any | null) => void
  genParams: GenParams
  setGenParams: (p: Partial<GenParams>) => void
  resetGenParams: () => void
  contentWidth: ContentWidth
  setContentWidth: (v: ContentWidth) => void
  activeProjectId: string | null
  setActiveProjectId: (id: string | null) => void
  shortcutsOpen: boolean
  setShortcutsOpen: (v: boolean) => void
  notifyOnComplete: boolean
  setNotifyOnComplete: (v: boolean) => void
  soundOnComplete: boolean
  setSoundOnComplete: (v: boolean) => void
  composerInsert: string | null
  setComposerInsert: (text: string | null) => void
}

export const useUIStore = create<UIState>((set, get) => ({
  mainNavOpen: false,
  navCollapsed: loadBool('navCollapsed', false),
  commandPaletteOpen: false,
  drafts: {},
  setMainNavOpen: (v) => set({ mainNavOpen: v }),
  toggleNavCollapsed: () =>
    set((s) => {
      const next = !s.navCollapsed
      try {
        localStorage.setItem('navCollapsed', String(next))
      } catch {}
      return { navCollapsed: next }
    }),
  setCommandPaletteOpen: (v) => set({ commandPaletteOpen: v }),
  setDraft: (chatId, text) => set((s) => ({ drafts: { ...s.drafts, [chatId]: text } })),
  getDraft: (chatId) => get().drafts[chatId] || '',
  injectedAttachment: null,
  setInjectedAttachment: (val) => set({ injectedAttachment: val }),
  genParams: loadGenParams(),
  setGenParams: (p) => {
    const next = { ...get().genParams, ...p }
    localStorage.setItem('genParams', JSON.stringify(next))
    set({ genParams: next })
  },
  resetGenParams: () => {
    localStorage.setItem('genParams', JSON.stringify(DEFAULT_GEN_PARAMS))
    set({ genParams: { ...DEFAULT_GEN_PARAMS } })
  },
  contentWidth: loadContentWidth(),
  setContentWidth: (v) => {
    try {
      localStorage.setItem('contentWidth', v)
      localStorage.removeItem('chatGapPercent')
      localStorage.removeItem('composerGapPercent')
    } catch {}
    set({ contentWidth: v })
  },
  activeProjectId: null,
  setActiveProjectId: (id) => set({ activeProjectId: id }),
  shortcutsOpen: false,
  setShortcutsOpen: (v) => set({ shortcutsOpen: v }),
  notifyOnComplete: loadBool('notifyOnComplete', false),
  setNotifyOnComplete: (v) => {
    try { localStorage.setItem('notifyOnComplete', String(v)) } catch {}
    set({ notifyOnComplete: v })
  },
  soundOnComplete: loadBool('soundOnComplete', false),
  setSoundOnComplete: (v) => {
    try { localStorage.setItem('soundOnComplete', String(v)) } catch {}
    set({ soundOnComplete: v })
  },
  composerInsert: null,
  setComposerInsert: (text) => set({ composerInsert: text }),
}))

export { DEFAULT_GEN_PARAMS }
