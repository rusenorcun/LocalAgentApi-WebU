import { Component, Suspense, useEffect, useState, type ReactNode } from 'react'
import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { refreshAccessToken } from './api/client'
import { useAuthStore } from './store/authStore'
import { useTheme } from './hooks/useTheme'
import { FeedbackViewport } from './components/ui/Feedback'
import { lazyPage } from './app/lazyPage'
import { PAGES } from './app/navigation'
import LandingPage from './pages/LandingPage'
import LoginPage from './pages/LoginPage'

// Panel sayfaları app/navigation.tsx kaydından gelir; burada yalnızca panel dışındakiler var.
const OnboardingPage = lazyPage(() => import('./pages/OnboardingPage'))
const DocsPage = lazyPage(() => import('./pages/DocsPage'))
const PanelLayout = lazyPage(() => import('./layouts/PanelLayout'))

function PageFallback() {
  return (
    <div style={{ minHeight: '60vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <span className="text-sm" style={{ color: 'var(--text-3)' }}>Yükleniyor…</span>
    </div>
  )
}

// Render hatalarında beyaz ekran yerine anlaşılır mesaj + geri dönüş.
class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: Error) { return { error } }
  render() {
    if (this.state.error) {
      return (
        <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center',
                      justifyContent: 'center', background: 'var(--bg)', padding: 16 }}>
          <div style={{ maxWidth: 480, textAlign: 'center', background: 'var(--surface)',
                        border: '1px solid var(--border)', borderRadius: 12, padding: 32 }}>
            <h2 style={{ color: 'var(--text)', fontSize: 18, marginBottom: 8 }}>Bir şeyler ters gitti</h2>
            <p style={{ color: 'var(--text-3)', fontSize: 12, fontFamily: 'var(--font-mono)',
                        wordBreak: 'break-word', marginBottom: 16 }}>
              {this.state.error.message}
            </p>
            <button
              onClick={() => { this.setState({ error: null }); window.location.href = '/' }}
              style={{ background: 'var(--accent)', color: 'var(--accent-fg)', border: 'none',
                       borderRadius: 8, padding: '10px 20px', fontWeight: 600, cursor: 'pointer' }}>
              Ana sayfaya dön
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}

function RequireAuth({ children }: { children: React.ReactNode }) {
  const token = useAuthStore((s) => s.accessToken)
  // G2: token artık localStorage'da tutulmadığı için sayfa yenilenince boştur.
  // Login'e atmadan önce httpOnly refresh cookie ile sessizce yeni token dene.
  const [checking, setChecking] = useState(!token)
  useEffect(() => {
    if (token) return
    let cancelled = false
    refreshAccessToken()
      .catch(() => {})
      .finally(() => { if (!cancelled) setChecking(false) })
    return () => { cancelled = true }
  }, [token])
  if (token) return <>{children}</>
  if (checking) return <PageFallback />
  return <Navigate to="/login" replace />
}

// Panel (giriş gerektiren) rotalarını tek bir PanelLayout kabuğuyla sarar;
// onboarding tamamlanmadıysa oraya yönlendirir. Ayrı bir bileşen olarak
// tanımlanır ki her alt rota geçişinde localStorage kontrolü yeniden çalışsın.
function RequirePanel({ children }: { children: ReactNode }) {
  const onboarded = localStorage.getItem('onboarded')
  return (
    <RequireAuth>
      {!onboarded ? <Navigate to="/onboarding" replace /> : <>{children}</>}
    </RequireAuth>
  )
}

/** Eski adresten yeni sayfaya; sorgu parametreleri korunur. */
function Redirect({ to }: { to: string }) {
  const { search, hash } = useLocation()
  return <Navigate to={to + search + hash} replace />
}

export default function App() {
  useTheme()

  return (
    <ErrorBoundary>
      <Suspense fallback={<PageFallback />}>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/docs" element={<DocsPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/onboarding" element={<OnboardingPage />} />

          <Route element={<RequirePanel><PanelLayout /></RequirePanel>}>
            {PAGES.flatMap(({ path, routes = [], component: Page }) =>
              [path, ...routes].map((p) => <Route key={p} path={p} element={<Page />} />))}
          </Route>
          {PAGES.flatMap(({ path, aliases = [] }) =>
            aliases.map((old) => <Route key={old} path={old} element={<Redirect to={path} />} />))}

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
      <FeedbackViewport />
    </ErrorBoundary>
  )
}
