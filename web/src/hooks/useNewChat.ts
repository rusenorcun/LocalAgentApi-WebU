import { useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { createChat } from '../api/chats'
import { toast } from '../components/ui/Feedback'
import { errorText } from '../lib/errors'

/** Yeni sohbet açar. `prompt` verilirse sohbet açılınca kendiliğinden gönderilir (bkz. Composer). */
export function useNewChat() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const qc = useQueryClient()

  return useCallback(async (opts: { title?: string; model?: string; projectId?: string; prompt?: string } = {}) => {
    try {
      const { data } = await createChat(opts.title || t('chat.newChat'), opts.model || undefined, opts.projectId || undefined)
      if (opts.prompt) {
        sessionStorage.setItem('pending-initial-prompt', JSON.stringify({ chatId: data.id, content: opts.prompt }))
      }
      qc.invalidateQueries({ queryKey: ['chats'] })
      if (opts.projectId) qc.invalidateQueries({ queryKey: ['projects'] })
      navigate(`/chat/${data.id}`)
    } catch (err) {
      toast(errorText(err, t('chat.welcome.createFailed')), 'error')
    }
  }, [navigate, qc, t])
}
