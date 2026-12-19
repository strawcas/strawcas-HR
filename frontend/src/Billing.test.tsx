import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { Welcome, CheckoutLink } from './Checkout'
import PricingPage from './Pricing'
import SubscriptionSettings from './SubscriptionSettings'
import { offers, prices, savedAttempt, validCountry } from './paddle'
import type { Me } from './types'
import type { PricePreviewParams } from '@paddle/paddle-js'

const sdk = vi.hoisted(() => ({
  PricePreview: vi.fn(),
  Checkout: { open: vi.fn() },
  callback: vi.fn<(e: { name: string }) => void>() as (e: {
    name: string
  }) => void,
}))
vi.mock('@paddle/paddle-js', () => ({
  initializePaddle: (options: { eventCallback: typeof sdk.callback }) => {
    sdk.callback = options.eventCallback
    return Promise.resolve(sdk)
  },
}))
const ids = offers.flatMap(({ key }) =>
  key === 'day_pass' ? [key] : [key, key + '_trial'],
)
const config = {
  enabled: true,
  environment: 'sandbox',
  token: 'test_sample',
  prices: Object.fromEntries(ids.map((key) => [key, key])),
  minimums: { GBP: 50, USD: 50 },
  country: 'GB',
}
function result({ items }: PricePreviewParams, tax = '£1.08', amount = '100') {
  return {
    data: {
      currencyCode: 'GBP',
      details: {
        lineItems: items.map(({ priceId }) => ({
          price: { id: priceId },
          quantity: 1,
          totals: { total: amount, tax: '20' },
          formattedTotals: { total: '£ ' + priceId, tax },
        })),
      },
    },
  }
}
const now = '2026-12-20T08:12:34Z'
const props = {
  org: 'one',
  email: 'admin@example.com',
  token: 'token',
  refresh: vi.fn(),
}
const me: Me = {
  server_time: now,
  profile: { id: 'user', name: 'Admin', email: props.email, birthday: null },
  member: {
    id: 'staff',
    name: 'Admin',
    email: props.email,
    role: 'admin',
    state: 'active',
    recruiter_ids: [],
  },
  organization: { id: props.org, name: 'Team', management_id: 'staff' },
  join_requests: [],
  subscription: {
    plan: null,
    state: 'unsubscribed',
    next_transition: null,
    reason: 'Choose an option.',
    status: null,
    trial_eligible: true,
    pass_until: null,
    trial_end: null,
    next_billed_at: null,
    scheduled_action: null,
    effective_at: null,
    can_subscribe: true,
    can_buy_pass: true,
    portal: false,
    invoice: false,
    expires_at: null,
    locked_at: null,
  },
}
const attempt = {
  attempt_id: 'test',
  transaction_id: 'txn_test',
  outcome: 'pending',
}
const send = vi.fn(async (url: string) =>
  Response.json(url.endsWith('config') ? config : attempt),
)
beforeEach(() => {
  window.history.replaceState({}, '', '/settings')
  vi.stubGlobal('fetch', send)
  sdk.PricePreview.mockReset().mockImplementation(
    async (params: PricePreviewParams) => result(params),
  )
})
afterEach(() => {
  cleanup()
  sessionStorage.clear()
  vi.clearAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

test('localized four offers, authenticated price selection, failure and close messages', async () => {
  render(<SubscriptionSettings me={me} token="token" />)
  expect(await screen.findByText('£ yearly')).toBeTruthy()
  expect(screen.getAllByText(/Tax included in total · £1.08/)).toHaveLength(4)
  const input = sdk.PricePreview.mock.calls[0][0]
  expect(input.address.countryCode).toBe('GB')
  expect(input.items).toHaveLength(7)
  fireEvent.click(screen.getAllByText('Subscribe')[0])
  await waitFor(() => expect(sdk.Checkout.open).toHaveBeenCalledOnce())
  expect(sdk.Checkout.open.mock.calls[0][0]).toMatchObject({
    transactionId: 'txn_test',
    customer: { email: props.email },
    settings: { displayMode: 'overlay', variant: 'one-page' },
  })
  expect(sessionStorage.getItem(savedAttempt(props.org))).toBe('test')
  expect(
    screen
      .getAllByRole<HTMLButtonElement>('button')
      .every((button) => button.disabled),
  ).toBe(true)
  act(() => {
    window.dispatchEvent(new Event('online'))
  })
  await screen.findByText('£ monthly')
  act(() => sdk.callback({ name: 'checkout.payment.failed' }))
  expect(screen.getByText(/unsuccessful/)).toBeTruthy()
  act(() => sdk.callback({ name: 'checkout.closed' }))
  expect(screen.getByText(/Checkout closed/)).toBeTruthy()
  fireEvent.click(screen.getByText('Refresh prices'))
  await screen.findByText('£ monthly')
})
test('country fallback, changed tax, stale responses and minimum charge', async () => {
  for (const value of ['ZZ', 'XX', 'USA', '', undefined])
    expect(validCountry(value)).toBeUndefined()
  send.mockResolvedValueOnce(Response.json({ ...config, country: 'XX' }))
  sdk.PricePreview.mockRejectedValueOnce(new Error('Preview offline'))
  const { rerender } = render(<SubscriptionSettings me={me} token="token" />)
  expect(await screen.findByText('Preview offline')).toBeTruthy()
  expect(
    screen.getByRole<HTMLButtonElement>('button', { name: 'Buy day pass' })
      .disabled,
  ).toBe(true)
  expect(sdk.PricePreview.mock.calls[0][0].address).toBeUndefined()
  let finish!: (value: ReturnType<typeof result>) => void
  sdk.PricePreview.mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve
    }),
  )
  fireEvent.click(screen.getByText('Retry prices'))
  await waitFor(() => expect(sdk.PricePreview).toHaveBeenCalledTimes(2))
  const sub = {
    ...me.subscription!,
    trial_eligible: false,
    pass_until: '2026-12-21T08:12:34Z',
    invoice: true,
    portal: true,
    status: 'active',
    trial_end: now,
    scheduled_action: 'cancel',
    effective_at: now,
    locked_at: now,
    expires_at: now,
  }
  sdk.PricePreview.mockImplementationOnce(async (params: PricePreviewParams) =>
    result(params, '£2.34', '10'),
  )
  rerender(
    <SubscriptionSettings me={{ ...me, subscription: sub }} token="token" />,
  )
  await screen.findByText(/Below the minimum/)
  await act(async () => finish(result(sdk.PricePreview.mock.calls[1][0])))
  expect(screen.getAllByText(/£2.34/)).toHaveLength(4)
  expect(screen.queryByText(/first charge/)).toBeNull()
  expect(sdk.PricePreview.mock.calls[2][0].items).toHaveLength(4)
  for (const name of ['Manage billing', 'Day Pass invoice']) {
    send.mockResolvedValueOnce(
      Response.json({ detail: name + ' unavailable' }, { status: 409 }),
    )
    fireEvent.click(screen.getByText(name))
    expect(await screen.findByText(name + ' unavailable')).toBeTruthy()
  }
})
test('public pricing, invalid country and unauthorized payment parameters', async () => {
  render(
    <MemoryRouter>
      <PricingPage />
    </MemoryRouter>,
  )
  await screen.findByText('£ yearly')
  expect(screen.getAllByRole('article')).toHaveLength(4)
  expect(screen.getByRole('link', { name: 'Create an account' })).toBeTruthy()
  expect(screen.queryByText('Subscribe')).toBeNull()
  send.mockResolvedValueOnce(Response.json({ ...config, country: 'PH' }))
  await expect(prices(true)).rejects.toThrow('unavailable')
  window.history.replaceState({}, '', '/pricing?_ptxn=foreign')
  await expect(prices(true)).rejects.toThrow('verified checkout')
})
test('a conflicting trial preview or stale eligibility blocks checkout', async () => {
  sdk.PricePreview.mockImplementationOnce(
    async (params: PricePreviewParams) => {
      const data = result(params)
      data.data.details.lineItems[2].totals.total = '345'
      return data
    },
  )
  await expect(prices(true)).rejects.toThrow('unavailable')
  const refresh = vi.fn()
  render(<SubscriptionSettings me={me} token="token" refresh={refresh} />)
  await screen.findByText('£ yearly')
  send.mockResolvedValueOnce(
    Response.json({ detail: 'Trial changed' }, { status: 409 }),
  )
  fireEvent.click(screen.getAllByText('Subscribe')[0])
  await screen.findByText('Trial changed')
  expect(refresh).toHaveBeenCalledOnce()
  expect(screen.queryByText('£ yearly')).toBeNull()
})

test('payment link matched by server opens only once', async () => {
  window.history.replaceState({}, '', '/checkout?_ptxn=txn_test')
  render(
    <MemoryRouter initialEntries={['/checkout?_ptxn=txn_test']}>
      <CheckoutLink {...props} />
    </MemoryRouter>,
  )
  await screen.findByText(/Complete your purchase/)
  expect(window.location.search).toBe('')
  expect(sdk.Checkout.open).toHaveBeenCalledTimes(1)
})
test('direct welcome does not verify a purchase and pending checks have a limit', async () => {
  const view = render(
    <MemoryRouter>
      <Welcome {...props} />
    </MemoryRouter>,
  )
  expect(screen.getByText(/No checkout/)).toBeTruthy()
  view.unmount()
  sessionStorage.setItem(savedAttempt('one'), 'test')
  vi.useFakeTimers()
  render(
    <MemoryRouter>
      <Welcome {...props} />
    </MemoryRouter>,
  )
  await act(async () => {
    await vi.advanceTimersByTimeAsync(32000)
  })
  expect(screen.getByText(/taking longer/)).toBeTruthy()
  expect(props.refresh).not.toHaveBeenCalled()
  send.mockResolvedValueOnce(
    Response.json({ ...attempt, outcome: 'confirmed' }),
  )
  await act(async () => {
    fireEvent.click(screen.getByText('Check again'))
  })
  expect(screen.getByText('Purchase confirmed')).toBeTruthy()
  expect(props.refresh).toHaveBeenCalledOnce()
})
