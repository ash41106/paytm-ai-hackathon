import { useState } from 'react'
import {
  ArrowRight, BadgeCheck, CalendarHeart, FileText, HandCoins, Languages, Lock, PhoneCall, ShieldCheck, Smartphone, Sprout, TrendingUp, Undo2, Wallet,
} from 'lucide-react'
import Nav, { DemoButton, Logo } from '../components/site/Nav'
import { useT } from '../i18n'
import { go } from '../router'

export default function Landing() {
  const t = useT()
  const [mobile, setMobile] = useState('')
  const valid = /^[6-9]\d{9}$/.test(mobile)
  const start = () => go(`/signup${valid ? `?m=${mobile}` : ''}`)

  return (
    <div className="bg-white">
      {/* ---------------- hero ---------------- */}
      <section className="hero-ink relative overflow-hidden pb-24 md:pb-36">
        <Nav dark />
        <div className="relative mx-auto max-w-4xl px-5 pt-12 text-center md:pt-20">
          <div className="mx-auto mb-6 inline-flex items-center gap-2 rounded-full bg-white/5 px-3.5 py-1.5 text-xs text-white/70 ring-1 ring-white/10">
            <ShieldCheck className="h-3.5 w-3.5 text-pink" /> {t('Loans from RBI-registered NBFCs · Paytm is the service provider', 'RBI रजिस्टर्ड NBFC से लोन · Paytm सर्विस प्रोवाइडर है')}
          </div>
          <h1 className="headline text-[40px] leading-[1.05] text-white md:text-[68px]">
            {t('A loan that moves', 'ऐसा लोन जो आपकी')}<br />{t('with your sales', 'बिक्री के साथ चले')}
          </h1>
          <p className="mx-auto mt-5 max-w-xl text-[15px] leading-relaxed text-white/65 md:text-base">
            {t('No sale today? No payment today. Repay a small share of each day\'s Soundbox sales, with no penalty on slow days.',
               'आज बिक्री नहीं? तो आज किस्त नहीं। हर दिन की Soundbox बिक्री का छोटा हिस्सा चुकाइए, कम बिक्री वाले दिन कोई पेनल्टी नहीं।')}
          </p>
          <form onSubmit={(e) => { e.preventDefault(); start() }}
            className="mx-auto mt-8 flex max-w-md items-center gap-2 rounded-full bg-white/10 p-1.5 ring-1 ring-white/15 backdrop-blur">
            <span className="pl-4 text-sm text-white/50">+91</span>
            <input inputMode="numeric" maxLength={10} value={mobile} onChange={(e) => setMobile(e.target.value.replace(/\D/g, ''))}
              placeholder={t('Your mobile number', 'आपका मोबाइल नंबर')} aria-label={t('Mobile number', 'मोबाइल नंबर')}
              className="min-w-0 flex-1 bg-transparent py-2 text-[15px] text-white placeholder:text-white/40 outline-none" />
            <button className="btn-grad !px-5 !py-2.5 text-sm" data-testid="hero-cta">
              {t('Check my limit', 'मेरी लिमिट देखें')} <ArrowRight className="h-4 w-4" />
            </button>
          </form>
          <p className="mt-3 text-xs text-white/40">{t('Free · 2 minutes · no effect on your CIBIL score to check', 'मुफ़्त · 2 मिनट · देखने से CIBIL स्कोर पर कोई असर नहीं')}</p>
        </div>

        {/* floating product cards */}
        <div className="relative mx-auto mt-14 hidden max-w-5xl grid-cols-4 items-end gap-4 px-5 md:grid">
          <div className="glass floaty p-4">
            <div className="flex items-end gap-1.5 h-24">
              {[38, 52, 30, 64, 46, 88, 70].map((h, i) => (
                <div key={i} className="flex-1 rounded-t-md" style={{ height: `${h}%`, background: i === 5 ? 'linear-gradient(#8b5cf6,#ec4899)' : '#ede4ff' }} />
              ))}
            </div>
            <div className="mt-2 flex justify-between text-[10px] text-ink/40"><span>{t('Mon', 'सोम')}</span><span>{t('Sun', 'रवि')}</span></div>
            <div className="mt-2 text-xs font-semibold text-ink">{t('Your weekly sales', 'आपकी हफ़्ते की बिक्री')}</div>
          </div>
          <div className="glass floaty-2 p-4">
            <div className="text-[11px] text-ink/50">{t('Today\'s repayment', 'आज की किस्त')}</div>
            <div className="mt-1 text-2xl font-semibold text-ink">₹412</div>
            <div className="mt-1 text-[11px] text-ink/50">{t('8% of ₹5,150 sales', '₹5,150 बिक्री का 8%')}</div>
            <div className="mt-3 rounded-xl bg-emerald-50 px-2.5 py-1.5 text-[11px] font-medium text-emerald-700">{t('No sale = ₹0 that day', 'बिक्री नहीं = उस दिन ₹0')}</div>
          </div>
          <div className="glass floaty p-4 -mb-6">
            <div className="flex items-center justify-between">
              <span className="grid h-8 w-8 place-items-center rounded-lg bg-lilac"><Wallet className="h-4 w-4 text-violet" /></span>
              <span className="rounded-full bg-lilac px-2 py-0.5 text-[10px] font-semibold text-violet-2">{t('Pre-approved', 'प्री-अप्रूव्ड')}</span>
            </div>
            <div className="mt-3 text-[11px] text-ink/50">{t('You can get up to', 'आपको मिल सकता है')}</div>
            <div className="text-[26px] font-semibold tracking-tight text-ink">₹60,000</div>
            <div className="mt-2 h-1.5 rounded-full bg-lilac"><div className="h-full w-3/5 rounded-full grad-violet" /></div>
            <div className="mt-1.5 text-[10px] text-ink/40">{t('Next level: ₹90,000', 'अगला लेवल: ₹90,000')}</div>
          </div>
          <div className="glass floaty-2 p-4">
            <div className="flex items-center gap-2 text-[11px] font-semibold text-amber-700">
              <CalendarHeart className="h-4 w-4" /> {t('Heads-up in 4 days', '4 दिन में ध्यान दें')}
            </div>
            <div className="mt-2 text-xs leading-snug text-ink/70">{t('Supplier payment is due. Take a', 'सप्लायर का पेमेंट आने वाला है।')}</div>
            <div className="mt-1 text-lg font-semibold text-ink">{t('₹0-fee Bridge', '₹0 फ़ीस वाला ब्रिज')}</div>
            <div className="mt-2 inline-flex rounded-full bg-ink px-3 py-1 text-[11px] font-semibold text-white">{t('See offer', 'ऑफ़र देखें')}</div>
          </div>
        </div>
      </section>

      {/* ---------------- promise tiles ---------------- */}
      <section className="mx-auto grid max-w-6xl items-center gap-10 px-5 py-20 md:grid-cols-2">
        <div>
          <h2 className="headline text-4xl leading-tight md:text-5xl">{t('Built for the dukaan,', 'दुकान के लिए बना,')}<br />{t('not the bank', 'बैंक के लिए नहीं')}</h2>
          <p className="mt-4 max-w-md text-ink/60">
            {t('Your Soundbox already knows how your shop does. We use those sales, with your permission, so you don\'t need ITR, salary slips or a guarantor.',
               'आपका Soundbox पहले से जानता है कि दुकान कैसी चल रही है। आपकी इजाज़त से हम वही बिक्री देखते हैं, इसलिए ITR, सैलरी स्लिप या गारंटर की ज़रूरत नहीं।')}
          </p>
          <a href="#/signup" className="btn-dark mt-7">{t('Get started', 'शुरू करें')} <ArrowRight className="h-4 w-4" /></a>
        </div>
        <div className="grad-card rounded-[32px] p-6 md:p-8">
          <div className="grid grid-cols-2 gap-4">
            {[
              ['₹0', t('repayment on a no-sale day', 'बिना बिक्री वाले दिन किस्त')],
              ['2 min', t('to see your limit', 'में अपनी लिमिट देखें')],
              ['₹0', t('hidden charges: every rupee shown first', 'छुपे चार्ज: हर रुपया पहले दिखाया जाता है')],
              [t('3 days', '3 दिन'), t('to change your mind, free', 'मन बदलने के लिए, मुफ़्त')],
            ].map(([big, small]) => (
              <div key={small} className="rounded-2xl bg-ink p-5 text-white">
                <div className="text-3xl font-semibold tracking-tight">{big}</div>
                <div className="mt-1 text-xs leading-snug text-white/60">{small}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ---------------- how it works ---------------- */}
      <section id="how" className="bg-lilac/60 py-20">
        <div className="mx-auto max-w-6xl px-5">
          <h2 className="headline text-center text-4xl md:text-5xl">{t('Three steps. That\'s it.', 'बस तीन कदम।')}</h2>
          <div className="mt-12 grid gap-5 md:grid-cols-3">
            {[
              [Smartphone, t('Sign up with your mobile', 'मोबाइल नंबर से साइन अप'), t('OTP on your phone, then set a 4-digit MPIN.', 'फ़ोन पर OTP, फिर 4 अंकों का MPIN बनाइए।')],
              [BadgeCheck, t('Tell us about your shop', 'अपनी दुकान के बारे में बताइए'), t('Shop name, type and city. Allow us to read your Soundbox sales.', 'दुकान का नाम, काम और शहर। Soundbox बिक्री देखने की इजाज़त दीजिए।')],
              [HandCoins, t('See your limit, take what you need', 'लिमिट देखिए, जितना चाहिए लीजिए'), t('Pick the amount, read every charge in Hindi, sign with OTP.', 'रकम चुनिए, हर चार्ज हिंदी में पढ़िए, OTP से साइन कीजिए।')],
            ].map(([Icon, title, sub], i) => {
              const I = Icon as typeof Smartphone
              return (
                <div key={i} className="tile p-7">
                  <div className="flex items-center gap-3">
                    <span className="grid h-11 w-11 place-items-center rounded-2xl grad-violet"><I className="h-5 w-5 text-white" /></span>
                    <span className="text-sm font-semibold text-violet">{t('Step', 'कदम')} {i + 1}</span>
                  </div>
                  <div className="mt-5 text-lg font-semibold text-ink">{title as string}</div>
                  <div className="mt-1.5 text-sm leading-relaxed text-ink/60">{sub as string}</div>
                </div>
              )
            })}
          </div>
        </div>
      </section>

      {/* ---------------- products ---------------- */}
      <section id="products" className="mx-auto max-w-6xl px-5 py-20">
        <h2 className="headline text-center text-4xl md:text-5xl">{t('Credit that shows up', 'ज़रूरत के वक़्त')}<br />{t('at the right moment', 'सही क्रेडिट')}</h2>
        <div className="mt-12 grid gap-5 md:grid-cols-2">
          <Product grad icon={TrendingUp} title={t('Flex loan', 'फ़्लेक्स लोन')}
            text={t('Repay a small % of each day\'s sales, with a daily cap. Slow day? The rest moves forward, no penalty.',
                    'हर दिन की बिक्री का छोटा % चुकाइए, रोज़ की ऊपरी सीमा के साथ। कम बिक्री? बाकी आगे बढ़ जाता है, कोई पेनल्टी नहीं।')} />
          <Product icon={CalendarHeart} title={t('Bridge before a cash crunch', 'पैसों की तंगी से पहले ब्रिज')}
            text={t('We look 14 days ahead. If a supplier payment will leave you short, we offer a ₹0-fee Bridge 2 days early.',
                    'हम 14 दिन आगे देखते हैं। अगर सप्लायर पेमेंट से पैसे कम पड़ेंगे, तो 2 दिन पहले ₹0 फ़ीस वाला ब्रिज देते हैं।')} />
          <Product icon={Sprout} title={t('A limit that grows with you', 'आपके साथ बढ़ने वाली लिमिट')}
            text={t('See exactly what unlocks the next level. Sales dip? Your progress is paused, never lost.',
                    'साफ़ दिखता है कि अगला लेवल कैसे मिलेगा। बिक्री कम हुई? प्रगति रुकती है, खोती नहीं।')} />
          <Product grad icon={FileText} title={t('Every charge, in your language', 'हर चार्ज, आपकी भाषा में')}
            text={t('A one-page Key Fact Statement in Hindi or English: total cost, worst case, and who the lender is.',
                    'हिंदी या अंग्रेज़ी में एक पेज का Key Fact Statement: कुल ख़र्च, सबसे बुरी स्थिति, और लोन देने वाला कौन है।')} />
        </div>
      </section>

      {/* ---------------- trust ---------------- */}
      <section id="trust" className="bg-mist py-20">
        <div className="mx-auto max-w-6xl px-5">
          <h2 className="headline text-center text-4xl md:text-5xl">{t('Your money, your data,', 'आपका पैसा, आपका डेटा,')}<br />{t('your choice', 'आपकी मर्ज़ी')}</h2>
          <div className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              [ShieldCheck, t('RBI rules followed', 'RBI के नियमों का पालन'), t('Loans come from RBI-registered NBFCs, straight to your bank account.', 'लोन RBI रजिस्टर्ड NBFC से, सीधे आपके बैंक खाते में।')],
              [Lock, t('Data only with permission', 'डेटा सिर्फ़ इजाज़त से'), t('We read only Soundbox sales, only for credit. Withdraw any time.', 'सिर्फ़ Soundbox बिक्री, सिर्फ़ लोन के लिए। कभी भी इजाज़त वापस लें।')],
              [Undo2, t('3-day cooling-off', '3 दिन का कूलिंग-ऑफ़'), t('Return the money in 3 days and pay only for the days used.', '3 दिन में पैसे लौटाइए, सिर्फ़ इस्तेमाल किए दिनों का ब्याज।')],
              [Languages, t('Help in Hindi', 'हिंदी में मदद'), t('A named grievance officer and a helpline that answers in Hindi.', 'शिकायत अधिकारी का नाम और हिंदी में जवाब देने वाली हेल्पलाइन।')],
            ].map(([Icon, title, sub], i) => {
              const I = Icon as typeof Lock
              return (
                <div key={i} className="tile p-6">
                  <I className="h-6 w-6 text-violet" />
                  <div className="mt-4 font-semibold text-ink">{title as string}</div>
                  <div className="mt-1 text-sm leading-relaxed text-ink/60">{sub as string}</div>
                </div>
              )
            })}
          </div>
        </div>
      </section>

      {/* ---------------- CTA ---------------- */}
      <section className="px-5 py-20">
        <div className="hero-ink relative mx-auto max-w-5xl overflow-hidden rounded-[36px] px-6 py-16 text-center">
          <h2 className="headline text-4xl text-white md:text-5xl">{t('See your limit in 2 minutes', '2 मिनट में अपनी लिमिट देखें')}</h2>
          <p className="mx-auto mt-3 max-w-md text-white/60">{t('Free to check. No paperwork. You decide if you want the loan.', 'देखना मुफ़्त। कोई कागज़ नहीं। लोन लेना है या नहीं, आप तय करें।')}</p>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <a href="#/signup" className="btn-grad">{t('Create free account', 'मुफ़्त खाता बनाएं')} <ArrowRight className="h-4 w-4" /></a>
            <DemoButton dark />
          </div>
        </div>
      </section>

      <Footer />
    </div>
  )
}

function Product({ icon: Icon, title, text, grad = false }: { icon: typeof Lock; title: string; text: string; grad?: boolean }) {
  return (
    <div className={`rounded-[28px] p-8 ${grad ? 'grad-card' : 'tile'}`}>
      <span className="grid h-12 w-12 place-items-center rounded-2xl bg-white shadow-sm ring-1 ring-black/5"><Icon className="h-6 w-6 text-violet" /></span>
      <div className="mt-6 text-xl font-semibold text-ink">{title}</div>
      <p className="mt-2 max-w-md text-[15px] leading-relaxed text-ink/60">{text}</p>
    </div>
  )
}

export function Footer() {
  const t = useT()
  return (
    <footer className="bg-ink text-white/60">
      <div className="mx-auto flex max-w-6xl flex-wrap items-start justify-between gap-8 px-5 py-12 text-sm">
        <div className="max-w-sm">
          <Logo dark />
          <p className="mt-3 text-xs leading-relaxed text-white/40">
            {t('Paytm acts only as a Lending Service Provider. Loans are given by RBI-registered NBFC partners, who make the final decision.',
               'Paytm केवल लेंडिंग सर्विस प्रोवाइडर है। लोन RBI रजिस्टर्ड NBFC पार्टनर देते हैं, अंतिम फ़ैसला उन्हीं का होता है।')}
          </p>
        </div>
        <div className="space-y-2">
          <div className="font-semibold text-white">{t('Help', 'मदद')}</div>
          <div className="flex items-center gap-2"><PhoneCall className="h-4 w-4" /> 0120-4456456 ({t('sample', 'नमूना')})</div>
          <div>{t('Grievance officer: named in every loan document', 'शिकायत अधिकारी: हर लोन दस्तावेज़ में नाम')}</div>
        </div>
        <div className="space-y-2">
          <div className="font-semibold text-white">{t('For teams', 'टीम के लिए')}</div>
          <a href="#/demo" className="block hover:text-white">{t('Product demo (sample merchants)', 'प्रोडक्ट डेमो (नमूना दुकानें)')}</a>
          <a href="#/demo" className="block hover:text-white">{t('Risk & NBFC console', 'रिस्क और NBFC कंसोल')}</a>
        </div>
      </div>
      <div className="border-t border-white/10 py-5 text-center text-xs text-white/30">© 2026 PulseCredit · {t('Built for Paytm Build for India', 'Paytm Build for India के लिए बनाया गया')}</div>
    </footer>
  )
}
