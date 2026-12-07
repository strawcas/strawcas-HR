import { useCallback, useEffect, useState } from 'react'
import { errorText, get } from './api'

export function useResource<T>(path: string | null, token?: string) {
  const [generation, setGeneration] = useState(0)
  const [result, setResult] = useState<{
    data?: T
    error?: string
    path: string
    token?: string
    generation: number
  }>()
  useEffect(() => {
    if (!path) return
    let current = true
    void get<T>(path, token).then(
      (data) => {
        if (current) setResult({ path, token, generation, data })
      },
      (error: unknown) => {
        if (current)
          setResult({ path, token, generation, error: errorText(error) })
      },
    )
    return () => {
      current = false
    }
  }, [path, token, generation])
  const reload = useCallback(() => setGeneration((index) => index + 1), [])
  return {
    ...(result?.path === path && result.token === token ? result : {}),
    loading: Boolean(
      path &&
      !(
        result?.path === path &&
        result.token === token &&
        result.generation === generation
      ),
    ),
    reload,
  }
}
