import { expect, test } from '@playwright/test'

test('loads the public landing page and proxies the health endpoint', async ({
  page,
}) => {
  await page.goto('/')
  await expect(
    page.getByRole('heading', {
      name: 'Applicant tracking system with AI screening',
    }),
  ).toBeVisible()
  const response = await page.request.get('/api/health')
  expect(response.ok()).toBe(true)
  expect(await response.json()).toEqual({ status: 'ok' })
})
