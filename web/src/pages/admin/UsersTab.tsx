import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Unlock,
  Shield,
  ShieldOff,
  Trash2,
  LogOut,
  Image as ImageIcon,
  ImageOff,
  Flame,
  Snowflake,
  Boxes,
  UserPlus,
  X,
} from 'lucide-react'
import { api } from '../../api/client'
import ImagePresetsDialog from './ImagePresetsDialog'
import { confirmDialog, toast } from '../../components/ui/Feedback'

export default function UsersTab() {
  const qc = useQueryClient()
  const [presetUser, setPresetUser] = useState<any | null>(null)
  const [creating, setCreating] = useState(false)
  const [newUsername, setNewUsername] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [newRole, setNewRole] = useState<'user' | 'admin'>('user')
  const [newCanImages, setNewCanImages] = useState(false)
  const [createErr, setCreateErr] = useState('')

  const { data, isLoading } = useQuery({
    queryKey: ['admin', 'users'],
    queryFn: () => api.get('/api/v2/admin/users').then((r) => r.data),
  })

  const createUser = useMutation({
    mutationFn: (body: { username: string; password: string; role: string; can_generate_images: boolean }) =>
      api.post('/api/v2/admin/users', body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'users'] })
      toast('Kullanıcı oluşturuldu', 'success')
      setCreating(false)
      setNewUsername('')
      setNewPassword('')
      setNewRole('user')
      setNewCanImages(false)
      setCreateErr('')
    },
    onError: (err: any) => {
      const msg = err?.response?.data?.detail || 'Kullanıcı oluşturulamadı'
      setCreateErr(msg)
      toast(msg, 'error')
    },
  })

  const unlock = useMutation({
    mutationFn: (id: number) => api.post(`/api/v2/admin/users/${id}/unlock`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'users'] })
      toast('Kullanıcı kilidi açıldı', 'success')
    },
    onError: (err: any) => toast(err?.response?.data?.detail || 'Kilit açılamadı', 'error'),
  })

  const setRole = useMutation({
    mutationFn: ({ id, role }: { id: number; role: string }) =>
      api.patch(`/api/v2/admin/users/${id}/role`, { role }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'users'] })
      toast('Kullanıcı rolü güncellendi', 'success')
    },
    onError: (err: any) => toast(err?.response?.data?.detail || 'Rol güncellenemedi', 'error'),
  })

  const setImagePerms = useMutation({
    mutationFn: ({ id, ...body }: { id: number; can_generate_images?: boolean; can_nsfw_images?: boolean }) =>
      api.patch(`/api/v2/admin/users/${id}/image-perms`, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'users'] })
      toast('Görsel izinleri güncellendi', 'success')
    },
    onError: (err: any) => toast(err?.response?.data?.detail || 'İzin güncellenemedi', 'error'),
  })

  const revokeSessions = useMutation({
    mutationFn: (id: number) => api.delete(`/api/v2/admin/users/${id}/sessions`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'users'] })
      toast('Kullanıcı oturumları kapatıldı', 'info')
    },
    onError: (err: any) => toast(err?.response?.data?.detail || 'Oturumlar kapatılamadı', 'error'),
  })

  const deleteUser = useMutation({
    mutationFn: (id: number) => api.delete(`/api/v2/admin/users/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'users'] })
      toast('Kullanıcı silindi', 'info')
    },
    onError: (err: any) => toast(err?.response?.data?.detail || 'Kullanıcı silinemedi', 'error'),
  })

  const submitCreate = (e: React.FormEvent) => {
    e.preventDefault()
    setCreateErr('')
    if (!newUsername.trim() || newPassword.length < 8) {
      setCreateErr('Kullanıcı adı ve en az 8 karakterli şifre gerekli.')
      return
    }
    createUser.mutate({
      username: newUsername.trim(),
      password: newPassword,
      role: newRole,
      can_generate_images: newCanImages,
    })
  }

  const handleDelete = async (u: any) => {
    const ok = await confirmDialog({
      title: 'Kullanıcıyı sil',
      message: `"${u.username}" kullanıcısı ve tüm verileri kalıcı olarak silinsin mi?`,
      confirmText: 'Sil',
      danger: true,
    })
    if (ok) deleteUser.mutate(u.id)
  }

  if (isLoading) return <Spinner />

  const users: any[] = data?.users ?? []

  return (
    <div className="anim-fade-up">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <div>
          <h1 className="text-lg font-semibold m-0" style={{ color: 'var(--text)' }}>
            Kullanıcılar
          </h1>
        </div>
        <button
          type="button"
          onClick={() => {
            setCreating((v) => !v)
            setCreateErr('')
          }}
          className="pm-btn-primary px-4 py-2 text-sm"
        >
          {creating ? <X size={15} /> : <UserPlus size={15} />}
          <span>{creating ? 'Kapat' : 'Yeni Kullanıcı'}</span>
        </button>
      </div>

      {creating && (
        <form onSubmit={submitCreate} className="pm-card p-4 mb-5 anim-fade-up">
          <div className="flex items-center justify-between mb-3">
            <div className="text-sm font-semibold" style={{ color: 'var(--text)' }}>
              Yeni Kullanıcı Oluştur
            </div>
            <span className="pm-kicker">DAVETLİ HESAP</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-3">
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-3)' }}>
                Kullanıcı adı
              </label>
              <input
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                placeholder="örn. ahmet"
                autoComplete="off"
                required
                className="pm-input text-sm"
              />
            </div>
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-3)' }}>
                Şifre (min 8 karakter)
              </label>
              <input
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="••••••••"
                autoComplete="new-password"
                minLength={8}
                required
                className="pm-input text-sm"
              />
            </div>
            <div>
              <label className="block text-xs mb-1" style={{ color: 'var(--text-3)' }}>
                Rol
              </label>
              <select
                value={newRole}
                onChange={(e) => setNewRole(e.target.value as 'user' | 'admin')}
                className="pm-input text-sm"
              >
                <option value="user">Kullanıcı</option>
                <option value="admin">Admin</option>
              </select>
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: 'var(--text-2)' }}>
              <input
                type="checkbox"
                checked={newCanImages}
                onChange={(e) => setNewCanImages(e.target.checked)}
              />
              Görsel üretim izni (ComfyUI)
            </label>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setCreating(false)}
                className="pm-btn-ghost px-3.5 py-1.5 text-xs"
              >
                İptal
              </button>
              <button
                type="submit"
                disabled={createUser.isPending}
                className="pm-btn-primary px-4 py-1.5 text-xs"
              >
                {createUser.isPending ? 'Oluşturuluyor…' : 'Kullanıcı Oluştur'}
              </button>
            </div>
          </div>
          {createErr && (
            <p className="text-xs mt-2 mb-0" style={{ color: 'var(--error)' }}>
              {createErr}
            </p>
          )}
        </form>
      )}

      <div className="pm-card overflow-x-auto">
        <table className="w-full text-sm" style={{ minWidth: 640, borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ background: 'var(--surface-2)', borderBottom: '1px solid var(--border)' }}>
              {['Kullanıcı', 'Rol', 'Oturumlar', 'Son giriş', 'Durum', 'İşlemler'].map((h) => (
                <th
                  key={h}
                  className="text-left px-4 py-3 text-xs font-semibold uppercase tracking-wider"
                  style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {users.map((u, i) => (
              <tr
                key={u.id}
                style={{
                  borderTop: i > 0 ? '1px solid var(--border)' : undefined,
                  background: 'var(--surface)',
                }}
              >
                <td className="px-4 py-3 font-medium" style={{ color: 'var(--text)' }}>
                  {u.username}
                  {u.role !== 'admin' && u.can_generate_images && (
                    <div className="flex gap-1 flex-wrap mt-1">
                      {(u.effective_image_presets ?? []).map((k: string) => (
                        <span
                          key={k}
                          className="text-[10px] px-1.5 py-0.5 rounded-full font-normal"
                          style={{
                            background: 'var(--surface-2)',
                            color: 'var(--text-3)',
                            fontFamily: 'var(--font-mono)',
                          }}
                        >
                          {k}
                        </span>
                      ))}
                      {(u.effective_image_presets ?? []).length === 0 && (
                        <span className="text-[10px] font-normal" style={{ color: 'var(--error)' }}>
                          model yok
                        </span>
                      )}
                    </div>
                  )}
                </td>
                <td className="px-4 py-3">
                  <RoleBadge role={u.role} />
                </td>
                <td className="px-4 py-3 tabular-nums" style={{ color: 'var(--text-2)', fontFamily: 'var(--font-mono)' }}>
                  {u.active_sessions}
                </td>
                <td className="px-4 py-3 text-xs tabular-nums" style={{ color: 'var(--text-3)', fontFamily: 'var(--font-mono)' }}>
                  {u.last_login_at ? new Date(u.last_login_at).toLocaleDateString('tr') : '—'}
                </td>
                <td className="px-4 py-3">
                  {u.locked_until && new Date(u.locked_until) > new Date() ? (
                    <span
                      className="text-xs px-2 py-0.5 rounded-full"
                      style={{
                        background: 'color-mix(in srgb, var(--error) 15%, transparent)',
                        color: 'var(--error)',
                      }}
                    >
                      Kilitli
                    </span>
                  ) : (
                    <span
                      className="text-xs px-2 py-0.5 rounded-full"
                      style={{
                        background: 'color-mix(in srgb, var(--success) 15%, transparent)',
                        color: 'var(--success)',
                      }}
                    >
                      Aktif
                    </span>
                  )}
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-1">
                    {u.locked_until && new Date(u.locked_until) > new Date() ? (
                      <ActionBtn icon={<Unlock size={14} />} title="Kilidi Aç" onClick={() => unlock.mutate(u.id)} />
                    ) : null}
                    {u.role === 'admin' ? (
                      <ActionBtn
                        icon={<ShieldOff size={14} />}
                        title="Admin'den Al"
                        onClick={() => setRole.mutate({ id: u.id, role: 'user' })}
                      />
                    ) : (
                      <ActionBtn
                        icon={<Shield size={14} />}
                        title="Admin Yap"
                        onClick={() => setRole.mutate({ id: u.id, role: 'admin' })}
                      />
                    )}
                    {u.role !== 'admin' && (
                      <>
                        <ActionBtn
                          icon={u.can_generate_images ? <ImageIcon size={14} /> : <ImageOff size={14} />}
                          title={u.can_generate_images ? 'Görsel üretim: açık (kapat)' : 'Görsel üretim: kapalı (aç)'}
                          onClick={() => setImagePerms.mutate({ id: u.id, can_generate_images: !u.can_generate_images })}
                        />
                        <ActionBtn
                          icon={u.can_nsfw_images ? <Flame size={14} /> : <Snowflake size={14} />}
                          title={
                            u.can_nsfw_images
                              ? 'Yetişkin içerik: açık (kapat)'
                              : 'Yetişkin içerik: kapalı (aç)'
                          }
                          onClick={() => setImagePerms.mutate({ id: u.id, can_nsfw_images: !u.can_nsfw_images })}
                        />
                        <ActionBtn
                          icon={<Boxes size={14} />}
                          title="Görsel modelleri"
                          onClick={() => setPresetUser(u)}
                        />
                      </>
                    )}
                    <ActionBtn
                      icon={<LogOut size={14} />}
                      title="Oturumları Kapat"
                      onClick={() => revokeSessions.mutate(u.id)}
                    />
                    <ActionBtn icon={<Trash2 size={14} />} title="Sil" danger onClick={() => handleDelete(u)} />
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {presetUser && <ImagePresetsDialog user={presetUser} onClose={() => setPresetUser(null)} />}
    </div>
  )
}

function RoleBadge({ role }: { role: string }) {
  return (
    <span
      className="text-xs px-2 py-0.5 rounded-full font-medium"
      style={{
        background: role === 'admin' ? 'color-mix(in srgb, var(--accent) 15%, transparent)' : 'var(--surface-2)',
        color: role === 'admin' ? 'var(--accent)' : 'var(--text-2)',
        fontFamily: 'var(--font-mono)',
      }}
    >
      {role === 'admin' ? 'Admin' : 'Kullanıcı'}
    </span>
  )
}

function ActionBtn({
  icon,
  title,
  onClick,
  danger,
}: {
  icon: React.ReactNode
  title: string
  onClick: () => void
  danger?: boolean
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      className="p-1.5 rounded-lg transition-colors hover:bg-[var(--surface-2)] cursor-pointer"
      style={{ color: danger ? 'var(--error)' : 'var(--text-3)', border: 'none', background: 'transparent' }}
    >
      {icon}
    </button>
  )
}

function Spinner() {
  return (
    <div className="flex items-center justify-center h-32" style={{ color: 'var(--text-3)' }}>
      Yükleniyor…
    </div>
  )
}
