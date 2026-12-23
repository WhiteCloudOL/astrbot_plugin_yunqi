-- A local day identifies one scheduled publication even across restarts and edits.
CREATE TABLE space_slot (
 world_id TEXT NOT NULL REFERENCES world(id) ON DELETE CASCADE,
 day TEXT NOT NULL, epoch INTEGER NOT NULL, stamp TEXT NOT NULL,
 due INTEGER NOT NULL, next_at INTEGER NOT NULL, expires INTEGER NOT NULL,
 state TEXT NOT NULL DEFAULT 'waiting', attempts INTEGER NOT NULL DEFAULT 0,
 task TEXT NOT NULL DEFAULT '', draft_id TEXT NOT NULL DEFAULT '',
 event_id TEXT NOT NULL DEFAULT '', cover INTEGER NOT NULL DEFAULT 100 CHECK(cover BETWEEN 0 AND 100),
 asset TEXT NOT NULL DEFAULT '', PRIMARY KEY(world_id,day)
);
CREATE INDEX space_deadline ON space_slot(state,next_at);
CREATE INDEX space_draft ON space_slot(world_id,draft_id);
CREATE TABLE space_scan (
 world_id TEXT NOT NULL REFERENCES world(id) ON DELETE CASCADE PRIMARY KEY,
 stamp TEXT NOT NULL, since INTEGER NOT NULL, next_at INTEGER NOT NULL,
 checked INTEGER NOT NULL DEFAULT 0, posts INTEGER NOT NULL DEFAULT 0,
 comments INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT ''
);
-- No third-party content is retained. The same login cannot comment twice through two roles.
CREATE TABLE space_interaction (
 token TEXT PRIMARY KEY, world_id TEXT NOT NULL REFERENCES world(id) ON DELETE CASCADE,
 at INTEGER NOT NULL, state TEXT NOT NULL
);
CREATE INDEX space_interaction_day ON space_interaction(world_id,at);
