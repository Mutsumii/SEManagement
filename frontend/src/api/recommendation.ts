import type { ResearchResponse } from '../types/contracts'
import { apiData, apiRequest, isMock } from './client'

export interface FeedbackPayload {
  task_id: string
  session_id?: string
  feedback_type: 'accept' | 'reject' | 'modify_constraints' | 'other'
  selected_entity_ids?: string[]
  rejected_entity_ids?: string[]
  preference_updates?: Record<string, unknown> | null
  comment?: string | null
}

export async function submitRecommendationFeedback(payload: FeedbackPayload): Promise<{
  feedback_id: string
  stored: boolean
  preference_scope: string
}> {
  if (isMock) {
    return { feedback_id: `mock-${Date.now()}`, stored: true, preference_scope: 'session' }
  }
  return apiData('/research/feedback', payload, 10_000)
}

export async function runRecommendationRequest(
  query: string,
  recommendationContext: Record<string, unknown>,
): Promise<ResearchResponse> {
  if (isMock) return (await import('../mocks/api')).runResearch({ query })
  return apiRequest<ResearchResponse>('/recommendations/run', {
    query,
    recommendation_context: recommendationContext,
  }, 60_000)
}
