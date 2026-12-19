import { useEffect, useState } from 'react'
import {
  BrowserRouter,
  Link,
  Navigate,
  NavLink,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom'
import {
  Activity,
  BriefcaseBusiness,
  LayoutDashboard,
  LogOut,
  Settings,
  UsersRound,
} from 'lucide-react'
import { accessChanged } from './api'
import { SignIn, SignUp } from './AuthPages'
import { authCallback, useAuth } from './useAuth'
import { Brand, State } from './ui'
import { useResource } from './useResource'
import type { Me } from './types'
import SettingsPage from './SettingsPage'
import Profile from './Profile'
import OrganizationOnboarding from './OrganizationOnboarding'
import { JobEditor, JobPage, JobsPage, PublicJob } from './JobsPages'
import { ApplicantPage, ApplicantsPage } from './ApplicantsPages'
import DashboardPage from './DashboardPage'
import { AgentActivity } from './ScreeningPages'
import LandingPage from './LandingPage'
import PricingPage from './Pricing'
import { CheckoutLink, Welcome } from './Checkout'
import { settingsPath } from './paddle'
import PublicLayout from './PublicLayout'
import { PrivacyPage, TermsPage } from './LegalPages'
import { PRIVACY, TERMS } from './publicPaths'

const navigation = [
  ['Dashboard', '/dashboard', LayoutDashboard],
  ['Jobs', '/jobs', BriefcaseBusiness],
  ['Applicants', '/applicants', UsersRound],
  ['Agent Activity', '/agent-activity', Activity],
  ['Settings', '/settings', Settings],
] as const

function Workspace() {
  const { client, session, error } = useAuth()
  const location = useLocation()
  const token = session?.access_token
  const me = useResource<Me>(token ? '/me' : null, token)
  const refresh = me.reload
  const subscription = me.data?.subscription
  const next = subscription?.next_transition
  const serverTime = me.data?.server_time
  const transition = next && `${serverTime}:${next}`
  const [denied, setDenied] = useState<string>()
  const [passed, setPassed] = useState<string | null>(null)
  const state = subscription?.state
  useEffect(() => {
    if (!next || !serverTime || !transition || passed === transition) return
    const delay = Math.max(0, Date.parse(next) - Date.parse(serverTime))
    const timeout = window.setTimeout(
      () => {
        if (delay <= 2147483647) setPassed(transition)
        refresh()
      },
      Math.min(delay, 2147483647),
    )
    return () => window.clearTimeout(timeout)
  }, [next, serverTime, transition, passed, refresh])
  const pending = me.data?.join_requests.some(
    (request) => request.state === 'pending',
  )
  const memberId = me.data?.member?.id
  useEffect(() => {
    if (!pending || memberId) return
    const poll = window.setInterval(refresh, 10_000)
    return () => window.clearInterval(poll)
  }, [pending, memberId, refresh])
  useEffect(() => {
    const recheck = () => {
      setDenied(serverTime)
      refresh()
    }
    window.addEventListener(accessChanged, recheck)
    window.addEventListener('focus', refresh)
    return () => {
      window.removeEventListener(accessChanged, recheck)
      window.removeEventListener('focus', refresh)
    }
  }, [refresh, serverTime])
  const signOut = () => {
    void client?.auth.signOut({ scope: 'local' })
  }
  if (session === undefined)
    return (
      <div className="authentication">
        <Brand />
        <State loading />
      </div>
    )
  if (location.pathname === authCallback && (error || !session))
    return (
      <div className="authentication">
        <main className="auth-card">
          <Brand />
          <h1>Account confirmation</h1>
          {error ? (
            <State error={error} />
          ) : (
            <p>Sign in to check your account details.</p>
          )}
          <Link to={session ? '/settings' : '/sign-in'}>
            {session ? 'Back to settings' : 'Sign in'}
          </Link>
        </main>
      </div>
    )
  if (!session)
    return location.pathname === '/sign-up' ? (
      <SignUp client={client} error={error} />
    ) : location.pathname === '/sign-in' ? (
      <SignIn client={client} error={error} />
    ) : (
      <Navigate to="/sign-in" replace />
    )
  if (me.error)
    return (
      <div className="authentication">
        <main className="auth-card">
          <Brand />
          <State error={me.error} />
          <button className="button" onClick={signOut}>
            Sign out
          </button>
        </main>
      </div>
    )
  if (
    !me.data ||
    !token ||
    (me.loading &&
      (denied === serverTime || (transition && passed === transition)))
  )
    return (
      <div className="authentication">
        <Brand />
        <State loading />
      </div>
    )

  const { member, organization } = me.data
  const available = state === 'active' || state === 'grace'
  const recruiting =
    available && Boolean(member?.role) && member?.state === 'active'
  const writable = recruiting && member?.role !== 'viewer'
  const home = recruiting
    ? '/dashboard'
    : member?.role === 'admin' && organization
      ? settingsPath
      : '/settings'
  if (
    location.pathname === '/sign-in' ||
    location.pathname === '/sign-up' ||
    location.pathname === authCallback
  )
    return <Navigate to={home} replace />
  if (!member || !organization)
    return (
      <div className="account-onboarding">
        <header className="actions">
          <Brand />
          <button className="button" onClick={signOut}>
            Sign out
          </button>
        </header>
        <main>
          <h1>
            {member?.state === 'suspended'
              ? 'Account settings'
              : 'Set up your workspace'}
          </h1>
          {member?.state === 'suspended' ? (
            <State error="Your organization membership is suspended. Contact your organization admin." />
          ) : (
            <OrganizationOnboarding
              me={me.data}
              token={token}
              refresh={refresh}
            />
          )}
          <Profile
            me={me.data}
            client={client}
            token={token}
            refresh={refresh}
          />
        </main>
      </div>
    )
  return (
    <div className="workspace">
      <a className="skip-link" href="#workspace-content">
        Skip to content
      </a>
      <aside className="sidebar">
        <Link to={home}>
          <Brand />
        </Link>
        <div className="organization">{organization.name}</div>
        <nav aria-label="Workspace">
          {navigation
            .filter(([, path]) => recruiting || path === '/settings')
            .map(([label, path, Icon]) => (
              <NavLink key={path} to={path}>
                <Icon size={18} aria-hidden />
                {label}
              </NavLink>
            ))}
        </nav>
        <div className="sidebar-footer">
          <div className="identity">
            {me.data.profile?.email ?? member.email}
          </div>
          <button className="sign-out" onClick={signOut}>
            <LogOut size={17} aria-hidden /> Sign out
          </button>
        </div>
      </aside>
      <main id="workspace-content" className="workspace-content" tabIndex={-1}>
        {state === 'grace' && (
          <p className="renewal-reminder" role="status">
            Your organization subscription has expired.{' '}
            <Link to={settingsPath}>Review renewal</Link> before recruitment
            access ends.
          </p>
        )}
        {!available && (
          <p className="renewal-reminder" role="status">
            Recruitment access is locked.{' '}
            <Link to={settingsPath}>View subscription</Link>.
          </p>
        )}
        <Routes
          key={`${member.id}:${member.role}:${member.recruiter_ids.join(',')}`}
        >
          {recruiting && (
            <>
              <Route
                path="/dashboard"
                element={<DashboardPage token={token} />}
              />
              <Route
                path="/agent-activity"
                element={<AgentActivity token={token} readOnly={!writable} />}
              />
              <Route
                path="/jobs"
                element={<JobsPage token={token} readOnly={!writable} />}
              />
              <Route
                path="/jobs/new"
                element={
                  writable ? (
                    <JobEditor token={token} />
                  ) : (
                    <Navigate to="/jobs" replace />
                  )
                }
              />
              <Route
                path="/jobs/:jobId"
                element={<JobPage token={token} readOnly={!writable} />}
              />
              <Route
                path="/applicants"
                element={<ApplicantsPage token={token} readOnly={!writable} />}
              />
              <Route
                path="/applicants/:applicationId"
                element={<ApplicantPage token={token} readOnly={!writable} />}
              />
            </>
          )}
          {member.role === 'admin' && (
            <>
              <Route
                path="/checkout"
                element={
                  <CheckoutLink
                    org={organization.id}
                    token={token}
                    email={me.data.profile.email}
                    refresh={refresh}
                  />
                }
              />
              <Route
                path="/welcome"
                element={
                  <Welcome
                    key={organization.id}
                    org={organization.id}
                    token={token}
                    email={me.data.profile.email}
                    refresh={refresh}
                  />
                }
              />
            </>
          )}
          <Route
            path="/settings"
            element={
              <SettingsPage
                me={{ ...me.data, member, organization }}
                client={client}
                token={token}
                refresh={refresh}
              />
            }
          />
          <Route
            path="*"
            element={
              recruiting ? (
                <State error="This page could not be found." />
              ) : (
                <Navigate to={home} replace />
              )
            }
          />
        </Routes>
      </main>
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<PublicLayout />}>
          <Route index element={<LandingPage />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route path={PRIVACY} element={<PrivacyPage />} />
          <Route path={TERMS} element={<TermsPage />} />
        </Route>
        <Route path="/apply/:publicId" element={<PublicJob />} />
        <Route path="*" element={<Workspace />} />
      </Routes>
    </BrowserRouter>
  )
}
