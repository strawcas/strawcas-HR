import { useEffect } from 'react'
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
import { AcceptInvite, SignIn } from './AuthPages'
import { useAuth } from './useAuth'
import { Brand, State } from './ui'
import { useResource } from './useResource'
import type { Me } from './types'
import SettingsPage from './SettingsPage'
import { JobEditor, JobPage, JobsPage, PublicJob } from './JobsPages'
import { ApplicantPage, ApplicantsPage } from './ApplicantsPages'
import DashboardPage from './DashboardPage'
import { AgentActivity } from './ScreeningPages'
import LandingPage from './LandingPage'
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
  const isInvite = location.pathname === '/accept-invite'
  const me = useResource<Me>(token && !isInvite ? '/me' : null, token)
  const refresh = me.reload
  useEffect(() => {
    window.addEventListener(accessChanged, refresh)
    return () => window.removeEventListener(accessChanged, refresh)
  }, [refresh])
  const signOut = () => {
    void client?.auth.signOut({ scope: 'local' })
  }
  if (isInvite) return <AcceptInvite client={client} session={session} />
  if (session === undefined)
    return (
      <div className="authentication">
        <Brand />
        <State loading />
      </div>
    )
  if (!session)
    return location.pathname === '/sign-in' ? (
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
  if (!me.data || !token)
    return (
      <div className="authentication">
        <Brand />
        <State loading />
      </div>
    )

  return (
    <div className="workspace">
      <a className="skip-link" href="#workspace-content">
        Skip to content
      </a>
      <aside className="sidebar">
        <Link to="/dashboard">
          <Brand />
        </Link>
        <div className="organization">{me.data.organization.name}</div>
        <nav aria-label="Workspace">
          {navigation.map(([label, path, Icon]) => (
            <NavLink key={path} to={path}>
              <Icon size={18} aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="identity">{me.data.member.email}</div>
          <button className="sign-out" onClick={signOut}>
            <LogOut size={17} aria-hidden /> Sign out
          </button>
        </div>
      </aside>
      <main id="workspace-content" className="workspace-content" tabIndex={-1}>
        <Routes>
          <Route
            path="/sign-in"
            element={<Navigate to="/dashboard" replace />}
          />
          <Route path="/dashboard" element={<DashboardPage token={token} />} />
          <Route
            path="/agent-activity"
            element={<AgentActivity token={token} />}
          />
          <Route path="/jobs" element={<JobsPage token={token} />} />
          <Route path="/jobs/new" element={<JobEditor token={token} />} />
          <Route path="/jobs/:jobId" element={<JobPage token={token} />} />
          <Route
            path="/applicants"
            element={<ApplicantsPage token={token} />}
          />
          <Route
            path="/applicants/:applicationId"
            element={<ApplicantPage token={token} />}
          />
          <Route
            path="/settings"
            element={
              <SettingsPage me={me.data} token={token} refresh={refresh} />
            }
          />
          <Route
            path="*"
            element={<State error="This page could not be found." />}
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
          <Route path={PRIVACY} element={<PrivacyPage />} />
          <Route path={TERMS} element={<TermsPage />} />
        </Route>
        <Route path="/apply/:publicId" element={<PublicJob />} />
        <Route path="*" element={<Workspace />} />
      </Routes>
    </BrowserRouter>
  )
}
