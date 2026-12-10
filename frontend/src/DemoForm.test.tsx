import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import DemoForm from './DemoForm'

const success = 'Thank you. Your demo request has been received.'

function response(body: object, status: number) {
  return new Response(JSON.stringify(body), { status })
}

function fillRequest() {
  for (const [label, value] of [
    ['Full name', 'Demo Contact'],
    ['Work email', 'demo@example.com'],
    ['Company name', 'Studio People'],
    ['Company size', '11-50'],
    ['Job title', 'Recruiter'],
  ]) {
    fireEvent.change(screen.getByLabelText(label), { target: { value } })
  }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('requires the contact fields and sends only one request while pending', async () => {
  let accept: (response: Response) => void = () => undefined
  const fetch = vi.fn(
    () =>
      new Promise<Response>((resolve) => {
        accept = resolve
      }),
  )
  vi.stubGlobal('fetch', fetch)
  render(
    <MemoryRouter>
      <DemoForm />
    </MemoryRouter>,
  )
  const form = screen.getByRole<HTMLFormElement>('form', {
    name: 'Demo request',
  })
  const submit = screen.getByRole('button', { name: 'Request a Demo' })
  expect(form.checkValidity()).toBe(false)
  fireEvent.click(submit)
  expect(fetch).not.toHaveBeenCalled()
  fillRequest()
  expect(form.checkValidity()).toBe(true)
  fireEvent.click(submit)
  fireEvent.submit(form)
  expect(fetch).toHaveBeenCalledOnce()
  expect(fetch).toHaveBeenCalledWith(
    '/api/demo-requests',
    expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({
        full_name: 'Demo Contact',
        work_email: 'demo@example.com',
        company_name: 'Studio People',
        company_size: '11-50',
        job_title: 'Recruiter',
        additional_info: '',
        website: '',
      }),
    }),
  )
  expect(screen.getByRole('status').textContent).toBe('Sending demo request…')
  accept(response({ message: success }, 202))
  await screen.findByText(success)
  await waitFor(() =>
    expect(document.activeElement).toBe(screen.getByRole('status')),
  )
})

test('identifies invalid fields and preserves inputs through a retry', async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      response(
        {
          detail: 'Check the demo request fields.',
          fields: [['body', 'work_email']],
        },
        422,
      ),
    )
    .mockRejectedValueOnce(new TypeError('Failed to fetch'))
    .mockResolvedValueOnce(response({ message: success }, 202))
  vi.stubGlobal('fetch', fetch)
  render(
    <MemoryRouter>
      <DemoForm />
    </MemoryRouter>,
  )
  fillRequest()
  const notes = screen.getByLabelText<HTMLTextAreaElement>(
    'Additional information (optional)',
  )
  fireEvent.change(notes, { target: { value: 'Show us the pipeline.' } })
  fireEvent.click(screen.getByRole('button', { name: 'Request a Demo' }))
  expect((await screen.findByRole('alert')).textContent).toBe(
    'Check the demo request fields.',
  )
  const email = screen.getByLabelText<HTMLInputElement>('Work email')
  expect(email.getAttribute('aria-invalid')).toBe('true')
  expect(email.getAttribute('aria-describedby')).toBe('work_email-error')
  expect(email.value).toBe('demo@example.com')
  fireEvent.change(email, { target: { value: 'second@example.com' } })
  expect(email.hasAttribute('aria-invalid')).toBe(false)
  fireEvent.click(screen.getByRole('button', { name: 'Request a Demo' }))
  await screen.findByText(
    'We couldn’t submit your request. Check your connection and try again.',
  )
  expect(notes.value).toBe('Show us the pipeline.')
  fireEvent.click(screen.getByRole('button', { name: 'Request a Demo' }))
  await screen.findByText(success)
  expect(fetch).toHaveBeenLastCalledWith(
    '/api/demo-requests',
    expect.objectContaining({
      body: expect.stringContaining('Show us the pipeline.'),
    }),
  )
})
