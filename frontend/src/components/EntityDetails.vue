<script setup lang="ts">
import type { Entity } from '../types/contracts'
import type { ReviewEntry } from '../knowledgeSession'
import EvidenceLinks from './EvidenceLinks.vue'
import { entityTypes, formatDate, formatValue, webUrl } from '../format'

defineProps<{ entity: Entity; entry?: ReviewEntry }>()
</script>

<template>
  <div class="entity-details">
    <p v-if="entity.description" class="entity-description">{{ entity.description }}</p>
    <dl class="definition-grid">
      <dt>实体 ID</dt><dd>{{ entity.entity_id }}</dd>
      <dt>类别</dt><dd>{{ entityTypes[entity.entity_type] }}{{ entity.category ? ' · ' + entity.category : '' }}</dd>
      <dt>规范名称</dt><dd>{{ entity.normalized_name }}</dd>
      <dt>别名</dt><dd>{{ entity.aliases?.join('、') || '—' }}</dd>
      <dt>版本</dt><dd>v{{ entity.version }}</dd>
      <dt>更新时间</dt><dd>{{ formatDate(entity.updated_at) }}</dd>
    </dl>
    <h3>结构化属性</h3>
    <p v-if="!entity.attributes.length" class="muted">该实体暂无属性。</p>
    <div v-else class="table-scroll" tabindex="0" aria-label="实体属性表">
      <table>
        <thead><tr><th scope="col">属性</th><th scope="col">值</th><th scope="col">证据</th></tr></thead>
        <tbody><tr v-for="attribute in entity.attributes" :key="attribute.attribute_id">
          <th scope="row">{{ attribute.display_name }}</th>
          <td>{{ formatValue(attribute.value) }}{{ attribute.unit ? ' ' + attribute.unit : '' }}</td>
          <td>
            <template v-if="entry?.origin !== 'revised' && entry">
              <small v-if="!attribute.evidence_ids.length" class="muted">暂无可追溯证据</small>
              <code v-else>{{ attribute.evidence_ids.join('、') }}</code>
            </template>
            <EvidenceLinks v-else :ids="attribute.evidence_ids" show-empty />
          </td>
        </tr></tbody>
      </table>
    </div>
    <template v-if="entry">
      <h3>导入文件中的证据</h3>
      <p v-if="!entry.evidence.length" class="muted">本次会话未保存此版本的证据摘录。</p>
      <details v-for="item in entry.evidence" :key="item.evidence_id" class="review-evidence">
        <summary>{{ entry.sources.find((source) => source.source_id === item.source_id)?.title ?? item.source_id }} · {{ item.locator }}</summary>
        <p>{{ item.quote }}</p>
        <a v-if="webUrl(entry.sources.find((source) => source.source_id === item.source_id)?.url)"
          :href="webUrl(entry.sources.find((source) => source.source_id === item.source_id)?.url) ?? undefined"
          class="text-link" target="_blank" rel="noopener noreferrer">打开原始来源</a>
      </details>
    </template>
  </div>
</template>
