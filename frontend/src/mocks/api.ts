import Ajv2020 from 'ajv/dist/2020'
import addFormats from 'ajv-formats'
import responseFixture from '../../../contracts/examples/agent-response.json'
import datasetSchema from '../../../contracts/knowledge.schema.json'
import { ApiError } from '../api/client'
import type {
  Dataset, Entity, EntityFilters, EntityList, EvidenceDetail, Health, ImportPreview, ImportResult, ResearchRequest, ResearchResponse,
} from '../types/contracts'

const fixture = responseFixture as ResearchResponse
const date = '2026-11-18T00:00:00Z'
const entities = new Map<string, Entity>(fixture.comparison.columns.map((column, index) => [column.entity_id, {
  entity_id: column.entity_id,
  entity_type: 'product',
  name: column.name,
  normalized_name: column.name,
  status: 'published',
  version: 1,
  created_at: date,
  updated_at: date,
  description: '合成产品，仅用于验证研究与知识管理界面。',
  category: '计算产品',
  attributes: fixture.comparison.rows.flatMap((row) => {
    const cell = row.values.find((value) => value.entity_id === column.entity_id)
    if (!cell || cell.value === null) return []
    return [{
      attribute_id: `attribute-demo-${index + 1}-${row.dimension}`,
      entity_id: column.entity_id,
      key: row.dimension,
      display_name: row.display_name,
      value: cell.value,
      value_type: typeof cell.value === 'number' ? 'number' : 'string',
      unit: row.unit,
      comparison_key: row.dimension,
      evidence_ids: cell.evidence_ids,
    }]
  }),
}]))
const pending = new Map<string, Entity>()
const importedSources = new Map<string, Dataset['sources'][number]>()
const importedEvidence = new Map<string, Dataset['evidence'][number]>()
const previews = new Map<string, Dataset>()
const validator = new Ajv2020({ allErrors: true, allowUnionTypes: true })
addFormats(validator)
const validateDataset = validator.compile<Dataset>(datasetSchema)
const validateEntity = validator.compile<Entity>({ $ref: `${datasetSchema.$id}#/$defs/entity` })

const pause = () => new Promise<void>((resolve) => setTimeout(resolve, 220))

export async function getHealth(): Promise<Health> {
  return { status: 'ok', database: 'ok', llm_configured: true }
}

export async function runResearch(request: ResearchRequest): Promise<ResearchResponse> {
  await pause()
  const result = { ...fixture, query: request.query, task_id: `mock-${crypto.randomUUID()}` }
  if (request.query.includes('模拟失败')) {
    return {
      ...result, status: 'failed', summary: '', steps: [], plan: [], sections: [],
      comparison: { columns: [], rows: [] }, citations: [], missing_information: [], warnings: [],
      error: { code: 'LLM_UNAVAILABLE', message: 'Mock 模式下模拟模型服务不可用。', retryable: true },
    }
  }
  if (request.query.includes('模拟部分完成')) return { ...result, status: 'partial', error: null }
  return { ...result, status: 'completed', error: null }
}

export async function listEntities(filters: EntityFilters): Promise<EntityList> {
  await pause()
  const query = filters.query?.toLowerCase() ?? ''
  const result = [...entities.values()].filter((entity) =>
    (!filters.entity_type || entity.entity_type === filters.entity_type) &&
    (!filters.category || entity.category === filters.category) &&
    [entity.entity_id, entity.name, entity.normalized_name, ...(entity.aliases ?? [])].some((name) => name.toLowerCase().includes(query)),
  )
  return { items: result.slice(filters.offset, filters.offset + filters.limit), total: result.length, limit: filters.limit, offset: filters.offset }
}

export async function getEntity(id: string): Promise<Entity> {
  await pause()
  const entity = entities.get(id)
  if (!entity) throw new ApiError('未找到已发布的实体。', 'ENTITY_NOT_FOUND')
  return entity
}

export async function getEvidence(id: string): Promise<EvidenceDetail> {
  await pause()
  const citation = fixture.citations.find((item) => item.evidence_id === id)
  if (citation) {
    return {
      evidence_id: id, source_id: citation.source_id, entity_id: 'product-demo-a', attribute_id: null,
      locator: citation.locator, quote: citation.quote, captured_at: citation.captured_at, source_version: citation.source_version,
      source: {
        source_id: citation.source_id, title: citation.source_title, publisher: 'G02 接口样例', url: citation.url,
        source_type: 'other', published_at: null, accessed_at: citation.captured_at, source_version: citation.source_version,
      },
    }
  }
  const evidence = importedEvidence.get(id)
  const source = evidence && importedSources.get(evidence.source_id)
  if (!evidence || !source || !entities.has(evidence.entity_id)) {
    throw new ApiError('未找到可访问的证据。', 'EVIDENCE_NOT_FOUND')
  }
  return {
    evidence_id: id, source_id: evidence.source_id, entity_id: evidence.entity_id,
    attribute_id: evidence.attribute_id ?? null, locator: evidence.locator, quote: evidence.quote,
    captured_at: evidence.captured_at, source_version: evidence.source_version ?? null,
    source: {
      source_id: source.source_id, title: source.title, source_type: source.source_type, accessed_at: source.accessed_at,
      publisher: source.publisher ?? null, url: source.url ?? null, source_version: source.source_version ?? null,
      published_at: source.published_at ?? null,
    },
  }
}

export async function previewImport(dataset: Dataset): Promise<ImportPreview> {
  await pause()
  const valid = validateDataset(dataset)
  const preview_id = `preview-mock-${crypto.randomUUID()}`
  const errors = validateDataset.errors?.map((error) => ({
    field: error.instancePath || '/', message: error.message, ...error.params,
  })) ?? []
  const ids = new Set<string>()
  const duplicate_candidates = valid ? dataset.entities.flatMap((entity) => {
    const { entity_id, name } = entity
    const duplicate = entities.has(entity_id) || pending.has(entity_id) || ids.has(entity_id)
    ids.add(entity_id)
    return duplicate ? [{ entity_id, name }] : []
  }) : []
  if (valid) previews.set(preview_id, dataset)
  return {
    preview_id, valid, errors, duplicate_candidates,
    entity_count: Array.isArray(dataset.entities) ? dataset.entities.length : 0,
    source_count: Array.isArray(dataset.sources) ? dataset.sources.length : 0,
    evidence_count: Array.isArray(dataset.evidence) ? dataset.evidence.length : 0,
    warnings: duplicate_candidates.length ? ['发现重复的实体 ID，确认导入时将跳过已有实体。'] : [],
  }
}

export async function commitImport(id: string): Promise<ImportResult> {
  await pause()
  const dataset = previews.get(id)
  if (!dataset) throw new ApiError('导入预览已失效，请重新预览。', 'IMPORT_PREVIEW_NOT_FOUND')
  previews.delete(id)
  let created_count = 0
  for (const entity of dataset.entities) {
    if (entities.has(entity.entity_id) || pending.has(entity.entity_id)) continue
    pending.set(entity.entity_id, { ...entity, status: 'pending_review' })
    created_count++
  }
  for (const source of dataset.sources) importedSources.set(source.source_id, source)
  for (const evidence of dataset.evidence) importedEvidence.set(evidence.evidence_id, evidence)
  return { created_count, skipped_count: dataset.entities.length - created_count, failed_count: 0 }
}

export async function publishEntity(id: string): Promise<Entity> {
  await pause()
  const entity = pending.get(id)
  if (!entity) {
    if (entities.has(id)) throw new ApiError('该实体没有待发布版本。', 'PUBLISH_CONFLICT')
    throw new ApiError('未找到待发布实体。', 'ENTITY_NOT_FOUND')
  }
  const published: Entity = { ...entity, status: 'published', updated_at: new Date().toISOString() }
  pending.delete(id)
  entities.set(id, published)
  return published
}

export async function reviseEntity(id: string, entity: Entity): Promise<Entity> {
  await pause()
  const existing = entities.get(id)
  if (!existing) throw new ApiError('未找到已发布的实体。', 'ENTITY_NOT_FOUND')
  if (!validateEntity(entity) || entity.entity_id !== id) {
    throw new ApiError('修订数据与实体契约不符。', 'VALIDATION_ERROR', validateEntity.errors?.map((error) => ({
      field: error.instancePath || '/', message: error.message, ...error.params,
    })))
  }
  const revised: Entity = {
    ...entity, status: 'pending_review', version: Math.max(existing.version, pending.get(id)?.version ?? 0) + 1,
    created_at: existing.created_at, updated_at: new Date().toISOString(),
  }
  pending.set(id, revised)
  return revised
}
