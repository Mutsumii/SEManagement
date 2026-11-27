import { shallowRef } from 'vue'
import type { Citation } from './types/contracts'

export const evidenceSelection = shallowRef<{ id: string; citation?: Citation } | null>(null)

export function openEvidence(id: string, citation?: Citation) {
  evidenceSelection.value = { id, citation }
}
