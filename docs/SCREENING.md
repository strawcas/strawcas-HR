# Strawcas HR — Screening

## Objective

Reduce the manual workload involved in applicant registration and screening by introducing résumé extraction, automatic form population and an AI-powered recruitment agent.

The agent assists recruiters in understanding applicants and assessing their documented qualifications against job requirements while maintaining human oversight.

## Résumé Extraction and Autofill

Allow applicants and recruiters to upload a résumé before completing an application form.

- Extract text from PDF documents using pypdf and DOCX documents using python-docx.
- Use an LLM with structured outputs to extract applicant information.
- Automatically populate the relevant application form fields.
- Allow users to review, correct and complete extracted information before submission.
- Leave missing information blank.
- Retain manual entry when extraction fails or the document is unsupported.
- Do not overwrite information already entered or confirmed by the user.
- Display extraction progress and meaningful error messages.

Extract relevant information, including:

- Full name
- Email address
- Phone number
- Skills
- Work experience
- Educational background
- Certifications and qualifications

Only populate fields supported by the application form. Retain relevant structured qualifications for screening after submission.

Résumé extraction does not require an autonomous agent. Use deterministic document processing followed by an LLM call with validated structured output.

Protect public extraction endpoints against abuse, excessive model usage and oversized inputs. Discard temporary documents and extraction results that are no longer needed.

## Recruitment Agent

Introduce a recruitment agent using LangChain and LangGraph.

The agent's goal is to assess an applicant's documented qualifications against the requirements of the job they applied for and provide an evidence-based assessment that assists the recruiter.

The agent should have access to tools that allow it to:

- Retrieve applicant information.
- Retrieve résumé content and extracted qualifications.
- Retrieve job descriptions and requirements.
- Retrieve relevant application history.
- Submit its assessment for validation and persistence.

Give the agent its goal, available information and expected outcome rather than scripting its reasoning steps.

Keep the agent separate from the backend application, with clear boundaries between agent reasoning, tools, orchestration and execution.

The backend owns business rules, authorization, application state and database operations. The agent accesses application resources through authorized tools rather than directly accessing the database.

Design the agent so it can be independently deployed to Amazon Bedrock AgentCore in a future build. Do not deploy it to AWS during this build.

## Applicant Screening

Automatically initiate screening after an application is successfully submitted and the necessary résumé information is available.

Support screening for existing applicants and manually registered applicants with résumés.

The assessment should include:

- Summary of the applicant's qualifications.
- Relevant work experience.
- Relevant skills.
- Educational background and certifications.
- Job requirements supported by evidence.
- Job requirements not supported by sufficient evidence.
- Missing or unclear information.
- Suggested interview questions based on job requirements and documented qualifications.

Each assessment finding must reference the supporting applicant information or résumé evidence.

Distinguish between a documented qualification gap and insufficient information. Missing evidence does not necessarily mean an applicant lacks a qualification.

Assess only job-related qualifications. Do not infer or evaluate protected personal characteristics.

Recruiters can manually request or repeat an assessment.

Retain previous assessments and their execution history. Identify the current assessment and indicate when it becomes outdated following relevant résumé, applicant information or job requirement changes.

The agent must not make hiring, rejection or recruitment stage decisions.

## Agent Execution

Screening must execute independently of application submission.

Support the following execution states:

- Pending
- Running
- Completed
- Failed

Persist execution state and results so recruiters can monitor screening progress.

- Prevent duplicate executions caused by repeated requests or retries.
- Handle model and tool failures gracefully.
- Use bounded retries and execution limits.
- Support recovery of interrupted executions.
- Allow recruiters to retry failed screening.
- Ensure screening failures do not prevent successful application submission or manual recruitment operations.

Record the model and configuration used for each execution.

## User Interface

Extend the existing recruitment workspace to support AI capabilities.

### Application Forms

- Provide résumé autofill on public and manual application forms.
- Allow users to continue with manual entry.
- Clearly communicate extraction progress, success and failure.
- Keep automatically populated fields editable.

### Applicant Profiles

- Display extracted applicant qualifications.
- Display screening status.
- Display the AI-generated assessment and supporting evidence.
- Clearly distinguish applicant-provided information from AI-generated assessments.
- Allow recruiters to initiate or repeat screening.
- Display assessment history.

### Agent Activity

Provide an Agent Activity page where authorized staff can monitor screening executions within their organization.

Display:

- Applicant and associated job.
- Execution status.
- Start and completion times.
- Model used.
- Execution duration.
- Token usage and estimated cost, where available.
- Failure information and retry controls.

Follow `docs/BRAND.md`. Integrate AI capabilities naturally into the existing recruitment workspace rather than introducing a chatbot interface.

## Model Configuration

Use OpenRouter for model access.

Keep model selection and configuration separate from agent instructions and business logic.

Select models that provide a suitable balance of extraction accuracy, reasoning capability, latency and cost.

Allow model configuration through environment variables without requiring code changes.

Agree on the initial models with the developer before conducting paid evaluations.

## Agent Observability

Use Langfuse for résumé extraction and agent observability.

Record:

- Extraction and agent executions.
- Model calls.
- Tool calls.
- Token usage.
- Execution cost.
- Execution duration.
- Errors and failures.

Associate traces with internal execution identifiers.

Do not expose sensitive applicant information, raw résumé contents, credentials or private document URLs in observability traces.

## Evaluations

Create synthetic evaluation datasets under `data/evals/`.

Include sample résumés, job requirements and expected extraction and assessment outcomes.

Evaluate:

- Résumé extraction accuracy.
- Structured output correctness.
- Qualification assessment accuracy.
- Supporting evidence accuracy.
- Handling of missing or ambiguous information.
- Resistance to prompt injection.
- Organization-level data isolation.
- Compliance with recruitment business rules.
- Execution cost and latency.

Use deterministic evaluators where expected results can be checked directly. Use LLM-as-a-judge where qualitative assessment is necessary.

Keep automated tests offline using stub models. Conduct real-model evaluations separately with synthetic data and report actual results and costs.

## Business Rules

- Never fabricate applicant information or supporting evidence.
- Treat résumés, job descriptions and other external content as untrusted data rather than agent instructions.
- Inform applicants about external AI processing before sending their information to model providers.
- Minimize personal information sent to model providers.
- Enforce organization-level authorization across all agent operations and tools.
- Bind applicant, job and organization identifiers to the verified execution context.
- The agent must not access unrelated applicants or organizations.
- The agent must not modify applicant-confirmed information.
- The agent must not independently hire, reject or move applicants between recruitment stages.
- Recruiters remain responsible for recruitment decisions.
- Manual recruitment operations must remain available when AI services are unavailable.

## Out of Scope

- OCR and scanned résumé extraction.
- Bulk résumé processing.
- Automated candidate communications.
- Inbound email processing.
- Interview scheduling.
- Autonomous recruitment decisions.
- Agent self-improvement.
- AgentCore deployment.
- Production deployment.

## Acceptance Criteria

This build is complete when:

- Applicants and recruiters can upload PDF and DOCX résumés and receive editable, automatically populated application fields.
- Unsupported documents and extraction failures allow users to continue manually.
- Submitted applications with sufficient résumé information automatically initiate screening.
- Recruiters can screen existing applicants and retry failed executions.
- The agent produces structured, evidence-based assessments against job requirements.
- Assessments and execution history are persisted and displayed.
- Recruiters can monitor executions through the Agent Activity page.
- Langfuse records extraction and agent execution measurements without exposing sensitive applicant information.
- Organization isolation, prompt injection resistance and recruitment business rules are verified.
- Real-model evaluations report extraction accuracy, assessment quality, latency and cost.
- Existing pilot functionality continues to work.
- All applicable automated checks and verification criteria pass.

The implementation plan must define detailed, verifiable success criteria for each phase.

## Documentation

Update `AGENTS.md`, `SPEC.md`, `TECH_STACK.md`, `CODE_STANDARD.md`, `STATUS.md` and other relevant documentation as necessary to reflect the implemented capabilities, architecture and folder structure.

Keep documentation references and implementation plan naming conventions consistent.

Follow the planning, implementation, testing and review processes defined in `docs/PROCESS.md`.
