import { expect, test } from '@playwright/test'
import type { Me } from '../frontend/src/types'
import {
  fillApplicant,
  headers,
  jobFields,
  local,
  passwordLogin,
  stubAuth,
} from './pilotHelpers'

test('a failed Google callback shows an error and lets the user sign in again', async ({
  page,
}) => {
  await stubAuth(page)
  await page.goto(
    '/auth/callback?error=access_denied&error_description=Cancelled',
  )
  await expect(page.getByRole('alert')).toContainText('could not be completed')
  await expect(page).toHaveURL('/auth/callback')
  await page.getByRole('link', { name: 'Sign in' }).click()
  await expect(
    page.getByRole('button', { name: 'Continue with Google' }),
  ).toBeEnabled()
})

test('password and Google logins retain the same profile and management membership without a plan', async ({
  page,
}) => {
  const email = 'link-test@example.com'
  await passwordLogin(page, email)
  await expect(
    page.getByRole('heading', { name: 'Join an organization' }),
  ).toBeVisible()
  await page.getByLabel('Name', { exact: true }).fill('Link Test')
  await page.getByLabel('Birthday').fill('1995-01-10')
  await page.getByRole('button', { name: 'Save profile' }).click()
  await expect(page.getByText('Profile saved.')).toBeVisible()
  await page.getByLabel('Organization name').fill('Link Workspace')
  await page.getByRole('button', { name: 'Create organization' }).click()
  await expect(page.getByText('No subscription', { exact: true })).toBeVisible()
  const before: Me = await (
    await page.request.get('/api/me', { headers: headers(email) })
  ).json()
  expect(before.member?.role).toBe('admin')
  expect(before.organization?.management_id).toBe(before.member?.id)
  await page.getByRole('button', { name: 'Sign out' }).click()
  const loaded = page.waitForResponse(
    (response) => response.url() === local + '/api/me' && response.ok(),
  )
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  const after: Me = await (await loaded).json()
  expect(after.profile).toEqual(before.profile)
  expect(after.member).toEqual(before.member)
  expect(after.organization).toEqual(before.organization)
  await expect(page).toHaveURL('/settings?section=subscription')
  await page.getByRole('link', { name: 'Profile' }).click()
  await expect(page.getByLabel('Birthday')).toHaveValue('1995-01-10')
  await expect(page.getByLabel('Name', { exact: true })).toHaveValue(
    'Link Test',
  )
  await expect(page.getByText('Role: Admin')).toBeVisible()
  await expect(page.getByRole('combobox')).toHaveCount(0)
  await page.route('**/auth/v1/user*', async (route) => {
    if (route.request().method() !== 'PUT') return route.fallback()
    await route.fulfill({
      status: 422,
      json: { error_code: 'email_exists', msg: 'Email already registered' },
    })
  })
  await page.getByLabel('New email').fill('admin@example.com')
  await page.getByRole('button', { name: 'Request email change' }).click()
  await expect(page.getByRole('alert')).toContainText('could not be requested')
  await page.reload()
  await expect(page.getByText('Current verified email: ' + email)).toBeVisible()
  await expect(page.locator('.organization')).toHaveText('Link Workspace')
  await expect(page.getByText('Role: Admin')).toBeVisible()
})

test('an unsubscribed manager can review a join request and grant read-only membership', async ({
  page,
  browser,
}) => {
  const guest = await browser.newPage()
  const email = 'join-without-plan@example.com'
  await passwordLogin(page, 'manager-without-plan@example.com')
  await page.getByLabel('Organization name').fill('New Workspace')
  await page.getByRole('button', { name: 'Create organization' }).click()
  await page.getByRole('link', { name: 'Organization', exact: true }).click()
  await page.getByLabel('Organization name').fill('Unsubscribed Workspace')
  await page.getByRole('button', { name: 'Save organization' }).click()
  await expect(page.locator('.organization')).toHaveText(
    'Unsubscribed Workspace',
  )
  const issue = page.getByRole('button', { name: 'Generate join code' })
  const code = page.getByLabel('New join code')
  await issue.click()
  await expect(code).toBeVisible()
  await page.getByRole('button', { name: 'Revoke code' }).click()
  await expect(code).toHaveCount(0)
  await issue.click()
  const invitation = await code.inputValue()

  await passwordLogin(guest, email)
  await guest.getByLabel('Name', { exact: true }).fill('Pending Member')
  await guest.getByRole('button', { name: 'Save profile' }).click()
  for (const decision of ['Decline', 'Approve']) {
    await guest.getByLabel('Join code', { exact: true }).fill(invitation)
    await guest.getByRole('button', { name: 'Request to join' }).click()
    await expect(guest.getByText(/awaiting approval/)).toBeVisible()
    await expect(guest.getByText(/declined your join request/)).toHaveCount(0)
    await expect(guest.getByRole('link', { name: 'Organization' })).toHaveCount(
      0,
    )
    await page.getByRole('button', { name: 'Refresh requests' }).click()
    const request = page.getByRole('listitem').filter({ hasText: email })
    await expect(
      request.getByText('Pending Member', { exact: true }),
    ).toBeVisible()
    const decide = request.getByRole('button', {
      name: decision + ' Pending Member',
    })
    await decide.click()
    await expect(decide).toHaveCount(0)
    await guest.reload()
    if (decision === 'Decline')
      await expect(guest.getByText(/declined your join request/)).toBeVisible()
  }
  await expect(guest.getByText('Role: No role')).toBeVisible()
  await guest.getByRole('link', { name: 'Organization', exact: true }).click()
  await expect(guest.getByText('Management account · Admin')).toBeVisible()
  await expect(guest.locator('.organization')).toHaveText(
    'Unsubscribed Workspace',
  )
  await expect(
    guest.getByRole('button', {
      name: /Save organization|Save role|Generate join code/,
    }),
  ).toHaveCount(0)
  await expect(guest.getByRole('link', { name: 'Jobs' })).toHaveCount(0)
  await guest.close()
})

test('a public link accepts applications during grace and after renewal but rejects an open form at lockout', async ({
  page,
  request,
}) => {
  const manager = headers('intake@example.com')
  const job = await (
    await request.post('/api/jobs', { headers: manager, data: jobFields })
  ).json()
  expect(
    (
      await request.post(`/api/jobs/${job.id}/publication/publish`, {
        headers: manager,
      })
    ).ok(),
  ).toBe(true)
  const link = '/apply/' + job.public_id
  async function prepare(name: string) {
    await page.goto(link)
    await fillApplicant(page, name, name + '@example.com')
    await page.getByLabel('Résumé').setInputFiles('data/pilot/sample.pdf')
  }
  const submit = page.getByRole('button', { name: 'Submit application' })
  const received = page.getByText(/Your application has been received/)
  async function transition(state: string) {
    expect((await request.post('/api/test/intake/' + state)).ok()).toBe(true)
  }
  await transition('grace')
  await prepare('Grace')
  await submit.click()
  await expect(received).toBeVisible()
  await prepare('Locked')
  await transition('locked')
  const denied = page.waitForResponse((response) =>
    response.url().endsWith('/applications'),
  )
  await submit.click()
  expect((await denied).status()).toBe(404)
  await expect(page.getByRole('alert')).toBeVisible()
  await page.reload()
  await expect(page.getByRole('alert')).toContainText('no longer accepting')
  await transition('renewed')
  await prepare('Renewed')
  await submit.click()
  await expect(received).toBeVisible()
  const saved: { name: string }[] = await (
    await request.get('/api/applications', { headers: manager })
  ).json()
  expect(saved.map((row) => row.name).sort()).toEqual(['Grace', 'Renewed'])
})
