<script setup lang="ts">
import { TriangleAlert } from '@lucide/vue'
import type { ResearchResponse } from '../types/contracts'
defineProps<{ result: ResearchResponse }>()
</script>

<template>
  <section v-if="result.missing_information.length || result.warnings.length" class="notice caution">
    <TriangleAlert :size="19" />
    <div>
      <strong>信息缺口与警告</strong>
      <ul>
        <li v-for="(item, index) in result.missing_information" :key="index">
          <strong>{{ item.field }}</strong><span v-if="item.entity_id">（{{ item.entity_id }}）</span> · {{ item.reason }}
        </li>
        <li v-for="(warning, index) in result.warnings" :key="'warning-' + index">{{ warning }}</li>
      </ul>
    </div>
  </section>
</template>
