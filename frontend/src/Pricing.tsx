import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Check,
  Clock3,
  CalendarDays,
  CalendarRange,
  CalendarCheck,
  ArrowRight,
  RefreshCw,
} from 'lucide-react'
import { ApiError, errorText } from './api'
import {
  offers,
  openCheckout,
  prices,
  reserve,
  settingsPath,
  type Preview,
  type Offer,
  previewTTL,
} from './paddle'
import type { Subscription } from './types'
import { State } from './ui'

const icons = {
  day_pass: Clock3,
  monthly: CalendarDays,
  six_months: CalendarRange,
  yearly: CalendarCheck,
}
type Workspace = {
  org: string
  token: string
  email: string
  admin: boolean
  subscription: Subscription
  refresh?: () => void
}

export function BillingTime({ value }: { value: string }) {
  return (
    <time dateTime={value}>
      {new Intl.DateTimeFormat(undefined, {
        dateStyle: 'medium',
        timeStyle: 'long',
      }).format(new Date(value))}
    </time>
  )
}

export function Pricing({ workspace }: { workspace?: Workspace }) {
  const eligible = workspace?.subscription.trial_eligible ?? true
  const [revision, reload] = useState(0)
  const [preview, setPreview] = useState<Preview>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState<Offer>()
  const mounted = useRef(false)
  const detach = useRef<(() => void) | undefined>(undefined)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      detach.current?.()
    }
  }, [])
  useEffect(() => {
    let current = true
    const refresh = () => {
      setPreview(undefined)
      setError('')
      reload((i) => i + 1)
    }
    let expiry: number | undefined
    void prices(eligible)
      .then((result) => {
        if (!current) return
        setPreview(result)
        expiry = window.setTimeout(refresh, previewTTL)
      })
      .catch((reason: unknown) => {
        if (current) setError(errorText(reason))
      })
    window.addEventListener('online', refresh)
    return () => {
      current = false
      window.clearTimeout(expiry)
      window.removeEventListener('online', refresh)
    }
  }, [eligible, revision])
  const retry = () => {
    setError('')
    setPreview(undefined)
    setNotice('')
    reload((i) => i + 1)
  }
  const purchase = async (offer: Offer, trial: boolean) => {
    if (!workspace || !preview || busy) return
    setBusy(offer)
    setNotice('')
    try {
      const attempt = await reserve(workspace.token, preview, offer, trial)
      if (mounted.current)
        detach.current = openCheckout(
          preview.sdk,
          workspace.org,
          workspace.email,
          attempt,
          setNotice,
          () => setBusy(undefined),
        )
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 409) {
        setPreview(undefined)
        workspace.refresh?.()
      }
      setNotice(errorText(reason))
      setBusy(undefined)
    }
  }
  const sub = workspace?.subscription
  const now = preview
    ? new Date(preview.time).toISOString()
    : new Date().toISOString()
  const overlap =
    sub?.can_subscribe &&
    sub.pass_until &&
    Date.parse(sub.pass_until) > Date.parse(now)
  const first = new Date(Date.parse(now) + 86400000).toISOString()
  return (
    <>
      {overlap && (
        <p className="mb-4 rounded-lg bg-honey p-4">
          Your subscription starts when you confirm payment. Estimated start ·{' '}
          <BillingTime value={now} />. Your Day Pass stays valid until{' '}
          <BillingTime value={sub.pass_until!} />. The two periods overlap.
        </p>
      )}
      {!preview && !error && !notice && <State loading />}
      {error && (
        <div className="actions mb-5">
          <State error={error} />
          <button onClick={retry} className="button">
            <RefreshCw size={15} />
            Retry prices
          </button>
        </div>
      )}
      {notice && (
        <div className="actions mb-4">
          <p role="status">{notice}</p>
          <button className="button" disabled={!!busy} onClick={retry}>
            Refresh prices
          </button>
        </div>
      )}
      <div className="billing-grid">
        {offers.map(({ key, title, period, base }) => {
          const Icon = icons[key]
          const pass = key === 'day_pass'
          const line = preview?.offers.find((item) => item.key === key)
          const trial = eligible && !pass
          const allowed = pass ? sub?.can_buy_pass : sub?.can_subscribe
          const label = pass ? 'Buy day pass' : 'Subscribe'
          const featured = key === 'yearly'
          return (
            <article
              key={key}
              className={
                'flex min-w-0 flex-col rounded-xl border p-5 ' +
                (featured
                  ? 'border-control bg-ivory'
                  : 'border-sand bg-surface')
              }
            >
              <div className="mb-5 flex items-center justify-between gap-2">
                <span className="rounded-lg bg-honey p-2.5">
                  <Icon size={22} aria-hidden />
                </span>
                {featured && (
                  <span className="rounded-full bg-butter px-3 py-1 text-xs font-bold">
                    Lowest monthly rate
                  </span>
                )}
              </div>
              <h3 className="font-heading text-xl font-extrabold">{title}</h3>
              <p className="mt-3 break-words font-heading text-3xl font-extrabold tracking-tight">
                {line?.total ?? base}
              </p>
              <p className="font-medium text-taupe">
                {period}
                {line ? ' · ' + preview?.currency : ''}
              </p>
              <div className="my-5 flex-1 space-y-2 border-t border-sand pt-4 text-sm leading-relaxed">
                {line && <p>Tax included in total · {line.tax}</p>}
                {pass ? (
                  <>
                    <p>24 consecutive hours from payment.</p>
                    <p>Pay once. No trial or renewal.</p>
                  </>
                ) : trial ? (
                  <>
                    <p>
                      {workspace
                        ? 'One free day.'
                        : 'First subscription only · One free day.'}{' '}
                      Payment method required.
                    </p>
                    <p>
                      Estimated first charge if you start now ·{' '}
                      <BillingTime value={first} />.
                    </p>
                  </>
                ) : (
                  <p>Renews {period} until canceled.</p>
                )}
                {line && (
                  <p className="font-semibold">
                    {trial && !workspace
                      ? 'Due today if eligible'
                      : 'Due today'}{' '}
                    · {trial ? 'No charge' : line.total}
                  </p>
                )}
                {line?.blocked && (
                  <p className="text-danger">
                    Below the minimum payment for this currency.
                  </p>
                )}
              </div>
              {workspace?.admin && (
                <button
                  className={'button w-full ' + (allowed ? 'primary' : '')}
                  disabled={!line || line.blocked || !allowed || !!busy}
                  onClick={() => void purchase(key, trial)}
                >
                  {busy === key ? 'Opening…' : label}
                </button>
              )}
            </article>
          )
        })}
      </div>
      <p className="mt-5 text-sm leading-relaxed text-taupe">
        {!preview && 'USD base prices are shown for reference. '}Philippine
        customers pay in USD. Your bank sets the conversion rate. Review the
        final total in Paddle Checkout after entering your billing address. Tax
        and currency can change with your address.
      </p>
      <p className="mt-2 text-sm text-taupe">
        Subscriptions renew automatically until canceled. A Day Pass and a free
        trial end without a grace period.
      </p>
    </>
  )
}

export default function PricingPage() {
  return (
    <div className="bg-ivory">
      <div className="site-width py-12 md:py-16">
        <header className="mx-auto mb-9 max-w-5xl text-center">
          <h1
            tabIndex={-1}
            className="font-heading text-4xl font-extrabold tracking-tight sm:text-5xl"
          >
            One workspace for your hiring team
          </h1>
          <p className="mx-auto mt-4 max-w-xl text-base leading-relaxed text-taupe">
            Choose how long you need it. Every option covers the management
            account and up to 10 additional members.
          </p>
          <ul className="mt-6 flex flex-wrap justify-center gap-x-6 gap-y-2 font-medium">
            {[
              'Job postings',
              'Applicant tracking',
              'Optional AI screening',
            ].map((text) => (
              <li className="flex items-center gap-2" key={text}>
                <Check className="text-forest" size={17} aria-hidden />
                {text}
              </li>
            ))}
          </ul>
          <div className="actions mt-7 justify-center">
            <Link className="button primary" to="/sign-up">
              Create an account <ArrowRight aria-hidden size={16} />
            </Link>
            <Link className="button" to={settingsPath}>
              View my subscription
            </Link>
          </div>
        </header>
        <Pricing />
      </div>
    </div>
  )
}
