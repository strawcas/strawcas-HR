import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { mutate } from './api'
import { Brand, Form, State } from './ui'
import { authCallback } from './useAuth'

function GoogleButton({
  client,
  label,
}: {
  client?: SupabaseClient
  label: string
}) {
  return (
    <Form
      action={async () => {
        const result = await client?.auth.signInWithOAuth({
          provider: 'google',
          options: {
            redirectTo: new URL(authCallback, window.location.origin).href,
          },
        })
        if (result?.error)
          throw new Error('Google sign-in is unavailable. Try again.')
      }}
    >
      <button className="button" disabled={!client}>
        {label}
      </button>
    </Form>
  )
}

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
        <GoogleButton client={client} label="Continue with Google" />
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
        <p>
          <Link to="/sign-up">Create an account</Link>
        </p>
      </main>
    </div>
  )
}

export function SignUp({
  client,
  error,
}: {
  client?: SupabaseClient
  error?: string
}) {
  const [email, setEmail] = useState('')
  return (
    <div className="authentication">
      <main className="auth-card">
        <Brand />
        <h1>{email ? 'Verify your email' : 'Create an account'}</h1>
        {error && <State error={error} />}
        {email ? (
          <>
            <p>
              Check {email} for a six-digit code. The code expires in 10
              minutes.
            </p>
            <Form
              key="verify"
              action={async (data) => {
                if (!client) return
                const response = await mutate('/auth/verify', 'POST', {
                  email,
                  code: data.get('code'),
                })
                const tokens = (await response.json()) as Pick<
                  Session,
                  'access_token' | 'refresh_token'
                >
                const result = await client.auth.setSession(tokens)
                if (result.error)
                  throw new Error('Email verified. Sign in to continue.')
              }}
            >
              <label>
                Verification code
                <input
                  name="code"
                  autoComplete="one-time-code"
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  required
                  autoFocus
                />
              </label>
              <button className="button primary" disabled={!client}>
                Verify email
              </button>
            </Form>
            <Form
              action={async () => {
                await mutate('/auth/resend', 'POST', { email })
              }}
              success="If verification is pending, a new code has been requested."
            >
              <button className="button">Resend code</button>
            </Form>
            <button
              type="button"
              className="button"
              onClick={() => setEmail('')}
            >
              Use a different email
            </button>
          </>
        ) : (
          <>
            <GoogleButton client={client} label="Sign up with Google" />
            <Form
              key="signup"
              action={async (data) => {
                const address = String(data.get('email'))
                await mutate('/auth/signup', 'POST', {
                  email: address,
                  password: data.get('password'),
                })
                setEmail(address)
              }}
            >
              <label>
                Work email
                <input
                  name="email"
                  autoComplete="email"
                  type="email"
                  required
                />
              </label>
              <label>
                Password
                <input
                  name="password"
                  autoComplete="new-password"
                  type="password"
                  minLength={8}
                  maxLength={128}
                  required
                />
              </label>
              <button className="button primary" disabled={!client}>
                Sign up
              </button>
            </Form>
          </>
        )}
        <p>
          <Link to="/sign-in">Sign in</Link>
        </p>
      </main>
    </div>
  )
}
