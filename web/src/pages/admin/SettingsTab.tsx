import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Save, RotateCcw } from 'lucide-react'
import { api } from '../../api/client'
import { toast } from '../../components/ui/Feedback'

const META: Record<string, { label: string; desc: string; group: string }> = {
  ALLOW_REGISTRATION: {
    label: 'Yeni kayıt',
    desc: 'Yeni kullanıcı hesabı açılabilsin mi? Kullanıcılarını ekledikten sonra KAPAT — internete açık kayıt ekranı bot hesaplara davetiyedir.',
    group: 'Genel',
  },
  MODEL_NAME: {
    label: 'Varsayılan model (ham ad)',
    desc: 'Yeni sohbetlerin başladığı Ollama model adı. Kullanıcıya gösterilen isimler "Modeller" sekmesinden yönetilir.',
    group: 'Genel',
  },
  NUM_CTX: {
    label: 'Bağlam penceresi (token)',
    desc: 'Modele her istekte gönderilen en fazla token. Büyük değer = daha çok hafıza ama daha çok VRAM. 16GB için 8192-32768 arası.',
    group: 'Sohbet ve Bağlam',
  },
  API_NUM_CTX: {
    label: 'API varsayılan bağlam penceresi (/v1 token)',
    desc: 'OpenAI uyumlu (/v1: OpenCode, Aider, Cursor vb.) isteklerde varsayılan bağlam penceresi. Öncelik: istekteki num_ctx > bağlantıya özel değer (API Anahtarları › Ollama API bağlantıları) > bu ayar > model kataloğu. 0 girilirse model kataloğu / Ollama varsayılanı geçerli olur.',
    group: 'Sohbet ve Bağlam',
  },
  MAX_CHAT_TOKENS: {
    label: 'Sohbet saklama sınırı (token)',
    desc: 'Tek sohbette diskte tutulacak en fazla token. Aşılınca kullanıcıdan yeni sohbet istenir.',
    group: 'Sohbet ve Bağlam',
  },
  ENABLE_COMPACTION: {
    label: 'Otomatik özetleme',
    desc: 'Pencereye sığmayan eski mesajlar modelle özetlenip "sürekli özet" olarak korunur. Uzun sohbetlerde model geçmişi unutmaz.',
    group: 'Sohbet ve Bağlam',
  },
  ENABLE_THINKING: {
    label: 'Düşünme modu (reasoning)',
    desc: 'AÇIK: model nihai cevaptan önce uzun bir <think> bloğu üretir — token/sn aynı kalsa da toplam yanıt süresi belirgin uzar. KAPALI: model doğrudan nihai cevaba geçer, çok daha hızlı yanıt verir. Zor/çok adımlı sorular için açmayı deneyin.',
    group: 'Sohbet ve Bağlam',
  },
  ENABLE_IMAGE_ANALYSIS: {
    label: 'Görsel analizi',
    desc: 'Seçili model görsel destekliyorsa ekli görseller ona doğrudan gider. Desteklemiyorsa görseller yok sayılır ve kullanıcıya "görsel desteği yok" denir (başka modelle betimleme yapılmaz). Kapatılırsa görseller hiç gönderilmez.',
    group: 'Dosya ve Görsel',
  },
  MAX_IMAGES_PER_FILE: {
    label: 'Dosya başına görsel sınırı',
    desc: 'Bir dosyadan işlenecek en fazla görsel sayısı.',
    group: 'Dosya ve Görsel',
  },
  IMAGE_MAX_EDGE: {
    label: 'Görsel küçültme (uzun kenar, px)',
    desc: 'Görseller işlenmeden önce bu boyuta küçültülür. Küçük değer = az VRAM, az detay.',
    group: 'Dosya ve Görsel',
  },
  MIN_IMAGE_EDGE: {
    label: 'Asgari görsel boyutu (px)',
    desc: 'Bundan küçük gömülü görseller (logo, ikon) atlanır; slotlar gerçek şekil/grafiklere kalır.',
    group: 'Dosya ve Görsel',
  },
  MULTIMODAL_NUM_CTX: {
    label: 'Görselli tur bağlamı (token)',
    desc: 'Görsel içeren isteklerde kullanılan küçük bağlam penceresi (vision encoder VRAM yer).',
    group: 'Gelişmiş',
  },
  NUM_GPU: {
    label: 'GPU katman sayısı (0 = otomatik)',
    desc: "Modelin GPU'ya yüklenecek katman sayısı. Düşürmek RAM'e taşırır: yavaş ama VRAM'de yer açar.",
    group: 'Gelişmiş',
  },
  NUM_GPU_MULTIMODAL: {
    label: 'Görselli tur GPU katmanı (0 = aynı)',
    desc: "Görselli isteklerde ayrı (daha düşük) GPU katman değeri. NUM_GPU'dan farklıysa model her geçişte yeniden yüklenir (yavaş).",
    group: 'Gelişmiş',
  },
  PROMPT_SUMMARY: {
    label: 'Özetleme promptu',
    desc: 'Pencereye sığmayan eski mesajlar özetlenirken modele verilen sistem talimatı (Otomatik özetleme açıkken).',
    group: 'Sistem Promptları',
  },
  PROMPT_SUMMARY_PREFIX: {
    label: 'Özet başlığı',
    desc: 'Sürekli özet sohbete eklenirken başına konan satır.',
    group: 'Sistem Promptları',
  },
  PROMPT_RAG: {
    label: 'Proje belgesi (RAG) talimatı',
    desc: 'Sohbet bir projeye bağlıysa, bulunan belge kesitlerinin başına eklenen talimat. Kesitler son kullanıcı mesajına eklenir.',
    group: 'Sistem Promptları',
  },
  PROMPT_WEB_SEARCH: {
    label: 'Web araması talimatı',
    desc: 'Web arama sonuçlarının başına eklenen talimat. {query} arama sorgusuyla değiştirilir.',
    group: 'Sistem Promptları',
  },
  PROMPT_IMAGE_CAPTION: {
    label: 'Belge görseli betimleme promptu',
    desc: 'Proje belgesi yüklenirken, aktif model görsel destekliyorsa belgedeki her görsel bu istemle metne dökülür.',
    group: 'Sistem Promptları',
  },
}

const GROUP_ORDER = ['Genel', 'Sohbet ve Bağlam', 'Dosya ve Görsel', 'Sistem Promptları', 'Gelişmiş']

export default function SettingsTab() {
  const queryClient = useQueryClient()
  const { data, isLoading } = useQuery({
    queryKey: ['admin', 'settings'],
    queryFn: () => api.get('/api/v2/admin/settings').then((r) => r.data),
  })

  const [changes, setChanges] = useState<Record<string, any>>({})
  const [saved, setSaved] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const updateSettings = useMutation({
    mutationFn: () => api.put('/api/v2/admin/settings', { changes }),
    onSuccess: (res) => {
      queryClient.setQueryData(['admin', 'settings'], (old: any) => ({
        ...old,
        settings: res.data.settings,
      }))
      queryClient.invalidateQueries({ queryKey: ['admin', 'models'] })
      queryClient.invalidateQueries({ queryKey: ['models'] })
      setSaved(true)
      setErrorMsg(null)
      setChanges({})
      toast('Sistem ayarları kaydedildi', 'success')
      setTimeout(() => setSaved(false), 2000)
    },
    onError: (err: any) => {
      const detail = err?.response?.data?.detail
      const status = err?.response?.status
      const msg = detail
        ? `Hata (${status}): ${detail}`
        : status
          ? `Hata: sunucu ${status} döndü.`
          : 'Hata: istek sunucuya ulaşamadı (ağ/CORS?).'
      setErrorMsg(msg)
      toast(msg, 'error')
    },
  })

  if (isLoading) return <Spinner />

  const current: Record<string, any> = data?.settings ?? {}
  const types: Record<string, string> = data?.types ?? {}
  const restartOnly: string[] = data?.restart_only ?? []
  const defaults: Record<string, any> = data?.defaults ?? {}

  const val = (k: string) => (k in changes ? changes[k] : current[k])
  const set = (k: string, v: any) => setChanges((s) => ({ ...s, [k]: v }))

  const grouped: Record<string, string[]> = {}
  for (const k of Object.keys(current)) {
    const g = META[k]?.group ?? 'Gelişmiş'
    ;(grouped[g] ??= []).push(k)
  }

  const renderInput = (k: string) => {
    if (k.startsWith('PROMPT_')) {
      const isDefault = val(k) === defaults[k]
      return (
        <div className="flex flex-col gap-1.5">
          <textarea
            value={val(k) ?? ''}
            onChange={(e) => set(k, e.target.value)}
            rows={k === 'PROMPT_SUMMARY_PREFIX' ? 1 : 4}
            className="pm-input text-sm resize-y leading-relaxed"
          />
          {!isDefault && k in defaults && (
            <button
              type="button"
              onClick={() => set(k, defaults[k])}
              className="self-start pm-btn-ghost text-xs px-2 py-0.5"
            >
              <RotateCcw size={11} /> Varsayılana dön
            </button>
          )}
        </div>
      )
    }
    if (types[k] === 'bool') {
      return (
        <label className="flex items-center gap-2 cursor-pointer select-none">
          <input type="checkbox" checked={!!val(k)} onChange={(e) => set(k, e.target.checked)} className="w-4 h-4" />
          <span className="text-sm font-medium" style={{ color: val(k) ? 'var(--success)' : 'var(--text-3)' }}>
            {val(k) ? 'Açık' : 'Kapalı'}
          </span>
        </label>
      )
    }
    if (types[k] === 'int') {
      return (
        <input
          type="number"
          value={val(k) ?? 0}
          onChange={(e) => set(k, parseInt(e.target.value))}
          className="pm-input py-1.5 text-sm w-40 tabular-nums"
          style={{ fontFamily: 'var(--font-mono)' }}
        />
      )
    }
    return (
      <input
        type={k.toLowerCase().includes('secret') || k.toLowerCase().includes('pass') ? 'password' : 'text'}
        value={val(k) ?? ''}
        onChange={(e) => set(k, e.target.value)}
        className="pm-input py-1.5 text-sm w-full max-w-sm"
      />
    )
  }

  return (
    <div className="anim-fade-up">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mb-4">
        <div>
          <h1 className="text-lg font-semibold m-0" style={{ color: 'var(--text)' }}>
            Sistem Ayarları
          </h1>
        </div>
        <button
          type="button"
          onClick={() => updateSettings.mutate()}
          disabled={Object.keys(changes).length === 0}
          className="pm-btn-primary px-4 py-2 text-sm"
          style={saved ? { background: 'var(--success)', color: 'var(--accent-fg)' } : undefined}
        >
          <Save size={16} />
          {saved ? 'Kaydedildi' : 'Kaydet'}
        </button>
      </div>

      <p className="text-sm mb-6" style={{ color: 'var(--text-3)' }}>
        Değişiklikler kaydedilince anında uygulanır — yeniden başlatma gerekmez.
      </p>

      {errorMsg && (
        <div
          className="mb-6 px-4 py-3 rounded-xl text-sm"
          style={{
            background: 'color-mix(in srgb, var(--error) 12%, transparent)',
            border: '1px solid var(--error)',
            color: 'var(--error)',
          }}
        >
          {errorMsg}
        </div>
      )}

      {GROUP_ORDER.filter((g) => grouped[g]?.length).map((g) => (
        <div key={g} className="mb-8">
          <h2 className="pm-kicker mb-3">{g}</h2>
          <div className="flex flex-col gap-3">
            {grouped[g].map((k) => (
              <div
                key={k}
                className="pm-card flex flex-col sm:flex-row sm:items-start gap-3 sm:gap-4 px-4 py-3"
              >
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium m-0" style={{ color: 'var(--text)' }}>
                    {META[k]?.label ?? k}
                  </p>
                  <p className="text-xs mt-1 mb-0 leading-relaxed" style={{ color: 'var(--text-3)' }}>
                    {META[k]?.desc ?? ''}
                  </p>
                  <p className="text-[10px] mt-1 mb-0 font-mono" style={{ color: 'var(--text-3)', opacity: 0.7 }}>
                    {k}
                  </p>
                  {restartOnly.includes(k) && (
                    <p className="text-xs mt-0.5 mb-0" style={{ color: 'var(--warning)' }}>
                      Yeniden başlatma gerektirir
                    </p>
                  )}
                </div>
                <div className={k.startsWith('PROMPT_') ? 'w-full sm:w-3/5 sm:pt-1' : 'sm:shrink-0 sm:pt-1'}>
                  {renderInput(k)}
                </div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

function Spinner() {
  return (
    <div className="flex items-center justify-center h-32" style={{ color: 'var(--text-3)' }}>
      Yükleniyor…
    </div>
  )
}
