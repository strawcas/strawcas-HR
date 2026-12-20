# Strawcas HR — Status

Staff can sign up with Google or a verified email address and create an organization or request to join one. Organization Admins review join requests and manage members. Recruitment access follows the organization's subscription and each member's role. Recruiters can publish their jobs, review applications and private résumés, register applicants after publication, and correct hiring and rejection decisions. Application history preserves decisions and corrections.

See [Account Management](PLAN_ACCOUNT_MANAGEMENT.md) for current acceptance and [the pilot plan](PILOT_PLAN.md) for the original verification record.

## Account Management verification

On December 17, 2026, `npm run check` passed 141 Python tests, 26 Vitest tests and 27 Chromium tests. Python coverage was 86.19%, and frontend line coverage was 92.73%. `npm run build` passed. The original isolated check also ran without a `.env` file or Docker. Automated tests used synthetic data and stubbed services.

`npm run check:postgres` passed 10 tests on disposable PostgreSQL 17, including the clean install through migration `0013`, upgrade from `0009`, rollback when legacy management is ambiguous, private-table privileges, concurrent membership approvals, and screening claim recovery after lockout.

The final review corrected a stale decline message after a new join request and documented the existing development seed-key conflict. Tests verified that each organization retains its latest request status, Viewer access follows current recruiter assignments, and an open application cannot be saved after lockout. The same public link accepted submissions after renewal. See the [verification record](PLAN_ACCOUNT_MANAGEMENT.md#verification-record) for evidence and scope.

The designated development database reached `0013`. The local signup page, Auth configuration, and new API routes responded. Both test accounts signed up with Google. The verified management account created `straworg`, and its Monthly test subscription is active through January 15, 2027 at 16:15 UTC.

In separate browser sessions, the recruiter submitted a join code, waited for Admin approval, and joined with no role. Database and audit checks confirmed the pending request, membership creation, and later Recruiter role assignment. The recruiter published **Account Management Test**, registered a synthetic applicant, and moved the applicant to Screening. The public detail endpoint returned `200`.

The app rejected the first signup code 10 minutes and 13 seconds after issuance. The replacement code verified the same account and signed the developer in to Settings. Signing in with Google linked both identities to that account and preserved the profile and original management Admin membership in `link-test-org`. The developer returned to the Subscription tab for this unsubscribed organization.

The original email stayed active after the first confirmation. The second confirmation updated the verified account and membership email to the test alias while preserving both sign-in identities, the profile and Admin access. Both messages reached the same inbox.

The live signup code reuse check passed. The API rejected the used code about 4 minutes and 14 seconds after issuance, well within the ten-minute window. The test account still had one session and its last sign-in time was unchanged.

## Paddle sandbox billing

[Implementation plan and evidence](PLAN_PADDLE.md). Migration `0014` adds six private tables. The upgrade, fixture preservation, unique purchase, customer and subscription constraints, restricted roles and development reset passed on disposable PostgreSQL. The first phase passed 142 offline Python tests and 11 PostgreSQL tests.

Set `PADDLE_ENVIRONMENT=sandbox` and fill the billing entries in [the example configuration](../.env.example) only with verified sandbox values. Use a platform-only notification destination for the events in Phase 2. The API checks the token, link, destination, signing secret, catalog and currency minimums before enabling checkout. Leave billing settings empty to run without Paddle. The CLI key is separate.

The billing worker starts with `npm run dev`. When configured, it verifies the account, claims pending events and backfills missed events from Paddle every two minutes. Keep `/api/billing/webhook` pointed at the API. After correcting a missing link or conflict, retry its event with `uv run --all-packages --no-sync -m backend.billing_worker --retry EVENT_ID`. Review approved adjustments manually until refund and dispute rules are confirmed. Signature, replay, rollback, conflicting totals, tied updates and delivery order tests use synthetic events.

Migration `0015` preserves the start of a screening pause when an expired payment arrives late. The API and screening worker use the same explicit billing environment. Keep that environment selected during credential rotation. Controlled clocks verified pass expiry, trial failure, paid renewal grace, cancellation, overlaps and recovery. Twelve Chromium tests covered the Viewer scope and public link through lockout and renewal.

Only active Admins can reserve a purchase, reopen an unpaid transaction or request a fresh billing link. The database retains uncertain transactions for reconciliation. A development test with two concurrent Admins created one customer and one transaction. All 13 disposable PostgreSQL tests passed. Self-service and recovery checks used Paddle stand-ins.

Public `/pricing` and Subscription settings share four options. Paddle.js detects the country when a trusted location is unavailable. Admins can reopen verified links at `/checkout`. The `/welcome` page waits for the specific purchase to be confirmed. Thirty-two Vitest tests passed. Chromium exercised checkout, decline, retry, link authorization, confirmation and narrow-screen member access with a local Paddle stand-in. Portal changes and actual payments still need sandbox verification.

Migration `0016` stores the checkout currency and quoted amount. The whole-build review led to three fixes. Initial payments must match the reservation, zero-value payment-method updates leave access and portal ownership intact, and refreshing prices preserves checkout callbacks. Independent review found no remaining merge blockers.

On 19 December 2026, `npm run check` passed in an isolated copy without `.env` or Docker access. All 156 Python tests (86.27% coverage), 32 Vitest tests (92.94% line coverage) and 29 Chromium tests passed. `npm run check:postgres` passed 13 tests on disposable PostgreSQL through `0016`. `npm run build` succeeded. No real charges or paid model calls were made.

[Sandbox setup and preview results](PLAN_PADDLE.md#sandbox-setup-on-20-december-2026) on 20 December 2026 supersede the initial empty inventory. Development is at `0016`. Four synthetic organizations and five Admins are ready. The existing Monthly and seed fixtures were preserved. The sandbox product, seven prices and client token are configured locally. Philippine previews matched the USD offers and all three trials showed zero due today.

The separate backend key passed all nine sandbox read checks. Address-only previews selected USD in PH, GBP in GB, EUR in IE and AUD in AU. The existing AWS site is unchanged. [Sandbox checkout evidence](PLAN_PADDLE.md#sandbox-checkout-on-20-december-2026) covers the pass, trial dates, portal and 19 signed notifications. Actual collections, cancellation taking effect, cross-market checkout comparisons and provider replay remain open.

#### Running the dedicated sandbox on the development PC

[Sandbox pricing](https://hr-sandbox.strawcas.online/pricing) and [local pricing](http://127.0.0.1:8789/pricing) use a separate process on this PC. It serves the built frontend, restricts workspace access to the five synthetic Admins and runs the billing worker and Cloudflare tunnel. The tunnel exposes no recruitment APIs. Keep the PC awake and online for deliveries. Use the ignored `.env.paddle-qa` for test logins. Use only Paddle sandbox test cards.

The launcher and tunnel credentials are local to this PC in `$env:USERPROFILE\StrawcasSandbox`. The launcher is independent of `npm run dev`. It does not start automatically after a reboot. When the sandbox is stopped, run the following from the repository root in PowerShell. Use Ctrl+C to stop a foreground session.

```powershell
npm run build
uv run --all-packages --no-sync python "$env:USERPROFILE\StrawcasSandbox\serve.py"
```

To stop the background session, create the empty file `$env:USERPROFILE\StrawcasSandbox\stop-sandbox`. Remove that flag before restarting. Keep the tunnel configuration and signing secret private.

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
- Set `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (a publishable key or legacy anon JWT), and the server-only `SUPABASE_SERVICE_ROLE_KEY` for private Storage.
- Enable signup, password sign-in, email confirmation, secure email changes, and the Google provider in Supabase Auth. Allow the exact `/auth/callback` redirect for each app origin, including `http://localhost:5173/auth/callback` for local development. Use the Supabase callback shown in the Google provider settings for the OAuth client in Google Cloud.
- Use the configured Hostinger SMTP sender `no-reply@strawcas.online` in Supabase Auth. Keep `{{ .Token }}` in the Confirm Signup template, set the code length to six digits and expiry to 600 seconds, and retain both confirmation messages for secure email changes.
- Set `SUPABASE_BUCKET=pilot-resumes` for the approved development bucket. It is private and accepts PDF and DOCX up to 10 MiB. Keep anonymous and ordinary authenticated Storage access disabled. The application checks the bucket's privacy before uploads and serves authorized staff downloads as attachments.
- Set `DEV_SUPABASE_PROJECT_REF`, `DEV_DATABASE_HOST`, `DEV_DATABASE_USER`, and `DEV_DATABASE_NAME` to the approved development target. Setup, seed, and cleanup validate the project identity and database target before opening a connection.

### Test staff inboxes

Use the designated [Account Management test accounts](ACCOUNT_MANAGEMENT.md#live-verification) in separate browser sessions. The developer handles Gmail and interactive Google sign-in. Keep candidate records and résumés synthetic.

```powershell
npm run db:migrate
npm run dev
```

**Current development project.** The verified manager already created `straworg` and its Monthly test subscription is active. A legacy workspace holds the project's seed key. In this project, `npm run setup:dev` and its `--renew` option reject a second workspace, and `npm run seed` targets the legacy workspace. Skip these commands for `straworg`. Its test term was applied with the development fixture service after checking the target and management identity. Repeat those checks before extending that term. Leave the legacy key in place.

**Fresh development project.** Create `straworg` with the management test account. Set `DEV_ORGANIZATION_NAME=straworg` and `DEV_ADMIN_EMAIL` to the management test address in the ignored root `.env`. Run `npm run setup:dev` in another PowerShell terminal to link the verified manager's organization to a 30-day Monthly test subscription. After setup succeeds, `npm run setup:dev -- --renew` extends that term and `npm run seed` adds synthetic records. Rerunning seed preserves existing sample records and recruiter changes.

Generate a join code from **Settings → Organization** and submit it from the recruiter account. Approve the pending request and grant the Recruiter role. The migration preserves previously active test memberships. If the recruiter fixture is already a member, agree on a scoped adjustment before replaying the join flow.

The Vite proxy serves `/api/health` at `http://localhost:5173/api/health`. Use Ctrl+C in the development command's terminal to stop Vite and FastAPI. The public rate limit uses the server's socket peer address. On the local Vite proxy all submissions share the local proxy address, and the pilot does not trust client-supplied forwarding headers. Tune `SUBMISSION_LIMIT` and `SUBMISSION_WINDOW_SECONDS` for local testing.

Run `npm run cleanup:documents` against the designated development project to retry failed private object deletions. It also cleans uploads left pending for more than an hour after an interrupted request.

### Reset synthetic development data

Run `npm run db:reset` to preview row counts for the designated Supabase development project. The reset clears jobs, applications, screening and résumé records, audit history, and demo requests when the demo table exists. It keeps the schema, migration history, organizations, staff accounts, and provider quota counters.

Stop the development server and worker before applying the reset. Verify separately that all recruiting and demo data is synthetic. The preview only shows counts. Replace `YOUR_PROJECT_REF` with `DEV_SUPABASE_PROJECT_REF` from `.env`.

```powershell
npm run db:reset -- --apply-to-synthetic-project YOUR_PROJECT_REF
```

If the preview lists any documents, also pass `--document-manifest "$env:USERPROFILE\strawcas-reset-documents.json"` using a new filename. The manifest records the project, bucket, and object keys for separate cleanup after a successful reset. The private Storage files remain in Supabase. Only run `npm run seed` to recreate sample jobs and applicants if the intended organization owns the project's seed key.

## Verification

- `npm run check` runs Ruff, Pyright, pytest, ESLint, Prettier, tsc, Vitest, and Playwright. It uses SQLite, synthetic records, and offline Auth and Storage adapters.
- `npm run check:postgres` uses Docker and the `postgres:17` image. The runner provisions and removes a disposable local database. It verifies migrations and PostgreSQL transaction behavior.
- `npm run build` builds the frontend. The pre-commit hook runs `npm run check:unit`, including the two 80% coverage gates.

The original pilot run passed 13 pytest tests, 10 Vitest tests, and 3 Playwright tests. The 3 PostgreSQL integration tests passed, and the migration command reached Alembic revision `0005` on an empty disposable database. Backend coverage reached 91.3%. Frontend line coverage reached 95.8%. The development smoke check used an isolated SQLite override and confirmed that the Vite health proxy responded and both processes stopped.

### Pilot Supabase live verification

The developer designated the project for development, approved the privacy notice, and configured a publishable key and two test inboxes. Alembic reached revision `0005` on the hosted PostgreSQL database. All eight pilot tables have row-level security enabled.

The approved `pilot-resumes` bucket was created as private. The backend Storage adapter uploaded a synthetic PDF and downloaded matching bytes. The public and authenticated object endpoints both denied the anonymous publishable-key caller. The disposable verification object was removed.

The local Vite proxy passed the health check with the hosted development configuration. The app advertised the browser publishable key, and `GET /api/me` returned HTTP 401 without a session.

Supabase reported public signup disabled, and the developer confirmed the localhost invitation redirect was added. Both designated test staff members accepted their emailed invitations manually and reached the workspace. A second setup call preserved the original admin invitation. A temporary recruiter session gained admin access after promotion and lost it after the original recruiter role was restored.

Two `npm run seed` runs preserved the same two jobs, six applications, twelve stages, six notes, and twenty-two related audit events.

The live API walkthrough published a synthetic job and accepted one PDF and one DOCX application. The recruiter downloaded the unchanged PDF and added a note. An anonymous caller received HTTP 401 at the application download endpoint, and Supabase denied direct anonymous access to the stored object. Revoked and cross-organization download restrictions were verified in the isolated suite.

The recruiter recorded Hired and Rejected decisions, closed the job, and reopened both applicants into Screening. The original decisions and both corrections remained in history with the recruiter and timestamps. A repeated reopen returned HTTP 409. Closed and expired jobs denied public submissions and accepted manual registrations, and the dashboard showed the expected applicant totals and current decision counts.

The seed data and two synthetic walkthrough jobs remain in the development project for review. Live verification used the two staff invitations and temporary API sessions for the same test accounts.

## Screening build in progress

The screening implementation includes optional résumé autofill, applicant opt-in for screening, a PostgreSQL-backed worker, assessment history, and Agent Activity. Apply the Alembic migrations through revision `0008` in the designated development environment. `npm run dev` starts the API, web app, and worker. The worker reclaims interrupted executions and removes expired extraction receipts. [The screening plan](PLAN_SCREENING.md) tracks verification and acceptance.

Use `OPENROUTER_KEY` for local API and worker traffic and `OPENROUTER_EVAL_KEY` for live evaluations. Extraction and screening default to the September 22, 2026 GPT-6 Luna snapshot on OpenAI. Configure their model IDs independently and override their provider slugs as needed. Manage each key's spending limit in OpenRouter. The application allows 50 requests per minute, 900 requests in a rolling 24 hours, and 25 concurrent requests. If a free route is configured, it also respects the free-model minute cap and the key's reported daily allowance.

Screening defaults to 16,000 estimated input tokens and 4,096 output tokens per model call, with a 64,000-token budget for the run, including qualification extraction and retries. Résumé autofill also uses the 4,096-token output limit. Restart the API and worker after changing token settings. New runs, including recruiter retries, use the new limits.

Set `SCREENING_SYNTHETIC_ORGANIZATION_ID` only for a workspace containing synthetic applicants and documents. Real-applicant processing requires the applicant's opt-in and verified settings for the configured model, provider, and OpenRouter account. Keep `OPENROUTER_PRIVACY_VERIFIED=false` until that review is complete. Manual applications and recruiter actions remain available while real-applicant AI is disabled. If OpenRouter credits run out, use manual entry for autofill and explicitly retry eligible screening failures after restoring credits.

```powershell
npm run eval:screening
npm run eval:screening -- --live
```

The first command checks the fixture inventory. The second runs the configured models through the evaluation key and saves checkpoints locally. Use `--run-id` to resume the same run after a pause or to start a new run when the fixtures or routes change. The Jev compatibility command uses `--live --judge --compatibility` and requires an explicit local USD cap and the dedicated key. Full judge acceptance also requires at least 30 distinct cases with independent human labels. [Fixture guide](../data/evals/README.md)

The Phase 1 synthetic probe reported a 1,000-request daily allowance for the configured account. Nemotron Free on NVIDIA passed contact and qualifications extraction and the screening tool round trip. Reasoning was disabled on those verified requests to keep the response budget available for the required output. Jev passed the synthetic Decisions compatibility check on the TypeSafe snapshot `typesafe/jev-1.14-20261014`. The first attempt exposed an alias mismatch. The runner now pins the exact model for the evaluation and checks the provider and returned model. Both responses reported USD 0.000036456 in total, leaving USD 0.099963544 of the approved USD 0.10 in the `screening-v9` ledger. The dedicated key has a verified non-resetting USD 0.10 limit. Full judge acceptance requires human labels on the 30 holdout cases.

The complete `screening-v3` free run returned 24 structured extractions and 6 accepted assessments across 24 synthetic cases. Contact accuracy was 35/66 (53.0%), qualification F1 was 0.787, requirement macro-F1 was 0.400, and requirement citation accuracy was 12/16 (75.0%). Extraction and screening active-time p95 were 3.55 and 11.84 seconds. Reported screening inference cost was USD 0.00. The run missed the quality thresholds. A subsequent three-case run with stricter grounding produced three structured extractions and zero accepted assessments. Keep real-applicant AI disabled while evaluating these results against the approved thresholds and provider privacy requirements.

The complete `screening-v5` run used extractive assessments. All 24 assessments passed the output schema and all 72 requirement classifications matched the fixtures. All 48 requirement citations resolved to their expected evidence. Contact extraction was 53/66 (80.3%) and the skill fact F1 was 0.873, both below target. Extraction p95 was 3.23 seconds and screening active-time p95 was 8.81 seconds. OpenRouter reported USD 0.00 for screening inference. This run used isolated quota storage because the designated application database did not expose the screening quota tables to the runner.

The `screening-v6-extraction` follow-up produced 24 valid extractions and matched all 66 annotated contact fields. All missing contact fields stayed empty. Extraction p95 was 2.47 seconds. Skill fact F1 was 0.828 against the 0.90 target. All ten additional skill predictions cited documented one-year experience entries that the fixture labels as experience evidence. This was an extraction-only rerun. It resumed the remaining four cases after the free request window reset.

The complete `screening-v9` run on NVIDIA resumed after free quota deferrals. All 24 extractions and 24 assessments passed schema validation. All 66 annotated contact fields matched, all missing contact fields stayed empty, and all 72 requirement outcomes matched their labels. Insufficient-evidence recall was 100%, with zero false gaps. The revised qualification grader checks category, value, and source excerpt and scored 0.765 micro-F1 against the 0.90 threshold. All 51 requirement citations resolved to source text. Of those, 48 matched the annotated evidence (94.1%, below the 95% threshold). Screening used 75,832 input tokens and 7,892 output tokens at a reported cost of USD 0.00. Extraction p95 was 2.62 seconds and active screening p95 was 8.44 seconds. This run used isolated quota storage. Live Jev scores, first-attempt validity, and queue-delay acceptance remain unverified.

The designated development database reached revision `0008`. A hosted synthetic walkthrough passed public PDF and staff DOCX autofill, submission and screening, a controlled consent withdrawal and recruiter retry, private résumé access, and manual stage and decision changes. The two screening runs reported USD 0.00. Langfuse returned 15 observations on five traces, with zero matches for the synthetic names, emails, and phone numbers. The verification job was closed after the walkthrough.

The `screening-v11` rerun passed the deterministic thresholds. Source-checked extraction preserves explicit skill tenure, and requirement assessments retain citations related to each requirement. All 24 extractions and 24 assessments validated on the first attempt, all 66 contact fields matched, and qualification micro-F1 was 0.927. All 72 requirement outcomes and all 48 requirement citations matched the fixture labels. Extraction p95 was 2.70 seconds, active screening p95 was 10.26 seconds, and queue and retry wait p95 was 0.22 seconds. Both tasks reported USD 0.00 with the shared development quota.

The offline suite passed without a `.env` file or Docker. It passed 85 Python tests, 16 Vitest tests, and six Chromium tests. The browser checks exercised public PDF and staff DOCX autofill, assessment history, freshness, keyboard retry, and wait times in Agent Activity. Five disposable PostgreSQL tests and the frontend build also passed. Replacing a résumé now clears untouched autofill suggestions and discards an in-flight result for the old file. Screening redacts known short phone numbers and checks the direction of duration bounds before accepting an outcome.

GPT-6 Luna passed the deterministic acceptance suite. All 24 extractions and 24 screenings validated on the first attempt. The run matched all 66 contact fields, all 72 requirement outcomes and all 48 citations, and qualification micro-F1 reached 0.989. Model-reported cost totaled USD 0.0089587. The hosted public and staff walkthrough also passed, including a controlled retry and private résumé access. Langfuse showed zero synthetic contact matches or stored prompt inputs and outputs on the five walkthrough traces.

The latest isolated checks passed 107 Python tests, 16 Vitest tests, seven Chromium tests and six disposable PostgreSQL tests. Backend coverage was 86.5% and frontend line coverage was 94.3%. The frontend build passed.

Autofill can recover verified contact fields from incomplete model output or from a response with unverified qualifications. It issues an extraction receipt only after the full result passes validation. Applications submitted with screening consent and no receipt use the worker’s qualifications-only extraction.

Screening extraction uses numbered résumé lines to keep responses within the model budget. The worker resolves the references and verifies each fact against its cited line before saving qualifications. A 49-line synthetic PDF completed screening on the first attempt with GPT-6 Luna. Extraction returned 43 verified facts in 556 of the 2,048 available output tokens. The run used the evaluation key and reported USD 0.000866125 across three calls.

The Jev fixture contains 30 labeled rows covering 10 distinct contexts. The 10 TypeSafe responses were valid, but no case reached the pass threshold. Interview-question acceptance remains pending a new distinct, independently labeled holdout and passing calibration. OpenRouter's registry showed the tested OpenAI endpoint as eligible for ZDR. Real-applicant AI remains disabled while account logging, sharing and retention controls await confirmation. [Screening verification and remaining criteria](PLAN_SCREENING.md)

## Onboarding

Migration `0009` creates the private `demo_requests` table with UTC submission timestamps, confirmation status, and a unique work email. Seven disposable PostgreSQL tests passed, including clean install, upgrade from `0008`, client role restrictions, and concurrent duplicate writes. [Onboarding plan](PLAN_ONBOARDING.md)

`POST /api/demo-requests` accepts anonymous submissions. The endpoint validates a JSON body up to 32 KiB, gives duplicates and honeypot submissions the same receipt, and defaults to five attempts per peer per ten minutes. Configure `DEMO_SUBMISSION_LIMIT` and `DEMO_SUBMISSION_WINDOW_SECONDS` for local use. The 117 offline Python tests passed.

Demo requests commit before one confirmation attempt from `no-reply@strawcas.online`. Set `SMTP_USERNAME=no-reply@strawcas.online` and set `SMTP_PASSWORD` to that Hostinger mailbox’s password. The default is `smtp.hostinger.com:465` with implicit TLS. Set `SMTP_PORT=587` and `SMTP_USE_SSL=false` for STARTTLS. Requests still save when credentials are absent or the delivery attempt fails. `confirmation_status` records `accepted` when the SMTP relay accepts the message, `unconfirmed` on failure, or `pending` if the outcome could not be recorded. Offline SMTP tests and eight disposable PostgreSQL tests passed, including two concurrent POSTs that led to a single send.

The landing page is public at `/`, including for signed-in visitors. Staff can sign in at `/sign-in`. The page includes dashboard and pipeline previews captured from the synthetic workspace and an anonymous demo form. Vitest and the frontend build passed. Fourteen Chromium tests passed, including keyboard and contrast checks, validation and retry states, and the existing staff invitation, public application, and recruiter workflows.

The owner approved `/privacy` and `/terms`, effective December 10, 2026. The Privacy Policy lists the owner’s contact and explains that demo requests stay in Supabase until the owner removes them. Chromium verified direct navigation, keyboard focus, the 2026 and 2027 copyright years, and preservation of a partially completed form when opening the Privacy Policy.

The final offline suite passed without `.env` or Docker access. It ran 125 Python tests, 21 Vitest tests, and 16 Chromium tests. The frontend build and nine disposable PostgreSQL tests passed. The regression suite still covers invitation-only access, public applications, private résumé downloads, recruiter decisions, and the AI opt-in and provider privacy gates.

The designated development database reached revision `0009`. The live browser form returned `202` and saved one synthetic request with the expected fields and UTC timestamp. Replaying it with different email casing returned the same receipt and preserved the original row. The developer confirmed successful live email delivery in a separate test.

The development project has the Supabase Data API disabled by design. The backend uses direct PostgreSQL connections through SQLAlchemy. Hosted PostgreSQL denied direct `SELECT` and `INSERT` on `demo_requests` to `anon` and `authenticated`.

The dashboard and pipeline previews are static images without captions or image links. Demo confirmations include a branded HTML header and footer plus an equivalent plain-text alternative.

The landing page pairs the dashboard and pipeline screenshots with a recruiting-team photo. Hero entrances, scroll reveals, and transitions on the demo button, feature cards, and FAQ follow the browser’s reduced-motion preference.

## Frontend branding

The public site, candidate application pages, sign-in, and recruiter workspace use the supplied people mark with the Strawcas HR wordmark. The same mark serves as the browser favicon. The shared theme uses cream and warm white surfaces, sun yellow actions, Nunito headings, and Inter body text. The landing page previews show the current dashboard and pipeline. [Brand guidelines and reference](BRAND.md)

The frontend build and offline checks passed, including 134 Python tests, 21 Vitest tests, and 18 Chromium tests. Chromium verified the logo and landing layout at 360, 640, 768, and 1440 pixels, along with keyboard focus and form contrast.

The landing page highlights résumé autofill, evidence-based screening, and Agent Activity. The hero introduces the applicant tracking system with AI screening and shows a sample assessment with a résumé excerpt and an example of insufficient evidence. The headline, description, and actions are centered when the hero stacks on smaller screens.

The public header centers the wordmark above the navigation below 768 pixels. On narrow screens, the footer centers its branding, legal links, and copyright.

## AWS frontend publishing lab

Use [Publish a frontend update](../labs/aws_refresh_frontend.ipynb) to publish a committed frontend revision to the existing AWS web stack. It reuses the deployed Lambda package and checks that CloudFormation proposes only a web code update. It verifies the live home page and health endpoint after deployment.

CloudFormation can list the public Lambda URL as a conditional change because it references the web function ARN. The notebook accepts that dependency only when the preview shows an in-place code update to the function and no direct URL changes.

## AWS screening cost fix

Use [the screening update notebook](../labs/aws_fix_screening.ipynb) with the original pilot's local release record and the repository Python kernel. The first cell disables the one-minute screening schedule while keeping the website online. **Run All** also upgrades the deployed ZIPs, checks the dispatcher and enables ten-minute recovery. Avoid rerunning the original full deployment notebook, which can restore one-minute polling.

The upgrade uses the pilot's existing PostgreSQL queue. New screening requests notify the dispatcher after commit. Recovery handles missed deliveries, due retries, expired claims and autofill receipt cleanup. Empty checks skip AgentCore. The dispatcher reads the existing worker secret to connect to the database. Keep the pilot synthetic-only.

Run `uv run --no-sync pytest labs/aws` for offline lab checks. The original AWS template and deployed packages were checked read-only and the revised template passed AWS validation. The upgrade has not been deployed or verified end to end in AWS.
