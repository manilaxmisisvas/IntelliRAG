CREATE TABLE IF NOT EXISTS vector_writes(document_id TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE);
INSERT OR IGNORE INTO vector_writes SELECT id FROM documents WHERE chunk_count>0 OR status='indexing';
INSERT OR IGNORE INTO migrations VALUES(2);
