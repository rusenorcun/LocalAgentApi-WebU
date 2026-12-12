import { Routes, Route } from 'react-router-dom'
import { useAuthStore } from '../../store/authStore'
import UsersTab from './UsersTab'
import ModelsTab from './ModelsTab'
import AuditTab from './AuditTab'
import SettingsTab from './SettingsTab'

export default function AdminPage() {
  const { role } = useAuthStore()

  if (role !== 'admin') {
    return (
      <div className="pm-card flex items-center justify-center py-20 my-6">
        <p className="text-sm font-medium m-0" style={{ color: 'var(--error)' }}>
          Erişim reddedildi.
        </p>
      </div>
    )
  }

  return (
    <Routes>
      <Route path="users" element={<UsersTab />} />
      <Route path="models" element={<ModelsTab />} />
      <Route path="audit" element={<AuditTab />} />
      <Route path="settings" element={<SettingsTab />} />
      <Route path="*" element={<UsersTab />} />
    </Routes>
  )
}
