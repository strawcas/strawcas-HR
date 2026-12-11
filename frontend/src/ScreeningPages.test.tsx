import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import { IntakeFields } from './ApplicationFields'
import { AgentActivity, ApplicantScreening } from './ScreeningPages'

const date = '2026-12-08T03:00:00Z'
const completed = {
  id: 'run1',
  application_id: 'application1',
  application_name: 'Synthetic Candidate',
  job_title: 'Analyst',
  status: 'completed',
  error: null,
  model_used: 'Nemotron Free',
  configuration: { model: 'Free' },
  available_at: date,
  started_at: date,
  finished_at: date,
  active_ms: 1100,
  input_tokens: 20,
  output_tokens: 10,
  cost: 0,
  retryable: false,
  assessment: {
    evidence: { e1: 'Built SQL reports' },
    requirements: { j1: 'SQL experience' },
    findings: {
      summary: [{ text: 'Documented SQL work', evidence_ids: ['e1'] }],
      requirements: [
        {
          text: 'Shows SQL experience',
          evidence_ids: ['e1'],
          requirement_id: 'j1',
          outcome: 'supported',
        },
      ],
    },
  },
}
const failed = {
  ...completed,
  id: 'run2',
  status: 'failed',
  error: 'Model busy',
  assessment: null,
  retryable: true,
}

function response(value: object, status = 200) {
  return new Response(JSON.stringify(value), { status })
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('autofill preserves edited fields and keeps the receipt after a partial retry', async () => {
  const upload = vi
    .fn()
    .mockResolvedValueOnce(
      response({
        name: 'Extracted Name',
        email: 'candidate@example.com',
        phone: null,
        receipt: 'receipt',
      }),
    )
    .mockResolvedValueOnce(
      response({
        name: 'Extracted Name',
        email: 'candidate@example.com',
        phone: '+1 202 555 0100',
        receipt: '',
      }),
    )
  vi.stubGlobal('fetch', upload)
  render(
    <form aria-label="Intake">
      <IntakeFields
        required
        extractionPath={() => '/public/jobs/fixture/resume-extraction'}
      />
    </form>,
  )
  const name = screen.getByRole('textbox', { name: 'Full name' })
  fireEvent.change(name, { target: { value: 'My corrected name' } })
  fireEvent.change(screen.getByLabelText('Résumé'), {
    target: { files: [new File(['fixture'], 'resume.pdf')] },
  })
  const autofill = screen.getByRole('button', { name: 'Use AI autofill' })
  fireEvent.click(autofill)
  await screen.findByText(/Autofill finished/)
  expect((name as HTMLInputElement).value).toBe('My corrected name')
  expect(
    (screen.getByRole('textbox', { name: 'Email address' }) as HTMLInputElement)
      .value,
  ).toBe('candidate@example.com')
  const form = screen.getByRole<HTMLFormElement>('form', { name: 'Intake' })
  expect(new FormData(form).get('ai_screening')).toBe('no')
  fireEvent.click(screen.getByRole('checkbox', { name: /Allow AI to assess/ }))
  expect(new FormData(form).get('ai_screening')).toBe('yes')
  fireEvent.click(autofill)
  await screen.findByText(/Autofill finished/)
  const phone = screen.getByRole<HTMLInputElement>('textbox', {
    name: 'Phone number',
  })
  expect(phone.value).toBe('+1 202 555 0100')
  expect(new FormData(form).get('extraction_receipt')).toBe('receipt')
})

test('staff autofill confirms opt-in and reports rate limits without disabling entry', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      response({ detail: 'AI is busy. Continue manually.' }, 429),
    ),
  )
  render(
    <form>
      <IntakeFields
        token="staff"
        extractionPath={() => '/jobs/fixture/resume-extraction'}
      />
    </form>,
  )
  const button = screen.getByRole<HTMLButtonElement>('button', {
    name: 'Use AI autofill',
  })
  fireEvent.change(screen.getByLabelText('Résumé'), {
    target: { files: [new File(['fixture'], 'resume.docx')] },
  })
  expect(button.disabled).toBe(true)
  fireEvent.click(
    screen.getByRole('checkbox', {
      name: 'The applicant agreed to AI autofill.',
    }),
  )
  fireEvent.click(button)
  await screen.findByText('AI is busy. Continue manually.')
  expect(
    (screen.getByRole('textbox', { name: 'Full name' }) as HTMLInputElement)
      .disabled,
  ).toBe(false)
})

test('replacing a résumé clears untouched suggestions and keeps manual edits', async () => {
  const upload = vi
    .fn()
    .mockResolvedValueOnce(
      response({
        name: 'First Name',
        email: 'first@example.com',
        phone: '5550100',
        receipt: 'first',
      }),
    )
    .mockResolvedValueOnce(
      response({
        name: 'Second Name',
        email: 'second@example.com',
        phone: '5550101',
        receipt: 'second',
      }),
    )
  vi.stubGlobal('fetch', upload)
  render(
    <form aria-label="Intake">
      <IntakeFields
        required
        extractionPath={() => '/public/jobs/fixture/resume-extraction'}
      />
    </form>,
  )
  const resume = screen.getByLabelText('Résumé')
  const button = screen.getByRole('button', { name: 'Use AI autofill' })
  const name = screen.getByRole<HTMLInputElement>('textbox', {
    name: 'Full name',
  })
  const email = screen.getByRole<HTMLInputElement>('textbox', {
    name: 'Email address',
  })
  const phone = screen.getByRole<HTMLInputElement>('textbox', {
    name: 'Phone number',
  })
  fireEvent.change(resume, {
    target: { files: [new File(['first'], 'first.pdf')] },
  })
  fireEvent.click(button)
  await screen.findByText(/Autofill finished/)
  fireEvent.change(name, { target: { value: 'Reviewed Name' } })
  fireEvent.change(phone, { target: { value: '' } })
  fireEvent.change(resume, {
    target: { files: [new File(['second'], 'second.docx')] },
  })
  expect(email.value).toBe('')
  expect(
    new FormData(
      screen.getByRole<HTMLFormElement>('form', { name: 'Intake' }),
    ).get('extraction_receipt'),
  ).toBe('')
  fireEvent.click(button)
  await screen.findByText(/Autofill finished/)
  expect(email.value).toBe('second@example.com')
  expect(name.value).toBe('Reviewed Name')
  expect(phone.value).toBe('')
})

test('a delayed autofill response cannot attach to a replacement résumé', async () => {
  let settle: ((value: Response) => void) | undefined
  vi.stubGlobal(
    'fetch',
    vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          settle = resolve
        }),
    ),
  )
  render(
    <form aria-label="Intake">
      <IntakeFields
        required
        extractionPath={() => '/public/jobs/fixture/resume-extraction'}
      />
    </form>,
  )
  const resume = screen.getByLabelText('Résumé')
  const button = screen.getByRole<HTMLButtonElement>('button', {
    name: 'Use AI autofill',
  })
  fireEvent.change(resume, {
    target: { files: [new File(['first'], 'first.pdf')] },
  })
  fireEvent.click(button)
  await screen.findByText(/Reading the résumé/)
  fireEvent.change(resume, {
    target: { files: [new File(['second'], 'second.docx')] },
  })
  await act(async () => {
    settle?.(
      response({
        name: 'Old Name',
        email: 'old@example.com',
        phone: '5550100',
        receipt: 'old',
      }),
    )
  })
  expect(button.disabled).toBe(false)
  expect(
    screen.getByRole<HTMLInputElement>('textbox', { name: 'Full name' }).value,
  ).toBe('')
  expect(
    new FormData(
      screen.getByRole<HTMLFormElement>('form', { name: 'Intake' }),
    ).get('extraction_receipt'),
  ).toBe('')
})

test('profile preserves historical evidence and requests a retry', async () => {
  const request = vi.fn(async (_path: string, init?: RequestInit) =>
    init?.method === 'POST'
      ? response({ id: 'retry' }, 202)
      : response({
          ai_screening: true,
          pending: false,
          current_id: completed.id,
          outdated: true,
          qualifications: { skills: [{ value: 'SQL' }], education: [] },
          runs: [failed, completed],
        }),
  )
  vi.stubGlobal('fetch', request)
  render(<ApplicantScreening id="application1" token="staff" hasResume />)
  await screen.findByRole('heading', { name: 'AI-generated assessment' })
  expect(screen.queryAllByText('Built SQL reports').length).toBeGreaterThan(0)
  expect(screen.getByText(/assessment is outdated/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Retry screening' }))
  await waitFor(() =>
    expect(request).toHaveBeenCalledWith(
      '/api/screening/executions/run2/retry',
      expect.objectContaining({ method: 'POST' }),
    ),
  )
})

test('the activity page shows usage and eligible retry controls', async () => {
  const request = vi.fn(async (_path: string, init?: RequestInit) =>
    init?.method === 'POST'
      ? response({ detail: 'Screening history changed' }, 409)
      : response([
          completed,
          failed,
          { ...failed, id: 'older', retryable: false },
          {
            ...completed,
            id: 'pending',
            status: 'pending',
            error: 'Waiting for capacity',
            model_used: null,
            started_at: null,
            finished_at: null,
            cost: null,
            input_tokens: null,
          },
        ]),
  )
  vi.stubGlobal('fetch', request)
  render(
    <MemoryRouter>
      <AgentActivity token="staff" />
    </MemoryRouter>,
  )
  expect(await screen.findByRole('table')).toBeTruthy()
  expect(screen.getAllByText('20 in / 10 out').length).toBeGreaterThan(0)
  expect(screen.getByText(/Waiting for capacity/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  await screen.findByText('Screening history changed')
})
