# Process

## Development

Use uv for Python dependencies and npm for frontend dependencies.

The pilot should establish the following commands at the repository root:

- `uv sync`: install Python dependencies.
- `npm install`: install frontend and development dependencies.
- `npm run dev`: start the local development services.
- `npm run seed`: populate the development database with synthetic data.
- `npm run check`: run the standard offline check suite.
- `npm run check:postgres`: run PostgreSQL-specific integration tests against an isolated local PostgreSQL instance.

The standard offline suite includes:

- Python: Ruff (linting and formatting), Pyright, and pytest with 80% coverage.
- TypeScript: ESLint, Prettier, tsc, and Vitest with 80% coverage.
- Playwright end-to-end tests.

`npm run check` must work without internet access, Docker or a `.env` file after dependencies and Playwright browsers are installed. Tests that need a database use SQLite. Tests use stub models and stand-ins for external services.

Local development uses Supabase PostgreSQL. PostgreSQL-specific tests use a disposable PostgreSQL instance running locally through Docker. Run these tests separately when changes affect PostgreSQL-specific behavior, database migrations or data integrity.

Automated tests must never access or modify development or production resources.

The first pilot phase establishes the testing infrastructure, root npm scripts and pre-commit hook. The hook runs formatting, linting, type checking and unit tests on every commit.

## Planning

`docs/SPEC.md` defines the overall product vision and business requirements. Each build has its own specification defining its scope.

When asked to plan the pilot, use `docs/PILOT.md` to write `docs/PLAN.md`.

For subsequent builds, use `docs/<NAME>.md` to write `docs/PLAN_<NAME>.md`.

- Start with the design: the modules, what each one is for, and how they depend on each other. Check the design against `docs/CODE_STANDARD.md` and `docs/TECH_STACK.md`.
- Ensure the design aligns with the overall product requirements in `docs/SPEC.md`.
- Describe agent instructions by their goals, never as a list of steps.
- Split the work into phases, usually 5 or 6, each building on the last.
- Give each phase detailed success criteria that you can verify yourself: tests that pass, commands and their output, API calls and their responses, and pages to check in the browser using Playwright. Write each criterion as a checkbox.
- Identify external dependencies, risks and unresolved decisions.
- Write no implementation code during planning.
- Stop and wait until the developer approves the plan and asks you to implement it.

## Implementing

When asked to implement an approved plan, build every phase in order without stopping unnecessarily.

For each phase:

1. Build it, with tests.
2. Check every success criterion and fix whatever fails.
3. Review the phase's changes as described below and fix what the review finds.
4. Tick off verified success criteria in the active plan.
5. Update `docs/STATUS.md`.
6. Commit. The pre-commit hook runs the checks; if it fails, fix the problem and commit again.

When the last phase is done, review the entire build and fix what the review finds. Run `npm run check` and any applicable PostgreSQL-specific checks. Commit any remaining verified changes.

Report the results, including what the reviews found, what you changed, and any outstanding issues.

Do not mark unverified success criteria as complete.

## Reviewing

The checks show that the code works, but not that it is fit to merge. Every substantive code change gets a review before it is committed.

- The reviewer is a fresh subagent that did not write the code. Give it `docs/CODE_STANDARD.md`, the relevant build specification and the diff. Ask it to review as a strict senior engineer deciding whether to merge the PR.
- It checks every standard, particularly separation of concerns, duplicated logic, unnecessary abstractions, framework conventions, security and agent instructions written as goals.
- It also checks whether the implementation satisfies the active specification without introducing unrequested features.
- Fix everything that would block the PR before committing. If you disagree with a finding, explain why in your report instead of ignoring it.
- If an independent reviewer is unavailable, perform a separate review and disclose this limitation.

## Live Verification

Automated tests remain offline and use stub models. Live integration verification and evaluations that call real models run separately from automated checks, when required by the active plan.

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
- Run `npm run check` and any applicable PostgreSQL-specific checks before handing over an implementation.
- Keep `docs/STATUS.md` up to date.
- Never push. The developer handles pushing to the remote repository.
- Never deploy or create or delete cloud resources without explicit approval.
- Never reset a database containing real applicant data.
- Everything must work on Windows with PowerShell. Use cross-platform npm scripts.
- When asked a question about the code, explain the issue and its cause without modifying anything unless explicitly requested.
- Minor tasks that do not require architectural decisions or substantial implementation do not require a formal plan.
