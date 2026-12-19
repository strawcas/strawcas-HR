import { ArrowUpRight } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import {
  DEMO_LABEL,
  DEMO_LINK,
  FAQ_LINK,
  FEATURES_LINK,
  HOME,
  OWNER,
  PRIVACY,
  PRIVACY_LABEL,
  TERMS,
  TERMS_LABEL,
  WORKFLOW_LINK,
} from './publicPaths'
import { Brand } from './ui'

export default function PublicLayout() {
  const { pathname, hash } = useLocation()
  const content = useRef<HTMLElement>(null)
  const previousPath = useRef(pathname)
  useEffect(() => {
    const changed = previousPath.current !== pathname
    previousPath.current = pathname
    if (changed && !hash) {
      window.scrollTo(0, 0)
      content.current?.querySelector('h1')?.focus({ preventScroll: true })
    }
  }, [pathname, hash])

  return (
    <div className="min-h-screen bg-surface">
      <a className="skip-link" href="#public-content">
        Skip to content
      </a>
      <header className="border-b border-sand bg-surface">
        <div className="site-width flex flex-col items-center gap-x-4 gap-y-2 py-3.5 md:flex-row md:flex-wrap md:justify-between">
          <Link to={HOME} className="rounded-lg">
            <Brand />
          </Link>
          <nav
            aria-label="Public navigation"
            className="flex flex-wrap items-center justify-center gap-x-4 md:ml-auto lg:gap-x-7"
          >
            <Link className="site-nav-link" to={FEATURES_LINK}>
              AI features
            </Link>
            <Link className="site-nav-link" to={WORKFLOW_LINK}>
              How it works
            </Link>
            <Link className="site-nav-link" to="/pricing">
              Pricing
            </Link>
            <Link className="site-nav-link" to={FAQ_LINK}>
              FAQ
            </Link>
            <Link className="site-nav-link" to="/sign-in">
              Sign in
            </Link>
          </nav>
          <Link className="button primary hidden md:inline-flex" to={DEMO_LINK}>
            {DEMO_LABEL} <ArrowUpRight size={16} aria-hidden />
          </Link>
        </div>
      </header>
      <main id="public-content" ref={content} tabIndex={-1}>
        <Outlet />
      </main>
      <footer className="border-t border-sand bg-surface">
        <div className="site-width flex flex-col items-center gap-4 py-7 text-center lg:flex-row lg:flex-wrap lg:justify-between">
          <Link to={HOME} className="rounded-lg">
            <Brand />
          </Link>
          <nav
            aria-label="Legal"
            className="flex flex-wrap items-center justify-center gap-x-5"
          >
            <Link className="site-nav-link" to={PRIVACY}>
              {PRIVACY_LABEL}
            </Link>
            <Link className="site-nav-link" to={TERMS}>
              {TERMS_LABEL}
            </Link>
          </nav>
          <p className="text-sm text-taupe">
            © {new Date().getFullYear()} {OWNER}. All rights reserved.
          </p>
        </div>
      </footer>
    </div>
  )
}
