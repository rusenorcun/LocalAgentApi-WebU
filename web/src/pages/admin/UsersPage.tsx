import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Boxes, Image as ImageIcon, LogOut, MoreHorizontal, Shield, ShieldOff, Trash2, Unlock, UserPlus } from 'lucide-react'
import {
  createUser, deleteUser, listUsers, revokeUserSessions, setUserImages, setUserRole, unlockUser, type AdminUser,
} from '../../api/admin'
import { errorText } from '../../lib/errors'
import { confirmDialog, toast } from '../../components/ui/Feedback'
import { Badge, Menu, Notice, Row, Section, Spinner, Toggle } from '../../components/ui/kit'
import ImagePresetsDialog from './ImagePresetsDialog'

const isLocked = (u: AdminUser) => Boolean(u.locked_until && new Date(u.locked_until) > new Date())

export default function UsersPage() {
  const qc = useQueryClient()
  const [presetUser, setPresetUser] = useState<AdminUser | null>(null)
  const [creating, setCreating] = useState(false)
  const { data: users, isError } = useQuery({ queryKey: ['admin', 'users'], queryFn: listUsers })

  // Bütün satır eylemleri: isteği at, listeyi yenile, sonucu bildir.
  const act = useMutation({
    mutationFn: ({ run }: { run: () => Promise<unknown>; done: string }) => run(),
    onSuccess: (_, { done }) => { qc.invalidateQueries({ queryKey: ['admin', 'users'] }); toast(done, 'success') },
    onError: (err) => toast(errorText(err, 'İşlem yapılamadı'), 'error'),
  })
  const askDelete = async (u: AdminUser) => {
    const ok = await confirmDialog({
      title: 'Kullanıcıyı sil', message: `"${u.username}" kullanıcısı ve tüm verileri kalıcı olarak silinsin mi?`,
      confirmText: 'Sil', danger: true,
    })
    if (ok) act.mutate({ run: () => deleteUser(u.id), done: 'Kullanıcı silindi' })
  }

  if (isError) return <Notice tone="error">Kullanıcılar alınamadı.</Notice>
  if (!users) return <Spinner />
  return (
    <>
      {creating && <CreateUser onClose={() => setCreating(false)} />}
      <Section
        flush
        title={`${users.length} kullanıcı`}
        action={!creating && (
          <button type="button" onClick={() => setCreating(true)} className="pm-btn-primary px-3.5 py-1.5 text-[13px]">
            <UserPlus size={15} /> Yeni kullanıcı
          </button>
        )}
      >
        {users.map((u) => {
          const admin = u.role === 'admin'
          return (
            <div key={u.id} className="kit-row flex items-center gap-3 px-4 py-3">
              <div className="flex-1 min-w-0">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-sm font-medium truncate" style={{ color: 'var(--text)' }}>{u.username}</span>
                  {admin && <Badge tone="accent">Yönetici</Badge>}
                  {!admin && u.can_generate_images && <Badge>Görsel izni</Badge>}
                  {isLocked(u) && <Badge tone="error">Kilitli</Badge>}
                </div>
                <div className="text-xs mt-0.5" style={{ color: 'var(--text-3)' }}>
                  {u.last_login_at ? `Son giriş ${new Date(u.last_login_at).toLocaleDateString('tr')}` : 'Hiç giriş yapmadı'}
                  {u.active_sessions > 0 && ` · ${u.active_sessions} açık oturum`}
                </div>
              </div>
              <Menu
                label={u.username}
                items={[
                  isLocked(u) && { label: 'Kilidi aç', icon: Unlock,
                    onSelect: () => act.mutate({ run: () => unlockUser(u.id), done: 'Kilit açıldı' }) },
                  !admin && { label: 'Görsel ve video izni', icon: ImageIcon, checked: u.can_generate_images,
                    onSelect: () => act.mutate({ run: () => setUserImages(u.id, !u.can_generate_images), done: 'İzin güncellendi' }) },
                  !admin && u.can_generate_images && { label: 'İzinli modeller…', icon: Boxes, onSelect: () => setPresetUser(u) },
                  { label: admin ? 'Yöneticiliği kaldır' : 'Yönetici yap', icon: admin ? ShieldOff : Shield,
                    onSelect: () => act.mutate({ run: () => setUserRole(u.id, admin ? 'user' : 'admin'), done: 'Rol güncellendi' }) },
                  { label: 'Oturumlarını kapat', icon: LogOut, disabled: !u.active_sessions,
                    onSelect: () => act.mutate({ run: () => revokeUserSessions(u.id), done: 'Oturumlar kapatıldı' }) },
                  'divider',
                  { label: 'Sil', icon: Trash2, danger: true, onSelect: () => askDelete(u) },
                ]}
                trigger={({ open, toggle, ref }) => (
                  <button ref={ref} type="button" onClick={toggle} aria-haspopup="menu" aria-expanded={open} aria-label={`${u.username} işlemleri`} className="row-more">
                    <MoreHorizontal size={17} />
                  </button>
                )}
              />
            </div>
          )
        })}
      </Section>
      {presetUser && <ImagePresetsDialog user={presetUser} onClose={() => setPresetUser(null)} />}
    </>
  )
}

function CreateUser({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient()
  const [form, setForm] = useState({ username: '', password: '', role: 'user', can_generate_images: true })
  const create = useMutation({
    mutationFn: () => createUser({ ...form, username: form.username.trim() }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'users'] })
      toast('Kullanıcı oluşturuldu', 'success')
      onClose()
    },
  })
  return (
    <form onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
      <Section title="Yeni kullanıcı">
        <Row label={<label htmlFor="nu-name">Kullanıcı adı</label>}>
          <input id="nu-name" autoFocus required autoComplete="off" value={form.username} className="pm-input text-sm sm:w-64"
            onChange={(e) => setForm({ ...form, username: e.target.value })} />
        </Row>
        <Row label={<label htmlFor="nu-pass">Şifre</label>} desc="En az 8 karakter">
          <input id="nu-pass" type="password" required minLength={8} autoComplete="new-password" value={form.password} className="pm-input text-sm sm:w-64"
            onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </Row>
        <Row label="Yönetici" desc="Kullanıcıları, modelleri ve sunucu ayarlarını yönetebilir">
          <Toggle label="Yönetici" checked={form.role === 'admin'} onChange={(v) => setForm({ ...form, role: v ? 'admin' : 'user' })} />
        </Row>
        <Row label="Görsel ve video izni">
          <Toggle label="Görsel ve video izni" checked={form.can_generate_images} onChange={(v) => setForm({ ...form, can_generate_images: v })} />
        </Row>
        {create.isError && <div className="py-2"><Notice tone="error">{errorText(create.error, 'Kullanıcı oluşturulamadı')}</Notice></div>}
        <div className="kit-row flex justify-end gap-2 py-3">
          <button type="button" onClick={onClose} className="pm-btn-ghost px-3.5 py-1.5 text-[13px]">Vazgeç</button>
          <button type="submit" disabled={create.isPending} className="pm-btn-primary px-4 py-1.5 text-[13px]">Oluştur</button>
        </div>
      </Section>
    </form>
  )
}
