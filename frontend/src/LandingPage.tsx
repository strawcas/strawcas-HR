import { useEffect } from 'react'
import {
  Activity,
  ArrowDown,
  ArrowRight,
  ChevronDown,
  CircleCheck,
  ClipboardCheck,
  FileText,
} from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import DemoForm from './DemoForm'
import {
  DEMO_ID,
  DEMO_LABEL,
  DEMO_LINK,
  FAQ_ID,
  FEATURES_ID,
  FEATURES_LINK,
  WORKFLOW_ID,
} from './publicPaths'

const features = [
  {
    title: 'Résumé autofill',
    description:
      'Pull contact details from a PDF or DOCX résumé into the application form. Review and edit the suggestions before submitting.',
    icon: FileText,
  },
  {
    title: 'Evidence-based screening',
    description:
      'With applicant consent, compare documented qualifications against each job requirement. See the résumé excerpts behind findings and where evidence is missing.',
    icon: ClipboardCheck,
  },
  {
    title: 'Agent Activity',
    description:
      'Track which screening runs are queued, in progress, or completed. Retry eligible failures from the same view.',
    icon: Activity,
  },
]

const steps = [
  ['Open a role', 'Set the requirements and publish the application link.'],
  [
    'Review the evidence',
    'Review the application and résumé. When AI screening is enabled and the applicant opts in, review the assessment alongside them.',
  ],
  [
    'Record decisions',
    'Move candidates through the pipeline and record the hiring decisions your team makes.',
  ],
]

const questions = [
  [
    'Who is Strawcas HR for?',
    'Strawcas HR is for HR teams and recruiters who want to manage job openings, applications, and hiring decisions in one workspace.',
  ],
  [
    'Do applicants need an account?',
    'Applicants use the public link for a job and can submit their details and résumé without signing in.',
  ],
  [
    'How does AI fit into screening?',
    'Applicants can opt into résumé autofill and AI screening where available. They can also submit an application manually. AI processing of real applicant data is currently disabled pending provider privacy verification. Recruiters make all hiring and rejection decisions.',
  ],
  [
    'What happens after I request a demo?',
    'The platform owner reviews your request and can contact you at your work email about the demo. Workspace access is by invitation.',
  ],
]

export default function LandingPage() {
  const { hash, key } = useLocation()
  useEffect(() => {
    const heading = document.getElementById(hash.slice(1))
    if (heading) {
      heading.focus({ preventScroll: true })
      heading.scrollIntoView()
    }
  }, [hash, key])

  return (
    <>
      <section
        className="border-b border-sand bg-ivory"
        aria-labelledby="landing-title"
      >
        <div className="site-width grid items-center gap-8 pt-10 pb-14 sm:py-20 lg:grid-cols-[0.85fr_minmax(0,1.25fr)] lg:gap-12 lg:py-24">
          <div className="landing-hero-copy">
            <h1
              id="landing-title"
              tabIndex={-1}
              className="max-w-[15ch] text-[clamp(2.65rem,6vw,5rem)] leading-[1.04] tracking-[-0.047em]"
            >
              AI screening, backed by evidence.
            </h1>
            <p className="mt-6 max-w-[41ch] text-base leading-7 text-ink sm:text-lg sm:leading-8">
              Autofill applications from résumés, see which job requirements
              candidates can document, and decide who moves forward in one
              applicant tracking system.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-x-5 gap-y-2">
              <Link
                to={DEMO_LINK}
                className="button primary landing-cta min-h-12 px-5"
              >
                {DEMO_LABEL} <ArrowRight size={18} aria-hidden />
              </Link>
              <Link
                to={FEATURES_LINK}
                className="site-nav-link inline-flex items-center gap-1.5"
              >
                See AI features <ArrowDown size={15} aria-hidden />
              </Link>
            </div>
            <p className="mt-4 max-w-[46ch] text-sm leading-6 text-taupe">
              AI demos use sample data. AI processing for real applicants is
              disabled pending provider privacy verification.
            </p>
          </div>
          <div className="landing-hero-art min-w-0 rounded-xl border border-sand bg-honey p-3 sm:p-5 lg:p-6">
            <figure className="overflow-hidden rounded-lg border border-sand bg-surface shadow-sm">
              <figcaption className="flex items-center gap-3 border-b border-sand px-4 py-4 font-semibold sm:px-6">
                <ClipboardCheck size={20} aria-hidden />
                Example AI assessment
              </figcaption>
              <ul className="divide-y divide-sand">
                <li className="px-4 py-5 sm:px-6">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-semibold">
                      Experience writing SQL queries
                    </p>
                    <span className="rounded-md bg-forest/10 px-2 py-1 text-xs font-semibold text-forest">
                      Supported
                    </span>
                  </div>
                  <blockquote className="mt-3 border-l-2 border-gold pl-3 leading-6 text-taupe">
                    “Wrote SQL queries for monthly sales reports.”
                  </blockquote>
                </li>
                <li className="px-4 py-5 sm:px-6">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-semibold">
                      Two years of reporting experience
                    </p>
                    <span className="rounded-md bg-ivory px-2 py-1 text-xs font-semibold text-warning">
                      Insufficient evidence
                    </span>
                  </div>
                  <p className="mt-3 leading-6 text-taupe">
                    The résumé describes reporting work without specifying how
                    long it lasted.
                  </p>
                </li>
              </ul>
            </figure>
          </div>
        </div>
      </section>

      <section
        className="site-width site-section"
        aria-labelledby={FEATURES_ID}
      >
        <h2 className="site-heading" id={FEATURES_ID} tabIndex={-1}>
          AI tools for recruitment
        </h2>
        <div className="mt-7 grid gap-4 md:grid-cols-3">
          {features.map(({ title, description, icon: Icon }) => (
            <article
              key={title}
              className="landing-feature rounded-xl border border-sand bg-surface p-6"
            >
              <span className="grid size-10 place-items-center rounded-lg bg-honey text-ink">
                <Icon size={21} aria-hidden />
              </span>
              <h3 className="mt-5 text-lg font-semibold">{title}</h3>
              <p className="mt-2 leading-6 text-taupe">{description}</p>
            </article>
          ))}
        </div>
      </section>

      <section
        className="border-y border-sand bg-ivory"
        aria-labelledby={WORKFLOW_ID}
      >
        <div className="site-width site-section grid items-center gap-8 lg:grid-cols-2 lg:gap-12">
          <div>
            <h2 className="site-heading" id={WORKFLOW_ID} tabIndex={-1}>
              How it works
            </h2>
            <ol className="mt-6 grid gap-4 sm:grid-cols-3 lg:grid-cols-1 xl:grid-cols-3">
              {steps.map(([title, description]) => (
                <li key={title} className="border-t-2 border-gold pt-4">
                  <h3 className="font-semibold">{title}</h3>
                  <p className="mt-2 leading-6 text-ink">{description}</p>
                </li>
              ))}
            </ol>
          </div>
          <figure className="landing-scroll-art min-w-0 rounded-xl border border-sand bg-honey p-3 sm:p-5">
            <img
              src="/previews/recruitment-overview.png"
              width={1540}
              height={780}
              loading="lazy"
              className="block h-auto w-full rounded-lg border border-sand bg-surface shadow-sm"
              alt="Strawcas HR dashboard with active openings, applicant totals, and counts by stage."
            />
          </figure>
        </div>
      </section>

      <section
        className="site-width site-section"
        aria-labelledby="pipeline-preview"
      >
        <h2 className="site-heading" id="pipeline-preview">
          See the recruitment pipeline
        </h2>
        <p className="mt-3 max-w-2xl text-base leading-7 text-taupe">
          See which candidates are in review, moving to interview, or waiting on
          a decision.
        </p>
        <figure className="landing-scroll-art mt-6 rounded-xl border border-sand bg-ivory p-3 sm:p-5">
          <img
            src="/previews/recruitment-pipeline.png"
            width={1370}
            height={269}
            loading="lazy"
            className="block h-auto w-full"
            alt="Recruitment pipeline with sample candidates in Applied, Screening, Interview, Offer, and Hired, and an empty Rejected stage."
          />
        </figure>
      </section>

      <section
        className="border-y border-sand bg-ivory"
        aria-labelledby="recruiter-benefits"
      >
        <div className="site-width site-section grid items-center gap-7 md:grid-cols-2 md:gap-12">
          <div>
            <h2 className="site-heading max-w-[18ch]" id="recruiter-benefits">
              More time for candidate conversations
            </h2>
            <ul className="mt-6 grid gap-4 text-base leading-7">
              {[
                'Give everyone on the hiring team the same view of candidate progress.',
                'Find the application, résumé, notes, and decision history together.',
                'Keep final hiring and rejection decisions with your recruiters.',
              ].map((benefit) => (
                <li key={benefit} className="flex items-start gap-3">
                  <CircleCheck
                    size={20}
                    className="mt-1 shrink-0 text-forest"
                    aria-hidden
                  />
                  {benefit}
                </li>
              ))}
            </ul>
          </div>
          <img
            src="/landing/recruiting-team.webp"
            width={1200}
            height={800}
            loading="lazy"
            decoding="async"
            className="landing-scroll-art aspect-[3/2] w-full rounded-xl border border-sand bg-ivory object-cover"
            alt=""
          />
        </div>
      </section>

      <section
        className="site-width site-section grid gap-6 md:grid-cols-[0.72fr_1.28fr] md:gap-12"
        aria-labelledby={FAQ_ID}
      >
        <h2 className="site-heading" id={FAQ_ID} tabIndex={-1}>
          Frequently asked questions
        </h2>
        <div className="border-b border-sand">
          {questions.map(([question, answer]) => (
            <details key={question} className="group border-t border-sand">
              <summary className="flex min-h-13 cursor-pointer list-none items-center justify-between gap-4 rounded-md py-3.5 text-base font-semibold">
                {question}
                <ChevronDown
                  size={19}
                  className="shrink-0 text-taupe group-open:rotate-180 motion-safe:transition-transform"
                  aria-hidden
                />
              </summary>
              <p className="pb-4 leading-7 text-taupe">{answer}</p>
            </details>
          ))}
        </div>
      </section>

      <section
        className="border-t border-sand bg-ivory"
        aria-labelledby={DEMO_ID}
      >
        <div className="site-width site-section grid items-start gap-7 md:grid-cols-[0.75fr_1.25fr] md:gap-12">
          <div>
            <h2 className="site-heading" id={DEMO_ID} tabIndex={-1}>
              {DEMO_LABEL}
            </h2>
            <p className="mt-3 max-w-[34ch] text-base leading-7">
              Tell us a little about your team. We’ll use your work email to
              follow up about the demo.
            </p>
          </div>
          <DemoForm />
        </div>
      </section>
    </>
  )
}
