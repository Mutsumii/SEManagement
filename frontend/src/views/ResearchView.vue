<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { ArrowDownRight, ArrowRight, ArrowUpRight, Cpu, GitCompareArrows, Lightbulb, LoaderCircle, Server, SlidersHorizontal, Sparkles } from '@lucide/vue'
import { runResearch } from '../api/research'
import ApiNotice from '../components/ApiNotice.vue'
import ResearchReport from '../components/ResearchReport.vue'
import {
  deploymentContext, latestResearch, recentConversation, researchBusy, researchError,
  finishResearchRequest, isCurrentResearchRequest, latestResultRef,
  researchElapsedSeconds, researchLastDurationSeconds,
  rememberResearchResult,
  researchFocus, researchQuery, researchResetBusy, researchTurns, showConstraints,
  startResearchRequest, updateResearchElapsed,
} from '../researchSession'
import { researchStatuses } from '../format'

const composer = ref<HTMLTextAreaElement>()
const resultArea = ref<HTMLElement>()
let elapsedTimer: ReturnType<typeof setInterval> | null = null
let elapsedTimerToken: { epoch: number; requestId: number } | null = null
const conversationExists = computed(() => Boolean(latestResearch.value))
const canSubmit = computed(() =>
  researchQuery.value.trim().length > 0 && !researchBusy.value && !researchResetBusy.value,
)
const suggestions = [
  { title: '单对象研究', detail: '研究 NVIDIA H100 的关键规格', icon: Cpu, color: 'green',
    query: '研究 NVIDIA H100 的显存容量、显存带宽与互联能力，说明各指标适用的产品版本并列出来源。' },
  { title: '多对象对比', detail: '比较 H100 与 A100 的算力参数', icon: GitCompareArrows, color: 'sand',
    query: '对比 NVIDIA H100 与 A100 的显存容量、显存带宽及互联，按统一口径整理成表格，注明来源和缺失数据。' },
  { title: '部署方案分析', detail: '评估 70B 模型的推理部署条件', icon: Server, color: 'blue',
    query: '分析在单节点 GPU 上部署 70B 模型进行推理需要考虑的指标。比较知识库中的候选方案，说明量化、显存和互联约束，以及仍需核实的信息。' },
  { title: '智能推荐', detail: '按硬约束和偏好筛选候选', icon: Lightbulb, color: 'green',
    query: '为70B大模型推理选择显存至少80GB、功耗不超过750W、优先低功耗的方案。' },
]

function useExample(query: string) {
  researchQuery.value = query
  composer.value?.focus()
}

function stopElapsedTimer(token?: { epoch: number; requestId: number }) {
  if (token && elapsedTimerToken !== token) return
  if (elapsedTimer !== null) {
    clearInterval(elapsedTimer)
    elapsedTimer = null
  }
  elapsedTimerToken = null
}

function elapsedLabel(seconds: number) {
  return seconds < 60
    ? `${seconds.toFixed(1)} 秒`
    : `${Math.floor(seconds / 60)} 分 ${(seconds % 60).toFixed(0)} 秒`
}

async function submit() {
  if (!canSubmit.value) return
  const query = researchQuery.value.trim()
  const requestToken = startResearchRequest()
  stopElapsedTimer()
  elapsedTimerToken = requestToken
  elapsedTimer = setInterval(
    () => updateResearchElapsed(requestToken),
    250,
  )
  researchError.value = null
  const focus = [...new Set(researchFocus.value.split(/[,，\n]/u).map((value) => value.trim()).filter(Boolean))]
  try {
    const result = await runResearch({
      query,
      conversation_history: recentConversation(),
      constraints: { focus, deployment_context: deploymentContext.value.trim() || null, must_include_evidence: true },
      ...(latestResultRef.value ? { previous_result_ref: latestResultRef.value } : {}),
    })
    if (!isCurrentResearchRequest(requestToken)) return
    rememberResearchResult(result)
    researchTurns.value.push(result)
    if (result.status !== 'failed') researchQuery.value = ''
    await nextTick()
    resultArea.value?.scrollIntoView({ block: 'start' })
  } catch (error) {
    if (isCurrentResearchRequest(requestToken)) researchError.value = error
  } finally {
    stopElapsedTimer(requestToken)
    finishResearchRequest(requestToken)
  }
}

onBeforeUnmount(stopElapsedTimer)
</script>

<template>
  <section v-if="!conversationExists" class="hero" aria-labelledby="research-title">
    <div class="hero-copy">
      <span class="hero-label"><span></span> AI INFRASTRUCTURE RESEARCH</span>
      <h1 id="research-title">AI 算力研究工作台</h1>
      <p>研究 GPU、计算平台与大模型部署，<br class="desktop-break" />查阅可追溯证据，比较参数与适用条件。</p>
    </div>
  </section>
  <section v-else ref="resultArea" class="research-results" aria-labelledby="research-title">
    <header class="page-heading">
      <h1 id="research-title">研究工作台</h1>
      <p>查看本轮研究记录，或继续追问。</p>
    </header>
    <div v-for="(turn, index) in researchTurns" :key="index" class="conversation-turn">
      <details v-if="index < researchTurns.length - 1" class="panel earlier-turn">
        <summary><span class="earlier-question">{{ turn.query }}</span><span class="tag">{{ researchStatuses[turn.status] }}</span></summary>
        <ResearchReport :result="turn" :turn-index="index" />
      </details>
      <template v-else>
        <div class="question"><ArrowDownRight :size="18" /><span>{{ turn.query }}</span></div>
        <ResearchReport :result="turn" :turn-index="index" />
      </template>
    </div>
  </section>

  <section class="panel task-panel" aria-labelledby="task-title">
    <div class="task-heading">
      <div class="section-icon green"><Sparkles :size="19" :stroke-width="1.8" /></div>
      <div>
        <h2 id="task-title">{{ conversationExists ? '继续追问' : '发起研究任务' }}</h2>
        <p>{{ conversationExists ? '补充比较维度，或修改模型、工作负载与部署条件。' : '输入研究对象、比较维度或部署约束。' }}</p>
      </div>
    </div>
    <form class="research-form" @submit.prevent="submit">
      <div class="composer">
        <textarea id="research-query" ref="composer" v-model="researchQuery" aria-labelledby="task-title"
          :placeholder="conversationExists ? '例如：只考虑单节点时，哪些结论会变化？' : '例如：比较 H100 和 A100 的显存、互联方式与推理部署条件…'"
          rows="3" maxlength="5000" :disabled="researchBusy"
          @keydown.ctrl.enter.prevent="submit" @keydown.meta.enter.prevent="submit"></textarea>
        <div class="composer-actions">
          <button type="button" class="button button-quiet constraint-toggle" :aria-expanded="showConstraints"
            aria-controls="research-constraints" @click="showConstraints = !showConstraints">
            <SlidersHorizontal :size="16" /> 研究约束
          </button>
          <span class="routing-hint"><Sparkles :size="15" /> 自然语言统一研究 · 模型按需推荐</span>
          <span v-if="researchQuery.length" class="character-count">{{ researchQuery.length }} / 5000</span>
          <button class="button button-primary submit-research" type="submit" :disabled="!canSubmit">
            <LoaderCircle v-if="researchBusy" class="spin" :size="17" />
            <Sparkles v-else :size="17" />
            {{ researchBusy ? '正在研究' : conversationExists ? '提交追问' : '开始研究' }}
            <ArrowRight v-if="!researchBusy" class="submit-arrow" :size="16" />
          </button>
        </div>
      </div>
      <div v-if="showConstraints" id="research-constraints" class="constraint-grid">
        <label>关注维度 <span>（逗号分隔）</span>
          <input v-model="researchFocus" placeholder="显存容量，互联方式" :disabled="researchBusy" />
        </label>
        <label>部署场景
          <input v-model="deploymentContext" placeholder="例如：单节点大模型推理" :disabled="researchBusy" />
        </label>
      </div>
      <p v-if="researchBusy" class="loading-line" role="status">
        已等待 {{ elapsedLabel(researchElapsedSeconds) }}，等待研究服务返回结果；研究计划和工具记录将在请求结束后显示。
      </p>
      <p v-else-if="researchLastDurationSeconds !== null" class="loading-line" role="status">
        上一次研究请求实际耗时 {{ elapsedLabel(researchLastDurationSeconds) }}。
      </p>
      <ApiNotice :error="researchError" />
      <button
        v-if="researchError && researchQuery.trim() && !researchBusy"
        type="button"
        class="button button-quiet retry-research"
        @click="submit"
      >
        重试本次研究
      </button>
    </form>
  </section>

  <section v-if="!conversationExists" class="suggestions" aria-labelledby="suggestions-title">
    <div class="section-title"><h2 id="suggestions-title">从示例开始</h2></div>
    <div class="suggestion-grid">
      <button type="button" v-for="suggestion in suggestions" :key="suggestion.title"
        class="suggestion-card" :disabled="researchBusy" @click="useExample(suggestion.query)">
        <span class="section-icon" :class="suggestion.color"><component :is="suggestion.icon" :size="20" :stroke-width="1.75" /></span>
        <ArrowUpRight class="suggestion-arrow" :size="18" />
        <strong>{{ suggestion.title }}</strong>
        <span class="suggestion-detail">{{ suggestion.detail }}</span>
      </button>
    </div>
  </section>
</template>
