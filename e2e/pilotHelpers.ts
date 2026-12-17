import { expect, type Page } from '@playwright/test'

export const password = 'synthetic-staff-password'
export const local = 'http://localhost:5181'
const issuer = (email: string) => ({
  id: email,
  email,
  app_metadata: {},
  user_metadata: {},
  aud: 'authenticated',
})
const token = (email: string) => `pilot:${email}`
export const headers = (email: string) => ({
  Authorization: `Bearer ${token(email)}`,
})
export const jobFields = {
  title: 'Recruitment Coordinator',
  department: 'People',
  location: 'Manila',
  employment_type: 'Full-time',
  description: 'Help coordinate hiring.',
  responsibilities: 'Run intake and keep records current.',
  qualifications: 'Recruitment experience.',
}
export const contact = (name: string, email: string) => ({
  name,
  email,
  phone: '5550100',
})

export async function stubAuth(page: Page, googleEmail?: string) {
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

export async function passwordLogin(page: Page, email: string) {
  await stubAuth(page, email)
  await page.goto(local + '/sign-in')
  await page.getByLabel('Work email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

export async function signIn(page: Page, email: string) {
  await passwordLogin(page, email)
  await expect(
    page.getByRole('heading', { name: 'Recruitment overview' }),
  ).toBeVisible()
}

export async function fillApplicant(page: Page, name: string, email: string) {
  await page.getByLabel('Full name').fill(name)
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel('Phone number').fill('5550100')
}
