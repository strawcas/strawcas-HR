import { useEffect, useRef, useState } from 'react'
import { ArrowDown, ArrowUp, Settings2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { errorText, mutate } from './api'
import type { Applicant, JobDetail, Stage } from './types'
import { Form, State } from './ui'
import { useResource } from './useResource'

function decided(stage: Stage) {
  return stage.kind === 'hired' || stage.kind === 'rejected'
}

export default function Pipeline({
  job,
  token,
  reload,
  readOnly = false,
}: {
  job: JobDetail
  token: string
  reload: () => void
  readOnly?: boolean
}) {
  const rows = useResource<Applicant[]>(`/applications?job_id=${job.id}`, token)
  const [editing, setEditing] = useState(false)
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const focus = useRef('')
  useEffect(() => {
    if (focus.current && !rows.loading) {
      document.getElementById('candidate-' + focus.current)?.focus()
      focus.current = ''
    }
  }, [rows.loading])
  const path = `/jobs/${job.id}/stages`
  const intermediate = job.stages.filter(
    (stage) => stage.kind === 'intermediate',
  )

  async function configure(suffix: string, method: string, data?: object) {
    await mutate(path + suffix, method, data, token)
    reload()
    rows.reload()
  }

  function reorder(index: number, step: number) {
    const next = intermediate.map((stage) => stage.id)
    ;[next[index], next[index + step]] = [next[index + step], next[index]]
    setError('')
    void configure('', 'PUT', { stage_ids: next }).then(
      () => setStatus('Pipeline order updated.'),
      (error: unknown) => setError(errorText(error)),
    )
  }

  return (
    <section className="pipeline">
      <header className="section-heading">
        <h2>Recruitment pipeline</h2>
        {!readOnly && (
          <button
            className="button"
            aria-expanded={editing}
            onClick={() => setEditing(!editing)}
          >
            <Settings2 size={16} aria-hidden /> Configure stages
          </button>
        )}
      </header>
      {status && (
        <p className="success" role="status">
          {status}
        </p>
      )}
      {error && <State error={error} />}
      <State {...rows} />
      {editing && !readOnly && (
        <section className="panel">
          <Form
            action={(data) => configure('', 'POST', Object.fromEntries(data))}
            success="Stage added."
            className="inline-form"
          >
            <label>
              New stage name
              <input name="label" required maxLength={80} />
            </label>
            <button className="button primary">Add stage</button>
          </Form>
          <ul className="records">
            {intermediate.map((stage, index) => (
              <li key={stage.id}>
                <Form
                  action={(data) =>
                    configure(`/${stage.id}`, 'PATCH', Object.fromEntries(data))
                  }
                  success="Stage renamed."
                  className="inline-form"
                >
                  <label>
                    Stage name
                    <input
                      name="label"
                      defaultValue={stage.label}
                      required
                      maxLength={80}
                      aria-label={`Stage name for ${stage.label}`}
                    />
                  </label>
                  <button className="button">Rename</button>
                </Form>
                <div className="actions">
                  <button
                    className="button"
                    onClick={() => reorder(index, -1)}
                    disabled={index === 0}
                    aria-label={`Move ${stage.label} earlier`}
                  >
                    <ArrowUp size={16} aria-hidden />
                  </button>
                  <button
                    className="button"
                    onClick={() => reorder(index, 1)}
                    disabled={index === intermediate.length - 1}
                    aria-label={`Move ${stage.label} later`}
                  >
                    <ArrowDown size={16} aria-hidden />
                  </button>
                  <Form action={() => configure(`/${stage.id}`, 'DELETE')}>
                    <button
                      className="button"
                      aria-label={`Archive ${stage.label}`}
                    >
                      Archive
                    </button>
                  </Form>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
      <div
        className="board"
        role="region"
        aria-label="Pipeline stages"
        tabIndex={0}
      >
        {job.stages.map((stage) => {
          const members =
            rows.data?.filter((row) => row.stage_id === stage.id) ?? []
          return (
            <section className="lane" key={stage.id} aria-label={stage.label}>
              <h3>
                {stage.label} <span>{members.length}</span>
              </h3>
              {members.length === 0 && <p className="muted">No applicants</p>}
              {members.map((row) => (
                <article className="candidate" key={row.id}>
                  <Link id={`candidate-${row.id}`} to={`/applicants/${row.id}`}>
                    {row.name}
                  </Link>
                  {!readOnly && (
                    <Form
                      key={row.stage_revision}
                      className="move-form"
                      action={async (data) => {
                        const action = decided(stage) ? 'reopen' : 'move'
                        await mutate(
                          `/applications/${row.id}/decision/${action}`,
                          'POST',
                          {
                            stage_id: data.get('stage'),
                            revision: row.stage_revision,
                          },
                          token,
                        )
                        setStatus(
                          `${row.name} ${action === 'reopen' ? 'reopened' : 'moved'}.`,
                        )
                        focus.current = row.id
                        rows.reload()
                      }}
                    >
                      <label className="sr-only" htmlFor={`stage-${row.id}`}>
                        Destination stage for {row.name}
                      </label>
                      <select
                        id={`stage-${row.id}`}
                        name="stage"
                        required
                        defaultValue=""
                      >
                        <option value="">Choose stage</option>
                        {job.stages
                          .filter(
                            (dest) =>
                              dest.id !== stage.id &&
                              (!decided(stage) || !decided(dest)),
                          )
                          .map((dest) => (
                            <option key={dest.id} value={dest.id}>
                              {dest.label}
                            </option>
                          ))}
                      </select>
                      <button
                        className="button"
                        aria-label={`${decided(stage) ? 'Reopen' : 'Move'} ${row.name}`}
                      >
                        {decided(stage) ? 'Reopen' : 'Move'}
                      </button>
                    </Form>
                  )}
                </article>
              ))}
            </section>
          )
        })}
      </div>
    </section>
  )
}
