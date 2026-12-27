CREATE TABLE IF NOT EXISTS entities (
    entity_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    entity_type TEXT NOT NULL CHECK(entity_type IN ('industry','product','technology')),
    status TEXT NOT NULL CHECK(status IN ('draft','pending_review','published','archived')),
    version INTEGER NOT NULL CHECK(version >= 1),
    payload TEXT NOT NULL,
    UNIQUE(entity_type,normalized_name)
);
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attributes (
    attribute_id TEXT PRIMARY KEY, entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    key TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(attribute_id,entity_id)
);
CREATE TABLE IF NOT EXISTS evidence (
    evidence_id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(source_id),
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    attribute_id TEXT, payload TEXT NOT NULL,
    FOREIGN KEY(attribute_id,entity_id) REFERENCES attributes(attribute_id,entity_id)
);
CREATE TABLE IF NOT EXISTS attribute_evidence (
    attribute_id TEXT NOT NULL REFERENCES attributes(attribute_id),
    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
    PRIMARY KEY(attribute_id,evidence_id)
);
CREATE TABLE IF NOT EXISTS entity_history (
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    version INTEGER NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY(entity_id,version)
);
CREATE TABLE IF NOT EXISTS published_snapshots (
    entity_id TEXT PRIMARY KEY REFERENCES entities(entity_id),
    version INTEGER NOT NULL CHECK(version >= 1), payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS published_entity_evidence (
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    entity_version INTEGER NOT NULL CHECK(entity_version >= 1),
    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
    PRIMARY KEY(entity_id,entity_version,evidence_id)
);
CREATE TABLE IF NOT EXISTS review_log (
    id INTEGER PRIMARY KEY, entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    action TEXT NOT NULL, actor TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS import_previews (
    preview_id TEXT PRIMARY KEY, payload TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS entities_state_type ON entities(status,entity_type);
CREATE INDEX IF NOT EXISTS attributes_entity ON attributes(entity_id);
CREATE INDEX IF NOT EXISTS evidence_entity ON evidence(entity_id);

CREATE TABLE IF NOT EXISTS data_source_watches (
    watch_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    url TEXT,
    access_mode TEXT NOT NULL,
    poll_interval_minutes INTEGER,
    enabled INTEGER NOT NULL DEFAULT 1,
    trust_level TEXT NOT NULL,
    last_checked_at TEXT,
    last_success_at TEXT,
    last_content_hash TEXT,
    etag TEXT,
    last_modified TEXT,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS document_snapshots (
    document_id TEXT PRIMARY KEY,
    watch_id TEXT REFERENCES data_source_watches(watch_id),
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT,
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    source_version TEXT,
    raw_content_path TEXT,
    parse_status TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id TEXT PRIMARY KEY,
    watch_id TEXT NOT NULL REFERENCES data_source_watches(watch_id),
    status TEXT NOT NULL,
    discovered_count INTEGER NOT NULL DEFAULT 0,
    fetched_count INTEGER NOT NULL DEFAULT 0,
    changed_count INTEGER NOT NULL DEFAULT 0,
    parsed_count INTEGER NOT NULL DEFAULT 0,
    candidate_count INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    summary TEXT,
    errors TEXT NOT NULL DEFAULT '[]',
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_candidates (
    candidate_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES document_snapshots(document_id),
    candidate_type TEXT NOT NULL,
    target_entity_id TEXT,
    payload TEXT NOT NULL,
    evidence_ids TEXT NOT NULL DEFAULT '[]',
    confidence REAL,
    review_status TEXT NOT NULL,
    warnings TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    reviewed_by TEXT
);

CREATE TABLE IF NOT EXISTS entity_relations (
    relation_id TEXT PRIMARY KEY,
    subject_entity_id TEXT NOT NULL,
    predicate TEXT NOT NULL,
    object_entity_id TEXT NOT NULL,
    qualifiers TEXT,
    evidence_ids TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS document_chunks (
    chunk_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES document_snapshots(document_id),
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    locator TEXT NOT NULL,
    token_count INTEGER,
    content_hash TEXT NOT NULL,
    embedding_ref TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS claim_context_requirements (
    attribute_id TEXT NOT NULL,
    required_candidate_id TEXT NOT NULL REFERENCES knowledge_candidates(candidate_id),
    requirement_kind TEXT NOT NULL,
    locator TEXT NOT NULL,
    PRIMARY KEY(attribute_id, required_candidate_id)
);

CREATE TABLE IF NOT EXISTS material_action_receipts (
    operation_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recommendation_tasks (
    task_id TEXT PRIMARY KEY,
    session_id TEXT,
    query TEXT NOT NULL,
    response TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session_preferences (
    session_id TEXT PRIMARY KEY,
    preferences TEXT NOT NULL,
    source TEXT NOT NULL,
    confirmed INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recommendation_feedback (
    feedback_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    session_id TEXT,
    feedback_type TEXT NOT NULL,
    selected_entity_ids TEXT NOT NULL DEFAULT '[]',
    rejected_entity_ids TEXT NOT NULL DEFAULT '[]',
    preference_updates TEXT,
    comment TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_sessions (
    session_hash TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_result_bindings (
    result_ref TEXT PRIMARY KEY,
    session_hash TEXT NOT NULL REFERENCES research_sessions(session_hash) ON DELETE CASCADE,
    response TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ingestion_runs_watch ON ingestion_runs(watch_id, started_at);
CREATE INDEX IF NOT EXISTS candidates_status ON knowledge_candidates(review_status, created_at);
CREATE INDEX IF NOT EXISTS relations_status ON entity_relations(status, subject_entity_id);
CREATE INDEX IF NOT EXISTS chunks_document ON document_chunks(document_id, chunk_index);
CREATE INDEX IF NOT EXISTS result_bindings_session ON research_result_bindings(session_hash, created_at);
CREATE INDEX IF NOT EXISTS claim_context_attribute ON claim_context_requirements(attribute_id);
CREATE INDEX IF NOT EXISTS material_receipts_task ON material_action_receipts(task_id, created_at);
