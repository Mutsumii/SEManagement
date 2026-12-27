import type { ResearchRequest, ResearchResponse } from '../types/contracts'
import { ApiError, apiData, apiRequest, isMock } from './client'

export async function runResearch(request: ResearchRequest): Promise<ResearchResponse> {
  if (isMock) return (await import('../mocks/api')).runResearch(request)
  const response = await apiRequest<ResearchResponse>('/research/run', request, 190_000)
  if (!['completed', 'partial', 'failed'].includes(response.status) || !Array.isArray(response.steps)) {
    throw new ApiError('研究结果格式与接口契约不符。')
  }
  return response
}

export async function resetResearchSession(): Promise<void> {
  if (isMock) return
  await apiData<{ reset: boolean }>('/research/session/reset', {}, 10_000)
}
