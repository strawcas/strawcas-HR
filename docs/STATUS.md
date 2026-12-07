# Strawcas HR — Status

The manual ATS pilot is implemented. Organization admins can invite and manage staff. Recruiters can publish jobs, review applications and private résumés, register applicants after publication even when a job is closed or expired, and reopen hiring and rejection decisions. Application history preserves the original decision and records the correction with its actor, time, and destination stage. The dashboard reflects the current stage.

See [the implementation plan](PILOT_PLAN.md) for the verification record.

## Local setup

Run from the repository root in PowerShell with Python 3.13, uv, and Node.js:

```powershell
uv sync
npm ci
npm exec -- playwright install chromium
git config core.hooksPath .githooks
```

Use `uv sync --inexact` to keep packages installed for the lab notebooks in the shared environment. `npm install` also uses the root workspace lockfile.

### Supabase development configuration

Use an existing designated development project and synthetic data. Keep local settings in the root `.env`. If you already have a file, use [.env.example](../.env.example) as a reference when adding settings.

- Set `DATABASE_URL` to the project's direct PostgreSQL connection or session pooler connection. Use the database owner for migrations and development. The migration chain enables row-level security on the pilot tables with no client access policies. The backend accesses PostgreSQL through its own connection.
- Set `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (a publishable key or legacy anon JWT), and the server-only `SUPABASE_SERVICE_ROLE_KEY`. The server key needs access to Auth admin invitations and user lookup, and to private Storage bucket metadata and object upload, download, and deletion.
- Disable new user signups in Supabase Auth and enable email/password sign-in. Set the Site URL to `APP_ORIGIN` and allow the exact invitation redirect `http://localhost:5173/accept-invite` when using the default origin. The invitation email should link to Supabase's confirmation URL so it can verify the invite and redirect with the authenticated session.
- Set `SUPABASE_BUCKET=pilot-resumes` for the approved development bucket. It is private and accepts PDF and DOCX up to 10 MiB. Keep anonymous and ordinary authenticated Storage access disabled. The application checks the bucket's privacy before uploads and serves authorized staff downloads as attachments.
- Set `DEV_SUPABASE_PROJECT_REF`, `DEV_DATABASE_HOST`, `DEV_DATABASE_USER`, and `DEV_DATABASE_NAME` to the approved development target. Setup, seed, and cleanup validate the project identity and database target before opening a connection.

### Test staff inboxes

Keep the designated addresses in the ignored root `.env`. `TEST_ADMIN_EMAIL` receives the first organization-admin invitation. Use that same address for `DEV_ADMIN_EMAIL` when invoking `npm run setup:dev`. `TEST_RECRUITER_EMAIL` receives the staff invitation after the admin has joined. Accept each invitation manually in its own browser session, set a test password, and confirm the workspace opens. Keep applicant records and résumés synthetic.

```powershell
npm run db:migrate
npm run setup:dev
npm run dev
```

Open `http://localhost:5173`. Accept the first admin invitation from the test inbox, set a password, and enter the workspace. In another PowerShell session, run `npm run seed` to populate the synthetic jobs, applications, notes, and history. Setup preserves existing organizations and memberships. Seed uses stable sample keys so reruns preserve existing records and recruiter changes.

Repeating setup or invitation creation reuses the existing invitation. To recover an expired invitation in development, issue a fresh sign-in link for the same user through Supabase Auth and preserve their provider user ID.

The Vite proxy serves `/api/health` at `http://localhost:5173/api/health`. Use Ctrl+C in the development command's terminal to stop Vite and FastAPI. The public rate limit uses the server's socket peer address. On the local Vite proxy all submissions share the local proxy address, and the pilot does not trust client-supplied forwarding headers. Tune `SUBMISSION_LIMIT` and `SUBMISSION_WINDOW_SECONDS` for local testing.

Run `npm run cleanup:documents` against the designated development project to retry failed private object deletions. It also cleans uploads left pending for more than an hour after an interrupted request.

## Verification

- `npm run check` runs Ruff, Pyright, pytest, ESLint, Prettier, tsc, Vitest, and Playwright. It uses SQLite, synthetic records, and offline Auth and Storage adapters.
- `npm run check:postgres` uses Docker and the `postgres:17` image. The runner provisions and removes a disposable local database. It verifies migrations and PostgreSQL transaction behavior.
- `npm run build` builds the frontend. The pre-commit hook runs `npm run check:unit`, including the two 80% coverage gates.

The final offline run passed 13 pytest tests, 10 Vitest tests, and 3 Playwright tests. The 3 PostgreSQL integration tests passed, and the migration command reached Alembic revision `0005` on an empty disposable database. Backend coverage reached 91.3%. Frontend line coverage reached 95.8%. The development smoke check used an isolated SQLite override and confirmed that the Vite health proxy responded and both processes stopped.

### Supabase live verification

The developer designated the project for development, approved the privacy notice, and configured a publishable key and two test inboxes. Alembic reached revision `0005` on the hosted PostgreSQL database. All eight pilot tables have row-level security enabled.

The approved `pilot-resumes` bucket was created as private. The backend Storage adapter uploaded a synthetic PDF and downloaded matching bytes. The public and authenticated object endpoints both denied the anonymous publishable-key caller. The disposable verification object was removed.

The local Vite proxy passed the health check with the hosted development configuration. The app advertised the browser publishable key, and `GET /api/me` returned HTTP 401 without a session.

Supabase reported public signup disabled, and the developer confirmed the localhost invitation redirect was added. Both designated test staff members accepted their emailed invitations manually and reached the workspace. A second setup call preserved the original admin invitation. A temporary recruiter session gained admin access after promotion and lost it after the original recruiter role was restored.

Two `npm run seed` runs preserved the same two jobs, six applications, twelve stages, six notes, and twenty-two related audit events.

The live API walkthrough published a synthetic job and accepted one PDF and one DOCX application. The recruiter downloaded the unchanged PDF and added a note. An anonymous caller received HTTP 401 at the application download endpoint, and Supabase denied direct anonymous access to the stored object. Revoked and cross-organization download restrictions were verified in the isolated suite.

The recruiter recorded Hired and Rejected decisions, closed the job, and reopened both applicants into Screening. The original decisions and both corrections remained in history with the recruiter and timestamps. A repeated reopen returned HTTP 409. Closed and expired jobs denied public submissions and accepted manual registrations, and the dashboard showed the expected applicant totals and current decision counts.

The seed data and two synthetic walkthrough jobs remain in the development project for review. Live verification used the two staff invitations and temporary API sessions for the same test accounts.
