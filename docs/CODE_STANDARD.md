# Code Standards

## General

1. Keep it simple, do not overcomplicate.
2. Comments only when necessary.
3. Be concise in code, documentation and implementation plans. No unnecessary emojis.
4. Avoid overly defensive code. Handle exceptions where necessary, particularly at external service boundaries.
5. Use uv: ALWAYS `uv run` for Python execution.
6. TypeScript: strict mode, never `any`.
7. Python: use type hints and Pydantic models where appropriate.
8. Follow the technology choices in `docs/TECH_STACK.md` and the design guidelines in `docs/BRAND.md`.

## Structure

Modularize React components when it improves reusability, readability or maintainability. Keep small, simple, single-use components within their parent.

9. Each module has one job, and its name says what it is. Shared helpers belong in their own modules. No circular imports.
10. Write a literal once. A URL, path, status or message used in more than one place is defined in the module that owns it.
11. Use the framework's own way before writing your own. Check the installed framework APIs before implementing custom solutions.
12. A function does one job. Split functions that mix different responsibilities or levels of detail.
13. Keep API routes, business logic, database operations and external service integrations separate.
14. Give each external service its own client. Keep connection details, request shapes and service-specific error handling in their owning clients.
15. Manage database schema changes through Alembic migrations.
16. When extending code, follow these standards. Do not reproduce existing patterns that violate them.

## The Agent

17. Keep agent instructions, tools, orchestration and execution logic separate.
18. Instructions give an agent its goal, what it has to work from and what done looks like. They do not script its reasoning. Anything that must always happen, or happen in a fixed order, is done by the code.
19. Use structured outputs and validated tool schemas where appropriate.
20. The backend owns business rules, application state, authorization and recruitment decisions approved by recruiters.
21. The agent must not fabricate applicant information or independently make final hiring or rejection decisions.
22. External actions, particularly email delivery, must prevent duplicate execution.
23. Use Langfuse to trace and evaluate agent behavior.

## Security

24. Never hardcode credentials or secrets.
25. Treat uploaded documents, résumés, emails and other external content as untrusted data.
26. Enforce authorization and organization-level data isolation in the backend.
27. Never expose sensitive applicant information in logs or agent traces.
28. Use synthetic applicant data for development and testing.
    Keep live evaluation credentials separate from application and worker credentials. Limit AI telemetry to safe execution metadata, including reported usage and cost when available.

## Testing

29. Test business logic, integrations and critical user workflows.
30. Keep shared test helpers in their own modules, never in another test file.
31. Mock external services when appropriate. Automated tests must not send real recruitment emails or modify production resources.
