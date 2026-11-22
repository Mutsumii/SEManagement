<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ExternalLink, FileText, LoaderCircle, X } from '@lucide/vue'
import { getEvidence } from '../api/knowledge'
import { evidenceSelection } from '../evidencePanel'
import { formatDate, webUrl } from '../format'
import type { EvidenceDetail } from '../types/contracts'
import ApiNotice from './ApiNotice.vue'

const dialog = ref<HTMLDialogElement>()
const loading = ref(false)
const detail = ref<EvidenceDetail>()
const error = ref<unknown>()
const citation = computed(() => evidenceSelection.value?.citation)
const evidence = computed(() => detail.value ?? citation.value)
const url = computed(() => webUrl(detail.value?.source.url ?? citation.value?.url))

watch(evidenceSelection, async (selection, _previous, onCleanup) => {
  let alive = true
  onCleanup(() => { alive = false })
  detail.value = undefined
  error.value = undefined
  loading.value = Boolean(selection)
  if (!selection) {
    dialog.value?.close()
    return
  }
  await nextTick()
  if (!alive) return
  if (!dialog.value?.open) dialog.value?.showModal()
  try {
    const result = await getEvidence(selection.id)
    if (alive) detail.value = result
  } catch (cause) {
    if (alive) error.value = cause
  } finally {
    if (alive) loading.value = false
  }
})

function close() {
  evidenceSelection.value = null
}
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="drawer" aria-labelledby="evidence-title" @close="close" @cancel.prevent="close"
      @click.self="close">
      <div class="drawer-inner">
        <header class="drawer-header">
          <div class="small-heading"><FileText :size="19" /><h2 id="evidence-title">来源证据</h2></div>
          <button type="button" class="icon-button" aria-label="关闭证据" @click="close"><X :size="21" /></button>
        </header>
        <div class="drawer-content">
          <p v-if="loading" class="loading-line" role="status"><LoaderCircle class="spin" :size="17" /> 正在读取证据详情…</p>
          <ApiNotice :error="error" />
          <p v-if="error && citation" class="muted">以下引用来自研究响应。</p>
          <template v-if="evidence">
            <h3>{{ detail?.source.title ?? citation?.source_title }}</h3>
            <p v-if="detail?.source.publisher" class="muted">{{ detail.source.publisher }}</p>
            <blockquote class="evidence-quote">{{ evidence.quote }}</blockquote>
            <dl class="definition-grid">
              <dt>证据 ID</dt><dd>{{ evidence.evidence_id }}</dd>
              <dt>来源 ID</dt><dd>{{ evidence.source_id }}</dd>
              <dt>原文定位</dt><dd>{{ evidence.locator }}</dd>
              <dt>来源版本</dt><dd>{{ evidence.source_version ?? detail?.source.source_version ?? '未提供' }}</dd>
              <dt>采集时间</dt><dd>{{ formatDate(evidence.captured_at) }}</dd>
              <template v-if="detail">
                <dt>关联实体</dt><dd>{{ detail.entity_id }}</dd>
                <dt>关联属性</dt><dd>{{ detail.attribute_id ?? '未提供' }}</dd>
              </template>
              <dt>来源链接</dt>
              <dd><a v-if="url" class="text-link" :href="url" target="_blank" rel="noopener noreferrer">{{ url }} <ExternalLink :size="14" /></a><span v-else>未提供</span></dd>
            </dl>
          </template>
        </div>
      </div>
    </dialog>
  </Teleport>
</template>
