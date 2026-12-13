import { expect, test } from '@playwright/test'

test('privacy and terms are public and get focus when opened from the site', async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 850 })
  await page.route('**/api/auth/config', (route) => route.abort())
  await page.goto('/privacy')
  await expect(page).toHaveTitle('Privacy Policy | Strawcas HR')
  await expect(
    page.getByRole('heading', { name: 'Privacy Policy', level: 1 }),
  ).toBeVisible()
  await expect(
    page.getByRole('heading', { name: 'Demo requests' }),
  ).toBeVisible()
  await expect(page.getByText(/pending provider privacy/i)).toHaveCount(0)
  await expect(page.locator('time[datetime="2026-12-10"]')).toHaveText(
    'December 10, 2026',
  )
  await expect(
    page.getByRole('link', { name: 'josephgabrielcastro@strawcas.online' }),
  ).toHaveAttribute('href', 'mailto:josephgabrielcastro@strawcas.online')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    360,
  )
  await page.goto('/terms')
  await expect(page).toHaveTitle('Terms of Service | Strawcas HR')
  await expect(
    page.getByRole('heading', { name: 'Terms of Service', level: 1 }),
  ).toBeVisible()
  await expect(
    page.getByRole('heading', { name: 'Hiring decisions' }),
  ).toBeVisible()
  await expect(page.locator('time[datetime="2026-12-10"]')).toHaveText(
    'December 10, 2026',
  )
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    360,
  )

  await page.goto('/#request-demo')
  await page.getByLabel('Company name').fill('Sample Studio')
  const privacy = page
    .getByRole('form', { name: 'Demo request' })
    .getByRole('link', { name: 'Privacy Policy (opens in a new tab)' })
  const newTab = page.waitForEvent('popup')
  await privacy.focus()
  await page.keyboard.press('Enter')
  const policy = await newTab
  await expect(policy).toHaveURL(/\/privacy$/)
  await expect(policy).toHaveTitle('Privacy Policy | Strawcas HR')
  await policy.close()
  await expect(page.getByLabel('Company name')).toHaveValue('Sample Studio')

  const footer = page.getByRole('navigation', { name: 'Legal' })
  await footer.getByRole('link', { name: 'Privacy Policy' }).focus()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/privacy$/)
  await expect(
    page.getByRole('heading', { name: 'Privacy Policy', level: 1 }),
  ).toBeFocused()
  expect(await page.evaluate(() => window.scrollY)).toBe(0)

  await footer.getByRole('link', { name: 'Terms of Service' }).focus()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/terms$/)
  await expect(
    page.getByRole('heading', { name: 'Terms of Service', level: 1 }),
  ).toBeFocused()
  await footer.getByRole('link', { name: 'Privacy Policy' }).click()
  await expect(page).toHaveURL(/\/privacy$/)
  await expect(page).toHaveTitle('Privacy Policy | Strawcas HR')
})

test('shared footer uses the browser year', async ({ page }) => {
  await page.clock.setFixedTime(new Date(2026, 5, 10, 12))
  await page.goto('/')
  const footer = page.getByRole('contentinfo')
  await expect(footer.getByRole('link', { name: 'Strawcas HR' })).toBeVisible()
  await expect(
    footer.getByText('© 2026 Joseph Gabriel Castro. All rights reserved.'),
  ).toBeVisible()
  await page.clock.setFixedTime(new Date(2027, 5, 10, 12))
  await page.goto('/privacy')
  await expect(
    footer.getByText('© 2027 Joseph Gabriel Castro. All rights reserved.'),
  ).toBeVisible()
})
