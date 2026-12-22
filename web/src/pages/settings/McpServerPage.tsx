import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Play, Square } from 'lucide-react'
import { getMcpStatus, getMcpToken, getMcpTools, startMcp, stopMcp, type ToolInfo } from '../../api/mcp'
import { useSession } from '../../hooks/useSession'
import { errorText } from '../../lib/errors'
import { toast } from '../../components/ui/Feedback'
import CopyField from '../../components/ui/CopyField'
import { Badge, Notice, Row, Section, Spinner } from '../../components/ui/kit'

const PUBLIC_URL = 'https://agent.rorcun.com/mcp'

/** Sunucu kapalıyken gösterilen araç listesi. */
const DEFAULT_TOOLS: ToolInfo[] = [
  { name: 'derin_analiz', description: 'Derin muhakeme, çok adımlı analiz (yavaş, en büyük model)' },
  { name: 'modelleri_listele', description: 'Disk + bellek model durumu' },
  { name: 'generate_image', description: 'Yerel ComfyUI ile görsel üretir (API anahtarı gerekir)' },
]

export default function McpServerPage() {
  const { can } = useSession()
  const isAdmin = can('admin')
  const { data: tools } = useQuery({ queryKey: ['mcp', 'tools'], queryFn: getMcpTools, enabled: isAdmin, refetchInterval: 30_000 })

  return (
    <>
      {isAdmin ? <ServerControl /> : (
        <div className="mb-7"><Notice tone="neutral">Bağlantı adresi ve anahtarı için yöneticine danış.</Notice></div>
      )}
      <ToolList title="Claude'un kullanabildiği araçlar" tools={tools?.relay_tools ?? DEFAULT_TOOLS} />
      {isAdmin && tools && <ToolList title="Sohbetteki modelin kullanabildiği araçlar" tools={tools.chat_tools} />}
    </>
  )
}

function ServerControl() {
  const qc = useQueryClient()
  const [token, setToken] = useState<string | null>(null)
  const { data: status, isError } = useQuery({ queryKey: ['mcp', 'status'], queryFn: getMcpStatus, refetchInterval: 10_000 })

  const run = useMutation({
    mutationFn: async (action: 'start' | 'stop' | 'force') => {
      if (action !== 'start') { await stopMcp(action === 'force'); return 'MCP sunucusu durduruldu' }
      const r = await startMcp()
      return r.warning || (r.already ? 'MCP sunucusu zaten çalışıyor' : 'MCP sunucusu başlatıldı')
    },
    onSuccess: (message) => { qc.invalidateQueries({ queryKey: ['mcp'] }); toast(message, 'success') },
    onError: (err) => toast(errorText(err, 'İşlem yapılamadı'), 'error'),
  })
  const reveal = useMutation({
    mutationFn: getMcpToken,
    onSuccess: (r) => setToken(r.token),
    onError: (err) => toast(errorText(err, 'Anahtar alınamadı'), 'error'),
  })

  if (isError) return <div className="mb-7"><Notice tone="error">Sunucu durumu alınamadı.</Notice></div>
  if (!status) return <Spinner />
  const { running, external } = status
  return (
    <Section title="Sunucu">
      <Row
        label={<span className="flex items-center gap-2">Durum <Badge tone={running ? 'success' : 'neutral'}>{running ? 'Çalışıyor' : 'Kapalı'}</Badge></span>}
        desc={external ? 'Bu sayfadan değil, .bat penceresinden başlatılmış.' : undefined}
      >
        <button type="button" disabled={run.isPending} onClick={() => run.mutate(!running ? 'start' : external ? 'force' : 'stop')}
          className={`${running ? 'pm-btn-ghost' : 'pm-btn-primary'} px-4 py-1.5 text-[13px]`}>
          {running ? <Square size={13} /> : <Play size={13} />} {running ? (external ? 'Zorla durdur' : 'Durdur') : 'Başlat'}
        </button>
      </Row>
      <Row label="Bu bilgisayardan bağlan" stack><CopyField value={status.url ?? 'http://127.0.0.1:8765/mcp'} label="Yerel adres" /></Row>
      <Row label="İnternetten bağlan" stack><CopyField value={PUBLIC_URL} label="Genel adres" /></Row>
      <Row label="Bağlantı anahtarı" stack
        desc={<>Paylaşma. Yenilemek için <code>mcp/.mcp_token</code> dosyasını silip sunucuyu yeniden başlat.</>}>
        {token ? <CopyField value={token} label="Bağlantı anahtarı" /> : (
          <button type="button" onClick={() => reveal.mutate()} disabled={reveal.isPending} className="pm-btn-ghost self-start px-3.5 py-1.5 text-[13px]">
            Anahtarı göster
          </button>
        )}
      </Row>
    </Section>
  )
}

function ToolList({ title, tools }: { title: string; tools: (ToolInfo & { enabled?: boolean })[] }) {
  return (
    <Section title={title}>
      {tools.map((tool) => (
        <Row key={tool.name} label={tool.name} desc={tool.description}>
          {tool.enabled === false && <Badge>Kapalı</Badge>}
        </Row>
      ))}
    </Section>
  )
}
