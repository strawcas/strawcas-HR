# Strawcas HR — Pilot

## Objective

Build a functional Applicant Tracking System that allows recruitment teams to publish job openings, receive applications, manage applicants, and track recruitment progress.

The pilot establishes the foundation for the agentic AI capabilities described in `docs/SPEC.md`. Recruitment processes are performed manually during this build.

## Authentication and Organization Management

Use Supabase Auth for staff authentication.

Staff access is invitation-only. Public staff registration is disabled.

The initial organization and its administrator are provisioned through a repeatable setup process.

The pilot supports two staff roles:

### Organization Admin

- Manage organization information.
- Manage staff memberships and roles.
- Perform all recruitment operations.
- Revoke staff access.

### Recruiter

- Create and manage job openings.
- View and manage applicants.
- Access applicant documents.
- Manage recruitment pipelines.
- View recruitment statistics and activity history.

Applicants do not require accounts to submit applications.

Every staff member must have an authorized organization membership. For the pilot, each staff account belongs to one organization.

An organization must retain at least one administrator.

All organization-level authorization is enforced by the backend. Staff must never be able to access another organization's records or documents.

## Job Management

Recruiters can create, view, update, publish and close job openings.

Each job opening contains:

- Job title
- Department
- Location
- Employment type
- Job description
- Responsibilities
- Qualifications and requirements
- Recruitment stages
- Application deadline, if applicable
- Publication status

Job openings have three publication statuses:

- Draft
- Published
- Closed

Published job openings have a shareable public application link. The link accepts applications until the job closes or its application deadline is reached.

Draft job openings do not accept applications. Closing a job preserves its existing applicants and recruitment history.

## Public Applications

Each job opening that accepts public applications has a public page displaying the job description, qualifications and application form.

Applicants can submit:

- Full name
- Email address
- Phone number
- Résumé
- Optional cover letter or additional information

The application form must:

- Work without authentication.
- Validate required fields and uploaded documents.
- Display a privacy notice before submission.
- Prevent duplicate submissions.
- Display confirmation after a successful submission.
- Include reasonable protection against abusive submissions.

Accept PDF and DOCX résumés with a maximum file size of 10 MB.

Successful submissions create application records associated with the correct job opening and organization.

Public applicants cannot access existing applicant records, internal recruitment information or uploaded documents.

## Applicant Management

Recruiters can:

- View, search and filter applications.
- View individual applicant profiles.
- Manually register applicants.
- Upload and access résumés.
- Update applicant information.
- Add internal recruitment notes.
- View recruitment status and application history.

Each application records its source, such as:

- Public application form
- Job board
- Email
- Referral
- Walk-in
- Other

Recruiters can manually register applicants for published and closed jobs in their organization, including after the application deadline. Manually registered applicants may be created without a résumé and updated later.

Identify duplicate applications using the applicant's normalized email address and job opening. An applicant may apply for different job openings.

Do not expose existing applicant information when handling duplicate public submissions.

All applicant documents are stored in private Supabase Storage buckets. Document access must be authorized by the backend.

Résumé extraction and AI-generated applicant profiles are outside the pilot scope.

## Recruitment Pipeline

Each job opening has a configurable recruitment pipeline.

The default stages are:

1. Applied
2. Screening
3. Interview
4. Offer
5. Hired
6. Rejected

Recruiters can customize intermediate recruitment stages and their order.

Applied, Hired and Rejected remain standard stages. New applications start at Applied. Hired and Rejected record recruitment decisions.

Recruiters can move applicants between stages through a Kanban-style interface or an accessible alternative.

Every stage change records:

- Previous stage
- New stage
- Staff member responsible
- Timestamp

Recruiters can reopen a Hired or Rejected application by selecting an available nonterminal stage in the same job. The audit history records reopening as a correction with the previous stage, new stage, recruiter, and timestamp. The original decision remains in the history.

Existing applications and recruitment history must be preserved when modifying pipeline stages.

Hiring, rejection, and reopening are performed manually by recruiters. These actions do not trigger automated communications or other external actions during the pilot.

## Recruitment Dashboard

Provide an organization-level dashboard displaying:

- Total applicants
- Active job openings
- New applications
- Applicants by recruitment stage
- Hired applicants
- Rejected applicants
- Recent applications
- Recent recruitment activity

Dashboard statistics must reflect actual application records. Hired and rejected counts reflect each application's current stage.

Recruiters can navigate from dashboard information to the corresponding jobs and applicants.

## User Interface

Follow the design guidelines in `docs/BRAND.md`.

The authenticated application includes:

- Dashboard
- Jobs
- Applicants
- Settings

Job details include the associated recruitment pipeline.

Organization and staff management are available to administrators through Settings.

Provide public job application pages separate from the authenticated recruitment workspace.

All pages must provide appropriate loading, empty, error and success states.

Do not display navigation items, statistics or controls for functionality that has not been implemented.

## Security and Data Integrity

- Enforce authentication, authorization and organization isolation on the backend.
- Validate all external inputs and uploaded documents.
- Store applicant documents privately.
- Never expose credentials or sensitive applicant information in logs.
- Maintain an audit history of significant recruitment and staff management actions.
- Preserve recruitment history when job openings are closed.
- Prevent duplicate application records and invalid state transitions.
- Use synthetic applicant data for development and testing.

## Development Infrastructure

Establish the development, testing and code quality infrastructure described in `docs/PROCESS.md` and `docs/TECH_STACK.md`.

Provide a repeatable process for:

- Installing dependencies.
- Running the application locally.
- Applying database migrations.
- Configuring required storage resources.
- Provisioning development organizations and staff accounts.
- Populating the development database with synthetic recruitment data.
- Running automated checks.

Seed operations must not reset or modify production data.

## Out of Scope

The following capabilities are reserved for subsequent builds:

- AI résumé extraction
- Bulk résumé processing
- AI applicant screening and assessment
- Agentic recruitment workflows
- Automated candidate communications
- Inbound email processing
- Interview scheduling and calendar integrations
- Human-in-the-loop agent approval workflows
- Agent observability and evaluations
- AgentCore deployment
- Subscription and billing management
- Additional staff roles
- Production deployment

Do not install dependencies or implement infrastructure exclusively required by these capabilities.

## Pilot Acceptance Criteria

The pilot is complete when:

- An administrator can sign in and manage authorized recruitment staff.
- A recruiter can create and publish a job opening.
- An applicant can submit an application and résumé through a public link without an account while the job is accepting public applications. Public submissions are blocked after the job closes or reaches its deadline.
- A recruiter can manually register applicants for published and closed jobs, including after their application deadlines.
- Applicants and their documents can be accessed securely by authorized staff.
- A recruiter can manage applicants through the recruitment pipeline.
- Recruitment decisions and stage changes are recorded.
- A recruiter can reopen a hired or rejected application and see both the original decision and the correction in its history.
- Dashboard statistics accurately reflect stored recruitment data.
- Organization-level isolation is verified, including unauthorized access attempts.
- Database migrations and PostgreSQL-specific behavior are verified.
- The application follows the approved brand and design guidelines.
- The development commands and automated checks described in `docs/PROCESS.md` work.
- All applicable tests and verification criteria pass.

The implementation plan must define detailed, verifiable success criteria for each phase.
