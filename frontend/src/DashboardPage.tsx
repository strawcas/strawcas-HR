import {
  ArrowUpRight,
  BriefcaseBusiness,
  Check,
  Clock3,
  UsersRound,
  X,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { ApplicantTable } from './ApplicantsPages'
import type { DashboardData } from './types'
import { Heading, History, State } from './ui'
import { useResource } from './useResource'

export default function DashboardPage({ token }: { token: string }) {
  const dashboard = useResource<DashboardData>('/dashboard', token)
  const data = dashboard.data
  return (
    <>
      <Heading
        title="Recruitment overview"
        description="Track your openings, applications, and recent decisions."
      />
      <State {...dashboard} />
      {data && (
        <>
          <div className="metrics">
            {(
              [
                [
                  'Total applicants',
                  data.total_applicants,
                  '/applicants',
                  UsersRound,
                ],
                [
                  'Active jobs',
                  data.active_jobs,
                  '/jobs?active=1',
                  BriefcaseBusiness,
                ],
                [
                  'New in 7 days',
                  data.new_applications,
                  `/applicants?${new URLSearchParams({ since: data.since, until: data.until })}`,
                  Clock3,
                ],
                ['Hired', data.hired, '/applicants?stage_kind=hired', Check],
                [
                  'Rejected',
                  data.rejected,
                  '/applicants?stage_kind=rejected',
                  X,
                ],
              ] as const
            ).map(([label, count, target, Icon]) => (
              <Link key={label} className="panel metric" to={target}>
                <Icon size={19} aria-hidden />
                <span>{label}</span>
                <strong>{count}</strong>
              </Link>
            ))}
          </div>
          <div className="two-column">
            <section className="panel">
              <h2>Applicants by stage</h2>
              <ul className="records">
                {data.stages.map((stage) => (
                  <li key={stage.stage_id ?? stage.label}>
                    <Link
                      to={`/applicants?${new URLSearchParams(stage.stage_id && stage.job_id ? { job_id: stage.job_id, stage_id: stage.stage_id } : { stage_label: stage.label, default_stage: 'true' })}`}
                    >
                      {stage.label}
                    </Link>
                    <strong>{stage.count}</strong>
                  </li>
                ))}
              </ul>
            </section>
            <section className="panel">
              <h2>Active openings</h2>
              {data.jobs.length ? (
                <ul className="records">
                  {data.jobs.map((job) => (
                    <li key={job.id}>
                      <Link to={`/jobs/${job.id}`}>{job.title}</Link>
                      <ArrowUpRight size={16} aria-hidden />
                    </li>
                  ))}
                </ul>
              ) : (
                <State empty="No jobs are accepting public applications." />
              )}
            </section>
          </div>
          <section className="panel">
            <h2>Recent applications</h2>
            <ApplicantTable rows={data.recent} />
          </section>
          <section className="panel">
            <h2>Recent activity</h2>
            <History events={data.activity} links />
          </section>
        </>
      )}
    </>
  )
}
