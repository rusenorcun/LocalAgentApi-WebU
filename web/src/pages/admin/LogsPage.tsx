import { useDeferredValue, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { listAudit } from '../../api/admin'
import { Badge, Empty, Notice, Section, Spinner, type Tone } from '../../components/ui/kit'

const LIMIT = 100

/** Kayıtlardaki eylem kodlarının adları; süzgeç de bu listeden oluşur. Listede olmayan eylem koduyla görünür. */
const ACTIONS: Record<string, { label: string; tone?: Tone }> = {
  login_ok: { label: 'Giriş yapıldı', tone: 'success' },
  login_failed: { label: 'Giriş başarısız', tone: 'error' },
  login_blocked: { label: 'Giriş engellendi', tone: 'error' },
  logout: { label: 'Çıkış yapıldı' },
  register: { label: 'Kayıt olundu', tone: 'success' },
  password_changed: { label: 'Şifre değişti', tone: 'warning' },
  token_refreshed: { label: 'Oturum yenilendi' },
  refresh_invalid: { label: 'Geçersiz oturum', tone: 'error' },
  refresh_reuse_detected: { label: 'Eski oturum jetonu kullanıldı', tone: 'error' },
  admin_create_user: { label: 'Kullanıcı eklendi', tone: 'warning' },
  admin_delete_user: { label: 'Kullanıcı silindi', tone: 'error' },
  admin_set_role: { label: 'Rol değişti', tone: 'warning' },
  admin_unlock: { label: 'Kilit açıldı', tone: 'warning' },
  admin_revoke_sessions: { label: 'Oturumlar kapatıldı', tone: 'warning' },
  admin_set_image_perms: { label: 'Görsel izni değişti', tone: 'warning' },
  admin_set_image_presets: { label: 'Model izinleri değişti', tone: 'warning' },
  admin_settings_update: { label: 'Sunucu ayarı değişti', tone: 'warning' },
  image_blocked: { label: 'Görsel isteği engellendi', tone: 'error' },
  image_edit: { label: 'Görsel düzenlendi' },
  image_api_job: { label: 'API ile görsel' },
  video_from_image: { label: 'Görselden video' },
}
/** Her sayfa açılışında oluşan kayıt; özellikle seçilmedikçe gizlenir. */
const ROUTINE = 'token_refreshed'

export default function LogsPage() {
  const [filters, setFilters] = useState({ username: '', action: '' })
  const applied = useDeferredValue(filters)
  const { data: logs, isError } = useQuery({
    queryKey: ['admin', 'audit', applied],
    queryFn: () => listAudit({
      username: applied.username || undefined,
      ...(applied.action ? { action: applied.action } : { exclude: ROUTINE }),
      limit: LIMIT,
    }),
  })
  return (
    <>
      <div className="flex gap-2 mb-4">
        <input type="search" value={filters.username} placeholder="Kullanıcı ara…" aria-label="Kullanıcı ara"
          onChange={(e) => setFilters({ ...filters, username: e.target.value })} className="pm-input text-sm" />
        <select value={filters.action} aria-label="Eylem" onChange={(e) => setFilters({ ...filters, action: e.target.value })} className="pm-input text-sm">
          <option value="">Bütün eylemler</option>
          {Object.entries(ACTIONS).map(([key, a]) => <option key={key} value={key}>{a.label}</option>)}
        </select>
      </div>
      {isError ? <Notice tone="error">Kayıtlar alınamadı.</Notice> : !logs ? <Spinner /> : (
        <Section flush>
          {logs.length === 0 && <Empty>Kayıt yok.</Empty>}
          {logs.map((l) => (
            <div key={l.id} className="kit-row grid grid-cols-[1fr_auto] md:grid-cols-[150px_120px_minmax(0,1fr)_auto] gap-x-4 gap-y-1 px-4 py-2.5 text-[13px]">
              <span className="tabular-nums" style={{ color: 'var(--text-3)' }}>{l.ts ? new Date(l.ts).toLocaleString('tr') : '—'}</span>
              <span className="truncate font-medium text-right md:text-left" style={{ color: 'var(--text)' }}>{l.username || '—'}</span>
              <span className="min-w-0 break-words" style={{ color: 'var(--text-2)' }}>
                <Badge tone={ACTIONS[l.action]?.tone} title={l.action}>{ACTIONS[l.action]?.label ?? l.action}</Badge> {l.detail}
              </span>
              <span className="tabular-nums text-right" style={{ color: 'var(--text-3)' }}>{l.ip || ''}</span>
            </div>
          ))}
        </Section>
      )}
      {logs?.length === LIMIT && <p className="text-xs" style={{ color: 'var(--text-3)' }}>Son {LIMIT} kayıt gösteriliyor; daha eskisi için filtrele.</p>}
    </>
  )
}
