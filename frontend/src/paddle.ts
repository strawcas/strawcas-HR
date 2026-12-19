import {
  initializePaddle,
  type Paddle,
  type PaddleEventData,
} from '@paddle/paddle-js'
import { get, mutate } from './api'

export const settingsPath = '/settings?section=subscription'
export const offers = [
  { key: 'day_pass', title: 'Day Pass', base: 'US$1', period: 'for 24 hours' },
  { key: 'monthly', title: 'Monthly', base: 'US$10', period: 'every month' },
  {
    key: 'six_months',
    title: '6 Months',
    base: 'US$48',
    period: 'every six months',
  },
  { key: 'yearly', title: 'Yearly', base: 'US$72', period: 'every year' },
] as const
export type Offer = (typeof offers)[number]['key']
type Config = {
  enabled: true
  environment: 'sandbox'
  token: string
  prices: Record<string, string>
  minimums: Record<string, number>
  country?: string
}
type ConfigResult = Config | { enabled: false; reason: string }
export type Attempt = {
  attempt_id: string
  transaction_id: string
  outcome: 'pending' | 'failed' | 'confirmed'
}
export type Preview = {
  currency: string
  offers: {
    key: Offer
    trial: boolean
    total: string
    tax: string
    blocked: boolean
  }[]
  sdk: Paddle
  time: number
}
const unavailable = 'Prices are temporarily unavailable. Try again.'
export const previewTTL = 5 * 60 * 1000
let initialized: Promise<Paddle | undefined> | undefined
let account: string | undefined
let onEvent: ((event: PaddleEventData) => void) | undefined

async function sdk(config: Config) {
  if (new URLSearchParams(window.location.search).has('_ptxn'))
    throw new Error('Use your verified checkout link to continue.')
  if (account && account !== config.token)
    throw new Error('Reload to update the billing account.')
  account = config.token
  initialized ??= initializePaddle({
    environment: config.environment,
    token: config.token,
    eventCallback: (event) => onEvent?.(event),
  })
  try {
    const paddle = await initialized
    if (!paddle) throw new Error()
    return paddle
  } catch {
    initialized = undefined
    throw new Error(unavailable)
  }
}

export function validCountry(code?: string) {
  if (!code || !/^[A-Z]{2}$/.test(code) || code === 'ZZ') return undefined
  return new Intl.DisplayNames(['en'], { type: 'region', fallback: 'none' }).of(
    code,
  )
    ? code
    : undefined
}

export async function prices(eligible: boolean): Promise<Preview> {
  const config = await get<ConfigResult>('/billing/config')
  if (!config.enabled)
    throw new Error(config.reason || 'Billing is unavailable.')
  const paddle = await sdk(config)
  const countryCode = validCountry(config.country)
  const items = offers.flatMap(({ key }) => {
    const ids = [config.prices[key]]
    if (eligible && key !== 'day_pass') ids.push(config.prices[key + '_trial'])
    return ids.map((priceId) => ({ priceId, quantity: 1 }))
  })
  const { data } = await paddle.PricePreview({
    items,
    ...(countryCode ? { address: { countryCode } } : {}),
  })
  const currency = data.currencyCode
  const minimum = config.minimums[currency]
  if (
    !minimum ||
    ((data.address?.countryCode || countryCode) === 'PH' && currency !== 'USD')
  )
    throw new Error(unavailable)
  const lines = data.details.lineItems
  if (
    items.some(
      (item) =>
        !lines.some(
          (line) => line.price.id === item.priceId && line.quantity === 1,
        ),
    )
  )
    throw new Error(unavailable)
  return {
    currency,
    sdk: paddle,
    time: Date.now(),
    offers: offers.map(({ key }) => {
      const line = lines.find((line) => line.price.id === config.prices[key])
      const trial = eligible && key !== 'day_pass'
      const variant = trial
        ? lines.find((item) => item.price.id === config.prices[key + '_trial'])
        : line
      if (
        !variant?.formattedTotals.total ||
        !variant.formattedTotals.tax ||
        !line?.formattedTotals.total ||
        (variant.totals.total === '0'
          ? variant.totals.tax !== '0'
          : variant.totals.total !== line.totals.total ||
            variant.totals.tax !== line.totals.tax) ||
        !line.formattedTotals.tax ||
        !Number.isFinite(Number(line.totals.total))
      )
        throw new Error(unavailable)
      return {
        key,
        trial,
        total: line.formattedTotals.total,
        tax: line.formattedTotals.tax,
        blocked: key === 'day_pass' && Number(line.totals.total) < minimum,
      }
    }),
  }
}

export async function reserve(
  token: string,
  preview: Preview,
  offer: Offer,
  trial: boolean,
) {
  if (Date.now() - preview.time >= previewTTL)
    throw new Error('Prices expired. Refresh prices before continuing.')
  const response = await mutate(
    '/billing/checkout',
    'POST',
    { offer, trial, currency: preview.currency },
    token,
  )
  return (await response.json()) as Attempt
}

export function savedAttempt(org: string) {
  return 'billing-attempt-' + org
}

export function openCheckout(
  paddle: Paddle,
  org: string,
  email: string,
  attempt: Attempt,
  notice: (text: string) => void,
  done?: () => void,
) {
  sessionStorage.setItem(savedAttempt(org), attempt.attempt_id)
  const handle = (event: PaddleEventData) => {
    if (
      event.name === 'checkout.closed' ||
      event.name === 'checkout.error' ||
      event.name === 'checkout.failed'
    )
      done?.()
    if (event.name === 'checkout.closed')
      notice('Checkout closed. You can retry the same option.')
    if (
      event.name === 'checkout.payment.failed' ||
      event.name === 'checkout.failed' ||
      event.name === 'checkout.error'
    )
      notice('Payment was unsuccessful. Check the payment details and retry.')
  }
  onEvent = handle
  paddle.Checkout.open({
    transactionId: attempt.transaction_id,
    customer: { email },
    settings: {
      displayMode: 'overlay',
      variant: 'one-page',
      allowLogout: false,
      showAddDiscounts: false,
      successUrl: new URL('/welcome', window.location.origin).href,
    },
  })
  return () => {
    if (onEvent === handle) onEvent = undefined
  }
}

export async function paymentLink(token: string, id: string) {
  const attempt = await get<Attempt>(
    '/billing/link/' + encodeURIComponent(id),
    token,
  )
  if (attempt.transaction_id !== id)
    throw new Error('This checkout link is unavailable.')
  const config = await get<ConfigResult>('/billing/config')
  if (!config.enabled) throw new Error(config.reason)
  const url = new URL(window.location.href)
  url.searchParams.delete('_ptxn')
  window.history.replaceState(window.history.state, '', url)
  return { attempt, paddle: await sdk(config) }
}
