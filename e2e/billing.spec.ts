import { expect, test, type Page } from '@playwright/test'
import { signIn, stubAuth, password } from './pilotHelpers'

const settings = '/settings?section=subscription'
const names = [
  'day_pass',
  'monthly',
  'six_months',
  'yearly',
  'monthly_trial',
  'six_months_trial',
  'yearly_trial',
]
const attempt = {
  attempt_id: 'ours',
  transaction_id: 'txn_ours',
  outcome: 'pending',
}
async function billing(page: Page) {
  await page.route('**/api/billing/config', (route) =>
    route.fulfill({
      json: {
        enabled: true,
        token: 'test_local',
        environment: 'sandbox',
        minimums: { USD: 50 },
        prices: Object.fromEntries(names.map((key) => [key, key])),
      },
    }),
  )
  await page.route('https://cdn.paddle.com/paddle/v2/paddle.js', (route) =>
    route.fulfill({
      contentType: 'text/javascript',
      body: `
 window.PaddleBillingV1={
 Environment:{set(env){if(env!=='sandbox') throw Error('environment')}},
 Initialize(options){window.notify=options.eventCallback;this.Initialized=true},
 PricePreview:async ({items})=>({data:{currencyCode:'USD',details:{lineItems:items.map(i=>({
 quantity:i.quantity,price:{id:i.priceId},totals:{total:'100'},formattedTotals:{total:['$1.00','$10.00','$48.00','$72.00'][['day_pass','monthly','six_months','yearly'].indexOf(i.priceId)]||'$0.00',tax:'$0.00'}
 }))}}}),
 Checkout:{open(options){
 const output=document.createElement('output')
 output.dataset.testid='overlay';output.textContent=JSON.stringify(options)
 document.body.append(output)
 }}
 }`,
    }),
  )
  await page.route('**/api/billing/link/*', (route) =>
    route.request().url().endsWith('txn_ours')
      ? route.fulfill({ json: attempt })
      : route.fulfill({ status: 404, json: { detail: 'Unknown checkout.' } }),
  )
}

test('public pricing, one overlay and server-confirmed welcome', async ({
  page,
}, info) => {
  await stubAuth(page)
  await billing(page)
  await page.goto('/')
  await page.getByRole('link', { name: 'Pricing', exact: true }).click()
  await expect(page.getByText('$48.00', { exact: true })).toBeVisible()
  await expect(page.getByRole('article')).toHaveCount(4)
  await page.screenshot({
    path: info.outputPath('pricing.png'),
    fullPage: true,
  })
  await page.getByRole('link', { name: 'Sign in', exact: true }).click()
  await page.getByLabel('Work email').fill('admin@example.com')
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await page.getByRole('link', { name: 'Subscription', exact: true }).click()
  await page.route('**/api/billing/checkout', (route) =>
    route.fulfill({ json: attempt }),
  )
  const subscribe = page.getByRole('button', { name: 'Subscribe' }).first()
  await expect(subscribe).toBeEnabled()
  await subscribe.focus()
  await expect(subscribe).toBeFocused()
  await subscribe.press('Enter')
  const overlay = page.getByTestId('overlay')
  await expect(overlay).toHaveCount(1)
  expect(JSON.parse(await overlay.innerText())).toMatchObject({
    transactionId: 'txn_ours',
    customer: { email: 'admin@example.com' },
    settings: {
      displayMode: 'overlay',
      variant: 'one-page',
      successUrl: new URL('/welcome', page.url()).href,
    },
  })
  for (const [name, message] of [
    ['checkout.payment.failed', 'Payment was unsuccessful'],
    ['checkout.closed', 'Checkout closed'],
  ]) {
    await page.evaluate((name) => Reflect.get(window, 'notify')({ name }), name)
    await expect(page.getByText(message, { exact: false })).toBeVisible()
  }
  await subscribe.click()
  await expect(overlay).toHaveCount(2)
  let confirmed = false
  await page.route('**/api/billing/checkout/ours', (route) =>
    route.fulfill({
      json: { ...attempt, outcome: confirmed ? 'confirmed' : 'pending' },
    }),
  )
  await page.goto('/welcome')
  await expect(page.getByText(/Confirmation pending/)).toBeVisible()
  confirmed = true
  await page.reload()
  await expect(
    page.getByRole('heading', { name: 'Purchase confirmed' }),
  ).toBeVisible()
  await page.getByRole('link', { name: 'Return to Subscription' }).click()
  await expect(page).toHaveURL(settings)
})

test('foreign links and non-admin actions stay blocked', async ({ page }) => {
  await billing(page)
  await signIn(page, 'admin@example.com')
  await page.goto('/checkout?_ptxn=foreign')
  await expect(page.getByText('Unknown checkout.')).toBeVisible()
  await expect(page.getByTestId('overlay')).toHaveCount(0)
  await page.goto('/checkout?_ptxn=txn_ours')
  await expect(page.getByTestId('overlay')).toHaveCount(1)
  await expect(page).toHaveURL('/checkout')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible()
  await signIn(page, 'recruiter@example.com')
  await page.setViewportSize({ width: 375, height: 820 })
  await page.goto(settings)
  await expect(page.getByText('$72.00', { exact: true })).toBeVisible()
  await expect(
    page.getByRole('button', { name: /Subscribe|Manage billing|Buy day pass/ }),
  ).toHaveCount(0)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
