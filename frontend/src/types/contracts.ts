// API types follow the JSON Schema and OpenAPI documents in the repository's contracts/ directory.
export type HistoryMessage = { role: 'user' | 'assistant'; content: string }
export interface ResearchRequest {
  query: string
  conversation_history?: HistoryMessage[]
  constraints?: { focus?: string[]; deployment_context?: string | null; must_include_evidence?: boolean }
  recommendation_context?: RecommendationContext
  previous_result_ref?: string
}

export interface RecommendationConstraint {
  attribute_key: string
  operator: 'eq' | 'ne' | 'gt' | 'gte' | 'lt' | 'lte' | 'in' | 'contains'
  value: string | number | boolean | Array<string | number | boolean>
  unit?: string | null
}
export interface RecommendationPreference {
  attribute_key: string
  direction: 'minimize' | 'maximize' | 'target' | 'prefer'
  importance?: number | null
  target_value?: string | number | null
  unit?: string | null
}
export interface RecommendationContext {
  session_id?: string | null
  target_entity_type?: EntityType
  goal?: string
  hard_constraints?: RecommendationConstraint[]
  soft_preferences?: RecommendationPreference[]
  ask_if_underspecified?: boolean
  candidate_limit?: number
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
    tool_name: 'search_knowledge' | 'get_entity' | 'get_evidence' | 'compare_entities' | 'recommend_entities'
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
export interface RecommendationCandidate {
  rank: number | null
  entity_id: string
  name: string
  eligibility: 'eligible' | 'uncertain' | 'excluded'
  matched_constraints: string[]
  violated_constraints: string[]
  unknown_constraints: string[]
  preference_summary: Array<{
    attribute_key: string
    direction: string
    value: Value | null
    status: 'available' | 'missing'
  }>
  score: number | null
  evidence_ids: string[]
  reason: string
}
export interface RecommendationResult {
  status: 'needs_clarification' | 'ranked' | 'no_match' | 'insufficient_data' | 'partial'
  target_entity_type: EntityType
  normalized_requirements: {
    goal: string
    hard_constraints: RecommendationConstraint[]
    soft_preferences: RecommendationPreference[]
    unknowns: string[]
  }
  ranking_method: 'none' | 'rule_based'
  recommendation_task_id?: string | null
  candidates: RecommendationCandidate[]
  excluded_candidates: Array<Record<string, unknown>>
  explanation: string
  evidence_ids: string[]
}
export interface InteractionState {
  state: 'ready' | 'awaiting_clarification'
  questions: Array<{ question_id: string; question: string; reason: string }>
}
export type ResearchResponse = ResearchResult & (
  { status: 'completed' | 'partial'; error: null } | { status: 'failed'; error: AgentError }
) & { result_ref?: string | null; interaction?: InteractionState; recommendation?: RecommendationResult }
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

export interface DataSourceWatch {
  watch_id: string
  name: string
  source_type: 'official_web_page' | 'official_document' | 'release_feed' | 'api' | 'manual_upload'
  url: string | null
  access_mode: 'rss' | 'api' | 'html' | 'manual'
  enabled: boolean
  trust_level: string
  last_checked_at?: string | null
  last_success_at?: string | null
  last_content_hash?: string | null
  candidate_entity_type?: EntityType
  candidate_category?: string | null
  entity_name_override?: string | null
}

export interface IngestionRun {
  run_id: string
  watch_id: string
  status: 'queued' | 'running' | 'completed' | 'partial' | 'failed'
  discovered_count: number
  fetched_count: number
  changed_count: number
  parsed_count: number
  candidate_count: number
  error_count: number
  started_at: string
  finished_at: string | null
  summary: string | null
  errors: string[]
}

export interface KnowledgeCandidate {
  candidate_id: string
  document_id: string
  candidate_type: string
  target_entity_id: string | null
  payload: {
    entity: Entity
    source: Source
    evidence: Evidence
    document: Record<string, unknown>
  }
  evidence_ids: string[]
  confidence: number | null
  review_status: 'pending' | 'accepted' | 'rejected'
  warnings: string[]
  created_at: string
  reviewed_at: string | null
  reviewed_by: string | null
}
