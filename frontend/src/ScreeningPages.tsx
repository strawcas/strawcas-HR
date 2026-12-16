import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { aiNotice } from './ApplicationFields'
import { errorText, mutate } from './api'
import { DateText, Heading, State } from './ui'
import { useResource } from './useResource'

type Finding = {
  text?: string
  evidence_ids: string[]
  requirement_id?: string
  outcome?: string
}
type Report = {
  findings: Record<string, Finding[]>
  evidence: Record<string, string>
  requirements: Record<string, string>
}
type Run = {
  id: string
  application_id: string
  status: 'pending' | 'running' | 'completed' | 'failed'
  error: string | null
  model_used: string | null
  configuration: { model: string }
  available_at: string
  started_at: string | null
  finished_at: string | null
  active_ms: number
  input_tokens: number | null
  output_tokens: number | null
  cost: number | null
  retryable?: boolean
  assessment: Report | null
}
type Profile = {
  ai_screening: boolean | null
  pending: boolean
  qualifications: Record<string, { value: string }[]> | null
  current_id: string | null
  current?: Run | null
  outdated: boolean
  runs: Run[]
}
type Activity = Run & { application_name: string; job_title: string }
const headings: Record<string, string> = {
  summary: 'Qualifications summary',
  experience: 'Experience',
  skills: 'Skills',
  education_and_certifications: 'Education and certifications',
  requirements: 'Job requirements',
  missing_information: 'Missing or unclear information',
  interview_questions: 'Suggested interview questions',
}
const outcomes: Record<string, string> = {
  supported: 'Supported',
  documented_gap: 'Documented gap',
  insufficient_evidence: 'Insufficient evidence',
}
const active = (run: Run) =>
  run.status === 'pending' || run.status === 'running'

function useRefresh(enabled: boolean, reload: () => void) {
  useEffect(() => {
    if (!enabled) return
    const timer = window.setInterval(() => {
      if (!document.hidden) reload()
    }, 4000)
    return () => window.clearInterval(timer)
  }, [enabled, reload])
}

function RunStatus({ run }: { run: Run }) {
  return (
    <div>
      <span className="capitalize">{run.status}</span>
      {run.error && (
        <p className="muted">
          {run.error}
          {run.status === 'pending' && (
            <>
              {' '}
              <DateText value={run.available_at} />
            </>
          )}
        </p>
      )}
    </div>
  )
}

function Assessment({ report }: { report: Report }) {
  return (
    <div className="space-y-4">
      {Object.entries(headings).map(([key, title]) => {
        const findings = report.findings[key] ?? []
        if (!findings.length) return null
        return (
          <section key={key}>
            <h3>{title}</h3>
            <ul className="history">
              {findings.map((finding, index) => (
                <li key={index}>
                  {finding.requirement_id && (
                    <strong>
                      {report.requirements[finding.requirement_id]}
                    </strong>
                  )}
                  {finding.outcome && <p>{outcomes[finding.outcome]}</p>}
                  {finding.text && !finding.outcome && (
                    <p className="prose-text">{finding.text}</p>
                  )}
                  {finding.evidence_ids.map((id) => (
                    <blockquote className="muted prose-text" key={id}>
                      {report.evidence[id]}
                    </blockquote>
                  ))}
                </li>
              ))}
            </ul>
          </section>
        )
      })}
    </div>
  )
}

function useAction(token: string, reload: () => void) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function action(url: string, method: string, body: object) {
    setError('')
    setBusy(true)
    try {
      await mutate(url, method, body, token)
      reload()
    } catch (failure) {
      setError(errorText(failure))
    } finally {
      setBusy(false)
    }
  }
  return { action, busy, error }
}

function retryPath(id: string) {
  return `/screening/executions/${id}/retry`
}

export function ApplicantScreening({
  id,
  token,
  hasResume,
  readOnly = false,
}: {
  id: string
  token: string
  hasResume: boolean
  readOnly?: boolean
}) {
  const path = `/applications/${id}/screening`
  const result = useResource<Profile>(path, token)
  const { action, busy, error } = useAction(token, result.reload)
  const data = result.data
  const latest = data?.runs[0]
  const current =
    data?.current ?? data?.runs.find((run) => run.id === data.current_id)
  useRefresh(
    Boolean(data?.pending || (latest && active(latest))),
    result.reload,
  )
  const permission = (opted_in: boolean) =>
    void action(`${path}/permission`, 'PUT', { opted_in, notice: aiNotice })

  return (
    <section className="panel space-y-4">
      <h2>AI screening</h2>
      {!data ? (
        <State {...result} />
      ) : (
        <>
          {error && <State error={error} />}
          {latest ? (
            <RunStatus run={latest} />
          ) : data.pending ? (
            <p role="status">Pending</p>
          ) : null}
          {!readOnly &&
            (data.ai_screening !== true ? (
              <>
                <p className="muted">
                  {data.ai_screening === false
                    ? 'The applicant declined AI screening. You can review this application manually.'
                    : 'AI screening requires the applicant’s opt-in.'}
                </p>
                <button
                  className="button"
                  disabled={busy}
                  onClick={() => permission(true)}
                >
                  Confirm the applicant opted into AI screening
                </button>
              </>
            ) : (
              <div className="actions">
                <button
                  className="button primary"
                  disabled={
                    busy || !hasResume || Boolean(latest && active(latest))
                  }
                  onClick={() =>
                    void action(
                      latest?.status === 'failed' ? retryPath(latest.id) : path,
                      'POST',
                      {
                        request_key: crypto.randomUUID(),
                        previous_id: latest?.id ?? null,
                      },
                    )
                  }
                >
                  {latest?.status === 'failed'
                    ? 'Retry screening'
                    : latest
                      ? 'Repeat screening'
                      : 'Start screening'}
                </button>
                <button
                  className="button"
                  disabled={busy}
                  onClick={() => permission(false)}
                >
                  Record that the applicant declined
                </button>
              </div>
            ))}
          {!hasResume && !readOnly && (
            <p className="muted">Upload a résumé to request screening.</p>
          )}
          {data.qualifications && (
            <div>
              <h3>Résumé-derived qualifications</h3>
              {Object.entries(data.qualifications).map(
                ([category, facts]) =>
                  facts.length > 0 && (
                    <p key={category}>
                      <strong className="capitalize">{category}</strong>{' '}
                      {facts.map((fact) => fact.value).join(', ')}
                    </p>
                  ),
              )}
            </div>
          )}
          {current?.assessment && (
            <div>
              <h3>AI-generated assessment</h3>
              {data.outdated && (
                <p className="muted">
                  This assessment is outdated. Relevant applicant or job
                  information has changed.
                </p>
              )}
              <Assessment report={current.assessment} />
            </div>
          )}
          {data.runs.length > 0 && (
            <div>
              <h3>Assessment history</h3>
              {data.runs.map((run) => (
                <details key={run.id}>
                  <summary>
                    <DateText value={run.started_at ?? run.available_at} /> ·{' '}
                    {run.status}
                  </summary>
                  {run.assessment ? (
                    <Assessment report={run.assessment} />
                  ) : (
                    <RunStatus run={run} />
                  )}
                </details>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  )
}

export function AgentActivity({
  token,
  readOnly = false,
}: {
  token: string
  readOnly?: boolean
}) {
  const [page, setPage] = useState(0)
  const result = useResource<Activity[]>(
    `/screening/executions?offset=${page * 30}`,
    token,
  )
  const { action, busy, error } = useAction(token, result.reload)
  useRefresh(true, result.reload)
  return (
    <>
      <Heading
        title="Agent Activity"
        description="Monitor AI screening executions for your organization."
      />
      <section className="panel">
        {error && <State error={error} />}
        <State
          error={result.error}
          loading={!result.data && result.loading}
          empty={
            result.data?.length === 0
              ? 'No screening executions on this page.'
              : undefined
          }
        />
        {!!result.data?.length && (
          <div
            className="table-scroll"
            role="region"
            aria-label="Screening executions"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  {[
                    'Applicant',
                    'Job',
                    'Status',
                    'Model',
                    'Started',
                    'Completed',
                    'Duration',
                    'Tokens',
                    'Cost',
                    'Actions',
                  ].map((title) => (
                    <th key={title}>{title}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.data.map((run) => (
                  <tr key={run.id}>
                    <td>
                      <Link to={`/applicants/${run.application_id}`}>
                        {run.application_name}
                      </Link>
                    </td>
                    <td>{run.job_title}</td>
                    <td>
                      <RunStatus run={run} />
                    </td>
                    <td className="break-all">
                      {run.model_used ?? run.configuration.model}
                    </td>
                    <td>
                      {run.started_at ? (
                        <DateText value={run.started_at} />
                      ) : (
                        '—'
                      )}
                    </td>
                    <td>
                      {run.finished_at ? (
                        <DateText value={run.finished_at} />
                      ) : (
                        '—'
                      )}
                    </td>
                    <td>
                      {run.started_at
                        ? `${(run.active_ms / 1000).toFixed(1)}s`
                        : '—'}
                    </td>
                    <td>
                      {run.input_tokens != null && run.output_tokens != null
                        ? `${run.input_tokens} in / ${run.output_tokens} out`
                        : '—'}
                    </td>
                    <td>
                      {run.cost != null ? `USD ${run.cost.toFixed(4)}` : '—'}
                    </td>
                    <td>
                      {!readOnly && run.retryable && (
                        <button
                          className="button"
                          disabled={busy}
                          onClick={() =>
                            void action(retryPath(run.id), 'POST', {
                              request_key: crypto.randomUUID(),
                            })
                          }
                        >
                          Retry
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="actions">
          <button
            className="button"
            disabled={page === 0}
            onClick={() => setPage(page - 1)}
          >
            Previous
          </button>
          <button
            className="button"
            disabled={result.data?.length !== 30}
            onClick={() => setPage(page + 1)}
          >
            Next
          </button>
        </div>
      </section>
    </>
  )
}
