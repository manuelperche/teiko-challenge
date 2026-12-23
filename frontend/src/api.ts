import type { CleanSample, RejectedRow } from './types'

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(path)
  const data = (await response.json().catch(() => null)) as
    | T
    | { detail?: string }
    | null

  if (!response.ok) {
    const detail =
      data && typeof data === 'object' && 'detail' in data && data.detail
        ? String(data.detail)
        : 'Request failed.'
    throw new ApiError(detail, response.status)
  }

  return data as T
}

export function fetchSamples(): Promise<CleanSample[]> {
  return getJson<CleanSample[]>('/api/samples')
}

export function fetchRejections(): Promise<RejectedRow[]> {
  return getJson<RejectedRow[]>('/api/rejections')
}
