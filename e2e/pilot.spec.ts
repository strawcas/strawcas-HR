import { expect, test, type Page } from '@playwright/test'

const password = 'synthetic-staff-password'
const local = 'http://localhost:5181'
const issuer = (email: string) => ({
  id: email,
  email,
  app_metadata: {},
  user_metadata: {},
  aud: 'authenticated',
})
const token = (email: string) => `pilot:${email}`
const headers = (email: string) => ({
  Authorization: `Bearer ${token(email)}`,
})
const jobFields = {
  title: 'Recruitment Coordinator',
  department: 'People',
  location: 'Manila',
  employment_type: 'Full-time',
  description: 'Help coordinate hiring.',
  responsibilities: 'Run intake and keep records current.',
  qualifications: 'Recruitment experience.',
}
const contact = (name: string, email: string) => ({
  name,
  email,
  phone: '5550100',
})

async function stubAuth(page: Page, googleEmail?: string) {
  await page.route('**/auth/v1/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    const email =
      request.headers().authorization?.replace('Bearer pilot:', '') ??
      'admin@example.com'
    if (path.endsWith('/authorize') && googleEmail) {
      const params = new URL(request.url()).searchParams
      expect(params.get('provider')).toBe('google')
      expect(params.get('redirect_to')).toBe(`${local}/auth/callback`)
      expect(params.get('code_challenge')).toBeTruthy()
      await route.fulfill({
        status: 302,
        headers: { location: `${local}/auth/callback?code=offline-code` },
      })
    } else if (path.endsWith('/token')) {
      const login: {
        email?: string
        auth_code?: string
        code_verifier?: string
      } = request.postDataJSON()
      const account = login.auth_code ? googleEmail : login.email
      if (login.auth_code) expect(login.code_verifier).toBeTruthy()
      if (!account) throw new Error('Offline sign-in requires a fixture email.')
      await route.fulfill({
        json: {
          access_token: token(account),
          refresh_token: `refresh-${account}`,
          token_type: 'bearer',
          expires_in: 3600,
          user: issuer(account),
        },
      })
    } else if (path.endsWith('/user'))
      await route.fulfill({ json: { user: issuer(email), ...issuer(email) } })
    else await route.fulfill({ status: 204 })
  })
}

test('Google callback returns a member to the workspace and lets a new account create an organization', async ({
  page,
  browser,
}) => {
  await stubAuth(page, 'admin@example.com')
  await page.goto('/sign-in')
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await expect(
    page.getByRole('heading', { name: 'Recruitment overview' }),
  ).toBeVisible()
  await expect(page.locator('.organization')).toHaveText('Studio People')

  const newcomer = await browser.newPage({
    viewport: { width: 390, height: 844 },
  })
  await stubAuth(newcomer, 'google-new@example.com')
  await newcomer.goto(`${local}/sign-up`)
  await newcomer.getByRole('button', { name: 'Sign up with Google' }).focus()
  await expect(
    newcomer.getByRole('button', { name: 'Sign up with Google' }),
  ).toBeFocused()
  await newcomer.keyboard.press('Enter')
  await newcomer.getByLabel('Organization name').fill('New Studio')
  await newcomer.getByRole('button', { name: 'Create organization' }).click()
  await expect(
    newcomer.getByRole('heading', { name: 'Subscription' }),
  ).toBeVisible()
  await expect(
    newcomer.getByRole('button', { name: 'Choose Monthly' }),
  ).toBeDisabled()
  await expect(
    newcomer.getByRole('link', { name: 'Jobs', exact: true }),
  ).toHaveCount(0)
  await newcomer
    .getByRole('link', { name: 'Organization', exact: true })
    .click()
  await expect(newcomer.getByText('Management account · Admin')).toBeVisible()
  await newcomer.getByLabel('Organization name').fill('Renamed Studio')
  await newcomer.getByRole('button', { name: 'Save organization' }).click()
  await expect(newcomer.locator('.organization')).toHaveText('Renamed Studio')
  await newcomer.getByRole('button', { name: 'Generate join code' }).click()
  await expect(newcomer.getByLabel('New join code')).not.toHaveValue('')
  expect(
    await newcomer.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390)
  await newcomer.close()
})

async function signIn(page: Page, email: string) {
  await stubAuth(page)
  await page.goto('/sign-in')
  await page.getByLabel('Work email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(
    page.getByRole('heading', { name: 'Recruitment overview' }),
  ).toBeVisible()
}

async function fillApplicant(page: Page, name: string, email: string) {
  await page.getByLabel('Full name').fill(name)
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Phone number').fill('5550100')
}

test('staff approval, intake, correction, and organization isolation', async ({
  page,
  browser,
  request,
}) => {
  test.setTimeout(60_000)
  await signIn(page, 'admin@example.com')
  await page.getByRole('link', { name: 'Settings' }).click()
  await page.getByRole('link', { name: 'Organization', exact: true }).click()
  await page.getByRole('button', { name: 'Generate join code' }).click()
  const code = await page.getByLabel('New join code').inputValue()

  const recruiter = await browser.newPage()
  await stubAuth(recruiter)
  await recruiter.goto(`${local}/sign-up`)
  await recruiter.getByLabel('Work email').fill('invited@example.com')
  await recruiter.getByLabel('Password', { exact: true }).fill(password)
  await recruiter.getByRole('button', { name: 'Sign up', exact: true }).click()
  await recruiter.getByRole('button', { name: 'Resend code' }).click()
  await expect(recruiter.getByText(/new code has been requested/)).toBeVisible()
  await recruiter.getByLabel('Verification code').fill('000000')
  await recruiter.getByRole('button', { name: 'Verify email' }).click()
  await expect(recruiter.getByRole('alert')).toContainText('invalid or expired')
  await recruiter.getByLabel('Verification code').fill('123456')
  await recruiter.getByRole('button', { name: 'Verify email' }).click()
  await expect(
    recruiter.getByRole('heading', { name: 'Set up your workspace' }),
  ).toBeVisible()
  await recruiter.getByLabel('Name', { exact: true }).fill('Invited Recruiter')
  await recruiter.getByRole('button', { name: 'Save profile' }).click()
  await recruiter.getByLabel('Join code', { exact: true }).fill(code)
  await recruiter.getByRole('button', { name: 'Request to join' }).click()
  await expect(recruiter.getByText(/awaiting approval/)).toBeVisible()
  await expect(
    recruiter.getByRole('link', { name: 'Organization', exact: true }),
  ).toHaveCount(0)
  await page.getByRole('button', { name: 'Refresh requests' }).click()
  await expect(
    page.getByText('invited@example.com', { exact: true }),
  ).toBeVisible()
  await page.getByRole('button', { name: 'Decline Invited Recruiter' }).click()
  await expect(
    page.getByRole('button', { name: 'Decline Invited Recruiter' }),
  ).toHaveCount(0)
  await recruiter.getByRole('button', { name: 'Check request status' }).click()
  await expect(recruiter.getByText(/declined your join request/)).toBeVisible()
  await recruiter.getByRole('button', { name: 'Request to join' }).click()
  await expect(recruiter.getByText(/awaiting approval/)).toBeVisible()
  await page.getByRole('button', { name: 'Refresh requests' }).click()
  await page.getByRole('button', { name: 'Approve Invited Recruiter' }).click()
  await expect(
    page.getByRole('button', { name: 'Approve Invited Recruiter' }),
  ).toHaveCount(0)
  await recruiter.getByRole('button', { name: 'Check request status' }).click()
  await expect(recruiter.getByText('Role: No role')).toBeVisible()
  await recruiter
    .getByRole('link', { name: 'Organization', exact: true })
    .click()
  await expect(
    recruiter.getByRole('heading', { name: 'Members' }),
  ).toBeVisible()
  await expect(
    recruiter.getByRole('button', { name: 'Generate join code' }),
  ).toHaveCount(0)
  const invitedStaff = page
    .getByRole('listitem')
    .filter({ hasText: 'invited@example.com' })
  await invitedStaff
    .getByLabel('Role for Invited Recruiter')
    .selectOption('recruiter')
  const roleSaved = page.waitForResponse(
    (response) =>
      response.url().includes('/api/settings/staff/') &&
      response.request().method() === 'PATCH',
  )
  await invitedStaff.getByRole('button', { name: 'Save role' }).click()
  expect((await roleSaved).ok()).toBe(true)
  await recruiter.reload()
  await expect(
    recruiter.getByRole('link', { name: 'Jobs', exact: true }),
  ).toBeVisible()

  await recruiter.getByRole('link', { name: 'Jobs' }).click()
  await recruiter.getByRole('link', { name: 'New job' }).click()
  for (const [name, value] of [
    ['Job title', jobFields.title],
    ['Department', jobFields.department],
    ['Location', jobFields.location],
    ['Employment type', jobFields.employment_type],
    ['Description', jobFields.description],
    ['Responsibilities', jobFields.responsibilities],
    ['Qualifications and requirements', jobFields.qualifications],
  ])
    await recruiter.getByLabel(name, { exact: true }).fill(value)
  await recruiter.getByRole('button', { name: 'Create draft' }).click()
  await recruiter.getByRole('button', { name: 'Edit job' }).click()
  await recruiter
    .getByLabel('Location', { exact: true })
    .fill('Manila · Hybrid')
  await recruiter.getByRole('button', { name: 'Save job' }).click()
  await expect(
    recruiter.getByText('People · Manila · Hybrid · Full-time'),
  ).toBeVisible()
  await recruiter.getByRole('button', { name: 'Publish job' }).click()
  const publicLink = recruiter.getByRole('link', { name: 'Public page' })
  const publicPath = await publicLink.getAttribute('href')
  expect(publicPath).toBeTruthy()
  await recruiter.getByRole('button', { name: 'Copy public link' }).click()
  await expect(
    recruiter
      .getByRole('status')
      .filter({ hasText: /public link copied|public page to copy/i }),
  ).toBeVisible()

  const anonymous = await browser.newPage({
    viewport: { width: 390, height: 844 },
  })
  await anonymous.goto(local + publicPath)
  await expect(
    anonymous.getByText('The recruiting organization uses', { exact: false }),
  ).toBeVisible()
  expect(
    await anonymous.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390)
  await fillApplicant(anonymous, 'Public Candidate', 'public@example.com')
  await anonymous.getByLabel('Résumé').setInputFiles({
    name: 'spoof.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('bad file'),
  })
  await anonymous.getByRole('button', { name: 'Submit application' }).click()
  await expect(anonymous.getByRole('alert')).toContainText('valid PDF or DOCX')
  await anonymous.getByLabel('Résumé').setInputFiles('data/pilot/sample.pdf')
  await anonymous.getByRole('button', { name: 'Submit application' }).click()
  await expect(anonymous.getByRole('status')).toContainText(
    'Your application has been received',
  )
  const secondApplicant = await browser.newPage()
  await secondApplicant.goto(local + publicPath)
  await expect(
    secondApplicant.getByRole('heading', { name: 'Apply for this job' }),
  ).toBeVisible()
  await fillApplicant(secondApplicant, 'DOCX Candidate', 'docx@example.com')
  await secondApplicant
    .getByLabel('Résumé')
    .setInputFiles('data/pilot/sample.docx')
  await secondApplicant
    .getByRole('button', { name: 'Submit application' })
    .click()
  await expect(secondApplicant.getByRole('status')).toContainText(
    'Your application has been received',
  )
  await secondApplicant.close()

  const jobUrl = recruiter.url()
  const jobId = new URL(jobUrl).pathname.split('/').at(-1)
  await recruiter.getByRole('link', { name: 'Applicants', exact: true }).click()
  await recruiter.getByLabel('Search').fill('Public')
  await recruiter.getByRole('button', { name: 'Apply filters' }).click()
  await recruiter.getByRole('link', { name: 'Public Candidate' }).click()
  const appId = new URL(recruiter.url()).pathname.split('/').at(-1)
  const downloading = recruiter.waitForEvent('download')
  await recruiter.getByRole('button', { name: 'Download résumé' }).click()
  expect((await downloading).suggestedFilename()).toBe('resume.pdf')
  await recruiter.getByLabel('Internal note').fill('Reviewed synthetic résumé.')
  await recruiter.getByRole('button', { name: 'Add note' }).click()
  await expect(recruiter.getByText('Reviewed synthetic résumé.')).toBeVisible()

  await recruiter.goto(jobUrl)
  await recruiter
    .getByLabel('Destination stage for Public Candidate')
    .selectOption({ label: 'Hired' })
  await recruiter
    .getByRole('button', { name: 'Move Public Candidate' })
    .press('Enter')
  await recruiter
    .getByLabel('Destination stage for DOCX Candidate')
    .selectOption({ label: 'Rejected' })
  await recruiter
    .getByRole('button', { name: 'Move DOCX Candidate' })
    .press('Enter')
  await recruiter.getByRole('button', { name: 'Close job' }).click()
  await expect(recruiter.getByText('closed', { exact: true })).toBeVisible()
  await anonymous.reload()
  await expect(anonymous.getByRole('alert')).toContainText(
    'no longer accepting',
  )
  await recruiter
    .getByLabel('Destination stage for Public Candidate')
    .selectOption({ label: 'Screening' })
  await recruiter
    .getByRole('button', { name: 'Reopen Public Candidate' })
    .press('Enter')
  await expect(
    recruiter.getByRole('status').filter({
      hasText: 'Public Candidate reopened',
    }),
  ).toBeVisible()
  await expect(
    recruiter.getByRole('link', { name: 'Public Candidate' }),
  ).toBeFocused()
  await recruiter
    .getByLabel('Destination stage for DOCX Candidate')
    .selectOption({ label: 'Applied' })
  await recruiter
    .getByRole('button', { name: 'Reopen DOCX Candidate' })
    .press('Enter')
  await expect(
    recruiter
      .getByRole('status')
      .filter({ hasText: 'DOCX Candidate reopened' }),
  ).toBeVisible()
  await recruiter.getByRole('link', { name: 'Public Candidate' }).click()
  const history = recruiter.locator('section').filter({
    has: recruiter.getByRole('heading', { name: 'Application history' }),
  })
  await expect(history).toContainText('Hired → Screening')
  await expect(history).toContainText('Applied → Hired')

  await recruiter.goto(jobUrl)
  await recruiter.getByRole('link', { name: 'Register applicant' }).click()
  await recruiter.getByLabel('Application source').selectOption('Referral')
  await fillApplicant(recruiter, 'Late Candidate', 'late@example.com')
  await recruiter.getByRole('button', { name: 'Save applicant' }).click()
  await expect(
    recruiter.getByRole('heading', { name: 'Late Candidate' }),
  ).toBeVisible()
  await recruiter
    .getByLabel('Résumé', { exact: false })
    .setInputFiles('data/pilot/sample.pdf')
  await recruiter.getByRole('button', { name: 'Upload résumé' }).click()
  await expect(
    recruiter.getByRole('button', { name: 'Download résumé' }),
  ).toBeVisible()

  const expired = await request.post('/api/jobs', {
    headers: headers('invited@example.com'),
    data: {
      ...jobFields,
      title: 'Expired opening',
      deadline: '2024-01-01T00:00:00Z',
    },
  })
  const expiredJob: { id: string; public_id: string } = await expired.json()
  await request.post(`/api/jobs/${expiredJob.id}/publication/publish`, {
    headers: headers('invited@example.com'),
  })
  await recruiter.goto(`${local}/jobs/${expiredJob.id}`)
  await recruiter.getByRole('link', { name: 'Register applicant' }).click()
  await recruiter.getByLabel('Application source').selectOption('Other')
  await fillApplicant(recruiter, 'Expired Job Candidate', 'expired@example.com')
  await recruiter.getByRole('button', { name: 'Save applicant' }).click()
  await expect(
    recruiter.getByRole('heading', { name: 'Expired Job Candidate' }),
  ).toBeVisible()
  await anonymous.goto(`${local}/apply/${expiredJob.public_id}`)
  await expect(anonymous.getByRole('alert')).toContainText(
    'no longer accepting',
  )

  await recruiter.getByRole('link', { name: 'Dashboard', exact: true }).click()
  await expect(
    recruiter.getByRole('link', { name: /Total applicants/ }),
  ).toContainText('4')
  await expect(
    recruiter.getByRole('link', { name: /^Hired/ }).first(),
  ).toContainText('0')
  await expect(
    recruiter.getByRole('link', { name: 'Decision corrected' }).first(),
  ).toBeVisible()
  const outside = headers('other@example.com')
  for (const path of [
    `/api/jobs/${jobId}`,
    `/api/jobs/${jobId}/stages`,
    `/api/applications/${appId}`,
    `/api/applications/${appId}/resume`,
  ]) {
    expect((await request.get(path, { headers: outside })).status()).toBe(404)
  }
  expect(
    (
      await request.post(`/api/jobs/${jobId}/applications`, {
        headers: outside,
        multipart: {
          ...contact('Outside', 'outside@example.com'),
          source: 'Other',
        },
      })
    ).status(),
  ).toBe(404)
  expect(
    (
      await request.post(`/api/applications/${appId}/notes`, {
        headers: outside,
        data: { text: 'Outside' },
      })
    ).status(),
  ).toBe(404)
  expect(
    (
      await request.post(`/api/applications/${appId}/decision/reopen`, {
        headers: outside,
        data: { stage_id: 'unknown', revision: 2 },
      })
    ).status(),
  ).toBe(404)
  const second = await request.get('/api/dashboard', { headers: outside })
  expect(await second.json()).toMatchObject({
    total_applicants: 0,
    activity: [],
  })

  await recruiter.getByRole('button', { name: 'Sign out' }).click()
  await expect(
    recruiter.getByRole('heading', { name: 'Sign in' }),
  ).toBeVisible()
  await recruiter.getByLabel('Work email').fill('invited@example.com')
  await recruiter.getByLabel('Password', { exact: true }).fill(password)
  await recruiter.getByRole('button', { name: 'Sign in' }).click()
  await expect(
    recruiter.getByRole('heading', { name: 'Recruitment overview' }),
  ).toBeVisible()
  await page.getByRole('button', { name: 'Remove Invited Recruiter' }).click()
  await expect(
    page.getByText('invited@example.com', { exact: true }),
  ).toHaveCount(0)
  await recruiter.goto('/jobs')
  await expect(
    recruiter.getByRole('heading', { name: 'Set up your workspace' }),
  ).toBeVisible()
  await anonymous.close()
  await recruiter.close()
})

test('Viewer sees scoped recruitment and loses it at the grace deadline', async ({
  page,
  request,
}) => {
  const admin = headers('admin@example.com')
  const recruiter = headers('recruiter@example.com')
  const email = 'browser-viewer@example.com'
  const viewer = headers(email)
  const field = { ...jobFields, title: 'Viewer scope coordinator' }
  const owned = await (
    await request.post('/api/jobs', { headers: recruiter, data: field })
  ).json()
  const hidden = await (
    await request.post('/api/jobs', {
      headers: admin,
      data: { ...field, title: 'Hidden admin posting' },
    })
  ).json()
  await request.post(`/api/jobs/${owned.id}/publication/publish`, {
    headers: recruiter,
  })
  const application = await request.post(`/api/jobs/${owned.id}/applications`, {
    headers: recruiter,
    multipart: {
      ...contact('Scoped Viewer Applicant', 'viewer-scope@example.com'),
      source: 'Referral',
    },
  })
  expect(application.status()).toBe(201)
  const { code } = await (
    await request.post('/api/settings/join-codes', { headers: admin })
  ).json()
  await request.patch('/api/me/profile', {
    headers: viewer,
    data: { name: 'Browser Viewer' },
  })
  const pending = await (
    await request.post('/api/join-requests', {
      headers: viewer,
      data: { code },
    })
  ).json()
  const approved = await request.post(
    `/api/settings/join-requests/${pending.id}/approved`,
    { headers: admin },
  )
  expect(approved.status()).toBe(204)
  const current = await (
    await request.get('/api/me', { headers: viewer })
  ).json()
  const path = `/api/settings/staff/${current.member.id}`
  await request.patch(path, { headers: admin, data: { role: 'viewer' } })
  await signIn(page, email)
  await page.getByRole('link', { name: 'Jobs', exact: true }).click()
  await expect(page.getByText('No jobs in this view.')).toBeVisible()
  const selected = await (
    await request.get('/api/me', { headers: recruiter })
  ).json()
  await request.put(`${path}/recruiters`, {
    headers: admin,
    data: { recruiter_ids: [selected.member.id] },
  })
  await page.evaluate(() => window.dispatchEvent(new Event('focus')))
  await expect(
    page.getByRole('link', { name: /Viewer scope coordinator/ }),
  ).toBeVisible()
  await expect(
    page.getByRole('link', { name: /Hidden admin posting/ }),
  ).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'New job' })).toHaveCount(0)
  await page.getByRole('link', { name: /Viewer scope coordinator/ }).click()
  await expect(
    page.getByRole('heading', { name: 'Recruitment pipeline' }),
  ).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Configure stages' }),
  ).toHaveCount(0)
  await page.getByRole('link', { name: 'Scoped Viewer Applicant' }).click()
  await expect(
    page.getByRole('heading', { name: 'Scoped Viewer Applicant' }),
  ).toBeVisible()
  await expect(page.getByRole('button', { name: 'Add note' })).toHaveCount(0)
  expect(
    (await request.get(`/api/jobs/${hidden.id}`, { headers: viewer })).status(),
  ).toBe(404)

  const lockAt = Date.now() + 2200
  await page.route('**/api/me', async (route) => {
    const response = await route.fetch()
    const account = await response.json()
    await route.fulfill({
      response,
      json: {
        ...account,
        server_time: new Date().toISOString(),
        subscription: {
          ...account.subscription,
          state: Date.now() < lockAt ? 'grace' : 'locked',
          locked_at: new Date(lockAt).toISOString(),
        },
      },
    })
  })
  await page.evaluate(() => window.dispatchEvent(new Event('focus')))
  await expect(page.getByRole('link', { name: 'Review renewal' })).toBeVisible()
  await expect(
    page.getByRole('heading', { name: 'Scoped Viewer Applicant' }),
  ).toHaveCount(0)
  await expect(
    page.getByRole('link', { name: 'View subscription' }),
  ).toBeVisible()
  await expect(
    page.getByRole('link', { name: 'Jobs', exact: true }),
  ).toHaveCount(0)
})

test('workspace and public status fit a narrow viewport and keep keyboard focus visible', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await signIn(page, 'recruiter@example.com')
  for (const label of ['Dashboard', 'Jobs', 'Applicants', 'Settings']) {
    await page
      .getByRole('navigation', { name: 'Workspace' })
      .getByRole('link', { name: label })
      .click()
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(390)
  }
  await page.getByRole('link', { name: 'Skip to content' }).focus()
  await expect(
    page.getByRole('link', { name: 'Skip to content' }),
  ).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('main')).toBeFocused()
})

test('public autofill preserves edits and allows manual submission', async ({
  page,
  request,
}) => {
  const created = await request.post('/api/jobs', {
    headers: headers('recruiter@example.com'),
    data: { ...jobFields, title: 'Autofill verification opening' },
  })
  expect(created.status()).toBe(201)
  const job = await created.json()
  expect(
    (
      await request.post(`/api/jobs/${job.id}/publication/publish`, {
        headers: headers('recruiter@example.com'),
      })
    ).status(),
  ).toBe(200)
  const resume = await request.get('/api/test/screening/resume/pdf')
  expect(resume.ok()).toBe(true)
  await page.goto(`/apply/${job.public_id}`)
  await expect(
    page.getByText(/Autofill and AI screening are optional/),
  ).toBeVisible()
  await page.getByLabel('Full name').fill('Corrected Autofill Applicant')
  await page.getByLabel('Phone number').fill('5550100')
  await page.getByLabel('Résumé').setInputFiles({
    name: 'screening.pdf',
    mimeType: 'application/pdf',
    buffer: await resume.body(),
  })
  await page.getByRole('button', { name: 'Use AI autofill' }).click()
  await expect(page.getByLabel('Email address')).toHaveValue(
    'browser-screening@example.com',
  )
  await expect(page.getByLabel('Full name')).toHaveValue(
    'Corrected Autofill Applicant',
  )
  const extractionPath = `**/api/public/jobs/${job.public_id}/resume-extraction`
  const autofill = page.getByRole('button', { name: 'Use AI autofill' })
  async function holdAutofill() {
    let releaseResponse: (() => void) | undefined
    const delayed = new Promise<void>((resolve) => {
      releaseResponse = resolve
    })
    await page.route(
      extractionPath,
      async (route) => {
        await delayed
        await route.fulfill({
          json: {
            name: 'Old Resume Name',
            email: 'old@example.com',
            phone: '5550199',
            receipt: 'old-receipt',
          },
        })
      },
      { times: 1 },
    )
    await autofill.click()
    await expect(page.getByRole('status')).toContainText(/Reading the résumé/)
    return releaseResponse
  }

  const releaseEdited = await holdAutofill()
  await page.getByLabel('Email address').clear()
  await page.getByLabel('Phone number').fill('5550187')
  releaseEdited?.()
  await expect(autofill).toBeEnabled()
  await expect(page.getByLabel('Email address')).toHaveValue('')
  await expect(page.getByLabel('Phone number')).toHaveValue('5550187')

  const releaseResponse = await holdAutofill()
  const replacement = await request.get('/api/test/screening/resume/docx')
  expect(replacement.ok()).toBe(true)
  await page.getByLabel('Résumé').setInputFiles({
    name: 'replacement.docx',
    mimeType:
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    buffer: await replacement.body(),
  })
  releaseResponse?.()
  await expect(autofill).toBeEnabled()
  await expect(page.getByLabel('Email address')).toHaveValue('')
  await expect(page.getByLabel('Full name')).toHaveValue(
    'Corrected Autofill Applicant',
  )
  await expect(page.locator('input[name=extraction_receipt]')).toHaveValue('')
  await page.route(
    extractionPath,
    (route) =>
      route.fulfill({
        status: 429,
        json: { detail: 'AI is busy. You can continue manually.' },
      }),
    { times: 1 },
  )
  await autofill.click()
  await expect(
    page.getByText('AI is busy. You can continue manually.'),
  ).toBeVisible()
  await page.getByLabel('Email address').fill('manual-screening@example.com')
  await expect(
    page.getByRole('checkbox', { name: /Allow AI to assess/ }),
  ).not.toBeChecked()
  await page.getByRole('button', { name: 'Submit application' }).click()
  await expect(
    page.getByText(/Your application has been received/),
  ).toBeVisible()
  const applicants = await request.get(
    '/api/applications?search=Corrected%20Autofill',
    {
      headers: headers('recruiter@example.com'),
    },
  )
  const [saved] = await applicants.json()
  await signIn(page, 'recruiter@example.com')
  await page.goto(`/applicants/${saved.id}`)
  await expect(
    page.getByText(/The applicant declined AI screening/),
  ).toBeVisible()
  await page.getByRole('link', { name: 'Agent Activity' }).click()
  await expect(
    page.getByRole('heading', { name: 'Agent Activity' }),
  ).toBeVisible()
  const declined = await request.get(
    `/api/applications/${saved.id}/screening`,
    {
      headers: headers('recruiter@example.com'),
    },
  )
  expect(await declined.json()).toMatchObject({
    ai_screening: false,
    pending: false,
    qualifications: null,
    runs: [],
  })
})

test('scanned public résumés and staff registrations without files stay available', async ({
  page,
  request,
}) => {
  const staff = headers('recruiter@example.com')
  const created = await request.post('/api/jobs', {
    headers: staff,
    data: { ...jobFields, title: 'Manual intake verification' },
  })
  expect(created.status()).toBe(201)
  const job = await created.json()
  expect(
    (
      await request.post(`/api/jobs/${job.id}/publication/publish`, {
        headers: staff,
      })
    ).ok(),
  ).toBe(true)

  const scanned = await request.get('/api/test/screening/resume/scanned')
  expect(scanned.ok()).toBe(true)
  await page.goto(`/apply/${job.public_id}`)
  await page.getByLabel('Résumé').setInputFiles({
    name: 'scanned.pdf',
    mimeType: 'application/pdf',
    buffer: await scanned.body(),
  })
  await page.getByRole('button', { name: 'Use AI autofill' }).click()
  await expect(page.getByRole('status')).toContainText(
    'There is no readable résumé text',
  )
  await fillApplicant(
    page,
    'Scanned Manual Applicant',
    'scanned-manual@example.com',
  )
  await page.getByRole('button', { name: 'Submit application' }).click()
  await expect(
    page.getByText(/Your application has been received/),
  ).toBeVisible()

  await signIn(page, 'recruiter@example.com')
  await page.goto('/applicants?register=1')
  await page
    .getByRole('combobox', { name: 'Job', exact: true })
    .first()
    .selectOption(job.id)
  await page.getByLabel('Application source').selectOption('Referral')
  await expect(
    page.getByRole('button', { name: 'Use AI autofill' }),
  ).toBeDisabled()
  await fillApplicant(
    page,
    'Staff Manual Applicant',
    'staff-manual@example.com',
  )
  await page.getByRole('button', { name: 'Save applicant' }).click()
  await expect(
    page.getByText(/The applicant declined AI screening/),
  ).toBeVisible()
  const profile = await request.get(
    `/api${new URL(page.url()).pathname.replace('/applicants/', '/applications/')}/screening`,
    { headers: staff },
  )
  expect(await profile.json()).toMatchObject({
    pending: false,
    qualifications: null,
    runs: [],
  })

  await page.goto('/applicants?register=1')
  await page
    .getByRole('combobox', { name: 'Job', exact: true })
    .first()
    .selectOption(job.id)
  await page.getByLabel('Application source').selectOption('Referral')
  await page.getByLabel('Résumé').setInputFiles({
    name: 'staff.pdf',
    mimeType: 'application/pdf',
    buffer: await (await request.get('/api/test/screening/resume/pdf')).body(),
  })
  await page.getByLabel('The applicant agreed to AI autofill.').check()
  await page.route(
    `**/api/jobs/${job.id}/resume-extraction`,
    (route) =>
      route.fulfill({
        status: 429,
        json: { detail: 'AI is busy. You can continue manually.' },
      }),
    { times: 1 },
  )
  await page.getByRole('button', { name: 'Use AI autofill' }).click()
  await expect(page.getByRole('status')).toContainText(
    'AI is busy. You can continue manually.',
  )
  await fillApplicant(
    page,
    'Staff After Rate Limit',
    'staff-after-429@example.com',
  )
  await page.getByRole('button', { name: 'Save applicant' }).click()
  await expect(
    page.getByText(/The applicant declined AI screening/),
  ).toBeVisible()
})

test('staff screens an existing applicant and retries from Agent Activity', async ({
  page,
  request,
}) => {
  const staff = headers('recruiter@example.com')
  const created = await request.post('/api/jobs', {
    headers: staff,
    data: {
      ...jobFields,
      title: 'Screening workflow opening',
      qualifications: 'SQL experience',
    },
  })
  expect(created.status()).toBe(201)
  const job = await created.json()
  expect(
    (
      await request.post(`/api/jobs/${job.id}/publication/publish`, {
        headers: staff,
      })
    ).ok(),
  ).toBe(true)

  await signIn(page, 'recruiter@example.com')
  await page.goto('/applicants?register=1')
  await page
    .getByRole('combobox', { name: 'Job', exact: true })
    .first()
    .selectOption(job.id)
  await page.getByLabel('Application source').selectOption('Referral')
  const resume = await request.get('/api/test/screening/resume/docx')
  expect(resume.ok()).toBe(true)
  await page.getByLabel('Résumé').setInputFiles({
    name: 'screening.docx',
    mimeType:
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    buffer: await resume.body(),
  })
  const autofill = page.getByRole('button', { name: 'Use AI autofill' })
  await expect(autofill).toBeDisabled()
  await page.getByLabel('The applicant agreed to AI autofill.').check()
  await page.route(
    `**/api/jobs/${job.id}/resume-extraction`,
    (route) =>
      route.fulfill({
        status: 429,
        json: { detail: 'AI is busy. You can continue manually.' },
      }),
    { times: 1 },
  )
  await autofill.click()
  await expect(
    page.getByText('AI is busy. You can continue manually.'),
  ).toBeVisible()
  await expect(page.getByLabel('Full name')).toBeEditable()
  await autofill.click()
  await expect(page.getByLabel('Full name')).toHaveValue(
    'Browser Screening Candidate',
  )
  await page.getByLabel('Phone number').fill('5550100')
  await page.getByRole('button', { name: 'Save applicant' }).click()
  await expect(
    page.getByText(/The applicant declined AI screening/),
  ).toBeVisible()
  const profile = page.url()
  const confirm = page.getByRole('button', {
    name: 'Confirm the applicant opted into AI screening',
  })
  await confirm.click()
  await page.getByRole('button', { name: 'Start screening' }).click()
  await expect(page.getByText('pending', { exact: true }).first()).toBeVisible()
  await page
    .getByRole('button', { name: 'Record that the applicant declined' })
    .click()
  await expect(
    page.getByText(/The applicant declined AI screening/),
  ).toBeVisible()
  expect((await request.post('/api/test/screening/process')).ok()).toBe(true)
  await expect(page.getByText('failed', { exact: true }).first()).toBeVisible({
    timeout: 8000,
  })
  await confirm.click()
  await expect(
    page.getByRole('button', { name: 'Retry screening' }),
  ).toBeVisible()
  await page.getByRole('link', { name: 'Agent Activity' }).click()
  const activity = page.getByRole('row', {
    name: /Browser Screening Candidate.*failed/,
  })
  await expect(
    activity.getByText(/has not opted into AI screening/),
  ).toBeVisible()
  const retry = activity.getByRole('button', { name: 'Retry' })
  await retry.focus()
  await expect(retry).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(
    page.getByRole('row', { name: /Browser Screening Candidate.*pending/ }),
  ).toBeVisible()
  expect((await request.post('/api/test/screening/process')).ok()).toBe(true)
  const completed = page.getByRole('row', {
    name: /Browser Screening Candidate.*completed/,
  })
  await expect(completed.getByText('150 in / 60 out')).toBeVisible({
    timeout: 8000,
  })
  await expect(
    completed.getByText('nvidia/nemotron-3.5-super-vl:free'),
  ).toBeVisible()
  await expect(completed.getByText('USD 0.0000')).toBeVisible()
  await expect(completed.getByText('Screening workflow opening')).toBeVisible()
  await expect(completed.locator('time')).toHaveCount(2)
  await expect(completed.getByText(/^\d+\.\ds$/)).toBeVisible()
  await completed
    .getByRole('link', { name: 'Browser Screening Candidate' })
    .click()
  await expect(page).toHaveURL(profile)
  await expect(
    page.getByRole('heading', { name: 'Résumé-derived qualifications' }),
  ).toBeVisible()
  await expect(
    page.getByRole('heading', { name: 'AI-generated assessment' }),
  ).toBeVisible()
  await expect(
    page.getByText('Skills: SQL', { exact: true }).first(),
  ).toBeVisible()

  const revised = await request.put(`/api/jobs/${job.id}`, {
    headers: staff,
    data: {
      ...jobFields,
      title: job.title,
      qualifications: 'Python experience',
    },
  })
  expect(revised.ok()).toBe(true)
  await page.reload()
  await expect(page.getByText(/This assessment is outdated/)).toBeVisible()
  await page.getByRole('button', { name: 'Repeat screening' }).click()
  await expect(page.getByText('pending', { exact: true }).first()).toBeVisible()
  expect((await request.post('/api/test/screening/process')).ok()).toBe(true)
  await expect(page.getByText(/This assessment is outdated/)).toBeHidden({
    timeout: 8000,
  })
  await expect(
    page.getByText('Insufficient evidence', { exact: true }).first(),
  ).toBeVisible()
  await expect(
    page.locator('details').filter({ hasText: 'completed' }),
  ).toHaveCount(2)

  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('link', { name: 'Agent Activity' }).click()
  await expect(
    page.getByRole('region', { name: 'Screening executions' }),
  ).toBeVisible()
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBeLessThanOrEqual(390)
})

test('Agent Activity displays the retry time and handles unavailable metrics', async ({
  page,
}) => {
  await signIn(page, 'recruiter@example.com')
  const activityRoute = '**/api/screening/executions?*'
  const retryAt = '2026-12-08T05:00:00Z'
  let delayed = false
  await page.route(activityRoute, (route) =>
    route.fulfill({
      json: delayed
        ? [
            {
              id: 'pending',
              application_id: 'example',
              application_name: 'Synthetic queued applicant',
              job_title: 'Reporting Analyst',
              status: 'pending',
              error: 'Waiting for AI provider capacity.',
              available_at: retryAt,
              started_at: null,
              finished_at: null,
              active_ms: 0,
              retryable: false,
              model_used: null,
              configuration: { model: 'Nemotron Free' },
              input_tokens: null,
              output_tokens: null,
              cost: null,
            },
          ]
        : [],
    }),
  )
  await page.getByRole('link', { name: 'Agent Activity' }).click()
  await expect(
    page.getByText('No screening executions on this page.'),
  ).toBeVisible()
  delayed = true
  await page.reload()
  const row = page.getByRole('row', { name: /Synthetic queued applicant/ })
  await expect(row.getByText('Waiting for AI provider capacity.')).toBeVisible()
  await expect(row.locator('time')).toHaveAttribute('datetime', retryAt)
  await expect(row.getByText('—', { exact: true })).toHaveCount(5)
  const table = page.getByRole('region', { name: 'Screening executions' })
  await table.focus()
  await expect(table).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(
    row.getByRole('link', { name: 'Synthetic queued applicant' }),
  ).toBeFocused()
})
