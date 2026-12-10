# Strawcas HR onboarding implementation plan

Build a public landing page and demo request workflow in the existing React app and FastAPI backend. Supabase remains the system of record, and the platform owner reviews requests directly in its dashboard. Staff access stays invitation-only. The existing applicant and recruiter workflows retain their authorization, consent, and AI provider privacy controls. [Onboarding specification](ONBOARDING.md) · [Product specification](SPEC.md)

## Design

| Area | Responsibility and dependencies |
| --- | --- |
| Public pages | React Router serves `/`, `/privacy`, and `/terms` outside the authenticated workspace. A shared public layout reuses the brand and makes `/sign-in` available to staff. Landing-page CTAs lead to `/#request-demo`. The landing page is public for signed-in visitors too. `/accept-invite`, `/apply/:publicId`, and workspace routes keep their existing entry points. |
| Demo form and API | The form uses the existing frontend API client to send JSON to `POST /api/demo-requests`. A FastAPI router handles the HTTP contract and abuse checks. Pydantic validates the submitted fields, and a service coordinates persistence and email. Public pages render independently of Auth and database availability. |
| Demo request storage | A SQLAlchemy model and Alembic migration add `demo_requests`. The table stores the contact fields, UTC submission time, and confirmation status. A unique normalized work email prevents duplicate requests while the record is retained. PostgreSQL row-level security and client role grants restrict access to the backend connection and authorized project operators. |
| Confirmation email | A dedicated Hostinger SMTP client reads server-only settings and sends a short confirmation from `no-reply@strawcas.online`. The submission service commits the request before calling SMTP. Only the request that inserted the row can attempt to send. |

Use the existing React, TypeScript, Tailwind, FastAPI, Pydantic, SQLAlchemy, Alembic, and Supabase stack. Use Python’s `smtplib` and `email` modules for outbound mail. Demo intake is a deterministic workflow. Its only email goes to the requester, and account provisioning remains manual. [Technology stack](TECH_STACK.md) · [Code standards](CODE_STANDARD.md)

## Phase 1 — Store and protect demo requests

Create the table first so the API can rely on a database uniqueness constraint. Store full name, normalized work email, company name, company size, job title, optional additional information, a server-generated UTC timestamp, and a confirmation status. Register the model with Alembic and the offline test setup. Use the existing backend database connection. Enable row-level security with no client policies and revoke table grants for `anon` and `authenticated` when those roles exist.

- [x] `npm run check:postgres` passes after adding checks for a clean migration to the new head and an upgrade from `0008`. Existing ATS and screening records survive the upgrade.
- [x] The backend DB role can insert and read a demo request. Separate PostgreSQL test connections using the client roles are denied direct reads and writes. The test also confirms row-level security is enabled.
- [x] Database tests confirm that the submission timestamp is stored in UTC and that two concurrent inserts for the same normalized work email leave exactly one row. A different work email at the same company can create its own request.

## Phase 2 — Validate and limit anonymous submissions

Add the public POST endpoint. Trim text and validate email syntax using the existing Pydantic email support. Normalize email case for deduplication. Use company-size choices of 1–10, 11–50, 51–200, 201–500, and 501+. Cap full name and job title at 120 characters, company name at 160, email at 254, and optional information at 2,000. Bound the JSON body at 32 KiB before parsing, including streamed bodies. Use an atomic insert on the normalized email key so retries and concurrent requests follow the same path.

Reuse the existing rate limiter with a separate demo submission budget, initially five attempts per peer per ten minutes. Use the trustworthy connection peer and add a form honeypot hidden from keyboard users, assistive technology, and autofill. An accepted request, an email duplicate, and a filled honeypot all return the same `202` receipt message. Only a new valid request creates a row. Keep submitted values and internal statuses out of API responses and application logs.

- [x] `npm run check:python` passes. API tests show anonymous success and acceptance without optional information. Invalid fields return `422` with field identifiers, malformed JSON returns a generic `422`, and an oversized body returns `413` even when the `Content-Length` header is absent.
- [x] Tests show that repeated submissions with changed whitespace or email case receive the same `202` response and preserve the first submission. A filled honeypot receives the same response and leaves no row.
- [x] Tests show `429` after the configured threshold. A spoofed forwarding header cannot reset the limit, and demo traffic leaves the applicant submission and résumé autofill limits available. Public and staff API calls have no route for reading demo requests.

## Phase 3 — Send the confirmation after commit

Connect the submission service to an injectable SMTP client. Use certificate-validated TLS and server-side host, port, credentials, and finite timeouts. Configure the permitted `no-reply@strawcas.online` sender for both the envelope and the From header. Use a fixed subject and body. Only the recipient address goes to SMTP from the form fields. Document configuration keys in `.env.example` without credentials. Hostinger documents `smtp.hostinger.com` on port 465 for implicit TLS and port 587 for STARTTLS. Verify the sending identity and connection settings against the development mailbox. [Hostinger SMTP configuration](https://www.hostinger.com/support/1575756-how-to-get-email-account-configuration-details-for-hostinger-email/)

After the insert commits, attempt the confirmation once within the request. Record whether SMTP accepted it or delivery could not be confirmed. An interruption can leave the status pending for owner inspection. A failed or indeterminate send still returns the saved-request receipt, and a resubmission does not send again. Log only a sanitized failure category and an internal request ID.

Send a branded HTML confirmation with a Strawcas HR header, a footer explaining why the recipient received it, and an equivalent plain-text alternative.

- [x] `npm run check:python` passes with stub SMTP. Tests inspect the sender, one recipient, and confirmation body. With file-backed SQLite, the stub sees the committed row from a separate database connection. A failed commit returns `503` and produces zero send attempts.
- [x] `npm run check:postgres` passes with two concurrent POSTs for the same normalized email. Both get `202`, one row exists, and SMTP is called once.
- [x] Offline tests simulate SMTP rejection and timeout. The saved row remains available to the owner, the browser receives the same receipt, and a retry creates neither a second row nor a second send attempt. With no SMTP credentials configured, the application and the offline suite still start, and an accepted demo request can still be saved.

## Phase 4 — Build the landing page and connect the form

Build the navigation, hero, product features, how-it-works section, interface previews, recruiter benefits, FAQ, Request a Demo section, and footer. Use the existing Playfair Display and Inter fonts, the warm palette, and subtle cat branding. Capture real interface previews from the synthetic workspace, such as the dashboard and pipeline, with descriptive alternatives. Describe published application links, applicant tracking, and recruiter oversight. Describe consent-based AI only with its current availability and privacy restrictions. [Brand and design](BRAND.md) · [Current capabilities](STATUS.md)

Show the dashboard and pipeline previews as static images that fit the viewport.

The form presents the five required fields and optional additional information, with a short reminder to keep applicant details out of the free-text field. Use the shared API client and accessible input labels, field errors, and status announcements. Prevent a second click while a request is pending. Preserve entered values after validation, rate limit, network, or save errors. On `202`, show confirmation that the request was received, without promising that an email arrived.

- [x] `npm run check:ts` and `npm run build` pass. Form tests cover required and optional fields, a pending submission, the accepted state, and failed submissions that retain values.
- [x] `npm exec -- playwright test` passes. At widths of 360, 768, and 1440 pixels, `/` renders the specified sections and synthetic previews without horizontal overflow. Verify WCAG 2.2 AA contrast for text and controls. Keyboard users can reach the form from the CTA, open and close FAQ answers, and see focus throughout.
- [x] Playwright verifies the landing page while `/api/auth/config` is unavailable. An anonymous visitor can submit with the offline server and see the receipt. Browser checks cover a field error, a save error, a network failure, and a rate-limit message.
- [x] Playwright continues to cover `/sign-in`, post-sign-in navigation to `/dashboard`, `/accept-invite`, guarded staff pages, and `/apply/:publicId`. Update the root smoke test to check the landing page and the existing health proxy.

## Phase 5 — Add the legal pages and footer links

Create publicly accessible Privacy Policy and Terms of Service pages in the shared public layout. Draft them from the verified implementation and the owner’s operating practices. The privacy page should cover demo inquiry data, the reason for contacting requesters, owner access in Supabase, Hostinger email, retention and privacy contact details. Review actual staff authentication and session storage, applicant records and private résumés, optional AI processing and its availability, and configured telemetry before describing them. The terms should reflect demo requests, invitation-only workspace access, acceptable use, and recruiter responsibility for hiring decisions. Confirm the operator identity, contact details, effective date, retention practices, and final wording with the owner.

- [x] Playwright opens `/privacy` and `/terms` by direct URL and from the footer in an anonymous session. Both pages have readable layouts, clear headings and titles, and working keyboard navigation. The demo form links to the Privacy Policy.
- [x] The shared footer shows the Strawcas HR branding and `© 2026 Joseph Gabriel Castro. All rights reserved.` when the browser year is 2026. A test with the browser year set to 2027 confirms the year updates automatically.
- [x] The owner’s review confirms that the pages match actual collection, use, sharing, and retention practices and that the contact and effective date are correct.

## Phase 6 — Verify the whole build

Run the offline checks before using the designated development Supabase project and test inbox. In the hosted walkthrough, verify the app through its normal browser routes and inspect the resulting row and email. Use controlled offline failures for SMTP rejection and timeout.

- [x] `npm run check` passes without `.env`, network access, or Docker after dependencies are installed. `npm run check:postgres` passes against disposable PostgreSQL, and `npm run build` produces the frontend.
- [x] Apply `npm run db:migrate` against the explicitly designated development project. Start `npm run dev`, open the landing page, and submit one synthetic request with the designated test inbox. Verify the saved fields and UTC timestamp in Supabase and confirm delivery from `no-reply@strawcas.online` through the designated inbox.
- [x] Resubmit with the same test email and verify the same receipt, one preserved row, and no second confirmation. Confirm the development Data API is intentionally disabled and verify that direct PostgreSQL access to demo requests is denied for the anonymous and ordinary authenticated roles. The public demo API accepts submissions.
- [x] The offline regression suite covers invitation-only staff access, public applications, private résumé access, recruiter decisions, and the current AI opt-in and provider privacy gates. Record verification results, any remaining dependencies, and local setup in `STATUS.md`. Mark criteria only after verification and complete the reviews and commits required by [the development process](PROCESS.md).

The development database is at `0009`. The browser replay returned the same receipt and PostgreSQL retained the original row. The stub SMTP test verified one send across the initial submission and replay. The developer confirmed live email delivery in a separate test and confirmed that the Supabase Data API is intentionally disabled. Hosted PostgreSQL denied direct table access to both client roles. [Verification record](STATUS.md#onboarding)

## Dependencies and decisions for review

- **Duplicate policy.** Each normalized work email can have one request while the owner retains the record. Removing the row releases its email key.
- **Email.** Live acceptance depends on an existing Hostinger sending identity authorized as `no-reply@strawcas.online`, SMTP connectivity, and a designated recipient inbox. SMTP acceptance and inbox receipt are checked separately. The commit-before-send design leaves an interrupted confirmation visible to the owner and avoids duplicate email on replay.
- **Rate limiting behind a proxy.** The API limiter is in-memory and scoped to one process. Local Vite traffic can share a proxy peer. Before public rollout, confirm how trusted client identity reaches the limiter and use a shared ingress limit if deployment spans multiple processes. Never trust arbitrary client-supplied forwarding headers.
- **Legal copy.** The owner approved the wording and manual retention policy effective December 10, 2026.
