import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createJob, deleteImage, getPresets, listActiveJobs, listImages, VIDEO_PRESET, type ImageJob, type JobMode, type JobRequest,
} from '../../api/images'
import { errorText } from '../../lib/errors'
import ImageJobCard from '../../components/images/ImageJobCard'
import type { SourceImage } from '../../components/images/EditSources'
import { toast } from '../../components/ui/Feedback'
import { Empty, Notice, Spinner } from '../../components/ui/kit'
import Gallery from './Gallery'
import JobDetail from './JobDetail'
import StudioForm from './StudioForm'

/** Eski bir işi aynı ayarlarla yeniden isteyen gövde. Yazılmış son istem varsa o kullanılır. */
function repeatJob(job: ImageJob, sameSeed: boolean): JobRequest {
  const mode = job.mode ?? 'generate'
  const sources = job.sources ?? []
  return {
    mode,
    request: job.final_prompt || job.user_prompt,
    skip_craft: Boolean(job.final_prompt),
    quality: job.quality,
    seed: sameSeed ? job.seed : null,
    aspect: sources.length ? null : job.aspect,
    ...(mode !== 'generate' && { sources }),
    ...(job.duration_s != null && { duration_s: job.duration_s }),
    ...(mode === 'generate' && {
      preset: job.preset && job.preset !== VIDEO_PRESET ? job.preset : 'auto' as const,
      loras: job.loras,
      negative: job.negative_prompt,
    }),
  }
}

export default function StudioPage() {
  const qc = useQueryClient()
  const presetsQ = useQuery({ queryKey: ['image-presets'], queryFn: getPresets, refetchInterval: 30_000, retry: false })
  const info = presetsQ.data
  const galleryQ = useQuery({ queryKey: ['images'], queryFn: () => listImages(), enabled: !!info })
  const activeQ = useQuery({ queryKey: ['image-jobs-active'], queryFn: listActiveJobs, enabled: !!info, gcTime: 0 })

  const [mode, setMode] = useState<JobMode>('generate')
  const [sources, setSources] = useState<SourceImage[]>([])
  const [selected, setSelected] = useState<ImageJob | null>(null)
  /** Ekrandaki iş kartları; biten ya da kapatılan iş `closed`a geçer ve geri gelmez. */
  const [started, setStarted] = useState<string[]>([])
  const [closed, setClosed] = useState<string[]>([])
  const active = [...new Set([...started, ...(activeQ.data ?? []).map((j) => j.id)])].filter((id) => !closed.includes(id))

  const submit = useMutation({
    mutationFn: createJob,
    onSuccess: (r) => { setSelected(null); setStarted((ids) => [r.job_id, ...ids]) },
    onError: (err) => toast(errorText(err, 'İstek gönderilemedi'), 'error'),
  })
  const remove = useMutation({
    mutationFn: (job: ImageJob) => deleteImage(job.id),
    onSuccess: (_, job) => {
      setSelected(null)
      qc.invalidateQueries({ queryKey: ['images'] })
      qc.removeQueries({ queryKey: ['image-job', job.id] })   // sohbetteki kart eski görseli göstermesin
      toast('Silindi', 'info')
    },
    onError: (err) => toast(errorText(err, 'Silinemedi'), 'error'),
  })

  // İzinli kiplerden biri seçili kalsın (ör. yalnız video izni olan kullanıcı).
  const modes = info?.modes ?? []
  useEffect(() => {
    if (modes.length && !modes.some((m) => m.key === mode)) setMode(modes[0].key)
  }, [modes, mode])

  if (presetsQ.isError && !info) {
    return <Notice tone="error">{errorText(presetsQ.error, 'Görsel servisine bağlanılamadı.')}</Notice>
  }
  if (!info) return <Spinner />
  if (modes.length === 0) return <Empty>Sana açık bir görsel ya da video modeli yok. Yöneticinden izin iste.</Empty>

  const findMode = (key: JobMode) => modes.find((m) => m.key === key)
  /** Kip, kaynak görselle çalışabilir durumda mı */
  const takesSource = (key: JobMode) => Boolean(findMode(key)?.available && findMode(key)!.max_sources > 0)
  const canRepeat = (job: ImageJob) =>
    !submit.isPending && Boolean(findMode(job.mode ?? 'generate')?.available) && (!job.sources?.length || takesSource(job.mode!))
  const useAsSource = (job: ImageJob, key: JobMode) => {
    setSelected(null)
    setMode(key)
    setSources([{ kind: 'image', id: job.id, label: job.title ?? undefined }])
    setTimeout(() => {
      const prompt = document.getElementById('studio-prompt')
      prompt?.scrollIntoView({ block: 'center' })
      prompt?.focus()
    }, 50)
  }
  const close = (id: string) => setClosed((ids) => [...ids, id])

  return (
    <div className="grid gap-6 lg:grid-cols-[340px_minmax(0,1fr)]">
      <div className="self-start min-w-0">
        {!info.comfy_online && <div className="mb-4"><Notice>Görsel motoru (ComfyUI) kapalı; şu an üretim yapılamıyor.</Notice></div>}
        <StudioForm
          info={info}
          mode={findMode(mode) ?? modes[0]}
          onModeChange={setMode}
          sources={sources}
          onSourcesChange={setSources}
          busy={submit.isPending}
          onSubmit={submit.mutate}
        />
      </div>

      <div className="min-w-0 flex flex-col gap-4">
        {active.length > 0 && (
          <div className="flex flex-wrap gap-3">
            {active.map((id) => (
              <ImageJobCard key={id} jobId={id} onDismiss={() => close(id)}
                onDone={() => { close(id); qc.invalidateQueries({ queryKey: ['images'] }) }} />
            ))}
          </div>
        )}
        {galleryQ.data ? (active.length === 0 || galleryQ.data.images.length > 0) && <Gallery jobs={galleryQ.data.images} onOpen={setSelected} /> : <Spinner />}
      </div>

      {selected && (
        <JobDetail
          key={selected.id}
          job={selected}
          onClose={() => setSelected(null)}
          onRerun={(sameSeed) => submit.mutate(repeatJob(selected, sameSeed))}
          onEdit={() => useAsSource(selected, 'edit')}
          onVideo={() => useAsSource(selected, 'video')}
          onDelete={() => remove.mutate(selected)}
          canRerun={canRepeat(selected)}
          canEdit={takesSource('edit')}
          canVideo={takesSource('video')}
          deleting={remove.isPending}
        />
      )}
    </div>
  )
}
