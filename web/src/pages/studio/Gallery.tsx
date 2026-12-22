import { Play } from 'lucide-react'
import type { ImageJob } from '../../api/images'
import { useImageObjectUrl } from '../../components/images/ImageJobCard'
import { Empty } from '../../components/ui/kit'

export default function Gallery({ jobs, onOpen }: { jobs: ImageJob[]; onOpen: (job: ImageJob) => void }) {
  if (jobs.length === 0) return <Empty>Henüz görsel ya da video yok. Ürettiklerin burada görünür.</Empty>
  return (
    <div className="columns-2 gap-3 sm:columns-3 xl:columns-4">
      {jobs.map((job) => <Thumb key={job.id} job={job} onClick={() => onOpen(job)} />)}
    </div>
  )
}

function Thumb({ job, onClick }: { job: ImageJob; onClick: () => void }) {
  const url = useImageObjectUrl(job.id, true)
  const label = job.aspect || (job.width && job.height ? `${job.width}×${job.height}` : null)
  const isVideo = job.mode === 'video'
  const name = job.title || job.user_prompt
  return (
    <div className="mb-3 break-inside-avoid">
      <button
        type="button"
        onClick={onClick}
        title={name}
        aria-label={isVideo ? `Video: ${name}` : undefined}
        className="group relative block w-full overflow-hidden rounded-xl p-0 text-left cursor-pointer transition-all hover:border-[var(--border-strong)]"
        style={{
          background: 'var(--bg-subtle)',
          border: '1px solid var(--border)',
          aspectRatio: !url && job.width && job.height ? `${job.width} / ${job.height}` : undefined,
          minHeight: !url && !(job.width && job.height) ? 160 : undefined,
        }}
      >
        {url ? (
          <img
            src={url}
            alt={job.title ?? ''}
            loading="lazy"
            className="block w-full h-auto transition-transform duration-200 group-hover:scale-[1.015]"
          />
        ) : (
          <div className="h-full w-full animate-pulse" style={{ background: 'var(--surface-2)' }} />
        )}
        {isVideo && (
          <>
            <span className="pointer-events-none absolute inset-0 flex items-center justify-center" aria-hidden="true">
              <span
                className="flex h-10 w-10 items-center justify-center rounded-full"
                style={{ background: 'rgba(0,0,0,.55)', color: '#fff' }}
              >
                <Play size={18} fill="currentColor" />
              </span>
            </span>
            {job.duration_s != null && (
              <span
                className="pointer-events-none absolute left-2 bottom-2 rounded-md px-1.5 py-0.5 text-[10px] tabular-nums"
                style={{ background: 'rgba(0,0,0,.55)', color: '#fff', fontFamily: 'var(--font-mono)' }}
              >
                {job.duration_s} sn
              </span>
            )}
          </>
        )}
        {label && (
          <span
            className="pointer-events-none absolute right-2 bottom-2 rounded-md px-1.5 py-0.5 text-[10px] opacity-0 transition-opacity group-hover:opacity-100"
            style={{
              background: 'color-mix(in srgb, var(--bg) 78%, transparent)',
              color: 'var(--text-2)',
              border: '1px solid var(--border)',
              fontFamily: 'var(--font-mono)',
            }}
          >
            {label}
          </span>
        )}
      </button>
    </div>
  )
}
