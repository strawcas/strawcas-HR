import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { useEffect, useState } from 'react'
import { get } from './api'

export const authCallback = '/auth/callback'

export function useAuth() {
  const [client, setClient] = useState<SupabaseClient>()
  const [session, setSession] = useState<Session | null>()
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    let unsubscribe: (() => void) | undefined
    function unavailable() {
      if (active) {
        setError('Staff authentication is unavailable.')
        setSession(null)
      }
    }
    void get<{ url: string; key: string }>('/auth/config')
      .then(async ({ url, key }) => {
        if (!active) return
        if (!url || !key) {
          unavailable()
          return
        }
        const { createClient } = await import('@supabase/supabase-js')
        if (!active) return
        const configured = createClient(url, key, {
          auth: { flowType: 'pkce' },
        })
        const callback = window.location.pathname === authCallback
        if (callback) {
          const result = await configured.auth.initialize()
          const params = new URLSearchParams(window.location.search)
          const fragment = new URLSearchParams(window.location.hash.slice(1))
          if (
            result.error ||
            params.has('code') ||
            params.has('error') ||
            fragment.has('error')
          ) {
            if (active)
              setError(
                'This sign-in or confirmation link could not be completed.',
              )
          }
          if (active)
            window.history.replaceState(window.history.state, '', authCallback)
        }
        if (!active) return
        const { data } = configured.auth.onAuthStateChange((_event, value) => {
          if (active) setSession(value)
        })
        unsubscribe = () => data.subscription.unsubscribe()
        setClient(configured)
      })
      .catch(unavailable)
    return () => {
      active = false
      unsubscribe?.()
    }
  }, [])
  return { client, session, error }
}
