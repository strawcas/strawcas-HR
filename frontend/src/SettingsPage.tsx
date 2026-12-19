import type { SupabaseClient } from '@supabase/supabase-js'
import { Link, useSearchParams } from 'react-router-dom'
import OrganizationSettings from './OrganizationSettings'
import Profile from './Profile'
import SubscriptionSettings from './SubscriptionSettings'
import { Heading } from './ui'
import type { Me } from './types'

export default function SettingsPage({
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
  const [params] = useSearchParams()
  const section = params.get('section')
  return (
    <>
      <Heading title="Settings" />
      <nav className="actions settings-tabs" aria-label="Settings sections">
        <Link
          className="button"
          to="/settings"
          aria-current={!section ? 'page' : undefined}
        >
          Profile
        </Link>
        {me.organization && (
          <>
            <Link
              className="button"
              to="/settings?section=organization"
              aria-current={section === 'organization' ? 'page' : undefined}
            >
              Organization
            </Link>
            <Link
              className="button"
              to="/settings?section=subscription"
              aria-current={section === 'subscription' ? 'page' : undefined}
            >
              Subscription
            </Link>
          </>
        )}
      </nav>
      {section === 'organization' && me.organization && me.member ? (
        <OrganizationSettings
          key={me.organization.id}
          organization={me.organization}
          actor={me.member}
          token={token}
          refresh={refresh}
        />
      ) : section === 'subscription' && me.organization ? (
        <SubscriptionSettings
          key={me.organization.id + me.member?.id + me.member?.role}
          me={me}
          token={token}
          refresh={refresh}
        />
      ) : (
        <Profile
          key={me.profile.id}
          me={me}
          client={client}
          token={token}
          refresh={refresh}
        />
      )}
    </>
  )
}
