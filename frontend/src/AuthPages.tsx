import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { useNavigate } from 'react-router-dom'
import { Brand, Form, State } from './ui'

export function SignIn({
  client,
  error,
}: {
  client?: SupabaseClient
  error?: string
}) {
  return (
    <div className="authentication">
      <main className="auth-card">
        <Brand />
        <h1>Sign in</h1>
        <p className="muted">Access your recruitment workspace.</p>
        {error && <State error={error} />}
        <Form
          action={async (data) => {
            if (!client) return
            const result = await client.auth.signInWithPassword({
              email: String(data.get('email')),
              password: String(data.get('password')),
            })
            if (result.error)
              throw new Error('Sign-in failed. Check your email and password.')
          }}
        >
          <label>
            Work email
            <input name="email" autoComplete="email" type="email" required />
          </label>
          <label>
            Password
            <input
              name="password"
              autoComplete="current-password"
              type="password"
              required
            />
          </label>
          <button className="button primary" disabled={!client}>
            Sign in
          </button>
        </Form>
      </main>
    </div>
  )
}

export function AcceptInvite({
  client,
  session,
}: {
  client?: SupabaseClient
  session?: Session | null
}) {
  const navigate = useNavigate()
  return (
    <div className="authentication">
      <main className="auth-card">
        <Brand />
        <h1>Accept invitation</h1>
        {session === undefined ? (
          <State loading />
        ) : !session || !client ? (
          <State error="This invitation link is unavailable. Ask your organization admin for help." />
        ) : (
          <Form
            action={async (data) => {
              const result = await client.auth.updateUser({
                password: String(data.get('password')),
              })
              if (result.error) throw new Error(result.error.message)
              navigate('/dashboard', { replace: true })
            }}
          >
            <label>
              Create a password
              <input
                name="password"
                type="password"
                autoComplete="new-password"
                required
                minLength={8}
              />
            </label>
            <button className="button primary">Accept invitation</button>
          </Form>
        )}
      </main>
    </div>
  )
}
