import { useEffect, useState } from 'react'
import { ArrowLeft, FlaskConical, Loader2 } from 'lucide-react'
import { auth, currentSession, endSession, onSessionExpired, setDemoMode } from './api/client'
import type { Account } from './api/types'
import { LangProvider, useT } from './i18n'
import { go, useRoute } from './router'
import Landing from './pages/Landing'
import { Forgot, Login, Signup } from './pages/Auth'
import Onboarding from './pages/Onboarding'
import MerchantApp from './pages/MerchantApp'
import DemoApp from './App'

export default function Root() {
  return <LangProvider><Router /></LangProvider>
}

function Router() {
  const route = useRoute()
  const path = route.split('?')[0]
  const demo = path.startsWith('/demo')
  setDemoMode(demo)
  useEffect(() => { onSessionExpired(() => go('/login')) }, [])

  if (demo) return <Demo />
  if (path === '/login') return <Login />
  if (path === '/signup') return <Signup />
  if (path === '/forgot') return <Forgot />
  if (path.startsWith('/app') || path === '/onboarding') return <Private path={path} />
  return <Landing />
}

/** Signed-in area: loads the account, sends a new user to onboarding, everyone else to the app. */
function Private({ path }: { path: string }) {
  const [account, setAccount] = useState<Account | null>(null)
  const [ready, setReady] = useState(false)
  const session = currentSession()
  useEffect(() => {
    if (!session) { go('/login'); return }
    auth.me().then((m) => { setAccount(m.account ?? null); setReady(true) }).catch(() => { endSession(); go('/login') })
  }, [session?.token]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!session || !ready) return <div className="grid min-h-screen place-items-center"><Loader2 className="h-8 w-8 animate-spin text-violet" /></div>
  if (!account) { endSession(); go('/login'); return null }
  if (path === '/onboarding' || !account.onboarded) return <Onboarding account={account} onDone={setAccount} />
  return <MerchantApp route={path} account={account} />
}

/** The demo: sample shops, the risk console and the guided tour, clearly marked as not a real account. */
function Demo() {
  const t = useT()
  return (
    <div>
      <div className="sticky top-0 z-40 flex flex-wrap items-center gap-3 bg-gradient-to-r from-violet-700 to-pink-600 px-4 py-2 text-sm text-white">
        <FlaskConical className="h-4 w-4" />
        <b>{t('Demo mode', 'डेमो मोड')}</b>
        <span className="text-white/80">{t('Sample shops and staff views with test data. Nothing here is a real account.', 'नमूना दुकानें और स्टाफ़ व्यू, टेस्ट डेटा के साथ। यहाँ कुछ भी असली खाता नहीं है।')}</span>
        <a href="#/" data-testid="exit-demo" className="ml-auto inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs font-semibold hover:bg-white/25">
          <ArrowLeft className="h-3.5 w-3.5" /> {t('Exit demo', 'डेमो से बाहर')}
        </a>
      </div>
      <DemoApp />
    </div>
  )
}
