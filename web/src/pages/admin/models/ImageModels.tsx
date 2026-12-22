import type { ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getPresets, QUALITY_LABELS, type Quality } from '../../../api/images'
import { Badge, Notice, Row, Section, Spinner } from '../../../components/ui/kit'

/** Kurulu görsel/video modelleri ve eksik dosyaları. Kurulum: scripts/download_comfy_models.py */
export default function ImageModels() {
  const { data, isError } = useQuery({ queryKey: ['image-presets'], queryFn: getPresets, retry: false })
  if (isError) return <Notice tone="error">Görsel servisine ulaşılamadı.</Notice>
  if (!data) return <Spinner />
  const row = (key: string, label: ReactNode, desc: ReactNode, qualities: Quality[], missing: string[]) => {
    const ready = qualities.length > 0
    return (
      <Row key={key} label={label} desc={
        <>
          {desc}
          {!ready && missing.length > 0 && <span className="block break-all mt-1" style={{ color: 'var(--error)' }}>Eksik: {missing.join(', ')}</span>}
        </>
      }>
        {ready && <span className="text-xs" style={{ color: 'var(--text-3)' }}>{qualities.map((q) => QUALITY_LABELS[q]).join(' · ')}</span>}
        <Badge tone={ready ? 'success' : 'warning'}>{ready ? 'Hazır' : 'Hazır değil'}</Badge>
      </Row>
    )
  }
  return (
    <>
      {!data.comfy_online && <div className="mb-6"><Notice>Görsel motoru (ComfyUI) kapalı; kurulum durumu okunamıyor.</Notice></div>}
      <Section title="Ne yapılabilir">
        {data.modes.map((m) => row(m.key, m.label, null, m.qualities, m.missing))}
      </Section>
      <Section title="Görsel modelleri">
        {data.presets.map((p) => row(
          p.key,
          <span className="flex items-center gap-1.5">{p.label} {p.sensitive && <Badge tone="error" title="Yalnız izin verilen kullanıcılar kullanabilir">Hassas</Badge>}</span>,
          p.description, p.available_qualities, p.missing,
        ))}
      </Section>
    </>
  )
}
