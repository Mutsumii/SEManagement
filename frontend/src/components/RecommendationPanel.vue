<script setup lang="ts">
import { computed, ref } from 'vue'
import { Check, CircleHelp, ListFilter, ThumbsDown, ThumbsUp } from '@lucide/vue'
import { submitRecommendationFeedback } from '../api/recommendation'
import { recommendationSessionId } from '../researchSession'
import type { ResearchResponse } from '../types/contracts'
import ApiNotice from './ApiNotice.vue'
import EvidenceLinks from './EvidenceLinks.vue'

const props = defineProps<{ result: ResearchResponse }>()
const busy = ref('')
const message = ref('')
const error = ref<unknown>()
const recommendation = computed(() => props.result.recommendation)
const feedbackTaskId = computed(() =>
  recommendation.value?.recommendation_task_id ?? props.result.task_id,
)
const attributeNames: Record<string, string> = {
  memory_capacity_gb: '显存容量',
  power_consumption_w: '功耗',
  memory_bandwidth_tb_s: '显存带宽',
  interconnect: '互联技术',
  compute_precision: '计算精度',
  software_ecosystem: '软件生态',
  price_usd: '价格',
}
const operatorNames: Record<string, string> = {
  eq: '等于', ne: '不等于', gt: '高于', gte: '不低于',
  lt: '低于', lte: '不超过', in: '属于', contains: '包含',
}
const unknownNames: Record<string, string> = {
  workload: '工作负载',
  model_scale: '模型规模或参数量',
  deployment_environment: '部署环境',
  budget_range: '预算范围',
}
const statusNames: Record<string, string> = {
  ranked: '已完成推荐',
  needs_clarification: '需要补充条件',
  no_match: '没有符合条件的方案',
  insufficient_data: '数据不足',
  partial: '部分完成',
}

function attributeName(key: string): string {
  return attributeNames[key] ?? key
}

function constraintText(item: {
  attribute_key: string
  operator: string
  value: unknown
  unit?: string | null
}): string {
  const unit = item.unit ? ` ${item.unit}` : ''
  return `${attributeName(item.attribute_key)}${operatorNames[item.operator] ?? item.operator} ${item.value}${unit}`
}

function preferenceText(item: { attribute_key: string; direction: string }): string {
  const direction = item.direction === 'maximize'
    ? '越高越好'
    : item.direction === 'minimize'
      ? '越低越好'
      : item.direction
  return `优先${direction === '越低越好' ? '低' : direction === '越高越好' ? '高' : ''}${attributeName(item.attribute_key)}`
}

function hasTie(rank: number | null): boolean {
  if (rank == null || !recommendation.value) return false
  return recommendation.value.candidates.filter((item) => item.rank === rank).length > 1
}

async function feedback(type: 'accept' | 'reject', entityId: string) {
  busy.value = entityId
  error.value = undefined
  try {
    await submitRecommendationFeedback({
      task_id: feedbackTaskId.value,
      session_id: recommendationSessionId.value,
      feedback_type: type,
      selected_entity_ids: type === 'accept' ? [entityId] : [],
      rejected_entity_ids: type === 'reject' ? [entityId] : [],
      comment: type === 'accept' ? '用户接受该候选' : '用户拒绝该候选',
    })
    message.value = type === 'accept' ? '已记录接受反馈' : '已记录拒绝反馈'
  } catch (cause) {
    error.value = cause
  } finally {
    busy.value = ''
  }
}

async function updatePreference(attributeKey: 'memory_capacity_gb' | 'power_consumption_w') {
  busy.value = `preference-${attributeKey}`
  error.value = undefined
  try {
    await submitRecommendationFeedback({
      task_id: feedbackTaskId.value,
      session_id: recommendationSessionId.value,
      feedback_type: 'modify_constraints',
      preference_updates: {
        soft_preferences: [{
          attribute_key: attributeKey,
          direction: attributeKey === 'memory_capacity_gb' ? 'maximize' : 'minimize',
          importance: 5,
          unit: attributeKey === 'memory_capacity_gb' ? 'GB' : 'W',
        }],
      },
      comment: '用户明确调整会话偏好',
    })
    message.value = '会话偏好已更新，下一轮推荐会应用该偏好。'
  } catch (cause) {
    error.value = cause
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <section v-if="recommendation" class="panel recommendation-panel" aria-labelledby="recommendation-title">
    <div class="section-title">
      <div class="small-heading"><ListFilter :size="19" /><h2 id="recommendation-title">智能推荐</h2></div>
      <span class="tag" :class="recommendation.status === 'ranked' ? 'success' : 'caution'">
        {{ statusNames[recommendation.status] ?? recommendation.status }}
      </span>
    </div>

    <div class="recommendation-requirements">
      <div><strong>目标</strong><p>{{ recommendation.normalized_requirements.goal }}</p></div>
      <div><strong>硬约束</strong>
        <p v-if="!recommendation.normalized_requirements.hard_constraints.length" class="muted">未提供</p>
        <ul v-else><li v-for="item in recommendation.normalized_requirements.hard_constraints" :key="item.attribute_key">
          {{ constraintText(item) }}
        </li></ul>
      </div>
      <div><strong>软偏好</strong>
        <p v-if="!recommendation.normalized_requirements.soft_preferences.length" class="muted">未提供</p>
        <ul v-else><li v-for="item in recommendation.normalized_requirements.soft_preferences" :key="item.attribute_key">
          {{ preferenceText(item) }}
        </li></ul>
      </div>
      <div><strong>未知项</strong>
        <p>{{ recommendation.normalized_requirements.unknowns.map((item) => unknownNames[item] ?? item).join('、') || '无' }}</p>
      </div>
    </div>

    <div v-if="result.interaction?.questions.length" class="notice caution">
      <CircleHelp :size="18" />
      <div><strong>需要补充条件</strong>
        <ul><li v-for="question in result.interaction.questions" :key="question.question_id">
          {{ question.question }}<small class="muted"> · {{ question.reason }}</small>
        </li></ul>
      </div>
    </div>

    <div v-if="recommendation.candidates.length" class="recommendation-list">
      <article v-for="candidate in recommendation.candidates" :key="candidate.entity_id" class="recommendation-card">
        <header>
          <span class="rank-badge">{{ candidate.rank }}</span>
          <div><strong>{{ candidate.name }}</strong><small v-if="hasTie(candidate.rank)">并列推荐</small></div>
          <span class="tag success">硬约束通过</span>
        </header>
        <p>{{ candidate.reason }}</p>
        <div class="button-group">
          <button type="button" class="button button-secondary" :disabled="Boolean(busy)" @click="feedback('accept', candidate.entity_id)">
            <ThumbsUp :size="15" /> 接受
          </button>
          <button type="button" class="button button-quiet" :disabled="Boolean(busy)" @click="feedback('reject', candidate.entity_id)">
            <ThumbsDown :size="15" /> 拒绝
          </button>
        </div>
        <EvidenceLinks :ids="candidate.evidence_ids" :citations="result.citations" show-empty />
      </article>
    </div>
    <p v-else class="muted">{{ recommendation.explanation }}</p>
    <div class="button-group">
      <button type="button" class="button button-quiet" :disabled="Boolean(busy)" @click="updatePreference('memory_capacity_gb')">
        更重视显存
      </button>
      <button type="button" class="button button-quiet" :disabled="Boolean(busy)" @click="updatePreference('power_consumption_w')">
        更重视低功耗
      </button>
    </div>
    <p v-if="message" class="notice success"><Check :size="17" />{{ message }}</p>
    <ApiNotice :error="error" />
  </section>
</template>
