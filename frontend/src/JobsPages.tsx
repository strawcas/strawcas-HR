import { useState } from 'react'
import {
  ArrowUpRight,
  BriefcaseBusiness,
  Check,
  Copy,
  MapPin,
  Plus,
} from 'lucide-react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { mutate } from './api'
import { IntakeFields } from './ApplicationFields'
import Pipeline from './Pipeline'
import type { Job, JobDetail, JobFields } from './types'
import { Brand, DateText, Form, Heading, State } from './ui'
import { useResource } from './useResource'

const fields = [
  ['title', 'Job title'],
  ['department', 'Department'],
  ['location', 'Location'],
  ['employment_type', 'Employment type'],
] as const
const paragraphs = [
  ['description', 'Description'],
  ['responsibilities', 'Responsibilities'],
  ['qualifications', 'Qualifications and requirements'],
] as const
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone

export function JobsPage({
  token,
  readOnly = false,
}: {
  token: string
  readOnly?: boolean
}) {
  const [params] = useSearchParams()
  const active = params.has('active')
  const jobs = useResource<Job[]>(active ? '/jobs?active=true' : '/jobs', token)
  return (
    <>
      <Heading
        title={active ? 'Active jobs' : 'Jobs'}
        description={
          readOnly
            ? 'Review openings and their recruitment pipelines.'
            : 'Manage openings and their recruitment pipelines.'
        }
        action={
          !readOnly && (
            <Link className="button primary" to="/jobs/new">
              <Plus size={17} aria-hidden /> New job
            </Link>
          )
        }
      />
      {active && (
        <Link className="back" to="/jobs">
          ← All jobs
        </Link>
      )}
      <State
        {...jobs}
        empty={jobs.data?.length === 0 ? 'No jobs in this view.' : undefined}
      />
      {!!jobs.data?.length && (
        <div className="job-grid">
          {jobs.data.map((job) => (
            <Link
              to={`/jobs/${job.id}`}
              className="panel job-card"
              key={job.id}
            >
              <div>
                <span className={`badge ${job.status}`}>{job.status}</span>
                <ArrowUpRight size={19} aria-hidden />
              </div>
              <h2>{job.title}</h2>
              <p>
                <MapPin size={15} aria-hidden /> {job.location}
              </p>
              <p>
                <BriefcaseBusiness size={15} aria-hidden /> {job.department} ·{' '}
                {job.employment_type}
              </p>
            </Link>
          ))}
        </div>
      )}
    </>
  )
}

function localInput(value: string) {
  const time = new Date(value)
  return new Date(time.getTime() - time.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16)
}

export function JobEditor({
  token,
  job,
  done,
}: {
  token: string
  job?: Job
  done?: () => void
}) {
  const navigate = useNavigate()
  return (
    <section className="panel editor">
      {!job && (
        <Heading
          title="New job"
          description="Create a draft opening and publish it when it is ready."
        />
      )}
      <Form
        action={async (data) => {
          const time = String(data.get('deadline') || '')
          const payload = {
            ...Object.fromEntries(data),
            deadline: time ? new Date(time).toISOString() : null,
          }
          const response = await mutate(
            job ? `/jobs/${job.id}` : '/jobs',
            job ? 'PUT' : 'POST',
            payload,
            token,
          )
          if (job) done?.()
          else {
            const saved: Job = await response.json()
            navigate(`/jobs/${saved.id}`)
          }
        }}
      >
        <div className="two-column">
          {fields.map(([key, label]) => (
            <label key={key}>
              {label}
              <input
                name={key}
                defaultValue={job?.[key]}
                required
                maxLength={160}
              />
            </label>
          ))}
        </div>
        {paragraphs.map(([key, label]) => (
          <label key={key}>
            {label}
            <textarea
              name={key}
              defaultValue={job?.[key]}
              required
              maxLength={12000}
              rows={3}
            />
          </label>
        ))}
        <label>
          Application deadline ({zone})
          <input
            name="deadline"
            type="datetime-local"
            defaultValue={job?.deadline ? localInput(job.deadline) : ''}
          />
        </label>
        <div className="actions">
          <button className="button primary">
            {job ? 'Save job' : 'Create draft'}
          </button>
          {job ? (
            <button type="button" className="button" onClick={done}>
              Cancel
            </button>
          ) : (
            <Link className="button" to="/jobs">
              Cancel
            </Link>
          )}
        </div>
      </Form>
    </section>
  )
}

export function JobPage({
  token,
  readOnly = false,
}: {
  token: string
  readOnly?: boolean
}) {
  const { jobId } = useParams()
  const job = useResource<JobDetail>(`/jobs/${jobId}`, token)
  const [editing, setEditing] = useState(false)
  const [copied, setCopied] = useState('')
  if (!job.data) return <State {...job} />
  const current = job.data
  const link = `/apply/${current.public_id}`
  return (
    <>
      <Link className="back" to="/jobs">
        ← Jobs
      </Link>
      <Heading
        title={current.title}
        description={`${current.department} · ${current.location} · ${current.employment_type}`}
        action={
          <span className={`badge ${current.status}`}>{current.status}</span>
        }
      />
      <State {...job} />
      <section className="panel">
        <div className="actions">
          {!readOnly && (
            <button className="button" onClick={() => setEditing(!editing)}>
              {editing ? 'Hide editor' : 'Edit job'}
            </button>
          )}
          {!readOnly && current.status !== 'closed' && (
            <Form
              action={async () => {
                await mutate(
                  `/jobs/${current.id}/publication/${current.status === 'draft' ? 'publish' : 'close'}`,
                  'POST',
                  undefined,
                  token,
                )
                job.reload()
              }}
            >
              <button className="button primary">
                {current.status === 'draft' ? 'Publish job' : 'Close job'}
              </button>
            </Form>
          )}
          {current.status !== 'draft' &&
            (!readOnly || current.status === 'published') && (
              <Link className="button" to={link} target="_blank">
                Public page <ArrowUpRight size={16} aria-hidden />
              </Link>
            )}
          {!readOnly && current.status !== 'draft' && (
            <>
              <button
                className="button"
                onClick={() => {
                  void navigator.clipboard
                    .writeText(new URL(link, window.location.origin).href)
                    .then(
                      () => setCopied('Public link copied.'),
                      () =>
                        setCopied('Open the public page to copy its address.'),
                    )
                }}
              >
                <Copy size={15} aria-hidden /> Copy public link
              </button>
              <Link
                className="button"
                to={`/applicants?job_id=${current.id}&register=1`}
              >
                <Plus size={16} aria-hidden /> Register applicant
              </Link>
            </>
          )}
        </div>
        {copied && <p role="status">{copied}</p>}
        {current.deadline && (
          <p className="muted">
            Application deadline · <DateText value={current.deadline} /> ({zone}
            )
          </p>
        )}
      </section>
      {editing && !readOnly ? (
        <JobEditor
          token={token}
          job={current}
          done={() => {
            setEditing(false)
            job.reload()
          }}
        />
      ) : (
        <section className="panel">
          {paragraphs.map(([key, label]) => (
            <div key={key}>
              <h2>{label}</h2>
              <p className="prose-text">{current[key]}</p>
            </div>
          ))}
        </section>
      )}
      <Pipeline
        key={current.id}
        job={current}
        token={token}
        reload={job.reload}
        readOnly={readOnly}
      />
    </>
  )
}

export function PublicJob() {
  const { publicId } = useParams()
  const job = useResource<JobFields>(`/public/jobs/${publicId}`)
  const [confirmation, setConfirmation] = useState('')
  return (
    <div className="public-page">
      <header className="public-header">
        <Brand />
      </header>
      <main className="public-content">
        <State
          {...job}
          error={
            job.error
              ? 'This job is no longer accepting public applications or could not be found.'
              : undefined
          }
        />
        {job.data && (
          <>
            <Heading
              title={job.data.title}
              description={`${job.data.department} · ${job.data.location} · ${job.data.employment_type}`}
            />
            <div className="public-grid">
              <article className="panel">
                {paragraphs.map(([key, label]) => (
                  <section key={key}>
                    <h2>{label}</h2>
                    <p className="prose-text">{job.data?.[key]}</p>
                  </section>
                ))}
                {job.data.deadline && (
                  <p className="muted">
                    Apply by <DateText value={job.data.deadline} /> ({zone}).
                  </p>
                )}
              </article>
              <section className="panel">
                <h2>Apply for this job</h2>
                {confirmation ? (
                  <p className="success flex gap-2" role="status">
                    <Check size={19} aria-hidden />
                    {confirmation}
                  </p>
                ) : (
                  <Form
                    action={async (data) => {
                      const result = await mutate(
                        `/public/jobs/${publicId}/applications`,
                        'POST',
                        data,
                      )
                      const body: { message: string } = await result.json()
                      setConfirmation(body.message)
                    }}
                  >
                    <IntakeFields
                      required
                      extractionPath={() =>
                        `/public/jobs/${publicId}/resume-extraction`
                      }
                    />
                    <p className="muted privacy">
                      The recruiting organization uses the information and
                      résumé you submit to process your application. Authorized
                      recruitment staff can access your application and
                      documents.
                    </p>
                    <button className="button primary">
                      Submit application
                    </button>
                  </Form>
                )}
              </section>
            </div>
          </>
        )}
      </main>
    </div>
  )
}
