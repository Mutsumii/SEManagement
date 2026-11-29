<script setup lang="ts">
import { ChevronDown, ClipboardList, FileText, GitCompareArrows, TriangleAlert } from '@lucide/vue'
import type { ResearchResponse } from '../types/contracts'
import { planStatuses, researchStatuses, stepStatuses, toolNames } from '../format'
import EvidenceLinks from './EvidenceLinks.vue'
import ResearchNotes from './ResearchNotes.vue'
import ComparisonTable from './ComparisonTable.vue'
import RecommendationPanel from './RecommendationPanel.vue'

defineProps<{ result: ResearchResponse; turnIndex: number }>()
</script>

<template>
  <article class="panel report">
    <header class="report-header">
      <div class="small-heading"><FileText :size="20" /><h2>研究结果</h2></div>
      <span class="tag" :class="{ success: result.status === 'completed', caution: result.status === 'partial', danger: result.status === 'failed' }">
        {{ researchStatuses[result.status] }}
      </span>
    </header>
    <p v-if="result.summary && result.status !== 'failed'" class="report-summary">{{ result.summary }}</p>
    <div v-if="result.status === 'failed'" class="notice danger" role="alert">
      <TriangleAlert :size="18" />
      <div><strong>{{ result.error.message }}</strong><p class="diagnostic">{{ result.error.code }} · {{ result.error.retryable ? '可重试' : '请检查任务或服务状态' }}</p></div>
    </div>

    <details class="process" open>
      <summary><ClipboardList :size="18" /><strong>研究过程</strong><ChevronDown class="disclosure-icon" :size="17" /></summary>
      <div class="process-content">
        <div>
          <h3>研究计划</h3>
          <p v-if="!result.plan.length" class="muted">暂无研究计划。</p>
          <ol v-else class="timeline">
            <li v-for="step in result.plan" :key="step.step_id">
              <span>{{ step.description }}</span>
              <span class="tag" :class="{ success: step.status === 'completed', danger: step.status === 'failed' }">{{ planStatuses[step.status] }}</span>
            </li>
          </ol>
        </div>
        <div>
          <h3>工具执行记录</h3>
          <p v-if="!result.steps.length" class="muted">暂无工具执行记录。</p>
          <div v-for="step in result.steps" :key="step.step_id" class="execution">
            <div class="execution-title">
              <strong>{{ toolNames[step.tool_name] }}</strong>
              <span class="tag" :class="{ success: step.status === 'succeeded', danger: step.status === 'failed' }">{{ stepStatuses[step.status] }}</span>
            </div>
            <code>{{ step.tool_name }}</code>
            <p v-if="step.input_summary">输入 · {{ step.input_summary }}</p>
            <p v-if="step.output_summary">输出 · {{ step.output_summary }}</p>
            <p v-if="step.error" class="error-text">{{ step.error.message }}（{{ step.error.code }}）</p>
            <EvidenceLinks :ids="step.evidence_ids" :citations="result.citations" />
          </div>
        </div>
      </div>
    </details>

    <template v-if="result.status !== 'failed'">
      <RecommendationPanel :result="result" />
      <section v-for="(section, index) in result.sections" :key="index" class="report-section">
        <h3>{{ section.title }}</h3><p>{{ section.content }}</p>
        <EvidenceLinks :ids="section.citation_ids" :citations="result.citations" show-empty />
      </section>
      <section v-if="result.comparison.columns.length && result.comparison.rows.length" class="report-section">
        <div class="section-title">
          <h3>对象比较</h3>
          <RouterLink class="text-link" :to="{ name: 'comparison', query: { turn: turnIndex } }"><GitCompareArrows :size="16" /> 对比与证据</RouterLink>
        </div>
        <ComparisonTable :comparison="result.comparison" :citations="result.citations" />
      </section>
      <section class="report-section">
        <div class="section-title">
          <h3>来源证据</h3>
          <RouterLink v-if="result.citations.length && !result.comparison.rows.length" class="text-link"
            :to="{ name: 'comparison', query: { turn: turnIndex } }">查看全部证据</RouterLink>
        </div>
        <EvidenceLinks :ids="result.citations.map((item) => item.evidence_id)" :citations="result.citations" show-empty />
      </section>
    </template>
    <ResearchNotes :result="result" />
  </article>
</template>
