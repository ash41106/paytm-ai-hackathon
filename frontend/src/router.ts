import { useEffect, useState } from 'react'

/** Tiny hash router: #/ · #/login · #/signup · #/forgot · #/app/... · #/demo */
export function useRoute(): string {
  const get = () => window.location.hash.replace(/^#/, '') || '/'
  const [route, setRoute] = useState(get)
  useEffect(() => {
    const on = () => { setRoute(get()); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return route
}

export const go = (path: string) => { window.location.hash = path }
