import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { get, errorText } from './api'
import {
  paymentLink,
  savedAttempt,
  settingsPath,
  openCheckout,
  type Attempt,
} from './paddle'
import { State } from './ui'

type Props = { org: string; email: string; token: string; refresh: () => void }

export function CheckoutLink({ org, email, token }: Props) {
  const location = useLocation()
  const id = new URLSearchParams(location.search).get('_ptxn')
  const [notice, setNotice] = useState('Checking your payment link…')
  useEffect(() => {
    if (!id) return
    let active = true
    let detach: (() => void) | undefined
    void paymentLink(token, id)
      .then(({ attempt, paddle }) => {
        if (!active) return
        setNotice('Complete your purchase in Paddle Checkout.')
        detach = openCheckout(paddle, org, email, attempt, setNotice)
      })
      .catch((error: unknown) => {
        if (active) setNotice(errorText(error))
      })
    return () => {
      active = false
      detach?.()
    }
  }, [token, email, org, id])
  return (
    <section className="panel space-y-4">
      <h1>Checkout</h1>
      <p role="status">{id ? notice : 'This payment link is incomplete.'}</p>
      <Link className="button" to={settingsPath}>
        Return to Subscription
      </Link>
    </section>
  )
}

export function Welcome({ org, token, refresh }: Props) {
  const [id] = useState(() => sessionStorage.getItem(savedAttempt(org)))
  const [result, setResult] = useState<Attempt['outcome']>('pending')
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    if (!id) return
    let active = true
    let timer: number
    const poll = async (remaining: number) => {
      try {
        const attempt = await get<Attempt>(
          '/billing/checkout/' + encodeURIComponent(id),
          token,
        )
        if (!active) return
        if (attempt.attempt_id !== id)
          throw new Error('The checkout could not be matched.')
        setResult(attempt.outcome)
        if (attempt.outcome === 'confirmed') refresh()
        if (attempt.outcome === 'pending') {
          if (remaining)
            timer = window.setTimeout(() => void poll(remaining - 1), 2000)
          else
            setError(
              'Confirmation is taking longer than usual. Check again before retrying payment.',
            )
        }
      } catch (reason) {
        if (active) setError(errorText(reason))
      }
    }
    void poll(15)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [id, token, refresh, retry])
  return (
    <section className="panel space-y-4">
      <h1>
        {result === 'confirmed'
          ? 'Purchase confirmed'
          : 'Purchase confirmation'}
      </h1>
      <p role="status">
        {!id
          ? 'No checkout was saved in this tab.'
          : result === 'confirmed'
            ? 'Your payment record has been verified. Review your organization’s access in Subscription.'
            : result === 'failed'
              ? 'Payment was unsuccessful. Return to Subscription to retry.'
              : 'Confirmation pending. We’re checking this purchase with Paddle.'}
      </p>
      {error && (
        <>
          <State error={error} />
          <button
            className="button"
            onClick={() => {
              setError('')
              setRetry((i) => i + 1)
            }}
          >
            Check again
          </button>
        </>
      )}
      <Link className="button primary" to={settingsPath}>
        Return to Subscription
      </Link>
    </section>
  )
}
