import type { ErrorEnvelope, SuccessEnvelope } from '../types/contracts'

export const apiBase = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')
export const isMock = import.meta.env.MODE === 'mock' || import.meta.env.VITE_API_MODE === 'mock'

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code?: string,
    readonly details: Record<string, unknown>[] = [],
    readonly requestId?: string,
  ) {
    super(message)
  }
}

export async function apiRequest<T>(path: string, body?: unknown, timeoutMs = 20_000): Promise<T> {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), timeoutMs)
  try {
    const response = await fetch(`${apiBase}/api/v1${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers: body === undefined ? { Accept: 'application/json' } : {
        Accept: 'application/json',
        'Content-Type': 'application/json',
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    })
    const payload: T | ErrorEnvelope | null = await response.json().catch(() => null)
    if (controller.signal.aborted) throw new ApiError('请求超时，请稍后重试。', 'TIMEOUT')
    if (payload && typeof payload === 'object' && 'ok' in payload && payload.ok === false) {
      throw new ApiError(payload.error.message, payload.error.code, payload.error.details, payload.request_id)
    }
    if (!response.ok) throw new ApiError(`接口请求失败（HTTP ${response.status}）。请检查后端服务。`)
    if (!payload || typeof payload !== 'object') throw new ApiError('接口返回了无法解析的数据。')
    return payload as T
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (controller.signal.aborted) throw new ApiError('请求超时，请稍后重试。', 'TIMEOUT')
    throw new ApiError('无法连接后端服务，请检查 API 地址和服务状态。', 'NETWORK_ERROR')
  } finally {
    clearTimeout(timeout)
  }
}

export async function apiData<T>(path: string, body?: unknown, timeoutMs?: number): Promise<T> {
  const response = await apiRequest<SuccessEnvelope<T>>(path, body, timeoutMs)
  if (response.ok !== true || !('data' in response)) throw new ApiError('接口返回的数据格式与契约不符。')
  return response.data
}
