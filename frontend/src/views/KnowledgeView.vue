<script setup lang="ts">
import { onMounted, ref, shallowRef } from 'vue'
import { ChevronLeft, ChevronRight, ClipboardCheck, Database, DatabaseZap, FileUp, LoaderCircle, Pencil, Search, X } from '@lucide/vue'
import { reviseEntity } from '../api/admin'
import { getEntity, listEntities } from '../api/knowledge'
import { entityStatuses, entityTypes, formatDate } from '../format'
import { reviewEntries } from '../knowledgeSession'
import { parseEntity } from '../importData'
import type { Entity, EntityList, EntityType } from '../types/contracts'
import ApiNotice from '../components/ApiNotice.vue'
import EntityDetails from '../components/EntityDetails.vue'
import KnowledgeImport from '../components/KnowledgeImport.vue'
import KnowledgeReview from '../components/KnowledgeReview.vue'
import DataSourcePanel from '../components/DataSourcePanel.vue'

const tabs = [
  { id: 'published', label: '已发布知识', icon: Database },
  { id: 'import', label: '数据导入', icon: FileUp },
  { id: 'review', label: '人工审核', icon: ClipboardCheck },
  { id: 'sources', label: '数据源更新', icon: DatabaseZap },
] as const
const tab = ref<(typeof tabs)[number]['id']>('published')
const query = ref('')
const appliedQuery = ref('')
const category = ref('')
const appliedCategory = ref('')
const entityType = ref<EntityType | ''>('')
const listing = shallowRef<EntityList>()
const listBusy = ref(false)
const listError = ref<unknown>()
const pageSize = 12
let listSequence = 0

const entity = shallowRef<Entity>()
const selectedId = ref('')
const detailBusy = ref(false)
const detailError = ref<unknown>()
const revision = ref(false)
const revisionText = ref('')
const revisionBy = ref('')
const revisionReason = ref('')
const revisionBusy = ref(false)
const revisionError = ref<unknown>()
const revised = shallowRef<Entity>()
let detailSequence = 0

async function loadList(offset = 0) {
  const sequence = ++listSequence
  listBusy.value = true
  listError.value = undefined
  try {
    const items = await listEntities({
      query: appliedQuery.value || undefined, category: appliedCategory.value || undefined,
      entity_type: entityType.value || undefined, limit: pageSize, offset,
    })
    if (sequence === listSequence) listing.value = items
  } catch (error) {
    if (sequence === listSequence) { listError.value = error; listing.value = undefined }
  } finally {
    if (sequence === listSequence) listBusy.value = false
  }
}

function search() {
  appliedQuery.value = query.value.trim()
  appliedCategory.value = category.value.trim()
  void loadList()
}

function closeDetail() {
  detailSequence++
  selectedId.value = ''
  entity.value = undefined
  detailBusy.value = false
  detailError.value = undefined
  revision.value = false
  revised.value = undefined
}

async function viewDetail(id: string) {
  if (revisionBusy.value) return
  closeDetail()
  const sequence = ++detailSequence
  selectedId.value = id
  detailBusy.value = true
  try {
    const result = await getEntity(id)
    if (sequence === detailSequence) entity.value = result
  } catch (error) {
    if (sequence === detailSequence) detailError.value = error
  } finally {
    if (sequence === detailSequence) detailBusy.value = false
  }
}

function openRevision() {
  if (!entity.value) return
  revision.value = true
  revisionText.value = JSON.stringify(entity.value, null, 2)
  revisionReason.value = ''
  revisionError.value = undefined
  revised.value = undefined
}

async function submitRevision() {
  if (!entity.value || !revisionBy.value.trim() || !revisionReason.value.trim() || revisionBusy.value) return
  revisionBusy.value = true
  revisionError.value = undefined
  try {
    const target = parseEntity(revisionText.value)
    const id = entity.value.entity_id
    if (target.entity_id !== id) throw new Error('修订数据中的实体 ID 必须与当前实体一致。')
    const response = await reviseEntity(id, revisionBy.value.trim(), revisionReason.value.trim(), target)
    revised.value = response
    revision.value = false
    if (response.status !== 'published') {
      reviewEntries.set(response.entity_id, { entity: response, origin: 'revised', sources: [], evidence: [] })
    }
    void loadList(listing.value?.offset ?? 0)
  } catch (error) {
    revisionError.value = error
  } finally {
    revisionBusy.value = false
  }
}

function refreshPublished() {
  void loadList()
  if (selectedId.value) void viewDetail(selectedId.value)
}

onMounted(() => loadList())
</script>

<template>
  <header class="page-heading">
    <h1>知识管理</h1>
    <p>浏览已发布知识，导入数据并审核实体版本。</p>
  </header>
  <nav class="view-tabs" aria-label="知识管理视图">
    <button v-for="item in tabs" :key="item.id" type="button" :class="{ active: tab === item.id }"
      :aria-pressed="tab === item.id" @click="tab = item.id">
      <component :is="item.icon" :size="17" /> {{ item.label }}
    </button>
  </nav>

  <template v-if="tab === 'published'">
    <section class="panel view-panel">
      <div class="section-title"><div class="small-heading"><Database :size="19" /><h2>已发布知识</h2></div><span v-if="listing && !listBusy" class="muted">共 {{ listing.total }} 条</span></div>
      <form class="knowledge-filters" @submit.prevent="search">
        <label class="search-box"><Search :size="18" /><input v-model="query" aria-label="搜索实体" placeholder="搜索名称、别名或实体 ID" /></label>
        <select v-model="entityType" aria-label="实体类型" @change="search">
          <option value="">全部类型</option>
          <option v-for="(label, type) in entityTypes" :key="type" :value="type">{{ label }}</option>
        </select>
        <input v-model="category" aria-label="筛选分类" placeholder="分类（可选）" />
        <button class="button button-primary" type="submit">搜索</button>
      </form>
      <ApiNotice :error="listError" />
      <p v-if="listBusy" class="loading-line" role="status"><LoaderCircle :size="17" class="spin" /> 正在加载知识列表…</p>
      <template v-else-if="listing?.items.length">
        <div class="table-scroll" tabindex="0" aria-label="已发布知识表">
          <table>
            <thead><tr><th scope="col">实体</th><th scope="col">类型</th><th scope="col">版本</th><th scope="col">状态</th><th scope="col">更新时间</th></tr></thead>
            <tbody><tr v-for="item in listing.items" :key="item.entity_id">
              <th scope="row"><button class="text-link entity-link" type="button" :disabled="revisionBusy" @click="viewDetail(item.entity_id)">{{ item.name }}</button>
                <small class="row-unit">{{ item.entity_id }}</small></th>
              <td>{{ entityTypes[item.entity_type] }}</td><td>v{{ item.version }}</td>
              <td><span class="tag success">{{ entityStatuses[item.status] }}</span></td>
              <td>{{ formatDate(item.updated_at) }}</td>
            </tr></tbody>
          </table>
        </div>
        <div class="pagination" v-if="listing.total > listing.limit">
          <span class="muted">{{ listing.offset + 1 }}–{{ listing.offset + listing.items.length }} / {{ listing.total }}</span>
          <button type="button" class="icon-button" aria-label="上一页" :disabled="listing.offset === 0" @click="loadList(Math.max(0, listing.offset - listing.limit))"><ChevronLeft :size="18" /></button>
          <button type="button" class="icon-button" aria-label="下一页" :disabled="listing.offset + listing.limit >= listing.total" @click="loadList(listing.offset + listing.limit)"><ChevronRight :size="18" /></button>
        </div>
      </template>
      <div v-else-if="listing" class="empty-state compact">
        <Search :size="24" /><h3>暂无匹配词条</h3><p>试试其他关键词或筛选条件。</p>
      </div>
    </section>

    <section v-if="selectedId" class="panel view-panel entity-panel" aria-labelledby="selected-entity">
      <div class="section-title"><h2 id="selected-entity">{{ entity?.name ?? selectedId }}</h2>
        <button type="button" class="icon-button" aria-label="关闭实体详情" :disabled="revisionBusy" @click="closeDetail"><X :size="19" /></button>
      </div>
      <p v-if="detailBusy" class="loading-line" role="status"><LoaderCircle :size="17" class="spin" />正在读取实体详情…</p>
      <ApiNotice :error="detailError" />
      <template v-if="entity">
        <EntityDetails :entity="entity" />
        <button v-if="!revision" type="button" class="button button-secondary" @click="openRevision"><Pencil :size="16" /> 提交新版本</button>
        <form v-else class="revision-form" @submit.prevent="submitRevision">
          <h3>修订实体</h3>
          <div class="constraint-grid">
            <label>修订人 <input v-model="revisionBy" required :disabled="revisionBusy" /></label>
            <label>修订原因 <input v-model="revisionReason" required :disabled="revisionBusy" /></label>
          </div>
          <label>实体 JSON <textarea v-model="revisionText" rows="12" class="json-editor" required :disabled="revisionBusy"></textarea></label>
          <ApiNotice :error="revisionError" />
          <div class="button-group">
            <button type="submit" class="button button-primary" :disabled="revisionBusy || !revisionBy.trim() || !revisionReason.trim()">
              <LoaderCircle v-if="revisionBusy" class="spin" :size="17" /> 提交修订
            </button>
            <button type="button" class="button button-secondary" :disabled="revisionBusy" @click="revision = false">取消</button>
          </div>
        </form>
        <div v-if="revised" class="notice success" role="status">
          <div><strong>修订已提交 · v{{ revised.version }} · {{ entityStatuses[revised.status] }}</strong>
            <button v-if="revised.status !== 'published'" type="button" class="text-link" @click="tab = 'review'">前往人工审核</button>
          </div>
        </div>
      </template>
    </section>
  </template>

  <KnowledgeImport v-else-if="tab === 'import'" @review="tab = 'review'" />
  <DataSourcePanel v-else-if="tab === 'sources'" @published="refreshPublished" />
  <KnowledgeReview v-else @published="refreshPublished" />
</template>
