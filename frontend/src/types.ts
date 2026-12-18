export type Role = 'admin' | 'recruiter' | 'viewer'
export const roleLabel = (role?: Role | null) =>
  role ? role[0].toUpperCase() + role.slice(1) : 'No role'
export type Member = {
  id: string
  email: string
  name: string | null
  role: Role | null
  state: string
  recruiter_ids: string[]
}
export type Organization = {
  id: string
  name: string
  management_id: string | null
}
export type JoinStatus = {
  id: string
  state: 'pending' | 'approved' | 'declined'
  requested_at: string
}
export type Subscription = {
  plan: 'day_pass' | 'monthly' | 'six_months' | 'yearly' | null
  next_transition: string | null
  reason: string
  trial_eligible: boolean
  trial_end: string | null
  pass_until: string | null
  next_billed_at: string | null
  scheduled_action: string | null
  effective_at: string | null
  status: string | null
  can_subscribe: boolean
  can_buy_pass: boolean
  portal: boolean
  invoice: boolean
  state: 'unsubscribed' | 'active' | 'grace' | 'locked'
  expires_at: string | null
  locked_at: string | null
}
export type Profile = {
  id: string
  name: string
  email: string
  birthday: string | null
}
export type Me = {
  profile: Profile
  member: Member | null
  organization: Organization | null
  join_requests: JoinStatus[]
  subscription: Subscription | null
  server_time: string
}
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
