import { useEffect } from 'react'
import {
  ArrowDown,
  ArrowRight,
  BriefcaseBusiness,
  ChevronDown,
  CircleCheck,
  ClipboardCheck,
  Columns3,
} from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import DemoForm from './DemoForm'
import {
  DEMO_ID,
  DEMO_LABEL,
  DEMO_LINK,
  FAQ_ID,
  FEATURES_ID,
  WORKFLOW_ID,
  WORKFLOW_LINK,
} from './publicPaths'

const features = [
  {
    title: 'Publish jobs',
    description:
      'Create an opening and share a public application link. Applications arrive in the workspace for that job.',
    icon: BriefcaseBusiness,
  },
  {
    title: 'Track applications',
    description:
      'Organize candidates in a pipeline with stages your team can configure. See who is waiting at each step.',
    icon: Columns3,
  },
  {
    title: 'Review with context',
    description:
      'Open private résumés, add internal notes, and follow the history of stage changes and decisions.',
    icon: ClipboardCheck,
  },
]

const steps = [
  ['Open a role', 'Set the requirements and publish the application link.'],
  [
    'Review applicants',
    'Review details and résumés as applications come in. Add referrals directly when needed.',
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
    'Résumé autofill and AI screening are optional and require applicant consent where available. AI processing of real applicant data is currently disabled pending provider privacy verification. Recruiters make the hiring decisions.',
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
        <div className="site-width grid items-center gap-9 pt-13 pb-14 sm:py-20 lg:grid-cols-[0.85fr_minmax(0,1.25fr)] lg:gap-12 lg:py-24">
          <div className="landing-hero-copy">
            <h1
              id="landing-title"
              tabIndex={-1}
              className="max-w-[12ch] text-[clamp(2.9rem,6.2vw,5.5rem)] leading-[1.04] tracking-[-0.047em]"
            >
              Recruitment, simplified.
            </h1>
            <p className="mt-6 max-w-[37ch] text-base leading-7 text-ink sm:text-lg sm:leading-8">
              Publish jobs, track applicants, and keep hiring decisions in your
              team’s hands. All in one recruitment workspace.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-x-5 gap-y-2">
              <Link
                to={DEMO_LINK}
                className="button primary landing-cta min-h-12 px-5"
              >
                {DEMO_LABEL} <ArrowRight size={18} aria-hidden />
              </Link>
              <Link
                to={WORKFLOW_LINK}
                className="site-nav-link inline-flex items-center gap-1.5"
              >
                How it works <ArrowDown size={15} aria-hidden />
              </Link>
            </div>
          </div>
          <figure className="landing-hero-art relative isolate min-w-0 overflow-hidden rounded-xl border border-[#cfc2a9] bg-ivory shadow-[0_16px_36px_#302e2a1a]">
            <img
              src="/landing/sunlit-mascot.webp"
              width={1440}
              height={810}
              fetchPriority="high"
              className="aspect-[4/3] w-full object-cover object-right sm:aspect-[8/5]"
              alt=""
            />
            <div className="absolute bottom-[6%] left-[4%] w-[74%] overflow-hidden rounded-lg border border-sand bg-surface shadow-[0_12px_28px_#302e2a35]">
              <div
                className="flex gap-1 border-b border-sand px-3 py-2 sm:gap-1.5 sm:px-4 sm:py-2.5"
                aria-hidden="true"
              >
                <span className="size-1.5 rounded-full bg-[#c2af91]" />
                <span className="size-1.5 rounded-full bg-[#c2af91]" />
                <span className="size-1.5 rounded-full bg-[#c2af91]" />
              </div>
              <img
                src="/previews/recruitment-overview.png"
                width={1540}
                height={780}
                className="block h-auto w-full"
                alt="Strawcas HR dashboard with active openings, applicant totals, and counts by stage."
              />
            </div>
          </figure>
        </div>
      </section>

      <section
        className="site-width site-section"
        aria-labelledby={FEATURES_ID}
      >
        <h2 className="site-heading" id={FEATURES_ID} tabIndex={-1}>
          A clearer view of hiring
        </h2>
        <div className="mt-7 grid gap-4 md:grid-cols-3">
          {features.map(({ title, description, icon: Icon }) => (
            <article
              key={title}
              className="landing-feature rounded-xl border border-sand bg-surface p-6"
            >
              <span className="grid size-10 place-items-center rounded-lg bg-[#f3e5bf] text-ink">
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
        <div className="site-width site-section grid gap-7 md:grid-cols-[0.65fr_1.35fr] md:gap-12">
          <div>
            <h2 className="site-heading" id={WORKFLOW_ID} tabIndex={-1}>
              How it works
            </h2>
            <p className="mt-3 max-w-[34ch] text-base leading-7">
              One workspace from the first application to the final decision.
            </p>
          </div>
          <ol className="grid gap-4 sm:grid-cols-3">
            {steps.map(([title, description]) => (
              <li key={title} className="border-t-2 border-gold pt-4">
                <h3 className="font-semibold">{title}</h3>
                <p className="mt-2 leading-6 text-ink">{description}</p>
              </li>
            ))}
          </ol>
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
            width={1212}
            height={269}
            loading="lazy"
            className="block h-auto w-full"
            alt="Recruitment pipeline with sample candidates in Applied, Screening, Interview, Offer, and Hired stages."
          />
        </figure>
      </section>

      <section
        className="border-y border-sand bg-[#f0e7d1]"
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
                'Keep final decisions with recruiters, including when optional AI assistance is available.',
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
            className="landing-scroll-art aspect-[3/2] w-full rounded-xl border border-[#cfc2a9] bg-ivory object-cover"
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
