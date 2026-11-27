<script setup lang="ts">
import { FileText } from '@lucide/vue'
import type { Citation } from '../types/contracts'
import { openEvidence } from '../evidencePanel'

withDefaults(defineProps<{ ids: string[]; citations?: Citation[]; showEmpty?: boolean }>(), {
  citations: () => [],
  showEmpty: false,
})
</script>

<template>
  <span v-if="ids.length" class="evidence-links">
    <button v-for="(id, index) in ids" :key="id" type="button" class="citation-button"
      :title="id" :aria-label="'查看证据 ' + id"
      @click="openEvidence(id, citations.find((citation) => citation.evidence_id === id))">
      <FileText :size="13" />{{ citations.findIndex((citation) => citation.evidence_id === id) >= 0
        ? citations.findIndex((citation) => citation.evidence_id === id) + 1 : index + 1 }}
    </button>
  </span>
  <small v-else-if="showEmpty" class="muted">暂无可追溯证据</small>
</template>
