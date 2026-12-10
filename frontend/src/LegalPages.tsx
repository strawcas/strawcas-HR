import { useEffect, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { OWNER, PRIVACY, PRIVACY_LABEL, TERMS_LABEL } from './publicPaths'

const privacyContact = 'josephgabrielcastro@strawcas.online'

const privacySections = [
  {
    heading: 'Demo requests',
    paragraphs: [
      'When you request a demo, we collect your name, work email, company name, company size, job title, and any additional information you provide. We also record when the request was submitted and whether the email relay accepted the confirmation. We use this information to review your inquiry, confirm receipt, and follow up about the demo.',
      'Authorized project operators can review requests in Supabase. Hostinger processes the email address and confirmation message to deliver the email. The demo form uses the connection’s IP address to count requests in memory and prevent abuse.',
    ],
  },
  {
    heading: 'Staff accounts and applications',
    paragraphs: [
      'We use Supabase Auth to manage invitation-only staff accounts. The sign-in session is stored in your browser so you can stay signed in. We keep information about staff membership and record activity such as changes to staff access and applicant stages.',
      'Employers use Strawcas HR to receive applications, manage recruitment records, and record hiring decisions. The workspace stores applicant details, recruitment notes, and decision history in Supabase. Résumés are stored privately, and the backend checks staff authorization before serving them.',
    ],
  },
  {
    heading: 'Optional AI and telemetry',
    paragraphs: [
      'When available and chosen by the applicant, résumé autofill and screening use relevant résumé information through OpenRouter and its configured model provider. AI processing of real applicant data is currently disabled pending provider privacy verification. Applicants can enter their details and apply manually. An autofill session cookie, when used, expires after 30 minutes.',
      'When configured, Langfuse receives operational measurements for AI requests, such as timing, model, and token usage. Strawcas HR excludes applicant contact details and résumé text from those measurements.',
    ],
  },
  {
    heading: 'Retention and privacy requests',
    paragraphs: [
      'Demo requests remain in Supabase until the operator removes them. For questions about applicant records, contact the organization handling the recruitment process.',
    ],
  },
]

const termsSections = [
  {
    heading: 'Demo requests and workspace access',
    paragraphs: [
      'Use your own work contact details when requesting a demo. A request allows us to review your inquiry and follow up about the product. Workspace access is invitation-only and must be arranged separately.',
    ],
  },
  {
    heading: 'Acceptable use',
    paragraphs: [
      'Keep account credentials private. Use the site and workspace only for lawful purposes and only within your authorized access. Do not send spam, submit misleading information, or attempt to bypass security controls or access another organization’s data.',
      'Submit applicant information only through an appropriate job application or authorized workspace. Only provide information you are authorized to share.',
    ],
  },
  {
    heading: 'Hiring decisions',
    paragraphs: [
      'Recruiting organizations are responsible for their hiring processes, communications, and decisions. Recruiters review application materials and any available AI-generated assistance and make the final hiring or rejection decision.',
    ],
  },
]

function LegalPage({
  title,
  sections,
  children,
}: {
  title: string
  sections: typeof privacySections
  children?: ReactNode
}) {
  useEffect(() => {
    document.title = `${title} | Strawcas HR`
    return () => {
      document.title = 'Strawcas HR'
    }
  }, [title])

  return (
    <article className="site-width site-section max-w-3xl text-base leading-7">
      <h1 className="site-heading" tabIndex={-1}>
        {title}
      </h1>
      <p className="mt-4 text-taupe">Strawcas HR is operated by {OWNER}.</p>
      <p className="mt-1 text-sm text-taupe">
        Effective <time dateTime="2026-12-10">December 10, 2026</time>
      </p>
      {sections.map(({ heading, paragraphs }) => (
        <section key={heading} className="mt-8 border-t border-sand pt-6">
          <h2>{heading}</h2>
          {paragraphs.map((paragraph) => (
            <p key={paragraph} className="mt-3">
              {paragraph}
            </p>
          ))}
        </section>
      ))}
      {children}
      {title === TERMS_LABEL && (
        <p className="mt-8">
          Read the{' '}
          <Link
            className="font-semibold underline underline-offset-3"
            to={PRIVACY}
          >
            {PRIVACY_LABEL}
          </Link>{' '}
          for details on how we handle information.
        </p>
      )}
    </article>
  )
}

export function PrivacyPage() {
  return (
    <LegalPage title={PRIVACY_LABEL} sections={privacySections}>
      <p className="mt-3">
        For questions about a demo request or to ask to access, correct, or
        remove your details, email{' '}
        <a
          className="font-semibold underline underline-offset-3 wrap-anywhere"
          href={`mailto:${privacyContact}`}
        >
          {privacyContact}
        </a>
        .
      </p>
    </LegalPage>
  )
}

export function TermsPage() {
  return <LegalPage title={TERMS_LABEL} sections={termsSections} />
}
