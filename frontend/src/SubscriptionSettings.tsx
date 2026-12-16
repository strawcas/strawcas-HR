import type { Subscription } from './types'
import { DateText } from './ui'

const plans = [
  { id: 'monthly', name: 'Monthly', monthly: 10, price: '$10 per month' },
  {
    id: 'six_months',
    name: '6 Months',
    monthly: 8,
    price: '$48 every six months',
  },
  { id: 'yearly', name: 'Yearly', monthly: 6, price: '$72 per year' },
] as const

const states = {
  unsubscribed: 'No subscription',
  active: 'Active',
  grace: 'Grace period',
  locked: 'Recruitment locked',
}

export default function SubscriptionSettings({
  subscription,
  admin,
}: {
  subscription: Subscription | null
  admin: boolean
}) {
  const current = plans.find((plan) => plan.id === subscription?.plan)
  return (
    <section className="panel">
      <h2>Subscription</h2>
      <p>
        {current ? `${current.name} · ` : ''}
        {states[subscription?.state ?? 'unsubscribed']}
      </p>
      {subscription?.expires_at && (
        <p>
          Expires <DateText value={subscription.expires_at} />
        </p>
      )}
      <div className="subscription-plans">
        {plans.map((plan) => (
          <article className="panel" key={plan.id}>
            <h3>{plan.name}</h3>
            <p>
              <strong>${plan.monthly}</strong> / month
            </p>
            {plan.id !== 'monthly' && <p className="muted">{plan.price}</p>}
            {admin && (
              <button className="button" disabled>
                {current?.id === plan.id
                  ? 'Current plan'
                  : `Choose ${plan.name}`}
              </button>
            )}
          </article>
        ))}
      </div>
      {admin && (
        <p className="muted">Plan purchases and changes are coming later.</p>
      )}
    </section>
  )
}
