CREATE TABLE IF NOT EXISTS migrations(version INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS conversations(
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL, title TEXT NOT NULL, is_pinned INTEGER NOT NULL DEFAULT 0,
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS by_session ON conversations(session_id,is_pinned DESC,updated_at DESC);
CREATE TABLE IF NOT EXISTS documents(
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL, filename TEXT NOT NULL, file_type TEXT NOT NULL,
 file_size INTEGER NOT NULL, mime TEXT NOT NULL, storage_key TEXT NOT NULL UNIQUE, content_hash TEXT,
 status TEXT NOT NULL, chunk_count INTEGER NOT NULL DEFAULT 0, target_count INTEGER NOT NULL DEFAULT 0,
 error_message TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
 lease TEXT, lease_until INTEGER DEFAULT 0, operation TEXT NOT NULL DEFAULT 'pending',
 UNIQUE(session_id,content_hash));
CREATE INDEX IF NOT EXISTS docs_session ON documents(session_id,created_at DESC);
CREATE INDEX IF NOT EXISTS jobs ON documents(operation,lease_until);
CREATE TABLE IF NOT EXISTS chunks(
 document_id TEXT REFERENCES documents(id) ON DELETE CASCADE, idx INTEGER, payload TEXT NOT NULL,
 PRIMARY KEY(document_id,idx));
CREATE TABLE IF NOT EXISTS index_config(name TEXT PRIMARY KEY, spec TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages(
 id TEXT PRIMARY KEY,conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
 role TEXT NOT NULL CHECK(role IN ('user','assistant')),content TEXT NOT NULL,status TEXT NOT NULL,
 created_at INTEGER NOT NULL, completed_at INTEGER, scope TEXT NOT NULL DEFAULT '[]', mode TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS by_chat ON messages(conversation_id,created_at);
CREATE TABLE IF NOT EXISTS message_sources(
 id TEXT PRIMARY KEY,message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
 document_id TEXT REFERENCES documents(id) ON DELETE CASCADE,chunk_id TEXT NOT NULL,
 filename TEXT NOT NULL,page_number INTEGER,section_heading TEXT,relevance_score REAL,
 source_excerpt TEXT NOT NULL,position INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS by_message ON message_sources(message_id,position);
CREATE INDEX IF NOT EXISTS by_doc ON message_sources(document_id);
CREATE TABLE IF NOT EXISTS feedback(
 id TEXT PRIMARY KEY,message_id TEXT UNIQUE NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
 rating INTEGER NOT NULL CHECK(rating IN (-1,1)),created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS user_preferences(
 session_id TEXT PRIMARY KEY,theme TEXT NOT NULL,created_at INTEGER NOT NULL,updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS limits(session_id TEXT PRIMARY KEY,window INTEGER,hits INTEGER);
INSERT OR IGNORE INTO migrations VALUES(1);
