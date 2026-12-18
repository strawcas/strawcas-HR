# Strawcas HR — Technology Stack

## Frontend

- React — User interface
- TypeScript — Type-safe JavaScript
- Vite — Development server and build tool
- Tailwind CSS — Styling
- Lucide — Icons

## Backend

- Python — Backend and agent development
- FastAPI — REST API framework
- Pydantic — Data validation and structured outputs
- uv — Python package and virtual environment management

## Authentication

- Supabase Auth — Staff authentication, email confirmation and session management
- Google OAuth with PKCE — Staff signup and sign-in
- Email and password — Staff signup with a six-digit verification code and staff sign-in

Supabase sends signup and secure email-change messages through the configured Hostinger SMTP sender. The signup code expires after ten minutes. FastAPI enforces verified identity, organization approval, role permissions and subscription access.

Public applicants can submit applications without authentication.

## Database

- PostgreSQL — Primary relational database
- Supabase — Managed PostgreSQL hosting
- SQLAlchemy — Object-relational mapping
- Psycopg 3 — PostgreSQL driver
- Alembic — Database migrations

Database access is handled by the backend through SQLAlchemy rather than the Supabase Data API. The frontend communicates with the backend through REST APIs.

## File Storage

- Supabase Storage — Résumé and applicant document storage

Applicant documents are stored in private buckets. Document metadata and storage paths are stored in PostgreSQL. Access to documents must be authorized, with short-lived signed URLs used when necessary.

## Agentic AI

- LangChain — LLM and tool integrations
- LangGraph — Agent orchestration and durable workflows
- OpenRouter — LLM provider
- MCP — Tool and context integrations
- Langfuse — Observability, tracing and evaluations

Screening uses OpenRouter Chat Completions for résumé extraction and the LangGraph worker. Synthetic interview-question evaluation uses the OpenRouter Decisions API with a separate key. See [the screening plan](PLAN_SCREENING.md) for verified routes, provider controls and local acceptance evidence.

Use deterministic logic where reasoning and agentic capabilities are unnecessary. Use direct LLM calls with structured outputs for tasks that do not require agent orchestration.

## Organization billing

- Paddle Billing handles checkout, recurring collection, invoices and the customer portal.
- Paddle.js provides localized price previews and overlay checkout. FastAPI uses the Paddle Python SDK to verify signed notifications and HTTPX for the Paddle API. A separate worker processes durable events in PostgreSQL.

## Email Integration

- Hostinger Business Email — Email hosting
- SMTP (`smtplib`) — Outbound email delivery
- IMAP (`imaplib`) — Incoming email retrieval
- Python `email` — Email composition and parsing

Recruitment emails are sent from `recruitment@strawcas.online`.

SMTP and IMAP connections use SSL/TLS. Email credentials and server configurations are stored in environment variables.

The recruitment alias currently shares a personal mailbox. Incoming email processing must restrict access to recruitment messages before fetching bodies or attachments. Before enabling inbound processing, agree with the developer on a mailbox or routing boundary and how to handle messages that cannot be reliably identified as recruitment mail.

## AWS Infrastructure

- AWS Lambda — Backend deployment
- Amazon Bedrock AgentCore Runtime — Agent deployment
- Amazon Bedrock AgentCore Gateway — MCP tool integrations
- Amazon EventBridge Scheduler — Scheduled recruitment workflows
- AWS Secrets Manager — Production secrets management
- Amazon CloudWatch — Infrastructure monitoring and logging
- AWS IAM — Access and permissions management
- Boto3 — Python SDK for AWS services

The preferred AWS region is `us-east-1`.

## Testing

- pytest — Backend unit and integration testing
- Vitest — Frontend unit and component testing
- Playwright — End-to-end testing
- Langfuse — Agent evaluations
- SQLite — Isolated offline test database
- Docker — Disposable PostgreSQL integration test environment

Use SQLite for regular automated tests and an isolated local PostgreSQL instance for PostgreSQL-specific verification.

Automated tests use stub models and stand-ins for external services. Live integration verification and real-model evaluations are performed separately as described in `docs/PROCESS.md`.

## Code Quality

- Ruff — Python linting and formatting
- Pyright — Python static type checking
- ESLint — JavaScript and TypeScript linting
- Prettier — Frontend formatting
- TypeScript Compiler (`tsc`) — TypeScript type checking

Code quality checks, test coverage requirements and pre-commit checks follow `docs/PROCESS.md`.

## Development Tools

- VS Code — Development environment
- Codex — Coding agent
- Jupyter Notebook — Experiments and proofs of concept
- Git — Version control
- GitHub — Repository hosting
- GitHub Actions — CI/CD

## Dependency Management

- Use uv for Python dependencies.
- Use npm for frontend dependencies.
- Maintain a shared Python virtual environment at the repository root.
- Commit dependency lockfiles to version control.
- Store local credentials and sensitive configuration in `.env`.

## Technology Adoption

Introduce technologies only when required by the current build. Do not install dependencies, provision infrastructure, or implement integrations for future builds prematurely.

Additional technologies and significant changes to the technology stack require the developer's approval.
