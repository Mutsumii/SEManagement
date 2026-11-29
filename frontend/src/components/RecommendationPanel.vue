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

async function feedback(type: 'accept' | 'reject', entityId: string) {
  busy.value = entityId
  error.value = undefined
  try {
    await submitRecommendationFeedback({
      task_id: props.result.task_id,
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
      task_id: props.result.task_id,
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
        {{ recommendation.status }}
      </span>
    </div>

    <div class="recommendation-requirements">
      <div><strong>目标</strong><p>{{ recommendation.normalized_requirements.goal }}</p></div>
      <div><strong>硬约束</strong>
        <p v-if="!recommendation.normalized_requirements.hard_constraints.length" class="muted">未提供</p>
        <ul v-else><li v-for="item in recommendation.normalized_requirements.hard_constraints" :key="item.attribute_key">
          {{ item.attribute_key }} {{ item.operator }} {{ item.value }} {{ item.unit ?? '' }}
        </li></ul>
      </div>
      <div><strong>软偏好</strong>
        <p v-if="!recommendation.normalized_requirements.soft_preferences.length" class="muted">未提供</p>
        <ul v-else><li v-for="item in recommendation.normalized_requirements.soft_preferences" :key="item.attribute_key">
          {{ item.attribute_key }} · {{ item.direction }}
        </li></ul>
      </div>
      <div><strong>未知项</strong>
        <p>{{ recommendation.normalized_requirements.unknowns.join('、') || '无' }}</p>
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
          <div><strong>{{ candidate.name }}</strong><small>{{ candidate.entity_id }}</small></div>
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
