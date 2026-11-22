<script setup lang="ts">
import { ref, shallowRef } from 'vue'
import { Check, Download, FileText, FileUp, LoaderCircle, Upload } from '@lucide/vue'
import Papa from 'papaparse'
import { commitImport, previewImport } from '../api/admin'
import { isMock } from '../api/client'
import { parseImport } from '../importData'
import { rememberImport } from '../knowledgeSession'
import type { Dataset, ImportPreview, ImportResult } from '../types/contracts'
import ApiNotice from './ApiNotice.vue'

const emit = defineEmits<{ review: [] }>()
const fileInput = ref<HTMLInputElement>()
const selectedFile = shallowRef<File>()
const dataset = shallowRef<Dataset>()
const preview = shallowRef<ImportPreview>()
const result = shallowRef<ImportResult>()
const operation = ref<'preview' | 'commit'>()
const error = ref<unknown>()
const operator = ref('')


function selectFile(event: Event) {
  selectedFile.value = (event.target as HTMLInputElement).files?.[0]
  dataset.value = undefined
  preview.value = undefined
  result.value = undefined
  error.value = undefined
}

async function previewFile() {
  if (!selectedFile.value || operation.value) return
  operation.value = 'preview'
  error.value = undefined
  result.value = undefined
  preview.value = undefined
  dataset.value = undefined
  try {
    const parsed = await parseImport(selectedFile.value)
    const response = await previewImport(parsed)
    dataset.value = parsed
    preview.value = response
  } catch (cause) {
    error.value = cause
  } finally {
    operation.value = undefined
  }
}

async function confirmImport() {
  if (!preview.value?.valid || !dataset.value || !operator.value.trim() || operation.value || result.value) return
  operation.value = 'commit'
  error.value = undefined
  try {
    const response = await commitImport(preview.value.preview_id, operator.value.trim())
    const allCreated = response.created_count === dataset.value.entities.length && !response.failed_count && !response.skipped_count
    rememberImport(dataset.value, allCreated)
    result.value = response
  } catch (cause) {
    error.value = cause
  } finally {
    operation.value = undefined
  }
}

function downloadSample(format: 'csv' | 'json') {
  const template: Dataset = { dataset_version: '1.0', entities: [], sources: [], evidence: [] }
  if (isMock) template.entities.push({
    entity_id: 'demo-import-001', entity_type: 'technology', name: '导入演示词条', normalized_name: '导入演示词条',
    description: '合成样本，仅用于 Mock 模式验证导入与人工发布。',
    attributes: [], status: 'draft', version: 1, created_at: '2026-11-18T00:00:00Z', updated_at: '2026-11-18T00:00:00Z',
  })
  const text = format === 'json' ? JSON.stringify(template, null, 2) : Papa.unparse({
    fields: ['record_type', 'data'],
    data: template.entities.map((entity) => ['entity', JSON.stringify(entity)]),
  })
  const url = URL.createObjectURL(new Blob([format === 'csv' ? '\uFEFF' : '', text], { type: 'text/plain;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `g02-${isMock ? 'mock-sample' : 'dataset-template'}.${format}`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>

<template>
  <section class="panel view-panel">
    <div class="section-title">
      <div class="small-heading"><Upload :size="19" /><h2>导入知识数据</h2></div>
      <div class="button-group">
        <button class="button button-quiet" type="button" @click="downloadSample('json')"><Download :size="15" /> JSON {{ isMock ? '样例' : '模板' }}</button>
        <button class="button button-quiet" type="button" @click="downloadSample('csv')"><Download :size="15" /> CSV {{ isMock ? '样例' : '模板' }}</button>
      </div>
    </div>
    <div class="upload-area">
      <span class="section-icon green"><FileUp :size="22" /></span>
      <strong>{{ selectedFile ? selectedFile.name : '选择数据文件' }}</strong>
      <p>支持 Dataset JSON，以及包含 record_type 和 data 列的 CSV。</p>
      <input ref="fileInput" type="file" class="visually-hidden" tabindex="-1" aria-label="选择导入文件"
        accept=".json,.csv,application/json,text/csv" :disabled="Boolean(operation)" @change="selectFile" />
      <div class="button-group">
        <button type="button" class="button button-secondary" :disabled="Boolean(operation)" @click="fileInput?.click()">选择文件</button>
        <button v-if="selectedFile" type="button" class="button button-primary" :disabled="Boolean(operation)" @click="previewFile">
          <LoaderCircle v-if="operation === 'preview'" :size="17" class="spin" /> {{ operation === 'preview' ? '正在校验' : '校验并预览' }}
        </button>
      </div>
    </div>
    <ApiNotice :error="error" />
    <div v-if="preview" class="import-preview">
      <div class="section-title">
        <div class="small-heading"><FileText :size="18" /><h3>导入预览</h3></div>
        <span class="tag" :class="preview.valid ? 'success' : 'danger'">{{ preview.valid ? '校验通过' : '校验失败' }}</span>
      </div>
      <div class="count-grid">
        <div><strong>{{ preview.entity_count }}</strong><span>实体</span></div>
        <div><strong>{{ preview.source_count }}</strong><span>来源</span></div>
        <div><strong>{{ preview.evidence_count }}</strong><span>证据</span></div>
      </div>
      <div v-if="preview.errors.length" class="notice danger"><div><strong>校验错误</strong><ul>
        <li v-for="(issue, index) in preview.errors" :key="index">{{ JSON.stringify(issue) }}</li>
      </ul></div></div>
      <div v-if="preview.warnings.length || preview.duplicate_candidates.length" class="notice caution"><div>
        <strong>导入提示</strong>
        <ul><li v-for="(warning, index) in preview.warnings" :key="index">{{ warning }}</li></ul>
        <template v-if="preview.duplicate_candidates.length">
          <strong>重复候选</strong>
          <ul><li v-for="(item, index) in preview.duplicate_candidates" :key="index">{{ JSON.stringify(item) }}</li></ul>
        </template>
      </div></div>
      <form v-if="preview.valid && !result" class="inline-form" @submit.prevent="confirmImport">
        <label>导入确认人 <input v-model="operator" required placeholder="姓名或账号" :disabled="Boolean(operation)" /></label>
        <button type="submit" class="button button-primary" :disabled="!operator.trim() || Boolean(operation)">
          <LoaderCircle v-if="operation === 'commit'" :size="17" class="spin" /> {{ operation === 'commit' ? '正在导入' : '确认导入' }}
        </button>
      </form>
      <div v-if="result" class="notice" :class="result.failed_count ? 'caution' : 'success'" role="status">
        <Check :size="18" />
        <div><strong>导入请求已处理</strong><p>创建 {{ result.created_count }} 条，跳过 {{ result.skipped_count }} 条，失败 {{ result.failed_count }} 条。</p>
          <button class="text-link" type="button" @click="emit('review')">前往人工审核</button>
        </div>
      </div>
    </div>
  </section>
</template>
