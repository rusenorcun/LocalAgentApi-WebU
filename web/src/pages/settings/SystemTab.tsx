import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Bell, Download, Loader2, Volume2 } from 'lucide-react'
import { useAuthStore } from '../../store/authStore'
import { useTheme } from '../../hooks/useTheme'
import { useUIStore } from '../../store/uiStore'
import { exportUserData, updatePreferences } from '../../api/auth'
import { playCompletionChime, requestBrowserNotificationPermission } from '../../lib/notifications'
import { toast } from '../../components/ui/Feedback'

// Sistem ayarları: tema + dil + sohbet alanı düzeni. /settings/system
export default function SystemTab() {
  const { t, i18n } = useTranslation()
  const { username, lang, setLang } = useAuthStore()
  const { theme, setTheme } = useTheme()
  const chatGapPercent = useUIStore((s) => s.chatGapPercent)
  const composerGapPercent = useUIStore((s) => s.composerGapPercent)
  const setChatGapPercent = useUIStore((s) => s.setChatGapPercent)
  const setComposerGapPercent = useUIStore((s) => s.setComposerGapPercent)
  const resetChatGaps = useUIStore((s) => s.resetChatGaps)
  const notifyOnComplete = useUIStore((s) => s.notifyOnComplete)
  const setNotifyOnComplete = useUIStore((s) => s.setNotifyOnComplete)
  const soundOnComplete = useUIStore((s) => s.soundOnComplete)
  const setSoundOnComplete = useUIStore((s) => s.setSoundOnComplete)
  const [exporting, setExporting] = useState(false)

  const toggleNotify = async (next: boolean) => {
    if (next) {
      const perm = await requestBrowserNotificationPermission()
      if (perm === 'denied') {
        toast('Tarayıcı bildirim izni reddedilmiş; tarayıcı ayarlarından izin verebilirsiniz.', 'warning')
      } else if (perm === 'unsupported') {
        toast('Bu tarayıcı masaüstü bildirimlerini desteklemiyor.', 'info')
      }
    }
    setNotifyOnComplete(next)
  }

  const handleExportAll = async () => {
    if (exporting) return
    setExporting(true)
    try {
      const res = await exportUserData()
      const blob = new Blob([res.data], { type: 'application/json;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      const day = new Date().toISOString().slice(0, 10)
      a.href = url
      a.download = `localagent-backup-${username || 'user'}-${day}.json`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
      toast('Kişisel yedek indirildi', 'success')
    } catch (err: any) {
      toast(err?.response?.data?.detail || 'Yedek indirilemedi', 'error')
    } finally {
      setExporting(false)
    }
  }

  const changeTheme = (tVal: string) => {
    setTheme(tVal)
    updatePreferences({ theme: tVal }).catch((err: any) => {
      toast(err?.response?.data?.detail || 'Tema tercihi sunucuya kaydedilemedi', 'error')
    })
  }

  const changeLang = (l: string) => {
    setLang(l)
    i18n.changeLanguage(l)
    updatePreferences({ lang: l })
      .then(() => toast('Dil tercihi güncellendi', 'success', 2000))
      .catch((err: any) => {
        toast(err?.response?.data?.detail || 'Dil tercihi sunucuya kaydedilemedi', 'error')
      })
  }

  return (
    <div className="pm-card p-5 w-full">
      <h1 className="text-lg font-semibold mb-5" style={{ color: 'var(--text)' }}>
        {t('settings.system')}
      </h1>

      {/* Tema */}
      <p className="pm-kicker mb-2">{t('settings.theme')}</p>
      <div
        className="flex gap-1.5 p-1 rounded-[10px] mb-5 max-w-md"
        style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}
      >
        {['system', 'light', 'dark'].map((tVal) => (
          <button
            key={tVal}
            type="button"
            onClick={() => changeTheme(tVal)}
            className="flex-1 text-[13px] font-medium py-1.5 rounded-lg transition-all cursor-pointer"
            style={{
              background: theme === tVal ? 'var(--accent)' : 'transparent',
              color: theme === tVal ? 'var(--accent-fg)' : 'var(--text-2)',
              border: 'none',
            }}
          >
            {t(`settings.${tVal}`)}
          </button>
        ))}
      </div>

      {/* Dil */}
      <p className="pm-kicker mb-2">{t('settings.language')}</p>
      <div
        className="flex gap-1.5 p-1 rounded-[10px] mb-6 max-w-md"
        style={{ background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}
      >
        {['tr', 'en'].map((l) => (
          <button
            key={l}
            type="button"
            onClick={() => changeLang(l)}
            className="flex-1 text-[13px] font-medium py-1.5 rounded-lg transition-all cursor-pointer"
            style={{
              background: lang === l ? 'var(--accent)' : 'transparent',
              color: lang === l ? 'var(--accent-fg)' : 'var(--text-2)',
              border: 'none',
              fontFamily: 'var(--font-mono)',
            }}
          >
            {l.toUpperCase()}
          </button>
        ))}
      </div>

      {/* Genel Sayfa & Sohbet Düzeni ve Boşluk Ayarları */}
      <div className="pt-5" style={{ borderTop: '1px solid var(--border)' }}>
        <p className="pm-kicker mb-2">Genel Sayfa &amp; Sohbet Alanı Genişlik Ayarları</p>
        <p className="text-xs mb-4" style={{ color: 'var(--text-2)' }}>
          Tüm sayfaların (Sohbet, Ayarlar, MCP, Kullanıcılar, Modeller, Monitör vb.) ve sohbet mesaj kutusunun ekran
          kenarlarından bırakacağı sağ-sol boşluk oranlarını (gap) belirleyin. Tüm bileşenler bu ayara göre hizalanarak
          ortalanır.
        </p>

        {/* 1. Genel Sayfalar & Sohbet Alanı */}
        <div
          className="mb-4 p-3.5 rounded-[12px]"
          style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
        >
          <div className="flex flex-wrap items-center justify-between gap-1 text-xs mb-1.5" style={{ color: 'var(--text)' }}>
            <span className="font-semibold">Genel Sayfa &amp; Sohbet Alanı Genişliği</span>
            <span className="font-mono font-bold tabular-nums" style={{ color: 'var(--accent)' }}>
              Boşluk: %{chatGapPercent} (İçerik Genişliği: %{100 - chatGapPercent * 2})
            </span>
          </div>
          <p className="text-[11px] mb-2.5" style={{ color: 'var(--text-3)' }}>
            Sohbet mesajları, Modeller, Kullanıcılar, MCP, Ayarlar vb. tüm ekranlardaki bileşenlerin genişliği.
          </p>
          <input
            type="range"
            min="0"
            max="25"
            step="1"
            value={chatGapPercent}
            onChange={(e) => setChatGapPercent(parseInt(e.target.value, 10))}
            className="w-full cursor-pointer"
          />
          <div className="text-[10px] flex justify-between mt-1 font-mono" style={{ color: 'var(--text-3)' }}>
            <span>%0 (Tam Genişlik)</span>
            <span style={{ color: chatGapPercent === 8 ? 'var(--accent)' : 'inherit' }}>Varsayılan: %8</span>
            <span>%25</span>
          </div>
        </div>

        {/* 2. Mesaj Yazma Kutusu */}
        <div
          className="mb-4 p-3.5 rounded-[12px]"
          style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
        >
          <div className="flex flex-wrap items-center justify-between gap-1 text-xs mb-1.5" style={{ color: 'var(--text)' }}>
            <span className="font-semibold">Mesaj Yazma Kutusu (Input - Kompakt)</span>
            <span className="font-mono font-bold tabular-nums" style={{ color: 'var(--accent)' }}>
              Boşluk: %{composerGapPercent} (Genişlik: %{100 - composerGapPercent * 2})
            </span>
          </div>
          <p className="text-[11px] mb-2.5" style={{ color: 'var(--text-3)' }}>
            Altta yüzen mesaj yazma kutusunun genişliği. Sohbet alanından daha derli toplu ve ortalı durur.
          </p>
          <input
            type="range"
            min="0"
            max="35"
            step="1"
            value={composerGapPercent}
            onChange={(e) => setComposerGapPercent(parseInt(e.target.value, 10))}
            className="w-full cursor-pointer"
          />
          <div className="text-[10px] flex justify-between mt-1 font-mono" style={{ color: 'var(--text-3)' }}>
            <span>%0 (Tam Genişlik)</span>
            <span style={{ color: composerGapPercent === 12 ? 'var(--accent)' : 'inherit' }}>Varsayılan: %12</span>
            <span>%35</span>
          </div>
        </div>

        <button
          type="button"
          onClick={() => {
            resetChatGaps()
            toast('Sayfa boşlukları varsayılanlara sıfırlandı', 'info', 2000)
          }}
          className="pm-btn-ghost text-xs px-3.5 py-2"
        >
          Varsayılanlara Sıfırla (Genel Sayfalar: %8, Input: %12)
        </button>
      </div>

      {/* Bildirimler & Geri Bildirim */}
      <div className="pt-5 mt-5" style={{ borderTop: '1px solid var(--border)' }}>
        <p className="pm-kicker mb-2">BİLDİRİMLER &amp; GERİ BİLDİRİM</p>
        <div className="space-y-2.5 max-w-md">
          <label
            className="flex items-center justify-between gap-3 p-3 rounded-[10px] cursor-pointer"
            style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <Bell size={15} className="shrink-0" style={{ color: 'var(--accent)' }} />
              <div className="min-w-0">
                <div className="text-xs font-semibold" style={{ color: 'var(--text)' }}>
                  Arka Plan Bildirimi
                </div>
                <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                  Sekme arka plandayken yanıt bitince masaüstü bildirimi göster
                </div>
              </div>
            </div>
            <input
              type="checkbox"
              checked={notifyOnComplete}
              onChange={(e) => toggleNotify(e.target.checked)}
            />
          </label>

          <div
            className="flex items-center justify-between gap-3 p-3 rounded-[10px]"
            style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
          >
            <label className="flex items-center gap-2.5 flex-1 min-w-0 cursor-pointer">
              <Volume2 size={15} className="shrink-0" style={{ color: 'var(--accent)' }} />
              <div className="min-w-0">
                <div className="text-xs font-semibold" style={{ color: 'var(--text)' }}>
                  Tamamlanma Sesi
                </div>
                <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                  Uzun model yanıtları tamamlandığında hafif bir zil çal
                </div>
              </div>
              <input
                type="checkbox"
                className="ml-auto"
                checked={soundOnComplete}
                onChange={(e) => setSoundOnComplete(e.target.checked)}
              />
            </label>
            <button
              type="button"
              onClick={playCompletionChime}
              className="pm-btn-ghost px-2.5 py-1 text-[11px] shrink-0"
            >
              Test
            </button>
          </div>
        </div>
      </div>

      {/* Kişisel Veri Yedekleme */}
      <div className="pt-5 mt-5" style={{ borderTop: '1px solid var(--border)' }}>
        <p className="pm-kicker mb-2">KİŞİSEL VERİ YEDEKLEME</p>
        <p className="text-xs mb-3 max-w-lg" style={{ color: 'var(--text-2)' }}>
          Tüm sohbetlerini, projelerini, kayıtlı istem şablonlarını, yer imlerini ve özetlerini tek bir taşınabilir JSON dosyası olarak indir.
        </p>
        <button
          type="button"
          onClick={handleExportAll}
          disabled={exporting}
          className="pm-btn-primary px-4 py-2 text-xs"
        >
          {exporting ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />}
          {exporting ? 'Hazırlanıyor…' : 'Tüm Verilerimi İndir (JSON)'}
        </button>
      </div>
    </div>
  )
}
