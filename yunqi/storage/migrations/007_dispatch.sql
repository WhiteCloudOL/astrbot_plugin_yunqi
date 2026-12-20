CREATE TABLE commitment (
 world_id TEXT NOT NULL, id TEXT NOT NULL, contact_id TEXT NOT NULL, topic TEXT NOT NULL, kind TEXT NOT NULL,
 details TEXT NOT NULL, state TEXT NOT NULL, schedule_at INTEGER, created_at INTEGER NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(world_id,id),
 FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id)
);
CREATE INDEX next_ritual ON commitment(schedule_at) WHERE state='active' AND schedule_at IS NOT NULL;
CREATE TABLE candidate (
 world_id TEXT NOT NULL, job_id TEXT NOT NULL, contact_id TEXT NOT NULL, kind TEXT NOT NULL,
 starts_at INTEGER NOT NULL, created_at INTEGER NOT NULL, topic TEXT NOT NULL,
 event_id TEXT, asset_id TEXT, commitment_id TEXT, reason TEXT NOT NULL, details TEXT NOT NULL,
 priority INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 policy_version INTEGER NOT NULL, generation INTEGER NOT NULL, event_version INTEGER, asset_version INTEGER,
 PRIMARY KEY(world_id,job_id),
 FOREIGN KEY(world_id,job_id) REFERENCES job(world_id,id),
 FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id),
 FOREIGN KEY(world_id,event_id) REFERENCES life_event(world_id,id),
 FOREIGN KEY(world_id,asset_id) REFERENCES asset(world_id,id),
 FOREIGN KEY(world_id,commitment_id) REFERENCES commitment(world_id,id)
);
CREATE INDEX contact_tasks ON candidate(world_id,contact_id,created_at DESC);
CREATE INDEX event_tasks ON candidate(world_id,event_id);
CREATE INDEX next_jobs ON job(next_at,world_id,id) WHERE state IN ('ready','waiting');
CREATE INDEX jobs_world ON job(world_id,state,next_at,id);
CREATE INDEX recent_decisions ON decision_log(world_id,at DESC,id);
CREATE TABLE submission (
 world_id TEXT NOT NULL, job_id TEXT NOT NULL, contact_id TEXT NOT NULL, kind TEXT NOT NULL,
 topic_key TEXT NOT NULL, at INTEGER NOT NULL, responded_at INTEGER, receipt_at INTEGER,
 PRIMARY KEY(world_id,job_id), FOREIGN KEY(world_id,job_id) REFERENCES outbox(world_id,job_id),
 FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id)
);
CREATE INDEX recent_contact ON submission(world_id,contact_id,at DESC);
CREATE INDEX account_frequency ON submission(world_id,at DESC);
CREATE TABLE observation (
 world_id TEXT NOT NULL, id TEXT NOT NULL, contact_id TEXT NOT NULL, reason TEXT NOT NULL,
 at INTEGER NOT NULL, feedback TEXT, PRIMARY KEY(world_id,id),
 FOREIGN KEY(world_id,contact_id) REFERENCES contact(world_id,id)
);
CREATE INDEX observation_timeline ON observation(world_id,at DESC);
CREATE TABLE template_revision (
 world_id TEXT NOT NULL REFERENCES world(id), scope TEXT NOT NULL DEFAULT '', slot TEXT NOT NULL,
 revision INTEGER NOT NULL, instruction TEXT NOT NULL, at INTEGER NOT NULL, schema_version INTEGER NOT NULL DEFAULT 1,
 PRIMARY KEY(world_id,scope,slot,revision)
);
CREATE TABLE quota_rule (
 id TEXT PRIMARY KEY, world_id TEXT REFERENCES world(id), dimension TEXT NOT NULL, selector TEXT NOT NULL,
 metric TEXT NOT NULL, period TEXT NOT NULL, period_days INTEGER, anchor TEXT NOT NULL, timezone TEXT NOT NULL,
 cap INTEGER CHECK(cap>=0), mode TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX rule_scope ON quota_rule(coalesce(world_id,''),dimension,selector,metric,period,anchor);
ALTER TABLE usage_request ADD COLUMN contact_id TEXT;
ALTER TABLE usage_request ADD COLUMN person_id TEXT;
ALTER TABLE usage_request ADD COLUMN category TEXT NOT NULL DEFAULT 'plugin';
ALTER TABLE usage_request ADD COLUMN cache_state TEXT NOT NULL DEFAULT 'unknown';
ALTER TABLE usage_request ADD COLUMN cache_write INTEGER;
ALTER TABLE usage_request ADD COLUMN reasoning INTEGER;
ALTER TABLE usage_request ADD COLUMN latency INTEGER;
ALTER TABLE usage_request ADD COLUMN estimate INTEGER;
ALTER TABLE usage_request ADD COLUMN output_bound INTEGER;
ALTER TABLE usage_request ADD COLUMN error TEXT;
ALTER TABLE usage_request ADD COLUMN units REAL;
ALTER TABLE usage_request ADD COLUMN cost REAL;
ALTER TABLE usage_request ADD COLUMN template_version INTEGER;
ALTER TABLE usage_request ADD COLUMN trace TEXT;
CREATE INDEX all_usage ON usage_request(category,started_at);
CREATE INDEX usage_scope ON usage_request(world_id,contact_id,started_at);
ALTER TABLE quota_hold ADD COLUMN metric TEXT NOT NULL DEFAULT 'total';
CREATE TABLE daily_usage (
 world_id TEXT NOT NULL REFERENCES world(id), day TEXT NOT NULL, category TEXT NOT NULL, module TEXT NOT NULL,
 model TEXT NOT NULL, requests INTEGER NOT NULL, known_input INTEGER NOT NULL, known_output INTEGER NOT NULL,
 verified_input INTEGER NOT NULL, cached INTEGER NOT NULL, missing INTEGER NOT NULL,
 PRIMARY KEY(world_id,day,category,module,model)
);
