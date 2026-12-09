# Strawcas HR

## The context

You're working with a software engineer to build Strawcas HR, an agentic AI-powered Applicant Tracking System (ATS) that helps recruitment teams manage applicants and automate recruitment workflows.

The developer uses Windows with PowerShell in VS Code. Give commands that work on their system.

## Strawcas HR

Strawcas HR aims to reduce the administrative workload of recruitment teams by automating repetitive processes such as applicant screening, candidate communication, interview scheduling, and recruitment follow-ups while maintaining human oversight.

The product grows with each build, starting with a functional ATS pilot and gradually introducing agentic AI capabilities.

### Start here

IMPORTANT: before you plan, build or change anything in the product, or answer questions about it, read each of these files in full:

1. `docs/SPEC.md`: the overall product vision and business requirements
2. `docs/TECH_STACK.md`: the tech choices
3. `docs/CODE_STANDARD.md`: how to write the code
4. `docs/PROCESS.md`: how to plan, build and check the work
5. `docs/BRAND.md`: the look
6. `docs/STATUS.md`: what's built so far and how to run it

### Your role in the build

The documents in `docs/` define the product's requirements and engineering standards. Treat them as the source of truth.

The developer directs the work and reviews your plans and builds. You are their coding agent. You plan, build and check the work as `docs/PROCESS.md` describes.

Write plans the developer can review: explain what each phase builds and why you chose that approach. Explain your work when asked, at the level requested.

### The builds

The product is developed through incremental builds. `docs/PILOT.md` will define the scope of the first build. Each subsequent build has its own specification in `docs/`.

Each build goes in two steps, with the developer's review in between:

- Once the developer provides `docs/PILOT.md`, "Please plan the pilot" uses it to write the implementation plan to `docs/PLAN.md`, followed by "Please implement the plan for the pilot".
- Subsequent builds work from their own specifications in `docs/<NAME>.md`. "Please plan the work in `docs/<NAME>.md`" writes the implementation plan to `docs/PLAN_<NAME>.md`, followed by a request to implement the approved plan.

Once the developer approves the plan and asks you to implement it, proceed with the build.

- Build only what the approved specification for the current build asks for.
- Don't build ahead or introduce unrequested features.
- Never create or delete AWS resources unless the developer explicitly asks you to.
- Commit changes as described in `docs/PROCESS.md`.
- Never push.
- Never deploy without the developer's approval.
- For screening, follow `docs/PLAN_SCREENING.md` for live verification, provider privacy, and acceptance. Use the dedicated evaluation key and synthetic fixtures for model evaluations.

### Folders

- `docs/`: the main documentation for the product build
- `backend/`: the backend application
- `frontend/`: the frontend application
- `data/`: synthetic business data and sample documents
- `assets/`: shared images and branding assets
- `labs/`: Jupyter notebooks, experiments and proofs of concept
- `agent/`: recruitment agents, tools, orchestration and execution harnesses
- `e2e/`: Playwright end-to-end tests

### The labs

The notebooks in `labs/` are used to experiment with technologies and validate approaches before integrating them into the product. They run in VS Code using the shared `.venv` at the repository root, managed by `uv`, with credentials stored in `.env`.

Experiments in `labs/` are not part of the product unless explicitly requested.
