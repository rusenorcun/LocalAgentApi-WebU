import { useEffect, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ChevronDown, ChevronRight, Clapperboard, Columns2, Pencil, Play, Plus, RefreshCw, Shuffle, Trash2, Wand2, X } from 'lucide-react'
import { api } from '../api/client'
import {
  ASPECTS,
  QUALITY_LABELS,
  VIDEO_PRESET,
  createJob,
  deleteImage,
  getPresets,
  listImages,
  type Aspect,
  type ImageJob,
  type JobMode,
  type JobRequest,
  type LoraRef,
  type PresetKey,
  type Quality,
} from '../api/images'
import ImageJobCard, { JobVideo, useImageObjectUrl, useJobFile } from '../components/images/ImageJobCard'
import { BeforeAfter, EditSourcePicker, useSourceUrl, type EditSource } from '../components/images/EditSources'
import { confirmDialog, toast } from '../components/ui/Feedback'
import { lockBodyScroll } from '../lib/scrollLock'

const field = { background: 'var(--surface-2)', border: '1px solid var(--border)', color: 'var(--text)' }
const QUALITIES: Quality[] = ['fast', 'quality', 'max']
const VIDEO_QUALITIES: Quality[] = ['fast', 'quality'] // 'max' videoda geçersiz
const DEFAULT_DURATION = 5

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

function Detail({
  job,
  onClose,
  onRerun,
  onEdit,
  onVideo,
  onDelete,
  rerunDisabled,
  editDisabled,
  videoDisabled,
  deleting,
  deleteFailed,
}: {
  job: ImageJob
  onClose: () => void
  onRerun: (sameSeed: boolean) => void
  onEdit: () => void
  onVideo: () => void
  onDelete: () => void
  rerunDisabled: boolean
  editDisabled: boolean
  videoDisabled: boolean
  deleting: boolean
  deleteFailed: boolean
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
            <div className="pm-kicker mb-1">{isEdit ? 'Talimat' : 'İstek'}</div>
            <p className="whitespace-pre-wrap break-words m-0">{job.user_prompt}</p>
          </section>
          {job.final_prompt && (
            <section>
              <div className="pm-kicker mb-1">Son prompt</div>
              <p className="whitespace-pre-wrap break-words m-0">{job.final_prompt}</p>
            </section>
          )}
          {job.negative_prompt && (
            <section>
              <div className="pm-kicker mb-1">Negatif</div>
              <p className="whitespace-pre-wrap break-words m-0">{job.negative_prompt}</p>
            </section>
          )}
          <div className="mt-auto pt-2 flex flex-wrap gap-2">
            {!isVideo && (
              <>
                <button
                  type="button"
                  className={btn}
                  disabled={editDisabled}
                  onClick={onEdit}
                  title={editDisabled ? 'Düzenleme modeli kullanılamıyor' : 'Bu görseli talimatla düzenle'}
                >
                  <Pencil size={14} /> Düzenle
                </button>
                <button
                  type="button"
                  className={btn}
                  disabled={videoDisabled}
                  onClick={onVideo}
                  title={videoDisabled ? 'Görselden video üretimi kullanılamıyor' : 'Bu görsel videonun ilk karesi olur'}
                >
                  <Clapperboard size={14} /> Videoya dönüştür
                </button>
              </>
            )}
            <button type="button" className={btn} disabled={rerunDisabled} onClick={() => onRerun(true)}>
              <RefreshCw size={14} /> Tekrar üret
            </button>
            <button type="button" className={btn} disabled={rerunDisabled} onClick={() => onRerun(false)}>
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
          {deleteFailed && (
            <span className="text-xs" style={{ color: 'var(--error)' }}>
              Silinemedi.
            </span>
          )}
        </div>
      </div>
    </div>,
    document.body,
  )
}

export default function StudioPage() {
  const qc = useQueryClient()
  const presetsQ = useQuery({
    queryKey: ['image-presets'],
    queryFn: getPresets,
    refetchInterval: 30000,
    retry: false,
  })
  const galleryQ = useQuery({
    queryKey: ['images'],
    queryFn: () => listImages(),
    enabled: presetsQ.isSuccess,
  })
  const activeJobsQ = useQuery({
    queryKey: ['image-jobs-active'],
    queryFn: () => api.get<{ jobs: ImageJob[] }>('/api/v2/images/jobs').then((r) => r.data),
    enabled: presetsQ.isSuccess,
    gcTime: 0,
  })

  const [request, setRequest] = useState('')
  const [negative, setNegative] = useState('')
  const [showNegative, setShowNegative] = useState(false)
  const [preset, setPreset] = useState<PresetKey | 'auto'>('auto')
  const [quality, setQuality] = useState<Quality>('quality')
  const [aspect, setAspect] = useState<Aspect | null>(null)
  const [seed, setSeed] = useState('')
  const [skipCraft, setSkipCraft] = useState(false)
  const [loras, setLoras] = useState<LoraRef[]>([])
  const [active, setActive] = useState<string[]>([])
  const [dismissedIds, setDismissedIds] = useState<Set<string>>(() => new Set())
  const [selected, setSelected] = useState<ImageJob | null>(null)
  const [tab, setTab] = useState<JobMode>('generate')
  const [editSources, setEditSources] = useState<EditSource[]>([])
  const [instruction, setInstruction] = useState('')
  const [videoPrompt, setVideoPrompt] = useState('')
  const [videoSources, setVideoSources] = useState<EditSource[]>([]) // en fazla 1: ilk kare
  const [duration, setDuration] = useState(DEFAULT_DURATION)

  useEffect(() => {
    const jobs = activeJobsQ.data?.jobs
    if (!jobs?.length) return
    const seedIds = jobs
      .filter((j) => j.status === 'queued' || j.status === 'running')
      .map((j) => j.id)
      .filter((id) => !dismissedIds.has(id))
    if (seedIds.length === 0) return
    setActive((prev) => {
      const merged = [...prev]
      for (const id of seedIds) {
        if (!merged.includes(id)) merged.push(id)
      }
      return merged.length === prev.length ? prev : merged
    })
  }, [activeJobsQ.data, dismissedIds])

  const submit = useMutation({
    mutationFn: (body: JobRequest) => createJob(body),
    onSuccess: (r, vars) => {
      setActive((a) => (a.includes(r.job_id) ? a : [r.job_id, ...a]))
      const what = vars.mode === 'edit' ? 'Düzenleme' : vars.mode === 'video' ? 'Video üretim' : 'Görsel üretim'
      toast(`${what} işi kuyruğa alındı`, 'info', 2500)
    },
    onError: (err: any, vars) => {
      toast(err?.response?.data?.detail || `${vars.mode === 'video' ? 'Video' : 'Görsel'} isteği gönderilemedi`, 'error')
    },
  })
  const remove = useMutation({
    mutationFn: (job: ImageJob) => deleteImage(job.id),
    onSuccess: (_r, job) => {
      setSelected(null)
      toast(job.mode === 'video' ? 'Video silindi' : 'Görsel silindi', 'info')
      qc.invalidateQueries({ queryKey: ['images'] })
      // Sohbetteki kart onbellekten eski gorseli gostermesin.
      qc.removeQueries({ queryKey: ['image-job', job.id] })
    },
    onError: (err: any, job) => {
      toast(err?.response?.data?.detail || (job.mode === 'video' ? 'Video silinemedi' : 'Görsel silinemedi'), 'error')
    },
  })

  const info = presetsQ.data
  if (presetsQ.isError && !info) {
    const status = (presetsQ.error as { response?: { status?: number } } | null)?.response?.status
    const denied = status === 403 || status === 503
    return (
      <div className="p-6 text-sm" style={{ color: 'var(--text-2)' }}>
        {denied
          ? 'Görsel üretim yetkiniz yok ya da özellik kapalı. Yöneticinizden izin isteyin.'
          : 'Görsel servisine bağlanılamadı. Biraz sonra tekrar deneyin.'}
      </div>
    )
  }
  const videoAvailable = Boolean(info?.comfy_online && info?.video_available)
  const videoMissing = info?.video_missing ?? []
  const videoDurations = info?.video_durations ?? []
  // İzin varsa sunucu ya seçenekleri ya da eksik listesini doldurur; izinsizde hepsi boştur.
  const videoPermitted = Boolean(info?.video_available) || videoMissing.length > 0 || videoDurations.length > 0
  const noImagePresets = Boolean(info) && info!.presets.length === 0
  if (noImagePresets && !videoPermitted) {
    return (
      <div className="p-6 text-sm" style={{ color: 'var(--text-2)' }}>
        Hiçbir model için izniniz yok, yöneticinizden isteyin.
      </div>
    )
  }
  const current = info?.presets.find((p) => p.key === preset)
  const qualityAllowed = (q: Quality) =>
    !info?.comfy_online ? false : current ? current.available_qualities.includes(q) : true
  const effectiveQuality: Quality = qualityAllowed(quality) ? quality : (QUALITIES.find(qualityAllowed) ?? 'quality')
  const noRender =
    Boolean(info) &&
    (preset === 'auto'
      ? info!.presets.every((p) => p.available_qualities.length === 0)
      : (current?.available_qualities.length ?? 0) === 0)

  const editAvailable = Boolean(info?.comfy_online && info?.edit_available)
  const editQualities = info?.edit_qualities ?? []
  const editQuality: Quality = editQualities.includes(quality) ? quality : (editQualities[0] ?? 'fast')
  // Yalnız video izni olan kullanıcı doğrudan Video sekmesine düşer.
  const mode: JobMode = noImagePresets ? 'video' : tab
  const isEditMode = mode === 'edit'
  const isVideoMode = mode === 'video'

  const videoQualities = VIDEO_QUALITIES.filter((q) => info?.video_qualities?.includes(q))
  const videoQuality: Quality = videoQualities.includes(quality) ? quality : (videoQualities[videoQualities.length - 1] ?? 'quality')
  const videoDuration = videoDurations.includes(duration)
    ? duration
    : videoDurations.includes(DEFAULT_DURATION) ? DEFAULT_DURATION : (videoDurations[0] ?? DEFAULT_DURATION)
  const videoFromImage = videoAvailable && Boolean(info?.video_from_image)
  const videoSource = videoFromImage ? videoSources[0] : undefined
  const videoBlockedReason = videoAvailable
    ? undefined
    : videoMissing.length > 0
      ? `Video modeli hazır değil:\n${videoMissing.join('\n')}`
      : 'Video modeli kurulu değil ya da bu model için izniniz yok'
  const TABS: { id: JobMode; label: string; icon: typeof Wand2; blocked: boolean; why?: string }[] = [
    { id: 'generate', label: 'Üret', icon: Wand2, blocked: noImagePresets, why: 'Görsel modelleri için izniniz yok' },
    { id: 'edit', label: 'Düzenle', icon: Pencil, blocked: !editAvailable, why: 'Düzenleme için Qwen-Image 2.1 kurulu ve ComfyUI açık olmalı' },
    { id: 'video', label: 'Video', icon: Clapperboard, blocked: !videoAvailable, why: videoBlockedReason },
  ]

  const canSend = isEditMode
    ? Boolean(instruction.trim()) && editSources.length > 0 && !submit.isPending && editAvailable
    : isVideoMode
    ? Boolean(videoPrompt.trim()) && !submit.isPending && videoAvailable && videoQualities.length > 0
    : Boolean(request.trim()) && !submit.isPending && Boolean(info?.comfy_online) && !noRender

  const send = () => {
    if (!canSend) return
    if (isEditMode) {
      submit.mutate({
        mode: 'edit',
        request: instruction.trim(),
        quality: editQuality,
        seed: seed.trim() ? Math.min(Number(seed), 4294967295) : null,
        skip_craft: skipCraft,
        sources: editSources.map(({ kind, id }) => ({ kind, id })),
      })
      return
    }
    if (isVideoMode) {
      submit.mutate({
        mode: 'video',
        request: videoPrompt.trim(),
        quality: videoQuality,
        aspect: videoSource ? null : aspect,
        duration_s: videoDuration,
        seed: seed.trim() ? Math.min(Number(seed), 4294967295) : null,
        skip_craft: skipCraft,
        sources: videoSource ? [{ kind: videoSource.kind, id: videoSource.id }] : [],
      })
      return
    }
    submit.mutate({
      request: request.trim(),
      preset,
      quality: effectiveQuality,
      aspect,
      seed: seed.trim() ? Math.min(Number(seed), 4294967295) : null,
      loras,
      skip_craft: skipCraft,
      negative: negative.trim() || null,
    })
  }
  const onCtrlEnter = (e: ReactKeyboardEvent) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault()
      send()
    }
  }
  const startEdit = (job: ImageJob) => {
    setSelected(null)
    editSources.forEach((x) => x.localUrl && URL.revokeObjectURL(x.localUrl))
    setEditSources([{ kind: 'image', id: job.id, label: job.title ?? undefined }])
    setInstruction('') // yeni kaynak = yeni talimat (onceki talimat sona eklenmesin)
    setSeed('')
    setTab('edit')
    window.scrollTo({ top: 0, behavior: 'smooth' })
    setTimeout(() => document.getElementById('studio-instruction')?.focus(), 50)
  }
  const startVideo = (job: ImageJob) => {
    setSelected(null)
    videoSources.forEach((x) => x.localUrl && URL.revokeObjectURL(x.localUrl))
    setVideoSources([{ kind: 'image', id: job.id, label: job.title ?? undefined }])
    setSeed('')
    setTab('video')
    window.scrollTo({ top: 0, behavior: 'smooth' })
    setTimeout(() => document.getElementById('studio-video-prompt')?.focus(), 50)
  }
  const rerun = (job: ImageJob, sameSeed: boolean) => {
    setSelected(null)
    if (job.mode === 'edit' && job.sources?.length) {
      submit.mutate({
        mode: 'edit',
        request: job.final_prompt || job.user_prompt,
        quality: job.quality,
        seed: sameSeed ? job.seed : null,
        skip_craft: Boolean(job.final_prompt),
        sources: job.sources,
      })
      return
    }
    if (job.mode === 'video') {
      const sources = job.sources ?? []
      submit.mutate({
        mode: 'video',
        request: job.final_prompt || job.user_prompt,
        quality: job.quality === 'max' ? 'quality' : job.quality,
        aspect: sources.length ? null : job.aspect,
        duration_s: job.duration_s ?? DEFAULT_DURATION,
        seed: sameSeed ? job.seed : null,
        skip_craft: Boolean(job.final_prompt),
        sources,
      })
      return
    }
    submit.mutate({
      request: job.final_prompt || job.user_prompt,
      preset: job.preset && job.preset !== VIDEO_PRESET ? job.preset : 'auto',
      quality: job.quality,
      aspect: job.aspect,
      seed: sameSeed ? job.seed : null,
      loras: job.loras,
      skip_craft: Boolean(job.final_prompt),
      negative: job.negative_prompt,
    })
  }
  const dismissJob = (id: string) => {
    setDismissedIds((prev) => new Set(prev).add(id))
    setActive((a) => a.filter((x) => x !== id))
    qc.invalidateQueries({ queryKey: ['image-jobs-active'] })
  }
  const onDone = (job: ImageJob) => {
    dismissJob(job.id)
    qc.invalidateQueries({ queryKey: ['images'] })
  }

  return (
    <div className="grid gap-5 lg:grid-cols-[380px_1fr] anim-fade-up">
      <div className="pm-card flex min-w-0 flex-col gap-4 self-start p-4">
        <div>
          <h1 className="text-lg font-semibold m-0" style={{ color: 'var(--text)' }}>
            Görsel Stüdyosu
          </h1>
        </div>
        {info && !info.comfy_online && (
          <div
            className="flex items-center gap-2 rounded-lg p-2.5 text-xs"
            style={{ background: 'color-mix(in srgb, var(--warning) 14%, transparent)', color: 'var(--warning)' }}
          >
            <AlertTriangle size={14} /> Görsel motoru (ComfyUI) çalışmıyor.
          </div>
        )}
        <div className="grid grid-cols-3 gap-1 rounded-lg p-1" style={{ background: 'var(--surface-2)' }} role="tablist" aria-label="Stüdyo modu">
          {TABS.map(({ id: m, label, icon: Icon, blocked, why }) => (
            <button
              key={m}
              type="button"
              role="tab"
              aria-selected={mode === m}
              disabled={blocked && mode !== m}
              title={blocked ? why : undefined}
              onClick={() => setTab(m)}
              className="inline-flex items-center justify-center gap-1.5 rounded-md py-1.5 text-sm cursor-pointer disabled:opacity-40"
              style={
                mode === m
                  ? { background: 'var(--surface)', color: 'var(--text)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }
                  : { background: 'transparent', color: 'var(--text-3)', border: '1px solid transparent' }
              }
            >
              <Icon size={14} />
              {label}
            </button>
          ))}
        </div>

        {isEditMode ? (
          <>
            <EditSourcePicker key="edit" sources={editSources} onChange={setEditSources} />
            <textarea
              id="studio-instruction"
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              onKeyDown={onCtrlEnter}
              rows={4}
              placeholder="Ne değişsin? (örn. ceketi kırmızı yap · arka planı karlı dağ yap · tabeladaki yazıyı “MERHABA” yap)"
              className="pm-input text-sm resize-y"
            />
            {editSources.some((x) => x.kind === 'upload') && info?.allow_nsfw && (
              <span className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                Yüklenen görsellerden yetişkin içerik üretilemez.
              </span>
            )}
          </>
        ) : isVideoMode ? (
          <>
            {info && !videoAvailable && info.comfy_online && (
              <span className="whitespace-pre-line break-words text-xs" style={{ color: 'var(--warning)' }}>
                {videoBlockedReason}
              </span>
            )}
            <textarea
              id="studio-video-prompt"
              aria-label="Video isteği"
              value={videoPrompt}
              onChange={(e) => setVideoPrompt(e.target.value)}
              onKeyDown={onCtrlEnter}
              rows={5}
              placeholder="Videoda ne olsun? Hareketi, kamerayı ve sesi de tarif edebilirsin (örn. kedi pencereye atlıyor, kamera yavaşça yaklaşıyor, yağmur sesi) · Ctrl+Enter ile üret"
              className="pm-input text-sm resize-y"
            />
            {videoFromImage && (
              <div className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
                İlk kare (opsiyonel)
                <span style={{ color: 'var(--text-3)' }}>Seçtiğin görsel videonun ilk karesi olur.</span>
                <EditSourcePicker
                  key="video"
                  sources={videoSources}
                  onChange={setVideoSources}
                  max={1}
                  badge="İlk kare"
                  mainTitle="Videonun ilk karesi"
                  galleryAction="Videoya dönüştür"
                />
              </div>
            )}
            {videoSource?.kind === 'upload' && info?.allow_nsfw && (
              <span className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                Yüklenen görsellerden yetişkin içerik üretilemez.
              </span>
            )}
          </>
        ) : (
        <>
        <textarea
          value={request}
          onChange={(e) => setRequest(e.target.value)}
          onKeyDown={onCtrlEnter}
          rows={5}
          placeholder="Ne çizilsin? (Türkçe yazabilirsin · Ctrl+Enter ile üret)"
          className="pm-input text-sm resize-y"
        />

        {/* Opsiyonel Negatif Prompt */}
        <div>
          <button
            type="button"
            onClick={() => setShowNegative((v) => !v)}
            className="inline-flex items-center gap-1 text-xs font-medium"
            style={{ border: 'none', background: 'none', color: 'var(--text-3)', cursor: 'pointer', padding: 0 }}
          >
            {showNegative ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
            Negatif Prompt (opsiyonel)
          </button>
          {showNegative && (
            <textarea
              value={negative}
              onChange={(e) => setNegative(e.target.value)}
              rows={2}
              placeholder="Görselde olmamasını istedikleriniz (örn. bulanık, metin, filigran)…"
              className="pm-input mt-2 text-xs resize-y"
            />
          )}
        </div>

        </>
        )}

        <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: 'var(--text-2)' }}>
          <input type="checkbox" checked={skipCraft} onChange={(e) => setSkipCraft(e.target.checked)} />
          {isEditMode ? 'Talimatı olduğu gibi kullan (LLM\'i atla)' : <>Promptu olduğu gibi kullan (LLM&apos;i atla)</>}
        </label>

        {mode === 'generate' && (
        <>

        <div className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
          Model
          <select
            value={preset}
            onChange={(e) => setPreset(e.target.value as PresetKey | 'auto')}
            className="pm-input text-sm"
          >
            <option value="auto">Otomatik (LLM seçsin)</option>
            {info?.presets.map((p) => (
              <option
                key={p.key}
                value={p.key}
                disabled={p.available_qualities.length === 0}
                title={p.missing.join('\n')}
              >
                {p.label}
                {p.available_qualities.length === 0 ? ' — kurulu değil' : ''}
              </option>
            ))}
          </select>
          {current && <span style={{ color: 'var(--text-3)' }}>{current.description}</span>}
        </div>

        </>
        )}

        {isVideoMode && videoDurations.length > 0 && (
          <div className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
            Süre
            <div className="flex gap-1" role="group" aria-label="Süre">
              {videoDurations.map((s) => (
                <button
                  key={s}
                  type="button"
                  aria-pressed={videoDuration === s}
                  onClick={() => setDuration(s)}
                  className="flex-1 rounded-lg py-1.5 text-sm cursor-pointer"
                  style={videoDuration === s ? { background: 'var(--accent)', color: 'var(--accent-fg)', border: '1px solid transparent' } : field}
                >
                  {s} sn
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
          Kalite
          <div className={`grid gap-1 ${isVideoMode ? 'grid-cols-2' : 'grid-cols-3'}`}>
            {(isVideoMode ? VIDEO_QUALITIES : QUALITIES).map((q) => {
              const allowed = isVideoMode
                ? videoAvailable && videoQualities.includes(q)
                : isEditMode ? editAvailable && editQualities.includes(q) : qualityAllowed(q)
              const chosen = isVideoMode ? videoQuality : isEditMode ? editQuality : effectiveQuality
              return (
                <button
                  key={q}
                  type="button"
                  disabled={!allowed}
                  onClick={() => setQuality(q)}
                  className="rounded-lg py-1.5 text-sm disabled:opacity-40 cursor-pointer"
                  style={chosen === q ? { background: 'var(--accent)', color: 'var(--accent-fg)', border: '1px solid transparent' } : field}
                >
                  {QUALITY_LABELS[q]}
                </button>
              )
            })}
          </div>
          {isEditMode && (
            <span style={{ color: 'var(--text-3)' }}>
              Çıktı kaynağın en-boy oranını korur · Hızlı ~1 MP (~40 sn) · Kaliteli ~2.25 MP (~70 sn) · Maksimum ~4 MP (~2 dk)
            </span>
          )}
          {isVideoMode && (
            <span style={{ color: 'var(--text-3)' }}>
              Video üretimi dakikalar sürer; uzun süre ve yüksek kalite daha çok bekletir.
            </span>
          )}
        </div>

        {isVideoMode && videoSource ? (
          <span className="text-xs" style={{ color: 'var(--text-3)' }}>
            En-boy oranı ilk kare görselinden alınır.
          </span>
        ) : !isEditMode && (

        <div className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
          En-boy
          <div className="flex flex-wrap gap-1">
            <button
              type="button"
              onClick={() => setAspect(null)}
              className="rounded-lg px-2.5 py-1 cursor-pointer"
              style={aspect === null ? { background: 'var(--accent)', color: 'var(--accent-fg)', border: '1px solid transparent' } : field}
            >
              Oto
            </button>
            {ASPECTS.map((a) => (
              <button
                key={a}
                type="button"
                onClick={() => setAspect(a)}
                className="rounded-lg px-2.5 py-1 cursor-pointer"
                style={aspect === a ? { background: 'var(--accent)', color: 'var(--accent-fg)', border: '1px solid transparent' } : field}
              >
                {a}
              </button>
            ))}
          </div>
        </div>

        )}

        <label className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
          Seed (boş = rastgele)
          <input
            value={seed}
            maxLength={10}
            onChange={(e) => setSeed(e.target.value.replace(/\D/g, ''))}
            className="pm-input text-sm"
            style={{ fontFamily: 'var(--font-mono)' }}
          />
        </label>

        {mode === 'generate' && (
        <div className="flex flex-col gap-1 text-xs" style={{ color: 'var(--text-2)' }}>
          <div className="flex items-center justify-between">
            LoRA ({loras.length}/3)
            <button
              type="button"
              disabled={loras.length >= 3 || !info?.loras.length}
              onClick={() => setLoras((l) => [...l, { name: info!.loras[0], strength: 1 }])}
              className="inline-flex items-center gap-1 disabled:opacity-40 cursor-pointer"
              style={{ border: 'none', background: 'none', color: 'var(--accent)' }}
            >
              <Plus size={12} /> Ekle
            </button>
          </div>
          {loras.map((l, i) => (
            <div key={i} className="flex items-center gap-1">
              <select
                value={l.name}
                onChange={(e) => setLoras((ls) => ls.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))}
                className="min-w-0 flex-1 rounded-lg p-1.5 text-xs"
                style={field}
              >
                {info?.loras.map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
              <input
                type="number"
                step={0.05}
                min={-2}
                max={2}
                value={l.strength}
                onChange={(e) =>
                  setLoras((ls) => ls.map((x, j) => (j === i ? { ...x, strength: Number(e.target.value) } : x)))
                }
                className="w-16 rounded-lg p-1.5 text-xs"
                style={{ ...field, fontFamily: 'var(--font-mono)' }}
              />
              <button
                type="button"
                onClick={() => setLoras((ls) => ls.filter((_, j) => j !== i))}
                title="Kaldır"
                style={{ border: 'none', background: 'none', color: 'var(--text-3)', cursor: 'pointer' }}
              >
                <X size={14} />
              </button>
            </div>
          ))}
        </div>
        )}

        <button
          type="button"
          onClick={send}
          disabled={!canSend}
          className="pm-btn-primary py-2.5 text-sm"
        >
          {isEditMode ? <><Pencil size={16} /> Düzenle</> : isVideoMode ? <><Clapperboard size={16} /> Video üret</> : <><Wand2 size={16} /> Üret</>}
        </button>
        {submit.isError && (
          <span className="text-xs" style={{ color: 'var(--error)' }}>
            İstek gönderilemedi.
          </span>
        )}
      </div>

      <div className="flex min-w-0 flex-col gap-4">
        {active.length > 0 && (
          <div className="flex flex-wrap gap-3">
            {active.map((id) => (
              <ImageJobCard
                key={id}
                jobId={id}
                onDone={onDone}
                onDismiss={() => dismissJob(id)}
              />
            ))}
          </div>
        )}
        <div className="columns-2 gap-3 sm:columns-3 xl:columns-4 2xl:columns-5">
          {galleryQ.data?.images.map((job) => (
            <Thumb
              key={job.id}
              job={job}
              onClick={() => {
                remove.reset()
                setSelected(job)
              }}
            />
          ))}
        </div>
        {galleryQ.data && galleryQ.data.images.length === 0 && active.length === 0 && (
          <p className="text-sm" style={{ color: 'var(--text-3)' }}>
            Henüz görsel ya da video yok.
          </p>
        )}
      </div>

      {selected && (
        <Detail
          key={selected.id}
          job={selected}
          onClose={() => setSelected(null)}
          onRerun={(same) => rerun(selected, same)}
          onEdit={() => startEdit(selected)}
          onVideo={() => startVideo(selected)}
          onDelete={() => remove.mutate(selected)}
          rerunDisabled={
            submit.isPending ||
            !info?.comfy_online ||
            (selected.mode === 'video' && (selected.sources?.length ? !videoFromImage : !videoAvailable))
          }
          editDisabled={!editAvailable}
          videoDisabled={!videoFromImage}
          deleting={remove.isPending}
          deleteFailed={remove.isError}
        />
      )}
    </div>
  )
}
