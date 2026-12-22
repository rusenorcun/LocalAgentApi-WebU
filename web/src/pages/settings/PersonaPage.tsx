import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { updatePreferences } from '../../api/auth'
import { useSession } from '../../hooks/useSession'
import { errorText } from '../../lib/errors'
import { toast } from '../../components/ui/Feedback'
import { Spinner } from '../../components/ui/kit'

/** Tüm sohbetlerde geçerli kişisel talimat. Sohbete özel olanı sohbet panelindedir (QuickSettings). */
export default function PersonaPage() {
  const { t } = useTranslation()
  const { me } = useSession()
  const qc = useQueryClient()
  /** null: henüz değiştirilmedi, sunucudaki metin gösterilir */
  const [draft, setDraft] = useState<string | null>(null)
  const saved = me?.persona ?? ''
  const text = draft ?? saved

  const save = useMutation({
    mutationFn: () => updatePreferences({ persona: text }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['me'] })
      setDraft(null)
      toast(t('settings.saved'), 'success')
    },
    onError: (err) => toast(errorText(err, t('settings.saveFailed')), 'error'),
  })

  if (!me) return <Spinner />
  return (
    <>
      <textarea
        value={text}
        onChange={(e) => setDraft(e.target.value)}
        rows={12}
        aria-label={t('nav.persona')}
        placeholder={t('settings.personaPlaceholder')}
        className="pm-input text-sm resize-y leading-relaxed"
      />
      <button type="button" onClick={() => save.mutate()} disabled={text === saved || save.isPending}
        className="pm-btn-primary mt-3 px-4 py-2 text-sm">
        {t('settings.save')}
      </button>
    </>
  )
}
