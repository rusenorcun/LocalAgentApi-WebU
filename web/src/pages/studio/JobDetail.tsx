import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { Clapperboard, Columns2, Pencil, RefreshCw, Shuffle, Trash2, X } from 'lucide-react'
import { QUALITY_LABELS, type ImageJob } from '../../api/images'
import { JobVideo, useJobFile } from '../../components/images/ImageJobCard'
import { BeforeAfter, useSourceUrl } from '../../components/images/EditSources'
import { confirmDialog } from '../../components/ui/Feedback'
import { lockBodyScroll } from '../../lib/scrollLock'

export default function JobDetail({
  job,
  onClose,
  onRerun,
  onEdit,
  onVideo,
  onDelete,
  canRerun,
  canEdit,
  canVideo,
  deleting,
}: {
  job: ImageJob
  onClose: () => void
  onRerun: (sameSeed: boolean) => void
  onEdit: () => void
  onVideo: () => void
  onDelete: () => void
  canRerun: boolean
  /** Bu gorsel duzenleme / video kaynagi olabilir mi (kip kurulu ve izinli) */
  canEdit: boolean
  canVideo: boolean
  deleting: boolean
}) {
  const { url, failed } = useJobFile(job.id)
  const isVideo = job.mode === 'video'
  const noun = isVideo ? 'Video' : 'Görsel'
  const isEdit = job.mode === 'edit' && (job.sources?.length ?? 0) > 0
  const [compare, setCompare] = useState(isEdit)
  const beforeUrl = useSourceUrl(isEdit && compare ? job.sources![0] : null)
  const btn = 'pm-btn-ghost px-3 py-1.5 text-xs'

  useEffect(() => {
    const release = lockBodyScroll()
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      release()
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [onClose])

  const handleDelete = async () => {
    const ok = await confirmDialog({
      title: isVideo ? 'Videoyu sil' : 'Görseli sil',
      message: isVideo ? 'Bu video kalıcı olarak silinsin mi?' : 'Bu görsel kalıcı olarak silinsin mi?',
      confirmText: 'Sil',
      danger: true,
    })
    if (ok) onDelete()
  }

  return createPortal(
    <div
      className="fixed inset-0 z-[130] flex items-center justify-center p-2 sm:p-4 lg:p-6"
      style={{ background: 'var(--scrim)', backdropFilter: 'blur(4px)' }}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        className="pm-card flex max-h-[92dvh] w-full max-w-6xl flex-col gap-3 sm:gap-4 overflow-y-auto p-3 sm:p-4 lg:flex-row lg:overflow-hidden"
        style={{ boxShadow: 'var(--shadow-xl)' }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2 shrink-0 lg:hidden">
          <strong className="truncate text-sm" style={{ color: 'var(--text)' }}>
            {job.title || noun}
          </strong>
          <button
            type="button"
            onClick={onClose}
            title="Kapat"
            aria-label="Kapat"
            className="p-1.5 rounded-lg hover:bg-[var(--surface-2)] shrink-0"
            style={{ border: 'none', background: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
          >
            <X size={18} />
          </button>
        </div>
        <div
          className="flex shrink-0 items-center justify-center overflow-hidden rounded-xl p-2 lg:min-h-0 lg:flex-1 lg:shrink"
          style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border-subtle)' }}
        >
          {isVideo ? (
            <JobVideo
              job={job}
              url={url}
              failed={failed}
              className="block max-h-[55dvh] sm:max-h-[62dvh] lg:max-h-[calc(92dvh-3.5rem)] max-w-full w-auto h-auto rounded-lg"
            />
          ) : url && compare && beforeUrl ? (
            <BeforeAfter before={beforeUrl} after={url} />
          ) : url ? (
            <img
              src={url}
              alt={job.title ?? ''}
              onClick={() => window.open(url, '_blank')}
              title="Yeni sekmede tam boyutta aç"
              className="block max-h-[55dvh] sm:max-h-[62dvh] lg:max-h-[calc(92dvh-3.5rem)] max-w-full w-auto h-auto rounded-lg object-contain cursor-zoom-in"
            />
          ) : (
            <div
              className="w-full max-w-md animate-pulse rounded-lg"
              style={{
                aspectRatio: job.width && job.height ? `${job.width} / ${job.height}` : '1 / 1',
                maxHeight: '55dvh',
                background: 'var(--surface-2)',
              }}
            />
          )}
        </div>
        <div
          className="flex w-full min-w-0 shrink-0 flex-col gap-3 text-sm lg:w-80 lg:max-h-[calc(92dvh-2rem)] lg:overflow-y-auto lg:pr-1"
          style={{ color: 'var(--text-2)' }}
        >
          <div className="hidden lg:flex items-center justify-between gap-2">
            <strong className="truncate" style={{ color: 'var(--text)' }}>{job.title || noun}</strong>
            <button
              type="button"
              onClick={onClose}
              title="Kapat"
              aria-label="Kapat"
              className="p-1 rounded hover:bg-[var(--surface-2)] shrink-0"
              style={{ border: 'none', background: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
            >
              <X size={16} />
            </button>
          </div>
          <div className="text-xs" style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-3)' }}>
            {isEdit ? 'düzenleme · ' : ''}{isVideo ? 'video · ' : ''}{job.preset} · {QUALITY_LABELS[job.quality]} · {job.width}×{job.height}
            {isVideo && job.duration_s ? ` · ${job.duration_s} sn` : ''} · seed {job.seed}
          </div>
          {isEdit && (
            <button
              type="button"
              className="pm-btn-ghost self-start px-3 py-1.5 text-xs"
              onClick={() => setCompare((v) => !v)}
              title="Kaynak görselle karşılaştır"
            >
              <Columns2 size={14} /> {compare ? 'Yalnız sonucu göster' : 'Önce / sonra'}
            </button>
          )}
          {isEdit && compare && url && !beforeUrl && (
            <span className="text-xs" style={{ color: 'var(--text-3)' }}>
              Kaynak görsel yükleniyor ya da artık yok (yüklemeler 24 saat saklanır).
            </span>
          )}
          <section>
            <div className="text-xs font-medium mb-1" style={{ color: 'var(--text-3)' }}>{isEdit ? 'Talimat' : 'İstek'}</div>
            <p className="whitespace-pre-wrap break-words m-0">{job.user_prompt}</p>
          </section>
          {job.final_prompt && (
            <section>
              <div className="text-xs font-medium mb-1" style={{ color: 'var(--text-3)' }}>Modele giden istem</div>
              <p className="whitespace-pre-wrap break-words m-0">{job.final_prompt}</p>
            </section>
          )}
          {job.negative_prompt && (
            <section>
              <div className="text-xs font-medium mb-1" style={{ color: 'var(--text-3)' }}>Negatif</div>
              <p className="whitespace-pre-wrap break-words m-0">{job.negative_prompt}</p>
            </section>
          )}
          <div className="mt-auto pt-2 flex flex-wrap gap-2">
            {!isVideo && canEdit && (
              <button type="button" className={btn} onClick={onEdit}><Pencil size={14} /> Düzenle</button>
            )}
            {!isVideo && canVideo && (
              <button type="button" className={btn} onClick={onVideo}><Clapperboard size={14} /> Videoya dönüştür</button>
            )}
            <button type="button" className={btn} disabled={!canRerun} onClick={() => onRerun(true)}>
              <RefreshCw size={14} /> Tekrar üret
            </button>
            <button type="button" className={btn} disabled={!canRerun} onClick={() => onRerun(false)}>
              <Shuffle size={14} /> Varyasyon
            </button>
            {url && (
              <a className={btn} href={url} download={`${job.id}.${isVideo ? 'mp4' : 'png'}`}>
                İndir
              </a>
            )}
            <button
              type="button"
              className={btn}
              style={{ color: 'var(--error)' }}
              disabled={deleting}
              onClick={handleDelete}
            >
              <Trash2 size={14} /> Sil
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  )
}
