import { useNavigate } from 'react-router-dom'
import { mutate } from './api'
import { Form } from './ui'
import type { Me } from './types'

export default function OrganizationOnboarding({
  me,
  token,
  refresh,
}: {
  me: Me
  token: string
  refresh: () => void
}) {
  const navigate = useNavigate()
  const pending = me.join_requests.filter(
    (request) => request.state === 'pending',
  )
  const declined = me.join_requests.some(
    (request) => request.state === 'declined',
  )
  return (
    <>
      {pending.length > 0 && (
        <p className="success" role="status">
          Your join request is awaiting approval.
        </p>
      )}
      {declined && (
        <p role="status">An organization admin declined your join request.</p>
      )}
      <div className="two-column">
        <section className="panel">
          <h2>Create an organization</h2>
          <Form
            action={async (data) => {
              await mutate(
                '/organizations',
                'POST',
                Object.fromEntries(data),
                token,
              )
              navigate('/settings?section=subscription', { replace: true })
              refresh()
            }}
          >
            <label>
              Organization name
              <input name="name" maxLength={160} required />
            </label>
            <button className="button primary">Create organization</button>
          </Form>
        </section>
        <section className="panel">
          <h2>Join an organization</h2>
          {!me.profile.name && (
            <p>
              Save your name in Profile so the admin can review your request.
            </p>
          )}
          <Form
            action={async (data) => {
              await mutate(
                '/join-requests',
                'POST',
                Object.fromEntries(data),
                token,
              )
              refresh()
            }}
            success="Join request sent."
          >
            <label>
              Join code
              <input name="code" autoComplete="off" maxLength={128} required />
            </label>
            <button className="button primary" disabled={!me.profile.name}>
              Request to join
            </button>
          </Form>
        </section>
      </div>
      {pending.length > 0 && (
        <button className="button" onClick={refresh}>
          Check request status
        </button>
      )}
    </>
  )
}
