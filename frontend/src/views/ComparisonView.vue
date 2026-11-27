<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, FileText, GitCompareArrows, Search } from '@lucide/vue'
import { openEvidence } from '../evidencePanel'
import { formatDate, researchStatuses } from '../format'
import { researchTurns } from '../researchSession'
import ComparisonTable from '../components/ComparisonTable.vue'
import ResearchNotes from '../components/ResearchNotes.vue'

const route = useRoute()
const router = useRouter()
const selectedIndex = computed(() => {
  const turn = route.query.turn
  if (typeof turn === 'string' && /^\d+$/.test(turn) && researchTurns.value[Number(turn)]) return Number(turn)
  const successful = researchTurns.value.findLastIndex((item) => item.status !== 'failed')
  return successful >= 0 ? successful : researchTurns.value.length - 1
})
const result = computed(() => researchTurns.value[selectedIndex.value])

function changeTurn(event: Event) {
  const turn = (event.target as HTMLSelectElement).value
  void router.replace({ name: 'comparison', query: { turn } })
}
</script>

<template>
  <header class="page-heading">
    <h1>对比与证据</h1>
    <p>按统一维度核对研究对象，并查看结论所引用的来源。</p>
  </header>
  <div v-if="!result" class="panel empty-state">
    <span class="section-icon green"><GitCompareArrows :size="22" /></span>
    <h2>暂无研究结果</h2>
    <p>提交研究任务后，可在这里查看对象对比和引用证据。</p>
    <RouterLink class="button button-primary" :to="{ name: 'research' }"><ArrowLeft :size="16" /> 返回研究工作台</RouterLink>
  </div>
  <template v-else>
    <section class="panel view-panel">
      <div class="section-title result-title">
        <div class="small-heading"><GitCompareArrows :size="20" /><h2>对象对比</h2></div>
        <span class="tag" :class="{ success: result.status === 'completed', caution: result.status === 'partial', danger: result.status === 'failed' }">
          {{ researchStatuses[result.status] }}
        </span>
      </div>
      <label v-if="researchTurns.length > 1" class="turn-picker">研究轮次
        <select :value="selectedIndex" @change="changeTurn">
          <option v-for="(turn, index) in researchTurns" :key="index" :value="index">第 {{ index + 1 }} 轮 · {{ turn.query.slice(0, 75) }}</option>
        </select>
      </label>
      <p class="current-query">{{ result.query }}</p>
      <p v-if="result.status === 'failed'" class="notice danger">{{ result.error.message }}（{{ result.error.code }}）</p>
      <ComparisonTable v-else :comparison="result.comparison" :citations="result.citations" />
    </section>
    <section v-if="result.status !== 'failed'" class="panel view-panel evidence-section">
      <div class="section-title"><div class="small-heading"><FileText :size="20" /><h2>来源证据</h2></div><span class="muted">{{ result.citations.length }} 条引用</span></div>
      <p v-if="!result.citations.length" class="muted">暂无可追溯证据。</p>
      <div v-else class="source-grid">
        <button v-for="(citation, index) in result.citations" :key="citation.evidence_id"
          type="button" class="source-card" @click="openEvidence(citation.evidence_id, citation)">
          <span class="source-title"><span class="source-index">{{ index + 1 }}</span><strong>{{ citation.source_title }}</strong><Search :size="17" /></span>
          <span class="source-locator">{{ citation.locator }} · {{ formatDate(citation.captured_at) }}</span>
          <span class="source-quote">{{ citation.quote }}</span>
        </button>
      </div>
    </section>
    <ResearchNotes :result="result" />
  </template>
</template>
