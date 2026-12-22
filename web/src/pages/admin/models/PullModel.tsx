import { useState } from 'react'
import { Download } from 'lucide-react'
import { fetchWithAuth } from '../../../api/client'
import { errorText } from '../../../lib/errors'
import { readSse } from '../../../lib/sse'
import { toast } from '../../../components/ui/Feedback'
import { Notice, Row, Section } from '../../../components/ui/kit'

interface PullEvent { status?: string; error?: string; total?: number; completed?: number }

export default function PullModel({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState('')
  const [progress, setProgress] = useState<string | null>(null)
  const [error, setError] = useState('')

  const pull = async (e: React.FormEvent) => {
    e.preventDefault()
    const model = name.trim()
    if (!model) return
    setError('')
    setProgress('Başlatılıyor…')
    try {
      const resp = await fetchWithAuth('/api/v2/models/admin/pull', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: model }),
      })
      if (!resp.ok) throw new Error(`Sunucu ${resp.status} döndü`)
      for await (const ev of readSse<PullEvent>(resp)) {
        if (ev.error) throw new Error(ev.error)
        if (ev.total) setProgress(`İndiriliyor… %${Math.round(((ev.completed ?? 0) / ev.total) * 100)}`)
        else if (ev.status) setProgress(ev.status)
      }
      toast(`${model} indirildi`, 'success')
      setName('')
      onDone()
    } catch (err) {
      setError(errorText(err, 'Model indirilemedi'))
    }
    setProgress(null)
  }

  return (
    <Section title="Yeni model indir">
      <form onSubmit={pull}>
        <Row label={<label htmlFor="pull-name">Ollama model adı</label>} desc={progress ?? 'Örnek: qwen3:8b'}>
          <input id="pull-name" value={name} onChange={(e) => setName(e.target.value)} disabled={!!progress} className="pm-input text-sm sm:w-64" />
          <button type="submit" disabled={!name.trim() || !!progress} className="pm-btn-primary px-3.5 py-2 text-[13px] shrink-0">
            <Download size={14} /> İndir
          </button>
        </Row>
      </form>
      {error && <div className="pb-3.5"><Notice tone="error">İndirilemedi: {error}</Notice></div>}
    </Section>
  )
}
