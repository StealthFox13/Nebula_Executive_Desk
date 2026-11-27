CREATE TABLE records (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, scope TEXT NOT NULL, revision INTEGER NOT NULL,
 data TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE INDEX records_scope ON records(scope,kind,updated);
CREATE TABLE revisions (
 id TEXT NOT NULL REFERENCES records(id), revision INTEGER NOT NULL, data TEXT NOT NULL,
 at TEXT NOT NULL, PRIMARY KEY(id,revision)
);
CREATE TABLE receipts (
 op TEXT PRIMARY KEY, action TEXT NOT NULL, fingerprint TEXT NOT NULL,
 result TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE imports (
 digest TEXT PRIMARY KEY, source TEXT NOT NULL, plan TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE source_versions (
 id TEXT NOT NULL REFERENCES records(id), digest TEXT NOT NULL, revision INTEGER NOT NULL,
 PRIMARY KEY(id,digest)
);
CREATE TABLE clock_sessions (
 id TEXT PRIMARY KEY, start TEXT NOT NULL, end TEXT, revision INTEGER NOT NULL,
 notes TEXT NOT NULL DEFAULT '', manual_seconds INTEGER NOT NULL DEFAULT 0 CHECK(manual_seconds>=0)
);
CREATE UNIQUE INDEX only_one_session ON clock_sessions((1)) WHERE end IS NULL;
CREATE TABLE clock_breaks (
 id TEXT PRIMARY KEY, session TEXT NOT NULL REFERENCES clock_sessions(id), start TEXT NOT NULL, end TEXT
);
CREATE UNIQUE INDEX only_one_break ON clock_breaks(session) WHERE end IS NULL;
CREATE TABLE clock_history (
 session TEXT NOT NULL REFERENCES clock_sessions(id), revision INTEGER NOT NULL, data TEXT NOT NULL,
 PRIMARY KEY(session,revision)
);
CREATE TABLE drive_state (account TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE local_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
PRAGMA user_version=1;
