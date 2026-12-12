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

function loadGapParam(key: string, defaultVal: number): number {
  try {
    const raw = localStorage.getItem(key)
    if (raw != null) {
      const num = parseInt(raw, 10)
      if (!isNaN(num) && num >= 0 && num <= 40) return num
    }
  } catch {}
  return defaultVal
}

function loadBool(key: string, defaultVal: boolean): boolean {
  try {
    return localStorage.getItem(key) === 'true'
  } catch {
    return defaultVal
  }
}

interface UIState {
  sidebarOpen: boolean
  // Mobilde PanelLayout'un ana gezinme çekmecesi (Sohbet/Modeller/Ayarlar vb.).
  // Sohbet rotasında PanelLayout kendi üst çubuğunu göstermiyor (ChatPage tam
  // ekranı kullanıyor), o yüzden ChatPage'in kendi üst çubuğundan da bu
  // çekmeceyi açabilmesi için paylaşılan store'da tutuluyor.
  mainNavOpen: boolean
  navCollapsed: boolean
  commandPaletteOpen: boolean
  activeChatId: string | null
  setSidebarOpen: (v: boolean) => void
  toggleSidebar: () => void
  setMainNavOpen: (v: boolean) => void
  toggleNavCollapsed: () => void
  setCommandPaletteOpen: (v: boolean) => void
  setActiveChatId: (id: string | null) => void
  drafts: Record<string, string>
  setDraft: (chatId: string, text: string) => void
  getDraft: (chatId: string) => string
  globalMaxTokens: number
  setGlobalMaxTokens: (val: number) => void
  visionModel: string
  setVisionModel: (val: string) => void
  injectedAttachment: any | null
  setInjectedAttachment: (val: any | null) => void
  genParams: GenParams
  setGenParams: (p: Partial<GenParams>) => void
  resetGenParams: () => void
  chatGapPercent: number
  composerGapPercent: number
  setChatGapPercent: (val: number) => void
  setComposerGapPercent: (val: number) => void
  resetChatGaps: () => void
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
  sidebarOpen: window.innerWidth >= 1024,
  mainNavOpen: false,
  navCollapsed: loadBool('navCollapsed', false),
  commandPaletteOpen: false,
  activeChatId: null,
  drafts: {},
  setSidebarOpen: (v) => set({ sidebarOpen: v }),
  toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),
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
  setActiveChatId: (id) => set({ activeChatId: id }),
  setDraft: (chatId, text) => set((s) => ({ drafts: { ...s.drafts, [chatId]: text } })),
  getDraft: (chatId) => get().drafts[chatId] || '',
  globalMaxTokens: parseInt(localStorage.getItem('globalMaxTokens') || '250000'),
  setGlobalMaxTokens: (v) => {
    localStorage.setItem('globalMaxTokens', v.toString())
    set({ globalMaxTokens: v })
  },
  visionModel: localStorage.getItem('visionModel') || '',
  setVisionModel: (v) => {
    localStorage.setItem('visionModel', v)
    set({ visionModel: v })
  },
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
  chatGapPercent: loadGapParam('chatGapPercent', 8),
  composerGapPercent: loadGapParam('composerGapPercent', 12),
  setChatGapPercent: (v: number) => {
    localStorage.setItem('chatGapPercent', v.toString())
    set({ chatGapPercent: v })
  },
  setComposerGapPercent: (v: number) => {
    localStorage.setItem('composerGapPercent', v.toString())
    set({ composerGapPercent: v })
  },
  resetChatGaps: () => {
    localStorage.removeItem('chatGapPercent')
    localStorage.removeItem('composerGapPercent')
    set({ chatGapPercent: 8, composerGapPercent: 12 })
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
