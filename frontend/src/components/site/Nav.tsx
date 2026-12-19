import { PlayCircle } from 'lucide-react'
import { LangToggle, useT } from '../../i18n'
import { go } from '../../router'

export function Logo({ dark = false, small = false }: { dark?: boolean; small?: boolean }) {
  return (
    <a href="#/" className="flex items-center gap-2" aria-label="PulseCredit home">
      <span className={`grid place-items-center rounded-xl grad-violet ${small ? 'h-8 w-8' : 'h-9 w-9'}`}>
        <svg viewBox="0 0 32 32" className="h-5 w-5"><path d="M4 17h6l3-8 5 14 3-6h7" stroke="#fff" strokeWidth="3.2" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </span>
      <span className={`text-[17px] font-semibold tracking-tight ${dark ? 'text-white' : 'text-ink'}`}>
        Pulse<span className="text-violet">Credit</span>
        <span className={`ml-1.5 align-middle text-[10px] font-medium ${dark ? 'text-white/50' : 'text-ink/40'}`}>by Paytm</span>
      </span>
    </a>
  )
}

export function DemoButton({ dark = false }: { dark?: boolean }) {
  const t = useT()
  return (
    <a href="#/demo" data-testid="nav-demo"
      className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-semibold ring-1 transition ${dark
        ? 'bg-white/5 text-white ring-white/20 hover:bg-white/10' : 'bg-lilac text-violet-2 ring-violet/20 hover:bg-lilac-2'}`}>
      <PlayCircle className="h-4 w-4" /> {t('Try demo', 'डेमो देखें')}
    </a>
  )
}

/** Public site navbar (landing + auth pages). */
export default function Nav({ dark = false }: { dark?: boolean }) {
  const t = useT()
  return (
    <header className={`relative z-20 ${dark ? '' : 'border-b border-black/5 bg-white/80 backdrop-blur'}`}>
      <div className="mx-auto flex max-w-6xl items-center gap-3 px-5 py-4">
        <Logo dark={dark} />
        <nav className={`ml-8 hidden gap-6 text-sm md:flex ${dark ? 'text-white/70' : 'text-ink/60'}`}>
          <a href="#/" onClick={(e) => { e.preventDefault(); go('/'); setTimeout(() => document.getElementById('how')?.scrollIntoView({ behavior: 'smooth' }), 50) }} className="hover:opacity-100">{t('How it works', 'कैसे काम करता है')}</a>
          <a href="#/" onClick={(e) => { e.preventDefault(); go('/'); setTimeout(() => document.getElementById('products')?.scrollIntoView({ behavior: 'smooth' }), 50) }}>{t('Products', 'प्रोडक्ट')}</a>
          <a href="#/" onClick={(e) => { e.preventDefault(); go('/'); setTimeout(() => document.getElementById('trust')?.scrollIntoView({ behavior: 'smooth' }), 50) }}>{t('Safety', 'सुरक्षा')}</a>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <DemoButton dark={dark} />
          <span className="hidden sm:block"><LangToggle dark={dark} /></span>
          <a href="#/login" className={`hidden rounded-full px-4 py-2 text-sm font-semibold ring-1 sm:inline-flex ${dark ? 'text-white ring-white/25 hover:bg-white/10' : 'text-ink ring-black/10 hover:bg-black/5'}`}>
            {t('Log in', 'लॉग इन')}
          </a>
          <a href="#/signup" className={`rounded-full px-4 py-2 text-sm font-semibold ${dark ? 'bg-white text-ink hover:bg-white/90' : 'bg-ink text-white hover:bg-ink-2'}`}>
            {t('Sign up', 'साइन अप')}
          </a>
        </div>
      </div>
    </header>
  )
}
