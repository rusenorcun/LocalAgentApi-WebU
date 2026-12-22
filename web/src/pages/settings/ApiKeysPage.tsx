import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { MoreHorizontal, Pause, Play, Trash2 } from 'lucide-react'
import { createApiKey, deleteApiKey, listApiKeys, updateApiKey, type ApiKey } from '../../api/apiKeys'
import { errorText } from '../../lib/errors'
import { confirmDialog, toast } from '../../components/ui/Feedback'
import CopyField from '../../components/ui/CopyField'
import { Badge, Empty, Menu, Notice, Row, Section } from '../../components/ui/kit'
import OllamaConnections from './OllamaConnections'

const API_BASE = 'https://api.rorcun.com/v1'

/** Anahtarın erişebildikleri (sunucuda ApiKey.scopes: virgülle ayrılmış, boş = tam). */
const SCOPES = [
  { value: '', label: 'Tam erişim' },
  { value: 'chat', label: 'Sohbet' },
  { value: 'images', label: 'Görsel üretimi' },
  { value: 'images:file', label: 'Görsel üretimi (dosya olarak)' },
  { value: 'images:inline', label: 'Görsel üretimi (yanıt içinde)' },
]
const scopeLabel = (scopes: string) => SCOPES.find((s) => s.value === (scopes || ''))?.label ?? scopes

export default function ApiKeysPage() {
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [scopes, setScopes] = useState('')
  const [created, setCreated] = useState<ApiKey | null>(null)
  const { data: keys = [], isLoading } = useQuery({ queryKey: ['api-keys'], queryFn: listApiKeys })

  const refresh = () => qc.invalidateQueries({ queryKey: ['api-keys'] })
  const onError = (err: unknown) => toast(errorText(err, 'İşlem yapılamadı'), 'error')
  const create = useMutation({
    mutationFn: () => createApiKey({ name: name.trim(), scopes }),
    onSuccess: (key) => { setName(''); setScopes(''); setCreated(key); refresh() },
    onError,
  })
  const suspend = useMutation({ mutationFn: (k: ApiKey) => updateApiKey(k.id, { revoked: !k.revoked }), onSuccess: refresh, onError })
  const remove = useMutation({ mutationFn: deleteApiKey, onSuccess: refresh, onError })
  const askDelete = async (k: ApiKey) => {
    const ok = await confirmDialog({
      title: 'API anahtarını sil', message: `"${k.name}" silinsin mi? Bu anahtarı kullanan uygulamalar bağlanamaz.`,
      confirmText: 'Sil', danger: true,
    })
    if (ok) remove.mutate(k.id)
  }

  return (
    <>
      <Section title="API anahtarları" flush>
        <form onSubmit={(e) => { e.preventDefault(); create.mutate() }} className="flex flex-col sm:flex-row gap-2 p-3">
          <input value={name} onChange={(e) => setName(e.target.value)} required placeholder="Anahtar adı (ör. laptop-aider)" aria-label="Anahtar adı"
            className="pm-input text-sm min-w-0" />
          <select value={scopes} onChange={(e) => setScopes(e.target.value)} aria-label="Erişim" className="pm-input text-sm sm:w-52 shrink-0">
            {SCOPES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
          <button type="submit" disabled={!name.trim() || create.isPending} className="pm-btn-primary px-4 py-2 text-sm shrink-0">Oluştur</button>
        </form>
        {created?.key && (
          <div className="px-3 pb-3">
            <Notice tone="success">
              <p className="m-0 mb-2">Anahtarı şimdi kopyala; bir daha gösterilmeyecek.</p>
              <CopyField value={created.key} label="API anahtarı" />
            </Notice>
          </div>
        )}
        {keys.length === 0 && !isLoading && <div className="kit-row"><Empty>Henüz anahtar yok.</Empty></div>}
        {keys.map((k) => (
          <div key={k.id} className="kit-row flex items-center gap-3 px-4 py-3">
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="text-sm font-medium truncate" style={{ color: 'var(--text)' }}>{k.name}</span>
                {k.revoked && <Badge tone="warning">Askıda</Badge>}
              </div>
              <div className="text-xs mt-0.5" style={{ color: 'var(--text-3)' }}>
                {scopeLabel(k.scopes)} · {k.last_used_at ? `son kullanım ${new Date(k.last_used_at).toLocaleString('tr')}` : 'hiç kullanılmadı'}
              </div>
            </div>
            <Menu
              label={k.name}
              items={[
                { label: k.revoked ? 'Yeniden etkinleştir' : 'Askıya al', icon: k.revoked ? Play : Pause, onSelect: () => suspend.mutate(k) },
                { label: 'Sil', icon: Trash2, danger: true, onSelect: () => askDelete(k) },
              ]}
              trigger={({ open, toggle, ref }) => (
                <button ref={ref} type="button" onClick={toggle} aria-haspopup="menu" aria-expanded={open} aria-label={`${k.name} işlemleri`} className="row-more">
                  <MoreHorizontal size={17} />
                </button>
              )}
            />
          </div>
        ))}
      </Section>

      <Section title="Nasıl bağlanılır" desc="OpenAI uyumlu her istemci (Aider, OpenCode, Cursor) bu adresle çalışır.">
        <Row label="Adres" stack><CopyField value={API_BASE} label="API adresi" /></Row>
        <Row label="Aider örneği" stack>
          <CopyField label="Aider komutu" value={`aider --model openai/qwen4:latest --openai-api-base ${API_BASE} --openai-api-key <ANAHTAR>`} />
        </Row>
      </Section>

      <OllamaConnections />
    </>
  )
}
