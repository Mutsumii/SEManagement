// API types follow the JSON Schema and OpenAPI documents in the repository's contracts/ directory.
export type HistoryMessage = { role: 'user' | 'assistant'; content: string }
export interface ResearchRequest {
  query: string
  conversation_history?: HistoryMessage[]
  constraints?: { focus?: string[]; deployment_context?: string | null; must_include_evidence?: boolean }
}

export interface AgentError { code: string; message: string; retryable: boolean }
export interface Citation {
  evidence_id: string
  source_id: string
  source_title: string
  url: string | null
  locator: string
  quote: string
  source_version: string | null
  captured_at: string
}
export type Value = string | number | boolean | Record<string, unknown>
export interface ComparisonValue {
  entity_id: string
  value: Value | null
  display_value: string
  status: 'available' | 'missing' | 'not_comparable'
  evidence_ids: string[]
}
export interface Comparison {
  columns: Array<{ entity_id: string; name: string }>
  rows: Array<{ dimension: string; display_name: string; unit: string | null; values: ComparisonValue[] }>
}
interface ResearchResult {
  task_id: string
  query: string
  summary: string
  plan: Array<{
    step_id: string
    description: string
    status: 'planned' | 'in_progress' | 'completed' | 'skipped' | 'failed'
  }>
  steps: Array<{
    step_id: string
    tool_name: 'search_knowledge' | 'get_entity' | 'get_evidence' | 'compare_entities'
    status: 'succeeded' | 'failed' | 'skipped'
    input_summary: string
    output_summary: string
    evidence_ids: string[]
    error: AgentError | null
  }>
  sections: Array<{ title: string; content: string; citation_ids: string[] }>
  comparison: Comparison
  citations: Citation[]
  missing_information: Array<{ entity_id: string | null; field: string; reason: string }>
  warnings: string[]
}
export type ResearchResponse = ResearchResult & (
  { status: 'completed' | 'partial'; error: null } | { status: 'failed'; error: AgentError }
)
export type EntityType = 'industry' | 'product' | 'technology'
export type EntityStatus = 'draft' | 'pending_review' | 'published' | 'archived'
export interface Attribute {
  attribute_id: string
  entity_id: string
  key: string
  display_name: string
  value: Value
  normalized_value?: number | string | null
  unit?: string | null
  comparison_key: string
  value_type: 'number' | 'string' | 'boolean' | 'object'
  evidence_ids: string[]
  notes?: string | null
}
export interface Entity {
  entity_id: string
  entity_type: EntityType
  name: string
  normalized_name: string
  aliases?: string[]
  category?: string | null
  description?: string | null
  attributes: Attribute[]
  status: EntityStatus
  version: number
  created_at: string
  updated_at: string
}
export interface Source {
  source_id: string
  title: string
  source_type: 'official_doc' | 'vendor_page' | 'paper' | 'dataset' | 'other'
  publisher?: string | null
  url?: string | null
  published_at?: string | null
  accessed_at: string
  source_version?: string | null
  notes?: string | null
}
export interface Evidence {
  evidence_id: string
  source_id: string
  entity_id: string
  attribute_id?: string | null
  locator: string
  quote: string
  captured_at: string
  source_version?: string | null
  notes?: string | null
}
export interface EvidenceDetail extends Required<Omit<Evidence, 'notes'>> {
  source: Required<Omit<Source, 'notes'>>
}
export interface Dataset { dataset_version: string; entities: Entity[]; sources: Source[]; evidence: Evidence[] }
export interface EntityFilters { query?: string; entity_type?: EntityType; category?: string; limit: number; offset: number }
export interface EntityList { items: Entity[]; total: number; limit: number; offset: number }
export interface ImportPreview {
  preview_id: string
  valid: boolean
  entity_count: number
  source_count: number
  evidence_count: number
  errors: Record<string, unknown>[]
  warnings: string[]
  duplicate_candidates: Record<string, unknown>[]
}
export interface ImportResult { created_count: number; skipped_count: number; failed_count: number }
export interface Health { status: 'ok'; database: 'ok' | 'error'; llm_configured: boolean }
export interface SuccessEnvelope<T> { ok: true; data: T; request_id: string }
export interface ErrorEnvelope {
  ok: false
  error: { code: string; message: string; details: Record<string, unknown>[] }
  request_id: string
}
