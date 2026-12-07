import { useState } from 'react'
import { Download, Plus } from 'lucide-react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { errorText, mutate, request } from './api'
import {
  manualSources,
  sources,
  type Applicant,
  type ApplicationDetail,
  type Contact,
  type Job,
  type Stage,
} from './types'
import { DateText, Form, Heading, History, State } from './ui'
import { useResource } from './useResource'

export function ContactFields({ contact }: { contact?: Contact }) {
  return (
    <>
      <label>
        Full name
        <input
          required
          name="name"
          autoComplete="name"
          defaultValue={contact?.name}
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
          defaultValue={contact?.email}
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
          defaultValue={contact?.phone}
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

export function ResumeField({ required }: { required?: boolean }) {
  return (
    <label>
      Résumé{!required && <span className="muted"> (optional)</span>}
      <input
        name="resume"
        type="file"
        accept=".pdf,.docx"
        required={required}
        aria-describedby="resume-format"
      />
      <small id="resume-format" className="muted">
        PDF or DOCX, up to 10 MB.
      </small>
    </label>
  )
}

export function ApplicantTable({ rows }: { rows: Applicant[] }) {
  if (!rows.length) return <State empty="No applications match this view." />
  return (
    <div
      className="table-scroll"
      role="region"
      aria-label="Application records"
      tabIndex={0}
    >
      <table>
        <thead>
          <tr>
            <th scope="col">Applicant</th>
            <th scope="col">Job</th>
            <th scope="col">Stage</th>
            <th scope="col">Source</th>
            <th scope="col">Received</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>
                <Link to={`/applicants/${row.id}`}>{row.name}</Link>
                <small>{row.email}</small>
              </td>
              <td>
                <Link className="quiet-link" to={`/jobs/${row.job_id}`}>
                  {row.job_title}
                </Link>
              </td>
              <td>
                <span className="badge">{row.stage_label}</span>
              </td>
              <td>{row.source}</td>
              <td>
                <DateText value={row.created_at} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function ApplicantsPage({ token }: { token: string }) {
  const [params, setParams] = useSearchParams()
  const [register, setRegister] = useState(params.has('register'))
  const navigate = useNavigate()
  const jobs = useResource<Job[]>('/jobs', token)
  const jobId = params.get('job_id') ?? ''
  const stages = useResource<Stage[]>(
    jobId ? `/jobs/${jobId}/stages` : null,
    token,
  )
  const filters = new URLSearchParams(params)
  filters.delete('register')
  const rows = useResource<Applicant[]>(
    `/applications?${filters.toString()}`,
    token,
  )
  const eligible = jobs.data?.filter((job) => job.status !== 'draft') ?? []
  return (
    <>
      <Heading
        title="Applicants"
        description="Review applications across your recruitment workspace."
        action={
          <button
            className="button primary"
            onClick={() => setRegister(!register)}
          >
            <Plus size={17} aria-hidden />{' '}
            {register ? 'Hide registration' : 'Register applicant'}
          </button>
        }
      />
      {register && (
        <section className="panel editor">
          <h2>Register applicant</h2>
          <State
            {...jobs}
            empty={
              jobs.data && !eligible.length
                ? 'Publish a job before registering applicants.'
                : undefined
            }
          />
          {!!eligible.length && (
            <Form
              action={async (data) => {
                const selected = String(data.get('job'))
                data.delete('job')
                const response = await mutate(
                  `/jobs/${selected}/applications`,
                  'POST',
                  data,
                  token,
                )
                const saved: { id: string } = await response.json()
                navigate(`/applicants/${saved.id}`)
              }}
            >
              <label>
                Job
                <select
                  name="job"
                  required
                  defaultValue={
                    eligible.some((job) => job.id === jobId) ? jobId : ''
                  }
                >
                  <option value="">Choose a job</option>
                  {eligible.map((job) => (
                    <option key={job.id} value={job.id}>
                      {job.title} ({job.status})
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Application source
                <select name="source" required defaultValue="">
                  <option value="">Choose a source</option>
                  {manualSources.map((source) => (
                    <option key={source}>{source}</option>
                  ))}
                </select>
              </label>
              <ContactFields />
              <ResumeField />
              <button className="button primary">Save applicant</button>
            </Form>
          )}
        </section>
      )}
      <section className="panel">
        <Form
          key={filters.toString()}
          className="filter-form"
          action={async (data) => {
            const next = new URLSearchParams()
            for (const [key, value] of data)
              if (typeof value === 'string' && value) next.set(key, value)
            if (next.get('job_id') !== jobId) next.delete('stage_id')
            setParams(next)
          }}
        >
          <label>
            Search
            <input
              name="search"
              placeholder="Name or email"
              defaultValue={params.get('search') ?? ''}
            />
          </label>
          <label>
            Job
            <select
              key={jobs.data?.length ?? 0}
              name="job_id"
              defaultValue={jobId}
            >
              <option value="">All jobs</option>
              {jobs.data?.map((job) => (
                <option key={job.id} value={job.id}>
                  {job.title}
                </option>
              ))}
            </select>
          </label>
          {jobId && (
            <label>
              Stage
              <select
                key={stages.data?.length ?? 0}
                name="stage_id"
                defaultValue={params.get('stage_id') ?? ''}
              >
                <option value="">All stages</option>
                {stages.data?.map((stage) => (
                  <option key={stage.id} value={stage.id}>
                    {stage.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            Source
            <select name="source" defaultValue={params.get('source') ?? ''}>
              <option value="">All sources</option>
              {sources.map((source) => (
                <option key={source}>{source}</option>
              ))}
            </select>
          </label>
          <button className="button">Apply filters</button>
          {!!filters.size && (
            <Link className="button" to="/applicants">
              Clear filters
            </Link>
          )}
        </Form>
        <State {...rows} />
        {rows.data && <ApplicantTable rows={rows.data} />}
      </section>
    </>
  )
}

export function ApplicantPage({ token }: { token: string }) {
  const { applicationId } = useParams()
  const path = `/applications/${applicationId}`
  const result = useResource<ApplicationDetail>(path, token)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(false)
  const [noteKey, setNoteKey] = useState(0)
  const app = result.data
  if (!app) return <State {...result} />

  async function download() {
    setError('')
    try {
      const response = await request(`${path}/resume`, token)
      const blob = await response.blob()
      const anchor = document.createElement('a')
      const url = URL.createObjectURL(blob)
      anchor.href = url
      anchor.download =
        blob.type === 'application/pdf' ? 'resume.pdf' : 'resume.docx'
      anchor.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (error) {
      setError(errorText(error))
    }
  }

  return (
    <>
      <Link className="back" to="/applicants">
        ← Applicants
      </Link>
      <Heading
        title={app.name}
        action={<span className="badge">{app.stage_label}</span>}
      />
      <p className="profile-job">
        <Link to={`/jobs/${app.job_id}`}>{app.job_title}</Link> · {app.source}
      </p>
      <State {...result} />
      <div className="two-column">
        <section className="panel">
          <h2>Applicant details</h2>
          {editing ? (
            <Form
              action={async (data) => {
                await mutate(path, 'PUT', Object.fromEntries(data), token)
                setEditing(false)
                result.reload()
              }}
            >
              <ContactFields contact={app} />
              <div className="actions">
                <button className="button primary">Save details</button>
                <button
                  type="button"
                  className="button"
                  onClick={() => setEditing(false)}
                >
                  Cancel
                </button>
              </div>
            </Form>
          ) : (
            <>
              <dl className="account">
                <div>
                  <dt>Email</dt>
                  <dd>{app.email}</dd>
                </div>
                <div>
                  <dt>Phone</dt>
                  <dd>{app.phone}</dd>
                </div>
                <div>
                  <dt>Received</dt>
                  <dd>
                    <DateText value={app.created_at} />
                  </dd>
                </div>
              </dl>
              {app.additional_info && (
                <p className="prose-text">{app.additional_info}</p>
              )}
              <button className="button" onClick={() => setEditing(true)}>
                Edit details
              </button>
            </>
          )}
        </section>
        <section className="panel">
          <h2>Résumé</h2>
          {app.has_resume ? (
            <button className="button" onClick={() => void download()}>
              <Download size={17} aria-hidden /> Download résumé
            </button>
          ) : (
            <p className="muted">No résumé attached.</p>
          )}
          {error && <State error={error} />}
          <Form
            success="Résumé saved."
            action={async (data) => {
              await mutate(`${path}/resume`, 'PUT', data, token)
              result.reload()
            }}
          >
            <ResumeField required />
            <button className="button">
              {app.has_resume ? 'Replace résumé' : 'Upload résumé'}
            </button>
          </Form>
        </section>
      </div>
      <div className="two-column">
        <section className="panel">
          <h2>Recruitment notes</h2>
          <Form
            key={noteKey}
            action={async (data) => {
              await mutate(
                `${path}/notes`,
                'POST',
                Object.fromEntries(data),
                token,
              )
              result.reload()
              setNoteKey((value) => value + 1)
            }}
          >
            <label>
              Internal note
              <textarea name="text" required maxLength={8000} rows={3} />
            </label>
            <button className="button primary">Add note</button>
          </Form>
          {app.notes.length ? (
            <ul className="history">
              {app.notes.map((note) => (
                <li key={note.id}>
                  <p className="prose-text">{note.text}</p>
                  <small>
                    <DateText value={note.created_at} />
                  </small>
                </li>
              ))}
            </ul>
          ) : (
            <State empty="No notes yet." />
          )}
        </section>
        <section className="panel">
          <h2>Application history</h2>
          <History events={app.history} />
        </section>
      </div>
    </>
  )
}
