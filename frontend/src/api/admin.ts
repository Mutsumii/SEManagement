import type { Dataset, Entity, ImportPreview, ImportResult } from '../types/contracts'
import { apiData, isMock } from './client'

export async function previewImport(dataset: Dataset): Promise<ImportPreview> {
  if (isMock) return (await import('../mocks/api')).previewImport(dataset)
  return apiData('/admin/import/preview', { dataset }, 60_000)
}

export async function commitImport(preview_id: string, confirmed_by: string): Promise<ImportResult> {
  if (isMock) return (await import('../mocks/api')).commitImport(preview_id)
  return apiData('/admin/import/commit', { preview_id, confirmed_by }, 60_000)
}

export async function publishEntity(id: string, reviewed_by: string, review_note: string): Promise<Entity> {
  if (isMock) return (await import('../mocks/api')).publishEntity(id)
  return apiData(`/admin/entities/${encodeURIComponent(id)}/publish`, { reviewed_by, review_note })
}

export async function reviseEntity(id: string, revised_by: string, reason: string, entity: Entity): Promise<Entity> {
  if (isMock) return (await import('../mocks/api')).reviseEntity(id, entity)
  return apiData(`/admin/entities/${encodeURIComponent(id)}/revise`, { revised_by, reason, entity })
}
