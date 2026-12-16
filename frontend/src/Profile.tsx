import type { SupabaseClient } from '@supabase/supabase-js'
import { mutate } from './api'
import { roleLabel, type Me } from './types'
import { Form } from './ui'
import { authCallback } from './useAuth'

export default function Profile({
  me,
  client,
  token,
  refresh,
}: {
  me: Me
  client?: SupabaseClient
  token: string
  refresh: () => void
}) {
  return (
    <section className="panel">
      <h2>Profile</h2>
      <p>Role: {roleLabel(me.member?.role)}</p>
      <Form
        action={async (data) => {
          await mutate(
            '/me/profile',
            'PATCH',
            { name: data.get('name'), birthday: data.get('birthday') || null },
            token,
          )
          refresh()
        }}
        success="Profile saved."
      >
        <label>
          Name
          <input
            name="name"
            defaultValue={me.profile.name}
            maxLength={160}
            required
          />
        </label>
        <label>
          Birthday
          <input
            name="birthday"
            type="date"
            defaultValue={me.profile.birthday ?? ''}
          />
        </label>
        <button className="button primary">Save profile</button>
      </Form>
      <h3>Email</h3>
      <p>Current verified email: {me.profile.email}</p>
      <Form
        action={async (data) => {
          const email = String(data.get('email')).trim().toLowerCase()
          if (email === me.profile.email)
            throw new Error('Enter a different email address.')
          const result = await client?.auth.updateUser(
            { email },
            {
              emailRedirectTo: new URL(authCallback, window.location.origin)
                .href,
            },
          )
          if (!result || result.error)
            throw new Error(
              'The email change could not be requested. Check the address or try again later.',
            )
        }}
        success="Follow the confirmation instructions sent to your current and new email addresses."
      >
        <label>
          New email
          <input type="email" name="email" autoComplete="email" required />
        </label>
        <button className="button" disabled={!client}>
          Request email change
        </button>
      </Form>
    </section>
  )
}
