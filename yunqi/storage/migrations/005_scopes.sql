-- Keep the original locator columns as creation snapshots only.
CREATE TABLE control (
 id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL DEFAULT 1,
 paused_until INTEGER NOT NULL DEFAULT 0, permits TEXT NOT NULL DEFAULT '{}',
 config_schema INTEGER NOT NULL DEFAULT 1
);
INSERT INTO control(id) VALUES(1);
CREATE TABLE world_settings (
 world_id TEXT PRIMARY KEY REFERENCES world(id), follow_rename INTEGER NOT NULL DEFAULT 1,
 delivery INTEGER NOT NULL DEFAULT 0, pause_until INTEGER NOT NULL DEFAULT 0,
 security_version INTEGER NOT NULL DEFAULT 1, settings TEXT NOT NULL DEFAULT '{}',
 last_seen INTEGER NOT NULL DEFAULT 0, next_plan INTEGER, last_diary INTEGER NOT NULL DEFAULT 0
);
INSERT INTO world_settings(world_id) SELECT id FROM world;
CREATE TABLE binding_scope (
 world_id TEXT PRIMARY KEY REFERENCES world(id), group_key TEXT NOT NULL DEFAULT ''
);
INSERT INTO binding_scope(world_id) SELECT id FROM world;
DROP TRIGGER binding_unique_insert;
DROP TRIGGER binding_unique_update;
CREATE VIEW live_target AS SELECT b.*,s.group_key FROM current_binding b JOIN binding_scope s USING(world_id) WHERE b.state<>'retired';
CREATE VIEW binding_target AS SELECT r.*,s.group_key FROM binding_revision r JOIN binding_scope s USING(world_id);
CREATE TRIGGER binding_unique_insert BEFORE INSERT ON binding_head
WHEN NEW.state<>'retired' AND (NOT EXISTS (SELECT 1 FROM binding_scope WHERE world_id=NEW.world_id)
 OR EXISTS (SELECT 1 FROM live_target b JOIN binding_target n ON n.world_id=NEW.world_id AND n.epoch=NEW.epoch
 WHERE b.world_id<>n.world_id AND (b.host_key,b.platform,b.adapter,b.bot_account,b.group_key)=(n.host_key,n.platform,n.adapter,n.bot_account,n.group_key)
 AND (b.persona_key=n.persona_key OR b.persona_name=n.persona_name)))
BEGIN SELECT RAISE(ABORT,'binding conflict'); END;
CREATE TRIGGER binding_unique_update BEFORE UPDATE ON binding_head
WHEN NEW.state<>'retired' AND (NOT EXISTS (SELECT 1 FROM binding_scope WHERE world_id=NEW.world_id)
 OR EXISTS (SELECT 1 FROM live_target b JOIN binding_target n ON n.world_id=NEW.world_id AND n.epoch=NEW.epoch
 WHERE b.world_id<>n.world_id AND (b.host_key,b.platform,b.adapter,b.bot_account,b.group_key)=(n.host_key,n.platform,n.adapter,n.bot_account,n.group_key)
 AND (b.persona_key=n.persona_key OR b.persona_name=n.persona_name)))
BEGIN SELECT RAISE(ABORT,'binding conflict'); END;
CREATE TRIGGER binding_scope_fixed BEFORE UPDATE ON binding_scope
BEGIN SELECT RAISE(ABORT,'scope cannot change'); END;
CREATE TABLE route (
 world_id TEXT NOT NULL, umo TEXT NOT NULL, audience_id TEXT NOT NULL,
 seen_at INTEGER NOT NULL, epoch INTEGER NOT NULL, PRIMARY KEY(world_id,umo),
 FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id),
 FOREIGN KEY(world_id,epoch) REFERENCES binding_revision(world_id,epoch)
);
CREATE INDEX recent_routes ON route(world_id,audience_id,seen_at DESC);
CREATE TABLE contact (
 world_id TEXT NOT NULL, id TEXT NOT NULL, audience_id TEXT NOT NULL, person_id TEXT,
 name TEXT NOT NULL DEFAULT '', profile TEXT NOT NULL DEFAULT '{}', overrides TEXT NOT NULL DEFAULT '{}',
 revision INTEGER NOT NULL DEFAULT 1, seen_at INTEGER NOT NULL DEFAULT 0, last_in INTEGER NOT NULL DEFAULT 0,
 generation INTEGER NOT NULL DEFAULT 0, busy_until INTEGER NOT NULL DEFAULT 0,
 mute_until INTEGER NOT NULL DEFAULT 0, last_out INTEGER NOT NULL DEFAULT 0, hidden INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(world_id,id), UNIQUE(world_id,audience_id,person_id),
 FOREIGN KEY(world_id,audience_id) REFERENCES audience(world_id,id),
 FOREIGN KEY(world_id,audience_id,person_id) REFERENCES membership(world_id,audience_id,person_id)
);
CREATE UNIQUE INDEX group_profile ON contact(world_id,audience_id) WHERE person_id IS NULL;
CREATE INDEX contacts_page ON contact(world_id,hidden,seen_at DESC,id);
CREATE INDEX by_person ON contact(world_id,person_id,seen_at DESC);
INSERT INTO contact(world_id,id,audience_id,name) SELECT world_id,id,id,'群聊' FROM audience WHERE kind='group';
INSERT INTO contact(world_id,id,audience_id,person_id,name)
 SELECT m.world_id,lower(hex(randomblob(16))),m.audience_id,m.person_id,coalesce(m.local_name,CASE WHEN a.kind='private' THEN p.display_name ELSE '群成员' END)
 FROM membership m JOIN audience a ON a.world_id=m.world_id AND a.id=m.audience_id
 JOIN person p ON p.world_id=m.world_id AND p.id=m.person_id WHERE m.active=1;
CREATE TABLE consent (
 world_id TEXT NOT NULL, contact_id TEXT NOT NULL, purpose TEXT NOT NULL, source TEXT NOT NULL,
 effect TEXT NOT NULL CHECK(effect IN ('allow','deny')), changed_at INTEGER NOT NULL, expires_at INTEGER,
 revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,contact_id,purpose,source),
 FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id)
);
CREATE TABLE relation_evidence (
 world_id TEXT NOT NULL, id TEXT NOT NULL, contact_id TEXT NOT NULL, evidence_key TEXT NOT NULL,
 kind TEXT NOT NULL, note TEXT NOT NULL, confidence REAL NOT NULL CHECK(confidence BETWEEN 0 AND 1),
 before_json TEXT NOT NULL, after_json TEXT NOT NULL, created_at INTEGER NOT NULL, revoked_at INTEGER,
 PRIMARY KEY(world_id,id), UNIQUE(world_id,contact_id,evidence_key),
 FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id)
);
CREATE INDEX relation_history ON relation_evidence(world_id,contact_id,created_at DESC);
CREATE TABLE audit (
 id INTEGER PRIMARY KEY, world_id TEXT REFERENCES world(id), actor TEXT NOT NULL, action TEXT NOT NULL,
 subject TEXT NOT NULL, at INTEGER NOT NULL, details TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX audit_scope ON audit(world_id,at DESC);
CREATE TABLE revocation (
 subject TEXT NOT NULL, at INTEGER NOT NULL, action TEXT NOT NULL, PRIMARY KEY(subject,action)
);
CREATE TABLE transfer (
 id TEXT PRIMARY KEY, source TEXT NOT NULL REFERENCES world(id), target TEXT NOT NULL REFERENCES world(id),
 selection TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL, activated_at INTEGER
);
CREATE TABLE mapping (
 transfer_id TEXT NOT NULL REFERENCES transfer(id), source_id TEXT NOT NULL, dest_id TEXT,
 source_ok INTEGER NOT NULL DEFAULT 0, dest_ok INTEGER NOT NULL DEFAULT 0, applied INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(transfer_id,source_id), UNIQUE(transfer_id,dest_id)
);
CREATE TABLE inbox_seen (
 world_id TEXT NOT NULL REFERENCES world(id), fingerprint TEXT NOT NULL, at INTEGER NOT NULL,
 PRIMARY KEY(world_id,fingerprint)
);
CREATE INDEX inbox_expire ON inbox_seen(at);
