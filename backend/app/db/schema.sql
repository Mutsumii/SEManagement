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
