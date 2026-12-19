// Headless end-to-end test of the real merchant journey: landing → sign up (OTP + MPIN) → shop details → consent →
// home with a limit → apply → KFS → sanction → My loan → profile → log out → log in again → demo mode is separate.
// Usage: node frontend/e2e/merchant.e2e.mjs   Env: E2E_URL (default http://localhost:5173), CHROME_PATH, PW_DIR, SHOTS (dir for screenshots)
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { chromium } = require(require.resolve('playwright-core', { paths: [process.env.PW_DIR || process.cwd()] }))
const URL = process.env.E2E_URL || 'http://localhost:5173'
const CHROME = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const SHOTS = process.env.SHOTS

let fails = 0
const check = (name, ok, extra = '') => { console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${extra}`); if (!ok) fails++ }
const browser = await chromium.launch({ executablePath: CHROME })
const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 } })
const p = await ctx.newPage()
const errs = []
p.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()) })
p.on('pageerror', (e) => errs.push(e.message))
const shot = async (n) => { if (SHOTS) await p.screenshot({ path: `${SHOTS}/${n}.png`, fullPage: n.startsWith('full') }) }
const mobile = '9' + String(Date.now()).slice(-9)

try {
  await p.goto(URL + '/#/')
  await p.waitForSelector('[data-testid="hero-cta"]')
  await shot('full-landing')
  check('landing has a Demo button in the navbar', await p.isVisible('[data-testid="nav-demo"]'))

  // sign up from the hero: mobile is carried over
  await p.fill('input[aria-label="Mobile number"]', mobile)
  await p.click('[data-testid="hero-cta"]')
  await p.waitForSelector('[data-testid="send-otp"]')
  check('mobile carried from hero', (await p.inputValue('[data-testid="mobile"]')) === mobile)
  await p.click('[data-testid="send-otp"]')
  await p.waitForSelector('[data-testid="dev-otp"]')
  const otp = (await p.textContent('[data-testid="dev-otp"] b.tracking-widest')).trim()
  check('OTP delivered (test-mode SMS)', /^\d{6}$/.test(otp))
  await shot('otp')
  await p.locator('[data-testid="otp"] input').first().fill(otp)  // paste fills all boxes
  await p.click('[data-testid="verify-otp"]')
  await p.fill('[data-testid="name"]', 'Sunita Devi')
  await p.locator('[data-testid="mpin"] input').first().fill('4829')
  await p.locator('[data-testid="mpin2"] input').first().fill('4829')
  await p.click('[data-testid="create-account"]')

  // onboarding
  await p.waitForSelector('[data-testid="shop-name"]')
  await p.fill('[data-testid="shop-name"]', 'Sunita General Store')
  await p.click('[data-testid="cat-kirana"]')
  await p.fill('[data-testid="city"]', 'Kanpur')
  await p.click('[data-testid="band-1l_3l"]')
  await shot('onboarding')
  await p.click('[data-testid="save-shop"]')
  await p.waitForSelector('[data-testid="give-consent"]')
  await shot('consent')
  await p.click('[data-testid="give-consent"]')

  // home
  await p.waitForSelector('[data-testid="limit-card"], [data-testid="declined-card"]', { timeout: 30000 })
  const limit = await p.isVisible('[data-testid="limit-card"]')
  check('home shows a pre-approved limit', limit, limit ? await p.textContent('[data-testid="limit-amount"]') : '')
  await p.waitForTimeout(600)
  await shot('full-home')

  // apply → KFS → accept
  await p.click('[data-testid="apply-cta"]')
  await p.waitForSelector('[data-testid="review-kfs"]')
  await shot('full-apply')
  await p.click('[data-testid="review-kfs"]')
  await p.waitForSelector('[role="dialog"] input[type="checkbox"]', { timeout: 20000 })
  await shot('kfs')
  await p.check('[role="dialog"] input[type="checkbox"]')
  await p.locator('[role="dialog"] button', { hasText: /accept|स्वीकार/i }).last().click()
  await p.waitForSelector('text=/Loan approved|लोन मंज़ूर/', { timeout: 20000 })
  check('loan sanctioned from the KFS', true)
  await p.keyboard.press('Escape')
  await p.goto(URL + '/#/app/loan')
  await p.waitForSelector('text=/Loan ID|लोन ID/')
  check('My loan shows the active loan', true)
  await shot('loan')

  // grow + profile
  await p.goto(URL + '/#/app/grow')
  await p.waitForSelector('text=/All levels|सभी लेवल|first loan|पहला लोन/i', { timeout: 15000 })
  await shot('full-grow')
  await p.goto(URL + '/#/app/profile')
  await p.waitForSelector('[data-testid="logout"]')
  // language toggle switches the whole app
  await p.click('button[aria-pressed]:has-text("हिंदी")')
  check('Hindi toggle translates the app', await p.isVisible('text=प्रोफ़ाइल'))
  await shot('profile-hi')
  await p.click('[data-testid="logout"]')
  await p.waitForSelector('[data-testid="hero-cta"]')

  // log in again
  await p.goto(URL + '/#/login')
  await p.fill('[data-testid="mobile"]', mobile)
  await p.locator('[data-testid="login-mpin"] input').first().fill('4829')
  await p.click('[data-testid="login-submit"]')
  await p.waitForSelector('[data-testid="active-loan-card"]', { timeout: 30000 })
  check('log in again lands on home with the active loan', true)
  await shot('home-hi-active')

  // demo is separate and labelled
  await p.click('[data-testid="nav-demo"]')
  await p.waitForSelector('[data-testid="exit-demo"]')
  await p.waitForSelector('text=Namaste, Ramesh', { timeout: 30000 })
  check('demo opens sample shops, clearly labelled', true)
  await shot('demo')
  await p.click('[data-testid="exit-demo"]')
  await p.goto(URL + '/#/app')
  await p.waitForSelector('[data-testid="active-loan-card"]', { timeout: 30000 })
  check('leaving the demo returns to the real account (session kept)', true)

  // phone layout
  await p.setViewportSize({ width: 390, height: 844 })
  await p.waitForTimeout(400)
  await shot('full-phone-home')
} catch (e) {
  check('journey completed', false, e.message.split('\n')[0])
  await shot('failure')
}
check('no console errors', errs.length === 0, errs.slice(0, 3).join(' | '))
await browser.close()
console.log(fails ? `FAILURES: ${fails}` : 'ALL PASS')
process.exit(fails ? 1 : 0)
