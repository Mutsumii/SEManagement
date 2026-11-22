<script setup lang="ts">
import { computed } from 'vue'
import { TriangleAlert } from '@lucide/vue'
import type { Citation, Comparison } from '../types/contracts'
import { formatValue } from '../format'
import EvidenceLinks from './EvidenceLinks.vue'

const props = defineProps<{ comparison: Comparison; citations: Citation[] }>()
const hasRows = computed(() => props.comparison.columns.length > 0 && props.comparison.rows.length > 0)
const nonComparable = computed(() => props.comparison.rows.some((row) => row.values.some((cell) => cell.status === 'not_comparable')))
</script>

<template>
  <div v-if="hasRows" class="comparison">
    <div v-if="nonComparable" class="notice caution"><TriangleAlert :size="18" />部分指标的统计口径不一致，对应单元格已标注。</div>
    <div class="table-scroll" tabindex="0" aria-label="对象比较表">
      <table>
        <thead>
          <tr><th scope="col">比较维度</th><th v-for="column in comparison.columns" :key="column.entity_id" scope="col">{{ column.name }}</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in comparison.rows" :key="row.dimension">
            <th scope="row">{{ row.display_name || row.dimension }}<small v-if="row.unit" class="row-unit">{{ row.unit }}</small></th>
            <td v-for="column in comparison.columns" :key="column.entity_id">
              <template v-for="cell in row.values.filter((item) => item.entity_id === column.entity_id)" :key="cell.entity_id">
                <strong v-if="cell.status === 'available' || cell.display_value" class="cell-value">
                  {{ cell.display_value || formatValue(cell.value) }}
                </strong>
                <span v-if="cell.status === 'missing'" class="tag caution">数据缺失</span>
                <span v-else-if="cell.status === 'not_comparable'" class="tag caution">口径不可比</span>
                <EvidenceLinks :ids="cell.evidence_ids" :citations="citations" show-empty />
              </template>
              <div v-if="!row.values.some((item) => item.entity_id === column.entity_id)" class="cell-empty">
                <span class="tag caution">数据缺失</span><small class="muted">暂无可追溯证据</small>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
  <p v-else class="muted">本次研究没有返回对象比较数据。</p>
</template>
