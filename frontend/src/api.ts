export const accessChanged = 'workspace-access-changed'

export class ApiError extends Error {
  readonly status: number
  readonly fields: string[]

  constructor(status: number, detail: string, fields: string[] = []) {
    super(detail)
    this.status = status
    this.fields = fields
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
    const body: { detail?: unknown; fields?: unknown } | null = await response
      .json()
      .catch(() => null)
    const fields = Array.isArray(body?.fields)
      ? body.fields.flatMap((field: unknown) =>
          Array.isArray(field) &&
          field[0] === 'body' &&
          typeof field[1] === 'string'
            ? [field[1]]
            : [],
        )
      : []
    throw new ApiError(
      response.status,
      typeof body?.detail === 'string'
        ? body.detail
        : 'Something went wrong. Try again.',
      fields,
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
