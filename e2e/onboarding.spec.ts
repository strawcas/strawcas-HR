import { expect, test, type Page } from '@playwright/test'

const heroHeading = 'Applicant tracking system with AI screening'

async function fillDemo(page: Page) {
  await page.getByLabel('Full name').fill('Browser Demo Contact')
  await page.getByLabel('Work email').fill('browser-demo@example.com')
  await page.getByLabel('Company name').fill('Sample Studio')
  await page.getByLabel('Company size').selectOption('11-50')
  await page.getByLabel('Job title').fill('Recruiter')
}

for (const width of [320, 360, 640, 767, 768, 1440]) {
  test(`landing sections and previews fit at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 850 })
    await page.goto('/')
    const header = page.getByRole('banner')
    const navigation = header.getByRole('navigation', {
      name: 'Public navigation',
    })
    await expect(navigation).toBeVisible()
    const brand = header.getByRole('link', { name: 'Strawcas HR' })
    const footer = page.getByRole('contentinfo')
    await page.evaluate(() => document.fonts.ready)
    if (width < 768) {
      for (const element of [
        brand,
        navigation,
        footer.getByRole('link', { name: 'Strawcas HR' }),
        footer.getByRole('navigation', { name: 'Legal' }),
      ]) {
        const center = await element.evaluate((node) => {
          const { left, width } = node.getBoundingClientRect()
          return left + width / 2
        })
        expect(center).toBeCloseTo(width / 2, 0)
      }
    } else {
      const brandBox = await brand.boundingBox()
      const navigationBox = await navigation.boundingBox()
      expect(brandBox!.x + brandBox!.width).toBeLessThan(navigationBox!.x)
      expect(brandBox!.y + brandBox!.height / 2).toBeCloseTo(
        navigationBox!.y + navigationBox!.height / 2,
        0,
      )
    }
    const logo = brand.locator('img')
    await expect(logo).toHaveAttribute('src', '/logo.png')
    await expect(logo).toHaveJSProperty('complete', true)
    expect(
      await logo.evaluate((image: HTMLImageElement) => image.naturalWidth),
    ).toBeGreaterThan(0)
    await expect(page.locator('link[rel="icon"]')).toHaveAttribute(
      'href',
      '/logo.png',
    )
    const heading = page.getByRole('heading', { name: heroHeading, level: 1 })
    await expect(heading).toBeVisible()
    await expect(heading).toHaveCSS(
      'text-align',
      width < 1024 ? 'center' : 'left',
    )
    if (width < 1024) {
      const center = await heading.evaluate((node) => {
        const { left, width } = node.getBoundingClientRect()
        return left + width / 2
      })
      expect(center).toBeCloseTo(width / 2, 0)
    }
    for (const name of [
      'AI tools for recruitment',
      'How it works',
      'See the recruitment pipeline',
      'More time for candidate conversations',
      'Frequently asked questions',
      'Request a Demo',
    ]) {
      await expect(
        page.getByRole('heading', { name, exact: true }),
      ).toBeVisible()
    }
    const main = page.getByRole('main')
    const images = main.locator('img')
    await expect(main.getByRole('img')).toHaveCount(2)
    await expect(images).toHaveCount(3)
    await expect(page.getByText('Sample workspace')).toHaveCount(0)
    await expect(page.locator('a[href^="/previews/"]')).toHaveCount(0)
    for (const preview of await images.all()) {
      await preview.scrollIntoViewIfNeeded()
      await expect(preview).toHaveJSProperty('complete', true)
      expect(
        await preview.evaluate((image: HTMLImageElement) => image.naturalWidth),
      ).toBeGreaterThan(0)
    }
    await expect(footer).toBeVisible()
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width)
  })
}

test('presents the screening evidence and features', async ({ page }) => {
  await page.goto('/')
  const hero = page.getByRole('region', {
    name: heroHeading,
  })
  const assessment = hero.getByRole('figure', {
    name: 'Example AI assessment',
  })
  await expect(assessment.getByText('Supported', { exact: true })).toBeVisible()
  await expect(assessment.getByText(/Wrote SQL queries/)).toBeVisible()
  await expect(assessment.getByText('Insufficient evidence')).toBeVisible()
  await expect(
    page.getByText(/AI demos use sample data|pending provider privacy/i),
  ).toHaveCount(0)

  await hero.getByRole('link', { name: 'See AI features' }).focus()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/#features$/)
  await expect(
    page.getByRole('heading', { name: 'AI tools for recruitment' }),
  ).toBeFocused()
  for (const name of [
    'Résumé autofill',
    'Evidence-based screening',
    'Agent Activity',
  ]) {
    await expect(page.getByRole('heading', { name })).toBeVisible()
  }
})

test('landing motion follows the browser preference', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.goto('/')
  const art = page.locator('.landing-hero-art')
  const scrollArt = page.locator('.landing-scroll-art').first()
  const cta = page
    .getByRole('main')
    .getByRole('link', { name: 'Request a Demo' })
  await expect(art).toHaveCSS('animation-name', 'landing-entrance')
  await expect(scrollArt).toHaveCSS('animation-name', 'landing-entrance')
  await expect(cta).toHaveCSS('transition-duration', '0.18s, 0.18s')

  await page.emulateMedia({ reducedMotion: 'reduce' })
  await expect(art).toHaveCSS('animation-name', 'none')
  await expect(scrollArt).toHaveCSS('animation-name', 'none')
  await expect(cta).toHaveCSS('transition-duration', '0s')
})

test('keyboard users can open the form and FAQ with visible focus and sufficient contrast', async ({
  page,
}) => {
  await page.goto('/')
  const cta = page
    .getByRole('main')
    .getByRole('link', { name: 'Request a Demo' })
  await cta.focus()
  await expect(cta).toHaveCSS('outline-style', 'solid')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/#request-demo$/)
  await expect(
    page.getByRole('heading', { name: 'Request a Demo' }),
  ).toBeFocused()
  await page.keyboard.press('Tab')
  const field = page.getByLabel('Full name')
  await expect(field).toBeFocused()
  await expect(field).toHaveCSS('outline-style', 'solid')

  const contrast = await field.evaluate((input) => {
    function luminance(color: string) {
      const rgb = color
        .match(/[\d.]+/g)
        ?.slice(0, 3)
        .map(Number)
      if (!rgb || rgb.length !== 3) throw new Error(`Unexpected color ${color}`)
      const [r, g, b] = rgb.map((channel) => {
        const value = channel / 255
        return value <= 0.04045
          ? value / 12.92
          : ((value + 0.055) / 1.055) ** 2.4
      })
      return 0.2126 * r + 0.7152 * g + 0.0722 * b
    }
    function ratio(first: string, second: string) {
      const a = luminance(first)
      const b = luminance(second)
      return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
    }
    const button = input.closest('form')?.querySelector('button')
    if (!button) throw new Error('Missing submit button')
    const fieldStyle = getComputedStyle(input)
    const buttonStyle = getComputedStyle(button)
    const muted = document.getElementById('demo-info-help')
    if (!muted) throw new Error('Missing form description')
    return {
      input: ratio(fieldStyle.color, fieldStyle.backgroundColor),
      button: ratio(buttonStyle.color, buttonStyle.backgroundColor),
      secondary: ratio(
        getComputedStyle(muted).color,
        fieldStyle.backgroundColor,
      ),
      border: ratio(fieldStyle.borderColor, fieldStyle.backgroundColor),
      focus: ratio(fieldStyle.outlineColor, fieldStyle.backgroundColor),
    }
  })
  expect(contrast.input).toBeGreaterThanOrEqual(4.5)
  expect(contrast.button).toBeGreaterThanOrEqual(4.5)
  expect(contrast.secondary).toBeGreaterThanOrEqual(4.5)
  expect(contrast.border).toBeGreaterThanOrEqual(3)
  expect(contrast.focus).toBeGreaterThanOrEqual(3)

  await page.getByRole('link', { name: 'FAQ', exact: true }).focus()
  await page.keyboard.press('Enter')
  await expect(
    page.getByRole('heading', { name: 'Frequently asked questions' }),
  ).toBeFocused()
  await page.keyboard.press('Tab')
  const question = page
    .locator('summary')
    .filter({ hasText: 'Who is Strawcas HR for?' })
  await expect(question).toBeFocused()
  await expect(question).toHaveCSS('outline-style', 'solid')
  await page.keyboard.press('Space')
  await expect(page.getByText(/Strawcas HR is for HR teams/)).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(page.getByText(/Strawcas HR is for HR teams/)).toBeHidden()
})

test('public demo intake works without staff authentication', async ({
  page,
}) => {
  await page.route('**/api/auth/config', (route) => route.abort())
  await page.goto('/#request-demo')
  await fillDemo(page)
  await page.getByRole('button', { name: 'Request a Demo' }).click()
  await expect(page.getByRole('status')).toHaveText(
    'Thank you. Your demo request has been received.',
  )
  await expect(page.getByRole('status')).toBeFocused()
})

test('reports field, save, network, and throttle failures without clearing the form', async ({
  page,
}) => {
  const url = '**/api/demo-requests'
  await page.goto('/#request-demo')
  await fillDemo(page)
  const company = page.getByLabel('Company name')
  const submit = page.getByRole('button', { name: 'Request a Demo' })
  await company.fill('   ')
  await submit.click()
  await expect(company).toHaveAttribute('aria-invalid', 'true')
  await expect(company).toBeFocused()
  await expect(page.getByRole('alert')).toHaveText(
    'Check the demo request fields.',
  )
  await company.fill('Sample Studio')

  const saveError = 'The request could not be saved or loaded.'
  await page.route(
    url,
    (route) => route.fulfill({ status: 503, json: { detail: saveError } }),
    { times: 1 },
  )
  await submit.click()
  await expect(page.getByRole('alert')).toHaveText(saveError)
  await expect(submit).toBeFocused()

  await page.route(url, (route) => route.abort(), { times: 1 })
  await submit.click()
  await expect(page.getByRole('alert')).toContainText(
    'Check your connection and try again.',
  )

  const throttled = 'Too many submissions. Please try again later.'
  await page.route(
    url,
    (route) => route.fulfill({ status: 429, json: { detail: throttled } }),
    { times: 1 },
  )
  await submit.click()
  await expect(page.getByRole('alert')).toHaveText(throttled)
  await expect(company).toHaveValue('Sample Studio')
  await expect(page.getByLabel('Work email')).toHaveValue(
    'browser-demo@example.com',
  )
})

test('anonymous visitors are redirected from the staff dashboard to sign-in', async ({
  page,
}) => {
  await page.goto('/dashboard')
  await expect(page).toHaveURL(/\/sign-in$/)
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await expect(page.locator('main img')).toHaveAttribute('src', '/logo.png')
})
