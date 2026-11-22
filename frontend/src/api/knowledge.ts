import type { Entity, EntityFilters, EntityList, EvidenceDetail, Health } from '../types/contracts'
import { apiData, isMock } from './client'

export async function getHealth(): Promise<Health> {
  if (isMock) return (await import('../mocks/api')).getHealth()
  return apiData('/health', undefined, 5_000)
}

export async function listEntities(filters: EntityFilters): Promise<EntityList> {
  if (isMock) return (await import('../mocks/api')).listEntities(filters)
  const params = new URLSearchParams({ limit: String(filters.limit), offset: String(filters.offset) })
  if (filters.query) params.set('query', filters.query)
  if (filters.entity_type) params.set('entity_type', filters.entity_type)
  if (filters.category) params.set('category', filters.category)
  return apiData(`/knowledge/entities?${params}`)
}

export async function getEntity(id: string): Promise<Entity> {
  if (isMock) return (await import('../mocks/api')).getEntity(id)
  return apiData(`/knowledge/entities/${encodeURIComponent(id)}`)
}

export async function getEvidence(id: string): Promise<EvidenceDetail> {
  if (isMock) return (await import('../mocks/api')).getEvidence(id)
  return apiData(`/evidence/${encodeURIComponent(id)}`)
}
