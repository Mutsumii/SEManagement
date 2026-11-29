<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Check, CloudDownload, DatabaseZap, LoaderCircle, Plus } from '@lucide/vue'
import {
  acceptKnowledgeCandidate,
  listDataSources,
  listKnowledgeCandidates,
  publishAcceptedEntity,
  rejectKnowledgeCandidate,
  saveDataSource,
  syncDataSource,
} from '../api/dataSources'
import type { DataSourceWatch, IngestionRun, KnowledgeCandidate } from '../types/contracts'
import ApiNotice from './ApiNotice.vue'

const emit = defineEmits<{ published: [] }>()
const sources = ref<DataSourceWatch[]>([])
const candidates = ref<KnowledgeCandidate[]>([])
const latestRun = ref<IngestionRun>()
const acceptedEntityId = ref('')
const busy = ref('')
const error = ref<unknown>()
const message = ref('')
const reviewer = ref('演示审核员')
const form = ref({
  name: 'NVIDIA Dynamo Documentation',
  url: 'https://docs.nvidia.com/dynamo/latest/',
  source_type: 'official_web_page' as const,
  access_mode: 'html' as const,
  candidate_entity_type: 'technology' as const,
  candidate_category: '大模型推理框架',
  entity_name_override: 'NVIDIA Dynamo',
  enabled: true,
  trust_level: 'official',
})

async function refresh() {
  try {
    const [sourceResult, candidateResult] = await Promise.all([
      listDataSources(),
      listKnowledgeCandidates(),
    ])
    sources.value = sourceResult.items
    candidates.value = candidateResult.items
  } catch (cause) {
    error.value = cause
  }
}

async function registerAndSync() {
  busy.value = 'register'
  error.value = undefined
  message.value = ''
  try {
    const source = await saveDataSource(form.value)
    busy.value = 'sync'
    latestRun.value = await syncDataSource(source.watch_id)
    message.value = latestRun.value.status === 'completed'
      ? `同步完成：获取 ${latestRun.value.fetched_count}，变化 ${latestRun.value.changed_count}，候选 ${latestRun.value.candidate_count}`
      : `同步结果：${latestRun.value.status} · ${latestRun.value.summary ?? ''}`
    await refresh()
  } catch (cause) {
    error.value = cause
  } finally {
    busy.value = ''
  }
}

async function syncExisting(source: DataSourceWatch) {
  busy.value = `sync-${source.watch_id}`
  error.value = undefined
  try {
    latestRun.value = await syncDataSource(source.watch_id)
    message.value = latestRun.value.status === 'completed'
      ? `同步完成：变化 ${latestRun.value.changed_count}，候选 ${latestRun.value.candidate_count}`
      : `同步未完成：${latestRun.value.status} · ${latestRun.value.summary ?? ''}`
    await refresh()
  } catch (cause) {
    error.value = cause
  } finally {
    busy.value = ''
  }
}

async function accept(candidate: KnowledgeCandidate) {
  if (!reviewer.value.trim()) return
  busy.value = `accept-${candidate.candidate_id}`
  error.value = undefined
  try {
    const result = await acceptKnowledgeCandidate(candidate.candidate_id, reviewer.value.trim())
    acceptedEntityId.value = result.entity_id
    message.value = `候选已转为待审核实体 ${result.entity_id}`
    await refresh()
  } catch (cause) {
    error.value = cause
  } finally {
    busy.value = ''
  }
}

async function reject(candidate: KnowledgeCandidate) {
  if (!reviewer.value.trim()) return
  busy.value = `reject-${candidate.candidate_id}`
  error.value = undefined
  try {
    await rejectKnowledgeCandidate(candidate.candidate_id, reviewer.value.trim(), '人工审核未通过')
    message.value = '候选已拒绝'
    await refresh()
  } catch (cause) {
    error.value = cause
  } finally {
    busy.value = ''
  }
}

async function publish() {
  if (!acceptedEntityId.value || !reviewer.value.trim()) return
  busy.value = 'publish'
  error.value = undefined
  try {
    const entity = await publishAcceptedEntity(acceptedEntityId.value, reviewer.value.trim())
    message.value = `已发布 ${entity.name}，现在可通过知识检索找到。`
    acceptedEntityId.value = ''
    emit('published')
  } catch (cause) {
    error.value = cause
  } finally {
    busy.value = ''
  }
}

onMounted(refresh)
</script>

<template>
  <section class="panel view-panel">
    <div class="section-title">
      <div class="small-heading"><DatabaseZap :size="20" /><h2>受控数据源更新</h2></div>
      <span class="tag">手动触发 · 不自动发布</span>
    </div>
    <p class="muted">登记官方来源后抓取真实页面快照，基于标题和官方简介生成待审核候选。</p>

    <form class="constraint-grid" @submit.prevent="registerAndSync">
      <label>来源名称 <input v-model="form.name" required :disabled="Boolean(busy)" /></label>
      <label>官方 URL <input v-model="form.url" type="url" required :disabled="Boolean(busy)" /></label>
      <label>候选分类 <input v-model="form.candidate_category" :disabled="Boolean(busy)" /></label>
      <label>审核人 <input v-model="reviewer" required :disabled="Boolean(busy)" /></label>
      <button class="button button-primary" type="submit" :disabled="Boolean(busy)">
        <LoaderCircle v-if="busy" :size="16" class="spin" /><Plus v-else :size="16" />
        登记并同步
      </button>
    </form>
    <ApiNotice :error="error" />
    <p v-if="message" class="notice success"><Check :size="17" />{{ message }}</p>

    <div v-if="latestRun" class="count-grid">
      <div><strong>{{ latestRun.changed_count }}</strong><span>变化</span></div>
      <div><strong>{{ latestRun.parsed_count }}</strong><span>已解析</span></div>
      <div><strong>{{ latestRun.candidate_count }}</strong><span>候选</span></div>
      <div><strong>{{ latestRun.error_count }}</strong><span>错误</span></div>
    </div>

    <h3>已登记来源</h3>
    <div class="source-list">
      <article v-for="source in sources" :key="source.watch_id" class="data-source-card">
        <div><strong>{{ source.name }}</strong><small>{{ source.url }}</small></div>
        <button class="button button-secondary" type="button" :disabled="Boolean(busy) || !source.enabled" @click="syncExisting(source)">
          <CloudDownload :size="15" /> 同步
        </button>
      </article>
      <p v-if="!sources.length" class="muted">还没有登记来源。</p>
    </div>

    <h3>待审核候选</h3>
    <article v-for="candidate in candidates" :key="candidate.candidate_id" class="candidate-card">
      <div>
        <strong>{{ candidate.payload.entity.name }}</strong>
        <p>{{ candidate.payload.entity.description }}</p>
        <small>{{ candidate.payload.source.title }} · {{ candidate.payload.evidence.locator }}</small>
      </div>
      <div class="button-group">
        <button type="button" class="button button-primary" :disabled="Boolean(busy)" @click="accept(candidate)">接受为待审核</button>
        <button type="button" class="button button-quiet" :disabled="Boolean(busy)" @click="reject(candidate)">拒绝</button>
      </div>
    </article>
    <p v-if="!candidates.length" class="muted">暂无待审核候选。</p>

    <button v-if="acceptedEntityId" class="button button-primary" type="button" :disabled="Boolean(busy)" @click="publish">
      <Check :size="16" /> 人工确认并发布 {{ acceptedEntityId }}
    </button>
  </section>
</template>
