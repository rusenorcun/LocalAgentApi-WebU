import { useCallback } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getMe, type Feature } from '../api/auth'
import { useAuthStore } from '../store/authStore'

/** Oturumdaki kullanıcı ve yetkileri. Sayfalar rol/bayrak yorumlamaz, yalnızca `can(...)` sorar. */
export function useSession() {
  const username = useAuthStore((s) => s.username)
  const token = useAuthStore((s) => s.accessToken)
  const { data: me, isPending } = useQuery({
    queryKey: ['me'],
    queryFn: () => getMe().then((r) => r.data),
    staleTime: 60_000,
    enabled: !!token,
  })
  const can = useCallback((feature?: Feature) => !feature || Boolean(me?.features.includes(feature)), [me])
  return { username, me, can, ready: !isPending }
}
