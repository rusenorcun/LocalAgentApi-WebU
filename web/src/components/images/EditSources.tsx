import { useEffect, useRef, useState } from 'react'
import { ImagePlus, Loader2, Upload, X } from 'lucide-react'
import { fetchSourceBlob, MAX_EDIT_SOURCES, uploadSource, type SourceRef } from '../../api/images'
import { toast } from '../ui/Feedback'

/** Duzenleme kaynagi: sunucudaki referans + (varsa) yerel onizleme URL'si. */
export interface EditSource extends SourceRef {
  localUrl?: string
  label?: string
}

/** Kaynak gorseli (galeri ya da yukleme) <img> icin object URL olarak getirir. */
export function useSourceUrl(src: SourceRef | null | undefined): string | null {
  const [url, setUrl] = useState<string | null>(null)
  const key = src ? `${src.kind}:${src.id}` : ''
  useEffect(() => {
    setUrl(null)
    if (!src) return
    let alive = true
    let made: string | null = null
    fetchSourceBlob(src)
      .then((b) => {
        if (!alive) return
        made = URL.createObjectURL(b)
        setUrl(made)
      })
      .catch(() => {
        if (alive) setUrl(null)
      })
    return () => {
      alive = false
      if (made) URL.revokeObjectURL(made)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  return url
}

const ACCEPT = 'image/png,image/jpeg,image/webp'

/** Dosyayi sunucuya yukler; basarili olursa EditSource dondurur. */
export async function uploadAsSource(file: File): Promise<EditSource | null> {
  if (!ACCEPT.split(',').includes(file.type)) {
    toast('Yalnız PNG, JPEG veya WebP yüklenebilir', 'error')
    return null
  }
  try {
    const r = await uploadSource(file)
    return { kind: 'upload', id: r.upload_id, localUrl: URL.createObjectURL(file), label: file.name }
  } catch (err: any) {
    toast(err?.response?.data?.detail || 'Görsel yüklenemedi', 'error')
    return null
  }
}

function SourceTile({ src, main, badge, title, onRemove }: {
  src: EditSource
  main: boolean
  badge?: string
  title: string
  onRemove: () => void
}) {
  const fetched = useSourceUrl(src.localUrl ? null : src)
  const url = src.localUrl ?? fetched
  return (
    <div
      className="group relative overflow-hidden rounded-lg"
      style={{
        background: 'var(--bg-subtle)',
        border: `1px solid ${main ? 'var(--accent)' : 'var(--border)'}`,
        width: main ? '100%' : 72,
        height: main ? 180 : 72,
      }}
      title={title}
    >
      {url ? (
        <img src={url} alt="" className="h-full w-full object-contain" />
      ) : (
        <div className="h-full w-full animate-pulse" style={{ background: 'var(--surface-2)' }} />
      )}
      {main && (
        <span
          className="absolute left-1.5 top-1.5 rounded px-1.5 py-0.5 text-[10px]"
          style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
        >
          {badge}
        </span>
      )}
      <button
        type="button"
        onClick={onRemove}
        title="Kaldır"
        aria-label="Kaynağı kaldır"
        className="absolute right-1 top-1 rounded-full p-0.5"
        style={{ background: 'color-mix(in srgb, var(--bg) 80%, transparent)', border: 'none', color: 'var(--text-2)', cursor: 'pointer' }}
      >
        <X size={13} />
      </button>
    </div>
  )
}

/** Duzenleme kaynaklari: ilk kaynak = duzenlenecek gorsel, digerleri ek referans (en fazla 2).
 *  Video formu ayni secimi max=1 ile kullanir: tek kaynak ilk kare olur. */
export function EditSourcePicker({
  sources,
  onChange,
  max = MAX_EDIT_SOURCES,
  badge = 'Kaynak',
  mainTitle = 'Düzenlenecek görsel',
  galleryAction = 'Düzenle',
}: {
  sources: EditSource[]
  onChange: (next: EditSource[]) => void
  max?: number
  badge?: string
  mainTitle?: string
  /** Galeri penceresinde bu secimi dolduran dugmenin adi. */
  galleryAction?: string
}) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const latest = useRef(sources)
  latest.current = sources

  const addFiles = async (files: File[]) => {
    const room = max - latest.current.length
    if (room <= 0) {
      toast(`En fazla ${max} görsel kullanılabilir`, 'error')
      return
    }
    setBusy(true)
    try {
      for (const f of files.slice(0, room)) {
        const s = await uploadAsSource(f)
        if (!s) continue
        // Yukleme surerken baska bir gorsel eklenmis olabilir.
        if (latest.current.length < max) onChange([...latest.current, s])
        else if (s.localUrl) URL.revokeObjectURL(s.localUrl)
      }
    } finally {
      setBusy(false)
    }
  }

  // Panodan yapistirma (Ctrl+V) — yalniz bu bilesen ekrandayken.
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const files = Array.from(e.clipboardData?.files ?? []).filter((f) => f.type.startsWith('image/'))
      if (files.length) {
        e.preventDefault()
        void addFiles(files)
      }
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const remove = (i: number) => {
    const s = sources[i]
    if (s.localUrl) URL.revokeObjectURL(s.localUrl)
    onChange(sources.filter((_, j) => j !== i))
  }

  const [main, ...refs] = sources
  return (
    <div className="flex flex-col gap-2 text-xs" style={{ color: 'var(--text-2)' }}>
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPT}
        multiple={max > 1}
        hidden
        onChange={(e) => {
          const files = Array.from(e.target.files ?? [])
          e.target.value = ''
          void addFiles(files)
        }}
      />
      {main ? (
        <SourceTile src={main} main badge={badge} title={mainTitle} onRemove={() => remove(0)} />
      ) : (
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault()
            setDragOver(true)
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragOver(false)
            void addFiles(Array.from(e.dataTransfer.files))
          }}
          disabled={busy}
          className="flex h-[180px] w-full flex-col items-center justify-center gap-2 rounded-lg text-center cursor-pointer"
          style={{
            background: dragOver ? 'color-mix(in srgb, var(--accent) 10%, transparent)' : 'var(--bg-subtle)',
            border: `1px dashed ${dragOver ? 'var(--accent)' : 'var(--border-strong, var(--border))'}`,
            color: 'var(--text-3)',
          }}
        >
          {busy ? <Loader2 size={22} className="animate-spin" /> : <Upload size={22} />}
          <span>
            Görsel yükle, sürükle-bırak ya da yapıştır
            <br />
            <span style={{ color: 'var(--text-3)' }}>veya galeriden bir görseli açıp “{galleryAction}” düğmesine bas</span>
          </span>
        </button>
      )}
      {main && max > 1 && (
        <div className="flex flex-wrap items-center gap-2">
          {refs.map((s, i) => (
            <SourceTile key={`${s.kind}:${s.id}`} src={s} main={false} title="Ek referans" onRemove={() => remove(i + 1)} />
          ))}
          {sources.length < max && (
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              disabled={busy}
              title="Ek referans görsel (örn. eklenecek nesne, stil örneği)"
              className="flex h-[72px] w-[72px] flex-col items-center justify-center gap-1 rounded-lg cursor-pointer"
              style={{ background: 'var(--bg-subtle)', border: '1px dashed var(--border)', color: 'var(--text-3)' }}
            >
              {busy ? <Loader2 size={16} className="animate-spin" /> : <ImagePlus size={16} />}
              <span className="text-[10px]">Referans</span>
            </button>
          )}
        </div>
      )}
    </div>
  )
}

/** Once/sonra karsilastirmasi: surgu ile kaynak ve sonuc ust uste. */
export function BeforeAfter({ before, after }: { before: string; after: string }) {
  const [pos, setPos] = useState(50)
  return (
    <div className="relative inline-block max-w-full select-none">
      <img
        src={after}
        alt="Sonra"
        className="block max-h-[55dvh] sm:max-h-[62dvh] lg:max-h-[calc(92dvh-6rem)] max-w-full w-auto h-auto rounded-lg object-contain"
        draggable={false}
      />
      <img
        src={before}
        alt="Önce"
        className="absolute inset-0 h-full w-full rounded-lg object-fill"
        style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }}
        draggable={false}
      />
      <div
        className="pointer-events-none absolute inset-y-0 w-0.5"
        style={{ left: `${pos}%`, background: 'var(--accent)', boxShadow: '0 0 0 1px rgba(0,0,0,.25)' }}
      />
      <span className="pointer-events-none absolute left-2 top-2 rounded px-1.5 py-0.5 text-[10px]" style={{ background: 'rgba(0,0,0,.55)', color: '#fff' }}>
        Önce
      </span>
      <span className="pointer-events-none absolute right-2 top-2 rounded px-1.5 py-0.5 text-[10px]" style={{ background: 'rgba(0,0,0,.55)', color: '#fff' }}>
        Sonra
      </span>
      <input
        type="range"
        min={0}
        max={100}
        value={pos}
        onChange={(e) => setPos(Number(e.target.value))}
        aria-label="Önce/sonra karşılaştırma"
        className="absolute inset-0 h-full w-full cursor-ew-resize opacity-0"
      />
    </div>
  )
}
