import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App from './App'
import { ApplicantPage, ApplicantsPage } from './ApplicantsPages'
import DashboardPage from './DashboardPage'
import { JobEditor, JobPage, JobsPage, PublicJob } from './JobsPages'
import SettingsPage from './SettingsPage'
import { SignUp } from './AuthPages'
import { get, mutate } from './api'
import { Form, History, State } from './ui'
import type {
  Activity,
  ApplicationDetail,
  DashboardData,
  JobDetail,
  Me,
} from './types'
import type { SupabaseClient } from '@supabase/supabase-js'

const auth = vi.hoisted(() => {
  const active = { access_token: 'test' }
  let listener:
    ((type: string, session: typeof active | null) => void) | undefined
  return {
    active,
    initial: null as typeof active | null,
    onAuthStateChange: vi.fn((callback: typeof listener) => {
      listener = callback
      queueMicrotask(() => listener?.('INITIAL_SESSION', auth.initial))
      return { data: { subscription: { unsubscribe: vi.fn() } } }
    }),
    signInWithPassword: vi.fn(async () => {
      listener?.('SIGNED_IN', active)
      return { error: null }
    }),
    signOut: vi.fn(async () => {
      listener?.('SIGNED_OUT', null)
    }),
    updateUser: vi.fn(async () => ({ error: null })),
    signInWithOAuth: vi.fn(async () => ({ error: null })),
    initialize: vi.fn(async () => ({ error: null })),
    setSession: vi.fn(async () => ({ error: null })),
  }
})
vi.mock('@supabase/supabase-js', () => ({ createClient: () => ({ auth }) }))

const time = '2026-12-07T02:00:00Z'
const job: JobDetail = {
  id: 'j1',
  public_id: 'public1',
  status: 'published',
  title: 'Coordinator',
  department: 'People',
  location: 'Manila',
  employment_type: 'Full time',
  description: 'Support hiring',
  responsibilities: 'Review applications',
  qualifications: 'Good judgment',
  deadline: time,
  stages: [
    { id: 'applied', label: 'Applied', kind: 'applied' },
    { id: 'screen', label: 'Screening', kind: 'intermediate' },
    { id: 'interview', label: 'Interview', kind: 'intermediate' },
    { id: 'hired', label: 'Hired', kind: 'hired' },
    { id: 'rejected', label: 'Rejected', kind: 'rejected' },
  ],
}
const event: Activity = {
  id: 'event1',
  action: 'application.reopened',
  actor: 'staff@example.com',
  created_at: time,
  entity_type: 'application',
  entity_id: 'a1',
  details: { previous_stage: 'Hired', stage: 'Applied' },
}
const applicant: ApplicationDetail = {
  id: 'a1',
  job_id: 'j1',
  job_title: job.title,
  name: 'Sample Candidate',
  email: 'sample@example.com',
  phone: '5550100',
  additional_info: 'Sample experience',
  source: 'Referral',
  stage_id: 'hired',
  stage_label: 'Hired',
  stage_revision: 1,
  created_at: time,
  has_resume: true,
  history: [event],
  notes: [{ id: 'n1', text: 'Reviewed application', created_at: time }],
}
const me = {
  profile: {
    id: 'staff',
    name: 'Test User',
    email: 'staff@example.com',
    birthday: null,
  },
  join_requests: [],
  server_time: time,
  subscription: {
    plan: 'monthly',
    state: 'active',
    expires_at: '2026-12-30T02:00:00Z',
    locked_at: '2027-01-06T02:00:00Z',
    next_transition: '2026-12-30T02:00:00Z',
    trial_eligible: true,
    trial_end: null,
    next_billed_at: null,
    pass_until: null,
    status: null,
    effective_at: null,
    scheduled_action: null,
    can_subscribe: true,
    can_buy_pass: false,
    portal: false,
    invoice: false,
    reason: 'Recruitment is available.',
  },
  member: {
    id: 'staff',
    email: 'staff@example.com',
    state: 'active',
    role: 'admin',
    name: 'Test User',
    recruiter_ids: [],
  },
  organization: { id: 'org', name: 'Studio People', management_id: 'staff' },
} satisfies Me
const dashboard: DashboardData = {
  total_applicants: 1,
  active_jobs: 1,
  new_applications: 1,
  hired: 1,
  rejected: 0,
  since: time,
  until: time,
  recent: [applicant],
  jobs: [job],
  activity: [event],
  stages: [
    {
      label: 'Screening',
      count: 0,
      stage_id: null,
      stage_kind: 'intermediate',
      job_id: null,
    },
    {
      label: 'Portfolio · Coordinator',
      count: 1,
      stage_id: 'portfolio',
      stage_kind: null,
      job_id: 'j1',
    },
  ],
}

const send = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>()

function response(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function standard(url: string, init?: RequestInit): Promise<Response> {
  const path = url.split('?')[0]
  let value: unknown
  switch (path) {
    case '/api/auth/config':
      value = { url: 'https://example.com', key: 'sb_publishable_test' }
      break
    case '/api/me':
      value = me
      break
    case '/api/jobs':
      value = init?.method === 'POST' ? job : [job]
      break
    case '/api/jobs/j1':
      value = job
      break
    case '/api/jobs/j1/stages':
      value = job.stages
      break
    case '/api/applications':
      value = [applicant]
      break
    case '/api/applications/a1':
      value = applicant
      break
    case '/api/applications/a1/screening':
      value = {
        ai_screening: null,
        pending: false,
        qualifications: null,
        current_id: null,
        outdated: false,
        runs: [],
      }
      break
    case '/api/applications/a1/resume':
      return Promise.resolve(
        new Response('pdf', { headers: { 'Content-Type': 'application/pdf' } }),
      )
    case '/api/jobs/j1/applications':
      value = applicant
      break
    case '/api/public/jobs/public1':
      value = job
      break
    case '/api/public/jobs/public1/applications':
      value = { message: 'Received.' }
      break
    case '/api/settings/staff':
      value = [
        me.member,
        {
          ...me.member,
          id: 'second',
          name: null,
          email: 'second@example.com',
          role: 'recruiter',
        },
      ]
      break
    case '/api/settings/join-codes':
      value =
        init?.method === 'POST'
          ? {
              id: 'code',
              code: 'demo-code',
              expires_at: time,
              revoked_at: null,
            }
          : []
      break
    case '/api/settings/join-requests':
      value = []
      break
    case '/api/auth/verify':
      value = { access_token: 'verified', refresh_token: 'refresh' }
      break
    case '/api/settings/activity':
      value = [event]
      break
    case '/api/dashboard':
      value = dashboard
      break
    default:
      value = {}
  }
  return Promise.resolve(response(value))
}

function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole('button', { name }))
}

beforeEach(() => {
  auth.initial = null
  window.history.replaceState({}, '', '/sign-in')
  send.mockReset().mockImplementation(standard)
  vi.stubGlobal('fetch', send)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('signs in, reaches the workspace, and signs out', async () => {
  render(<App />)
  await screen.findByRole('heading', { name: 'Sign in' })
  fireEvent.change(screen.getByLabelText('Work email'), {
    target: { value: 'staff@example.com' },
  })
  fireEvent.change(screen.getByLabelText('Password'), {
    target: { value: 'password' },
  })
  click('Sign in')
  await screen.findByRole('heading', { name: 'Recruitment overview' })
  expect(
    await screen.findByRole('link', { name: /Total applicants/ }),
  ).toBeTruthy()
  expect(
    screen.getByRole('link', { name: /Active jobs/ }).getAttribute('href'),
  ).toBe('/jobs?active=1')
  expect(screen.getByText(/Hired → Applied/)).toBeTruthy()
  click('Sign out')
  await screen.findByRole('heading', { name: 'Sign in' })
})

test('shows the public landing page even when a staff session exists', () => {
  auth.initial = auth.active
  window.history.replaceState({}, '', '/')
  render(<App />)
  expect(
    screen.getByRole('heading', {
      name: 'Applicant tracking system with AI screening',
    }),
  ).toBeTruthy()
  expect(
    screen.getByRole('link', { name: 'Sign in' }).getAttribute('href'),
  ).toBe('/sign-in')
  expect(send).not.toHaveBeenCalled()
})

test.each([
  ['/privacy', 'Privacy Policy'],
  ['/terms', 'Terms of Service'],
])('loads %s without calling staff authentication', async (path, title) => {
  window.history.replaceState({}, '', path)
  render(<App />)
  expect(screen.getByRole('heading', { name: title, level: 1 })).toBeTruthy()
  await waitFor(() => expect(document.title).toBe(`${title} | Strawcas HR`))
  expect(send).not.toHaveBeenCalled()
})

test('shows unauthorized workspace and public errors', async () => {
  auth.initial = auth.active
  send.mockImplementation((url, init) =>
    url === '/api/me'
      ? Promise.resolve(response({ detail: 'Access revoked.' }, 403))
      : standard(url, init),
  )
  render(<App />)
  expect((await screen.findByRole('alert')).textContent).toBe('Access revoked.')
  cleanup()
  window.history.replaceState({}, '', '/apply/missing')
  send.mockResolvedValue(response({ detail: 'Missing.' }, 404))
  render(<App />)
  expect((await screen.findByRole('alert')).textContent).toContain(
    'no longer accepting',
  )
})

test('renders an unconfigured sign-in and starts Google signup', async () => {
  send.mockResolvedValueOnce(response({ url: '', key: '' }))
  render(<App />)
  expect((await screen.findByRole('alert')).textContent).toContain(
    'unavailable',
  )
  cleanup()
  const client = { auth } as unknown as SupabaseClient
  render(
    <MemoryRouter>
      <SignUp client={client} />
    </MemoryRouter>,
  )
  click('Sign up with Google')
  await waitFor(() =>
    expect(auth.signInWithOAuth).toHaveBeenCalledWith({
      provider: 'google',
      options: {
        redirectTo: new URL('/auth/callback', window.location.origin).href,
      },
    }),
  )
})

test('public application form reports failed and successful submissions', async () => {
  render(
    <MemoryRouter initialEntries={['/apply/public1']}>
      <Routes>
        <Route path="/apply/:publicId" element={<PublicJob />} />
      </Routes>
    </MemoryRouter>,
  )
  await screen.findByRole('heading', { name: 'Coordinator' })
  const form = screen
    .getByRole('button', { name: 'Submit application' })
    .closest('form')!
  send.mockResolvedValueOnce(response({ detail: 'Invalid résumé.' }, 422))
  fireEvent.submit(form)
  expect((await screen.findByRole('alert')).textContent).toContain(
    'Invalid résumé',
  )
  fireEvent.submit(form)
  await screen.findByText('Received.')
})

test('configures stages, reopens a candidate, edits a job and shares a public link', async () => {
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: { writeText: vi.fn().mockResolvedValue(undefined) },
  })
  render(
    <MemoryRouter initialEntries={['/jobs/j1']}>
      <Routes>
        <Route path="/jobs/:jobId" element={<JobPage token="test" />} />
      </Routes>
    </MemoryRouter>,
  )
  await screen.findByRole('heading', { name: job.title })
  click('Copy public link')
  await screen.findByText('Public link copied.')
  click('Edit job')
  fireEvent.change(screen.getByLabelText('Location'), {
    target: { value: 'Hybrid' },
  })
  click('Save job')
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith(
      '/api/jobs/j1',
      expect.objectContaining({ method: 'PUT' }),
    ),
  )
  click('Configure stages')
  fireEvent.change(screen.getByLabelText('New stage name'), {
    target: { value: 'Portfolio' },
  })
  click('Add stage')
  await screen.findByText('Stage added.')
  click('Move Screening later')
  await screen.findByText('Pipeline order updated.')
  click('Archive Interview')
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith(
      '/api/jobs/j1/stages/interview',
      expect.objectContaining({ method: 'DELETE' }),
    ),
  )
  fireEvent.change(
    await screen.findByLabelText('Destination stage for Sample Candidate'),
    { target: { value: 'applied' } },
  )
  click('Reopen Sample Candidate')
  await screen.findByText('Sample Candidate reopened.')
  click('Close job')
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith(
      '/api/jobs/j1/publication/close',
      expect.objectContaining({ method: 'POST' }),
    ),
  )
})

test('lists and creates jobs', async () => {
  render(
    <MemoryRouter initialEntries={['/jobs?active=1']}>
      <JobsPage token="test" />
    </MemoryRouter>,
  )
  await screen.findByRole('heading', { name: 'Active jobs' })
  await screen.findByRole('heading', { name: job.title })
  cleanup()
  render(
    <MemoryRouter>
      <JobEditor token="test" />
    </MemoryRouter>,
  )
  fireEvent.submit(
    screen.getByRole('button', { name: 'Create draft' }).closest('form')!,
  )
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith(
      '/api/jobs',
      expect.objectContaining({ method: 'POST' }),
    ),
  )
})

test('filters applicants and registers against a preselected job', async () => {
  render(
    <MemoryRouter initialEntries={['/applicants?job_id=j1&register=1']}>
      <ApplicantsPage token="test" />
    </MemoryRouter>,
  )
  await screen.findByRole('heading', { name: 'Register applicant' })
  await screen.findByRole('link', { name: 'Sample Candidate' })
  const button = await screen.findByRole('button', { name: 'Save applicant' })
  const registration = within(button.closest('form')!)
  expect((registration.getByLabelText('Job') as HTMLSelectElement).value).toBe(
    'j1',
  )
  fireEvent.change(screen.getByLabelText('Search'), {
    target: { value: 'candidate' },
  })
  click('Apply filters')
  await waitFor(() =>
    expect(
      send.mock.calls.some(([url]) => url.includes('search=candidate')),
    ).toBe(true),
  )
  fireEvent.submit(button.closest('form')!)
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith(
      '/api/jobs/j1/applications',
      expect.objectContaining({ method: 'POST' }),
    ),
  )
})

test('updates applicant details and adds a note or résumé', async () => {
  render(
    <MemoryRouter initialEntries={['/applicants/a1']}>
      <Routes>
        <Route
          path="/applicants/:applicationId"
          element={<ApplicantPage token="test" />}
        />
      </Routes>
    </MemoryRouter>,
  )
  await screen.findByRole('heading', { name: 'Sample Candidate' })
  click('Edit details')
  fireEvent.change(screen.getByLabelText('Full name'), {
    target: { value: 'New Name' },
  })
  click('Save details')
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith(
      '/api/applications/a1',
      expect.objectContaining({ method: 'PUT' }),
    ),
  )
  fireEvent.change(screen.getByLabelText('Internal note'), {
    target: { value: 'Second note' },
  })
  click('Add note')
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith(
      '/api/applications/a1/notes',
      expect.objectContaining({ method: 'POST' }),
    ),
  )
  fireEvent.submit(
    screen.getByRole('button', { name: 'Replace résumé' }).closest('form')!,
  )
  await screen.findByText('Résumé saved.')
  send.mockResolvedValueOnce(response({ detail: 'Unavailable.' }, 503))
  click('Download résumé')
  await screen.findByRole('alert')
})

test('manages organization and staff and shows recruiter settings', async () => {
  const refresh = vi.fn()
  render(
    <MemoryRouter initialEntries={['/settings?section=organization']}>
      <SettingsPage me={me} token="test" refresh={refresh} />
    </MemoryRouter>,
  )
  await screen.findByRole('heading', { name: 'Join codes' })
  click('Generate join code')
  await screen.findByDisplayValue('demo-code')
  click('Save organization')
  await screen.findByText('Organization saved.')
  click('Save role')
  await screen.findByText('Role saved.')
  click(/Remove second@example.com/)
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(3))
  cleanup()
  const recruiter: Me = { ...me, member: { ...me.member, role: 'recruiter' } }
  render(
    <MemoryRouter>
      <SettingsPage me={recruiter} token="test" refresh={refresh} />
    </MemoryRouter>,
  )
  expect(screen.getByText('Role: Recruiter')).toBeTruthy()
  expect(screen.queryByText('Join codes')).toBeNull()
})

test('shows USD reference prices with unavailable billing', async () => {
  render(
    <MemoryRouter initialEntries={['/settings?section=subscription']}>
      <SettingsPage me={me} token="test" refresh={vi.fn()} />
    </MemoryRouter>,
  )
  expect(await screen.findByText('Billing is unavailable.')).toBeTruthy()
  for (const amount of ['US$1', 'US$10', 'US$48', 'US$72'])
    expect(screen.getByText(amount)).toBeTruthy()
  expect(
    screen.getByRole<HTMLButtonElement>('button', { name: 'Buy day pass' })
      .disabled,
  ).toBe(true)
  expect(send.mock.calls.map(([url]) => url)).toEqual(['/api/billing/config'])
})

test('verifies a new email through the signup and resend forms', async () => {
  const client = { auth } as unknown as SupabaseClient
  render(
    <MemoryRouter>
      <SignUp client={client} />
    </MemoryRouter>,
  )
  fireEvent.change(screen.getByLabelText('Work email'), {
    target: { value: 'signup@example.com' },
  })
  fireEvent.change(screen.getByLabelText('Password'), {
    target: { value: 'synthetic-password' },
  })
  click(/^Sign up$/)
  await screen.findByRole('heading', { name: 'Verify your email' })
  click('Resend code')
  await screen.findByText(/new code has been requested/)
  fireEvent.change(screen.getByLabelText('Verification code'), {
    target: { value: '123456' },
  })
  click('Verify email')
  await waitFor(() =>
    expect(auth.setSession).toHaveBeenCalledWith({
      access_token: 'verified',
      refresh_token: 'refresh',
    }),
  )
  click('Use a different email')
  expect(
    screen.getByRole('heading', { name: 'Create an account' }),
  ).toBeTruthy()
})

test('submitting a join request shows pending status and keeps profile settings available', async () => {
  auth.initial = auth.active
  const unaffiliated = {
    ...me,
    member: null,
    organization: null,
    subscription: null,
  }
  const pending = { id: 'pending', state: 'pending', requested_at: time }
  let submitted = false
  send.mockImplementation((url, init) => {
    if (url === '/api/join-requests' && init?.method === 'POST') {
      submitted = true
      return Promise.resolve(response(pending))
    }
    if (url === '/api/me')
      return Promise.resolve(
        response({
          ...unaffiliated,
          join_requests: submitted ? [pending] : [],
        }),
      )
    return standard(url, init)
  })
  render(<App />)
  await screen.findByRole('heading', { name: 'Set up your workspace' })
  expect(screen.queryByText(/awaiting approval/)).toBeNull()
  fireEvent.change(screen.getByLabelText('Join code'), {
    target: { value: 'synthetic-code' },
  })
  click('Request to join')
  await screen.findByText(/awaiting approval/)
  click('Save profile')
  await screen.findByText('Profile saved.')
  fireEvent.change(screen.getByLabelText('New email'), {
    target: { value: 'updated@example.com' },
  })
  click('Request email change')
  await screen.findByText(/Follow the confirmation instructions/)
  expect(
    screen.getByText('Current verified email: staff@example.com'),
  ).toBeTruthy()
  click('Check request status')
  fireEvent.change(screen.getByLabelText('Organization name'), {
    target: { value: 'New Studio' },
  })
  click('Create organization')
  await waitFor(() =>
    expect(send).toHaveBeenCalledWith(
      '/api/organizations',
      expect.objectContaining({ method: 'POST' }),
    ),
  )
})

test.each(['error=access_denied', 'code=missing-verifier'])(
  'shows a failed auth callback while signed in (%s)',
  async (query) => {
    auth.initial = auth.active
    window.history.replaceState({}, '', `/auth/callback?${query}`)
    render(<App />)
    expect((await screen.findByRole('alert')).textContent).toContain(
      'could not be completed',
    )
    expect(window.location.search).toBe('')
    expect(screen.getByRole('link', { name: 'Back to settings' })).toBeTruthy()
  },
)

test('shows an empty dashboard and handles JSON, authorization, and loading states', async () => {
  send.mockResolvedValueOnce(
    response({ ...dashboard, stages: [], jobs: [], recent: [], activity: [] }),
  )
  render(
    <MemoryRouter>
      <DashboardPage token="test" />
    </MemoryRouter>,
  )
  await screen.findByText('No activity yet.')
  expect(
    screen.getByText('No jobs are accepting public applications.'),
  ).toBeTruthy()
  const onChanged = vi.fn()
  window.addEventListener('workspace-access-changed', onChanged)
  send.mockResolvedValueOnce(response('unexpected', 403))
  await expect(get('/restricted', 'test')).rejects.toThrow(
    'Something went wrong.',
  )
  expect(onChanged).toHaveBeenCalled()
  window.removeEventListener('workspace-access-changed', onChanged)
  await mutate('/health', 'POST')
  cleanup()
  render(
    <MemoryRouter>
      <State loading />
      <State empty="Empty" />
      <History events={[]} />
      <Form
        action={async () => {
          throw new Error('Test failure')
        }}
      >
        <button>Test</button>
      </Form>
    </MemoryRouter>,
  )
  click('Test')
  await screen.findByText('Test failure')
})
