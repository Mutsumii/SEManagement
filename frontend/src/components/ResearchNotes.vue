<script setup lang="ts">
import type { ResearchResponse } from '../types/contracts'

const props = defineProps<{ result: ResearchResponse }>()
</script>

<template>
  <div v-if="result.warnings.length" class="notice caution" role="note">
    <strong>限制与提示</strong>
    <ul>
      <li v-for="(warning, index) in result.warnings" :key="`warning-${index}`">
        {{ warning }}
      </li>
    </ul>
  </div>
  <details
    v-if="!result.recommendation && result.missing_information.length"
    class="notes-more notes-compact"
  >
    <summary>查看数据缺口（{{ result.missing_information.length }}）</summary>
    <div>
      <ul>
        <li v-for="(item, index) in result.missing_information" :key="index">
          <strong>{{ item.field }}</strong> · {{ item.reason }}
        </li>
      </ul>
    </div>
  </details>
</template>
