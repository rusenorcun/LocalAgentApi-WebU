import type { ComponentType } from 'react'
import { matchPath } from 'react-router-dom'
import {
  MessageSquare, Image as ImageIcon, Languages, SlidersHorizontal, UserRound, KeyRound, Plug,
  Cpu, Users, Server, Activity, ScrollText, Drama, type LucideIcon,
} from 'lucide-react'
import { lazyPage } from './lazyPage'
import type { Feature } from '../api/auth'

/**
 * Paneldeki BÜTÜN sayfaların tek kaydı. Kenar çubuğu, ayarlar menüsü, komut paleti,
 * sayfa başlıkları, rotalar ve eski adres yönlendirmeleri buradan üretilir.
 *
 * YENİ SAYFA EKLEMEK: buraya bir satır ekle, `nav.<id>` ve `navDesc.<id>` metinlerini
 * i18n/locales/{tr,en}.json dosyalarına yaz. Başka dosya değişmez.
 */
export type PageGroup = 'main' | 'personal' | 'connect' | 'admin'

export interface Page {
  id: string
  path: string
  group: PageGroup
  icon: LucideIcon
  component: ComponentType
  /** Sayfayı görmek için gereken yetki (backend: safety/permissions.py `features`). */
  requires?: Feature
  /** Ek rota kalıpları (ör. parametreli adresler). */
  routes?: string[]
  /** Sayfaya yönlendirilen eski adresler. */
  aliases?: string[]
  /** Kendi üst çubuğunu ve kaydırmasını yöneten tam ekran sayfa. */
  fullBleed?: boolean
}

export const PAGES: Page[] = [
  { id: 'chat', path: '/chat', routes: ['/chat/:chatId'], group: 'main', icon: MessageSquare, fullBleed: true,
    component: lazyPage(() => import('../pages/ChatPage')), aliases: ['/panel'] },
  { id: 'studio', path: '/studio', group: 'main', icon: ImageIcon, requires: 'images',
    component: lazyPage(() => import('../pages/studio/StudioPage')) },
  { id: 'translate', path: '/translate', group: 'main', icon: Languages,
    component: lazyPage(() => import('../pages/TranslatePage')) },

  { id: 'general', path: '/settings/general', group: 'personal', icon: SlidersHorizontal,
    component: lazyPage(() => import('../pages/settings/GeneralPage')), aliases: ['/settings', '/settings/system'] },
  { id: 'persona', path: '/settings/persona', group: 'personal', icon: Drama,
    component: lazyPage(() => import('../pages/settings/PersonaPage')) },
  { id: 'account', path: '/settings/account', group: 'personal', icon: UserRound,
    component: lazyPage(() => import('../pages/settings/AccountPage')), aliases: ['/settings/password'] },

  { id: 'api', path: '/settings/api', group: 'connect', icon: KeyRound,
    component: lazyPage(() => import('../pages/settings/ApiKeysPage')), aliases: ['/apikeys'] },
  { id: 'mcp', path: '/settings/mcp', group: 'connect', icon: Plug,
    component: lazyPage(() => import('../pages/settings/McpServerPage')), aliases: ['/mcp'] },

  { id: 'models', path: '/settings/models', group: 'admin', icon: Cpu, requires: 'admin',
    component: lazyPage(() => import('../pages/admin/models/ModelsPage')), aliases: ['/admin/models', '/models'] },
  { id: 'users', path: '/settings/users', group: 'admin', icon: Users, requires: 'admin',
    component: lazyPage(() => import('../pages/admin/UsersPage')), aliases: ['/admin', '/admin/users'] },
  { id: 'server', path: '/settings/server', group: 'admin', icon: Server, requires: 'admin',
    component: lazyPage(() => import('../pages/admin/ServerPage')), aliases: ['/admin/settings'] },
  { id: 'system', path: '/settings/monitor', group: 'admin', icon: Activity, requires: 'admin',
    component: lazyPage(() => import('../pages/admin/SystemPage')), aliases: ['/system'] },
  { id: 'logs', path: '/settings/logs', group: 'admin', icon: ScrollText, requires: 'admin',
    component: lazyPage(() => import('../pages/admin/LogsPage')), aliases: ['/admin/audit'] },
]

/** Ayarlar menüsündeki gruplar, gösterim sırasıyla. Başlıklar: `navGroup.<id>`. */
export const SETTINGS_GROUPS: PageGroup[] = ['personal', 'connect', 'admin']

export const HOME_PATH = '/chat'
export const SETTINGS_PATH = '/settings/general'
export const isSettingsPath = (pathname: string) => pathname.startsWith('/settings')

export function findPage(pathname: string): Page | undefined {
  return PAGES.find((p) => [p.path, ...(p.routes ?? [])].some((pattern) => matchPath(pattern, pathname)))
}
