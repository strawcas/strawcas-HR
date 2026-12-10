import { ArrowRight, CircleCheck } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, mutate } from './api'
import { DEMO_LABEL, PRIVACY, PRIVACY_LABEL } from './publicPaths'

const details = [
  {
    name: 'full_name',
    label: 'Full name',
    autoComplete: 'name',
    maxLength: 120,
  },
  {
    name: 'work_email',
    label: 'Work email',
    autoComplete: 'email',
    maxLength: 254,
  },
  {
    name: 'company_name',
    label: 'Company name',
    autoComplete: 'organization',
    maxLength: 160,
  },
  { name: 'company_size', label: 'Company size' },
  {
    name: 'job_title',
    label: 'Job title',
    autoComplete: 'organization-title',
    maxLength: 120,
  },
] as const
const sizes = ['1-10', '11-50', '51-200', '201-500', '501+']

function FieldError({ name, invalid }: { name: string; invalid: boolean }) {
  if (!invalid) return null
  return (
    <span id={`${name}-error`} className="text-sm text-danger">
      {name === 'work_email'
        ? 'Enter a valid work email.'
        : 'Check this field.'}
    </span>
  )
}

export default function DemoForm() {
  const pending = useRef(false)
  const restoreFocus = useRef<string | null>(null)
  const form = useRef<HTMLFormElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const status = useRef<HTMLDivElement>(null)
  const [busy, setBusy] = useState(false)
  const [receipt, setReceipt] = useState('')
  const [error, setError] = useState('')
  const [invalid, setInvalid] = useState<string[]>([])

  useEffect(() => {
    if (receipt) {
      status.current?.focus()
    } else if (!busy && restoreFocus.current !== null) {
      const field = form.current?.elements.namedItem(restoreFocus.current)
      if (field instanceof HTMLElement) field.focus()
      else button.current?.focus()
      restoreFocus.current = null
    }
  }, [busy, error, receipt])

  function fieldProps(name: string, help?: string) {
    const flagged = invalid.includes(name)
    return {
      'aria-invalid': flagged || undefined,
      'aria-describedby':
        [help, flagged ? `${name}-error` : null].filter(Boolean).join(' ') ||
        undefined,
      onChange: () =>
        setInvalid((fields) => fields.filter((field) => field !== name)),
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending.current) return
    const data = new FormData(event.currentTarget)
    pending.current = true
    setBusy(true)
    setInvalid([])
    setError('')
    try {
      const response = await mutate(
        '/demo-requests',
        'POST',
        Object.fromEntries(data),
      )
      const result: { message: string } = await response.json()
      setReceipt(result.message)
    } catch (error) {
      restoreFocus.current = ''
      if (error instanceof ApiError) {
        restoreFocus.current = error.fields[0] ?? ''
        setInvalid(error.fields)
        setError(error.message)
      } else {
        setError(
          'We couldn’t submit your request. Check your connection and try again.',
        )
      }
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  return (
    <div className="demo-card">
      {!receipt && (
        <form
          ref={form}
          aria-label="Demo request"
          aria-busy={busy}
          onSubmit={(event) => void submit(event)}
        >
          <fieldset disabled={busy} className="grid gap-4 sm:grid-cols-2">
            <legend className="sr-only">Demo request details</legend>
            {details.map((field) => (
              <div key={field.name}>
                <label>
                  {field.label}
                  {field.name === 'company_size' ? (
                    <select
                      name={field.name}
                      required
                      defaultValue=""
                      {...fieldProps(field.name)}
                    >
                      <option value="" disabled>
                        Select a size
                      </option>
                      {sizes.map((size) => (
                        <option key={size} value={size}>
                          {size.replace('-', '–')} employees
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      name={field.name}
                      type={field.name === 'work_email' ? 'email' : 'text'}
                      autoComplete={field.autoComplete}
                      maxLength={field.maxLength}
                      required
                      {...fieldProps(field.name)}
                    />
                  )}
                </label>
                <FieldError
                  name={field.name}
                  invalid={invalid.includes(field.name)}
                />
              </div>
            ))}
            <div className="sm:col-span-2">
              <label htmlFor="additional-info">
                Additional information (optional)
              </label>
              <textarea
                id="additional-info"
                name="additional_info"
                rows={3}
                maxLength={2000}
                className="mt-1.5 resize-y"
                {...fieldProps('additional_info', 'demo-info-help')}
              />
              <p id="demo-info-help" className="mt-1 text-sm text-taupe">
                Please keep applicant details and résumés out of this form.
              </p>
              <FieldError
                name="additional_info"
                invalid={invalid.includes('additional_info')}
              />
            </div>
            <p className="text-sm leading-6 text-taupe sm:col-span-2">
              See the{' '}
              <Link
                to={PRIVACY}
                target="_blank"
                rel="noopener"
                className="font-semibold text-ink underline underline-offset-3"
              >
                {PRIVACY_LABEL}
                <span className="sr-only"> (opens in a new tab)</span>
              </Link>{' '}
              for how we use your details.
            </p>
            <div hidden aria-hidden="true">
              <input name="website" autoComplete="off" tabIndex={-1} />
            </div>
            <button
              ref={button}
              className="button primary min-h-11 sm:col-span-2"
              type="submit"
            >
              {busy ? 'Sending…' : DEMO_LABEL}{' '}
              <ArrowRight size={16} aria-hidden />
            </button>
          </fieldset>
        </form>
      )}
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
      <div role="status" ref={status} tabIndex={-1}>
        {busy && <span className="sr-only">Sending demo request…</span>}
        {receipt && (
          <div className="flex items-start gap-3 text-forest">
            <CircleCheck size={23} className="shrink-0" aria-hidden />
            <p className="text-base font-semibold">{receipt}</p>
          </div>
        )}
      </div>
    </div>
  )
}
