import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { AdminUser } from '../../api/admin'
import { effectivePresets, getImagePresetCatalog, setUserImagePresets } from '../../api/adminImages'
import { toast } from '../../components/ui/Feedback'

export default function ImagePresetsDialog({ user, onClose }: { user: AdminUser; onClose: () => void }) {
  const qc = useQueryClient()
  const catalogQ = useQuery({ queryKey: ['admin', 'image-presets'], queryFn: getImagePresetCatalog })
  const [checked, setChecked] = useState<Set<string>>(new Set(effectivePresets(user)))
  const save = useMutation({
    mutationFn: (presets: string[] | null) => setUserImagePresets(user.id, presets),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'users'] })
      toast('Görsel modelleri güncellendi', 'success')
      onClose()
    },
    onError: (err: any) => {
      toast(err?.response?.data?.detail || 'Görsel modelleri kaydedilemedi', 'error')
    },
  })
  const toggle = (key: string) =>
    setChecked((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ background: 'var(--scrim)' }}
      onClick={onClose}
    >
      <div
        className="pm-card w-full max-w-md p-5 anim-fade-up"
        style={{ boxShadow: 'var(--shadow-xl)' }}
        onClick={(e) => e.stopPropagation()}
      >
        <h2 className="text-base font-semibold mb-1" style={{ color: 'var(--text)' }}>
          Görsel ve video modelleri — {user.username}
        </h2>
        <p className="text-xs mb-4" style={{ color: 'var(--text-3)' }}>
          Bu kullanıcının hangi görsel ve video modellerini kullanabileceğini belirler. Hassas modeller varsayılan olarak kapalıdır.
        </p>
        {catalogQ.isLoading && (
          <div className="text-sm" style={{ color: 'var(--text-3)' }}>
            Yükleniyor…
          </div>
        )}
        <div className="flex flex-col gap-2 mb-4">
          {(catalogQ.data ?? []).map((p) => (
            <label
              key={p.key}
              className="flex items-center gap-2 text-sm cursor-pointer"
              style={{ color: 'var(--text)' }}
            >
              <input type="checkbox" checked={checked.has(p.key)} onChange={() => toggle(p.key)} />
              <span>{p.label}</span>
              {p.sensitive && (
                <span
                  className="text-[10px] px-1.5 py-0.5 rounded-full"
                  style={{
                    background: 'color-mix(in srgb, var(--error) 15%, transparent)',
                    color: 'var(--error)',
                  }}
                >
                  hassas
                </span>
              )}
            </label>
          ))}
        </div>
        {save.isError && (
          <div className="text-xs mb-2" style={{ color: 'var(--error)' }}>
            Kaydedilemedi.
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            className="pm-btn-ghost text-xs px-3 py-1.5"
            disabled={save.isPending}
            onClick={() => save.mutate(null)}
          >
            Varsayılana dön
          </button>
          <div className="flex gap-2">
            <button type="button" className="pm-btn-ghost text-xs px-3 py-1.5" onClick={onClose}>
              İptal
            </button>
            <button
              type="button"
              className="pm-btn-primary text-xs px-3.5 py-1.5"
              disabled={save.isPending}
              onClick={() => save.mutate([...checked])}
            >
              Kaydet
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
