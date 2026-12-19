import { useState } from 'react'
import { ArrowRight, Check, Loader2, Pill, Scissors, Shirt, ShoppingBasket, Smartphone, Store, UtensilsCrossed, ShieldCheck, Eye, Ban, Clock } from 'lucide-react'
import { api, auth, currentSession } from '../api/client'
import type { Account } from '../api/types'
import { useLang, useT } from '../i18n'
import { go } from '../router'
import { AuthShell, Err } from './Auth'

const CATS = [
  { key: 'kirana', icon: ShoppingBasket, en: 'Kirana / Grocery', hi: 'किराना / राशन' },
  { key: 'food', icon: UtensilsCrossed, en: 'Food / Tea stall', hi: 'खाना / चाय' },
  { key: 'pharmacy', icon: Pill, en: 'Medical store', hi: 'मेडिकल स्टोर' },
  { key: 'clothing', icon: Shirt, en: 'Clothes / Shoes', hi: 'कपड़े / जूते' },
  { key: 'electronics', icon: Smartphone, en: 'Mobile / Electronics', hi: 'मोबाइल / इलेक्ट्रॉनिक्स' },
  { key: 'services', icon: Scissors, en: 'Salon / Repair', hi: 'सैलून / रिपेयर' },
  { key: 'other', icon: Store, en: 'Other shop', hi: 'अन्य दुकान' },
]
const BANDS = [
  { key: 'lt50k', en: 'Up to ₹50,000', hi: '₹50,000 तक' },
  { key: '50k_1l', en: '₹50,000 – ₹1 lakh', hi: '₹50,000 – ₹1 लाख' },
  { key: '1l_3l', en: '₹1 – 3 lakh', hi: '₹1 – 3 लाख' },
  { key: '3l_10l', en: '₹3 – 10 lakh', hi: '₹3 – 10 लाख' },
  { key: 'gt10l', en: 'Above ₹10 lakh', hi: '₹10 लाख से ज़्यादा' },
]

export default function Onboarding({ account, onDone }: { account: Account | null; onDone: (a: Account) => void }) {
  const t = useT()
  const { lang } = useLang()
  const [step, setStep] = useState(account?.onboarded ? 2 : 1)
  const [business, setBusiness] = useState('')
  const [cat, setCat] = useState('')
  const [city, setCity] = useState('')
  const [band, setBand] = useState('')
  const [soundbox, setSoundbox] = useState('')
  const [acct, setAcct] = useState<Account | null>(account)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const first = (account?.name ?? '').split(' ')[0]

  const saveShop = async () => {
    setBusy(true); setErr(null)
    try {
      const r = await auth.linkBusiness({ business: business.trim(), category_key: cat, city: city.trim(), sales_band: band, ...(soundbox ? { soundbox_id: soundbox.trim() } : {}) })
      setAcct(r.account); setStep(2)
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  const consent = async () => {
    const s = currentSession()
    if (!s || !acct) return
    setBusy(true); setErr(null)
    try {
      await api.toggleConsent(s.merchantId, 'grant', lang)
      onDone(acct)
      go('/app')
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }

  if (step === 1) return (
    <AuthShell step={1} total={2} title={first ? t(`Hi ${first}, tell us about your shop`, `नमस्ते ${first} जी, अपनी दुकान के बारे में बताइए`) : t('Tell us about your shop', 'अपनी दुकान के बारे में बताइए')}
      sub={t('This takes less than a minute.', 'इसमें एक मिनट से कम लगेगा।')}>
      <form onSubmit={(e) => { e.preventDefault(); void saveShop() }} className="space-y-6">
        <label className="block">
          <span className="label">{t('Shop name', 'दुकान का नाम')}</span>
          <input data-testid="shop-name" className="field" value={business} onChange={(e) => setBusiness(e.target.value)} maxLength={80} placeholder={t('e.g. Sunita General Store', 'जैसे सुनीता जनरल स्टोर')} />
        </label>
        <div>
          <span className="label">{t('What do you sell?', 'आप क्या बेचते हैं?')}</span>
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
            {CATS.map(({ key, icon: Icon, en, hi }) => (
              <button type="button" key={key} data-testid={`cat-${key}`} onClick={() => setCat(key)} aria-pressed={cat === key}
                className={`flex flex-col items-start gap-2 rounded-2xl p-3.5 text-left text-sm font-medium ring-1 transition ${cat === key ? 'bg-lilac ring-2 ring-violet text-ink' : 'bg-white ring-black/10 text-ink/70 hover:bg-mist'}`}>
                <Icon className={`h-5 w-5 ${cat === key ? 'text-violet' : 'text-ink/40'}`} /> {t(en, hi)}
              </button>
            ))}
          </div>
        </div>
        <label className="block">
          <span className="label">{t('Town / city', 'शहर / क़स्बा')}</span>
          <input data-testid="city" className="field" value={city} onChange={(e) => setCity(e.target.value)} maxLength={60} placeholder={t('e.g. Kanpur', 'जैसे कानपुर')} />
        </label>
        <div>
          <span className="label">{t('Roughly how much do you sell in a month?', 'महीने में लगभग कितनी बिक्री होती है?')}</span>
          <div className="flex flex-wrap gap-2">
            {BANDS.map(({ key, en, hi }) => (
              <button type="button" key={key} data-testid={`band-${key}`} onClick={() => setBand(key)} aria-pressed={band === key}
                className={`rounded-full px-4 py-2.5 text-sm font-medium ring-1 transition ${band === key ? 'bg-ink text-white ring-ink' : 'bg-white text-ink/70 ring-black/10 hover:bg-mist'}`}>
                {t(en, hi)}
              </button>
            ))}
          </div>
          <p className="mt-2 text-xs text-ink/45">{t('An estimate is fine. We check the real figure from your Soundbox sales.', 'अंदाज़ा काफ़ी है। असली आंकड़ा हम Soundbox बिक्री से देखते हैं।')}</p>
        </div>
        <label className="block">
          <span className="label">{t('Soundbox ID (optional)', 'Soundbox ID (ज़रूरी नहीं)')}</span>
          <input className="field" value={soundbox} onChange={(e) => setSoundbox(e.target.value.toUpperCase())} maxLength={24} placeholder="SBX-KNP-001234" />
          <span className="mt-1 block text-xs text-ink/45">{t('Printed on the back of your Soundbox.', 'Soundbox के पीछे लिखा होता है।')}</span>
        </label>
        <Err msg={err} />
        <button data-testid="save-shop" className="btn-dark w-full"
          disabled={business.trim().length < 2 || !cat || city.trim().length < 2 || !band || (soundbox !== '' && !/^[A-Za-z0-9-]{4,24}$/.test(soundbox)) || busy}>
          {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <>{t('Continue', 'आगे बढ़ें')} <ArrowRight className="h-4 w-4" /></>}
        </button>
      </form>
    </AuthShell>
  )

  return (
    <AuthShell step={2} total={2} onBack={acct?.onboarded && !account?.onboarded ? () => setStep(1) : undefined}
      title={t('Allow us to check your sales', 'बिक्री देखने की इजाज़त दें')}
      sub={t('We need this to work out your loan limit. You stay in control.', 'लोन लिमिट निकालने के लिए यह ज़रूरी है। कंट्रोल आपके हाथ में रहता है।')}>
      <div className="space-y-3">
        {[
          [Eye, t('What we read', 'हम क्या देखेंगे'), t('Your last 90 days of Soundbox / UPI sales and payments. Nothing else: no contacts, photos or SMS.', 'पिछले 90 दिन की Soundbox / UPI बिक्री और पेमेंट। और कुछ नहीं: कॉन्टैक्ट, फ़ोटो या SMS नहीं।')],
          [ShieldCheck, t('Why', 'क्यों'), t('Only to decide your loan limit and offers. Never sold, never used for ads.', 'सिर्फ़ लोन लिमिट और ऑफ़र तय करने के लिए। न बेचा जाएगा, न विज्ञापन के लिए।')],
          [Clock, t('For how long', 'कितने समय'), t('180 days. After that we ask again.', '180 दिन। उसके बाद फिर पूछेंगे।')],
          [Ban, t('Change your mind', 'मन बदले तो'), t('Withdraw any time from Profile. We stop at once.', 'प्रोफ़ाइल से कभी भी वापस लें। हम तुरंत रुक जाएंगे।')],
        ].map(([Icon, h, b], i) => {
          const I = Icon as typeof Eye
          return (
            <div key={i} className="flex gap-3.5 rounded-2xl bg-mist p-4">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-white ring-1 ring-black/5"><I className="h-4.5 w-4.5 text-violet" /></span>
              <div><div className="text-sm font-semibold text-ink">{h as string}</div><div className="mt-0.5 text-sm leading-relaxed text-ink/60">{b as string}</div></div>
            </div>
          )
        })}
      </div>
      <Err msg={err} />
      <button data-testid="give-consent" onClick={() => void consent()} className="btn-grad mt-6 w-full" disabled={busy}>
        {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <><Check className="h-5 w-5" /> {t('Yes, I allow. Show my limit', 'हाँ, इजाज़त है। मेरी लिमिट दिखाएं')}</>}
      </button>
      <button onClick={() => go('/app')} className="btn-ghost mt-2 w-full text-sm">{t('Not now', 'अभी नहीं')}</button>
    </AuthShell>
  )
}
