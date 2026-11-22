import { reactive } from 'vue'
import type { Dataset, Entity, Evidence, Source } from './types/contracts'

export interface ReviewEntry {
  entity: Entity
  origin: 'imported' | 'candidate' | 'revised'
  sources: Source[]
  evidence: Evidence[]
}

export const reviewEntries = reactive(new Map<string, ReviewEntry>())

export function rememberImport(dataset: Dataset, allCreated: boolean) {
  for (const entity of dataset.entities) {
    if (reviewEntries.has(entity.entity_id) && !allCreated) continue
    const evidence = dataset.evidence.filter((item) => item.entity_id === entity.entity_id)
    const sourceIds = new Set(evidence.map((item) => item.source_id))
    reviewEntries.set(entity.entity_id, {
      entity, evidence, sources: dataset.sources.filter((source) => sourceIds.has(source.source_id)),
      origin: allCreated ? 'imported' : 'candidate',
    })
  }
}
