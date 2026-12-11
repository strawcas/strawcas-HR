import { useId, useRef, useState } from 'react'
import type { ChangeEventHandler, MouseEvent } from 'react'
import { errorText, mutate } from './api'
import type { Contact } from './types'

type FieldName = 'name' | 'email' | 'phone'
type Values = Record<FieldName, string>
type Autofill = {
  values: Values
  update: (name: FieldName, value: string) => void
}
const fieldNames: FieldName[] = ['name', 'email', 'phone']
const empty: Values = { name: '', email: '', phone: '' }
export const aiNotice = 'screening-v1'

function contactInput(name: FieldName, contact?: Contact, autofill?: Autofill) {
  if (autofill) {
    return {
      value: autofill.values[name],
      onChange: (e: React.ChangeEvent<HTMLInputElement>) =>
        autofill.update(name, e.currentTarget.value),
    }
  }
  return { defaultValue: contact?.[name] }
}

export function ContactFields({
  contact,
  autofill,
}: {
  contact?: Contact
  autofill?: Autofill
}) {
  return (
    <>
      <label>
        Full name
        <input
          required
          name="name"
          autoComplete="name"
          {...contactInput('name', contact, autofill)}
          maxLength={160}
        />
      </label>
      <label>
        Email address
        <input
          required
          name="email"
          type="email"
          autoComplete="email"
          {...contactInput('email', contact, autofill)}
          maxLength={254}
        />
      </label>
      <label>
        Phone number
        <input
          required
          name="phone"
          type="tel"
          autoComplete="tel"
          {...contactInput('phone', contact, autofill)}
          minLength={3}
          maxLength={50}
        />
      </label>
      <label>
        Cover letter or additional information{' '}
        <span className="muted">(optional)</span>
        <textarea
          name="additional_info"
          rows={3}
          defaultValue={contact?.additional_info}
          maxLength={8000}
        />
      </label>
    </>
  )
}

export function ResumeField({
  required,
  onChange,
}: {
  required?: boolean
  onChange?: ChangeEventHandler<HTMLInputElement>
}) {
  const description = useId()
  return (
    <div>
      <label>
        Résumé
        <input
          name="resume"
          type="file"
          accept=".pdf,.docx"
          required={required}
          onChange={onChange}
          aria-describedby={description}
        />
      </label>
      <small id={description} className="muted">
        {!required && 'Optional. '}PDF or DOCX, up to 10 MB.
      </small>
    </div>
  )
}

export function IntakeFields({
  extractionPath,
  required,
  token,
}: {
  extractionPath: (form: FormData) => string | undefined
  required?: boolean
  token?: string
}) {
  const [values, setValues] = useState(empty)
  const [file, setFile] = useState<File>()
  const [receipt, setReceipt] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [staffOptIn, setStaffOptIn] = useState(false)
  const [screening, setScreening] = useState(false)
  const revision = useRef(0)
  const touched = useRef(new Set<FieldName>())

  async function fill(event: MouseEvent<HTMLButtonElement>) {
    const form = event.currentTarget.form
    if (!form || !file || busy || (token && !staffOptIn)) return
    const path = extractionPath(new FormData(form))
    if (!path) {
      setMessage('Choose a job before using autofill.')
      return
    }
    const attempt = ++revision.current
    const current = () =>
      attempt === revision.current &&
      path === extractionPath(new FormData(form))
    const data = new FormData()
    data.set('resume', file)
    data.set('ai_autofill', 'yes')
    data.set('ai_notice', aiNotice)
    setBusy(true)
    setMessage('Reading the résumé…')
    try {
      const response = await mutate(path, 'POST', data, token)
      const suggested: Record<FieldName, string | null> & { receipt: string } =
        await response.json()
      if (!current()) return
      setValues((previous) => {
        const next = { ...previous }
        for (const name of fieldNames) {
          const suggestion = suggested[name]
          if (!touched.current.has(name) && !next[name] && suggestion)
            next[name] = suggestion
        }
        return next
      })
      if (suggested.receipt) setReceipt(suggested.receipt)
      setMessage(
        'Autofill finished. Review and complete the fields before submitting.',
      )
    } catch (error) {
      if (current()) setMessage(errorText(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <ResumeField
        required={required}
        onChange={(event) => {
          revision.current += 1
          setFile(event.currentTarget.files?.[0])
          setValues((previous) => {
            const next = { ...previous }
            for (const name of fieldNames) {
              if (!touched.current.has(name)) next[name] = ''
            }
            return next
          })
          setReceipt('')
          setMessage('')
        }}
      />
      <p className="muted privacy">
        Autofill and AI screening are optional. OpenRouter and its AI provider
        process relevant résumé information for the options you choose. You can
        also enter details manually and submit.
      </p>
      {token && (
        <label>
          <input
            type="checkbox"
            checked={staffOptIn}
            onChange={(event) => {
              setStaffOptIn(event.currentTarget.checked)
              revision.current += 1
            }}
          />
          The applicant agreed to AI autofill.
        </label>
      )}
      <button
        type="button"
        className="button"
        onClick={fill}
        disabled={!file || busy || Boolean(token && !staffOptIn)}
      >
        Use AI autofill
      </button>
      <p role="status" className="muted">
        {message}
      </p>
      <ContactFields
        autofill={{
          values,
          update: (name, value) => {
            touched.current.add(name)
            setValues((previous) => ({ ...previous, [name]: value }))
          },
        }}
      />
      <label>
        <input
          type="checkbox"
          checked={screening}
          onChange={(event) => setScreening(event.currentTarget.checked)}
        />
        {token
          ? 'The applicant agreed to AI screening.'
          : 'Allow AI to assess my documented qualifications after submission.'}
      </label>
      <input type="hidden" name="ai_notice" value={aiNotice} />
      <input
        type="hidden"
        name="ai_screening"
        value={screening ? 'yes' : 'no'}
      />
      <input type="hidden" name="extraction_receipt" value={receipt} />
    </>
  )
}
