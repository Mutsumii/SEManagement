<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Check, ClipboardCheck, LoaderCircle } from '@lucide/vue'
import { publishEntity } from '../api/admin'
import { reviewEntries } from '../knowledgeSession'
import { entityStatuses } from '../format'
import type { Entity } from '../types/contracts'
import EntityDetails from './EntityDetails.vue'
import ApiNotice from './ApiNotice.vue'

const emit = defineEmits<{ published: [] }>()
const entityId = ref('')
const reviewer = ref('')
const note = ref('')
const busy = ref(false)
const error = ref<unknown>()
const result = ref<Entity>()
const selected = computed(() => reviewEntries.get(entityId.value.trim()))

watch(entityId, () => { error.value = undefined; result.value = undefined; note.value = '' })

async function publish() {
  if (!entityId.value.trim() || !reviewer.value.trim() || busy.value) return
  busy.value = true
  error.value = undefined
  result.value = undefined
  try {
    const entity = await publishEntity(entityId.value.trim(), reviewer.value.trim(), note.value.trim())
    result.value = entity
    if (entity.status === 'published') reviewEntries.delete(entity.entity_id)
    emit('published')
  } catch (cause) {
    error.value = cause
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="panel view-panel">
    <div class="section-title"><div class="small-heading"><ClipboardCheck :size="20" /><h2>人工审核与发布</h2></div></div>
    <p class="muted">选择当前会话中的导入或修订记录，也可输入已核对的实体 ID。发布状态由服务端确认。</p>
    <div v-if="reviewEntries.size" class="review-list">
      <button v-for="[id, entry] in reviewEntries" :key="id" type="button"
        class="review-row" :class="{ selected: entityId.trim() === id }" :aria-pressed="entityId.trim() === id"
        :disabled="busy" @click="entityId = id">
        <span><strong>{{ entry.entity.name }}</strong><small>{{ id }}</small></span>
        <span class="tag caution">{{ entry.origin === 'candidate' ? '导入候选' : entry.origin === 'revised' ? entityStatuses[entry.entity.status] : '待审核' }}</span>
      </button>
    </div>
    <form class="review-form" @submit.prevent="publish">
      <div class="constraint-grid">
        <label>待发布实体 ID <input v-model="entityId" required placeholder="例如 product-001" :disabled="busy" /></label>
        <label>审核人 <input v-model="reviewer" required placeholder="姓名或账号" :disabled="busy" /></label>
      </div>
      <EntityDetails v-if="selected" :entity="selected.entity" :entry="selected" />
      <label>审核备注 <textarea v-model="note" rows="3" placeholder="记录已核对的属性、来源和发布依据" :disabled="busy"></textarea></label>
      <button type="submit" class="button button-primary" :disabled="!entityId.trim() || !reviewer.trim() || busy || result?.status === 'published'">
        <LoaderCircle v-if="busy" class="spin" :size="17" /><Check v-else :size="17" /> 确认审核并发布
      </button>
    </form>
    <ApiNotice :error="error" />
    <div v-if="result" class="notice" :class="result.status === 'published' ? 'success' : 'caution'" role="status">
      <div><strong>{{ result.name }} · v{{ result.version }} · {{ entityStatuses[result.status] }}</strong><p>实体 ID · {{ result.entity_id }}</p></div>
    </div>
  </section>
</template>
