export type Role = 'admin' | 'recruiter'
export type Member = { id: string; email: string; role: Role; state: string }
export type Me = { member: Member; organization: { id: string; name: string } }
export type JobFields = {
  title: string
  department: string
  location: string
  employment_type: string
  description: string
  responsibilities: string
  qualifications: string
  deadline: string | null
}
export type StageKind = 'applied' | 'intermediate' | 'hired' | 'rejected'
export type Stage = { id: string; label: string; kind: StageKind }
export type Job = JobFields & {
  id: string
  public_id: string
  status: 'draft' | 'published' | 'closed'
}
export type JobDetail = Job & { stages: Stage[] }
export const manualSources = [
  'Job board',
  'Email',
  'Referral',
  'Walk-in',
  'Other',
] as const
export const sources = ['Public application form', ...manualSources] as const
export type Contact = {
  name: string
  email: string
  phone: string
  additional_info: string
}
export type Applicant = Contact & {
  id: string
  job_id: string
  stage_id: string
  stage_revision: number
  source: (typeof sources)[number]
  created_at: string
  stage_label: string
  job_title: string
}
export type Activity = {
  id: string
  action: string
  actor: string | null
  created_at: string
  entity_type: string
  entity_id: string
  details: Record<string, string>
}
export type ApplicationDetail = Applicant & {
  has_resume: boolean
  notes: { id: string; text: string; created_at: string }[]
  history: Activity[]
}
export type DashboardData = {
  total_applicants: number
  active_jobs: number
  new_applications: number
  since: string
  until: string
  hired: number
  rejected: number
  stages: {
    label: string
    count: number
    stage_id: string | null
    stage_kind: string | null
    job_id: string | null
  }[]
  jobs: Job[]
  recent: Applicant[]
  activity: Activity[]
}
