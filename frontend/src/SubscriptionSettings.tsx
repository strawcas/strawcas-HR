import { useState, useEffect, useRef } from 'react'
import { ExternalLink, ReceiptText } from 'lucide-react'
import { errorText, mutate } from './api'
import { offers } from './paddle'
import { Pricing, BillingTime } from './Pricing'
import type { Me } from './types'
import { State } from './ui'

const states = {
  unsubscribed: 'No subscription',
  active: 'Active',
  grace: 'Grace period',
  locked: 'Recruitment locked',
}

export default function SubscriptionSettings({
  me,
  token,
  refresh,
}: {
  me: Me
  token: string
  refresh?: () => void
}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const active = useRef(false)
  useEffect(() => {
    active.current = true
    return () => {
      active.current = false
    }
  }, [])
  const sub = me.subscription
  if (!sub || !me.organization) return null
  const admin = me.member?.role === 'admin'
  const plan = offers.find((offer) => offer.key === sub.plan)
  const visit = async (type: 'portal' | 'invoice') => {
    setBusy(true)
    setError('')
    try {
      const response = await mutate('/billing/' + type, 'POST', {}, token)
      const link: { url: string } = await response.json()
      if (active.current) window.location.assign(link.url)
    } catch (reason) {
      setError(errorText(reason))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <section className="panel">
        <h2>Subscription</h2>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-2">
            <p className="text-base font-semibold">
              {plan ? plan.title + ' · ' : ''}
              {states[sub.state]}
            </p>
            <p>{sub.reason}</p>
            {sub.status && (
              <p>Subscription status · {sub.status.replace('_', ' ')}</p>
            )}
            {sub.pass_until && (
              <p>
                Day Pass ends · <BillingTime value={sub.pass_until} />
              </p>
            )}
            {sub.trial_end && (
              <p>
                Trial ends · <BillingTime value={sub.trial_end} />
              </p>
            )}
            {sub.next_billed_at && !sub.scheduled_action && (
              <p>
                Next charge · <BillingTime value={sub.next_billed_at} />
              </p>
            )}
            {sub.scheduled_action && sub.effective_at && (
              <p>
                Subscription{' '}
                {sub.scheduled_action === 'cancel'
                  ? 'cancellation'
                  : sub.scheduled_action}{' '}
                effective · <BillingTime value={sub.effective_at} />
              </p>
            )}
            {sub.expires_at && sub.plan !== 'day_pass' && (
              <p>
                Term ends · <BillingTime value={sub.expires_at} />
              </p>
            )}
            {sub.locked_at &&
              (sub.scheduled_action || sub.state === 'grace') && (
                <p>
                  {sub.state === 'grace' ? 'Grace period ends' : 'Access ends'}{' '}
                  · <BillingTime value={sub.locked_at} />
                </p>
              )}
          </div>
          {admin && (
            <div className="actions">
              {sub.portal && (
                <button
                  className="button"
                  disabled={busy}
                  onClick={() => void visit('portal')}
                >
                  Manage billing <ExternalLink size={16} aria-hidden />
                </button>
              )}
              {sub.invoice && (
                <button
                  className="button"
                  disabled={busy}
                  onClick={() => void visit('invoice')}
                >
                  <ReceiptText size={16} aria-hidden />
                  Day Pass invoice
                </button>
              )}
            </div>
          )}
        </div>
        {error && <State error={error} />}
        <p className="mt-4 text-taupe">
          {!admin
            ? 'An organization Admin can make purchases and manage billing.'
            : !sub.can_subscribe
              ? 'Open Manage billing to review invoices, change payment details or cancel.'
              : 'Choose an option for your organization.'}
        </p>
      </section>
      <h2 className="mb-2">Organization pricing</h2>
      <p className="mb-5">
        Every option includes the management account and up to 10 additional
        members.
      </p>
      <Pricing
        key={me.organization.id + String(sub.trial_eligible) + String(admin)}
        workspace={{
          org: me.organization.id,
          email: me.profile.email,
          token,
          admin,
          subscription: sub,
          refresh,
        }}
      />
    </>
  )
}
