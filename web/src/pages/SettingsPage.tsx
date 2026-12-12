import { useNavigate, useLocation, Routes, Route } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { SlidersHorizontal, KeyRound, Cog, Server, Cpu } from 'lucide-react'
import { useAuthStore } from '../store/authStore'
import PersonaTab from './settings/PersonaTab'
import PasswordTab from './settings/PasswordTab'
import SystemTab from './settings/SystemTab'

const TABS = [
  { id: 'persona', icon: SlidersHorizontal, key: 'settings.navPersona', path: '/settings/persona' },
  { id: 'password', icon: KeyRound, key: 'settings.navPassword', path: '/settings/password' },
  { id: 'system', icon: Cog, key: 'settings.navSystem', path: '/settings/system' },
]

export default function SettingsPage() {
  const navigate = useNavigate()
  const loc = useLocation()
  const { t } = useTranslation()
  const { role } = useAuthStore()
  const active = TABS.find((x) => loc.pathname.startsWith(x.path))?.id ?? 'persona'

  return (
    <div className="w-full anim-fade-up">
      <nav className="flex flex-wrap gap-2 mb-6">
        {TABS.map((tab) => {
          const isActive = active === tab.id
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => navigate(tab.path)}
              className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium transition-colors hover:bg-[var(--surface-2)]"
              style={{
                border: `1px solid ${isActive ? 'var(--accent)' : 'var(--border)'}`,
                background: isActive ? 'var(--accent-soft)' : 'var(--surface)',
                color: isActive ? 'var(--accent)' : 'var(--text-2)',
                cursor: 'pointer',
              }}
            >
              <tab.icon size={15} className="pointer-events-none" />
              <span className="pointer-events-none">{t(tab.key)}</span>
            </button>
          )
        })}
        {role === 'admin' && (
          <>
            <button
              type="button"
              onClick={() => navigate('/admin/models')}
              className="pm-btn-ghost px-4 py-2 text-sm"
              style={{ background: 'var(--surface)' }}
            >
              <Cpu size={15} className="pointer-events-none" />
              <span className="pointer-events-none">Modeller</span>
            </button>
            <button
              type="button"
              onClick={() => navigate('/admin/settings')}
              className="pm-btn-ghost px-4 py-2 text-sm"
              style={{ background: 'var(--surface)' }}
            >
              <Server size={15} className="pointer-events-none" />
              <span className="pointer-events-none">Sunucu</span>
            </button>
          </>
        )}
      </nav>

      <Routes>
        <Route path="persona" element={<PersonaTab />} />
        <Route path="password" element={<PasswordTab />} />
        <Route path="system" element={<SystemTab />} />
        <Route path="*" element={<PersonaTab />} />
      </Routes>
    </div>
  )
}
