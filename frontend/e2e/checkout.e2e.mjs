// Headless UI end-to-end test of the Checkout Credit tab (F2).
// Usage: node frontend/e2e/checkout.e2e.mjs
// Env: E2E_URL (default http://localhost:5180), CHROME_PATH (default the Windows Chrome path),
//      PW_DIR = a directory whose node_modules contains playwright-core (default: cwd).
// Needs a backend + Vite UI running (see README "UI end-to-end test"). Exits 1 on any failure or console error.
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { chromium } = require(require.resolve('playwright-core', { paths: [process.env.PW_DIR || process.cwd()] }))
const URL = process.env.E2E_URL || 'http://localhost:5180'
const CHROME = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'

let fails = 0
const check = (name, ok, extra = '') => { console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${extra}`); if (!ok) fails++ }

const browser = await chromium.launch({ executablePath: CHROME })
const p = await browser.newPage({ viewport: { width: 1400, height: 1000 } })
const errs = []
p.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()) })
p.on('pageerror', (e) => errs.push(e.message))
const wait = (ms = 900) => p.waitForTimeout(ms)
const has = async (id) => (await p.getByTestId(id).count()) > 0

try {
  await p.goto(URL + '/#/demo')
  await p.getByText('Checkout Credit').first().click(); await wait()
  check('header shows the consumer, not the merchant persona', await has('consumer-persona') && !(await has('merchant-persona')))
  const allow = p.getByText('Allow PulseCredit'); if (await allow.count()) { await allow.click(); await wait(1200) }
  await p.getByTestId('reset').click(); await wait()
  check('moment copy', /Salaried UPI user.*shortfall.*Pre-approved line/s.test(await p.getByTestId('moment').innerText()))
  for (const i of [0, 1, 2]) {
    await p.getByTestId(`bill-${i}`).click(); await wait()
    const t = (await has('offer')) ? await p.getByTestId('offer').innerText() : ''
    check(`bill ${i + 1}: offer appears without a tap`, /all-in APR/.test(t) && !/0% interest/i.test(t), t.split('\n')[2] ?? '')
    check(`bill ${i + 1}: latency shown`, /ms/.test(await p.getByTestId('latency').innerText()))
  }
  await p.getByTestId('bill-3').click(); await wait()
  check('routine bill: NOT_NEEDED', await has('not-needed'))
  await p.getByTestId('bill-0').click(); await wait()
  await p.getByText('Review Key Facts').click(); await wait(300)
  check('KFS shown', await has('kfs'))
  check('confirm disabled until KFS ack', await p.getByTestId('confirm-pay').isDisabled())
  await p.getByTestId('kfs-ack').check(); await p.getByTestId('confirm-pay').click(); await wait(1200)
  const s = (await has('sanctioned')) ? await p.getByTestId('sanctioned').innerText() : ''
  check('sanctioned with loan id + cooling-off', /CHK-\d{8}-/.test(s) && /Cooling-off until \d{4}-\d{2}-\d{2}/.test(s))
  await p.getByTestId('bill-1').click(); await wait(1200)
  check('exposure banner after a loan', await has('exposure-banner'))
  check('2nd bill declined as responsible lending', await has('declined') && await has('responsible'))
  if (await has('counter')) { await p.getByTestId('counter').click(); await wait() }
  check('counter-offer produces an offer', await has('offer'))
  await p.getByTestId('reset').click(); await wait()
  await p.getByTestId('bill-1').click(); await wait()
  check('reset restores a fresh offer', await has('offer') && !(await has('exposure-banner')))
  await p.getByText('Paytm Profit').first().click(); await wait(600)
  check('profit tab hides persona + consent pill', !(await has('merchant-persona')) && !(await has('consumer-persona')))
} catch (e) {
  check('no exception', false, String(e))
} finally {
  check('0 console errors', errs.length === 0, errs.slice(0, 3).join(' | '))
  await browser.close()
}
console.log(`\nFAILURES: ${fails}`)
process.exit(fails ? 1 : 0)
