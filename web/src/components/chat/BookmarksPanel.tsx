import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bookmark, Copy, Check, Search, X, ArrowUpRight, Trash2 } from 'lucide-react'
import { listBookmarks, toggleBookmark, type BookmarkItem } from '../../api/chats'
import { toast } from '../ui/Feedback'

export default function BookmarksPanel({ onNavigate }: { onNavigate?: () => void }) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [search, setSearch] = useState('')
  const [copiedId, setCopiedId] = useState<number | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['bookmarks'],
    queryFn: () => listBookmarks().then((r) => r.data.bookmarks),
  })
  const bookmarks = data ?? []

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return bookmarks
    return bookmarks.filter(
      (b) =>
        b.content.toLowerCase().includes(q) ||
        b.chat_title.toLowerCase().includes(q),
    )
  }, [bookmarks, search])

  const removeMut = useMutation({
    mutationFn: (b: BookmarkItem) => toggleBookmark(b.chat_id, b.message_id, false),
    onSuccess: (_, b) => {
      qc.invalidateQueries({ queryKey: ['bookmarks'] })
      qc.invalidateQueries({ queryKey: ['chat', b.chat_id] })
      toast('Yer imi kaldırıldı', 'info', 2000)
    },
  })

  const copy = async (b: BookmarkItem) => {
    try {
      await navigator.clipboard.writeText(b.content)
      setCopiedId(b.message_id)
      setTimeout(() => setCopiedId(null), 1500)
    } catch {}
  }

  return (
    <div className="p-4 flex flex-col gap-3">
      <div
        className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg"
        style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
      >
        <Search size={13} style={{ color: 'var(--text-3)' }} />
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Yer imlerinde ara…"
          className="flex-1 bg-transparent text-xs outline-none"
          style={{ color: 'var(--text)' }}
        />
        {search && (
          <button
            type="button"
            onClick={() => setSearch('')}
            style={{ color: 'var(--text-3)', background: 'none', border: 'none', cursor: 'pointer' }}
          >
            <X size={12} />
          </button>
        )}
      </div>

      {isLoading && (
        <p className="text-xs text-center py-4" style={{ color: 'var(--text-3)' }}>
          Yükleniyor…
        </p>
      )}

      {!isLoading && filtered.length === 0 && (
        <div className="text-center py-6 space-y-1.5">
          <Bookmark size={20} className="mx-auto opacity-50" style={{ color: 'var(--text-3)' }} />
          <p className="text-xs m-0" style={{ color: 'var(--text-3)' }}>
            {bookmarks.length === 0
              ? 'Henüz yer imi eklenmiş mesaj yok. Önemli yanıtları yıldızlayarak burada toplayabilirsin.'
              : 'Eşleşen yer imi bulunamadı.'}
          </p>
        </div>
      )}

      <div className="space-y-2">
        {filtered.map((b) => (
          <div
            key={b.message_id}
            className="group p-2.5 rounded-lg transition-colors hover:border-[var(--border-strong)]"
            style={{ background: 'var(--surface-2)', border: '1px solid var(--border-2)' }}
          >
            <div className="flex items-center justify-between gap-2 mb-1">
              <button
                type="button"
                onClick={() => {
                  navigate(`/chat/${b.chat_id}?msg=${b.message_id}`)
                  onNavigate?.()
                }}
                className="flex items-center gap-1 text-[11px] font-semibold truncate text-left hover:underline"
                style={{ background: 'none', border: 'none', color: 'var(--accent)', cursor: 'pointer', padding: 0 }}
              >
                <span className="truncate">{b.chat_title}</span>
                <ArrowUpRight size={11} className="shrink-0" />
              </button>
              <div className="flex items-center gap-0.5 shrink-0">
                <button
                  type="button"
                  onClick={() => copy(b)}
                  className="p-1 rounded hover:bg-[var(--surface-3)]"
                  style={{ background: 'none', border: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
                  title="Kopyala"
                >
                  {copiedId === b.message_id ? <Check size={12} style={{ color: 'var(--success)' }} /> : <Copy size={12} />}
                </button>
                <button
                  type="button"
                  onClick={() => removeMut.mutate(b)}
                  className="p-1 rounded hover:bg-[var(--surface-3)]"
                  style={{ background: 'none', border: 'none', color: 'var(--error)', cursor: 'pointer' }}
                  title="Yer imini kaldır"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            </div>
            <p
              onClick={() => {
                navigate(`/chat/${b.chat_id}?msg=${b.message_id}`)
                onNavigate?.()
              }}
              className="text-xs line-clamp-3 m-0 leading-relaxed cursor-pointer"
              style={{ color: 'var(--text-2)' }}
            >
              {b.content}
            </p>
            <div className="flex items-center gap-2 mt-1.5 text-[10px] font-mono" style={{ color: 'var(--text-3)' }}>
              <span>{b.role === 'user' ? 'Sen' : (b.model || 'Asistan')}</span>
              {b.ts && <span>· {new Date(b.ts).toLocaleDateString('tr-TR')}</span>}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
