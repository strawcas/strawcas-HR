import { useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight, Inbox } from 'lucide-react'
import { errorText } from './api'
import type { Activity } from './types'

export function Brand() {
  return (
    <div className="brand">
      <img
        className="brand-mark"
        src="/logo.png"
        width={48}
        height={48}
        alt=""
      />
      <span className="sr-only">Strawcas HR</span>
      <span className="brand-wordmark" aria-hidden="true">
        strawcas <span>HR</span>
      </span>
    </div>
  )
}

export function Heading({
  title,
  description,
  action,
}: {
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <header className="page-heading">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {action}
    </header>
  )
}

export function State({
  loading,
  error,
  empty,
}: {
  loading?: boolean
  error?: string
  empty?: string
}) {
  if (error)
    return (
      <p role="alert" className="alert">
        {error}
      </p>
    )
  if (loading)
    return (
      <p role="status" className="muted">
        Loading…
      </p>
    )
  if (empty)
    return (
      <div className="empty">
        <Inbox aria-hidden size={21} />
        <p>{empty}</p>
      </div>
    )
  return null
}

export function Form({
  children,
  action,
  success,
  className,
}: {
  children: ReactNode
  action: (data: FormData) => Promise<void>
  success?: string
  className?: string
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setSaved(false)
    setError('')
    try {
      await action(new FormData(event.currentTarget))
      setSaved(true)
    } catch (error) {
      setError(errorText(error))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form
      className={className}
      onSubmit={(event) => void submit(event)}
      aria-busy={busy}
    >
      <fieldset disabled={busy} className="fields">
        {children}
      </fieldset>
      {error && <State error={error} />}
      {saved && success && (
        <p className="success" role="status">
          {success}
        </p>
      )}
    </form>
  )
}

export function DateText({ value }: { value: string }) {
  return (
    <time dateTime={value}>
      {new Intl.DateTimeFormat(undefined, {
        dateStyle: 'medium',
        timeStyle: 'short',
      }).format(new Date(value))}
    </time>
  )
}

const names: Record<string, string> = {
  'application.received': 'Application received',
  'application.updated': 'Applicant details updated',
  'application.note_added': 'Recruitment note added',
  'application.resume_updated': 'Résumé updated',
  'application.moved': 'Stage changed',
  'application.reopened': 'Decision corrected',
  'job.created': 'Job created',
  'job.updated': 'Job updated',
  'job.published': 'Job published',
  'job.closed': 'Job closed',
  'stage.added': 'Stage added',
  'stage.renamed': 'Stage renamed',
  'stage.archived': 'Stage archived',
  'stage.reordered': 'Pipeline reordered',
  'staff.invited': 'Staff invited',
  'staff.accepted': 'Invitation accepted',
  'staff.role_changed': 'Staff role changed',
  'staff.revoked': 'Staff access revoked',
  'staff.active': 'Staff access restored',
  'staff.suspended': 'Staff access suspended',
  'staff.removed': 'Staff member removed',
  'staff.join_code_created': 'Join code generated',
  'staff.join_code_revoked': 'Join code revoked',
  'staff.join_approved': 'Join request approved',
  'staff.join_declined': 'Join request declined',
  'staff.viewer_scope_changed': 'Viewer access changed',
  'organization.created': 'Organization created',
  'organization.updated': 'Organization updated',
}

export function History({
  events,
  links,
}: {
  events: Activity[]
  links?: boolean
}) {
  if (!events.length) return <State empty="No activity yet." />
  return (
    <ol className="history">
      {events.map((event) => {
        const label = names[event.action] ?? event.action
        const to =
          event.entity_type === 'application'
            ? '/applicants/'
            : event.entity_type === 'job'
              ? '/jobs/'
              : null
        return (
          <li key={event.id}>
            <div>
              {links && to ? (
                <Link to={to + event.entity_id}>
                  {label} <ArrowUpRight size={13} aria-hidden />
                </Link>
              ) : (
                <strong>{label}</strong>
              )}
              {event.details.stage && (
                <span className="muted">
                  {' '}
                  ·{' '}
                  {event.details.previous_stage
                    ? `${event.details.previous_stage} → `
                    : ''}
                  {event.details.stage}
                </span>
              )}
            </div>
            <small>
              <DateText value={event.created_at} />
              {event.actor && ` · ${event.actor}`}
            </small>
          </li>
        )
      })}
    </ol>
  )
}
