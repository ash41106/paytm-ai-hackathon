import { createContext, useContext, useState, type ReactNode } from 'react'

export type Lang = 'en' | 'hi'
const KEY = 'pulse.lang'

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: 'en', setLang: () => undefined })

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, set] = useState<Lang>(() => (localStorage.getItem(KEY) as Lang) || 'en')
  const setLang = (l: Lang) => { localStorage.setItem(KEY, l); document.documentElement.lang = l; set(l) }
  return <Ctx.Provider value={{ lang, setLang }}>{children}</Ctx.Provider>
}

export const useLang = () => useContext(Ctx)

/** t('Get a loan', 'लोन लें'): every string is written in both languages right where it is used. */
export function useT() {
  const { lang } = useContext(Ctx)
  return (en: string, hi: string) => (lang === 'hi' ? hi : en)
}

export function LangToggle({ dark = false }: { dark?: boolean }) {
  const { lang, setLang } = useLang()
  return (
    <div className={`flex rounded-full p-0.5 text-xs font-semibold ring-1 ${dark ? 'bg-white/10 ring-white/15' : 'bg-white ring-black/10'}`}
      role="group" aria-label="Language / भाषा">
      {(['hi', 'en'] as Lang[]).map((l) => (
        <button key={l} onClick={() => setLang(l)} aria-pressed={lang === l}
          className={`rounded-full px-3 py-1.5 transition ${lang === l
            ? (dark ? 'bg-white text-ink' : 'bg-ink text-white')
            : (dark ? 'text-white/70 hover:text-white' : 'text-ink/60 hover:text-ink')}`}>
          {l === 'hi' ? 'हिंदी' : 'English'}
        </button>
      ))}
    </div>
  )
}
