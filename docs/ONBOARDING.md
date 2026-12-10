# Onboarding

## Where we are

The manual ATS pilot and AI screening functionality have been implemented. The application currently uses invitation-based authentication, with organizations and staff accounts provisioned manually.

Jev calibration and provider privacy verification remain pending and will be revisited in a future build.

Refer to `STATUS.md` for the current implementation status.

## Where we're headed

Introduce a public-facing landing page and a demo request workflow.

Preserve existing authentication, recruitment workflows, AI functionality, and privacy restrictions.

## Landing Page

Create a modern, responsive landing page following `BRAND.md`.

Include:

- Navigation bar
- Hero section
- Product features
- How it works
- Product interface previews
- Benefits for recruitment teams
- Frequently asked questions
- Request a Demo call to action
- Footer

The primary call to action should be **Request a Demo**.

### Footer

The footer should include:

- Strawcas HR branding
- Privacy Policy and Terms of Service links
- Copyright notice: © 2026 Joseph Gabriel Castro. All rights reserved.

The copyright year should update dynamically.

## Request a Demo

Allow visitors to submit a demo request without authentication.

The form should collect:

- Full name
- Work email
- Company name
- Company size
- Job title
- Additional information (optional)

Upon submission:

- Validate the submitted information.
- Save the request in a dedicated `demo_requests` table in Supabase with a submission timestamp.
- Send a confirmation email to the requester through Hostinger SMTP using `no-reply@strawcas.online`.
- Display a confirmation message.
- Preserve the saved request if email delivery fails and prevent duplicate submissions.

The platform owner will review demo requests directly through Supabase.

No owner email notifications, dedicated management dashboard, notification workers, or automatic account creation are required.

## Legal Pages

Create publicly accessible Privacy Policy and Terms of Service pages that reflect the application's actual data handling practices.

## Security

- Validate submissions on the backend.
- Implement rate limiting and spam protection.
- Restrict access to stored demo requests.
- Keep SMTP credentials server-side.

## User Experience

Ensure responsive layouts, accessible controls, consistent branding, and clear loading, success, and error states.
