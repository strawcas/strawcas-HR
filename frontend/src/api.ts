export const accessChanged = 'workspace-access-changed'

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, detail: string) {
    super(detail)
    this.status = status
  }
}

export async function request(
  path: string,
  token?: string,
  init?: RequestInit,
) {
  const headers = new Headers(init?.headers)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`/api${path}`, {
    ...init,
    headers,
    cache: 'no-store',
  })
  if (!response.ok) {
    if (token && path !== '/me' && [401, 403].includes(response.status))
      window.dispatchEvent(new Event(accessChanged))
    const body: { detail?: unknown } = await response.json().catch(() => ({}))
    throw new ApiError(
      response.status,
      typeof body.detail === 'string'
        ? body.detail
        : 'Something went wrong. Try again.',
    )
  }
  return response
}

export async function get<T>(path: string, token?: string): Promise<T> {
  return (await request(path, token)).json() as Promise<T>
}

export function mutate(
  path: string,
  method: string,
  data?: object,
  token?: string,
) {
  return request(
    path,
    token,
    data instanceof FormData
      ? { method, body: data }
      : {
          method,
          headers: { 'Content-Type': 'application/json' },
          body: data ? JSON.stringify(data) : undefined,
        },
  )
}

export function errorText(error: unknown) {
  return error instanceof Error
    ? error.message
    : 'Something went wrong. Try again.'
}
