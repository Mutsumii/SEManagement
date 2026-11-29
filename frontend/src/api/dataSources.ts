import type { DataSourceWatch, IngestionRun, KnowledgeCandidate, Entity } from '../types/contracts'
import { apiData, isMock } from './client'

export async function listDataSources(): Promise<{ items: DataSourceWatch[] }> {
  if (isMock) return { items: [] }
  return apiData('/admin/data-sources')
}

export async function saveDataSource(payload: Partial<DataSourceWatch>): Promise<DataSourceWatch> {
  if (isMock) {
    return {
      watch_id: 'mock-watch',
      name: payload.name ?? 'Mock source',
      source_type: payload.source_type ?? 'official_web_page',
      url: payload.url ?? null,
      access_mode: payload.access_mode ?? 'html',
      enabled: true,
      trust_level: 'official',
    }
  }
  return apiData('/admin/data-sources', payload)
}

export async function syncDataSource(watchId: string): Promise<IngestionRun> {
  if (isMock) throw new Error('Mock 模式不会执行真实外部同步。')
  return apiData(`/admin/data-sources/${encodeURIComponent(watchId)}/sync`, {})
}

export async function listKnowledgeCandidates(): Promise<{ items: KnowledgeCandidate[] }> {
  if (isMock) return { items: [] }
  return apiData('/admin/knowledge-candidates?status=pending')
}

export async function acceptKnowledgeCandidate(candidateId: string, reviewedBy: string): Promise<{
  candidate_id: string
  entity_id: string
  status: string
}> {
  if (isMock) throw new Error('Mock 模式不支持候选审核。')
  return apiData(`/admin/knowledge-candidates/${encodeURIComponent(candidateId)}/accept`, { reviewed_by: reviewedBy })
}

export async function rejectKnowledgeCandidate(candidateId: string, reviewedBy: string, reason: string): Promise<{
  candidate_id: string
  status: string
}> {
  if (isMock) throw new Error('Mock 模式不支持候选审核。')
  return apiData(`/admin/knowledge-candidates/${encodeURIComponent(candidateId)}/reject`, {
    reviewed_by: reviewedBy,
    reason,
  })
}

export async function publishAcceptedEntity(entityId: string, reviewedBy: string): Promise<Entity> {
  return apiData(`/admin/entities/${encodeURIComponent(entityId)}/publish`, {
    reviewed_by: reviewedBy,
    review_note: '自动同步候选已人工核验',
  })
}
