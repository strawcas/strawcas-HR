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
- Set `SUPABASE_BUCKET` to an existing private bucket. Keep anonymous and ordinary authenticated Storage access disabled for this bucket. The application checks the bucket's privacy before uploads and serves authorized staff downloads as attachments.
- Set `DEV_SUPABASE_PROJECT_REF`, `DEV_DATABASE_HOST`, `DEV_DATABASE_USER`, and `DEV_DATABASE_NAME` to the approved development target. Set `DEV_ADMIN_EMAIL` to the designated test inbox. Setup, seed, and cleanup validate the project identity and database target before opening a connection.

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

The offline run passed 13 pytest tests, 10 Vitest tests, and 3 Playwright tests. The 3 PostgreSQL tests passed, and the migration command reached Alembic revision `0005` on an empty disposable database. Backend coverage reached 91.3%. Frontend line coverage reached 95.8%. The development smoke check used an isolated SQLite override and confirmed that the Vite health proxy responded and both processes stopped.

### Supabase preflight

The updated database URL matches the Supabase project URL and passed a read-only PostgreSQL query. FastAPI and Vite started with the configured environment, and the proxied health endpoint returned `{"status":"ok"}`.

The database has no Alembic version table. Supabase reports email sign-in and public signup enabled. The configured server key authenticated the read-only Auth and Storage requests, and Storage reported zero private buckets. The workspace is still missing `SUPABASE_PUBLISHABLE_KEY` and an explicit development target for provisioning.

Live acceptance remains pending. Before provisioning, confirm the development target and migrations, designate a private résumé bucket and two test inboxes, configure the Auth signup and invitation redirect settings, and approve the public privacy notice. The preflight issued only read requests and sent no email.
