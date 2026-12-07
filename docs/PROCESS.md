# Process

## Development

Use uv for Python dependencies and npm for frontend dependencies.

The pilot should establish the following commands at the repository root:

- `uv sync`: install Python dependencies.
- `npm install`: install frontend and development dependencies.
- `npm run dev`: start the local development services.
- `npm run seed`: populate the development database with synthetic data.
- `npm run check`: run all automated checks.

The checks include:

- Python: linting, formatting, type checking and pytest with 80% coverage.
- TypeScript: linting, formatting, type checking and Vitest with 80% coverage.
- Playwright end-to-end tests.

Automated checks need no internet connection or `.env` file. Use an isolated SQLite database for tests that do not depend on PostgreSQL behavior. Use stub models and stand-ins for Supabase Storage, SMTP, IMAP, Langfuse and other external services.

Local development uses Supabase PostgreSQL. Tests for PostgreSQL-specific behavior use a disposable, isolated PostgreSQL test database when necessary. How to provision that database offline and whether to include those tests in `npm run check` are open decisions for the developer to resolve before implementation.

Automated tests must never access or modify live resources.

Establish a pre-commit hook that runs formatting, linting, type checking and unit tests on every commit. The pilot plan identifies when the checks and hook become available and how to verify changes during setup.

## Planning

`docs/SPEC.md` defines the overall product vision and business requirements. `docs/PILOT.md` will define the scope of the first build.

When asked to plan the pilot, use the developer-provided `docs/PILOT.md` to write `docs/PLAN.md`. Begin planning once that specification is available. Write no code during planning.

For subsequent builds, write the plan to `docs/PLAN_<NAME>.md`.

- Start with the design: the modules, what each one is for, and how they depend on each other. Check the design against `docs/CODE_STANDARD.md` and `docs/TECH_STACK.md` before writing the phases.
- Describe agent instructions by their goals, never as a list of steps.
- Split the work into phases, usually 5 or 6, each building on the last.
- Give each phase detailed success criteria that you can verify yourself: tests that pass, commands and their output, API calls and their responses, and pages to check in the browser using Playwright. Write each criterion as a checkbox.
- Identify external dependencies, risks and unresolved decisions.
- Then stop and wait until the developer asks you to implement the plan.

## Implementing

When asked to implement an approved plan, build every phase in order without stopping unnecessarily.

For each phase:

1. Build it, with tests.
2. Check every success criterion and fix whatever fails.
3. Review the phase's changes as described below and fix what the review finds.
4. Tick off verified success criteria in the active plan.
5. Update `docs/STATUS.md`.
6. Commit. The pre-commit hook runs the checks; if it fails, fix the problem and commit again.

When the last phase is done, review the entire build and fix what the review finds. Run `npm run check` and commit any remaining verified changes.

Report the results, including what the reviews found, what you changed, and any outstanding issues.

Do not mark unverified success criteria as complete.

## Reviewing

The checks show that the code works, but not that it is fit to merge. Every substantive code change gets a review before it is committed.

- The reviewer is a fresh subagent that did not write the code. Give it `docs/CODE_STANDARD.md` and the diff, and ask it to review as a strict senior engineer deciding whether to merge the PR.
- It checks every standard, particularly separation of concerns, duplicated logic, unnecessary abstractions, framework conventions, security, and agent instructions written as goals.
- Fix everything that would block the PR before committing. If you disagree with a finding, explain why in your report instead of ignoring it.
- If an independent reviewer is unavailable, perform a separate review and disclose this limitation.

## Live Verification

Automated tests remain offline and use stub models. Live verification is separate from automated checks.

When a build requires live verification:

- Follow the verification sequence defined in the active plan.
- Use synthetic applicants, résumés and recruitment data.
- Use designated test email addresses for email delivery.
- Never send emails to real applicants during verification.
- Verify external integrations using the configured development environment.
- Avoid unnecessary paid model calls and cloud resource usage.
- Preserve the existing environment configuration.
- Record actual results, costs and any unavailable verification.

An external service failure is evidence to report, not permission to repeat paid operations indefinitely or change acceptance criteria.

## Rules

- Add relevant tests with each implementation.
- Automated tests never call a real LLM; use a stub model.
- Never use the development or production database for automated tests.
- Outside a plan, commit each implementation change once it has been checked and reviewed.
- Write concise and descriptive commit messages.
- Commit only changes related to the current task.
- Never commit credentials, secrets or real applicant information.
- Never use `git commit --no-verify`.
- Never lower a threshold, turn off a rule or exclude a file to get a passing check. If a rule looks wrong, stop and ask the developer.
- Run `npm run check` before handing over an implementation.
- Keep `docs/STATUS.md` up to date.
- Never push. The developer handles pushing to the remote repository.
- Never deploy or create or delete cloud resources without explicit approval.
- Never reset a database containing real applicant data.
- Everything must work on Windows with PowerShell. Use cross-platform npm scripts.
- When asked a question about the code, explain the issue and its cause without modifying anything unless explicitly requested.
- Minor tasks that do not require architectural decisions or substantial implementation do not require a formal plan.
