import axios from 'axios'
import { useAuthStore } from '../store/authStore'

// NOT: Tüm çağrılar tam yol ('/api/v2/...') kullanır; baseURL boş.
// (baseURL '/api/v2' iken tam yollar '/api/v2/api/v2/...' olarak ikileniyordu.)
export const api = axios.create({ baseURL: '', withCredentials: true })

api.interceptors.request.use((config) => {
  const token = useAuthStore.getState().accessToken
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

let refreshing: Promise<string> | null = null

export async function refreshAccessToken(): Promise<string> {
  if (!refreshing) {
    refreshing = axios
      .post('/api/v2/auth/refresh', {}, { withCredentials: true })
      .then((r) => {
        const token: string = r.data.access_token
        const store = useAuthStore.getState()
        store.setTokens(token, r.data.username, r.data.role)
        if (r.data.theme || r.data.lang) {
          store.setPreferences(r.data.theme, r.data.lang)
        }
        return token
      })
      .finally(() => {
        refreshing = null
      })
  }
  return refreshing
}

export async function fetchWithAuth(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = useAuthStore.getState().accessToken
  if (token) headers.set('Authorization', `Bearer ${token}`)

  const res = await fetch(input, {
    ...init,
    headers,
    credentials: init.credentials ?? 'include',
  })

  if (res.status !== 401) return res

  try {
    const newToken = await refreshAccessToken()
    const retryHeaders = new Headers(init.headers)
    retryHeaders.set('Authorization', `Bearer ${newToken}`)
    return await fetch(input, {
      ...init,
      headers: retryHeaders,
      credentials: init.credentials ?? 'include',
    })
  } catch (err) {
    useAuthStore.getState().logout()
    window.location.href = '/login'
    throw err
  }
}

api.interceptors.response.use(
  (res) => res,
  async (err) => {
    const original = err.config
    // Giriş/register/refresh uçları 401 döndürdüğünde bu "oturum süresi doldu"
    // değil, gerçek bir kimlik doğrulama hatasıdır (örn. yanlış şifre). Burada
    // refresh denemek + /login'e atmak yerine hata doğrudan çağırana iletilir
    // ki LoginPage başarısız girişi uyarı olarak gösterebilsin.
    const url = original?.url || ''
    const isPreAuth = ['/api/v2/auth/login', '/api/v2/auth/register', '/api/v2/auth/refresh']
      .some((p) => url.startsWith(p))
    if (
      err.response?.status === 401 &&
      !original._retry &&
      !isPreAuth &&
      original.headers?.Authorization
    ) {
      original._retry = true
      try {
        const token = await refreshAccessToken()
        original.headers.Authorization = `Bearer ${token}`
        return api(original)
      } catch {
        useAuthStore.getState().logout()
        window.location.href = '/login'
        // ÖNEMLİ: reject dönmezse çağıran taraf undefined alır ve
        // res.data erişimi TypeError fırlatır (beyaz ekran sebebi olabilir)
        return Promise.reject(err)
      }
    }
    return Promise.reject(err)
  }
)
