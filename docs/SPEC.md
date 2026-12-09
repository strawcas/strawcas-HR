# Strawcas HR — Product Specification

## Overview

Strawcas HR is an agentic AI-powered Applicant Tracking System (ATS) that helps recruitment teams manage job openings, track applicants, and automate recruitment workflows.

This specification defines the overall product vision and business requirements. Each build has its own scope. The first build's scope will be defined in `docs/PILOT.md`.

## Business Problem

Recruitment teams spend significant time managing applications from different recruitment channels, reviewing résumés, coordinating interviews, and communicating with candidates.

These repetitive processes increase administrative workload, delay recruitment, and leave applicants without timely updates.

## Objective

Provide a centralized recruitment platform that streamlines applicant management and automates repetitive recruitment processes using agentic AI while maintaining human oversight.

## Target Users

- HR personnel
- Recruiters
- Hiring managers
- Recruitment agencies

## Functional Requirements

### Job Management

- Create, update, publish, and close job openings.
- Define job descriptions, qualifications, and requirements.
- Generate shareable public application links.
- Configure recruitment stages for each job opening.

### Applicant Management

- Receive applications through public application forms.
- Allow recruiters to manually create applicant profiles and upload résumés.
- Support bulk résumé uploads with AI-powered information extraction.
- Record the source of each application.
- Identify potential duplicate applicant profiles.
- Store applicant information and documents securely.
- Track application history and recruitment status.
- Search and filter applicants.

### Recruitment Pipeline

- Track applicants across recruitment stages.
- Allow recruiters to move applicants between stages.
- Support configurable recruitment stages.
- Maintain a history of application status changes.
- Trigger recruitment workflows based on application events and stage changes.

### AI Recruitment Automation

- Extract applicant information from résumés.
- Offer optional AI résumé autofill and screening with documented consent. Keep manual application submission available when AI processing is declined or unavailable.
- Assess documented qualifications against job requirements.
- Identify missing or incomplete applicant information.
- Assist recruiters with candidate screening.
- Understand and process candidate communications.
- Handle recruitment workflow exceptions.
- Request human intervention when necessary.

### Candidate Communication

- Automatically acknowledge received applications.
- Request additional information from applicants.
- Send interview invitations and reminders.
- Send follow-up emails to unresponsive applicants.
- Automatically send rejection emails following recruiter approval.
- Maintain candidate communication history.
- Allow recruiters to review and customize email templates.

### Interview Scheduling

- Check recruiter availability.
- Coordinate interview schedules with applicants.
- Manage interview appointments.
- Handle rescheduling requests and scheduling conflicts.

### Recruitment Dashboard

- Display active job openings.
- Display applicant and recruitment pipeline statistics.
- Track pending actions and approvals.
- Monitor agent activities and automated workflows.
- Display recruitment and communication history.

## Business Rules

- Final hiring and rejection decisions remain with recruiters.
- AI assessments must be supported by applicant-provided information and relevant job requirements.
- Missing information must not be fabricated.
- Applicant information must be handled securely.
- Organizations must not have unauthorized access to another organization's data.
- Automated actions must be traceable and auditable.
- Duplicate applications, communications, and actions must be prevented or appropriately handled.
- Recruiters must be able to intervene in automated workflows.

## Open Product Decisions

- Define the organization membership, roles, and permissions required for staff access, and the access rules for public applicants. Set the first build's requirements in the pilot specification.
