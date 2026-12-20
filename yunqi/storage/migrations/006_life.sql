CREATE TABLE project (
 world_id TEXT NOT NULL REFERENCES world(id), id TEXT NOT NULL, title TEXT NOT NULL,
 goal TEXT NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL, updated_at INTEGER NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,id)
);
ALTER TABLE life_event ADD COLUMN facts TEXT NOT NULL DEFAULT '';
ALTER TABLE life_event ADD COLUMN locked INTEGER NOT NULL DEFAULT 0;
ALTER TABLE life_event ADD COLUMN detail TEXT NOT NULL DEFAULT '{}';
ALTER TABLE life_event ADD COLUMN payload_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE life_event ADD COLUMN next_tick INTEGER;
CREATE INDEX event_due ON life_event(next_tick) WHERE next_tick IS NOT NULL;
CREATE INDEX project_progress ON life_event(world_id,project_id,starts_at DESC);
CREATE TABLE event_dependency (
 world_id TEXT NOT NULL, event_id TEXT NOT NULL, depends_on TEXT NOT NULL,
 PRIMARY KEY(world_id,event_id,depends_on),
 FOREIGN KEY(world_id,event_id) REFERENCES life_event(world_id,id),
 FOREIGN KEY(world_id,depends_on) REFERENCES life_event(world_id,id), CHECK(event_id<>depends_on)
);
CREATE TABLE life_note (
 world_id TEXT NOT NULL REFERENCES world(id), id TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
 body TEXT NOT NULL, ref TEXT, detail TEXT NOT NULL DEFAULT '{}', at INTEGER NOT NULL, expires_at INTEGER,
 revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,id)
);
CREATE INDEX notes_page ON life_note(world_id,kind,at DESC,id);
CREATE TABLE book (
 world_id TEXT NOT NULL REFERENCES world(id), id TEXT NOT NULL, audience_id TEXT, title TEXT NOT NULL,
 body TEXT NOT NULL, rules TEXT NOT NULL, priority INTEGER NOT NULL, enabled INTEGER NOT NULL, expires_at INTEGER,
 revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,id),
 FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id)
);
CREATE INDEX matching_book ON book(world_id,enabled,priority DESC,id);
CREATE TABLE phrase (
 world_id TEXT NOT NULL REFERENCES world(id), id TEXT NOT NULL, audience_id TEXT NOT NULL,
 kind TEXT NOT NULL, term TEXT NOT NULL, meaning TEXT NOT NULL, example TEXT NOT NULL, avoid TEXT NOT NULL,
 state TEXT NOT NULL, confidence REAL NOT NULL, expires_at INTEGER, at INTEGER NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,id),
 FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id)
);
CREATE INDEX phrases_scope ON phrase(world_id,audience_id,state,at DESC);
CREATE TABLE evidence_link (
 world_id TEXT NOT NULL, phrase_id TEXT NOT NULL, contact_id TEXT NOT NULL, source_key TEXT NOT NULL, at INTEGER NOT NULL,
 PRIMARY KEY(world_id,phrase_id,source_key),
 FOREIGN KEY(world_id,phrase_id) REFERENCES phrase(world_id,id) ON DELETE CASCADE,
 FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id)
);
CREATE INDEX evidence_owner ON evidence_link(world_id,contact_id,source_key);
CREATE TABLE asset (
 world_id TEXT NOT NULL REFERENCES world(id), id TEXT NOT NULL, title TEXT NOT NULL,
 visibility TEXT NOT NULL, contact_id TEXT, event_id TEXT, hash TEXT NOT NULL, created_at INTEGER NOT NULL,
 source TEXT NOT NULL, detail TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,id),
 FOREIGN KEY(world_id,event_id) REFERENCES life_event(world_id,id),
 FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id),
 CHECK(visibility!='public' OR contact_id IS NULL)
);
CREATE INDEX gallery ON asset(world_id,visibility,created_at DESC);
CREATE TABLE draft (
 world_id TEXT NOT NULL REFERENCES world(id), id TEXT NOT NULL, event_id TEXT, asset_id TEXT,
 body TEXT NOT NULL, visibility TEXT NOT NULL, state TEXT NOT NULL, target TEXT NOT NULL,
 schedule_at INTEGER, created_at INTEGER NOT NULL, favorite INTEGER NOT NULL DEFAULT 0,
 revision INTEGER NOT NULL DEFAULT 1, receipt TEXT, PRIMARY KEY(world_id,id),
 FOREIGN KEY(world_id,event_id) REFERENCES life_event(world_id,id),
 FOREIGN KEY(world_id,asset_id) REFERENCES asset(world_id,id)
);
CREATE INDEX wall_schedule ON draft(schedule_at) WHERE state='scheduled';
CREATE TABLE approval (
 world_id TEXT NOT NULL, draft_id TEXT NOT NULL, version INTEGER NOT NULL, asset_version INTEGER, event_version INTEGER,
 epoch INTEGER NOT NULL, approved_at INTEGER NOT NULL, PRIMARY KEY(world_id,draft_id),
 FOREIGN KEY(world_id,draft_id) REFERENCES draft(world_id,id) ON DELETE CASCADE
);
CREATE TABLE background_task (
 id TEXT PRIMARY KEY, world_id TEXT NOT NULL REFERENCES world(id), epoch INTEGER NOT NULL, kind TEXT NOT NULL,
 state TEXT NOT NULL, payload TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL,
 updated_at INTEGER NOT NULL, result TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX pending_background ON background_task(state,created_at);
CREATE INDEX recent_background ON background_task(world_id,created_at DESC);
