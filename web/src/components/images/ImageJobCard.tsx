import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, X } from 'lucide-react'
import { cancelJob, fetchImageBlob, getJob, isTerminal, stageLabel, type ImageJob } from '../../api/images'
import { toast } from '../ui/Feedback'

/** Is dosyasini object URL olarak getirir; `failed` = indirme basarisiz. */
export function useJobFile(id: string | null, thumb = false): { url: string | null; failed: boolean } {
  const [url, setUrl] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    setUrl(null)
    setFailed(false)
    if (!id) return
    let alive = true
    let made: string | null = null
    const ctrl = new AbortController()
    fetchImageBlob(id, thumb, ctrl.signal)
      .then((b) => {
        if (!alive) return
        made = URL.createObjectURL(b)
        setUrl(made)
      })
      .catch(() => {
        if (alive) setFailed(true)
      })
    return () => {
      alive = false
      ctrl.abort()
      if (made) URL.revokeObjectURL(made)
    }
  }, [id, thumb])
  return { url, failed }
}

export const useImageObjectUrl = (id: string | null, thumb = false): string | null => useJobFile(id, thumb).url

/** Biten video: MP4 inene kadar kapak karesi, sonra oynatici. */
export function JobVideo({ job, url, failed, className }: {
  job: ImageJob
  url: string | null
  failed: boolean
  className: string
}) {
  const poster = useImageObjectUrl(job.id, true)
  if (url) {
    return (
      <video
        src={url}
        poster={poster ?? undefined}
        controls
        playsInline
        loop
        aria-label={job.title || 'Video'}
        className={className}
      />
    )
  }
  return (
    <div
      className="relative flex w-full items-center justify-center overflow-hidden"
      style={{
        aspectRatio: job.width && job.height ? `${job.width} / ${job.height}` : '16 / 9',
        maxHeight: '55dvh',
        background: 'var(--surface-3)',
      }}
    >
      {poster && <img src={poster} alt="" className="absolute inset-0 h-full w-full object-contain" />}
      <span
        role="status"
        className="relative rounded-md px-2 py-1 text-xs"
        style={{
          background: 'color-mix(in srgb, var(--bg) 82%, transparent)',
          color: failed ? 'var(--error)' : 'var(--text-2)',
        }}
      >
        {failed ? 'Video yüklenemedi.' : 'Video yükleniyor…'}
      </span>
    </div>
  )
}

export default function ImageJobCard({
  jobId,
  onDone,
  onDismiss,
}: {
  jobId: string
  onDone?: (job: ImageJob) => void
  onDismiss?: () => void
}) {
  const { data: job, isError, error } = useQuery({
    queryKey: ['image-job', jobId],
    queryFn: () => getJob(jobId),
    retry: false,
    refetchInterval: (q) =>
      (q.state.status === 'error' && !q.state.data) || (q.state.data && isTerminal(q.state.data.status))
        ? false
        : 1500,
  })
  const { url, failed } = useJobFile(job?.status === 'done' ? jobId : null)
  const isVideo = job?.mode === 'video'
  const noun = isVideo ? 'Video' : 'Görsel'

  useEffect(() => {
    if (job?.status === 'done') onDone?.(job)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.status])

  const box = 'pm-card w-full max-w-md overflow-hidden text-sm'
  const style = { background: 'var(--surface-2)', color: 'var(--text-2)' }

  const dismissBtn = onDismiss && (
    <button
      type="button"
      onClick={onDismiss}
      title="Kapat"
      className="shrink-0 rounded p-1 hover:bg-[var(--surface-3)] cursor-pointer"
      style={{ border: 'none', background: 'transparent', color: 'var(--text-3)' }}
    >
      <X size={14} />
    </button>
  )

  const handleCancel = async () => {
    try {
      await cancelJob(jobId)
      toast(`${noun} işi iptal edildi`, 'info')
    } catch {
      toast('İptal isteği gönderilemedi', 'error')
    }
  }

  // 404: gorsel silinmis. Onbellekteki eski veri yerine bunu goster.
  if ((error as { response?: { status?: number } } | null)?.response?.status === 404) {
    return (
      <div className={`${box} flex items-start justify-between gap-2 p-3`} style={style}>
        <span>{job ? `Bu ${isVideo ? 'video' : 'görsel'} silindi.` : 'Bu içerik silindi.'}</span>
        {dismissBtn}
      </div>
    )
  }
  if (!job && isError) {
    return (
      <div className={`${box} flex items-start justify-between gap-2 p-3`} style={style}>
        <span>Üretim bilgisi alınamadı.</span>
        {dismissBtn}
      </div>
    )
  }
  if (!job) {
    return (
      <div className={`${box} p-3`} style={style}>
        Yükleniyor…
      </div>
    )
  }

  if (job.status === 'error' || job.status === 'cancelled') {
    return (
      <div className={`${box} flex items-start justify-between gap-2 p-3`} style={{ ...style, color: 'var(--error)' }}>
        <span>
          {job.status === 'cancelled'
            ? `${noun} üretimi iptal edildi.`
            : `${noun} üretilemedi: ${job.error ?? ''}`}
        </span>
        {dismissBtn}
      </div>
    )
  }

  if (job.status !== 'done') {
    const pct = job.progress != null ? Math.round(job.progress * 100) : null
    return (
      <div className={`${box} flex flex-col gap-2 p-3`} style={style}>
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <span
              className="text-[10.5px] uppercase tracking-wider"
              style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-3)' }}
            >
              #{jobId.slice(0, 6)}
            </span>
            <span className="truncate font-medium tabular-nums" style={{ color: 'var(--text)' }}>
              {stageLabel(job)}
              {pct != null ? ` · %${pct}` : '…'}
            </span>
          </div>
          <button
            type="button"
            onClick={handleCancel}
            title="İptal"
            aria-label="İptal"
            className="rounded p-1 hover:bg-[var(--surface-3)] cursor-pointer"
            style={{ border: 'none', background: 'transparent', color: 'var(--text-3)' }}
          >
            <X size={14} />
          </button>
        </div>
        <div className="h-1.5 w-full overflow-hidden rounded-full" style={{ background: 'var(--surface-3)' }}>
          <div
            className="h-full transition-all duration-300"
            style={{ width: `${pct ?? 8}%`, background: 'var(--grad)' }}
          />
        </div>
        <span className="line-clamp-2 text-xs" style={{ color: 'var(--text-3)' }}>
          {job.user_prompt}
        </span>
      </div>
    )
  }

  return (
    <div className={box} style={style}>
      {isVideo ? (
        <div className="flex w-full justify-center" style={{ background: 'var(--bg-subtle)' }}>
          <JobVideo job={job} url={url} failed={failed} className="block max-h-[65vh] w-auto max-w-full" />
        </div>
      ) : url ? (
        <div
          className="flex w-full items-center justify-center overflow-hidden"
          style={{ background: 'var(--bg-subtle)' }}
        >
          <img
            src={url}
            alt={job.title ?? ''}
            className="block max-h-[65vh] w-auto max-w-full object-contain cursor-zoom-in"
            onClick={() => window.open(url, '_blank')}
          />
        </div>
      ) : (
        <div
          className="w-full animate-pulse"
          style={{
            aspectRatio: job.width && job.height ? `${job.width} / ${job.height}` : '1 / 1',
            maxHeight: '65vh',
            background: 'var(--surface-3)',
          }}
        />
      )}
      <div className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
        <span className="truncate tabular-nums" style={{ fontFamily: 'var(--font-mono)' }}>
          {job.title || noun} · {job.preset}
          {isVideo && job.duration_s ? ` · ${job.duration_s} sn` : ''} · seed {job.seed}
        </span>
        {url && (
          <a
            href={url}
            download={`${job.id}.${isVideo ? 'mp4' : 'png'}`}
            title="İndir"
            aria-label="İndir"
            className="rounded p-1 hover:bg-[var(--surface-3)]"
            style={{ color: 'var(--text-2)' }}
          >
            <Download size={14} />
          </a>
        )}
      </div>
    </div>
  )
}
